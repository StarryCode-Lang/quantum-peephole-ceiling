"""Logical-level pre-optimizers (tzap/MURM, pytket FPO, PyZX) with soundness checks."""
from __future__ import annotations

from dataclasses import dataclass, field
import queue
import threading
import time
from typing import Any, Callable

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile

from .equiv import (
    NONUNITARY_NAMES,
    canonical_circuit,
    native_twoq_count,
    verify_equivalence,
)

TZAP_BASIS = ["h", "t", "tdg", "s", "sdg", "cx", "cz", "rz", "rx", "ry", "p"]
CONTROL_NAMES = frozenset({"if_else", "switch_case", "for_loop", "while_loop"})
_TZAP_SEMA = threading.BoundedSemaphore(2)


class NonUnitaryKernelError(ValueError):
    pass


@dataclass
class LogicalResult:
    qc: QuantumCircuit | None
    ok: bool
    status: str
    method: str
    wall_s: float
    equiv_method: str = "not_checked"
    overlap: float = 0.0
    twoq_before: int = 0
    twoq_after: int = 0
    cx_before: int = 0
    cx_after: int = 0
    meta: dict[str, Any] = field(default_factory=dict)


def canonical_kernel(qc: QuantumCircuit, seed: int = 0) -> tuple[QuantumCircuit, dict[str, Any]]:
    """Strip terminal measurements to a pure unitary kernel and bind symbolic parameters.

    Returns canonical circuit on single qreg ``q[0..n-1]`` in original qubit position order.
    Raises NonUnitaryKernelError if reset or classical control flow is present.
    """
    meta: dict[str, Any] = {
        "orig_clbits": qc.num_clbits,
        "param_bound": bool(qc.parameters),
        "n_parameters": len(qc.parameters),
        "measure_stripped": False,
    }
    q = qc.copy()
    if q.parameters:
        rng = np.random.default_rng(seed)
        params = list(q.parameters)
        q = q.assign_parameters(dict(zip(params, rng.uniform(0.0, 2.0 * np.pi, len(params)))))
        q = q.copy()
    out = QuantumCircuit(q.num_qubits, name=q.name or "kernel")
    stripped = 0
    for inst in q.data:
        nm = inst.operation.name
        if nm in CONTROL_NAMES or nm == "reset" or getattr(inst.operation, "condition", None) is not None:
            raise NonUnitaryKernelError(f"non-pure-unitary instruction {nm}")
        if nm == "measure":
            stripped += 1
            continue
        if nm in ("barrier", "delay"):
            continue
        pos = [q.find_bit(bit).index for bit in inst.qubits]
        out.append(inst.operation, pos, [])
    meta["measure_stripped"] = stripped > 0
    meta["n_measure_stripped"] = stripped
    try:
        out.global_phase = float(q.global_phase)
    except (TypeError, ValueError):
        out.global_phase = 0.0
    return out, meta


def run_daemon_with_timeout(
    fn: Callable[[], Any],
    timeout_s: float | None,
    semaphore: threading.BoundedSemaphore | None = None,
) -> tuple[str, Any, float]:
    """Run ``fn`` in a daemon thread (never blocks interpreter exit on timeout).

    Returns (status, value_or_exc, wall_seconds). A timed-out thread keeps running in
    background; ``semaphore`` bounds concurrent native work.
    """
    q: queue.Queue = queue.Queue(maxsize=1)

    def target() -> None:
        try:
            if semaphore is not None:
                with semaphore:
                    res = (True, fn())
            else:
                res = (True, fn())
        except Exception as exc:  # noqa: BLE001
            res = (False, exc)
        try:
            q.put(res)
        except Exception:
            pass

    t0 = time.perf_counter()
    th = threading.Thread(target=target, daemon=True)
    th.start()
    try:
        if timeout_s is None:
            ok, val = q.get()
        else:
            ok, val = q.get(timeout=max(0.01, timeout_s))
    except queue.Empty:
        return "timeout", None, time.perf_counter() - t0
    dt = time.perf_counter() - t0
    return ("ok" if ok else "error", val, dt)


def _logical_check(qc_in: QuantumCircuit, qc_out: QuantumCircuit) -> tuple[bool, str, float]:
    qc_in_c = canonical_circuit(qc_in)
    qc_out_c = canonical_circuit(qc_out)
    ok, method, ov = verify_equivalence(qc_in_c, qc_out_c, tol=1e-9)
    return ok, method, ov


def tzap_logical(
    qc: QuantumCircuit,
    level: str = "O3",
    timeout_s: float = 8.0,
) -> LogicalResult:
    """Run tzap (via tzap.qiskit.optimize) in its supported basis; verify unitary equivalence."""
    from tzap.qiskit import optimize as tzap_optimize

    t0 = time.perf_counter()
    try:
        qb = transpile(qc, basis_gates=list(TZAP_BASIS), optimization_level=0)
    except Exception as exc:  # noqa: BLE001
        return LogicalResult(None, False, f"basis_error:{exc}", f"tzap_{level}", time.perf_counter() - t0)
    qb_c = canonical_circuit(qb)
    cx_before = int(qb.count_ops().get("cx", 0))
    twoq_before = native_twoq_count(qb)

    status, val, _ = run_daemon_with_timeout(
        lambda: tzap_optimize(qb, level=level, parallel=False),
        timeout_s=timeout_s,
        semaphore=_TZAP_SEMA,
    )
    wall = time.perf_counter() - t0
    if status != "ok":
        msg = f"{type(val).__name__}:{val}" if status == "error" else "timeout"
        return LogicalResult(
            None, False, f"{status}:{msg[:160]}", f"tzap_{level}", wall,
            twoq_before=twoq_before, cx_before=cx_before, meta={"tzap_timeout": status == "timeout"},
        )
    qout = canonical_circuit(val)
    ok, emethod, ov = _logical_check(qb_c, qout)
    if not ok:
        return LogicalResult(
            None, False, "unsound_discarded", f"tzap_{level}", wall,
            equiv_method=emethod, overlap=ov, twoq_before=twoq_before, cx_before=cx_before,
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout, True, "ok", f"tzap_{level}", wall,
        equiv_method=emethod, overlap=ov,
        twoq_before=twoq_before, twoq_after=native_twoq_count(qout),
        cx_before=cx_before, cx_after=int(qout.count_ops().get("cx", 0)),
    )


