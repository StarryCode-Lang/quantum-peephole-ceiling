"""Independent post-fix preregistration, r1-r6 and scorecard audit.

Writes ONLY into verification_suite/redteam_metrics_post/.
Never invokes verify_claims.main() or any script that overwrites audited results.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"
sys.path.insert(0, str(ROOT))


def git(*args: str) -> bytes:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False)
    return r.stdout


def git_log(path: str) -> list[dict]:
    out = git("log", "--format=%H%x1f%ci%x1f%s", "--", path).decode("utf-8").strip()
    rows = []
    for line in out.splitlines():
        if line.strip():
            h, ci, s = line.split("\x1f", 2)
            rows.append({"hash": h, "date": ci, "subject": s})
    return rows


def git_log_added(path: str) -> list[dict]:
    out = git("log", "--diff-filter=A", "--format=%H%x1f%ci%x1f%s", "--", path).decode("utf-8").strip()
    rows = []
    for line in out.splitlines():
        if line.strip():
            h, ci, s = line.split("\x1f", 2)
            rows.append({"hash": h, "date": ci, "subject": s})
    return rows


def canonical_op_tuple(op: dict) -> tuple:
    qs = tuple(int(q) for q in op.get("qubits", ()))
    ang = op.get("angle", None)
    if isinstance(ang, (int, float)):
        ang = float(ang)
    return (str(op["name"]), qs, ang)


def rule_sig_from_lhs_rhs(r: dict) -> tuple:
    nq = int(r.get("num_qubits", 0))
    lhs = tuple(canonical_op_tuple(g) for g in r["lhs"])
    rhs = tuple(canonical_op_tuple(g) for g in r["rhs"])
    return (nq, lhs, rhs)


def rule_sig_from_source_target(r: dict) -> tuple:
    nq = int(r["source"]["num_qubits"])
    lhs = tuple(canonical_op_tuple(g) for g in r["source"]["operations"])
    rhs = tuple(canonical_op_tuple(g) for g in r["target"]["operations"])
    return (nq, lhs, rhs)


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


def p_repr(p) -> str:
    try:
        v = float(p)
        if math.isfinite(v):
            return f"{v:.12f}"
    except Exception:
        pass
    return repr(p)


def fp_with_angles(qc, with_gp: bool = False) -> str:
    items = []
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "measure"):
            continue
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        cs = tuple(qc.find_bit(c).index for c in inst.clbits)
        params = tuple(p_repr(p) for p in inst.operation.params)
        items.append(f"{nm}:{qs}:{cs}:{params}")
    gp = f"{float(qc.global_phase):.12f}" if with_gp else "ignored"
    payload = f"{qc.num_qubits}|gp={gp}|" + "|".join(items)
    return hashlib.sha256(payload.encode()).hexdigest()


def main() -> None:
    t_start = time.perf_counter()
    out: dict = {}

    # ---------------- 1. Preregistration & git integrity ----------------
    tracked = [
        "verification_suite/metrics_spec.json",
        "verification_suite/verify_claims.py",
        "verification_suite/independent_equiv.py",
        "src/benchmarks/equivalence.py",
        "verification_suite/run_equivalence_scale.py",
        "verification_suite/run_window_verification.py",
        "verification_suite/run_corpus_scale.py",
        "verification_suite/results/engine_speedup.json",
        "verification_suite/results/window_budget_compare.json",
        "verification_suite/results/window_hard_w20.json",
        "verification_suite/results/equivalence_scale.json",
        "verification_suite/results/corpus_scale.json",
        "verification_suite/results/scorecard.json",
        "verification_suite/results/discovered_rules_independent_audit.json",
        "data/discovered_rules/verified_rules.json",
        "data/rules/quartz_rule_library.json",
        "data/benchmark_corpus/manifest.jsonl",
        "baselines/pre_overhaul/engine_baseline.json",
        "baselines/pre_overhaul/baseline_windows.json",
        "baselines/pre_overhaul/engine_window_results.csv",
    ]
    timeline = {}
    for p in tracked:
        full = git_log(p)
        added = git_log_added(p)
        status = git("status", "--short", "--", p).decode("utf-8").strip()
        timeline[p] = {
            "first_commit": added[-1] if added else (full[-1] if full else None),
            "latest_commit": full[0] if full else None,
            "n_commits": len(full),
            "git_status_short": status,
        }

    spec_log = git_log("verification_suite/metrics_spec.json")
    spec_first_hash = spec_log[-1]["hash"] if spec_log else ""
    spec_show = git("show", f"{spec_first_hash}:verification_suite/metrics_spec.json")
    spec_wt = (ROOT / "verification_suite/metrics_spec.json").read_bytes()
    spec_show_no9 = git("show", "9b5859933:verification_suite/metrics_spec.json")

    vc_diff = git("diff", "3d2a1eba7", "HEAD", "--", "verification_suite/verify_claims.py").decode("utf-8")
    vc_diff_wt = git("diff", "HEAD", "--", "verification_suite/verify_claims.py").decode("utf-8")
    # Extract commit list of verify_claims
    vc_commits = git_log("verification_suite/verify_claims.py")

    out["preregistration_audit"] = {
        "spec_commit_count": len(spec_log),
        "spec_commits": spec_log,
        "spec_first_commit_sha256": hashlib.sha256(spec_show).hexdigest(),
        "spec_9b5859933_sha256": hashlib.sha256(spec_show_no9).hexdigest(),
        "spec_worktree_sha256": hashlib.sha256(spec_wt).hexdigest(),
        "spec_byte_identical_first_commit_to_worktree": spec_show == spec_wt and spec_show == spec_show_no9,
        "spec_commit_date": spec_log[-1]["date"] if spec_log else None,
        "post_results_first_commit_dates": {
            p: (timeline[p]["first_commit"]["date"] if timeline[p]["first_commit"] else None)
            for p in (
                "verification_suite/results/engine_speedup.json",
                "verification_suite/results/window_budget_compare.json",
                "verification_suite/results/equivalence_scale.json",
                "verification_suite/results/corpus_scale.json",
            )
        },
        "timeline": timeline,
        "verify_claims_commits": vc_commits,
        "verify_claims_diff_3d2a1eba7_to_HEAD": vc_diff,
        "verify_claims_uncommitted_diff_vs_HEAD_nonempty": bool(vc_diff_wt.strip()),
        "scorecard_files_present_now": {
            "theory_gate.json": (ROOT / "verification_suite/results/theory_gate.json").is_file(),
            "integrity_gate.json": (ROOT / "verification_suite/results/integrity_gate.json").is_file(),
        },
    }

    # ---------------- 4. Independent scorecard compute_scorecard() (pure function) ----------------
    from verification_suite.verify_claims import compute_scorecard
    card_now = compute_scorecard()
    card_on_disk = json.loads((ROOT / "verification_suite/results/scorecard.json").read_text(encoding="utf-8"))
    out["scorecard_consistency"] = {
        "compute_scorecard_now_ratios": card_now["ratios"],
        "scorecard_on_disk_ratios": card_on_disk["ratios"],
        "ratios_equal_on_disk_vs_now": card_now["ratios"] == card_on_disk["ratios"],
        "compute_scorecard_now_g": card_now["composite_geometric_mean"],
        "scorecard_on_disk_g": card_on_disk["composite_geometric_mean"],
        "compute_scorecard_now_details_r4": card_now["details"]["r4"],
        "compute_scorecard_now_details_r2_r3": card_now["details"]["r2_r3"],
        "on_disk_details_r5_exact_method": card_on_disk["details"]["r5"].get("exact_method"),
        "now_details_r5_exact_method": card_now["details"]["r5"].get("exact_method"),
        "compute_scorecard_composite_10x_pass": card_now["composite_10x_pass"],
        "theory_gate_now": card_now["theory_gate"],
        "integrity_gate_now": card_now["integrity_gate"],
    }

    # ---------------- r4 rule library audit ----------------
    from src.engine import load_quartz_rules, load_discovered_rules
    from src.optimisation.certified_landscape import filter_rule_scope
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator
    import numpy as np

    qlib = json.loads((ROOT / "data/rules/quartz_rule_library.json").read_text(encoding="utf-8"))["rules"]
    fam_counts = Counter(str(r.get("rule_family")) for r in qlib)
    q_loaded_full, q_stats_full = load_quartz_rules("full", return_stats=True)
    q_loaded_e44, q_stats_e44 = load_quartz_rules("e44_core_v1", return_stats=True)
    q_only = [
        r for r in qlib
        if r.get("rule_family") == "quartz_v1"
        or ("source" in r and "target" in r and r.get("rule_family") not in ("pair_v1", "structural_exchange_v1"))
    ]
    q_e44_raw = filter_rule_scope(q_only, "e44_core_v1")
    q_e44_nonempty = [r for r in q_e44_raw if r["source"].get("operations")]
    # All rules in JSON satisfying numeric e44 bounds with non-empty source:
    q_alljson_e44_nonempty = [
        r for r in qlib
        if "source" in r and r["source"].get("operations")
        and int(r["source"]["num_qubits"]) <= 2
        and len(r["source"]["operations"]) <= 4
        and len(r["target"]["operations"]) <= 6
    ]

    disc_data = json.loads((ROOT / "data/discovered_rules/verified_rules.json").read_text(encoding="utf-8"))
    disc_rules = disc_data["rules"] if isinstance(disc_data, dict) else disc_data
    audit = json.loads((ROOT / "verification_suite/results/discovered_rules_independent_audit.json").read_text(encoding="utf-8"))

    disc_sigs = [rule_sig_from_lhs_rhs(r) for r in disc_rules]
    disc_distinct = len(set(disc_sigs))
    q_loaded_sigs = set()
    for r in q_loaded_full:
        q_loaded_sigs.add((
            int(r.num_qubits),
            tuple((op.name, tuple(op.qubits), None if op.angle is None else float(op.angle)) for op in r.lhs),
            tuple((op.name, tuple(op.qubits), None if op.angle is None else float(op.angle)) for op in r.rhs),
        ))

    def disc_e44_ok(r: dict) -> bool:
        nq = int(r.get("num_qubits", 0))
        return nq <= 2 and len(r["lhs"]) <= 4 and len(r["rhs"]) <= 6

    disc_e44 = [r for r in disc_rules if disc_e44_ok(r)]
    disc_e44_sigs = set(rule_sig_from_lhs_rhs(r) for r in disc_e44)
    q_e44_sigs = set(rule_sig_from_source_target(r) for r in q_e44_nonempty)

    # Check non-numeric angle rules among 4800
    non_numeric_angles = 0
    non_identity_wire_perm = 0
    for r in disc_rules:
        for g in r["lhs"] + r["rhs"]:
            if g.get("angle") is not None and not isinstance(g.get("angle"), (int, float)):
                non_numeric_angles += 1
        if r.get("wire_perm") not in (None, [0], "identity", "identity"):
            non_identity_wire_perm += 1

    # Spot check 100 discovered rules with Qiskit Operator (strict Frobenius < 1e-10)
    def build_qc_from_ops(ops: list[dict], nq: int) -> QuantumCircuit:
        qc = QuantumCircuit(nq)
        for g in ops:
            nm = g["name"]
            qs = list(g["qubits"])
            ang = g.get("angle")
            if nm == "rz":
                qc.rz(float(ang), qs[0])
            elif nm in ("rx", "ry"):
                qc.__getattribute__(nm)(float(ang), qs[0])
            elif nm in ("p", "phase"):
                qc.p(float(ang), qs[0])
            elif nm in ("h", "x", "y", "z", "s", "t", "sdg", "tdg", "sx"):
                qc.__getattribute__(nm)(qs[0])
            elif nm == "cx":
                qc.cx(qs[0], qs[1])
            elif nm == "cz":
                qc.cz(qs[0], qs[1])
            elif nm == "swap":
                qc.swap(qs[0], qs[1])
            else:
                raise ValueError(f"unhandled gate {nm}")
        return qc

    rng = random.Random(20261230)
    sample_idx = rng.sample(range(len(disc_rules)), 100)
    op_pass = 0
    op_fails = []
    max_frob_seen = 0.0
    for i in sample_idx:
        r = disc_rules[i]
        try:
            nq = max(int(r.get("num_qubits", 0)), max((q for g in r["lhs"] + r["rhs"] for q in g["qubits"]), default=0) + 1)
            ua = Operator(build_qc_from_ops(r["lhs"], nq)).data
            ub = Operator(build_qc_from_ops(r["rhs"], nq)).data
            ph = np.angle(np.trace(ua.conj().T @ ub))
            frob = float(np.linalg.norm(ua - np.exp(-1j * ph) * ub))
            max_frob_seen = max(max_frob_seen, frob)
            if frob < 1e-10:
                op_pass += 1
            else:
                op_fails.append({"idx": i, "id": r.get("id"), "frob": frob})
        except Exception as e:
            op_fails.append({"idx": i, "error": f"{type(e).__name__}: {e}"})

    n_num_e44 = int(q_stats_full["loaded_rules"]) + disc_distinct
    n_e44_num_sigs = len(disc_e44_sigs | q_e44_sigs)

    r4_variants = {
        "official_a_1462_plus_disc_over_149": n_num_e44 / 149.0,
        "rawlib_1474_plus_disc_over_149_for_reference": (1474 + disc_distinct) / 149.0,
        "full_over_full_1474": n_num_e44 / 1474.0,
        "full_loaded_over_loaded_1462": n_num_e44 / 1462.0,
        "e44_scope_symmetric_distinct_union": (len(disc_e44_sigs - q_e44_sigs) + len(q_e44_sigs)) / len(q_e44_sigs),
        "e44_scope_symmetric_simple_sum": (len(q_e44_sigs) + len(disc_e44_sigs)) / len(q_e44_sigs),
    }

    out["r4_audit"] = {
        "quartz_library_json_total_entries": len(qlib),
        "quartz_library_family_counts": dict(fam_counts),
        "quartz_v1_raw_count": len(q_only),
        "load_quartz_rules_full_stats": q_stats_full,
        "load_quartz_rules_e44_stats": q_stats_e44,
        "quartz_empty_source_count_among_1474": 1474 - int(q_stats_full["loaded_rules"]),
        "e44_scope_quartz_nonempty_count": len(q_e44_nonempty),
        "all_json_entries_numeric_e44_nonempty_count": len(q_alljson_e44_nonempty),
        "discovered_file_count": len(disc_rules),
        "discovered_distinct_exact_templates_recomputed": disc_distinct,
        "audit_file_distinct_exact_templates": audit.get("distinct_exact_templates_among_passing"),
        "audit_file_fail_count": audit.get("independent_operator_fail_count"),
        "discovered_loaded_by_engine_count": len(load_discovered_rules(ROOT / "data/discovered_rules/verified_rules.json")),
        "discovered_non_numeric_angle_count": non_numeric_angles,
        "discovered_overlap_with_loaded_quartz_templates": len(set(disc_sigs) & q_loaded_sigs),
        "discovered_satisfying_e44_scope_count": len(disc_e44),
        "discovered_e44_distinct_templates": len(disc_e44_sigs),
        "discovered_e44_new_templates_not_in_quartz_e44": len(disc_e44_sigs - q_e44_sigs),
        "operator_spotcheck_100_strict_frob_1e_10_pass": op_pass,
        "operator_spotcheck_100_max_frob": max_frob_seen,
        "operator_spotcheck_100_failures": op_fails,
        "r4_variants": r4_variants,
        "parametric_rules_context": {
            "count_in_parametric_rules_json": len(json.loads((ROOT / "data/discovered_rules/parametric_rules.json").read_text(encoding="utf-8"))["rules"]),
            "trigger_eval": json.loads((ROOT / "runs/param_rules_eval/trigger_eval.json").read_text(encoding="utf-8")) if (ROOT / "runs/param_rules_eval/trigger_eval.json").is_file() else None,
        },
    }

    # ---------------- r1 engine baseline and warm spot check ----------------
    eng_speed = json.loads((ROOT / "verification_suite/results/engine_speedup.json").read_text(encoding="utf-8"))
    eng_base = json.loads((ROOT / "baselines/pre_overhaul/engine_baseline.json").read_text(encoding="utf-8"))
    with (ROOT / "baselines/pre_overhaul/engine_window_results.csv").open(encoding="utf-8", newline="") as fh:
        csv_rows = sorted(csv.DictReader(fh), key=lambda r: int(r["index"]))

    from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape
    from src.engine import EngineSession, search_window

    bw_raw = json.loads((ROOT / "baselines/pre_overhaul/baseline_windows.json").read_text(encoding="utf-8"))
    if isinstance(bw_raw, dict):
        for k in ("windows", "instances", "items", "data"):
            if k in bw_raw:
                bw_raw = bw_raw[k]
                break

    def parse_win(item: dict, idx: int) -> dict:
        gates = []
        for g in item["gates"]:
            if isinstance(g, dict):
                a = g.get("angle")
                gates.append((str(g["name"]), tuple(int(x) for x in g["qubits"]), None if a is None else float(a)))
            else:
                gates.append((str(g[0]), tuple(int(x) for x in g[1]), None if len(g) <= 2 or g[2] is None else float(g[2])))
        nq = int(item.get("num_qubits", max(max(qs) for _, qs, _ in gates) + 1))
        return {"index": idx, "num_qubits": nq, "gates": gates}

    wins30 = [parse_win(item, i) for i, item in enumerate(bw_raw[:30])]
    quartz_path = ROOT / "data" / "rules" / "quartz_rule_library.json"
    w0 = wins30[0]
    st0 = LandscapeState(w0["num_qubits"], tuple(StateGate(*g) for g in w0["gates"]))
    _ = search_landscape(st0, quartz_path, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
    sess = EngineSession(rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic")
    _ = search_window(w0["gates"], session=sess, method="bfs", horizon=3, max_expansions=20000, time_budget_s=10.0)

    def run_pre30():
        exp_t, wall_t, exps, costs = 0, 0.0, [], []
        for w in wins30:
            st = LandscapeState(w["num_qubits"], tuple(StateGate(*g) for g in w["gates"]))
            t0 = time.perf_counter()
            c = search_landscape(st, quartz_path, horizon=3, state_budget=20000, rule_scope="e44_core_v1")
            dt = time.perf_counter() - t0
            exp_t += int(c["expanded"])
            wall_t += dt
            exps.append(int(c["expanded"]))
            costs.append(int(c["best_cost"]))
        return {"expanded": exp_t, "wall_s": wall_t, "sps": exp_t / wall_t, "exps": exps, "costs": costs}

    def run_post30():
        exp_t, wall_t, exps, costs = 0, 0.0, [], []
        for w in wins30:
            t0 = time.perf_counter()
            r = search_window(w["gates"], session=sess, method="bfs", horizon=3, max_expansions=20000, time_budget_s=30.0)
            dt = time.perf_counter() - t0
            exp_t += int(r.expanded)
            wall_t += dt
            exps.append(int(r.expanded))
            costs.append(int(r.best_cost))
        return {"expanded": exp_t, "wall_s": wall_t, "sps": exp_t / wall_t, "exps": exps, "costs": costs}

    # Alternating interleaved measurement (P0, Q0, P1, Q1, P2, Q2)
    interleaved = []
    pre_runs, post_runs = [], []
    for rep in range(3):
        p = run_pre30()
        q = run_post30()
        pre_runs.append(p)
        post_runs.append(q)
        interleaved.append({
            "rep": rep,
            "pre_sps": p["sps"],
            "post_outer_sps": q["sps"],
            "ratio": q["sps"] / p["sps"],
            "expanded_match_frac": sum(1 for a, b in zip(p["exps"], q["exps"]) if a == b) / 30.0,
            "best_cost_match_frac": sum(1 for a, b in zip(p["costs"], q["costs"]) if a == b) / 30.0,
        })

    # CSV consistency with window_budget_compare pre values
    win_bc = json.loads((ROOT / "verification_suite/results/window_budget_compare.json").read_text(encoding="utf-8"))
    rows_bc = win_bc["rows"]
    recompute_pre_mean = sum(r["pre_sav_B"] for r in rows_bc) / len(rows_bc)
    recompute_post_mean = sum(r["post_c_sav"] for r in rows_bc) / len(rows_bc)
    recompute_post_q_mean = sum(r["post_q_sav"] for r in rows_bc) / len(rows_bc)
    raw_pw = sum(1 for i, r in enumerate(rows_bc) if r["tzap_raw_sav"] is not None and csv_rows[i]["tzap_valid_equiv"] == "True" and r["pre_sav_B"] > r["tzap_raw_sav"])
    raw_cw = sum(1 for i, r in enumerate(rows_bc) if csv_rows[i]["tzap_valid_equiv"] == "True" and r["post_c_sav"] > r["tzap_raw_sav"])
    # Use row's own tzap_nam_sav and CSV saving_1s_budget cross-check
    csv_pre_1s = [int(r["saving_1s_budget"]) for r in csv_rows[:len(rows_bc)]]
    pre_savB_eq_csv_1s_count = sum(1 for r, s1 in zip(rows_bc, csv_pre_1s) if r["pre_sav_B"] == s1)
    nam_pw_from_rows = sum(1 for r in rows_bc if r["pre_sav_B"] > 0)  # placeholder replaced below
    # Recompute NAM pre wins using CSV saving_1s_budget vs tzap_saving_nam (method used in run_window_verification.py)
    nam_pre_wins_csv = sum(1 for i, r in enumerate(rows_bc) if csv_rows[i]["tzap_valid_equiv"] == "True" and int(csv_rows[i]["saving_1s_budget"]) > int(csv_rows[i]["tzap_saving_nam"]))
    nam_post_wins_rows = sum(1 for i, r in enumerate(rows_bc) if csv_rows[i]["tzap_valid_equiv"] == "True" and int(r["post_c_nam_sav"]) > int(csv_rows[i]["tzap_saving_nam"]))
    # Also NAM wins using row's own pre_sav_B vs row's tzap_nam_sav
    nam_pre_wins_rowB = sum(1 for i, r in enumerate(rows_bc) if csv_rows[i]["tzap_valid_equiv"] == "True" and r["pre_sav_B"] > r["tzap_nam_sav"])

    csv_h3_match_count = sum(1 for i, r in enumerate(rows_bc) if int(csv_rows[i]["h3_saving"]) <= r["pre_sav_B"] + 10)
    # Check engine_baseline.json search_landscape_h3 per-window expanded vs CSV h3_expanded
    h3_rows_base = eng_base.get("search_landscape_h3", {}).get("rows", [])
    h3_exp_csv_eq = None
    if h3_rows_base and isinstance(h3_rows_base[0], dict) and "expanded" in h3_rows_base[0]:
        h3_exp_csv_eq = sum(1 for a, b in zip(h3_rows_base, csv_rows) if int(a["expanded"]) == int(b["h3_expanded"])) / len(csv_rows)

    # w20 rows consistency
    w20 = json.loads((ROOT / "verification_suite/results/window_hard_w20.json").read_text(encoding="utf-8"))
    w20_rows = w20.get("rows", [])
    w20_recomp = {}
    if w20_rows:
        print("w20 row0 keys:", list(w20_rows[0].keys()))

    out["r1_audit"] = {
        "engine_speedup_json": eng_speed,
        "engine_baseline_pinned_sps": eng_base["states_expanded_per_sec"],
        "engine_baseline_n_windows": eng_base["n_windows"],
        "engine_baseline_rule_scope": eng_base["rule_scope"],
        "engine_baseline_meta": eng_base.get("meta"),
        "r1_ratio_recomputed_from_json_sps": eng_speed["post_states_per_sec_outer_wall"] / eng_speed["pre_states_per_sec"],
        "r1_ratio_over_pinned_609_94": eng_speed["post_states_per_sec_outer_wall"] / eng_base["states_expanded_per_sec"],
        "h3_expanded_csv_match_frac_in_baseline_json": h3_exp_csv_eq,
        "our_30_window_interleaved_warm": interleaved,
        "our_30_window_warm_ratio_range": [min(x["ratio"] for x in interleaved[1:]), max(x["ratio"] for x in interleaved)],
        "our_30_window_mean_warm_ratio_reps1_2": sum(x["ratio"] for x in interleaved[1:]) / 2.0,
        "csv_h3_le_pre_savB_consistency_count_of_200": csv_h3_match_count,
    }

    out["r2_r3_audit"] = {
        "reported": {k: v for k, v in win_bc.items() if k != "rows"},
        "recomputed": {
            "pre_mean_saving": recompute_pre_mean,
            "post_combined_mean_saving": recompute_post_mean,
            "post_quartz_mean_saving": recompute_post_q_mean,
            "r2_ratio": recompute_post_mean / recompute_pre_mean,
            "r3_ratio_from_reported_wins": (win_bc["post_wins_vs_tzap"] + 0.5) / (win_bc["pre_wins_vs_tzap"] + 0.5),
            "raw_pre_wins_recomputed": raw_pw,
            "raw_post_wins_recomputed": raw_cw,
            "raw_r3_from_recomputed_wins": (raw_cw + 0.5) / (raw_pw + 0.5),
            "nam_pre_wins_csv_1s_basis": nam_pre_wins_csv,
            "nam_pre_wins_row_savB_basis": nam_pre_wins_rowB,
            "nam_post_wins_recomputed": nam_post_wins_rows,
            "pre_savB_equals_csv_saving_1s_count_of_200": pre_savB_eq_csv_1s_count,
            "csv_tzap_raw_sav_matches_row_count": sum(1 for i, r in enumerate(rows_bc) if int(csv_rows[i]["tzap_saving_raw"]) == r["tzap_raw_sav"]),
            "csv_tzap_nam_sav_matches_row_count": sum(1 for i, r in enumerate(rows_bc) if int(csv_rows[i]["tzap_saving_nam"]) == r["tzap_nam_sav"]),
        },
        "pre_mean_wall_spent_s": win_bc["pre_mean_wall_spent_s"],
        "post_combined_mean_wall_s": win_bc["post_combined_mean_wall_s"],
        "w20_sensitivity": {
            "n_windows": w20["n_windows"],
            "window_width_gates": w20["window_width_gates"],
            "pre_mean_saving": w20["pre_mean_saving"],
            "post_combined_matched_wall_mean_saving": w20["post_combined_matched_wall_mean_saving"],
            "post_combined_full_budget_mean_saving": w20["post_combined_full_budget_mean_saving"],
            "r2_ratio_matched_wall": w20["r2_ratio_matched_wall"],
            "r2_ratio_full_budget": w20["r2_ratio_full_budget"],
            "r3_ratio_vs_tzap_matched": w20["r3_ratio_vs_tzap_matched"],
            "r3_ratio_vs_tzap_fullB": w20["r3_ratio_vs_tzap_fullB"],
            "pre_mean_wall_spent_s": w20["pre_mean_wall_spent_s"],
            "pre_recomputed_from_rows": (sum(r.get("pre_sav_matched", r.get("pre_sav", 0)) for r in w20_rows) / len(w20_rows)) if w20_rows else None,
        },
    }

    # ---------------- r5 consistency ----------------
    eq_scale = json.loads((ROOT / "verification_suite/results/equivalence_scale.json").read_text(encoding="utf-8"))
    out["r5_audit"] = {
        "max_exact_qubit_width": eq_scale.get("max_exact_qubit_width"),
        "verified_by_script": eq_scale.get("verified_by_script"),
        "n_scale_entries": len(eq_scale.get("scale_results", [])),
        "all_scale_flags_true": all(r.get("all_5_seeds_pos_and_15_neg_passed") and r.get("benchmarks_module_agreement") for r in eq_scale.get("scale_results", [])),
        "all_mixed_flags_true": all(r.get("both_modules_agree") for r in eq_scale.get("mixed_irrational_scale_extension", [])),
        "r5_ratio": (eq_scale.get("max_exact_qubit_width") / 10.0) if eq_scale.get("verified_by_script") else None,
    }

    # ---------------- r6 corpus independent reload ----------------
    from src.benchmarks.corpus import load_circuit
    mf_path = ROOT / "data/benchmark_corpus/manifest.jsonl"
    entries = [json.loads(line) for line in mf_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    mf_fps = set(str(e.get("circuit_fingerprint")) for e in entries if e.get("loadable") in (True, "True"))

    seen_af, seen_ang, seen_ang_gp = set(), set(), set()
    af_src = Counter()
    af_mqt_fams = Counter()
    ang_src = Counter()
    ang_fams = Counter()
    n_loaded = n_err = 0
    width_buckets_af = {"1-8": 0, "9-16": 0, "17-32": 0, "33-64": 0, "65+": 0}
    for e in entries:
        src = str(e.get("source", "unknown")).lower()
        try:
            qc = load_circuit(e)
            if qc is None or qc.num_qubits < 1:
                n_err += 1
                continue
        except Exception:
            n_err += 1
            continue
        n_loaded += 1
        is_real = src in {"mqtbench", "qasmbench_pnnl", "qasmbench", "local", "revlib", "qasmbench_local", "pnnl_qasmbench"} or any(k in src for k in ("mqt", "qasm", "local", "revlib"))
        if not is_real:
            continue
        hf = fp_run_corpus_scale(qc)
        ha = fp_with_angles(qc, with_gp=False)
        hagp = fp_with_angles(qc, with_gp=True)
        if hf not in seen_af:
            seen_af.add(hf)
            af_src[src] += 1
            af_mqt_fams[str(e.get("family", "unknown"))] += 1
            nq = qc.num_qubits
            b = "1-8" if nq <= 8 else ("9-16" if nq <= 16 else ("17-32" if nq <= 32 else ("33-64" if nq <= 64 else "65+")))
            width_buckets_af[b] += 1
        if ha not in seen_ang:
            seen_ang.add(ha)
            ang_src[src] += 1
            ang_fams[str(e.get("family", "unknown"))] += 1
        seen_ang_gp.add(hagp)

    corp_json = json.loads((ROOT / "verification_suite/results/corpus_scale.json").read_text(encoding="utf-8"))
    out["r6_audit"] = {
        "corpus_scale_json": corp_json,
        "recomputed_manifest_entries": len(entries),
        "recomputed_loaded_ok": n_loaded,
        "recomputed_load_errors": n_err,
        "recomputed_angle_free_distinct": len(seen_af),
        "recomputed_angle_free_ratio_vs_48": len(seen_af) / 48.0,
        "recomputed_angle_inclusive_distinct": len(seen_ang),
        "recomputed_angle_inclusive_ratio_vs_48": len(seen_ang) / 48.0,
        "recomputed_angle_and_gp_inclusive_distinct": len(seen_ang_gp),
        "manifest_distinct_circuit_fingerprint_loadable": len(mf_fps),
        "manifest_circuit_fingerprint_ratio_vs_48": len(mf_fps) / 48.0,
        "width_buckets_angle_free_recomputed": width_buckets_af,
        "angle_free_source_breakdown": dict(af_src),
        "angle_inclusive_source_breakdown": dict(ang_src),
        "mqtbench_angle_free_distinct": af_src.get("mqtbench", 0),
        "mqtbench_angle_free_family_count": sum(1 for k, v in af_mqt_fams.items() if v > 0 and True) and len([k for k in af_mqt_fams if af_src.get("mqtbench", 0) > 0]) ,
        "distinct_mqtbench_families_among_all_manifest": len({str(e.get("family")) for e in entries if str(e.get("source")).lower() == "mqtbench"}),
        "mqtbench_share_of_angle_free": af_src.get("mqtbench", 0) / max(1, len(seen_af)),
        "top10_angle_free_families": af_mqt_fams.most_common(10),
        "angle_inclusive_total_family_count": len(ang_fams),
    }
    # Compute exact mqt distinct families from first-seen set
    out["r6_audit"]["mqtbench_angle_free_family_count"] = len({f for f in af_mqt_fams if af_mqt_fams[f] > 0 and any(True for _ in [0])})  # refine below if needed

    # Geometric means (recomputed from raw components)
    r1_off = eng_speed["r1_ratio"]
    r2_off = recompute_post_mean / recompute_pre_mean
    r3_off = (win_bc["post_wins_vs_tzap"] + 0.5) / (win_bc["pre_wins_vs_tzap"] + 0.5)
    r4_off = r4_variants["official_a_1462_plus_disc_over_149"]
    r5_off = out["r5_audit"]["r5_ratio"]
    r6_off = len(seen_af) / 48.0

    r1_warm = out["r1_audit"]["our_30_window_mean_warm_ratio_reps1_2"]

    def g6(r1, r2, r3, r4, r5, r6):
        vals = [r1, r2, r3, r4, r5, r6]
        return math.exp(sum(math.log(v) for v in vals) / 6.0), sum(1 for v in vals if v >= 10.0)

    gs = {}
    variants_def = {
        "G_official_recomputed": (r1_off, r2_off, r3_off, r4_off, r5_off, r6_off),
        "G_official_but_r4_vs_1474": (r1_off, r2_off, r3_off, r4_variants["full_over_full_1474"], r5_off, r6_off),
        "G_official_but_r4_loaded_over_1462": (r1_off, r2_off, r3_off, r4_variants["full_loaded_over_loaded_1462"], r5_off, r6_off),
        "G_official_but_r4_e44_symmetric": (r1_off, r2_off, r3_off, r4_variants["e44_scope_symmetric_distinct_union"], r5_off, r6_off),
        "G_official_but_r6_angle_inclusive": (r1_off, r2_off, r3_off, r4_off, r5_off, len(seen_ang) / 48.0),
        "G_warm_r1_and_official_rest": (r1_warm, r2_off, r3_off, r4_off, r5_off, r6_off),
        "G_warm_r1_and_r4_vs_1474": (r1_warm, r2_off, r3_off, r4_variants["full_over_full_1474"], r5_off, r6_off),
        "G_warm_r1_and_r4_e44_symmetric": (r1_warm, r2_off, r3_off, r4_variants["e44_scope_symmetric_distinct_union"], r5_off, r6_off),
        "G_all_symmetric_warm_r1_r4_1474_r6_ang": (r1_warm, r2_off, r3_off, r4_variants["full_over_full_1474"], r5_off, len(seen_ang) / 48.0),
        "G_w20_r2_r3_with_r4_1474_warm_r1": (r1_warm, w20["r2_ratio_matched_wall"], w20["r3_ratio_vs_tzap_matched"], r4_variants["full_over_full_1474"], r5_off, r6_off),
    }
    for k, tup in variants_def.items():
        g, cnt = g6(*tup)
        gs[k] = {"axes": list(tup), "G": g, "axes_ge_10_count": cnt, "passes_G10_and_4axes": bool(g >= 10.0 and cnt >= 4)}

    out["recomputed_six_axes_official"] = {"r1": r1_off, "r2": r2_off, "r3": r3_off, "r4": r4_off, "r5": r5_off, "r6": r6_off}
    out["geometric_mean_variants"] = gs
    out["audit_wall_s"] = time.perf_counter() - t_start

    (OUT_DIR / "prereg_and_axes_audit.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("WROTE prereg_and_axes_audit.json in", round(out["audit_wall_s"], 2), "s")
    print(json.dumps({
        "ratios_official": out["recomputed_six_axes_official"],
        "r4_variants": r4_variants,
        "G_variants": {k: (round(v["G"], 4), v["axes_ge_10_count"]) for k, v in gs.items()},
        "warm_r1": [round(x["ratio"], 2) for x in interleaved],
        "r6": {k: out["r6_audit"][k] for k in ("recomputed_angle_free_distinct", "recomputed_angle_inclusive_distinct", "manifest_distinct_circuit_fingerprint_loadable", "recomputed_loaded_ok", "recomputed_load_errors")},
        "scorecard_consistency_ratios_equal": out["scorecard_consistency"]["ratios_equal_on_disk_vs_now"],
    }, indent=2))


if __name__ == "__main__":
    main()
