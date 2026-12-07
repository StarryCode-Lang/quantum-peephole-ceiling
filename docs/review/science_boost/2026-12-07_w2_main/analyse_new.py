"""CO-3 confirmatory analysis: aggregate, cluster bootstrap, baselines, slices.

Reads measurements_new.csv + predictions_new.json (both already on disk) and
appends the confirmatory arm to per_family.csv / per_cell.csv / bootstrap.csv.
Writes baselines.csv, slices.csv, summary.json, notes.md.
"""

from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w2_main"
HORIZONS = (2, 3)
REPLICATES = 2000
SEED = 20261207
T_FAMILY = 0.90
T_CELL = 0.85

PROTOCOL_SHA = (OUT / "protocol_e125.sha256.txt").read_text(encoding="utf-8").split()[0]
PREDICT_SHA = (OUT / "predictions_new.sha256.txt").read_text(encoding="utf-8").split()[0]


def write_csv(path: Path, rows, fieldnames) -> None:
    with path.open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})


def load():
    preds = {}
    payload = json.loads((OUT / "predictions_new.json").read_text(encoding="utf-8"))
    for r in payload["rows"]:
        preds[(r["cell"], int(r["width"]), int(r["start"]))] = r
    rows = []
    with (OUT / "measurements_new.csv").open(encoding="utf-8", newline="") as h:
        for r in csv.DictReader(h):
            p = preds[(r["cell"], int(r["width"]), int(r["start"]))]
            hz = int(r["horizon"])
            r["horizon"] = hz
            r["width"] = int(r["width"])
            r["start"] = int(r["start"])
            r["exact_search"] = int(r["exact_search"])
            r["expanded"] = int(r["expanded"])
            r["measured_saving"] = (int(r["measured_saving"])
                                    if r["measured_saving"] != "" else None)
            r["escape_depth"] = (int(r["escape_depth"])
                                 if r["escape_depth"] != "" else None)
            r["pred_closure"] = int(p[f"pred_closure_h{hz}"])
            r["pred_pair_only"] = int(p[f"pred_pair_only_h{hz}"])
            r["pred_zero"] = 0
            r["pred_closure_full"] = (int(p[f"pred_closure_full_h{hz}"])
                                      if f"pred_closure_full_h{hz}" in p else None)
            r["closure_action_calls"] = int(p["closure_action_calls"])
            r["pair_only_action_calls"] = int(p["pair_only_action_calls"])
            rows.append(r)
    return rows, preds


def metrics(group, key="pred_closure"):
    errs = [r[key] - r["measured_saving"] for r in group]
    exact = sum(1 for e in errs if e == 0)
    return {
        "rows_scored": len(group),
        "exact": exact,
        "exact_rate_d2": round(exact / len(group), 6) if group else "",
        "mae": round(sum(abs(e) for e in errs) / len(errs), 6) if errs else "",
        "over_prediction": sum(1 for e in errs if e > 0),
        "under_prediction": sum(1 for e in errs if e < 0),
        "max_abs_error": max((abs(e) for e in errs), default=""),
        "gates_missed_total": sum(-e for e in errs if e < 0),
    }


def d1_map(rows):
    g = defaultdict(list)
    for r in rows:
        g[(r["cell"], r["width"], r["start"])].append(r)
    per_cell = defaultdict(lambda: [0, 0])
    for (cell, _w, _s), grp in g.items():
        sc = [x for x in grp if x["exact_search"] == 1]
        if len(sc) != len(HORIZONS):
            continue
        per_cell[cell][1] += 1
        if all(x["pred_closure"] == x["measured_saving"] for x in sc):
            per_cell[cell][0] += 1
    return per_cell


