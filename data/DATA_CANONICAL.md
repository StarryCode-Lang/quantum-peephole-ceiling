# Canonical Data Guide (`data/DATA_CANONICAL.md`)

Last updated: 2026-12-23 (clean-snapshot revision).

## 1. Overview

This directory is the **complete, compact evidence payload** of the clean-snapshot
release (`release_id = q-research-clean-snapshot-2026-12-23`).

- **Files under `data/`**: 285 total
  (35 canonical datasets + 250 supporting,
  rule, benchmark, and summary files), pinned by SHA-256 in
  [`../release/release_manifest.json`](../release/release_manifest.json).
  (This guide itself is documentation and is not listed inside the manifest.)
- **Canonical datasets**: **35 active CSV files / 96,205 data rows**
  (non-header lines). Two historical provenance CSVs that were already marked
  superseded before cleanup are **not** included here: the 80-row `E29_multi_seed_e04`
  smoke run and the 4-row `E26-pilot` run (84 rows combined; historical all-entry
  totals were 37 datasets / 96,289 rows).
- **Byte verification** (works from a fresh clone or `git archive` checkout because
  `.gitattributes` sets `data/** -text`, preventing Git line-ending conversion):

```bash
# Preferred CLI (also installed as `qreach verify` after `pip install -e .`)
.venv/Scripts/python.exe -m src.cli verify --root .

# Thin wrapper with the same result
.venv/Scripts/python.exe scripts/audit_frozen_bytes.py --root .

# Regenerate manifest deterministically or verify it is unchanged
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
```

**Do not edit pinned files in place.** New experiments must write to a new output
directory (for example `runs/<name>/`, which is gitignored, or a new versioned data
directory) and be pinned by a newly generated manifest if intended for release.

## 2. Directory Layout

| Directory | Contents |
|---|---|
| `canonical/` | The 35 active canonical experiment CSVs (clean filenames without run timestamps). |
| `rules/` | Imported Quartz rule library (`quartz_rule_library.json`), import receipt, and upstream Nam/ECC `Nam_5_3_complete_ECC_set.json` + license/metadata under `quartz_source/`. |
| `benchmarks/` | QASMBench panel (30 `.qasm` circuits + `window_ladder.csv` + census/protocol + `MANIFEST.json`), MQT panel (30 `.qasm` circuits + census/protocol + `MANIFEST.json`), and 128 development-grid QASM circuits under `development_grid_qasm/instances/`. |
| `certified_landscape/` | Compact certified-landscape summary tables (`development_grid/` 18 configs, `full_development/` 18 configs, `window_landscape/` `window_results.csv` + input summaries + protocol). |
| `effect_size/` | E107 window effect-size law package (CSV/JSON/summary/protocol/verifier; plus `MANIFEST.json`) and its E117 out-of-sample package under `oos/`. |
| `supporting/` | Derived E26 `phase2b_full` summary tables cited by the appendix, `derived/` summary CSVs (`e24_theorem7_summary.csv`, `e29_multi_seed_statistics.csv`) and E45 `receipt.json`, and `r32_e132/` core C30 evidence (full 1,920-row `measurements_sem.csv`, both semantic prediction JSONs, `prediction_lock.json` with D1 correction, `DEVIATIONS.md`, protocol, control summary, and `summary.json`; enables offline recomputation of all four C30 weighted point estimates jointly with `effect_size/oos/`). |

## 3. The 35 Active Canonical Datasets (96,205 rows)

