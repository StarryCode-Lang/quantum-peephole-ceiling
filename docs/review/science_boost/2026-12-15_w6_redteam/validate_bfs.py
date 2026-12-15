"""W6 red team (round 31): validate the independent BFS against frozen rows.

Baseline mode (no semantic edges) must reproduce the frozen
``escape_depth`` / ``best_cost`` / status of ``data/v18/e107_effect_size_law/
window_effect.csv`` and ``data/v19/e117_oos_effect_prediction/measurements.csv``.
Only then is a difference in the semantic-augmented mode attributable to the
extra edges.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "scripts", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import semantic_move_probe as probe  # noqa: E402


def main() -> int:
    from experiments.e45_development_grid.run import RULE_LIBRARY

    probe.RULE_LIBRARY = RULE_LIBRARY

    v18 = {}
    with (ROOT / "data/v18/e107_effect_size_law/window_effect.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            v18[(row["panel"], row["circuit"], int(row["window_width"]),
                 int(row["window_start"]), int(row["horizon"]))] = row
    v19 = {}
    with (ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            v19[(row["cell"], int(row["width"]), int(row["start"]), int(row["horizon"]))] = row

    checks = []
    mismatches = []
    # v18: only the first 400 windows of the grid, deterministic order
    for key, width, start, state in probe.v18_windows()[:400]:
        panel, circuit = key.split("::", 1)
        for horizon in (2, 3):
            frozen = v18.get((panel, circuit, width, start, horizon))
            if frozen is None:
                continue
            got = probe.bfs(state, horizon, semantic=False)
            expected_status = frozen["actual_status"]
            expected_depth = frozen["escape_depth"]
            expected_best = frozen["best_cost"]
            ok = (got["status"] == expected_status
                  and str(got["escape_depth"] or "") == expected_depth
                  and str(got["best_cost"]) == expected_best)
            checks.append(ok)
            if not ok:
                mismatches.append({"panel": "v18", "circuit": key, "width": width,
                                   "start": start, "horizon": horizon,
                                   "frozen": [expected_status, expected_depth, expected_best],
                                   "got": [got["status"], got["escape_depth"], got["best_cost"]]})
    for key, width, start, state in probe.v19_windows()[:400]:
        for horizon in (2, 3):
            frozen = v19.get((key, width, start, horizon))
            if frozen is None:
                continue
            got = probe.bfs(state, horizon, semantic=False)
            ok = (got["status"] == frozen["status"]
                  and str(got["escape_depth"] or "") == frozen["escape_depth"]
                  and str(got["best_cost"]) == frozen["best_cost"])
            checks.append(ok)
            if not ok:
                mismatches.append({"panel": "v19", "circuit": key, "width": width,
                                   "start": start, "horizon": horizon,
                                   "frozen": [frozen["status"], frozen["escape_depth"], frozen["best_cost"]],
                                   "got": [got["status"], got["escape_depth"], got["best_cost"]]})

    summary = {
        "rows_checked": len(checks),
        "rows_matching_frozen": sum(checks),
        "mismatches": len(mismatches),
        "first_mismatches": mismatches[:10],
    }
    (HERE / "bfs_validation.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
