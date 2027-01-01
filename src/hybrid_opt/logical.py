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
    verify_routed_equivalence,
)

TZAP_BASIS = ["h", "t", "tdg", "s", "sdg", "cx", "cz", "rz", "rx", "ry", "p"]
CONTROL_NAMES = frozenset({"if_else", "switch_case", "for_loop", "while_loop"})
_TZAP_SEMA = threading.BoundedSemaphore(2)
_FPO_SEMA = threading.BoundedSemaphore(2)
_PZX_SEMA = threading.BoundedSemaphore(2)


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


def canonical_kernel(
    qc: QuantumCircuit, seed: int = 0
) -> tuple[QuantumCircuit, dict[str, Any]]:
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
        q = q.assign_parameters(
            dict(zip(params, rng.uniform(0.0, 2.0 * np.pi, len(params))))
        )
        q = q.copy()
    out = QuantumCircuit(q.num_qubits, name=q.name or "kernel")
    # Only strip a contiguous suffix of terminal measurements (ignoring trailing barriers/delays).
    # Any mid-circuit measurement changes the quantum channel and MUST NOT be silently dropped.
    data_list = list(q.data)
    last_quantum_idx = -1
    measure_indices = set()
    for idx, inst in enumerate(data_list):
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        if nm == "measure":
            measure_indices.add(idx)
        else:
            last_quantum_idx = max(last_quantum_idx, idx)
    non_terminal_measures = [i for i in measure_indices if i < last_quantum_idx]
    if non_terminal_measures:
        raise NonUnitaryKernelError(
            f"mid-circuit measurement at positions {non_terminal_measures[:5]} cannot be stripped as terminal"
        )

    stripped = 0
    for idx, inst in enumerate(data_list):
        nm = inst.operation.name
        if (
            nm in CONTROL_NAMES
            or nm in ("reset", "initialize", "state_preparation")
            or getattr(inst.operation, "condition", None) is not None
        ):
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


def _logical_check(
    qc_in: QuantumCircuit, qc_out: QuantumCircuit
) -> tuple[bool, str, float]:
    qc_in_c = canonical_circuit(qc_in)
    qc_out_c = canonical_circuit(qc_out)
    ok, method, ov = verify_equivalence(qc_in_c, qc_out_c, tol=1e-9)
    return ok, method, ov


# ---------------------------------------------------------------------------
# Pre-warmed subprocess sandbox pool (hard-killable, zero daemon-thread leak)
# ---------------------------------------------------------------------------
_LOGICAL_SANDBOX = None
_LOGICAL_SANDBOX_LOCK = threading.Lock()


def get_logical_sandbox(n_slots: int = 1):
    global _LOGICAL_SANDBOX
    with _LOGICAL_SANDBOX_LOCK:
        if _LOGICAL_SANDBOX is None:
            from .proc_sandbox import SubprocPool

            # n_slots=1 by default: logical pre-optimizers run sequentially inside a worker, so ONE
            # warm child per worker process is sufficient (3 workers -> at most 3 idle children, 0% CPU).
            _LOGICAL_SANDBOX = SubprocPool(n_slots=min(n_slots, 1))
            _LOGICAL_SANDBOX.warm(timeout_s=150.0)
        return _LOGICAL_SANDBOX


def prewarm_logical_sandboxes(n_slots: int = 2) -> dict[str, Any]:
    """Idempotently warm persistent child sandboxes OUTSIDE the caller's budget clock."""
    return get_logical_sandbox(n_slots=n_slots)


def close_logical_sandboxes() -> None:
    global _LOGICAL_SANDBOX
    with _LOGICAL_SANDBOX_LOCK:
        sb = _LOGICAL_SANDBOX
        _LOGICAL_SANDBOX = None
    if sb is not None:
        sb.close_all()


import atexit as _atexit  # noqa: E402

_atexit.register(close_logical_sandboxes)


def micro_warm_logical_sandbox() -> dict[str, Any]:
    """Run a tiny 6q circuit through FPO (push & materialize), tzap O3 and PyZX inside warm sandboxes.

    Must be called BEFORE starting a wall-clock optimization budget: pytket's first
    `FullPeepholeOptimise` invocation pays a ~2.2s one-time internal initialization cost even
    after imports are loaded. Paying that cost pre-budget is standard for all sandbox users.
    """
    t0 = time.perf_counter()
    sb = get_logical_sandbox(1)
    wm = QuantumCircuit(6)
    wm.h(list(range(6)))
    wm.cx(0, 1)
    wm.cx(2, 3)
    wm.rz(0.4, 1)
    wm.cx(1, 4)
    wm.rz(0.7, 4)
    wm.cx(1, 4)
    wm.h(4)
    wm.rx(0.3, 5)
    wm.ry(0.2, 0)
    wm.p(0.5, 1)
    wm = transpile(wm, basis_gates=["cx", "h", "x", "rz", "p"], optimization_level=0)
    r1 = sb.run("fpo_push", wm, timeout_s=25.0, opts={})
    r2 = sb.run("fpo_mat", wm, timeout_s=25.0, opts={})
    r3 = sb.run("tzap", wm, timeout_s=10.0, opts={"level": "O3"})
    r4 = sb.run("pyzx", wm, timeout_s=10.0, opts={})
    return {
        "wall_s": time.perf_counter() - t0,
        "fpo_push_ok": bool(r1.get("ok")),
        "fpo_mat_ok": bool(r2.get("ok")),
        "tzap_ok": bool(r3.get("ok")),
        "pyzx_ok": bool(r4.get("ok")),
    }