| Experiment ID | File | Rows | Schema | SHA-256 (prefix) |
|---|---|---:|---|---|
| `CEILING_REPAIR` | [`lofo_cv_results.csv`](canonical\lofo_cv_results.csv) | 20 | results_v6 | `57065c877649…` |
| `E1` | [`e01_phase_transition_v2.csv`](canonical\e01_phase_transition_v2.csv) | 25,000 | legacy_v2_v3 | `93ae1beedb31…` |
| `E10` | [`e10_expanded_phase1_vs_phase2.csv`](canonical\e10_expanded_phase1_vs_phase2.csv) | 1,905 | results_v2 | `a9ce72a449e8…` |
| `E10_PHASE2B_FULL` | [`e10_phase2b_full_validation.csv`](canonical\e10_phase2b_full_validation.csv) | 624 | results_v7 | `823d423627a5…` |
| `E10_phase2b` | [`e10_phase2b_validation.csv`](canonical\e10_phase2b_validation.csv) | 1,017 | results_v6 | `f08909fe82f0…` |
| `E10_real_variance` | [`e10_real_variance.csv`](canonical\e10_real_variance.csv) | 700 | results_v6 | `a55c93721427…` |
| `E11` | [`e11_merged_powered.csv`](canonical\e11_merged_powered.csv) | 519 | results_v1 | `a109435466b7…` |
| `E12` | [`e12_compiler_baseline_e12_full_nocoupling.csv`](canonical\e12_compiler_baseline_e12_full_nocoupling.csv) | 568 | results_v1 | `e2600196c42e…` |
| `E13` | [`e13_structural_ceiling_e13_full.csv`](canonical\e13_structural_ceiling_e13_full.csv) | 56 | results_v1 | `458b679cce7c…` |
| `E14` | [`e14_extended_benchmark_e14_full.csv`](canonical\e14_extended_benchmark_e14_full.csv) | 2,130 | results_v2 | `054053dc1b9b…` |
| `E15` | [`e15_multi_compiler_e15_full.csv`](canonical\e15_multi_compiler_e15_full.csv) | 994 | results_v2 | `cac61d05c507…` |
| `E16` | [`e16_window_scaling_e16_full.csv`](canonical\e16_window_scaling_e16_full.csv) | 696 | results_v2 | `3bbc5157877e…` |
| `E17` | [`e17_connectivity_e17_full.csv`](canonical\e17_connectivity_e17_full.csv) | 755 | results_v2 | `2c8b51554a75…` |
| `E18` | [`e18_clifford_t_e18_full.csv`](canonical\e18_clifford_t_e18_full.csv) | 270 | results_v2 | `782bc2131c95…` |
| `E19_EXTENDED` | [`e19_wcl_full_family.csv`](canonical\e19_wcl_full_family.csv) | 960 | results_v7 | `75fa2df7910d…` |
| `E2` | [`e02_entanglement_density_v2.csv`](canonical\e02_entanglement_density_v2.csv) | 2,100 | legacy_v2_v3 | `c4e9aa957ea8…` |
| `E21` | [`ceiling_aware_comparison.csv`](canonical\ceiling_aware_comparison.csv) | 1,140 | results_v6 | `2b8da226eacf…` |
| `E22` | [`e22_gate_shuffle_ablation.csv`](canonical\e22_gate_shuffle_ablation.csv) | 2,240 | results_v7 | `d9176d36c1c4…` |
| `E23` | [`e23_ag_canonical_results.csv`](canonical\e23_ag_canonical_results.csv) | 160 | results_v7 | `769aec189b20…` |
| `E24` | [`e24_theorem7_results.csv`](canonical\e24_theorem7_results.csv) | 75 | results_v7 | `e307c35d06ab…` |
| `E25` | [`e25_industry_benchmarks_e25_industry_proxies.csv`](canonical\e25_industry_benchmarks_e25_industry_proxies.csv) | 66 | results_v6 | `501dee65d421…` |
| `E26` | [`phase2b_full_validation_v8.csv`](canonical\phase2b_full_validation_v8.csv) | 2,427 | results_v8 | `733885288d73…` |
| `E27_new_families` | [`e27_new_families_v8.csv`](canonical\e27_new_families_v8.csv) | 675 | results_v8 | `d05622985532…` |
| `E29` | [`e29_multi_seed_e04_full.csv`](canonical\e29_multi_seed_e04_full.csv) | 800 | results_v7 | `bdccb3102c2f…` |
| `E3` | [`e03_scaling_v2.csv`](canonical\e03_scaling_v2.csv) | 12,000 | legacy_v2_v3 | `6eb60b33065a…` |
| `E30` | [`e30_thm1a_wcl_results.csv`](canonical\e30_thm1a_wcl_results.csv) | 13,500 | results_v10 | `6e7d370ca7c9…` |
| `E4` | [`e04_algorithm_comparison_v2.csv`](canonical\e04_algorithm_comparison_v2.csv) | 400 | legacy_v2_v3 | `1dea1d96f4c2…` |
| `E5` | [`e05_landscape_v2.csv`](canonical\e05_landscape_v2.csv) | 6,000 | legacy_v2_v3 | `63331defe5a6…` |
| `E_listing_sensitivity_v8` | [`listing_sensitivity_v8.csv`](canonical\listing_sensitivity_v8.csv) | 6,720 | results_v8 | `1b53fb5e9a8a…` |
| `HARDWARE_VALIDATION` | [`ehw_runs_full.csv`](canonical\ehw_runs_full.csv) | 288 | results_v8 | `0ace6ff08b99…` |
| `HELDOUT` | [`new_families_heldout.csv`](canonical\new_families_heldout.csv) | 125 | results_v2 | `096dc75ea2c1…` |
| `ISOLATION` | [`qiskit_pass_isolation.csv`](canonical\qiskit_pass_isolation.csv) | 100 | results_v2 | `f4f510b20c57…` |
| `MC-E20` | [`multi_compiler_full.csv`](canonical\multi_compiler_full.csv) | 1,070 | results_v6 | `50f936b01473…` |
| `SOTA_BENCHMARK` | [`sota_comparison_aggregated.csv`](canonical\sota_comparison_aggregated.csv) | 105 | results_v6 | `bfcaaa475881…` |
| `WCL-E19` | [`e19_wcl_listing_full_e19_full.csv`](canonical\e19_wcl_listing_full_e19_full.csv) | 10,000 | results_v6 | `1cd7c18946d5…` |

