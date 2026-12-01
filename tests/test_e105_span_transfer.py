"""E105 third-panel window-ladder invariants, replayed from the frozen CSV.

This test adds no new measurement. It re-derives three claims that the third
QASMBench panel is supposed to establish, using only the bytes committed at
``docs/review/science_boost/2026-11-30_qasmbench_third_panel/window_ladder.csv``
(opened read-only). If a future edit weakens the panel, one of these fails:

1. **No false positives at any rung.** ``verdict_L0..L2`` never takes the value
   ``FP``: a predicted escape that the exact search did not confirm would mean
   the span law over-claims, and the panel would not be a transfer result.
2. **The ladder is monotone in span.** For every
   ``(circuit, window_width, window_start, horizon)`` cell that carries all
   three predictions, ``predicted_depth_L2 <= predicted_depth_L1 <=
   predicted_depth_L0``. Widening the span may only ever remove rewrites; a
   non-monotone cell would mean the ladder is a search artefact, not a ceiling.
3. **The T-10 collapse is exactly the barrier term.** Every ``verdict_L0 == TP``
   row predicts pattern ``2`` (barrier-straddling) and
   ``predicted_depth_L0 == barrier_height + 1``: the closed form collapses to a
   single barrier term, with no residual state dependence.
"""

from __future__ import annotations

import csv
from pathlib import Path

PANEL = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "review"
    / "science_boost"
    / "2026-11-30_qasmbench_third_panel"
    / "window_ladder.csv"
)

LEVELS = ("L0", "L1", "L2")
KEY = ("circuit", "window_width", "window_start", "horizon")


def load_rows() -> list[dict[str, str]]:
    with PANEL.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows, f"window ladder is empty: {PANEL}"
    return rows


def _depth(row: dict[str, str], level: str) -> int | None:
    raw = row.get(f"predicted_depth_{level}", "")
    return int(raw) if raw else None


def test_ladder_false_positives_are_zero_at_every_rung() -> None:
    rows = load_rows()
    for level in LEVELS:
        column = f"verdict_{level}"
        assert column in rows[0], f"missing verdict column {column}"
        false_positives = [r for r in rows if r[column] == "FP"]
        assert not false_positives, (
            f"{column} has {len(false_positives)} false positives, e.g. "
            f"{[r['circuit'] for r in false_positives[:5]]}"
        )
        decided = [r for r in rows if r[column] in {"TP", "TN", "FN"}]
        assert len(decided) == len(rows), f"{column} has undecided rows"


def test_ladder_predicted_depth_is_monotone_in_span() -> None:
    rows = load_rows()
    seen: set[tuple[str, ...]] = set()
    violations: list[tuple[tuple[str, ...], list[int]]] = []
    for row in rows:
        key = tuple(row[name] for name in KEY)
        assert key not in seen, f"duplicate ladder cell: {key}"
        seen.add(key)
        depths = [_depth(row, level) for level in LEVELS]
        if any(depth is None for depth in depths):
            continue
        l0, l1, l2 = (int(depth) for depth in depths if depth is not None)
        if not (l2 <= l1 <= l0):
            violations.append((key, [l0, l1, l2]))
    assert not violations, f"non-monotone ladder cells (L0, L1, L2): {violations[:5]}"
    assert seen, "no ladder cells parsed"


def test_t10_collapse_matches_barrier_term() -> None:
    rows = load_rows()
    true_positives = [r for r in rows if r["verdict_L0"] == "TP"]
    assert true_positives, "no TP rows at L0: the collapse claim has no support"

    wrong_pattern = [r for r in true_positives if r["predicted_pattern_L0"] != "2"]
    assert not wrong_pattern, (
        f"{len(wrong_pattern)} TP rows do not predict barrier pattern 2, e.g. "
        f"{[r['circuit'] for r in wrong_pattern[:5]]}"
    )

    wrong_depth = [
        r
        for r in true_positives
        if int(r["predicted_depth_L0"]) != int(r["barrier_height"]) + 1
    ]
    assert not wrong_depth, (
        f"{len(wrong_depth)} TP rows break depth == barrier_height + 1, e.g. "
        f"{[(r['circuit'], r['predicted_depth_L0'], r['barrier_height']) for r in wrong_depth[:5]]}"
    )
