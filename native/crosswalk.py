"""Exact-window crosswalk against baselines/pre_overhaul/{baseline_windows,engine_baseline}.json.

Runs single-threaded (OMP/OPENBLAS/MKL = 1) in one process on the 200 pinned windows,
using the pinned baseline's own `rule_scope` (e44_core_v1) and syntactic commutation.

Outputs runs/rust_engine/crosswalk_report.json.
"""
from __future__ import annotations

import os

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import json
import statistics
import sys
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimisation import certified_landscape as cl  # noqa: E402
from src.engine.rules import DEFAULT_QUARTZ_PATH  # noqa: E402
from src.engine.search import EngineSession  # noqa: E402
from src.engine.windows import WindowSample, gates_to_qasm  # noqa: E402

LIB = Path(DEFAULT_QUARTZ_PATH)


def clean_py_bfs_h3(state: cl.LandscapeState, horizon: int, budget: int, scope: str) -> tuple[int, int, float]:
    states = {state.state_hash: state}
    dist = {state.state_hash: 0}
    q: deque[str] = deque([state.state_hash])
    expanded = 0
    t0 = time.perf_counter()
    while q:
        h = q.popleft()
        d = dist[h]
        if d >= horizon:
            break
        if expanded >= budget:
            break
        cur = states[h]
        expanded += 1
        for a in cl.legal_actions(cur, LIB, scope):
            ch = a.post_state_sha256
            if ch not in states:
                states[ch] = a.post_state
                dist[ch] = d + 1
                q.append(ch)
    return expanded, min(len(s.gates) for s in states.values()), time.perf_counter() - t0


def portfolio(sess: EngineSession, gates, nq: int, budget_s: float, seed: int):
    t0 = time.perf_counter()
    deadline = t0 + budget_s
    b1 = sess.search(gates, num_qubits=nq, method="beam", beam_width=64, horizon=24,
                     time_budget_s=min(budget_s * 0.25, 0.2), max_expansions=0, seed=seed)
    best_g, best_c = b1.best_gates, b1.best_cost
    best_r = b1
    rem = deadline - time.perf_counter()
    if rem > 0.002:
        sa = sess.search(best_g, num_qubits=nq, method="sa", max_expansions=0, time_budget_s=rem,
                         temperature=0.7, cooling=0.9993, restart_steps=1200, seed=seed + 31)
        if sa.best_cost < best_c:
            best_g, best_c, best_r = sa.best_gates, sa.best_cost, sa
    return best_g, best_c, time.perf_counter() - t0


