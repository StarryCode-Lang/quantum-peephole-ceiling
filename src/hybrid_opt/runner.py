"""Reusable experiment job handlers and supervised non-daemon worker pool.

Worker handlers never use BQSKit inside daemonic ProcessPoolExecutor processes;
instead ``SupervisedPool`` uses non-daemon ``multiprocessing.Process`` workers
(max 2 by default) with per-job heartbeat files and hang termination/requeue.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing as mp
import os
import queue
import threading
import time
import traceback
from typing import Any, Iterable

from qiskit import QuantumCircuit

from .baselines import layout_indices, route_qiskit, routed_metrics, set_route_cache_dir
from .cache import LogicalCache
from .equiv import native_twoq_count, verify_routed_equivalence
from .logical import canonical_kernel, fpo_logical, pyzx_logical, tzap_logical
from .topologies import TopologySpec, resolve_topology


def _logical_worker_init() -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"


def _precompute_one(item: dict[str, Any], cache_dir: str, tzap_o3_timeout: float = 10.0) -> dict[str, Any]:
    lc = LogicalCache(cache_dir)
    qc_k = item["qc"]
    d = lc.get(
        qc_k,
        methods=("tzap_O1", "tzap_O3", "FPO", "pzx"),
        tzap_o1_timeout=4.0,
        tzap_o3_timeout=tzap_o3_timeout,
        fpo_timeout=25.0,
        pzx_timeout=12.0,
        compute_missing=True,
    )
    return {
        "id": item["id"],
        **{k: {"ok": bool(d[k].ok), "status": d[k].status, "wall_s": d[k].wall_s, "twoq": d[k].twoq_after} for k in d},
    }


def precompute_logical_cache(
    items: list[dict[str, Any]],
    cache_dir: str,
    max_workers: int = 2,
    tzap_o3_timeout: float = 10.0,
    progress_file: str | None = None,
) -> None:
    """Precompute tzap_O1/O3, FPO, PyZX logical variants once per circuit via <=2 procs."""
    max_workers = max(1, min(2, max_workers))
    # Pre-check which circuits lack any method by inspecting via main-process cache quickly
    with ProcessPoolExecutor(max_workers=max_workers, initializer=_logical_worker_init) as ex:
        futs = [ex.submit(_precompute_one, it, cache_dir, tzap_o3_timeout) for it in items]
        for i, f in enumerate(futs):
            res = f.result()
            if progress_file:
                with open(progress_file, "a", encoding="utf-8") as pf:
                    pf.write(json.dumps(res) + "\n")


def topology_edges_ok(qc_phys: QuantumCircuit, topo: TopologySpec) -> bool:
    allowed_dir = {tuple(e) for e in topo.coupling_map.get_edges()}
    for inst in qc_phys.data:
        if inst.operation.num_qubits == 2:
            a, b = [qc_phys.find_bit(q).index for q in inst.qubits]
            # Native 2q gates in target basis should sit on allowed coupling edges
            if (a, b) not in allowed_dir and (b, a) not in allowed_dir:
                return False
    return True


def independent_cross_check(qc_ref: QuantumCircuit, qc_phys: QuantumCircuit, ip: list[int], fp: list[int], topo: TopologySpec) -> dict[str, Any]:
    """Cross-check with benchmark-atlas's independent checker (opt-in, small circuits only).

    Disabled by default in bulk runs because benchmark-atlas builds dense Operator
    (slow Python einsum on high-gate-count 10q circuits); our verifier uses fast Aer SV.
    """
    if os.environ.get("HYBRID_OPT_CROSS_CHECK", "0") != "1":
        return {"cross_check_method": "not_run_bulk"}
    if qc_phys.num_qubits > 8:
        return {"cross_check_method": "skipped_n_phys_gt_8"}
        return {"cross_check_method": "skipped_n_phys_gt_10"}
    try:
        from src.benchmarks.equivalence import check_routed_equivalence

        det = check_routed_equivalence(
            qc_ref, qc_phys, layout_info={"ip": ip, "fp": fp},
            coupling_map=topo.coupling_map, return_details=True,
        )
        if isinstance(det, dict):
            eq = det.get("equivalent", det.get("ok"))
            map_ok = det.get("map_ok", det.get("coupling_ok"))
            out = {"cross_check_ok": bool(eq) if eq is not None else True}
            if map_ok is not None:
                out["cross_check_map_ok"] = bool(map_ok)
            return out
        return {"cross_check_ok": bool(det)}
    except Exception as exc:  # noqa: BLE001
        return {"cross_check_error": f"{type(exc).__name__}:{str(exc)[:120]}"}


def _route_branch_best(
    qc_log: QuantumCircuit,
    qc_ref: QuantumCircuit,
    topo: TopologySpec,
    seeds: tuple[int, ...],
    opt_level: int = 3,
    per_route_timeout_s: float | None = None,
    max_extra_seeds_s: float = 0.0,
    start_seed: int = 0,
) -> dict[str, Any]:
    """Route seeds sequentially (with optional wall budget for extra seeds beyond 5)."""
    t0 = time.perf_counter()
    per_seed: list[dict[str, Any]] = []
    best_p = None
    best_m = None
    best_key = None
    n_base = len(seeds)
    for i in range(max(n_base, n_base + 200)):
        if i < n_base:
            s = seeds[i]
        else:
            s = start_seed + i
            # Additional seeds only while wall budget allows and at least 5 ran
            if time.perf_counter() - t0 >= max_extra_seeds_s:
                break
        ts = time.perf_counter()
        try:
            qp, dt_r = route_qiskit(qc_log, topo, s, optimization_level=opt_level, timeout_s=per_route_timeout_s)
            m = routed_metrics(qp)
            k = (m["twoq_native"], m["depth"])
            per_seed.append({"seed": s, "twoq_native": m["twoq_native"], "depth": m["depth"], "wall_s": round(dt_r, 5)})
            if best_key is None or k < best_key:
                best_key = k
                best_p, best_m = qp, m
        except Exception as exc:  # noqa: BLE001
            per_seed.append({"seed": s, "error": f"{type(exc).__name__}"[:40], "wall_s": time.perf_counter() - ts})
        if i >= n_base - 1 and max_extra_seeds_s <= 0:
            break
        # Stop extra-seed loop if budget exceeded
        if i >= n_base - 1 and (time.perf_counter() - t0) >= max_extra_seeds_s:
            break

    vals = [d["twoq_native"] for d in per_seed if "twoq_native" in d]
    if best_p is None or best_m is None:
        return {"ok": False, "status": "all_routes_failed", "per_seed": per_seed, "seeds_run": len(vals)}
    ip, fp = layout_indices(best_p, qc_ref.num_qubits)
    ok, em, ov = verify_routed_equivalence(qc_ref, best_p, ip, fp)
    topo_ok = topology_edges_ok(best_p, topo)
    cc = independent_cross_check(qc_ref, best_p, ip, fp, topo)
    return {
        "ok": bool(ok and topo_ok),
        "twoq_native": int(best_m["twoq_native"]),
        "twoq_all": int(sum(v for k, v in best_p.count_ops().items() if k in ("cx", "ecr", "cz"))),
        "depth": int(best_m["depth"]),
        "total_gates": int(best_m["total_gates"]),
        "mean_seed_twoq": float(sum(vals) / len(vals)) if vals else None,
        "per_seed_twoq": vals,
        "seeds_run": len(vals),
        "route_wall_s": time.perf_counter() - t0,
        "equiv_method": em,
        "overlap": ov,
        "topo_edge_ok": bool(topo_ok),
        "initial_layout": ip,
        "final_layout": fp,
        **cc,
        "per_seed": per_seed,
    }


def baseline_bundle_job(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Compute all fixed-seed baselines for one (circuit, topology) unit."""
    set_route_cache_dir(job.get("route_cache_dir"))
    qc = job["qc"]
    qc_k, _ = canonical_kernel(qc, seed=job.get("bind_seed", 0))
    topo = resolve_topology(job["topo"], qc_k.num_qubits)
    seeds = tuple(job.get("seeds", (0, 1, 2, 3, 4)))
    lc = LogicalCache(job.get("cache_dir"))
    cached = lc.load(qc_k)

    orig_res = _route_branch_best(qc_k, qc_k, topo, seeds)
    orig_best = orig_res.get("twoq_native")
    rows = []

    def base_row(method: str, kind: str) -> dict[str, Any]:
        return {
            "id": job["id"], "family": job["family"], "source": job["source"], "n": qc_k.num_qubits,
            "logical_2q": job.get("logical_2q"), "logical_cx": job.get("logical_cx"),
            "topo": job["topo"], "topo_n_phys": topo.n_phys, "basis_gates": ",".join(topo.basis_gates),
            "method": method, "kind": kind, "budget_s": None, "fixed_seeds": str(list(seeds)),
        }

    r0 = base_row("Qiskit_L3", "baseline_fixed5")
    r0.update(orig_res)
    r0.pop("per_seed", None)
    r0["status"] = "ok" if orig_res.get("ok") else "failed"
    rows.append(r0)

    mapping = [
        ("tzap_O3", "tzap_O3", "baseline_fixed5"),
        ("tzap_O1", "tzap_O1", "baseline_fixed5"),
        ("FPO", "pytket_FPO", "baseline_fixed5"),
        ("pzx", "pyzx_only_L3", "branch_ref"),
    ]
    for ckey, mname, kind in mapping:
        row = base_row(mname, kind)
        lr = cached.get(ckey)
        if lr is None or not lr.ok or lr.qc is None:
            row.update(
                ok=False, status=(lr.status if lr is not None else "not_in_cache"),
                twoq_native=None, orig_fallback_twoq=orig_best, logical_wall_s=(lr.wall_s if lr else None),
                logical_twoq=(lr.twoq_after if lr else None), logical_cx=(lr.cx_after if lr else None),
                soundness_fail=(bool(lr and lr.meta.get("soundness_fail"))),
            )
            rows.append(row)
            continue
        # Budget for extra seeds: 0 -> strict fixed-5
        res = _route_branch_best(lr.qc, qc_k, topo, seeds, max_extra_seeds_s=0.0)
        res.pop("per_seed", None)
        row.update(res)
        row.update(
            status="ok" if res.get("ok") else "failed",
            logical_wall_s=float(lr.wall_s), logical_twoq=int(lr.twoq_after), logical_cx=int(lr.cx_after),
            input_logical_cx=int(lr.cx_before), soundness_fail=False, used_orig_fallback=False,
            total_compute_wall_s=float(res.get("route_wall_s", 0.0)) + float(lr.wall_s),
        )
        rows.append(row)
    return rows


