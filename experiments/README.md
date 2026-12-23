# Experiment drivers

Only clean, reusable experiment entry points live here. Every driver:

1. writes a frozen `protocol.json` **before** producing results;
2. writes its output CSV and a deterministic `summary.json` into `--out`;
3. refuses `--out` paths inside `data/` or `release/`, so pinned evidence cannot be overwritten.

Run from the repository root with `.venv/Scripts/python.exe` (or `qreach`-equivalent Python).

## Window-level certified search landscape

Re-run horizon-bounded window search on a QASM benchmark panel and record escape
vs exact local-optimum statuses together with closure-predictor agreement:

```bash
.venv/Scripts/python.exe experiments/run_window_landscape.py \
  --qasm-dir data/benchmarks/qasmbench_panel/instances \
  --widths 4,8 --horizons 2,3 --max-windows 12 --out runs/window_landscape_demo
```

## Listing-model sensitivity

Compare LBL (`wire_traversal=False`) and WCL (`wire_traversal=True`) under greedy
gate cancellation on built-in circuit families and/or a QASM panel. Remember: this
sensitivity applies to the flat prototype engine, **not** to production compiler
pass stacks (see `docs/analysis/compiler_listing_audit.md`):

```bash
.venv/Scripts/python.exe experiments/run_listing_sensitivity.py \
  --qasm-dir data/benchmarks/qasmbench_panel/instances --limit 12 \
  --out runs/listing_sensitivity_demo
```

## Historical experiments

The historical E1–E133 drivers and orchestrators (many bound to frozen round-specific
directories under `data/v*`, `release/`, or `docs/review/`) were retired from the
working tree on 2026-12-23. Their exact source, outputs, and receipts are preserved
in the local tag `pre-cleanup-2026-12-23`:

```bash
git show pre-cleanup-2026-12-23:experiments/e107_effect_size_law.py
git ls-tree -r --name-only pre-cleanup-2026-12-23 experiments/
```

Canonical summary tables of those historical runs remain pinned in
`data/canonical/`, `data/certified_landscape/`, `data/effect_size/`, and
`data/supporting/`; see `data/DATA_CANONICAL.md`.
