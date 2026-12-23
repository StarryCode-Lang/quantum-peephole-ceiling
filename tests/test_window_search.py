"""Unit tests for reusable window-search helpers in ``src/window_search.py``."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from src.window_search import (
    DEFAULT_RULE_LIBRARY,
    PANEL_QASM_DIRS,
    load_qasm_state,
    replay_window_rows,
    select_replay_rows,
)

ROOT = Path(__file__).resolve().parents[1]


def test_curated_panel_qasm_directories_exist() -> None:
    for panel, rel in PANEL_QASM_DIRS.items():
        qasm_dir = ROOT / rel
        assert qasm_dir.is_dir(), f"{panel} qasm dir missing: {qasm_dir}"
        assert len(list(qasm_dir.glob("*.qasm"))) >= 25
    assert (ROOT / DEFAULT_RULE_LIBRARY).is_file()


@pytest.mark.parametrize(
    "body,expected_substr",
    [
        ("h q[0]; measure q[0] -> c[0]; x q[0];", "measure"),
        ("h q[0]; barrier q;", "barrier"),
    ],
)
def test_load_qasm_state_refuses_non_unitary_interior(tmp_path: Path, body: str, expected_substr: str) -> None:
    qasm = tmp_path / "bad.qasm"
    qasm.write_text(
        f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[1];\ncreg c[1];\n{body}\n',
        encoding="utf-8",
    )
    state, error = load_qasm_state(qasm)
    assert state is None
    assert error, "non-unitary interior must produce a non-empty refusal reason"


def test_load_qasm_state_missing_file_fails_closed(tmp_path: Path) -> None:
    state, error = load_qasm_state(tmp_path / "missing.qasm")
    assert state is None
    assert error


def test_select_replay_rows_is_deterministic_and_stratified() -> None:
    rows = [
        {"panel": "p1", "circuit": "c1", "window_width": 4, "window_start": i, "exact": "1", "measured_saving": "2"}
        for i in range(20)
    ] + [
        {"panel": "p2", "circuit": "c2", "window_width": 4, "window_start": i, "exact": "1", "measured_saving": "1"}
        for i in range(20)
    ]
    a = select_replay_rows(rows, sample=6, seed=3)
    b = select_replay_rows(rows, sample=6, seed=3)
    assert a == b
    assert len(a) == 6
    assert {r["circuit"] for r in a} == {"c1", "c2"}


def test_replay_window_rows_recomputes_real_windows() -> None:
    with (ROOT / "data/effect_size/window_effect.csv").open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    subset = select_replay_rows(rows, sample=2, seed=0)
    results = replay_window_rows(ROOT, subset)
    assert len(results) == len(subset) >= 1
    assert all(r["loaded"] and r["all_match"] for r in results), results
