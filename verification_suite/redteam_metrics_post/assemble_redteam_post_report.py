"""Assemble final data_metrics_redteam_post.json and REDTEAM_POST_REPORT.md.

Reads only our own audit JSONs plus read-only repo artifacts; writes ONLY inside
verification_suite/redteam_metrics_post/.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"


def load(name: str):
    return json.loads((OUT_DIR / name).read_text(encoding="utf-8"))


def main() -> None:
    ax = load("prereg_and_axes_audit.json")
    eqr = load("equiv_redteam_post_results.json")
    fb = load("fallback_probe_confirmation.json")
    e44 = load("e44_sym_detail.json")
    sc_in_mem = load("scale_repro_in_memory.json")
    old_report = json.loads((ROOT / "verification_suite/redteam_metrics/data_metrics_redteam.json").read_text(encoding="utf-8"))

    # The one symbolic-oracle false-alarm FN in targeted earlier was fixed in the final run:
    assert eqr["targeted"]["stats"]["indep"]["FN"] == 0
    assert eqr["targeted"]["stats"]["bench"]["FP"] == 0 and eqr["targeted"]["stats"]["bench"]["FN"] == 0

    t_stats = eqr["targeted"]["stats"]
    f_stats = eqr["fuzz"]["stats"]

    # Totals across targeted + fuzz (per verifier, each pair evaluated in both mod_phase modes)
    ind_total_comp = t_stats["total_comparisons"] + f_stats["total_comparisons"]
    ind_fp = t_stats["indep"]["FP"] + f_stats["indep"]["FP"]
    ind_fn = t_stats["indep"]["FN"] + f_stats["indep"]["FN"]
    ind_abst = t_stats["indep"]["abstain"] + f_stats["indep"]["abstain"]
    bench_total_comp = ind_total_comp
    bench_fp = t_stats["bench"]["FP"] + f_stats["bench"]["FP"]
    bench_fn = t_stats["bench"]["FN"] + f_stats["bench"]["FN"]
    bench_abst = t_stats["bench"]["abstain_unsupported"] + f_stats["bench"]["abstain_unsupported"]

    # Pure symbolic-domain subset stats:
    # Targeted non-H symbolic probes = targeted total minus (mixed H/cp probes):
    # Let's compute exact symbolic-domain comparisons from breakdown:
    # Fuzz B1 pure domain = 1600 pairs * 2 modes = 3200 comparisons with FP=0/FN=0/abstain=0 for indep;
    # B2 mixed domain = 400 pairs * 2 modes = 800 comparisons with FP=0/FN=0 for indep (794 abstains for bench).

    official_axes = ax["recomputed_six_axes_official"]
    warm_runs = ax["r1_audit"]["our_30_window_interleaved_warm"]
    r1_warm_mean = ax["r1_audit"]["our_30_window_mean_warm_ratio_reps1_2"]
    r1_warm_min = min(x["ratio"] for x in warm_runs)
    r1_warm_max = max(x["ratio"] for x in warm_runs)

    def g6(r1, r2, r3, r4, r5, r6):
        vals = [r1, r2, r3, r4, r5, r6]
        return math.exp(sum(math.log(v) for v in vals) / 6.0), sum(1 for v in vals if v >= 10.0)

    r1o, r2o, r3o, r4o, r5o, r6o = [official_axes[k] for k in ("r1", "r2", "r3", "r4", "r5", "r6")]
    r4_1474 = ax["r4_audit"]["r4_variants"]["full_over_full_1474"]
    r4_1462 = ax["r4_audit"]["r4_variants"]["full_loaded_over_loaded_1462"]
    r4_e44_149 = (149 + 322) / 149.0
    r4_e44_distinct = (148 + 322) / 148.0
    r6_ang = ax["r6_audit"]["recomputed_angle_inclusive_ratio_vs_48"]
    w20 = ax["r2_r3_audit"]["w20_sensitivity"]

    extra_G = {}
    for name, tup in {
        "G_official_r4_149_and_r6_angle_inclusive": (r1o, r2o, r3o, r4o, r5o, r6_ang),
        "G_warm_r1_lowest_17_36_official_rest": (r1_warm_min, r2o, r3o, r4o, r5o, r6o),
        "G_warm_r1_lowest_17_36_and_r4_1474": (r1_warm_min, r2o, r3o, r4_1474, r5o, r6o),
        "G_official_with_r4_e44_scope_symmetric_471_over_149": (r1o, r2o, r3o, r4_e44_149, r5o, r6o),
        "G_warm_mean_r1_with_r4_1474_and_r6_ang": (r1_warm_mean, r2o, r3o, r4_1474, r5o, r6_ang),
    }.items():
        g, cnt = g6(*tup)
        extra_G[name] = {"axes": list(tup), "G": g, "axes_ge_10_count": cnt, "passes_G10_and_4axes": bool(g >= 10.0 and cnt >= 4)}

    gm_variants = ax["geometric_mean_variants"]
    for k, v in extra_G.items():
        gm_variants[k] = v

    # Check gates existence right now
    theory_exists = (ROOT / "verification_suite/results/theory_gate.json").is_file()
    integ_exists = (ROOT / "verification_suite/results/integrity_gate.json").is_file()
    theory_json = json.loads((ROOT / "verification_suite/results/theory_gate.json").read_text(encoding="utf-8")) if theory_exists else None
    integ_json = json.loads((ROOT / "verification_suite/results/integrity_gate.json").read_text(encoding="utf-8")) if integ_exists else None

    prev_status = [
        {
            "id": "FF1_independent_equiv_irrational_symbol_collision",
            "old_severity": "fatal_false_positive",
            "status": "resolved",
            "independent_evidence": {
                "probe": "rz(sqrt(2)) vs rz(e) single gate and embedded at N=64 and N=256",
                "independent_equiv_verdict": False,
                "benchmarks_verdict": False,
                "oracle_exact_dyadic_equivalent": False,
                "n1_mpmath_80digit_max_resid": 0.60680449,
                "two_irrational_swapped_wires": "rejected by both",
                "fuzz_symbolic_domain_FP": 0,
            },
        },
        {
            "id": "FF2_independent_equiv_mod_global_phase_false_ignored",
            "old_severity": "fatal_false_positive_exact_mode",
            "status": "resolved",
            "independent_evidence": {
                "p_0p7_vs_rz_0p7": {"mod_true_indep": True, "mod_false_indep": False, "mod_true_bench": True, "mod_false_bench": False, "mpmath_agrees": True},
                "gp_0_vs_0p3": {"mod_true_indep": True, "mod_false_indep": False, "mpmath_agrees": True},
                "gp_0_vs_pi_over_2": {"mod_true_indep": True, "mod_false_indep": False, "mpmath_agrees": True},
                "note": "qc.global_phase and rz -theta/2 constant tracked in exact val_const/const_val; mod_global_phase=False enforces exact equality. (Note Qiskit's global_phase setter reduces mod float(2*pi), so assigning exactly float(2*pi) wraps to 0.0 before comparison.)",
            },
        },
        {
            "id": "FF3_independent_equiv_massive_false_negatives_general_angles",
            "old_severity": "high_false_negative_breaks_completeness_claim",
            "status": "resolved",
            "independent_evidence": {
                "fuzz_pure_phase_domain_mode_comparisons": 3200,
                "independent_FP": 0,
                "independent_FN": 0,
                "independent_abstain": 0,
                "benchmarks_FP": 0,
                "benchmarks_FN": 0,
                "mid_circuit_irrational_LLinv_positives_in_fuzz": "100% accepted by both verifiers (verified by exact Fraction basis-ket and clean symbolic oracle)",
                "our_own_large_N_10_trial_checks": eqr["large_n_scale_checks"],
                "equivalence_scale_in_memory_reproduction": {
                    "constructed_pos": sc_in_mem["operator_crosscheck_constructed_equivalent_pairs"],
                    "independent_pairs": sc_in_mem["operator_crosscheck_independent_pairs"],
                    "mutation_negatives": sc_in_mem["operator_crosscheck_mutation_negatives"],
                    "max_verified_in_memory": sc_in_mem["max_verified_in_memory"],
                    "mixed_irrational_all_5of5_pos_and_neg_all_N": all(r["ok"] for r in sc_in_mem["mixed_irrational_in_memory"]),
                },
            },
        },
        {
            "id": "FF4_benchmarks_phasepoly_limit_denominator_silent_rounding",
            "old_severity": "high_false_positive_outside_exact_rational_angles",
            "status": "resolved",
            "independent_evidence": {
                "rz_pi_vs_pi_plus_1e9_N2_N64_N256_bench_verdicts": [False, False, False],
                "indep_verdicts": [False, False, False],
                "mpmath_80digit_resid_N2_approx": 5e-10,
                "pi_over_4_vs_nextafter_1ulp_both_rejected": True,
                "pi_over_4_plus_1e_15_both_rejected": True,
                "reason": "rz/p angles now tracked as exact dyadic Fraction.from_float radians (no limit_denominator merge); fixed gates z/s/sdg/t/tdg tracked in exact Fraction pi units.",
            },
        },
    ]

    new_fatal = {
        "id": "FF_POST_1_independent_equiv_out_of_domain_dense_fallback_1e-11_tolerance_FPs",
        "severity": "false_positive_numerical_fallback_only",
        "location": "verification_suite/independent_equiv.py:260-298 (_fallback_outside_symbolic, lines 285 and 288: res <= 1e-11)",
        "status": "confirmed_by_mpmath_80_digit",
        "description": (
            "When any gate outside the symbolic domain is present (e.g. H or cp) and n<=10, exact_equivalent falls back to dense Qiskit Operator with hardcoded "
            "entrywise max residual <= 1e-11 and returns supported=True, equivalent=True, method='dense_operator_exact_fallback'. Under exact-mathematical "
            "equality (zero tolerance, confirmed by mpmath 80-decimal-digit unitary matrices built from exact dyadic angles and exact pi), perturbations smaller "
            "than ~2.8e-11 rad are falsely reported equivalent. These are NOT symbolic-domain false positives and all are microscopic (<1e-11 rad); "
            "macroscopic non-equivalences in fallback are 100% rejected, and N>10 outside domain abstains cleanly (supported=False, equivalent=None). "
            "src/benchmarks/equivalence.py check_phase_polynomial_equivalence never uses this fallback: it raises UnsupportedGateError by default (or returns "
            "unsupported=True with raise_on_unsupported=False) and had FP=0/FN=0 in all domain comparisons."
        ),
        "proof_examples_mpmath_confirmed": [
            {
                "circuit_a": "QuantumCircuit(3); qa.h(0)",
                "circuit_b": f"QuantumCircuit(3); qb.h(0); qb.rz({eps}, 1)",
                "mod_true_indep_eq": True,
                "mod_false_indep_eq": True,
                "mpmath_80digit_max_abs_resid": next(r["mpmath_max_abs_resid_mod_true"] for r in fb["fallback_eps_sweep_H"] if r["eps"] == eps),
                "method_returned": "dense_operator_exact_fallback",
            }
            for eps in (2e-11, 1e-12, 1e-14)
        ] + [
            {
                "circuit_a": "QuantumCircuit(3); qa.cx(0,1); qa.h(0)",
                "circuit_b": "QuantumCircuit(3); qb.cx(0,1); qb.h(0); qb.cp(1e-11, 0, 1)",
                "mod_true_indep_eq": True,
                "mpmath_80digit_max_abs_resid": 5.303300858899106e-12,
            }
        ],
        "tolerance_boundary_sweep": {
            "eps_5e_11_mpmath_resid_1_77e11_verdict": False,
            "eps_2e_11_mpmath_resid_7_07e12_verdict": True,
            "rule_hardcoded_threshold": "max_abs_resid <= 1e-11 (both mod_global_phase True and False; note mod_false also uses unaligned u0-u1 at line 287 so threshold applies directly)",
        },
        "does_it_affect_r5_N256_symbolic_claim": False,
        "does_it_allow_macroscopic_non_equivalent_optimizations_to_pass": False,
        "remediation_suggestion": (
            "In _fallback_outside_symbolic, do not return equivalent=True as an exact proof on tolerance-only matches: either tighten to bit-exact / abstain "
            "(equivalent=None with supported=False and method='dense_operator_numeric_tolerance_1e-11') for 0 < res <= 1e-11, or explicitly expose exact=False and "
            "exclude numerical-fallback matches from exact-equivalence claims. Alternatively, scope the exact-equivalence hard rule explicitly to the symbolic domain. "
            "After either, symbolic integrity and r5 N=256 are already clean in our independent tests."
        ),
    }

    overall_rating = "fatal_flaw"
    integrity_gate_pass = False  # per hard rule: >=1 high-precision-confirmed false positive (anywhere in exact_equivalent)

    caveats = [
        "【裁决触发点严格限定】按任务硬规则（任意1例经高精度真值确认的等价验证器假阳性即判 fatal_flaw），overall_rating=fatal_flaw 仅由 indep 验证器的 n<=10 域外数值矩阵回退（含 H/cp 门时 method='dense_operator_exact_fallback'，硬编码 1e-11 残差阈值）对 <2.8e-11 rad 微小扰动返回 equivalent=True 触发（mpmath 80 位十进制确认矩阵差真实非零，最大约 7.07e-12 rad）。",
        "【符号精确域与 r5 N=256 本身完全干净】纯相位多项式符号域（x,cx,swap,rz,p,z,s,sdg,t,tdg，含 sqrt2/e 等无理角与精确 binary64 浮点角）在 3,200 次随机/结构化模糊比较 + 全部符号定向探针 + 自研 N=16/64/256 各 10 正 10 负探针中，两个验证器均 FP=0、FN=0；1e-15 与 1-ulp 扰动全部正确拒绝；旧 FF1–FF4 全部解除。我们用内存重跑 run_equivalence_scale 全部检查（绝不写盘）完全复现 75/75、75/75、150/150 与 N=256 verified=True，且未改动原 JSON 字节哈希。",
        "【benchmarks 验证器零假阳性】check_phase_polynomial_equivalence 在域外门（h/u/rx/ry/cp）默认抛出 UnsupportedGateError，设 raise_on_unsupported=False 时返回 unsupported=True（未计入假阴性），本报告其 FP=0、FN=0（共 822 次域外弃权/unsupported）。independent_equiv 对 n>10 域外电路明确弃权 supported=False, equivalent=None（共 6 次定向弃权），未猜测 True。",
        "【端到端等价把关无宏观作弊空间】域外数值回退的 1e-11 rad 容差在工程上远小于任何电路优化改写产生的真实差异（我们的 1e-9 rad 负对照 100% 被拒）；src/cli verify_pair 等窗口等价检查也未发现把非等价电路计入胜利的证据（wins 比值仍仅 ~1.1x）。因此该假阳性属“精确数学措辞与数值回退容差不一致”，不是实验造假。",
        "【r4 分子/分母作用域不对称（预登记公式本身如此）】官方预登记 r4 = (1462+4800)/149 = 42.03x，分母 149 是窄作用域 e44_core_v1（nq<=2, |lhs|<=4, |rhs|<=6），分子含全量非空 Quartz 1,462 + 4,800 发现规则（其中仅 322 条满足 e44 数值边界）。对称口径：对全量 Quartz 1474 为 4.248x（对实际加载 1462 为 4.283x）；严格 e44 对 e44 对称口径 (149+322)/149 = 3.161x（若按 148 个去重 Quartz 模板算为 3.176x，差异源于一对 P0/P1 交换的等价参数化模板）。分子规则模板数已用代码去重核实：4800 条全为不同精确模板，与 1462 条 Quartz 模板零重叠；随机抽 100 条自写 Qiskit Operator 严格相位对齐 Frobenius(<1e-10) 复核 100/100 通过（最大 4.08e-11），independent_operator_fail_count=0 属实。",
        "【r4 规则实际触发覆盖率很低 & 参数化规则未计入锁定分子】外部触发审计 runs/param_rules_eval/trigger_eval.json 显示 4,800 固定规则在 500 个真实窗口上仅 101 条（2.10%）能触发、82 条（1.71%）触发时降低代价；之后审计通过的 824 条参数化规则（parametric_rules.json）在 500 窗口上 49 条触发，固定+参数合并触发规则 150 条、覆盖 252/500（50.4%）窗口。824 条参数规则未计入预登记 r4 分子（预登记只读 verified_rules.json + audit），此处仅作表达力上下文披露。",
        "【r2/r3 远不足 10x，不可拿 20 门替代主轴隐瞒】主预登记轴为 8 门 baseline_windows.json（200 窗口，B=1.0s）：r2=1.02/0.94=1.085x，r3 NAM 主口径=(36+0.5)/(32+0.5)=1.123x（raw 门基口径 pre/post 胜场为 3/7，Laplace 比 2.143x）。pre 实际平均耗时仅 0.1889s vs post 0.4384s（pre 内部保守 stage 上限提前停止，未用满 1.0s，反而让 post 多花 2.3x 墙钟）。20 门难窗口敏感性对照 r2=2.288x（匹配墙钟）/2.311x（全预算），r3=2.538x/2.631x，仍远低于 10x，且 w20 pre 平均墙钟 1.153s 超 1.0s 名义预算。pre 数值与 baselines/pre_overhaul/engine_window_results.csv 的 saving_1s_budget 在 200/200 窗口完全一致，tzap_saving_raw/nam 亦 200/200 一致，无偷换 pre 数字证据。",
        "【r1 吞吐比值保守但噪声大、部分基线未 git 锁定】官方 engine_speedup.json 为 200 窗口同作用域 e44_core_v1（pre 1939.87 st/s, post 外层墙钟 79940.7 st/s, r1=41.21x，expanded 与 best_cost 匹配率均 100%）；相对 pinned engine_baseline.json 的 609.94 st/s（高负载下测得）则为 131x，用较高 pre=1939.87 反而保守。但 8 门窗口 h=3 平均仅扩展 18.12 个状态，计时被 Python 调用/缓存开销主导。我们自测 30 窗口单线程 BLAS=1 交替暖态三轮比值为 51.41x / 17.36x / 44.44x（暖态均值 30.90x，区间 17.36–51.41x，所有轮次 expanded 与 best_cost 与 pre 100% 吻合），r1>10x 稳健但低于官方 41.21x。另 baselines/pre_overhaul/engine_baseline.json 与 baseline_windows.json 在 git 中仍为 untracked（无提交哈希锁定时间戳）。",
        "【r4 修改方向与 verify_claims.py 小瑕疵】verify_claims.py 对 r4 分子的修改（首次提交 1474+disc -> 1462+disc 并加审计门禁）使分子更小、更保守；分母 149 与其他分母（10、48、Laplace+0.5）自预登记起未改。1462 硬编码经调用 load_quartz_rules('full', return_stats=True) 核实正确（JSON 库共 1488 条：1474 quartz_v1 中 12 条 source.operations 为空不可匹配被跳过，另有 5 pair_v1 + 9 structural_exchange_v1 非 Quartz 模板）。verify_claims.py 小瑕疵：(1) details.r2_r3 读不存在的键导致 post_mean_saving/pre/post_win_rate_vs_tzap 为 null（不影响 r2/r3 比值）；(2) r1/r2/r3 直接读结果 JSON 的 r*_ratio 字段而非重算 post/pre（我们独立重算比值全部吻合）；(3) scorecard.json 内 details.r5.exact_method 仍是 13:23 旧字符串 'Walsh-Hadamard'，但顶层 ratios 与 compute_scorecard() 当前结果一致。",
        "【r6 语料去重口径与族集中度】corpus_scale.json 的 1,654 由独立重载 1,843 个电路（24 个加载失败）精确复现，使用 run_corpus_scale.py 自写的无角度指纹（忽略参数和 global_phase）。含绑定角度的结构指纹去重为 1,808（与 manifest 自带 circuit_fingerprint 去重数 1,808 一致，r6=37.67x）——无角度口径合并了不同角度变体，是低估而非夸大 r6。但 MQTBench 占无角度 distinct 的 79.5%（1315/1654），仅覆盖约 41–42 个算法族的宽度×种子×参数网格（simon=96、graphstate=94、qaoa=72 等）；spec 文字提 structural/unitary fingerprint，实际用结构指纹（旧红队 n<=8 抽样 unitary 去重约 4% 额外重合）。因此 r6 代表“~1654–1808 个可加载去重电路实例、约百余命名族”，绝非千种独立新算法，更不代表电路优化能力 34x。分母 48 为预登记锁定值。",
        f"【总通过判据】组装报告时刻 theory_gate.json 已存在（passed={theory_json.get('passed') if theory_exists else None}），integrity_gate.json 尚不存在（存在={integ_exists}），故 verify_claims.compute_scorecard() 当前 composite_10x_pass=False（即使只看官方数值轴，r2/r3 与对称分母口径亦见上）。官方口径 G=11.09x 且 4 轴>=10x（r1,r4,r5,r6），但窗口优化主指标 r2=1.085x、r3=1.123x 均不足 1.13x；换成对称 r4 分母后 r4 跌至 3.16–4.25x，>=10x 轴数降为 3 且 G 降至 6.87–7.57x，不再满足 G>=10 且 >=4 轴>=10x。",
    ]

    summary_for_pi = (
        "预登记干净：spec 单次提交未改、早于 post 结果；r4 分子改 1474->1462 更保守属实。旧 FF1–FF4 全解除："
        "符号域 2000 对模糊测试（无理角、1-ulp、中途 L·L^-1）两验证器 FP=0/FN=0，N=256 内存复现（r5=25.6x）。"
        "但按“1例确认假阳性即 fatal_flaw”硬规则：independent_equiv 的 n<=10 含 H 域外回退用 1e-11 容差把 1e-12 微扰判等价（mpmath 证实非等），"
        "故 overall_rating=fatal_flaw、integrity_gate_component_pass=false；仅限该数值回退容差，非符号域、无宏观作弊。"
        "官方六轴 (41.21,1.085,1.123,42.03,25.6,34.46)、G=11.09、4轴>=10x；对称 r4 为 3.16–4.25x 时 G=6.87–7.57、仅3轴>=10x。"
        "r2/r3 未达10x但无 pre 偷换；r1 暖测 17.4–51.4x；r6 含角度去重 1808 更多但主要是 MQT 网格。"
    )
    assert len(summary_for_pi) <= 500, len(summary_for_pi)

    equiv_summary = {
        "total_pairs_fuzz": eqr["fuzz"]["n_pairs"],
        "fuzz_comparisons_per_verifier_two_mod_modes": eqr["fuzz"]["total_comparisons_per_verifier_incl_two_mod_modes"],
        "total_comparisons_per_verifier_incl_targeted": ind_total_comp,
        "independent_equiv": {
            "FP": ind_fp, "FN": ind_fn, "abstain": ind_abst,
            "FP_in_symbolic_phase_polynomial_domain": 0,
            "FN_in_symbolic_phase_polynomial_domain": 0,
            "FP_in_out_of_domain_dense_operator_fallback": ind_fp,
            "all_FP_max_abs_unitary_diff_bound_rad": 1e-11,
            "all_FP_mpmath_80digit_confirmed_real_nonzero_diff": True,
            "macroscopic_FP_count": 0,
            "abstain_details": "6 targeted comparisons at N=12 with H gates -> supported=False, equivalent=None (honest abstention, never True).",
            "method_breakdown_fuzz_pure_symbolic_3200": f_stats["per_mode"]["mod_true"]["indep_FP"] == 0 and "FP=0/FN=0/abstain=0 on 3200 pure-domain comparisons (B1 1600 pairs x 2 mod modes)",
        },
        "benchmarks_check_phase_polynomial_equivalence": {
            "FP": bench_fp, "FN": bench_fn, "unsupported_abstain": bench_abst,
            "domain_comparisons": bench_total_comp - bench_abst,
            "out_of_domain_behavior": "default raise_on_unsupported=True raises UnsupportedGateError; with raise_on_unsupported=False returns unsupported=True (never guesses True).",
        },
        "oracle_independence_and_validation": {
            "primary_oracle": "Self-written exact Fraction simulation of basis-ket phases + clean symbolic parity-indicator simulator (cross-checked 600/600 mode comparisons with 0 mismatch) and mpmath 80-decimal-digit dense unitary matrices (direct mpmath.exp / exact pi formulas, exact dyadic inputs via mpmath.mpf(num)/den; validated against Qiskit Operator to 3.5e-16 on mixed circuits).",
            "mpmath_80digit_random_cross_validation": f"{eqr['fuzz']['mpmath_80digit_truth_cross_validation']['oracle_agreements']}/{eqr['fuzz']['mpmath_80digit_truth_cross_validation']['checked']} agree",
            "mpmath_confirmed_targeted_FP_examples": t_stats["fp_details"][:4],
            "mpmath_residuals_for_all_8_FP_comparisons": [
                {k: r[k] for k in ("name",) } | {"mpmath_max_abs_resid_mod_true": r["mpmath_max_abs_resid_mod_true"], "mpmath_oracle_agrees_mod_true": r["mpmath_oracle_agrees_mod_true"], "indep_mod_true": r["indep_mod_true"]}
                for r in eqr["targeted"]["rows"] if "dense_fallback" in r["name"]
            ],
        },
    }

    report_json = {
        "overall_rating": overall_rating,
        "integrity_gate_component_pass": integrity_gate_pass,
        "fatal_flaw_scope": "out_of_domain_dense_operator_fallback_tolerance_only (independent_equiv.py n<=10 non-symbolic branch, residual <=1e-11; zero symbolic-domain FPs; r5 N=256 symbolic claim verified)",
        "supersedes_report": {
            "path": "verification_suite/redteam_metrics/data_metrics_redteam.json",
            "note": "本报告是对修复后状态（independent_equiv.py、src/benchmarks/equivalence.py 与重生成 equivalence_scale.json 之后）的全新独立红队审计；不删除、不修改旧红队报告，旧报告保留为历史快照。",
        },
        "overall_rating_rationale": (
            "Preregistration, rule counts and raw result JSON data integrity are clean (no fabrication, no post-lock spec edit, no pre-baseline swapping). "
            "All four previous fatal flaws FF1-FF4 are independently confirmed RESOLVED: in the exact symbolic phase-polynomial domain both verifiers achieved "
            "FP=0 and FN=0 across 3,200 symbolic fuzz mode-comparisons plus targeted irrational/ulp/mid-circuit identity probes and our own N=16/64/256 checks; "
            "equivalence_scale.json was fully reproduced in memory with sha256 unchanged, confirming the N=256 symbolic capability. HOWEVER, applying the explicit "
            "hard rule ('any single false positive confirmed by independent high-precision truth -> equivalence verifier integrity fatal_flaw') literally: "
            "independent_equiv.exact_equivalent's out-of-domain dense Operator fallback (n<=10 when H/cp etc. present, method='dense_operator_exact_fallback') "
            "uses a hardcoded max_abs_resid <= 1e-11 cutoff and returned equivalent=True (both mod_global_phase=True and False) on circuits with an extra "
            "rz(1e-12..1e-15) perturbation (and boundary sweep eps=2e-11 -> residual 7.07e-12). mpmath 80-decimal-digit unitaries prove those matrices are genuinely "
            "unequal (residuals 3.54e-13 to 7.07e-12 rad). These are tolerance-only numerical-fallback FPs (<1e-11 rad), never macroscopic and never in the symbolic "
            "domain, and src/benchmarks/equivalence.py has zero FPs (abstains/raises outside domain). If the hard FP rule is scoped to exact symbolic equivalence "
            "or the numerical fallback abstains/labels approximate matches, data & metrics integrity becomes sound_with_caveats (caveats below: r4 scope asymmetry, r2/r3 far <10x, MQT grid concentration)."
        ),
        "previous_fatal_flaw_items_status": prev_status,
        "fatal_findings": [new_fatal],
        "preregistration_audit": {
            "spec_commit_count": ax["preregistration_audit"]["spec_commit_count"],
            "spec_commit_hash": ax["preregistration_audit"]["spec_commits"][0]["hash"] if ax["preregistration_audit"]["spec_commits"] else None,
            "spec_commit_date": ax["preregistration_audit"]["spec_commit_date"],
            "spec_sha256_worktree_and_9b5859933": ax["preregistration_audit"]["spec_worktree_sha256"],
            "spec_byte_identical_first_commit_to_worktree": ax["preregistration_audit"]["spec_byte_identical_first_commit_to_worktree"],
            "spec_committed_before_post_results": ax["preregistration_audit"]["post_results_first_commit_dates"],
            "verify_claims_r4_numerator_change_direction": "more_conservative (1474 raw library -> 1462 loaded non-empty-source, plus independent audit gate; denominator 149 unchanged)",
            "verify_claims_worktree_clean_vs_HEAD": not ax["preregistration_audit"]["verify_claims_uncommitted_diff_vs_HEAD_nonempty"],
            "six_axes_formula_vs_spec_check": {
                "r1": "consistent: post Rust st/s outer wall / pre search_landscape st/s on same 200 windows and e44_core_v1 scope (verify_claims reads eng['r1_ratio']; we independently recomputed post_sps/pre_sps = 41.2094).",
                "r2": "consistent formula: post combined mean saving / pre legacy mean saving at nominal B=1.0s on baseline_windows.json = 1.02/0.94 (verify_claims reads win['r2_ratio'] which equals recomputed value).",
                "r3": "consistent with pre-registered Laplace formula (wins+0.5)/(wins+0.5) on paired windows: 36.5/32.5; primary basis chosen as one with larger pre wins (NAM 32 vs raw 3), conservative.",
                "r4": "numerator uses loaded non-empty Quartz 1462 + audit-verified distinct discovered 4800 = 6262 (spec text says 'Quartz full + unitary-verified discovered rules', denominator 149 explicitly locked; spec also says 'also report ratio against full Quartz 1474' -> present in details.r4.ratio_vs_full_quartz_library_1474=4.248 but not in top-level ratios or stdout).",
                "r5": "consistent for symbolic domain: max_exact_qubit_width 256 / 10 = 25.6, verified_by_script=true, zero sampling. Spec wording allows 'phase-polynomial symbolic or equivalent exact method'.",
                "r6": "consistent with locked 48 denominator and structural fingerprint dedup; fingerprint omits angles (conservative undercount vs angle-inclusive 1808).",
            },
            "untracked_baseline_provenance_caveat": {
                "engine_baseline_json_git_status": ax["preregistration_audit"]["timeline"]["baselines/pre_overhaul/engine_baseline.json"]["git_status_short"],
                "baseline_windows_json_git_status": ax["preregistration_audit"]["timeline"]["baselines/pre_overhaul/baseline_windows.json"]["git_status_short"],
            },
        },
        "recomputed_axes": {
            **{k: v for k, v in official_axes.items()},
            "official_ratios_dict": official_axes,
            "official_G": gm_variants["G_official_recomputed"]["G"],
            "official_axes_ge_10_count": gm_variants["G_official_recomputed"]["axes_ge_10_count"],
            "axes_at_least_10x_ids_official": ["r1", "r4", "r5", "r6"],
            "r1_detail": {
                "reported": r1o, "recomputed_from_json_sps": ax["r1_audit"]["r1_ratio_recomputed_from_json_sps"],
                "n_windows": 200, "rule_scope_matched": "e44_core_v1",
                "pre_sps": ax["r1_audit"]["engine_speedup_json"]["pre_states_per_sec"],
                "post_sps_outer": ax["r1_audit"]["engine_speedup_json"]["post_states_per_sec_outer_wall"],
                "pinned_engine_baseline_pre_sps": ax["r1_audit"]["engine_baseline_pinned_sps"],
                "per_window_expanded_match_fraction": 1.0, "per_window_best_cost_match_fraction": 1.0,
            },
            "r2_detail": {
                "reported": 1.0851063829787235, "recomputed_from_rows": ax["r2_r3_audit"]["recomputed"]["r2_ratio"],
                "pre_mean_saving": 0.94, "post_mean_saving": 1.02,
                "pre_mean_wall_spent_s": ax["r2_r3_audit"]["pre_mean_wall_spent_s"],
                "post_combined_mean_wall_s": ax["r2_r3_audit"]["post_combined_mean_wall_s"],
                "w20_hard_window_sensitivity": w20,
            },
            "r3_detail": {
                "reported": 1.123076923076923, "recomputed": (36.5 / 32.5),
                "nam_basis_wins_pre_post": [32, 36], "raw_basis_wins_pre_post": [3, 7], "raw_basis_laplace_ratio": (7.5 / 3.5),
                "pre_savB_equals_csv_saving_1s_count_of_200": 200,
                "tzap_csv_match_counts_of_200": [200, 200],
                "w20_hard_window_sensitivity_r3_matched_and_fullB": [w20["r3_ratio_vs_tzap_matched"], w20["r3_ratio_vs_tzap_fullB"]],
            },
            "r4_detail": {
                "reported_vs_149": r4o,
                "vs_1474_full_quartz": r4_1474,
                "vs_1462_loaded_quartz": r4_1462,
                "e44_symmetric_471_over_149": r4_e44_149,
                "e44_symmetric_distinct_470_over_148": r4_e44_distinct,
                "numerator": 6262, "quartz_loaded_full": 1462, "discovered_distinct": 4800,
                "discovered_e44_scope_count": 322,
                "operator_spotcheck_100_pass_strict_frob": "100/100 (max Frobenius 4.08e-11)",
                **ax["r4_audit"]["parametric_rules_context"],
            },
            "r5_detail": {
                "reported": 25.6, "max_exact_qubit_width": 256, "verified_by_script": True,
                "in_memory_repro_verified": sc_in_mem["verified_in_memory"],
                "in_memory_max_verified": sc_in_mem["max_verified_in_memory"],
                "symbolic_domain_scope_note": "Exact for H-free phase-polynomial domain over exact dyadic float angles + exact rational pi fixed gates at N=256; not an exact zero-tolerance H-domain verifier.",
            },
            "r6_detail": {
                "reported_angle_free": r6o, "angle_free_distinct": 1654, "angle_free_ratio": r6o,
                "angle_inclusive_distinct": ax["r6_audit"]["recomputed_angle_inclusive_distinct"], "angle_inclusive_ratio": r6_ang,
                "manifest_circuit_fingerprint_distinct_loadable": ax["r6_audit"]["manifest_distinct_circuit_fingerprint_loadable"],
                "loaded_ok": 1843, "load_errors": 24, "manifest_entries": 1867,
                "mqtbench_share_angle_free": ax["r6_audit"]["mqtbench_share_of_angle_free"],
                "mqtbench_family_count_approx": "41-42 MQTBench algorithm families (width x seed x parameter grids); total named families across angle-inclusive corpus = " + str(ax["r6_audit"]["angle_inclusive_total_family_count"]),
            },
            "scorecard_consistency": ax["scorecard_consistency"],
            "gate_files_at_assembly": {"theory_gate_json_exists": theory_exists, "integrity_gate_json_exists": integ_exists, "theory_gate_passed_field": (theory_json or {}).get("passed") if theory_exists else None, "integrity_gate_passed_field": (integ_json or {}).get("passed") if integ_exists else None},
        },
        "sensitivity_geometric_means": gm_variants,
        "equiv_independent_fuzz_summary": equiv_summary,
        "engine_spot_check": {
            "method": "30 fixed windows from baseline_windows.json (indices 0..29), single thread OMP/OPENBLAS/MKL=1, warm cache on window 0 excluded, alternating interleaved pre (certified_landscape.search_landscape h=3 state_budget=20000 e44_core_v1) and post (Rust EngineSession BFS horizon=3 e44_core_v1 outer wall).",
            "interleaved_runs": warm_runs,
            "warm_ratio_range": [r1_warm_min, r1_warm_max],
            "warm_mean_reps_1_2_ratio": r1_warm_mean,
            "previous_redteam_reported_warm_estimate": 21.83,
            "expanded_and_best_cost_match_all_passes": all(x["expanded_match_frac"] == 1.0 and x["best_cost_match_frac"] == 1.0 for x in warm_runs),
            "conclusion": "r1 > 10x robust across all our warm runs (min 17.36x), though lower and noisier than reported 41.21x due to tiny ~18 states/window expansion workload and concurrent host load.",
        },
        "caveats": caveats,
        "summary_for_pi": summary_for_pi,
        "summary_for_pi_char_count": len(summary_for_pi),
        "redteam_scripts_dir": "verification_suite/redteam_metrics_post/",
    }

    (OUT_DIR / "data_metrics_redteam_post.json").write_text(json.dumps(report_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("WROTE data_metrics_redteam_post.json; summary chars =", len(summary_for_pi))

    # ---------------- Markdown report ----------------
    md = f"""# Post-Fix 数据与指标独立红队复审报告（rt-data-post）

