"""Regression tests for the exact symbolic phase-polynomial equivalence verifier."""

from __future__ import annotations

import math
import random

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from verification_suite.independent_equiv import exact_equivalent
from src.benchmarks.equivalence import (
    check_phase_polynomial_equivalence,
    phase_polynomial_unitary,
    simulate_phase_polynomial,
)


def _operator_equiv(qa: QuantumCircuit, qb: QuantumCircuit, mod_phase: bool) -> bool:
    ua = Operator(qa).data
    ub = Operator(qb).data
    if mod_phase:
        return bool(abs(np.trace(ua.conj().T @ ub)) / ua.shape[0] >= 1.0 - 1e-9)
    return bool(np.max(np.abs(ua - ub)) <= 1e-9)


def test_exact_equiv_matches_dense_operator_and_scales_to_100q() -> None:
    rng = random.Random(7)
    angles = [np.pi / 4, np.pi / 8, np.pi / 2, np.pi, 3 * np.pi / 8]
    for _ in range(25):
        n = rng.randint(2, 6)
        qa = QuantumCircuit(n)
        for _ in range(30):
            g = rng.choice(["x", "cx", "rz", "t", "s"])
            if g == "cx":
                a, b = rng.sample(range(n), 2)
                qa.cx(a, b)
            elif g == "x":
                qa.x(rng.randrange(n))
            else:
                qa.__getattribute__(g)(rng.randrange(n)) if g in ("t", "s") else qa.rz(rng.choice(angles), rng.randrange(n))
        qb = qa.copy()
        a, b = rng.sample(range(n), 2)
        qb.cx(a, b)
        qb.cx(a, b)
        r = exact_equivalent(qa, qb)
        assert r["equivalent"] is True

        qb_bad = qb.copy()
        qb_bad.rz(np.pi / 16, 0)
        assert exact_equivalent(qa, qb_bad)["equivalent"] is False

    # Large width N=100: symbolic exact proof, no 2^n matrices built.
    n = 100
    big = QuantumCircuit(n)
    for i in range(n - 1):
        big.cx(i, i + 1)
        big.rz(np.pi / 4, i)
    big_copy = big.copy()
    big_copy.cx(10, 20)
    big_copy.cx(10, 20)
    assert exact_equivalent(big, big_copy)["equivalent"] is True
    bad = big.copy()
    bad.cx(3, 50)
    assert exact_equivalent(big, bad)["equivalent"] is False


def test_irrational_and_near_rational_false_positives_zero_at_all_widths() -> None:
    sqrt2, e = math.sqrt(2), math.e
    for n in (1, 5, 256):
        # Standalone irrational distinct angles
        qa, qb = QuantumCircuit(n), QuantumCircuit(n)
        qa.rz(sqrt2, 0)
        qb.rz(e, 0)
        for mod in (True, False):
            r = exact_equivalent(qa, qb, mod_global_phase=mod)
            assert r["supported"] is True and r["equivalent"] is False
            assert check_phase_polynomial_equivalence(qa, qb, mod_phase=mod) is False

        # Embedded in a larger circuit with shared surrounding structure
        qa = QuantumCircuit(n)
        qb = QuantumCircuit(n)
        for w in range(n - 1):
            qa.cx(w, w + 1)
            qb.cx(w, w + 1)
        qa.rz(0.7, n - 1)
        qb.rz(0.7, n - 1)
        qa.rz(sqrt2, 0)
        qb.rz(e, 0)
        assert exact_equivalent(qa, qb)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qa, qb) is False

        # pi vs pi + 1e-9 (previous limit_denominator collision)
        qc1, qc2 = QuantumCircuit(n), QuantumCircuit(n)
        qc1.rz(math.pi, 0)
        qc2.rz(math.pi + 1e-9, 0)
        assert exact_equivalent(qc1, qc2)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qc1, qc2) is False

        # pi/4 vs pi/4 + 1e-16 (1-ulp adversarial collision attempt)
        qc3, qc4 = QuantumCircuit(n), QuantumCircuit(n)
        a_pert = math.pi / 4 + 1e-16
        assert a_pert != math.pi / 4
        qc3.rz(math.pi / 4, 0)
        qc4.rz(a_pert, 0)
        assert exact_equivalent(qc3, qc4)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qc3, qc4) is False


