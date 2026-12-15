"""Independent re-verification of the single real-panel disagreement, and an
action-count self-check on affected windows (windows that provably contain an
adjacent pair the frozen ``_commutes`` rejects and the matrix oracle accepts).
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    legal_actions, search_landscape_horizons_compact,
)

from w2_semantic_exchange import (  # noqa: E402
    OUT, RULE_SCOPE, _children, bfs_escape, load_panel_states, witness_is_sound,
    write_csv, write_json,
)


def main() -> int:
    states = load_panel_states()

    # --- action-count self-check on AFFECTED windows -------------------------
    affected = list(csv.DictReader((OUT / "affected_windows.csv").open(encoding="utf-8")))
    by_cell: dict[str, list[dict[str, str]]] = {}
    for row in affected:
        by_cell.setdefault(row["cell"], []).append(row)
    picks: list[dict[str, str]] = []
    for cell in sorted(by_cell)[:6]:
        picks.append(sorted(by_cell[cell], key=lambda r: (int(r["width"]), int(r["start"])))[0])

    check_rows = []
    for row in picks:
        window = window_state(states[row["cell"]], int(row["start"]), int(row["width"]))
        engine = len(legal_actions(window, RULE_LIBRARY, RULE_SCOPE))
        syn = len(_children(window, "syn"))
        sem = len(_children(window, "sem"))
        check_rows.append({
            "cell": row["cell"], "width": row["width"], "start": row["start"],
            "window_state_sha256": window.state_hash,
            "sem_only_pairs_root": row["sem_only_pairs_root"],
            "engine_legal_actions": engine,
            "own_syn_actions": syn,
            "own_sem_actions": sem,
            "delta_sem_minus_syn": sem - syn,
            "syn_matches_engine": int(syn == engine),
        })
    write_csv(OUT / "action_count_selfcheck.csv", check_rows)

    # --- re-verify the disagreement against the frozen engine ---------------
    verify_rows = []
    changed_path = OUT / "affected_changed_rows.csv"
    targets = []
    if changed_path.exists():
        targets = list(csv.DictReader(changed_path.open(encoding="utf-8")))
    for row in targets:
        window = window_state(states[row["cell"]], int(row["start"]), int(row["width"]))
        horizon = int(row["horizon"])
        engine = search_landscape_horizons_compact(
            window, RULE_LIBRARY, (horizon,), state_budget=20000,
            rule_scope=RULE_SCOPE, time_budget_seconds=30.0,
        )[str(horizon)]
        sem = bfs_escape(window, "sem", horizon)
        verify_rows.append({
            "cell": row["cell"], "width": row["width"], "start": row["start"],
            "horizon": horizon,
            "listing": " ".join(
                f"{g.name}({','.join(map(str, g.qubits))})"
                + (f"[{g.angle:g}]" if g.angle is not None else "")
                for g in window.gates
            ),
            "window_state_sha256": window.state_hash,
            "engine_status": engine["status"],
            "engine_escape_depth": engine["escape_depth"],
            "engine_states_seen": engine["states_seen"],
            "own_syn_status": row["status_syn"],
            "own_syn_depth": row["depth_syn"],
            "own_sem_status": sem["status"],
            "own_sem_depth": sem["escape_depth"],
            "own_sem_states_seen": sem["states_seen"],
            "own_sem_path": "|".join(sem["path_rules"]),
            "own_sem_witness_sound": int(witness_is_sound(window, sem["path"])) if sem["path"] else "",
        })
    write_csv(OUT / "verify_changed_rows.csv", verify_rows)
    print(json.dumps({"selfcheck": check_rows, "verify": verify_rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
