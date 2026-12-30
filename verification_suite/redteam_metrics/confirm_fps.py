"""Confirm exact unitary non-equivalence of verifier false positives and test rational-only mode."""
from __future__ import annotations
import json, math, random, sys
from pathlib import Path
import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from verification_suite.independent_equiv import exact_equivalent
from src.benchmarks.equivalence import compare_phase_polynomial


def exact_max_diff(qa, qb):
    ua, ub = Operator(qa).data, Operator(qb).data
    # best global phase alignment via SVD-free largest singular vector or trace phase, then max residual over nearby phases
    # exact minimal max-entry residual: projective equivalence iff U_b = c U_a with |c|=1; check c = phase of first nonzero inner product
    prod = ua.conj().T @ ub
    tr = np.trace(prod)
    phase = tr / abs(tr) if abs(tr) > 0 else 1.0
    # for projective equality tr(U_a^dag U_b) = dim * c, so c = tr/dim directly when projectively equal; use argmax overlap phase robustly
    c = tr / (ua.shape[0]) if abs(tr / ua.shape[0]) > 0.5 else phase
    return float(np.max(np.abs(ub - c * ua)))


res = {}
qa, qb = QuantumCircuit(1), QuantumCircuit(1)
qa.rz(math.sqrt(2), 0); qb.rz(math.e, 0)
res["fp_sqrt2_vs_e"] = {
    "indep": exact_equivalent(qa, qb),
    "bench": compare_phase_polynomial(qa, qb)["equivalent"],
    "max_abs_unitary_diff_after_global_phase_align": exact_max_diff(qa, qb),
}

qa = QuantumCircuit(2)
qb = QuantumCircuit(2)
qa.p(0.7, 0); qb.rz(0.7, 0)
res["p07_vs_rz07_exact_mode"] = {
    "indep_mod_false": exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"],
    "max_abs_exact_matrix_diff": float(np.max(np.abs(Operator(qa).data - Operator(qb).data))),
}

qa = QuantumCircuit(1)
qb = QuantumCircuit(1)
qa.global_phase = math.pi / 2
res["global_phase_pi2_mod_false"] = {
    "indep_mod_false": exact_equivalent(qa, qb, mod_global_phase=False)["equivalent"],
    "max_abs_exact_matrix_diff": float(np.max(np.abs(Operator(qa).data - Operator(qb).data))),
}

qa, qb = QuantumCircuit(1), QuantumCircuit(1)
qa.rz(math.pi + 1e-9, 0); qb.rz(math.pi, 0)
res["rz_pi_plus_1e9_vs_pi"] = {
    "indep": exact_equivalent(qa, qb)["equivalent"],
    "bench": compare_phase_polynomial(qa, qb)["equivalent"],
    "max_abs_unitary_diff_after_global_phase_align": exact_max_diff(qa, qb),
}

# Rational-only exact tests of indep verifier with mid-circuit L*L^-1 splicing at N=16,128,256
rat_fracs = [(1, 4), (1, 8), (-1, 8), (1, 2), (-1, 2), (3, 8), (1, 12), (5, 12), (1, 1), (2, 1)]
rat_stats = {}
for n in (16, 128, 256):
    rng = random.Random(9000 + n)
    ok = 0
    for s in range(5):
        base = []
        for _ in range(15 * n):
            u = rng.random()
            if u < 0.35:
                base.append(("x", (rng.randrange(n),), None))
            elif u < 0.85:
                a, b = rng.sample(range(n), 2)
                base.append(("cx", (a, b), None))
            else:
                num, den = rng.choice(rat_fracs)
                base.append(("rz", (rng.randrange(n),), 2 * math.pi * num / den))
        out = list(base)
        for _ in range(4):
            L = []
            for _ in range(6):
                if rng.random() < 0.5:
                    L.append(("x", (rng.randrange(n),), None))
                else:
                    num, den = rng.choice(rat_fracs)
                    L.append(("rz", (rng.randrange(n),), 2 * math.pi * num / den))
            invL = []
            for nm, qs, ang in reversed(L):
                invL.append((nm, qs, None if ang is None else -ang))
            out[rng.randint(0, len(out)):0] = []  # no-op keep positions simple
            pos = rng.randint(0, len(out))
            out[pos:pos] = L + invL
        qa = QuantumCircuit(n)
        qb = QuantumCircuit(n)
        for name, qs, a in base:
            if name == "x":
                qa.x(qs[0])
            elif name == "cx":
                qa.cx(*qs)
            else:
                qa.rz(a, qs[0])
        for name, qs, a in out:
            if name == "x":
                qb.x(qs[0])
            elif name == "cx":
                qb.cx(*qs)
            else:
                qb.rz(a, qs[0])
        if exact_equivalent(qa, qb)["equivalent"] is True:
            ok += 1
    rat_stats[str(n)] = f"{ok}/5 positive L*L^-1 mid-circuit pass with rational-only angles"

res["rational_only_midcircuit_identity_pass"] = rat_stats
(ROOT / "verification_suite/redteam_metrics/part2b_confirm_fps.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
print(json.dumps(res, indent=2))