def budget_baseline_job(job: dict[str, Any]) -> dict[str, Any]:
    """Budget-matched baseline: runs >= len(seeds) seeds and extra seeds within budget.

    Logical pre-opt wall (original compute wall if cached) is charged against budget.
    """
    t0 = time.perf_counter()
    qc = job["qc"]
    qc_k, _ = canonical_kernel(qc, seed=0)
    topo = resolve_topology(job["topo"], qc_k.num_qubits)
    budget_s = float(job["budget_s"])
    set_route_cache_dir(job.get("route_cache_dir"))  # None for uncached budget runs
    seeds = tuple(job.get("seeds", (0, 1, 2, 3, 4)))
    method = job["method"]

    lc = LogicalCache(job.get("cache_dir"))
    cached = lc.load(qc_k)
    route_log = qc_k
    logical_wall = 0.0
    ckey = {"Qiskit_L3": None, "tzap_O3": "tzap_O3", "pytket_FPO": "FPO", "tzap_O1": "tzap_O1"}.get(method)
    if method not in ("Qiskit_L3",) and ckey is None:
        raise ValueError(f"Unsupported budget baseline {method}")
    if ckey is not None:
        lr = cached.get(ckey)
        if lr is None or not lr.ok or lr.qc is None:
            return {
                "id": job["id"], "family": job["family"], "source": job["source"], "n": qc_k.num_qubits,
                "topo": job["topo"], "method": method, "kind": "baseline_budget", "ok": False,
                "status": (lr.status if lr else "no_cache"), "twoq_native": None, "budget_s": budget_s,
                "seeds_run": 0, "wall_s": time.perf_counter() - t0,
            }
        route_log = lr.qc
        logical_wall = float(lr.wall_s)

    # Reserve budget for routing after logical charge
    route_budget = max(0.5, budget_s - logical_wall)
    res = _route_branch_best(route_log, qc_k, topo, seeds, max_extra_seeds_s=route_budget)
    res.pop("per_seed", None)
    wall = time.perf_counter() - t0
    out = {
        "id": job["id"], "family": job["family"], "source": job["source"], "n": qc_k.num_qubits,
        "logical_2q": job.get("logical_2q"), "logical_cx": job.get("logical_cx"),
        "topo": job["topo"], "topo_n_phys": topo.n_phys, "method": method, "kind": "baseline_budget",
        "budget_s": budget_s, "fixed_seeds": str(list(seeds)),
        "logical_wall_s": logical_wall,
        "total_compute_wall_s": wall,  # routing measured live; logical cached (logical_wall_s column gives full charge)
        "logical_wall_charge": logical_wall,
        "effective_total_wall_s": float(res.get("route_wall_s", 0.0)) + logical_wall,
    }
    out.update(res)
    out["status"] = "ok" if out.get("ok") else "failed"
    return out


