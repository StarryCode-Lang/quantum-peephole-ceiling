"""Wrappers around external optimizers with exact unitary and wire-permutation verification."""

from __future__ import annotations

import itertools
import math
import time
from typing import Sequence

import tzap
import numpy as np
from fractions import Fraction
from qiskit import QuantumCircuit, transpile
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit
from pytket.passes import FullPeepholeOptimise
import pyzx as zx

zx.settings.strict_phase_types = False
zx.settings.float_to_fraction_max_denominator = 10**7

from .gates import Gate, make_gate
from .qasm_io import emit_qasm, parse_qasm_gates, qc_from_gates, to_core_gate
from .simulator import unitary, overlap

_PERMS_CACHE: dict[int, list[tuple[int, ...]]] = {}


def _perms(n: int) -> list[tuple[int, ...]]:
    if n not in _PERMS_CACHE:
        _PERMS_CACHE[n] = list(itertools.permutations(range(n)))
    return _PERMS_CACHE[n]


class FpoRunner:
    def __init__(self) -> None:
        self.pass_obj = FullPeepholeOptimise()
        self.last_native_count = None

    def run(self, gates: Sequence[Gate], n: int) -> list[Gate]:
        qc = qc_from_gates(gates, n)
        tk = qiskit_to_tk(qc)
        self.pass_obj.apply(tk)
        tk.replace_implicit_wire_swaps()
        self.last_native_count = len(tk.get_commands())
        qo = tk_to_qiskit(tk)
        out: list[Gate] = []
        qmap = {q: qo.find_bit(q).index for q in qo.qubits}
        for item in qo.data:
            iname = item.operation.name
            if iname in ("barrier", "measure"):
                continue
            qs = tuple(qmap[q] for q in item.qubits)
            if max(qs, default=0) >= n:
                raise ValueError("pytket expanded qreg beyond n")
            params = [float(p) for p in item.operation.params] if item.operation.params else None
            single = params[0] if params and len(params) == 1 else None
            out.extend(to_core_gate(iname, qs, single, angles=params if not single and params else None))
        return out


def run_tzap(gates: Sequence[Gate], n: int, level: str = "O3") -> list[Gate]:
    qasm = emit_qasm(gates, n)
    res = tzap.optimize_qasm(qasm, level=level)
    parsed, nq = parse_qasm_gates(res.qasm, decompose=True)
    if nq != n:
        raise ValueError(f"tzap qreg {nq} != {n}")
    return parsed


def run_qiskit_o3(gates: Sequence[Gate], n: int) -> list[Gate]:
    qc = qc_from_gates(gates, n)
    qo = transpile(qc, basis_gates=["h", "x", "rz", "cx", "s", "t", "cz"], optimization_level=3)
    out: list[Gate] = []
    for item in qo.data:
        iname = item.operation.name
        if iname in ("barrier", "measure"):
            continue
        qs = tuple(qo.find_bit(q).index for q in item.qubits)
        if max(qs, default=0) >= n:
            raise ValueError("qiskit expanded qreg beyond n")
        params = [float(p) for p in item.operation.params] if item.operation.params else None
        single = params[0] if params and len(params) == 1 else None
        out.extend(to_core_gate(iname, qs, single, angles=params if single is None and params else None))
    return out


def run_pyzx(gates: Sequence[Gate], n: int) -> list[Gate]:
    zc = zx.Circuit(n)
    for name, qs, ang in gates:
        if name == "h":
            zc.add_gate("HAD", qs[0])
        elif name == "x":
            zc.add_gate("NOT", qs[0])
        elif name == "cx":
            zc.add_gate("CNOT", qs[0], qs[1])
        elif name == "rz":
            zc.add_gate("ZPhase", qs[0], phase=float(Fraction(ang / math.pi).limit_denominator(10**7)))
        else:
            raise ValueError(f"pyzx wrapper unexpected gate {name}")
    g = zc.to_graph()
    zx.full_reduce(g)
    zc2 = zx.extract_circuit(g)
    zasm = zc2.to_qasm()
    parsed, nq = parse_qasm_gates(zasm, decompose=True)
    if nq != n:
        raise ValueError(f"pyzx qreg {nq} != {n}")
    return parsed


def align_output(gates_in: Sequence[Gate], n: int, gates_out: Sequence[Gate]):
    """Return (aligned_out, equivalent, best_overlap, perm_applied)."""
    try:
        U_in = unitary(gates_in, n)
        U_out = unitary(gates_out, n)
    except Exception:
        return list(gates_out), False, 0.0, None
    ov = overlap(U_in, U_out)
    if ov >= 1.0 - 1e-9:
        return list(gates_out), True, ov, tuple(range(n))
    best_ov = ov
    best_g = None
    best_perm = None
    # Search wire permutations (outputs may be returned on permuted physical lines).
    for perm in _perms(n):
        if perm == tuple(range(n)):
            continue
        mapped = [(g[0], tuple(perm[q] for q in g[1]), g[2]) for g in gates_out]
        Um = unitary(mapped, n)
        o = overlap(U_in, Um)
        if o > best_ov:
            best_ov, best_g, best_perm = o, mapped, perm
        if o >= 1.0 - 1e-9:
            return mapped, True, o, perm
    return (best_g if best_g is not None else list(gates_out)), False, best_ov, best_perm


def optimize_all_backends(gates: Sequence[Gate], n: int, fpo_runner: FpoRunner | None = None, levels=("tzap_O1", "tzap_O3", "pytket_fpo", "qiskit_O3", "pyzx")):
    results = {}
    for name in levels:
        t0 = time.perf_counter()
        try:
            if name.startswith("tzap_"):
                raw = run_tzap(gates, n, level=name.split("_")[1])
            elif name == "qiskit_O3":
                raw = run_qiskit_o3(gates, n)
            elif name == "pytket_fpo":
                if fpo_runner is None:
                    fpo_runner = FpoRunner()
                raw = fpo_runner.run(gates, n)
            elif name == "pyzx":
                raw = run_pyzx(gates, n)
            else:
                continue
            aligned, equiv, ov, perm = align_output(gates, n, raw)
            results[name] = {
                "ok": True, "equivalent": equiv, "overlap": ov, "perm": perm,
                "gates": aligned, "n_gates": len(aligned), "time_s": time.perf_counter() - t0,
                "native_n_gates": fpo_runner.last_native_count if name == "pytket_fpo" and fpo_runner is not None else None,
            }
        except Exception as exc:
            results[name] = {
                "ok": False, "equivalent": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}",
                "time_s": time.perf_counter() - t0,
            }
    return results