def test_global_phase_and_p_vs_rz_semantics() -> None:
    for theta in (0.7, math.pi / 4, math.sqrt(2), -0.913):
        qa, qb = QuantumCircuit(2), QuantumCircuit(2)
        qa.p(theta, 1)
        qb.rz(theta, 1)
        assert exact_equivalent(qa, qb, mod_global_phase=True)["equivalent"] is True
        assert exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qa, qb, mod_phase=True) is True
        assert check_phase_polynomial_equivalence(qa, qb, mod_phase=False) is False
        assert _operator_equiv(qa, qb, True) is True
        assert _operator_equiv(qa, qb, False) is False

    for gp in (0.3, math.pi / 2, -0.42):
        qa = QuantumCircuit(3)
        qa.cx(0, 1)
        qa.rz(0.37, 1)
        qb = qa.copy()
        qb.global_phase = gp
        assert exact_equivalent(qa, qb, mod_global_phase=True)["equivalent"] is True
        assert exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qa, qb, mod_phase=True) is True
        assert check_phase_polynomial_equivalence(qa, qb, mod_phase=False) is False
        # Same global_phase on both circuits -> exact matrix equal as well
        qc = qa.copy()
        qc.global_phase = gp
        assert exact_equivalent(qc, qb, mod_global_phase=False)["equivalent"] is True


def test_noncommuting_order_and_reversible_linear_mismatches() -> None:
    for t in (0.4, math.sqrt(2), math.pi / 4):
        qa = QuantumCircuit(2)
        qb = QuantumCircuit(2)
        qa.cx(0, 1)
        qa.rz(t, 1)
        qb.rz(t, 1)
        qb.cx(0, 1)
        assert exact_equivalent(qa, qb, mod_global_phase=True)["equivalent"] is False
        assert exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"] is False
        assert check_phase_polynomial_equivalence(qa, qb) is False

    # True commutation: RZ(theta) on CX control commutes with CX; RZ(theta) also commutes with Z
    qa = QuantumCircuit(3)
    qb = QuantumCircuit(3)
    qa.cx(0, 1)
    qa.rz(math.sqrt(2), 0)
    qa.z(1)
    qb.rz(math.sqrt(2), 0)
    qb.cx(0, 1)
    qb.z(1)
    assert exact_equivalent(qa, qb)["equivalent"] is True
    assert _operator_equiv(qa, qb, True) is True
    # X and RZ do NOT commute (X RZ(t) X = RZ(-t)): verifier must return False
    qc1, qc2 = QuantumCircuit(2), QuantumCircuit(2)
    qc1.rz(math.sqrt(2), 1); qc1.x(1)
    qc2.x(1); qc2.rz(math.sqrt(2), 1)
    assert exact_equivalent(qc1, qc2)["equivalent"] is False


