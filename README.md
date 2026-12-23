# Representation-Conditioned Peephole Ceilings in Quantum Circuit Optimization

Quantum-circuit peephole optimization is **representation-conditioned**: what a local
optimizer can remove depends on the circuit **and** on how instructions are ordered,
which rewrite rules are admitted, and which search engine enumerates moves.

This repository is the clean-snapshot working state (**version 1.0.0**, 2026-12-23)
of the Q-research project. Bulky historical review waves, intermediate certificate
streams, and superseded versioned `data/v*` directories were removed from the working
tree and consolidated into pinned, self-contained evidence under `data/` plus a
local git archive tag (`pre-cleanup-2026-12-23`).

## Headline findings (with scope boundaries)

- **Listing-model sensitivity is real for flat-list peephole engines — not for DAG IRs.**
  Under layer-by-layer listing (LBL), the Phase-1 action space is provably empty for
  `n >= 2` under the stated generator contract (0.0000% reduction in 25,000 trials);
  wire-consecutive listing (WCL) reaches **7.83%** mean reduction on the same random
  family (E19, 10,000 rows). Major production compilers (Qiskit, Cirq, t|ket>) define
  windows on DAGs/moments and showed **0/126** listing-sensitivity combinations in a
  controlled relisting audit (`docs/analysis/compiler_listing_audit.md`).
- **Several apparent ceilings are move-library ceilings, not circuit ceilings.**
  Commutation + conjugation templates (Phase-2b) reach `k+2` gates on 80/80 Bernstein–Vazirani
  oracles for `n = 3`–`10` (constructive; global `k+2` optimality for all `n` is *not* proved)
  and substantially reduce IQP, RandomClifford, and brickwork families where adjacent
  Phase-1 rewriting stalls.
- **Certified local action spaces are computable and bounded.**
  Pair-exposability by commutation reduces to a span-commutation criterion with horizon
  `D + 1` (`EX-1`); 2-qubit Clifford Cayley diameter on the panel `{h,x,rz,cx}` basis is **9**
  (`PD-1`), capping local length-budget effects. See `docs/theory/THEOREM_REGISTRY.md` for
  theorem namespaces and withdrawn claims.
- **Current frontier caveat — syntactic ≠ semantic commutation.** The engine in `src/`
  uses syntactic `_commutes`, a strict subset of phase-correct semantic commutation on
  CNOT-dihedral windows. Latest audit numbers, falsified theorems (`T-10′`), and open
  questions are summarized in [`docs/research/CURRENT_SCIENCE.md`](docs/research/CURRENT_SCIENCE.md).

> **Readiness status:** the formal paper-readiness verdict remains `NOT_READY_FOR_PAPER`
> (archived in `pre-cleanup-2026-12-23`). This snapshot is a clean, verifiable research repository, not a
> claim of publication acceptance.

## Repository layout

```text
src/                    Optimizers, circuits, window search, audit and `qreach` CLI
  cli.py                `qreach verify` and `qreach reproduce` entry points
  audit.py              Pure-stdlib SHA-256 manifest audit
  window_search.py      Window state, closure prediction, and landscape search helpers
  optimisation/         Phase-1 and Phase-2 optimizers and template matcher
  circuits/             Circuit generation, listing models, equivalence helpers
  integrations/         External compiler / rule-library integration helpers
data/                   All pinned evidence (~53.41 MiB, 285 hashed files)
  canonical/            35 active canonical experiment CSVs (96,205 data rows)
  rules/                Quartz-imported rule library + Nam/ECC upstream JSON + import receipt
  benchmarks/           QASMBench (30), MQT (30), and development-grid (128) QASM panels
  certified_landscape/  Compact summary tables for E45 development/full and E46 windows
  effect_size/          E107 effect-size law and E117 out-of-sample packages (+ `oos/`)
  supporting/           Derived appendix tables and R32 E132 summary files
release/
  release_manifest.json Deterministic SHA-256 manifest pinning `data/`
docs/
  manuscript/           Working manuscript, appendix, claim-evidence CSV, evidence map
  theory/               Formal results, active proofs, and status index (26 documents)
  analysis/ results/    Retained analysis notes (historical paths carry archive pointers)
  references/           Literature reviews and search provenance logs
  verification/         Cold-start verification protocol and fidelity calibration
  research/             `CURRENT_SCIENCE.md` (live narrative), weekly prompt, archive notes
analysis/               Reusable statistical and structural-ceiling modules + PDF figures
experiments/            Two clean parameterized drivers (listing sensitivity, window landscape)
scripts/                Manifest generator, byte/link/dependency/hygiene checks
tests/                  Self-contained pytest suite (independent oracles; ~30 s with 2 workers)
Dockerfile              Reproducible container defaulting to `python -m src.cli verify`
```

## Quick start

Python **3.12** is required (`3.12.16` reference). Dependencies are pinned in
`requirements.txt` and `requirements-lock.txt` (`numpy==1.26.4`, `pennylane==0.44.0`).

### Using `uv` (recommended)

