# Evidence Integration Map

> **Generated 2026-11-28 from the frozen manifests and receipts.** This is the map
> referenced by `manuscript.md` (§1 evidence paragraph, §6.12, Data Availability).
> It records what each evidence layer contains, how it is hash-bound, and what it
> licenses. It does not replace the layer's own receipt, and it never upgrades a
> claim beyond that receipt's stated boundary.

## 0 How to verify this map

```bash
python scripts/reproduce_all.py --verify
python scripts/audit_frozen_bytes.py --manifest release/release_manifest_2026-11-28.json
python scripts/verify_release_chain_with_dispositions.py
python scripts/verify_v14_readiness_verdict.py
python scripts/verify_v15_readiness_verdict.py
python scripts/verify_v16_readiness_verdict.py
```

## 1 L0 — historical canonical datasets (v2_fixed–v8, v10)

- **37 datasets / 96,289 result rows.**
- Bound by `release/release_manifest_2026-11-28.json` (release id `q-research-10.1.0-audit-fixes`, created `2026-08-06T11:21:30.483562+00:00`, sha256 `abdaf64d159943d96967a983d7516347aa0e2cf682cb58a544b9cfb0ec7caa0a`).
- Schema versions in use: `legacy_v2_v3`, `results_v1`, `results_v10`, `results_v2`, `results_v6`, `results_v7`, `results_v8`.
- The two superseded provenance entries remain in the manifest; active canonical rows are 35 datasets.
- The digests below are from the 2026-11-28 LF snapshot and match the worktree
  byte-for-byte. The 2026-08-06 manifests are superseded and stay byte-unchanged;
  `.gitattributes` fixes `data/**` to LF to prevent recurrence.

