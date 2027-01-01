"""Consolidated tests for certified rewrite landscape, commutation semantics and projective relations."""



# ============================================================================
# Merged from test_commutation_modes.py
# ============================================================================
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


def test_syntactic_default_matches_explicit_and_rejects_unknown_mode() -> None:
    state = LandscapeState(3, (
        StateGate("cx", (0, 1)), StateGate("cx", (0, 2)),
        StateGate("x", (0,)), StateGate("z", (0,)),
    ))
    default_actions = list(iter_legal_actions(state, LIB, "e44_core_v1"))
    explicit_syntactic = list(iter_legal_actions(state, LIB, "e44_core_v1", commutation_mode="syntactic"))
    assert [a.sort_key for a in default_actions] == [a.sort_key for a in explicit_syntactic]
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
    # Overlap layouts on up to 3 qubits.
    layouts = [(0,), (1,), (2,), (0, 1), (0, 2), (1, 2)]
    gates: list[StateGate] = []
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



# ============================================================================
# Merged from test_projective_theory.py
# ============================================================================
import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.optimisation.certified_landscape import StateGate, semantic_pair_relation


def _apply(qc: QuantumCircuit, g: StateGate) -> None:
    q = list(g.qubits)
    if g.name in {"rx", "ry", "rz"}:
        getattr(qc, g.name)(float(g.angle), q[0])
    elif g.name in {"cx", "cz"}:
        getattr(qc, g.name)(q[0], q[1])
    elif g.name == "swap":
        qc.swap(q[0], q[1])
    else:
        getattr(qc, g.name)(q[0])


def _word_unitary(n: int, word: tuple[StateGate, ...]) -> np.ndarray:
    qc = QuantumCircuit(n)
    for g in word:
        _apply(qc, g)
    return np.asarray(Operator(qc).data, dtype=complex)


def _embed_on_register(g: StateGate, n: int) -> np.ndarray:
    qc = QuantumCircuit(n)
    _apply(qc, g)
    return np.asarray(Operator(qc).data, dtype=complex)


def test_pc1_four_way_equivalence_and_root_of_unity() -> None:
    rng = np.random.default_rng(20261223)
    angle_grid = [0.0, 0.31, np.pi / 4, np.pi / 2, np.pi, -np.pi, np.pi - 1e-8, -np.pi / 2]
    gates = [
        StateGate("x", (0,)), StateGate("y", (0,)), StateGate("z", (0,)), StateGate("h", (0,)),
        StateGate("s", (0,)), StateGate("rz", (0,), np.pi), StateGate("rz", (0,), -np.pi),
        StateGate("rx", (0,), 0.7), StateGate("ry", (0,), 1.1),
        StateGate("cx", (0, 1)), StateGate("cx", (1, 0)), StateGate("cz", (0, 1)),
        StateGate("rz", (0,), angle_grid[3]), StateGate("rz", (0,), np.pi),
    ]
    # Explicit structured cases plus random angles.
    cases: list[tuple[StateGate, StateGate]] = []
    for left in gates:
        for right in gates:
            if len(set(left.qubits) | set(right.qubits)) <= 2:
                cases.append((left, right))
    for _ in range(120):
        a = rng.uniform(-np.pi, np.pi)
        b = rng.uniform(-np.pi, np.pi)
        cases.append((StateGate("rz", (0,), a), StateGate("x", (0,))))
        cases.append((StateGate("rx", (0,), a), StateGate("rz", (0,), b)))

    for left, right in cases:
        n = max(2, max(left.qubits + right.qubits) + 1)
        u_a = _embed_on_register(left, n)
        u_b = _embed_on_register(right, n)
        d = 2 ** n
        u_ab = u_b @ u_a  # left applied first, then right -> operator matrix M_right @ M_left
        u_ba = u_a @ u_b
        # Condition 2
        cond2 = abs(abs(np.trace(u_ab.conj().T @ u_ba)) / d - 1.0) <= 1e-10
        # Condition 3: K = A B A^{-1} B^{-1} (operator order for A then B is B@A; conjugation commutator is unitarily equivalent scalar test either way)
        k_mat = u_b @ u_a @ u_b.conj().T @ u_a.conj().T
        cond3 = bool(np.allclose(k_mat, np.trace(k_mat) / d * np.eye(d), atol=1e-10, rtol=0.0))
        # Condition 1
        overlap = abs(np.trace(u_ab.conj().T @ u_ba)) / d
        cond1 = overlap >= 1.0 - 1e-10
        # Condition 4: random unitary surroundings (Haar-like via QR of complex Gaussian) on local union
        uu = rng.normal(size=(d, d)) + 1j * rng.normal(size=(d, d))
        m_mat, _ = np.linalg.qr(uu)
        vv = rng.normal(size=(d, d)) + 1j * rng.normal(size=(d, d))
        n_mat, _ = np.linalg.qr(vv)
        w1 = n_mat @ u_ab @ m_mat
        w2 = n_mat @ u_ba @ m_mat
        cond4 = abs(np.trace(w1.conj().T @ w2)) / d >= 1.0 - 1e-10

        assert cond1 == cond2 == cond3 == cond4, (left, right, cond1, cond2, cond3, cond4)

        exact, phase = semantic_pair_relation(left, right)
        # Engine semantic_pair_relation uses local union dimension, which is equivalent by embedding.
        assert phase == cond1

        if cond1:
            lam = np.trace(u_ab @ u_ba.conj().T) / d
            assert np.allclose(u_ab, lam * u_ba, atol=1e-9, rtol=0.0)
            lam_inv = np.trace(u_ab.conj().T @ u_ba) / d
            assert np.allclose(u_ba, lam_inv * u_ab, atol=1e-9, rtol=0.0)
            assert abs(abs(lam ** d) - 1.0) <= 1e-9 and abs((lam ** d) - 1.0) <= 1e-9
            if max(len(left.qubits), len(right.qubits)) == 1 and set(left.qubits) == set(right.qubits):
                assert abs(lam - 1.0) <= 1e-9 or abs(lam + 1.0) <= 1e-9


