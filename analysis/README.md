# Analysis package

Only reusable analysis components and final publication figure assets live here.

- `phase1_statistics/` — statistical inference helpers (effect sizes, bootstrap
  confidence intervals, zero-inflated models, FDR / Holm corrections) with unit tests.
- `structural_ceiling.py` — deterministic structural ceiling and gate-composition
  utilities; listed in `src/provenance.py` (`DEFAULT_SOURCE_FILES`).
- `finite_size_scaling.py` — pure finite-size-scaling fit helpers (unit tested).
- `compiler_integration_audit.py`, `circuit_semantics_scope_audit.py` — small,
  deterministic scope-audit helpers backed by unit tests.
- `figures/` — static publication figure PDFs and summary CSVs referenced by
  `docs/manuscript/` (including `figures/v14_extension/`).

Historical one-off figure generators, listing-repair experiments, and governance
audit scripts were removed in the 2026-12-23 clean-snapshot cleanup. They remain
recoverable from the local git tag `pre-cleanup-2026-12-23` (`git show pre-cleanup-2026-12-23:<path>`).
