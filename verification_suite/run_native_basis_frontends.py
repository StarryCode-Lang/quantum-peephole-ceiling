"""Reproducible native-basis front-end benchmark on IBM Eagle (ecr) and Heron (cz) topologies.

Compares logical pre-passes (orig / Qiskit L3 logical / tzap O3 / pytket FullPeepholeOptimise
and chains) routed by a common Qiskit L3 backend to real induced-subgraph native Targets
(Brisbane ecr, Torino cz), counting native two-qubit gates (`ecr` or `cz`).

Equivalence of routed outputs is verified by layout (`ip`/`fp`) aligned statevector overlap
on 4 probes (2 computational basis states + 2 complex Gaussian states) using explicit
`QuantumCircuit.initialize` + `save_statevector()` batch execution (NOT Aer's broken
`initial_statevector` run kwarg in qiskit-aer 0.17.2).

Usage:
    .venv/Scripts/python.exe verification_suite/run_native_basis_frontends.py --out-dir runs/native_basis_frontends
"""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "RAYON_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
from qiskit import QuantumCircuit, transpile, qasm2
from qiskit.quantum_info import Statevector
from qiskit_aer import AerSimulator
from pytket.passes import FullPeepholeOptimise
import tzap

from baselines.load_suite import load_suite_circuit
from src.benchmarks.topologies import list_real_topologies, induced_subgraph_topology
from src.benchmarks.equivalence import extract_layout_indices
from src.wire_contract import run_pytket_adapter, pure_relabel_to_ref_order

SEEDS = [0, 1, 2, 3, 4]
SIM = AerSimulator(method="statevector", max_parallel_threads=1)
_CACHE_PERM = {}


def clean_unitary(qc: QuantumCircuit) -> QuantumCircuit:
    out = QuantumCircuit(qc.num_qubits, name=qc.name)
    qmap = {i: out.qubits[i] for i in range(qc.num_qubits)}
    for inst in qc.data:
        if inst.operation.name in ("measure", "barrier", "delay", "reset"):
            continue
        out.append(inst.operation, [qmap[qc.find_bit(q).index] for q in inst.qubits])
    return out


def to_basis_cx_h_x_rz(qc: QuantumCircuit) -> QuantumCircuit:
    b = transpile(clean_unitary(qc), basis_gates=["cx", "h", "x", "rz"], optimization_level=1)
    return pure_relabel_to_ref_order(b, qc.qregs)


def run_tzap_o3(qc: QuantumCircuit) -> QuantumCircuit:
    flat = to_basis_cx_h_x_rz(qc)
    res = tzap.optimize_qasm(qasm2.dumps(flat), level="O3", decompose_cz=True)
    out = qasm2.loads(res.qasm)
    return pure_relabel_to_ref_order(clean_unitary(out), qc.qregs)


def run_fpo(qc: QuantumCircuit) -> QuantumCircuit:
    out, _, _ = run_pytket_adapter(clean_unitary(qc), lambda: FullPeepholeOptimise(), "materialize_swaps_aligned")
    return clean_unitary(out)


def logical_variants(qc: QuantumCircuit) -> dict[str, QuantumCircuit]:
    out = {"orig": qc}
    try:
        out["qiskit_l3_log"] = transpile(qc, basis_gates=["cx", "h", "x", "rz"], optimization_level=3, seed_transpiler=0)
    except Exception:
        pass
    try:
        out["tzap_o3"] = run_tzap_o3(qc)
    except Exception:
        pass
    try:
        out["fpo"] = run_fpo(qc)
    except Exception:
        pass
    if "tzap_o3" in out:
        try:
            out["tzap_then_fpo"] = run_fpo(out["tzap_o3"])
        except Exception:
            pass
        try:
            out["tzap_then_l3log"] = transpile(out["tzap_o3"], basis_gates=["cx", "h", "x", "rz"], optimization_level=3, seed_transpiler=0)
        except Exception:
            pass
    return out


def make_probes(n: int) -> list[np.ndarray]:
    # Build 6 candidates: indices 0,1 fixed basis patterns; 2,3 random basis states (unused);
    # 4,5 Gaussian states. verify_routed checks idx_use=[0,1,4,5] (2 basis + 2 Gaussian).
    rng = np.random.default_rng(1234 + n)
    states = []
    b_list = [0, sum(1 << i for i in range(0, n, 2)), int(rng.integers(0, 1 << n)), int(rng.integers(0, 1 << n))]
    for b in b_list:
        v = np.zeros(1 << n, dtype=np.complex128)
        v[b] = 1.0
        states.append(v)
    for _ in range(2):
        v = rng.normal(size=1 << n) + 1j * rng.normal(size=1 << n)
        v /= np.linalg.norm(v)
        states.append(v)
    return states


def logical_statevectors(qc_log: QuantumCircuit, probes: list[np.ndarray]) -> list[np.ndarray]:
    qclean = transpile(clean_unitary(qc_log), basis_gates=["cx", "h", "x", "rz", "u"], optimization_level=0)
    return [np.asarray(Statevector(psi).evolve(qclean).data, dtype=np.complex128) for psi in probes]


