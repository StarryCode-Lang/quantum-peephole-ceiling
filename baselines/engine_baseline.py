"""Window engine baseline census (Task 2) on 200 standard windows.

Writes:
  - baselines/pre_overhaul/baseline_windows.json  (written FIRST, immediately)
  - baselines/pre_overhaul/engine_baseline.json
  - baselines/pre_overhaul/engine_window_results.csv
  - runs/baseline_census/engine_*_ckpt.jsonl       (incremental checkpoints)

All engine timing runs are single-process serial with OMP/OPENBLAS/MKL = 1.
The outputs in baselines/pre_overhaul/ are locked pre-registered evidence: functions
refuse to overwrite them unless called with force=True (CLI: --force).
"""
from __future__ import annotations

import csv
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
import tzap
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.circuit.library import (
    CXGate, CZGate, HGate, SGate, SdgGate, TGate, TdgGate, XGate, YGate, ZGate,
)
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
    search_landscape,
    search_landscape_horizons_compact,
)
from verification_suite.run_window_verification import load_windows  # noqa: E402

QUARTZ = ROOT / "data" / "rules" / "quartz_rule_library.json"
RULE_SCOPE = "e44_core_v1"
STATE_BUDGET = 20000
OUT_DIR = ROOT / "baselines" / "pre_overhaul"
WORK_DIR = ROOT / "runs" / "baseline_census"
CACHE_DIR = WORK_DIR / "engine_cache"

SUPPORTED_WINDOW_GATES = {"h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz"}


def state_to_qc(gates: list[dict], num_qubits: int) -> QuantumCircuit:
    qc = QuantumCircuit(num_qubits)
    single = {"h": HGate, "x": XGate, "y": YGate, "z": ZGate, "s": SGate, "sdg": SdgGate, "t": TGate, "tdg": TdgGate}
    two = {"cx": CXGate, "cz": CZGate}
    for g in gates:
        if isinstance(g, (list, tuple)):
            nm, qs, ang = g[0], list(g[1]), g[2]
            gg = {"name": nm, "qubits": qs, "angle": ang}
        else:
            gg = g
            nm = gg["name"]
            qs = list(gg["qubits"])
        if nm in single:
            qc.append(single[nm](), qs)
        elif nm in two:
            qc.append(two[nm](), qs)
        elif nm in ("rz", "rx", "ry"):
            getattr(qc, nm)(float(gg["angle"]), qs[0])
        else:
            raise ValueError(f"unsupported window gate {nm}")
    return qc


def gates_to_qasm(gates: list, num_qubits: int) -> str:
    """Serialize window gates (dicts or (name, qubits, angle) tuples) to OpenQASM 2.0."""
    return qasm2.dumps(state_to_qc(gates, num_qubits))


def percentiles_ms(walls_s: list[float]) -> dict:
    arr = np.array(walls_s, dtype=float) * 1000.0
    if len(arr) == 0:
        return {}
    return {
        "mean_ms": float(np.mean(arr)),
        "median_ms": float(np.median(arr)),
        "min_ms": float(np.min(arr)),
        "p10_ms": float(np.percentile(arr, 10)),
        "p90_ms": float(np.percentile(arr, 90)),
        "p95_ms": float(np.percentile(arr, 95)),
        "p99_ms": float(np.percentile(arr, 99)),
        "max_ms": float(np.max(arr)),
    }


def wtl(engine_savings: list[int], ext_savings: list[int], valid_mask: list[bool]) -> dict:
    w = t = l = 0
    for es, xs, ok in zip(engine_savings, ext_savings, valid_mask):
        if not ok:
            continue
        if es > xs:
            w += 1
        elif es == xs:
            t += 1
        else:
            l += 1
    n = w + t + l
    return {
        "W": w, "T": t, "L": l,
        "n_compared": n,
        "win_rate_pct": (100.0 * w / n) if n else None,
        "non_loss_rate_pct": (100.0 * (w + t) / n) if n else None,
        "laplace_smoothed_win_ratio": (w + 0.5) / (l + 0.5) if (l + 0.5) > 0 else None,
        "mean_engine_saving": float(np.mean([s for s, ok in zip(engine_savings, valid_mask) if ok])) if n else None,
        "mean_ext_saving": float(np.mean([s for s, ok in zip(ext_savings, valid_mask) if ok])) if n else None,
    }