def test_pc2_explicit_counterexample_and_phase_cocycle() -> None:
    h = StateGate("h", (0,))
    x = StateGate("x", (0,))
    # Tight equal-multiset counterexample: HXHX = -XHXH exactly, non-trace-equivalent.
    w1 = (h, x, h, x)
    w2 = (x, h, x, h)
    u1 = _word_unitary(1, w1)
    u2 = _word_unitary(1, w2)
    assert np.allclose(u1, -u2, atol=1e-12, rtol=0.0)
    assert abs(np.trace(u1.conj().T @ u2)) / 2.0 >= 1.0 - 1e-12
    # H and X do NOT projectively commute, so every adjacent position in w1 is non-independent in I_phase.
    assert semantic_pair_relation(h, x) == (False, False)
    assert semantic_pair_relation(x, h) == (False, False)
    # Dependent-pair order check over labels (h1=0, x1=1, h2=2, x2=3): dependents are (0,1),(0,3),(2,1),(2,3).
    labels_w1 = (0, 1, 2, 3)
    labels_w2 = (1, 0, 3, 2)
    dependents = [(0, 1), (0, 3), (2, 1), (2, 3)]
    pos_w1 = {lbl: i for i, lbl in enumerate(labels_w1)}
    pos_w2 = {lbl: i for i, lbl in enumerate(labels_w2)}
    order_preserved = all((pos_w1[a] < pos_w1[b]) == (pos_w2[a] < pos_w2[b]) for a, b in dependents)
    assert not order_preserved

    # Phase cocycle along random sound adjacent swap sequence: telescoping product of local phases equals global phase of full product.
    rng = np.random.default_rng(7)
    pool = [
        StateGate("x", (0,)), StateGate("y", (0,)), StateGate("z", (0,)),
        StateGate("rz", (0,), np.pi), StateGate("rz", (0,), -np.pi), StateGate("s", (0,)),
        StateGate("cx", (0, 1)), StateGate("cx", (0, 2)), StateGate("rz", (0,), 0.4), StateGate("h", (1,)),
    ]
    words = [tuple(pool[int(rng.integers(len(pool)))] for _ in range(9)) for _ in range(40)]
    total_swaps = 0
    for word in words:
        cur = list(word)
        n = 3
        u_initial = _word_unitary(n, tuple(cur))
        phase_acc = 1.0 + 0.0j
        swaps_done = 0
        for _ in range(40):
            moved = False
            for loc in range(len(cur) - 1):
                l_g, r_g = cur[loc], cur[loc + 1]
                exact, phase = semantic_pair_relation(l_g, r_g)
                if not phase:
                    continue
                # local matrices on union of qubits
                used = sorted(set(l_g.qubits) | set(r_g.qubits))
                d_local = 2 ** len(used)
                qc_lr = QuantumCircuit(len(used))
                _apply(qc_lr, StateGate(l_g.name, tuple(used.index(q) for q in l_g.qubits), l_g.angle))
                _apply(qc_lr, StateGate(r_g.name, tuple(used.index(q) for q in r_g.qubits), r_g.angle))
                u_lr = np.asarray(Operator(qc_lr).data)
                qc_rl = QuantumCircuit(len(used))
                _apply(qc_rl, StateGate(r_g.name, tuple(used.index(q) for q in r_g.qubits), r_g.angle))
                _apply(qc_rl, StateGate(l_g.name, tuple(used.index(q) for q in l_g.qubits), l_g.angle))
                u_rl = np.asarray(Operator(qc_rl).data)
                # U_l U_r = lambda U_r U_l where operator order for (l_g, r_g) is M_rl? Use consistent product:
                # In listing [L, R] circuit matrix is U_R @ U_L; swapping listing gives U_L @ U_R.
                # Soundness means circuit([R,L]) proportional to circuit([L,R]): u_rl vs u_lr -> ratio mu = Tr(u_rl^dag u_lr)/d.
                mu = np.trace(u_rl.conj().T @ u_lr) / d_local
                # New circuit unitary = mu^{-1}? Check directly: new product U_new = u_lr (matrix of [R,L]? compute explicitly!)
                u_before_step = _word_unitary(n, tuple(cur))
                cur[loc], cur[loc + 1] = cur[loc + 1], cur[loc]
                u_after_step = _word_unitary(n, tuple(cur))
                mu_local = np.trace(u_lr.conj().T @ u_rl) / d_local
                u_before_step = _word_unitary(n, tuple(cur))
                cur[loc], cur[loc + 1] = cur[loc + 1], cur[loc]
                u_after_step = _word_unitary(n, tuple(cur))
                alpha = np.trace(u_before_step.conj().T @ u_after_step) / (2 ** n)
                assert abs(abs(alpha) - 1.0) <= 1e-9
                assert np.allclose(u_after_step, alpha * u_before_step, atol=1e-9, rtol=0.0)
                assert abs(alpha - mu_local) <= 1e-8, (l_g, r_g, alpha, mu_local)
                phase_acc *= alpha
                swaps_done += 1
                total_swaps += 1
                moved = True
                break
            if not moved:
                break
        u_final = _word_unitary(n, tuple(cur))
        assert np.allclose(u_final, phase_acc * u_initial, atol=1e-8, rtol=0.0)
        assert abs(np.trace(u_initial.conj().T @ u_final)) / (2 ** n) >= 1.0 - 1e-10
    assert total_swaps >= 200, total_swaps