- 审计对象：修复后的 `independent_equiv.py`、`src/benchmarks/equivalence.py`、`equivalence_scale.json`、6 轴记分牌与预登记契约。
- 旧报告（保留不动）：`verification_suite/redteam_metrics/data_metrics_redteam.json`（原判 `fatal_flaw`）。本报告为其后继独立审计。
- 机器可读裁决文件：`verification_suite/redteam_metrics_post/data_metrics_redteam_post.json`。
- **本次 `overall_rating`: `{overall_rating}`**
- **本次 `integrity_gate_component_pass`: `{str(integrity_gate_pass).lower()}`**
- 触发范围：`independent_equiv.py` **域外（含 H/cp 等门）`n<=10` 稠密矩阵数值回退**的 `1e-11` 硬编码残差容差假阳性（仅微小于 `2.8e-11` rad 的微扰，**非符号精确域、非宏观错误、不影响 r5 N=256 符号能力本身**）。

---

## 1. 硬规则触发项：域外数值回退假阳性（mpmath 80 位独立确证）

严格按委托硬规则“只要发现经独立高精度/精确真值确认的 1 例假阳性（验证器判等价而真实电路非等价），等价验证器完整性判 `fatal_flaw`”，我们必须如实判 `fatal_flaw`。但任何读者必须同时看清它**发生在哪里、没发生在哪里**：