| Experiment | File | Rows | Schema | SHA-256 (first 16) |
|---|---|---:|---|---|
| E1 | `data/v2_fixed/e01/e01_phase_transition_v2_20260613_132653.csv` | 25,000 | `legacy_v2_v3` | `93ae1beedb31c1a1` |
| E2 | `data/v2_fixed/e02/e02_entanglement_density_v2_20260613_130455.csv` | 2,100 | `legacy_v2_v3` | `c4e9aa957ea804af` |
| E3 | `data/v2_fixed/e03/e03_scaling_v2_20260611_224540.csv` | 12,000 | `legacy_v2_v3` | `6eb60b33065abbff` |
| E4 | `data/v2_fixed/e04/e04_algorithm_comparison_v2_20260613_132653.csv` | 400 | `legacy_v2_v3` | `1dea1d96f4c25874` |
| E5 | `data/v2_fixed/e05/e05_landscape_v2_20260613_130355.csv` | 6,000 | `legacy_v2_v3` | `63331defe5a6e610` |
| E11 | `data/v4/e11/e11_merged_powered.csv` | 519 | `results_v1` | `a109435466b755b0` |
| E12 | `data/v4/e12/e12_compiler_baseline_e12_full_20260626_000134_nocoupling.csv` | 568 | `results_v1` | `e2600196c42ee4df` |
| E13 | `data/v4/e13/e13_structural_ceiling_e13_full_20260609_043322.csv` | 56 | `results_v1` | `458b679cce7c66c9` |
| HELDOUT | `data/v5/new_families_heldout.csv` | 125 | `results_v2` | `096dc75ea2c11c5d` |
| ISOLATION | `data/v5/qiskit_pass_isolation.csv` | 100 | `results_v2` | `f4f510b20c5730c4` |
| E10 | `data/v5/e10/e10_expanded_phase1_vs_phase2_20260613_131601.csv` | 1,905 | `results_v2` | `a9ce72a449e87f68` |
| E14 | `data/v5/e14/e14_extended_benchmark_e14_full_20260611_114726.csv` | 2,130 | `results_v2` | `054053dc1b9bf45e` |
| E15 | `data/v5/e15/e15_multi_compiler_e15_full_20260611_150934.csv` | 994 | `results_v2` | `cac61d05c507e4d9` |
| E16 | `data/v5/e16/e16_window_scaling_e16_full_20260610_142547.csv` | 696 | `results_v2` | `3bbc5157877e15a0` |
| E17 | `data/v5/e17/e17_connectivity_e17_full_20260610_150935.csv` | 755 | `results_v2` | `2c8b51554a75da4c` |
| E18 | `data/v5/e18/e18_clifford_t_e18_full_20260610_052140.csv` | 270 | `results_v2` | `782bc2131c95705b` |
| CEILING_REPAIR | `data/v6/ceiling_repair/lofo_cv_results.csv` | 20 | `results_v6` | `57065c8776495816` |
| E10_phase2b | `data/v6/e10_phase2b/e10_phase2b_validation_20260622_115818.csv` | 1,017 | `results_v6` | `f08909fe82f0619e` |
| E10_real_variance | `data/v6/e10_real_variance/e10_real_variance_20260623_012636.csv` | 700 | `results_v6` | `a55c937214270caa` |
| WCL-E19 | `data/v6/e19/e19_wcl_listing_full_e19_full_20260620_123825.csv` | 10,000 | `results_v6` | `1cd7c18946d51c29` |
| MC-E20 | `data/v6/e20/multi_compiler_full.csv` | 1,070 | `results_v6` | `50f936b01473716f` |
| E21 | `data/v6/e21/ceiling_aware_comparison.csv` | 1,140 | `results_v6` | `2b8da226eacf420e` |
| E25 | `data/v6/e25/e25_industry_benchmarks_e25_industry_proxies_20260711_042550.csv` | 66 | `results_v6` | `501dee65d4214b9a` |
| E29_multi_seed_e04 | `data/v6/e29_multi_seed_e04/e29_multi_seed_smoke_20260717_121732.csv` | 80 | `results_v6` | `4232b3b9670d9663` |
| SOTA_BENCHMARK | `data/v6/sota_benchmark/aggregated/sota_comparison_aggregated.csv` | 105 | `results_v6` | `bfcaaa47588109fe` |
| E10_PHASE2B_FULL | `data/v7/e10_phase2b_full/e10_phase2b_full_validation.csv` | 624 | `results_v7` | `823d423627a5f25b` |
| E19_EXTENDED | `data/v7/e19_extended/e19_wcl_full_family.csv` | 960 | `results_v7` | `75fa2df7910d5360` |
| E22 | `data/v7/e22/e22_gate_shuffle_ablation.csv` | 2,240 | `results_v7` | `d9176d36c1c4adf1` |
| E23 | `data/v7/e23/e23_ag_canonical_results.csv` | 160 | `results_v7` | `769aec189b20dcf6` |
| E24 | `data/v7/e24/e24_theorem7_results.csv` | 75 | `results_v7` | `e307c35d06ab90ef` |
| E26-pilot | `data/v7/e26/e26_bv_theory_results.csv` | 4 | `results_v7` | `c74e1e6ebd44dd55` |
| E29 | `data/v7/e29/e29_multi_seed_e04_full.csv` | 800 | `results_v7` | `bdccb3102c2f3ee0` |
| E27_new_families | `data/v8/e27_new_families/e27_new_families_v8.csv` | 675 | `results_v8` | `d056229855326f20` |
| HARDWARE_VALIDATION | `data/v8/hardware_validation/ehw_runs_full_20260720_150931.csv` | 288 | `results_v8` | `0ace6ff08b995e8d` |
| E_listing_sensitivity_v8 | `data/v8/listing_sensitivity/listing_sensitivity_v8.csv` | 6,720 | `results_v8` | `1b53fb5e9a8aba14` |
| E26 | `data/v8/phase2b_full/phase2b_full_validation_v8.csv` | 2,427 | `results_v8` | `733885288d73ca73` |
| E30 | `data/v10/e30/e30_thm1a_wcl_results.csv` | 13,500 | `results_v10` | `6e7d370ca7c97c57` |

## 2 L1 — v9 non-canonical rerun evidence

- `data/v9/` contains current-code reruns and reconciliation evidence for E12–E25.
- It is **not** part of the canonical totals and must not be pooled with L0.
- Disposition: `docs/review/wave6/reconciliation_disposition.md`.

## 3 L2 — v11 sealed extensions (E31–E37)

- **34,545 `data/v11/` paths** are bound by `release/prepaper_release_manifest_2026-11-28.json` (sha256 `883e466bd81c51f56917b4b877ba5cdf500197d7c303e583aecbc398670bde45`).
- Each package carries its own `summary.json` / audit record; the counts in those files are authoritative.
- Directories whose name contains `preflight_invalid` are **fail-closed controls**, not results.

