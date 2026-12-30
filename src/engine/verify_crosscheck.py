"""Cross-validation of the Rust engine against two independent Python references.

Defaults to 140 windows (90 real QASM + 50 random). Checks performed:
1. **Exact minimum cost agreement**:
   - Independent reference A: ``certified_landscape.search_landscape`` with
     ``state_budget=None`` (complete finite-horizon BFS on baseline legal_actions).
   - Independent reference B: pure-Python BFS keyed by hashable Python gate tuples
     (no JSON/SHA-256 keys) expanding ``certified_landscape.legal_actions``.
   - Rust BFS (``stop_on_escape=False``) at identical horizon and rule scope
     (both ``full`` and ``e44_core_v1`` checked). Per-window exact horizon is H=3
     when preflight keeps the frontier small, else H=2 (see ``--help``).
2. **Matrix-level unitary equivalence** (global phase tolerance ``1e-9``):
   - Best circuit vs initial circuit via ``|Tr(U_init^dag U_best)| / dim``.
   - Every intermediate state along ``path_states`` vs its predecessor (and vs initial).

Usage:
    python -m src.engine.verify_crosscheck [--workers 2] [--out PATH]
    python src/engine/verify_crosscheck.py --n-real 90 --n-random 50
"""
from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import json
import math
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

import sys
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.optimisation import certified_landscape as cl
from src.engine.rules import DEFAULT_QUARTZ_PATH
from src.engine.search import EngineSession
from src.engine.windows import random_windows, sample_real_windows

LIB_PATH = Path(DEFAULT_QUARTZ_PATH)


def tuple_key(gates) -> tuple:
    return tuple((g.name, tuple(g.qubits), None if g.angle is None else float(g.angle)) for g in gates)


def python_tuple_bfs(state: cl.LandscapeState, horizon: int, scope: str, library_path: Path = LIB_PATH) -> dict[str, Any]:
    """Independent pure-Python BFS using tuple keys (no JSON, no SHA)."""
    root = cl.LandscapeState(state.num_qubits, state.gates).normalized()
    states: dict[tuple, cl.LandscapeState] = {tuple_key(root.gates): root}
    depths: dict[tuple, int] = {tuple_key(root.gates): 0}
    q: deque[tuple] = deque([tuple_key(root.gates)])
    expanded = 0
    while q:
        k = q.popleft()
        cur = states[k]
        d = depths[k]
        if d >= horizon:
            continue
        expanded += 1
        for act in cl.legal_actions(cur, library_path, scope):
            ck = tuple_key(act.post_state.gates)
            if ck not in states:
                states[ck] = act.post_state
                depths[ck] = d + 1
                q.append(ck)
    best_cost = min(len(s.gates) for s in states.values())
    return {"best_cost": best_cost, "expanded": expanded, "states_seen": len(states)}


def _baseline_ref_task(payload: tuple) -> dict[str, Any]:
    state_dict, horizon, scope = payload
    st = cl.LandscapeState(
        int(state_dict["num_qubits"]),
        tuple(cl.StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in state_dict["gates"]),
    ).normalized()
    t0 = time.perf_counter()
    r = cl.search_landscape(st, LIB_PATH, horizon, state_budget=None, rule_scope=scope)
    dt = time.perf_counter() - t0
    b = python_tuple_bfs(st, horizon, scope)
    return {
        "horizon": horizon,
        "scope": scope,
        "status": r.get("status"),
        "resource_status": r.get("resource_status"),
        "best_cost": r.get("best_cost"),
        "expanded": r.get("expanded"),
        "wall_s": dt,
        "tuple_bfs_best_cost": b["best_cost"],
        "tuple_bfs_expanded": b["expanded"],
    }


def phase_overlap(u_init: np.ndarray, u_out: np.ndarray) -> float:
    dim = u_init.shape[0]
    return float(abs(np.trace(u_init.conj().T @ u_out)) / dim)


