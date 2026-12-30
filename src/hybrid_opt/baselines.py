"""Strong baselines with transparent seed and wall-budget accounting."""
from __future__ import annotations

import os
import pickle
import threading
import time
from typing import Any

from qiskit import QuantumCircuit, transpile

from .logical import run_daemon_with_timeout

_TQ_SEMA = threading.BoundedSemaphore(4)
_ROUTE_CACHE_DIR: str | None = None


def set_route_cache_dir(path: str | None) -> None:
    """Enable process-shared disk memoization of deterministic transpile results.

    Used ONLY for fixed-seed best-of-k experiments (equal seed count for everyone).
    Each entry stores (qc_phys, original_uncached_route_wall_s). Cache hits report
    load wall time and original compute wall time separately.
    """
    global _ROUTE_CACHE_DIR
    _ROUTE_CACHE_DIR = path
    if path:
        os.makedirs(path, exist_ok=True)

from .equiv import native_twoq_count
from .logical import LogicalResult, canonical_kernel, fpo_logical, tzap_logical
from .topologies import TopologySpec, resolve_topology


def route_qiskit(
    qc_log: QuantumCircuit,
    topo: TopologySpec,
    seed: int,
    optimization_level: int = 3,
    layout_method: str | None = None,
    routing_method: str | None = None,
    timeout_s: float | None = None,
) -> tuple[QuantumCircuit, float]:
    t0 = time.perf_counter()
    kwargs: dict[str, Any] = {}
    if layout_method is not None:
        kwargs["layout_method"] = layout_method
    if routing_method is not None:
        kwargs["routing_method"] = routing_method

    def _call() -> QuantumCircuit:
        return transpile(
            qc_log,
            coupling_map=topo.coupling_map,
            basis_gates=list(topo.basis_gates),
            optimization_level=optimization_level,
            seed_transpiler=seed,
            **kwargs,
        )

    cache_path = None
    if _ROUTE_CACHE_DIR is not None and timeout_s is None:
        import hashlib

        raw_key = repr((
            qc_log.num_qubits,
            [(i.operation.name, tuple(qc_log.find_bit(q).index for q in i.qubits), tuple(str(p) for p in i.operation.params)) for i in qc_log.data],
            topo.coupling_map.get_edges(), tuple(topo.basis_gates), seed, optimization_level, layout_method, routing_method,
        ))
        digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:32]
        cache_path = os.path.join(_ROUTE_CACHE_DIR, f"{digest}.pkl")
        if os.path.exists(cache_path):
            try:
                with open(cache_path, "rb") as f:
                    out_c, orig_wall = pickle.load(f)
                # Return actual load wall as dt (callers wanting original compute wall read attr)
                out_c.metadata = dict(out_c.metadata or {})
                out_c.metadata["_route_cache_hit"] = True
                out_c.metadata["_route_orig_wall_s"] = orig_wall
                return out_c, time.perf_counter() - t0
            except Exception:
                pass

    if timeout_s is None:
        out = _call()
        dt = time.perf_counter() - t0
    else:
        status, val, dt = run_daemon_with_timeout(_call, timeout_s=timeout_s, semaphore=_TQ_SEMA)
        if status != "ok":
            raise TimeoutError(f"transpile {status} after {dt:.2f}s")
        out = val
    if cache_path is not None:
        try:
            out.metadata = dict(out.metadata or {})
            out.metadata["_route_cache_hit"] = False
            out.metadata["_route_orig_wall_s"] = dt
            tmp = cache_path + f".{os.getpid()}.tmp"
            with open(tmp, "wb") as f:
                pickle.dump((out, dt), f)
            os.replace(tmp, cache_path)
        except Exception:
            pass
    return out, dt


def routed_metrics(qc_phys: QuantumCircuit) -> dict[str, int]:
    ops = qc_phys.count_ops()
    total_gates = int(sum(v for k, v in ops.items() if k not in ("barrier", "delay")))
    return {
        "twoq_native": native_twoq_count(qc_phys),
        "depth": int(qc_phys.depth()),
        "total_gates": total_gates,
    }


def layout_indices(qc_phys: QuantumCircuit, n_logical: int) -> tuple[list[int], list[int]]:
    ip = list(qc_phys.layout.initial_index_layout(filter_ancillas=True))
    fp = list(qc_phys.layout.final_index_layout(filter_ancillas=True))
    if len(ip) != n_logical or len(fp) != n_logical:
        raise ValueError(f"layout filter_ancillas gave ip={ip}, fp={fp} for n={n_logical}")
    return ip, fp


def logical_baseline(
    qc_kernel: QuantumCircuit,
    kind: str,
    timeout_s: float = 15.0,
) -> LogicalResult:
    if kind == "tzap_O3":
        return tzap_logical(qc_kernel, level="O3", timeout_s=timeout_s)
    if kind == "tzap_O1":
        return tzap_logical(qc_kernel, level="O1", timeout_s=timeout_s)
    if kind == "pytket_FPO":
        return fpo_logical(qc_kernel, timeout_s=min(30.0, max(5.0, timeout_s)))
    if kind == "orig":
        from .equiv import native_twoq_count as _n2

        qc_c = qc_kernel.copy()
        return LogicalResult(
            qc_c, True, "ok", "orig", 0.0, equiv_method="identity",
            overlap=1.0, twoq_before=_n2(qc_c), twoq_after=_n2(qc_c),
            cx_before=int(qc_c.count_ops().get("cx", 0)), cx_after=int(qc_c.count_ops().get("cx", 0)),
        )
    raise ValueError(f"Unknown logical baseline kind {kind}")


