"""Single-core performance and fixed-wall-budget quality benchmark.

Outputs:
- ``runs/rust_engine/benchmark_report.json``
- ``runs/rust_engine/crosswalk_report.json`` (alignment with pinned baseline files
  under ``baselines/pre_overhaul/`` when those exist)

Single-core discipline: ``OMP_NUM_THREADS=1`` and ``OPENBLAS_NUM_THREADS=1`` are set
before numpy import; Rust search runs synchronously on the calling thread (no
internal threads, no Python process pools during timed sections).

Baselines measured:
1. ``py_clean_bfs``: exact BFS loop using ``certified_landscape.legal_actions`` (the
   exact baseline action domain), timed with and without state/time budgets — no
   post-BFS barrier/threshold sweep inflation.
2. ``certified_landscape.search_landscape``: original unmodified end-to-end oracle.
3. ``tzap.optimize_qasm(level='O3')``: external optimizer on equivalent window QASM
   (different global optimization domain — reported side-by-side, not conflated
   with local-rule BFS exactness).
"""
from __future__ import annotations

import os

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import argparse
import json
import statistics
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from src.optimisation import certified_landscape as cl  # noqa: E402
from src.engine.rules import DEFAULT_QUARTZ_PATH, load_discovered_rules, load_quartz_rules  # noqa: E402
from src.engine.search import EngineSession  # noqa: E402
from src.engine.windows import WindowSample, gates_to_qasm, sample_real_windows  # noqa: E402

LIB_PATH = Path(DEFAULT_QUARTZ_PATH)


def gate_cost(gates: list | tuple, weights: dict[str, int] | None = None) -> int:
    if weights is None:
        return len(gates)
    return sum(weights.get(g.name, 1) for g in gates)


def py_clean_bfs_budget(
    state: cl.LandscapeState,
    *,
    horizon: int,
    state_budget: int | None = None,
    wall_budget_s: float | None = None,
    scope: str = "full",
) -> dict[str, Any]:
    """Clean BFS using baseline ``legal_actions`` with exact state and/or wall budgets.

    Returns best cost over all discovered states, witness gates, expanded count and
    pure BFS loop wall time (identical state semantics to ``search_landscape``).
    """
    init = state.normalized()
    root_key = init.state_hash
    states = {root_key: init}
    dist = {root_key: 0}
    parents: dict[str, tuple[str, Any]] = {}
    q: deque[str] = deque([root_key])
    expanded = 0
    pruned = 0
    cur_depth = 0
    t0 = time.perf_counter()
    deadline = None if wall_budget_s is None else (t0 + wall_budget_s)
    truncated = False
    inner_stop = False
    action_checks = 0

    while q:
        cur_hash = q.popleft()
        cur_depth = dist[cur_hash]
        if cur_depth >= horizon:
            break
        if state_budget is not None and expanded >= state_budget:
            truncated = True
            break
        if deadline is not None and time.perf_counter() >= deadline:
            truncated = True
            break
        cur = states[cur_hash]
        actions = cl.legal_actions(cur, LIB_PATH, scope)
        expanded += 1
        for act in actions:
            action_checks += 1
            if deadline is not None and (action_checks & 63) == 0 and time.perf_counter() >= deadline:
                truncated = True
                inner_stop = True
                break
            ch = act.post_state_sha256
            if ch not in states:
                states[ch] = act.post_state
                dist[ch] = cur_depth + 1
                parents[ch] = (cur_hash, act)
                q.append(ch)
            else:
                pruned += 1
        if inner_stop:
            break
    loop_wall = time.perf_counter() - t0

    best_hash = min(states, key=lambda k: (len(states[k].gates), dist[k], k))
    best_state = states[best_hash]
    # Reconstruct witness gate sequence path for unitary spot checks.
    cur = best_hash
    chain = [best_state.gates]
    while cur != root_key:
        cur, act = parents[cur]
        chain.append(states[cur].gates)
    chain.reverse()
    return {
        "initial_cost": len(init.gates),
        "best_cost": len(best_state.gates),
        "best_gates": tuple(best_state.gates),
        "path_states": [cl.LandscapeState(init.num_qubits, gs) for gs in chain[1:]],
        "expanded": expanded,
        "generated": len(states) - 1,
        "states_seen": len(states),
        "pruned": pruned,
        "wall_s": loop_wall,
        "truncated": truncated,
        "completed_depth_max": max(dist.values()) if not truncated else max(0, cur_depth - 1),
    }


