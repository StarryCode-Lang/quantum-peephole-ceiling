# Stats layer pointer (E107)

The main `summary.json` in this directory contains **point estimates only**
(`effect`, `by_horizon`, `subgroups`, `self_checks`). The inferential layer lives
in `stats/`:

- `stats/summary.json` — `E114_EFFECT_BOOTSTRAP_2026_12_01`: cluster bootstrap
  over 54 circuits, 2,000 resamples, seed 20261201; exact-rate and MAE intervals;
  paired closure-vs-single contrast; Holm family; `censoring` block;
  `cluster_power_flags`; `degenerate_estimates_in_family: 1` and the explicit
  `interpretation_warning`.
- `stats/bootstrap.json`, `stats/stats_summary.csv` — machine-readable copies.
- `stats/MANIFEST.json` — hashes of the stats layer (not covered by the E107
  top-level `MANIFEST.json`, which covers only the raw CSV and point-estimate
  aggregates).

**How to cite.** Use the intervals, not the Holm p-values: all five p-values sit
at the `2/(B+1)` bootstrap floor, and one of the five paired contrasts is
degenerate, so "5/5 rejected" is not evidence that multiplicity is controlled.
Cite the paired-difference interval lower bound instead.

This file is a pointer, not evidence; it is deliberately outside the E107
`MANIFEST.json` hash set so the archived summary keeps its verified hash.