```bash
uv venv --python 3.12 .venv
uv pip sync requirements-lock.txt --python .venv
uv pip install -e . --no-deps --python .venv
```

If you prefer `pip`: `python -m pip install -r requirements-lock.txt` and
`python -m pip install -e . --no-deps`. On Windows PowerShell use `.venv/Scripts/python.exe`
(or activate `.venv/Scripts/Activate.ps1`); on POSIX shells use `.venv/bin/python`.

### Verify data integrity (offline, ~2 s)

```bash
# After editable install (`qreach` on PATH):
qreach verify
qreach reproduce --out runs/repro_e107

# Without installing, invoke as a module with your venv Python:
.venv/Scripts/python.exe -m src.cli verify --root .
.venv/Scripts/python.exe -m src.cli reproduce --root . --out runs/repro_e107
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
```

All verification and reproduction commands write only to `--out` (use `runs/...` or a
system temp directory) and never overwrite `data/`.

### Run the test suite

```bash
# With pytest-xdist (in requirements-lock.txt / pyproject test extra):
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile

# Minimal serial fallback (~2 min):
.venv/Scripts/python.exe -m pytest tests/ -q
```

### Re-run search from raw QASM circuits

```bash
# Replay a deterministic sample of E107 exact rows from benchmark QASM files:
.venv/Scripts/python.exe -m src.cli reproduce --from-circuits --sample 8 --seed 0 --out runs/repro_search

# Run window landscape search on a QASM directory:
.venv/Scripts/python.exe experiments/run_window_landscape.py --qasm-dir data/benchmarks/qasmbench_panel/instances --widths 4,8 --horizons 1,2 --max-windows 4 --rule-scope full --state-budget 20000 --out runs/window_smoke

# Run listing-sensitivity comparison (flat vs wire-traversal greedy):
.venv/Scripts/python.exe experiments/run_listing_sensitivity.py --qasm-dir data/benchmarks/qasmbench_panel/instances --limit 10 --out runs/listing_smoke
```

### Docker

```bash
docker build -t qresearch:1.0.0 .
docker run --rm qresearch:1.0.0
```

## Canonical data and archive tag policy

1. **Pinned files under `data/` are read-only.** They are SHA-256 locked in
   `release/release_manifest.json` and checked by `qreach verify` (byte-exact on any
   OS because `.gitattributes` sets `data/** -text`). Never edit them in place; write
   new experiments to `runs/<name>/` (gitignored) or a new versioned directory.
2. **Historical material lives in a local archive tag.** Before the 2026-12-23 cleanup,
   the full working tree (including 37-entry canonical registry, `docs/review/`,
   `data/v*` directories, and old `release/` manifests) was tagged locally as
   **`pre-cleanup-2026-12-23`** pointing to commit **`85e52e3d1fe939c38ad88fbb3340b3a49816ac9f`**.

   ```bash
   # List archived files without touching your working tree
   git ls-tree -r --name-only pre-cleanup-2026-12-23 -- data/v13

   # Read an archived file to stdout
   git show pre-cleanup-2026-12-23:data/DATA_CANONICAL.md

   # Export an archived directory to a temp folder (POSIX; does not touch current repo)
   mkdir -p /tmp/q_old && git archive pre-cleanup-2026-12-23 data/v11/e31_factorial_pareto | tar -x -C /tmp/q_old
   ```

   Note: `pre-cleanup-2026-12-23` is a **local** tag (this repository has not been pushed). Two 330 MB
   `certificates.jsonl` files were Git-LFS blobs in that tag and remain in the local
   `.git/lfs/objects` cache. The non-venv `.workbuddy` file backup is stored locally at
   `.workbuddy/archive/workbuddy_pre_cleanup_2026-12-23.zip` (gitignored). Full cleanup
   accounting is in `docs/research/CLEANUP_2026-12-23.md`.

## Documentation guide

| Document | What it gives you |
|---|---|
| `docs/README.md` | Full documentation index and archive-pointer conventions |
| `docs/research/CURRENT_SCIENCE.md` | Single live scientific narrative: valid claims, refuted routes, latest frontier, next problems |
| `docs/research/WEEKLY_PROMPT.md` | Standing operating prompt for future automated/weekly research agents |
| `data/DATA_CANONICAL.md` | Canonical CSV inventory (35 files / 96,205 rows), schemas, scope boundaries |
| `docs/reproducibility.md` | Reproducibility tiers, commands, and expected outputs |
| `docs/verification/cold_start_protocol.md` | Step-by-step cold-start verification on a clean machine or container |
| `docs/manuscript/evidence_integration_map.md` | Historical `data/v*` -> current `data/` mapping per manuscript section |
| `docs/theory/THEOREM_REGISTRY.md` | Authoritative theorem IDs, statuses, and claim boundaries |
| `CONTRIBUTING.md` | Contribution and evidence-change rules |

## Citation and license

Citation metadata is in `CITATION.cff` (version 1.0.0). Licensed under the terms in
`LICENSE` (see also `SECURITY.md` for reporting vulnerabilities).