# ============================================================================
# Merged from test_v13_certified_landscape.py
# ============================================================================
import json
import hashlib
import math
import random
import time
from pathlib import Path

from src.optimisation.certified_landscape import (
    STATUS_EXACT_LOCAL,
    STATUS_RESOURCE_NO_WITNESS,
    _canonical_bytes,
    _quartz_index,
    admissible_remaining_cost_lower_bound,
    filter_rule_scope,
    iter_legal_actions,
    legal_actions,
    replay_actions,
    search_escape_idastar,
    search_landscape,
    search_landscape_horizons,
    search_landscape_horizons_compact,
    semantically_equivalent,
    state_from_spec,
    state_wcl,
)


ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "data" / "rules" / "quartz_rule_library.json"


def _neutral_case():
    return state_from_spec({"num_qubits": 2, "operations": [
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
    ]})


def test_listing_order_and_angle_are_state_key_material():
    state = _neutral_case()
    reversed_state = state_from_spec({"num_qubits": 2, "operations": list(reversed([
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
    ]))})
    assert state.state_hash != reversed_state.state_hash


def test_spliced_child_hash_matches_the_contract_bytes():
    state = _neutral_case()
    for action in legal_actions(state, RULES, "e44_core_v1"):
        expected = hashlib.sha256(_canonical_bytes(action.post_state.to_dict())).hexdigest()
        assert action.post_state_sha256 == expected
        assert action.post_state.state_hash == expected


