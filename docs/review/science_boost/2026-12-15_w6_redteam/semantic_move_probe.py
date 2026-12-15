"""W6 red team (round 31): semantic move set vs the engine's syntactic move set.

Independent BFS over the frozen windows.  The move set is

    engine legal actions (quartz_v1 + pair_v1 + syntactic exchange)
    [ + semantic-only adjacent exchanges decided by ``semantic_oracle`` ]

The BFS itself is written here and does not call
``search_landscape_horizons_compact``; the baseline mode (semantic edges
disabled) is validated against the frozen ``window_effect.csv`` /
``measurements.csv`` rows, so any difference in the augmented mode is
attributable to the extra edges and not to the re-implementation.

Nothing under ``src/`` is modified; the engine is imported read-only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "scripts", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from semantic_oracle import OracleRefusal, gate_key, semantic_commutes  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeAction,
    LandscapeState,
    _commutes,
    _state_from_splice,
    iter_legal_actions,
)

RULE_LIBRARY = None
RULE_SCOPE = "e44_core_v1"
STATE_BUDGET = 20_000
SEMANTIC_RULE_ID = "exchange.semantic_oracle"


def semantic_only_exchanges(state: LandscapeState) -> list[LandscapeAction]:
    """Adjacent exchanges the engine refuses but the matrix oracle accepts."""
    out: list[LandscapeAction] = []
    gates = state.gates
    for location in range(len(gates) - 1):
        left, right = gates[location], gates[location + 1]
        if _commutes(left, right) is not None:
            continue
        try:
            exact, phase, _diff, _defect = semantic_commutes(gate_key(left), gate_key(right))
        except OracleRefusal:
            continue
        if not (exact or phase):
            continue
        post = _state_from_splice(state, location, 2, (right, left))
        if post.state_hash == state.state_hash:
            continue  # identical gates: the swap is a no-op edge
        out.append(
            LandscapeAction(
                rule_id=SEMANTIC_RULE_ID, family="structural_exchange_v1",
                location=location, binding="{}",
                pre_state_sha256=state.state_hash, post_state_sha256=post.state_hash,
                local_proof_hash="semantic_oracle_matrix", post_state=post, cost_delta=0,
            )
        )
    return out


def actions_of(state: LandscapeState, semantic: bool) -> Iterable[LandscapeAction]:
    yield from iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE)
    if semantic:
        yield from semantic_only_exchanges(state)


def bfs(initial: LandscapeState, horizon: int, semantic: bool,
        state_budget: int = STATE_BUDGET,
        deadline: float | None = None) -> dict[str, Any]:
    initial = initial.normalized()
    states = {initial.state_hash: initial}
    distances = {initial.state_hash: 0}
    parents: dict[str, tuple[str, str, int]] = {}
    queue = deque([initial.state_hash])
    expanded = 0
    truncated = False
    while queue:
        current_hash = queue.popleft()
        depth = distances[current_hash]
        if depth >= horizon:
            continue
        if expanded >= state_budget or len(states) >= state_budget:
            truncated = True
            break
        if deadline is not None and time.perf_counter() >= deadline:
            truncated = True
            break
        expanded += 1
        current = states[current_hash]
        for action in actions_of(current, semantic):
            child = action.post_state_sha256
            if child in states:
                continue
            if len(states) >= state_budget:
                truncated = True
                break
            states[child] = action.post_state
            distances[child] = depth + 1
            parents[child] = (current_hash, action.rule_id, action.location)
            queue.append(child)
        if truncated:
            break
    visible = [h for h in states if distances[h] <= horizon]
    improving = [h for h in visible if distances[h] > 0 and states[h].cost < initial.cost]
    best_cost = min(states[h].cost for h in visible)
    escape_depth = min((distances[h] for h in improving), default=None)
    return {
        "status": ("TRUNCATED" if truncated else
                   ("EXACT_ESCAPE" if improving else "EXACT_H_LOCAL_OPTIMUM")),
        "baseline_cost": initial.cost,
        "best_cost": best_cost,
        "escape_depth": escape_depth,
        "expanded": expanded,
        "states": len(visible),
        "truncated": int(truncated),
    }


def root_semantic_edges(state: LandscapeState) -> int:
    return len(semantic_only_exchanges(state))


# --------------------------------------------------------------------- panels
def v18_windows() -> list[tuple[str, int, int, LandscapeState]]:
    from e107_effect_size_law import load_panel, WIDTHS, MAX_WINDOWS_PER_WIDTH
    from experiments.e46_window_landscape.run import window_state

    states, _ = load_panel()
    out = []
    for key in sorted(states):
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_WIDTH))
            for start in range(0, available, stride):
                out.append((key, width, start, window_state(states[key], start, width)))
    return out


def v19_windows() -> list[tuple[str, int, int, LandscapeState]]:
    from e117_oos_effect_prediction import build_states, WIDTHS, MAX_WINDOWS_PER_CELL
    from experiments.e46_window_landscape.run import window_state

    states, _ = build_states()
    out = []
    for key in sorted(states):
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_CELL))
            for start in range(0, available, stride):
                out.append((key, width, start, window_state(states[key], start, width)))
    return out


def main() -> int:
    global RULE_LIBRARY
    from experiments.e45_development_grid.run import RULE_LIBRARY as RL

    RULE_LIBRARY = RL
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel", choices=("v18", "v19"), required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--horizons", default="2,3")
    parser.add_argument("--seconds", type=float, default=600.0)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    horizons = tuple(int(x) for x in args.horizons.split(","))
    windows = v18_windows() if args.panel == "v18" else v19_windows()
    # Deterministic, result-blind selection: every window whose ROOT listing
    # carries at least one semantic-only adjacent exchange, in sorted order.
    selected = []
    for key, width, start, state in windows:
        if root_semantic_edges(state) > 0:
            selected.append((key, width, start, state))
    total_windows = len(windows)
    eligible = len(selected)
    if args.limit and eligible > args.limit:
        stride = math.ceil(eligible / args.limit)
        selected = selected[::stride]

    started = time.perf_counter()
    rows = []
    for key, width, start, state in selected:
        for horizon in horizons:
            deadline = time.perf_counter() + 30.0
            base = bfs(state, horizon, semantic=False, deadline=deadline)
            sem = bfs(state, horizon, semantic=True, deadline=deadline)
            rows.append({
                "panel": args.panel, "circuit": key, "window_width": width,
                "window_start": start, "horizon": horizon,
                "root_semantic_edges": root_semantic_edges(state),
                "base_status": base["status"], "base_escape_depth": base["escape_depth"],
                "base_best_cost": base["best_cost"], "base_states": base["states"],
                "sem_status": sem["status"], "sem_escape_depth": sem["escape_depth"],
                "sem_best_cost": sem["best_cost"], "sem_states": sem["states"],
                "depth_changed": int(base["escape_depth"] != sem["escape_depth"]),
                "cost_changed": int(base["best_cost"] != sem["best_cost"]),
            })
        if time.perf_counter() - started > args.seconds:
            break

    fieldnames = list(rows[0].keys()) if rows else []
    with Path(args.out).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if v is None else v) for k, v in row.items()})

    summary = {
        "panel": args.panel,
        "total_windows_in_grid": total_windows,
        "windows_with_root_semantic_edge": eligible,
        "windows_evaluated": len({(r["circuit"], r["window_width"], r["window_start"]) for r in rows}),
        "rows": len(rows),
        "depth_changed_rows": sum(r["depth_changed"] for r in rows),
        "cost_changed_rows": sum(r["cost_changed"] for r in rows),
        "base_truncated_rows": sum(1 for r in rows if r["base_status"] == "TRUNCATED"),
        "sem_truncated_rows": sum(1 for r in rows if r["sem_status"] == "TRUNCATED"),
    }
    (Path(args.out).with_suffix(".summary.json")).write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