def tzap_logical(
    qc: QuantumCircuit,
    level: str = "O3",
    timeout_s: float = 8.0,
    skip_verify: bool = False,
) -> LogicalResult:
    """Run tzap (via tzap.qiskit.optimize) in its supported basis; verify unitary equivalence.

    Runs inside a pre-warmed subprocess sandbox with hard process-tree kill on timeout so
    timed-out tzap threads can never continue consuming CPU / GIL during later routing.
    """
    t0 = time.perf_counter()
    try:
        qb = transpile(qc, basis_gates=list(TZAP_BASIS), optimization_level=0)
    except Exception as exc:  # noqa: BLE001
        return LogicalResult(
            None, False, f"basis_error:{exc}", f"tzap_{level}", time.perf_counter() - t0
        )
    qb_c = canonical_circuit(qb)
    cx_before = int(qb.count_ops().get("cx", 0))
    twoq_before = native_twoq_count(qb)

    sb = get_logical_sandbox()
    sres = sb.run("tzap", qb_c, timeout_s=timeout_s, opts={"level": level})
    wall = time.perf_counter() - t0
    if not sres.get("ok"):
        return LogicalResult(
            None,
            False,
            f"{sres.get('status', 'error')}"[:160],
            f"tzap_{level}",
            wall,
            twoq_before=twoq_before,
            cx_before=cx_before,
            meta={
                "tzap_timeout": sres.get("status") == "timeout_killed_tree",
                "sandbox": True,
            },
        )
    qout = canonical_circuit(sres["res"]["qout"])
    if skip_verify:
        return LogicalResult(
            qout,
            True,
            "ok",
            f"tzap_{level}",
            wall,
            equiv_method="deferred_to_candidate_selector",
            overlap=1.0,
            twoq_before=twoq_before,
            twoq_after=native_twoq_count(qout),
            cx_before=cx_before,
            cx_after=int(qout.count_ops().get("cx", 0)),
            meta={"sandbox": True, "skipped_local_verify": True},
        )
    ok, emethod, ov = _logical_check(qb_c, qout)
    if not ok:
        return LogicalResult(
            None,
            False,
            "unsound_discarded",
            f"tzap_{level}",
            wall,
            equiv_method=emethod,
            overlap=ov,
            twoq_before=twoq_before,
            cx_before=cx_before,
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout,
        True,
        "ok",
        f"tzap_{level}",
        wall,
        equiv_method=emethod,
        overlap=ov,
        twoq_before=twoq_before,
        twoq_after=native_twoq_count(qout),
        cx_before=cx_before,
        cx_after=int(qout.count_ops().get("cx", 0)),
    )


