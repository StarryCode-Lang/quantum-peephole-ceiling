# Reproducibility

This repository supports lightweight verification, smoke reproduction, and full experiment reruns. Full reruns may take hours and are not required for routine engineering checks.

## Environment

Recommended Python: 3.12 (data was generated on Python 3.12.12; see `release/release_manifest_2026-11-28.json`).

uv setup (supported path):

```bash
uv venv .venv --python 3.12
uv pip sync requirements-lock.txt
```

`requirements-lock.txt` resolves cleanly with no `--no-deps` workaround:
pennylane is pinned to 0.44.0 because 0.45 requires `numpy>=2.0` while the
tested baseline is `numpy==1.26.4`, and `gast==0.7.0` is pinned explicitly
because pennylane 0.44 imports it without declaring it.

Legacy conda (not the supported path):

```bash
conda env create -f environment.yml
conda activate q-research
```

## Lightweight checks

```bash
python -m pytest tests/ -q
python -m py_compile src/optimisation/base.py src/optimisation/phase2/commutation_rewriter.py scripts/reproduce_all.py
```

Data integrity verification:

```bash
python scripts/reproduce_all.py --verify
```

`--verify` checks every canonical CSV listed in `release/release_manifest_2026-11-28.json` for existence, SHA-256 checksum, and exact row count, then runs per-experiment structural checks (metadata presence, required CSV columns, and source-hash drift warnings). Any missing file, checksum mismatch, or row-count mismatch fails the command with a non-zero exit code.

## v12 bounded rewrite-exposure package

The v12 extension is verified separately from the historical canonical dataset
manifest. From the repository root, run:

```bash
python scripts/verify_v12_readiness_package.py
```

The verifier checks the requirement-to-evidence ledger, source and data hashes,
the E38 exact oracle, the E39 development grid, the E40 prospective input
availability boundary, and the E41 scale/resource panel. The current package
returns `verified` with the disposition `NOT_READY_FOR_PAPER` because E40 has
zero eligible efficacy inputs; this is an evidence boundary, not a failed
verification run.

The v12 protocol artifacts are located at:

- `data/v12/e38_rewrite_exposure_oracle/` — exhaustive finite oracle and
  certificate-contract checks;
- `data/v12/e39_development_grid/` — development-only configuration selection;
- `data/v12/e40_prospective_rewrite_exposure/` — frozen MQT generation,
  classification, and an empty-but-present SQLite checkpoint;
- `data/v12/e41_rewrite_exposure_scale/` — scale/resource results with
  unavailable equivalence explicitly marked;
- `data/v12/v12_requirement_to_evidence_ledger.json` — requirement-to-evidence
  binding; and
- `release/prepaper_v12_archive_restore_audit.json` — isolated restore audit for
  the v12 capsule.

Do not substitute E33/E35 external inputs, sampled fidelity, or E41 resource
outcomes for the missing E40 efficacy population. The implementation scope is
the declared `pair_v1` rule library and dependence models only.

## Cross-engine comparison rule (added 2026-10-24)

**Any comparison between optimizers must fix the gate basis first, and must report the
basis-translation expansion factor.**

This is not stylistic. The project's cost metric is a gate count in the frozen basis
`{h, x, rz, cx}`. Engines that emit a richer native basis cannot be compared to it directly:

| Engine | Native basis | Expansion when forced into `{h,x,rz,cx}` |
|---|---|---|
| Qiskit 2.4.1 | already `{h,x,rz,cx}` when `basis_gates` is passed | **1.00x** |
| pytket 2.18.0 | `{TK1, CX}` | 5.75x |
| BQSKit 1.2.1 | `{U3, CNOT}` | 6.40x |

The expansion is not neutral: projecting a `TK1` or `U3` into `{h,rz}` creates adjacent
same-axis rotations, i.e. exactly the `D = 0` pairs the commutation criterion flags. A
naive "closure applied to the engine output" therefore reports a 58-61% reduction that is
an artefact of the canonicalisation, not a property of the engine
(`docs/review/science_boost/2026-10-24_cross_engine_closure/`).

Rule: compare `canonicalise(engine output)` against `closure(canonicalise(engine output))`,
never `native` against `canonical`, and drop rows whose expansion factor exceeds 1.05 from
any headline aggregate.

## Third-party equivalence oracle (MQT QCEC, added 2026-10-24)