def test_irrational_identity_insertion_positive_rate_high() -> None:
    rng = random.Random(2026)
    irr_pool = [math.sqrt(2), math.e, math.sqrt(3), 0.7, -0.123456789, 1.61803398875]
    gate_names = ["x", "cx", "rz", "p", "s", "t", "z", "swap"]

    def rand_gates(n: int, k: int):
        seq = []
        for _ in range(k):
            g = rng.choice(gate_names)
            if g in ("cx", "swap"):
                a, b = rng.sample(range(n), 2)
                seq.append((g, (a, b), None))
            elif g in ("x", "s", "t", "z"):
                seq.append((g, (rng.randrange(n),), None))
            else:
                seq.append((g, (rng.randrange(n),), rng.choice(irr_pool) if rng.random() < 0.6 else rng.uniform(-2, 2)))
        return seq

    def inv(g):
        nm, qs, ang = g
        if nm in ("x", "cx", "swap", "z"):
            return g
        if nm in ("rz", "p"):
            return (nm, qs, -ang)
        return ({"s": "sdg", "t": "tdg"}[nm], qs, None)

    def build(n: int, seq, gp: float = 0.0) -> QuantumCircuit:
        qc = QuantumCircuit(n)
        for nm, qs, a in seq:
            if nm in ("cx", "swap"):
                getattr(qc, nm)(*qs)
            elif nm in ("rz", "p"):
                getattr(qc, nm)(a, qs[0])
            else:
                getattr(qc, nm)(qs[0])
        if gp:
            qc.global_phase = gp
        return qc

    n_trials = 60
    ok_mod = ok_exact = 0
    for _ in range(n_trials):
        n = rng.randint(2, 7)
        base = rand_gates(n, 30)
        out = list(base)
        for _j in range(3):
            L = rand_gates(n, 6)
            block = L + [inv(g) for g in reversed(L)]
            pos = rng.randint(0, len(out))
            out[pos:pos] = block
        gp = rng.choice([0.0, 0.19])
        qa, qb = build(n, base, gp), build(n, out, gp)
        assert _operator_equiv(qa, qb, True) and _operator_equiv(qa, qb, False)
        ok_mod += int(exact_equivalent(qa, qb, mod_global_phase=True)["equivalent"] is True)
        ok_exact += int(exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"] is True)
    assert ok_mod >= int(0.98 * n_trials)
    assert ok_exact >= int(0.98 * n_trials)


def test_phase_polynomial_unitary_matches_operator_for_irrational_and_global_phase() -> None:
    rng = random.Random(99)
    for _ in range(30):
        n = rng.randint(1, 5)
        qc = QuantumCircuit(n)
        for _g in range(25):
            pool = ["x", "cx", "rz", "p", "s", "t", "z", "swap"] if n >= 2 else ["x", "rz", "p", "s", "t", "z"]
            g = rng.choice(pool)
            if g in ("cx", "swap"):
                a, b = rng.sample(range(n), 2)
                getattr(qc, g)(a, b)
            elif g in ("rz", "p"):
                getattr(qc, g)(rng.choice([0.7, math.pi / 4, math.sqrt(2), -math.e, 0.123456]), rng.randrange(n))
            else:
                getattr(qc, g)(rng.randrange(n))
        qc.global_phase = rng.choice([0.0, 0.37, math.pi / 7])
        u_sim = phase_polynomial_unitary(simulate_phase_polynomial(qc))
        u_op = Operator(qc).data
        assert np.max(np.abs(u_sim - u_op)) < 1e-12


def test_h_domain_exact_clifford_and_zero_tolerance_abstention() -> None:
    # Pure Clifford (mod_global_phase=True) -> exact signed-Pauli conjugation (zero floats)
    qa = QuantumCircuit(4)
    qa.h(0)
    qa.cx(0, 1)
    qa.s(2)
    qb = qa.copy()
    qb.cx(2, 3)
    qb.cx(2, 3)
    r_pos = exact_equivalent(qa, qb, mod_global_phase=True)
    assert r_pos["equivalent"] is True and r_pos["method"] == "exact_clifford_pauli_conjugation"
    qb_bad = qb.copy()
    qb_bad.h(3)
    r_neg = exact_equivalent(qa, qb_bad, mod_global_phase=True)
    assert r_neg["equivalent"] is False and r_neg["method"] == "exact_clifford_pauli_conjugation"

    # Strict global-phase mode on Clifford when Pauli images match -> explicit abstention (no approx)
    r_strict_cliff = exact_equivalent(qa, qb, mod_global_phase=False)
    assert r_strict_cliff["equivalent"] is None and r_strict_cliff["supported"] is False

    # Cross-check exact Pauli conjugation against dense Operator on 200 random pure Clifford circuits
    rng = random.Random(4242)
    cliff_1q = ["x", "y", "z", "h", "s", "sdg"]
    for _ in range(200):
        n = rng.randint(2, 5)
        base = QuantumCircuit(n)
        for _g in range(30):
            if rng.random() < 0.5:
                getattr(base, rng.choice(cliff_1q))(rng.randrange(n))
            else:
                a, b = rng.sample(range(n), 2)
                getattr(base, rng.choice(["cx", "cy", "cz", "swap"]))(a, b)
        pos = base.copy()
        a, b = rng.sample(range(n), 2)
        pos.cx(a, b)
        pos.cx(a, b)
        r_eq = exact_equivalent(base, pos, mod_global_phase=True)
        assert r_eq["supported"] is True and r_eq["equivalent"] is True

        mut = pos.copy()
        p = rng.randrange(n)
        mut.h(p)
        ov = abs(np.trace(Operator(base).data.conj().T @ Operator(mut).data)) / (1 << n)
        r_mut = exact_equivalent(base, mut, mod_global_phase=True)
        assert r_mut["equivalent"] is (bool(ov >= 1.0 - 1e-12))

    # Mixed non-Clifford + H outside symbolic domain -> explicit abstention, NEVER tolerance True
    qa_m = QuantumCircuit(4)
    qa_m.h(0)
    qa_m.cx(0, 1)
    qa_m.rz(0.37, 2)
    qb_m = qa_m.copy()
    r_abs_m = exact_equivalent(qa_m, qb_m, mod_global_phase=True)
    assert r_abs_m["supported"] is False and r_abs_m["equivalent"] is None

    # Red-team micro-perturbation probes (mpmath confirmed non-equivalent) must never return True
    for eps in (5e-11, 2e-11, 1e-12, 1e-14, 1e-15):
        qa = QuantumCircuit(3)
        qa.h(0)
        qb = QuantumCircuit(3)
        qb.h(0)
        qb.rz(eps, 1)
        for mod in (True, False):
            r = exact_equivalent(qa, qb, mod_global_phase=mod)
            assert r["equivalent"] is not True
            assert not (r["supported"] is True and r["equivalent"] is True)
    qa_c = QuantumCircuit(3)
    qa_c.cx(0, 1)
    qa_c.h(0)
    qb_c = qa_c.copy()
    qb_c.cp(1e-11, 0, 1)
    assert exact_equivalent(qa_c, qb_c)["equivalent"] is not True

    # n > 10 pure Clifford -> exact Pauli conjugation works at arbitrary width (zero matrices)
    qa_big = QuantumCircuit(16)
    qa_big.h(0)
    qa_big.cx(0, 1)
    qb_big = qa_big.copy()
    r_big_pos = exact_equivalent(qa_big, qb_big, mod_global_phase=True)
    assert r_big_pos["supported"] is True and r_big_pos["equivalent"] is True
    qb_big_neg = qb_big.copy()
    qb_big_neg.x(5)
    r_big_neg = exact_equivalent(qa_big, qb_big_neg, mod_global_phase=True)
    assert r_big_neg["supported"] is True and r_big_neg["equivalent"] is False

    # n > 10 mixed non-Clifford outside symbolic domain -> explicit abstention
    qa_abs = QuantumCircuit(16)
    qa_abs.h(0)
    qa_abs.rz(0.37, 0)
    qb_abs = qa_abs.copy()
    r_abs = exact_equivalent(qa_abs, qb_abs)
    assert r_abs["supported"] is False and r_abs["equivalent"] is None
    qb_abs_neg = qb_abs.copy()
    qb_abs_neg.x(5)
    r_abs_neg = exact_equivalent(qa_abs, qb_abs_neg)
    assert r_abs_neg["supported"] is False and r_abs_neg["equivalent"] is None
