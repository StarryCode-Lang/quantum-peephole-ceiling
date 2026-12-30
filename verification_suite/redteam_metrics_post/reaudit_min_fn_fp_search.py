"""Search minimal FP and FN for exact_clifford_pauli_conjugation and verify with Qiskit Operator."""
import os
import sys
import itertools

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
from reaudit_probe_bug2 import circuit_matrix, proj_diff

# Library of tiny gate blocks on n=2 (must include at least one non-symbolic gate to reach fallback:
# non-symbolic pure Clifford gates are h, y, cy; h on either wire, y on either wire, cy)
BLOCKS = [
    ("h0", lambda q: q.h(0)),
    ("h1", lambda q: q.h(1)),
    ("y0", lambda q: q.y(0)),
    ("y1", lambda q: q.y(1)),
    ("cy01", lambda q: q.cy(0, 1)),
    ("cy10", lambda q: q.cy(1, 0)),
    ("cx01", lambda q: q.cx(0, 1)),
    ("cx10", lambda q: q.cx(1, 0)),
    ("cz01", lambda q: q.cz(0, 1)),
    ("cz10", lambda q: q.cz(1, 0)),
    ("s0", lambda q: q.s(0)),
    ("s1", lambda q: q.s(1)),
    ("x0", lambda q: q.x(0)),
    ("x1", lambda q: q.x(1)),
]

# Generate all circuits of total gate count 1 and 2 and group by projective unitary equivalence
circs = []
for L in (1, 2):
    for combo in itertools.product(BLOCKS, repeat=L):
        # skip pure symbolic (only reachable via fallback if combo contains h/y/cy)
        names = [n for n, _ in combo]
        if not any(n in ("h0", "h1", "y0", "y1", "cy01", "cy10") for n in names):
            continue
        qc = QuantumCircuit(2)
        for _, fn in combo:
            fn(qc)
        circs.append((tuple(n for n, _ in combo), qc))

print("num circuits in search pool:", len(circs))
mats = [circuit_matrix(qc) for _, qc in circs]

# bucket by rounded matrix signature (mod global phase)
def sig(U):
    phase = np.angle(U.flat[np.argmax(np.abs(U.flat))])
    U2 = np.exp(-1j * phase) * U
    return tuple(np.round(U2.real.flatten(), 6)) + tuple(np.round(U2.imag.flatten(), 6))

from collections import defaultdict
buckets = defaultdict(list)
for i, (s, qc) in enumerate(circs):
    buckets[sig(mats[i])].append(i)

fps = []
for key, idxs in buckets.items():
    if len(idxs) < 2:
        continue
    for a in range(len(idxs)):
        for b in range(a + 1, len(idxs)):
            ia, ib = idxs[a], idxs[b]
            ra = exact_equivalent(circs[ia][1], circs[ib][1], True)
            rb = exact_equivalent(circs[ib][1], circs[ia][1], True)
            if ra["equivalent"] is False or rb["equivalent"] is False:
                fnr = ra if ra["equivalent"] is False else rb
                # false negative!
                print("FN found! lens:", len(circs[ia][0]), len(circs[ib][0]), circs[ia][0], "vs", circs[ib][0], fnr.get("method"))
                fps.append(("FN", circs[ia][0], circs[ib][0]))
                break
        if len(fps) >= 6:
            break
    if len(fps) >= 6:
        break

# exhaustive FP across all pairs with total len minimal
all_fps = []
for i in range(len(circs)):
    for j in range(i + 1, len(circs)):
        if len(circs[i][0]) + len(circs[j][0]) > 4:
            continue
        r = exact_equivalent(circs[i][1], circs[j][1], True)
        if r["equivalent"] is True and r.get("method") == "exact_clifford_pauli_conjugation":
            if sig(mats[i]) != sig(mats[j]):
                all_fps.append((len(circs[i][0]) + len(circs[j][0]), circs[i][0], circs[j][0], i, j))

all_fps.sort(key=lambda x: x[0])
print("min FP total gate count:", all_fps[0][0] if all_fps else None, "count of FPs (<=4 gates):", len(all_fps))
seen_seq = set()
shown = 0
for tot, sa, sb, i, j in all_fps:
    if (sa, sb) in seen_seq:
        continue
    seen_seq.add((sa, sb))
    Ua, Ub = Operator(circs[i][1]).data, Operator(circs[j][1]).data
    print("FP example:", sa, "vs", sb, "numpy_diff=", proj_diff(mats[i], mats[j]), "qiskit_Op_diff=", proj_diff(Ua, Ub))
    shown += 1
    if shown >= 8:
        break