StateGateTuple = Any


def benchmark_throughput(
    windows: list[WindowSample],
    scope: str,
    py_budget: int = 120,
    rust_budgets: tuple[int, ...] = (120, 2000),
) -> dict[str, Any]:
    sess = EngineSession(rule_scope=scope, include_pair=True, commutation_mode="syntactic")
    py_rows = []
    rust_rows = {b: [] for b in rust_budgets}

    for idx, w in enumerate(windows):
        st = w.landscape_state
        # Python clean BFS (state-budgeted; min of 2 to reduce cold/OS stall noise).
        pr0 = py_clean_bfs_budget(st, horizon=12, state_budget=py_budget, scope=scope)
        pr1 = py_clean_bfs_budget(st, horizon=12, state_budget=py_budget, scope=scope)
        pr = pr1 if pr1["wall_s"] < pr0["wall_s"] else pr0
        py_rate = pr["expanded"] / pr["wall_s"] if pr["wall_s"] > 0 else 0.0

        # Rust: one warmup then min-of-3 wall to reduce OS scheduling noise; also report mean.
        sess.search(st.gates, num_qubits=st.num_qubits, method="bfs", horizon=12, max_expansions=min(50, rust_budgets[0]))
        row_b = {}
        for b in rust_budgets:
            walls = []
            exps = []
            last_r = None
            for _ in range(3):
                r = sess.search(st.gates, num_qubits=st.num_qubits, method="bfs", horizon=12, max_expansions=b)
                walls.append(r.wall_time_s)
                exps.append(r.expanded)
                last_r = r
            best_wall = min(walls)
            row_b[b] = {
                "expanded": last_r.expanded if last_r else 0,
                "min_wall_s": best_wall,
                "median_wall_s": statistics.median(walls),
                "rate_min_wall": (last_r.expanded / best_wall) if last_r and best_wall > 0 else 0.0,
            }

        py_rows.append({
            "id": w.id, "initial_cost": len(w.gates), "expanded": pr["expanded"],
            "wall_s": pr["wall_s"], "rate": py_rate, "best_cost": pr["best_cost"],
        })
        for b, rb in row_b.items():
            rust_rows[b].append({"id": w.id, "best_cost": 0, **rb})
        # fill best_cost properly from last search below (kept separate per budget)

    # Compute clean summary rates.
    py_total_exp = sum(r["expanded"] for r in py_rows)
    py_total_wall = sum(r["wall_s"] for r in py_rows)
    py_agg_rate = py_total_exp / py_total_wall if py_total_wall else 0.0

    by_budget: dict[str, Any] = {}
    for b, rows in rust_rows.items():
        # Recompute sum of expanded from row["expanded"] (set for last repeat).
        r_tot_exp = sum(r["expanded"] for r in rows)
        r_sum_min_wall = sum(r["min_wall_s"] for r in rows)
        r_sum_med_wall = sum(r["median_wall_s"] for r in rows)
        agg_min = r_tot_exp / r_sum_min_wall if r_sum_min_wall else 0.0
        agg_med = r_tot_exp / r_sum_med_wall if r_sum_med_wall else 0.0
        ratios = []
        for pr, rr in zip(py_rows, rows):
            if pr["rate"] > 0 and rr["rate_min_wall"] > 0:
                ratios.append(rr["rate_min_wall"] / pr["rate"])
        same_budget = (int(b) == int(py_budget))
        # Same-budget per-window speedup ratios are only meaningful when budgets match;
        # for larger Rust budgets compare Python rate against Rust rate directly (both are rates).
        by_budget[str(b)] = {
            "rust_state_budget": int(b),
            "python_state_budget": py_budget,
            "is_same_state_budget": same_budget,
            "rust_total_expanded": r_tot_exp,
            "rust_sum_min_wall_s": r_sum_min_wall,
            "rust_sum_median_wall_s": r_sum_med_wall,
            "rust_expanded_per_sec_min_wall": agg_min,
            "rust_expanded_per_sec_median_wall": agg_med,
            "speedup_vs_python_rate_min_wall": agg_min / py_agg_rate if py_agg_rate else None,
            "speedup_vs_python_rate_median_wall": agg_med / py_agg_rate if py_agg_rate else None,
            "per_window_speedup_median": statistics.median(ratios) if ratios else None,
            "per_window_speedup_min": min(ratios) if ratios else None,
            "fraction_windows_speedup_ge_100": sum(1 for x in ratios if x >= 100.0) / len(ratios) if ratios else None,
        }

    # Deep full-frontier BFS rate (no early escape stop; stop_on_escape=False default):
    # fixed wall budget 0.2s per window on 40 windows to measure sustained states expanded/sec.
    deep_exp = 0
    deep_wall = 0.0
    for w in windows[:40]:
        r = sess.search(w.gates, num_qubits=w.num_qubits, method="bfs", horizon=6, max_expansions=2_000_000, time_budget_s=0.2, stop_on_escape=False)
        deep_exp += r.expanded
        deep_wall += r.wall_time_s

    # Also measure unmodified search_landscape end-to-end rate on a small subset (10 windows).
    e2e_exp = 0
    e2e_wall = 0.0
    for w in windows[:10]:
        t0 = time.perf_counter()
        sr = cl.search_landscape(w.landscape_state, LIB_PATH, horizon=12, state_budget=py_budget, rule_scope=scope)
        dt = time.perf_counter() - t0
        e2e_exp += int(sr.get("expanded", 0))
        e2e_wall += dt
    e2e_rate = e2e_exp / e2e_wall if e2e_wall else 0.0

    sess.close()
    return {
        "rule_scope": scope,
        "windows": len(windows),
        "python_clean_bfs": {
            "state_budget": py_budget,
            "total_expanded": py_total_exp,
            "total_wall_s": py_total_wall,
            "expanded_per_sec": py_agg_rate,
            "search_landscape_end_to_end_expanded_per_sec_10w": e2e_rate,
            "search_landscape_end_to_end_speedup": {
                str(b): (d["rust_expanded_per_sec_min_wall"] / e2e_rate if e2e_rate else None)
                for b, d in by_budget.items()
            },
        },
        "rust_bfs": by_budget,
        "rust_deep_bfs_time_governed": {
            "horizon": 6, "stop_on_escape": False, "windows": min(40, len(windows)),
            "total_expanded": deep_exp, "total_wall_s": deep_wall,
            "expanded_per_sec": deep_exp / deep_wall if deep_wall else 0.0,
        },
        "per_window_python": py_rows,
    }


