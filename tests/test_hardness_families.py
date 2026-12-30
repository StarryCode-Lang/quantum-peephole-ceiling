"""Tests for Theorem-7 hardness family construction."""

import unittest

import numpy as np
from qiskit.quantum_info import Operator

from src.circuits.hardness_families import make_theorem7_hardness_family


class TestTheorem7HardnessFamily(unittest.TestCase):
    def test_circuit_implements_identity(self):
        for n in (4, 6, 8):
            with self.subTest(n=n):
                qc = make_theorem7_hardness_family(n)
                u = Operator(qc).data
                dim = 2 ** n
                self.assertTrue(np.allclose(u, np.eye(dim)))

    def test_invalid_n_raises(self):
        with self.assertRaises(ValueError):
            make_theorem7_hardness_family(3)
        with self.assertRaises(ValueError):
            make_theorem7_hardness_family(5)


if __name__ == '__main__':
    unittest.main()
