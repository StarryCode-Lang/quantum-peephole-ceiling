"""Verify minimal FPs with Qiskit Operator and mpmath 80-digit independent oracle."""
import os
import sys

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "verification_suite" / "redteam_metrics_post"))

from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from verification_suite.independent_equiv import exact_equivalent, _clifford_conjugation_images
from reaudit_probe_bug2 import circuit_matrix, proj_diff
import mpmath as mp

mp.mp.dps = 80


def mp_clifford_unitary(qc):
    """Independent 80-digit mpmath matrix for pure Clifford gates (x,y,z,h,s,sdg,cx,cy,cz,swap)."""
    n = qc.num_qubits
    dim = 1 << n
    I = mp.mpc(0, 1)
    s2 = 1 / mp.sqrt(2)
    mats1 = {
        "x": [[0, 1], [1, 0]],
        "y": [[0, -I], [I, 0]],
        "z": [[1, 0], [0, -1]],
        "h": [[s2, s2], [s2, -s2]],
        "s": [[1, 0], [0, I]],
        "sdg": [[1, 0], [0, -I]],
    }
    # build 2-qubit local 4x4 matrices in local index where bit0 = qpos[0], bit1 = qpos[1]
    # check: for cx with control qpos[0] (local bit 0), target qpos[1] (local bit 1):
    # basis order (b1 b0): |00>=0, |01>=(b1=0,b0=1)=1, |10>=(b1=1,b0=0)=2, |11>=3
    # control = bit0 (value 1 state), target = bit1: swapping target on states 1 (01) and 3 (11)?
    # In Qiskit CXGate matrix in standard little-endian operator basis (qubit0 is LSB):
    # Qiskit CX matrix is [[1,0,0,0],[0,0,0,1],[0,0,1,0],[0,1,0,0]] for control 0, target 1.
    # We will compute local matrix by applying 1q/2q via full-kron on n qubits directly using qubit index positions:
    def apply_1q(U, M, q):
        qpos_bit = 1 << q
        U_new = [[mp.mpc(0) for _ in range(dim)] for _ in range(dim)]
        for r in range(dim):
            for c in range(dim):
                # decompose matrix product: easier do full matrix multiply on subspace
                pass
        # simpler: construct full operator via kron of I/M in little-endian (q0 rightmost)
        factors = []
        for pos in range(n - 1, -1, -1):
            factors.append(M if pos == q else [[1, 0], [0, 1]])
        F = factors[0]
        for nxt in factors[1:]:
            rows, cols = len(F), len(F[0])
            nrows, ncols = len(nxt), len(nxt[0])
            NF = [[mp.mpc(0) for _ in range(cols * ncols)] for _ in range(rows * nrows)]
            for i in range(rows):
                for j in range(cols):
                    for k in range(nrows):
                        for l in range(ncols):
                            NF[i * nrows + k][j * ncols + l] = F[i][j] * nxt[k][l]
            F = NF
        out = [[mp.mpc(0) for _ in range(dim)] for _ in range(dim)]
        for i in range(dim):
            for j in range(dim):
                s = mp.mpc(0)
                for k in range(dim):
                    s += F[i][k] * U[k][j]
                out[i][j] = s
        return out

    def kron_factor_list(m_list):
        F = m_list[0]
        for nxt in m_list[1:]:
            rows, cols = len(F), len(F[0])
            nrows, ncols = len(nxt), len(nxt[0])
            NF = [[mp.mpc(0) for _ in range(cols * ncols)] for _ in range(rows * nrows)]
            for i in range(rows):
                for j in range(cols):
                    for k in range(nrows):
                        for l in range(ncols):
                            NF[i * nrows + k][j * ncols + l] = F[i][j] * nxt[k][l]
            F = NF
        return F

    U = [[mp.mpc(1) if i == j else mp.mpc(0) for j in range(dim)] for i in range(dim)]
    for inst in qc.data:
        name = inst.operation.name
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        if name in mats1:
            F = kron_factor_list([mats1[name] if pos == qpos[0] else [[1, 0], [0, 1]] for pos in range(n - 1, -1, -1)])
        elif name in ("cx", "cy", "cz"):
            # q0_local = qpos[0] (control), q1_local = qpos[1] (target)
            # control = qpos[0]: projector P0 on control tensor I + P1 on control tensor M_target
            # in little-endian full kron: factor for qpos in reversed(range(n))
            P0 = [[1, 0], [0, 0]]
            P1 = [[0, 0], [0, 1]]
            if name == "cx":
                Mt = [[0, 1], [1, 0]]
            elif name == "cy":
                Mt = [[0, -I], [I, 0]]
            else:
                Mt = [[1, 0], [0, -1]]  # cz symmetric
            # For cz: P0 (x) I + P1 (x) Z
            factors0 = [P0 if pos == qpos[0] else ([[1, 0], [0, 1]] if pos != qpos[1] else [[1, 0], [0, 1]]) for pos in range(n - 1, -1, -1)]
            # simpler: term0 = I except P0 on control; term1 = I except P1 on control and Mt on target (for cz: I on target? no Z on target)
            f0 = [P0 if pos == qpos[0] else [[1, 0], [0, 1]] for pos in range(n - 1, -1, -1)]
            f1 = []
            for pos in range(n - 1, -1, -1):
                if pos == qpos[0]:
                    f1.append(P1)
                elif pos == qpos[1]:
                    f1.append(Mt)
                else:
                    f1.append([[1, 0], [0, 1]])
            F0 = kron_factor_list(f0)
            F1 = kron_factor_list(f1)
            F = [[F0[i][j] + F1[i][j] for j in range(dim)] for i in range(dim)]
        elif name == "swap":
            # swap on a,b: sum over |i,j><j,i|
            F = [[mp.mpc(0) for _ in range(dim)] for _ in range(dim)]
            a, b = qpos
            for r in range(dim):
                ba, bb = (r >> a) & 1, (r >> b) & 1
                src = r
                dst = r ^ ((1 << a) | (1 << b)) if ba != bb else r
                F[dst][src] = 1
        else:
            raise ValueError(name)
        U = [[sum(F[i][k] * U[k][j] for k in range(dim)) for j in range(dim)] for i in range(dim)]
    if qc.global_phase:
        fac = mp.exp(1j * mp.mpf(str(float(qc.global_phase))))
        U = [[fac * U[i][j] for j in range(dim)] for i in range(dim)]
    return U


