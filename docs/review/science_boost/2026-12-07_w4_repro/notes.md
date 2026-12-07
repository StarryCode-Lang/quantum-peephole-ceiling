# Round 30 — W4 reproduction / artifact (CO-4 + CO-5)

Date: 2026-12-07. Red-team defect B2 (round 29) is now closed at the search level,
and the round-29 degraded wheel PASS is upgraded to a full offline dependency install.

## CO-4 — `reproduce` raised from hash-level to search-level

Round 29 delivered `qreach reproduce` at **hash-level**: it re-aggregated the frozen
`data/v18/e107_effect_size_law/window_effect.csv` and matched 3/3 sha256. Red-team B2
was correct that this is self-evidence, not a reproduction of the search.

This round adds a driver that starts from the **raw inputs**:

* the raw QASMBench / MQT `.qasm` instance files (parsed, normalised and
  equivalence-certified exactly as E107 does), and
* the raw rule library `data/v13/e43_quartz_rule_import/generation_a/rule_library.json`
  (sha256 `fe9876de…f3295`, identical to `data/v18` `protocol.json` `inputs.rule_library`),

rebuilds the window plan with the preregistered stride rule, and re-runs
`search_landscape_horizons_compact` (horizons {2,3}, state_budget 20000, 30 s cap,
rule scope `e44_core_v1`). The frozen v18 row table is opened **only afterwards**, as
the comparison target.

### Tier 1 — pre-registered (pass-bearing)

Cell rule (result-blind, fixed in `protocol.json` before any run): width 4 cells with
24 <= distinct window starts <= 40, ordered by (count, panel, circuit), first 2 per panel.

| panel | circuit | width | windows |
|---|---|---|---|
| qasmbench | hs4_n4 | 4 | 25 |
| qasmbench | linearsolver_n3 | 4 | 32 |
| mqt | draper_qft_adder_n4 | 4 | 26 |
| mqt | qpeexact_n4 | 4 | 27 |

Result: **220 / 220 rows match on `measured_saving`, and 220 / 220 match on all 16
compared columns** (`actual_status`, `exact`, `baseline_cost`, `best_cost`,
`measured_saving`, `pred_saving_closure`, `pred_saving_single`, `error_closure`,
`error_single`, `exact_closure`, `exact_single`, `witness_rules`,
`witness_has_l3_template`, `closure_uses_l3_template`, `escape_depth`,
`barrier_height`). 0 rows absent from the frozen table. Plan check: the recomputed
window-start set equals the frozen start set for all 4 cells.
`search_rerun = true`.

### Tier 2 — extension (declared after tier 1, before it ran; not pre-registered)

All 54 `(panel, circuit)` cells at width 4 (every circuit in the E107 panel):
3962 windows, **7924 / 7924 rows match on all 16 compared columns**.
This is 22.1 % of the 35,786 v18 rows and 54 of 54 circuits at width 4.

### Reproduction level — exact wording

> **search-level**: the horizon search was re-run from the raw `.qasm` circuits and the
> raw rule library for the pre-registered cells, and every row was compared against
> `data/v18/e107_effect_size_law/window_effect.csv`.

Level vocabulary used in `protocol.json`:

| level | meaning | this round |
|---|---|---|
| L1 | sha256 of published artefacts re-verified | achieved |
| L2 | artefacts recomputed from the frozen result table (round 29) | achieved |
| L3 | algorithm re-run from raw circuits + raw rule library, compared row-by-row | **achieved (claimed)** |
| L4 | L3 executed on a different machine | **NOT achieved** |
| L5 | L3 executed by an independent team | **NOT achieved** |

Additional limits, stated explicitly:

* the driver imports `scripts/e107_effect_size_law.py` verbatim — same algorithm, same
  constants, same author. It is a **re-execution from raw inputs**, not an independent
  re-implementation;
* widths 6 / 8 / 16 / 32 are not re-searched (tier 2 covers width 4 only);
* `src/cli.py` is outside this workstream's writable scope, so the search-level path is
  delivered as the standalone driver `w4_search_rerun.py` plus the reports, not as a new
  `qreach reproduce --search` flag. Wiring it into the CLI is a follow-up.

## CO-5 — wheel offline dependency resolution + v19 second byte-level run

### Wheel: full offline install, no `--no-deps`