class _ReadOnlyLogicalCache:
    """Cache view that NEVER computes fresh logical variants during timed pipeline calls."""

    def __init__(self, cache_dir: str | None) -> None:
        self._lc = LogicalCache(cache_dir)

    def get(self, qc: QuantumCircuit, methods: tuple[str, ...], **kwargs: Any) -> dict[str, Any]:
        from .logical import LogicalResult

        d = self._lc.get(qc, methods, compute_missing=False)
        out = {}
        for m in methods:
            if m in d:
                out[m] = d[m]
            else:
                out[m] = LogicalResult(None, False, "missing_in_readonly_cache", m, 0.0)
        return out


def pipeline_job(job: dict[str, Any]) -> dict[str, Any]:
    """Run a named pipeline or ablation config and independently re-verify result."""
    from .pipelines import PIPELINE_REGISTRY

    qc = job["qc"]
    qc_k, _ = canonical_kernel(qc, seed=0)
    topo = resolve_topology(job["topo"], qc_k.num_qubits)
    lname = job["pipeline"]
    budget_s = float(job["budget_s"])
    seeds = tuple(job.get("seeds", (0, 1, 2, 3, 4)))
    lc = _ReadOnlyLogicalCache(job.get("cache_dir")) if job.get("use_cache", True) else None
    set_route_cache_dir(job.get("route_cache_dir"))
    pk = dict(job.get("pipeline_kwargs", {}))
    pk["logical_cache"] = lc

    t0 = time.perf_counter()
    r = PIPELINE_REGISTRY[lname](qc, topo, budget_s=budget_s, seed=job.get("seed", 0), seeds=seeds, **pk)
    wall = time.perf_counter() - t0

    ip, fp = list(r.initial_layout), list(r.final_layout)
    ok2, em2, ov2 = verify_routed_equivalence(qc_k, r.circuit, ip, fp)
    topo_ok = topology_edges_ok(r.circuit, topo)
    cc = independent_cross_check(qc_k, r.circuit, ip, fp, topo)
    charge = float(r.meta.get("logical_wall_charge", 0.0))
    total_comp = wall + charge

    save_dir = job.get("save_circuit_dir")
    circuit_pkl_path = None
    if save_dir:
        import pickle

        os.makedirs(save_dir, exist_ok=True)
        circuit_pkl_path = os.path.join(save_dir, f"{job.get('label', r.pipeline)}_{job['id']}_{job['topo']}.pkl")
        try:
            with open(circuit_pkl_path + ".tmp", "wb") as cf:
                pickle.dump({"circuit": r.circuit, "ip": ip, "fp": fp, "qc_ref": qc_k, "topo": topo.name}, cf)
            os.replace(circuit_pkl_path + ".tmp", circuit_pkl_path)
        except Exception:
            circuit_pkl_path = None

    meta_compact = {
        k: r.meta.get(k)
        for k in ("l3_anchor_twoq", "l3_fixed_seeds_anchor_twoq", "direct_bq_gain_vs_l3_anchor", "orchestra_gain_vs_l3_fixed_seeds", "kak_on_l3_twoq", "pre_polish_twoq", "branch_best", "branch_info")
        if k in r.meta
    }
    if "bqskit_rounds" in r.meta:
        meta_compact["bq_accepted_blocks"] = sum(int(b.get("accepted_blocks", 0)) for b in r.meta["bqskit_rounds"])
        meta_compact["bq_raw_twoq"] = r.meta.get("bqskit_raw_best_twoq")
    if "bq_pairs" in r.meta:
        meta_compact["bq_pairs_summary"] = [(x["input_twoq"], x["raw_output_twoq"], x["verified_accepted"]) for x in r.meta["bq_pairs"]]

    return {
        "id": job["id"], "family": job["family"], "source": job["source"], "n": qc_k.num_qubits,
        "logical_2q": job.get("logical_2q"), "logical_cx": job.get("logical_cx"),
        "topo": job["topo"], "topo_n_phys": topo.n_phys, "method": job.get("label", r.pipeline),
        "pipeline_name": r.pipeline, "kind": "pipeline", "budget_s": budget_s, "fixed_seeds": str(list(seeds)),
        "ok": bool(r.equiv_ok and ok2 and topo_ok and r.twoq_native == native_twoq_count(r.circuit)),
        "equiv_ok_self": bool(r.equiv_ok), "equiv_ok_independent_recheck": bool(ok2),
        "status": "ok" if (ok2 and topo_ok) else "equiv_or_topo_fail",
        "twoq_native": int(r.twoq_native), "twoq_all": int(r.twoq_all),
        "depth": int(r.depth), "total_gates": int(r.total_gates),
        "wall_s": wall, "logical_wall_charge": charge, "total_compute_wall_s": total_comp,
        "equiv_method": em2, "overlap": ov2, "topo_edge_ok": bool(topo_ok),
        "winning_branch": r.winning_branch, "initial_layout": ip, "final_layout": fp,
        **cc, "compact_meta": meta_compact, "circuit_pkl_path": circuit_pkl_path,
    }


