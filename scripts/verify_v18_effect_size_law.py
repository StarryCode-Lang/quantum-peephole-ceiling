"""Verify the v18 E107 effect-size package.

Checks, in order:
1. every file listed in MANIFEST.json hashes to the recorded sha256;
2. the raw CSV's scored rows reproduce summary.json's exact_rate / MAE /
   over-prediction count / denominator;
3. the gate criterion holds: exact_rate >= 0.90 and MAE <= 0.20;
4. summary.json contains no wall-clock field (determinism rule).

Exit 0 iff all checks pass.  Read-only.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "data" / "v18" / "e107_effect_size_law"
TOL = 1e-5


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fail(message: str) -> int:
    print(f"FAIL: {message}")
    return 1


def main() -> int:
    manifest = json.loads((PKG / "MANIFEST.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        path = PKG / name
        if not path.exists():
            return fail(f"missing {name}")
        observed = sha256(path)
        if observed != expected:
            return fail(f"hash mismatch {name}: {observed} != {expected}")

    summary = json.loads((PKG / "summary.json").read_text(encoding="utf-8"))
    if any("wall" in key.lower() or "time" in key.lower() for key in summary):
        return fail("summary.json contains a wall-clock-like top-level field")

    rows = []
    with (PKG / "window_effect.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row["actual_status"]).startswith("EXACT") and row["measured_saving"] != "":
                rows.append(row)
    n = len(rows)
    exact = sum(int(r["exact_closure"]) for r in rows)
    errors = [int(r["error_closure"]) for r in rows]
    exact_rate = round(exact / n, 6)
    mae = round(sum(abs(e) for e in errors) / n, 6)
    over = sum(1 for e in errors if e > 0)

    claimed = summary["effect"]
    if abs(exact_rate - claimed["exact_rate"]) > TOL:
        return fail(f"exact_rate {exact_rate} != {claimed['exact_rate']}")
    if abs(mae - claimed["mae"]) > TOL:
        return fail(f"mae {mae} != {claimed['mae']}")
    if n != claimed["rows"]:
        return fail(f"rows {n} != {claimed['rows']}")
    if over != claimed["over_predictions"]:
        return fail(f"over_predictions {over} != {claimed['over_predictions']}")
    if n + int(summary["excluded_non_exact"]) != int(summary["rows"]):
        return fail("scored + excluded != rows")
    if exact_rate < 0.90 or mae > 0.20:
        return fail(f"gate criterion missed: exact={exact_rate} mae={mae}")
    if over != 0:
        return fail(f"predictor over-predicts on {over} rows")

    print(json.dumps({
        "status": "PASS",
        "files_verified": len(manifest["files"]),
        "rows": n,
        "exact_rate": exact_rate,
        "mae": mae,
        "over_predictions": over,
        "excluded_non_exact": summary["excluded_non_exact"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
