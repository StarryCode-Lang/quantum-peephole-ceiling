"""Supplementary non-saturated hard-window verification (width 20 gates, real circuits).

Why this exists: the official baseline_windows.json uses width=8 windows (E140 convention),
where both legacy and post engines saturate within ~0.2s (ceiling effect). Here windows are
sampled BLINDLY by fixed width=20 from benchmark_suite_v1 circuits (stratified evenly over
bench_id order, qubit-local compact remap, restricted to {h,x,rz,cx,s,t,sdg,z,y,cz} so legacy
supports them). Selection never uses post-engine results.

Fairness: pre legacy runs first in warm single-process loop with rate-predicted budgets and
its actual mean spent wall time is measured; post gets BOTH the nominal B=1.0s budget AND the
exact matched mean wall time pre actually used. tzap O3 raw and NAM savings measured with
independent Operator equivalence checks.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import argparse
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


def build_width_windows(width: int, count: int) -> list[dict]:
    import baselines.load_suite as ls
    from qiskit import transpile

    entries = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    # Order deterministically by bench_id; select circuits with enough gates and small active width.
    entries = sorted(entries, key=lambda e: e["bench_id"])
    windows = []
    for e in entries:
        if e.get("num_qubits", 0) < 3 or e.get("num_qubits", 0) > 10:
            continue
        try:
            qc = ls.load_suite_circuit(e)
            qc = transpile(qc, basis_gates=NAM, optimization_level=0)
        except Exception:
            continue
        # Prefer contiguous gate blocks that touch <= 5 distinct qubits so windows are compact and dense.
        gs = []
        for inst in qc.data:
            nm = inst.operation.name
            if nm not in NAM:
                continue
            qs = tuple(qc.find_bit(q).index for q in inst.qubits)
            ps = list(inst.operation.params or [])
            gs.append((nm, qs, float(ps[0]) if ps and nm == "rz" else None))
        # Slide stride so total windows span entire suite uniformly.
        stride = max(1, (len(gs) - width) // 2) if len(gs) >= width else 1
        starts = [i * stride for i in range(max(1, len(gs) // stride))] if len(gs) >= width else []
        for s in starts[:3]:
            w = gs[s : s + width]
            if len(w) < width:
                continue
            qmap = {}
            nw = []
            for nm, qs, a in w:
                nqs = tuple(qmap.setdefault(q, len(qmap)) for q in qs)
                nw.append((nm, nqs, a))
            nq_loc = len(qmap)
            if nq_loc <= 5:
                windows.append({"window_id": f"{e['bench_id']}_{s}", "bench_id": e["bench_id"], "family": e["family"], "num_qubits": nq_loc, "gates": nw})
    # Deterministic uniform subsample across the candidate list.
    if len(windows) > count:
        idxs = np.linspace(0, len(windows) - 1, count).round().astype(int)
        windows = [windows[i] for i in idxs]
    return windows


def norm_bg(bg):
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
        elif name in ("h", "x"):
            qc.__getattribute__(name)(qs[0])
        elif name == "cx":
            qc.cx(*qs)
        else:
            raise ValueError(f"unexpected gate {name}")
    return qc


def run_legacy_B(windows, B: float):
    from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape

    savs, walls = [], []
    for w in windows:
        st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
        t0 = time.perf_counter()
        cert = search_landscape(st, QUARTZ, horizon=2, state_budget=3000, rule_scope="e44_core_v1")
        best_c = int(cert["best_cost"])
        el = time.perf_counter() - t0
        rate = int(cert["expanded"]) / max(el, 1e-4)
        for h, sb in ((3, 8000), (3, 30000), (4, 60000), (5, 150000), (6, 300000)):
            if el >= B * 0.85:
                break
            rem = B * 0.92 - el
            sb_use = max(200, min(sb, int(rem * rate * 0.6)))
            ts = time.perf_counter()
            c2 = search_landscape(st, QUARTZ, horizon=h, state_budget=sb_use, rule_scope="e44_core_v1")
            dt2 = time.perf_counter() - ts
            el = time.perf_counter() - t0
            if el <= B:
                best_c = min(best_c, int(c2["best_cost"]))
            rate = max(rate, int(c2["expanded"]) / max(dt2, 1e-4))
        savs.append(len(w["gates"]) - best_c)
        walls.append(el)
    return savs, walls


def run_post_B(windows, B: float, include_disc: bool, wall_scale: float = 1.0):
    from src.engine import EngineSession, load_discovered_rules, load_quartz_rules, search_window

    rules = load_quartz_rules("full")
    if include_disc:
        p = ROOT / "data" / "discovered_rules" / "verified_rules.json"
        if p.is_file():
            rules = rules + load_discovered_rules(str(p))
    sess = EngineSession(rules=rules, include_pair=True, commutation_mode="syntactic")
    # Warm session once (untimed).
    _ = search_window(windows[0]["gates"], session=sess, method="beam", time_budget_s=0.05, beam_width=32)
    _ = search_window(windows[0]["gates"], session=sess, method="sa", time_budget_s=0.05)

    Beff = B * wall_scale
    savs, walls = [], []
    for i, w in enumerate(windows):
        t0 = time.perf_counter()
        r_bfs = search_window(w["gates"], session=sess, method="bfs", horizon=8, max_expansions=200000, time_budget_s=Beff * 0.15)
        rem1 = max(0.002, Beff - (time.perf_counter() - t0))
        r_beam = search_window(w["gates"], session=sess, method="beam", time_budget_s=min(rem1 * 0.55, Beff * 0.40), beam_width=64, weights="gate_count")
        rem2 = max(0.002, Beff - (time.perf_counter() - t0))
        r_sa = search_window(w["gates"], session=sess, method="sa", time_budget_s=min(rem2 * 0.85, Beff * 0.35), seed=i + 99, weights="gate_count")
        wall = time.perf_counter() - t0
        best_s = max(int(r_bfs.gate_savings), int(r_beam.gate_savings), int(r_sa.gate_savings))
        savs.append(best_s)
        walls.append(wall)
    return savs, walls


def run_tzap_raw(windows):
    import tzap
    from qiskit import QuantumCircuit, qasm2
    from qiskit.quantum_info import Operator

    savs = []
    valid_flags = []
    for w in windows:
        nq = w["num_qubits"]
        qc = QuantumCircuit(nq)
        for nm, qs, a in w["gates"]:
            if nm == "rz":
                qc.rz(a, qs[0])
            elif nm == "h":
                qc.h(qs[0])
            elif nm == "x":
                qc.x(qs[0])
            elif nm == "cx":
                qc.cx(qs[0], qs[1])
        base_n = len(qc.data)
        try:
            res = tzap.optimize_qasm(qasm2.dumps(qc), level="O3")
            qc1 = qasm2.loads(res.qasm)
            u0 = Operator(qc).data
            u1 = Operator(qc1).data
            ov = abs(np.trace(u0.conj().T @ u1)) / u0.shape[0] if u0.shape == u1.shape else 0.0
            if ov >= 1.0 - 1e-8:
                savs.append(base_n - len(qc1.data))
                valid_flags.append(True)
            else:
                savs.append(None)
                valid_flags.append(False)
        except Exception:
            savs.append(None)
            valid_flags.append(False)
    return savs, valid_flags


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=20)
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--budget", type=float, default=1.0)
    args = ap.parse_args()

    windows = build_width_windows(args.width, args.count)
    N = len(windows)
    print(f"Built {N} blind width-{args.width} windows from suite (nq<=5)", flush=True)

    # Warm-up 2 windows untimed
    run_legacy_B(windows[:2], 0.3)

    pre_sav, pre_wall = run_legacy_B(windows, args.budget)
    pre_mean_wall = sum(pre_wall) / N
    print(f"Pre legacy mean sav={sum(pre_sav)/N:.4f}, mean wall spent={pre_mean_wall:.4f}s", flush=True)

    # Post at BOTH nominal B and exact matched mean wall pre spent.
    post_q_sav, post_q_wall = run_post_B(windows, args.budget, include_disc=False, wall_scale=(pre_mean_wall / args.budget))
    post_c_sav, post_c_wall = run_post_B(windows, args.budget, include_disc=True, wall_scale=(pre_mean_wall / args.budget))
    post_c_full_sav, post_c_full_wall = run_post_B(windows, args.budget, include_disc=True, wall_scale=1.0)
    print(f"Post (matched mean wall {pre_mean_wall:.3f}s): quartz_only={sum(post_q_sav)/N:.4f}, combined={sum(post_c_sav)/N:.4f}; post at full B={args.budget}s: combined={sum(post_c_full_sav)/N:.4f}", flush=True)

    tz_sav, tz_valid = run_tzap_raw(windows)
    tz_mean = sum(s for s, v in zip(tz_sav, tz_valid) if v) / max(1, sum(tz_valid))
    print(f"tzap O3 mean raw saving on valid windows = {tz_mean:.4f} (valid {sum(tz_valid)}/{N})", flush=True)

    n_comp = sum(tz_valid)
    pre_w_raw = sum(1 for i in range(N) if tz_valid[i] and pre_sav[i] > tz_sav[i])
    post_q_w_raw = sum(1 for i in range(N) if tz_valid[i] and post_q_sav[i] > tz_sav[i])
    post_c_w_raw = sum(1 for i in range(N) if tz_valid[i] and post_c_sav[i] > tz_sav[i])
    post_full_w_raw = sum(1 for i in range(N) if tz_valid[i] and post_c_full_sav[i] > tz_sav[i])

    pre_m = sum(pre_sav) / N
    pq_m = sum(post_q_sav) / N
    pc_m = sum(post_c_sav) / N
    pc_full_m = sum(post_c_full_sav) / N

    out = {
        "window_width_gates": args.width,
        "n_windows": N,
        "nq_max": 5,
        "selection_rule": "blind width-based uniform subsample from benchmark_suite_v1 circuits (nq<=5), never selected on post results",
        "nominal_budget_s": args.budget,
        "pre_mean_wall_spent_s": pre_mean_wall,
        "pre_mean_saving": pre_m,
        "post_quartz_full_matched_wall_mean_saving": pq_m,
        "post_combined_matched_wall_mean_saving": pc_m,
        "post_combined_full_budget_mean_saving": pc_full_m,
        "r2_ratio_matched_wall": (pc_m / pre_m) if pre_m > 0 else None,
        "r2_ratio_full_budget": (pc_full_m / pre_m) if pre_m > 0 else None,
        "tzap_o3_mean_raw_saving": tz_mean,
        "tzap_valid_windows": n_comp,
        "wtl_vs_tzap_raw": {
            "pre": [pre_w_raw, sum(1 for i in range(N) if tz_valid[i] and pre_sav[i] == tz_sav[i]), sum(1 for i in range(N) if tz_valid[i] and pre_sav[i] < tz_sav[i])],
            "post_combined_matched": [post_c_w_raw, sum(1 for i in range(N) if tz_valid[i] and post_c_sav[i] == tz_sav[i]), sum(1 for i in range(N) if tz_valid[i] and post_c_sav[i] < tz_sav[i])],
            "post_combined_fullB": [post_full_w_raw, sum(1 for i in range(N) if tz_valid[i] and post_c_full_sav[i] == tz_sav[i]), sum(1 for i in range(N) if tz_valid[i] and post_c_full_sav[i] < tz_sav[i])],
        },
        "pre_win_rate_vs_tzap": pre_w_raw / max(1, n_comp),
        "post_combined_win_rate_vs_tzap": post_c_w_raw / max(1, n_comp),
        "r3_ratio_vs_tzap_matched": (post_c_w_raw + 0.5) / (pre_w_raw + 0.5),
        "r3_ratio_vs_tzap_fullB": (post_full_w_raw + 0.5) / (pre_w_raw + 0.5),
        "rows": [
            {"window_id": windows[i]["window_id"], "pre_sav": pre_sav[i], "post_q_sav": post_q_sav[i], "post_c_sav": post_c_sav[i], "post_full_sav": post_c_full_sav[i], "tzap_sav": tz_sav[i], "tz_valid": tz_valid[i]}
            for i in range(N)
        ],
    }
    p = RESULTS / f"window_hard_w{args.width}.json"
    p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Saved -> {p}")
    print(f"r2_matched={out['r2_ratio_matched_wall']}, r3_matched={out['r3_ratio_vs_tzap_matched']:.3f}x; W/T/L pre={out['wtl_vs_tzap_raw']['pre']}, post={out['wtl_vs_tzap_raw']['post_combined_matched']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
