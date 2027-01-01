# Self-contained benchmark suite inputs

Retained for `qreach benchmark` (`src/cli.py`):

- `benchmark_suite_v1.json` + `suite_qasms/` (180 entries, 60 each from QASMBench / repository-local / synthetic Clifford+T): every entry has a local `qasm_file` under `suite_qasms/` and loads without any external `runs/vendor` checkout.
- `load_suite.py`: pure-QASM loader with deterministic parameter binding and pure-unitary core extraction (rejects mid-circuit measurements/resets/control flow).
- `pre_overhaul/` (`baseline_windows.json`, `engine_baseline.json`): pinned pre-overhaul reference windows used by `native/crosswalk.py`.

The original 60 `mqtbench` manifest entries (which had no materialized QASM and required an uninstalled vendor checkout) and legacy scorecard scripts were removed in the post-audit cleanup; they remain available in git history.