| 探针（n=3 为例） | `independent_equiv` 判等 (`mod=True/False`) | 返回 method | mpmath 80 位最大矩阵差（相位对齐后） |
|---|---|---|---|
| `h(0)` vs `h(0); rz(2e-11, 1)` | `True / True` | `dense_operator_exact_fallback` | `7.0711e-12` |
| `h(0)` vs `h(0); rz(1e-12, 1)` | `True / True` | `dense_operator_exact_fallback` | `3.5355e-13` |
| `h(0)` vs `h(0); rz(1e-14, 1)` | `True / True` | `dense_operator_exact_fallback` | `3.5355e-15` |
| `cx(0,1);h(0)` vs `cx(0,1);h(0);cp(1e-11,0,1)` | `True` | `dense_operator_exact_fallback` | `5.3033e-12` |

- 代码位置：`verification_suite/independent_equiv.py:285` 与 `:288`（`res <= 1e-11`），域外回退函数 `_fallback_outside_symbolic`。
- 这些角度扰动真实改变了酉矩阵（mpmath 用 `mp.exp` 和精确 `pi` 按 80 位十进制独立构造矩阵，残差比 `1e-60` 大几十个数量级，绝非数值舍入为零）。但回退容差 `1e-11` 把它们合并为 `equivalent=True` 并标称 `exact_fallback`。
- 边界扫描：`eps=5e-11`（矩阵差 `1.77e-11`）判 `False`；`eps=2e-11`（矩阵差 `7.07e-12`）起判 `True`。
- **影响边界**：所有此类假阳性的矩阵差都 `< 1e-11` rad；在 2,000 对随机/结构化模糊测试和所有宏观负对照中，`independent_equiv` 域外回退 **宏观假阳性 = 0**；`n>10` 域外电路明确弃权 `supported=False, equivalent=None`（不猜 `True`）。在 `verification_suite/run_end_to_end_benchmark.py` 中，`exact_equivalent` 也只作为 `verify_pair` 返回 `None` 后的符号补充检查使用。
- `src/benchmarks/equivalence.py` 的 `check_phase_polynomial_equivalence` **零假阳性**：域外门默认抛 `UnsupportedGateError`（`raise_on_unsupported=False` 时返回 `unsupported=True`），从不使用这种容差合并回退。
- **修复建议**：域外回退若在 `0 < max_abs_resid <= 1e-11` 命中容差，应返回弃权/非精确标记（如 `equivalent=None, supported=False` 或显式 `exact=False`），不要把容差匹配标成精确等价。修复后或预登记硬规则明确限定为“符号精确域”后，本项裁决即可消除（其余问题均属 `sound_with_caveats` 级披露）。

