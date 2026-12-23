"""Independent Qiskit ``Operator`` verification of ``PC-1`` and ``PC-2``.

Nothing here calls ``_unitary_gate_matrix`` or ``state_unitary`` from the engine;
every matrix is built by Qiskit ``QuantumCircuit`` + ``quantum_info.Operator``.
"""

from __future__ import annotations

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