| Package | Primary record | Role |
|---|---|---|
| `e31_factorial_pareto` | `data/v11/e31_factorial_pareto/` | sealed full factorial; listing model as a first-class factor |
| `e31_listing_phase2b` | `data/v11/e31_listing_phase2b/e31_analysis_summary.json` | listing × Phase-2b interaction |
| `e32_telemetry` | `data/v11/e32_telemetry/summary.json` | telemetry panel |
| `e33_real_scale` | `data/v11/e33_real_scale/summary.json` | real-scale panel |
| `e34_mqt_cross_abstraction` | `data/v11/e34_mqt_cross_abstraction/summary.json` | MQT cross-abstraction |
| `e35_benchpress_stress` | `data/v11/e35_benchpress_stress/summary.json` | stress panel |
| `e36_pyzx_third_artifact` | `data/v11/e36_pyzx_third_artifact/summary.json` | third independent artifact |
| `e37_energy_cost_telemetry` | `data/v11/e37_energy_cost_telemetry/summary.json` | energy/cost telemetry |
| `compiler_version_sensitivity` | `data/v11/compiler_version_sensitivity/compiler_version_sensitivity_audit.json` | compiler-version sensitivity |

## 4 L3 — v12–v16 certified-landscape packages

Every package below has a `receipt.json`; the receipt's `status` is reproduced verbatim.
A later version never rewrites an earlier package: v14/v15 remain the frozen pre-fix record.

| Package | Receipt | Status | Receipt SHA-256 |
|---|---|---|---|
| `v12/e38_rewrite_exposure_oracle` | `data/v12/e38_rewrite_exposure_oracle/receipt.json` | `(no status field)` | `6b83911def88b0f79defad4185d369b646fa412efb42048d149fd4d88e6d6ed6` |
| `v12/e38_rewrite_exposure_oracle_preflight` | `data/v12/e38_rewrite_exposure_oracle_preflight/receipt.json` | `(no status field)` | `923561705f82a8ca86291a8f1864de2bc20772f4682d9ffae658173425919a15` |
| `v12/e39_development_grid` | `data/v12/e39_development_grid/receipt.json` | `verified_development_grid` | `32f2e69db06ecf61b33039c8e2440d31485466283048511d769dbb219839e265` |
| `v12/e40_prospective_rewrite_exposure` | `data/v12/e40_prospective_rewrite_exposure/receipt.json` | `FORMAL_COMPLETE` | `dfa13e2c83da9cd711bb86f0fb5c49dafea9ec5d957510d5e0d560926d0af474` |
| `v12/e41_rewrite_exposure_scale` | `data/v12/e41_rewrite_exposure_scale/receipt.json` | `FORMAL_WITH_RESOURCE_OR_ERROR_OUTCOMES` | `4fe6b4ff996ddfa71b816f9a8cf5b6b1531d2a13a1eeb7ae2a842b8a61014603` |
| `v13/e43_quartz_rule_import` | `data/v13/e43_quartz_rule_import/generation_a/receipt.json` | `PASS_STAGE_S2_E43` | `7903952ead7824f039b3adfd688adf4664359be4ce72da3c69fab519ba55bb5a` |
| `v13/e43_quartz_rule_import` | `data/v13/e43_quartz_rule_import/generation_b/receipt.json` | `PASS_STAGE_S2_E43` | `7903952ead7824f039b3adfd688adf4664359be4ce72da3c69fab519ba55bb5a` |
| `v13/e44_certified_landscape_oracle` | `data/v13/e44_certified_landscape_oracle/receipt.json` | `PASS_STAGE_S4_E44` | `c9b667b105b1a96e937353de715fabe36ff3ce3c51cd937ad4c9d381affbc7fa` |
| `v13/e45_development_grid` | `data/v13/e45_development_grid/receipt.json` | `SCREENING_COMPLETE_SELECTION_PENDING_FULL_DEVELOPMENT` | `4f5b288c11c3d8acd4df61cac22d3ef5fc493f2d85accca753fbf0b6db4c6550` |
| `v14/e45_development_grid` | `data/v14/e45_development_grid/receipt.json` | `SCREENING_COMPLETE_SELECTION_PENDING_FULL_DEVELOPMENT` | `073787aeebea3f31905e884faf17fdea1f1251e2b2f8aabeaea5128fd0502926` |
| `v14/e45_full_development` | `data/v14/e45_full_development/receipt.json` | `DEVELOPMENT_COMPLETE_WITH_RESOURCE_BOUNDARY` | `4df5a050e3acd048571c7b3516bb8bb32433b091010d47183f54129f17f6a0ae` |
| `v14/e45_idastar_escape` | `data/v14/e45_idastar_escape/receipt.json` | `COMPLETE` | `91c489a387dc6f2c541aa5a6cd6244ab7b54f34553e399ce52c3f890bf0d8e17` |
| `v15/e45_landscape_integration` | `data/v15/e45_landscape_integration/receipt.json` | `CLASSIFICATION_COMPLETE` | `5a2d67d48fc9f8395b2af46b5f9aca4af05e029a7563423cc84ac7c0be55f5bd` |
| `v15/e46_window_landscape` | `data/v15/e46_window_landscape/receipt.json` | `PANEL_COMPLETE` | `865d4babe29d305bafc92c6ea781cbed500525ce91e35141b8204bd7ce433793` |
| `v16/e45_full_development` | `data/v16/e45_full_development/receipt.json` | `DEVELOPMENT_COMPLETE_WITH_RESOURCE_BOUNDARY` | `87f5711c3374dbea033747a4851457bb7f2980b2b15b1bc3d544779aff43cbf8` |
| `v16/e45_idastar_escape` | `data/v16/e45_idastar_escape/receipt.json` | `COMPLETE_WITH_RESOURCE_BOUNDARY` | `fe86d6d8f7c6003308bf58ed6a841b0a9931b861efe6fd14f1630726e69a030d` |
| `v16/e45_landscape_integration` | `data/v16/e45_landscape_integration/receipt.json` | `CLASSIFICATION_COMPLETE_WITH_RESOURCE_BOUNDARY` | `4b26102b5fcd48ed40855a980ee17fab1d40f65afa48bf9817e066b03c7118ff` |
| `v16/e46_window_landscape` | `data/v16/e46_window_landscape/receipt.json` | `PANEL_COMPLETE` | `a6409dab04e1073fe9f5e689512d06ba84b1f417a5e14db7c6f02e219c060de0` |