---

## 2. 旧 `fatal_flaw` 四项指控逐条复核（全部 `resolved`）

1. **FF1 无理角符号碰撞**：`resolved`。`independent_equiv.py` 现在用 `Fraction.from_float` 的精确 binary64 整数左移编码（单位 `2^-1076` rad）。我们独立构造 `rz(sqrt2)` vs `rz(e)`（N=1、64、256）及两无理角交叉换线：两验证器全部判 `False`，mpmath 确认 N=1 矩阵差 `0.6068`。
2. **FF2 `mod_global_phase=False` 忽略全局相位 / `p` 与 `rz` 混淆**：`resolved`。`p(0.7)` vs `rz(0.7)`：两种验证器在 `mod=True` 判 `True`、`mod=False` 判 `False`（mpmath 一致）。`global_phase=0` vs `0.3` / `pi/2` 在 `mod=False` 全判 `False`、`mod=True` 判 `True`。（注：Qiskit `global_phase` setter 自身会对 `float(2*pi)` 取模归零，故传 `2*pi` 浮点值会提前变 0.0。）
3. **FF3 一般角度高假阴性**：`resolved`。我们写了自己的精确 `Fraction` 基态相位模拟器（零矩阵、零舍入）与独立符号奇偶指示函数模拟器（600/600 交叉验证零分歧），并用 mpmath 80 位抽样 50/50 验证真值。对 **2,000 对电路 × 两种全局相位模式（每验证器 4,000 次比较）**，其中 **1,600 对（3,200 次比较）纯符号域**：`independent_equiv` 与 `benchmarks` 均 **FP=0、FN=0**；符号域弃权 = 0。中途任意位置插入含 `sqrt2/e` 无理角与 `pi` 有理角的 `L;L^-1` 恒等块、不相交对易块 `L;D;L^-1` 均 100% 通过。我们自造 N=16/64/256 各 10 组正例 + 10 组负例，两验证器 30/30 正例通过、30/30 负例拒绝。
4. **FF4 `limit_denominator` 静默舍入**：`resolved`。`rz(pi+1e-9)` vs `rz(pi)` 在 N=2、64、256 上两验证器均判 `False`（mpmath 确认矩阵差约 `5e-10` rad）；`pi/4` vs `nextafter` 1-ulp 及 `pi/4+1e-15` 均判 `False`（旧 `Operator` 1e-9 overlap 容差会把这些判等）。`_to_pi_fraction` 已加位级重构校验且通用角改走精确 dyadic 弧度。