`uv 0.13.8` has no `uv pip download`, so the wheelhouse was built with
`pip download --require-hashes --no-deps --only-binary=:all:` from the unchanged
`requirements-lock.txt`, then every file was re-hashed and checked against the lock
(`wheelhouse_verify.json`: 110 locked packages, 111 files, 110 matching their locked
hash; the single unmatched file is this project's own wheel, which is not in the base
lock and is pinned in the temporary lock instead).

Temporary lock = `requirements-lock.txt` verbatim + one appended entry
`q_research==10.1.0 --hash=sha256:e68c62e9…d314c`. `requirements.txt` and
`requirements-lock.in` were **not** modified; NumPy stays at 1.26.4.

```
VIRTUAL_ENV=".workbuddy/state/r30/venv_offline" uv pip sync \
  ".workbuddy/state/r30/requirements-offline.lock.txt" \
  --offline --no-index --find-links ".workbuddy/state/r30/wheelhouse" \
  --no-cache --require-hashes --no-build
```

Exit codes: `venv=0`, `sync=0`, `list=0`, `numeric=0`, `qreach_help=0`,
`qreach_verify=0` (`verify=1` is expected — see `wheel_offline.json`).

Installed: **111 distributions** (110 locked + `q-research 10.1.0`), isolated venv,
`system-site-packages` not used. Representative numerical path from the new venv:
`numpy 1.26.4 eig [1.381966, 3.618034]`, `scipy 1.13.1`, `pandas 2.2.2`, `qiskit 2.4.1`,
`sympy 1.14.0`. From a non-repository cwd: `qreach reproduce --help` exit 0 and
`qreach verify --root <repo>` exit 0 (audit PASS, chain PASS_WITH_ACCEPTED_DRIFT).

Still required / not achieved:

* `qreach verify` still needs `--root` pointing at a repository tree holding `data/v18`
  and `release/`; the wheel does not embed the release data;
* the wheelhouse is platform-specific (win_amd64, CPython 3.12), not a cross-platform
  offline bundle;
* single machine only — no second-machine install.

### v19 second byte-level run

`scripts/e117_oos_effect_prediction.py` re-run through all four phases into a second
output root (`predict` / `measure` / `attest` / `summarise`, all exit 0).
`attest` reported `hash_match=True gap=18.2s replay_mismatch=0 passed=True`;
`summarise` reported `n=37352 exact=0.979921 mae=0.022382 over=0 status=PASS`.

| file | run 1 sha256 | run 2 sha256 | identical |
|---|---|---|---|
| predictions.json | `118990d01f2f6bf52502d18ead5ec17e704db0a01800c55657783f97f9771bcd` | same | yes |
| measurements.csv | `5ed3a6086376e212e06dfee3f3345440ab943d66b9eb9a93f14b83ac9c20b862` | same | yes |
| comparison.json | `279176c79c4bd04d5395b416a4d28489d87b71ca113a8d2dbf56e19c3718f38d` | same | yes |

`protocol_e117.json`, `attestation.json`, `summary.json` and `MANIFEST.json` are
**expected** to differ (they carry wall seconds, epochs and mtimes) and are not part of
the three-piece comparison.

Determinism rules honoured: CSV `lineterminator="\n"`, JSON written with `newline=""`,
no wall-clock field inside the three compared artefacts, `MANIFEST.json` never hashes
itself.

## Read-only paths

`git status --porcelain data release docs/manuscript` is empty.

## Resume / extend

```bash
# widen the search rerun to every width (4/6/8/16/32)
.venv/Scripts/python.exe docs/review/science_boost/2026-12-07_w4_repro/w4_search_rerun.py --ext --suffix _ext

# rebuild the offline wheelhouse and re-run the acceptance
bash docs/review/science_boost/2026-12-07_w4_repro/run_wheel_offline.sh
.venv/Scripts/python.exe docs/review/science_boost/2026-12-07_w4_repro/assemble_wheel_offline.py

# second v19 run + comparison
bash docs/review/science_boost/2026-12-07_w4_repro/run_v19_rerun.sh
.venv/Scripts/python.exe docs/review/science_boost/2026-12-07_w4_repro/assemble_v19_rerun.py

# regenerate summary.json + MANIFEST.json
.venv/Scripts/python.exe docs/review/science_boost/2026-12-07_w4_repro/finalize.py
```
