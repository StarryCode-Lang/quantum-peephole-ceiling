"""Independent red-team audit of Claim 2: throughput speedup numbers.

Clean single process, BLAS threads=1 set before numpy import, >=2s warmup.
30 brand-new 20-gate windows (3-5 qubits), scopes full & e44_core_v1.
Measures:
- Python clean BFS loop end-to-end (legal_actions + visited set, no postprocessing)
- Python iter_legal_actions raw action-generation throughput (actions/s vs states/s)
- Baseline search_landscape end-to-end (full baseline tool with certificates/barrier)
- Rust EngineSession.search end-to-end Python wall and inner FFI wall (wall_time_s)
at matched horizon & max_expansions, verifying expanded/best_cost equality.
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json
import math
import random
import statistics
import sys
import time
from collections import deque
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from src.engine.search import EngineSession
from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    iter_legal_actions,
    legal_actions,
    search_landscape,
)

LIB = REPO / "data" / "rules" / "quartz_rule_library.json"
OUT_DIR = REPO / "verification_suite" / "redteam"


def py_clean_bfs(init, horizon, budget, scope):
    seen = {init.state_hash}
    q = deque([(init, 0)])
    expanded = 0
    n_actions = 0
    best_cost = init.cost
    while q:
        cur, d = q.popleft()
        if d >= horizon:
            continue
        if expanded >= budget:
            break
        actions = legal_actions(cur, LIB, scope, commutation_mode="syntactic")
        expanded += 1
        n_actions += len(actions)
        for a in actions:
            h = a.post_state_sha256
            if h not in seen:
                seen.add(h)
                q.append((a.post_state, d + 1))
                if a.post_state.cost < best_cost:
                    best_cost = a.post_state.cost
    return expanded, n_actions, best_cost


def main():
    rng = random.Random(777777)
    windows = []
    for i in range(30):
        nq = rng.randint(3, 5)
        gs = []
        for _ in range(20):
            name = rng.choice(["h", "x", "rz", "rx", "ry", "cx", "cx", "cz", "s", "t", "tdg"])
            qs = rng.sample(range(nq), 2) if name in ("cx", "cz") else [rng.randrange(nq)]
            ang = rng.uniform(-math.pi, math.pi) if name in ("rz", "rx", "ry") else None
            gs.append({"name": name, "qubits": qs, "angle": ang})
        st = LandscapeState(nq, tuple(StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in gs)).normalized()
        windows.append((nq, gs, st))

    configs = [
        ("h3_b20000", 3, 20000),
        ("h6_b1000", 6, 1000),
        ("h20_b120", 20, 120),
    ]

    # Warmup >= 2 seconds
    warm_init = windows[0][2]
    t_w0 = time.perf_counter()
    while time.perf_counter() - t_w0 < 2.2:
        for scope in ("full", "e44_core_v1"):
            py_clean_bfs(warm_init, 2, 50, scope)
    warm_sess = EngineSession(rules="full")
    for _ in range(20):
        warm_sess.search(windows[0][1], num_qubits=windows[0][0], method="bfs", horizon=3, max_expansions=1000)
    warm_sess.close()

    results = {}
    for scope in ("full", "e44_core_v1"):
        sess = EngineSession(rules=scope)
        scope_res = {}
        # Raw action generation benchmark on a fixed pool of states (no BFS bookkeeping)
        pool_states = [windows[i][2] for i in range(10)]
        t_a0 = time.perf_counter()
        n_raw_actions = 0
        for st in pool_states * 20:
            for _ in iter_legal_actions(st, LIB, scope):
                n_raw_actions += 1
        raw_action_s = n_raw_actions / (time.perf_counter() - t_a0)

        for cname, H, B in configs:
            py_rows = []
            sl_rows = []
            rust_rows = []
            for nq, gs, init in windows:
                # Python clean BFS: 3 repeats, min & median wall
                py_times = []
                for _ in range(3):
                    t0 = time.perf_counter()
                    exp_py, nact_py, best_py = py_clean_bfs(init, H, B, scope)
                    py_times.append(time.perf_counter() - t0)
                py_t_min = min(py_times)
                py_t_med = statistics.median(py_times)

                # Rust end-to-end outer wall: 5 repeats min & median
                rust_outer = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    r = sess.search(gs, num_qubits=nq, method="bfs", horizon=H, max_expansions=B, stop_on_escape=False)
                    rust_outer.append(time.perf_counter() - t0)
                r_outer_min = min(rust_outer)
                r_outer_med = statistics.median(rust_outer)
                r_inner_min = r.wall_time_s  # last run inner; also take from repeats below

                py_rows.append({
                    "exp": exp_py, "n_actions": nact_py, "best_cost": best_py,
                    "t_min": py_t_min, "t_med": py_t_med,
                    "exp_per_s_minwall": exp_py / py_t_min,
                    "act_per_s_minwall": nact_py / py_t_min,
                })
                rust_rows.append({
                    "exp": r.expanded, "generated": r.generated, "best_cost": r.best_cost,
                    "outer_min": r_outer_min, "outer_med": r_outer_med,
                    "inner_wall_last": r.wall_time_s, "end_to_end_prop_last": r.end_to_end_wall_s,
                    "expanded_match": r.expanded == exp_py, "best_cost_match": r.best_cost == best_py,
                })

            # search_landscape on H=3 B=20000 config for all 30 windows
            if cname == "h3_b20000":
                for nq, gs, init in windows:
                    t0 = time.perf_counter()
                    sl = search_landscape(init, LIB, horizon=H, state_budget=B, rule_scope=scope)
                    dt = time.perf_counter() - t0
                    sl_rows.append({"exp": sl["expanded"], "best_cost": sl["best_cost"], "t": dt, "rate": sl["expanded"] / dt})

            # Aggregate ratios (min-wall sums and median-wall sums)
            py_sum_exp = sum(p["exp"] for p in py_rows)
            py_sum_t_min = sum(p["t_min"] for p in py_rows)
            py_sum_t_med = sum(p["t_med"] for p in py_rows)
            rust_sum_exp = sum(p["exp"] for p in rust_rows)
            rust_sum_outer_min = sum(p["outer_min"] for p in rust_rows)
            rust_sum_outer_med = sum(p["outer_med"] for p in rust_rows)
            rust_sum_inner_last = sum(p["inner_wall_last"] for p in rust_rows)

            py_rate_min = py_sum_exp / py_sum_t_min
            rust_outer_rate_min = rust_sum_exp / rust_sum_outer_min
            rust_outer_rate_med = rust_sum_exp / rust_sum_outer_med
            rust_inner_rate = rust_sum_exp / rust_sum_inner_last

            per_w_outer_min_ratios = [
                (r["exp"] / r["outer_min"]) / (p["exp"] / p["t_min"])
                for r, p in zip(rust_rows, py_rows) if r["exp"] > 0 and p["exp"] > 0
            ]
            entry = {
                "n_windows": len(windows),
                "py_expanded_total": py_sum_exp,
                "rust_expanded_total": rust_sum_exp,
                "expanded_exact_match_fraction": sum(p["expanded_match"] for p in rust_rows) / len(windows),
                "best_cost_exact_match_fraction": sum(p["best_cost_match"] for p in rust_rows) / len(windows),
                "py_clean_bfs_states_per_s_minwall": py_rate_min,
                "py_clean_bfs_actions_per_s_minwall": sum(p["n_actions"] for p in py_rows) / py_sum_t_min,
                "py_raw_iter_actions_per_s_no_bfs": raw_action_s,
                "rust_end_to_end_states_per_s_outer_minwall": rust_outer_rate_min,
                "rust_end_to_end_states_per_s_outer_medianwall": rust_outer_rate_med,
                "rust_inner_ffi_states_per_s": rust_inner_rate,
                "speedup_end_to_end_vs_py_clean_bfs_minwall": rust_outer_rate_min / py_rate_min,
                "speedup_end_to_end_vs_py_clean_bfs_medianwall": rust_outer_rate_med / py_rate_min,
                "speedup_inner_ffi_vs_py_clean_bfs": rust_inner_rate / py_rate_min,
                "per_window_end_to_end_speedup_median": statistics.median(per_w_outer_min_ratios),
                "per_window_end_to_end_speedup_min": min(per_w_outer_min_ratios),
                "per_window_end_to_end_speedup_p10": sorted(per_w_outer_min_ratios)[len(per_w_outer_min_ratios) // 10],
            }
            if sl_rows:
                sl_rate = sum(s["exp"] for s in sl_rows) / sum(s["t"] for s in sl_rows)
                entry["py_search_landscape_states_per_s"] = sl_rate
                entry["py_search_landscape_expanded_total"] = sum(s["exp"] for s in sl_rows)
                entry["speedup_end_to_end_vs_search_landscape"] = rust_outer_rate_min / sl_rate
                entry["speedup_inner_ffi_vs_search_landscape"] = rust_inner_rate / sl_rate
            scope_res[cname] = entry
        sess.close()
        results[scope] = scope_res
        print(f"Scope {scope} done", flush=True)
        for cn, e in scope_res.items():
            print(cn, json.dumps({k: round(v, 2) if isinstance(v, float) else v for k, v in e.items()}), flush=True)

    (OUT_DIR / "claim2_speedup_results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