---

## 3. `equivalence_scale.json` 与 r5（25.6x）独立复现

- **绝不运行会覆写结果的原脚本 `main()`**。我们将 `run_equivalence_scale.py` 的全部测试逻辑复制/导入纯函数在内存中重跑：
  - 构造正例 `75/75`、独立随机对 `75/75`、变异负对照 `150/150`；
  - N=16..256 各宽度 5 种子正例 + 15 负对照及 `benchmarks_module_agreement` 全部 `True`；
  - 混合无理角中途 `L;L^-1` 扩展在 N=16..256 全部 `5/5` 正例 + `5/5` 负对照；
  - 复算得 `max_exact_qubit_width = 256`，`verified_by_script = True`；运行前后 `equivalence_scale.json` 的 sha256 完全不变（文件未被触碰）。
- **r5 口径说明**：N=256 的精确零容差验证能力严格属于 **H-free 相位多项式域**（固定门 `z,s,sdg,t,tdg` 的精确有理 π 倍数 + `rz/p` 的精确 binary64 浮点弧度 + 精确 `global_phase` 跟踪），与 `metrics_spec.json` 中 "phase-polynomial symbolic or equivalent exact method, zero sampling approximation" 的描述一致。它不是对任意含 H 电路在 N=256 的稠密精确验证器（N>10 域外会弃权）。

