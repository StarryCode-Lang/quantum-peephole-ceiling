"""W6 red team: independent matrix-semantics commutation oracle.

Written for round 31 (2026-12-15).  This module deliberately does NOT import
``src.optimisation.certified_landscape._commutes`` or any engine action
enumerator.  Commutation is decided by building both orderings on the *union*
qubit subspace with ``qiskit.quantum_info.Operator`` and comparing matrices.

Two verdicts are produced:

``exact``   max|U1U2 - U2U1| <= 1e-9   (operator equality)
``phase``   |tr((U1U2)^dag U2U1)| / dim == 1 within 1e-9
            (equality up to a global phase -- the project's own
            ``semantically_equivalent`` is global-phase insensitive, so a
            phase-commuting swap is sound under the project's own contract)

``angle=None`` is *not* the same object as ``angle=0.0``: ``None`` means the
gate carries no parameter and is refused for ``rz``; ``0.0`` is a genuine
``rz(0)`` which is the identity.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

TOL = 1e-9


class OracleRefusal(ValueError):
    """Raised when the oracle cannot build a gate (unsupported / no angle)."""


def _append(circuit: QuantumCircuit, name: str, qubits: tuple[int, ...], angle: float | None) -> None:
    if name == "h":
        circuit.h(qubits[0])
    elif name == "x":
        circuit.x(qubits[0])
    elif name == "y":
        circuit.y(qubits[0])
    elif name == "z":
        circuit.z(qubits[0])
    elif name == "s":
        circuit.s(qubits[0])
    elif name == "sdg":
        circuit.sdg(qubits[0])
    elif name == "t":
        circuit.t(qubits[0])
    elif name == "tdg":
        circuit.tdg(qubits[0])
    elif name in {"rx", "ry", "rz"}:
        if angle is None:
            raise OracleRefusal(f"missing_angle:{name}")
        getattr(circuit, name)(float(angle), qubits[0])
    elif name == "cx":
        circuit.cx(qubits[0], qubits[1])
    elif name == "cz":
        circuit.cz(qubits[0], qubits[1])
    elif name == "swap":
        circuit.swap(qubits[0], qubits[1])
    else:
        raise OracleRefusal(f"unsupported_gate:{name}")


@lru_cache(maxsize=65536)
def _pair_matrices(
    left: tuple[str, tuple[int, ...], float | None],
    right: tuple[str, tuple[int, ...], float | None],
) -> tuple[np.ndarray, np.ndarray, int]:
    union = sorted(set(left[1]) | set(right[1]))
    remap = {q: i for i, q in enumerate(union)}

    def build(order: tuple[Any, Any]) -> np.ndarray:
        circuit = QuantumCircuit(len(union))
        for name, qubits, angle in order:
            _append(circuit, name, tuple(remap[q] for q in qubits), angle)
        return np.asarray(Operator(circuit).data, dtype=np.complex128)

    forward = build((left, right))
    backward = build((right, left))
    return forward, backward, len(union)


@lru_cache(maxsize=65536)
def semantic_commutes(
    left: tuple[str, tuple[int, ...], float | None],
    right: tuple[str, tuple[int, ...], float | None],
) -> tuple[bool, bool, float, float]:
    """Return ``(exact, up_to_phase, max_abs_diff, phase_defect)``."""
    forward, backward, n = _pair_matrices(left, right)
    diff = float(np.max(np.abs(forward - backward))) if forward.size else 0.0
    exact = diff <= TOL
    dimension = forward.shape[0]
    overlap = abs(np.trace(forward.conj().T @ backward)) / dimension
    phase_defect = float(abs(1.0 - overlap))
    return exact, bool(phase_defect <= TOL), diff, phase_defect


def gate_key(gate: Any) -> tuple[str, tuple[int, ...], float | None]:
    return (gate.name, tuple(gate.qubits), gate.angle)
