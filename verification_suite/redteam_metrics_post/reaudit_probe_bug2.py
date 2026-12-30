"""Fast numpy-based probe of Clifford conjugation bug and exact_equivalent FPs."""
import os
import sys
import random
import itertools

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from qiskit import QuantumCircuit
from verification_suite.independent_equiv import exact_equivalent, _clifford_conjugation_images

I2 = np.eye(2, dtype=complex)
X = np.array([[0, 1], [1, 0]], dtype=complex)
Y = np.array([[0, -1j], [1j, 0]], dtype=complex)
Z = np.array([[1, 0], [0, -1]], dtype=complex)
H = np.array([[1, 1], [1, -1]], dtype=complex) / np.sqrt(2)
S = np.array([[1, 0], [0, 1j]], dtype=complex)
SDG = np.array([[1, 0], [0, -1j]], dtype=complex)

G1 = {"x": X, "y": Y, "z": Z, "h": H, "s": S, "sdg": SDG}


def embed_1q(u, n, q):
    # qiskit little endian: qubit q corresponds to factor position n-1-q from left
    mats = [I2] * n
    mats[n - 1 - q] = u
    out = mats[0]
    for m in mats[1:]:
        out = np.kron(out, m)
    return out


def embed_2q(u, n, a, b):
    # apply 4x4 u on qubits (a,b) where a is first operand (control for cx/cy)
    dim = 1 << n
    U = np.zeros((dim, dim), dtype=complex)
    # local basis index bit 0 = a, bit 1 = b (little-endian local convention of Qiskit)
    qmask = (1 << a) | (1 << b)
    groups = []
    for lin in range(4):
        base = ((lin & 1) * (1 << a)) | (((lin >> 1) & 1) * (1 << b))
        rows = [r for r in range(dim) if (r & qmask) == base]
        groups.append(rows)
    for lo in range(4):
        for li in range(4):
            val = u[lo][li]
            if val != 0:
                for ro, ri in zip(groups[lo], groups[li]):
                    U[ro, ri] = val
    return U


def circuit_matrix(qc):
    n = qc.num_qubits
    U = np.eye(1 << n, dtype=complex)
    for inst in qc.data:
        name = inst.operation.name
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        if name in G1:
            M = embed_1q(G1[name], n, qpos[0])
        elif name == "cx":
            M = embed_2q(np.array([[1,0,0,0],[0,0,0,1],[0,0,1,0],[0,1,0,0]], dtype=complex), n, qpos[0], qpos[1])
        elif name == "cy":
            cy = np.array([[1,0,0,0],[0,0,0,-1j],[0,0,1,0],[0,1j,0,0]], dtype=complex)
            # standard CY: control qpos[0], target qpos[1]
            cy = np.array([[1,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]], dtype=complex)
            # build properly via kron formula: P0 control on a, Y on b
            c_not = embed_2q(np.array([[1,0,0,0],[0,0,0,1],[0,0,1,0],[0,1,0,0]], dtype=complex), n, qpos[0], qpos[1])
            p0_a = np.eye(1 << n, dtype=complex)
            # project |0> on a, apply Y on b: easier compute via full matrix multiplication
            # do general 4x4 embedding directly with basis state bit mapping
            M = np.zeros((1 << n, 1 << n), dtype=complex)
            u_local = np.array([[1,0,0,0],[0,0,0,-1j],[0,0,1,0],[0,1j,0,0]], dtype=complex)
            qmask = (1 << qpos[0]) | (1 << qpos[1])
            groups = []
            for lin in range(4):
                base = ((lin & 1) * (1 << qpos[0])) | (((lin >> 1) & 1) * (1 << qpos[1]))
                groups.append([r for r in range(1 << n) if (r & qmask) == base])
            for lo in range(4):
                for li in range(4):
                    if u_local[lo][li] != 0:
                        for ro, ri in zip(groups[lo], groups[li]):
                            M[ro, ri] = u_local[lo][li]
        elif name == "cz":
            M = np.eye(1 << n, dtype=complex)
            bit = (1 << qpos[0]) | (1 << qpos[1])
            for r in range(1 << n):
                if (r & bit) == bit:
                    M[r, r] = -1
        elif name == "swap":
            M = np.eye(1 << n, dtype=complex)
            a, b = qpos
            for r in range(1 << n):
                ba, bb = (r >> a) & 1, (r >> b) & 1
                if ba != bb:
                    r2 = r ^ ((1 << a) | (1 << b))
                    M[r, r] = 0
                    M[r2, r] = 1
        else:
            raise ValueError(name)
        U = M @ U
    if qc.global_phase:
        U = np.exp(1j * float(qc.global_phase)) * U
    return U


def proj_diff(Ua, Ub):
    # min over global phase of max abs diff, via inner product trace norm
    prod = Ua.conj().T @ Ub
    # projective equality iff Ua^dag Ub = scalar -> all entries off diag ~0, diag equal
    phase = np.vdot(Ua, Ub)
    if abs(phase) < 1e-9:
        return 1.0
    alpha = np.exp(-1j * np.angle(phase))
    return float(np.max(np.abs(Ua - alpha * Ub)))


if __name__ == "__main__":
    # Check single gate true conjugation vs _clifford_conjugation_images on n=2
    qa = QuantumCircuit(2); qa.cx(0, 1); qa.h(0)
    qb = QuantumCircuit(2); qb.cx(0, 1); qb.h(0)
    print("self eq check sanity:", exact_equivalent(qa, qb))

    # Find minimal FP: qa pure Clifford with h/cx/cy, qb random pure Clifford, compare exact_equivalent True vs proj_diff
    rng = random.Random(7)
    seen = {}
    fp_examples = []
    n_fp = 0
    n_checked_true = 0
    for trial in range(20000):
        n = 2
        qc = QuantumCircuit(n)
        for _ in range(rng.randint(1, 4)):
            g = rng.choice(["h", "s", "sdg", "x", "y", "z", "cx", "cy", "cz", "swap"])
            if g in ("cx", "cy", "cz", "swap"):
                a, b = (0, 1) if rng.random() < 0.5 else (1, 0)
                getattr(qc, g)(a, b)
            else:
                getattr(qc, g)(rng.randrange(n))
        imgs = _clifford_conjugation_images(qc)
        if imgs in seen:
            prev = seen[imgs]
            n_checked_true += 1
            r = exact_equivalent(prev, qc, mod_global_phase=True)
            if r["equivalent"] is True and r.get("method") == "exact_clifford_pauli_conjugation":
                d = proj_diff(circuit_matrix(prev), circuit_matrix(qc))
                if d > 1e-6:
                    n_fp += 1
                    if len(fp_examples) < 5:
                        def desc(c):
                            return [(i.operation.name, [c.find_bit(q).index for q in i.qubits]) for i in c.data]
                        fp_examples.append({"qa": desc(prev), "qb": desc(qc), "proj_unitary_max_diff": d})
        else:
            seen[imgs] = qc
    print("checked True via clifford conjugation:", n_checked_true, "FPs:", n_fp)
    for ex in fp_examples:
        print(ex)