`mqt.qcec` 3.11.0 is usable on this machine, but only after a shim: `mqt/core/__init__.py`
derives its DLL directory from `sysconfig.get_paths()["purelib"]`, which is the *system*
prefix. When the package is installed in the user site that path does not exist and
`os.add_dll_directory` raises `WinError 3`. The fix touches no installed file:

```python
import site, sysconfig
_orig, _user = sysconfig.get_paths, site.getusersitepackages()
sysconfig.get_paths = lambda *a, **k: {**_orig(*a, **k), "purelib": _user}
from mqt.qcec import verify   # 3.11.0
```

`scripts/e59_qcec_oracle.py` carries this shim and reproduces 128/128 closure outputs as
equivalent to their roots (100 `equivalent`, 28 `equivalent_up_to_global_phase`, 0
counterexamples, 5.01 s). Its negative control rejects 13 of 16 perturbed circuits and
returns `no_information` on the other 3, so it must be described as a decisive-but-incomplete
oracle, never as a complete decision procedure.

## Rule-library reporting rule (added 2026-11-04)

**Any number that depends on a rewrite library must be reported with three qualifiers, not
one.** The 2026-11-02 round established the first (`PD-3`, the generator set); the
2026-11-04 round establishes the other two from its own measurements.

| Qualifier | Why it changes the number | Evidence |
|---|---|---|
| **Generator set** | `D` is a function of the (group, generator) pair. Adding `sdg` leaves the 2-qubit order and `D` at 11,520 / 9 but moves the distance distribution (d=5: 2,465 → 2,926; d=8: 706 → 328), and the *price* is a function of that distribution | E88, `PD-3` |
| **Maximal source length, in the scope actually used** | The shipped library's maximal source length is 5, but the certified landscape runs under scope `e44_core_v1`, whose maximal source length is **4** (12 rules of length 2, 32 of length 3, 105 of length 4, 0 of length 5). Quoting "budget 5" against a threshold of 10 mixes two scopes | E90 |
| **Cost-delta profile (reducing-only vs neutral-inclusive)** | The locally irreducible fraction is *not* ordered against the measured price when the search contract admits cost-neutral actions. E87's price at `(m=6, L=5)` is 4.03% while the locally irreducible fraction is 5.26%, which is only possible because `actions_for(..., strictly_reducing=False)` admits `cost_delta = 0` | E91 §2, E75 `actions_for` |

Consequence for prose: "the library is 5 levels short of the threshold" is a statement about
the full 1,474-rule catalogue and the 2-qubit Clifford group; "the certified landscape never
uses a rule longer than 2" is a statement about the frozen panel under `e44_core_v1`. Both are
true and they must not be merged into one sentence.

## Column-semantics rule for `barrier_height` (added 2026-11-11, defect D12)

`data/v16/e45_landscape_integration/classification_complete.csv:barrier_height` carries
**two different quantities under one name**, and the column must not be aggregated across
tiers:

| Tier | Rows | The value is | Verified |
|---|---|---|---|
| `EXACT_ENUMERATED_COMPLETE_BALL` | 35 | `climb = peak − baseline_cost` (0 for every row) | 35/35 |
| `BOUNDED_ABOVE_BY_CERTIFIED_WITNESS` | 34 | `peak`, i.e. the **absolute** cost (equal to `baseline_cost` for every row) | 34/34 |

Cause: `scripts/generate_v16_landscape_integration.py:175` writes the engine's
`barrier_height` (already a height above the start) for the enumerated tier, while `:193`
writes `peak` from `witness_metrics` (an absolute cost) for the witness-bounded tier.

- The correct height above the start is `0` in **both** tiers, so the scientific statement
  "no certified escape rises above its baseline" is unaffected (E101, 69/69).
- A pooled mean, sum or histogram over the raw column adds heights to gate counts and is
  meaningless. Convert first: enumerated rows keep the value; witness-bounded rows subtract
  `baseline_cost`.
- The column is frozen. The fix is a reader-side rule, not a data edit.

## Criterion-selection rule for the span test (added 2026-11-13, defect D13)

`scripts/e56_closure_criterion.py` exposes **two** span criteria and they are not
interchangeable:

| Function | Final adjacent pair | Use |
|---|---|---|
| `exposable_pairs` | **not examined** (`range(size - 2)`) | only to reproduce the sealed E56/E57/E58/E62 packages |
| `exposable_pairs_complete` | examined (`range(size - 1)`) | every new measurement |

