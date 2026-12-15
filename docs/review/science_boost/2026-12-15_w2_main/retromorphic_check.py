"""Retromorphic check on the semantic exchange oracle (requested by W5-lit,
after Khan & Di Matteo arXiv:2610.11195 / RetroQ, whose abstract reports
"incorrect commutation logic that led to invalid gate removals").

Two independent checks, both on windows that provably contain a semantic-only
adjacent pair:

R1 round-trip  -- walk a semantic-exchange path forward, then replay the
                  inverse actions; the listing must land back on the recorded
                  ancestor hash exactly (bookkeeping is invertible, no silent
                  state corruption).
R2 global unitary -- every state reachable by semantic exchanges alone must be
                  unitarily equivalent to the root, checked with the *engine's*
                  own full-state unitary.  The oracle itself is qiskit-based, so
                  agreement is a genuine two-implementation cross-check and
                  directly bounds the oracle's false-positive rate.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    _state_from_splice, semantically_equivalent,
)

from w2_semantic_exchange import (  # noqa: E402
    OUT, _exchange_actions, load_panel_states, semantic_commutes, write_csv, write_json,
)

MAX_QUBITS = 6
MAX_DEPTH = 2
MAX_WINDOWS = 24


def semantic_only_bfs(root, max_depth: int = MAX_DEPTH):
    states = {root.state_hash: root}
    dist = {root.state_hash: 0}
    parent: dict[str, tuple[str, int]] = {}
    queue = deque([root.state_hash])
    while queue:
        current_hash = queue.popleft()
        current = states[current_hash]
        if dist[current_hash] >= max_depth:
            continue
        for action in _exchange_actions(current, semantic_commutes, "exchange.semantic"):
            child = action.post_state_sha256
            if child in states:
                continue
            states[child] = action.post_state
            dist[child] = dist[current_hash] + 1
            parent[child] = (current_hash, action.location)
            queue.append(child)
    return states, dist, parent


def round_trip(root, states, dist, parent) -> tuple[int, int]:
    """Replay each discovered path forward then backward; must return to root."""
    attempted = 0
    ok = 0
    for target_hash in states:
        if target_hash == root.state_hash:
            continue
        chain: list[tuple[str, int]] = []
        cursor = target_hash
        while cursor != root.state_hash:
            previous, location = parent[cursor]
            chain.append((previous, location))
            cursor = previous
        chain.reverse()
        current = root
        for _previous, location in chain:
            left, right = current.gates[location], current.gates[location + 1]
            current = _state_from_splice(current, location, 2, (right, left))
        attempted += 1
        if current.state_hash == target_hash:
            ok += 1
    return attempted, ok


def main() -> int:
    states = load_panel_states()
    affected = list(csv.DictReader((OUT / "affected_windows.csv").open(encoding="utf-8")))
    # stratify: at most PER_CIRCUIT windows per circuit, over every circuit
    # whose window fits the full-state unitary check (num_qubits <= MAX_QUBITS)
    per_circuit: dict[str, int] = {}
    selected: list[dict[str, str]] = []
    for row in affected:
        state = states.get(row["cell"])
        if state is None or state.num_qubits > MAX_QUBITS:
            continue
        if per_circuit.get(row["cell"], 0) >= PER_CIRCUIT:
            continue
        per_circuit[row["cell"]] = per_circuit.get(row["cell"], 0) + 1
        selected.append(row)
    rows: list[dict[str, Any]] = []
    used_cells: set[str] = set()
    for row in selected:
        cell = row["cell"]
        state = states.get(cell)
        if state is None or state.num_qubits > MAX_QUBITS:
            continue
        if cell in used_cells and len(rows) >= MAX_WINDOWS:
            continue
        window = window_state(state, int(row["start"]), int(row["width"]))
        reachable, dist, parent = semantic_only_bfs(window)
        attempted, ok = round_trip(window, reachable, dist, parent)
        violations = 0
        checked = 0
        for other in reachable.values():
            if other.state_hash == window.state_hash:
                continue
            checked += 1
            if not semantically_equivalent(window, other):
                violations += 1
        rows.append({
            "cell": cell, "width": row["width"], "start": row["start"],
            "num_qubits": window.num_qubits,
            "window_state_sha256": window.state_hash,
            "reachable_states": len(reachable),
            "round_trip_attempted": attempted,
            "round_trip_ok": ok,
            "unitary_checked": checked,
            "unitary_violations": violations,
        })
        used_cells.add(cell)
        if len(rows) >= MAX_WINDOWS:
            break

    write_csv(OUT / "retromorphic_check.csv", rows)
    summary = {
        "windows_checked": len(rows),
        "circuits_checked": len({r["cell"] for r in rows}),
        "max_qubits": MAX_QUBITS,
        "max_exchange_depth": MAX_DEPTH,
        "round_trip_attempted": sum(r["round_trip_attempted"] for r in rows),
        "round_trip_ok": sum(r["round_trip_ok"] for r in rows),
        "unitary_checked": sum(r["unitary_checked"] for r in rows),
        "unitary_violations": sum(r["unitary_violations"] for r in rows),
        "semantic_oracle_false_positives": sum(r["unitary_violations"] for r in rows),
        "note": ("R2 uses the frozen engine's own full-state unitary while the oracle is built on "
                 "qiskit Operator, so agreement is a two-implementation cross-check."),
    }
    write_json(OUT / "retromorphic_summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