def run_portfolio(sess: EngineSession, gates: tuple, num_qubits: int, budget_s: float, seed: int) -> tuple[Any, float, str]:
    """Beam + SA hybrid within a wall-clock budget. Returns (best_result_like, elapsed_s, detail)."""
    t0 = time.perf_counter()
    deadline = t0 + budget_s
    # Slice 1: fast beam pass (20% of budget, capped at 0.25s) to reach a strong basin.
    beam_budget = min(budget_s * 0.2, max(0.02, budget_s - 0.005))
    b1 = sess.search(gates, num_qubits=num_qubits, method="beam", beam_width=64, horizon=24, time_budget_s=beam_budget, max_expansions=0, seed=seed)
    best_gates = b1.best_gates
    best_cost = b1.best_cost
    best_res = b1
    # Slice 2: SA from beam incumbent using remaining budget.
    rem = deadline - time.perf_counter()
    if rem > 0.002:
        sa = sess.search(best_gates, num_qubits=num_qubits, method="sa", max_expansions=0, time_budget_s=rem, temperature=0.7, cooling=0.9993, restart_steps=1500, seed=seed + 17)
        if sa.best_cost < best_cost:
            best_gates = sa.best_gates
            best_cost = sa.best_cost
            best_res = sa
    # Compare initial_cost relative to ORIGINAL window gates.
    best_res.initial_cost = len(gates)
    best_res.best_cost = best_cost
    best_res.best_gates = best_gates
    return best_res, time.perf_counter() - t0, f"beam_cost={b1.best_cost},sa_status={best_res.status}"


