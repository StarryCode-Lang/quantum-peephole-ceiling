# Round 29 — W4 reproduction / artifact flow (E119 + E120)

Date: 2026-12-03. Red-team findings B1/B2 addressed.

## Red-team dispositions

- **B1 (confirmed, fixed → G-T5-L2):** the wheel used to contain only `src/` +
  dist-info, while `verify` subprocess-ed `scripts/audit_frozen_bytes.py`, so a
  wheel-only install could not verify. Fixed by down-shifting the audit and
  release-chain logic into `src/audit.py` and `src/release_chain.py` and having
  `src/cli.py::verify` run `python -m src.audit` / `python -m src.release_chain`
  with `--root`. `scripts/*.py` are left **unchanged** (not gutted to thin
  wrappers) because `tests/test_audit_eol_normalization.py` imports helper
  functions directly from the script file; algorithm and output are identical
  and neither script is hash-bound. New wheel entry count: 36.
- **B2 (confirmed; level declared → G-T5-L1):** `reproduce` re-writes
  `window_effect.csv` in row order and re-scores with the same function, so
  identical hashes are a re-aggregation check, not a search reproduction.
  `repro_manifest.json` now declares
  `reproduction_level: "hash-level (re-aggregation from window_effect.csv), NOT search-level"`
  and the "no search re-run" limitation is repeated in `summary.json`. The gate
  criterion (exit 0 + 3/3 hashes) is unchanged and must not be read as an
  independent search reproduction.

## E119 → G-T4-5 (wheel/sdist offline install) — PARTIAL

- Build (in-repo `build/` shadows the pypa `build` package, so `python -m build`
  is unusable): `python -m pip wheel . --no-deps --no-build-isolation -w dist/`
  and `setuptools.build_meta.build_sdist('dist')`.
- Artefacts: `q_research-10.1.0-py3-none-any.whl` (sha256 `e68c62e9…d314c`,
  36 RECORD entries, contains `src/audit.py`, `src/release_chain.py`,
  `src/cli.py`; entry point `qreach = src.cli:main`) and
  `q_research-10.1.0.tar.gz` (sha256 `3d6164b1…2b2`).
- Fresh venv `.workbuddy/venv_wheel` via `python -m venv`.
- **Degradation (recorded):** full offline install failed
  (`No matching distribution found for qiskit==2.4.1`); fell back to
  `pip install --no-index --no-deps <wheel>` → exit 0, `qreach.exe` created.
  `install_mode = no-deps`; `system-site-packages` NOT used.
- From `C:/Users/Saturn/Desktop/qr_wheel_cwd` (no `src/` on disk):
  `qreach verify --root <repo>` → exit 0 (audit PASS; chain PASS,
  PASS_WITH_ACCEPTED_DRIFT); `qreach reproduce --help` → exit 0. No `predict`
  subcommand exists; the equivalent second command is `reproduce --help`.

Verdict **PARTIAL**: artifact/console-script defects are ruled out and verify
now runs from wheel code, but full offline dependency resolution was not
exercised and second-machine install is untested.

## E120 → G-T5-L1 (one-command repro bundle) — PASS, hash-level

`qreach reproduce --out <dir>` reads the read-only
`data/v18/e107_effect_size_law/window_effect.csv` (35,786 rows) and re-derives
`window_effect.csv` (strict csv round-trip), `effect_summary.csv` (recomputed
6 subsets × 2 horizons × 2 predictors), and `summary.json` (recomputed
aggregates), then checks each sha256 against `MANIFEST.json` and cross-checks
the `effect` / `by_horizon` / `subgroups` fields of `receipt.json`.

Result: **3/3 MATCH**, exit 0, from a non-repository cwd in the `--no-deps`
wheel venv. `git status` for `data/`, `release/`, `docs/manuscript/` is clean.

**Scope:** hash-level re-aggregation only — the horizon search is NOT re-run.

## E120 → G-T5-L2 (wheel-only verify) — PASS

After installing the wheel, `qreach verify --root <repo>` runs `src.audit` and
`src.release_chain` from the installed package (site-packages
`src/audit.py` present) and exits 0 from an external cwd. Scope: a `--root`
data tree with `release/` manifests is still required; the wheel does not embed
the 35k release data.

## Regression

`pytest tests/test_qreach_cli.py tests/test_audit_eol_normalization.py tests/test_qreach_reproduce.py -q`
→ 14 passed.

## Degradation checklist (explicit)

- `--no-deps`: **yes** — full offline dependency resolution failed.
- `system-site-packages`: **no** — isolated venv.
- `uv`: **not used** (absent on host); `python -m venv` used.
- second-machine install: **still missing**.
- reproduce search re-run: **no** — hash-level only.
