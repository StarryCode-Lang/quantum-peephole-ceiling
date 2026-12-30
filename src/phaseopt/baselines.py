"""Baseline pre-passes (in-process for speed; tzap guarded by bounded daemon thread timeout)."""

from __future__ import annotations

import queue
import threading
import time

from qiskit import QuantumCircuit, qasm2, transpile

BASIS_L3 = ["cx", "rz", "h"]

_TZAP_ACTIVE = 0
_TZAP_LOCK = threading.Lock()


def route_l3(qc: QuantumCircuit, coupling_map=None, seed_transpiler: int = 42, basis_gates=BASIS_L3, optimization_level: int = 3) -> QuantumCircuit:
    return transpile(
        qc,
        coupling_map=coupling_map,
        basis_gates=list(basis_gates),
        optimization_level=optimization_level,
        seed_transpiler=seed_transpiler,
    )


def prepass_tzap(qc: QuantumCircuit, level: str = "O3", timeout_s: float = 15.0):
    """Run tzap in-process on daemon thread with timeout; bounded concurrent runaways <= 2.

    Returns (out_qc_or_None, info_dict).
    """
    global _TZAP_ACTIVE
    info = {"method": f"tzap_{level}", "timeout": False, "error": None, "wall_s": 0.0}
    t0 = time.perf_counter()
    with _TZAP_LOCK:
        if _TZAP_ACTIVE >= 2:
            info["timeout"] = True
            info["error"] = "tzap_runaway_slots_full"
            return None, info
        _TZAP_ACTIVE += 1

    def work():
        global _TZAP_ACTIVE
        try:
            flat = transpile(qc, basis_gates=["cx", "rz", "h", "x", "s", "t", "cz"], optimization_level=1)
            qs = qasm2.dumps(flat)
            import tzap

            res = tzap.optimize_qasm(qs, level=level, decompose_cz=True)
            out = qasm2.loads(res.qasm)
            q.put(("ok", out))
        except Exception as e:
            q.put(("err", str(e)))
        finally:
            with _TZAP_LOCK:
                _TZAP_ACTIVE -= 1

    q: queue.Queue = queue.Queue(maxsize=1)
    th = threading.Thread(target=work, daemon=True)
    th.start()
    try:
        status, val = q.get(timeout=timeout_s)
    except queue.Empty:
        info["timeout"] = True
        info["wall_s"] = time.perf_counter() - t0
        return None, info
    info["wall_s"] = time.perf_counter() - t0
    if status == "err":
        info["error"] = str(val)[:500]
        return None, info
    return val, info


def prepass_pytket(qc: QuantumCircuit, kind: str = "optpg", timeout_s: float | None = None):
    """In-process pytket pre-pass. Returns (out_qc_or_None, info_dict).

    `timeout_s` is accepted for caller compatibility only: pytket passes run
    synchronously in-process without an interrupt timeout.
    """
    t0 = time.perf_counter()
    info = {"method": f"pytket_{kind}", "timeout": False, "error": None, "wall_s": 0.0}
    try:
        from pytket.passes import FullPeepholeOptimise, OptimisePhaseGadgets, PauliSimp
        from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

        tkc = qiskit_to_tk(qc)
        if kind == "fpo":
            FullPeepholeOptimise().apply(tkc)
        elif kind == "optpg":
            OptimisePhaseGadgets().apply(tkc)
        elif kind == "paulisimp":
            PauliSimp().apply(tkc)
        else:
            raise ValueError(kind)
        out = tk_to_qiskit(tkc, replace_implicit_swaps=True)
        out.remove_final_measurements(inplace=True)
        info["wall_s"] = time.perf_counter() - t0
        return out, info
    except Exception as e:
        info["error"] = str(e)[:500]
        info["wall_s"] = time.perf_counter() - t0
        return None, info


def prepass_pyzx(qc: QuantumCircuit, timeout_s: float | None = None):
    """In-process PyZX full_reduce pre-pass (no interrupt timeout on `timeout_s`)."""
    t0 = time.perf_counter()
    info = {"method": "pyzx_fr", "timeout": False, "error": None, "wall_s": 0.0}
    try:
        from .pass_api import pyzx_push_simplify

        out = pyzx_push_simplify(qc, full_reduce=True)
        info["wall_s"] = time.perf_counter() - t0
        return out, info
    except Exception as e:
        info["error"] = str(e)[:500]
        info["wall_s"] = time.perf_counter() - t0
        return None, info