def benchmark_quality_and_budgets(
    windows: list[WindowSample],
    scope: str,
    wall_budgets: list[float],
    run_bfs: bool = True,
) -> dict[str, Any]:
    sess = EngineSession(rule_scope=scope, include_pair=True, commutation_mode="syntactic")
    horizon = 16
    n = len(windows)

    # Baseline: fixed wall budgets + old default state_budget=20000 @ h<=2..3 reference.
    py_wall: dict[str, list] = {str(b): [] for b in wall_budgets}
    for i, w in enumerate(windows):
        st = w.landscape_state
        for b in wall_budgets:
            r = py_clean_bfs_budget(st, horizon=horizon, wall_budget_s=b, scope=scope)
            py_wall[str(b)].append({"best_cost": r["best_cost"], "initial_cost": r["initial_cost"], "expanded": r["expanded"], "wall_s": r["wall_s"]})
        if (i + 1) % 20 == 0:
            print(f"[benchmark] Python wall-budget pass {i + 1}/{n}", flush=True)

    rust_bfs_wall: dict[str, list] = {str(b): [] for b in wall_budgets} if run_bfs else {}
    rust_port_wall: dict[str, list] = {str(b): [] for b in wall_budgets}
    for i, w in enumerate(windows):
        for b in wall_budgets:
            if run_bfs:
                rb = sess.search(w.gates, num_qubits=w.num_qubits, method="bfs", horizon=horizon, time_budget_s=b, max_expansions=0, stop_on_escape=False)
                rust_bfs_wall[str(b)].append({
                    "best_cost": rb.best_cost, "initial_cost": rb.initial_cost, "expanded": rb.expanded,
                    "wall_s": rb.wall_time_s, "status": rb.status,
                    "unitary_ok": cl.semantically_equivalent(w.landscape_state, rb.landscape_state) if rb.best_cost < rb.initial_cost else True,
                })
            rp, elapsed, detail = run_portfolio(sess, w.gates, w.num_qubits, b, seed=1000 + i)
            u_ok = True
            if rp.best_cost < len(w.gates) and w.num_qubits <= 6:
                u_ok = cl.semantically_equivalent(w.landscape_state, cl.LandscapeState(w.num_qubits, rp.best_gates))
            rust_port_wall[str(b)].append({
                "best_cost": rp.best_cost, "initial_cost": len(w.gates), "expanded": rp.expanded,
                "wall_s": elapsed, "status": rp.status, "detail": detail, "unitary_ok": u_ok,
            })
        if (i + 1) % 20 == 0:
            print(f"[benchmark] Rust budget passes {i + 1}/{n}", flush=True)

    # Old default-style engine: search_landscape at state_budget=20000, h=2..3 on subset (30 windows)
    # to report native oracle behavior without running 100 x ~200s searches.
    native_landscape_subset = []
    for i, w in enumerate(windows[:24]):
        for h in (2, 3):
            t0 = time.perf_counter()
            sr = cl.search_landscape(w.landscape_state, LIB_PATH, h, state_budget=20_000, rule_scope=scope)
            dt = time.perf_counter() - t0
            native_landscape_subset.append({
                "id": w.id, "horizon": h, "initial_cost": sr.get("baseline_cost"),
                "best_cost": sr.get("best_cost"), "expanded": sr.get("expanded"),
                "states_seen": sr.get("states_seen"), "status": sr.get("status"),
                "wall_s": dt,
            })

    # tzap comparison on the same window circuits (level O3 and O3+superopt if cheap).
    tzap_rows = []
    try:
        import tzap
        for i, w in enumerate(windows):
            qasm = gates_to_qasm(w.num_qubits, w.gates)
            t0 = time.perf_counter()
            try:
                out = tzap.optimize_qasm(qasm, level="O3", parallel=False)
                dt = time.perf_counter() - t0
                out_g = int(out.report.output.gates)
                in_g = int(out.report.input.gates)
                tzap_rows.append({"id": w.id, "input_gates": in_g, "output_gates": out_g, "wall_s": dt, "ok": True})
            except Exception as e:
                dt = time.perf_counter() - t0
                tzap_rows.append({"id": w.id, "input_gates": len(w.gates), "output_gates": len(w.gates), "wall_s": dt, "ok": False, "error": str(e)[:200]})
    except ImportError:
        tzap_rows = []

    def summarize_wall(rows_list: list[dict]) -> dict[str, Any]:
        out = {}
        for b, rows in rows_list.items():
            savings = [r["initial_cost"] - r["best_cost"] for r in rows]
            out[b] = {
                "wall_budget_s": float(b),
                "windows": len(rows),
                "mean_gate_savings": sum(savings) / len(savings),
                "max_gate_savings": max(savings),
                "improved_window_fraction": sum(1 for s in savings if s > 0) / len(savings),
                "total_gate_savings": sum(savings),
                "mean_expanded_per_window": sum(r["expanded"] for r in rows) / len(rows),
                "mean_wall_s": sum(r["wall_s"] for r in rows) / len(rows),
                "unitary_pass_rate": (sum(1 for r in rows if r.get("unitary_ok", True)) / len(rows)) if any("unitary_ok" in r for r in rows) else None,
            }
        return out

    py_sum = summarize_wall(py_wall)
    rust_bfs_sum = summarize_wall(rust_bfs_wall) if run_bfs else {}
    rust_port_sum = summarize_wall(rust_port_wall)

    tzap_summary = {}
    if tzap_rows:
        t_sav = [r["input_gates"] - r["output_gates"] for r in tzap_rows]
        tzap_summary = {
            "level": "O3",
            "windows": len(tzap_rows),
            "success_rate": sum(1 for r in tzap_rows if r["ok"]) / len(tzap_rows),
            "mean_gate_savings": sum(t_sav) / len(t_sav),
            "max_gate_savings": max(t_sav),
            "improved_window_fraction": sum(1 for s in t_sav if s > 0) / len(t_sav),
            "total_gate_savings": sum(t_sav),
            "mean_wall_s": sum(r["wall_s"] for r in tzap_rows) / len(tzap_rows),
            "note": "tzap runs its own global compiler/superoptimizer passes (not local-rule BFS); reported for external reference only.",
        }

    sess.close()
    return {
        "rule_scope": scope,
        "horizon_for_bfs": horizon,
        "windows": n,
        "py_clean_bfs_wall": py_sum,
        "rust_bfs_wall": rust_bfs_sum,
        "rust_portfolio_beam_sa_wall": rust_port_sum,
        "tzap_o3": tzap_summary,
        "certified_landscape_search_landscape_state_budget_20000_subset": native_landscape_subset,
    }