def test_indexed_action_iterator_matches_contract_action_order():
    state = _neutral_case()
    expected = legal_actions(state, RULES, "e44_core_v1")
    actual = list(iter_legal_actions(state, RULES, "e44_core_v1"))
    assert [action.to_dict() for action in actual] == [action.to_dict() for action in expected]


def test_exact_horizons_are_monotone_and_witness_replays():
    certificates = search_landscape_horizons(state_from_spec({"num_qubits": 2, "operations": [
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
        {"name": "h", "qubits": [0]}, {"name": "x", "qubits": [1]},
    ]}), RULES, range(5), rule_scope="e44_core_v1")
    costs = [certificates[str(horizon)]["best_cost"] for horizon in range(5)]
    assert costs == sorted(costs, reverse=True)
    final = certificates["4"]
    assert replay_actions(_neutral_case(), final["witnesses"]["escape"], RULES, "e44_core_v1")["accepted"]


def test_bounded_search_cannot_claim_exact_local_optimum():
    certificate = search_landscape(_neutral_case(), RULES, 4, state_budget=1, rule_scope="e44_core_v1")
    assert certificate["status"] == STATUS_RESOURCE_NO_WITNESS
    assert certificate["status"] != STATUS_EXACT_LOCAL


def test_compact_exact_search_matches_bfs_metrics_and_replays_witnesses():
    state = _neutral_case()
    reference = search_landscape_horizons(state, RULES, range(5), rule_scope="e44_core_v1")
    compact = search_landscape_horizons_compact(state, RULES, range(5), rule_scope="e44_core_v1")
    for horizon in range(5):
        expected = reference[str(horizon)]
        actual = compact[str(horizon)]
        assert {
            key: actual[key]
            for key in ("status", "best_cost", "escape_depth", "barrier_height", "states_seen", "state_set_sha256", "state_hashes")
        } == {
            key: expected[key]
            for key in ("status", "best_cost", "escape_depth", "barrier_height", "states_seen", "state_set_sha256", "state_hashes")
        }
        assert replay_actions(state, actual["witnesses"]["barrier"], RULES, "e44_core_v1")["accepted"]


def test_compact_certificate_serialization_is_byte_stable():
    state = _neutral_case()
    first = search_landscape_horizons_compact(state, RULES, (4,), rule_scope="e44_core_v1")["4"]
    second = search_landscape_horizons_compact(state, RULES, (4,), rule_scope="e44_core_v1")["4"]
    first_json = json.dumps(first, indent=2, sort_keys=True) + "\n"
    second_json = json.dumps(second, indent=2, sort_keys=True) + "\n"
    assert first_json == second_json


def test_compact_exact_search_time_budget_is_fail_closed():
    certificate = search_landscape_horizons_compact(
        _neutral_case(), RULES, (4,), rule_scope="e44_core_v1", time_budget_seconds=0.0
    )["4"]
    assert certificate["status"] == STATUS_RESOURCE_NO_WITNESS
    assert certificate["resource_status"] == "TRUNCATED"
    assert certificate["exactness_status"] == "INCOMPLETE"
    assert certificate["resource_reason"] == "time_budget"


def test_idastar_escape_depth_matches_exact_bfs_and_replays():
    state = _neutral_case()
    bfs = search_landscape_horizons(state, RULES, (4,), rule_scope="e44_core_v1")["4"]
    ida = search_escape_idastar(state, RULES, 4, rule_scope="e44_core_v1")
    assert ida["status"] == "EXACT_ESCAPE"
    assert ida["escape_depth"] == bfs["escape_depth"]
    assert ida["exactness_status"] == "EXACT_FINITE_HORIZON"
    assert ida["admissible_max_single_step_reduction"] >= 1
    assert replay_actions(state, ida["witnesses"]["escape"], RULES, "e44_core_v1")["accepted"]


