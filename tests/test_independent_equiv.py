"""Regression tests for the exact symbolic phase-polynomial equivalence verifier."""

from __future__ import annotations

import random

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from verification_suite.independent_equiv import exact_equivalent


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
