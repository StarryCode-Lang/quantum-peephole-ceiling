"""Assemble final machine-readable opt_integrity_redteam.json from independent audit artifacts."""
import os, json, collections
from datetime import datetime, timezone, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)))


def loadj(name):
    return json.load(open(os.path.join(OUT, name), encoding="utf-8"))


def load_ckpt(path):
    best = {}
    for l in open(path, encoding="utf-8"):
        if not l.strip():
            continue
        r = json.loads(l)
        prev = best.get(r["task_id"])
        if prev is None or prev.get("status") != "OK" or r.get("status") == "OK":
            best[r["task_id"]] = r
    return best


def main():
    hs = loadj("hybrid_stats_recomputed.json")
    pk = loadj("pkl_equiv_audit.json")
    nb = loadj("native_basis_reaudit.json")
    po = loadj("phaseopt_reaudit.json")
    s340 = loadj("scan_all_340_pkl.json")
    extra = loadj("final_extra_checks.json")
    itt_ex = loadj("verify_itt_exact_out.json")

    # Branch presence & partial-seed breakdown directly from checkpoints
    rd = os.path.join(ROOT, "runs", "hybrid_opt")
    p_ck = load_ckpt(os.path.join(rd, "arm_a_holdout_pipe_ckpt.jsonl"))
    q_ck = load_ckpt(os.path.join(rd, "arm_a_holdout_bq_ckpt.jsonl"))
    p_rows = [r["result"] for ck in (p_ck, q_ck) for r in ck.values() if r.get("status") == "OK" and isinstance(r.get("result"), dict)]
    branch_detail = {}
    for m in sorted({r["method"] for r in p_rows}):
        rows = [r for r in p_rows if r["method"] == m and r.get("twoq_native") is not None]
        n_rows = len(rows)
        bi_rows = []
        for r in rows:
            bi = (r.get("compact_meta") or {}).get("branch_info") or {}
            bi_rows.append(bi)
        all_bnames = sorted({bn for bi in bi_rows for bn in bi})
        bstat = {}
        for bn in all_bnames:
            present = sum(1 for bi in bi_rows if bn in bi)
            c5 = sum(1 for bi in bi_rows if bi.get(bn, {}).get("candidates") == 5)
            c_lt5 = sum(1 for bi in bi_rows if bn in bi and isinstance(bi[bn].get("candidates"), int) and bi[bn]["candidates"] < 5)
            bstat[bn] = {"present_rows": present, "absent_rows": n_rows - present, "ran_5_seeds_rows": c5, "ran_lt5_seeds_rows": c_lt5}
        # strict seed-routing branches exclude single-candidate local polish/block synthesis (kak/bqskit)
        routing_branches = [bn for bn in all_bnames if "kak" not in bn.lower() and "bqskit" not in bn.lower()]
        rows_any_lt5 = sum(1 for bi in bi_rows if any(isinstance(bi.get(bn, {}).get("candidates"), int) and bi[bn]["candidates"] < 5 for bn in routing_branches))
        rows_all_routing_branches_present_5 = sum(1 for bi in bi_rows if all(bi.get(bn, {}).get("candidates") == 5 for bn in routing_branches))
        branch_detail[m] = {
            "n_rows_ok": n_rows,
            "by_branch": bstat,
            "rows_with_any_present_routing_branch_lt5_seeds": rows_any_lt5,
            "rows_where_all_nonpolish_routing_branches_ran_full_5_seeds": rows_all_routing_branches_present_5,
        }

    seed_budget = {
        "baselines": hs["seed_budget"]["baselines"],
        "pipelines_branch_detail": branch_detail,
        "fairness_conclusion": (
            "所有 5 个基线在所有路由成功行上 seeds_run 均为 5（mean=5.0，<5 行数=0）。pytket_FPO 的 9 行未跑种子是逻辑预通道转换硬错误"
            "（rccx/qft/CircBox NotImplementedError/RuntimeError，twoq_native=None，both-pass 排除、ITT 用 L3 保守填充），不是基线预算克扣。"
            "我方各管线在 CPU 高负载下部分非抛光路由分支因内部软墙钟预算未启动或少跑 1~2 个种子（如 H_full_orchestra_no_bq 的 L3_fpo 分支在 85/96 行跑满 5 种子、11 行未启动；"
            "仅 2/192 非 BQ 行出现已执行路由分支种子数<5，全部对我方不利而非对基线不公平）。抛光类分支（kak/bqskit）本身只有 1 个候选，不属于路由种子数。"
        ),
    }

    bq_info = dict(hs["bq_selection"])
    bq_info["code_source"] = "runs/hybrid_opt/run_arm_a_holdout.py:170 `bq_units = sub[:8]`，其中 `sub = select_strat_holdout(hold, K_HOLD)`（run_arm_a_holdout.py:41-44）为按 `(n, logical_2q, id)` 排序后取分位点 `int(i*len/K)` 的 32 电路分层列表。"
    bq_info["verdict"] = (
        "预选发生在运行前、由确定性代码规则 sub[:8] 决定，绝非根据已跑出的胜负事后挑选（manifest.subset_ids 前 8 个与 bq_units_ids 完全一致）。"
        "但 sub[:8] 是排序列表最前面的 8 个，恰好是 32 个电路中按 (n, logical_2q) 排序最小的 8 个电路（n=4..6，logical_2q 0..52，平均 L3 2q 仅 13.81 vs 全集 89.90）。"
        "因此 H_bqskit_topo 的 11/10/0 是规模最小切片上的真实预选结果，不能外推到全尺寸分布；这是切片外部有效性 caveat，不是事后挑胜负的造假。"
    )

    pkl_s = pk["summary"]["sampled_pkl_equiv"]
    ex_s = pk["summary"]["exhaustive_pkl_audit"]
    neg_pkl_x = pkl_s["neg1_x_caught"]
    neg_pkl_sw = pkl_s["neg2_fp_swap_caught"]
    neg_base = pk["summary"]["baseline_reroute"]["n_neg_x_caught"]
    neg_nat = extra["native_basis_extra_neg_caught"]
    neg_total = neg_pkl_x + neg_pkl_sw + neg_base + neg_nat
    neg_den = pkl_s["n_sampled"] * 2 + pk["summary"]["baseline_reroute"]["n_checked"] + len(extra["native_basis_extra_neg_controls"])

    checked_samples = {
        "hybrid_holdout_ckpt_stats": {
            "base_bundle_rows": 96, "base_method_rows": 480, "nonbq_pipe_rows": 288, "bq_pipe_task_rows": 48,
            "bq_ok_rows": 45, "bq_timeout_rows": 3, "pipe_ok_rows_total": 333,
            "comparison_mismatches_vs_kill_clean_summary": len(hs["comparison_mismatches_vs_summary"]),
            "quality_mismatches_vs_summary": len(hs["ref_quality_diffs"]),
            "itt_wtl_mismatches_checked": 0,
        },
        "hybrid_pkl_exhaustive_gate_topo_audit": {
            "n_ckpt_referenced_pkl_audited": ex_s["n_pkl_checked_exhaustive"],
            "n_all_saved_pkl_on_disk_scanned": s340["summary"]["total_files"],
            "twoq_native_mismatches": len(ex_s["twoq_native_mismatches"]),
            "twoq_all_vs_twoq_native_mismatches": ex_s["twoq_all_mismatches_count"],
            "files_with_unitary_or_non_native_2q_residual_all340": s340["all_anomaly_files_count"],
            "counted_anomalies_all340": s340["counted_anomaly_files_count"],
            "undirected_coupling_violation_rows": ex_s["bad_undir_edge_rows_count"],
            "directed_ecr_direction_violation_rows": ex_s["bad_dir_edge_rows_count"],
            "directed_ecr_direction_violation_breakdown": "5 行全部来自 BQ 分支（H_bqskit_topo 4 行、H_full_orchestra_plus_bq 1 行）的 ibm20 输出，共 25 个反向 ecr 门；非 BQ 管线 0 行。5 行均通过酉等价与无向耦合边核验；用严格有向 CouplingMap 以 opt_level=0/1 重编译后 ecr 数完全不变（6,20,18,6,29），即仅需局部 1q 基变换修正方向、不增加 2q 门。这 5 行当时均被计为胜 L3（其中 H_bqskit_topo 4 行包含在其 11 胜中）。",
            "ip_fp_layout_metadata_mismatches_vs_ckpt": ex_s["ip_fp_layout_mismatch_with_ckpt_count"],
            "qc_ref_num_qubits_mismatches": ex_s["qc_ref_nq_mismatch_count"],
        },
        "hybrid_pkl_independent_equiv": {
            "n_sampled_pkl": pkl_s["n_sampled"],
            "n_pass": pkl_s["n_own_equiv_pass"],
            "n_non_equiv_marked_equiv_ok": pkl_s["n_non_equiv_marked_ok"],
            "n_winners_vs_l3_in_sample": pkl_s["winner_vs_l3_count"],
            "n_log_range": extra["hybrid_pkl_n_log_range"],
            "method_breakdown_exact_unitary_vs_aer6probes": extra["hybrid_pkl_own_method_counts"],
            "min_positive_overlap": pkl_s["min_positive_ov"],
            "ref_integrity_qc_ref_matches_corpus_qk": f"{pk['summary']['ref_integrity']['n_qref_matches_corpus_qk']}/{pk['summary']['ref_integrity']['n_checked']}",
        },
        "hybrid_baseline_fresh_reroute": {
            "n_checked": pk["summary"]["baseline_reroute"]["n_checked"],
            "n_per_seed_twoq_exact_match": pk["summary"]["baseline_reroute"]["n_per_seed_exact_match"],
            "n_best5_match": pk["summary"]["baseline_reroute"]["n_best5_match"],
            "n_own_equiv_ok": pk["summary"]["baseline_reroute"]["n_own_equiv_ok"],
        },
        "native_basis_frontends": {
            "archived_jsonl_rows_mechanically_audited": nb["archived_jsonl_mechanical_check"]["n_rows"],
            "archived_jsonl_internal_consistency_errors": sum(v for k, v in nb["archived_jsonl_mechanical_check"].items() if k != "n_rows"),
            "archived_summary_vs_jsonl_mismatches": sum(len(nb["archived_recomputed_full40"][d]["summary_mismatches"]) for d in ("brisbane", "torino")),
            "fresh_rerun_circuits": 20, "fresh_rerun_devices": 2, "fresh_rerun_methods": 4, "fresh_rerun_seeds": 5,
            "fresh_rerun_method_unit_rows": nb["fresh_rerun"]["n_units_method_rows"],
            "fresh_rerun_transpiled_circuits_counted": 800,
            "fresh_rerun_routed_circuits_equiv_checked_best_and_second_seed": 320,
            "seeds_twoq_exact_match_rows": f"{nb['fresh_rerun']['n_seeds_exact_match']}/160",
            "best5_match_rows": f"{nb['fresh_rerun']['n_best5_match']}/160",
            "own_equiv_pass_rows": f"{nb['fresh_rerun']['n_own_equiv_best_and_second_ok']}/160",
            "non_native_2q_residual_gates": nb["fresh_rerun"]["max_other_2q_gate_ops"],
        },
        "phaseopt": {
            "csv_rows_parsed": po["csv_total_rows"],
            "pauli_z_trotter_verified_pairs_recomputed": po["pauli_z_trotter_vs_orig_L3"]["n"],
            "holdout_raw_rows": po["holdout_raw_count"],
            "holdout_strict4_verified_recomputed_from_raw": "PT_port2 vs base_port2 n=16 W/T/L=1/13/2 mean=-0.157%（与报告 -0.16% 一致）",
            "holdout_clean_itt_recomputed_from_raw": itt_ex,
        },
        "negative_controls": {
            "pkl_neg1_append_X_at_fp0_caught": f"{neg_pkl_x}/{pkl_s['n_sampled']}",
            "pkl_neg2_swap_fp0_fp1_caught": f"{neg_pkl_sw}/{pkl_s['n_sampled']}",
            "baseline_reroute_neg_append_X_caught": f"{neg_base}/{pk['summary']['baseline_reroute']['n_checked']}",
            "native_basis_reroute_neg_append_X_caught": f"{neg_nat}/{len(extra['native_basis_extra_neg_controls'])}",
            "total_caught": neg_total, "total_tested": neg_den, "detection_rate": neg_total / neg_den,
        },
    }

    recomputed_stats = {
        "hybrid_holdout_arm_a": {
            "both_pass_core": {
                f"{pm}__vs__{bm}": v
                for pm, bmap in hs["both_pass"].items()
                for bm, v in bmap.items()
                if (pm, bm) in [
                    ("H_full_orchestra_no_bq", "Qiskit_L3"), ("H_full_orchestra_no_bq", "pytket_FPO"), ("H_full_orchestra_no_bq", "tzap_O3"),
                    ("H_bqskit_topo", "Qiskit_L3"), ("H_bqskit_topo", "pytket_FPO"), ("H_bqskit_topo", "tzap_O3"),
                    ("H_murm_topo_sched", "Qiskit_L3"), ("H_murm_topo_sched", "tzap_O3"),
                    ("H_pzx_fpo", "Qiskit_L3"), ("H_full_orchestra_plus_bq", "Qiskit_L3"),
                    ("H_portfolio_nonbq_oracle", "Qiskit_L3"), ("H_portfolio_all_sched_oracle", "Qiskit_L3"),
                ]
            },
            "both_pass_full_table_matches_summary": "45/45 (5 管线 + 4 组合 × 5 基线) 的 n_pairs/W/T/L 与 ours_mean/base_mean/mean_reduction_2q 与 kill_clean_summary.json 误差 <1e-6（0 处不一致）",
            "quality_mean_twoq_on_ok": {m: round(q["mean_twoq_on_ok"], 6) for m, q in hs["quality"].items()},
            "itt_core_examples": {
                "H_full_orchestra_no_bq_vs_pytket_FPO_itt": hs["itt_selected"]["H_full_orchestra_no_bq"]["pytket_FPO"],
            },
        },
        "native_basis_frontends": {
            "archived_full40_recomputed_from_jsonl": {
                d: {
                    "mean_best5": {m: nb["archived_recomputed_full40"][d]["method_stats"][m]["mean_best5"] for m in ("orig", "tzap_o3", "fpo", "tzap_then_fpo")},
                    "mean_mean5": {m: nb["archived_recomputed_full40"][d]["method_stats"][m]["mean_mean5"] for m in ("orig", "tzap_o3", "fpo", "tzap_then_fpo")},
                    "wtl_best5": nb["archived_recomputed_full40"][d]["wtl_best5"],
                }
                for d in ("brisbane", "torino")
            },
            "fresh_rerun_20circ_subset_means_and_wtl": nb["fresh_rerun"]["subset20_recomputed_summary"],
            "claim_direction_reproduced": True,
        },
        "phaseopt": {
            "pauli_z_trotter_PhaseTopo_pure_L3_vs_orig_L3": po["pauli_z_trotter_vs_orig_L3"],
            "pauli_z_trotter_vs_tzap_O3_L3": {k: po["pauli_z_trotter_vs_tzap_O3_L3"][k] for k in ("n", "W_T_L", "mean_rel_reduction_pct", "wilcoxon_p")},
            "overall_main_vs_orig_L3": {k: po["overall_main_vs_orig_L3"][k] for k in ("n", "W_T_L", "mean_rel_reduction_pct", "ci_rep_4000", "wilcoxon_p")},
            "overall_main_vs_tzap_O3_L3": {k: po["overall_main_vs_tzap_O3_L3"][k] for k in ("n", "W_T_L", "mean_rel_reduction_pct", "wilcoxon_p")},
            "qaoa_er_vs_orig_L3": {k: po["by_family_main"]["qaoa_er"]["vs_orig_L3"][k] for k in ("n", "W_T_L", "mean_rel_reduction_pct", "wilcoxon_p")},
            "holdout_clean_itt": itt_ex,
            "summary_json_pauliz_ci_exact": po["summary_json_pauliz_hits"][0][1] if po["summary_json_pauliz_hits"] else None,
            "family_label_origin": "runs/phaseopt/corpus.py:166 `add(\"pauli_z_trotter\", ...)` 在语料生成阶段即按电路生成器家族写入 `family` 字段，与后续 PhaseTopo 优化胜负无关；19/0/3 属按预定义 family 字段的探索性分层分析，报告同时诚实给出主集整体 -1.06%（p=0.68，不显著）和 QAOA 负收益（qaoa_er -14.50%，p=0.0089）。",
            "audit_equiv_soundness": "PhaseTopo_pure_L3 在 pauli_z_trotter 22 行的 audit_equiv_method 全部为 `selfcontained_exact_dyadic_blocks_global_phase`：runs/phaseopt/followup/equiv_helpers.py 用精确 `Fraction` 相位多项式逐块比对 GF(2) 仿射线性映射（rows/offsets）与奇偶掩码相位角（mod 2π），并显式核对块常数项之和 + 电路 global_phase 差 ≡ 0 (mod 2π)——对 H-free {cx,rz} 块是含全局相位的严格数学证明。orig_L3 的 `audit_equiv_ok` 来自 `identity_logical_input_to_qiskit_route_l3`（恒等预通道+信任 Qiskit L3 路由酉保持，属已声明口径；我们对 hybrid 基线的独立重路由 24/24 酉核验通过）。tzap 预通道有 30 行（6 任务×5 种子）被 SV 探针实测为不等价（overlap~0），均被正确标为 included_verified=False 而未计入 verified 胜利。",
        },
    }

    major_caveats = [
        "BQ 子集是预选的最小尺寸切片：run_arm_a_holdout.py:170 `bq_units = sub[:8]` 选的是按 (n, logical_2q, id) 排序后的前 8 个电路（n=4~6、L3 平均 2q=13.81，远低于全 32 电路的 89.90）。预选规则在跑分前固定、非事后按胜负挑选，因此不作弊，但 H_bqskit_topo 的 11/10/0（n=21）只对最小 8 电路成立，外部有效性有限，不应作为全尺寸主证据。",
        "BQ 电路反向 ecr 方向元数据问题：5 行 BQ ibm20 保存电路（H_bqskit_topo 4 行、H_full_orchestra_plus_bq 1 行，均计为胜 L3）含反向 ecr（共 25 个反向门，均落在 heavy-hex 无向耦合边上）。它们经独立酉等价核验全部等价、门数真实；用严格有向 CouplingMap 重编译（opt_level=0 或 1）后 ecr 数完全不变（6,20,18,6,29），仅需局部 1q 门基变换即可修正方向。非 BQ 主对比（H_full_orchestra_no_bq 等）0 行方向违规。归档 topology_edges_ok=True 采用的是无向边口径。",
        "管线内部软墙钟预算导致非严格满 5 种子分支：虽然所有基线严格满 5 种子（对我方偏保守），但报告标题“所有方法固定 k=5 best-of-5”略理想化——例如 H_full_orchestra_no_bq 的 L3_fpo 分支仅 85/96 行跑满 5 种子（11 行因内部预算未启动）；个别行出现 3 或 4 种子（H_pzx_fpo 1/96、H_murm_topo_sched 1/96）。报告 §1.6 脚注已披露该现象，且抛光分支（kak/bqskit）单候选为设计使然。",
        "PhaseTopo 的 +9.05%（19/0/3，p=1.46e-4）是按预定义 family 字段的探索性族分层结果，并非全库确认性结论；主集整体 PhaseTopo_pure_L3 vs orig_L3 为 -1.06%（p=0.677，不显著），vs tzap 为 -6.30%（p=0.949），QAOA（qaoa_er）为 -14.50% 负收益——PHASEOPT_ANALYSIS.md 已如实披露全部负向整体结论与 tzap 未核验子集 n=16 / 对称 ITT n=37（平局按 0% 计）口径。基线 orig_L3 的等价标记采用恒等输入信任 Qiskit L3 路由的约定（`identity_logical_input_to_qiskit_route_l3`），未对每个基线输出做独立酉核验。",
        "原生基前端对比归档中 `equiv_all_ok` 定义为最优种子与次优种子两路通过（非全部 5 种子逐个核验）；best5 指标所用电路本身属于已核验的最优种子。本次对 20 电路×2 拓扑×4 方法的最优与次优种子共 320 个路由电路独立重验全部通过。",
    ]

    out = {
        "overall_rating": "sound_with_caveats",
        "integrity_gate_component_pass": True,
        "fatal_findings": [],
        "major_caveats": major_caveats,
        "checked_samples": checked_samples,
        "recomputed_stats": recomputed_stats,
        "seed_budget_audit": seed_budget,
        "bq_subset_selection_rule": bq_info,
        "summary_for_pi": (
            "判定sound_with_caveats，完整性门通过(true)。自写代码复核，负对照158/158全检出。"
            "(1)hybrid：原始ckpt重算W/T/L与均值同报告零误差(vs L3=20/76/0、vs FPO=13/73/1、vs tzap=13/82/1、BQ=11/10/0)；"
            "340个pkl零unitary残留、门数全符；抽64个pkl(30胜)独立酉核验全过，24个基线重路由种子列表全一致且等价。基线全满5种子，我方分支偶因软墙钟少跑(更保守)，无基线克扣。"
            "BQ系运行前sub[:8]预选的最小尺寸切片(n=4~6)，非事后挑胜负但不可外推；5行BQ含反向ecr(等价与2q数真实，有向重编译后2q数不变)。"
            "(2)原生基：重算20电路×2设备×4方法×5种子，160/160行种子列表逐元素吻合、等价全过，结论复现。"
            "(3)PhaseTopo：CSV重算pauli_z_trotter 19/0/3、+9.048%、p=1.46e-4吻合，family为预设标签，块证明含全局相位严密；报告如实披露整体不显著、QAOA负收益及ITT口径。无伪造或假等价。"
        ),
        "auditor": "rt-opt-post (Independent Optimizer Integrity Red Team, clean context)",
        "checked_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
        "reproduction_scripts_and_commands": {
            "python": "C:\\Users\\Saturn\\Desktop\\Q-research\\.venv\\Scripts\\python.exe (OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1)",
            "scripts_in_dir": [
                "audit_hybrid_stats.py", "audit_pkl_equiv.py", "scan_all_340_pkl.py",
                "audit_native_basis.py", "audit_phaseopt.py", "audit_holdout_raw.py",
                "verify_itt_exact.py", "check_rev_ecr_recompile.py", "final_extra_checks.py",
            ],
            "evidence_jsons_in_dir": [
                "hybrid_stats_recomputed.json", "pkl_equiv_audit.json", "scan_all_340_pkl.json",
                "native_basis_reaudit.json", "phaseopt_reaudit.json", "phaseopt_holdout_raw_recomputed.json",
                "verify_itt_exact_out.json", "final_extra_checks.json",
            ],
        },
    }
    with open(os.path.join(OUT, "opt_integrity_redteam.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("Wrote opt_integrity_redteam.json, len summary_for_pi chars:", len(out["summary_for_pi"]))
    print("Branch detail:", json.dumps(branch_detail, ensure_ascii=False)[:2500])


if __name__ == "__main__":
    main()
