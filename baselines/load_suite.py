"""Loaders and canonical pure-unitary cleaning for qreach_suite_v1.

Usage (3 lines):
    import json
    from baselines.load_suite import load_suite_circuit
    qc = load_suite_circuit(json.load(open("baselines/benchmark_suite_v1.json"))[0])
"""
from __future__ import annotations

import sys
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
        # remove any barriers just in case, keep pure basis
        final = QuantumCircuit(out.num_qubits, name=out.name)
        for inst in out.data:
            if inst.operation.name != "barrier":
                final.append(inst.operation, list(inst.qubits), list(inst.clbits))
        out = final
    return out


from functools import lru_cache


@lru_cache(maxsize=2048)
def _mqt_cached_pickle(family: str, cs: int, kwargs_json: str, param_seed: int, root_str: str) -> bytes:
    import json as _json
    import pickle as _pickle
    root = Path(root_str)
    vendor = str(root / "runs" / "vendor")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    import mqt.bench.benchmarks as mb  # type: ignore

    kwargs = _json.loads(kwargs_json)
    qc = mb.create_circuit(family, cs, **kwargs)
    qc = bind_parameters(qc, param_seed)
    # Strip measures/barriers on single canonical register, then direct basis translation once.
    c = QuantumCircuit(qc.num_qubits, name=qc.name)
    qmap = {q: c.qubits[i] for i, q in enumerate(qc.qubits)}
    for inst in qc.data:
        if inst.operation.name in ("measure", "barrier"):
            continue
        c.append(inst.operation, [qmap[q] for q in inst.qubits], [])
    out = transpile(c, basis_gates=["cx", "h", "x", "rz"], optimization_level=0)
    final = QuantumCircuit(out.num_qubits, name=out.name)
    for inst in out.data:
        if inst.operation.name != "barrier":
            final.append(inst.operation, list(inst.qubits), [])
    return _pickle.dumps(final, protocol=_pickle.HIGHEST_PROTOCOL)


def _mqt_factory_circuit(entry: dict[str, Any], root: Path) -> QuantumCircuit:
    import json as _json
    import pickle as _pickle
    params = entry["params"]
    blob = _mqt_cached_pickle(
        entry["family"], int(params["circuit_size"]),
        _json.dumps(params.get("kwargs", {}), sort_keys=True),
        int(entry.get("param_seed", 20261230)),
        str(root),
    )
    return _pickle.loads(blob)


def load_suite_circuit(entry: dict[str, Any], root: str | Path | None = None) -> QuantumCircuit:
    """Return the canonical pure-unitary circuit for a manifest entry."""
    r = Path(root) if root is not None else repo_root()
    if entry["source_class"] == "mqtbench":
        return _mqt_factory_circuit(entry, r).copy()
    qc = qasm2.load(str(r / entry["qasm_file"]))
    param_seed = int(entry.get("param_seed", 20261230))
    qc = bind_parameters(qc, param_seed)
    out = extract_pure_core(qc, lower_basis=True)
    return out
