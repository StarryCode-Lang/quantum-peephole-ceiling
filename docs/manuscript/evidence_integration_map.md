# Evidence Integration Map (Clean Snapshot, 2026-12-23)

This file maps every scientific evidence layer used by the manuscript to its
**current on-disk location** in the compact snapshot, its historical pre-cleanup
path, and its scope boundaries. Machine-readable integrity pins live in
[`../../release/release_manifest.json`](../../release/release_manifest.json)
(35 canonical + 250 supporting/rule/benchmark/summary files = **285 pinned files** under `data/`).

## 1. How to verify this map

```bash
.venv/Scripts/python.exe -m src.cli verify --root .
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile
```

Archive-pointer convention: strings beginning with
`archive:pre-cleanup-2026-12-23/` are **not live file paths**. They name files in
the local git tag `pre-cleanup-2026-12-23` (commit `85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`),
inspectable with:

```bash
git show pre-cleanup-2026-12-23:<path_without_archive_prefix>
```

## 2. The 35 active canonical datasets (96,205 rows)

Two superseded provenance CSVs from the historical 37-entry list are omitted from
the active set (the 80-row `E29_multi_seed_e04` smoke CSV and 4-row `E26-pilot` CSV;
84 rows combined), reducing 96,289 historical rows to **96,205 active rows**. Both
are recoverable in the archive tag. Columns and schemas are documented in
[`../../data/DATA_CANONICAL.md`](../../data/DATA_CANONICAL.md) and
[`../data_dictionary.md`](../data_dictionary.md).

