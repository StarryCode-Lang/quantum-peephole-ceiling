# Quantum Peephole Ceiling

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Evidence: verified](https://img.shields.io/badge/evidence-receipt--verified-2E7D32.svg)](docs/PROJECT_STATUS.md)

Quantum Peephole Ceiling studies when a quantum circuit optimizer can see and
apply local rewrites, and when the circuit representation hides those
opportunities. The repository combines executable optimizers, controlled
experiments, frozen datasets, replayable certificates, and independent
verification scripts.

![v14 certified landscape overview](docs/assets/v14-overview.png)

The v14 result was a large engineering improvement over v13: all 18 screening
configurations pass the declared 5% resource threshold, compared with 0 of 18
in v13. Its selected exact finite-horizon run certified 93 of 128 inputs and
left 35 resource-truncated, while a complementary IDA* panel classified all
128 inputs as 63 exact escapes and 65 exact local optima.

The current v16 result closes the classification bookkeeping without rerunning
any frozen search: 93 sources carry exact best-cost quantities, 34 are
witness-bounded and 1 is resource-bounded (127 classified plus one resource
tier). The E46 window-landscape panel adds a position-resolved certified
profile over the same fixed panel: 76,236 window searches with zero
truncations and 39,572 certified escapes. The panel is **two strata and the
rates must be read per stratum**: on the 23 greedy fixed-point roots that have
16-gate windows, 39.71 percent of 481 windows hide a certified escape of depth
at least two, with zero depth-one escapes; on the 50 roots whose normalised
listing exceeds the baseline gate budget, 57.81 percent of 18,274 windows
escape but 97.9 percent of those escapes are depth one. A search-free span
criterion (E72, 2026-10-27) predicts every one of these 76,236 outcomes with
zero false positives and an exact first-escape depth on 99.995 percent of
them; the residual is a rule-library content class, and after Holm-Bonferroni
control (E77, 2026-10-28) it is **family-specific, not structure-generic** —
on greedy fixed points IQP and Oracle windows carry significantly more of it
and RandomClifford/UCCSD significantly less. The price of that incompleteness
is thresholded, not diffuse (E75, 2026-10-28): on enumerable Clifford
fragments, length-2 rules buy exactly 0.00 percent, and the gap collapses
30.25% → 9.12% → 0.00% as the maximal pattern length grows 2 → 3 → 4, with
the 1-qubit Clifford threshold at `L* = 4` against listing length `m = 8`
(`docs/theory/decidability_frontier_2026-10-28.md`, Theorems 5-6).

## What the project does

```mermaid
flowchart LR
    A[Circuit families] --> B[Listing model]
    B --> C[Frozen rewrite library]
    C --> D[Bounded or exact search]
    D --> E[Replayable certificate]
    E --> F[Receipt and verifier]
    F --> G[Bounded scientific claim]
```

The project has three connected research layers:

- **Representation sensitivity:** layer-by-layer and wire-consecutive listings
  expose different local action spaces for the same circuits.
- **Optimizer boundaries:** prototype and production compilers are compared
  across circuit families, rewrite models, and resource budgets.
- **Certified search:** v12-v15 add frozen rule libraries, exact or explicitly
  incomplete search, certificate replay, classification-complete landscape
  integration, and fail-closed readiness verdicts.

## Evidence snapshot

| Evidence layer | Result | Current boundary |
|---|---|---|
| E1-E30 canonical benchmark | 96,205 active rows across 35 datasets | Historical release is hash-pinned |
| E31-E37 extensions | Sealed factorial, telemetry, scale, external and cost panels | Reported separately from canonical totals |
| v13 E45 | 0/18 screening configurations eligible | Closed as a recorded resource failure |
| v14 E45 screening | 18/18 eligible; 13,824 rows; 0 semantic failures | Screening optimization complete |
| v14 exact finite horizon | 93 exact; 35 resource-truncated | Enumerated quantities remain bounded for 35 cells |
| v14 IDA* escape depth | 63 exact escapes; 65 exact local optima | Complete for the declared 128-input panel |
| v15 landscape integration | 128/128 classified; 94 exact `best_cost_at_h3`; 34 witness-bounded | Zero unclassified cells; zero replay failures |
| v16 landscape integration | 93 exact `best_cost_at_h3`; 34 witness-bounded; 1 resource-bounded | 127 classified + 1 resource tier (engine repair re-pin) |
| v16 E46 window landscape | 76,236 windows; 39,572 certified escapes; 0 truncations | Two strata: 39.71% (23 greedy roots, 481 w16 windows) vs 57.81% (50 raw roots, 18,274 windows) |
| E75 completeness price | 30.25% → 9.12% → 0.00% as maximal pattern length grows 2 → 3 → 4; 1-qubit Clifford threshold `L* = 4` | Fragment-level only (enumerable optima); width ≥ 3 unmeasured |
| E77 family residual | Holm-controlled residual is family-specific (IQP/Oracle high; RandomClifford/UCCSD low) | Blanket "structured families" claim withdrawn |
| E82 diameter bound (`T-9`) | The completeness threshold is `L*(m) <= min(m, D+1)` for a fragment of Cayley diameter `D`; the one-qubit fragment attains it (`D = 4` → `L* = 5`) | Fragment-level and **capped at fixed `n`**. E82's two-qubit `D = 7` was measured on a 1,152-element subgroup; see the E84 row |
| E84 panel diameter (`PD-1`, `PD-2`) | On the project's own basis `{h,x,rz,cx}` the 2-qubit Clifford group has order **11,520** and Cayley diameter **9**, so the threshold is **10**; `D` is a function of the gate set (adding `s` grows the group 1,152 → 11,520 and moves `D` 7 → 9; removing the reverse CX moves `D` 9 → 11) | The shipped 1,488-rule library has maximum source length **5**, **5 levels** below the threshold — and `LF-1` makes the resulting price strictly positive at `m = 10`, not merely "likely" |
| E86 threshold scaling (`LF-C1`) | A library of maximum source length `L` reaches only words of length `<= L`, so completeness forces `sum_{k<=L} g(n)^k >= |C_n|` with `g(n) = n^2+3n`; hence `L*(n) = Omega(n^2 / log n)` and `L_min(3) = 7 > 5` | The ladder is bounded at fixed `n` and **unbounded in `n`**; the counting bound is a lower bound, not an equality (it gives 5 at `n=2` against a measured 10) |

`best_cost_at_h3` is the exact best cost reachable within the declared horizon
`h = 3` under rule scope `e44_core_v1`; it is **not** an unconstrained optimum.
A search-free commutation closure reaches a strictly lower cost on 60/128 of the
same sources (see `docs/theory/exposability_criterion_2026-10-23.md`), and
98.2% of that extra reduction is single-qubit gate merging (see
`docs/review/science_boost/2026-10-24_innovation_scan.md`).

### Round 28 (2026-12-01): tier T4

- **Effect-size law (G-T4-3)**: `docs/review/science_boost/2026-12-01_w2_main/`
  and `data/v18/e107_effect_size_law/` — 17,893 windows / 35,745 scored,
  neutral-prefix closure exact **99.267%**, MAE **0.00772**, zero
  over-predictions. It is a certified lower bound, tight on 99.267%.
- **Artifact (G-T4-5)**: clean venv `pip install .` then `qreach verify`
  exits 0 (35,042 MATCH + one declared `pyproject.toml` drift, D21).
- **Reproduction (G-T4-6, equivalence)**: two independent runs 5/5
  byte-identical; a stdlib-only third-party recompute matches every headline
  number. A second physical machine and an independent team remain absent.
- **Theory correction**: `T-10`'s L>=3 formula `1 + sum g_k` is refuted by
  191/201 exact instances; `T-10'` (`1 + sum g_k * min(k, L-k)`) is proved and
  reduces to `EX-1` at L=2. See `docs/theory/THEOREM_REGISTRY.md`.
- Tier ledger: T3 -> T4 with the G-T4-6 equivalence caveat; T5 is not claimed.

The repository is engineering-verified but the v16 scientific verdict remains
`NOT_READY_FOR_PAPER` because enumerated landscape quantities for 34 long-listing
cells and external execution gates have not been established. Paper writing and
GitHub Actions are outside the current project scope.

`best_cost_at_h3` is horizon-relative *and* library-relative, and the second
qualifier now has a theorem behind it: a fixed-length rewrite library cannot be
complete beyond the fragment's Cayley diameter (`T-9`,
`docs/theory/diameter_bound_2026-10-30.md`).

