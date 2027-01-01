# Archived pre-registered confirmation run `conf_v1` (2027-01-01)

- Protocol snapshot: `prereg_leapfrog_snapshot.json` (live protocol at `../../prereg_leapfrog.json`).
- Frozen panel: `data/panels/leapfrog_confirm_v1.json` (SHA-256 matches `run_manifest.json` `panel_sha256`).
- Records & analyses: `ckpt.jsonl`, `ckpt_audited.jsonl`, `analysis_summary.json` (original mechanical output), `analysis_summary_prereg_original.json`, `analysis_fixed_fallback.json`, `analysis_sensitivity_l3b5_ref.json`, `reaudit_report.json`, `full_test_statistics.json`, `robust_median_and_loco.json`, `secondary_endpoints_and_crosscheck.json`, `serial_vs_3worker_sensitivity.json`, and Qiskit `#16864` pass-trace evidence JSONs.
- `circuits/*.pkl` (542 routed output circuits) are kept on the local machine for `audit_outputs` re-verification and are gitignored to keep the repository lightweight. Re-running `python -m verification_suite.leapfrog_benchmark.run --tag conf_new` regenerates fresh outputs.

See `docs/LEAPFROG_RESEARCH_AUDIT_AND_UPGRADE.md` §10 for full interpretation (primary conclusion: not Holm-significant vs strong budget-matched baselines; Holm p=9.2e-4, 19/17/0 vs fixed-seed L3_b5; 542/542 independent re-audit pass).
