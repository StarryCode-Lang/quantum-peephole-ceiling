"""E131 correction pass.

(1) Re-run the panel cell ``qasmbench::fredkin_n3`` (width 4 and 6, start 0,
    horizon 2 and 3) in both arms and against the frozen engine.
(2) Split the semantic-only adjacent pairs into subclasses, separating the
    ``cx|cx`` same-control/different-target and different-control/same-target
    families from the *identical gate* family (which the state_hash criterion
    removes) and from the ``rz(0)`` identity degeneracy.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    _commutes, _state_from_splice, legal_actions, search_landscape_horizons_compact,
)

from w2_semantic_exchange import (  # noqa: E402
    OUT, RULE_SCOPE, _children, bfs_escape, load_panel_states, semantic_commutes,
    witness_is_sound, write_csv, write_json,
)

TARGET_CELL = "qasmbench::fredkin_n3"
TARGET_WIDTHS = (4, 6)
TARGET_START = 0
TARGET_HORIZONS = (2, 3)


def classify(left, right) -> str:
    if left.name == "cx" and right.name == "cx":
        if left.qubits == right.qubits:
            return "cx_identical"
        if left.qubits[0] == right.qubits[0]:
            return "cx_same_control_diff_target"
        if left.qubits[1] == right.qubits[1]:
            return "cx_diff_control_same_target"
        return "cx_other"
    if left.name == "cz" and right.name == "cz":
        return "cz_identical" if set(left.qubits) == set(right.qubits) else "cz_shared_qubit"
    if {left.name, right.name} == {"cz", "cx"}:
        return "cz_cx"
    if {left.name, right.name} == {"cz", "swap"}:
        return "cz_swap"
    for gate in (left, right):
        if gate.name in {"rx", "ry", "rz"} and (gate.angle is None or gate.angle == 0.0):
            return "rotation_identity_degenerate"
    return "other"


def fredkin_panel(states: dict[str, Any]) -> list[dict[str, Any]]:
    state = states[TARGET_CELL]
    rows: list[dict[str, Any]] = []
    for width in TARGET_WIDTHS:
        window = window_state(state, TARGET_START, width)
        listing = " ".join(
            f"{g.name}({','.join(map(str, g.qubits))})"
            + (f"[{g.angle:g}]" if g.angle is not None else "")
            for g in window.gates
        )
        engine_syn = len(legal_actions(window, RULE_LIBRARY, RULE_SCOPE))
        own_syn = len(_children(window, "syn"))
        own_sem = len(_children(window, "sem"))
        for horizon in TARGET_HORIZONS:
            engine = search_landscape_horizons_compact(
                window, RULE_LIBRARY, (horizon,), state_budget=20000,
                rule_scope=RULE_SCOPE, time_budget_seconds=30.0,
            )[str(horizon)]
            syn = bfs_escape(window, "syn", horizon)
            sem = bfs_escape(window, "sem", horizon)
            rows.append({
                "cell": TARGET_CELL, "width": width, "start": TARGET_START,
                "horizon": horizon, "listing": listing,
                "window_state_sha256": window.state_hash,
                "baseline_cost": window.cost,
                "engine_status": engine["status"],
                "engine_escape_depth": engine["escape_depth"],
                "engine_best_cost": engine["best_cost"],
                "engine_states_seen": engine["states_seen"],
                "engine_resource": engine["resource_status"],
                "syn_status": syn["status"], "syn_depth": syn["escape_depth"],
                "syn_best_cost": syn["best_cost"], "syn_states": syn["states_seen"],
                "sem_status": sem["status"], "sem_depth": sem["escape_depth"],
                "sem_best_cost": sem["best_cost"], "sem_states": sem["states_seen"],
                "sem_path": "|".join(sem["path_rules"]),
                "sem_witness_sound": int(witness_is_sound(window, sem["path"])) if sem["path"] else "",
                "engine_legal_actions": engine_syn,
                "own_syn_actions": own_syn, "own_sem_actions": own_sem,
                "delta_sem_minus_syn": own_sem - own_syn,
                "syn_matches_engine_actions": int(own_syn == engine_syn),
                "syn_matches_engine_depth": int(syn["escape_depth"] == engine["escape_depth"]),
            })
    return rows


def subclass_census(states: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    affected = list(csv.DictReader((OUT / "affected_windows.csv").open(encoding="utf-8")))
    pair_counts: Counter[str] = Counter()
    window_counts: Counter[str] = Counter()
    noop_counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    for row in affected:
        window = window_state(states[row["cell"]], int(row["start"]), int(row["width"]))
        seen_here: set[str] = set()
        for location, (left, right) in enumerate(zip(window.gates, window.gates[1:])):
            if _commutes(left, right) is not None or not semantic_commutes(left, right):
                continue
            kind = classify(left, right)
            post = _state_from_splice(window, location, 2, (right, left))
            if post.state_hash == window.state_hash:
                noop_counts[kind] += 1
                continue
            pair_counts[kind] += 1
            seen_here.add(kind)
            rows.append({
                "cell": row["cell"], "width": row["width"], "start": row["start"],
                "location": location,
                "left": f"{left.name}({','.join(map(str, left.qubits))})",
                "right": f"{right.name}({','.join(map(str, right.qubits))})",
                "subclass": kind,
            })
        for kind in seen_here:
            window_counts[kind] += 1
    summary = {
        "affected_windows_scanned": len(affected),
        "sem_only_pairs_with_state_hash_change": dict(pair_counts),
        "windows_containing_subclass": dict(window_counts),
        "sem_only_pairs_removed_by_state_hash_criterion": dict(noop_counts),
        "note": ("cx_identical / cz_identical must be 0 in the with-change column: swapping two "
                 "identical adjacent gates yields a byte-identical listing."),
    }
    return rows, summary


def main() -> int:
    states = load_panel_states()
    fredkin = fredkin_panel(states)
    write_csv(OUT / "fredkin_panel.csv", fredkin)
    rows, summary = subclass_census(states)
    write_csv(OUT / "subclass_pairs.csv", rows)
    write_json(OUT / "subclass_summary.json", summary)
    print(json.dumps({"fredkin": fredkin, "subclass": summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