def baseline_fixed_seeds(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    method: str,
    seeds: tuple[int, ...] = (0, 1, 2, 3, 4),
) -> dict[str, Any]:
    """Run a baseline on a fixed routing seed set; best-of-k by (twoq_native, depth).

    Methods:
      Qiskit_L3, Qiskit_L3_L2, Qiskit_L3_trivial, Qiskit_L3_dense,
      tzap_O3, tzap_O1, pytket_FPO (logical pre-opt once, then same Qiskit L3 routing).
    Also returns logical pre-optimization results (logical CX / 2q) for tzap/pytket.
    """
    t0 = time.perf_counter()
    topo = resolve_topology(backend_or_coupling, qc.num_qubits)
    qc_k, _ = canonical_kernel(qc, seed=0)
    n = qc_k.num_qubits

    logical_res: LogicalResult | None = None
    route_log = qc_k
    extra_wall = 0.0
    if method == "Qiskit_L3":
        opt_level, lmeth = 3, None
    elif method == "Qiskit_L3_L2":
        opt_level, lmeth = 2, None
    elif method == "Qiskit_L3_trivial":
        opt_level, lmeth = 3, "trivial"
    elif method == "Qiskit_L3_dense":
        opt_level, lmeth = 3, "dense"
    elif method in ("tzap_O3", "tzap_O1", "pytket_FPO"):
        opt_level, lmeth = 3, None
        logical_res = logical_baseline(qc_k, method)
        extra_wall = logical_res.wall_s
        if not logical_res.ok or logical_res.qc is None:
            return {
                "method": method, "ok": False, "status": logical_res.status,
                "wall_s": time.perf_counter() - t0, "seeds_run": 0,
                "logical_twoq": logical_res.twoq_after, "logical_cx": logical_res.cx_after,
                "logical_status": logical_res.status,
            }
        route_log = logical_res.qc
    else:
        raise ValueError(f"Unknown method {method}")

    per_seed: list[dict[str, Any]] = []
    best_key = None
    best_metrics = None
    for s in seeds:
        ts = time.perf_counter()
        try:
            qc_p, _ = route_qiskit(route_log, topo, s, optimization_level=opt_level, layout_method=lmeth)
            m = routed_metrics(qc_p)
            key = (m["twoq_native"], m["depth"])
            per_seed.append({"seed": s, **m, "wall_s": time.perf_counter() - ts})
            if best_key is None or key < best_key:
                best_key = key
                best_metrics = m
        except Exception as exc:  # noqa: BLE001
            per_seed.append({"seed": s, "error": f"{type(exc).__name__}:{exc}"[:160], "wall_s": time.perf_counter() - ts})
            extra_wall += 0.0

    out: dict[str, Any] = {
        "method": method,
        "ok": best_metrics is not None,
        "seeds_run": sum(1 for r in per_seed if "twoq_native" in r),
        "wall_s": time.perf_counter() - t0,
        "logical_pre_wall_s": extra_wall,
        "per_seed": per_seed,
    }
    if logical_res is not None:
        out.update(
            logical_twoq=logical_res.twoq_after,
            logical_cx=logical_res.cx_after,
            input_logical_cx=logical_res.cx_before,
            logical_status=logical_res.status,
            logical_equiv_method=logical_res.equiv_method,
        )
    if best_metrics is not None:
        out.update(best_metrics)
    # mean across seeds for paired per-seed comparisons
    vals = [r["twoq_native"] for r in per_seed if "twoq_native" in r]
    out["mean_seed_twoq_native"] = float(sum(vals) / len(vals)) if vals else None
    return out


def baseline_budget_matched(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    method: str,
    budget_s: float,
    max_seeds: int = 50,
    seed_offset: int = 0,
) -> dict[str, Any]:
    """Run baseline within a fixed wall-clock budget, maximizing best-of-k.

    Counts logical pre-optimization time inside the budget; routes seeds sequentially
    until cumulative wall time would exceed budget_s (always runs at least 1 seed).
    This gives baselines MORE seeds when they are cheap and enforces equal wall budget.
    """
    t0 = time.perf_counter()
    topo = resolve_topology(backend_or_coupling, qc.num_qubits)
    qc_k, _ = canonical_kernel(qc, seed=0)
    route_log = qc_k
    logical_res = None
    lmeth = None
    opt_level = 3

    if method == "Qiskit_L3_dense":
        lmeth = "dense"
    elif method not in ("Qiskit_L3",):
        if method in ("tzap_O3", "tzap_O1", "pytket_FPO"):
            logical_res = logical_baseline(qc_k, method, timeout_s=max(2.0, budget_s * 0.5))
            if not logical_res.ok or logical_res.qc is None:
                return {"method": method, "ok": False, "status": logical_res.status, "wall_s": time.perf_counter() - t0, "seeds_run": 0}
            route_log = logical_res.qc
        elif method not in ("Qiskit_L3",):
            raise ValueError(method)

    per_seed: list[dict[str, Any]] = []
    best_key = None
    best_metrics = None
    for i in range(max_seeds):
        elapsed = time.perf_counter() - t0
        # Always allow first seed; afterwards stop if budget exceeded
        if i > 0 and elapsed >= budget_s:
            break
        s = seed_offset + i
        qc_p, dt_r = route_qiskit(route_log, topo, s, optimization_level=opt_level, layout_method=lmeth)
        m = routed_metrics(qc_p)
        per_seed.append({"seed": s, **m, "wall_s": dt_r})
        key = (m["twoq_native"], m["depth"])
        if best_key is None or key < best_key:
            best_key = key
            best_metrics = m
    out = {
        "method": method,
        "budget_s": budget_s,
        "ok": best_metrics is not None,
        "seeds_run": len(per_seed),
        "wall_s": time.perf_counter() - t0,
    }
    if best_metrics is not None:
        out.update(best_metrics)
    return out
