"""W6 red team (round 31): analyse the two semantic-move probe CSVs."""

from __future__ import annotations

import collections
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def as_int(value: str):
    return None if value == "" else int(value)


def analyse(panel: str, probe_csv: Path, frozen_csv: Path, key_cols: tuple[str, ...]) -> dict:
    rows = list(csv.DictReader(probe_csv.open(encoding="utf-8")))
    frozen = {}
    for row in csv.DictReader(frozen_csv.open(encoding="utf-8")):
        frozen[tuple(row[c] for c in key_cols)] = row

    depth_dirs = collections.Counter()
    cost_dirs = collections.Counter()
    families_depth = collections.Counter()
    families_cost = collections.Counter()
    frozen_mismatch = 0
    sem_higher_saving = 0
    sem_lower_saving = 0
    sum_frozen = 0
    sum_sem = 0
    examples = []

    for row in rows:
        base_d, sem_d = as_int(row["base_escape_depth"]), as_int(row["sem_escape_depth"])
        if base_d is None and sem_d is None:
            depth_dirs["both_no_escape"] += 1
        elif base_d is None:
            depth_dirs["semantic_only_escape"] += 1
        elif sem_d is None:
            depth_dirs["syntactic_only_escape"] += 1
        elif sem_d < base_d:
            depth_dirs["semantic_shallower"] += 1
        elif sem_d > base_d:
            depth_dirs["semantic_deeper"] += 1
        else:
            depth_dirs["equal"] += 1

        base_c, sem_c = as_int(row["base_best_cost"]), as_int(row["sem_best_cost"])
        cost_dirs["semantic_lower" if sem_c < base_c else
                  ("semantic_higher" if sem_c > base_c else "equal")] += 1
        if row["depth_changed"] == "1":
            families_depth[row["circuit"].split("::")[0]] += 1
        if row["cost_changed"] == "1":
            families_cost[row["circuit"].split("::")[0]] += 1

        key = (row["circuit"], row["window_width"], row["window_start"], row["horizon"])
        if panel == "v18":
            key = (row["circuit"].split("::")[1], row["window_width"],
                   row["window_start"], row["horizon"])
        frozen_row = frozen.get(key)
        if frozen_row is None:
            continue
        baseline = int(frozen_row["baseline_cost"])
        measured = int(frozen_row["measured_saving"])
        if baseline - base_c != measured:
            frozen_mismatch += 1
        sem_saving = baseline - sem_c
        sum_frozen += measured
        sum_sem += sem_saving
        if sem_saving > measured:
            sem_higher_saving += 1
            if len(examples) < 8:
                examples.append({
                    "circuit": row["circuit"], "width": row["window_width"],
                    "start": row["window_start"], "horizon": row["horizon"],
                    "frozen_measured_saving": measured, "semantic_saving": sem_saving,
                    "frozen_pred": frozen_row.get("pred_saving_closure", ""),
                    "base_depth": base_d, "sem_depth": sem_d,
                })
        elif sem_saving < measured:
            sem_lower_saving += 1

    return {
        "panel": panel,
        "rows": len(rows),
        "depth_direction": dict(sorted(depth_dirs.items())),
        "cost_direction": dict(sorted(cost_dirs.items())),
        "families_with_depth_change": dict(sorted(families_depth.items())),
        "families_with_cost_change": dict(sorted(families_cost.items())),
        "frozen_baseline_reproduction_mismatches": frozen_mismatch,
        "rows_semantic_saving_exceeds_frozen": sem_higher_saving,
        "rows_semantic_saving_below_frozen": sem_lower_saving,
        "sum_frozen_measured_saving": sum_frozen,
        "sum_semantic_saving": sum_sem,
        "examples": examples,
    }


def main() -> int:
    out = {
        "v18": analyse(
            "v18",
            HERE / "v18_semantic_probe.csv",
            ROOT / "data/v18/e107_effect_size_law/window_effect.csv",
            ("circuit", "window_width", "window_start", "horizon"),
        ),
        "v19": analyse(
            "v19",
            HERE / "v19_semantic_probe.csv",
            ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv",
            ("cell", "width", "start", "horizon"),
        ),
    }
    (HERE / "probe_analysis.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