| Experiment | Historical `original_path` (archive tag) | Current file (pinned) | Rows | SHA-256 prefix |
|---|---|---|---:|---|
| `CEILING_REPAIR` | `data/v6/ceiling_repair/lofo_cv_results.csv` | `data/canonical/lofo_cv_results.csv` | 20 | `57065c8776495816…` |
| `E1` | `data/v2_fixed/e01/e01_phase_transition_v2_20260613_132653.csv` | `data/canonical/e01_phase_transition_v2.csv` | 25,000 | `93ae1beedb31c1a1…` |
| `E10` | `data/v5/e10/e10_expanded_phase1_vs_phase2_20260613_131601.csv` | `data/canonical/e10_expanded_phase1_vs_phase2.csv` | 1,905 | `a9ce72a449e87f68…` |
| `E10_PHASE2B_FULL` | `data/v7/e10_phase2b_full/e10_phase2b_full_validation.csv` | `data/canonical/e10_phase2b_full_validation.csv` | 624 | `823d423627a5f25b…` |
| `E10_phase2b` | `data/v6/e10_phase2b/e10_phase2b_validation_20260622_115818.csv` | `data/canonical/e10_phase2b_validation.csv` | 1,017 | `f08909fe82f0619e…` |
| `E10_real_variance` | `data/v6/e10_real_variance/e10_real_variance_20260623_012636.csv` | `data/canonical/e10_real_variance.csv` | 700 | `a55c937214270caa…` |
| `E11` | `data/v4/e11/e11_merged_powered.csv` | `data/canonical/e11_merged_powered.csv` | 519 | `a109435466b755b0…` |
| `E12` | `data/v4/e12/e12_compiler_baseline_e12_full_20260626_000134_nocoupling.csv` | `data/canonical/e12_compiler_baseline_e12_full_nocoupling.csv` | 568 | `e2600196c42ee4df…` |
| `E13` | `data/v4/e13/e13_structural_ceiling_e13_full_20260609_043322.csv` | `data/canonical/e13_structural_ceiling_e13_full.csv` | 56 | `458b679cce7c66c9…` |
| `E14` | `data/v5/e14/e14_extended_benchmark_e14_full_20260611_114726.csv` | `data/canonical/e14_extended_benchmark_e14_full.csv` | 2,130 | `054053dc1b9bf45e…` |
| `E15` | `data/v5/e15/e15_multi_compiler_e15_full_20260611_150934.csv` | `data/canonical/e15_multi_compiler_e15_full.csv` | 994 | `cac61d05c507e4d9…` |
| `E16` | `data/v5/e16/e16_window_scaling_e16_full_20260610_142547.csv` | `data/canonical/e16_window_scaling_e16_full.csv` | 696 | `3bbc5157877e15a0…` |
| `E17` | `data/v5/e17/e17_connectivity_e17_full_20260610_150935.csv` | `data/canonical/e17_connectivity_e17_full.csv` | 755 | `2c8b51554a75da4c…` |
| `E18` | `data/v5/e18/e18_clifford_t_e18_full_20260610_052140.csv` | `data/canonical/e18_clifford_t_e18_full.csv` | 270 | `782bc2131c95705b…` |
| `E19_EXTENDED` | `data/v7/e19_extended/e19_wcl_full_family.csv` | `data/canonical/e19_wcl_full_family.csv` | 960 | `75fa2df7910d5360…` |
| `E2` | `data/v2_fixed/e02/e02_entanglement_density_v2_20260613_130455.csv` | `data/canonical/e02_entanglement_density_v2.csv` | 2,100 | `c4e9aa957ea804af…` |
| `E21` | `data/v6/e21/ceiling_aware_comparison.csv` | `data/canonical/ceiling_aware_comparison.csv` | 1,140 | `2b8da226eacf420e…` |
| `E22` | `data/v7/e22/e22_gate_shuffle_ablation.csv` | `data/canonical/e22_gate_shuffle_ablation.csv` | 2,240 | `d9176d36c1c4adf1…` |
| `E23` | `data/v7/e23/e23_ag_canonical_results.csv` | `data/canonical/e23_ag_canonical_results.csv` | 160 | `769aec189b20dcf6…` |
| `E24` | `data/v7/e24/e24_theorem7_results.csv` | `data/canonical/e24_theorem7_results.csv` | 75 | `e307c35d06ab90ef…` |
| `E25` | `data/v6/e25/e25_industry_benchmarks_e25_industry_proxies_20260711_042550.csv` | `data/canonical/e25_industry_benchmarks_e25_industry_proxies.csv` | 66 | `501dee65d4214b9a…` |
| `E26` | `data/v8/phase2b_full/phase2b_full_validation_v8.csv` | `data/canonical/phase2b_full_validation_v8.csv` | 2,427 | `733885288d73ca73…` |
| `E27_new_families` | `data/v8/e27_new_families/e27_new_families_v8.csv` | `data/canonical/e27_new_families_v8.csv` | 675 | `d056229855326f20…` |
| `E29` | `data/v7/e29/e29_multi_seed_e04_full.csv` | `data/canonical/e29_multi_seed_e04_full.csv` | 800 | `bdccb3102c2f3ee0…` |
| `E3` | `data/v2_fixed/e03/e03_scaling_v2_20260611_224540.csv` | `data/canonical/e03_scaling_v2.csv` | 12,000 | `6eb60b33065abbff…` |
| `E30` | `data/v10/e30/e30_thm1a_wcl_results.csv` | `data/canonical/e30_thm1a_wcl_results.csv` | 13,500 | `6e7d370ca7c97c57…` |
| `E4` | `data/v2_fixed/e04/e04_algorithm_comparison_v2_20260613_132653.csv` | `data/canonical/e04_algorithm_comparison_v2.csv` | 400 | `1dea1d96f4c25874…` |
| `E5` | `data/v2_fixed/e05/e05_landscape_v2_20260613_130355.csv` | `data/canonical/e05_landscape_v2.csv` | 6,000 | `63331defe5a6e610…` |
| `E_listing_sensitivity_v8` | `data/v8/listing_sensitivity/listing_sensitivity_v8.csv` | `data/canonical/listing_sensitivity_v8.csv` | 6,720 | `1b53fb5e9a8aba14…` |
| `HARDWARE_VALIDATION` | `data/v8/hardware_validation/ehw_runs_full_20260720_150931.csv` | `data/canonical/ehw_runs_full.csv` | 288 | `0ace6ff08b995e8d…` |
| `HELDOUT` | `data/v5/new_families_heldout.csv` | `data/canonical/new_families_heldout.csv` | 125 | `096dc75ea2c11c5d…` |
| `ISOLATION` | `data/v5/qiskit_pass_isolation.csv` | `data/canonical/qiskit_pass_isolation.csv` | 100 | `f4f510b20c5730c4…` |
| `MC-E20` | `data/v6/e20/multi_compiler_full.csv` | `data/canonical/multi_compiler_full.csv` | 1,070 | `50f936b01473716f…` |
| `SOTA_BENCHMARK` | `data/v6/sota_benchmark/aggregated/sota_comparison_aggregated.csv` | `data/canonical/sota_comparison_aggregated.csv` | 105 | `bfcaaa47588109fe…` |
| `WCL-E19` | `data/v6/e19/e19_wcl_listing_full_e19_full_20260620_123825.csv` | `data/canonical/e19_wcl_listing_full_e19_full.csv` | 10,000 | `1cd7c18946d51c29…` |

## 3. Non-canonical evidence packages and supporting files

All entries below are SHA-256 pinned in the `files` array of `release/release_manifest.json`:

