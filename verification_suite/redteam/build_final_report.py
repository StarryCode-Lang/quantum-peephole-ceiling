"""Assemble engine_rules_redteam.json from measured result JSONs and self-check."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent

c1 = json.loads((OUT / "claim1_results.json").read_text(encoding="utf-8"))
c1x = json.loads((OUT / "claim1_extra_results.json").read_text(encoding="utf-8"))
c2 = json.loads((OUT / "claim2_speedup_results.json").read_text(encoding="utf-8"))
c2i = json.loads((OUT / "claim2_inner_timing_results.json").read_text(encoding="utf-8"))
c3 = json.loads((OUT / "claim3_results.json").read_text(encoding="utf-8"))
ss = json.loads((OUT / "subseq_surgical_results.json").read_text(encoding="utf-8"))
mc = json.loads((OUT / "matcher_crosscheck_results.json").read_text(encoding="utf-8"))

s1 = c3["part_a_unitary_sample"]
s2 = c3["part_b_load_metadata"]
s3 = c3["part_c_trigger_rates"]
s4 = c3["part_d_subsequence_adversarial"]

summary_pi = (
    "三组声明总体成立但有水分(sound_with_caveats)。"
    "①BFS精确性：自写独立BFS在300新窗与官方200窗×2 scope上best_cost、expanded均100%一致；仅0预算约定不同(Rust=不限/Python=0扩展)，半途预算截断时best_cost随动作顺序变。"
    "②提速真实但321.7x偏乐观：同工作量端到端对干净Python实测约80–147x(低端约32–40x)，r1=41.2x可信，237.9x属内层口径。"
    "③规则300抽样100%酉等价(约18%仅差全局相位)，4800全载入、cost_delta全对、96.7%降门。但500真实窗仅2.1%(101条)可匹配触发，r4按总条数论表达力水分大。subsequence对抗测试0例非等价。"
)
assert len(summary_pi) <= 400, f"summary_for_pi too long: {len(summary_pi)}"

report = {
    "overall_rating": "sound_with_caveats",
    "fatal_findings": [],
    "claims_audit": {
        "claim_1_engine_exact_search_equivalence": {
            "verdict": "confirmed",
            "independent_method": "自写BFS（deque+visited集合+depth<horizon+expanded>=budget截断，直接调certified_landscape.legal_actions；空规则边界用自写pair/exchange），另对search_landscape抽样交叉验证终止语义：search_landscape搜完给定horizon前沿而非遇首个逃逸即停（improving集合中按escape_depth最小选取；resource_limited且发现逃逸时status=WITNESS_CERTIFIED_SEARCH_INCOMPLETE，否则RESOURCE_BOUNDED_NO_WITNESS；无截断时EXACT_ESCAPE/EXACT_H_LOCAL_OPTIMUM）。horizon语义为最大重写动作步数（depth为状态到初态的边数，depth>=horizon的节点不扩展但其状态计入best_cost）。",
            "fresh_unseen_windows_tested": 140 + 160,
            "fresh_plus_empty_rule_cases_first_batch": c1["n_cases"],
            "first_batch_best_cost_match": c1["best_cost_match"],
            "first_batch_expanded_match": c1["expanded_match"],
            "official_windows_e44_core_v1_H3_budget20000": c1x["summary"]["official_e44_core_v1"],
            "official_windows_full_H3_budget20000": c1x["summary"]["official_full"],
            "fresh_extra_unbounded": c1x["summary"]["fresh_extra_unbounded"],
            "total_comparisons_all_100pct": (c1["n_cases"] + sum(x["n"] for x in [c1x["summary"]["official_e44_core_v1"], c1x["summary"]["official_full"], c1x["summary"]["fresh_extra_160"]])),
            "mismatches_count": c1["n_mismatches"] + c1x["summary"]["n_mismatches"],
            "caveats": [
                "max_expansions=0在Rust ClockBudget中表示无扩展上限（max_exp>0才截断），而search_landscape(state_budget=0)表示0扩展即停（实测Rust expanded=52 vs Python expanded=0）；正预算下截断标志146/146一致。属API 0值约定差异，非BFS算法错误。",
                "预算在 frontier 中间截断时，best_cost取决于动作发现顺序：本审计预算截断小窗口best_cost仍100%一致，但在H=6/budget=1000大预算截断测试中Rust与Python clean BFS的best_cost一致率为0.87(full)/0.93(e44)（expanded仍30/30一致），因双方动作顺序不同。Claim 1限定“搜索到相同前沿时”成立，不应外推为任意预算截断下best_cost必然相同。",
            ],
            "evidence_scripts": [
                "verification_suite/redteam/claim1_bfs_audit.py",
                "verification_suite/redteam/claim1_extra_audit.py",
            ],
            "evidence_data": [
                "verification_suite/redteam/claim1_results.json",
                "verification_suite/redteam/claim1_extra_results.json",
            ],
        },
        "claim_2_throughput_speedup_not_inflated": {
            "verdict": "confirmed",
            "independent_method": "干净单进程、BLAS线程=1、2.2s预热；30个全新20门窗口（3-5q），预建EngineSession摊薄规则编译；Rust外层墙钟取调用session.search全程，内层wall_time_s仅包ctypes调用（在Python侧计时，不含pack_external_array前的normalize_gates与调用后的decode/path_dicts构建），用同20次min墙钟复核。Python分母用自写干净BFS循环（legal_actions+visited，无barrier/证书后处理）及官方search_landscape端到端。所有180组(窗×配置×scope)expanded均100%一致（同工作量）。",
            "measured_end_to_end_speedup_vs_py_clean_bfs": {
                "full_H3_B20000_outer_minwall": c2["full"]["h3_b20000"]["speedup_end_to_end_vs_py_clean_bfs_minwall"],
                "full_H3_B20000_outer_medianwall": c2["full"]["h3_b20000"]["speedup_end_to_end_vs_py_clean_bfs_medianwall"],
                "full_H6_B1000_outer_minwall": c2["full"]["h6_b1000"]["speedup_end_to_end_vs_py_clean_bfs_minwall"],
                "full_H20_B120_outer_minwall": c2["full"]["h20_b120"]["speedup_end_to_end_vs_py_clean_bfs_minwall"],
                "full_H20_B120_per_window_min": c2["full"]["h20_b120"]["per_window_end_to_end_speedup_min"],
                "full_H20_B120_per_window_median": c2["full"]["h20_b120"]["per_window_end_to_end_speedup_median"],
                "e44_H3_B20000_outer_minwall": c2["e44_core_v1"]["h3_b20000"]["speedup_end_to_end_vs_py_clean_bfs_minwall"],
                "e44_H3_B20000_per_window_min": c2["e44_core_v1"]["h3_b20000"]["per_window_end_to_end_speedup_min"],
                "e44_H3_B20000_per_window_p10": c2["e44_core_v1"]["h3_b20000"]["per_window_end_to_end_speedup_p10"],
                "e44_H6_B1000_outer_minwall": c2["e44_core_v1"]["h6_b1000"]["speedup_end_to_end_vs_py_clean_bfs_minwall"],
            },
            "measured_speedup_vs_search_landscape_end_to_end": {
                "full_H3_B20000": c2["full"]["h3_b20000"]["speedup_end_to_end_vs_search_landscape"],
                "e44_H3_B20000": c2["e44_core_v1"]["h3_b20000"]["speedup_end_to_end_vs_search_landscape"],
            },
            "clean_inner_ffi_min_of_20_rates_per_s": c2i,
            "action_generation_vs_state_expansion_metrics": {
                "note": "动作生成(actions/s)与状态扩展(states/s)不对等：一次状态扩展生成K个动作（实测Python clean BFS中K≈12-20），且Python iter_legal_actions不做全局visited状态去重而Rust run_bfs在扩展内做visited哈希去重。本审计公平对比全部采用states/s同预算同扩展数口径。",
                "e44_py_raw_actions_per_s": c2["e44_core_v1"]["h3_b20000"]["py_raw_iter_actions_per_s_no_bfs"],
                "e44_py_clean_bfs_states_per_s": c2["e44_core_v1"]["h3_b20000"]["py_clean_bfs_states_per_s_minwall"],
                "full_py_raw_actions_per_s": c2["full"]["h3_b20000"]["py_raw_iter_actions_per_s_no_bfs"],
                "full_py_clean_bfs_states_per_s": c2["full"]["h3_b20000"]["py_clean_bfs_states_per_s_minwall"],
            },
            "assessment_of_reported_multiples": {
                "r1_41_2x": "保守且可复现（在逐窗端到端分布低端32-41x区间内）。",
                "crosswalk_237_9x_inner_and_88_2x_end_to_end": "数量级可复现（e44 H=3下我们测得内层min墙钟对同期干净Python BFS约236x；端到端对search_landscape约83x）。237.9x属于内层FFI对钉死外部历史分母609.9/s，口径偏宽；native/README.md已并列披露对内进程Python 349.1x与干净循环174.4x及负载背景，披露较透明。",
                "benchmark_321_7x_full_budget120": "偏乐观组合：报告分母Python clean BFS为181.1 states/s（比我们同期干净Python BFS的682.6/s慢3.8倍，其窗口更长且负载/实现不同），分子用min墙钟。我们同预算端到端外层墙钟对干净BFS实测132.7x（中位120.6x，逐窗最低75.2x）。",
            },
            "fair_conservative_speedup_multiple": "公平保守端到端提速区间约40x–130x（逐窗尾部最差约32x–35x）；内层FFI对干净BFS约170x–236x。数十倍到数百倍的定性说法成立，321.7x不宜作为无条件下限引用。",
            "evidence_scripts": [
                "verification_suite/redteam/claim2_speedup_audit.py",
                "verification_suite/redteam/claim2_inner_timing_fix.py",
            ],
            "evidence_data": [
                "verification_suite/redteam/claim2_speedup_results.json",
                "verification_suite/redteam/claim2_inner_timing_results.json",
            ],
        },
        "claim_3_4800_rules_valid_and_executed": {
            "verdict": "partially_confirmed",
            "part_a_unitary_verification": {
                "stratified_sample": 300,
                "pass_count_overlap_ge_1_minus_1e_9": s1["pass_count_1_minus_1e_9"],
                "min_overlap": s1["min_overlap"],
                "strict_matrix_equal_without_global_phase_count": s1["strict_matrix_equal_ignoring_global_phase_up_to_1e_9_count"],
                "note": "300/300满足全局相位等价判据|Tr(U†V)|/2^n>=1-1e-9；53/300(17.7%)仅差全局相位而非严格矩阵相等。规则嵌入大电路时全局相位仍为全局相位，不改变线路物理输出，但声称“酉等价”应明确为“至全局相位等价”。",
            },
            "part_b_loading_and_metadata": {
                **s2,
                "cost_reducing_fraction_lhs_gt_rhs": s2["lhs_more_gates_than_rhs_count"] / s2["input_count"],
                "cost_increasing_rules_count": 0,
                "cost_delta_accuracy_fraction": 1.0,
                "note": "提示中“lhs比rhs门数更多（非降本规则）”括号表述写反：len(lhs)>len(rhs)恰是降门规则（4640条，96.67%）；160条(3.33%)等门数规则为README明确声明保留的cost_delta=0单向结构变形；增门规则0条。4800条全部加载、0条静默跳过；全部以contiguous模式加载（库内match_mode字段均为空），non_adjacent字段指物理线支撑跨度而非列表非连续匹配。",
            },
            "part_c_trigger_rates_and_engine_usage": {
                "matcher_validation_against_rust": mc,
                "real_windows_500_triggerable_rules": s3["real_windows_500_triggerable_rules"],
                "real_windows_500_triggerable_fraction": s3["real_windows_500_triggerable_fraction"],
                "real_windows_500_cost_reducing_triggerable_rules": s3["real_windows_500_cost_reducing_triggerable_rules"],
                "synthetic_windows_500_triggerable_fraction": s3["synthetic_windows_500_triggerable_fraction"],
                "by_family_triggered_real": s3["by_family_triggered_real"],
                "fixed_angle_lhs_rules_total": s3["fixed_angle_rules_total"],
                "fixed_angle_lhs_rules_triggered_real": s3["fixed_angle_rules_triggered_real"],
                "engine_beam_sa_distinct_discovered_rule_ids_in_best_paths_quartz_plus_disc_60_windows": s3["engine_beam_sa_distinct_pattern_rule_ids_in_best_paths_quartz_plus_disc"],
                "engine_beam_sa_distinct_discovered_rule_ids_in_best_paths_pure_disc_60_windows": s3["engine_beam_sa_distinct_rule_ids_in_best_paths_pure_disc"],
                "mapping_semantics_verified": "引擎按有序操作数配对建立模板端口->实际线的双射（cx [0,2]把模板0映到w0、模板2映到w2，非无序组合），未被lhs使用的模板端口（若rhs用到）对剩余实际线做排列；匹配测试已按此精确语义实现并用Rust单规则1步BFS双向抽检60正+60负0错。",
                "evaluation_of_r4_count_metric": "按引擎实际contiguous语义，500个真实基准窗口上仅101/4800(2.10%)规则能至少匹配一次，500个随机窗上仅1.35%；4029/4800条lhs带固定角度（非参数变量）是匹配率极低的主因。r4用4,800或6,262总条数对比149衡量“表达力42x”把大量几乎不触发的特定角度块替换计为等权模板，存在明显注水；但规则库是稀有习语字典，少数长块规则单次命中可大幅降门，不能要求每条在每窗都触发。需并列报告触发率与端到端优化增益。",
            },
            "part_d_subsequence_adversarial_soundness": {
                "mined_rule_subsequence_windows": s4["adversarial_windows_count"],
                "mined_rule_unitary_checks": s4["unitary_checks_performed"],
                "mined_rule_non_equivalent_count": s4["non_equivalent_outputs_count"],
                "surgical_windows": ss["windows_tested"],
                "surgical_unitary_checks_including_every_transition": ss["unitary_checks_performed"],
                "surgical_non_equivalent_count": ss["non_equivalent_count"],
                "confirmed_noncontiguous_subsequence_steps_executed": ss["noncontiguous_subsequence_steps_executed"],
                "rules_exercised_noncontiguously": ss["rules_with_noncontiguous_executions"],
                "total_subsequence_non_equivalent": s4["non_equivalent_outputs_count"] + ss["non_equivalent_count"],
                "soundness_condition_analysis": "native/src/rule.rs positions_disjoint_safe收集全部已匹配门qubit并集，拒绝p_first与p_last之间任何触及该并集的非选中门；因此被跳过的门与所有匹配门qubit不相交、可安全对易到一起，rhs放在p0后等价性严格成立（我们的逐条酉重构与实测逐态转换均证实）。",
                "subsequence_performance_caveat": "subseq_dfs枚举全部C(n,m)位置组合后才检查绑定与不相交性（无部分绑定剪枝）；在m≈8-10、40条长lhs规则的非连续匹配测试中，单批40窗耗时达5分17秒，存在组合爆炸开销。出厂verified_rules.json本身0条subsequence规则，不影响默认库。",
            },
            "evidence_scripts": [
                "verification_suite/redteam/claim3_rules_audit.py",
                "verification_suite/redteam/subseq_surgical_test.py",
                "verification_suite/redteam/matcher_crosscheck.py",
            ],
            "evidence_data": [
                "verification_suite/redteam/claim3_results.json",
                "verification_suite/redteam/subseq_surgical_results.json",
                "verification_suite/redteam/matcher_crosscheck_results.json",
            ],
        },
    },
    "summary_for_pi": summary_pi,
}

out_path = OUT / "engine_rules_redteam.json"
out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
# Self-check parse and summary length
loaded = json.loads(out_path.read_text(encoding="utf-8"))
print("JSON parsed OK. summary_for_pi chars:", len(loaded["summary_for_pi"]))
print("overall_rating:", loaded["overall_rating"])