| Version | Verdict file | Verdict | As of |
|---|---|---|---|
| V12 | `release/prepaper_v12_readiness_verdict.json` | `NOT_READY_FOR_PAPER` | — |
| V14 | `release/v14_readiness_verdict.json` | `NOT_READY_FOR_PAPER` | 2026-09-08 |
| V15 | `release/v15_readiness_verdict.json` | `NOT_READY_FOR_PAPER` | 2026-10-11 |
| V16 | `release/v16_readiness_verdict.json` | `NOT_READY_FOR_PAPER` | 2026-10-25 |

**Current authority**: `release/v16_readiness_verdict.json`. The v14/v15 verdicts are
historical and remain hash-unchanged; quoting a v15 count as current is a boundary
violation because the v16 engine repair changed 93/34/1 exactness bookkeeping.

## 5 Admissible claim boundaries

- **Horizon-relative and library-relative.** `best_cost_at_h3` is the exact best cost
  reachable within `h = 3` under rule scope `e44_core_v1`; it is not an unconstrained
  optimum and not a gate-count optimality claim.
- **Three certificate tiers.** v16: 93 enumerated exact + 34 witness-bounded +
  1 resource-bounded (127 classified + 1 resource tier). The 34 bounded cells must
  not be reported as enumerated.
- **Window profiles are window-local.** E46's 76,236 windows / 39,572 escapes are
  window-local by construction, and the escape rate must be read per stratum
  (23 greedy roots / 481 w16 windows vs 50 raw roots / 18,274 windows).
- **Library-relative completeness.** The shipped library's maximum source length is
  5 against a panel threshold of 10, so completeness claims are bounded by `T-9`/`PD-1`.
- **External gates.** `external_cold_start`, `real_qpu`, and `release_authority` remain
  OPEN in `release/v16_readiness_verdict.json`; no hardware result is claimed.

## 6 What this map does not license

- Pooling L0 canonical rows with v9 reruns, v11 extensions, or v12–v16 certificate panels.
- Reporting a witness-bounded best cost as an enumerated exact value.
- Treating window-local escape rates as whole-listing properties.
- Claiming paper readiness: the current verdict is `NOT_READY_FOR_PAPER`.

