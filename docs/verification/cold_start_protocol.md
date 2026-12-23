# Cold-Start Verification Protocol

This protocol verifies a clean machine or fresh checkout of the **2026-12-23 clean
snapshot** without relying on any pre-existing local caches, `.workbuddy` state, or
archived `data/v*` directories. Estimated time: **3–8 minutes** (plus dependency download).

## 0. Preconditions

- Python **3.12** (`3.12.16` is the reference version).
- `uv` recommended (`uv pip`), or standard `python -m pip` (all dependencies pinned).
- Git for Windows / Git on Linux or macOS (optional Docker for container checks).
- Working directory: repository root containing `pyproject.toml`, `src/`, `data/`, `release/`.

## 1. Environment setup

```bash
# Preferred: uv with the full lock file (keeps NumPy 1.26.4 and PennyLane 0.44.0 pins)
uv venv --python 3.12 .venv
uv pip sync requirements-lock.txt --python .venv

# Linux/macOS activation for subsequent commands:
# source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

# Optional editable install (enables the `qreach` command on PATH)
uv pip install -e . --no-deps --python .venv
```

If `pytest-xdist` is not present in a custom minimal install, run pytest **without**
`-n 2 --dist loadfile` (serial execution takes ~2–3 minutes because several test
modules run exact matrix/landscape checks).

## 2. Layer 1 — Frozen byte and manifest integrity (read-only, ~2 s)

```bash
# Pure standard library; works on any fresh checkout (including `git archive` or
# Docker COPY) and detects CRLF/LF tampering:
.venv/Scripts/python.exe -m src.cli verify --root .
# Expected: exit 0, `qreach verify: PASS | 285/285 MATCH`

# Deterministic manifest regeneration check:
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
# Expected: exit 0

# Direct-dependency declaration and workspace hygiene checks:
.venv/Scripts/python.exe scripts/audit_direct_dependencies.py
.venv/Scripts/python.exe scripts/audit_workspace_hygiene.py
```

## 3. Layer 2 — Unit, theorem-property, and CLI tests (~30 s with 2 workers)

```bash
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile
# Expected: exit 0, all test files pass (document link audit included).
```

What this verifies without historical certificates:
- `src/` optimizers (including exact matrix equivalence on `n <= 12`, basis translation, topology checks).
- Window search and commutation-exposure logic against an **independent O(n³) brute-force
  oracle** written inside the tests (not against deleted certificate JSONL streams).
- Rule-library import integrity (Quartz source JSON SHA-256, imported library structure).
- E46 window-landscape summary CSV recomputation (`data/certified_landscape/window_landscape/window_results.csv`).
- E107 effect-size summary byte reproduction and from-circuit replay on a sample.

## 4. Layer 3 — Offline evidence reproduction

### 4a. Re-aggregate the E107 effect-size CSV byte-for-byte (~10 s)

```bash
.venv/Scripts/python.exe -m src.cli reproduce --root . --out /tmp/qreach_repro
# Windows PowerShell example: --out $env:TEMP/qreach_repro
```

Checks `data/effect_size/window_effect.csv` -> `effect_summary.csv` and `summary.json`
against `data/effect_size/summary.json` (all outputs written outside `data/`).

### 4b. Re-run real window searches from QASM circuits (sampled or full)

```bash
# Sampled replay (8 deterministic E107 rows; writes search_replay.json)
.venv/Scripts/python.exe -m src.cli reproduce --root . --from-circuits --sample 8 --seed 0 --out /tmp/qreach_repro_search

# Full end-to-end window landscape on a QASM directory (writes runs/, never overwrites data/)
.venv/Scripts/python.exe experiments/run_window_landscape.py \
  --qasm-dir data/benchmarks/qasmbench_panel/instances \
  --widths 4,8 --horizons 1,2 --max-windows 4 \
  --rule-scope full --state-budget 20000 \
  --out runs/smoke_window_landscape

# Listing sensitivity driver (Phase-1 wire-traversal vs flat listing)
.venv/Scripts/python.exe experiments/run_listing_sensitivity.py \
  --qasm-dir data/benchmarks/qasmbench_panel/instances --limit 10 \
  --out runs/smoke_listing_sensitivity
```

## 5. Layer 4 — Container isolation (optional, Docker required)

```bash
docker build -t qresearch:clean-snapshot .
docker run --rm qresearch:clean-snapshot
```

Default container command runs `python -m src.cli verify --root /app` against the
copied manifest and `data/` payload, proving byte integrity inside a fresh Linux image.

## 6. Recovering historical pre-cleanup intermediates (not part of verification)

Older reports in `docs/results/` or `docs/analysis/` mention historical paths
(`data/v13/...`, `docs/review/...`) or `data/canonical` historical predecessor
`data/DATA_CANONICAL.md` notes. Those historical blobs are **not needed** for Layers
1–4; if you explicitly want to inspect an archived file, use the local archive tag:

```bash
git tag --list pre-cleanup-2026-12-23
git show pre-cleanup-2026-12-23:<old_repo_relative_path>
```

Two 330 MB `certificates.jsonl` files were Git-LFS objects before cleanup; if their
local `.git/lfs/objects` cache was pruned, recovering those specific LFS pointers
requires an LFS-capable checkout with remote LFS objects available. All small
canonical datasets and summary tables were ordinary Git blobs and are 100% local.
