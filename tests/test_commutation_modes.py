"""Tests for explicit ``commutation_mode`` in the certified landscape engine.

Legacy default ``commutation_mode="syntactic"`` must remain unchanged.  Non-default
modes add explicit, sound exchange rules with their own ``rule_id`` values (no
``exchange.disjoint`` spoofing) and support ``replay_actions`` with the matching mode.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.optimisation.certified_landscape import (
    COMMUTATION_MODES,
    LandscapeState,
    StateGate,
    _commutes,
    iter_legal_actions,
    legal_actions,
    replay_actions,
    search_landscape_horizons_compact,
    semantic_pair_relation,
)

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "rules" / "quartz_rule_library.json"


def _qiskit_pair_matrices(left: StateGate, right: StateGate) -> tuple[np.ndarray, np.ndarray, int]:
    used = sorted(set(left.qubits) | set(right.qubits))
    n = len(used)
    remap = {q: i for i, q in enumerate(used)}

    def apply(qc: QuantumCircuit, g: StateGate) -> None:
        qs = [remap[x] for x in g.qubits]
        if g.name in {"rx", "ry", "rz"}:
            getattr(qc, g.name)(float(g.angle), qs[0])
        elif g.name in {"cx", "cz"}:
            getattr(qc, g.name)(qs[0], qs[1])
        elif g.name == "swap":
            qc.swap(qs[0], qs[1])
        else:
            getattr(qc, g.name)(qs[0])

    qc_lr = QuantumCircuit(n)
    apply(qc_lr, left)
    apply(qc_lr, right)
    qc_rl = QuantumCircuit(n)
    apply(qc_rl, right)
    apply(qc_rl, left)
    # Operator(qc) applies left then right in matrix product M_right @ M_left; commutation is symmetric.
    return np.asarray(Operator(qc_lr).data), np.asarray(Operator(qc_rl).data), n


def test_syntactic_default_matches_legacy_and_rejects_unknown_mode() -> None:
    state = LandscapeState(3, (
        StateGate("cx", (0, 1)), StateGate("cx", (0, 2)),
        StateGate("x", (0,)), StateGate("z", (0,)),
    ))
    default_actions = list(iter_legal_actions(state, LIB, "e44_core_v1"))
    explicit_legacy = list(iter_legal_actions(state, LIB, "e44_core_v1", commutation_mode="syntactic"))
    assert [a.sort_key for a in default_actions] == [a.sort_key for a in explicit_legacy]
    assert [a.sort_key for a in legal_actions(state, LIB, "e44_core_v1")] == sorted(a.sort_key for a in default_actions)
    assert _commutes(StateGate("cx", (0, 1)), StateGate("cx", (0, 2))) is None
    for fn in (
        lambda m: list(iter_legal_actions(state, LIB, "e44_core_v1", commutation_mode=m)),
        lambda m: list(legal_actions(state, LIB, "e44_core_v1", commutation_mode=m)),
    ):
        with pytest.raises(ValueError):
            fn("not_a_mode")


def test_mode_specific_rule_ids_and_replay() -> None:
    # 1. syntactic_cx adds CNOT same-control / same-target exchanges only.
    s_cx = LandscapeState(3, (StateGate("cx", (0, 1)), StateGate("cx", (0, 2)), StateGate("x", (0,)), StateGate("z", (0,))))
    cx_only = list(iter_legal_actions(s_cx, LIB, "e44_core_v1", commutation_mode="syntactic_cx"))
    cx_rule_ids = {a.rule_id for a in cx_only}
    assert "exchange.cx_shared_control" in cx_rule_ids
    assert "exchange.cx_shared_target" not in cx_rule_ids  # cx(0,1), cx(0,2) share control, not target
    assert "exchange.semantic_exact" not in cx_rule_ids and "exchange.semantic_phase" not in cx_rule_ids

    target_action = next(a for a in cx_only if a.rule_id == "exchange.cx_shared_control")
    rec = target_action.to_dict()
    ok = replay_actions(s_cx, [rec], LIB, "e44_core_v1", commutation_mode="syntactic_cx")
    assert ok["accepted"] is True
    bad_mode = replay_actions(s_cx, [rec], LIB, "e44_core_v1", commutation_mode="syntactic")
    assert bad_mode["accepted"] is False

    # 2. semantic_phase includes anticommuting Pauli pair x vs z (phase-only, exact=False).
    s_pauli = LandscapeState(1, (StateGate("x", (0,)), StateGate("z", (0,))))
    exact, phase = semantic_pair_relation(StateGate("x", (0,)), StateGate("z", (0,)))
    assert exact is False and phase is True
    sem_exact_ids = {a.rule_id for a in iter_legal_actions(s_pauli, LIB, "e44_core_v1", commutation_mode="semantic_exact")}
    sem_phase_actions = list(iter_legal_actions(s_pauli, LIB, "e44_core_v1", commutation_mode="semantic_phase"))
    sem_phase_ids = {a.rule_id for a in sem_phase_actions}
    assert "exchange.semantic_phase" not in sem_exact_ids
    assert "exchange.semantic_phase" in sem_phase_ids
    ph_act = next(a for a in sem_phase_actions if a.rule_id == "exchange.semantic_phase")
    assert replay_actions(s_pauli, [ph_act.to_dict()], LIB, "e44_core_v1", commutation_mode="semantic_phase")["accepted"] is True
    assert replay_actions(s_pauli, [ph_act.to_dict()], LIB, "e44_core_v1", commutation_mode="semantic_exact")["accepted"] is False

    # 3. compact search in semantic_phase mode produces replayable, unitary-equivalent witnesses.
    s3 = LandscapeState(3, (
        StateGate("cx", (0, 1)), StateGate("cx", (0, 2)), StateGate("x", (1,)),
        StateGate("rz", (2,), 3.141592653589793), StateGate("cx", (0, 1)), StateGate("h", (2,)),
    ))
    certs = search_landscape_horizons_compact(
        s3, LIB, horizons=(2, 3), state_budget=20000, rule_scope="full",
        commutation_mode="semantic_phase",
    )
    for cert in certs.values():
        assert cert["status"].startswith("EXACT")
        assert cert["commutation_mode"] == "semantic_phase"
        rep = replay_actions(s3, cert["witnesses"]["escape"], LIB, "full", commutation_mode="semantic_phase")
        assert rep["accepted"] is True


def _state_after_steps(initial: LandscapeState, steps: list[dict], rule_scope: str, mode: str) -> LandscapeState:
    cur = initial
    for step in steps:
        candidates = iter_legal_actions(cur, LIB, rule_scope, commutation_mode=mode)
        match = next(
            a for a in candidates
            if a.rule_id == step["rule_id"] and a.post_state_sha256 == step["post_state_sha256"]
        )
        cur = match.post_state
    return cur


def _qiskit_unitary_overlap(initial: LandscapeState, final: LandscapeState) -> float:
    def build(st: LandscapeState) -> np.ndarray:
        qs = sorted({q for g in st.gates for q in g.qubits}) or [0]
        remap = {q: i for i, q in enumerate(qs)}
        qc = QuantumCircuit(len(qs))
        for g in st.gates:
            m = [remap[q] for q in g.qubits]
            if g.name in {"rx", "ry", "rz"}:
                getattr(qc, g.name)(float(g.angle), m[0])
            elif g.name in {"cx", "cz"}:
                getattr(qc, g.name)(m[0], m[1])
            elif g.name == "swap":
                qc.swap(m[0], m[1])
            else:
                getattr(qc, g.name)(m[0])
        return np.asarray(Operator(qc).data)

    u1 = build(initial)
    u2 = build(final)
    return float(abs(np.trace(u1.conj().T @ u2))) / (u1.shape[0])


@pytest.mark.parametrize("mode", list(COMMUTATION_MODES))
def test_compact_search_witnesses_qiskit_operator_verified(mode: str) -> None:
    s = LandscapeState(4, (
        StateGate("h", (0,)), StateGate("cx", (0, 1)), StateGate("cx", (2, 1)),
        StateGate("rz", (0,), 0.5), StateGate("x", (1,)), StateGate("rz", (1,), np.pi),
        StateGate("cx", (0, 1)), StateGate("h", (0,)), StateGate("cx", (0, 2)),
        StateGate("z", (1,)), StateGate("cx", (0, 2)),
    ))
    certs = search_landscape_horizons_compact(
        s, LIB, horizons=(2,), state_budget=20000, rule_scope="full", commutation_mode=mode,
    )
    for cert in certs.values():
        assert cert["status"].startswith("EXACT")
        rep = replay_actions(s, cert["witnesses"]["escape"], LIB, "full", commutation_mode=mode)
        assert rep["accepted"] is True
        final = _state_after_steps(s, rep["steps"], "full", mode)
        # escape witness may end at non-minimal intermediate state; its cost >= best and must equal initial unitary up to phase.
        assert _qiskit_unitary_overlap(s, final) >= 1.0 - 1e-9


def test_semantic_pair_relation_matches_qiskit_operator_exhaustively() -> None:
    angles = [0.0, 0.37, np.pi / 4, np.pi / 2, np.pi, -np.pi, np.pi - 1e-8, -np.pi / 2]
    templates = [
        ("h", (0,)), ("x", (0,)), ("y", (0,)), ("z", (0,)),
        ("s", (0,)), ("sdg", (0,)), ("t", (0,)), ("tdg", (0,)),
        ("rx", (0,)), ("ry", (0,)), ("rz", (0,)),
        ("cx", (0, 1)), ("cx", (1, 0)), ("cz", (0, 1)), ("swap", (0, 1)),
    ]
    gates: list[StateGate] = []
    for name, q in templates:
        if name in {"rx", "ry", "rz"}:
            for a in angles:
                gates.append(StateGate(name, q, float(a)))
        else:
            gates.append(StateGate(name, q))
    # Also overlap layouts on 3 qubits.
    layouts = [(0,), (1,), (2,), (0, 1), (0, 2), (1, 2)]
    gates = []
    for name, q in templates:
        for lq in layouts:
            if len(q) != len(lq):
                continue
            if name in {"rx", "ry", "rz"}:
                for a in angles:
                    gates.append(StateGate(name, lq, float(a)))
            else:
                gates.append(StateGate(name, lq))
    checked = 0
    for left in gates:
        for right in gates:
            if len(set(left.qubits) | set(right.qubits)) > 3:
                continue
            exact, phase = semantic_pair_relation(left, right)
            u12, u21, n = _qiskit_pair_matrices(left, right)
            ref_exact = bool(np.allclose(u12, u21, atol=1e-10, rtol=0.0))
            ref_phase = bool(abs(np.trace(u12.conj().T @ u21)) / (2 ** n) >= 1.0 - 1e-10)
            assert exact == ref_exact, (left, right, "exact", exact, ref_exact)
            assert phase == ref_phase, (left, right, "phase", phase, ref_phase)
            assert (phase or not exact) is True
            checked += 1
            if checked >= 6000:
                return
    assert checked >= 6000
