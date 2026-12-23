# Contributing

Contributions should keep a clean boundary between reusable code (`src/`), small
experiment drivers (`experiments/`), statistical helpers (`analysis/`), pinned
evidence (`data/`, `release/`), and scientific documentation (`docs/`).

## Development setup

Use Python 3.12. With `uv` (preferred on Windows):

```bash
uv venv .venv --python 3.12
uv pip sync requirements-lock.txt
```

Or with conda: `conda env create -f environment.yml`.

Run the standard checks from the repository root:

```bash
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile   # Windows
.venv/Scripts/python.exe -m src.cli verify --root .
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
```

## Evidence and dataset changes

- Treat files pinned in `release/release_manifest.json` as read-only during ordinary
  experiments. Verify them with `qreach verify` (or `python -m src.cli verify`).
- New experiments must write to a fresh `--out` directory (for example `runs/<topic>/`)
  and never overwrite `data/` or `release/` in place.
- Record the protocol before running confirmation experiments, pin code and input
  hashes, and report semantic refusals, timeouts, and resource-truncated searches
  separately from exact results.
- If a canonical dataset is deliberately replaced, document why, regenerate
  `release/release_manifest.json` with `scripts/generate_release_manifest.py`,
  and update `data/DATA_CANONICAL.md`.
- State the exact circuit panel, gate basis, rule library, engine action set, and
  optimization budget supported by every result. Never present a syntactic
  commutation subset as full semantic commutation or a window-local saving as a
  whole-circuit compiler speedup.

## Code style

Keep reusable logic in `src/` with focused unit tests in `tests/`. Prefer tests of
behavior and invariants over tests that freeze prose strings or historical file
inventories. Do not push directly to remote or rewrite git history without explicit
maintainer instruction.