def extract_windows(target_n: int = 200, *, force: bool = False) -> dict:
    win_json = OUT_DIR / "baseline_windows.json"
    if win_json.is_file() and not force:
        raise RuntimeError(f"{win_json} is locked pre-registered evidence; pass force=True (--force) to regenerate.")
    entries = json.loads((ROOT / "baselines" / "benchmark_suite_v1.json").read_text(encoding="utf-8"))
    if isinstance(entries, dict):
        entries = entries["circuits"]
    elig = [e for e in entries if e["num_qubits"] >= 8]
    from baselines.load_suite import load_suite_circuit

    # Build candidate windows width 8 first, then 6 and 10 if needed.
    pool = []
    seen_sig = set()
    for width in (8, 6, 10):
        for e in elig:
            qc = load_suite_circuit(e, ROOT)
            qmap = {q: i for i, q in enumerate(qc.qubits)}
            flat = []
            for inst in qc.data:
                nm = inst.operation.name
                if nm not in SUPPORTED_WINDOW_GATES:
                    continue
                angle = None
                if nm in ("rz", "rx", "ry"):
                    try:
                        angle = float(inst.operation.params[0])
                    except Exception:
                        continue
                qs = tuple(qmap[q] for q in inst.qubits)
                flat.append((nm, qs, angle))
            L = len(flat)
            if L < width:
                continue
            starts = np.linspace(0, L - width, num=min(16, L - width + 1), dtype=int)
            for s in sorted(set(int(x) for x in starts)):
                seg = flat[s: s + width]
                qs_set = sorted({q for _, qs, _ in seg for q in qs})
                if len(qs_set) < 2 or len(qs_set) > 6:
                    continue
                remap = {q: i for i, q in enumerate(qs_set)}
                sg_list = []
                for nm, qs, a in seg:
                    cqs = tuple(remap[q] for q in qs)
                    sg_list.append({"name": nm, "qubits": list(cqs), "angle": a})
                k = len(qs_set)
                sig = tuple((g["name"], tuple(g["qubits"]), round(g["angle"], 12) if g["angle"] is not None else None) for g in sg_list)
                if sig in seen_sig:
                    continue
                seen_sig.add(sig)
                pool.append({
                    "gates": sg_list,
                    "num_qubits": k,
                    "bench_id": e["bench_id"],
                    "source_class": e["source_class"],
                    "family": e["family"],
                    "circuit_num_qubits": e["num_qubits"],
                    "window_width": width,
                    "window_start": s,
                    "orig_qubit_labels": qs_set,
                    "num_distinct_qubits": k,
                })
    # Deterministic spread selection across source classes and circuits: round-robin over source_class
    by_class: dict[str, list] = {}
    for it in pool:
        by_class.setdefault(it["source_class"], []).append(it)
    # prefer width 8, then interleave source classes
    by_class_w8 = {sc: [x for x in lst if x["window_width"] == 8] for sc, lst in by_class.items()}
    sc_order = sorted(by_class.keys())

    # Interleaved round-robin across bench_ids within each source_class to cover many circuits
    def round_robin_bench(items):
        by_b = {}
        for x in items:
            by_b.setdefault(x["bench_id"], []).append(x)
        bs = sorted(by_b)
        out = []
        while any(by_b.values()):
            added = False
            for b in bs:
                if by_b[b]:
                    out.append(by_b[b].pop(0))
                    added = True
            if not added:
                break
        return out

    by_sc_lists = {sc: round_robin_bench(by_class_w8.get(sc, [])) for sc in sc_order}
    inter = []
    while any(by_sc_lists.values()):
        for sc in sc_order:
            if by_sc_lists[sc]:
                inter.append(by_sc_lists[sc].pop(0))
    chosen = inter[:target_n]
    if len(chosen) < target_n:
        # supplement from remaining pool of any width (6,10,8)
        used_keys = {(x["bench_id"], x["window_width"], x["window_start"]) for x in chosen}
        extra = [x for x in pool if (x["bench_id"], x["window_width"], x["window_start"]) not in used_keys]
        chosen.extend(extra[: target_n - len(chosen)])
    assert len(chosen) == target_n, f"Only extracted {len(chosen)} windows (pool={len(pool)})"

    windows_out = []
    for i, c in enumerate(chosen):
        c = dict(c)
        c["window_id"] = f"W{i:03d}"
        c["index"] = i
        windows_out.append(c)
    doc = {
        "suite_version": "qreach_suite_v1",
        "n_windows": len(windows_out),
        "format_note": "gates are StateGate dicts {name, qubits, angle} on compacted local qubit indices 0..num_qubits-1 (num_qubits<=6); external verification can map back via orig_qubit_labels. Supported gate names only (no swap).",
        "stategate_constructor": "StateGate(g['name'], tuple(g['qubits']), g['angle']); LandscapeState(w['num_qubits'], tuple(...))",
        "windows": windows_out,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OUT_DIR / "baseline_windows.json.tmp"
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(OUT_DIR / "baseline_windows.json")
    # Self-verify via independent verifier loader
    loaded = load_windows(OUT_DIR / "baseline_windows.json")
    assert len(loaded) == target_n
    for w in loaded:
        gates_to_qasm(w["gates"], w["num_qubits"])
    print(f"[engine] Wrote {len(windows_out)} windows to baseline_windows.json (verified load_windows + gates_to_qasm).", flush=True)
    return doc


def run_engine_baselines(force: bool = False) -> dict:
    locked_existing = [p for p in (OUT_DIR / "engine_baseline.json", OUT_DIR / "engine_window_results.csv") if p.is_file()]
    if locked_existing and not force:
        raise RuntimeError(f"{[str(p) for p in locked_existing]} are locked pre-registered evidence; pass force=True (--force) to regenerate.")
    WIN_JSON = OUT_DIR / "baseline_windows.json"
    if not WIN_JSON.is_file():
        extract_windows(200, force=force)
    doc = json.loads(WIN_JSON.read_text(encoding="utf-8"))
    raw_wins = doc["windows"] if isinstance(doc, dict) else doc
    windows = load_windows(WIN_JSON)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    meta = {
        "started_at_epoch": time.time(),
        "rule_library": str(QUARTZ.relative_to(ROOT)).replace("\\", "/"),
        "rule_scope": RULE_SCOPE,
        "state_budget": STATE_BUDGET,
        "commutation_mode_default": "syntactic",
        "thread_env": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")},
        "load_note": "Engine latency & states/sec measured in a single process, serial loop, with OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=MKL_NUM_THREADS=1 and no other baseline-census jobs running. Host machine may be shared with parallel team agents (best-effort clean serial single-core window).",
    }

    # ---------------- Phase A: canonical search_landscape(horizon=3) ----------------
    ckpt_h3 = CACHE_DIR / "phase_a_h3.json"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if ckpt_h3.is_file():
        pa = json.loads(ckpt_h3.read_text(encoding="utf-8"))
    else:
        rows_a = []
        # warmup 3 windows to amortize rule index lru_cache load (report cold separately)
        t_cold0 = time.perf_counter()
        for w in windows[:3]:
            st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
            search_landscape(st, QUARTZ, horizon=3, state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE)
        warm_s = time.perf_counter() - t_cold0
        total_exp = 0
        total_wall = 0.0
        for i, w in enumerate(windows):
            gs = tuple(StateGate(n, q, a) for n, q, a in w["gates"])
            st = LandscapeState(w["num_qubits"], gs)
            t0 = time.perf_counter()
            cert = search_landscape(st, QUARTZ, horizon=3, state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE)
            dt = time.perf_counter() - t0
            exp = int(cert["expanded"])
            bc = int(cert["baseline_cost"])
            bestc = int(cert["best_cost"])
            total_exp += exp
            total_wall += dt
            rows_a.append({
                "index": i, "window_id": w["window_id"], "wall_s": dt, "wall_ms": dt * 1000.0,
                "expanded": exp, "baseline_cost": bc, "best_cost": bestc,
                "saving": bc - bestc, "status": cert["status"],
            })
        pa = {
            "config": {"api": "search_landscape", "horizon": 3, "state_budget": STATE_BUDGET, "rule_scope": RULE_SCOPE, "commutation_mode": "syntactic (default in legal_actions)"},
            "n_windows": len(rows_a),
            "warmup_wall_s": warm_s,
            "total_expanded_h3": total_exp,
            "total_wall_h3_s": total_wall,
            "states_expanded_per_sec": total_exp / total_wall if total_wall > 0 else None,
            "mean_saving_h3_config": float(np.mean([r["saving"] for r in rows_a])),
            "median_saving_h3_config": float(np.median([r["saving"] for r in rows_a])),
            "improved_windows_count": sum(1 for r in rows_a if r["saving"] > 0),
            "status_counts": dict(Counter(r["status"] for r in rows_a)),
            "wall_stats": percentiles_ms([r["wall_s"] for r in rows_a]),
            "mean_expanded_per_window": float(np.mean([r["expanded"] for r in rows_a])),
            "rows": rows_a,
        }
        ckpt_h3.write_text(json.dumps(pa, indent=2) + "\n", encoding="utf-8")
    print(f"[engine] Phase A search_landscape(h=3): states/s={pa['states_expanded_per_sec']:.1f}, mean saving={pa['mean_saving_h3_config']:.4f}, median ms={pa['wall_stats']['median_ms']:.2f}", flush=True)

    # ---------------- Phase A2: horizons (2,3) syntactic & semantic_phase ----------------
    ckpt_h23 = CACHE_DIR / "phase_a2_h23.json"
    if ckpt_h23.is_file():
        pa2 = json.loads(ckpt_h23.read_text(encoding="utf-8"))
    else:
        arms = {}
        for arm_name, cmode, tb in [("syntactic_h23", "syntactic", 30.0), ("semantic_phase_h23", "semantic_phase", 5.0)]:
            rows = []
            for i, w in enumerate(windows):
                gs = tuple(StateGate(n, q, a) for n, q, a in w["gates"])
                st = LandscapeState(w["num_qubits"], gs)
                t0 = time.perf_counter()
                res = search_landscape_horizons_compact(
                    st, QUARTZ, (2, 3), state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE,
                    time_budget_seconds=tb, commutation_mode=cmode,
                )
                dt = time.perf_counter() - t0
                h2 = res["2"]
                h3 = res["3"]
                bc = int(h3["baseline_cost"])
                best2 = int(h2["best_cost"])
                best3 = int(h3["best_cost"])
                sav2 = bc - best2
                sav3 = bc - best3
                sav_best = max(sav2, sav3)
                rows.append({
                    "index": i, "window_id": w["window_id"], "wall_s": dt, "wall_ms": dt * 1000.0,
                    "saving_h2": sav2, "saving_h3": sav3, "best_saving_h23": sav_best,
                    "status_h2": h2["status"], "status_h3": h3["status"],
                    "resource_h2": h2.get("resource_status"), "resource_h3": h3.get("resource_status"),
                    "expanded_h2": int(h2.get("expanded", 0)), "expanded_h3": int(h3.get("expanded", 0)),
                    "exact_both": bool(str(h2["status"]).startswith("EXACT") and str(h3["status"]).startswith("EXACT")),
                })
            arms[arm_name] = {
                "config": {"api": "search_landscape_horizons_compact", "horizons": [2, 3], "commutation_mode": cmode, "state_budget": STATE_BUDGET, "rule_scope": RULE_SCOPE, "time_budget_seconds": tb},
                "mean_wall_ms": float(np.mean([r["wall_ms"] for r in rows])),
                "wall_stats": percentiles_ms([r["wall_s"] for r in rows]),
                "mean_saving_h2": float(np.mean([r["saving_h2"] for r in rows])),
                "mean_saving_h3": float(np.mean([r["saving_h3"] for r in rows])),
                "mean_best_saving_h23": float(np.mean([r["best_saving_h23"] for r in rows])),
                "mean_saving_h3_only": float(np.mean([r["saving_h3"] for r in rows])),
                "improved_windows_h23": sum(1 for r in rows if r["best_saving_h23"] > 0),
                "exact_complete_fraction_h23": sum(1 for r in rows if r["exact_both"]) / len(rows),
                "rows": rows,
            }
            print(f"[engine] Arm {arm_name}: mean best saving h23={arms[arm_name]['mean_best_saving_h23']:.4f}, mean wall ms={arms[arm_name]['mean_wall_ms']:.2f}, exact frac={arms[arm_name]['exact_complete_fraction_h23']:.3f}", flush=True)
        pa2 = arms
        ckpt_h23.write_text(json.dumps(pa2, indent=2) + "\n", encoding="utf-8")

    # ---------------- Phase A3: fixed wall-budget legacy saving (B=1.0s like verifier) ----------------
    # Reproduce verifier protocol so our JSON independently carries r2 denominator too.
    ckpt_b1 = CACHE_DIR / "phase_a3_1s_budget.json"
    if ckpt_b1.is_file():
        pa3 = json.loads(ckpt_b1.read_text(encoding="utf-8"))
    else:
        rows_b1 = []
        for i, w in enumerate(windows):
            gs = tuple(StateGate(n, q, a) for n, q, a in w["gates"])
            st = LandscapeState(w["num_qubits"], gs)
            base_cost = st.cost
            t0 = time.perf_counter()
            cert = search_landscape(st, QUARTZ, horizon=3, state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE)
            wall = time.perf_counter() - t0
            best_sav = max(0, base_cost - int(cert["best_cost"]))
            spent = wall
            hnext = 4
            while spent < 1.0 and hnext <= 5:
                rem = 1.0 - spent
                rate = int(cert["expanded"]) / wall if wall > 0 else 5000.0
                est_budget = max(200, int(rem * rate * 0.8))
                t1 = time.perf_counter()
                c2 = search_landscape(st, QUARTZ, horizon=hnext, state_budget=est_budget, rule_scope=RULE_SCOPE)
                dt = time.perf_counter() - t1
                best_sav = max(best_sav, base_cost - int(c2["best_cost"]))
                spent += dt
                hnext += 1
            rows_b1.append({"index": i, "pre_saving_1s_budget": best_sav, "escalating_wall_spent_s": spent})
        pa3 = {
            "protocol": "verifier legacy escalation: search_landscape(h=3,budget=20000) then h=4,5 with rate-estimated state budgets while elapsed < 1.0s",
            "mean_saving_1s_budget": float(np.mean([r["pre_saving_1s_budget"] for r in rows_b1])),
            "mean_wall_spent_s": float(np.mean([r["escalating_wall_spent_s"] for r in rows_b1])),
            "rows": rows_b1,
        }
        ckpt_b1.write_text(json.dumps(pa3, indent=2) + "\n", encoding="utf-8")
    print(f"[engine] 1.0s-budget legacy mean saving={pa3['mean_saving_1s_budget']:.4f} (mean spent={pa3['mean_wall_spent_s']:.3f}s)", flush=True)

    # ---------------- Phase B: external baselines on same windows ----------------
    ext_cache = CACHE_DIR / "external_windows.json"
    if ext_cache.is_file():
        ext_rows = json.loads(ext_cache.read_text(encoding="utf-8"))
    else:
        # warmup tzap once (not counted)
        _ = tzap.optimize_qasm("OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[2];\nh q[0];\ncx q[0],q[1];\n", level="O3")
        ext_rows = []
        for i, w in enumerate(windows):
            gs = w["gates"]
            k = w["num_qubits"]
            base_n = len(gs)
            qasm_in = gates_to_qasm(gs, k)
            qc_in = state_to_qc(gs, k)
            rec = {"index": i, "window_id": w["window_id"], "baseline_cost": base_n}
            # Qiskit L3 on NAM {h,x,rz,cx}
            try:
                t0 = time.perf_counter()
                q_l3 = transpile(qc_in, basis_gates=["h", "x", "rz", "cx"], optimization_level=3)
                rec["qiskit_l3_wall_ms"] = (time.perf_counter() - t0) * 1000.0
                u0 = Operator(qc_in).data
                u1 = Operator(q_l3).data
                ov_q = float(abs(np.trace(u0.conj().T @ u1)) / (2 ** k))
                rec["qiskit_valid_equiv"] = bool(ov_q >= 1.0 - 1e-8)
                rec["qiskit_overlap"] = ov_q
                rec["qiskit_gate_count_nam"] = int(len(q_l3.data))
                rec["qiskit_saving"] = int(base_n - len(q_l3.data))
            except Exception as e:
                rec["qiskit_valid_equiv"] = False
                rec["qiskit_error"] = f"{type(e).__name__}:{str(e)[:100]}"
                rec["qiskit_saving"] = None
            # tzap O3 (default level)
            try:
                t0 = time.perf_counter()
                res = tzap.optimize_qasm(qasm_in, level="O3", parallel=False)
                rec["tzap_wall_ms"] = (time.perf_counter() - t0) * 1000.0
                txt = res.qasm if isinstance(res, tzap.OptimizationResult) else str(res)
                cand = qasm2.loads(txt)
                if cand.num_qubits != k:
                    raise ValueError(f"tzap num_qubits {cand.num_qubits} != {k}")
                u0 = Operator(qc_in).data
                u1 = Operator(cand).data
                ov_z = float(abs(np.trace(u0.conj().T @ u1)) / (2 ** k))
                rec["tzap_valid_equiv"] = bool(ov_z >= 1.0 - 1e-8)
                rec["tzap_overlap"] = ov_z
                tc = transpile(cand, basis_gates=["h", "x", "rz", "cx"], optimization_level=0)
                rec["tzap_gate_count_nam"] = int(len(tc.data))
                rec["tzap_saving_nam"] = int(base_n - len(tc.data))
                rec["tzap_saving_raw"] = int(base_n - len(cand.data))
            except Exception as e:
                rec["tzap_valid_equiv"] = False
                rec["tzap_error"] = f"{type(e).__name__}:{str(e)[:100]}"
            ext_rows.append(rec)
        ext_cache.write_text(json.dumps(ext_rows, indent=2) + "\n", encoding="utf-8")

    tz_valid = [bool(r.get("tzap_valid_equiv")) for r in ext_rows]
    q_valid = [bool(r.get("qiskit_valid_equiv")) for r in ext_rows]
    both_tz_ext_sav_nam = [(r.get("tzap_saving_nam") if tv else -10**6) for r, tv in zip(ext_rows, tz_valid)]
    q_ext_sav = [(r.get("qiskit_saving") if qv else -10**6) for r, qv in zip(ext_rows, q_valid)]
    best_ext_sav_nam = [max(t, q) for t, q in zip(both_tz_ext_sav_nam, q_ext_sav)]
    best_ext_valid = [(tv or qv) for tv, qv in zip(tz_valid, q_valid)]
    tz_sav_raw = [(r.get("tzap_saving_raw") if tv else 0) for r, tv in zip(ext_rows, tz_valid)]

    # Primary verifier-aligned metric: engine saving (base_n - best_cost) vs tzap_saving (NAM count)
    s_h3 = [r["saving"] for r in pa["rows"]]
    s_h23 = [r["best_saving_h23"] for r in pa2["syntactic_h23"]["rows"]]
    s_sem = [r["best_saving_h23"] for r in pa2["semantic_phase_h23"]["rows"]]
    s_1s = [r["pre_saving_1s_budget"] for r in pa3["rows"]]

    # For raw metric comparison also compute engine witness state? Engine best_cost is in native StateGate basis,
    # so raw tzap saving (base_n - raw tzap gates) is a natural apples-to-apples raw gate count comparison.

    win_loss = {
        "definitions": {
            "primary_nam_tzap": "engine_saving = baseline_cost - engine_best_cost (StateGate count basis); tzap_saving = baseline_cost - count(transpile(tzap_out, basis_gates=[h,x,rz,cx], opt_level=0)); matches verification_suite/run_window_verification.py",
            "raw_gate_count": "engine_saving = baseline_cost - engine_best_cost; tzap_saving_raw = baseline_cost - len(tzap_out.data) (untransformed tzap output gates)",
            "best_external_nam": "best_external_saving = max(tzap_saving_nam, qiskit_l3_saving_on_NAM), only over outputs passing local window unitary equivalence (k<=6, Operator overlap>=1-1e-8); windows where an external method failed equivalence use only the verified external methods.",
        },
        "comparisons": {
            "default_search_h3_vs_tzap_nam": wtl(s_h3, [r.get("tzap_saving_nam", 0) for r in ext_rows], tz_valid),
            "default_horizons23_vs_tzap_nam": wtl(s_h23, [r.get("tzap_saving_nam", 0) for r in ext_rows], tz_valid),
            "default_search_h3_vs_tzap_raw": wtl(s_h3, tz_sav_raw, tz_valid),
            "default_horizons23_vs_tzap_raw": wtl(s_h23, tz_sav_raw, tz_valid),
            "default_search_h3_vs_best_external": wtl(s_h3, best_ext_sav_nam, best_ext_valid),
            "default_horizons23_vs_best_external": wtl(s_h23, best_ext_sav_nam, best_ext_valid),
            "default_search_h3_vs_qiskit_l3": wtl(s_h3, [r.get("qiskit_saving", 0) for r in ext_rows], q_valid),
            "semantic_phase_h23_vs_tzap_nam": wtl(s_sem, [r.get("tzap_saving_nam", 0) for r in ext_rows], tz_valid),
            "semantic_phase_h23_vs_best_external": wtl(s_sem, best_ext_sav_nam, best_ext_valid),
            "default_1s_budget_vs_tzap_nam": wtl(s_1s, [r.get("tzap_saving_nam", 0) for r in ext_rows], tz_valid),
        },
        "tzap_equivalence_failures": int(sum(1 for x in tz_valid if not x)),
        "qiskit_equivalence_failures": int(sum(1 for x in q_valid if not x)),
        "best_external_windows_with_at_least_one_valid": int(sum(best_ext_valid)),
    }

    ext_summary = {
        "tzap_O3": {
            "n_attempted": len(ext_rows),
            "n_valid_equiv": int(sum(tz_valid)),
            "wall_ms_mean": float(np.mean([r["tzap_wall_ms"] for r in ext_rows if "tzap_wall_ms" in r])),
            "wall_ms_median": float(np.median([r["tzap_wall_ms"] for r in ext_rows if "tzap_wall_ms" in r])),
            "wall_stats": percentiles_ms([r.get("tzap_wall_ms", 0) / 1000.0 for r in ext_rows if "tzap_wall_ms" in r]),
            "mean_saving_nam": float(np.mean([r["tzap_saving_nam"] for r in ext_rows if r.get("tzap_valid_equiv")])),
            "mean_saving_raw": float(np.mean([r["tzap_saving_raw"] for r in ext_rows if r.get("tzap_valid_equiv")])),
            "mean_saving_nam_on_valid": float(np.mean([r["tzap_saving_nam"] for r in ext_rows if r.get("tzap_valid_equiv")])),
        },
        "qiskit_L3_NAM_h_x_rz_cx": {
            "n_attempted": len(ext_rows),
            "n_valid_equiv": int(sum(q_valid)),
            "wall_ms_mean": float(np.mean([r["qiskit_l3_wall_ms"] for r in ext_rows if "qiskit_l3_wall_ms" in r])),
            "mean_saving": float(np.mean([r["qiskit_saving"] for r in ext_rows if r.get("qiskit_valid_equiv")])),
        },
        "best_external": {
            "mean_saving_nam_over_all_windows_max": float(np.mean(best_ext_sav_nam)),
            "mean_saving_nam_on_valid_pairs": float(np.mean([s for s, ok in zip(best_ext_sav_nam, best_ext_valid) if ok])),
        },
    }

    # ---------------- Phase C: exact horizon depth limit under tb=0.5s and 2.0s ----------------
    ladder_ckpt = WORK_DIR / "engine_horizon_ladder.jsonl"
    done_pairs = set()
    ladder_records = []
    if ladder_ckpt.is_file():
        for line in ladder_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                ladder_records.append(rec)
                done_pairs.add((rec["time_budget_s"], rec["horizon"]))
    # To avoid non-quiescent heavy batches during timing we run this last, serially.
    # Serial loop below is uninterrupted; write per (tb,h) batch to JSONL incrementally.
    with open(ladder_ckpt, "a", encoding="utf-8", newline="\n") as f:
        for tb in (0.5, 2.0):
            for h in (2, 3, 4, 5, 6):
                if (tb, h) in done_pairs:
                    continue
                t_b0 = time.perf_counter()
                batch_rows = []
                for i, w in enumerate(windows):
                    gs = tuple(StateGate(n, q, a) for n, q, a in w["gates"])
                    st = LandscapeState(w["num_qubits"], gs)
                    t0 = time.perf_counter()
                    res = search_landscape_horizons_compact(
                        st, QUARTZ, (h,), state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE,
                        time_budget_seconds=tb, commutation_mode="syntactic",
                    )[str(h)]
                    dt = time.perf_counter() - t0
                    bc = int(res["baseline_cost"])
                    bcost = int(res["best_cost"])
                    complete = bool(res.get("resource_status") == "COMPLETE" and str(res["status"]).startswith("EXACT"))
                    batch_rows.append({
                        "time_budget_s": tb, "horizon": h, "index": i,
                        "status": res["status"], "resource_status": res.get("resource_status"),
                        "complete_exact": complete, "wall_s": dt, "wall_ms": dt * 1000.0,
                        "expanded": int(res.get("expanded", 0)), "saving": bc - bcost,
                        "resource_reason": res.get("resource_reason", ""),
                    })
                f.write(json.dumps({"time_budget_s": tb, "horizon": h, "rows": batch_rows}) + "\n")
                f.flush()
                # expand for in-memory list: store rows flat with tb,h (already in each row)
                ladder_records.extend(batch_rows)
                print(f"[engine] Ladder tb={tb}s h={h}: exact_complete={sum(r['complete_exact'] for r in batch_rows)}/200, mean wall ms={np.mean([r['wall_ms'] for r in batch_rows]):.1f}, batch wall={time.perf_counter()-t_b0:.1f}s", flush=True)

    # summarize ladder (read flat records from ladder_records: earlier loaded lines from ckpt had nested 'rows'!)
    flat_records = []
    if ladder_ckpt.is_file():
        for line in ladder_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                obj = json.loads(line)
                if "rows" in obj:
                    flat_records.extend(obj["rows"])
                else:
                    flat_records.append(obj)
    ladder_summary = {}
    for tb in (0.5, 2.0):
        by_h = {}
        for h in (2, 3, 4, 5, 6):
            sub = [r for r in flat_records if r["time_budget_s"] == tb and r["horizon"] == h]
            if not sub:
                continue
            frac = sum(1 for r in sub if r["complete_exact"]) / len(sub)
            by_h[str(h)] = {
                "n_attempted": len(sub),
                "n_exact_complete": sum(1 for r in sub if r["complete_exact"]),
                "exact_complete_fraction": frac,
                "exact_complete_pct": 100.0 * frac,
                "mean_wall_ms": float(np.mean([r["wall_ms"] for r in sub])),
                "mean_expanded": float(np.mean([r["expanded"] for r in sub])),
                "mean_saving": float(np.mean([r["saving"] for r in sub])),
            }
        def max_h_with_threshold(th):
            cand = [int(h) for h, v in by_h.items() if v["exact_complete_fraction"] >= th]
            return max(cand) if cand else 0
        ladder_summary[str(tb)] = {
            "per_horizon": by_h,
            "max_horizon_100pct_exact_complete": max_h_with_threshold(1.0),
            "max_horizon_90pct_exact_complete": max_h_with_threshold(0.9),
            "max_horizon_50pct_exact_complete": max_h_with_threshold(0.5),
        }

    # Per-window combined CSV
    csv_rows = []
    for i in range(len(windows)):
        ext = ext_rows[i]
        csv_rows.append({
            "window_id": f"W{i:03d}",
            "index": i,
            "baseline_cost": len(windows[i]["gates"]),
            "h3_saving": pa["rows"][i]["saving"],
            "h3_expanded": pa["rows"][i]["expanded"],
            "h3_wall_ms": pa["rows"][i]["wall_ms"],
            "h3_status": pa["rows"][i]["status"],
            "h23_best_saving": s_h23[i],
            "h23_wall_ms": pa2["syntactic_h23"]["rows"][i]["wall_ms"],
            "semantic_phase_best_saving": s_sem[i],
            "semantic_phase_wall_ms": pa2["semantic_phase_h23"]["rows"][i]["wall_ms"],
            "saving_1s_budget": s_1s[i],
            "tzap_valid_equiv": tz_valid[i],
            "tzap_saving_nam": ext.get("tzap_saving_nam"),
            "tzap_saving_raw": ext.get("tzap_saving_raw"),
            "tzap_wall_ms": ext.get("tzap_wall_ms"),
            "qiskit_valid_equiv": q_valid[i],
            "qiskit_saving_nam": ext.get("qiskit_saving"),
            "best_external_saving": best_ext_sav_nam[i] if best_ext_valid[i] else None,
        })
    csv_path = OUT_DIR / "engine_window_results.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(csv_rows)

    out = {
        "meta": {**meta, "finished_at_epoch": time.time()},
        "n_windows": len(windows),
        "states_expanded_per_sec": pa["states_expanded_per_sec"],
        "rule_scope": RULE_SCOPE,
        "search_landscape_h3": pa,
        "horizons_2_3_arms": pa2,
        "budget_1s_saving": {k: v for k, v in pa3.items() if k != "rows"},
        "horizon_exact_depth_limits": ladder_summary,
        "external_baselines": ext_summary,
        "win_loss": win_loss,
        "baseline_windows_file": "baselines/pre_overhaul/baseline_windows.json",
        "per_window_csv": "baselines/pre_overhaul/engine_window_results.csv",
        "engine_row_payload_ref": "rows for search_landscape(h=3) stored in search_landscape_h3.rows; per-horizon h2/h3 in horizons_2_3_arms.*.rows; ladder rows in runs/baseline_census/engine_horizon_ladder.jsonl",
    }
    tmp = OUT_DIR / "engine_baseline.json.tmp"
    tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(OUT_DIR / "engine_baseline.json")
    print(f"[engine] Wrote {OUT_DIR / 'engine_baseline.json'}", flush=True)
    return out


if __name__ == "__main__":
    run_engine_baselines()