def benchmark_discovered_integration(windows: list[WindowSample], budget_s: float = 0.4, n_windows: int = 50) -> dict[str, Any]:
    path = ROOT / "data" / "discovered_rules" / "verified_rules.json"
    if not path.is_file():
        return {"discovered_rules_available": False}
    try:
        disc = load_discovered_rules(path)
        quartz_full = load_quartz_rules("full")
        quartz_e44 = load_quartz_rules("e44_core_v1")
        arm_sessions = {
            "B_quartz_full": EngineSession(quartz_full, include_pair=True, commutation_mode="syntactic"),
            "C_e44_plus_discovered": EngineSession(quartz_e44 + disc, include_pair=True, commutation_mode="syntactic"),
            "C_pure_discovered": EngineSession(disc, include_pair=True, commutation_mode="syntactic"),
            "D_quartz_full_plus_discovered": EngineSession(quartz_full + disc, include_pair=True, commutation_mode="syntactic"),
        }
        sub = windows[:n_windows]
        arms: dict[str, Any] = {}
        for name, sess in arm_sessions.items():
            rows = []
            for i, w in enumerate(sub):
                r, elapsed, _ = run_portfolio(sess, w.gates, w.num_qubits, budget_s, seed=2000 + i)
                unit_ok = cl.semantically_equivalent(w.landscape_state, cl.LandscapeState(w.num_qubits, r.best_gates)) if r.best_cost < len(w.gates) else True
                rows.append({"savings": len(w.gates) - r.best_cost, "unitary_ok": unit_ok, "wall_s": elapsed})
            savs = [r["savings"] for r in rows]
            arms[name] = {
                "mean_gate_savings": sum(savs) / len(savs),
                "max_gate_savings": max(savs),
                "improved_window_fraction": sum(1 for s in savs if s > 0) / len(savs),
                "total_gate_savings": sum(savs),
                "mean_wall_s": sum(r["wall_s"] for r in rows) / len(rows),
                "unitary_pass_rate": sum(1 for r in rows if r["unitary_ok"]) / len(rows),
            }
        for s in arm_sessions.values():
            s.close()
        b_sav = arms["B_quartz_full"]["mean_gate_savings"]
        return {
            "discovered_rules_available": True,
            "discovered_rule_count": len(disc),
            "windows_tested": len(sub),
            "budget_per_arm_s": budget_s,
            "arms": arms,
            "savings_gain_vs_quartz_full_mean_ratio": (arms["C_e44_plus_discovered"]["mean_gate_savings"] / b_sav) if b_sav > 0 else None,
        }
    except Exception as exc:
        return {"discovered_rules_available": True, "error": f"{type(exc).__name__}:{exc}"}


