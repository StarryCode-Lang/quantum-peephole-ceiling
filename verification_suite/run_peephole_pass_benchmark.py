"""Pilot/held-out routed benchmark for SelfVerifiedPeepholePass vs Qiskit L3 and tzap O3.

All methods' logical outputs are routed with the EXACT SAME final Qiskit transpile
(optimization_level=3, identical seeds, identical basis on each topology).
Equivalence independently verified on every final routed circuit (layout-aware).
"""

from __future__ import annotations

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import os

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TWOQ = ("cx", "ecr", "cz")


def native_2q(qc) -> int:
    c = qc.count_ops()
    return int(sum(int(c.get(k, 0)) for k in TWOQ))


def get_topo(topo: str, nq: int):
    from qiskit.transpiler import CouplingMap

    if topo == "line":
        return CouplingMap.from_line(nq), ["cx", "h", "x", "rz"], "cx"
    if topo == "ibm_heavy_hex":
        import networkx as nx
        from qiskit_ibm_runtime.fake_provider import FakeBrisbane

        b = FakeBrisbane()
        cm_full = b.coupling_map
        g = nx.Graph()
        g.add_edges_from(tuple(e) for e in cm_full.get_edges())
        start = sorted(nx.degree(g), key=lambda kv: (-kv[1], kv[0]))[0][0]
        bfs = list(nx.bfs_tree(g, source=start).nodes())[:nq]
        rel = {p: i for i, p in enumerate(bfs)}
        edges = [(rel[u], rel[v]) for u, v in cm_full.get_edges() if u in rel and v in rel]
        return CouplingMap(edges), ["ecr", "sx", "rz", "x"], "ecr"
    raise ValueError(topo)


def check_equiv(orig, routed):
    from src.cli import verify_pair

    r = verify_pair(orig, routed, max_unitary_qubits=10)
    if r.get("equivalent") is not None:
        return bool(r["equivalent"]), str(r.get("method"))
    try:
        from src.hybrid_opt.equiv import verify_routed_equivalence

        lay = getattr(routed, "layout", None)
        if lay is not None:
            ip = list(lay.initial_index_layout(filter_ancillas=True))
            fp = list(lay.final_index_layout(filter_ancillas=True))
            ok, mth, _ = verify_routed_equivalence(orig, routed, ip, fp)
            return bool(ok), "overlap_based_" + str(mth)
    except Exception:
        pass
    return False, "unverified"