def _bit_perm_table(n: int, mapping: tuple[int, ...]):
    key = (n, mapping)
    if key not in _CACHE_PERM:
        b = np.arange(1 << n, dtype=np.int64)
        p = np.zeros(1 << n, dtype=np.int64)
        for i in range(n):
            p |= (((b >> i) & 1) << int(mapping[i]))
        _CACHE_PERM[key] = p
    return _CACHE_PERM[key]


def verify_routed(qc_log: QuantumCircuit, qc_routed: QuantumCircuit, probes_log: list[np.ndarray], expected_log: list[np.ndarray]) -> tuple[bool, str, float]:
    n = qc_log.num_qubits
    if qc_routed.num_qubits != n:
        return False, "qubit_count_mismatch", 0.0
    ip, fp = extract_layout_indices(qc_routed)
    if len(ip) != n or len(fp) != n or len(set(ip)) != n or len(set(fp)) != n:
        return False, "layout_not_perm", 0.0
    r = clean_unitary(qc_routed)
    perm_in = _bit_perm_table(n, tuple(ip))
    perm_out = _bit_perm_table(n, tuple(fp))
    idx_use = [0, 1, 4, 5]
    circs = []
    for k in idx_use:
        psi0_phys = np.zeros(1 << n, dtype=np.complex128)
        psi0_phys[perm_in] = probes_log[k]
        qp = QuantumCircuit(n)
        qp.initialize(psi0_phys, list(range(n)))
        qp.compose(r, inplace=True)
        qp.save_statevector()
        circs.append(qp)
    res = SIM.run(circs).result()
    min_fid = 1.0
    for pos, k in enumerate(idx_use):
        psi_out = np.asarray(res.get_statevector(pos), dtype=np.complex128)
        vals = psi_out[perm_out]
        nrm = float(np.linalg.norm(vals))
        fid = float((abs(np.vdot(expected_log[k], vals)) / max(nrm, 1e-30)) ** 2)
        min_fid = min(min_fid, fid)
        if fid < 1.0 - 1e-9:
            return False, "overlap_low", fid
    return True, "aer_sv_initialize_4probes_ip_fp_aligned", min_fid


def self_test(dev_list) -> dict:
    pos_ok = neg_caught = 0
    for trial in range(12):
        rng = np.random.default_rng(500 + trial)
        n = int(rng.integers(3, 8))
        q = QuantumCircuit(n)
        for _ in range(25):
            a, b = rng.choice(n, 2, replace=False)
            q.cx(int(a), int(b))
            q.rz(float(rng.uniform(-2, 2)), int(a))
        q = clean_unitary(q)
        probes_log = make_probes(n)
        exp_log = logical_statevectors(q, probes_log)
        sub = induced_subgraph_topology(dev_list[trial % 2], n, seed=trial)
        qr = transpile(q, target=sub.backend_target, optimization_level=3, seed_transpiler=trial)
        ok, _, _ = verify_routed(q, qr, probes_log, exp_log)
        if ok:
            pos_ok += 1
        qb = qr.copy()
        qb.rz(math.pi / 3, 0)
        okn, _, _ = verify_routed(q, qb, probes_log, exp_log)
        if not okn:
            neg_caught += 1
    from qiskit.circuit.library import CXGate
    vac_caught = 0
    for trial in range(12):
        n = 6
        q = QuantumCircuit(n)
        rng = np.random.default_rng(700 + trial)
        for _ in range(20):
            a, b = rng.choice(n, 2, replace=False)
            q.cx(int(a), int(b))
            q.rz(float(rng.uniform(-1.5, 1.5)), int(b))
        q = clean_unitary(q)
        probes_log = make_probes(n)
        exp_log = logical_statevectors(q, probes_log)
        sub = induced_subgraph_topology(dev_list[0], n, seed=trial)
        qr = transpile(q, target=sub.backend_target, optimization_level=3, seed_transpiler=trial)
        qb = qr.copy()
        qb.append(CXGate(), [0, 1])  # fixes |00> on those physical wires but is not identity
        okn, _, _ = verify_routed(q, qb, probes_log, exp_log)
        if not okn:
            vac_caught += 1
    return {
        "positive_passed": f"{pos_ok}/12",
        "negative_caught": f"{neg_caught}/12",
        "vacuum_preserving_cx_negatives_caught": f"{vac_caught}/12",
        "passed": pos_ok == 12 and neg_caught == 12 and vac_caught == 12,
    }


def count_native_2q(qc: QuantumCircuit) -> int:
    ops = qc.count_ops()
    return int(sum(int(ops.get(g, 0)) for g in ("ecr", "cz", "cx", "swap")))