def main() -> int:
    t_start = time.perf_counter()
    bdir = ROOT / "baselines" / "pre_overhaul"
    bw = json.loads((bdir / "baseline_windows.json").read_text(encoding="utf-8"))
    eb = json.loads((bdir / "engine_baseline.json").read_text(encoding="utf-8"))
    scope = eb.get("rule_scope", "e44_core_v1")
    raw_ws = bw["windows"]

    windows: list[WindowSample] = []
    states: list[cl.LandscapeState] = []
    for item in raw_ws:
        gs = tuple(cl.StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in item["gates"])
        nq = int(item["num_qubits"])
        states.append(cl.LandscapeState(nq, gs))
        windows.append(WindowSample(str(item.get("window_id", f"W{len(windows):03d}")), str(item.get("family", "")), nq, gs, int(item.get("window_start", 0)), len(gs)))
    print(f"[crosswalk] loaded {len(windows)} pinned windows, scope={scope}", flush=True)

    sess = EngineSession(rule_scope=scope, include_pair=True, commutation_mode="syntactic")

    # 1. In-process Python baseline at identical config (search_landscape H=3, budget 20000).
    py_land_exp = 0
    py_land_t0 = time.perf_counter()
    py_savings = []
    py_best_costs = []
    py_escapes = 0
    for st in states:
        r = cl.search_landscape(st, LIB, 3, state_budget=20000, rule_scope=scope)
        py_land_exp += int(r["expanded"])
        py_best_costs.append(int(r["best_cost"]))
        py_savings.append(len(st.gates) - int(r["best_cost"]))
        if r["status"] == "EXACT_ESCAPE":
            py_escapes += 1
    py_land_wall = time.perf_counter() - py_land_t0
    py_land_rate = py_land_exp / py_land_wall

    # Clean Python BFS loop only (no barrier sweep) at same horizon/budget.
    c_exp = 0
    c_wall = 0.0
    for st in states:
        e, _, w = clean_py_bfs_h3(st, 3, 20000, scope)
        c_exp += e
        c_wall += w
    py_clean_rate = c_exp / c_wall

    # 2. Rust BFS identical config, 1 warmup + 3 timed passes (min & median aggregate).
    sess.search(states[0].gates, num_qubits=states[0].num_qubits, method="bfs", horizon=3, max_expansions=20000)
    rust_inner_walls = []
    rust_e2e_walls = []
    for _ in range(3):
        ti0 = time.perf_counter()
        te0 = time.perf_counter()
        inner_sum = 0.0
        exps = 0
        savs = []
        esc = 0
        for st in states:
            r = sess.search(st.gates, num_qubits=st.num_qubits, method="bfs", horizon=3, max_expansions=20000, stop_on_escape=False)
            inner_sum += r.wall_time_s
            exps += r.expanded
            savs.append(len(st.gates) - r.best_cost)
            if r.best_cost < r.initial_cost:
                esc += 1
        e2e_wall = time.perf_counter() - te0
        rust_inner_walls.append((inner_sum, exps, savs, esc))
        rust_e2e_walls.append((e2e_wall, exps))

    # Best (min total wall) pass for rate summary.
    best_pass = min(rust_inner_walls, key=lambda x: x[0])
    r_inner_wall_min = best_pass[0]
    r_e2e_wall_min = min(w for w, _ in rust_e2e_walls)
    tot_exp = best_pass[1]
    r_inner_rate = tot_exp / r_inner_wall_min
    r_e2e_rate = tot_exp / r_e2e_wall_min
    pinned_rate = float(eb.get("states_expanded_per_sec") or eb["search_landscape_h3"]["states_expanded_per_sec"])

    throughput = {
        "rule_scope": scope,
        "horizon": 3,
        "state_budget": 20000,
        "windows": len(windows),
        "pinned_engine_baseline_json": {
            "states_expanded_per_sec": pinned_rate,
            "mean_saving": eb["search_landscape_h3"]["mean_saving_h3_config"],
            "escape_count": eb["search_landscape_h3"]["improved_windows_count"],
        },
        "in_process_python_search_landscape": {
            "total_expanded": py_land_exp, "total_wall_s": py_land_wall,
            "states_expanded_per_sec": py_land_rate,
            "mean_saving": sum(py_savings) / len(py_savings), "escape_count": py_escapes,
        },
        "python_clean_bfs_loop_no_postprocess": {
            "total_expanded": c_exp, "total_wall_s": c_wall,
            "states_expanded_per_sec": py_clean_rate,
        },
        "rust_bfs_full_horizon_stop_on_escape_false": {
            "total_expanded_per_pass": tot_exp,
            "min_inner_ffi_wall_s": r_inner_wall_min,
            "inner_ffi_states_per_sec": r_inner_rate,
            "min_end_to_end_python_wall_s": r_e2e_wall_min,
            "end_to_end_states_per_sec": r_e2e_rate,
            "mean_saving": sum(best_pass[2]) / len(best_pass[2]),
            "escape_count": best_pass[3],
            "cost_match_vs_inprocess_python_windows": sum(
                1 for i, st in enumerate(states)
                if len(st.gates) - best_pass[2][i] == py_best_costs[i]
            ),
        },
        "speedup_inner_vs_pinned": r_inner_rate / pinned_rate,
        "speedup_end_to_end_vs_pinned": r_e2e_rate / pinned_rate,
        "speedup_inner_vs_inprocess_py_search_landscape": r_inner_rate / py_land_rate,
        "speedup_inner_vs_py_clean_bfs_loop": r_inner_rate / py_clean_rate,
    }
    print(f"[crosswalk] throughput speedups inner/pinned={throughput['speedup_inner_vs_pinned']:.1f}x, end2end/pinned={throughput['speedup_end_to_end_vs_pinned']:.1f}x", flush=True)

    # 3. Exact horizon depth limits under 0.5s and 2.0s wall budgets (baseline comparable).
    horizon_limits: dict[str, dict] = {}
    for bkey in ("0.5", "2.0"):
        b = float(bkey)
        per_h = {}
        for H in range(2, 13):
            n_exact = 0
            savs = []
            walls = []
            for st in states:
                r = sess.search(st.gates, num_qubits=st.num_qubits, method="bfs", horizon=H, max_expansions=20000, time_budget_s=b, stop_on_escape=False)
                complete = r.exactness == "EXACT_FINITE_HORIZON"
                if complete:
                    n_exact += 1
                savs.append(len(st.gates) - r.best_cost)
                walls.append(r.wall_time_s)
            per_h[str(H)] = {
                "exact_complete_pct": 100.0 * n_exact / len(states),
                "mean_saving": sum(savs) / len(savs),
                "mean_wall_ms": sum(walls) / len(walls) * 1000.0,
            }
            # Early stop scanning higher horizons once exact completion collapses <50% and H>=8.
            if H >= 8 and per_h[str(H)]["exact_complete_pct"] < 50.0:
                break
        h100 = max([int(h) for h, v in per_h.items() if v["exact_complete_pct"] >= 100.0] or [0])
        h90 = max([int(h) for h, v in per_h.items() if v["exact_complete_pct"] >= 90.0] or [0])
        horizon_limits[bkey] = {
            "max_horizon_100pct_exact_complete": h100,
            "max_horizon_90pct_exact_complete": h90,
            "per_horizon": per_h,
            "baseline_pinned_summary": {k: v for k, v in eb["horizon_exact_depth_limits"][bkey].items() if k != "per_horizon"},
        }
        print(f"[crosswalk] exact horizon limits at {bkey}s: 100% H={h100}, 90% H={h90}", flush=True)

    # 4. Fixed wall-budget quality at 0.5s, 1.0s, 2.0s on all 200 windows (Rust portfolio).
    wall_quality: dict[str, dict] = {}
    for b in (0.5, 1.0, 2.0):
        savs = []
        walls = []
        unit_ok_cnt = 0
        for i, st in enumerate(states):
            bg, bc, dt = portfolio(sess, st.gates, st.num_qubits, b, seed=5000 + i)
            savs.append(len(st.gates) - bc)
            walls.append(dt)
            u_ok = True
            if bc < len(st.gates):
                u_ok = cl.semantically_equivalent(st, cl.LandscapeState(st.num_qubits, bg))
            if u_ok:
                unit_ok_cnt += 1
        wall_quality[str(b)] = {
            "wall_budget_s": b,
            "windows": len(states),
            "mean_gate_savings": sum(savs) / len(savs),
            "max_gate_savings": max(savs),
            "improved_window_fraction": sum(1 for s in savs if s > 0) / len(savs),
            "mean_wall_s": sum(walls) / len(walls),
            "unitary_pass_rate": unit_ok_cnt / len(states),
        }
        print(f"[crosswalk] portfolio budget {b}s: mean savings={wall_quality[str(b)]['mean_gate_savings']:.3f}, mean wall={wall_quality[str(b)]['mean_wall_s']:.3f}s", flush=True)

    # tzap O3 on the same 200 windows (external reference).
    import tzap
    t_sav = []
    t_walls = []
    for w in windows:
        qasm = gates_to_qasm(w.num_qubits, w.gates)
        t0 = time.perf_counter()
        out = tzap.optimize_qasm(qasm, level="O3", parallel=False)
        dt = time.perf_counter() - t0
        t_sav.append(len(w.gates) - int(out.report.output.gates))
        t_walls.append(dt)
    tzap_summary = {
        "level": "O3",
        "mean_gate_savings": sum(t_sav) / len(t_sav),
        "max_gate_savings": max(t_sav),
        "improved_window_fraction": sum(1 for s in t_sav if s > 0) / len(t_sav),
        "mean_wall_s": sum(t_walls) / len(t_walls),
        "pinned_baseline_census_tzap_O3": {k: eb["external_baselines"]["tzap_O3"].get(k) for k in ("mean_saving_raw", "mean_saving_nam", "wall_ms_mean")},
    }

    report = {
        "baseline_windows_file": str(bdir / "baseline_windows.json"),
        "engine_baseline_file": str(bdir / "engine_baseline.json"),
        "windows": len(windows),
        "rule_scope": scope,
        "commutation_mode": "syntactic",
        "throughput": throughput,
        "exact_horizon_limits_vs_baseline_pinned": horizon_limits,
        "wall_budget_quality": wall_quality,
        "baseline_pinned_quality_reference": {
            "h3_state_budget_20000_mean_saving": eb["search_landscape_h3"]["mean_saving_h3_config"],
            "budget_1s_escalation_mean_saving": eb["budget_1s_saving"]["mean_saving_1s_budget"],
            "horizon_limits_best_mean_saving_0_5s": max(v["mean_saving"] for v in eb["horizon_exact_depth_limits"]["0.5"]["per_horizon"].values()),
            "horizon_limits_best_mean_saving_2_0s": max(v["mean_saving"] for v in eb["horizon_exact_depth_limits"]["2.0"]["per_horizon"].values()),
        },
        "tzap_o3": tzap_summary,
        "total_wall_s": time.perf_counter() - t_start,
    }
    out = ROOT / "runs" / "rust_engine" / "crosswalk_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("throughput", "wall_budget_quality", "baseline_pinned_quality_reference")}, indent=2)[:3500], flush=True)
    sess.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
