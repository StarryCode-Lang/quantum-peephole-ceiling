"""W6 red team (round 31): targeted cross-checks.

1. v18-only adjacent-pair census (to compare with the controller's C29 numbers).
2. The fredkin_n3 rows named in C29, re-verified independently.
3. C26 / C26-OOS degradation: what happens to the published exact rate and the
   "0 over-prediction" claim when the ground-truth saving is recomputed under
   the semantic move set.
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
from semantic_oracle import gate_key, semantic_commutes  # noqa: E402
from src.optimisation.certified_landscape import _commutes  # noqa: E402


def v18_only_census() -> dict:
    from e107_effect_size_law import load_panel

    states, _ = load_panel()
    total = 0
    refused_but_commuting = 0
    accepted_but_not_commuting = 0
    classes: dict[str, int] = {}
    for key in sorted(states):
        gates = states[key].gates
        for i in range(len(gates) - 1):
            left, right = gates[i], gates[i + 1]
            total += 1
            engine = _commutes(left, right) is not None
            exact, phase, _d, _p = semantic_commutes(gate_key(left), gate_key(right))
            if engine and not phase:
                accepted_but_not_commuting += 1
            if not engine and phase:
                refused_but_commuting += 1
                if left.name == "cx" and right.name == "cx":
                    if left.qubits[0] == right.qubits[0] and left.qubits[1] != right.qubits[1]:
                        classes["cx_cx_same_control"] = classes.get("cx_cx_same_control", 0) + 1
                    elif left.qubits[1] == right.qubits[1] and left.qubits[0] != right.qubits[0]:
                        classes["cx_cx_same_target"] = classes.get("cx_cx_same_target", 0) + 1
                    elif left.qubits == right.qubits:
                        classes["cx_cx_identical"] = classes.get("cx_cx_identical", 0) + 1
                    else:
                        classes["cx_cx_other"] = classes.get("cx_cx_other", 0) + 1
                else:
                    zero = (left.name == "rz" and left.angle == 0.0) or \
                           (right.name == "rz" and right.angle == 0.0)
                    label = "rz0_identity" if zero else f"{left.name}_{right.name}"
                    classes[label] = classes.get(label, 0) + 1
    return {
        "circuits": len(states),
        "adjacent_pairs": total,
        "engine_refused_but_semantically_commuting": refused_but_commuting,
        "refused_fraction": round(refused_but_commuting / total, 6),
        "engine_accepted_but_not_commuting": accepted_but_not_commuting,
        "classes": dict(sorted(classes.items())),
    }


def fredkin_check() -> list[dict]:
    from e107_effect_size_law import load_panel
    from experiments.e46_window_landscape.run import window_state

    states, _ = load_panel()
    state = states["qasmbench::fredkin_n3"]
    out = []
    for width in (4, 6, 8, 16):
        window = window_state(state, 0, width)
        for horizon in (2, 3):
            base = probe.bfs(window, horizon, semantic=False)
            sem = probe.bfs(window, horizon, semantic=True)
            out.append({
                "circuit": "qasmbench::fredkin_n3", "width": width, "start": 0,
                "horizon": horizon,
                "base_status": base["status"], "base_depth": base["escape_depth"],
                "base_best": base["best_cost"],
                "sem_status": sem["status"], "sem_depth": sem["escape_depth"],
                "sem_best": sem["best_cost"],
                "root_semantic_edges": probe.root_semantic_edges(window),
            })
    return out


def c26_degradation() -> dict:
    """Published exact rate vs exact rate under the semantic ground truth."""
    preds = json.loads(
        (ROOT / "data/v19/e117_oos_effect_prediction/predictions.json").read_text(encoding="utf-8"))
    pred_index = {}
    for item in preds.get("rows", []):
        for horizon in (2, 3):
            pred_index[(item["cell"], int(item["width"]), int(item["start"]),
                        horizon)] = int(item[f"pred_h{horizon}"])
    frozen = {}
    for row in csv.DictReader(
            (ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv").open(encoding="utf-8")):
        frozen[(row["cell"], int(row["width"]), int(row["start"]), int(row["horizon"]))] = row

    rows = list(csv.DictReader((HERE / "v19_semantic_probe.csv").open(encoding="utf-8")))
    exact_frozen = 0
    exact_semantic = 0
    over_semantic = 0
    n = 0
    flips = []
    for row in rows:
        key = (row["circuit"], int(row["window_width"]), int(row["window_start"]),
               int(row["horizon"]))
        f = frozen[key]
        pred = pred_index[key]
        baseline = int(f["baseline_cost"])
        measured = int(f["measured_saving"])
        sem_saving = baseline - int(row["sem_best_cost"])
        n += 1
        if pred == measured:
            exact_frozen += 1
        if pred == sem_saving:
            exact_semantic += 1
        if pred > sem_saving:
            over_semantic += 1
        if (pred == measured) != (pred == sem_saving) and len(flips) < 10:
            flips.append({"cell": row["circuit"], "width": row["window_width"],
                          "start": row["window_start"], "horizon": row["horizon"],
                          "pred": pred, "frozen_measured": measured,
                          "semantic_saving": sem_saving})
    return {
        "sample_rows": n,
        "exact_rate_frozen_ground_truth": round(exact_frozen / n, 6),
        "exact_rate_semantic_ground_truth": round(exact_semantic / n, 6),
        "over_predictions_under_semantic": over_semantic,
        "flips": flips,
        "note": ("the sample is restricted to windows whose root listing carries a "
                 "semantic-only adjacent exchange, so it is an upper bound on the "
                 "damage rate, not a panel-wide rate"),
    }


def main() -> int:
    from experiments.e45_development_grid.run import RULE_LIBRARY

    probe.RULE_LIBRARY = RULE_LIBRARY
    out = {
        "v18_only_census": v18_only_census(),
        "fredkin_recheck": fredkin_check(),
        "c26_oos_degradation": c26_degradation(),
    }
    (HERE / "targeted_checks.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