def run_task_payload(payload: dict[str, Any]) -> Any:
    """Top-level task entry for TreeKillPool (payload contains job_type + args)."""
    import pickle

    return JOB_DISPATCH[payload["job_type"]](payload)


def _tk_worker_main(task_q: Any, result_q: Any, tag: int, warm_bq: bool) -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    # Unique custom-port BQSKit server warmup outside job timeout clock
    if warm_bq:
        try:
            from .bqskit_blocks import _get_bq_compiler, close_bq_compiler
            from bqskit.compiler import MachineModel
            from bqskit.ext.qiskit import qiskit_to_bqskit, bqskit_to_qiskit
            from bqskit.ir.gates import CNOTGate, U3Gate
            from bqskit.passes.mapping.setmodel import SetModelPass
            from bqskit.passes.synthesis import QSearchSynthesisPass
            comp = _get_bq_compiler()
            mm = MachineModel(2, coupling_graph=[(0, 1), (1, 0)], gate_set={CNOTGate(), U3Gate()})
            q2 = QuantumCircuit(2)
            q2.cx(0, 1)
            comp.compile(qiskit_to_bqskit(q2), [SetModelPass(mm), QSearchSynthesisPass(max_layer=3)])
        except Exception:
            pass
    result_q.put({"__ready__": True, "tag": tag, "worker_pid": os.getpid()})
    from .bqskit_blocks import close_bq_compiler

    while True:
        spec = task_q.get()
        if spec is None:
            break
        t0 = time.perf_counter()
        try:
            res = run_task_payload(spec["payload"])
            out = {"task_id": spec["task_id"], "status": "OK", "result": res, "error": None, "elapsed_s": time.perf_counter() - t0}
        except Exception as exc:  # noqa: BLE001
            out = {
                "task_id": spec["task_id"], "status": "ERROR", "result": None,
                "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=6)}",
                "elapsed_s": time.perf_counter() - t0,
            }
        result_q.put(out)
    close_bq_compiler()