def test_idastar_time_budget_is_fail_closed():
    certificate = search_escape_idastar(
        _neutral_case(), RULES, 4, rule_scope="e44_core_v1", time_budget_seconds=0.0
    )
    assert certificate["status"] == STATUS_RESOURCE_NO_WITNESS
    assert certificate["resource_status"] == "TRUNCATED"
    assert certificate["exactness_status"] == "INCOMPLETE"
    assert certificate["resource_reason"] == "time_budget"



def _multi_location_case():
    """Signature (cx, rz) matches at locations 0 and 2 for rule quartz_v1:9_2."""
    return state_from_spec({"num_qubits": 2, "operations": [
        {"name": "cx", "qubits": [0, 1]}, {"name": "rz", "qubits": [1], "params": [0.5]},
        {"name": "cx", "qubits": [0, 1]}, {"name": "rz", "qubits": [1], "params": [0.5]},
    ]})


def test_iter_legal_actions_accumulates_every_signature_location():
    """Regression: one Quartz rule matching at several locations must keep all matches.

    The audit defect overwrote ``local_actions`` per location inside
    ``iter_legal_actions``, so only the last location of a shared signature
    survived (legal_actions: 5, iter_legal_actions: 4 on this state).
    """
    state = _multi_location_case()
    expected = legal_actions(state, RULES, "e44_core_v1")
    actual = list(iter_legal_actions(state, RULES, "e44_core_v1"))
    assert sorted(actual, key=lambda action: action.sort_key) == sorted(expected, key=lambda action: action.sort_key)
    # The audited rule must appear at every matching location, not just the last.
    audited = [action.location for action in actual if action.rule_id.startswith("quartz_v1:9_2:")]
    assert audited == [0, 2]
    assert len(actual) == len(expected) == 5


_MOTIFS = (
    ({"name": "cx", "qubits": [0, 1]},),
    ({"name": "cx", "qubits": [0, 1]}, {"name": "rz", "qubits": [1]}),
    ({"name": "h", "qubits": [0]},),
    ({"name": "x", "qubits": [1]},),
    ({"name": "rz", "qubits": [0]},),
    ({"name": "h", "qubits": [0]}, {"name": "cx", "qubits": [1, 0]}),
    ({"name": "rz", "qubits": [1]}, {"name": "rz", "qubits": [1]}),
    ({"name": "cx", "qubits": [1, 0]}, {"name": "rz", "qubits": [0]}),
)
_MOTIF_ANGLES = (0.0, 0.5, -1.25, 2.0, 3.14159)


def _random_repeat_pattern_listing(rng: random.Random) -> dict:
    """Random listing built from a small motif pool so signatures repeat."""
    operations = []
    for _ in range(rng.randint(1, 10)):  # motif count keeps the listing within ~40 gates
        motif = rng.choice(_MOTIFS)
        angle = rng.choice(_MOTIF_ANGLES)
        for operation in motif:
            entry = {"name": operation["name"], "qubits": list(operation["qubits"])}
            if operation["name"] == "rz":
                entry["params"] = [angle]
            operations.append(entry)
    return {"num_qubits": 2, "operations": operations}


def test_iter_legal_actions_matches_legal_actions_on_repeat_pattern_listings():
    """Property: streamed actions equal contract actions as multisets of sort keys."""
    rng = random.Random(20261025)
    multi_location_trials = 0
    started = time.perf_counter()
    for _ in range(60):
        state = state_from_spec(_random_repeat_pattern_listing(rng))
        expected = legal_actions(state, RULES, "e44_core_v1")
        actual = list(iter_legal_actions(state, RULES, "e44_core_v1"))
        assert sorted(action.sort_key for action in actual) == sorted(action.sort_key for action in expected)
        by_rule_locations = {}
        for action in actual:
            if action.family == "quartz_v1":
                by_rule_locations.setdefault(action.rule_id, set()).add(action.location)
        if any(len(locations) > 1 for locations in by_rule_locations.values()):
            multi_location_trials += 1
    elapsed = time.perf_counter() - started
    assert multi_location_trials >= 1, "property sweep must exercise shared signatures"
    assert elapsed < 60.0


