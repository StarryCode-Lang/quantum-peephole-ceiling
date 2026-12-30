"""Fast exact unitary simulator for 1-5 qubit circuits (little-endian qiskit convention)."""

from __future__ import annotations

import hashlib
import math
from functools import lru_cache
import numpy as np

from .gates import Gate


@lru_cache(maxsize=65536)
def _one_q_matrix(name: str, angle: float | None) -> np.ndarray:
    if name == "h":
        s = 1.0 / math.sqrt(2.0)
        return np.array([[s, s], [s, -s]], dtype=np.complex128)
    if name == "x":
        return np.array([[0, 1], [1, 0]], dtype=np.complex128)
    if name == "y":
        return np.array([[0, -1j], [1j, 0]], dtype=np.complex128)
    if name == "z":
        return np.array([[1, 0], [0, -1]], dtype=np.complex128)
    if name == "s":
        return np.array([[1, 0], [0, 1j]], dtype=np.complex128)
    if name == "sdg":
        return np.array([[1, 0], [0, -1j]], dtype=np.complex128)
    if name == "t":
        return np.array([[1, 0], [0, np.exp(1j * math.pi / 4)]], dtype=np.complex128)
    if name == "tdg":
        return np.array([[1, 0], [0, np.exp(-1j * math.pi / 4)]], dtype=np.complex128)
    if name == "sx":
        return np.array([[0.5 + 0.5j, 0.5 - 0.5j], [0.5 - 0.5j, 0.5 + 0.5j]], dtype=np.complex128)
    if name == "sxdg":
        return np.array([[0.5 - 0.5j, 0.5 + 0.5j], [0.5 + 0.5j, 0.5 - 0.5j]], dtype=np.complex128)
    if name in ("rz", "u1", "p") and angle is not None:
        return np.array([[np.exp(-0.5j * angle), 0], [0, np.exp(0.5j * angle)]], dtype=np.complex128)
    if name == "rx" and angle is not None:
        c, s = math.cos(angle / 2), math.sin(angle / 2)
        return np.array([[c, -1j * s], [-1j * s, c]], dtype=np.complex128)
    if name == "ry" and angle is not None:
        c, s = math.cos(angle / 2), math.sin(angle / 2)
        return np.array([[c, -s], [s, c]], dtype=np.complex128)
    raise ValueError(f"Unsupported 1q gate: {name} {angle}")


@lru_cache(maxsize=16384)
def _two_q_matrix(name: str, angle: float | None) -> np.ndarray:
    # Basis positions (b0, b1) in order (0,0),(1,0),(0,1),(1,1) where b0 is qubits[0], b1 is qubits[1].
    if name == "cx":
        return np.array([[1, 0, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0], [0, 1, 0, 0]], dtype=np.complex128)
    if name == "cz":
        return np.diag([1, 1, 1, -1]).astype(np.complex128)
    if name == "swap":
        return np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=np.complex128)
    if name in ("cp", "cphase") and angle is not None:
        return np.diag([1, 1, 1, np.exp(1j * angle)]).astype(np.complex128)
    if name == "crz" and angle is not None:
        e0 = np.exp(-0.5j * angle)
        e1 = np.exp(0.5j * angle)
        return np.diag([1, e0, 1, e1]).astype(np.complex128)
    raise ValueError(f"Unsupported 2q gate: {name} {angle}")


@lru_cache(maxsize=65536)
def _index_groups(n: int, qubits: tuple[int, ...]) -> tuple[np.ndarray, ...]:
    dim = 1 << n
    all_idx = np.arange(dim, dtype=np.int64)
    if len(qubits) == 1:
        mask = 1 << qubits[0]
        i0 = all_idx[(all_idx & mask) == 0]
        i1 = i0 | mask
        return (i0, i1)
    if len(qubits) == 2:
        q0, q1 = qubits
        m0, m1 = 1 << q0, 1 << q1
        base = all_idx[((all_idx & m0) == 0) & ((all_idx & m1) == 0)]
        i00 = base
        i10 = base | m0
        i01 = base | m1
        i11 = base | m0 | m1
        return (i00, i10, i01, i11)
    raise ValueError(f"Only 1-2 qubit gates supported, got {qubits}")


def apply_gate_inplace(out: np.ndarray, mat: np.ndarray, n: int, qubits: tuple[int, ...], M: np.ndarray) -> None:
    groups = _index_groups(n, qubits)
    if len(qubits) == 1:
        i0, i1 = groups
        m0 = M[i0]
        m1 = M[i1]
        out[i0] = mat[0, 0] * m0 + mat[0, 1] * m1
        out[i1] = mat[1, 0] * m0 + mat[1, 1] * m1
    else:
        i00, i10, i01, i11 = groups
        m00 = M[i00]
        m10 = M[i10]
        m01 = M[i01]
        m11 = M[i11]
        out[i00] = mat[0, 0] * m00 + mat[0, 1] * m10 + mat[0, 2] * m01 + mat[0, 3] * m11
        out[i10] = mat[1, 0] * m00 + mat[1, 1] * m10 + mat[1, 2] * m01 + mat[1, 3] * m11
        out[i01] = mat[2, 0] * m00 + mat[2, 1] * m10 + mat[2, 2] * m01 + mat[2, 3] * m11
        out[i11] = mat[3, 0] * m00 + mat[3, 1] * m10 + mat[3, 2] * m01 + mat[3, 3] * m11


@lru_cache(maxsize=131072)
def _full_gate_matrix(name: str, qs: tuple[int, ...], ang: float | None, n: int) -> np.ndarray:
    if len(qs) == 1:
        mat = _one_q_matrix(name, ang)
    elif len(qs) == 2:
        mat = _two_q_matrix(name, ang)
    else:
        raise ValueError(f"Unsupported gate arity {qs} for {name}")
    dim = 1 << n
    eye = np.eye(dim, dtype=np.complex128)
    out = np.empty_like(eye)
    apply_gate_inplace(out, mat, n, qs, eye)
    return out


def unitary(gates, n: int) -> np.ndarray:
    dim = 1 << n
    cur = np.eye(dim, dtype=np.complex128)
    for name, qs, ang in gates:
        mat = _full_gate_matrix(name, tuple(qs), ang, n)
        cur = mat @ cur
    return cur


def overlap(U1: np.ndarray, U2: np.ndarray) -> float:
    d = U1.shape[0]
    return float(abs(np.trace(U1.conj().T @ U2)) / d)


@lru_cache(maxsize=262144)
def unitary_fingerprint(gates: tuple, n: int) -> str:
    U = unitary(gates, n)
    absU = np.abs(U.flat)
    mx = float(absU.max()) if absU.size else 0.0
    cand = np.flatnonzero(absU > max(1e-6, 0.05 * mx))
    idx = int(cand[0]) if len(cand) else 0
    ph = U.flat[idx] / abs(U.flat[idx]) if abs(U.flat[idx]) > 0 else 1.0 + 0j
    V = (U * ph.conjugate()).copy()
    V.real[np.abs(V.real) < 1e-9] = 0.0
    V.imag[np.abs(V.imag) < 1e-9] = 0.0
    r = np.round(V.real, 8)
    im = np.round(V.imag, 8)
    payload = np.concatenate([r.ravel(), im.ravel()]).tobytes()
    return hashlib.sha256(payload).hexdigest()[:32]