def _tree_kill_proc(proc: Any) -> None:
    if proc is None or not proc.is_alive():
        return
    import subprocess

    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=20)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.join(timeout=10)
    except Exception:
        pass


class _TKSlot:
    def __init__(self, ctx: Any, result_q: Any, tag: int, warm_bq: bool) -> None:
        self.ctx = ctx
        self.result_q = result_q
        self.tag = tag
        self.warm_bq = warm_bq
        self.proc = None
        self.task_q = None
        self.busy_spec: dict[str, Any] | None = None
        self.start_time = 0.0
        self.ready = False
        self.boot_start = 0.0
        self.boot_failures = 0
        self.spawn()

    def spawn(self) -> None:
        self.task_q = self.ctx.Queue(maxsize=2)
        # non-daemon worker so BQSKit server/multiprocessing children are permitted
        self.proc = self.ctx.Process(target=_tk_worker_main, args=(self.task_q, self.result_q, self.tag, self.warm_bq), daemon=False)
        self.proc.start()
        self.ready = False
        self.boot_start = time.perf_counter()

    def kill_and_respawn(self) -> None:
        try:
            self.task_q.close()
        except Exception:
            pass
        _tree_kill_proc(self.proc)
        self.busy_spec = None
        self.spawn()

    def shutdown(self) -> None:
        try:
            if self.proc is not None and self.proc.is_alive():
                self.task_q.put(None)
        except Exception:
            pass
        if self.proc is not None:
            self.proc.join(timeout=15)
            if self.proc.is_alive():
                _tree_kill_proc(self.proc)


