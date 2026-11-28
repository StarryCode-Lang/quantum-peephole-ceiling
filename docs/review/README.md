# docs/review — 索引

本目录是**审计与评审留痕**：每一份文件对应一次可追溯的判断（或一次被推翻的判断）。
文件按日期或实验号命名，**不覆盖、不改写**；结论被推翻时在新文件里写明推翻关系。

共 67 项（2026-11-06 盘点）。`science_boost/` 是独立的多轮扫描子目录
（2026-10-16 起，轮次编年与一句话结论见其 `README.md`，每轮新增的文件不再逐条入本表）。

## 文件清单

| 文件 | 类型 | 首行标题 / 用途 |
|---|---|---|
| `2026-11-28_runtime_audit.md` | md | 运行时间审计：平台上限未公开；e103 2.68x、pytest 2.19x；3x 的可行边界 |
| `2026-11-28_metric_registry_refresh.md` | md | D15（9 条证据哈希过期，外科式刷新）+ D16（122 个 EOL 差异不再误报未登记漂移） |
| `2026-11-28_lf_manifest_repin.md` | md | LF 快照重钉：新 release/prepaper manifest，旧文件字节不变；链校验 35,043/35,043 MATCH |
| `2026-11-28_dependency_lock.md` | md | 依赖锁根治：`requirements-lock.in` 钉 pennylane 0.44 + gast，去掉 `--no-deps`；顺带修好 tzap 死适配器 |
| `2026-11-28_workspace_hygiene.md` | md | 工作区清理：删 757 MB 一次性环境与隔离区（含 21 文件哈希台账），`data/` 零改动；新增卫生审计脚本 |
| `cleanup_2026-10-24.md` | md | 2026-10-24 cleanup record: what was deleted, what was restored, and why `data/` was not touched |
| `qiskit_l3_monotonicity_issue_2026-10-24.md` | md | Qiskit L3 non-monotonicity — historical record; **closed 2026-10-25**: fixed in 2.6.1 per E63 |
| `e31_contrast_expansion_limitation_2026-08-24.md` | md | E31 factorial contrast-expansion limitation (2026-08-24) |
| `e31_factorial_pareto_protocol_2026-08-11.md` | md | E31 full-factorial and equal-budget Pareto frozen protocol |
| `e31_family_inference_correction_2026-08-26.md` | md | E31 post-hoc family-inference correction |
| `e31_host_environment_limitation_2026-08-24.md` | md | E31 host-environment limitation and temporal sensitivity plan (2026-08-24) |
| `e31_pareto_aggregation_limitation_2026-08-24.md` | md | E31 Pareto aggregation limitation and sensitivity contract (2026-08-24) |
| `e31_preanalysis_method_erratum_2026-08-24.md` | md | E31 pre-analysis method erratum (2026-08-24) |
| `e31_semantic_replay_protocol_2026-08-26.md` | md | E31 post-hoc deterministic semantic replay protocol |
| `e31_transitive_source_provenance_limitation_2026-08-24.md` | md | E31 transitive-source provenance limitation |
| `e32_telemetry_verifier_erratum_2026-08-31.md` | md | E32 telemetry verifier erratum (2026-08-31) |
| `heldout_v2_protocol_2026-08-11.md` | md | Held-out v2 sealed-input protocol |
| `data_version_semantics_2026-10-26.md` | md | v12–v16 data-version semantics, moved out of `data/DATA_CANONICAL.md` so the bound file keeps its pinned hash |
| `science_boost/2026-10-26_innovation_scan.md` | md | Round 15: D3 window-denominator defect, E69 design-based inference, literature redirection |
| `science_boost/2026-10-27_innovation_scan.md` | md | Round 17: decidability frontier (E72, 0 false positives in 76,236 windows), rule-library completeness price (E73, 30.25%), main-journal gate re-routed |
| `certificate_failure_mode_map_2026-10-28.md` | md | Round 18: nine silent-failure mechanisms (M1–M9) each pinned to a fail-closed certificate field, with the experiment that caught each one |
| `manuscript_correction_patch_2026-10-22.md` | md | Manuscript correction patch — 2026-10-22 |
| `metric_audit_ledger_2026-08-11.csv` | csv | 数据/清单文件 |
| `metric_audit_ledger_2026-08-24.csv` | csv | 数据/清单文件 |
| `metric_audit_resolution_2026-08-11.md` | md | Q-research 592-item metric audit and resolution record (2026-08-11) |
| `metric_audit_resolution_2026-08-24.md` | md | Q-research 592-item metric evidence ledger v2 |
| `metric_audit_summary_2026-08-24.json` | json | 数据/清单文件 |
| `metric_catalog_2026-08-11.md` | md | 一、最重要的总仪表盘 |
| `metric_evidence_registry_2026-08-26.json` | json | 数据/清单文件 |
| `metric_registry_fragments` | dir | 目录（含多文件证据包） |
| `prepaper_arxiv_publication_version_audit_2026-08-30.md` | md | arXiv-to-publication comparator version audit (2026-08-30) |
| `prepaper_external_artifact_disposition_2026-08-10.md` | md | External optimizer artifact disposition (pre-paper) |
| `prepaper_figure_visual_audit_2026-08-10.md` | md | Pre-paper figure visual audit (2026-08-10) |
| `prepaper_final_audit_2026-08-10.md` | md | Q-research final pre-paper audit (2026-08-10) |
| `prepaper_finalization_commands_2026-08-10.md` | md | Pre-paper finalization command ledger |
| `prepaper_forward_negative_citation_audit_2026-08-24.md` | md | Forward and negative citation audit (2026-08-24) |
| `prepaper_guoq_bqskit_pilot_2026-08-11.md` | md | GUOQ+BQSKit bounded pilot (2026-08-11) |
| `prepaper_guoq_go_no_go_2026-08-11.md` | md | GUOQ third-artifact go/no-go record (2026-08-11) |
| `prepaper_hardware_validation_2026-08-11.md` | md | Pre-paper noise-aware hardware-surrogate validation (2026-08-11) |
| `prepaper_novelty_matrix_2026-08-10.md` | md | Pre-paper novelty and comparator matrix (frozen audit packet) |
| `prepaper_novelty_refresh_2026-08-24.md` | md | Pre-paper novelty refresh (2026-08-24) |
| `prepaper_protocol_2026-08-09.md` | md | Q-research 论文前确认性研究协议（冻结版） |
| `prepaper_scholar_eval_gate_2026-08-10.md` | md | Pre-paper ScholarEval Gate (top-tier standard) |
| `project_audit_2026-08-09.md` | md | Q-research 全项目科研审计（2026-08-09） |
| `publication_readiness_2026-08.md` | md | Publication Readiness Audit: Quantum Peephole Ceiling |
| `release_chain_verification_2026-10-22.json` | json | 数据/清单文件 |
| `release_drift_disposition_2026-10-18.md` | md | Release-chain drift disposition — `metric_audit_ledger_2026-08-24.csv` |
| `release_drift_register.json` | json | 数据/清单文件 |
| `residual_issue_disposition_2026-08-07.md` | md | Residual Issue Disposition |
| `science_boost` | dir | 目录（含多文件证据包） |
| `v12_execution_state.json` | json | 数据/清单文件 |
| `v12_novelty_comparison_matrix.md` | md | v12 novelty red-team comparison |
| `v12_stage0_baseline_receipt.json` | json | 数据/清单文件 |
| `v12_stage1_novelty_receipt.json` | json | 数据/清单文件 |
| `v13_execution_state.json` | json | 数据/清单文件 |
| `v13_method_contract_draft.md` | md | v13 Certified Rewrite Landscape: method contract draft |
| `v13_novelty_comparison_matrix.md` | md | v13 novelty red-team comparison |
| `v13_requirement_evidence_ledger.csv` | csv | 数据/清单文件 |
| `v13_s0_baseline_receipt.json` | json | 数据/清单文件 |
| `v13_stage1_novelty_receipt.json` | json | 数据/清单文件 |
| `v13_stage2_quartz_import_receipt.json` | json | 数据/清单文件 |
| `v13_stage3_theory_receipt.json` | json | 数据/清单文件 |
| `v13_stage4_e44_receipt.json` | json | 数据/清单文件 |
| `v13_stage5_e45_receipt.json` | json | 数据/清单文件 |
| `v14_e45_exact_development_2026-09-08.md` | md | v14 E45 exact development (2026-09-08) |
| `v14_e45_resource_profile_2026-09-07.md` | md | v14 E45 resource profile (B0) |
| `v14_execution_status_2026-09-07.md` | md | v14 execution status — 2026-09-07 |
| `v15_cleanup_2026-10-11.md` | md | v15 repository cleanup record — 2026-10-11 |
| `wave1` | dir | 目录（含多文件证据包） |
| `wave4` | dir | 目录（含多文件证据包） |
| `wave5` | dir | 目录（含多文件证据包） |
| `wave6` | dir | 目录（含多文件证据包） |

## 阅读顺序

1. 想知道项目当前状态 → `../PROJECT_STATUS.md`。
2. 想知道某个数字的来历 → 本目录按日期回溯；2026-10-23 之前请读 `science_boost/README.md` 的轮次编年（原始叙述已归档到 git）。
3. 想知道某个结论是否还成立 → `science_boost/README.md` 的「当前主线」段。
