"""Red-team re-audit probe for new exact_clifford_pauli_conjugation path."""
import os
import sys
import random

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from verification_suite.independent_equiv import exact_equivalent, _clifford_conjugation_images

rng = random.Random(123)
seen = {}
fps = []
for trial in range(30000):
    n = 2
    qc = QuantumCircuit(n)
    seq = []
    for _ in range(rng.randint(1, 6)):
        g = rng.choice(["h", "s", "x", "cx", "cz", "swap"])
        if g in ("cx", "cz", "swap"):
            a, b = (0, 1) if rng.random() < 0.5 else (1, 0)
            getattr(qc, g)(a, b)
            seq.append(f"{g}({a},{b})")
        else:
            a = rng.randrange(n)
            getattr(qc, g)(a)
            seq.append(f"{g}({a})")
    imgs = _clifford_conjugation_images(qc)
    U = Operator(qc).data
    if imgs in seen:
        prev_qc, prev_seq = seen[imgs]
        Ub = Operator(prev_qc).data
        tr = np.trace(Ub.conj().T @ U)
        ph = np.angle(tr)
        res = float(np.max(np.abs(U - np.exp(1j * ph) * Ub)))
        if res > 1e-6:
            r = exact_equivalent(prev_qc, qc, mod_global_phase=True)
            if r["equivalent"] is True:
                fps.append((prev_seq, seq, res))
                if len(fps) <= 5:
                    r2 = exact_equivalent(prev_qc, qc, mod_global_phase=False)
                    print("FP FOUND! prev=", prev_seq, "cur=", seq, "true_unitary_diff=", res)
                    print("   method=", r.get("method"), "supported=", r.get("supported"))
                    print("   mod=False verdict:", r2["equivalent"], r2.get("supported"))
    else:
        seen[imgs] = (qc, seq)

print("Total FPs in 30k random search:", len(fps))