class TreeKillPool:
    """Slot-based parallel runner with TRUE process-tree kill on timeout (BQSKit safe).

    Non-daemon spawn workers, per-slot task queues, unique BQSKit ports per worker,
    taskkill /F /T on timeout (kills worker and its BQSKit server grandchildren),
    incremental JSONL checkpoint written ONLY by main process, idempotent resume.
    """

    def __init__(self, max_workers: int = 2, task_timeout: float = 120.0, checkpoint_path: str | None = None, warm_bq: bool = True, retry_failed: bool = True) -> None:
        self.max_workers = max(1, min(2, int(max_workers)))
        self.task_timeout = float(task_timeout)
        self.checkpoint_path = checkpoint_path
        self.warm_bq = warm_bq
        self.retry_failed = bool(retry_failed)

    def run(self, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """tasks: list of {task_id, payload (or fn payload), timeout (optional)}."""
        done_map: dict[str, dict[str, Any]] = {}
        if self.checkpoint_path and os.path.exists(self.checkpoint_path):
            with open(self.checkpoint_path, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if not s:
                        continue
                    try:
                        rec = json.loads(s)
                    except json.JSONDecodeError:
                        continue
                    tid = rec.get("task_id")
                    if tid is None:
                        continue
                    tid = str(tid)
                    prev = done_map.get(tid)
                    # Prefer a successful OK record; otherwise keep the latest attempt.
                    if prev is None or (prev.get("status") != "OK") or rec.get("status") == "OK":
                        done_map[tid] = rec
        specs = []
        for i, t in enumerate(tasks):
            specs.append({
                "task_id": str(t["task_id"]),
                "payload": t["payload"],
                "timeout": float(t.get("timeout", self.task_timeout)),
            })
        ids = [s["task_id"] for s in specs]
        assert len(set(ids)) == len(ids), "duplicate task_ids in batch"
        if self.retry_failed:
            todo = [s for s in specs if done_map.get(s["task_id"], {}).get("status") != "OK"]
        else:
            todo = [s for s in specs if s["task_id"] not in done_map]
        if not todo:
            return [done_map[s["task_id"]] for s in specs]

        if self.checkpoint_path:
            os.makedirs(os.path.dirname(os.path.abspath(self.checkpoint_path)), exist_ok=True)
        ctx = mp.get_context("spawn")
        result_q = ctx.Queue()
        slots = [_TKSlot(ctx, result_q, tag=i, warm_bq=self.warm_bq) for i in range(self.max_workers)]
        from collections import deque

        pending_q = deque(todo)
        fh = open(self.checkpoint_path, "a", encoding="utf-8") if self.checkpoint_path else None
        try:
            while pending_q or any(sl.busy_spec is not None for sl in slots):
                for sl in slots:
                    if sl.busy_spec is None and sl.ready and pending_q:
                        spec = pending_q.popleft()
                        sl.busy_spec = spec
                        sl.start_time = time.perf_counter()
                        sl.task_q.put(spec)

                got_any = False
                while True:
                    try:
                        msg = result_q.get_nowait()
                    except Exception:
                        break
                    got_any = True
                    if msg.get("__ready__"):
                        for sl in slots:
                            if sl.proc is not None and sl.proc.pid == msg.get("worker_pid"):
                                sl.ready = True
                                sl.boot_failures = 0
                                break
                        continue
                    tid = str(msg["task_id"])
                    for sl in slots:
                        if sl.busy_spec is not None and str(sl.busy_spec["task_id"]) == tid:
                            msg["itt_included"] = True
                            msg["checkpointed_at"] = time.time()
                            if fh is not None:
                                fh.write(json.dumps(msg, ensure_ascii=False) + "\n")
                                fh.flush()
                            done_map[tid] = msg
                            sl.busy_spec = None
                            break
                now = time.perf_counter()
                for sl in slots:
                    if sl.busy_spec is None:
                        if not sl.ready:
                            if not sl.proc.is_alive() or (now - sl.boot_start) > 180.0:
                                sl.boot_failures += 1
                                if sl.boot_failures > 4:
                                    raise RuntimeError("TreeKillPool worker failed bootstrap")
                                sl.kill_and_respawn()
                        continue
                    elapsed = now - sl.start_time
                    timeout_s = float(sl.busy_spec["timeout"])
                    if elapsed > timeout_s or not sl.proc.is_alive():
                        is_to = elapsed > timeout_s
                        rec = {
                            "task_id": str(sl.busy_spec["task_id"]),
                            "status": "TIMEOUT" if is_to else "CRASHED",
                            "result": None,
                            "error": (f"task exceeded hard wall-clock timeout of {timeout_s}s (process tree killed)" if is_to else f"worker exited exitcode={sl.proc.exitcode}"),
                            "elapsed_s": round(elapsed, 4),
                            "itt_included": True,
                            "checkpointed_at": time.time(),
                        }
                        if fh is not None:
                            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            fh.flush()
                        done_map[rec["task_id"]] = rec
                        sl.kill_and_respawn()
                if not got_any:
                    time.sleep(0.02)
        finally:
            if fh is not None:
                fh.close()
            for sl in slots:
                sl.shutdown()
        return [done_map.get(s["task_id"], {"task_id": s["task_id"], "status": "MISSING", "result": None}) for s in specs]


def logical_precompute_job(job: dict[str, Any]) -> dict[str, Any]:
    """TreeKillPool-safe logical variant precompute for one circuit (hard-killable)."""
    return _precompute_one(job, job["cache_dir"])


JOB_DISPATCH = {
    "baseline_bundle": baseline_bundle_job,
    "budget_baseline": budget_baseline_job,
    "pipeline": pipeline_job,
    "logical_precompute": logical_precompute_job,
}


def pool_worker_entry(wid: int, hb_dir: str, q_in: mp.Queue, q_out: mp.Queue) -> None:
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    hb_path = os.path.join(hb_dir, f"worker_{wid}.json")
    from .bqskit_blocks import close_bq_compiler, _get_bq_compiler

    # Warm BQSKit session server once outside timed circuit jobs (one-time startup
    # overhead excluded and documented; per-circuit synthesis calls are timed).
    if os.environ.get("HYBRID_OPT_WARM_BQ", "1") == "1":
        try:
            _get_bq_compiler()
        except Exception:
            pass

    while True:
        try:
            msg = q_in.get()
        except Exception:
            break
        if msg is None:
            break
        job_id, job = msg
        t0 = time.time()
        try:
            tmp = hb_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as hf:
                json.dump({"wid": wid, "job_id": job_id, "start_wall": t0, "pid": os.getpid()}, hf)
            os.replace(tmp, hb_path)
        except Exception:
            pass
        try:
            kind = job["job_type"]
            res = JOB_DISPATCH[kind](job)
            q_out.put({"job_id": job_id, "ok": True, "result": res, "wid": wid})
        except Exception as exc:  # noqa: BLE001
            q_out.put({"job_id": job_id, "ok": False, "error": f"{type(exc).__name__}:{str(exc)[:300]}\n{traceback.format_exc()[-600:]}", "wid": wid})
        try:
            with open(hb_path, "w", encoding="utf-8") as hf:
                json.dump({"wid": wid, "job_id": None, "idle_since": time.time(), "pid": os.getpid()}, hf)
        except Exception:
            pass
    close_bq_compiler()


class SupervisedPool:
    """Non-daemon spawn Process pool with at most max_workers workers and watchdog."""

    def __init__(self, max_workers: int = 2, hb_dir: str = "runs/hybrid_opt/hb", hard_timeout_s: float = 150.0) -> None:
        self.max_workers = max(1, min(2, max_workers))
        self.hb_dir = hb_dir
        os.makedirs(hb_dir, exist_ok=True)
        self.hard_timeout_s = hard_timeout_s
        self.ctx = mp.get_context("spawn")
        self.q_in = self.ctx.Queue()
        self.q_out = self.ctx.Queue()
        self.procs: dict[int, mp.Process] = {}
        self.next_wid = 0

    def _spawn_worker(self) -> None:
        wid = self.next_wid
        self.next_wid += 1
        p = self.ctx.Process(target=pool_worker_entry, args=(wid, self.hb_dir, self.q_in, self.q_out), daemon=False)
        p.start()
        self.procs[wid] = p

    def map_jobs(self, jobs: list[dict[str, Any]], on_result, checkpoint_every: int = 1) -> None:
        """Execute jobs with at most max_workers concurrent workers; resume-safe via caller."""
        for _ in range(self.max_workers):
            self._spawn_worker()
        pending = list(jobs)
        inflight: dict[int, tuple[float, dict[str, Any], int]] = {}  # wid -> (t_submit, job, attempt)
        job_attempts: dict[str, int] = {}
        results_left = len(jobs)
        completed_jids: set[str] = set()

        for wid, p in list(self.procs.items()):
            if pending and wid not in inflight:
                job = pending.pop(0)
                jid = job["_jid"]
                job_attempts[jid] = job_attempts.get(jid, 0) + 1
                self.q_in.put((jid, job))
                inflight[wid] = (time.time(), job, 1)

        while results_left > 0:
            try:
                msg = self.q_out.get(timeout=3.0)
            except queue.Empty:
                msg = None

            if msg is not None:
                jid = msg["job_id"]
                # Find which worker produced this
                wid_done = None
                for wid, (_, jb, _) in list(inflight.items()):
                    if jb["_jid"] == jid:
                        wid_done = wid
                        break
                if wid_done is not None and jid not in completed_jids:
                    del inflight[wid_done]
                    completed_jids.add(jid)
                    on_result(msg)
                    results_left -= 1
                # Feed next pending job to freed worker
                if wid_done is not None and pending and wid_done in self.procs and self.procs[wid_done].is_alive():
                    nj = pending.pop(0)
                    self.q_in.put((nj["_jid"], nj))
                    inflight[wid_done] = (time.time(), nj, 1)

            # Watchdog: check dead workers and hung heartbeats
            for wid, (t_sub, jb, _) in list(inflight.items()):
                p = self.procs.get(wid)
                age = time.time() - t_sub
                if (p is not None and not p.is_alive()) or age > self.hard_timeout_s:
                    # Kill and replace this worker
                    try:
                        if p is not None and p.is_alive():
                            p.terminate()
                            p.join(timeout=5.0)
                    except Exception:
                        pass
                    self.procs.pop(wid, None)
                    inflight.pop(wid, None)
                    if age > self.hard_timeout_s and job_attempts.get(jb["_jid"], 0) >= 2:
                        if jb["_jid"] not in completed_jids:
                            completed_jids.add(jb["_jid"])
                            on_result({"job_id": jb["_jid"], "ok": False, "error": f"hard_timeout_{age:.0f}s_twice"})
                            results_left -= 1
                    else:
                        pending.append(jb)
                    # spawn replacement
                    self._spawn_worker()
            # Ensure new workers get jobs
            for wid, p in list(self.procs.items()):
                if wid not in inflight and pending and p.is_alive():
                    nj = pending.pop(0)
                    self.q_in.put((nj["_jid"], nj))
                    inflight[wid] = (time.time(), nj, 1)

        for p in list(self.procs.values()):
            if p.is_alive():
                try:
                    self.q_in.put(None)
                except Exception:
                    pass
        for p in list(self.procs.values()):
            p.join(timeout=20.0)
            if p.is_alive():
                p.terminate()
