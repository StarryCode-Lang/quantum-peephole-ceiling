"""Self-contained OpenQASM suite loader for `qreach benchmark`.

Loads QASM files listed in `benchmark_suite_v1.json`, binds concrete parameters deterministically,
and extracts a canonical pure-unitary primitive kernel (rejecting non-unitary mid-circuit measurements,
resets, and control flow). No external `runs/vendor` package is required.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.circuit import ControlFlowOp

BENCH_PRIMITIVE_BASIS = [
    "h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap",
]

CONTROL_NAMES = {"IfElseOp", "ForLoopOp", "WhileLoopOp", "SwitchCaseOp"}


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def bind_parameters(qc: QuantumCircuit, seed: int) -> QuantumCircuit:
    if not qc.parameters:
        return qc
    params = sorted(qc.parameters, key=lambda p: p.name)
    rng = np.random.default_rng(seed)
    vals = rng.uniform(0.0, 2.0 * np.pi, size=len(params))
    return qc.assign_parameters({p: float(v) for p, v in zip(params, vals)}, inplace=False)


def extract_pure_core(qc: QuantumCircuit, *, lower_basis: bool = True) -> QuantumCircuit:
    """Strip terminal measurements and barriers; reject non-unitary/non-primitive leftovers.

    Raises ValueError if the circuit contains reset, control flow, mid-circuit
    measurement (quantum gate after a measurement), or opaque custom gates.
    """
    seen_measure = False
    for inst in qc.data:
        nm = inst.operation.name
        cls = type(inst.operation).__name__
        if nm == "barrier":
            continue
        if nm == "measure":
            seen_measure = True
            continue
        if nm == "reset":
            raise ValueError("non_unitary:reset")
        if isinstance(inst.operation, ControlFlowOp) or cls in CONTROL_NAMES:
            raise ValueError(f"non_unitary:control_flow:{nm}")
        if seen_measure:
            raise ValueError(f"non_unitary:gate_after_measure:{nm}")
        if inst.operation.definition is None and nm not in ("cx", "u"):
            raise ValueError(f"opaque_gate:{nm}")
    n = qc.num_qubits
    out = QuantumCircuit(n, name=qc.name)
    qmap = {q: out.qubits[i] for i, q in enumerate(qc.qubits)}
    for inst in qc.data:
        if inst.operation.name in ("measure", "barrier"):
            continue
        out.append(inst.operation, [qmap[q] for q in inst.qubits], [])
    if lower_basis:
        out = transpile(out, basis_gates=BENCH_PRIMITIVE_BASIS, optimization_level=0)
        final = QuantumCircuit(out.num_qubits, name=out.name)
        for inst in out.data:
            if inst.operation.name != "barrier":
                final.append(inst.operation, list(inst.qubits), list(inst.clbits))
        out = final
    return out


def load_suite_circuit(entry: dict[str, Any], root: str | Path | None = None) -> QuantumCircuit:
    """Return the canonical pure-unitary circuit for a self-contained QASM suite entry."""
    r = Path(root) if root is not None else repo_root()
    qf = entry.get("qasm_file")
    if not qf:
        raise ValueError(f"suite entry {entry.get('bench_id')} has no local qasm_file")
    qpath = Path(qf)
    full_qpath = qpath if qpath.is_absolute() else (r / qpath)
    qc = qasm2.load(str(full_qpath))
    param_seed = int(entry.get("param_seed", 20261230))
    qc = bind_parameters(qc, param_seed)
    return extract_pure_core(qc, lower_basis=True)
