"""Tests for window slicing and a known positive-saving window escape."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.optimisation.certified_landscape import search_landscape_horizons_compact
from src.window_search import (
    DEFAULT_RULE_LIBRARY,
    PANEL_QASM_DIRS,
    load_qasm_state,
    window_starts,
    window_state,
)

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / DEFAULT_RULE_LIBRARY


def test_window_starts_cover_boundaries_and_respect_limits() -> None:
    assert window_starts(10, 4, max_windows=10) == [0, 1, 2, 3, 4, 5, 6]
    assert window_starts(10, 4, max_windows=2) == [0, 4]
    assert window_starts(3, 4) == []
    assert window_starts(0, 2) == []
    with pytest.raises(ValueError):
        window_starts(10, 0)


def test_window_state_slices_contiguous_gates(tmp_path: Path) -> None:
    qasm = tmp_path / "chain.qasm"
    qasm.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\n'
        "h q[0];\nh q[1];\ncx q[0],q[1];\nh q[0];\nh q[1];\n",
        encoding="utf-8",
    )
    state, error = load_qasm_state(qasm)
    assert state is not None and not error
    sub = window_state(state, 1, 2)
    assert list(sub.gates) == list(state.gates)[1:3]


def test_known_positive_saving_window_is_found_by_search() -> None:
    with (ROOT / "data" / "effect_size" / "window_effect.csv").open("r", encoding="utf-8", newline="") as handle:
        row = next(
            r for r in csv.DictReader(handle)
            if int(r["exact"]) == 1 and int(r["measured_saving"]) >= 1
        )
    qasm_path = ROOT / PANEL_QASM_DIRS[row["panel"]] / f"{row['circuit']}.qasm"
    full_state, error = load_qasm_state(qasm_path)
    assert full_state is not None and not error
    width, start, horizon = int(row["window_width"]), int(row["window_start"]), int(row["horizon"])
    sub = window_state(full_state, start, width)
    found = search_landscape_horizons_compact(
        sub,
        RULES,
        (horizon,),
        state_budget=20_000,
        rule_scope="e44_core_v1",
        time_budget_seconds=30.0,
    )[str(horizon)]
    assert found["status"].startswith("EXACT")
    assert int(found["baseline_cost"]) - int(found["best_cost"]) == int(row["measured_saving"])
