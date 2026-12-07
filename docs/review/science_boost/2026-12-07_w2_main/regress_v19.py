"""CO-3 regression arm: re-aggregate the already-seen v19 E117 rows.

Nothing here is confirmatory.  Reads only the public v19 artefacts, produces
per_family.csv, per_cell.csv and bootstrap.csv (cluster bootstrap by circuit).
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w2_main"
V19 = ROOT / "data" / "v19" / "e117_oos_effect_prediction"

REPLICATES = 2000
SEED = 20261207
HORIZONS = (2, 3)


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def load_rows() -> list[dict]:
    preds = {}
    payload = json.loads((V19 / "predictions.json").read_text(encoding="utf-8"))
    for row in payload["rows"]:
        preds[(row["cell"], int(row["width"]), int(row["start"]))] = row
    out = []
    with (V19 / "measurements.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["cell"], int(row["width"]), int(row["start"]))
            p = preds[key]
            horizon = int(row["horizon"])
            row["prediction"] = int(p[f"pred_h{horizon}"])
            row["measured_saving"] = int(row["measured_saving"])
            row["exact_search"] = int(row["exact_search"])
            row["width"] = int(row["width"])
            row["start"] = int(row["start"])
            row["horizon"] = horizon
            row["expanded"] = int(row["expanded"])
            row["escape_depth"] = int(row["escape_depth"]) if row["escape_depth"] != "" else None
            out.append(row)
    return out


def d1_units(rows: list[dict]) -> dict:
    """Unique-window denominator: exact only if every horizon is exact."""
    groups = defaultdict(list)
    for row in rows:
        groups[(row["cell"], row["width"], row["start"])].append(row)
    per_cell = defaultdict(lambda: [0, 0])
    for (cell, _w, _s), group in groups.items():
        scored = [r for r in group if r["exact_search"] == 1]
        if len(scored) != len(HORIZONS):
            continue
        per_cell[cell][1] += 1
        if all(r["prediction"] == r["measured_saving"] for r in scored):
            per_cell[cell][0] += 1
    return per_cell


def main() -> int:
    rows = load_rows()
    censored = [r for r in rows if r["exact_search"] != 1]
    scored = [r for r in rows if r["exact_search"] == 1]

    d1 = d1_units(rows)
    d1_total_windows = sum(v[1] for v in d1.values())
    d1_total_exact = sum(v[0] for v in d1.values())

    # ---- per cell -------------------------------------------------------
    cell_rows = defaultdict(list)
    for row in scored:
        cell_rows[row["cell"]].append(row)
    cell_cens = defaultdict(int)
    for row in censored:
        cell_cens[row["cell"]] += 1

    per_cell = []
    for cell in sorted(cell_rows):
        group = cell_rows[cell]
        errors = [r["prediction"] - r["measured_saving"] for r in group]
        exact = sum(1 for e in errors if e == 0)
        w_exact, w_n = d1[cell]
        per_cell.append({
            "cell": cell,
            "family": cell.split("::")[0],
            "n_circuits": 1,
            "rows_scored": len(group),
            "rows_censored": cell_cens.get(cell, 0),
            "exact": exact,
            "exact_rate_d2": round(exact / len(group), 6),
            "windows_scored": w_n,
            "windows_exact_both_horizons": w_exact,
            "exact_rate_d1": round(w_exact / w_n, 6) if w_n else "",
            "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
            "over_prediction": sum(1 for e in errors if e > 0),
            "under_prediction": sum(1 for e in errors if e < 0),
            "max_abs_error": max(abs(e) for e in errors),
            "gates_missed_total": sum(-e for e in errors if e < 0),
            "expanded_total": sum(r["expanded"] for r in group),
        })
    write_csv(OUT / "per_cell.csv", per_cell, list(per_cell[0].keys()))

    # ---- per family -----------------------------------------------------
    fam_rows = defaultdict(list)
    for row in scored:
        fam_rows[row["family"]].append(row)
    fam_cens = defaultdict(int)
    for row in censored:
        fam_cens[row["family"]] += 1

    per_family = []
    for family in sorted(fam_rows):
        group = fam_rows[family]
        errors = [r["prediction"] - r["measured_saving"] for r in group]
        exact = sum(1 for e in errors if e == 0)
        cells = [c for c in per_cell if c["family"] == family]
        w_exact = sum(c["windows_exact_both_horizons"] for c in cells)
        w_n = sum(c["windows_scored"] for c in cells)
        per_family.append({
            "family": family,
            "arm": "regression",
            "n_circuits": len(cells),
            "rows_scored": len(group),
            "rows_censored": fam_cens.get(family, 0),
            "exact": exact,
            "exact_rate_d2": round(exact / len(group), 6),
            "windows_scored": w_n,
            "windows_exact_both_horizons": w_exact,
            "exact_rate_d1": round(w_exact / w_n, 6) if w_n else "",
            "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
            "over_prediction": sum(1 for e in errors if e > 0),
            "under_prediction": sum(1 for e in errors if e < 0),
            "max_abs_error": max(abs(e) for e in errors),
            "gates_missed_total": sum(-e for e in errors if e < 0),
            "min_cell_exact_rate_d2": min(c["exact_rate_d2"] for c in cells),
            "min_cell": min(cells, key=lambda c: c["exact_rate_d2"])["cell"],
            "row_share": round(len(group) / len(scored), 6),
        })
    # pooled + equal-family-weight rows
    errors = [r["prediction"] - r["measured_saving"] for r in scored]
    exact = sum(1 for e in errors if e == 0)
    per_family.append({
        "family": "POOLED", "arm": "regression",
        "n_circuits": len({r["cell"] for r in scored}),
        "rows_scored": len(scored), "rows_censored": len(censored),
        "exact": exact, "exact_rate_d2": round(exact / len(scored), 6),
        "windows_scored": d1_total_windows,
        "windows_exact_both_horizons": d1_total_exact,
        "exact_rate_d1": round(d1_total_exact / d1_total_windows, 6),
        "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
        "over_prediction": sum(1 for e in errors if e > 0),
        "under_prediction": sum(1 for e in errors if e < 0),
        "max_abs_error": max(abs(e) for e in errors),
        "gates_missed_total": sum(-e for e in errors if e < 0),
        "min_cell_exact_rate_d2": min(c["exact_rate_d2"] for c in per_cell),
        "min_cell": min(per_cell, key=lambda c: c["exact_rate_d2"])["cell"],
        "row_share": 1.0,
    })
    fam_only = [f for f in per_family if f["family"] != "POOLED"]
    per_family.append({
        "family": "EQUAL_FAMILY_WEIGHT", "arm": "regression",
        "n_circuits": len({r["cell"] for r in scored}),
        "rows_scored": len(scored), "rows_censored": len(censored),
        "exact": "", "exact_rate_d2": round(
            sum(f["exact_rate_d2"] for f in fam_only) / len(fam_only), 6),
        "windows_scored": d1_total_windows,
        "windows_exact_both_horizons": d1_total_exact,
        "exact_rate_d1": round(
            sum(f["exact_rate_d1"] for f in fam_only) / len(fam_only), 6),
        "mae": round(sum(f["mae"] for f in fam_only) / len(fam_only), 6),
        "over_prediction": sum(f["over_prediction"] for f in fam_only),
        "under_prediction": sum(f["under_prediction"] for f in fam_only),
        "max_abs_error": max(f["max_abs_error"] for f in fam_only),
        "gates_missed_total": sum(f["gates_missed_total"] for f in fam_only),
        "min_cell_exact_rate_d2": min(c["exact_rate_d2"] for c in per_cell),
        "min_cell": min(per_cell, key=lambda c: c["exact_rate_d2"])["cell"],
        "row_share": "",
    })
    write_csv(OUT / "per_family.csv", per_family, list(per_family[0].keys()))

    # ---- cluster bootstrap by circuit ------------------------------------
    rng = random.Random(SEED)
    by_family = defaultdict(list)
    for cell in per_cell:
        by_family[cell["family"]].append(cell)

    def draw(cells: list[dict]) -> tuple[float, float, float]:
        """returns (rate_d2, rate_d1, min_cell_rate_d2) for one resample."""
        n2 = e2 = n1 = e1 = 0
        worst = 1.0
        for _ in range(len(cells)):
            c = rng.choice(cells)
            n2 += c["rows_scored"]
            e2 += c["exact"]
            n1 += c["windows_scored"]
            e1 += c["windows_exact_both_horizons"]
            worst = min(worst, c["exact_rate_d2"])
        return (e2 / n2 if n2 else float("nan"),
                e1 / n1 if n1 else float("nan"), worst)

    boot_rows = []
    for family in sorted(by_family):
        cells = by_family[family]
        d2, d1r, mn = [], [], []
        for _ in range(REPLICATES):
            a, b, c = draw(cells)
            d2.append(a)
            d1r.append(b)
            mn.append(c)
        point = next(f for f in per_family if f["family"] == family)
        boot_rows.append({
            "arm": "regression", "family": family, "statistic": "exact_rate_d2",
            "unit": "circuit", "stratification": "within_family",
            "replicates": REPLICATES, "n_clusters": len(cells),
            "point": point["exact_rate_d2"],
            "ci_lo": round(sorted(d2)[int(0.025 * REPLICATES)], 6),
            "ci_hi": round(sorted(d2)[int(0.975 * REPLICATES)], 6),
        })
        boot_rows.append({
            "arm": "regression", "family": family, "statistic": "exact_rate_d1",
            "unit": "circuit", "stratification": "within_family",
            "replicates": REPLICATES, "n_clusters": len(cells),
            "point": point["exact_rate_d1"],
            "ci_lo": round(sorted(d1r)[int(0.025 * REPLICATES)], 6),
            "ci_hi": round(sorted(d1r)[int(0.975 * REPLICATES)], 6),
        })
        boot_rows.append({
            "arm": "regression", "family": family, "statistic": "min_cell_exact_rate_d2",
            "unit": "circuit", "stratification": "within_family",
            "replicates": REPLICATES, "n_clusters": len(cells),
            "point": point["min_cell_exact_rate_d2"],
            "ci_lo": round(sorted(mn)[int(0.025 * REPLICATES)], 6),
            "ci_hi": round(sorted(mn)[int(0.975 * REPLICATES)], 6),
        })
    # pooled, stratified by family
    pool2, pool1, poolmin = [], [], []
    for _ in range(REPLICATES):
        n2 = e2 = n1 = e1 = 0
        worst = 1.0
        for family in sorted(by_family):
            cells = by_family[family]
            for _ in range(len(cells)):
                c = rng.choice(cells)
                n2 += c["rows_scored"]
                e2 += c["exact"]
                n1 += c["windows_scored"]
                e1 += c["windows_exact_both_horizons"]
                worst = min(worst, c["exact_rate_d2"])
        pool2.append(e2 / n2)
        pool1.append(e1 / n1)
        poolmin.append(worst)
    pooled = next(f for f in per_family if f["family"] == "POOLED")
    for stat, series, point in (
            ("exact_rate_d2", pool2, pooled["exact_rate_d2"]),
            ("exact_rate_d1", pool1, pooled["exact_rate_d1"]),
            ("min_cell_exact_rate_d2", poolmin, pooled["min_cell_exact_rate_d2"])):
        boot_rows.append({
            "arm": "regression", "family": "POOLED", "statistic": stat,
            "unit": "circuit", "stratification": "within_family",
            "replicates": REPLICATES,
            "n_clusters": len({r["cell"] for r in scored}),
            "point": point,
            "ci_lo": round(sorted(series)[int(0.025 * REPLICATES)], 6),
            "ci_hi": round(sorted(series)[int(0.975 * REPLICATES)], 6),
        })
    write_csv(OUT / "bootstrap.csv", boot_rows, list(boot_rows[0].keys()))

    print(json.dumps({
        "rows_scored": len(scored), "rows_censored": len(censored),
        "unique_windows": d1_total_windows, "rows": len(rows),
        "min_cell": min(per_cell, key=lambda c: c["exact_rate_d2"]),
        "per_family": per_family,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