D13 is an off-by-one in the review-grade criterion. The frozen landscape is **not**
affected: the engine's own generator (`_iter_pair_candidates`) enumerates
`zip(gates, gates[1:])` and therefore already covers the pair.

Measured blast radius (`scripts/e103_span_law_exact.py`, `scripts/e103b_closure_blast_radius.py`):

- window law: 478 windows / 954 rows change verdict; recall 0.960477 → 0.984585;
- commutation closure: 70,293 → 62,952 (legacy) vs 70,293 → 62,930 (complete),
  i.e. 22 gates over 16 of 128 sources, never worse.

Rules:

1. Any new script that needs the span criterion must import `exposable_pairs_complete`.
2. `exposable_pairs` stays byte-identical; the sealed packages are not rewritten.
3. `tests/test_span_criterion_d13.py` pins the difference; a change that makes the two
   agree is a regression, not a fix.

## Cross-experiment alignment admission gate (added 2026-11-06)

**Every new experiment that re-measures a quantity another package already published must
reproduce at least one of those published numbers from its own code path, and record the
comparison in its `summary.json` self-checks.** This was a recommended convention on
2026-10-22, first implemented by E91 on 2026-11-04 (it reproduced E87's two fragment
denominators, 80,986 / 988,046, from the geodesic G-sequence alone), and is an admission
requirement from 2026-11-06.

- An experiment whose quantity has no published counterpart must say so explicitly in
  `summary.json` (`"alignment": "no published counterpart"`) rather than skip the check
  silently.
- An alignment check that fails blocks the experiment's acceptance: numbers that disagree
  with a published value are a defect (D-register), not a footnote.
- Examples: E91 ↔ E87 denominators; E94 ↔ frozen E91 `rho(m,5)` values; E87 Part A ↔ E78.

## Smoke reproduction

Use the project reproduction entry point for selected experiments or smoke defaults:

```bash
python scripts/reproduce_all.py --tests
python scripts/reproduce_all.py --experiments E10 E11 E12
```

Individual experiment scripts under `experiments/` may expose their own smoke/full flags. Check each script before running full-scale jobs.

## Supporting non-canonical pilots

E31 is reproducible from the repository root but is not part of the release
manifest or canonical totals:

```bash
python experiments/e31_listing_phase2b_interaction.py
python analysis/e31_listing_phase2b_analysis.py
```

Outputs are written to `data/v11/e31_listing_phase2b/`. The pilot reports paired
descriptive contrasts only; it does not establish the full WCL x Phase-2b
factorial interaction.

## Full reproduction

A full rerun should use a clean environment, fixed package versions, and explicit hardware/runtime notes:

```bash
python scripts/reproduce_all.py --tests --figures --verify
```

Full registered experiment reruns are compute-sensitive. `python scripts/reproduce_all.py --all` runs the test suite, every registered experiment in pinned `--mode smoke`, figure generation, and data verification; it is a fast end-to-end check, not a full-data regeneration. For full-scale reruns, invoke the individual experiment scripts directly with `--mode full` (see the `full_experiment_entrypoints` list in `release/release_manifest_2026-11-28.json`). Record CPU, RAM, OS, Python version, Qiskit version, command lines, runtime, and any skipped optional compiler dependencies.

## Effect size reporting

