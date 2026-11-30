"""Fail-closed verifier for the v17 QASMBench third-panel package (E105).

Every check either recomputes an aggregate from the frozen CSVs or re-hashes an
input.  A check that cannot be performed is a failure, not a skip.

Exit 0 iff all checks pass.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data" / "v17" / "e105_qasmbench_third_panel"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(name: str) -> list[dict[str, str]]:
    with (PACKAGE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    summary = json.loads((PACKAGE / "summary.json").read_text(encoding="utf-8"))
    census = read_csv("census_circuit.csv")
    windows = read_csv("window_ladder.csv")
    ladder = read_csv("ladder_summary.csv")
    control = read_csv("negative_control.csv")
    manifest = json.loads((PACKAGE / "MANIFEST.json").read_text(encoding="utf-8"))

    checks: dict[str, object] = {}

    # 1. Instance hashes: the panel is pinned, not fetched at verify time.
    instance_hashes = {p.name: sha256(p) for p in sorted((PACKAGE / "instances").glob("*.qasm"))}
    checks["instances_pinned"] = instance_hashes == manifest.get("instances")

    # 2. Census integrity: every PASS row carries a verified equivalence.
    passed = [row for row in census if row["status"] == "PASS"]
    checks["census_has_passes"] = len(passed) >= 20
    checks["pass_rows_verified_equivalent"] = all(
        row["equivalence"] == "verified_equivalent" for row in passed)

    # 3. Zero false positives at every level (soundness of the ladder).
    fp = {row["level"]: int(row["FP"]) for row in ladder}
    checks["zero_false_positive"] = all(value == 0 for value in fp.values())

    # 4. Depth exactness is 1.0 at every level.
    checks["depth_exact_everywhere"] = all(
        block["rate"] == 1.0 for block in summary["depth_exactness"].values())

    # 5. Recompute the confusion matrix from the raw window rows.
    recomputed = {}
    for level in ("L0", "L1", "L2"):
        counts = Counter(row[f"verdict_{level}"] for row in windows)
        recomputed[level] = {k: counts.get(k, 0) for k in ("TP", "FP", "FN", "TN")}
    checks["ladder_matches_raw_rows"] = all(
        recomputed[row["level"]] == {k: int(row[k]) for k in ("TP", "FP", "FN", "TN")}
        for row in ladder)

    # 6. Negative control is genuinely clean (criterion and search agree on zero).
    checks["negative_control_clean"] = all(
        row["search_status"].startswith("EXACT") and row["criterion_escape"] == "0"
        and row["search_escape"] == "0" for row in control)

    # 7. Every window row was solved exactly (no silent truncation).
    checks["all_rows_exact"] = all(row["exact"] == "1" for row in windows)

    # 8. The preregistered caps were honoured.
    per_cell = Counter((row["circuit"], row["window_width"]) for row in windows)
    checks["window_caps_honoured"] = max(per_cell.values()) <= 2 * 60  # two horizons per window

    # 9. The published aggregates match the files they claim to summarise.
    checks["summary_matches_ladder"] = (
        int(summary["ladder"]["L2"]["TP"]) == recomputed["L2"]["TP"]
        and int(summary["ladder"]["L2"]["FP"]) == recomputed["L2"]["FP"])

    ok = all(bool(value) for value in checks.values())
    report = {"package": str(PACKAGE.relative_to(ROOT)), "checks": checks, "status": "PASS" if ok else "FAIL"}
    print(json.dumps(report, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
