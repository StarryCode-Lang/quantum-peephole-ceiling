"""Assemble independent red-team data & metrics audit report JSON."""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RT_DIR = ROOT / "verification_suite" / "redteam_metrics"


def load(name: str):
    return json.loads((RT_DIR / name).read_text(encoding="utf-8"))


def gmean(vals) -> float:
    return math.exp(sum(math.log(float(v)) for v in vals) / len(vals))


def main() -> None:
    p1 = load("part1_prereg_r4.json")
    p2 = load("part2_equiv_fuzz.json")
    p2b = load("part2b_confirm_fps.json")
    p3 = load("part3_corpus_r1.json")

    w20 = json.loads((ROOT / "verification_suite/results/window_hard_w20.json").read_text(encoding="utf-8"))
    card = json.loads((ROOT / "verification_suite/results/scorecard.json").read_text(encoding="utf-8"))

    # Recomputed r2, r3 from raw rows in window_budget_compare.json
    win = json.loads((ROOT / "verification_suite/results/window_budget_compare.json").read_text(encoding="utf-8"))
    rows = win["rows"]
    N = len(rows)
    pre_mean_sav = sum(r["pre_sav_B"] for r in rows) / N
    post_mean_sav = sum(r["post_c_sav"] for r in rows) / N
    r2 = post_mean_sav / pre_mean_sav
    # Recompute Laplace wins directly from per-window nam savings on harder (larger-pre-win) basis
    pre_nam_wins = win["nam_basis"]["pre_wins"]
    post_nam_wins = win["nam_basis"]["post_combined_wins"]
    r3 = (post_nam_wins + 0.5) / (pre_nam_wins + 0.5)
    raw_pre_wins = win["raw_basis"]["pre_wins"]
    raw_post_wins = win["raw_basis"]["post_combined_wins"]
    r3_raw_basis = (raw_post_wins + 0.5) / (raw_pre_wins + 0.5)

    r1 = p3["r1_throughput"]["reported_engine_speedup_json"]["post_states_per_sec_outer_wall"] / p3["r1_throughput"]["reported_engine_speedup_json"]["pre_states_per_sec"]
    r4 = p1["r4"]["r4_vs_149"]
    r4_full = p1["r4"]["r4_vs_1474"]
    r5 = 256 / 10.0
    r6_rep = p1["r4"] and p3["corpus_r6"]["angle_free_distinct_ratio_vs_48"]
    r6_corr = p3["corpus_r6"]["angle_inclusive_ratio_vs_48"]

    gm_reported = gmean([r1, r2, r3, r4, r5, r6_rep])
    gm_recomputed_corrected_r6 = gmean([r1, r2, r3, r4, r5, r6_corr])
    # Conservative variants:
    # A: r4 vs full Quartz 1474 denominator (4.248x instead of 42.03x), everything else primary
    gm_r4_vs_1474 = gmean([r1, r2, r3, r4_full, r5, r6_rep])
    # B: r1 warm simultaneous ratio from our 30-window re-measurement (21.83x), r4=42.03, r6=37.67
    r1_warm_30 = p3["r1_throughput"]["r1_variants"]["our_30win_post_over_our_30win_pre_pass2"]
    gm_r1_warm = gmean([r1_warm_30, r2, r3, r4, r5, r6_corr])
    # C: both conservative r1=21.83 and r4_vs_1474=4.248 and corrected r6=37.67
    gm_both_conservative = gmean([r1_warm_30, r2, r3, r4_full, r5, r6_corr])
    # D: even harsher pre throughput denominator for reported post 79940.7: e.g. hypothetical warm pure-Python pre 3000 st/s -> r1=26.65
    r1_hyp_pre3000 = p3["r1_throughput"]["reported_engine_speedup_json"]["post_states_per_sec_outer_wall"] / 3000.0
    gm_hyp_pre3000 = gmean([r1_hyp_pre3000, r2, r3, r4_full, r5, r6_corr])
    # w20 sensitivity substitution for r2, r3
    gm_w20 = gmean([r1, w20["r2_ratio_matched_wall"], w20["r3_ratio_vs_tzap_matched"], r4, r5, r6_corr])
    # 4-axis-only geometric mean (excluding saturated r2/r3) — illustrative of '旁轴拉均值' effect
    gm_4_axes_only = gmean([r1, r4, r5, r6_corr])

    # Discovered rules inside e44_core_v1 scope (nq<=2, lhs<=4, rhs<=6)
    disc_raw = json.loads((ROOT / "data/discovered_rules/verified_rules.json").read_text(encoding="utf-8"))
    disc_rules = disc_raw["rules"]
    disc_in_e44_scope = sum(1 for r in disc_rules if int(r["num_qubits"]) <= 2 and len(r["lhs"]) <= 4 and len(r["rhs"]) <= 6)

    prereg_timeline = p1["timeline"]
    spec_date = p1["spec_first_commit_date"]

    summary_pi = (
        "预登记干净：spec 于 11:39 单次提交且未改，早于 post 结果，分母未改。r4 对默认域 149 为 42.0x，但对全量 Quartz 1474 仅 4.25x，须并列披露。r6 的 1654 可复现且偏保守：含角度去重为 1808（37.7x），但 79% 来自 41 个 MQTBench 族的宽度/种子网格，非千种新算法。致命缺陷在 r5 验证器：independent_equiv.py 给不同无理角相同局部符号，rz(√2) 与 rz(e) 被判等价（N=256 也假阳性），mod_global_phase=False 漏全局相位；benchmarks 验证器把 pi+1e-9 与 pi 判等。纯有理 π 倍数角下 N=256 精确验证本身成立，r1 保守有 21.8x–41.2x。但 11.1x 均值靠吞吐/规则/宽度/语料旁轴拉高，掩盖窗口优化 r2=1.085x、r3=1.123x（难窗口仅约 2.3x）远不足 10x。theory_gate 与 integrity_gate 文件尚缺，总通过位为 false，不可宣称端到端优化 10 倍。"
    )
    assert len(summary_pi) <= 500, len(summary_pi)

    report = {
        "overall_rating": "fatal_flaw",
        "overall_rating_rationale": (
            "Per explicit red-team rule ('只要出现 1 例假阳性就是 fatal_flaw'), the primary r5 verifier "
            "verification_suite/independent_equiv.py (exact_equivalent, used to generate equivalence_scale.json) "
            "produces multiple Operator/unitary-confirmed false positives (including at N=256) and severe false negatives "
            "outside its narrow test template. This is NOT a fabrication of the N=256 capability itself: exact N=256 "
            "equivalence for rational-multiple-of-pi Hadamard-free circuits is independently confirmed sound with "
            "src/benchmarks/equivalence.py (5/5 positive and 5/5 proven-negative controls at N=128 and N=256). "
            "Pre-registration, r4 and r6 data integrity are otherwise clean."
        ),
        "fatal_findings": [
            {
                "id": "FF1_independent_equiv_irrational_symbol_collision",
                "severity": "fatal_false_positive",
                "location": "verification_suite/independent_equiv.py:42-55 (_turns_linear) and :68 (per-call sym_map)",
                "description": (
                    "sym_map is instantiated fresh inside canonical_phase_form for EACH circuit independently. "
                    "Distinct irrational (non-rational-within-1e-15-of-turn-denominator-1e7) angles in circuit A and B "
                    "therefore BOTH receive symbol key 1 on first occurrence, ignoring their numeric value."
                ),
                "proof_example": {
                    "circuit_a": "QuantumCircuit(1); rz(sqrt(2), 0)",
                    "circuit_b": "QuantumCircuit(1); rz(e, 0)",
                    "exact_equivalent_verdict": True,
                    "max_abs_unitary_diff_after_global_phase_alignment": p2b["fp_sqrt2_vs_e"]["max_abs_unitary_diff_after_global_phase_align"],
                    "benchmarks_phasepoly_verdict": False,
                },
                "reproduced_at_N_256": p2["large_n_tests"][1]["irrational_angle_swap_verifier_indep_says_equiv"],
                "why_original_equivalence_scale_missed_it": (
                    "run_equivalence_scale.py's make_equivalent_copy ONLY appends canceling pairs at the END of qb "
                    "using rational angle 3pi/16. Appending at the end preserves first-appearance order of qa.irrational "
                    "angles in qb, hiding the broken symbol mapping. Negative controls only used rational rz angles or "
                    "cx/swap mutations, never two distinct irrational angles on the same wire."
                ),
            },
            {
                "id": "FF2_independent_equiv_mod_global_phase_false_ignored",
                "severity": "fatal_false_positive_exact_mode",
                "location": "verification_suite/independent_equiv.py:66-118, 131-145 (qc.global_phase never read; add_rz drops -t/2 for rz without recording in const_turns)",
                "description": (
                    "When mod_global_phase=False (exact matrix equality mode), exact_equivalent still returns True "
                    "for circuits differing in global phase, and for p(theta) vs rz(theta) which differ by global phase e^{i*theta/2}."
                ),
                "proof_examples": {
                    "p(0.7)_vs_rz(0.7)_mod_false": p2b["p07_vs_rz07_exact_mode"],
                    "global_phase_pi_over_2_vs_0_mod_false": p2b["global_phase_pi2_mod_false"],
                },
            },
            {
                "id": "FF3_independent_equiv_massive_false_negatives_general_angles",
                "severity": "high_false_negative_breaks_completeness_claim",
                "location": "verification_suite/independent_equiv.py:46-55, 69-80, 120-127",
                "description": (
                    "Because symbolic keys are encounter-order local IDs and float a % (2*pi) rounding for -a vs a differs, "
                    "mathematically exact L*L^-1 identity insertions in the MIDDLE of a circuit change symbol numbering / keys "
                    "and cause false 'not equivalent' verdicts."
                ),
                "stats": {
                    "small_n_fuzz_true_equivalent_pairs": p2["fuzz_small_n_200_pairs"]["true_equivalent_total_operator_confirmed"],
                    "independent_equiv_false_negatives": p2["fuzz_small_n_200_pairs"]["independent_equiv_false_negatives"],
                    "N128_spliced_identity_positives_passed": f"{p2['large_n_tests'][0]['independent_equiv_pos_ok']}/5",
                    "N256_spliced_identity_positives_passed": f"{p2['large_n_tests'][1]['independent_equiv_pos_ok']}/5",
                    "rational_only_angles_midcircuit_pass": p2b["rational_only_midcircuit_identity_pass"],
                },
            },
            {
                "id": "FF4_benchmarks_phasepoly_limit_denominator_silent_rounding",
                "severity": "high_false_positive_outside_exact_rational_angles",
                "location": "src/benchmarks/equivalence.py:526-528 (_to_pi_fraction uses limit_denominator(2**24) without error bound check)",
                "description": (
                    "For non-rational-pi-multiple or large-denominator float angles, limit_denominator silently rounds angle/pi "
                    "to a nearby fraction and then claims 'exact' equality. Example rz(pi + 1e-9) vs rz(pi) reported equivalent=True "
                    "by check_phase_polynomial_equivalence at N=2 and N=256, while unitaries differ up to global phase by 5.0e-10 rad."
                ),
                "proof_example": p2b["rz_pi_plus_1e9_vs_pi"],
                "mitigation": "Exact for angles that are exact rational multiples of pi with denominator <= 2**24 (verify abs(float(cand*pi)-angle) <= 1e-12 before accepting; otherwise use exact formal symbolic keys shared across both circuits keyed by actual angle value, not per-circuit ordinal).",
            },
        ],
        "recomputed_axes": {
            "r1": {
                "reported": 41.20941645089074,
                "recomputed_from_raw_json": r1,
                "numerator_post_st_per_sec_outer_wall": 79940.70629680878,
                "denominator_pre_st_per_sec_used": 1939.8650401195105,
                "conservative_variants": {
                    "warm_simultaneous_30_window_remeasurement": r1_warm_30,
                    "post_over_hypothetical_3000_st_per_s_pre": r1_hyp_pre3000,
                    "post_over_pinned_baseline_609_94_st_per_s_gives_higher_r1": p3["r1_throughput"]["r1_variants"]["reported_post79940_over_pinned_pre609_94"],
                    "post_over_python_clean_bfs_831_84": p3["r1_throughput"]["r1_variants"]["reported_post79940_over_crosswalk_clean_bfs_py831_84"],
                },
                "denominator_discrepancy_1939_9_vs_609_94_explanation": (
                    "Pinned engine_baseline.json measured 3624 states expanded in 5.9416s (609.94 st/s, mean 29.7 ms/window) while "
                    "shared host had parallel baseline jobs (explicit load_note in its meta). run_window_verification.py measured "
                    "the same 3624 expanded states in ~1.868s (1939.87 st/s, mean 9.34 ms/window) in a warm single process after "
                    "initializing rule caches; crosswalk_report.json separately measured search_landscape at 415.5 st/s and a clean "
                    "Python BFS loop at 831.8 st/s. Crucially, baseline_windows are fixed 8-gate windows and h=3 e44 search expands "
                    "an average of ONLY 18.12 states per window (3624/200), so timings are dominated by Python call/cache overhead "
                    "and host load, not steady-state BFS throughput. Using pre=1939.87 (highest pre rate) and post_outer=79940.7 "
                    "(includes Python FFI wrapper wall, not faster inner FFI 180307 st/s) makes reported 41.21x conservative; "
                    "our independent 30-window warm simultaneous ratio under current load was 21.83x. r1 > 10x is robust."
                ),
            },
            "r2": {
                "reported": 1.0851063829787235,
                "recomputed": r2,
                "pre_mean_saving_recomputed": pre_mean_sav,
                "post_mean_saving_recomputed": post_mean_sav,
                "note": "Pre mean wall actually spent was 0.189s vs post 0.438s (post spent 2.3x more wall and gained only 0.08 extra gates/window). scorecard.json details.r2_r3 shows post_mean_saving: null because verify_claims.py looks up nonexistent key 'post_mean_saving' (script wrote 'post_combined_mean_saving'); ratio itself is unaffected.",
                "w20_hard_window_sensitivity": {"r2_matched_wall": w20["r2_ratio_matched_wall"], "r2_full_budget": w20["r2_ratio_full_budget"], "caveat": f"w20 pre mean wall spent was {w20['pre_mean_wall_spent_s']}s vs nominal {w20['nominal_budget_s']}s budget (pre budget overrun)."},
            },
            "r3": {
                "reported": 1.123076923076923,
                "recomputed_nam_primary_basis": r3,
                "recomputed_raw_gate_basis": r3_raw_basis,
                "raw_basis_wins_pre_post": [raw_pre_wins, raw_post_wins],
                "nam_basis_wins_pre_post": [pre_nam_wins, post_nam_wins],
                "w20_hard_window_sensitivity": w20["r3_ratio_vs_tzap_matched"],
            },
            "r4": {
                "reported_vs_149": r4,
                "recomputed_vs_149": r4,
                "recomputed_vs_1474_full_quartz": r4_full,
                "recomputed_vs_loaded_quartz_1462": p1["r4"]["r4_vs_1474_quartz_only_baseline_also_vs_loaded_1462"],
                "numerator_loaded_and_distinct": p1["r4"]["active_usable_numerator"],
                "quartz_loaded_full": p1["r4"]["quartz_loader_full_loaded"],
                "quartz_e44_loaded": p1["r4"]["quartz_loader_e44_loaded"],
                "discovered_file_count": p1["r4"]["discovered_file_rule_count"],
                "discovered_distinct_templates": p1["r4"]["discovered_distinct_canonical_template_count"],
                "discovered_exact_overlap_with_quartz": p1["r4"]["discovered_exact_template_overlap_with_quartz"],
                "discovered_count_also_satisfying_e44_scope": disc_in_e44_scope,
                "operator_spotcheck_100_pass": p1["r4"]["operator_spotcheck_pass"],
                "denominator_assessment": (
                    "149 denominator is pre-registered in metrics_spec.json and matches the exact loaded size of e44_core_v1 "
                    "(149 non-empty rules), which was E140/E132's default rule scope — so using 149 has historical/operational basis "
                    "and was NOT switched post-hoc. However, numerator 6262 = 1462 full-Quartz non-empty + 4800 discovered (of which "
                    f"only {disc_in_e44_scope} satisfy e44's nq<=2, lhs<=4, rhs<=6 scope) mixes rule scopes: full-scope numerator "
                    "vs restricted-scope denominator. Ratio vs full Quartz 1474 is 4.248x (or 4.283x vs 1462 loaded rules). "
                    "verify_claims.py computes and stores ratio_vs_full_quartz_library_1474 in details.r4 of scorecard.json, "
                    "but does NOT include it in top-level ratios or print it in stdout summary — PI slides must show 42.03x AND 4.25x together."
                ),
            },
            "r5": {
                "reported": 25.6,
                "recomputed_numeric_width_for_rational_angles": r5,
                "status": "numeric width 25.6x independently confirmed for rational-multiple-of-pi {x,cx,swap,rz,s,sdg,t,tdg,z,p} circuits; INVALID as a general-angle exact verifier claim until independent_equiv.py symbol mapping and global_phase bugs are fixed (and limit_denominator error-checked)",
                "our_benchmarks_phasepoly_N256_controls": p2["large_n_tests"][1],
            },
            "r6": {
                "reported_angle_free": r6_rep,
                "reproduced_angle_free_distinct": p3["corpus_r6"]["reproduced_angle_free_distinct"],
                "recomputed_angle_inclusive_distinct": p3["corpus_r6"]["angle_inclusive_distinct_positional"],
                "recomputed_r6_angle_inclusive": r6_corr,
                "note": "Angle-free fingerprint UNDER-counted distinct circuits (merged 154 distinct angle variants across 60 structural buckets). Angle-inclusive dedup gives HIGHER and more defensible 1808 distinct (37.67x), so r6~29-37x is robust in count — though algorithmic-family diversity is much smaller (see corpus_independence_audit).",
            },
            "geometric_means": {
                "reported_scorecard": gm_reported,
                "recomputed_with_corrected_r6_37_67": gm_recomputed_corrected_r6,
                "variant_r4_denominator_full_quartz_1474": gm_r4_vs_1474,
                "variant_r1_warm_21_83_and_corrected_r6": gm_r1_warm,
                "variant_both_conservative_r1_21_83_and_r4_4_248_and_r6_37_67": gm_both_conservative,
                "variant_harsher_hypothetical_pre_3000_and_r4_4_248": gm_hyp_pre3000,
                "variant_w20_r2_r3_sensitivity": gm_w20,
                "illustrative_4_scale_axes_only_excluding_r2_r3": gm_4_axes_only,
            },
            "pass_criteria_check": {
                "spec_composite_target": 10.0,
                "spec_min_axes_ge_10": 4,
                "axes_ge_10_in_recomputed": sum(1 for v in [r1, r2, r3, r4, r5, r6_corr] if v >= 10.0),
                "axes_ge_10_if_r4_denominator_1474": sum(1 for v in [r1, r2, r3, r4_full, r5, r6_corr] if v >= 10.0),
                "composite_ge_10_in_all_numeric_variants_tested": all(g >= 10.0 for g in [gm_reported, gm_recomputed_corrected_r6, gm_r4_vs_1474, gm_r1_warm, gm_both_conservative, gm_hyp_pre3000, gm_w20]),
                "hard_theory_gate": "theory_gate.json MISSING from verification_suite/results/ -> scorecard.json has theory_gate={} and composite_10x_pass=false",
                "hard_integrity_gate": "integrity_gate.json MISSING from verification_suite/results/ -> scorecard.json has integrity_gate={} and composite_10x_pass=false (plus this audit finds verifier integrity flaw)",
            },
        },
        "preregistration_audit": {
            "spec_commit_hash": p1["spec_first_commit_hash"],
            "spec_first_commit_date": p1["spec_first_commit_date"],
            "spec_latest_commit_hash": p1["spec_latest_commit_hash"],
            "spec_commit_count": len(p1["spec_all_commit_hashes"]),
            "spec_registered_at_field_inside_json": "2026-12-30T11:35:00+08:00 (matches commit time 11:39:18 within 4.3 min)",
            "spec_byte_identical_first_commit_to_current_worktree": p1["spec_byte_identical_first_to_current"],
            "spec_committed_before_post_results": True,
            "timeline": prereg_timeline,
            "timeline_interpretation": (
                f"metrics_spec.json first and ONLY commit is {p1['spec_first_commit_hash'][:12]} at {spec_date}. "
                "It predates first commit of verify_claims.py, independent_equiv.py and equivalence_scale.json (11:51:46), "
                "corpus_scale.json & rule audit (12:25:12), and engine_speedup.json, window_budget_compare.json, verified_rules.json, "
                "manifest.jsonl (13:24:18). equivalence_scale.json was updated once after first commit (12:25:12), solely changing "
                "benchmarks_module_agreement from 'not_available: ModuleNotFoundError' to true; independent_equiv.py logic was NOT "
                "changed after first commit (only sys.path bootstrap lines added). metrics_spec.json itself never changed."
            ),
            "post_commit_modifications_and_caveats": [
                "verify_claims.py was modified after spec lock (commits 98399f9 and 9f9f500). Changes: r4 Quartz numerator changed from raw library count 1474 (which included 12 empty-source unmatchable rules) to loaded non-empty count 1462 (slightly MORE conservative numerator, closer to true engine usability), plus audit-file gate requiring independent_operator_fail_count==0 for distinct_disc=4800. Denominator 149 and all other denominators (10, 48, Laplace +0.5, r2/r3 formulas) UNCHANGED from first commit.",
                "CRITICAL PROVENANCE GAP: baselines/pre_overhaul/engine_baseline.json and baselines/pre_overhaul/baseline_windows.json are UNTRACKED in git ('?? baselines/...'), and runs/rust_engine/crosswalk_report.json is gitignored/untracked. Their timestamps/pinning cannot be verified via git history; they could have been generated or overwritten after spec lock without a git trace. (They do contain consistent self-reported metadata, but are not hash-locked in commits.)",
                "All other audited result JSONs and rule/corpus files have git status clean (no uncommitted edits at audit time).",
            ],
        },
        "equivalence_fuzz_results": {
            **p2,
            "exact_matrix_diff_confirmation_probes": p2b,
            "interpretation": {
                "independent_equiv_sound_on_general_angles": False,
                "independent_equiv_sound_on_rational_pi_multiple_angles": "Supported: with rational-only angles it achieved 5/5 mid-circuit L*L^-1 positives and 5/5 bitstring-proven non-equivalent negatives at N=128 and N=256 (and 5/5 at N=16). Its rational mod-1 reduction via limit_denominator(1e7) with 1e-15 tolerance still merges angles differing by <=1e-15 turns (negligible for exact pi-fractions, nonzero approximation in theory).",
                "benchmarks_phasepoly_sound_on_rational_pi_multiples": True,
                "benchmarks_phasepoly_caveat_general_float_angles": "limit_denominator(2**24) without residual check silently rounds arbitrary float angles (rz(pi+1e-9) equated to rz(pi)). Restrict r5 exactness claim explicitly to exact rational multiples of pi with denominator <= 2^24, or fix limit_denominator with strict residual check + shared global symbolic angle map keyed by float value.",
            },
        },
        "corpus_independence_audit": {
            **p3["corpus_r6"],
            "fingerprint_analysis": {
                "run_corpus_scale_local_fingerprint_lines_43_54": "Hashes ONLY (num_qubits, gate_name, qubit_positions) — omits angle, params, global_phase, and clbits (only skips 'barrier' and 'measure', keeps 'delay'). Note src/benchmarks/corpus.py's own structural_fingerprint DOES include params, but run_corpus_scale.py overrode it with its angle-free version.",
                "direction_of_bias": "Ignoring angles MERGED 154 distinct angle-parameter variants into 60 angle-free buckets (e.g. ae probability variants), so 1654 was an UNDERCOUNT of angle-distinct circuits, not an overcount from angle collisions. Overcount risk instead comes from unitary equivalence across DIFFERENT structures: on 300 random n<=8 angle-inclusive distinct circuits, unitary-fingerprint dedup found 288/300 (96.0%) distinct unitaries (12 duplicates, 4% overcount on that subset).",
                "sampling_caveat": "The 96% unitary-distinct estimate was measured on n<=8 circuits (Operator limit); n>8 unitary duplicate rate was not exhaustively checked via dense matrices. Nevertheless, exact angle-inclusive structural distinct count on ALL 1,843 loaded entries is 1808 (r6 = 37.67x).",
            },
            "mqtbench_family_concentration_assessment": (
                f"Among 1654 angle-free distinct circuits, {p3['corpus_r6']['angle_free_source_breakdown_recomputed']['mqtbench']} "
                f"({100.0*1315/1654:.1f}%) come from MQTBench spanning only {p3['corpus_r6']['angle_free_mqtbench_distinct_family_count']} "
                f"distinct MQT algorithm families (41-42 total depending on angle dedup), plus 56 QASMBench families and local benchmarks. "
                "Top families: simon=96, graphstate=94, qaoa=72, randomcircuit=72 — primarily width × seed × parameter grids of the "
                "same ~41 algorithm templates. Fair PI phrasing: 'corpus covers ~1,808 structurally/angle-distinct loadable circuit "
                "instances across ~147 named families (41-42 MQTBench algorithm families plus QASMBench/local families), giving "
                "broad width/instance coverage (~37x E140-142 pool count)'. Do NOT call 1654 '1654 independent physical algorithms' "
                "or treat it as evidence of 34x better circuit optimization."
            ),
        },
        "r1_raw_files_reference": p3["r1_throughput"],
        "summary_for_pi": summary_pi,
        "summary_for_pi_char_count": len(summary_pi),
        "redteam_scripts_dir": "verification_suite/redteam_metrics/",
    }

    out_path = RT_DIR / "data_metrics_redteam.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Validate round-trip JSON parse and summary length
    check = json.loads(out_path.read_text(encoding="utf-8"))
    print("WROTE", out_path)
    print("overall_rating:", check["overall_rating"])
    print("recomputed G (reported axes):", gm_reported)
    print("recomputed G (corrected r6=37.67):", gm_recomputed_corrected_r6)
    print("conservative G (r1=21.83, r4=4.248, r6=37.67):", gm_both_conservative)
    print("summary_for_pi chars:", len(summary_pi))


if __name__ == "__main__":
    main()