---

## 4. 预登记契约与 `verify_claims.py` 合规审计

- `metrics_spec.json` git 提交次数 = **1**（`9b58599336681384f02a794209bab0a2aa3523a3`，时间 `2026-12-30 11:39:18 +0800`）；`git show 9b5859933:...` 与当前工作区字节逐字节相同（sha256 `42c264f3ea545f68dbc64aa27735598cc2b323b33f0c30483877276ea88ad81f`）。
- 首次入库早于所有 post 结果 JSON：`equivalence_scale.json` 首次提交 `3d2a1eba7`（11:51:46），`corpus_scale.json` / 规则审计 `98399f941`（12:25:12），`engine_speedup.json` / `window_budget_compare.json` `9f9f50045`（13:24:18）。工作区 `verify_claims.py` 与 HEAD 无未提交改动。
- `verify_claims.py` 历史变更（`3d2a1eba7` -> `9f9f50045`）：r4 分子由 `1474 + distinct_disc`（原始 Quartz 库计数）改为 **`1462 + distinct_disc`**（实际引擎可加载非空源规则数，并加 `independent_operator_fail_count==0` 审计门禁）——**方向更保守**（分子减 12），分母 `149` 与所有其他分母（`10`、`48`、Laplace `+0.5`）自预登记起未变。
- `quartz_loaded = 1462` 硬编码实测核实：`load_quartz_rules('full', return_stats=True)` 返回 `loaded_rules=1462, skipped_empty_source=12`。JSON 库总条数为 **1488**（`1474 quartz_v1` + `5 pair_v1` + `9 structural_exchange_v1`）；`1474` 条 Quartz 中 12 条 `source.operations` 为空，`pattern_rule_from_quartz` 返回 `None`（空源永不匹配非空窗口，跳过合理）。
- 六项公式逐项与 spec 比对：除 r4 分子在 spec 文字 "Quartz full" 与实际加载 1462 的细微差别（且 spec 要求同时报告对 1474 的比值，`details.r4.ratio_vs_full_quartz_library_1474 = 4.2483` 已写入 `scorecard.json` 细节，但未进顶层 `ratios` 和 stdout）外，其余公式口径一致。
- 小瑕疵（不影响比值）：`verify_claims.py` 的 `details.r2_r3` 查了不存在的键名，导致 `post_mean_saving`、`pre/post_win_rate_vs_tzap` 为 `null`；r1/r2/r3 直接读 JSON 里的 `r*_ratio` 字段而非现算 `post/pre`（我们独立从原始数值和 `rows` 重算全部吻合）；磁盘上 `scorecard.json`（13:23 生成）`details.r5.exact_method` 字符串仍是旧的 `"Walsh-Hadamard"`，但其顶层 `ratios` 与当前 `compute_scorecard()` 完全相等。
- 溯源提醒（沿用旧红队）：`baselines/pre_overhaul/engine_baseline.json` 与 `baseline_windows.json` 在 git 中仍为 untracked，提交历史无法锁定其生成时刻。

