"""Independent r6 corpus dedup audit and r1 throughput denominator investigation."""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics"
sys.path.insert(0, str(ROOT))

from src.benchmarks.corpus import load_circuit, load_manifest  # noqa: E402


def p_repr(p) -> str:
    try:
        v = float(p)
        if math.isfinite(v):
            return f"{v:.12f}"
    except Exception:
        pass
    return repr(p)


def fp_run_corpus_scale(qc) -> str:
    items = []
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "measure"):
            continue
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        items.append((nm, qs))
    payload = f"{qc.num_qubits}|" + "|".join(f"{nm}:{qs}" for nm, qs in items)
    return hashlib.sha256(payload.encode()).hexdigest()


def fp_with_angles(qc, strip_meas: bool = True, strip_delay: bool = False, with_global_phase: bool = True) -> str:
    items = []
    for inst in qc.data:
        nm = inst.operation.name
        if nm == "barrier" or (strip_meas and nm == "measure") or (strip_delay and nm == "delay"):
            continue
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        cs = tuple(qc.find_bit(c).index for c in inst.clbits)
        params = tuple(p_repr(p) for p in inst.operation.params)
        items.append(f"{nm}:{qs}:{cs}:{params}")
    gp = f"{float(qc.global_phase):.12f}" if with_global_phase else "ignored"
    payload = f"{qc.num_qubits}|gp={gp}|" + "|".join(items)
    return hashlib.sha256(payload.encode()).hexdigest()


def unitary_global_phase_fp(qc) -> str:
    from qiskit.quantum_info import Operator
    U = Operator(qc).data
    flat = U.ravel()
    idx = int(np.argmax(np.abs(flat)))
    U_norm = U / flat[idx]
    # round to 9 decimals to absorb float noise
    re = np.round(U_norm.real, 9)
    im = np.round(U_norm.imag, 9)
    re[re == 0] = 0.0
    im[im == 0] = 0.0
    return hashlib.sha256((re.tobytes() + im.tobytes())).hexdigest()