def fpo_logical(
    qc: QuantumCircuit,
    timeout_s: float = 30.0,
    pushdown: bool = False,
    skip_verify: bool = False,
) -> LogicalResult:
    """pytket FullPeepholeOptimise on basis-decomposed input (handles CircBox/qft/custom boxes).

    Executed in a pre-warmed subprocess sandbox (pytket pre-imported before budget clock;
    process-tree kill on timeout -> zero lingering native thread/GIL contamination).
    """
    from src.wire_contract import PushdownContract

    t0 = time.perf_counter()
    sb = get_logical_sandbox()
    kind = "fpo_push" if pushdown else "fpo_mat"
    # Budget for sandbox run is timeout_s; since child is already warm, all timeout_s goes to real FPO compute.
    sres = sb.run(kind, qc, timeout_s=timeout_s, opts={})
    wall = time.perf_counter() - t0
    if not sres.get("ok"):
        return LogicalResult(
            None,
            False,
            f"{sres.get('status', 'error')}"[:160],
            "pytket_FPO",
            wall,
            twoq_before=native_twoq_count(qc),
            cx_before=int(qc.count_ops().get("cx", 0)),
            meta={"sandbox": True},
        )
    sdata = sres["res"]
    val = sdata["qout"]
    contract = None
    info = {
        "extra_explicit_swaps_inserted": sdata.get("extra_swaps", 0),
        "sandbox_child_compute_s": sres.get("child_compute_s"),
    }
    if pushdown:
        contract = PushdownContract(
            ref_labels=tuple(tuple(x) for x in sdata["ref_labels"]),
            pre_labels=tuple(tuple(x) for x in sdata["pre_labels"]),
            pd_map=tuple((tuple(a), tuple(b)) for a, b in sdata["pd_map"]),
        )
    qout = canonical_circuit(val)
    if skip_verify:
        return LogicalResult(
            qout,
            True,
            "ok",
            "pytket_FPO",
            wall,
            equiv_method="deferred_to_candidate_selector",
            overlap=1.0,
            twoq_before=native_twoq_count(qc),
            twoq_after=native_twoq_count(qout),
            cx_before=int(qc.count_ops().get("cx", 0)),
            cx_after=int(qout.count_ops().get("cx", 0)),
            meta=(
                {"contract": contract, "adapter_info": info}
                if pushdown
                else {"adapter_info": info}
            )
            | {"sandbox": True, "skipped_local_verify": True},
        )
    if pushdown and contract is not None:
        n_w = qout.num_qubits
        pd_dict = {k: v for k, v in contract.pd_map}
        inv_pd = {v: k for k, v in pd_dict.items()}
        pos_pre_of_lab = {lab: j for j, lab in enumerate(contract.pre_labels)}
        # canonical_circuit preserves positional wire indices (0..n_w-1 in qout.qubits order)
        # and maps qout wire position j to positional label j; contract.pre_labels is in that exact order.
        ip_local = [pos_pre_of_lab[L] for L in contract.ref_labels]
        fp_local = [pos_pre_of_lab[inv_pd[contract.ref_labels[i]]] for i in range(n_w)]
        ok, emethod, ov = verify_routed_equivalence(qc, qout, ip_local, fp_local)
    else:
        ok, emethod, ov = _logical_check(qc, qout)
    if not ok:
        return LogicalResult(
            None,
            False,
            "unsound_discarded",
            "pytket_FPO",
            wall,
            equiv_method=emethod,
            overlap=ov,
            twoq_before=native_twoq_count(qc),
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout,
        True,
        "ok",
        "pytket_FPO",
        wall,
        equiv_method=emethod,
        overlap=ov,
        twoq_before=native_twoq_count(qc),
        twoq_after=native_twoq_count(qout),
        cx_before=int(qc.count_ops().get("cx", 0)),
        cx_after=int(qout.count_ops().get("cx", 0)),
        meta={"contract": contract, "adapter_info": info} if pushdown else {},
    )


def pyzx_logical(
    qc: QuantumCircuit, timeout_s: float = 15.0, skip_verify: bool = False
) -> LogicalResult:
    """PyZX full_reduce via QASM2 round-trip in pre-warmed sandbox; verified and discarded if non-equivalent."""
    t0 = time.perf_counter()
    sb = get_logical_sandbox()
    sres = sb.run("pyzx", qc, timeout_s=timeout_s, opts={})
    wall = time.perf_counter() - t0
    if not sres.get("ok"):
        return LogicalResult(
            None,
            False,
            f"{sres.get('status', 'error')}"[:160],
            "pyzx_full_reduce",
            wall,
            twoq_before=native_twoq_count(qc),
            cx_before=int(qc.count_ops().get("cx", 0)),
            meta={"sandbox": True},
        )
    qout = canonical_circuit(sres["res"]["qout"])
    if skip_verify:
        return LogicalResult(
            qout,
            True,
            "ok",
            "pyzx_full_reduce",
            wall,
            equiv_method="deferred_to_candidate_selector",
            overlap=1.0,
            twoq_before=native_twoq_count(qc),
            twoq_after=native_twoq_count(qout),
            cx_before=int(qc.count_ops().get("cx", 0)),
            cx_after=int(qout.count_ops().get("cx", 0)),
            meta={"sandbox": True, "skipped_local_verify": True},
        )
    # The reference for equivalence is the circuit whose QASM was fed to PyZX; since
    # ``canonical_circuit`` preserves exact unitary of input qc, verify directly vs qc.
    ok, emethod, ov = _logical_check(qc, qout)
    if not ok:
        return LogicalResult(
            None,
            False,
            "unsound_discarded",
            "pyzx_full_reduce",
            wall,
            equiv_method=emethod,
            overlap=ov,
            twoq_before=native_twoq_count(qc),
            meta={"soundness_fail": True},
        )
    return LogicalResult(
        qout,
        True,
        "ok",
        "pyzx_full_reduce",
        wall,
        equiv_method=emethod,
        overlap=ov,
        twoq_before=native_twoq_count(qc),
        twoq_after=native_twoq_count(qout),
        cx_before=int(qc.count_ops().get("cx", 0)),
        cx_after=int(qout.count_ops().get("cx", 0)),
    )
