"""Third-party recomputation of E107's headline numbers.

Deliberately standalone: standard library only, no ``src``/``scripts`` import,
no project constants.  A reviewer can run this file with any Python 3.12
interpreter against the published CSV and summary.

Usage:
    python e109_third_party_recompute.py window_effect.csv summary.json

Exit 0 iff every recomputed statistic agrees with summary.json within 1e-5
(rates are rounded to six decimals in the summary).
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

TOL = 1e-5


def load_scored(csv_path: Path) -> list[dict[str, str]]:
    rows = []
    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if not str(row["actual_status"]).startswith("EXACT"):
                continue
            if row["measured_saving"] == "" or row["error_closure"] == "":
                continue
            rows.append(row)
    return rows


def stats(rows: list[dict[str, str]]) -> dict[str, float]:
    n = len(rows)
    errors = [int(r["error_closure"]) for r in rows]
    exact = sum(int(r["exact_closure"]) for r in rows)
    pred = [int(r["pred_saving_closure"]) for r in rows]
    meas = [int(r["measured_saving"]) for r in rows]
    return {
        "rows": n,
        "exact": exact,
        "exact_rate": round(exact / n, 6),
        "mae": round(sum(abs(e) for e in errors) / n, 6),
        "rmse": round((sum(e * e for e in errors) / n) ** 0.5, 6),
        "mean_predicted": round(sum(pred) / n, 4),
        "mean_measured": round(sum(meas) / n, 4),
    }


def compare(label: str, recomputed: dict[str, float], claimed: dict) -> list[str]:
    problems = []
    for key, value in recomputed.items():
        if key not in claimed:
            problems.append(f"{label}.{key}: missing in summary")
            continue
        target = claimed[key]
        if not isinstance(target, (int, float)):
            problems.append(f"{label}.{key}: non-numeric {target!r}")
            continue
        if abs(float(value) - float(target)) > TOL:
            problems.append(f"{label}.{key}: recomputed {value} != claimed {target}")
    return problems


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    csv_path, summary_path = Path(sys.argv[1]), Path(sys.argv[2])
    rows = load_scored(csv_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    overall = stats(rows)
    by_horizon = {
        h: stats([r for r in rows if r["horizon"] == str(h)]) for h in (2, 3)
    }
    problems = compare("effect", overall, summary.get("effect", {}))
    for h, block in by_horizon.items():
        problems += compare(f"by_horizon.{h}", block, summary.get("by_horizon", {}).get(str(h), {}))

    # Independent denominator check: every row in the CSV is either scored or
    # reported as excluded; the two counts must add up to the file's data rows.
    with csv_path.open(encoding="utf-8", newline="") as handle:
        total_rows = sum(1 for _ in csv.DictReader(handle))
    if overall["rows"] + int(summary.get("excluded_non_exact", -1)) != total_rows:
        problems.append(
            f"denominator: scored {overall['rows']} + excluded "
            f"{summary.get('excluded_non_exact')} != csv rows {total_rows}"
        )

    result = {
        "recomputed": overall,
        "by_horizon": {str(k): v for k, v in by_horizon.items()},
        "csv_rows": total_rows,
        "problems": problems,
        "verdict": "MATCH" if not problems else "MISMATCH",
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