Cliff's delta (non-parametric) and Hedges' g (bias-corrected Cohen's d) are computed for all pairwise optimizer comparisons using the canonical implementations in `analysis/phase1_statistics/effect_size.py`. Three scripts produce the effect-size outputs:

- `analysis/generate_figures.py` — integrates effect sizes into the FDR correction table (`analysis/figures/fdr_correction_results.csv`) and writes E4 pairwise comparisons to `analysis/figures/e4_effect_sizes.csv`. The `_pairwise_effect_sizes` helper computes Cliff's delta and Hedges' g independently (separate try/except blocks) so that a zero-variance failure in Hedges' g does not suppress the Cliff's delta result.
- `analysis/generate_effect_sizes.py` — standalone script that loads E1, E4, E10, E14, E19 and writes the machine-readable `analysis/figures/effect_sizes.csv` plus the formatted `analysis/figures/effect_sizes_summary.md`.
- `analysis/summarize_effect_sizes.py` — extracts the effect-size columns from `fdr_correction_results.csv` into `analysis/figures/effect_sizes_summary.csv`.

Coverage for the primary experiments: E4 (6 pairwise optimizer comparisons), E10 (Phase-1 vs Phase-2a), E11 (max pairwise across circuit families), E14 (16 per-family comparisons against the random baseline).

## Fidelity fallback characterization

For circuits larger than `MAX_EXACT_FIDELITY_QUBITS`, `BaseOptimizer` uses global Haar-random state sampling in `src/optimisation/base.py`. Global sampling is required: independent single-qubit product states can substantially overestimate fidelity for local errors. The calibration harness is `scripts/characterize_fidelity_fallback.py`; its checked-in output is under `docs/verification/`. The fallback remains a Monte Carlo estimate, not an exact certificate, so sample size, seed, confidence interval, and `fidelity_metric` must be reported whenever it is used.

## Numerical commutation fallback

`BaseOptimizer._gates_commute` remains rule-based by default. Numerical commutator checking is opt-in via `enable_numeric_commutation=True` or the per-call `use_numeric_fallback=True` parameter. It is bounded to gates whose combined support is at most two qubits and uses `numpy.allclose(..., atol=commutation_tolerance, rtol=0)`. The default tolerance is `DEFAULT_PRECISION` (`1e-10`).

## Lock files

This repository ships four dependency specification files:

- `requirements-lock.txt` — the canonical dependency lock, generated by **uv 0.13.8** (`uv pip compile --generate-hashes`) on Python 3.12. It pins every transitive dependency with cryptographic hashes and is the authoritative source for reproducible installs.
- `requirements-lock.in` — the lock **recipe**: it includes `requirements.txt` and adds the transitive pins that make the lock resolve on its own (`pennylane==0.44.0`, `pennylane-lightning==0.44.0`, `gast==0.7.0`, `pytest-xdist==3.8.0`). These are deliberately not runtime dependencies of the project.
- `requirements.txt` — the pinned top-level runtime specification. Every package is pinned with `==` to the exact version resolved in `requirements-lock.txt`.
- `environment.yml` — a thin **legacy** conda entry point (Python 3.12); it is not the supported path on this machine.

For maximal reproducibility, install directly from the lock file:

```bash
uv pip sync requirements-lock.txt
```

After changing `requirements.txt` (or the recipe), regenerate the lock with uv on Python 3.12:

```bash
uv pip compile requirements-lock.in --generate-hashes --python .venv/Scripts/python.exe -o requirements-lock.txt
```

The lock resolves **without** `--no-deps`; this was verified by syncing it into a
fresh venv and running the full test suite (`exit 0`). The two transitive pins exist
for that reason: `pennylane==0.44.0` (0.45 requires `numpy>=2.0`; the tested baseline
is 1.26.4) and `gast==0.7.0` (pennylane 0.44 imports `gast` without declaring it).
Both are required only because `tzap==0.8.0` declares `pennylane>=0.40`; the project
itself never imports pennylane.

## Current limitations

- Full experiment reruns are expensive and were not run as part of lightweight engineering verification.
- Optional compiler dependencies such as `pytket` may be platform-sensitive.
- Sampled fidelity remains approximate for circuits above the exact-unitary limit; publication claims requiring exact equivalence must use exact checks or an independently justified scalable certificate.
- Numerical commutation fallback can change optimization opportunities and should be reported separately from rule-based baseline results.
- Historical wave documents may describe experiments as planned or metadata-only; the active status is defined by `data/DATA_CANONICAL.md`, `release/release_manifest_2026-11-28.json`, and `docs/manuscript/claim_evidence_table.csv`.
- `scripts/reproduce_all.py --verify` reports "source file(s) modified since data generation" warnings for 11 experiments (E12–E21 and E25; 10–11 source files each, all under `src/optimisation/`). These stem from legitimate improvements to optimizer/analysis code made after the canonical data was generated, not from data tampering. They have been evaluated and are accepted as-is: the canonical datasets are anchored by the numbers quoted in the manuscript and are intentionally not rerun, so the warnings remain visible in verification output by design.
- The current v12 package is independently verified but not paper-ready: E40's
  frozen panel produced no eligible efficacy inputs, and the full-suite recheck
  retains three inherited metric-15.41 baseline-drift failures. See the v12
  ledger and readiness verdict rather than inferring readiness from the test
  verifier alone.
- Local disposable state is not release evidence: Python caches, virtual
  environments, external baseline source checkouts, generated build trees,
  timestamped logs, and test reports are excluded from release packages. The
  pre-paper restore capsules were retired on 2026-10-11; the files they
  snapshotted remain recoverable from Git history.

## Figure regeneration

All 19 PDF artifacts (18 numbered figures plus the `8b` companion figure, plus summary CSVs) regenerate from a single entry point:

```bash
# From the repo root, inside the pinned environment
conda run -n q-research python analysis/generate_figures.py
```

- Runtime: ~51 s on the reference machine (Windows, Python 3.12). Exit code 0 and the final log section `ALL FIGURES GENERATED` listing `fig01` ... `fig18` plus `fig08b` indicate success.
- Use `conda run -n q-research python ...` or the activated `q-research` environment; do not rely on an unrelated system Python.
- All outputs land in `analysis/figures/` (resolved via `src/config.py`: `PROJECT_ROOT/analysis/figures`; no absolute paths are hard-coded).

### Figure PDFs (19 artifacts: 18 numbered figures plus 8b)

| # | File | Experiment / data | Content |
|---|------|-------------------|---------|
| 1 | `fig01_phase_transition.pdf` | E1 (`data/v2_fixed/e01`) | Mean gate reduction vs circuit depth, bootstrap 95% CI band |
| 2 | `fig02_scaling.pdf` | E3 (`data/v2_fixed/e03`) | Reduction and success rate vs qubit count (2 panels) |
| 3 | `fig03_algorithm_comparison.pdf` | E4 (`data/v2_fixed/e04`) | Optimizer comparison: reduction + runtime (2 panels) |
| 4 | `fig04_phase1_vs_phase2.pdf` | E10 (`data/v5/e10`) | Phase-1 vs Phase-2 grouped bars per family |
| 5 | `fig05_threshold_sensitivity.pdf` | E1/E2/E3/E5 | Success rate vs threshold, log-log |
| 6 | `fig06_fidelity_distribution.pdf` | E1/E2/E3/E5 | Fidelity histograms (2x2 panels) |
| 7 | `fig07_landscape.pdf` | E5 (`data/v2_fixed/e05`) | Perturbation landscape: scatter + boxplot (2 panels) |
| 8 | `fig08_fdr_correction.pdf` | all (p-value collection) | Raw vs BH-adjusted p-values, log scale |
| 8b | `fig08b_real_circuit_optimizer_comparison.pdf` | E11 + E14 | Per-family mean reduction, sorted bars |
| 9 | `fig09_compiler_baseline_comparison.pdf` | E12 (`data/v4/e12`, no-coupling-map) | Qiskit opt levels 0-3 x 15 families; extreme negative bars clipped + annotated |
| 10 | `fig10_structural_ceiling_gap.pdf` | E13 (`data/v4/e13`) | Structural upper bound (proxy) vs observed best reduction |
| 11 | `fig11_extended_benchmark_heatmap.pdf` | E14 (`data/v5/e14`) | 15 families x 3 optimizers heatmap, cividis |
| 12 | `fig12_multi_compiler_comparison.pdf` | E15 (`data/v5/e15`) | Best reduction per family: custom vs Qiskit vs Cirq vs tket |
| 13 | `fig13_window_scaling_curves.pdf` | E16 (`data/v5/e16`) | Window-size saturation curves, color x marker encoding |
| 14 | `fig14_connectivity_ceiling.pdf` | E17 (`data/v5/e17`) | Best reduction per family under linear / grid / heavy-hex |
| 15 | `fig15_qiskit_pass_waterfall.pdf` | `data/v5/qiskit_pass_isolation.csv` + E15 | Per-pass effectiveness per family; full-pipeline reference line |
| 16 | `fig16_qiskit_pass_family_heatmap.pdf` | pass isolation CSV | Pass x family mean-reduction heatmap, cividis |
| 17 | `fig17_qiskit_pass_interaction.pdf` | pass isolation CSV | Pass divergence + co-benefit matrices, cividis / viridis |
| 18 | `fig18_e30_thm1a_validation.pdf` | E30 (`data/v10/e30`) | Corrected Theorem 1(a) empirical mean-vs-theory validation across 27 cells |

### Companion CSVs

| File | Producer |
|------|----------|
| `statistical_summary.csv` | `generate_figures.py` (E1-E5 summary + FDR appendix) |
| `fdr_correction_results.csv` | `generate_figures.py` (BH-FDR with effect sizes) |
| `e4_effect_sizes.csv` | `generate_figures.py` (E4 pairwise Cliff's delta / Hedges' g) |
| `qiskit_pass_analysis_summary.csv` | `generate_figures.py` via the shared helper `qiskit_pass_analysis.save_summary_csv` |

Other CSVs in `analysis/figures/` (`effect_sizes*.csv`, `optimizer_vs_compiler.csv`, `unified_summary.csv`) are produced by `analysis/generate_effect_sizes.py`, `analysis/summarize_effect_sizes.py`, and `analysis/build_baseline_table.py` respectively, not by the figure script.

### Input data dependencies

Resolution rule: for each prefix the latest `_full_` CSV in the directory is used (see `load_latest_csv`). The currently selected files match `data/DATA_CANONICAL.md`:

| Data | Canonical file |
|------|----------------|
| E1-E5 | `data/v2_fixed/e0{1..5}/e0{1..5}_*_full_*.csv` |
| E11 | `data/v4/e11/e11_*_full_*.csv` |
| E12 | `data/v4/e12/e12_compiler_baseline_e12_full_20260626_000134_nocoupling.csv` (fair no-coupling-map mode) |
| E13 | `data/v4/e13/e13_structural_ceiling_e13_full_20260609_043322.csv` |
| E10, E14-E18 | `data/v5/e{10,14,...,18}/e*_*_full_*.csv` |
| Pass isolation | `data/v5/qiskit_pass_isolation.csv` (100 rows, 5 families, 4 passes) |

A fidelity quality filter (`fidelity >= 0.99`) is applied to every loaded experiment before plotting; dropped-row counts are printed to the log.

### Code dependencies

- `src/config.py` — path resolution (`PROJECT_ROOT`, `DATA_ROOT`, `FIGURES_DIR`).
- `analysis/phase1_statistics/` — `multiple_comparison.benjamini_hochberg`, `effect_size.cliffs_delta` / `hedges_g`.
- `analysis/qiskit_pass_analysis.py` — Figures 15-17 reuse its data helpers so both scripts compute identical matrices. The plotting code for Figures 15-17 lives in `generate_figures.py` (canonical figure source); the older plotting functions in `qiskit_pass_analysis.py` still work but use the pre-wave-1 style (SEM error bars in fig15).
- Python packages: numpy, pandas, scipy, matplotlib, seaborn (pinned versions per project environment).

### Figure style conventions (enforced since 2026-07-20)

1. **Error bars**: bootstrap 95% CI of the mean, B = 10,000 resamples, `seed = 42`, matching the manuscript protocol (`bootstrap_ci_errors()`, a vectorized percentile bootstrap statistically equivalent to `phase1_statistics.bootstrap.bootstrap_ci`).
2. **Palette**: Okabe-Ito colorblind-safe palette (Wong, *Nature Methods* 2011), exposed as `CB` / `C_PRIMARY` ... `C_ACCENT` / `CB4` in the script.
3. **Colormaps**: perceptually uniform, colorblind-safe only — `cividis` (fig11, fig16, fig17-left), `viridis` (fig17-right). `RdYlGn`, `husl`, `tab20` are banned; fig13 uses 8 colors x 2 markers redundant encoding.
4. **Math**: axis labels and annotations support LaTeX-style math via mathtext (`mathtext.fontset = dejavusans`).
5. **Typography / embedding**: unified `rcParams` (axes label 11 pt, tick 9 pt, legend 9 pt), and `pdf.fonttype = 42` (TrueType embedding; journals reject Type-3 fonts).
6. **Figure-specific honest-data conventions**: fig09 clips/hatches/annotates QuantumWalk/Grover bars reaching -5,761% (basis-translation overhead); fig10 uses explicit columns `structural_upper_bound_reduction` (proxy) and `observed_best_reduction` (observed).

### Figure verification checklist

1. Run the command above; expect exit 0 and 17 PDFs in the final log block.
2. Confirm timestamps: all `fig*.pdf` share the run time.
3. Spot-render any PDF, e.g. with PyMuPDF (`d[0].get_pixmap(dpi=110)`).
4. Expected log notes: `ConstantInputWarning` for E2 is intentional (zero-variance reduction under LBL; handled honestly, p treated as 1.0).

Overwrites are atomic in practice (the script writes each PDF in one `savefig` call). The pre-regeneration backup `analysis/figures/_bak-20260720/` was removed in the 2026-07-21 cleanup; previous figure versions remain recoverable from git history.