def main() -> None:
    entries = load_manifest()
    rows_loaded = 0
    n_errors = 0
    seen_fp_free = set()
    seen_fp_angle = set()          # apples-to-apples with run_corpus_scale (keeps delay, strips measure/barrier, no gp)
    seen_fp_angle_gp = set()       # adds global_phase
    seen_fp_core_angle = set()     # pure unitary core with angles + gp, for pure_unitary entries
    src_counts_fp_angle = Counter()
    fam_counts_fp_angle = Counter()
    # Track distinct angle-inclusive records with n<=8 for unitary dedup sampling
    angle_distinct_small = {}
    width_of_fp_angle = {}
    angle_free_first_meta = {}

    # Also track angle-free collisions that had DIFFERENT angles (to show angle-free undercount)
    fp_free_to_angles = {}

    for e in entries:
        src = str(e.get("source", "unknown")).lower()
        try:
            qc = load_circuit(e)
            if qc is None or qc.num_qubits < 1:
                n_errors += 1
                continue
        except Exception:
            n_errors += 1
            continue
        rows_loaded += 1
        is_real = src in {"mqtbench", "qasmbench_pnnl", "qasmbench", "local", "revlib", "qasmbench_local", "pnnl_qasmbench"} or any(k in src for k in ("mqt", "qasm", "local", "revlib"))
        if not is_real:
            continue
        hf = fp_run_corpus_scale(qc)
        ha = fp_with_angles(qc, strip_meas=True, strip_delay=False, with_global_phase=False)
        hagp = fp_with_angles(qc, strip_meas=True, strip_delay=False, with_global_phase=True)
        ang_tuple = tuple((inst.operation.name, tuple(p_repr(p) for p in inst.operation.params)) for inst in qc.data if inst.operation.name not in ("barrier", "measure"))
        fp_free_to_angles.setdefault(hf, set()).add(ang_tuple)

        if hf not in seen_fp_free:
            seen_fp_free.add(hf)
            angle_free_first_meta[hf] = (src, str(e.get("family", "unknown")), int(qc.num_qubits))
        if ha not in seen_fp_angle:
            seen_fp_angle.add(ha)
            src_counts_fp_angle[src] += 1
            fam_counts_fp_angle[str(e.get("family", "unknown"))] += 1
            nq = qc.num_qubits
            width_of_fp_angle[ha] = nq
            if nq <= 8 and ha not in angle_distinct_small:
                # store pure unitary core without measure/barrier/delay for Operator
                core = qc
                if bool(e.get("pure_unitary")):
                    from qiskit import QuantumCircuit
                    c2 = QuantumCircuit(*qc.qregs, global_phase=qc.global_phase)
                    for inst in qc.data:
                        if inst.operation.name not in ("measure", "barrier", "delay"):
                            c2.append(inst.operation, list(inst.qubits), inst.clbits)
                    core = c2
                angle_distinct_small[ha] = core
        seen_fp_angle_gp.add(hagp)

    # Pure unitary core count from manifest metadata directly (no reload needed beyond seen set)
    # Sample 300 angle-inclusive distinct circuits with n<=8 and test unitary dedup
    rng = random.Random(424242)
    small_keys = sorted(angle_distinct_small.keys())
    sample_keys = rng.sample(small_keys, min(300, len(small_keys)))
    unitary_fps = []
    for ha in sample_keys:
        qc = angle_distinct_small[ha]
        try:
            unitary_fps.append(unitary_global_phase_fp(qc))
        except Exception:
            unitary_fps.append("err:" + ha)
    distinct_unitaries_in_sample = len(set(unitary_fps))

    n_angle_free_collisions_with_diff_angles = sum(1 for hf, s in fp_free_to_angles.items() if len(s) > 1)
    extra_angle_variants_merged = sum(len(s) - 1 for s in fp_free_to_angles.values() if len(s) > 1)

    # Family concentration for reported 1654 angle-free distinct
    # Recompute family/source per angle-free first occurrence for MQT breakdown
    seen_af = set()
    mqt_fams = Counter()
    mqt_width_pairs = set()
    local_dup_bytes = 0
    for e in entries:
        pass  # use stored manifest fields + fingerprints saved below in second lightweight pass? Better do in loop above next time; do manifest-level check here.

    af_src = Counter(m[0] for m in angle_free_first_meta.values())
    af_mqt_fams = Counter(m[1] for m in angle_free_first_meta.values() if m[0] == "mqtbench")
    af_qasm_fams = Counter(m[1] for m in angle_free_first_meta.values() if m[0] == "qasmbench_pnnl")
    corpus_out = {
        "angle_free_source_breakdown_recomputed": dict(af_src),
        "angle_free_mqtbench_distinct_family_count": len(af_mqt_fams),
        "angle_free_qasmbench_distinct_family_count": len(af_qasm_fams),
        "angle_free_top10_mqt_families": af_mqt_fams.most_common(10),
        "manifest_entries": len(entries),
        "entries_loaded_ok": rows_loaded,
        "entries_load_error": n_errors,
        "reproduced_angle_free_distinct": len(seen_fp_free),
        "angle_free_distinct_ratio_vs_48": len(seen_fp_free) / 48.0,
        "angle_inclusive_distinct_positional": len(seen_fp_angle),
        "angle_inclusive_with_global_phase_distinct": len(seen_fp_angle_gp),
        "angle_inclusive_ratio_vs_48": len(seen_fp_angle) / 48.0,
        "angle_inclusive_with_gp_ratio_vs_48": len(seen_fp_angle_gp) / 48.0,
        "angle_free_buckets_colliding_with_distinct_angles_count": n_angle_free_collisions_with_diff_angles,
        "extra_angle_variants_merged_by_angle_free_fingerprint": extra_angle_variants_merged,
        "angle_inclusive_source_breakdown": dict(src_counts_fp_angle),
        "angle_inclusive_distinct_family_count": len(fam_counts_fp_angle),
        "top_20_families_by_angle_inclusive_count": fam_counts_fp_angle.most_common(20),
        "mqtbench_angle_inclusive_distinct": src_counts_fp_angle.get("mqtbench", 0),
        "mqtbench_family_count_among_angle_inclusive": len({k for k in fam_counts_fp_angle if not k.startswith("local_") and not k.startswith("qasmbench_")}),
        "unitary_dedup_sample_size_n_le_8": len(sample_keys),
        "unitary_distinct_in_sample": distinct_unitaries_in_sample,
        "unitary_distinct_fraction_in_sample": distinct_unitaries_in_sample / max(1, len(sample_keys)),
        "estimated_unitary_distinct_lower_bound_from_sample": int(len(seen_fp_angle) * (distinct_unitaries_in_sample / max(1, len(sample_keys)))),
        "estimated_r6_ratio_unitary_dedup_lower": (len(seen_fp_angle) * (distinct_unitaries_in_sample / max(1, len(sample_keys)))) / 48.0,
    }

    # ---------------- r1 throughput investigation ----------------
    from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape
    from src.engine import EngineSession, search_window

    win_data = json.loads((ROOT / "baselines/pre_overhaul/baseline_windows.json").read_text(encoding="utf-8"))
    if isinstance(win_data, dict):
        for k in ("windows", "instances", "items", "data"):
            if k in win_data:
                win_data = win_data[k]
                break
    windows = []
    for idx, item in enumerate(win_data[:30]):
        gates = []
        for g in item["gates"]:
            if isinstance(g, dict):
                gates.append((str(g["name"]), tuple(int(x) for x in g["qubits"]), None if g.get("angle") is None else float(g["angle"])))
            else:
                gates.append((str(g[0]), tuple(int(x) for x in g[1]), None if len(g) <= 2 or g[2] is None else float(g[2])))
        nq = int(item.get("num_qubits", max(max(qs) for _, qs, _ in gates) + 1))
        windows.append((nq, gates))

    quartz_path = ROOT / "data" / "rules" / "quartz_rule_library.json"
    st0 = LandscapeState(windows[0][0], tuple(StateGate(*g) for g in windows[0][1]))
    _ = search_landscape(st0, quartz_path, horizon=3, state_budget=20000, rule_scope="e44_core_v1")

    passes = []
    for p in range(3):
        exp_tot, wall_tot = 0, 0.0
        for nq, gates in windows:
            st = LandscapeState(nq, tuple(StateGate(*g) for g in gates))
            t0 = time.perf_counter()
            cert = search_landscape(st, quartz_path, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
            dt = time.perf_counter() - t0
            exp_tot += int(cert["expanded"])
            wall_tot += dt
        passes.append({"pass": p, "n_windows": 30, "expanded": exp_tot, "wall_s": wall_tot, "states_per_sec": exp_tot / wall_tot})

    # Rust post throughput on same 30 windows
    sess = EngineSession(rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic")
    _ = search_window(windows[0][1], session=sess, method="bfs", horizon=3, max_expansions=20000, time_budget_s=10.0)
    post_exp, post_outer = 0, 0.0
    for nq, gates in windows:
        t0 = time.perf_counter()
        r = search_window(gates, session=sess, method="bfs", horizon=3, max_expansions=20000, time_budget_s=30.0)
        dt = time.perf_counter() - t0
        post_exp += int(r.expanded)
        post_outer += dt
    post_sps = post_exp / post_outer

    eng_speed = json.loads((ROOT / "verification_suite/results/engine_speedup.json").read_text(encoding="utf-8"))
    eng_base = json.loads((ROOT / "baselines/pre_overhaul/engine_baseline.json").read_text(encoding="utf-8"))
    post_sps_full_reported = eng_speed["post_states_per_sec_outer_wall"]
    r1_variants = {
        "reported_post79940_over_pre1939_87": post_sps_full_reported / 1939.8650401195105,
        "reported_post79940_over_pinned_pre609_94": post_sps_full_reported / eng_base["states_expanded_per_sec"],
        "reported_post79940_over_crosswalk_inprocess_py415_52": post_sps_full_reported / 415.5207217051372,
        "reported_post79940_over_crosswalk_clean_bfs_py831_84": post_sps_full_reported / 831.837410837779,
        "our_30win_post_over_our_30win_pre_pass2": post_sps / passes[1]["states_per_sec"],
        "our_30win_post_over_our_30win_pre_pass0": post_sps / passes[0]["states_per_sec"],
    }

    out = {
        "corpus_r6": corpus_out,
        "r1_throughput": {
            "our_30_window_pre_passes": passes,
            "our_30_window_post_outer_sps": post_sps,
            "our_30_window_post_expanded": post_exp,
            "reported_engine_speedup_json": eng_speed,
            "pinned_baseline_st_s": eng_base["states_expanded_per_sec"],
            "pinned_baseline_total_expanded_h3": eng_base["search_landscape_h3"]["total_expanded_h3"],
            "pinned_baseline_total_wall_h3_s": eng_base["search_landscape_h3"]["total_wall_h3_s"],
            "r1_variants": r1_variants,
        },
    }
    (OUT_DIR / "part3_corpus_r1.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