def run_one_circuit(bench_id: str, entry: dict, topologies: list[str], seeds: list[int], pass_budget_s: float) -> list[dict]:
    import baselines.load_suite as ls
    from qiskit import qasm2, transpile

    rows = []
    try:
        qc_full = ls.load_suite_circuit(entry)
        qc = qc_full.copy()
        if any(i.operation.name == "measure" for i in qc.data):
            qc.remove_final_measurements()
    except Exception as exc:  # noqa: BLE001
        return [{"bench_id": bench_id, "error": f"load:{type(exc).__name__}:{str(exc)[:120]}"}]

    common = {
        "bench_id": bench_id,
        "family": entry.get("family", ""),
        "source_class": entry.get("source_class", ""),
        "num_qubits": qc.num_qubits,
        "init_gates": qc.size(),
    }

    # Precompute logical pre-optimization outputs per arm ONCE (not per seed/topology where logical).
    # Our pass produces logical circuits (no topology inside pass), routed identically to baselines.
    from src.hybrid_pass import SelfVerifiedPeepholePass

    logical_arms = {"orig": qc}
    try:
        p2 = SelfVerifiedPeepholePass(include_discovered=True, cost_mode="2q", window_gates=12, stride_gates=4, window_time_budget_s=0.025)
        t0 = time.perf_counter()
        r2 = p2.optimize(qc, max_sweeps=2, budget_s=pass_budget_s, seed=0)
        logical_arms["peephole_2q"] = (r2.circuit, r2.wall_s, r2.replacements_accepted, r2.unitary_rejections)
        del p2
    except Exception as exc:  # noqa: BLE001
        logical_arms["peephole_2q"] = exc

    try:
        pt = SelfVerifiedPeepholePass(include_discovered=True, cost_mode="total", window_gates=12, stride_gates=4, window_time_budget_s=0.025)
        t0 = time.perf_counter()
        rt = pt.optimize(qc, max_sweeps=2, budget_s=pass_budget_s, seed=0)
        logical_arms["peephole_total"] = (rt.circuit, rt.wall_s, rt.replacements_accepted, rt.unitary_rejections)
        del pt
    except Exception as exc:  # noqa: BLE001
        logical_arms["peephole_total"] = exc

    # tzap O3 logical once (timeout via simple subprocess-free safe try with bounded gate budget).
    import threading

    tz_box = {}

    def go_tz():
        try:
            import tzap.qiskit

            pre = transpile(qc, basis_gates=["h", "x", "rz", "cx", "s", "t", "sdg", "tdg", "cz", "p"], optimization_level=0)
            if len(pre.data) <= 1500:
                tz_box["cand"] = tzap.qiskit.optimize(pre, level="O3")
            else:
                tz_box["skip"] = "gates_gt_1500"
        except Exception as e:  # noqa: BLE001
            tz_box["err"] = f"{type(e).__name__}:{str(e)[:100]}"

    th = threading.Thread(target=go_tz, daemon=True)
    t_tz0 = time.perf_counter()
    th.start()
    th.join(timeout=min(20.0, pass_budget_s * 2))
    tz_wall = time.perf_counter() - t_tz0
    if "cand" in tz_box:
        cand_t = tz_box["cand"]
        logical_arms["tzap_o3"] = (cand_t, tz_wall, 0, 0)
    else:
        logical_arms["tzap_o3"] = RuntimeError(tz_box.get("err", tz_box.get("skip", "tzap_timeout_20s")))

    # Logical CX on NAM {cx,h,x,rz} for each logical arm + equivalence pre-check
    logical_cx = {}
    for arm, val in logical_arms.items():
        if isinstance(val, Exception):
            continue
        c_log = val if arm == "orig" else val[0]
        tl = transpile(c_log, basis_gates=["cx", "h", "x", "rz"], optimization_level=3)
        logical_cx[arm] = int(tl.count_ops().get("cx", 0))

    for topo in topologies:
        cm, basis, _ = get_topo(topo, qc.num_qubits)
        per_arm = {}
        for arm in ["orig", "tzap_o3", "peephole_2q", "peephole_total"]:
            val = logical_arms.get(arm)
            arm_name = "qiskit_l3" if arm == "orig" else arm
            if isinstance(val, Exception):
                rows.append({**common, "topology": topo, "method": arm_name, "error": str(val)[:140], "equiv_ok": False})
                continue
            t0 = time.perf_counter()
            c_front = val if arm == "orig" else val[0]
            seeds_twoq = []
            all_eq_ok = True
            methods_seen = set()
            for s in seeds:
                try:
                    cr = transpile(c_front, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=s)
                    eq, mth = check_equiv(qc, cr)
                    methods_seen.add(mth)
                    if eq:
                        seeds_twoq.append(native_2q(cr))
                    else:
                        all_eq_ok = False
                except Exception:  # noqa: BLE001
                    all_eq_ok = False
            wall = time.perf_counter() - t0
            pass_wall = 0.0 if arm == "orig" else float(val[1])
            info = {
                **common, "topology": topo, "method": arm_name,
                "twoq_mean": (sum(seeds_twoq) / len(seeds_twoq)) if seeds_twoq else None,
                "twoq_best": min(seeds_twoq) if seeds_twoq else None,
                "seeds_twoq": seeds_twoq,
                "n_seeds_ok_equiv": len(seeds_twoq),
                "equiv_ok": bool(all_eq_ok and seeds_twoq),
                "logical_cx_l3": logical_cx.get(arm),
                "pass_wall_s": round(pass_wall, 4),
                "wall_s": round(wall + pass_wall, 4),
                "equiv_methods": sorted(methods_seen),
            }
            if isinstance(val, tuple) and len(val) >= 4:
                info["replacements_accepted"] = val[2]
                info["unitary_rejections"] = val[3]
            rows.append(info)
            per_arm[arm_name] = info
    return rows


