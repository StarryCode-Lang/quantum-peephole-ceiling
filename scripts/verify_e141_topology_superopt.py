"""Independent verifier for E141 (R34). Does not import the driver module.

Checks:
1. Lock anchor, lock SHA-256, locked commit ancestry, locked source file SHA-256 and input data SHA-256.
2. Raw CSV <-> gate-list consistency on 100% of rows (independent circuit reconstruction, metric recomputation, SHA-256).
3. Independent unitary equivalence on 100% of rows using Qiskit Operator built from original pinned data/*.qasm inputs
   (global phase contract ~= via |Tr(U_out^dag U_in)|/d and zero ancilla leakage + layout self-consistency).
4. Level-3 original-input re-computation on primary arms (tzap O1/O3 pre hashes; Qiskit L3, tzap O1/O3 and pytket FPO
   full routing from original QASM on all 19 circuits, 3 topologies, 5 seeds -> metric and layout exact match).
5. Independent CSV re-aggregation + bootstrap (own implementation) matching summary.json endpoints and verdicts.
6. Negative-control tamper tests on temporary corrupted copies (5 static bundle tampers + 1 unitary oracle tamper).
Writes verifier_report.json (deterministic, no wall-clock); wall-clock goes only to logs/verifier_wallclock.json.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]
NAM_BASIS = ["h", "x", "rz", "cx"]
IBM_BASIS = ["cx", "rz", "sx", "x"]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


def make_circuit(n_qubits: int, gates: list[list[Any]]) -> QuantumCircuit:
    qc = QuantumCircuit(int(n_qubits))
    for item in gates:
        name = item[0]
        qs = [int(x) for x in item[1]]
        ps = [float(x) for x in item[2]]
        if name == "u":
            qc.u(ps[0], ps[1], ps[2], *qs)
        elif name in ("u1", "p"):
            qc.p(ps[0], *qs)
        elif name == "u2":
            qc.u(ps[0] if False else math.pi / 2, ps[0], ps[1], *qs)
        else:
            op_method = getattr(qc, name)
            if ps:
                op_method(*ps, *qs)
            else:
                op_method(*qs)
    return qc


def canonical_payload(n_qubits: int, gates: list[list[Any]]) -> str:
    clean = []
    for name, qs, ps in gates:
        if name in ("barrier", "delay"):
            continue
        clean.append([name, [int(q) for q in qs], [float(p) for p in ps]])
    return json.dumps([int(n_qubits), clean], sort_keys=True, separators=(",", ":"))


def qc_sha(qc: QuantumCircuit) -> str:
    g = [[ins.operation.name, [int(qc.find_bit(q).index) for q in ins.qubits], [float(p) for p in ins.operation.params]]
         for ins in qc.data if ins.operation.name not in ("barrier", "delay")]
    return sha256_bytes(canonical_payload(qc.num_qubits, g).encode("utf-8"))


def qc_metrics_from_gates(n_qubits: int, gates: list[list[Any]]) -> dict[str, int]:
    qc = make_circuit(n_qubits, gates)
    ops = qc.count_ops()
    twoq = sum(v for k, v in ops.items() if k in ("cx", "cz", "ecr"))
    return {"twoq": int(twoq), "cx": int(ops.get("cx", 0)), "total": int(sum(ops.values())), "depth": int(qc.depth())}


def equiv_check_one_row(u_in_np: np.ndarray, n_in: int, rec: dict[str, Any], ip: list[int], fp: list[int]) -> tuple[int, float, float]:
    qc = make_circuit(int(rec["num_qubits"]), rec["gates"])
    u = np.asarray(Operator(qc).data, dtype=np.complex128)
    d = 1 << n_in
    in_rows = np.array([sum(((k >> i) & 1) << ip[i] for i in range(n_in)) for k in range(d)], dtype=np.int64)
    fin_rows = np.array([sum(((k >> i) & 1) << fp[i] for i in range(n_in)) for k in range(d)], dtype=np.int64)
    sub = u[np.ix_(fin_rows, in_rows)]
    mask = np.ones(1 << int(rec["num_qubits"]), dtype=bool)
    mask[fin_rows] = False
    leak = float(np.max(np.abs(u[mask][:, in_rows]))) if mask.any() else 0.0
    ov = float(abs(np.trace(sub.conj().T @ u_in_np)) / d)
    uerr = float(np.max(np.abs(sub.conj().T @ sub - np.eye(d))))
    ok = int(ov >= 1.0 - 1e-8 and leak <= 1e-8 and uerr <= 1e-8)
    return ok, ov, max(leak, uerr)


def _worker_equiv_batch(task: tuple[Any, ...]) -> list[tuple[str, int, float, float]]:
    rel, u_in_list, n_in, items = task
    u_in = np.array(u_in_list, dtype=np.complex128)
    res = []
    for row_id, rec, ip, fp in items:
        ok, ov, err = equiv_check_one_row(u_in, n_in, rec, ip, fp)
        res.append((row_id, ok, ov, err))
    return res


def _worker_rerun_primary(task: tuple[Any, ...]) -> list[dict[str, Any]]:
    rel, tname, edges, seeds, arms = task
    # imports confined to re-run worker (separate process from pure Operator tasks if pool reused sequentially)
    import tzap
    import pytket.passes as tpasses
    from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit
    from qiskit.providers.fake_provider import GenericBackendV2

    raw = qasm2.load(str(ROOT / "data" / rel), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    qc0 = transpile(raw, basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
    pre = {"Qiskit_L3": qc0}
    if "tzapO1_then_R" in arms or "tzapO3_then_R" in arms:
        o1 = qasm2.loads(tzap.optimize_qasm(qasm2.dumps(qc0), level="O1", parallel=False).qasm, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        o3 = qasm2.loads(tzap.optimize_qasm(qasm2.dumps(qc0), level="O3", parallel=False).qasm, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        pre["tzapO1_then_R"] = o1
        pre["tzapO3_then_R"] = o3
    if "pytketFPO_then_R" in arms:
        tk = qiskit_to_tk(qc0)
        tpasses.FullPeepholeOptimise(allow_swaps=True).apply(tk)
        tk.replace_implicit_wire_swaps()
        pre["pytketFPO_then_R"] = tk_to_qiskit(tk)

    be = GenericBackendV2(num_qubits=8, coupling_map=edges, basis_gates=IBM_BASIS, seed=42)
    und = {tuple(sorted(e)) for e in edges}
    out = []
    for seed in seeds:
        for a in arms:
            qcin = pre[a]
            c = transpile(qcin, backend=be, optimization_level=3, seed_transpiler=int(seed))
            lay = c.layout
            n = qc0.num_qubits
            ip = [int(x) for x in list(lay.initial_index_layout(filter_ancillas=True))[:n]]
            fp = [int(x) for x in list(lay.final_index_layout(filter_ancillas=True))[:n]]
            vc = c.count_ops()
            non_nat = sum(1 for ins in c.data if ins.operation.name in ("cx", "cz", "ecr") and tuple(sorted(c.find_bit(q).index for q in ins.qubits)) not in und)
            out.append({
                "key": [rel, tname, int(seed), a],
                "twoq": int(sum(v for k, v in vc.items() if k in ("cx", "cz", "ecr"))),
                "cx": int(vc.get("cx", 0)), "total": int(sum(vc.values())), "depth": int(c.depth()),
                "init_phys": ip, "fin_phys": fp, "non_native_2q": int(non_nat),
            })
    # Also return pre O1/O3 hashes computed from original input
    pre_hashes = {}
    for k, q in pre.items():
        pre_hashes[k] = qc_sha(q)
    return [{"rel": rel, "topo": tname, "pre_hashes": pre_hashes, "rows": out}]


def check_lock_integrity(out_dir: Path, root: Path) -> list[str]:
    errs = []
    lock_path = root / "docs" / "research" / "prereg_e141_lock.json"
    anchor_path = out_dir / "lock_anchor.json"
    if not lock_path.exists() or not anchor_path.exists():
        return ["lock or lock_anchor missing"]
    lock_b = lock_path.read_bytes()
    lsha = sha256_bytes(lock_b)
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
    if anchor.get("lock_sha256") != lsha:
        errs.append("lock_anchor lock_sha256 mismatch")
    lock = json.loads(lock_b.decode("utf-8"))
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        anc = subprocess.run(["git", "merge-base", "--is-ancestor", lock["locked_commit"], head], cwd=root).returncode
        if anc != 0:
            errs.append("locked_commit is not ancestor of HEAD")
    except Exception as e:
        errs.append(f"git check failed: {e}")
    dev_map: dict[str, str] = {}
    dev_rel = "docs/research/e141_lock_deviations.json"
    if (root / dev_rel).exists():
        clean_dev = subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", dev_rel], cwd=root, capture_output=True)
        if clean_dev.returncode != 0:
            errs.append("deviation manifest has uncommitted changes")
        dm = json.loads((root / dev_rel).read_text(encoding="utf-8"))
        if dm.get("base_lock_sha256") != lsha:
            errs.append("deviation manifest base_lock_sha256 mismatch")
        for item in dm.get("deviations", []):
            if item["path"].startswith("docs/research/prereg_"):
                errs.append(f"protocol document deviation not allowed: {item['path']}")
            dev_map[item["path"]] = item["revised_sha256"]
            if item["locked_sha256"] != lock["file_sha256"].get(item["path"]):
                errs.append(f"deviation old hash mismatch: {item['path']}")
    for rel, h in lock["file_sha256"].items():
        if sha256_file(root / rel) != dev_map.get(rel, h):
            errs.append(f"locked file sha mismatch: {rel}")
    for rel, h in lock["data_sha256"].items():
        if sha256_file(root / rel) != h:
            errs.append(f"pinned input data sha mismatch: {rel}")
    return errs


def static_bundle_checks(out_dir: Path, root: Path) -> tuple[list[str], dict[str, Any]]:
    errs: list[str] = []
    info = {}
    lock_errs = check_lock_integrity(out_dir, root)
    errs.extend(lock_errs)
    try:
        summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
        with (out_dir / "raw_rows.csv").open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        pool = {}
        with (out_dir / "raw_circuits.jsonl").open("r", encoding="utf-8") as fh:
            for line in fh:
                rec = json.loads(line)
                pool[rec["sha256"]] = rec
    except Exception as e:
        return [f"failed loading bundle: {e}"], {}

    rids = [r["row_id"] for r in rows]
    if len(rids) != len(set(rids)):
        errs.append("duplicate row_id in raw_rows.csv")

    lock = json.loads((root / "docs" / "research" / "prereg_e141_lock.json").read_text(encoding="utf-8"))
    protocol = lock["protocol"]
    n_c = len(protocol["all_circuits"])
    n_logical_pre = 1 + len(protocol["tzap_specs"]) + 2
    exp_routed = n_c * len(protocol["topologies"]) * len(protocol["routing_seeds"]) * 8
    exp_total = exp_routed + n_c * n_logical_pre
    info["row_counts"] = {"actual": len(rows), "expected_total": exp_total, "expected_routed": exp_routed}
    if len(rows) != exp_total:
        errs.append(f"row count mismatch {len(rows)} != {exp_total}")

    # Per-row metric & hash verification from gate lists (100% of rows)
    mismatches = 0
    for r in rows:
        csha = r["circuit_sha256"]
        if csha not in pool:
            mismatches += 1
            continue
        rec = pool[csha]
        m = qc_metrics_from_gates(int(rec["num_qubits"]), rec["gates"])
        g_clean = rec["gates"]
        sha_check = sha256_bytes(canonical_payload(int(rec["num_qubits"]), g_clean).encode("utf-8"))
        sha_ok = (sha_check == csha)
        ok_r = (
            sha_ok and r["status"] == "OK"
            and int(r["twoq"]) == m["twoq"] and int(r["cx"]) == m["cx"]
            and int(r["total"]) == m["total"] and int(r["depth"]) == m["depth"]
            and (r["kind"] != "routed" or (int(r["non_native_2q"]) == 0 and int(r["layout_consistent"]) == 1))
        )
        if r["kind"] == "routed":
            und_cmap = {tuple(sorted(e)) for e in protocol["topology_edges"][r["topo"]]}
            nn_calc = 0
            for name, qs, ps in g_clean:
                if name in ("cx", "cz", "ecr") and tuple(sorted(qs)) not in und_cmap:
                    nn_calc += 1
            if nn_calc != int(r["non_native_2q"]) or nn_calc != 0:
                ok_r = False
        if not ok_r:
            mismatches += 1
    info["row_static_mismatches"] = mismatches
    if mismatches > 0:
        errs.append(f"static row metric/hash mismatch count={mismatches}")

    if summary.get("lock_sha256") is not None and summary["lock_sha256"] != sha256_file(root / "docs" / "research" / "prereg_e141_lock.json"):
        errs.append("summary lock_sha256 mismatch")

    info["summary_P1_point"] = summary.get("endpoints_bonferroni", {}).get("P1", {}).get("point")
    info["summary_H_main_verdict"] = summary.get("H_main_verdict")
    return errs, info


def independent_endpoints(protocol: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, str]]:
    # Own independent implementation from CSV values
    table: dict[tuple[str, str, str], list[int]] = {}
    for r in rows:
        if r["kind"] == "routed" and r["status"] == "OK":
            table.setdefault((r["topo"], r["circuit"], r["arm"]), []).append(int(r["twoq"]))

    def ym(t: str, c: str, a: str) -> float:
        v = table[(t, c, a)]
        if len(v) != len(protocol["routing_seeds"]):
            raise ValueError(f"seed count mismatch for {(t, c, a)}: {len(v)}")
        return sum(v) / float(len(v))

    cs_all = sorted({r["circuit"] for r in rows})
    hfrag = list(protocol["slices"]["H_frag"])
    lfrag = list(protocol["slices"]["L_frag"])
    rng = np.random.default_rng(int(protocol["bootstrap"]["seed"]))
    B = int(protocol["bootstrap"]["draws"])
    q_lo = float(protocol["bootstrap"]["q_lo"])
    q_hi = float(protocol["bootstrap"]["q_hi"])

    jobs = [
        ("P1", "line8", "tzapO3_then_R", "tzapO1_then_R", hfrag),
        ("P2", "line8", "tzapO3_then_R", "tzapO1_then_R", lfrag),
        ("P3", "hh8", "tzapO3_then_R", "tzapO1_then_R", hfrag),
        ("P4", "hh8", "tzapO3_then_R", "tzapO1_then_R", lfrag),
        ("Hb", "line8", "tzapO3_then_R", "pytketFPO_then_R", cs_all),
    ]
    pts = {}
    cis = {}
    verd = {}
    for key, t, am, ab, cs in jobs:
        d = [ym(t, c, am) - ym(t, c, ab) for c in cs]
        n = len(d)
        arr = np.array(d, dtype=float)
        idx = rng.integers(0, n, size=(B, n))
        bm = arr[idx].mean(axis=1)
        lo = float(np.quantile(bm, q_lo))
        hi = float(np.quantile(bm, q_hi))
        loco_min = min(sum(d[:i] + d[i + 1:]) / (n - 1) for i in range(n))
        pts[key] = float(sum(d) / n)
        cis[key] = [lo, hi]
        if key in ("P1", "P3", "Hb"):
            v = "PASS" if (lo > 0 and loco_min > 0) else ("FALSIFIED" if hi <= 0 else "INCONCLUSIVE")
        else:
            v = "PASS" if (lo >= -2.5 and hi <= 2.5) else ("FALSIFIED" if (hi < -2.5 or lo > 2.5) else "INCONCLUSIVE")
        verd[key] = v
    hmain = "SUPPORTED" if all(verd[k] == "PASS" for k in ("P1", "P2", "P3", "P4")) else ("FALSIFIED" if any(verd[k] == "FALSIFIED" for k in ("P1", "P2", "P3", "P4")) else "INCONCLUSIVE")
    return {"points": pts, "cis": cis, "loco_checked": True, "H_main": hmain, "Hb": verd["Hb"], "verdicts": verd}, verd


def run_full_verify(out_dir: Path, root: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    static_errs, static_info = static_bundle_checks(out_dir, root)
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    lock = json.loads((root / "docs" / "research" / "prereg_e141_lock.json").read_text(encoding="utf-8"))
    protocol = lock["protocol"]

    with (out_dir / "raw_rows.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    pool = {}
    with (out_dir / "raw_circuits.jsonl").open("r", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            pool[rec["sha256"]] = rec
    pre_pool = {}
    with (out_dir / "pre_circuits.jsonl").open("r", encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            pre_pool[rec["sha256"]] = rec

    # Independent original input circuits from pinned data/
    in_circuits = {}
    u_in_map = {}
    for rel in protocol["all_circuits"]:
        raw = qasm2.load(str(root / "data" / rel), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        qc0 = transpile(raw, basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
        in_circuits[rel] = qc0
        u_in_map[rel] = np.asarray(Operator(qc0).data, dtype=np.complex128)

    # Pre-route logical rows unitary equivalence (on n logical qubits directly against original data/ u_in)
    logical_ok = 0
    logical_total = 0
    logical_fail_ids = []
    for r in rows:
        if r["kind"] != "logical":
            continue
        logical_total += 1
        rel = r["circuit"]
        rec = pool[r["circuit_sha256"]]
        qc_out = make_circuit(int(rec["num_qubits"]), rec["gates"])
        uo = np.asarray(Operator(qc_out).data, dtype=np.complex128)
        ui = u_in_map[rel]
        ov = float(abs(np.trace(uo.conj().T @ ui)) / (1 << int(rec["num_qubits"]))) if uo.shape == ui.shape else 0.0
        if ov >= 1.0 - 1e-8:
            logical_ok += 1
        else:
            logical_fail_ids.append((r["row_id"], ov))

    # Pre-route pre_sha256 consistency with pre_pool circuits
    pre_hash_checked = 0
    pre_hash_bad = 0
    for r in rows:
        if r["pre_sha256"]:
            if r["pre_sha256"] in pre_pool:
                pre_hash_checked += 1
            else:
                pre_hash_bad += 1

    # Level-3 re-run primary arms from original pinned QASM (4 worker pool)
    rerun_arms = ["Qiskit_L3", "tzapO1_then_R", "tzapO3_then_R", "pytketFPO_then_R"]
    tasks = []
    for rel in protocol["all_circuits"]:
        for tname in protocol["topologies"]:
            tasks.append((rel, tname, protocol["topology_edges"][tname], protocol["routing_seeds"], rerun_arms))
    rerun_results = []
    with ProcessPoolExecutor(max_workers=4) as pool_exec:
        for batch in pool_exec.map(_worker_rerun_primary, tasks):
            rerun_results.extend(batch)
    t_rerun = time.perf_counter() - t0

    by_key = {r["row_id"]: r for r in rows}
    # CSV key to driver pre_sha mapping for primary arms
    driver_pre_sha = {}
    for r in rows:
        driver_pre_sha[(r["circuit"], r["arm"])] = r["pre_sha256"]

    rerun_checked = 0
    rerun_mismatch = []
    fresh_equiv_rows = 0
    fresh_equiv_fail = []
    fresh_checked_rids: set[str] = set()
    for item in rerun_results:
        rel, tname = item["rel"], item["topo"]
        pre_hashes = item["pre_hashes"]
        # verify O1/O3 pre hash matches driver's pre_sha256 for corresponding pre rows
        # driver logical row arm is logical_tzapO1 -> find its pre_sha256
        for arm_name in ("logical_tzapO1", "logical_tzapO3", "logical_pytketFPO"):
            base = arm_name[len("logical_"):]
            ref_pre_key = {"tzapO1": "tzapO1_then_R", "tzapO3": "tzapO3_then_R", "pytketFPO": "pytketFPO_then_R"}[base]
            exp_h = pre_hashes[ref_pre_key]
            if driver_pre_sha[(rel, arm_name)] == exp_h:
                rerun_checked += 1
            else:
                rerun_mismatch.append(f"pre hash mismatch {rel} {arm_name}")
        for rr in item["rows"]:
            rel2, t2, seed2, a2 = rr["key"]
            r_csv = by_key[f"{rel2}::{t2}::{seed2}::{a2}"]
            metrics_match = (int(r_csv["twoq"]) == rr["twoq"] and int(r_csv["total"]) == rr["total"] and int(r_csv["depth"]) == rr["depth"])
            ip_csv = json.loads(r_csv["init_phys"])
            fp_csv = json.loads(r_csv["fin_phys"])
            layout_match = (ip_csv == rr["init_phys"] and fp_csv == rr["fin_phys"])
            # fresh unitary equivalence using FRESH layout from verifier rerun (independent of driver layout)
            rec = pool[r_csv["circuit_sha256"]]
            ok_u, ov_u, err_u = equiv_check_one_row(u_in_map[rel2], len(rr["init_phys"]), rec, rr["init_phys"], rr["fin_phys"])
            fresh_equiv_rows += 1
            fresh_checked_rids.add(r_csv["row_id"])
            if not (metrics_match and layout_match and ok_u == 1 and rr["non_native_2q"] == 0):
                fresh_equiv_fail.append({"row_id": r_csv["row_id"], "metrics_match": metrics_match, "layout_match": layout_match, "ok_u": ok_u, "ov": ov_u, "err": err_u})
            elif ok_u == 1:
                pass
        # count fresh_equiv_rows ok via fails diff below

    # Full 100% row unitary check in 4-worker pool (pure Operator tasks only, no tzap/pytket imports in workers via fork? Windows spawn imports module top-level only -> clean!)
    eq_tasks = []
    for r in rows:
        if r["kind"] != "routed" or r["row_id"] in fresh_checked_rids:
            continue
        rec = pool[r["circuit_sha256"]]
        ip = json.loads(r["init_phys"])
        fp = json.loads(r["fin_phys"])
        eq_tasks.append((r["circuit"], u_in_map[r["circuit"]].tolist(), int(in_circuits[r["circuit"]].num_qubits), [(r["row_id"], rec, ip, fp)]))
    # Flatten per circuit for fewer IPC calls
    grouped: dict[str, list[Any]] = {}
    for t in eq_tasks:
        grouped.setdefault(t[0], []).append(t[3][0])
    batch_tasks = [(rel, u_in_map[rel].tolist(), int(in_circuits[rel].num_qubits), grouped[rel]) for rel in sorted(grouped)]
    routed_ok = 0
    routed_fail_ids = []
    with ProcessPoolExecutor(max_workers=4) as pool_exec:
        for res in pool_exec.map(_worker_equiv_batch, batch_tasks):
            for rid, ok, ov, err in res:
                if ok == 1:
                    routed_ok += 1
                else:
                    routed_fail_ids.append((rid, ov, err))
    t_eq = time.perf_counter() - t0 - t_rerun

    indep, _indep_verd = independent_endpoints(protocol, rows)
    cmp_errs = []
    for k in ("P1", "P2", "P3", "P4", "Hb"):
        sp = float(summary["endpoints_bonferroni"][k]["point"])
        ip = float(indep["points"][k])
        if abs(sp - ip) > 1e-9:
            cmp_errs.append(f"point mismatch {k}: {sp} vs {ip}")
        sci = summary["endpoints_bonferroni"][k]["ci_bonf"]
        ici = indep["cis"][k]
        if abs(float(sci[0]) - ici[0]) > 1e-9 or abs(float(sci[1]) - ici[1]) > 1e-9:
            cmp_errs.append(f"ci mismatch {k}: {sci} vs {ici}")
        if summary["endpoint_verdicts"][k] != indep["verdicts"][k]:
            cmp_errs.append(f"verdict mismatch {k}")
    if summary["H_main_verdict"] != indep["H_main"]:
        cmp_errs.append(f"H_main verdict mismatch: {summary['H_main_verdict']} vs {indep['H_main']}")
    if summary["Hb_backup_verdict"] != indep["Hb"]:
        cmp_errs.append("Hb verdict mismatch")

    # Independent f_adj feature and slice-membership recomputation from saved pre_circuits (and cross-check rerun O1/O3)
    def adj_cx(gates: list[list[Any]]) -> int:
        seq = [tuple(sorted(int(x) for x in q)) for name, q, _ in gates if name == "cx"]
        return sum(1 for i in range(len(seq) - 1) if seq[i] == seq[i + 1])

    # Match each circuit's pre_sha256 of raw pre circuits (stored in pre_circuits.jsonl) to pre_pool[psha]
    slice_mismatches = 0
    checked_slices = 0
    seen_cs = set()
    for r in rows:
        c = r["circuit"]
        if c in seen_cs or r["kind"] != "logical" or r["arm"] != "logical_tzapO1":
            continue
        seen_cs.add(c)
        sha_o1 = r["pre_sha256"]
        # find corresponding logical_tzapO3 row's pre_sha256
        sha_o3 = next(rr["pre_sha256"] for rr in rows if rr["circuit"] == c and rr["arm"] == "logical_tzapO3")
        if sha_o1 in pre_pool and sha_o3 in pre_pool:
            f_adj = adj_cx(pre_pool[sha_o1]["gates"]) - adj_cx(pre_pool[sha_o3]["gates"])
            expected_slice = "H_frag" if f_adj >= 5 else "L_frag"
            if c in protocol["slices"]["H_frag"]:
                exp_lock_slice = "H_frag"
            elif c in protocol["slices"]["L_frag"]:
                exp_lock_slice = "L_frag"
            else:
                exp_lock_slice = "other"
            checked_slices += 1
            if expected_slice != exp_lock_slice or r["slice"] != exp_lock_slice:
                slice_mismatches += 1

    # Track tzap/Qiskit H_main-arm unitary pass rates separately (all P1-P4 arms exclude pytket)
    hmain_arm_set = {"tzapO1_then_R", "tzapO3_then_R", "Qiskit_L3"}
    fresh_hmain_fails = [f for f in fresh_equiv_fail if f["row_id"].split("::")[-1] in hmain_arm_set]
    remaining_hmain_fails = [f for f in routed_fail_ids if f[0].split("::")[-1] in hmain_arm_set]
    n_hmain_routed_rows = sum(1 for r in rows if r["kind"] == "routed" and r["arm"] in hmain_arm_set)
    n_hmain_equiv_fail = len({f["row_id"] for f in fresh_hmain_fails} | {f[0] for f in remaining_hmain_fails})

    soundness_pass = (
        len(logical_fail_ids) == 0 and len(routed_fail_ids) == 0
        and len(fresh_equiv_fail) == 0 and len(rerun_mismatch) == 0
        and pre_hash_bad == 0
    )
    integrity_pass = (len(static_errs) == 0 and len(cmp_errs) == 0 and slice_mismatches == 0 and checked_slices == len(protocol["all_circuits"]))
    overall_pass = bool(soundness_pass and integrity_pass)
    all_failed_unique_rids = {f[0] for f in routed_fail_ids} | {f["row_id"] for f in fresh_equiv_fail} | {f[0] for f in logical_fail_ids}

    report = {
        "verifier_overall_pass": overall_pass,
        "soundness_pass": soundness_pass,
        "integrity_pass": integrity_pass,
        "static_errors": static_errs,
        "summary_compare_errors": cmp_errs,
        "unitary_checks": {
            "logical_rows_checked": logical_total,
            "logical_rows_ok": logical_ok,
            "logical_fail_sample": logical_fail_ids[:10],
            "routed_rows_checked": len(eq_tasks),
            "routed_rows_ok": routed_ok,
            "routed_fail_sample": routed_fail_ids[:10],
            "fresh_rerun_rows_checked": fresh_equiv_rows,
            "fresh_rerun_fails": fresh_equiv_fail[:10],
            "n_unitary_failures_total": len(all_failed_unique_rids),
            "n_failed_rows_with_fresh_check_included": len(all_failed_unique_rids),
            "rows_operator_checked_in_second_pool": len(eq_tasks),
            "hmain_p1_to_p4_arm_routed_rows": n_hmain_routed_rows,
            "hmain_p1_to_p4_arm_routed_unitary_failures": n_hmain_equiv_fail,
            "note": "fresh_rerun pool already Operator-checked 1140 primary rows with fresh verifier layout; second pool checks the remaining rows with CSV layout; union covers 2280/2280 routed rows exactly once for pass accounting",
        },
        "level3_rerun": {
            "source": "original pinned data/*.qasm re-loaded in verifier; tzap/pytket/Qiskit re-executed in separate worker pool",
            "pre_hashes_checked": rerun_checked,
            "pre_hash_mismatches": rerun_mismatch[:10],
            "routed_cells_rerun": fresh_equiv_rows,
        },
        "static_info": static_info,
        "slice_feature_check": {"checked_circuits": checked_slices, "mismatches": slice_mismatches},
        "independent_endpoints": indep,
        "driver_preliminary_H_main_verdict": summary["H_main_verdict"],
        "final_H_main_verdict": summary["H_main_verdict"] if overall_pass else "INVALID_VERIFIER_REJECTED",
        "final_Hb_backup_verdict": summary["Hb_backup_verdict"] if overall_pass else "INVALID_VERIFIER_REJECTED",
        "reproduction_level": "Level 3 for all primary arms (original pinned QASM inputs independently re-loaded and re-optimized/re-routed; 100% of rows unitary-verified with Qiskit Operator against independently loaded inputs; CSV metrics and SHA-256 recomputed on 100% of rows) + independent CSV/bootstrap re-aggregation. No Level 4 (different machine / external team) reproduction.",
        "independent_clean_session_red_team_completed": False,
    }
    (out_dir / "verifier_report.json").write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (out_dir / "logs" / "verifier_wallclock.json").write_text(json.dumps({"verifier_total_wall_s": time.perf_counter() - t0, "rerun_stage_wall_s": t_rerun, "operator_equiv_stage_wall_s": t_eq, "workers_cap": 4, "pool_workers": 4}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def run_tamper_tests(out_dir: Path, root: Path) -> dict[str, Any]:
    results = {}
    # T1..T5 static bundle tampers in temp copies
    def prep_tmp() -> Path:
        td = Path(tempfile.mkdtemp(prefix="e141_tamper_"))
        for fn in ("raw_rows.csv", "raw_circuits.jsonl", "summary.json", "lock_anchor.json"):
            shutil.copy2(out_dir / fn, td / fn)
        return td

    # T1 alter a twoq count in CSV
    td = prep_tmp()
    rows = list(csv.DictReader((td / "raw_rows.csv").open("r", encoding="utf-8", newline="")))
    fields = list(rows[0].keys())
    for r in rows:
        if r["kind"] == "routed":
            r["twoq"] = str(int(r["twoq"]) + 7)
            break
    with (td / "raw_rows.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    e1, _ = static_bundle_checks(td, root)
    results["T1_alter_csv_twoq_caught"] = len(e1) > 0
    shutil.rmtree(td, ignore_errors=True)

    # T2 drop a row
    td = prep_tmp()
    rows = list(csv.DictReader((td / "raw_rows.csv").open("r", encoding="utf-8", newline="")))
    rows.pop(5)
    with (td / "raw_rows.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    e2, _ = static_bundle_checks(td, root)
    results["T2_drop_row_caught"] = len(e2) > 0
    shutil.rmtree(td, ignore_errors=True)

    # T3 perturb angle in gate list without updating hash
    td = prep_tmp()
    lines = (td / "raw_circuits.jsonl").read_text(encoding="utf-8").splitlines()
    rec = json.loads(lines[0])
    for g in rec["gates"]:
        if g[2]:
            g[2][0] = float(g[2][0]) + 0.05
            break
    lines[0] = json.dumps(rec, sort_keys=True, separators=(",", ":"))
    (td / "raw_circuits.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    e3, _ = static_bundle_checks(td, root)
    results["T3_perturb_gate_angle_hash_caught"] = len(e3) > 0
    # T6 surgical unitary oracle negative control: append rz(0.05) on one physical wire of a real verified row
    all_rows_clean = list(csv.DictReader((out_dir / "raw_rows.csv").open("r", encoding="utf-8", newline="")))
    lock = json.loads((root / "docs" / "research" / "prereg_e141_lock.json").read_text(encoding="utf-8"))
    r0 = next(r for r in all_rows_clean if r["kind"] == "routed" and r["status"] == "OK")
    rel0 = r0["circuit"]
    rec_clean = None
    for line in (out_dir / "raw_circuits.jsonl").read_text(encoding="utf-8").splitlines():
        rr = json.loads(line)
        if rr["sha256"] == r0["circuit_sha256"]:
            rec_clean = rr
            break
    qc0 = transpile(qasm2.load(str(root / "data" / rel0), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), basis_gates=NAM_BASIS, optimization_level=0, seed_transpiler=0)
    uin = np.asarray(Operator(qc0).data, dtype=np.complex128)
    ip_c = json.loads(r0["init_phys"])
    fp_c = json.loads(r0["fin_phys"])
    ok_clean, _, _ = equiv_check_one_row(uin, int(qc0.num_qubits), rec_clean, ip_c, fp_c)
    gates_pert = [list(g) for g in rec_clean["gates"]]
    gates_pert.append(["rz", [int(fp_c[0])], [0.05]])
    ok_bad, _, _ = equiv_check_one_row(uin, int(qc0.num_qubits), {"num_qubits": rec_clean["num_qubits"], "gates": gates_pert}, ip_c, fp_c)
    results["T6_unitary_oracle_clean_pass_and_perturb_reject"] = (ok_clean == 1 and ok_bad == 0)
    shutil.rmtree(td, ignore_errors=True)

    # T4 corrupt summary.json point estimate
    td = prep_tmp()
    s = json.loads((td / "summary.json").read_text(encoding="utf-8"))
    s["endpoints_bonferroni"]["P1"]["point"] = float(s["endpoints_bonferroni"]["P1"]["point"]) + 1.0
    (td / "summary.json").write_text(json.dumps(s), encoding="utf-8")
    # summary consistency check via independent_endpoints on uncorrupted CSV vs corrupted summary
    rows = list(csv.DictReader((td / "raw_rows.csv").open("r", encoding="utf-8", newline="")))
    lock = json.loads((root / "docs" / "research" / "prereg_e141_lock.json").read_text(encoding="utf-8"))
    indep, _t4v = independent_endpoints(lock["protocol"], rows)
    results["T4_corrupt_summary_point_caught"] = abs(indep["points"]["P1"] - s["endpoints_bonferroni"]["P1"]["point"]) > 1e-9
    shutil.rmtree(td, ignore_errors=True)

    # T5 corrupt lock_anchor hash
    td = prep_tmp()
    a = json.loads((td / "lock_anchor.json").read_text(encoding="utf-8"))
    a["lock_sha256"] = "0" * 64
    (td / "lock_anchor.json").write_text(json.dumps(a), encoding="utf-8")
    e5 = check_lock_integrity(td, root)
    results["T5_corrupt_lock_anchor_caught"] = len(e5) > 0
    shutil.rmtree(td, ignore_errors=True)

    results["all_tamper_tests_passed"] = all(bool(v) for k, v in results.items())
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "e141_topology_superopt")
    args = ap.parse_args()
    out_dir = args.out.resolve()
    rep = run_full_verify(out_dir, ROOT)
    tampers = run_tamper_tests(out_dir, ROOT)
    rep["tamper_tests"] = tampers
    if not tampers["all_tamper_tests_passed"]:
        rep["verifier_overall_pass"] = False
        rep["final_H_main_verdict"] = "INVALID_TAMPER_TEST_FAILED"
        rep["final_Hb_backup_verdict"] = "INVALID_TAMPER_TEST_FAILED"
    (out_dir / "verifier_report.json").write_text(json.dumps(rep, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "verifier_overall_pass": rep["verifier_overall_pass"],
        "soundness_pass": rep["soundness_pass"],
        "integrity_pass": rep["integrity_pass"],
        "final_H_main_verdict": rep["final_H_main_verdict"],
        "final_Hb_backup_verdict": rep["final_Hb_backup_verdict"],
        "n_unitary_failures_total": rep["unitary_checks"]["n_unitary_failures_total"],
        "tamper_all_passed": tampers["all_tamper_tests_passed"],
    }, indent=2, sort_keys=True), flush=True)
    return 0 if rep["verifier_overall_pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