def unitary_check_state(state: cl.LandscapeState, u_init: np.ndarray, tol: float = 1e-9) -> tuple[bool, float]:
    u_out = cl.state_unitary(state)
    ov = phase_overlap(u_init, u_out)
    return ov >= 1.0 - tol, ov


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-real", type=int, default=90)
    ap.add_argument("--n-random", type=int, default=50)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", type=str, default=str(Path(__file__).resolve().parents[2] / "runs" / "rust_engine" / "crosscheck_report.json"))
    args = ap.parse_args(argv)

    t_start = time.perf_counter()
    real = sample_real_windows(args.n_real, min_len=6, max_len=20, nq_range=(2, 5), seed=20261230)
    rand = random_windows(args.n_random, nq_range=(2, 5), len_range=(6, 20), seed=20261231)
    windows = list(real) + list(rand)
    print(f"[crosscheck] sampled {len(windows)} windows (real={len(real)}, random={len(rand)})", flush=True)

    # Decide per-window exact horizon (target H=3, fall back to H=2 only if H=3 state
    # space would be excessive for pure-Python reference). Rust preflight is cheap.
    sessions = {
        "full": EngineSession(rule_scope="full", include_pair=True, commutation_mode="syntactic"),
        "e44_core_v1": EngineSession(rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic"),
    }

    plan: list[dict[str, Any]] = []
    for w in windows:
        st = w.landscape_state
        r_pre = sessions["full"].search(st.gates, num_qubits=st.num_qubits, method="bfs", horizon=3, max_expansions=20_000)
        horizon = 3 if (r_pre.exactness == "EXACT_FINITE_HORIZON" and r_pre.expanded <= 1200 and r_pre.states_seen <= 15_000) else 2
        plan.append({
            "window": w,
            "horizon": horizon,
            "rust_full_preflight_exp": r_pre.expanded,
        })

    h_counts: dict[int, int] = {}
    for p in plan:
        h_counts[p["horizon"]] = h_counts.get(p["horizon"], 0) + 1
    print(f"[crosscheck] horizon plan: {h_counts}", flush=True)

    # Run baseline reference tasks in worker processes (--workers, default 2).
    tasks_full = []
    tasks_e44 = []
    for p in plan:
        sd = {
            "num_qubits": p["window"].num_qubits,
            "gates": [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in p["window"].gates],
        }
        tasks_full.append((sd, p["horizon"], "full"))
        # e44_core_v1 at H=2 on all windows (or H=3 when plan H==2 to keep cost bounded)
        tasks_e44.append((sd, min(p["horizon"], 3) if p["horizon"] == 2 else 2, "e44_core_v1"))

    t_ref0 = time.perf_counter()
    workers = max(1, args.workers)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        refs_full = list(ex.map(_baseline_ref_task, tasks_full, chunksize=1))
        refs_e44 = list(ex.map(_baseline_ref_task, tasks_e44, chunksize=1))
    ref_wall = time.perf_counter() - t_ref0
    print(f"[crosscheck] reference searches completed in {ref_wall:.1f}s", flush=True)

    results: list[dict[str, Any]] = []
    mismatch_count = 0
    unitary_fail_count = 0
    h3_match = 0
    h3_total = 0

    for i, (p, rf, re44) in enumerate(zip(plan, refs_full, refs_e44)):
        w = p["window"]
        st = w.landscape_state
        nq = w.num_qubits
        u_init = cl.state_unitary(st)
        rec: dict[str, Any] = {"id": w.id, "source": w.source, "num_qubits": nq, "length": w.length, "scopes": {}}

        for scope, ref, rust_h in (
            ("full", rf, p["horizon"]),
            ("e44_core_v1", re44, tasks_e44[i][1]),
        ):
            rr = sessions[scope].search(
                st.gates, num_qubits=nq, method="bfs", horizon=rust_h,
                max_expansions=0, stop_on_escape=False,
            )
            cost_ok = rr.best_cost == ref["best_cost"]
            tuple_ok = ref["tuple_bfs_best_cost"] == rr.best_cost
            exp_ok = rr.expanded == ref["expanded"]
            ref_complete = ref["resource_status"] == "COMPLETE" and ref["tuple_bfs_expanded"] == ref["expanded"]

            # Unitary checks: best circuit + every step along witness path.
            best_state = cl.LandscapeState(nq, rr.best_gates)
            best_ok, best_ov = unitary_check_state(best_state, u_init, tol=1e-9)
            prev_state = st
            prev_u = u_init
            step_ok = True
            min_step_ov = best_ov
            for ps in rr.path_states:
                cur_u = cl.state_unitary(ps)
                step_ov = phase_overlap(prev_u, cur_u)
                min_step_ov = min(min_step_ov, step_ov)
                if step_ov < 1.0 - 1e-9 or phase_overlap(u_init, cur_u) < 1.0 - 1e-9:
                    step_ok = False
                prev_u = cur_u
            unitary_ok = bool(best_ok and step_ok and len(rr.path_states) == len(rr.path))

            # Also check heuristic methods quickly on this window and verify unitarity.
            heur = {}
            if scope == "full":
                for meth, kw in (
                    ("beam", {"beam_width": 32, "horizon": 8, "max_expansions": 3000}),
                    ("sa", {"horizon": 1, "max_expansions": 1500, "seed": i + 1, "temperature": 0.8}),
                    ("ida", {"horizon": 4, "max_expansions": 5000}),
                ):
                    hr = sessions[scope].search(st.gates, num_qubits=nq, method=meth, **kw)
                    h_state = cl.LandscapeState(nq, hr.best_gates)
                    h_ok, h_ov = unitary_check_state(h_state, u_init, tol=1e-9)
                    heur[meth] = {"cost": hr.best_cost, "unitary_ok": h_ok, "overlap": h_ov, "status": hr.status}
                    if not h_ok:
                        unitary_fail_count += 1

            if not (cost_ok and tuple_ok and ref_complete):
                mismatch_count += 1
            if not unitary_ok:
                unitary_fail_count += 1
            if scope == "full" and p["horizon"] == 3:
                h3_total += 1
                if cost_ok and tuple_ok and unitary_ok:
                    h3_match += 1

            rec["scopes"][scope] = {
                "horizon": rust_h,
                "initial_cost": rr.initial_cost,
                "rust_best_cost": rr.best_cost,
                "baseline_search_landscape_best_cost": ref["best_cost"],
                "tuple_bfs_best_cost": ref["tuple_bfs_best_cost"],
                "cost_match": cost_ok and tuple_ok,
                "expanded_rust": rr.expanded,
                "expanded_baseline": ref["expanded"],
                "expanded_match": exp_ok,
                "baseline_resource_status": ref["resource_status"],
                "rust_status": rr.status,
                "rust_exactness": rr.exactness,
                "unitary_ok": unitary_ok,
                "best_overlap": best_ov,
                "min_path_overlap": min_step_ov,
                "path_steps": len(rr.path),
                "baseline_wall_s": ref["wall_s"],
                "rust_wall_s": rr.wall_time_s,
                "heuristic_unitary": heur,
            }
        results.append(rec)
        if (i + 1) % 20 == 0:
            print(f"[crosscheck] verified {i + 1}/{len(windows)} windows; mismatches so far={mismatch_count}, unitary fails={unitary_fail_count}", flush=True)

    for s in sessions.values():
        s.close()

    scope_summaries = {}
    for scope in ("full", "e44_core_v1"):
        entries = [r["scopes"][scope] for r in results]
        n = len(entries)
        cm = sum(1 for e in entries if e["cost_match"])
        em = sum(1 for e in entries if e["expanded_match"])
        uo = sum(1 for e in entries if e["unitary_ok"])
        h_ok = sum(1 for e in entries for h in e.get("heuristic_unitary", {}).values() if h["unitary_ok"])
        h_tot = sum(len(e.get("heuristic_unitary", {})) for e in entries)
        scope_summaries[scope] = {
            "windows": n,
            "cost_match_count": cm,
            "cost_match_rate": cm / n,
            "expanded_count_match_rate": em / n,
            "final_unitary_pass_count": uo,
            "final_unitary_pass_rate": uo / n,
            "heuristic_unitary_pass_count": h_ok,
            "heuristic_unitary_total": h_tot,
            "heuristic_unitary_pass_rate": (h_ok / h_tot) if h_tot else 1.0,
            "baseline_total_wall_s": sum(e["baseline_wall_s"] for e in entries),
            "rust_total_wall_s": sum(e["rust_wall_s"] for e in entries),
        }

    report = {
        "summary": {
            "total_windows": len(windows),
            "real_windows": len(real),
            "random_windows": len(rand),
            "horizon_distribution": h_counts,
            "horizon3_exact_windows_total": h3_total,
            "horizon3_exact_windows_passed": h3_match,
            "mismatch_records": mismatch_count,
            "unitary_fail_records": unitary_fail_count,
            "scopes": scope_summaries,
            "unitary_global_phase_tolerance": 1e-9,
            "total_wall_s": time.perf_counter() - t_start,
            "reference_wall_s_parallel_2w": ref_wall,
        },
        "windows": results,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2), flush=True)
    return 0 if mismatch_count == 0 and unitary_fail_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
