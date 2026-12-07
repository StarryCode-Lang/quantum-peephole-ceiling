"""Write protocol_e125.json (preregistration) for CO-3.

Phase 0 only: computes input hashes and writes the frozen protocol.  No
confirmatory measurement is performed or read by this script.  Run it first;
its own sha256 is recorded in protocol_e125.sha256.txt.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w2_main"

V19 = ROOT / "data" / "v19" / "e117_oos_effect_prediction"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    protocol = {
        "experiment_id": "E125_OOS_PER_FAMILY_PER_CELL_RETEST_2026_12_07",
        "round": 30,
        "workstream": "W2-main",
        "action_id": "CO-3",
        "preregistered": True,
        "preregistration_order": (
            "this file is written and hashed by write_protocol.py before any "
            "confirmatory measurement is executed or read; the regression arm "
            "reads only the already-public v19 E117 artefacts"
        ),
        "motivated_by": [
            "W6b E117-01 (37352 is window x horizon, unique windows = 18676)",
            "W6b E117-03 (theorem7 and iqp are exact by construction; cnot_dihedral carries the test)",
            "W6b E117-05 (pooled 0.9799 hides per-cell min 0.8598 and slice 0.8459)",
            "W6b E117-02 (37352 rows are ~60 circuits; effective n is circuit-level)",
        ],
        "hypotheses": {
            "H1": (
                "The E107 neutral-prefix closure predicts the exact horizon saving "
                "with per-family exact rate >= 0.90 on circuits that never "
                "participated in its design."
            ),
            "H2": (
                "The same closure keeps every individual circuit cell at "
                "exact rate >= 0.85 on those circuits."
            ),
        },
        "alternative_explanations": {
            "A1_structural_triviality": (
                "Two of the three E117 families (theorem7, iqp) are exact for this "
                "predictor by construction, so a pooled rate near 1.0 is produced "
                "without any predictive skill on a hard family."
            ),
            "A2_pooling_masking": (
                "A pooled rate near 1.0 can coexist with per-cell rates below the "
                "threshold because the weakest family is also the largest."
            ),
            "A3_denominator_inflation": (
                "The apparent sample size comes from sliding windows over a few "
                "circuits and from counting each window once per horizon."
            ),
            "A4_one_sided_bound": (
                "over_prediction == 0 is a structural property of a lower-bound "
                "predictor and is also satisfied by the trivial constant 0, so it "
                "carries no discriminating evidence."
            ),
        },
        "target_quantities": {
            "primary": "exact rate of predicted horizon saving vs measured exact optimum, per family",
            "secondary": [
                "per-cell (per-circuit) exact rate and its minimum",
                "MAE in gates per family and per cell",
                "misprediction cost in gates and in search expansions",
            ],
            "exact_definition": "prediction == measured_saving on a scored row",
            "scored_row": "measurement status starts with EXACT (non-EXACT rows are censored, counted, never silently dropped)",
        },
        "denominators": {
            "D1_unique_windows": (
                "one unit per unique (cell, width, start); a window counts as exact "
                "only if BOTH horizons are exact"
            ),
            "D2_window_x_horizon": (
                "one unit per (cell, width, start, horizon) row, i.e. the E117 "
                "headline convention"
            ),
            "reporting_rule": (
                "every rate is reported under both denominators; a threshold is "
                "evaluated under D2 (the convention the threshold was written in) "
                "and D1 is reported alongside it"
            ),
        },
        "independent_sampling_unit": {
            "unit": "circuit (cell)",
            "rationale": (
                "windows are nested inside circuits and overlap in gates; the "
                "circuit is the only independent unit"
            ),
            "clustering": "all confidence intervals resample circuits, never windows",
        },
        "baselines": {
            "B0_zero_gain": "predict 0 for every window",
            "B1_pair_only": (
                "greedy reduction restricted to the engine's pair actions "
                "(_pair_actions), no Quartz rule and no exchange action, same "
                "horizon budget, no neutral expansion"
            ),
            "B2_existing_closure": (
                "the E107 neutral-prefix closure verbatim, rule_scope e44_core_v1, "
                "neutral cap 64 - this is the treatment arm, reported as the reference"
            ),
            "B3_equal_budget_search": (
                "cost arm, not an accuracy arm: the exact horizon search is the "
                "ground truth, so its accuracy is 1.0 by definition; what is "
                "compared is the expansion budget the search needs per window "
                "against the state cost the predictor spends"
            ),
            "misprediction_cost": (
                "for every non-exact row report gates_missed = measured - predicted "
                "(>= 0) and the search expansions that would have been needed to "
                "recover it; report the per-family and total gate cost"
            ),
        },
        "thresholds": {
            "T1_per_family_exact_min": 0.90,
            "T2_per_cell_exact_min": 0.85,
            "T3_bootstrap_replicates": 2000,
            "T4_bootstrap_stratification": "circuits resampled with replacement inside each family",
            "T5_interval_reported": "95 percent percentile interval of the cluster bootstrap",
            "T6_over_prediction": (
                "not a pass criterion; reported as a diagnostic only, per W6b E117-06"
            ),
            "frozen": True,
            "no_post_hoc_change": (
                "no threshold, family, width, horizon or window cap may be changed "
                "after this file is hashed"
            ),
        },
        "known_counterexample_families": {
            "cnot_dihedral": (
                "the only family with non-trivial difficulty in E117; per-family "
                "0.9645, worst cell cnot_dihedral::n6_s3 = 0.8598, worst slice "
                "cnot n6 width 16 = 0.8459"
            ),
            "theorem7": (
                "adversarial for a greedy closure in principle, but measured saving "
                "only takes {0,2,4} and the closure is exact on all 5360 E117 rows"
            ),
            "iqp": "4 errors in 10976 E117 rows",
        },
        "arms": {
            "regression": {
                "data": "data/v19/e117_oos_effect_prediction/{measurements.csv,predictions.json}",
                "role": "re-aggregation and re-analysis of rows already seen; "
                        "cannot be used as confirmatory evidence",
                "circuits": 60,
                "families": ["cnot_dihedral", "iqp", "theorem7"],
            },
            "confirmatory": {
                "data": "newly generated circuits, written to new_circuits.csv with hashes",
                "rule": (
                    "new circuits only: same families, sizes and widths, but seeds "
                    "and sizes that never appeared in E117 or in the E107 panel"
                ),
                "families": {
                    "cnot_dihedral": {"sizes": [6, 8, 10, 12], "seeds": [5, 6, 7]},
                    "iqp": {"sizes": [6, 8, 10, 12], "seeds": [5, 6, 7]},
                    "theorem7": {
                        "sizes": [14, 16],
                        "seeds": [0],
                        "note": "make_theorem7_hardness_family takes no seed; new "
                                "circuits are obtained from sizes absent from E117 "
                                "(E117 used 6, 8, 10, 12)",
                    },
                },
                "widths": [4, 6, 8, 16],
                "horizons": [2, 3],
                "max_windows_per_cell": 40,
                "window_rule": "stride = ceil(available / max_windows_per_cell), starts 0, stride, 2*stride, ...",
                "disjointness_check": (
                    "every new circuit's canonical QASM sha256 is compared against "
                    "the 60 E117 circuits; any collision aborts the arm"
                ),
            },
        },
        "slices": {
            "S1_family": "cnot_dihedral / iqp / theorem7",
            "S2_cell": "one circuit",
            "S3_width": "4 / 6 / 8 / 16",
            "S4_horizon": "2 / 3",
            "S5_nonzero_saving": "measured_saving > 0",
            "S6_alternative_template": (
                "measured escape_depth >= 1, i.e. the exact optimum is not reachable "
                "inside the greedy prefix basin and an alternative template exists"
            ),
            "S7_rule_library_migration": (
                "the closure re-run with rule_scope 'full' instead of 'e44_core_v1' "
                "on the cnot_dihedral confirmatory cells of width 4 and 6"
            ),
        },
        "sample_caps": {
            "new_circuits_max": 26,
            "windows_per_cell_width_max": 40,
            "unique_windows_max": 4000,
            "rows_max": 8000,
        },
        "power_and_precision": {
            "target": "95 percent cluster-bootstrap half-width <= 0.05 on the cnot_dihedral family exact rate",
            "achieved_by": "12 new cnot_dihedral circuits x 4 widths x <=40 windows",
            "if_not_met": "report the achieved half-width as a precision shortfall; "
                          "the pass/fail thresholds T1/T2 are not relaxed",
        },
        "budget": {
            "wall_minutes_max": 25,
            "workers": 4,
            "state_budget": 20000,
            "time_budget_seconds_per_search": 30.0,
        },
        "stopping_rules": {
            "R1": "stop when every planned new circuit, width and window has been measured",
            "R2": "stop early if the confirmatory wall budget is exhausted; report the "
                  "censored and unmeasured counts explicitly and mark the arm PARTIAL",
            "R3": "abort the arm on any QASM hash collision with an E117 circuit",
            "R4": "no arm may be extended after the first measurement row is written",
        },
        "censoring": {
            "rule": "rows whose measurement status does not start with EXACT are excluded "
                    "from the denominator and counted separately per family, cell, width and horizon",
            "no_silent_drop": True,
        },
        "failure_handling": (
            "a threshold that is not met is reported as NOT MET; the family, cell or "
            "slice is not re-sampled and no threshold is moved"
        ),
        "inputs": {
            "v19_measurements_csv": sha256_file(V19 / "measurements.csv"),
            "v19_predictions_json": sha256_file(V19 / "predictions.json"),
            "v19_protocol_e117_json": sha256_file(V19 / "protocol_e117.json"),
            "rule_library": sha256_file(
                ROOT / "data" / "v13" / "e43_quartz_rule_import"
                / "generation_a" / "rule_library.json"),
            "driver_e107_closure": sha256_file(ROOT / "scripts" / "e107_effect_size_law.py"),
            "driver_e117": sha256_file(ROOT / "scripts" / "e117_oos_effect_prediction.py"),
            "engine_certified_landscape": sha256_file(
                ROOT / "src" / "optimisation" / "certified_landscape.py"),
            "generator_v2": sha256_file(ROOT / "src" / "circuits" / "generator_v2.py"),
            "hardness_families": sha256_file(ROOT / "src" / "circuits" / "hardness_families.py"),
            "real_benchmarks": sha256_file(ROOT / "src" / "circuits" / "real_benchmarks.py"),
        },
        "deliverables": [
            "protocol_e125.json",
            "protocol_e125.sha256.txt",
            "per_family.csv",
            "per_cell.csv",
            "bootstrap.csv",
            "new_circuits.csv",
            "measurements_new.csv",
            "baselines.csv",
            "slices.csv",
            "summary.json",
            "notes.md",
            "MANIFEST.json",
        ],
        "determinism": {
            "csv": "lineterminator=\\n, newline=\"\"",
            "json": "newline=\"\", sort_keys=True, indent=2",
            "summary_json": "contains no wall-clock timestamps",
            "manifest": "sha256 of every deliverable except MANIFEST.json itself; "
                        "written last and never modified afterwards",
        },
    }
    path = OUT / "protocol_e125.json"
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(protocol, indent=2, sort_keys=True) + "\n")
    digest = sha256_file(path)
    with (OUT / "protocol_e125.sha256.txt").open("w", encoding="utf-8", newline="") as handle:
        handle.write(f"{digest}  protocol_e125.json\n")
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