Notes:
- Row counts are physical non-header line counts, matching the release manifest and
  pandas row counts (one wide SOTA CSV contains embedded newlines inside quoted
  multi-line fields, which is why naive line-splitting disagrees with CSV parsers
  on that file; all row counts above were cross-checked).
- Schema labels (`v1`–`v8`) follow the historical canonical schema evolution; see
  [`../docs/data_dictionary.md`](../docs/data_dictionary.md) for column meanings and
  [`../docs/manuscript/claim_evidence_table.csv`](../docs/manuscript/claim_evidence_table.csv)
  for claim-to-file mapping.
- Original pre-cleanup paths (including `data/v2_fixed/`, `data/v4/`–`data/v8/`, and
  `data/v10/` locations and timestamped filenames) are recorded in each manifest
  dataset entry's `original_path` field.

## 4. Scope, Provenance Strings, and Known Limitations

1. **Frozen provenance strings inside JSON receipts**: files such as
   `rules/quartz_import_receipt.json` and `certified_landscape/*/protocol.json`
   record historical source paths (for example `data/v13/quartz_source/...` or
   `data/v14/e45_development_grid/...`) *inside their JSON string fields*. Those
   strings are part of the signed historical record and are intentionally **not**
   rewritten. To map them to current disk locations, use `original_path` in
   `release/release_manifest.json` or the mapping table in
   `docs/manuscript/evidence_integration_map.md`.
2. **Omitted bulky artifacts** (recoverable from local git history, tag `pre-cleanup-2026-12-23`,
   commit `85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`):
   - E31 per-instance `certificates.jsonl` and ~60 MB panel JSON snapshots.
   - `certificates.jsonl` streams of ~330 MB each (LFS-tracked before cleanup;
     LFS objects remain in the local `.git/lfs/objects` store) and the 88 MB
     `escape_certificates.jsonl` from `e46_window_landscape`.
   - `prepaper` intermediate outputs (~92 MB) and superseded smoke/pilot CSVs.
   - The full 328-circuit source pool of `data/v13/certified_landscape_full/` is
     **partially** preserved: its 128-circuit development-grid QASM subset is in
     `benchmarks/development_grid_qasm/instances/` and panel census CSVs are in
     `benchmarks/qasmbench_panel/census_circuit.csv`, but the complete v16 328-source
     union directory itself is archived in the tag (manuscript §6.12 cites panel
     counts that remain valid against the pinned summary CSVs).
3. **Engine vs. semantics boundary (`_commutes`)**: the engine in `src/` uses a
   **syntactic** commutation predicate (`_commutes` on `(name, qubits, angle)`).
   That predicate is a strict subset of phase-correct *semantic* commutation
   (demonstrated on `cnot_dihedral` windows in E132/C30 and E134: 239/14,647 pairs
   on the frozen v18 `pair` set and 533/5,059 on `rotation` were syntactically
   rejected although semantically commuting). Consequently, all `EXACT_*` and
   landscape results describe the **frozen rule library + frozen engine**, not
   the full semantic unitary-equivalence action space.
4. **Effect-size law (C26 / E107)**:
   - Reproducible locally by `qreach reproduce --out <dir>` (byte-identical
     aggregation) and `qreach reproduce --from-circuits --sample 8 --out <dir>`
     (re-runs real window searches from QASM circuits).
   - Its "zero overprediction" property is partly **tautological**: the predictor's
     closure enumerates a subset of the exact engine's legal action paths
     (`iter_legal_actions`). The saving-prediction error distribution and
     false-negative escape costs remain non-trivial and are reported in
     `docs/research/CURRENT_SCIENCE.md`.
   - **C26-OOS (0.97992)** holds for the frozen *syntactic* truth only. Under
     *semantic* ground truth on E132 (C30, 1,920 rows), the frozen syntactic
     predictor reaches **0.893720** (95% CI [0.873645, 0.911751], straddling 0.90).
     The preregistered exact-only predictor reaches **0.940437**, and the
     post-measurement D1 predictor reaches **0.979792** (see C30 deviation notes
     in `docs/research/reviews/r32_deviations.md` and `docs/research/CURRENT_SCIENCE.md`).