def main() -> int:
    from src.benchmarks.runner import ParallelRunner

    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=48)
    ap.add_argument("--topologies", default="line,ibm_heavy_hex")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--pass-budget-s", type=float, default=6.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", default="runs/peephole_pass_eval")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    suite = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    # Blind structural filter: pure circuits with >= 40 initial gates (enough material for multi-gate rewrites).
    eligible = [e for e in suite if e.get("num_gates_initial", 0) >= 40]
    # Stratified deterministic pick across families & widths up to count.
    eligible = sorted(eligible, key=lambda e: (e.get("family", ""), e["bench_id"]))
    if len(eligible) > args.count:
        import numpy as np

        idx = np.linspace(0, len(eligible) - 1, args.count).round().astype(int)
        chosen = [eligible[int(i)] for i in idx]
    else:
        chosen = eligible
    (out_dir / "chosen_specs.json").write_text(json.dumps(chosen, indent=2, default=str) + "\n", encoding="utf-8")

    # ParallelRunner takes one task returning list of rows -> run with helper that flattens.
    tasks = [{
        "task_id": f"task_{e['bench_id']}",
        "fn": "verification_suite.run_peephole_pass_benchmark:run_one_circuit_json",
        "args": [e["bench_id"], e],
        "kwargs": {
            "topologies": [t.strip() for t in args.topologies.split(",") if t.strip()],
            "seeds": list(range(args.seeds)),
            "pass_budget_s": args.pass_budget_s,
        },
        "timeout": 180.0,
    } for e in chosen]
    ckpt = out_dir / "ckpt.jsonl"
    runner = ParallelRunner(max_workers=args.workers, task_timeout=180.0, checkpoint_path=ckpt, max_tasks_per_slot=10)
    recs = runner.run(tasks)

    all_rows = []
    for r in recs:
        res = r.get("result")
        if isinstance(res, list):
            all_rows.extend(res)
        else:
            all_rows.append({"bench_id": r.get("task_id"), "runner_status": r.get("status"), "error": r.get("error")})

    (out_dir / "rows.json").write_text(json.dumps(all_rows, indent=2) + "\n", encoding="utf-8")

    # Summarize paired comparisons (only circuits where BOTH methods equiv_ok=True).
    comparisons = {}
    for topo in [t.strip() for t in args.topologies.split(",") if t.strip()]:
        sub = [r for r in all_rows if r.get("topology") == topo and r.get("equiv_ok")]
        by_m = {}
        for r in sub:
            by_m.setdefault(r["method"], {})[r["bench_id"]] = r
        for m in ("tzap_o3", "peephole_2q", "peephole_total"):
            if m not in by_m or "qiskit_l3" not in by_m:
                continue
            for ref in ("qiskit_l3", "tzap_o3"):
                if ref == m or ref not in by_m:
                    continue
                ids = sorted(set(by_m[m]) & set(by_m[ref]))
                diffs = [by_m[m][b]["twoq_best"] - by_m[ref][b]["twoq_best"] for b in ids]
                w = sum(1 for d in diffs if d < 0)
                t = sum(1 for d in diffs if d == 0)
                l = sum(1 for d in diffs if d > 0)
                rel_imp = [(by_m[ref][b]["twoq_best"] - by_m[m][b]["twoq_best"]) / max(1, by_m[ref][b]["twoq_best"]) for b in ids]
                comparisons[f"{topo}::{m}_vs_{ref}"] = {
                    "n_paired_equiv_ok": len(ids),
                    "wins_ties_losses": [w, t, l],
                    "win_rate": w / max(1, len(ids)),
                    "mean_cand_twoq": sum(by_m[m][b]["twoq_best"] for b in ids) / max(1, len(ids)),
                    "mean_ref_twoq": sum(by_m[ref][b]["twoq_best"] for b in ids) / max(1, len(ids)),
                    "mean_rel_improvement_pct": 100.0 * sum(rel_imp) / max(1, len(rel_imp)),
                }
    summary = {"chosen_circuits": len(chosen), "total_rows": len(all_rows), "comparisons": comparisons}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return 0


def run_one_circuit_json(bench_id: str, entry: dict, topologies: list[str], seeds: list[int], pass_budget_s: float):
    return run_one_circuit(bench_id, entry, topologies, seeds, pass_budget_s)


if __name__ == "__main__":
    raise SystemExit(main())
