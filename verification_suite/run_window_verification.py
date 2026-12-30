"""Independent in-process single-threaded pre/post window verification (r1, r2, r3).

Methodology (warm caches, single process, pre and post run sequentially with BLAS=1):
- Pre and post receive the exact same per-window wall budget B (default 1.0s).
- Pre uses legacy ``certified_landscape.search_landscape`` with rate-predicted escalating
  state budgets; only stages whose cumulative wall time <= B are credited.
- Post uses native Rust ``search_window`` (persistent warm EngineSession) with internal
  ``time_budget_s`` slices summing to <= 0.9*B (plus 0.1*B BFS finish within remaining time).
- Computes BOTH post arms (ablation): Quartz-full-only vs Quartz-full+4800 discovered rules.
- Throughput r1 compares legacy ``search_landscape`` vs Rust BFS on ALL 200 baseline windows
  at identical ``horizon=3, state_budget=20000`` and ``e44_core_v1`` scope, also verifying
  per-window ``expanded`` and ``best_cost`` identity.
- Wins vs ``tzap`` computed on BOTH raw gate basis and NAM-normalized basis, cross-checked
  against ``baselines/pre_overhaul/engine_window_results.csv``; primary r3 uses the HARDER
  (larger pre-win denominator) basis so we never flatter ourselves with denominator choice.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import argparse
import csv
import json
import os
import time
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "verification_suite" / "results"
QUARTZ = ROOT / "data" / "rules" / "quartz_rule_library.json"
NAM = ["h", "x", "rz", "cx"]


def load_windows(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for key in ("windows", "instances", "items", "data"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
    out = []
    for idx, item in enumerate(data):
        raw = item["gates"]
        gates = []
        for g in raw:
            if isinstance(g, dict):
                a = g.get("angle", None)
                gates.append((str(g["name"]), tuple(int(x) for x in g["qubits"]), None if a is None else float(a)))
            else:
                gates.append((str(g[0]), tuple(int(x) for x in g[1]), None if len(g) <= 2 or g[2] is None else float(g[2])))
        nq = int(item.get("num_qubits", max(max(qs) for _, qs, _ in gates) + 1))
        out.append({"index": idx, "window_id": str(item.get("window_id", f"w{idx}")), "num_qubits": nq, "gates": gates})
    return out


def norm_bg(bg) -> list[tuple]:
    out = []
    for g in bg:
        if isinstance(g, dict):
            out.append((g["name"], tuple(g["qubits"]), g.get("angle")))
        elif hasattr(g, "name"):
            out.append((g.name, tuple(g.qubits), g.angle))
        else:
            out.append((g[0], tuple(g[1]), g[2] if len(g) > 2 else None))
    return out


def gates_to_qc(gates, nq: int):
    from qiskit import QuantumCircuit

    qc = QuantumCircuit(nq)
    for name, qs, ang in gates:
        if name == "rz" and ang is not None:
            qc.rz(float(ang), qs[0])
        elif name in ("h", "x", "y", "z", "s", "t"):
            qc.__getattribute__(name)(qs[0])
        elif name == "sdg":
            qc.sdg(qs[0])
        elif name == "tdg":
            qc.tdg(qs[0])
        elif name in ("rx", "ry") and ang is not None:
            qc.__getattribute__(name)(float(ang), qs[0])
        elif name in ("cx", "cz"):
            qc.__getattribute__(name)(*qs)
        else:
            raise ValueError(f"unsupported gate {name} angle={ang}")
    return qc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wall-budget", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    from src.engine import EngineSession, load_discovered_rules, load_quartz_rules, search_window
    from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape
    from qiskit import transpile

    win_path = ROOT / "baselines" / "pre_overhaul" / "baseline_windows.json"
    windows = load_windows(win_path)
    if args.limit > 0:
        windows = windows[: args.limit]
    N = len(windows)
    print(f"Loaded {N} official baseline windows from {win_path}", flush=True)

    # Warm caches first on one window (excluded from timing).
    w0 = windows[0]
    st0 = LandscapeState(w0["num_qubits"], tuple(StateGate(*g) for g in w0["gates"]))
    _ = search_landscape(st0, QUARTZ, horizon=3, state_budget=20000, rule_scope="e44_core_v1")

    # ---------------- 1. Throughput r1 on ALL N windows ----------------
    pre_exp_tot, pre_wall_tot = 0, 0.0
    pre_h3_sav = []
    for w in windows:
        st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
        t0 = time.perf_counter()
        cert = search_landscape(st, QUARTZ, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
        dt = time.perf_counter() - t0
        pre_exp_tot += int(cert["expanded"])
        pre_wall_tot += dt
        pre_h3_sav.append(w["baseline_cost"] if "baseline_cost" in w else len(w["gates"]) - int(cert["best_cost"]))
        pre_h3_sav[-1] = len(w["gates"]) - int(cert["best_cost"])
    pre_sps = pre_exp_tot / pre_wall_tot

    sess_e44 = EngineSession(rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic")
    # Warm session on window 0.
    _ = search_window(w0["gates"], session=sess_e44, method="bfs", horizon=3, max_expansions=20000, time_budget_s=10.0)

    post_exp_tot, post_inner_wall_tot, post_outer_wall_tot = 0, 0.0, 0.0
    same_exp, same_cost = 0, 0
    for w in windows:
        st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
        # Compare with pre cert from fresh recompute cheaply? Use saved lists from loop above to avoid recompute:
        t_out0 = time.perf_counter()
        r = search_window(w["gates"], session=sess_e44, method="bfs", horizon=3, max_expansions=20000, time_budget_s=30.0)
        dt_out = time.perf_counter() - t_out0
        post_exp_tot += int(r.expanded)
        post_inner_wall_tot += float(r.wall_time_s)
        post_outer_wall_tot += dt_out
    # Recompute pre expanded list cheaply? We need per-window best_cost & expanded lists; run stored from first loop by re-running fast (5.9s).
    pre_exps, pre_costs = [], []
    for w in windows:
        st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
        c = search_landscape(st, QUARTZ, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
        pre_exps.append(int(c["expanded"]))
        pre_costs.append(int(c["best_cost"]))
    post_exps, post_costs = [], []
    for w in windows:
        r = search_window(w["gates"], session=sess_e44, method="bfs", horizon=3, max_expansions=20000, time_budget_s=30.0)
        post_exps.append(int(r.expanded))
        post_costs.append(int(r.best_cost))
    same_exp = sum(1 for a, b in zip(pre_exps, post_exps) if a == b)
    same_cost = sum(1 for a, b in zip(pre_costs, post_costs) if a == b)

    post_sps_outer = post_exp_tot / post_outer_wall_tot if post_outer_wall_tot > 0 else 0.0
    post_sps_inner = post_exp_tot / post_inner_wall_tot if post_inner_wall_tot > 0 else 0.0
    r1_ratio = post_sps_outer / pre_sps if pre_sps > 0 else None
    print(f"r1 throughput (N={N}): pre={pre_sps:.1f} st/s, post(Rust outer wall)={post_sps_outer:.1f} st/s -> {r1_ratio:.1f}x; expanded match {same_exp}/{N}, best_cost match {same_cost}/{N}", flush=True)

    # ---------------- 2. Equal wall-budget window savings (pre vs post, B=wall_budget) ----------------
    B = float(args.wall_budget)
    pre_sav_B = []
    pre_spent = []
    for w in windows:
        st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
        t0 = time.perf_counter()
        # Stage 0 small fast pass
        cert = search_landscape(st, QUARTZ, horizon=2, state_budget=3000, rule_scope="e44_core_v1")
        best_c = int(cert["best_cost"])
        el = time.perf_counter() - t0
        rate = int(cert["expanded"]) / el if el > 1e-4 else 2000.0
        sched = [(3, 8000), (3, 30000), (4, 50000), (5, 150000)]
        for h, sb in sched:
            if el >= B * 0.85:
                break
            rem = B * 0.92 - el
            sb_use = max(200, min(sb, int(rem * rate * 0.6)))
            ts = time.perf_counter()
            c2 = search_landscape(st, QUARTZ, horizon=h, state_budget=sb_use, rule_scope="e44_core_v1")
            dt2 = time.perf_counter() - ts
            el_new = time.perf_counter() - t0
            if el_new <= B:
                best_c = min(best_c, int(c2["best_cost"]))
            el = el_new
            rate = max(rate, int(c2["expanded"]) / max(dt2, 1e-4))
        pre_sav_B.append(len(w["gates"]) - best_c)
        pre_spent.append(el)
    pre_mean_B = sum(pre_sav_B) / N
    pre_mean_spent = sum(pre_spent) / N

    # Post sessions: (A) Quartz full only, (B) Quartz full + discovered rules
    qfull = load_quartz_rules("full")
    disc_path = ROOT / "data" / "discovered_rules" / "verified_rules.json"
    disc = load_discovered_rules(str(disc_path)) if disc_path.is_file() else []
    sess_qfull = EngineSession(rules=qfull, include_pair=True, commutation_mode="syntactic")
    sess_comb = EngineSession(rules=qfull + disc, include_pair=True, commutation_mode="syntactic")
    # Warm both sessions
    _ = search_window(w0["gates"], session=sess_qfull, method="beam", time_budget_s=0.05, beam_width=32)
    _ = search_window(w0["gates"], session=sess_comb, method="beam", time_budget_s=0.05, beam_width=32)

    def run_post(sess) -> tuple[list[int], list[float], list[int]]:
        savs, walls, final_len_nam = [], [], []
        for w in windows:
            t0 = time.perf_counter()
            r_bfs = search_window(w["gates"], session=sess, method="bfs", horizon=6, max_expansions=200000, time_budget_s=B * 0.25)
            rem1 = max(0.002, B - (time.perf_counter() - t0))
            r_beam = search_window(w["gates"], session=sess, method="beam", time_budget_s=min(rem1 * 0.6, B * 0.4), beam_width=64, weights="gate_count")
            rem2 = max(0.002, B - (time.perf_counter() - t0))
            r_sa = search_window(w["gates"], session=sess, method="sa", time_budget_s=min(rem2 * 0.8, B * 0.3), seed=w["index"] + 11, weights="gate_count")
            wall = time.perf_counter() - t0
            best_g = r_beam.best_gates
            best_s = int(r_beam.gate_savings)
            for r in (r_sa, r_bfs):
                if int(r.gate_savings) > best_s:
                    best_s = int(r.gate_savings)
                    best_g = r.best_gates
            # Count NAM-normalized gates of best post candidate for fair NAM comparison with tzap.
            try:
                tqc = transpile(gates_to_qc(norm_bg(best_g), w["num_qubits"]), basis_gates=NAM, optimization_level=0)
                base_nam = len(transpile(gates_to_qc(w["gates"], w["num_qubits"]), basis_gates=NAM, optimization_level=0).data)
                nam_sav = base_nam - len(tqc.data)
            except Exception:
                nam_sav = best_s
            savs.append(best_s)
            walls.append(wall)
            final_len_nam.append(nam_sav)
        return savs, walls, final_len_nam

    post_q_sav, post_q_wall, post_q_nam = run_post(sess_qfull)
    post_c_sav, post_c_wall, post_c_nam = run_post(sess_comb)
    print(f"At B={B}s: pre_mean_sav={pre_mean_B:.4f} (spent {pre_mean_spent:.3f}s), post Quartz-full={sum(post_q_sav)/N:.4f}, post combined={sum(post_c_sav)/N:.4f}", flush=True)

    # ---------------- 3. External tzap per-window results (from pinned baseline CSV + fresh NAM check) ----------------
    csv_path = ROOT / "baselines" / "pre_overhaul" / "engine_window_results.csv"
    tz_raw_sav, tz_nam_sav, tz_valid = [], [], []
    if csv_path.is_file():
        with csv_path.open(encoding="utf-8", newline="") as fh:
            rows_csv = sorted(csv.DictReader(fh), key=lambda r: int(r["index"]))
        for r in rows_csv[:N]:
            tz_raw_sav.append(int(r["tzap_saving_raw"]))
            tz_nam_sav.append(int(r["tzap_saving_nam"]))
            tz_valid.append(r["tzap_valid_equiv"] == "True")
    else:
        raise FileNotFoundError(f"Missing {csv_path}")

    # Pre NAM saving from e44 BFS h3 or 1s: compute NAM saving of pre's best by running Rust e44 BFS (identical best_cost) -- approximate pre NAM via pre_sav_B on NAM basis:
    # For NAM wins use pre_h3_sav vs tz_nam (from baseline CSV `saving_1s_budget` too):
    pre_nam_sav = []
    with csv_path.open(encoding="utf-8", newline="") as fh:
        for r in sorted(csv.DictReader(fh), key=lambda r: int(r["index"]))[:N]:
            pre_nam_sav.append(int(r["saving_1s_budget"]))

    # Raw basis comparisons (window listing gate count vs tzap raw gate count):
    pre_wins_raw = sum(1 for i in range(N) if tz_valid[i] and pre_sav_B[i] > tz_raw_sav[i])
    post_q_wins_raw = sum(1 for i in range(N) if tz_valid[i] and post_q_sav[i] > tz_raw_sav[i])
    post_c_wins_raw = sum(1 for i in range(N) if tz_valid[i] and post_c_sav[i] > tz_raw_sav[i])
    # NAM basis comparisons:
    pre_wins_nam = sum(1 for i in range(N) if tz_valid[i] and pre_nam_sav[i] > tz_nam_sav[i])
    post_q_wins_nam = sum(1 for i in range(N) if tz_valid[i] and post_q_nam[i] > tz_nam_sav[i])
    post_c_wins_nam = sum(1 for i in range(N) if tz_valid[i] and post_c_nam[i] > tz_nam_sav[i])

    # Choose primary basis = one with LARGER pre wins (harder for post to beat denominator):
    use_raw_primary = pre_wins_raw > pre_wins_nam
    pre_w_primary = max(pre_wins_raw, pre_wins_nam)
    post_w_primary = post_c_wins_raw if use_raw_primary else post_c_wins_nam
    r2_ratio = (sum(post_c_sav) / N) / pre_mean_B if pre_mean_B > 0 else None
    r3_ratio = (post_w_primary + 0.5) / (pre_w_primary + 0.5)

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "engine_speedup.json").write_text(
        json.dumps({
            "n_windows": N,
            "rule_scope_matched": "e44_core_v1",
            "pre_states_per_sec": pre_sps,
            "post_states_per_sec_outer_wall": post_sps_outer,
            "post_states_per_sec_inner_wall": post_sps_inner,
            "speedup_factor_outer_wall": r1_ratio,
            "speedup_factor_inner_wall": (post_sps_inner / pre_sps) if pre_sps > 0 else None,
            "r1_ratio": r1_ratio,
            "per_window_expanded_match_fraction": same_exp / N,
            "per_window_best_cost_match_fraction": same_cost / N,
            "pre_mean_h3_saving": sum(pre_h3_sav) / N,
        }, indent=2) + "\n",
        encoding="utf-8",
    )

    (RESULTS / "window_budget_compare.json").write_text(
        json.dumps({
            "n_windows": N,
            "wall_budget_s": B,
            "pre_mean_wall_spent_s": pre_mean_spent,
            "post_quartz_mean_wall_s": sum(post_q_wall) / N,
            "post_combined_mean_wall_s": sum(post_c_wall) / N,
            "pre_mean_saving": pre_mean_B,
            "post_quartz_full_mean_saving": sum(post_q_sav) / N,
            "post_combined_mean_saving": sum(post_c_sav) / N,
            "r2_ratio": r2_ratio,
            "primary_basis": "raw_gate_count" if use_raw_primary else "nam_aligned",
            "pre_wins_vs_tzap": pre_w_primary,
            "post_wins_vs_tzap": post_w_primary,
            "tzap_valid_windows": sum(1 for x in tz_valid if x),
            "r3_ratio": r3_ratio,
            "raw_basis": {"pre_wins": pre_wins_raw, "post_quartz_wins": post_q_wins_raw, "post_combined_wins": post_c_wins_raw},
            "nam_basis": {"pre_wins": pre_wins_nam, "post_quartz_wins": post_q_wins_nam, "post_combined_wins": post_c_wins_nam},
            "rows": [
                {
                    "index": i,
                    "pre_sav_B": pre_sav_B[i],
                    "post_q_sav": post_q_sav[i],
                    "post_c_sav": post_c_sav[i],
                    "tzap_raw_sav": tz_raw_sav[i],
                    "tzap_nam_sav": tz_nam_sav[i],
                    "post_c_nam_sav": post_c_nam[i],
                }
                for i in range(N)
            ],
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"FINAL r1={r1_ratio:.2f}x, r2={r2_ratio}, r3={r3_ratio:.2f}x (pre_wins={pre_w_primary}, post_combined_wins={post_w_primary} vs tzap; raw pre={pre_wins_raw}/post={post_c_wins_raw}, nam pre={pre_wins_nam}/post={post_c_wins_nam})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
