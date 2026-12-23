# Reproducibility Guide

Clean snapshot: **version 1.0.0** (2026-12-23).

This project distinguishes four **tiers of reproduction**. Reporting a Tier 1 or
Tier 2 pass as Tier 3 or Tier 4 external reproduction is explicitly disallowed.

| Tier | What is reproduced | Command / mechanism | What it proves (and does not prove) |
|---|---|---|---|
| **T1: Byte integrity** | SHA-256 and row count of all 285 files in `data/` | `python -m src.cli verify --root .` | Files on disk match the manifest bytes. Does **not** recompute science. |
| **T2: Test & property suite** | Optimizers, equivalence checks, window-search oracles, rule-library integrity, CSV recomputations, CLI | `python -m pytest tests/ -q -n 2 --dist loadfile` | Internal mathematical/code properties and self-contained oracles pass. |
| **T3: Offline aggregation & from-circuit replay** | E107 summary aggregation from raw window CSV, plus horizon-search replay from benchmark `.qasm` files | `python -m src.cli reproduce ...` and `experiments/run_window_landscape.py` | Pinned summary numbers follow from pinned rows; window searches re-executed from QASM inputs match recorded results. |
| **T4: Independent external reproduction** | Fresh machine/container, independent team, or non-shared oracle implementation | Cold-start protocol on a clean host + external audit | Establishes external validity. Historical readiness `NOT_READY_FOR_PAPER` shows T4 formal gates remain open. |

## 1. Environment

Reference environment: **Python 3.12.16**, Windows 11 x64; also testable on Linux
via Docker. Pinned dependencies: `requirements.txt` (direct), `requirements-lock.txt`
(full lock; recipe in `requirements-lock.in`), `environment.yml` (conda).

```bash
uv venv --python 3.12 .venv
uv pip sync requirements-lock.txt --python .venv
uv pip install -e . --no-deps --python .venv
```

**NumPy / PennyLane pins:** keep `numpy==1.26.4` and `pennylane==0.44.0`
(plus `gast==0.7.0`). The project does not import PennyLane, which is pulled in
transitively by `tzap`. `pytest-xdist` is listed in `pyproject.toml`'s `test` optional
extra and in `requirements-lock.txt`.

## 2. T1 — Byte manifest verification

```bash
# Any Python 3.12 environment (pure stdlib — no numpy needed for audit.py):
.venv/Scripts/python.exe -m src.cli verify --root .

# Equivalent standalone wrapper:
.venv/Scripts/python.exe scripts/audit_frozen_bytes.py --root .

# Deterministic manifest generator (byte-identical; rejects drift with --check):
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check

# Supplemental hygiene checks:
.venv/Scripts/python.exe scripts/audit_direct_dependencies.py
.venv/Scripts/python.exe scripts/audit_workspace_hygiene.py
.venv/Scripts/python.exe scripts/audit_doc_links.py
```

Expected: `qreach verify: PASS | 285/285 MATCH`, exit code `0`.
Pure CRLF drift (if a tool copied files without `.gitattributes`) is reported
distinctly and is fatal by default; `--allow-crlf` exists only for explicit
diagnostic runs and should never be used for a clean verification claim.

## 3. T2 — Test suite

```bash
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile
```

On the reference workstation the code/data test files complete in roughly **30 seconds**
(2 xdist workers) with exit code 0. Coverage includes:
- Exact unitary-matrix equivalence on `n <= 12` and optimizer fidelity fallback logic.
- Window search and span criterion tested against a **test-local brute-force oracle**
  (no reliance on deleted `certificates.jsonl` or historical receipt JSONs).
- Quartz rule library / Nam source SHA-256 and structural checks.
- Recomputation of E105 ladder relations and E46 window-landscape summary statistics
  directly from the retained CSVs.
- Manifest tamper/CRLF detection, CLI `main()` argument parsing, claim-evidence CSV
  file-existence checks, and repository-wide Markdown link hygiene.

## 4. T3 — Data and search reproduction

### 4.1 E107 effect-size summary aggregation

```bash
.venv/Scripts/python.exe -m src.cli reproduce --root . --out runs/repro_e107
```

Reads `data/effect_size/window_effect.csv`, re-aggregates summary statistics, and
writes byte-comparable outputs plus `repro_manifest.json` into `runs/repro_e107/`.
It never modifies `data/effect_size/`.

### 4.2 Re-running horizon search from benchmark QASM files

```bash
.venv/Scripts/python.exe -m src.cli reproduce   --root . --from-circuits --sample 8 --seed 0 --out runs/repro_search
```

Loads E107 rows via `select_replay_rows`, locates the original `.qasm` circuits in
`data/benchmarks/mqt_panel/instances/` and `data/benchmarks/qasmbench_panel/instances/`,
and re-runs `search_landscape_horizons_compact` and `exposable_pairs` via
`src/window_search.py`. Results (per-row match flags and `all_match`) are written to
`search_replay.json`. On the reference machine, replaying 6–8 sampled rows takes a few
seconds; runtime scales with horizon and window width.

### 4.3 Clean parameterized experiment drivers

- `experiments/run_listing_sensitivity.py`: compares flat-list vs wire-traversal
  `GreedyGateCancellation` on QASM circuits. Run `--help` for all flags; always pass
  `--out` outside `data/` and `release/` (e.g. `runs/my_listing_test`).
- `experiments/run_window_landscape.py`: runs window extraction, closure prediction,
  and bounded finite-horizon search over a QASM directory with explicit `--widths`,
  `--horizons`, `--max-windows`, `--rule-scope`, `--state-budget`, `--time-budget`,
  and `--out`.

Historical experiment scripts for E1–E46 are archived at local tag `pre-cleanup-2026-12-23`
(`git show pre-cleanup-2026-12-23:experiments/` to list them; `git show pre-cleanup-2026-12-23:<path>` to read one);
they are intentionally not presented as runnable current entry points because many
write to retired `data/v*` layouts.

## 5. Container build (Linux-isolated verification)

```bash
docker build -t qresearch:1.0.0 .
docker run --rm qresearch:1.0.0
```

`Dockerfile` copies `release/` and `data/` and sets the default command to
`python -m src.cli verify --root /app`. Docker is **not installed** on the reference
Windows workstation used for the 2026-12-23 cleanup, so container build verification
was **not** run locally and must not be claimed without running the commands above
on a Docker-capable host. For a full fresh-machine checklist see
[verification/cold_start_protocol.md](verification/cold_start_protocol.md).

## 6. Statistical reproducibility conventions

- Canonical `data/` CSVs and `data/` package `summary.json` files are deterministic
  artifacts without embedded wall-clock timestamps (wall-clock timings live in logs
  or are excluded from hash-compared fields).
- Benchmark CSVs were generated with historical seeds recorded in their metadata;
  regenerating *new* stochastic runs on a different BLAS/compiler version can vary
  in timing and floating-point rounding — compare gate counts, exact equivalence
  status, and pre-registered statistics, not wall-clock timings to the millisecond.
- Historical caveats retained from manuscript §7.5: E18 Clifford+T decomposition
  results carry survivorship bias, and 201 rows of E26 used a product-state
  `sampled200` fidelity estimator. Treat those rows under their stated limitations.