| Directory / group | Files | Size | Representative files | Role and scope |
|---|---:|---:|---|---|
| `data/benchmarks/development_grid_qasm/instances` | 128 | 990.3 KB | `0001_e39_adder_6_a960e9c7c2f2.qasm`, `0002_e39_adder_8_ca5360735bf6.qasm`, `0003_e39_adder_8_edbcf1375865.qasm`, `0004_e39_cnot_chain_6_47af6617602d.qasm`, `0005_e39_ghz_8_6ee6a73cfbec.qasm` … (+123 more) | 128 development-grid `.qasm` circuits used by v16 E45 full development (subset of historical 328-source pool). |
| `data/benchmarks/mqt_panel` | 5 | 41.2 KB | `census_circuit.csv`, `MANIFEST.json`, `partition.csv`, `rule_usage.csv`, `summary.json` | MQT 30-circuit panel QASM + census; package `MANIFEST.json` hashes independently verified. |
| `data/benchmarks/mqt_panel/instances` | 30 | 124.0 KB | `bv_n4.qasm`, `bv_n8.qasm`, `dj_n4.qasm`, `dj_n8.qasm`, `draper_qft_adder_n4.qasm` … (+25 more) | MQT 30-circuit panel QASM + census; package `MANIFEST.json` hashes independently verified. |
| `data/benchmarks/qasmbench_panel` | 10 | 754.5 KB | `census_circuit.csv`, `effect_law.csv`, `effect_size.csv`, `ladder_summary.csv`, `MANIFEST.json` … (+5 more) | QASMBench 30-circuit panel + `window_ladder.csv` (E105 ladder); package `MANIFEST.json` hashes verified. |
| `data/benchmarks/qasmbench_panel/instances` | 30 | 56.2 KB | `adder_n4.qasm`, `basis_change_n3.qasm`, `basis_trotter_n4.qasm`, `bell_n4.qasm`, `cat_state_n4.qasm` … (+25 more) | QASMBench 30-circuit panel + `window_ladder.csv` (E105 ladder); package `MANIFEST.json` hashes verified. |
| `data/certified_landscape/development_grid` | 4 | 5186.8 KB | `config_summaries.json`, `grid_results.csv`, `protocol.json`, `selection.json` | Directly cited supporting summary table(s). |
| `data/certified_landscape/full_development` | 4 | 293.2 KB | `config_summaries.json`, `grid_results.csv`, `protocol.json`, `selection.json` | v16 E45 full-development summary tables (18 configs; per-instance large certificate streams omitted, archived in tag). |
| `data/certified_landscape/window_landscape` | 3 | 18446.0 KB | `input_summaries.csv`, `protocol.json`, `window_results.csv` | E46 window landscape: 76,236 exact window searches (`window_results.csv` 18.8 MB); `escape_certificates.jsonl` (88 MB) omitted to tag. |
| `data/effect_size` | 7 | 3122.0 KB | `effect_summary.csv`, `MANIFEST.json`, `protocol.json`, `provenance.json`, `receipt.json` … (+2 more) | E107 effect-size law package; reproducible offline with `qreach reproduce`. |
| `data/effect_size/oos` | 8 | 4630.6 KB | `attestation.json`, `comparison.json`, `MANIFEST.json`, `measurements.csv`, `predictions.json` … (+3 more) | E117 out-of-sample effect prediction package (`oos/`). |
| `data/rules` | 2 | 5256.3 KB | `quartz_import_receipt.json`, `quartz_rule_library.json` | Quartz/Nam rule source & frozen import receipt (receipt's internal `data/v13` string is frozen provenance text). |
| `data/rules/quartz_source` | 3 | 225.6 KB | `LICENSE`, `Nam_5_3_complete_ECC_set.json`, `source_metadata.json` | Quartz/Nam rule source & frozen import receipt (receipt's internal `data/v13` string is frozen provenance text). |
| `data/supporting/derived` | 2 | 7.2 KB | `e24_theorem7_summary.csv`, `e29_multi_seed_statistics.csv` | Directly cited supporting summary table(s). |
| `data/supporting/e45_full_development` | 1 | 1.4 KB | `receipt.json` | v16 E45 full-development summary tables (18 configs; per-instance large certificate streams omitted, archived in tag). |
| `data/supporting/phase2b_full` | 5 | 10.3 KB | `bootstrap_ci_v8.csv`, `bv_theory_v8.csv`, `core_question_v8.csv`, `family_summary_v8.csv`, `metadata.json` | Derived summary CSVs and `metadata.json` for E26 (`phase2b_full`) cited by Appendix. |
| `data/supporting/r32_e132` | 8 | 432.4 KB | `control_summary.json`, `DEVIATIONS.md`, `measurements_sem.csv`, `prediction_lock.json`, `protocol.json` … (+3 more) | R32 E132 (C30) core evidence bundle: **all 1,920 semantic ground-truth rows** (`measurements_sem.csv`), both semantic prediction JSONs (`sem_predictions_exact_only.json` locked pre-measurement; `sem_predictions.json` phase-inclusive post-measurement D1), `prediction_lock.json` with the D1 correction note, `DEVIATIONS.md` (also preserves the exact-only CI `[0.927228, 0.952676]`), `summary.json` with stratified point estimates and cluster bootstrap CIs, `protocol.json`, and `control_summary.json`. Together with `data/effect_size/oos/` (E117 frozen ground truth and frozen predictor over the 18,676-window population), **all four panel-weighted C30 point estimates (0.940437, 0.979792, 0.893720, 0.087900) recompute offline to 6 decimal places** — enforced by `tests/test_release_manifest.py::test_r32_c30_pinned_endpoints_recompute_offline`. Only auxiliary run logs, bootstrap resample trajectories, and E134/E135 raw tables remain in the archive tag under `data/v20`. |

### Package-local `MANIFEST.json` consistency

The `rules`/`benchmarks`/`effect_size` subpackages shipped with their own small
`MANIFEST.json` files (different schema from the root release manifest). Independent
verification confirmed **all entries** of those package manifests match their
on-disk SHA-256 hashes with zero missing files:
- `benchmarks/qasmbench_panel/MANIFEST.json` (38 entries)
- `benchmarks/mqt_panel/MANIFEST.json` (34 entries)
- `effect_size/MANIFEST.json` (5 entries)
- `effect_size/oos/MANIFEST.json` (6 entries)

## 4. Manuscript section-to-evidence quick map

| Manuscript section | Primary evidence now in `data/` |
|---|---|
| §3 Listing-Model Sensitivity (E19, E1–E5) | `canonical/` LBL/WCL CSVs (E1–E5, E19); E19-extended CSV in `canonical/` (`e19_extended` origin). |
| §4 Theory–Experiment anchors (E23, E30) | `canonical/` AG-canonical E23 CSV and E30 WCL density CSVs. |
| §6.3–6.4 Trichotomy & Phase-2b (E10, E14–E16, E26) | `canonical/` E10/E14/E15/E16/E26 CSVs + `supporting/phase2b_full/` derived summary CSVs. |
| §6.5 Multi-compiler benchmark (E12, E20, SOTA S1–S5) | `canonical/` E12, E15, MC-E20 (`multi_compiler_full.csv`), and SOTA aggregated CSV. |
| §6.6–6.8 Ceiling-aware, theory cross-check, connectivity (E21, E17, E18) | `canonical/` E21, E17, E18 CSVs. |
| §6.9 Sealed factorial (E31) | `canonical/` E31 28,152-row summary CSV. Per-instance 327 MB `certificates.jsonl` and 60 MB panel JSONs are archived (`archive:pre-cleanup-2026-12-23/data/v11/e31_factorial_pareto/`). |
| §6.10 Independent extensions (E32–E37) | `canonical/` E32–E37 CSVs; individual large per-panel JSON bundles are archived. |
| §6.11 Bounded v12/v13 certificates (E38–E46) | `canonical/` E38–E41 CSVs; `rules/` Quartz rule library + Nam source; `certified_landscape/development_grid/` and `full_development/` summary tables; `certified_landscape/window_landscape/window_results.csv`. **Omitted:** ~330 MB `certificates.jsonl` streams, 88 MB `escape_certificates.jsonl`, and `docs/review/` receipts (all in archive tag; original receipt hashes quoted in the manuscript text remain verifiable against tag blobs). |
| §6.12 Classification-complete integration (v15/v16) | `certified_landscape/full_development/config_summaries.json` and `window_landscape/window_results.csv` back the summary statistics; 328-source QASM pool is partially retained as the 128-circuit development subset in `benchmarks/development_grid_qasm/instances/` (full 328-source union archived in tag). |

## 5. Post-manuscript evidence not integrated into body tables

- **E107 / E117 effect-size packages**: `effect_size/` and `effect_size/oos/`, plus `supporting/` references — scoped in `docs/research/CURRENT_SCIENCE.md` §4.
- **R32 / E132 (C30) semantic-truth audit**: the 1,920-row semantic measurement table, both semantic predictor tables, lock file (with D1 timing audit note), `DEVIATIONS.md`, and full stratified summary JSON are retained and hash-pinned in `data/supporting/r32_e132/` (preserved round notes also in `docs/research/reviews/`). Point estimates are verified offline by pytest from local pinned data; cluster bootstrap CIs are preserved in `summary.json` (`[0.972033, 0.987102]` for D1, `[0.873645, 0.911751]` for frozen predictor, `[0.070057, 0.107068]` for measured-change rate) and in `DEVIATIONS.md` (exact-only CI `[0.927228, 0.952676]`). Other raw `data/v20` experiment tables (E134/E135) and `data/v21` (T-10′ falsification instances) are archived in tag `pre-cleanup-2026-12-23`.
