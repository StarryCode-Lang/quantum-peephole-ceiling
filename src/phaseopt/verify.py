"""Cross-check equivalence verifiers for phase-polynomial blocks and circuits.

These helpers support dense small-n Operator comparison, unitary-matrix reconstruction
from the symbolic affine+phase model, and random-statevector overlap cross-checks.
The production symbolic block check in ``optimize_phase_blocks`` is
``PhasePolyBlock.equivalent_to`` (float phase polynomial); the archived followup audit's
exact rational (Fraction/dyadic) verifier lives in ``runs/phaseopt/followup/equiv_helpers.py``.
"""

from __future__ import annotations

import math

import numpy as np


def _strip_measurements(qc):
    out = qc.copy()
    if out.count_ops().get("measure", 0) or out.clbits:
        out.remove_final_measurements(inplace=True)
    return out


def verify_qiskit_unitary(qc1, qc2, atol: float = 1e-8, ignore_global_phase: bool = False):
    """Small-n cross-check using dense unitary matrices (n <= 10 recommended).

    Returns (ok, max_abs_diff, process_fidelity).
    """
    from qiskit.quantum_info import Operator

    a = _strip_measurements(qc1)
    b = _strip_measurements(qc2)
    if a.num_qubits != b.num_qubits:
        return False, float("inf"), 0.0
    u1 = np.asarray(Operator(a).data, dtype=complex)
    u2 = np.asarray(Operator(b).data, dtype=complex)
    dim = u1.shape[0]
    trace_overlap = abs(np.trace(u1.conj().T @ u2)) / dim
    if ignore_global_phase:
        # align global phase using a reference entry with largest magnitude overlap
        idx = np.unravel_index(np.argmax(np.abs(u1)), u1.shape)
        if abs(u1[idx]) > 1e-12:
            phase = u2[idx] / u1[idx]
            u2 = u2 / phase
        diff = float(np.max(np.abs(u1 - u2)))
        return diff < atol, diff, trace_overlap
    diff = float(np.max(np.abs(u1 - u2)))
    return diff < atol, diff, trace_overlap


def block_matrix_from_symbolic(blk) -> np.ndarray:
    """Construct the exact unitary matrix (for n <= 10) predicted by the symbolic model."""
    dim = 1 << blk.n
    u = np.zeros((dim, dim), dtype=complex)
    for x in range(dim):
        y = 0
        for q in range(blk.n):
            bit = ((blk.masks[q] & x).bit_count() % 2) ^ blk.flips[q]
            if bit:
                y |= 1 << q
        phi = blk.global_phase + blk.phase.get(0, 0.0)
        for m, th in blk.phase.items():
            if m and ((m & x).bit_count() % 2):
                phi += th
        u[y, x] = complex(math.cos(phi), math.sin(phi))
    return u


def verify_statevector_overlap(qc1, qc2, n_trials: int = 3, seed: int = 0, tol: float = 1e-7) -> tuple[bool, float]:
    """Random-statevector fidelity cross-check for n <= 23 (uses qiskit-aer).

    Each probe initial state (one random computational basis state plus random
    complex Gaussian superpositions) is explicitly prepended via
    ``QuantumCircuit.initialize(psi0, range(n))`` on a circuit flattened to basic
    gates, rather than Aer ``initial_statevector`` kwarg (ignored in Aer 0.17.2).
    """
    from qiskit import QuantumCircuit, transpile
    from qiskit_aer import AerSimulator

    a = _strip_measurements(qc1).copy()
    b = _strip_measurements(qc2).copy()
    n = a.num_qubits
    if b.num_qubits != n:
        return False, 0.0
    if n > 23:
        raise ValueError(f"statevector check limited to n<=23, got n={n}")
    a = transpile(a, basis_gates=["cx", "h", "u"], optimization_level=0)
    b = transpile(b, basis_gates=["cx", "h", "u"], optimization_level=0)
    for q in (a, b):
        q.data = [inst for inst in q.data if inst.operation.name not in ("barrier", "delay")]

    sim = AerSimulator(method="statevector", max_parallel_threads=1)
    rng = np.random.default_rng(seed)
    min_fid = 1.0
    probes = []
    for t in range(max(2, int(n_trials))):
        if t == 0:
            x = sum(1 << int(bb) for bb in rng.choice(n, size=max(1, n // 3), replace=False))
            psi0 = np.zeros(1 << n, dtype=complex)
            psi0[x] = 1.0
        else:
            psi0 = rng.normal(size=1 << n) + 1j * rng.normal(size=1 << n)
            psi0 /= np.linalg.norm(psi0)
        probes.append(psi0)

    circs = []
    for psi0 in probes:
        for base in (a, b):
            q = QuantumCircuit(n)
            q.initialize(psi0, list(range(n)))
            q.compose(base, inplace=True)
            q.save_statevector()
            circs.append(q)
    res = sim.run(circs, shots=1).result()
    for t in range(len(probes)):
        u1 = np.asarray(res.get_statevector(2 * t))
        u2 = np.asarray(res.get_statevector(2 * t + 1))
        ov = abs(np.vdot(u1, u2)) ** 2
        min_fid = min(min_fid, float(ov))
        if ov < 1.0 - tol:
            return False, float(ov)
    return True, min_fid
