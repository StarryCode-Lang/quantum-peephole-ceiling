# Pre-overhaul baselines (`baselines/pre_overhaul/`)

This directory holds the frozen pre-refactor baseline evidence.

## Locked denominator files (read-only)

- `baseline_windows.json`, `engine_baseline.json`, `engine_window_results.csv`, `topology_edges.json` and `../benchmark_suite_v1.json` (+ `suite_qasms/`) are pre-registered evidence and must never be regenerated or overwritten. `run_circuits.py` loads `topology_edges.json` read-only.
- To prevent accidental overwrite, `run_census.py --part suite` / `--part engine` and the underlying `build_all()`, `run_engine_baselines()`, `extract_windows()`, `build_topology_edges()` refuse to overwrite these files unless explicitly given `--force` / `force=True` (normal reproduction should NOT pass `--force`). `baselines/engine_baseline.py` defines its own local `gates_to_qasm` helper and imports `load_windows` from `verification_suite/run_window_verification.py`.

## 240-circuit end-to-end baselines

- Entry point: `python baselines/run_census.py --part circuits --workers 2 --budget 240.0` (2 isolated worker processes recommended, each single-threaded BLAS/OpenMP). Resumes from `runs/baseline_census/circuit_ckpt.jsonl` and rewrites `circuit_baselines.csv` and `circuit_baselines_summary.json` from checkpoint rows; `run_census.py --part summarize` recomputes only the summary JSON.
- The one-off `repair_pyzx.py` patch script was retired and deleted after PyZX rows were re-measured with the direct PyZX gate converter in `circuit_methods.py` (PyZX errors 22 -> 0 in re-verification); normal runs only need `run_circuits.py`.
- Per circuit there are 50 rows: `orig` (logical), `Qiskit_L3_logical`, `tzap_O3_logical`, `pytket_FPO_logical`, `PyZX_full_reduce`, and Qiskit L3 routed on `{line, grid, ibm_heavy_hex}` (5 seeds each: `Qiskit_L3_routed` from `orig`, `tzap_O3_routed` from tzap O3 logical, `pytket_FPO_routed` from pytket FullPeepholeOptimise logical).
- Basis is `{cx,h,x,rz}`. Timeout rows keep `status='timeout'` or `upstream_*_timeout` with blank `cx_count` and stay in the ITT denominator (`n_attempted=240`). Timeouts are never repeatedly re-run to force success.

## Equivalence verification and the qiskit_aer 0.17.2 pitfall

- **Pitfall**: in `qiskit_aer==0.17.2`, `AerSimulator.run(circ, initial_statevector=psi)` **silently ignores** `initial_statevector` and simulates from `|0...0>` only. Early rows labelled `aer_statevector_2probes_*` / `aer_statevector_4probes_*` only tested vacuum-state overlap and are **not** multi-probe unitary verification.
- **Fix**: `EquivVerifier` in `circuit_methods.py` now prepends an explicit `QuantumCircuit.initialize(probe)` circuit before composing the candidate, batch-runs `save_statevector()`, and checks 4 probes (2 basis patterns + 2 Gaussian vectors) for `N <= 12` (`equiv_method='aer_sv_real_probes_4probes_*'`, `equiv_ok=1`). Cross-checked 40/40 positive agreement vs Qiskit `Statevector` and 200/200 adversarial negative detection vs exact `Operator`.
- All 171 circuits with `N <= 12` were re-run with this fixed verifier. Any leftover legacy vacuum labels were relabelled `aer_sv_vacuum_only_legacy` with blank `equiv_ok`. Rows with `N > 12` carry `equiv_method='unverified_large_n'` (`equiv_ok` blank).
- Summaries in `circuit_baselines_summary.json` report both the full 240-circuit ITT view (which includes unverified `status=ok` N>12 rows) and strict verified-only views (`verified_subset_summary` requiring `aer_sv_real_probes_*` + `equiv_ok=1`, and `n_le_10_subset_summary`).