## Quick start

Python 3.12 is required (uv-managed).

```bash
uv venv .venv --python 3.12
uv pip sync requirements-lock.txt
python -m pytest tests/ -q
```

Verify the frozen data and current v14/v15 evidence without rerunning the full
experiment suite:

```bash
python scripts/reproduce_all.py --verify
python scripts/verify_e45_development_grid.py --output-root data/v14/e45_development_grid
python scripts/verify_e45_exact_development.py --output-root data/v14/e45_full_development
python scripts/verify_v14_idastar_escape.py --output-root data/v14/e45_idastar_escape
python scripts/verify_v14_readiness_verdict.py
python scripts/verify_v15_landscape_integration.py
python scripts/verify_e46_window_landscape.py
python scripts/verify_v15_readiness_verdict.py
```

Regenerate the overview figure:

```bash
python scripts/generate_showcase_figure.py
```

## Repository layout

| Path | Purpose |
|---|---|
| `src/` | Reusable circuit and optimization code |
| `experiments/` | Versioned experiment entrypoints |
| `data/` | Canonical, sealed, and bounded evidence packages |
| `analysis/` | Statistical analysis and research figures |
| `scripts/` | Reproduction, verification, and release checks |
| `tests/` | Unit, integration, schema, and evidence tests |
| `docs/` | Current documentation, theory, results, and audit records |
| `release/` | Hash manifests, receipts, and readiness verdicts |

Start with the [project status](docs/PROJECT_STATUS.md),
[experiment history](docs/EXPERIMENT_HISTORY.md),
[documentation map](docs/README.md), and [data guide](data/README.md).

## Reproducibility rules

- Canonical data are controlled by `data/DATA_CANONICAL.md` and
  `release/release_manifest_2026-11-28.json`.
- Sealed historical evidence is never rewritten to improve a later result.
- Resource and semantic failures remain visible in receipts.
- A verifier passing supports only the gate that verifier checks.
- Generated summaries and figures can be rebuilt from recorded evidence.

See [docs/reproducibility.md](docs/reproducibility.md) for the complete protocol.

## License and citation

The code is released under the [MIT License](LICENSE). Citation metadata are
available in [CITATION.cff](CITATION.cff).