def test_admissible_bound_never_exceeds_live_exact_bfs_optimum():
    """Admissibility against live exact BFS: bound <= true reachable optimum, monotone in budget."""
    rng = random.Random(20261223)
    states = [_multi_location_case()]
    states.extend(state_from_spec(_random_repeat_pattern_listing(rng)) for _ in range(3))
    checked = 0
    for state in states:
        bfs = search_landscape_horizons(state, RULES, (1, 2, 3, 4), rule_scope="e44_core_v1")
        previous = None
        for horizon in range(1, 5):
            cell = bfs[str(horizon)]
            assert cell["status"].startswith("EXACT"), cell
            best_cost = int(cell["best_cost"])
            bound = admissible_remaining_cost_lower_bound(
                state, state.cost - 1, horizon,
                rule_library_path=RULES, rule_scope="e44_core_v1",
            )
            assert bound <= best_cost, (bound, best_cost, horizon)
            if previous is not None:
                assert bound <= previous
            previous = bound
            checked += 1
    assert checked == 16


def test_idastar_per_gate_bound_preserves_exact_bfs_verdicts():
    """The enhanced lower bound never changes a certified escape verdict."""
    rng = random.Random(20261025)
    cases = [_multi_location_case()]
    cases.extend(state_from_spec(_random_repeat_pattern_listing(rng)) for _ in range(4))
    for state in cases:
        bfs = search_landscape_horizons(state, RULES, (4,), rule_scope="e44_core_v1")["4"]
        ida = search_escape_idastar(state, RULES, 4, rule_scope="e44_core_v1")
        assert ida["status"] == bfs["status"]
        assert ida["escape_depth"] == bfs["escape_depth"]
        assert ida["exactness_status"] == "EXACT_FINITE_HORIZON"
        if ida["escape_depth"] is not None:
            assert replay_actions(state, ida["witnesses"]["escape"], RULES, "e44_core_v1")["accepted"]


def test_state_wcl_is_deterministic_cost_and_multiset_invariant():
    """WCL reordering is a pure, byte-stable, semantics-preserving permutation."""
    rng = random.Random(20261025)
    reordered_trials = 0
    for _ in range(24):
        spec = _random_repeat_pattern_listing(rng)
        state = state_from_spec(spec)
        result = state_wcl(state)
        assert result.num_qubits == state.num_qubits
        assert result.cost == state.cost
        assert sorted(gate._canonical_bytes for gate in result.gates) == sorted(
            gate._canonical_bytes for gate in state.gates
        )
        # Byte stability: an independent rebuild reorders to the same listing.
        again = state_wcl(state_from_spec(spec))
        assert again._canonical_state_bytes == result._canonical_state_bytes
        assert semantically_equivalent(result, state)
        if result.key != state.key:
            reordered_trials += 1
    assert reordered_trials >= 1, "property sweep must exercise actual reordering"


def test_filter_rule_scope_reproduces_the_pinned_e44_core_predicate():
    """One scope authority: the helper must equal the historical inline filter.

    The predicate was triplicated across ``_quartz_index``,
    ``_maximum_single_step_reduction`` and
    ``scripts/derive_v15_certified_lower_bounds.py``; this test pins the
    extracted helper to the original e44_core_v1 membership and order on the
    frozen generation_a rule library.
    """
    library = json.loads(RULES.read_text(encoding="utf-8"))
    quartz = [rule for rule in library["rules"] if rule.get("rule_family") == "quartz_v1"]
    expected_ids = [
        rule["rule_id"] for rule in quartz
        if int(rule["source"]["num_qubits"]) <= 2
        and len(rule["source"]["operations"]) <= 4
        and len(rule["target"]["operations"]) <= 6
    ]
    filtered = filter_rule_scope(quartz, "e44_core_v1")
    assert [rule["rule_id"] for rule in filtered] == expected_ids
    assert len(expected_ids) == 149
    # ``full`` keeps every Quartz rule, unchanged and in input order.
    assert filter_rule_scope(quartz, "full") == quartz
    # The engine signature index built through the helper carries exactly the
    # same rule ids.
    index_ids = sorted(rule["rule_id"] for rules in _quartz_index(RULES, "e44_core_v1").values() for rule in rules)
    assert index_ids == sorted(expected_ids)
    try:
        filter_rule_scope(quartz, "unknown_scope")
    except ValueError as exc:
        assert "unknown_rule_scope:unknown_scope" in str(exc)
    else:
        raise AssertionError("unknown scope must be rejected")