def fpo_logical(qc: QuantumCircuit, timeout_s: float = 30.0) -> LogicalResult:
    """pytket FullPeepholeOptimise with materialize_swaps_aligned adapter; verified."""
    from pytket.passes import FullPeepholeOptimise
    from src.wire_contract import run_pytket_adapter

    t0 = time.perf_counter()

    def _run() -> QuantumCircuit:
        q_out, _, _ = run_pytket_adapter(qc, lambda: FullPeepholeOptimise(), "materialize_swaps_aligned")
        return q_out

    status, val, _ = run_daemon_with_timeout(_run, timeout_s=timeout_s)
    wall = time.perf_counter() - t0
    if status != "ok":
        msg = f"{type(val).__name__}:{val}" if status == "error" else "timeout"
        return LogicalResult(
            None, False, f"{status}:{msg[:160]}", "pytket_FPO", wall,
            twoq_before=native_twoq_count(qc), cx_before=int(qc.count_ops().get("cx", 0)),
        )
    qout = canonical_circuit(val)
    ok, emethod, ov = _logical_check(qc, qout)
    if not ok:
        return LogicalResult(
            None, False, "unsound_discarded", "pytket_FPO", wall,
            equiv_method=emethod, overlap=ov, twoq_before=native_twoq_count(qc),
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout, True, "ok", "pytket_FPO", wall,
        equiv_method=emethod, overlap=ov,
        twoq_before=native_twoq_count(qc), twoq_after=native_twoq_count(qout),
        cx_before=int(qc.count_ops().get("cx", 0)), cx_after=int(qout.count_ops().get("cx", 0)),
    )


def pyzx_logical(qc: QuantumCircuit, timeout_s: float = 15.0) -> LogicalResult:
    """PyZX full_reduce via QASM2 round-trip; verified and discarded if non-equivalent."""
    t0 = time.perf_counter()

    def _run() -> QuantumCircuit:
        import pyzx as zx

        try:
            qs = qasm2.dumps(qc)
            c = zx.Circuit.from_qasm(qs)
        except Exception:
            q_rz = transpile(qc, basis_gates=["h", "cx", "rz", "x"], optimization_level=0)
            qs = qasm2.dumps(q_rz)
            c = zx.Circuit.from_qasm(qs)
        g = c.to_graph()
        zx.full_reduce(g)
        ec = zx.extract_circuit(g)
        # Direct gate-by-gate conversion (avoids QASM swap/gate-order parse bugs in PyZX to_qasm)
        out = QuantumCircuit(ec.qubits, name="pyzx_reduced")
        for gt in ec.gates:
            nm = gt.name
            if nm == "HAD":
                out.h(gt.target)
            elif nm == "CNOT":
                out.cx(gt.control, gt.target)
            elif nm == "CZ":
                out.cz(gt.control, gt.target)
            elif nm == "SWAP":
                out.swap(gt.control, gt.target)
            elif nm == "ZPhase":
                out.rz(float(gt.phase) * np.pi, gt.target)
            elif nm == "XPhase":
                out.rx(float(gt.phase) * np.pi, gt.target)
            else:
                raise ValueError(f"unsupported PyZX extracted gate {nm}")
        return canonical_circuit(out)

    status, val, _ = run_daemon_with_timeout(_run, timeout_s=timeout_s)
    wall = time.perf_counter() - t0
    if status != "ok":
        msg = f"{type(val).__name__}:{val}" if status == "error" else "timeout"
        return LogicalResult(
            None, False, f"{status}:{msg[:160]}", "pyzx_full_reduce", wall,
            twoq_before=native_twoq_count(qc), cx_before=int(qc.count_ops().get("cx", 0)),
        )
    qout = val
    # The reference for equivalence is the circuit whose QASM was fed to PyZX; since
    # ``canonical_circuit`` preserves exact unitary of input qc, verify directly vs qc.
    ok, emethod, ov = _logical_check(qc, qout)
    if not ok:
        return LogicalResult(
            None, False, "unsound_discarded", "pyzx_full_reduce", wall,
            equiv_method=emethod, overlap=ov, twoq_before=native_twoq_count(qc),
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout, True, "ok", "pyzx_full_reduce", wall,
        equiv_method=emethod, overlap=ov,
        twoq_before=native_twoq_count(qc), twoq_after=native_twoq_count(qout),
        cx_before=int(qc.count_ops().get("cx", 0)), cx_after=int(qout.count_ops().get("cx", 0)),
    )