def summarize(rows: list[dict], self_report: dict) -> dict:
    out = {"verifier_selftest": self_report, "by_device": {}}
    for dev in sorted(set(r["device"] for r in rows)):
        rdev = [r for r in rows if r["device"] == dev]
        by_unit = {(r["bench_id"], r["method"]): r for r in rdev}
        methods = sorted(set(r["method"] for r in rdev))
        dsummary = {"two_qubit_gates": rdev[0]["two_qubit_gates"], "methods": {}, "wtl_best5": {}, "wtl_mean5": {}}
        for m in methods:
            sub = [r for r in rdev if r["method"] == m]
            eq_ok = [r for r in sub if r.get("equiv_all_ok")]
            dsummary["methods"][m] = {
                "n_units": len(sub),
                "n_equiv_ok": len(eq_ok),
                "mean_of_mean5_twoq_on_equiv_ok": round(float(np.mean([r["mean5_twoq"] for r in eq_ok])), 3) if eq_ok else None,
                "mean_of_best5_twoq_on_equiv_ok": round(float(np.mean([r["best5_twoq"] for r in eq_ok])), 3) if eq_ok else None,
            }
        for key_name, field in (("wtl_best5", "best5_twoq"), ("wtl_mean5", "mean5_twoq")):
            for m in methods:
                for ref in methods:
                    if m == ref:
                        continue
                    w = t = l = 0
                    diffs = []
                    for b in sorted(set(r["bench_id"] for r in rdev)):
                        rm, rr = by_unit.get((b, m)), by_unit.get((b, ref))
                        if not rm or not rr or not rm.get("equiv_all_ok") or not rr.get("equiv_all_ok"):
                            continue
                        a, c = rm[field], rr[field]
                        if a < c - 1e-9:
                            w += 1
                        elif a > c + 1e-9:
                            l += 1
                        else:
                            t += 1
                        diffs.append(a - c)
                    dsummary[key_name][f"{m}_vs_{ref}"] = {
                        "n": len(diffs), "W": w, "T": t, "L": l,
                        "mean_diff_cand_minus_ref": round(float(np.mean(diffs)), 3) if diffs else None,
                    }
        out["by_device"][dev] = dsummary
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="runs/native_basis_frontends")
    ap.add_argument("--max-circuits", type=int, default=40)
    args = ap.parse_args()
    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / "rows.jsonl"
    log_path = out_dir / "progress.log"

    devs = list_real_topologies(["FakeBrisbane", "FakeTorino"])
    dev_list = [devs["brisbane"], devs["torino"]]
    self_report = self_test(dev_list)
    (out_dir / "verifier_selftest.json").write_text(json.dumps(self_report, indent=2), encoding="utf-8")
    if not self_report["passed"]:
        raise RuntimeError(f"Self-test failed: {self_report}")

    manifest = json.load(open(ROOT / "baselines" / "benchmark_suite_v1.json", encoding="utf-8"))
    from collections import Counter
    fam_cnt = Counter()
    picked = []
    for e in manifest:
        n, g, f = e["num_qubits"], e["num_gates_initial"], e["family"]
        if 5 <= n <= 12 and 30 <= g <= 600 and fam_cnt[f] < 3:
            picked.append(e)
            fam_cnt[f] += 1
        if len(picked) >= args.max_circuits:
            break

    done_keys = set()
    if jsonl.exists():
        for line in jsonl.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done_keys.add((r["bench_id"], r["device"]))

    t0 = time.time()
    for idx, entry in enumerate(picked):
        bid = entry["bench_id"]
        qc = clean_unitary(load_suite_circuit(entry, ROOT))
        n = qc.num_qubits
        probes_log = make_probes(n)
        exp_log = logical_statevectors(qc, probes_log)
        lvars = logical_variants(qc)
        for d in dev_list:
            if (bid, d.name) in done_keys:
                continue
            sub = induced_subgraph_topology(d, n, seed=42)
            tgt = sub.backend_target
            for lname, lq in lvars.items():
                ts = time.time()
                per_seed = []
                for s in SEEDS:
                    qr = transpile(lq, target=tgt, optimization_level=3, seed_transpiler=s)
                    per_seed.append((s, count_native_2q(qr), qr))
                best_item = min(per_seed, key=lambda x: x[1])
                second_item = next(c for c in per_seed if c[0] != best_item[0])
                best_ok, bmethod, bminfid = verify_routed(qc, best_item[2], probes_log, exp_log)
                second_ok, _, _ = verify_routed(qc, second_item[2], probes_log, exp_log)
                rec = {
                    "bench_id": bid, "family": entry["family"], "source_class": entry["source_class"],
                    "n": n, "device": d.name, "device_class": d.backend_class_name, "two_qubit_gates": list(sub.two_qubit_gates),
                    "method": lname,
                    "seeds_twoq": [x[1] for x in per_seed],
                    "mean5_twoq": float(np.mean([x[1] for x in per_seed])),
                    "best5_twoq": best_item[1],
                    "best_seed": best_item[0],
                    "equiv_best_seed_ok": bool(best_ok),
                    "equiv_second_seed_ok": bool(second_ok),
                    "equiv_min_fidelity": bminfid,
                    "equiv_method": bmethod,
                    "equiv_all_ok": bool(best_ok and second_ok),
                    "route_wall_s": round(time.time() - ts, 4),
                }
                with open(jsonl, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} [{idx + 1}/{len(picked)}] {bid} elapsed={time.time() - t0:.1f}s\n")

    rows = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    summary = summarize(rows, self_report)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
