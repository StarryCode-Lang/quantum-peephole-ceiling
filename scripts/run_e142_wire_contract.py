"""E142 confirmatory driver: cross-tool wire-contract and pushdown experiment.

Measures raw observations only. Authoritative verdicts are produced ONLY by
scripts/verify_e142_wire_contract.py. Wallclock timings are written ONLY under logs/.

Modes:
  --lock <lock.json> --out <dir>             Normal confirmatory run (lock must be committed at HEAD).
  --dry-run --out <dir> --n-toy 3            Pre-lock smoke run on synthetic toy circuits (never touches locked pool).
  --stream-mode --out <dir>                  Child subprocess for default warning filter stream test.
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
import threading
import time
import warnings
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.quantum_info import Operator
from qiskit.transpiler import PassManager
from qiskit_aer import AerSimulator
from pytket.passes import FullPeepholeOptimise
from pytket.extensions.qiskit.tket_pass import TketPass

from src.wire_contract import (
    PushdownContract,
    SafeTketPass,
    pure_relabel_to_ref_order,
    qubit_labels,
    run_pytket_adapter,
)

NAM = ["h", "x", "rz", "cx"]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def topo_edges(kind: str, n: int) -> list[tuple[int, int]]:
    if kind == "line":
        return [(i, i + 1) for i in range(n - 1)]
    if kind == "hh":
        m = (n + 1) // 2
        if m <= 1:
            return [(i, i + 1) for i in range(n - 1)]
        edges = [(i, i + 1) for i in range(m - 1)]
        # one leaf per distinct chain host -> every node degree <= 3 (2 chain + 1 leaf)
        for leaf in range(m, n):
            host = leaf - m
            edges.append((min(host, leaf), max(host, leaf)))
        return sorted(set(edges))
    raise ValueError(kind)


_AER = None


def get_aer() -> AerSimulator:
    global _AER
    if _AER is None:
        _AER = AerSimulator(method="unitary", max_parallel_threads=1)
    return _AER


def clean_for_unitary(qc) -> QuantumCircuit:
    q = QuantumCircuit(name=qc.name)
    from qiskit import QuantumRegister
    for r in qc.qregs:
        q.add_register(QuantumRegister(r.size, r.name))
    q.global_phase = qc.global_phase
    for inst in qc.data:
        if inst.operation.name not in ("barrier", "delay"):
            q.append(inst.operation, [qc.find_bit(x).index for x in inst.qubits], [])
    q.save_unitary()
    return q


def aer_u(qc) -> np.ndarray:
    return np.asarray(get_aer().run(clean_for_unitary(qc)).result().get_unitary(), dtype=np.complex128)


def overlap_mats(Ua: np.ndarray, Ub: np.ndarray) -> float:
    d = Ub.shape[0]
    return float(abs(np.trace(Ua.conj().T @ Ub)) / d)


def process_circuit(item: dict) -> tuple[list[dict], dict, list[dict]]:
    cid = item["circuit_id"]
    qc_in = qasm2.load(item["qasm_path"], custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    n = qc_in.num_qubits
    d = 1 << n
    U_ref = aer_u(qc_in)
    walls: list[dict] = []
    rows: list[dict] = []

    def timed(label, fn):
        t0 = time.time()
        r = fn()
        walls.append({"circuit_id": cid, "stage": label, "wall_s": time.time() - t0})
        return r

    seeds = [0, 1, 2, 3, 4]
    topos = ["line", "hh"]

    def blank_routed(reason: str):
        out = []
        for t in topos:
            for s in seeds:
                for arm in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown"):
                    out.append({
                        "row_id": f"{cid}|{t}|s{s}|{arm}", "kind": "routed", "circuit_id": cid,
                        "topology": t, "seed": s, "arm": arm, "status": reason,
                        "twoq_cx": "", "total_gates": "", "depth": "", "non_native_count": "",
                        "ov": "", "uerr": "", "leak": "", "equiv_ok": "", "layout_bijective": "",
                        "input_sha256": item["input_sha256"], "pre_sha256": "",
                    })
        return out

    # 1. Official TketPass under warnings.simplefilter('always') recording
    try:
        def run_tp():
            with warnings.catch_warnings(record=True) as wlist:
                warnings.simplefilter("always")
                q = PassManager([TketPass(FullPeepholeOptimise())]).run(qc_in)
            return q, len(wlist)

        qc_tp, n_warn = timed("official_TketPass_FPO", run_tp)
        U_tp = aer_u(qc_tp)
        tp_ov_pos = overlap_mats(U_tp, U_ref)
        tp_al = pure_relabel_to_ref_order(qc_tp, qc_in.qregs)
        tp_ov_label = overlap_mats(aer_u(tp_al), U_ref)
        tp_qorder_same = int(qubit_labels(qc_tp) == qubit_labels(qc_in))
        tp_status = "OK"
        tp_cx = int(qc_tp.count_ops().get("cx", 0))
    except Exception as e:
        tp_ov_pos, tp_ov_label, tp_qorder_same, tp_status, tp_cx, n_warn = None, None, None, f"ERROR:{type(e).__name__}", None, -1
        walls.append({"circuit_id": cid, "stage": "official_TketPass_FPO_err", "wall_s": 0.0})

    # 2. SafeTketPass
    try:
        qc_safe = timed("SafeTketPass_FPO", lambda: PassManager([SafeTketPass(lambda: FullPeepholeOptimise())]).run(qc_in))
        safe_ov_pos = overlap_mats(aer_u(qc_safe), U_ref)
        safe_al = pure_relabel_to_ref_order(qc_safe, qc_in.qregs)
        safe_ov_label = overlap_mats(aer_u(safe_al), U_ref)
        safe_qorder_same = int(list(qc_safe.qubits) == list(qc_in.qubits) and qubit_labels(qc_safe) == qubit_labels(qc_in))
        safe_status = "OK"
        safe_cx = int(qc_safe.count_ops().get("cx", 0))
    except Exception as e:
        safe_ov_pos, safe_ov_label, safe_qorder_same, safe_status, safe_cx = None, None, None, f"ERROR:{type(e).__name__}", None

    # 3. Sound adapters on FPO(allow_swaps=True) and FPO(allow_swaps=False)
    q_mat, _, info_mat = timed(
        "adapter_matSWAP",
        lambda: run_pytket_adapter(qc_in, lambda: FullPeepholeOptimise(allow_swaps=True), mode="materialize_swaps_aligned"),
    )
    q_pre, contract, info_push = timed(
        "adapter_pushdown",
        lambda: run_pytket_adapter(qc_in, lambda: FullPeepholeOptimise(allow_swaps=True), mode="pushdown_explicit"),
    )
    q_ns, _, info_ns = timed(
        "adapter_noSwaps",
        lambda: run_pytket_adapter(qc_in, lambda: FullPeepholeOptimise(allow_swaps=False), mode="no_swaps_aligned"),
    )
    assert contract is not None

    # Logical equivalence checks of adapters via their contracts:
    mat_log_ov = overlap_mats(aer_u(q_mat), U_ref)
    ns_log_ov = overlap_mats(aer_u(q_ns), U_ref)
    # pushdown logical check with identity physical layout ip_pre=range(n), fp_pre=range(n)
    ip0 = list(range(n))
    fp0 = list(range(n))
    ip_c, fp_c = contract.composed_layout_pos(ip0, fp0, n_phys=n)
    u_pre_log = aer_u(q_pre)
    in_r0 = np.array([sum(((k >> i) & 1) << ip_c[i] for i in range(n)) for k in range(d)], dtype=np.int64)
    fin_r0 = np.array([sum(((k >> i) & 1) << fp_c[i] for i in range(n)) for k in range(d)], dtype=np.int64)
    push_log_ov = overlap_mats(u_pre_log[np.ix_(fin_r0, in_r0)], U_ref)
    push_extra_swaps = int(info_push["extra_explicit_swaps_inserted"])

    pre_qc = {"Qiskit_L3": qc_in, "matSWAP": q_mat, "noSwaps": q_ns, "pushdown": q_pre}
    pre_sha = {k: sha256_bytes(qasm2.dumps(v).replace("\r\n", "\n").encode("utf-8")) for k, v in pre_qc.items()}

    for tname in topos:
        edges = topo_edges(tname, n)
        be = GenericBackendV2(num_qubits=n, coupling_map=edges, basis_gates=NAM, seed=2026)
        for arm in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown"):
            qp = pre_qc[arm]
            for s in seeds:
                def route_one(qp=qp, be=be, s=s):
                    return transpile(qp, backend=be, optimization_level=3, seed_transpiler=s)
                cr = timed(f"route|{tname}|{arm}|s{s}", route_one)
                ops = cr.count_ops()
                cx_cnt = int(ops.get("cx", 0))
                tot_g = int(sum(v for k, v in ops.items() if k not in ("barrier", "delay")))
                non_nat = int(sum(v for k, v in ops.items() if k not in NAM and k not in ("barrier", "delay")))
                depth = int(cr.depth())
                lay = cr.layout
                ip_pre = [int(x) for x in list(lay.initial_index_layout(filter_ancillas=True))]
                fp_pre = [int(x) for x in list(lay.final_index_layout(filter_ancillas=True))]
                lay_len_ok = len(ip_pre) >= n and len(fp_pre) >= n
                ip_pre_n = ip_pre[:n]
                fp_pre_n = fp_pre[:n]
                layout_bij = int(sorted(ip_pre_n) == list(range(n)) and sorted(fp_pre_n) == list(range(n)))

                if arm == "pushdown":
                    ip_lab, fp_lab = contract.composed_layout_pos(ip_pre_n, fp_pre_n, n_phys=n) if lay_len_ok else (ip_pre_n, fp_pre_n)
                else:
                    ip_lab, fp_lab = ip_pre_n, fp_pre_n

                u_r = aer_u(cr)
                n_phys = cr.num_qubits
                in_rows = np.array([sum(((k >> i) & 1) << ip_lab[i] for i in range(n)) for k in range(d)], dtype=np.int64)
                fin_rows = np.array([sum(((k >> i) & 1) << fp_lab[i] for i in range(n)) for k in range(d)], dtype=np.int64)
                sub = u_r[np.ix_(fin_rows, in_rows)]
                ov = overlap_mats(sub, U_ref)
                uerr = float(np.max(np.abs(sub.conj().T @ sub - np.eye(d))))
                if n_phys > n:
                    mask = np.ones(1 << n_phys, dtype=bool)
                    mask[fin_rows] = False
                    leak = float(np.max(np.abs(u_r[mask][:, in_rows]))) if mask.any() else 0.0
                else:
                    leak = 0.0
                equiv_ok = int(ov >= 1.0 - 1e-8 and uerr <= 1e-8 and leak <= 1e-8 and non_nat == 0 and layout_bij == 1)
                st = "OK_EQUIV" if equiv_ok == 1 else "FAIL_EQUIV"
                rows.append({
                    "row_id": f"{cid}|{tname}|s{s}|{arm}", "kind": "routed", "circuit_id": cid,
                    "topology": tname, "seed": s, "arm": arm, "status": st,
                    "twoq_cx": cx_cnt, "total_gates": tot_g, "depth": depth, "non_native_count": non_nat,
                    "ov": round(ov, 12), "uerr": round(uerr, 12), "leak": round(leak, 12),
                    "equiv_ok": equiv_ok, "layout_bijective": layout_bij,
                    "input_sha256": item["input_sha256"], "pre_sha256": pre_sha[arm],
                })

    crow = {
        "circuit_id": cid,
        "origin_tag": item.get("origin_tag", ""),
        "fingerprint": item.get("fingerprint", ""),
        "n": n,
        "n_qregs": int(len(qc_in.qregs)),
        "representation": item.get("representation", ""),
        "cx_nam_input": int(qc_in.count_ops().get("cx", 0)),
        "circuit_status": "OK",
        "tp_status": tp_status,
        "tp_ov_pos": round(tp_ov_pos, 12) if tp_ov_pos is not None else "",
        "tp_ov_label": round(tp_ov_label, 12) if tp_ov_label is not None else "",
        "tp_qorder_same": tp_qorder_same if tp_qorder_same is not None else "",
        "tp_n_warn_always": n_warn,
        "tp_cx": tp_cx if tp_cx is not None else "",
        "safe_status": safe_status,
        "safe_ov_pos": round(safe_ov_pos, 12) if safe_ov_pos is not None else "",
        "safe_ov_label": round(safe_ov_label, 12) if safe_ov_label is not None else "",
        "safe_qorder_same": safe_qorder_same if safe_qorder_same is not None else "",
        "safe_cx": safe_cx if safe_cx is not None else "",
        "mat_log_ov": round(mat_log_ov, 12),
        "nosw_log_ov": round(ns_log_ov, 12),
        "push_log_ov": round(push_log_ov, 12),
        "push_extra_swaps": push_extra_swaps,
        "mat_extra_swaps": int(info_mat["extra_explicit_swaps_inserted"]),
        "ns_extra_swaps": int(info_ns["extra_explicit_swaps_inserted"]),
        "fpo_has_imp": int(bool(info_push["has_implicit_after_pass"])),
    }
    return rows, crow, walls


def _worker_loop(task_q, res_q):
    while True:
        try:
            item = task_q.get()
        except Exception:
            break
        if item is None:
            break
        try:
            r = process_circuit(item)
            res_q.put(("__OK__", r))
        except Exception as e:
            import traceback
            res_q.put(("__OK__", ("__EXC__", f"{type(e).__name__}: {e}", traceback.format_exc())))


class _W:
    def __init__(self, ctx):
        self.ctx = ctx
        self.proc = None
        self.task_q = None
        self.res_q = None
        self._spawn()

    def _spawn(self):
        self.task_q = self.ctx.Queue()
        self.res_q = self.ctx.Queue()
        self.proc = self.ctx.Process(target=_worker_loop, args=(self.task_q, self.res_q), daemon=True)
        self.proc.start()

    def run(self, item, timeout):
        self.task_q.put(item)
        try:
            _, payload = self.res_q.get(timeout=timeout)
            return payload
        except queue.Empty:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc.join(timeout=5)
            if self.proc.is_alive():
                try:
                    self.proc.kill()
                    self.proc.join(timeout=5)
                except Exception:
                    pass
            self._spawn()
            return ("__TIMEOUT__", item["circuit_id"])

    def close(self):
        try:
            if self.proc is not None and self.proc.is_alive():
                self.proc.terminate()
                self.proc.join(timeout=3)
        except Exception:
            pass


def run_stream_child(out_dir: pathlib.Path) -> int:
    """Run in a FRESH Python subprocess under untouched default warning filters."""
    import json as _json
    # Do NOT touch warnings module filters/registry here!
    cs = out_dir / "circuit_status.csv"
    with cs.open("r", encoding="utf-8", newline="") as f:
        crows = [r for r in csv.DictReader(f) if r["circuit_status"] == "OK"]
    crows.sort(key=lambda r: r["circuit_id"])
    n_run = 0
    n_lab_bad = 0
    n_pos_bad = 0
    for r in crows:
        # load locked qasm by circuit_id from provenance via qasm_path recorded in lock if present
        pass
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lock", default="docs/research/prereg_e142_lock.json")
    ap.add_argument("--out", default="runs/e142_wire_contract")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--n-toy", type=int, default=3)
    ap.add_argument("--stream-child", action="store_true")
    ap.add_argument("--qasm-map", default="")
    args = ap.parse_args()

    out_dir = (ROOT / args.out).resolve()
    if args.stream_child:
        # runs in fresh subprocess under default warning filters (never touches warnings.filters)
        qmap = json.loads(pathlib.Path(args.qasm_map).read_text(encoding="utf-8"))
        n_run = n_lab_bad = n_pos_bad = 0
        for cid in sorted(qmap.keys()):
            qc_in = qasm2.load(qmap[cid], custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
            out = PassManager([TketPass(FullPeepholeOptimise())]).run(qc_in)
            u0 = aer_u(qc_in)
            up = aer_u(out)
            ov_pos = overlap_mats(up, u0)
            al = pure_relabel_to_ref_order(out, qc_in.qregs)
            ov_lab = overlap_mats(aer_u(al), u0)
            n_run += 1
            if ov_lab < 1 - 1e-8:
                n_lab_bad += 1
            if ov_pos < 1 - 1e-8:
                n_pos_bad += 1
        print("STREAM_JSON=" + json.dumps({"n_run": n_run, "n_label_non_equiv": n_lab_bad, "n_pos_non_equiv": n_pos_bad}, sort_keys=True))
        return

    logs_dir = out_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = (logs_dir / "run.log").open("a", encoding="utf-8")

    def log(msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        log_file.write(f"[{stamp}] {msg}\n")
        log_file.flush()
        print(f"[{stamp}] {msg}", flush=True)

    t_start = time.time()
    lock_path = (ROOT / args.lock).resolve()
    head_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()

    if not args.dry_run:
        lock_bytes = lock_path.read_bytes()
        lock = json.loads(lock_bytes.decode("utf-8"))
        lock_sha = sha256_bytes(lock_bytes)
        committed_lock = subprocess.check_output(["git", "show", f"{head_commit}:{args.lock}"], cwd=ROOT)
        assert sha256_bytes(committed_lock) == lock_sha, "lock file on disk differs from committed lock at HEAD!"
        for rel, h in lock["file_sha256"].items():
            assert sha256_file(ROOT / rel) == h, f"locked file hash mismatch: {rel}"
        items = []
        for c in lock["circuits"]:
            qp = str((ROOT / c["qasm_path"]).resolve())
            items.append({
                "circuit_id": c["circuit_id"], "qasm_path": qp,
                "input_sha256": lock["file_sha256"][c["qasm_path"]],
                "fingerprint": c["fingerprint"], "origin_tag": c["origin_tag"], "representation": c["representation"],
            })
        timeout_s = lock["protocol"]["budgets"]["circuit_timeout_s_driver"]
        n_workers = lock["protocol"]["budgets"]["workers_driver"]
        (out_dir / "lock_anchor.json").write_bytes(
            (json.dumps({"lock_sha256": lock_sha, "lock_path": args.lock, "lock_commit_head": head_commit, "code_commit_C1": lock["commit_C1"]}, indent=2, sort_keys=True) + "\n").encode()
        )
    else:
        from qiskit import QuantumRegister
        assert out_dir != (ROOT / "runs/e142_wire_contract").resolve(), "dry-run must not write to real experiment dir!"
        lock_sha = "DRY_RUN_NO_LOCK"
        items = []
        for i in range(args.n_toy):
            r = QuantumRegister(2, "za")
            a = QuantumRegister(2, "ab")
            q = QuantumCircuit(r, a, name=f"toy{i}")
            q.h(0)
            q.cx(0, 2)
            q.cx(2, 1)
            q.rz(0.3 + 0.2 * i, 1)
            q.cx(3, 2)
            q.cx(1, 3)
            fp = out_dir / f"toy_{i}.qasm"
            out_dir.mkdir(parents=True, exist_ok=True)
            fp.write_bytes(qasm2.dumps(q).replace("\r\n", "\n").encode("utf-8"))
            items.append({"circuit_id": f"t{i}", "qasm_path": str(fp.resolve()), "input_sha256": sha256_bytes(fp.read_bytes()), "fingerprint": f"toyfp{i}", "origin_tag": f"toy{i}", "representation": "multi_split"})
        timeout_s = 60
        n_workers = 2
        (out_dir / "lock_anchor.json").write_bytes((json.dumps({"lock_sha256": lock_sha, "head_commit": head_commit}) + "\n").encode())

    # frozen protocol copy
    fp_dir = out_dir / "frozen_protocol"
    fp_dir.mkdir(parents=True, exist_ok=True)
    if not args.dry_run:
        (fp_dir / "prereg_e142_wire_contract.md").write_bytes(lock_path and (ROOT / lock["prereg_path"]).read_bytes())
        (fp_dir / "prereg_e142_lock.json").write_bytes(lock_path.read_bytes())
        (out_dir / "protocol.json").write_bytes((json.dumps(lock["protocol"], sort_keys=True, indent=2) + "\n").encode())
    else:
        (out_dir / "protocol.json").write_bytes(b'{"dry_run": true}\n')

    # source hashes & snapshots
    src_files = ["scripts/run_e142_wire_contract.py", "scripts/verify_e142_wire_contract.py", "src/wire_contract.py"]
    src_hashes = {}
    snap_dir = out_dir / "scripts_snapshot"
    snap_dir.mkdir(parents=True, exist_ok=True)
    for rel in src_files:
        b = (ROOT / rel).read_bytes()
        src_hashes[rel] = sha256_bytes(b)
        (snap_dir / pathlib.Path(rel).name).write_bytes(b)
    (out_dir / "source_hashes.json").write_bytes(
        (json.dumps({"commit": head_commit, "sha256": src_hashes, "dry_run": args.dry_run}, sort_keys=True, indent=2) + "\n").encode()
    )

    log(f"E142 driver start: n_items={len(items)}, workers={n_workers}, per_circuit_timeout_s={timeout_s}, commit={head_commit}, dry_run={args.dry_run}")

    ctx = mp.get_context("spawn")
    workers = [_W(ctx) for _ in range(n_workers)]
    work_q = queue.Queue()
    for it in items:
        work_q.put(it)
    results_by_cid: dict[str, tuple] = {}
    lock_res = threading.Lock()

    def thread_body(wid: int) -> None:
        wh = workers[wid]
        while True:
            try:
                it = work_q.get_nowait()
            except queue.Empty:
                return
            cid = it["circuit_id"]
            res = wh.run(it, timeout_s)
            with lock_res:
                results_by_cid[cid] = res
                log(f"completed {cid}: tag={type(res[0]).__name__ if isinstance(res, tuple) else type(res).__name__}")

    threads = [threading.Thread(target=thread_body, args=(w,)) for w in range(n_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for w in workers:
        w.close()

    all_routed: list[dict] = []
    all_circ: list[dict] = []
    all_walls: list[dict] = []
    expected_row_ids = set()
    for it in items:
        cid = it["circuit_id"]
        for t in ("line", "hh"):
            for s in (0, 1, 2, 3, 4):
                for arm in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown"):
                    expected_row_ids.add(f"{cid}|{t}|s{s}|{arm}")
        res = results_by_cid.get(cid)
        if res is None or (isinstance(res, tuple) and res[0] == "__TIMEOUT__"):
            status = "TIMEOUT"
        elif isinstance(res, tuple) and res[0] == "__EXC__":
            status = f"ERROR:{res[1]}"
        else:
            rrows, crow, walls = res
            all_routed.extend(rrows)
            all_circ.append(crow)
            all_walls.extend(walls)
            continue
        # timeout or error circuit: explicit placeholder rows and circuit status row
        for t in ("line", "hh"):
            for s in (0, 1, 2, 3, 4):
                for arm in ("Qiskit_L3", "matSWAP", "noSwaps", "pushdown"):
                    all_routed.append({
                        "row_id": f"{cid}|{t}|s{s}|{arm}", "kind": "routed", "circuit_id": cid,
                        "topology": t, "seed": s, "arm": arm, "status": status,
                        "twoq_cx": "", "total_gates": "", "depth": "", "non_native_count": "",
                        "ov": "", "uerr": "", "leak": "", "equiv_ok": "", "layout_bijective": "",
                        "input_sha256": it["input_sha256"], "pre_sha256": "",
                    })
        cr_blank = {k: "" for k in [
            "origin_tag", "fingerprint", "n", "n_qregs", "representation", "cx_nam_input",
            "tp_status", "tp_ov_pos", "tp_ov_label", "tp_qorder_same", "tp_n_warn_always", "tp_cx",
            "safe_status", "safe_ov_pos", "safe_ov_label", "safe_qorder_same", "safe_cx",
            "mat_log_ov", "nosw_log_ov", "push_log_ov", "push_extra_swaps", "mat_extra_swaps", "ns_extra_swaps", "fpo_has_imp",
        ]}
        cr_blank.update({
            "circuit_id": cid, "origin_tag": it["origin_tag"], "fingerprint": it["fingerprint"],
            "representation": it["representation"], "circuit_status": status,
        })
        # fill static n/n_qregs/cx from input QASM without running passes (for stratum reporting)
        q_in_static = qasm2.load(it["qasm_path"], custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        cr_blank["n"] = q_in_static.num_qubits
        cr_blank["n_qregs"] = len(q_in_static.qregs)
        cr_blank["cx_nam_input"] = int(q_in_static.count_ops().get("cx", 0))
        all_circ.append(cr_blank)

    all_routed.sort(key=lambda r: (r["circuit_id"], r["topology"], r["seed"], r["arm"]))
    all_circ.sort(key=lambda r: r["circuit_id"])
    assert len(all_routed) == len(expected_row_ids) == 40 * len(items), f"row count mismatch {len(all_routed)} vs {len(expected_row_ids)}"
    assert {r["row_id"] for r in all_routed} == expected_row_ids

    routed_fields = [
        "row_id", "kind", "circuit_id", "topology", "seed", "arm", "status",
        "twoq_cx", "total_gates", "depth", "non_native_count", "ov", "uerr", "leak",
        "equiv_ok", "layout_bijective", "input_sha256", "pre_sha256",
    ]
    circ_fields = [
        "circuit_id", "origin_tag", "fingerprint", "n", "n_qregs", "representation", "cx_nam_input",
        "circuit_status", "tp_status", "tp_ov_pos", "tp_ov_label", "tp_qorder_same", "tp_n_warn_always", "tp_cx",
        "safe_status", "safe_ov_pos", "safe_ov_label", "safe_qorder_same", "safe_cx",
        "mat_log_ov", "nosw_log_ov", "push_log_ov", "push_extra_swaps", "mat_extra_swaps", "ns_extra_swaps", "fpo_has_imp",
    ]
    with (out_dir / "raw_rows.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=routed_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(all_routed)
    with (out_dir / "circuit_status.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=circ_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(all_circ)

    # default warning filter stream test in fresh subprocess on OK circuits
    qmap = {r["circuit_id"]: next(it["qasm_path"] for it in items if it["circuit_id"] == r["circuit_id"]) for r in all_circ if r["circuit_status"] == "OK"}
    qmap_path = logs_dir / "stream_qasm_map.json"
    qmap_path.write_text(json.dumps(qmap, sort_keys=True), encoding="utf-8")
    log(f"running default-filter stream test on {len(qmap)} OK circuits in fresh subprocess (no -W flags)...")
    t_s = time.time()
    env_clean = dict(os.environ)
    env_clean.pop("PYTHONWARNINGS", None)
    proc = subprocess.run(
        [sys.executable, "-u", str(ROOT / "scripts/run_e142_wire_contract.py"), "--stream-child", "--qasm-map", str(qmap_path)],
        capture_output=True, text=True, env=env_clean, cwd=str(ROOT), timeout=600,
    )
    stderr_text = proc.stderr
    (logs_dir / "default_filter_stderr.log").write_bytes(stderr_text.encode("utf-8"))
    stream_json = None
    for line in proc.stdout.splitlines():
        if line.startswith("STREAM_JSON="):
            stream_json = json.loads(line[len("STREAM_JSON="):])
    stream_summary = {
        "child_returncode": proc.returncode,
        "UserWarning_blocks_in_stderr": stderr_text.count("UserWarning:"),
        "stream_metrics": stream_json,
    }
    (logs_dir / "default_filter_result.json").write_bytes((json.dumps(stream_summary, sort_keys=True, indent=2) + "\n").encode())
    all_walls.append({"circuit_id": "__stream__", "stage": "default_filter_stream_subprocess", "wall_s": time.time() - t_s})

    # Driver stage metrics ONLY (authoritative verdict in verifier summary.json)
    ok_circ = [r for r in all_circ if r["circuit_status"] == "OK"]
    stage = {
        "stage_label": "DRIVER_STAGE_METRICS_NOT_VERDICT",
        "n_circuits_planned": len(items),
        "circuit_status_counts": dict(sorted(Counter(r["circuit_status"] for r in all_circ).items())),
        "routed_row_status_counts": dict(sorted(Counter(r["status"] for r in all_routed).items())),
        "stage_observations": {
            "n_ok_circ": len(ok_circ),
            "n_tp_label_non_equiv_among_ok": sum(1 for r in ok_circ if float(r["tp_ov_label"]) < 1 - 1e-8) if ok_circ else 0,
            "n_tp_pos_non_equiv_among_ok": sum(1 for r in ok_circ if float(r["tp_ov_pos"]) < 1 - 1e-8) if ok_circ else 0,
        },
        "lock_sha256": lock_sha,
        "commit": head_commit,
        "dry_run": args.dry_run,
    }
    (out_dir / "stage_metrics.json").write_bytes((json.dumps(stage, sort_keys=True, indent=2) + "\n").encode())
    total_wall = time.time() - t_start
    (logs_dir / "wallclock.json").write_bytes(
        (json.dumps({"driver_total_wall_s": total_wall, "per_call": all_walls}, sort_keys=True, indent=2) + "\n").encode()
    )
    log(f"driver done in {total_wall:.1f}s; status counts = {stage['circuit_status_counts']}; default filter warnings = {stream_summary['UserWarning_blocks_in_stderr']}")

    # initial MANIFEST (verifier regenerates at very end)
    from scripts.finalize_e142_manifest import main as fin_main
    sys.argv = ["finalize_e142_manifest.py", str(out_dir)]
    fin_main()


def sha256_file(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


if __name__ == "__main__":
    main()