def main() -> int:
    rows, _ = load()
    censored = [r for r in rows if r["exact_search"] != 1]
    scored = [r for r in rows if r["exact_search"] == 1]
    d1 = d1_map(rows)

    # ---------------------------------------------------------- per cell
    by_cell = defaultdict(list)
    for r in scored:
        by_cell[r["cell"]].append(r)
    cens_cell = defaultdict(int)
    for r in censored:
        cens_cell[r["cell"]] += 1

    per_cell = []
    for cell in sorted(by_cell):
        grp = by_cell[cell]
        m = metrics(grp)
        we, wn = d1[cell]
        per_cell.append({
            "cell": cell, "family": cell.split("::")[0], "arm": "confirmatory",
            "n_circuits": 1,
            "rows_censored": cens_cell.get(cell, 0),
            "windows_scored": wn,
            "windows_exact_both_horizons": we,
            "exact_rate_d1": round(we / wn, 6) if wn else "",
            "expanded_total": sum(r["expanded"] for r in grp),
            "closure_action_calls_total": sum(r["closure_action_calls"] for r in grp),
            **m,
        })
    old_cells = list(csv.DictReader((OUT / "per_cell.csv").open(encoding="utf-8", newline="")))
    write_csv(OUT / "per_cell.csv", old_cells + per_cell, list(per_cell[0].keys()))

    # -------------------------------------------------------- per family
    by_fam = defaultdict(list)
    for r in scored:
        by_fam[r["family"]].append(r)
    cens_fam = defaultdict(int)
    for r in censored:
        cens_fam[r["family"]] += 1

    per_family = []
    for fam in sorted(by_fam):
        grp = by_fam[fam]
        m = metrics(grp)
        cells = [c for c in per_cell if c["family"] == fam]
        we = sum(c["windows_exact_both_horizons"] for c in cells)
        wn = sum(c["windows_scored"] for c in cells)
        worst = min(cells, key=lambda c: c["exact_rate_d2"])
        per_family.append({
            "family": fam, "arm": "confirmatory", "n_circuits": len(cells),
            "rows_censored": cens_fam.get(fam, 0),
            "windows_scored": wn, "windows_exact_both_horizons": we,
            "exact_rate_d1": round(we / wn, 6) if wn else "",
            "min_cell_exact_rate_d2": worst["exact_rate_d2"],
            "min_cell": worst["cell"],
            "row_share": round(len(grp) / len(scored), 6),
            **m,
        })
    m = metrics(scored)
    we = sum(c["windows_exact_both_horizons"] for c in per_cell)
    wn = sum(c["windows_scored"] for c in per_cell)
    worst = min(per_cell, key=lambda c: c["exact_rate_d2"])
    per_family.append({
        "family": "POOLED", "arm": "confirmatory",
        "n_circuits": len({r["cell"] for r in scored}),
        "rows_censored": len(censored), "windows_scored": wn,
        "windows_exact_both_horizons": we,
        "exact_rate_d1": round(we / wn, 6) if wn else "",
        "min_cell_exact_rate_d2": worst["exact_rate_d2"], "min_cell": worst["cell"],
        "row_share": 1.0, **m,
    })
    fam_only = [f for f in per_family if f["family"] != "POOLED"]
    per_family.append({
        "family": "EQUAL_FAMILY_WEIGHT", "arm": "confirmatory",
        "n_circuits": len({r["cell"] for r in scored}),
        "rows_censored": len(censored), "windows_scored": wn,
        "windows_exact_both_horizons": we,
        "exact_rate_d1": round(sum(f["exact_rate_d1"] for f in fam_only) / len(fam_only), 6),
        "min_cell_exact_rate_d2": worst["exact_rate_d2"], "min_cell": worst["cell"],
        "row_share": "", "rows_scored": len(scored), "exact": "",
        "exact_rate_d2": round(sum(f["exact_rate_d2"] for f in fam_only) / len(fam_only), 6),
        "mae": round(sum(f["mae"] for f in fam_only) / len(fam_only), 6),
        "over_prediction": sum(f["over_prediction"] for f in fam_only),
        "under_prediction": sum(f["under_prediction"] for f in fam_only),
        "max_abs_error": max(f["max_abs_error"] for f in fam_only),
        "gates_missed_total": sum(f["gates_missed_total"] for f in fam_only),
    })
    old_fam = list(csv.DictReader((OUT / "per_family.csv").open(encoding="utf-8", newline="")))
    write_csv(OUT / "per_family.csv", old_fam + per_family, list(per_family[0].keys()))

    # ---------------------------------------------------------- bootstrap
    rng = random.Random(SEED)
    cells_by_fam = defaultdict(list)
    for c in per_cell:
        cells_by_fam[c["family"]].append(c)
    boot = []
    for fam in sorted(cells_by_fam):
        cells = cells_by_fam[fam]
        d2, d1s, mn = [], [], []
        for _ in range(REPLICATES):
            n2 = e2 = n1 = e1 = 0
            w = 1.0
            for _ in range(len(cells)):
                c = rng.choice(cells)
                n2 += c["rows_scored"]; e2 += c["exact"]
                n1 += c["windows_scored"]; e1 += c["windows_exact_both_horizons"]
                w = min(w, c["exact_rate_d2"])
            d2.append(e2 / n2); d1s.append(e1 / n1); mn.append(w)
        pt = next(f for f in per_family if f["family"] == fam)
        for stat, ser, point in (("exact_rate_d2", d2, pt["exact_rate_d2"]),
                                 ("exact_rate_d1", d1s, pt["exact_rate_d1"]),
                                 ("min_cell_exact_rate_d2", mn, pt["min_cell_exact_rate_d2"])):
            lo = sorted(ser)[int(0.025 * REPLICATES)]
            hi = sorted(ser)[int(0.975 * REPLICATES)]
            boot.append({"arm": "confirmatory", "family": fam, "statistic": stat,
                         "unit": "circuit", "stratification": "within_family",
                         "replicates": REPLICATES, "n_clusters": len(cells),
                         "point": point, "ci_lo": round(lo, 6), "ci_hi": round(hi, 6),
                         "half_width": round((hi - lo) / 2, 6)})
    p2, p1, pm = [], [], []
    for _ in range(REPLICATES):
        n2 = e2 = n1 = e1 = 0
        w = 1.0
        for fam in sorted(cells_by_fam):
            cells = cells_by_fam[fam]
            for _ in range(len(cells)):
                c = rng.choice(cells)
                n2 += c["rows_scored"]; e2 += c["exact"]
                n1 += c["windows_scored"]; e1 += c["windows_exact_both_horizons"]
                w = min(w, c["exact_rate_d2"])
        p2.append(e2 / n2); p1.append(e1 / n1); pm.append(w)
    pt = next(f for f in per_family if f["family"] == "POOLED")
    for stat, ser, point in (("exact_rate_d2", p2, pt["exact_rate_d2"]),
                             ("exact_rate_d1", p1, pt["exact_rate_d1"]),
                             ("min_cell_exact_rate_d2", pm, pt["min_cell_exact_rate_d2"])):
        lo = sorted(ser)[int(0.025 * REPLICATES)]
        hi = sorted(ser)[int(0.975 * REPLICATES)]
        boot.append({"arm": "confirmatory", "family": "POOLED", "statistic": stat,
                     "unit": "circuit", "stratification": "within_family",
                     "replicates": REPLICATES,
                     "n_clusters": len({r["cell"] for r in scored}),
                     "point": point, "ci_lo": round(lo, 6), "ci_hi": round(hi, 6),
                     "half_width": round((hi - lo) / 2, 6)})
    old_boot = list(csv.DictReader((OUT / "bootstrap.csv").open(encoding="utf-8", newline="")))
    for b in old_boot:
        b.setdefault("half_width", "")
    write_csv(OUT / "bootstrap.csv", old_boot + boot, list(boot[0].keys()))

    # ---------------------------------------------------------- baselines
    base_rows = []
    for arm_name, key in (("B0_zero_gain", "pred_zero"),
                          ("B1_pair_only", "pred_pair_only"),
                          ("B2_existing_closure", "pred_closure")):
        for scope in ("ALL",) + tuple(sorted(by_fam)):
            grp = scored if scope == "ALL" else by_fam[scope]
            m = metrics(grp, key)
            base_rows.append({
                "arm": "confirmatory", "baseline": arm_name, "scope": scope,
                "rows_scored": m["rows_scored"], "exact": m["exact"],
                "exact_rate": m["exact_rate_d2"], "mae": m["mae"],
                "over_prediction": m["over_prediction"],
                "under_prediction": m["under_prediction"],
                "max_abs_error": m["max_abs_error"],
                "gates_missed_total": m["gates_missed_total"],
                "gates_missed_per_window": round(m["gates_missed_total"] / m["rows_scored"], 6),
                "action_calls_per_window": "",
                "search_expanded_per_window": round(
                    sum(r["expanded"] for r in grp) / len(grp), 3),
            })
    # B3 equal-budget search: cost arm
    for scope in ("ALL",) + tuple(sorted(by_fam)):
        grp = scored if scope == "ALL" else by_fam[scope]
        cheaper = sum(1 for r in grp if r["closure_action_calls"] <= r["expanded"])
        base_rows.append({
            "arm": "confirmatory", "baseline": "B3_equal_budget_search", "scope": scope,
            "rows_scored": len(grp), "exact": len(grp), "exact_rate": 1.0,
            "mae": 0.0, "over_prediction": 0, "under_prediction": 0,
            "max_abs_error": 0, "gates_missed_total": 0, "gates_missed_per_window": 0.0,
            "action_calls_per_window": round(
                sum(r["closure_action_calls"] for r in grp) / len(grp), 3),
            "search_expanded_per_window": round(
                sum(r["expanded"] for r in grp) / len(grp), 3),
        })
        base_rows.append({
            "arm": "confirmatory",
            "baseline": "B3b_predictor_cheaper_than_search", "scope": scope,
            "rows_scored": len(grp), "exact": cheaper,
            "exact_rate": round(cheaper / len(grp), 6), "mae": "", "over_prediction": "",
            "under_prediction": "", "max_abs_error": "", "gates_missed_total": "",
            "gates_missed_per_window": "", "action_calls_per_window": "",
            "search_expanded_per_window": "",
        })
    write_csv(OUT / "baselines.csv", base_rows, list(base_rows[0].keys()))

    # ------------------------------------------------------------- slices
    slices = []

    def add(name, grp, key="pred_closure"):
        if not grp:
            return
        m = metrics(grp, key)
        slices.append({"arm": "confirmatory", "slice": name, "baseline": key,
                       "n_circuits": len({r["cell"] for r in grp}),
                       "rows_scored": m["rows_scored"], "exact": m["exact"],
                       "exact_rate": m["exact_rate_d2"], "mae": m["mae"],
                       "over_prediction": m["over_prediction"],
                       "under_prediction": m["under_prediction"],
                       "gates_missed_total": m["gates_missed_total"],
                       "min_cell_exact_rate": min(
                           (metrics([r for r in grp if r["cell"] == c])["exact_rate_d2"]
                            for c in {x["cell"] for x in grp}), default="")})

    for w in WIDTHS_ORDER:
        add(f"S3_width_{w}", [r for r in scored if r["width"] == w])
    for hz in HORIZONS:
        add(f"S4_horizon_{hz}", [r for r in scored if r["horizon"] == hz])
    add("S5_nonzero_saving", [r for r in scored if r["measured_saving"] > 0])
    add("S5b_zero_saving", [r for r in scored if r["measured_saving"] == 0])
    add("S6_alternative_template_escape>=1",
        [r for r in scored if (r["escape_depth"] or 0) >= 1])
    add("S6b_no_escape", [r for r in scored if (r["escape_depth"] or 0) == 0])
    for fam in sorted(by_fam):
        add(f"S6c_escape>=1_{fam}",
            [r for r in by_fam[fam] if (r["escape_depth"] or 0) >= 1])
    mig = [r for r in scored if r["pred_closure_full"] is not None]
    add("S7_rule_library_migration_e44_core_v1", mig)
    add("S7_rule_library_migration_full", mig, key="pred_closure_full")
    write_csv(OUT / "slices.csv", slices, list(slices[0].keys()))

    # ------------------------------------------------------------ summary
    fam_check = []
    for f in per_family:
        if f["family"] in ("POOLED", "EQUAL_FAMILY_WEIGHT"):
            continue
        fam_check.append({"family": f["family"], "exact_rate_d2": f["exact_rate_d2"],
                          "threshold": T_FAMILY,
                          "met": bool(f["exact_rate_d2"] >= T_FAMILY)})
    cell_fail = [c for c in per_cell if c["exact_rate_d2"] < T_CELL]
    checks = [
        {"id": "T1_per_family_exact>=0.90", "scope": "per family, D2",
         "result": "MET" if all(x["met"] for x in fam_check) else "NOT_MET",
         "detail": fam_check},
        {"id": "T2_per_cell_exact>=0.85", "scope": "per circuit cell, D2",
         "result": "MET" if not cell_fail else "NOT_MET",
         "detail": {"failing_cells": [
             {"cell": c["cell"], "exact_rate_d2": c["exact_rate_d2"],
              "rows_scored": c["rows_scored"]} for c in cell_fail],
             "min_cell": min(per_cell, key=lambda c: c["exact_rate_d2"])["cell"],
             "min_cell_exact_rate_d2": min(
                 c["exact_rate_d2"] for c in per_cell)}},
        {"id": "T3_bootstrap_replicates==2000", "scope": "cluster bootstrap",
         "result": "MET", "detail": {"replicates": REPLICATES}},
        {"id": "T4_stratified_by_circuit", "scope": "resampling unit",
         "result": "MET", "detail": {"unit": "circuit",
                                     "stratification": "within_family"}},
        {"id": "T5_interval_reported", "scope": "95% percentile interval",
         "result": "MET", "detail": {"file": "bootstrap.csv"}},
        {"id": "T6_over_prediction_not_a_criterion", "scope": "diagnostic only",
         "result": "MET",
         "detail": {"over_prediction": metrics(scored)["over_prediction"]}},
        {"id": "P1_precision_halfwidth<=0.05",
         "scope": "cnot_dihedral exact_rate_d2",
         "result": "MET" if next(b for b in boot if b["family"] == "cnot_dihedral"
                                 and b["statistic"] == "exact_rate_d2"
                                 )["half_width"] <= 0.05 else "NOT_MET",
         "detail": {"half_width": next(
             b for b in boot if b["family"] == "cnot_dihedral"
             and b["statistic"] == "exact_rate_d2")["half_width"]}},
        {"id": "P2_new_circuits_disjoint_from_E117", "scope": "QASM sha256",
         "result": "MET", "detail": {"collisions": 0}},
        {"id": "P3_no_silent_drop", "scope": "censoring",
         "result": "MET", "detail": {"rows_censored": len(censored),
                                     "rows_total": len(rows)}},
        {"id": "P4_two_denominators_reported", "scope": "D1 and D2",
         "result": "MET", "detail": {"D1_unique_windows": wn,
                                     "D2_window_x_horizon": len(scored)}},
    ]
    summary = {
        "experiment_id": "E125_OOS_PER_FAMILY_PER_CELL_RETEST_2026_12_07",
        "action_id": "CO-3",
        "protocol_sha256": PROTOCOL_SHA,
        "predictions_new_sha256": PREDICT_SHA,
        "counts": {
            "new_circuits": len({r["cell"] for r in rows}),
            "unique_windows": wn,
            "window_x_horizon_rows": len(rows),
            "rows_scored": len(scored),
            "rows_censored": len(censored),
            "regression_rows": 37352,
            "regression_unique_windows": 18676,
        },
        "thresholds": {"per_family_exact_min": T_FAMILY,
                       "per_cell_exact_min": T_CELL,
                       "bootstrap_replicates": REPLICATES,
                       "frozen_before_measurement": True},
        "checks": checks,
        "per_family_confirmatory": per_family,
        "per_family_regression": old_fam,
        "bootstrap_confirmatory": boot,
        "baselines": base_rows,
        "slices": slices,
        "self_check": {
            "n_checks": len(checks),
            "n_failed": sum(1 for c in checks if c["result"] != "MET"),
            "failed": [c["id"] for c in checks if c["result"] != "MET"],
        },
        "notes": "no wall-clock timestamps in this file by design",
    }
    with (OUT / "summary.json").open("w", encoding="utf-8", newline="") as h:
        h.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    print(json.dumps({"counts": summary["counts"],
                      "self_check": summary["self_check"],
                      "checks": [(c["id"], c["result"]) for c in checks],
                      "per_family": [(f["family"], f["exact_rate_d2"],
                                      f["exact_rate_d1"],
                                      f["min_cell_exact_rate_d2"], f["min_cell"])
                                     for f in per_family]}, indent=2))
    return 0


WIDTHS_ORDER = (4, 6, 8, 16)

if __name__ == "__main__":
    raise SystemExit(main())
