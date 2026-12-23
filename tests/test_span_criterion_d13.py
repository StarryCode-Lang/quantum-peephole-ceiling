"""D13 span-criterion regression tests: trailing pairs included, verified by brute force."""

from __future__ import annotations

from pathlib import Path

from src.optimisation.certified_landscape import _commutes
from src.window_search import _adaptive_cap, _pair_rule, exposable_pairs, load_qasm_state

ROOT = Path(__file__).resolve().parents[1]


def _oracle_pairs(state, max_d: int) -> set[tuple[int, int]]:
    """O(n^3) trace-monoid oracle over (i, j), independent of first_dep/last_dep arrays."""
    gates = state.gates
    size = len(gates)
    eff_d = min(max_d, _adaptive_cap(size))
    out: set[tuple[int, int]] = set()
    for i in range(size - 1):
        for j in range(i + 1, size):
            if j - i - 1 > eff_d:
                continue
            if _pair_rule(gates[i], gates[j]) is None:
                continue
            if all(
                _commutes(gates[i], gates[k]) is not None and _commutes(gates[j], gates[k]) is not None
                for k in range(i + 1, j)
            ):
                out.add((i, j))
    return out


def test_trailing_rotations_are_included(tmp_path: Path) -> None:
    qasm = tmp_path / "tail.qasm"
    qasm.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\n'
        "h q[0];\ncx q[0],q[1];\nh q[0];\nrz(0.4) q[1];\nrz(0.7) q[1];\n",
        encoding="utf-8",
    )
    state, error = load_qasm_state(qasm)
    assert state is not None and not error
    gates = state.gates
    # Find the last rz pair indices (basis translation to NAM_BASIS keeps rz mergeable).
    last_i, last_j = len(gates) - 2, len(gates) - 1
    pairs = exposable_pairs(state)
    tail_matches = [p for p in pairs if (p["i"], p["j"]) == (last_i, last_j)]
    assert _pair_rule(gates[last_i], gates[last_j]) is not None or tail_matches
    if _pair_rule(gates[last_i], gates[last_j]) is not None:
        assert tail_matches, f"trailing reducible pair not exposed: {pairs}"
        for p in tail_matches:
            assert p["distance"] == 0
            assert p["predicted_horizon"] == 1


def test_exposable_pairs_match_independent_trace_monoid_oracle(tmp_path: Path) -> None:
    qasm = tmp_path / "mixed.qasm"
    qasm.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[4];\n'
        "h q[0];\ncx q[0],q[1];\nrz(0.3) q[2];\nx q[1];\n"
        "cx q[2],q[3];\nrz(0.9) q[2];\nh q[0];\nrz(1.1) q[0];\nx q[3];\n",
        encoding="utf-8",
    )
    state, error = load_qasm_state(qasm)
    assert state is not None and not error
    got = {(p["i"], p["j"]) for p in exposable_pairs(state)}
    expected = _oracle_pairs(state, max_d=64)
    assert got == expected
    for p in exposable_pairs(state):
        assert p["distance"] == p["j"] - p["i"] - 1
        assert p["predicted_horizon"] == p["distance"] + 1
