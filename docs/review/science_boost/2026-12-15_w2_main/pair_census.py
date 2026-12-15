"""Exhaustive adjacent-pair census: which gate pairs commute as operators but
are rejected by the frozen syntactic classifier ``_commutes``?

The enumeration is a census over the whole declared gate alphabet on three
qubits, so it is not a sample.  It supplies the missing-rule-class table for
Q-R31-1 and the necessary condition for the depth comparison to have power.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import StateGate, _commutes  # noqa: E402
from w2_semantic_exchange import OUT, semantic_commutes, write_csv, write_json  # noqa: E402

SINGLE_FIXED = ("h", "x", "y", "z", "s", "sdg", "t", "tdg")
ROTATIONS = ("rx", "ry", "rz")
ANGLES: tuple[float | None, ...] = (None, 0.0, 0.37, 1.5707963267948966)


def alphabet() -> list[StateGate]:
    gates: list[StateGate] = []
    for qubit in range(3):
        for name in SINGLE_FIXED:
            gates.append(StateGate(name, (qubit,), None))
        for name in ROTATIONS:
            for angle in ANGLES:
                gates.append(StateGate(name, (qubit,), angle))
    for a in range(3):
        for b in range(3):
            if a != b:
                gates.append(StateGate("cx", (a, b), None))
                gates.append(StateGate("cz", (a, b), None))
                gates.append(StateGate("swap", (a, b), None))
    return gates


def label(gate: StateGate) -> str:
    angle = "" if gate.angle is None else f"@{gate.angle:g}"
    return f"{gate.name}({','.join(map(str, gate.qubits))}){angle}"


def shape(gate: StateGate) -> str:
    # angle=None is normalised to 0.0 by the frozen engine's unitary model
    # (`gate.angle or 0.0`), so a rotation with no angle is an identity gate.
    if gate.angle is None:
        suffix = "@none" if gate.name in ROTATIONS else ""
    elif gate.angle == 0.0:
        suffix = "@0"
    else:
        suffix = "@theta"
    return f"{gate.name}{suffix}"


def main() -> int:
    gates = alphabet()
    rows: list[dict[str, Any]] = []
    counters = Counter()
    missing: Counter[tuple[str, str]] = Counter()
    unsound: list[str] = []
    for left in gates:
        for right in gates:
            syn = _commutes(left, right) is not None
            sem = semantic_commutes(left, right)
            counters[(syn, sem)] += 1
            if syn and not sem:
                unsound.append(f"{label(left)} | {label(right)}")
            if sem and not syn:
                key = (shape(left), shape(right))
                missing[key] += 1
                rows.append({
                    "left": label(left), "right": label(right),
                    "left_shape": shape(left), "right_shape": shape(right),
                    "syntactic": int(syn), "semantic": int(sem),
                    "angle_sensitive": int(
                        (left.angle is not None and left.angle == 0.0)
                        or (right.angle is not None and right.angle == 0.0)
                    ),
                })
    write_csv(OUT / "pair_census.csv", rows)
    summary = {
        "alphabet_size": len(gates),
        "ordered_pairs": len(gates) * len(gates),
        "both_commute": counters[(True, True)],
        "syn_only_UNSOUND": counters[(True, False)],
        "sem_only_missing": counters[(False, True)],
        "neither": counters[(False, False)],
        "unsound_examples": unsound[:20],
        "missing_shape_classes": [
            {"left_shape": k[0], "right_shape": k[1], "ordered_pairs": v}
            for k, v in sorted(missing.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "note": "syn_only_UNSOUND must be 0: the syntactic relation has to be a subset of the semantic one for depth_sem <= depth_syn to be a theorem.",
    }
    write_json(OUT / "pair_census_summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "missing_shape_classes"}, indent=2))
    print("missing classes:", len(summary["missing_shape_classes"]))
    for entry in summary["missing_shape_classes"][:20]:
        print(" ", entry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