def mp_projective_residual(Ua, Ub):
    dim = len(Ua)
    # trace(Ua^dag Ub)
    tr = mp.mpc(0)
    for i in range(dim):
        for j in range(dim):
            tr += mp.conj(Ua[j][i]) * Ub[j][i]
    alpha = mp.exp(-1j * mp.arg(tr)) if abs(tr) > mp.mpf("1e-30") else mp.mpc(1)
    m = mp.mpf(0)
    for i in range(dim):
        for j in range(dim):
            d = abs(Ua[i][j] - alpha * Ub[i][j])
            if d > m:
                m = d
    return float(m)


if __name__ == "__main__":
    for build in [lambda q: q.cy(0, 1), lambda q: q.cy(1, 0), lambda q: q.cz(1, 0), lambda q: q.cx(1, 0), lambda q: q.swap(0, 1)]:
        q = QuantumCircuit(2)
        build(q)
        print("numpy vs qiskit max diff:", float(np.max(np.abs(circuit_matrix(q) - Operator(q).data))))

    cases = [
        ([("h", (0,)), ("cx", (0, 1))], [("h", (0,)), ("cx", (1, 0))]),
        ([("h", (1,)), ("cx", (1, 0))], [("h", (1,)), ("cx", (0, 1))]),
        ([("cz", (1, 0)), ("h", (1,))], [("h", (1,)), ("cx", (1, 0))]),
        ([("cy", (0, 1))], [("s", (1,)), ("cx", (0, 1))]),
    ]
    for seq_a, seq_b in cases:
        a = QuantumCircuit(2)
        b = QuantumCircuit(2)
        for g, qs in seq_a:
            getattr(a, g)(*qs)
        for g, qs in seq_b:
            getattr(b, g)(*qs)
        Ua, Ub = Operator(a).data, Operator(b).data
        r_t = exact_equivalent(a, b, True)
        r_f = exact_equivalent(a, b, False)
        mp_res_t = mp_projective_residual(mp_clifford_unitary(a), mp_clifford_unitary(b))
        print("A:", seq_a, "B:", seq_b)
        print("  Qiskit Operator proj_diff:", proj_diff(Ua, Ub), "mpmath80 proj_resid:", mp_res_t)
        print("  mod=True:", r_t.get("equivalent"), r_t.get("supported"), r_t.get("method"))
        print("  mod=False:", r_f.get("equivalent"), r_f.get("supported"), r_f.get("method"))
