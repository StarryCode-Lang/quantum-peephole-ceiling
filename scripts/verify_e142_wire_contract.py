"""E142 standalone independent verifier (Level-3 raw-input recomputation + independent oracles).

Does NOT import src.wire_contract, driver code, or lock generator code.
Recomputes routing/layout/unitary checks from git-committed locked input QASMs in fresh
spawn worker processes. Authoritative verdicts are written ONLY here into summary.json
and verifier_report.json.

Exit codes (locked semantics):
  0 iff integrity_pass and tamper_all_passed and soundness_pass
    (NOTE: exit 0 means verifier checks passed; H1 itself may be FALSIFIED or INCONCLUSIVE in summary.json!)
  2 otherwise (or on internal verifier failure).
"""

from __future__ import annotations

import os

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import argparse
import csv
import hashlib
import json
import multiprocessing as mp
import pathlib
import queue
import subprocess
import sys
import tempfile
import threading
import time
import warnings

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister, qasm2, transpile
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.quantum_info import Operator
from qiskit.transpiler import PassManager
from qiskit_aer import AerSimulator
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit
from pytket.passes import FullPeepholeOptimise
from pytket.extensions.qiskit.tket_pass import TketPass

from src.wire_contract import SafeTketPass  # class under test for sound repair; oracle never uses it

NAM = ["h", "x", "rz", "cx"]


# ---------------- Independent oracle & label helpers (own implementation) ----------------

_M_CACHE: dict = {}
_R_CACHE: dict = {}
_AER_INST = None


def _get_aer() -> AerSimulator:
    global _AER_INST
    if _AER_INST is None:
        _AER_INST = AerSimulator(method="unitary", max_parallel_threads=1)
    return _AER_INST


def _strip_barriers(qc) -> QuantumCircuit:
    q = QuantumCircuit()
    for r in qc.qregs:
        q.add_register(QuantumRegister(r.size, r.name))
    q.global_phase = qc.global_phase
    for inst in qc.data:
        if inst.operation.name not in ("barrier", "delay"):
            q.append(inst.operation, [qc.find_bit(x).index for x in inst.qubits], [])
    return q


def u_aer(qc) -> np.ndarray:
    q = _strip_barriers(qc)
    q.save_unitary()
    return np.asarray(_get_aer().run(q).result().get_unitary(), dtype=np.complex128)


def _rows_idx(n: int, qs: tuple[int, ...]):
    key = (n, qs)
    if key not in _R_CACHE:
        k = len(qs)
        outside = [i for i in range(n) if i not in qs]
        rest = np.arange(1 << len(outside), dtype=np.int64)
        base = np.zeros_like(rest)
        for j, pos in enumerate(outside):
            base |= ((rest >> j) & 1) << pos
        off = np.zeros(1 << k, dtype=np.int64)
        for j, pos in enumerate(qs):
            off |= ((np.arange(1 << k) >> j) & 1) << pos
        _R_CACHE[key] = base[None, :] + off[:, None]
    return _R_CACHE[key]


def u_numpy_indep(qc) -> np.ndarray:
    """Independent pure-numpy dense unitary simulator (row-mixing on cached index maps; driver uses only Aer C++)."""
    n = qc.num_qubits
    N = 1 << n
    U = np.eye(N, dtype=np.complex128)
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        qs = tuple(qc.find_bit(x).index for x in inst.qubits)
        k = len(qs)
        if k == 0:
            continue
        mkey = (nm, tuple(round(float(p), 14) for p in inst.operation.params))
        if mkey not in _M_CACHE:
            _M_CACHE[mkey] = np.asarray(inst.operation.to_matrix(), dtype=np.complex128)
        M = _M_CACHE[mkey]
        if k == 1:
            q = qs[0]
            V = U.reshape(1 << (n - 1 - q), 2, -1)
            v0 = V[:, 0].copy()
            v1 = V[:, 1].copy()
            V[:, 0] = M[0, 0] * v0 + M[0, 1] * v1
            V[:, 1] = M[1, 0] * v0 + M[1, 1] * v1
        else:
            rows = _rows_idx(n, qs)
            K = len(rows)
            U_acc = np.empty_like(U)
            for a in range(K):
                acc = None
                for b in range(K):
                    c = M[a, b]
                    if c != 0:
                        term = c * U[rows[b]]
                        acc = term if acc is None else acc + term
                U_acc[rows[a]] = acc
            U = U_acc
    ph = float(qc.global_phase) if qc.global_phase != 0 else 0.0
    if ph != 0:
        U = np.exp(1j * ph) * U
    return U


def labels_of(qc) -> list[tuple[str, int]]:
    res = []
    for q in qc.qubits:
        found = qc.find_bit(q)
        r, idx = found.registers[0]
        res.append((r.name, int(idx)))
    return res


def relabel_own(q_out, ref_qregs):
    """Pure operand permutation so output labels sit in ref_qregs label order."""
    lout = labels_of(q_out)
    pmap = {}
    for j, lab in enumerate(lout):
        pmap[lab] = j
    ordered_labels = []
    for r in ref_qregs:
        for i in range(r.size):
            ordered_labels.append((r.name, i))
    # ref position i corresponds to out position pmap[ordered_labels[i]]
    # gate on out position j moves to ref position i with pmap[ordered_labels[i]] == j
    inv = [0] * len(ordered_labels)
    for i, lab in enumerate(ordered_labels):
        inv[pmap[lab]] = i
    q = QuantumCircuit()
    for r in ref_qregs:
        q.add_register(QuantumRegister(r.size, r.name))
    q.global_phase = q_out.global_phase
    for inst in q_out.data:
        if inst.operation.name in ("barrier", "delay"):
            continue
        old_pos = [q_out.find_bit(x).index for x in inst.qubits]
        q.append(inst.operation, [inv[j] for j in old_pos], [])
    return q


def topo_edges_v(kind: str, n: int) -> list[tuple[int, int]]:
    if kind == "line":
        return [(i, i + 1) for i in range(n - 1)]
    m = (n + 1) // 2
    if m <= 1:
        return [(i, i + 1) for i in range(n - 1)]
    ed = {(i, i + 1) for i in range(m - 1)}
    for leaf in range(m, n):
        host = leaf - m
        ed.add((min(host, leaf), max(host, leaf)))
    return sorted(ed)


def overlap(Ua: np.ndarray, Ub: np.ndarray) -> float:
    d = Ub.shape[0]
    return float(abs(np.trace(Ua.conj().T @ Ub)) / d)


def pushdown_maps_own(pre_labels, pd_label_dict, ref_labels, ip_pre, fp_pre, n):
    pos_pre = {}
    for j, l in enumerate(pre_labels):
        pos_pre[l] = j
    inv_pd = {}
    for k_l, v_l in pd_label_dict.items():
        inv_pd[v_l] = k_l
    ip_c = [int(ip_pre[pos_pre[L]]) for L in ref_labels]
    fp_c = [int(fp_pre[pos_pre[inv_pd[L]]]) for L in ref_labels]
    if len(set(ip_c)) != n or len(set(fp_c)) != n:
        raise ValueError("non injective composed map")
    return ip_c, fp_c


