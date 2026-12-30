"""Independent same-window pre/post verification for metrics r1, r2, r3.

Reads ``baselines/pre_overhaul/baseline_windows.json`` (produced by baseline-census)
and measures:
- Legacy ``certified_landscape.search_landscape`` single-process throughput and savings.
- Native Rust ``src.engine.search_window`` throughput (same rule scope for r1) and
  same-wall-budget savings (full verified rules for r2/r3).
- ``tzap`` window savings computed directly and cached (only unitary-equivalent outputs
  counted as valid baseline savings).

Never trusts summary numbers reported by other agents: computes everything from raw runs.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import argparse
import json
import math
import os
import time
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "verification_suite" / "results"
CACHE = ROOT / "verification_suite" / "cache"
QUARTZ = ROOT / "data" / "rules" / "quartz_rule_library.json"


def load_windows(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for key in ("windows", "instances", "items", "data"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
    windows = []
    for idx, item in enumerate(data):
        raw_gates = item.get("gates") or item.get("ops") or item.get("state_gates")
        if raw_gates is None and isinstance(item.get("window"), list):
            raw_gates = item["window"]
        gates = []
        for g in raw_gates:
            if isinstance(g, dict):
                name = g["name"]
                qubits = tuple(int(x) for x in g["qubits"])
                angle = g.get("angle", None)
                if angle is None and g.get("params"):
                    angle = float(g["params"][0])
                angle = None if angle is None else float(angle)
            else:
                name, qubits, angle = g[0], tuple(int(x) for x in g[1]), (float(g[2]) if len(g) > 2 and g[2] is not None else None)
            gates.append((str(name), tuple(int(x) for x in qubits), angle))
        windows.append({
            "index": idx,
            "window_id": item.get("window_id", item.get("id", f"w{idx:04d}")),
            "num_qubits": int(item.get("num_qubits", max(max(qs) for _, qs, _ in gates) + 1)),
            "gates": gates,
        })
    return windows


def gates_to_qasm(gates, num_qubits: int) -> str:
    lines = ['OPENQASM 2.0;', 'include "qelib1.inc";', f"qreg q[{num_qubits}];"]
    for name, qs, angle in gates:
        if name == "rz" and angle is not None:
            lines.append(f"rz({angle:.17g}) q[{qs[0]}];")
        elif name in {"rx", "ry"} and angle is not None:
            lines.append(f"{name}({angle:.17g}) q[{qs[0]}];")
        elif name in {"h", "x", "y", "z", "s", "sdg", "t", "tdg"}:
            lines.append(f"{name} q[{qs[0]}];")
        elif name in {"cx", "cz"}:
            lines.append(f"{name} q[{qs[0]}],q[{qs[1]}];")
        else:
            raise ValueError(f"Unsupported gate for tzap window qasm: {name} angle={angle}")
    return "\n".join(lines) + "\n"


def tzap_window_savings(windows: list[dict]) -> list[dict]:
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE / f"tzap_windows_{len(windows)}.json"
    if cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))
    import tzap
    from qiskit import qasm2
    from qiskit.quantum_info import Operator

    out = []
    for w in windows:
        gates = w["gates"]
        base_n = len(gates)
        nq = max(max(qs) for _, qs, _ in gates) + 1
        rec = {"index": w["index"], "baseline_cost": base_n, "tzap_saving": None, "valid_equiv": False, "status": ""}
        try:
            qasm_in = gates_to_qasm(gates, nq)
            res = tzap.optimize_qasm(qasm_in)
            txt = res if isinstance(res, str) else getattr(res, "qasm", None) or getattr(res, "optimized_qasm", None)
            if txt is None and hasattr(res, "__dict__"):
                for v in res.__dict__.values():
                    if isinstance(v, str) and "OPENQASM" in v:
                        txt = v
                        break
            cand = qasm2.loads(txt)
            u0 = Operator(qasm2.loads(qasm_in)).data
            u1 = Operator(cand).data
            import numpy as np

            ov = float(abs(np.trace(u0.conj().T @ u1)) / u0.shape[0])
            if ov >= 1.0 - 1e-8:
                rec["valid_equiv"] = True
                # Use gate count on full NAM basis or raw gate count? Use raw output gate count and also cx-count.
                from qiskit import transpile

                tc = transpile(cand, basis_gates=["h", "x", "rz", "cx"], optimization_level=0)
                rec["tzap_gate_count_nam"] = len(tc.data)
                rec["tzap_saving_raw"] = base_n - len(cand.data)
                rec["tzap_saving"] = base_n - len(tc.data)
                rec["status"] = "OK"
            else:
                rec["status"] = f"EQUIV_FAIL overlap={ov:.6f}"
        except Exception as exc:  # noqa: BLE001
            rec["status"] = f"{type(exc).__name__}: {str(exc)[:120]}"
        out.append(rec)
    cache_file.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def measure_legacy(windows: list[dict], wall_budget_s: float) -> dict:
    from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape

    rows = []
    total_expanded = 0
    total_wall = 0.0
    for w in windows:
        gs = tuple(StateGate(n, q, a) for n, q, a in w["gates"])
        st = LandscapeState(w["num_qubits"], gs)
        base_cost = st.cost
        # 1) Canonical E140 baseline config horizon=3, state_budget=20000 for throughput (r1 denominator).
        t0 = time.perf_counter()
        cert = search_landscape(st, QUARTZ, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
        wall = time.perf_counter() - t0
        total_expanded += int(cert["expanded"])
        total_wall += wall
        best_sav_1s = max(0, base_cost - int(cert["best_cost"]))
        spent = wall
        # 2) Rate-predicted budget escalation: never launch a call predicted to exceed
        #    remaining wall budget by >20%, so pre wall time never exceeds B substantially.
        rate = int(cert["expanded"]) / wall if wall > 0 else 5000.0
        horizon_next = 4
        while spent < wall_budget_s and horizon_next <= 5:
            remaining = wall_budget_s - spent
            est_budget = max(200, int(remaining * rate * 0.8))
            t1 = time.perf_counter()
            c2 = search_landscape(st, QUARTZ, horizon=horizon_next, state_budget=est_budget, rule_scope="e44_core_v1")
            dt = time.perf_counter() - t1
            best_sav_1s = max(best_sav_1s, base_cost - int(c2["best_cost"]))
            spent += dt
            rate = (int(cert["expanded"]) + int(c2["expanded"])) / spent if spent > 0 else rate
            if c2["status"] in ("EXACT_ESCAPE",) and c2.get("escape_depth", 0) is not None and c2["escape_depth"] < horizon_next:
                pass
            horizon_next += 1
        rows.append({
            "index": w["index"],
            "baseline_cost": base_cost,
            "pre_saving_h3": base_cost - int(cert["best_cost"]),
            "pre_expanded_h3": int(cert["expanded"]),
            "pre_wall_h3": wall,
            "pre_status_h3": cert["status"],
            "pre_saving_1s_budget": best_sav_1s,
            "pre_escalating_wall_spent": spent,
        })
    states_per_sec = total_expanded / total_wall if total_wall > 0 else 0.0
    mean_sav_h3 = sum(r["pre_saving_h3"] for r in rows) / max(1, len(rows))
    mean_sav_1s = sum(r["pre_saving_1s_budget"] for r in rows) / max(1, len(rows))
    mean_spent = sum(r["pre_escalating_wall_spent"] for r in rows) / max(1, len(rows))
    return {
        "n_windows": len(rows),
        "total_expanded_h3": total_expanded,
        "total_wall_h3_s": total_wall,
        "states_expanded_per_sec": states_per_sec,
        "mean_saving_h3_config": mean_sav_h3,
        "mean_saving_1s_budget": mean_sav_1s,
        "mean_wall_spent_s": mean_spent,
        "rows": rows,
    }


def measure_rust(windows: list[dict], rule_scope: str, wall_budget_s: float, rules_full: bool) -> dict:
    from src.engine import EngineSession, load_discovered_rules, load_quartz_rules, search_window

    base_rules = load_quartz_rules(rule_scope)
    all_rules = base_rules
    disc_count = 0
    if rules_full:
        disc_path = ROOT / "data" / "discovered_rules" / "verified_rules.json"
        if disc_path.is_file():
            disc = load_discovered_rules(str(disc_path))
            all_rules = base_rules + disc
            disc_count = len(disc)

    sess_bfs = EngineSession(rules=base_rules, include_pair=True, commutation_mode="syntactic")
    sess_full = EngineSession(rules=all_rules, include_pair=True, commutation_mode="syntactic")

    # Throughput pass (BFS on same action domain, persistent session).
    total_exp = 0
    total_wall = 0.0
    for w in windows:
        t_out0 = time.perf_counter()
        r = search_window(
            w["gates"],
            session=sess_bfs,
            method="bfs",
            commutation_mode="syntactic",
            time_budget_s=max(5.0, wall_budget_s * 5),
            max_expansions=500_000,
        )
        wall_out = time.perf_counter() - t_out0
        total_exp += int(r.expanded)
        total_wall += float(r.wall_time_s) if float(r.wall_time_s) > 0 else wall_out

    # Fixed wall-budget pass: split budget between BFS and beam search on full verified rules.
    rows = []
    for w in windows:
        t_start = time.perf_counter()
        half = wall_budget_s / 2.0
        r_bfs = search_window(
            w["gates"],
            session=sess_full,
            method="bfs",
            commutation_mode="syntactic",
            time_budget_s=half,
            max_expansions=5_000_000,
        )
        elapsed = time.perf_counter() - t_start
        rem = max(0.001, wall_budget_s - elapsed)
        r_beam = search_window(
            w["gates"],
            session=sess_full,
            method="beam",
            commutation_mode="syntactic",
            time_budget_s=rem,
            beam_width=64,
            max_expansions=5_000_000,
        )
        wall = time.perf_counter() - t_start
        sav = max(int(r_bfs.gate_savings), int(r_beam.gate_savings))
        rows.append({
            "index": w["index"],
            "baseline_cost": r_bfs.initial_cost,
            "post_saving": sav,
            "bfs_status": r_bfs.status,
            "beam_status": r_beam.status,
            "wall_s": wall,
        })
    return {
        "throughput_rule_scope": rule_scope,
        "discovered_rules_loaded": disc_count,
        "total_expanded_bfs": total_exp,
        "total_wall_bfs_s": total_wall,
        "states_expanded_per_sec": total_exp / total_wall if total_wall > 0 else 0.0,
        "wall_budget_s": wall_budget_s,
        "mean_wall_actual_s": sum(r["wall_s"] for r in rows) / max(1, len(rows)),
        "mean_saving": sum(r["post_saving"] for r in rows) / max(1, len(rows)),
        "improved_windows": sum(1 for r in rows if r["post_saving"] > 0),
        "rows": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0 = use all windows")
    ap.add_argument("--wall-budget", type=float, default=1.0)
    ap.add_argument("--rule-scope", default="e44_core_v1", help="Rule scope for throughput comparison (match pre)")
    args = ap.parse_args()

    win_path = ROOT / "baselines" / "pre_overhaul" / "baseline_windows.json"
    if not win_path.is_file():
        print(f"MISSING baseline windows: {win_path}")
        return 2
    windows = load_windows(win_path)
    if args.limit > 0:
        windows = windows[: args.limit]
    print(f"Loaded {len(windows)} baseline windows", flush=True)

    pre = measure_legacy(windows, args.wall_budget)
    print(f"Pre legacy: states/s={pre['states_expanded_per_sec']:.1f}, mean_sav_h3={pre['mean_saving_h3_config']:.4f}, mean_sav_1s={pre['mean_saving_1s_budget']:.4f}", flush=True)

    post_speed = measure_rust(windows, args.rule_scope, args.wall_budget, rules_full=False)
    print(f"Post Rust (scope={args.rule_scope}): states/s={post_speed['states_expanded_per_sec']:.1f}", flush=True)

    # Give Rust the exact average wall time legacy actually consumed (equal wall budget).
    effective_wall = pre["mean_wall_spent_s"]
    print(f"Equalized per-window wall budget for r2/r3 = {effective_wall:.4f}s (legacy actual mean spent)", flush=True)
    post_full = measure_rust(windows, "full", effective_wall, rules_full=True)
    print(f"Post Rust full+discovered: mean_sav={post_full['mean_saving']:.4f}, wall_mean={post_full['mean_wall_actual_s']:.3f}s", flush=True)

    tz = tzap_window_savings(windows)
    pre_wins = 0
    post_wins = 0
    tz_valid = 0
    for i in range(len(windows)):
        t_sav = tz[i]["tzap_saving"]
        if tz[i]["valid_equiv"] and t_sav is not None:
            tz_valid += 1
            if pre[i]["pre_saving_1s_budget"] > t_sav:
                pre_wins += 1
            if post_full["rows"][i]["post_saving"] > t_sav:
                post_wins += 1

    RESULTS.mkdir(parents=True, exist_ok=True)
    speedup = pre["states_expanded_per_sec"] and (post_speed["states_expanded_per_sec"] / pre["states_expanded_per_sec"])
    (RESULTS / "engine_speedup.json").write_text(
        json.dumps({
            "n_windows": len(windows),
            "rule_scope_matched": args.rule_scope,
            "pre_states_per_sec": pre["states_expanded_per_sec"],
            "post_states_per_sec": post_speed["states_expanded_per_sec"],
            "speedup_factor": speedup,
            "r1_ratio": speedup,
            "raw_pre": {k: v for k, v in pre.items() if k != "rows"},
            "raw_post": {k: v for k, v in post_speed.items() if k != "rows"},
        }, indent=2) + "\n",
        encoding="utf-8",
    )

    r2 = (post_full["mean_saving"] / pre["mean_saving_1s_budget"]) if pre["mean_saving_1s_budget"] > 0 else None
    r3 = (post_wins + 0.5) / (pre_wins + 0.5)
    (RESULTS / "window_budget_compare.json").write_text(
        json.dumps({
            "n_windows": len(windows),
            "wall_budget_s_target": args.wall_budget,
            "pre_mean_wall_actual_s": pre["mean_wall_spent_s"],
            "post_mean_wall_actual_s": post_full["mean_wall_actual_s"],
            "wall_budget_s": effective_wall,
            "pre_mean_saving": pre["mean_saving_1s_budget"],
            "post_mean_saving": post_full["mean_saving"],
            "r2_ratio": r2,
            "pre_wins_vs_tzap": pre_wins,
            "post_wins_vs_tzap": post_wins,
            "tzap_valid_windows": tz_valid,
            "pre_win_rate_vs_tzap": pre_wins / max(1, tz_valid),
            "post_win_rate_vs_tzap": post_wins / max(1, tz_valid),
            "r3_ratio": r3,
            "pre_rows": pre["rows"],
            "post_rows": post_full["rows"],
            "tzap_rows": tz,
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"r1 (throughput) = {speedup:.2f}x | r2 (saving) = {r2} | r3 (win ratio) = {r3:.3f}x (pre_wins={pre_wins}, post_wins={post_wins} / {tz_valid} valid tzap)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