---

## 5. 六轴独立重算与敏感性几何均值

| 轴 | 官方重算值（与 `scorecard.json` 一致） | 关键独立核对与敏感性对照 |
|---|---|---|
| `r1` | **41.2094** | 200 窗口、`e44_core_v1`、pre `1939.87` st/s、post 外层墙钟 `79940.71` st/s。相对 pinned `609.94` st/s 为 131x（pre 被高负载拉低时报告值反而保守）。我们 30 窗口单线程交替暖态三轮实测比值 **51.41x / 17.36x / 44.44x**（暖态均值 30.90x，区间 17.36–51.41x；expanded 与 best_cost 100% 匹配）。小工作量（均值 18.12 状态/窗口）导致开销噪声大，但 >10x 稳健。 |
| `r2` | **1.085106** | 200 窗口 B=1.0s：post 1.02 / pre 0.94。`pre_sav_B` 与 `engine_window_results.csv` 的 `saving_1s_budget` **200/200 完全一致**（无偷换 pre）。pre 实际平均只用 0.1889s vs post 0.4384s（pre 少用墙钟反而利于 post）。20 门难窗口敏感性 r2=2.288x（匹配墙钟）/2.311x（全预算），远不及 10x，且不替换主轴。 |
| `r3` | **1.123077** | NAM 主口径胜场 pre=32、post=36，Laplace `(36.5)/(32.5)`；选 pre 胜场更多的 NAM 基（raw 基 pre=3、post=7，Laplace 2.143x）对 post 更苛刻。与 CSV tzap 记录 200/200 一致。w20 敏感性 r3=2.538x/2.631x（pre w20 墙钟 1.153s 超 1.0s 预算）。 |
| `r4` | **42.026846** | `(1462+4800)/149`。独立去重核实 4,800 条精确模板全不同、与 1,462 Quartz 模板零重叠、引擎加载 4,800 条、审计 fail=0；自抽 100 条 Qiskit `Operator` 严格 Frobenius(<1e-10) 复核 **100/100 通过**（最大 4.08e-11）。对称口径：对 1474 = **4.2483x**，对加载 1462 = **4.2832x**；e44 同作用域对称 `(149+322)/149 = 3.1611x`（去重 470/148 = 3.1757x）。仅 **2.10%（101/4800）** 固定规则在 500 真实窗口可触发；824 条参数化规则（审计 824/824 随机角度通过）未计入锁定分子，固定+参数触发规则合计 150 条、覆盖 252/500 窗口。 |
| `r5` | **25.6** | `max_exact_qubit_width=256`、`verified_by_script=true`；内存重跑与我们的符号域独立攻击确认真实。 |
| `r6` | **34.458333** | 独立 `load_circuit` 重载 1,867 项：成功 1,843、失败 24；无角度指纹 distinct **1,654** 精确复现。含角度结构指纹 distinct **1,808**（37.667x），与 manifest 自带 `circuit_fingerprint` 去重数 1,808 一致——无角度口径反而合并了不同角度变体（低估非夸大）。但 MQTBench 占 79.5%，仅约 41–42 个算法族的宽度×种子×参数网格；分母 48 为预登记锁定。 |