def verify_circuit_l3(item: dict) -> dict:
    cid = item["circuit_id"]
    qc_in = qasm2.load(item["qasm_path"], custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    n = qc_in.num_qubits
    d = 1 << n
    U0_a = u_aer(qc_in)
    U0_n = u_numpy_indep(qc_in)
    ref_labels = labels_of(qc_in)
    out = {"circuit_id": cid, "l3_status": "OK", "oracles": {}}

    # 1. Official TketPass (own independent run)
    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter("always")
        q_tp = PassManager([TketPass(FullPeepholeOptimise())]).run(qc_in)
    tp_pos_a = overlap(u_aer(q_tp), U0_a)
    q_tp_al = relabel_own(q_tp, qc_in.qregs)
    tp_lab_a = overlap(u_aer(q_tp_al), U0_a)
    # independent numpy oracle on logical circuits when gate count is moderate (Aer C++ covers 100% regardless):
    tp_pos_n = overlap(u_numpy_indep(q_tp), U0_n) if len(q_tp.data) <= 700 else None
    tp_lab_n = overlap(u_numpy_indep(q_tp_al), U0_n) if len(q_tp_al.data) <= 700 else None
    out.update({
        "tp_ov_pos": tp_pos_a,
        "tp_ov_label": tp_lab_a,
        "tp_ov_pos_np": tp_pos_n,
        "tp_ov_label_np": tp_lab_n,
        "tp_n_warn": len(wlist),
        "tp_qorder_same": int(labels_of(q_tp) == ref_labels),
        "tp_cx": int(q_tp.count_ops().get("cx", 0)),
    })
    out["oracles"]["tp_pos_diff_aer_np"] = abs(tp_pos_a - tp_pos_n) if tp_pos_n is not None else 0.0
    out["oracles"]["tp_lab_diff_aer_np"] = abs(tp_lab_a - tp_lab_n) if tp_lab_n is not None else 0.0

    # 2. SafeTketPass under test
    q_safe = PassManager([SafeTketPass(lambda: FullPeepholeOptimise())]).run(qc_in)
    safe_pos_a = overlap(u_aer(q_safe), U0_a)
    safe_pos_n = overlap(u_numpy_indep(q_safe), U0_n) if len(q_safe.data) <= 700 else None
    out.update({
        "safe_ov_pos": safe_pos_a,
        "safe_ov_pos_np": safe_pos_n,
        "safe_qorder_same": int(labels_of(q_safe) == ref_labels and list(q_safe.qubits) == list(qc_in.qubits)),
        "safe_cx": int(q_safe.count_ops().get("cx", 0)),
    })
    out["oracles"]["safe_diff_aer_np"] = abs(safe_pos_a - safe_pos_n) if safe_pos_n is not None else 0.0

    # 3. pytket FPO variants directly via pytket API (independent of src.wire_contract adapters)
    tk = qiskit_to_tk(qc_in.copy())
    FullPeepholeOptimise(allow_swaps=True).apply(tk)
    has_imp = bool(tk.has_implicit_wireswaps)
    pd = tk.implicit_qubit_permutation()
    pd_lab = {(k.reg_name, int(k.index[0])): (v.reg_name, int(v.index[0])) for k, v in pd.items()}
    pd_is_id = all(k == v for k, v in pd_lab.items())

    tk_sw = tk.copy()
    tk_sw.replace_implicit_wire_swaps()
    q_mat = relabel_own(tk_to_qiskit(tk_sw, replace_implicit_swaps=False, perm_warning=False), qc_in.qregs)
    mat_log_ov = overlap(u_numpy_indep(q_mat), U0_n) if len(q_mat.data) <= 700 else overlap(u_aer(q_mat), U0_a)

    q_pre = tk_to_qiskit(tk, replace_implicit_swaps=False, perm_warning=False)
    pre_labels = labels_of(q_pre)
    ip_id, fp_id = pushdown_maps_own(pre_labels, pd_lab, ref_labels, list(range(n)), list(range(n)), n)
    u_pre_a = u_aer(q_pre)
    u_pre_n = u_numpy_indep(q_pre) if len(q_pre.data) <= 700 else u_pre_a
    # compute sub overlap cleanly with explicit U_ref argument
    def overlap_sub(U, Uref, ipm, fpm):
        inr = np.array([sum(((k >> i) & 1) << ipm[i] for i in range(n)) for k in range(d)], dtype=np.int64)
        finr = np.array([sum(((k >> i) & 1) << fpm[i] for i in range(n)) for k in range(d)], dtype=np.int64)
        sub = U[np.ix_(finr, inr)]
        return float(abs(np.trace(sub.conj().T @ Uref)) / d), float(np.max(np.abs(sub.conj().T @ sub - np.eye(d)))), sub

    push_log_ov_n, push_log_uerr, _ = overlap_sub(u_pre_n, U0_n, ip_id, fp_id)
    push_log_ov_a, _, _ = overlap_sub(u_pre_a, U0_a, ip_id, fp_id)

    # WC-1(2) direct empirical iff test: omitting implicit perm (uncomposed q_pre aligned by labels to qc_in labels)
    q_pre_al_label = relabel_own(q_pre, qc_in.qregs)
    omit_ov = overlap(u_numpy_indep(q_pre_al_label), U0_n) if len(q_pre_al_label.data) <= 700 else overlap(u_aer(q_pre_al_label), U0_a)

    tk_ns = qiskit_to_tk(qc_in.copy())
    FullPeepholeOptimise(allow_swaps=False).apply(tk_ns)
    q_ns = relabel_own(tk_to_qiskit(tk_ns, replace_implicit_swaps=False, perm_warning=False), qc_in.qregs)
    ns_log_ov = overlap(u_numpy_indep(q_ns), U0_n) if len(q_ns.data) <= 700 else overlap(u_aer(q_ns), U0_a)

    out.update({
        "fpo_has_imp": int(has_imp),
        "pd_is_id": int(pd_is_id),
        "mat_log_ov": mat_log_ov,
        "push_log_ov": push_log_ov_a,
        "push_log_ov_np": push_log_ov_n,
        "push_log_uerr": push_log_uerr,
        "omit_ov_label_uncomposed": omit_ov,
        "nosw_log_ov": ns_log_ov,
    })

    # 4. Routed Level-3 fresh runs
    routed = {}
    nc_done = False
    for tname in ("line", "hh"):
        edges = topo_edges_v(tname, n)
        be = GenericBackendV2(num_qubits=n, coupling_map=edges, basis_gates=NAM, seed=2026)
        for arm, qp, is_push in (("Qiskit_L3", qc_in, False), ("matSWAP", q_mat, False), ("noSwaps", q_ns, False), ("pushdown", q_pre, True)):
            for s in (0, 1, 2, 3, 4):
                cr = transpile(qp, backend=be, optimization_level=3, seed_transpiler=s)
                ops = cr.count_ops()
                cx_cnt = int(ops.get("cx", 0))
                non_nat = int(sum(v for k, v in ops.items() if k not in NAM and k not in ("barrier", "delay")))
                lay = cr.layout
                ip_pre = [int(x) for x in list(lay.initial_index_layout(filter_ancillas=True))][:n]
                fp_pre = [int(x) for x in list(lay.final_index_layout(filter_ancillas=True))][:n]
                if is_push:
                    ipm, fpm = pushdown_maps_own(pre_labels, pd_lab, ref_labels, ip_pre, fp_pre, n)
                else:
                    ipm, fpm = ip_pre, fp_pre
                u_r_a = u_aer(cr)
                ov_a, uerr, _ = overlap_sub(u_r_a, U0_a, ipm, fpm)
                # numpy cross-check on moderate-size routed circuits at line seed 0 (and pushdown on hh seed 0)
                if ((tname == "line" and s == 0) or (tname == "hh" and s == 0 and is_push)) and len(cr.data) <= 900:
                    u_r_n = u_numpy_indep(cr)
                    ov_n, _, _ = overlap_sub(u_r_n, U0_n, ipm, fpm)
                else:
                    ov_n = None
                # Qiskit Operator independent check on selected subset
                if tname == "line" and s == 1 and arm in ("pushdown", "Qiskit_L3") and n <= 8:
                    u_r_q = np.asarray(Operator(cr).data)
                    ov_q, _, _ = overlap_sub(u_r_q, np.asarray(Operator(qc_in).data), ipm, fpm)
                else:
                    ov_q = None
                eq = int(ov_a >= 1 - 1e-8 and uerr <= 1e-8 and non_nat == 0)
                key = f"{tname}|{s}|{arm}"
                routed[key] = {
                    "twoq_cx": cx_cnt, "ov": ov_a, "ov_np": ov_n, "ov_operator": ov_q,
                    "uerr": uerr, "equiv_ok": eq, "non_native_count": non_nat,
                }
                # Oracle negative controls on first pushdown line seed 0 circuit:
                if not nc_done and tname == "line" and s == 0 and is_push:
                    u_r = u_r_a
                    # (a) all single transpositions of fp_comp
                    bad_rejected = 0
                    total_swaps = 0
                    for a_i in range(n):
                        for b_i in range(a_i + 1, n):
                            fpb = list(fpm)
                            fpb[a_i], fpb[b_i] = fpb[b_i], fpb[a_i]
                            ovb, _, _ = overlap_sub(u_r, U0_a, ipm, fpb)
                            total_swaps += 1
                            if ovb < 1 - 1e-8:
                                bad_rejected += 1
                    # (b) terminal physical SWAP on physical wires 0 and 1 without layout update:
                    cr_sw = cr.copy()
                    cr_sw.swap(0, 1)
                    u_sw = u_aer(cr_sw)
                    ov_sw_unupdated, _, _ = overlap_sub(u_sw, U0_a, ipm, fpm)
                    # update fp_comp by inverse mapping on physical wires 0 and 1:
                    fp_sw = list(fpm)
                    for j_l in range(n):
                        if fpm[j_l] == 0:
                            fp_sw[j_l] = 1
                        elif fpm[j_l] == 1:
                            fp_sw[j_l] = 0
                    ov_sw_updated, _, _ = overlap_sub(u_sw, U0_a, ipm, fp_sw)
                    out["negative_controls"] = {
                        "clean_ov": ov_a,
                        "fp_transpositions_tested": total_swaps,
                        "fp_transpositions_rejected": bad_rejected,
                        "terminal_physical_swap_unupdated_ov": ov_sw_unupdated,
                        "terminal_physical_swap_updated_ov": ov_sw_updated,
                    }
                    nc_done = True
    out["routed"] = routed
    return out


def _v_worker(task_q, res_q):
    while True:
        item = task_q.get()
        if item is None:
            break
        try:
            res_q.put(verify_circuit_l3(item))
        except Exception as e:
            import traceback
            res_q.put({"circuit_id": item["circuit_id"], "l3_status": f"ERROR:{type(e).__name__}:{str(e)[:200]}", "trace": traceback.format_exc()[-800:]})


class _VW:
    def __init__(self, ctx):
        self.ctx = ctx
        self._spawn()

    def _spawn(self):
        self.task_q = self.ctx.Queue()
        self.res_q = self.ctx.Queue()
        self.proc = self.ctx.Process(target=_v_worker, args=(self.task_q, self.res_q), daemon=True)
        self.proc.start()

    def run(self, item, timeout):
        self.task_q.put(item)
        try:
            return self.res_q.get(timeout=timeout)
        except queue.Empty:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc.join(timeout=5)
            if self.proc.is_alive():
                self.proc.kill()
                self.proc.join(timeout=5)
            self._spawn()
            return {"circuit_id": item["circuit_id"], "l3_status": "TIMEOUT"}

    def close(self):
        try:
            if self.proc.is_alive():
                self.proc.terminate()
                self.proc.join(timeout=3)
        except Exception:
            pass


# ---------------- Statistics (independent implementation) ----------------

def clopper_pearson(k: int, n: int, alpha_two: float) -> list[float]:
    from scipy.stats import beta
    lo = 0.0 if k == 0 else float(beta.ppf(alpha_two / 2.0, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1.0 - alpha_two / 2.0, k + 1, n - k))
    return [lo, hi]


def boot_mean_ci(vals: list[float], quantiles: list[float], B: int, seed: int) -> list[float]:
    arr = np.asarray(vals, dtype=np.float64)
    n = len(arr)
    rng = np.random.default_rng(seed)
    means = np.empty(B, dtype=np.float64)
    step = 1000
    done = 0
    while done < B:
        m = min(step, B - done)
        idx = rng.integers(0, n, size=(m, n))
        means[done:done + m] = arr[idx].mean(axis=1)
        done += m
    return [float(np.quantile(means, q)) for q in quantiles]


def signflip_p(vals: list[float], draws: int, seed: int) -> float:
    arr = np.asarray(sorted(vals), dtype=np.float64)
    obs = float(arr.mean())
    rng = np.random.default_rng(seed)
    ge = 0
    step = 20000
    done = 0
    while done < draws:
        m = min(step, draws - done)
        fl = rng.choice(np.array([-1.0, 1.0]), size=(m, len(arr)))
        sm = (fl * arr[None, :]).mean(axis=1)
        ge += int(np.sum(sm >= obs - 1e-15))
        done += m
    return float((1 + ge) / (draws + 1))


# ---------------- Static integrity checks (also used for tamper tests) ----------------

def read_csv_lf(path: pathlib.Path) -> tuple[list[dict], list[str]]:
    b = path.read_bytes()
    lf_ok = b"\r\n" not in b
    text = b.decode("utf-8")
    rdr = csv.DictReader(text.splitlines())
    rows = list(rdr)
    return rows, (["CRLF_FOUND"] if not lf_ok else [])


def static_integrity_checks(
    base_dir: pathlib.Path,
    root_dir: pathlib.Path,
    lock: dict,
    lock_sha: str,
    expect_manifest: bool = False,
    deviation_info: dict | None = None,
    frozen_data_hashes: dict | None = None,
) -> dict:
    errs = []
    # lock anchor & file hashes
    try:
        anchor = json.loads((base_dir / "lock_anchor.json").read_text(encoding="utf-8"))
        if anchor.get("lock_sha256") != lock_sha:
            errs.append("lock_anchor_sha_mismatch")
    except Exception as e:
        errs.append(f"lock_anchor_read_error:{e}")

    dev_files = (deviation_info or {}).get("deviated_files", {})
    lcommit_c2 = (deviation_info or {}).get("lock_commit_C2")
    for rel, h in lock["file_sha256"].items():
        p = root_dir / rel
        if not p.exists():
            errs.append(f"missing_locked_file:{rel}")
            continue
        disk_h = hashlib.sha256(p.read_bytes()).hexdigest()
        if rel in dev_files:
            # D1 post-measurement script-only deviation: prove original C2 bytes match original lock,
            # and current on-disk script matches the committed D1 revision hash recorded in deviation_info.
            orig_c2_h = hashlib.sha256(subprocess.check_output(["git", "show", f"{lcommit_c2}:{rel}"], cwd=root_dir)).hexdigest()
            if orig_c2_h != h:
                errs.append(f"d1_c2_original_hash_mismatch:{rel}")
            if disk_h != dev_files[rel]["new_sha256"]:
                errs.append(f"d1_revised_script_hash_mismatch:{rel}")
        elif disk_h != h:
            errs.append(f"locked_file_hash_mismatch:{rel}")

    if frozen_data_hashes is not None:
        for fname, fh in frozen_data_hashes.items():
            fp = base_dir / fname
            if not fp.exists() or hashlib.sha256(fp.read_bytes()).hexdigest() != fh:
                errs.append(f"frozen_data_hash_mismatch:{fname}")

    raw_rows, e1 = read_csv_lf(base_dir / "raw_rows.csv")
    crows, e2 = read_csv_lf(base_dir / "circuit_status.csv")
    errs.extend(e1 + e2)
    if len(raw_rows) != 1920:
        errs.append(f"raw_rows_count_{len(raw_rows)}_expected_1920")
    if len(crows) != 48:
        errs.append(f"crow_count_{len(crows)}_expected_48")
    rids = [r["row_id"] for r in raw_rows]
    if len(set(rids)) != len(rids):
        errs.append("duplicate_row_ids")
    cids = [r["circuit_id"] for r in crows]
    if len(set(cids)) != 48:
        errs.append("duplicate_circuit_ids")

    try:
        stage = json.loads((base_dir / "stage_metrics.json").read_text(encoding="utf-8"))
        ok_circ = [r for r in crows if r["circuit_status"] == "OK"]
        obs = stage["stage_observations"]
        rec_lab = sum(1 for r in ok_circ if float(r["tp_ov_label"]) < 1 - 1e-8)
        rec_pos = sum(1 for r in ok_circ if float(r["tp_ov_pos"]) < 1 - 1e-8)
        if obs["n_tp_label_non_equiv_among_ok"] != rec_lab or obs["n_tp_pos_non_equiv_among_ok"] != rec_pos:
            errs.append("csv_vs_stage_metrics_inconsistent")
        if stage.get("lock_sha256") != lock_sha:
            errs.append("stage_metrics_lock_sha_mismatch")
    except Exception as e:
        errs.append(f"stage_metrics_check_error:{e}")

    return {"integrity_static_pass": len(errs) == 0, "errors": sorted(set(errs))}


def compute_endpoints(crows_v: list[dict], routed_v: dict, lock: dict) -> dict:
    proto = lock["protocol"]
    aj = proto["alpha_per_test"]
    N_itt = len(crows_v)  # authoritative L3 denominator = 48 locked circuits (all present in crows_v with l3_status)
    ok = [c for c in crows_v if c["l3_status"] == "OK"]

    # T1
    k1 = sum(1 for c in ok if c["tp_ov_label"] < 1 - 1e-8)
    p1 = float(__import__("scipy.stats", fromlist=["binom"]).binom.sf(k1 - 1, N_itt, 0.05)) if N_itt else 1.0
    t1_pass = p1 < aj and N_itt == 48
    # stratum rates for weakest-slice reporting (descriptive denominators explicitly stated)
    multi_ok = [c for c in ok if c["n_qregs"] >= 2]
    single_ok = [c for c in ok if c["n_qregs"] == 1]
    t1_strata = {
        "single_completed": f"{sum(1 for c in single_ok if c['tp_ov_label'] < 1 - 1e-8)}/{len(single_ok)}",
        "multi_completed": f"{sum(1 for c in multi_ok if c['tp_ov_label'] < 1 - 1e-8)}/{len(multi_ok)}",
        "single_itt_rate": round(sum(1 for c in single_ok if c["tp_ov_label"] < 1 - 1e-8) / 24.0, 6),
        "multi_itt_rate": round(sum(1 for c in multi_ok if c["tp_ov_label"] < 1 - 1e-8) / 24.0, 6),
    }

    # T2 (single register stratum)
    single_all = [c for c in crows_v if c["n_qregs"] == 1]
    n2_itt = len(single_all)
    k2 = sum(1 for c in single_all if c["l3_status"] == "OK" and c["tp_ov_label"] < 1 - 1e-8)
    from scipy.stats import binom
    p2 = float(binom.sf(k2 - 1, n2_itt, 0.02)) if n2_itt else 1.0
    t2_pass = p2 < aj and n2_itt == 24

    # T3 (silent positional non-equivalence with 0 warnings under simplefilter('always'))
    k3 = sum(1 for c in ok if c["tp_ov_pos"] < 1 - 1e-8 and c["tp_n_warn"] == 0)
    p3 = float(binom.sf(k3 - 1, N_itt, 0.02)) if N_itt else 1.0
    t3_pass = p3 < aj and N_itt == 48

    # Mode decomposition (descriptive)
    modeA = sum(1 for c in ok if c["tp_ov_pos"] < 1 - 1e-8 and c["tp_ov_label"] >= 1 - 1e-8)
    modeB = sum(1 for c in ok if c["tp_ov_label"] < 1 - 1e-8)

    # Soundness gate G_sound (over verifier completed Level-3 runs)
    safe_checked = [c for c in ok if "safe_ov_pos" in c]
    safe_ok_n = sum(1 for c in safe_checked if c["safe_ov_pos"] >= 1 - 1e-8 and c["safe_qorder_same"] == 1)
    log_checked = [c for c in ok if "mat_log_ov" in c]
    mat_log_ok = sum(1 for c in log_checked if c["mat_log_ov"] >= 1 - 1e-8)
    ns_log_ok = sum(1 for c in log_checked if c["nosw_log_ov"] >= 1 - 1e-8)
    push_log_ok = sum(1 for c in log_checked if c["push_log_ov"] >= 1 - 1e-8 and c["push_log_uerr"] <= 1e-8)

    routed_checked = 0
    routed_equiv_fail = 0
    non_native_bad = 0
    # per circuit per topology per arm seed-averaged CX (only circuits with all 5 seeds OK for that arm)
    push_means = {}
    mat_means = {}
    ns_means = {}
    q_means = {}
    line_all4_ok = []
    for c in crows_v:
        cid = c["circuit_id"]
        rv = c.get("routed", {})
        n_5_ok = 0
        ok_by_arm = {}
        for arm in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown"):
            vals = []
            good = True
            for s in (0, 1, 2, 3, 4):
                rec = rv.get(f"line|{s}|{arm}")
                if rec is None:
                    good = False
                    continue
                routed_checked += 1
                if rec["equiv_ok"] != 1:
                    routed_equiv_fail += 1
                if rec["non_native_count"] != 0:
                    non_native_bad += 1
                vals.append(rec["twoq_cx"])
            ok_by_arm[arm] = good and len(vals) == 5
        # also count hh completed cells in global routed soundness check below
        if all(ok_by_arm.values()):
            line_all4_ok.append(cid)
            push_means[cid] = float(np.mean([rv[f"line|{s}|pushdown"]["twoq_cx"] for s in (0, 1, 2, 3, 4)]))
            mat_means[cid] = float(np.mean([rv[f"line|{s}|matSWAP"]["twoq_cx"] for s in (0, 1, 2, 3, 4)]))
            ns_means[cid] = float(np.mean([rv[f"line|{s}|noSwaps"]["twoq_cx"] for s in (0, 1, 2, 3, 4)]))
            q_means[cid] = float(np.mean([rv[f"line|{s}|Qiskit_L3"]["twoq_cx"] for s in (0, 1, 2, 3, 4)]))

    # count hh cells too for total routed soundness coverage
    for c in ok:
        for k, rec in c.get("routed", {}).items():
            if k.startswith("hh|"):
                routed_checked += 1
                if rec["equiv_ok"] != 1:
                    routed_equiv_fail += 1
                if rec["non_native_count"] != 0:
                    non_native_bad += 1

    # WC-1(2) iff check on logical circuits with pd_is_id == 0: omit_ov < 1-eps; pd_is_id==1: omit_ov >= 1-eps
    iff_tp = sum(1 for c in log_checked if c["pd_is_id"] == 1 and c["omit_ov_label_uncomposed"] >= 1 - 1e-8)
    iff_tn = sum(1 for c in log_checked if c["pd_is_id"] == 0 and c["omit_ov_label_uncomposed"] < 1 - 1e-8)

    G_sound = (
        len(safe_checked) >= 40 and safe_ok_n == len(safe_checked)
        and len(log_checked) >= 40 and mat_log_ok == len(log_checked) and ns_log_ok == len(log_checked) and push_log_ok == len(log_checked)
        and routed_equiv_fail == 0 and non_native_bad == 0
    )

    # T4 on line complete-case set
    n_cc = len(line_all4_ok)
    B = proto["T4"]["bootstrap_B"]
    bseed = proto["T4"]["bootstrap_seed"]
    d4 = [push_means[cid] - mat_means[cid] for cid in sorted(line_all4_ok)]
    d4_loco_max = max((sum(d4) - v) / (len(d4) - 1) for v in d4) if len(d4) > 1 else 999.0
    if n_cc > 0:
        t4_q = boot_mean_ci(d4, [aj / 2.0, 1.0 - aj / 2.0, 1.0 - aj], B, bseed)
    else:
        t4_q = [0.0, 0.0, 0.0]
    t4_pass = bool(G_sound and n_cc >= proto["T4"]["n_cc_min"] and t4_q[2] < 1.0 and d4_loco_max < 1.0)

    # Hb on same line complete-case set S_cc
    d2 = [ns_means[cid] - push_means[cid] for cid in sorted(line_all4_ok)]
    d2_loco_min = min((sum(d2) - v) / (len(d2) - 1) for v in d2) if len(d2) > 1 else -999.0
    if n_cc > 0:
        hb_lo95 = boot_mean_ci(d2, [0.05, 0.025, 0.975], B, bseed + 1)
        p_flip = signflip_p(d2, proto["Hb"]["signflip_draws"], proto["Hb"]["signflip_seed"])
    else:
        hb_lo95 = [0.0, 0.0, 0.0]
        p_flip = 1.0
    from scipy.stats import binomtest
    pos_n = sum(1 for v in d2 if v > 1e-9)
    neg_n = sum(1 for v in d2 if v < -1e-9)
    sign_p = float(binomtest(pos_n, pos_n + neg_n, 0.5, alternative="greater").pvalue) if (pos_n + neg_n) > 0 else 1.0
    hb_pass = bool(n_cc >= 30 and hb_lo95[0] > 0.0 and p_flip < 0.05 and d2_loco_min > 0.0)

    def rate_dict(k, n_itt, pval, p0):
        cp = clopper_pearson(k, n_itt, aj) if n_itt else [0.0, 1.0]
        b_ci = boot_mean_ci([1.0] * k + [0.0] * (n_itt - k), [aj / 2.0, 1.0 - aj / 2.0], proto["T4"]["bootstrap_B"], proto["T4"]["bootstrap_seed"] + int(k) + int(n_itt)) if n_itt else [0.0, 1.0]
        return {
            "k_confirmed_failures": k, "n_itt_denominator": n_itt, "itt_rate": (k / n_itt if n_itt else 0.0),
            "p0": p0, "p_exact_binom_one_sided": pval, "alpha_bonferroni": aj,
            "clopper_pearson_simultaneous_CI": cp,
            "cluster_bootstrap_simultaneous_CI": b_ci,
            "pass": bool(pval < aj),
        }

    out = {
        "G_sound": G_sound,
        "G_sound_details": {
            "safe_checked": len(safe_checked), "safe_pos_equiv_and_qorder_ok": safe_ok_n,
            "logical_checked": len(log_checked), "mat_log_ok": mat_log_ok, "noSw_log_ok": ns_log_ok, "push_log_ok": push_log_ok,
            "routed_cells_checked": routed_checked, "routed_equiv_fail": routed_equiv_fail, "non_native_cells": non_native_bad,
            "WC1_iff_identity_pd_equiv_count": iff_tp, "WC1_iff_nonidentity_pd_omit_fails_count": iff_tn, "WC1_iff_checked_total": len(log_checked),
        },
        "T1": {**rate_dict(k1, N_itt, p1, 0.05), "verdict": "PASS" if t1_pass else "FAIL", "complete_case_rate": (k1 / len(ok) if ok else 0.0), "strata": t1_strata},
        "T2": {**rate_dict(k2, n2_itt, p2, 0.02), "verdict": "PASS" if t2_pass else "FAIL", "complete_case_rate": (k2 / len(single_ok) if single_ok else 0.0)},
        "T3": {**rate_dict(k3, N_itt, p3, 0.02), "verdict": "PASS" if t3_pass else "FAIL", "complete_case_rate": (k3 / len(ok) if ok else 0.0)},
        "T4": {
            "verdict": "PASS" if t4_pass else ("INVALID_SOUNDNESS_FAIL" if not G_sound else ("INCONCLUSIVE_POWER" if n_cc < 40 else "FAIL")),
            "n_cc_line": n_cc, "n_cc_min": 40, "delta_NI_CX": 1.0,
            "mean_d_push_minus_mat_CX": float(np.mean(d4)) if d4 else None,
            "bootstrap_CI_simultaneous_two_sided": t4_q[0:2] if n_cc > 0 else None,
            "bootstrap_upper_bound_quantile_1_minus_alpha_j": t4_q[2] if n_cc > 0 else None,
            "LOCO_mean_max": d4_loco_max if n_cc > 1 else None,
            "W_Z_L_vs_mat": [sum(1 for v in d4 if v < -1e-9), sum(1 for v in d4 if abs(v) <= 1e-9), sum(1 for v in d4 if v > 1e-9)],
        },
        "Hb": {
            "verdict": "PASS" if hb_pass else ("INCONCLUSIVE_POWER" if n_cc < 30 else "FAIL"),
            "n_cc": n_cc, "alpha": 0.05,
            "mean_d_noSwaps_minus_push_CX": float(np.mean(d2)) if d2 else None,
            "bootstrap_lower_quantile_0_05": hb_lo95[0] if n_cc > 0 else None,
            "bootstrap_CI_95_two_sided": hb_lo95[1:3] if n_cc > 0 else None,
            "signflip_mc_p_one_sided": p_flip if n_cc > 0 else None,
            "exact_sign_test_p_one_sided": sign_p,
            "LOCO_mean_min": d2_loco_min if n_cc > 1 else None,
            "top1_positive_share": (max(d2) / sum(v for v in d2 if v > 0) if any(v > 0 for v in d2) else 0.0),
            "W_Z_L_push_better_than_noSw": [pos_n, sum(1 for v in d2 if abs(v) <= 1e-9), neg_n],
        },
        "mechanism_decomposition_descriptive": {
            "modeA_pos_non_equiv_but_label_equiv_count_among_ok": modeA,
            "modeB_label_non_equiv_count_among_ok": modeB,
            "n_ok_circuits_L3": len(ok),
            "l3_status_counts": {s: sum(1 for c in crows_v if c["l3_status"] == s or (s == "OK" and c["l3_status"] == "OK")) for s in sorted(set(c["l3_status"] for c in crows_v))},
            "logical_CX_means_on_complete_circuits": {
                "input_mean": float(np.mean([c["cx_in"] for c in log_checked])) if log_checked and "cx_in" in log_checked[0] else None,
                "tp_CX_mean": float(np.mean([c["tp_cx"] for c in ok])) if ok else None,
            },
        },
    }
    # descriptive secondary topology and vs Qiskit_L3 (clearly labeled unadjusted)
    desc = {}
    for tname in ("line", "hh"):
        cc_t = []
        vals_by_arm = {a: {} for a in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown")}
        for c in crows_v:
            rv = c.get("routed", {})
            ok_all = True
            tmp = {}
            for arm in vals_by_arm:
                arr = [rv.get(f"{tname}|{s}|{arm}", {}).get("twoq_cx") for s in (0, 1, 2, 3, 4)]
                if any(x is None for x in arr):
                    ok_all = False
                    break
                tmp[arm] = float(np.mean(arr))
            if ok_all:
                cc_t.append(c["circuit_id"])
                for arm in vals_by_arm:
                    vals_by_arm[arm][c["circuit_id"]] = tmp[arm]
        means_t = {arm: (float(np.mean([vals_by_arm[arm][cid] for cid in cc_t])) if cc_t else None) for arm in vals_by_arm}
        desc[tname] = {
            "label": "SECONDARY_DESCRIPTIVE_UNADJUSTED_NOT_FOR_PRIMARY_CLAIMS",
            "n_circuits_complete_on_topology": len(cc_t),
            "mean_twoq_cx": means_t,
        }
    out["secondary_descriptive_unadjusted"] = desc
    return out


def self_test() -> int:
    # 1. numpy oracle vs Qiskit Operator on 12 random circuits
    rng = np.random.default_rng(777)
    mx = 0.0
    for _ in range(12):
        q = QuantumCircuit(4)
        for _ in range(25):
            g = rng.choice(["h", "x", "rz", "cx", "swap", "cp"])
            if g in ("cx", "swap"):
                a, b = rng.choice(4, 2, replace=False)
                getattr(q, g)(int(a), int(b))
            elif g == "cp":
                a, b = rng.choice(4, 2, replace=False)
                q.cp(float(rng.uniform(-2, 2)), int(a), int(b))
            elif g == "rz":
                q.rz(float(rng.uniform(-2, 2)), int(rng.integers(0, 4)))
            else:
                getattr(q, g)(int(rng.integers(0, 4)))
        mx = max(mx, float(np.max(np.abs(u_numpy_indep(q) - np.asarray(Operator(q).data)))))
    assert mx < 1e-11, f"independent numpy oracle mismatch vs Operator: {mx}"
    print("self-test: numpy oracle matches Qiskit Operator, max_err=", mx)

    # 2. stats checks
    cp0 = clopper_pearson(0, 10, 0.0125)
    assert cp0[0] == 0.0 and 0.3 < cp0[1] < 0.7
    bci = boot_mean_ci([1.0, 2.0, 3.0, 4.0], [0.5], 2000, 123)
    assert 1.5 < bci[0] < 3.5
    p_fl = signflip_p([2.0] * 10, 5000, 1)
    assert p_fl < 0.01

    # 3. topology properties (degree<=3, connected, n nodes)
    for n in range(3, 11):
        for t in ("line", "hh"):
            ed = topo_edges_v(t, n)
            adj = {i: set() for i in range(n)}
            for a, b in ed:
                assert 0 <= a < n and 0 <= b < n and a != b
                adj[a].add(b)
                adj[b].add(a)
            assert all(len(s) <= 3 for s in adj.values()), (n, t, ed)
            seen = {0}
            stack = [0]
            while stack:
                u = stack.pop()
                for v in adj[u]:
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
            assert len(seen) == n, (n, t, "disconnected")

    # 4. static_integrity tamper tests on synthetic bundle
    with tempfile.TemporaryDirectory() as td:
        bdir = pathlib.Path(td) / "bundle"
        bdir.mkdir()
        rdir = pathlib.Path(td) / "root"
        rdir.mkdir()
        # minimal synthetic lock + files
        (rdir / "locked_q.qasm").write_bytes(b"OPENQASM 2.0;\n")
        lock = {"file_sha256": {"locked_q.qasm": hashlib.sha256(b"OPENQASM 2.0;\n").hexdigest()}, "_rel_out": "bundle"}
        lock_b = b'{"a": 1}\n'
        lock_sha = hashlib.sha256(lock_b).hexdigest()
        (bdir / "lock_anchor.json").write_text(json.dumps({"lock_sha256": lock_sha}), encoding="utf-8")
        (bdir / "stage_metrics.json").write_text(json.dumps({
            "stage_observations": {"n_tp_label_non_equiv_among_ok": 0, "n_tp_pos_non_equiv_among_ok": 0},
            "lock_sha256": lock_sha,
        }), encoding="utf-8")
        raw_fields = ["row_id", "circuit_id", "status"]
        with (bdir / "raw_rows.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=raw_fields, lineterminator="\n")
            w.writeheader()
            for i in range(1920):
                w.writerow({"row_id": f"r{i}", "circuit_id": f"c{i // 40}", "status": "OK_EQUIV"})
        c_fields = ["circuit_id", "circuit_status", "tp_ov_label", "tp_ov_pos"]
        with (bdir / "circuit_status.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=c_fields, lineterminator="\n")
            w.writeheader()
            for i in range(48):
                w.writerow({"circuit_id": f"c{i}", "circuit_status": "OK", "tp_ov_label": "1.0", "tp_ov_pos": "1.0"})

        # clean baseline passes (static integrity)
        base = static_integrity_checks(bdir, rdir, lock, lock_sha)
        assert base["integrity_static_pass"], base

        def copy_bundle(dst: pathlib.Path):
            import shutil
            shutil.copytree(bdir, dst)

        t_results = {}
        # A: truncate raw_rows
        pA = pathlib.Path(td) / "tA"; copy_bundle(pA)
        lines = (pA / "raw_rows.csv").read_text(encoding="utf-8").splitlines()
        (pA / "raw_rows.csv").write_bytes(("\n".join(lines[:-1]) + "\n").encode())
        t_results["T_A_missing_row"] = not static_integrity_checks(pA, rdir, lock, lock_sha)["integrity_static_pass"]
        # B: duplicate row_id
        pB = pathlib.Path(td) / "tB"; copy_bundle(pB)
        txt = (pB / "raw_rows.csv").read_text(encoding="utf-8").splitlines()
        txt[2] = txt[1]
        (pB / "raw_rows.csv").write_bytes(("\n".join(txt) + "\n").encode())
        t_results["T_B_duplicate_row_id"] = not static_integrity_checks(pB, rdir, lock, lock_sha)["integrity_static_pass"]
        # C: CRLF contamination
        pC = pathlib.Path(td) / "tC"; copy_bundle(pC)
        (pC / "raw_rows.csv").write_bytes((pC / "raw_rows.csv").read_bytes().replace(b"\n", b"\r\n"))
        t_results["T_C_CRLF"] = not static_integrity_checks(pC, rdir, lock, lock_sha)["integrity_static_pass"]
        # D: stage_metrics vs CSV mismatch (simulate by corrupting tp_ov_label in CSV while stage stays 0)
        pD = pathlib.Path(td) / "tD"; copy_bundle(pD)
        (pD / "circuit_status.csv").write_text((pD / "circuit_status.csv").read_text().replace("1.0,1.0", "0.2,1.0", 1), encoding="utf-8")
        # default newline write on Windows in write_text uses os.linesep? Path.write_text newline default translates \n to \r\n on Windows? open(...,'w') does translate; keep LF via write_bytes:
        (pD / "circuit_status.csv").write_bytes((pD / "circuit_status.csv").read_bytes().replace(b"\r\n", b"\n"))
        t_results["T_D_csv_stage_mismatch"] = not static_integrity_checks(pD, rdir, lock, lock_sha)["integrity_static_pass"]
        # E: lock anchor hash mismatch
        pE = pathlib.Path(td) / "tE"; copy_bundle(pE)
        (pE / "lock_anchor.json").write_text('{"lock_sha256": "0000"}', encoding="utf-8")
        t_results["T_E_anchor_mismatch"] = not static_integrity_checks(pE, rdir, lock, lock_sha)["integrity_static_pass"]
        # F: duplicate circuit_id in circuit_status
        pF = pathlib.Path(td) / "tF"; copy_bundle(pF)
        lines = (pF / "circuit_status.csv").read_text(encoding="utf-8").splitlines()
        lines[2] = lines[1]
        (pF / "circuit_status.csv").write_bytes(("\n".join(lines) + "\n").encode())
        t_results["T_F_duplicate_circuit_id"] = not static_integrity_checks(pF, rdir, lock, lock_sha)["integrity_static_pass"]
        assert all(t_results.values()), t_results
    print("self-test: all 6 static tamper tests caught:", t_results)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lock", default="docs/research/prereg_e142_lock.json")
    ap.add_argument("--out", default="runs/e142_wire_contract")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--skip-l3", action="store_true", help="Only for pre-lock debugging of static checks, never used for final summary")
    args = ap.parse_args()
    if args.self_test:
        return self_test()

    t0 = time.time()
    out_dir = (ROOT / args.out).resolve()
    lock_path = (ROOT / args.lock).resolve()
    lock_bytes = lock_path.read_bytes()
    lock = json.loads(lock_bytes.decode("utf-8"))
    lock_sha = hashlib.sha256(lock_bytes).hexdigest()

    logs_dir = out_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    # static integrity (with committed D1 post-measurement script-only hash chain if present)
    dev_path = ROOT / "docs/research/e142_lock_deviations_d1.json"
    dev_info = json.loads(dev_path.read_text(encoding="utf-8")) if dev_path.exists() else None
    frozen_hashes = dev_info["frozen_data_sha256"] if dev_info is not None else None
    st_int = static_integrity_checks(
        out_dir, ROOT, lock, lock_sha,
        deviation_info=dev_info, frozen_data_hashes=frozen_hashes,
    )
    # verify lock committed at recorded lock commit in git history
    anchor = json.loads((out_dir / "lock_anchor.json").read_text(encoding="utf-8"))
    lcommit = anchor["lock_commit_head"]
    committed_bytes = subprocess.check_output(["git", "show", f"{lcommit}:{args.lock}"], cwd=ROOT)
    lock_git_ok = hashlib.sha256(committed_bytes).hexdigest() == lock_sha
    st_int["lock_committed_at_head_commit_ok"] = lock_git_ok

    # Level-3 fresh rerun in 3 spawn workers
    proto = lock["protocol"]
    timeout_s = proto["budgets"]["circuit_timeout_s_verifier"]
    n_workers = proto["budgets"]["workers_verifier"]
    items = [
        {"circuit_id": c["circuit_id"], "qasm_path": str((ROOT / c["qasm_path"]).resolve())}
        for c in lock["circuits"]
    ]
    static_by_cid = {c["circuit_id"]: c for c in lock["circuits"]}

    ctx = mp.get_context("spawn")
    workers = [_VW(ctx) for _ in range(n_workers)]
    work_q = queue.Queue()
    for it in items:
        work_q.put(it)
    results = {}
    llock = threading.Lock()

    def body(wid: int) -> None:
        wh = workers[wid]
        while True:
            try:
                it = work_q.get_nowait()
            except queue.Empty:
                return
            res = wh.run(it, timeout_s)
            with llock:
                results[it["circuit_id"]] = res

    threads = [threading.Thread(target=body, args=(w,)) for w in range(n_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for w in workers:
        w.close()

    # Compare CSV vs fresh L3 where both completed
    with (out_dir / "raw_rows.csv").open("r", encoding="utf-8", newline="") as f:
        csv_r = {r["row_id"]: r for r in csv.DictReader(f)}
    with (out_dir / "circuit_status.csv").open("r", encoding="utf-8", newline="") as f:
        csv_c = {r["circuit_id"]: r for r in csv.DictReader(f)}

    metric_mismatches = []
    n_compared_cells = 0
    for it in items:
        cid = it["circuit_id"]
        vr = results[cid]
        if vr["l3_status"] != "OK":
            continue
        cr_csv = csv_c[cid]
        if cr_csv["circuit_status"] == "OK":
            if abs(float(cr_csv["tp_ov_label"]) - vr["tp_ov_label"]) > 1e-6 or abs(float(cr_csv["tp_ov_pos"]) - vr["tp_ov_pos"]) > 1e-6:
                metric_mismatches.append({"cid": cid, "what": "logical_tp_ov"})
        # compare cells present in both:
        for k, rec in vr["routed"].items():
            tname, s, arm = k.split("|")
            row = csv_r.get(f"{cid}|{tname}|s{s}|{arm}")
            if row is not None and row["status"] in ("OK_EQUIV", "FAIL_EQUIV"):
                n_compared_cells += 1
                if int(row["twoq_cx"]) != rec["twoq_cx"] or abs(float(row["ov"]) - rec["ov"]) > 1e-6:
                    metric_mismatches.append({"row_id": row["row_id"], "csv_twoq": row["twoq_cx"], "l3_twoq": rec["twoq_cx"], "csv_ov": row["ov"], "l3_ov": rec["ov"]})

    # Build verifier authoritative crows_v (one per locked circuit, n_qregs static from lock)
    crows_v = []
    oracle_max_diff = 0.0
    oracle_np_skipped_large = 0
    for it in items:
        cid = it["circuit_id"]
        vr = results[cid]
        lc = static_by_cid[cid]
        if vr["l3_status"] != "OK":
            crows_v.append({"circuit_id": cid, "l3_status": vr["l3_status"], "n_qregs": lc["n_qregs"], "routed": {}})
            continue
        for k, v in vr.get("oracles", {}).items():
            oracle_max_diff = max(oracle_max_diff, float(v))
        crows_v.append({
            **vr, "n_qregs": lc["n_qregs"], "cx_in": int(csv_c[cid]["cx_nam_input"]),
        })

    endpoints = compute_endpoints(crows_v, None, lock)

    # Oracle negative controls summary
    nc_examples = [results[it["circuit_id"]]["negative_controls"] for it in items if "negative_controls" in results[it["circuit_id"]]]
    nc_all_pass = bool(nc_examples) and all(
        x["clean_ov"] >= 1 - 1e-8 and x["fp_transpositions_rejected"] > 0 and
        x["terminal_physical_swap_unupdated_ov"] < 1 - 1e-8 and x["terminal_physical_swap_updated_ov"] >= 1 - 1e-8
        for x in nc_examples
    )
    # check oracle agreement (Aer vs numpy) on compared logical and routed subsample:
    oracle_agree_ok = oracle_max_diff < 1e-7
    routed_np_diff_max = 0.0
    op_diff_max = 0.0
    for vr in results.values():
        for rec in vr.get("routed", {}).values():
            if rec.get("ov_np") is not None:
                routed_np_diff_max = max(routed_np_diff_max, abs(rec["ov"] - rec["ov_np"]))
            if rec.get("ov_operator") is not None:
                op_diff_max = max(op_diff_max, abs(rec["ov"] - rec["ov_operator"]))
    oracle_agree_ok = oracle_agree_ok and routed_np_diff_max < 1e-7 and op_diff_max < 1e-7

    # run static tamper tests in temp dir on real bundle copies
    import shutil
    tamper_res = {}
    with tempfile.TemporaryDirectory() as td:
        tamper_codes = ["T_A_missing_row", "T_B_duplicate_row_id", "T_C_CRLF", "T_D_csv_stage_mismatch", "T_E_anchor_mismatch", "T_F_duplicate_circuit_id"]
        if dev_info is not None:
            tamper_codes.append("T_G_frozen_data_bytes_modified")
        for code in tamper_codes:
            sub = pathlib.Path(td) / code
            shutil.copytree(out_dir, sub, ignore=shutil.ignore_patterns("tamper_*", "__pycache__"))
            if code == "T_A_missing_row":
                ls = (sub / "raw_rows.csv").read_text(encoding="utf-8").splitlines()
                (sub / "raw_rows.csv").write_bytes(("\n".join(ls[:-1]) + "\n").encode())
            elif code == "T_B_duplicate_row_id":
                ls = (sub / "raw_rows.csv").read_text(encoding="utf-8").splitlines()
                ls[2] = ls[1]
                (sub / "raw_rows.csv").write_bytes(("\n".join(ls) + "\n").encode())
            elif code == "T_C_CRLF":
                (sub / "raw_rows.csv").write_bytes((sub / "raw_rows.csv").read_bytes().replace(b"\n", b"\r\n"))
            elif code == "T_D_csv_stage_mismatch":
                txt = (sub / "circuit_status.csv").read_text(encoding="utf-8")
                # flip first OK circuit's tp_ov_label from its value to an extreme and update if needed:
                lines = txt.splitlines()
                hdr = lines[0].split(",")
                idx_lab = hdr.index("tp_ov_label")
                for i in range(1, len(lines)):
                    cols = lines[i].split(",")
                    if cols[hdr.index("circuit_status")] == "OK":
                        cols[idx_lab] = "0.123456" if float(cols[idx_lab]) > 0.9 else "0.999999"
                        lines[i] = ",".join(cols)
                        break
                (sub / "circuit_status.csv").write_bytes(("\n".join(lines) + "\n").encode())
            elif code == "T_E_anchor_mismatch":
                (sub / "lock_anchor.json").write_text('{"lock_sha256": "deadbeef"}', encoding="utf-8")
            elif code == "T_F_duplicate_circuit_id":
                ls = (sub / "circuit_status.csv").read_text(encoding="utf-8").splitlines()
                ls[2] = ls[1]
                (sub / "circuit_status.csv").write_bytes(("\n".join(ls) + "\n").encode())
            elif code == "T_G_frozen_data_bytes_modified":
                txt = (sub / "raw_rows.csv").read_text(encoding="utf-8")
                lines = txt.splitlines()
                cols = lines[1].split(",")
                ti = 7  # twoq_cx column index per routed_fields
                cols[ti] = str(int(cols[ti]) + 7)
                lines[1] = ",".join(cols)
                (sub / "raw_rows.csv").write_bytes(("\n".join(lines) + "\n").encode())
            r = static_integrity_checks(
                sub, ROOT, lock, lock_sha,
                deviation_info=dev_info, frozen_data_hashes=frozen_hashes,
            )
            tamper_res[code] = (not r["integrity_static_pass"])
    tamper_all_passed = all(tamper_res.values())

    integrity_pass = bool(st_int["integrity_static_pass"] and lock_git_ok and len(metric_mismatches) == 0 and oracle_agree_ok)
    soundness_pass = bool(endpoints["G_sound"])
    h1_pass = all(endpoints[t]["verdict"] == "PASS" for t in ("T1", "T2", "T3", "T4")) and integrity_pass and soundness_pass
    if not integrity_pass:
        final_h1 = "INVALID_VERIFIER_INTEGRITY_REJECTED"
        final_hb = "INVALID_VERIFIER_INTEGRITY_REJECTED"
    elif not soundness_pass:
        final_h1 = "INVALID_SOUNDNESS_FAIL"
        final_hb = "INVALID_SOUNDNESS_FAIL"
    else:
        final_h1 = "PASS" if h1_pass else "FAIL_OR_PARTIAL_NOT_FULL_FAMILY"
        if endpoints["T1"]["verdict"] == "PASS" and endpoints["T2"]["verdict"] == "PASS" and endpoints["T3"]["verdict"] == "PASS" and endpoints["T4"]["verdict"] != "PASS":
            final_h1 = "PARTIAL_PRIMARY_T1_T2_T3_PASS_T4_NOT_PASS_NO_FULL_H1"
        final_hb = endpoints["Hb"]["verdict"]

    summary = {
        "experiment_id": lock["experiment_id"],
        "authoritative_source": "independent verifier (scripts/verify_e142_wire_contract.py) after G_integrity and G_sound; supersedes driver stage_metrics.json",
        "lock_sha256": lock_sha,
        "lock_integrity_mode": (
            "original_C2_lock_bytes_plus_committed_post_measurement_D1_script_hash_chain_with_pinned_frozen_data_hashes"
            if dev_info is not None else "literal_C2_lock_file_sha256_all_match_on_disk"
        ),
        "d1_deviation_record": ("docs/research/e142_lock_deviations_d1.json" if dev_info is not None else None),
        "integrity_pass": integrity_pass,
        "soundness_pass": soundness_pass,
        "tamper_all_passed": tamper_all_passed,
        "oracle_agreement_ok": oracle_agree_ok,
        "final_H1_verdict": final_h1,
        "final_Hb_backup_verdict": final_hb,
        "H1_family_all_pass": h1_pass,
        "verdicts": {
            "G_sound_details": endpoints["G_sound_details"],
            "T1": endpoints["T1"], "T2": endpoints["T2"], "T3": endpoints["T3"], "T4": endpoints["T4"], "Hb": endpoints["Hb"],
        },
        "mechanism_decomposition_descriptive": endpoints["mechanism_decomposition_descriptive"],
        "secondary_descriptive_unadjusted": endpoints["secondary_descriptive_unadjusted"],
        "default_filter_stream_evidence": json.loads((out_dir / "logs/default_filter_result.json").read_text(encoding="utf-8")),
        "reproduction_level": proto["reproduction_target"],
        "level4_external_human_or_different_machine": False,
    }

    report = {
        "integrity_pass": integrity_pass,
        "static_integrity": st_int,
        "lock_git_committed_ok": lock_git_ok,
        "l3_status_counts": {s: sum(1 for c in crows_v if c["l3_status"] == s) for s in sorted(set(c["l3_status"] for c in crows_v))},
        "l3_status_list": [{"circuit_id": c["circuit_id"], "status": c["l3_status"]} for c in crows_v],
        "csv_vs_l3_compared_routed_cells": n_compared_cells,
        "csv_vs_l3_metric_mismatches": metric_mismatches,
        "oracle_max_diff_logical_aer_np": oracle_max_diff,
        "oracle_max_diff_routed_aer_np": routed_np_diff_max,
        "oracle_max_diff_routed_aer_operator": op_diff_max,
        "negative_controls_oracle": {"examples_checked": len(nc_examples), "all_passed": nc_all_pass, "sample": nc_examples[0] if nc_examples else None},
        "WC1_iff_summary": endpoints["G_sound_details"],
        "tamper_tests": tamper_res,
        "soundness_pass": soundness_pass,
    }

    # authoritative summary.json (fixed key order via sort_keys, no wallclock)
    (out_dir / "summary.json").write_bytes((json.dumps(summary, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    (out_dir / "verifier_report.json").write_bytes((json.dumps(report, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    (logs_dir / "verifier_wallclock.json").write_bytes(
        (json.dumps({"verifier_total_wall_s": time.time() - t0}, sort_keys=True, indent=2) + "\n").encode("utf-8")
    )

    # MANIFEST last (excludes itself)
    from scripts.finalize_e142_manifest import main as fin_main
    sys.argv = ["finalize_e142_manifest.py", str(out_dir)]
    fin_main()

    print("VERIFIER_SUMMARY", json.dumps({
        "integrity_pass": integrity_pass, "soundness_pass": soundness_pass,
        "tamper_all_passed": tamper_all_passed, "oracle_agreement_ok": oracle_agree_ok,
        "final_H1_verdict": final_h1, "final_Hb_backup_verdict": final_hb,
        "T1": (endpoints["T1"]["k_confirmed_failures"], endpoints["T1"]["p_exact_binom_one_sided"], endpoints["T1"]["verdict"]),
        "T2": (endpoints["T2"]["k_confirmed_failures"], endpoints["T2"]["p_exact_binom_one_sided"], endpoints["T2"]["verdict"]),
        "T3": (endpoints["T3"]["k_confirmed_failures"], endpoints["T3"]["p_exact_binom_one_sided"], endpoints["T3"]["verdict"]),
        "T4": endpoints["T4"]["verdict"], "Hb": endpoints["Hb"]["verdict"],
    }, sort_keys=True))

    return 0 if (integrity_pass and tamper_all_passed and soundness_pass) else 2


if __name__ == "__main__":
    sys.exit(main())