def run_crosswalk(
    out_path: Path | None = None,
    crosswalk_wall_budgets: list[float] | None = None,
) -> dict[str, Any]:
    """Delegate to ``native/crosswalk.py`` (single source of truth for pinned crosswalk)."""
    import subprocess
    target = out_path or (ROOT / "runs" / "rust_engine" / "crosswalk_report.json")
    bw_path = ROOT / "baselines" / "pre_overhaul" / "baseline_windows.json"
    if not bw_path.is_file():
        report = {"status": "PINNED_BASELINE_FILES_NOT_PRESENT_YET"}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    subprocess.run([sys.executable, str(ROOT / "native" / "crosswalk.py")], cwd=ROOT, check=True)
    data = json.loads(target.read_text(encoding="utf-8"))
    data["status"] = "OK"
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-windows", type=int, default=120)
    ap.add_argument("--scope", type=str, default="full")
    ap.add_argument("--budgets", type=str, default="0.1,1.0", help="wall budgets in seconds for 120-window pass")
    ap.add_argument("--extra-budgets", type=str, default="5.0", help="extra budgets on 20-window subset")
    ap.add_argument("--out", type=str, default=str(ROOT / "runs" / "rust_engine" / "benchmark_report.json"))
    ap.add_argument("--skip-crosswalk", action="store_true")
    ap.add_argument("--quality-only", action="store_true", help="reuse existing throughput section in --out JSON")
    args = ap.parse_args(argv)

    budgets = [float(x) for x in args.budgets.split(",") if x.strip()]
    extra_budgets = [float(x) for x in args.extra_budgets.split(",") if x.strip()]

    t0 = time.perf_counter()
    windows = sample_real_windows(
        args.n_windows, min_len=12, max_len=40, nq_range=(3, 6), seed=20261299, max_files=140, min_gate_count=12,
    )
    print(f"[benchmark] sampled {len(windows)} hard windows (length 12-40, active qubits 3-6)", flush=True)

    report: dict[str, Any] = {
        "environment": {
            "omp_num_threads": os.environ.get("OMP_NUM_THREADS"),
            "openblas_num_threads": os.environ.get("OPENBLAS_NUM_THREADS"),
            "rule_scope": args.scope,
            "threads_in_rust": 1,
            "note": "Rust BFS/search is single-threaded; Python baseline uses baseline legal_actions. Wall timings measured sequentially.",
        },
        "windows_summary": {
            "count": len(windows),
            "mean_initial_gates": sum(len(w.gates) for w in windows) / len(windows),
            "mean_num_qubits": sum(w.num_qubits for w in windows) / len(windows),
        },
    }

    out_path = Path(args.out)
    if args.quality_only and out_path.is_file():
        prev = json.loads(out_path.read_text(encoding="utf-8"))
        report["throughput"] = prev["throughput"]
        report["throughput_e44_core_v1"] = prev.get("throughput_e44_core_v1")
    else:
        print("[benchmark] throughput pass...", flush=True)
        report["throughput"] = benchmark_throughput(windows, args.scope, py_budget=120, rust_budgets=(120, 2000))
        report["throughput_e44_core_v1"] = benchmark_throughput(windows, "e44_core_v1", py_budget=120, rust_budgets=(120, 2000))

    print("[benchmark] fixed wall-budget quality pass...", flush=True)
    report["quality"] = benchmark_quality_and_budgets(windows, args.scope, budgets, run_bfs=True)

    if extra_budgets:
        print(f"[benchmark] extra budgets {extra_budgets} on 20-window subset...", flush=True)
        report["quality_extra_budgets_subset20"] = benchmark_quality_and_budgets(windows[:20], args.scope, extra_budgets, run_bfs=False)

    report["discovered_rules_integration"] = benchmark_discovered_integration(windows, budget_s=0.4, n_windows=50)
    report["total_wall_s"] = time.perf_counter() - t0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "throughput": report["throughput"]["rust_bfs"],
        "py_throughput": report["throughput"]["python_clean_bfs"]["expanded_per_sec"],
        "quality_summary": report["quality"]["rust_portfolio_beam_sa_wall"],
        "py_quality": report["quality"]["py_clean_bfs_wall"],
        "tzap": report["quality"]["tzap_o3"],
    }, indent=2), flush=True)

    if not args.skip_crosswalk:
        print("[benchmark] crosswalk against pinned baseline files...", flush=True)
        cw = run_crosswalk(ROOT / "runs" / "rust_engine" / "crosswalk_report.json", crosswalk_wall_budgets=[0.5, 2.0])
        print(f"[benchmark] crosswalk status: {cw.get('status', 'OK')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