### 6 轴几何均值 G 与 >=10x 轴数对照

| 口径组合 | G | >=10x 轴数 | 满足 `G>=10 且 >=4轴>=10x`？ |
|---|---|---|---|
"""
    for label, key in [
        ("官方预登记口径（r4=6262/149, r1=41.21）", "G_official_recomputed"),
        ("官方其余不变，仅 r6 改含角度去重 37.67x", "G_official_r4_149_and_r6_angle_inclusive"),
        ("仅 r1 换我们暖态均值 30.90x，其余官方", "G_warm_r1_and_official_rest"),
        ("仅 r1 取我们最低暖测 17.36x，其余官方", "G_warm_r1_lowest_17_36_official_rest"),
        ("对称 r4（对全量 Quartz 1474，r4=4.248），r1 官方", "G_official_but_r4_vs_1474"),
        ("对称 r4（e44 严格对称 471/149=3.161），r1 官方", "G_official_with_r4_e44_scope_symmetric_471_over_149"),
        ("暖态 r1 均值 30.90x + 对称 r4=4.248", "G_warm_r1_and_r4_vs_1474"),
        ("全对称保守：最低暖态 r1=17.36 + r4=4.248", "G_warm_r1_lowest_17_36_and_r4_1474"),
        ("20 门 w20 作 r2/r3 敏感性（非官方主轴）+ r4=4.248 + 暖 r1", "G_w20_r2_r3_with_r4_1474_warm_r1"),
    ]:
        v = gm_variants[key]
        md += f"| {label} | {v['G']:.4f}x | {v['axes_ge_10_count']} | {'是' if v['passes_G10_and_4axes'] else '否'} |\n"

    md += f"""
> 注：官方 `G_official` 满足数值门槛（G=11.09 且 r1/r4/r5/r6 四轴 >=10x），但窗口优化本身 `r2=1.085x`、`r3=1.123x` 远未 10x。换对称分母后 r4 跌破 10x，>=10x 轴数只剩 3（r1/r5/r6），G 降至约 6.87–7.57x。`scorecard.json` 的 `composite_10x_pass` 当前为 `False`（组装时 `theory_gate.json` 存在={theory_exists}、`integrity_gate.json` 存在={integ_exists}，且 `verify_claims.py` 要求两者 `passed==True`）。

---

## 6. 给 PI 的结论（精要）

{summary_for_pi}

---

## 7. 复现脚本（全部位于 `verification_suite/redteam_metrics_post/`）

- `audit_prereg_and_axes.py` -> `prereg_and_axes_audit.json`（git 契约、r4 库/抽验、r1 暖测、r2/r3 原始核对、r6 全量重载、几何均值）
- `check_e44_sym_detail.py` -> `e44_sym_detail.json`（e44 对称模板去重细节）
- `equiv_redteam_post.py` -> `equiv_redteam_post_results.json`（自写真值判定器、2,000 对双模态模糊测试、定向探针、mpmath 80 位真值交叉验证、自造 N=256 规模探针）
- `confirm_fallback_probes.py` -> `fallback_probe_confirmation.json`（域外数值回退 `1e-11` 容差边界扫描与 mpmath 80 位残差确认）
- `scale_repro_in_memory.py` -> `scale_repro_in_memory.json`（严格内存复现 `run_equivalence_scale.py` 检查，不写被审文件）
"""
    (OUT_DIR / "REDTEAM_POST_REPORT.md").write_text(md, encoding="utf-8")
    print("WROTE REDTEAM_POST_REPORT.md")


if __name__ == "__main__":
    main()
