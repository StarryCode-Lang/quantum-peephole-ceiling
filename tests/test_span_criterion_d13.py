"""Regression tests for the span criterion (defect D13, 2026-11-13).

D13: ``scripts/e56_closure_criterion.exposable_pairs`` iterated ``range(size - 2)``,
so the final adjacent pair of a listing was never examined.  The frozen landscape
is unaffected (the engine enumerates ``zip(gates, gates[1:])``); the review-grade
criterion was.  These tests pin the two behaviours apart so neither can drift
silently.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e56_closure_criterion import (  # noqa: E402
    exposable_pairs,
    exposable_pairs_complete,
)
from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
)


def _state(names: list[str], qubits: list[tuple[int, ...]], angles: list[float | None] | None = None):
    angles = angles or [None] * len(names)
    gates = tuple(
        StateGate(name=name, qubits=tuple(qubits_), angle=angle)
        for name, qubits_, angle in zip(names, qubits, angles)
    )
    return LandscapeState(len({q for group in qubits for q in group}), gates)


def test_final_adjacent_pair_is_examined_by_the_complete_criterion():
    """``... rz rz`` at the very end of a listing must be exposable."""

    state = _state(
        ["rz", "cx", "rz", "cx", "rz", "cx", "rz", "rz"],
        [(2,), (0, 2), (2,), (1, 2), (2,), (0, 2), (0,), (0,)],
        [0.1, None, 0.2, None, 0.3, None, 0.4, 0.5],
    )
    assert exposable_pairs_complete(state), "the trailing rotation pair must be found"
    pairs = exposable_pairs_complete(state)
    assert any(pair["i"] == len(state.gates) - 2 for pair in pairs)
    assert all(pair["distance"] == 0 for pair in pairs if pair["i"] == len(state.gates) - 2)


def test_legacy_criterion_misses_exactly_the_final_pair():
    """The documented defect must stay observable, not silently fixed."""

    state = _state(
        ["h", "cx", "h", "cx", "h", "h"],
        [(0,), (0, 1), (0,), (0, 1), (2,), (2,)],
    )
    complete = exposable_pairs_complete(state)
    legacy = exposable_pairs(state)
    assert {pair["i"] for pair in complete} - {pair["i"] for pair in legacy} == {4}
    assert all(pair["i"] != len(state.gates) - 2 for pair in legacy)


def test_complete_criterion_is_a_superset_of_the_legacy_one():
    """The fix may only add pairs; it must never remove one."""

    state = _state(
        ["h", "x", "h", "z", "rz", "rz"],
        [(0,), (0,), (0,), (0,), (1,), (1,)],
        [None, None, None, None, 0.3, 0.4],
    )
    legacy = {(pair["i"], pair["j"], pair["rule_id"]) for pair in exposable_pairs(state)}
    complete = {(pair["i"], pair["j"], pair["rule_id"]) for pair in exposable_pairs_complete(state)}
    assert legacy <= complete


def test_complete_criterion_reports_the_theorem_one_horizon():
    """``predicted_horizon`` must stay ``distance + 1``."""

    state = _state(
        ["h", "rz", "cx", "rz", "h"],
        [(0,), (0,), (0, 1), (0,), (0,)],
        [None, 0.2, None, 0.3, None],
    )
    for pair in exposable_pairs_complete(state):
        assert pair["predicted_horizon"] == pair["distance"] + 1
