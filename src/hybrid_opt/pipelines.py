"""Candidate topology-aware hybrid super-optimization pipelines.

Every pipeline has signature
    pipeline(qc, backend_or_coupling, budget_s, seed=0, **kwargs) -> OptResult
and returns a physical native circuit ``circuit`` on ``topo.n_phys`` wires with
explicit layout contract:
    ``initial_layout[i]`` = physical wire where logical qubit i starts,
    ``final_layout[i]``   = physical wire where logical qubit i finishes.
Equivalence is verified by ``verify_routed_equivalence`` (exact Operator on <=10
physical qubits, layout-aware Aer statevector samples otherwise).

All pipelines first evaluate plain Qiskit L3 over the full fixed ``seeds`` tuple
(anchor). Because the anchor is always a candidate and only strictly better verified
candidates replace it, every pipeline is guaranteed <= Qiskit_L3 best-of-k on the
same seed tuple whenever returned ``equiv_ok`` is True.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from qiskit import QuantumCircuit

from .baselines import layout_indices, route_qiskit, routed_metrics
from .bqskit_blocks import polish_with_bqskit_3q, twoq_kak_cleanup
from .equiv import all_twoq_count, native_twoq_count, verify_routed_equivalence
from .logical import canonical_kernel, fpo_logical, pyzx_logical, tzap_logical
from .topologies import TopologySpec, resolve_topology

DEFAULT_SEEDS = (0, 1, 2, 3, 4)


@dataclass
class OptResult:
    circuit: QuantumCircuit
    initial_layout: list[int]
    final_layout: list[int]
    twoq_native: int
    twoq_all: int
    depth: int
    total_gates: int
    wall_s: float
    equiv_ok: bool
    equiv_method: str
    overlap: float
    winning_branch: str
    pipeline: str
    meta: dict[str, Any] = field(default_factory=dict)

    def to_summary(self) -> dict[str, Any]:
        return {
            "twoq_native": self.twoq_native,
            "twoq_all": self.twoq_all,
            "depth": self.depth,
            "total_gates": self.total_gates,
            "wall_s": self.wall_s,
            "equiv_ok": self.equiv_ok,
            "equiv_method": self.equiv_method,
            "overlap": self.overlap,
            "winning_branch": self.winning_branch,
            "initial_layout": self.initial_layout,
            "final_layout": self.final_layout,
            "meta": self.meta,
        }


class _Selector:
    """Keeps the best VERIFIED physical circuit; verifies record-low candidates."""

    def __init__(self, qc_ref: QuantumCircuit, topo: TopologySpec) -> None:
        self.qc_ref = qc_ref
        self.topo = topo
        self.n = qc_ref.num_qubits
        self.best: dict[str, Any] | None = None
        self.branch_best: dict[str, tuple[int, int]] = {}
        self.verifications = 0
        self.verification_failures = 0
        self.routing_errors: list[str] = []
        self.branch_info: dict[str, dict[str, Any]] = {}

    def consider(
        self,
        qc_phys: QuantumCircuit,
        branch: str,
        ip: list[int] | None = None,
        fp: list[int] | None = None,
        meta_extra: dict[str, Any] | None = None,
    ) -> bool:
        try:
            if ip is None or fp is None:
                ip_c, fp_c = layout_indices(qc_phys, self.n)
                ip = ip if ip is not None else ip_c
                fp = fp if fp is not None else fp_c
        except Exception as exc:  # noqa: BLE001
            self.routing_errors.append(f"{branch}:layout:{type(exc).__name__}:{exc}"[:160])
            return False
        # Hard structural gate BEFORE any metric bookkeeping or ranking:
        # 1) no un-decomposed 2q blocks (`unitary`, `swap`, custom gates) that native_twoq_count would miss;
        # 2) every 2q gate must lie on a topology coupling edge.
        n_2q_inst = sum(1 for inst in qc_phys.data if inst.operation.num_qubits == 2 and inst.operation.name not in ("barrier", "delay"))
        m = routed_metrics(qc_phys)
        if n_2q_inst != m["twoq_native"]:
            self.routing_errors.append(f"{branch}:non_native_2q_unexpanded:{n_2q_inst}!={m['twoq_native']}"[:160])
            return False
        allowed_pairs = {tuple(sorted(e)) for e in self.topo.coupling_map.get_edges()}
        for inst in qc_phys.data:
            if inst.operation.num_qubits == 2 and inst.operation.name not in ("barrier", "delay"):
                qp = tuple(sorted(qc_phys.find_bit(q).index for q in inst.qubits))
                if len(qp) == 2 and qp[0] != qp[1] and qp not in allowed_pairs:
                    self.routing_errors.append(f"{branch}:off_topology_2q:{qp}"[:160])
                    return False
        key = (m["twoq_native"], m["depth"])
        bprev = self.branch_best.get(branch)
        if bprev is None or key < bprev:
            self.branch_best[branch] = key
        info = self.branch_info.setdefault(branch, {"best_twoq": m["twoq_native"], "best_depth": m["depth"], "candidates": 0})
        info["candidates"] += 1
        if key <= (info["best_twoq"], info["best_depth"]):
            info["best_twoq"], info["best_depth"] = m["twoq_native"], m["depth"]
        if meta_extra:
            info.update(meta_extra)

        if self.best is not None and key >= (self.best["twoq_native"], self.best["depth"]):
            return False
        ok, method, ov = verify_routed_equivalence(self.qc_ref, qc_phys, ip, fp)
        self.verifications += 1
        if not ok:
            self.verification_failures += 1
            return False
        self.best = {
            "qc_phys": qc_phys, "ip": list(ip), "fp": list(fp), "metrics": m,
            "twoq_native": m["twoq_native"], "depth": m["depth"],
            "branch": branch, "equiv_method": method, "overlap": ov,
        }
        return True

    def build_result(self, pipeline: str, t0: float, meta: dict[str, Any] | None = None) -> OptResult:
        if self.best is None:
            raise RuntimeError(f"{pipeline} produced no verified candidate")
        ok, method, ov = verify_routed_equivalence(
            self.qc_ref, self.best["qc_phys"], self.best["ip"], self.best["fp"]
        )
        qc_p = self.best["qc_phys"]
        info = {
            "branch_best": {k: list(v) for k, v in self.branch_best.items()},
            "branch_info": self.branch_info,
            "verifications": self.verifications,
            "verification_failures": self.verification_failures,
            "routing_errors": self.routing_errors[:20],
        }
        info.update(meta or {})
        charge = float(info.get("logical_wall_charge", 0.0))
        info["total_compute_wall_s"] = time.perf_counter() - t0 + charge
        return OptResult(
            circuit=qc_p,
            initial_layout=list(self.best["ip"]),
            final_layout=list(self.best["fp"]),
            twoq_native=int(self.best["twoq_native"]),
            twoq_all=all_twoq_count(qc_p),
            depth=int(self.best["depth"]),
            total_gates=int(self.best["metrics"]["total_gates"]),
            wall_s=time.perf_counter() - t0,
            equiv_ok=bool(ok),
            equiv_method=method,
            overlap=float(ov),
            winning_branch=self.best["branch"],
            pipeline=pipeline,
            meta=info,
        )


def _route_over_seeds(
    qc_log: QuantumCircuit,
    topo: TopologySpec,
    seeds: tuple[int, ...],
    selector: _Selector,
    branch: str,
    deadline: float,
    optimization_level: int = 3,
    layout_method: str | None = None,
    min_seeds: int = 1,
    reserve_s: float = 0.3,
    routing_method: str | None = None,
) -> tuple[QuantumCircuit | None, int, list[int]]:
    """Route logical circuit over seeds; returns (best local phys, n_run, seeds_run)."""
    best_local: QuantumCircuit | None = None
    best_local_key = None
    seeds_run: list[int] = []
    for i, s in enumerate(seeds):
        if i >= min_seeds and time.perf_counter() > deadline - reserve_s:
            break
        try:
            qc_p, _ = route_qiskit(
                qc_log, topo, s, optimization_level=optimization_level,
                layout_method=layout_method, routing_method=routing_method,
            )
            m = routed_metrics(qc_p)
            k = (m["twoq_native"], m["depth"])
            if best_local_key is None or k < best_local_key:
                best_local_key = k
                best_local = qc_p
            selector.consider(qc_p, branch)
            seeds_run.append(int(s))
        except Exception as exc:  # noqa: BLE001
            selector.routing_errors.append(f"{branch}:s{s}:{type(exc).__name__}:{exc}"[:160])
    return best_local, len(seeds_run), seeds_run


def _prepare(qc: QuantumCircuit, backend_or_coupling: Any, seed: int) -> tuple[QuantumCircuit, TopologySpec, dict[str, Any]]:
    qc_k, km = canonical_kernel(qc, seed=seed)
    topo = resolve_topology(backend_or_coupling, qc_k.num_qubits)
    if qc_k.num_qubits > topo.n_phys:
        raise ValueError(f"Circuit has {qc_k.num_qubits} qubits > topology n_phys={topo.n_phys}")
    km["topo"] = topo.name
    km["basis_gates"] = list(topo.basis_gates)
    return qc_k, topo, km


# ---------------------------------------------------------------------------
# Pipeline 1: H_pzx_fpo
# ---------------------------------------------------------------------------
def optimize_h_pzx_fpo(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    run_fpo: bool = True,
    logical_cache: Any = None,
) -> OptResult:
    """PyZX logical branch (plus FPO branch) routed alongside fixed-seed L3 + KAK polish."""
    t0 = time.perf_counter()
    deadline = t0 + budget_s
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)

    # Protected anchor: plain Qiskit L3 over ALL fixed seeds
    _, l3_n, _ = _route_over_seeds(qc_k, topo, seeds, sel, "orig_L3", deadline, min_seeds=len(seeds), reserve_s=0.0)
    l3_anchor_twoq = int(sel.best["twoq_native"]) if sel.best is not None else None
    per_seed_est = (time.perf_counter() - t0) / max(1, l3_n)

    pzx_res, logical_charge = _cached_logical(qc_k, "pzx", min(15.0, max(1.0, budget_s * 0.2)), logical_cache)
    meta: dict[str, Any] = {
        "kernel": km,
        "l3_anchor_twoq": l3_anchor_twoq,
        "orig_l3_seeds_run": l3_n,
        "pzx": {"ok": pzx_res.ok, "status": pzx_res.status, "wall_s": pzx_res.wall_s, "twoq": pzx_res.twoq_after, "cx": pzx_res.cx_after},
    }
    pzx_qc = pzx_res.qc if pzx_res.ok and pzx_res.qc is not None else None
    if pzx_qc is not None and time.perf_counter() < deadline - per_seed_est:
        _, n1, sr1 = _route_over_seeds(pzx_qc, topo, seeds, sel, "pzx", deadline, reserve_s=0.3)
        meta["pzx"]["seeds_run"] = sr1

    # Chain PyZX -> FPO (or FPO on original if PyZX failed)
    fpo_src = pzx_qc if pzx_qc is not None else qc_k
    fpo_label = ("fpo_from_cache" if logical_cache is not None else ("pzx_fpo_chain" if pzx_qc is not None else "fpo_orig"))
    rem = deadline - time.perf_counter()
    if run_fpo and rem > max(5.0, fpo_cost_est(budget_s)):
        if logical_cache is not None:
            # Use precomputed FPO on qc_k from logical cache (never triggers fresh FPO compute)
            fpo_res = logical_cache.get(qc_k, ("FPO",))["FPO"]
            logical_charge += float(fpo_res.wall_s)
        else:
            fpo_res = fpo_logical(fpo_src, timeout_s=min(25.0, max(5.0, rem * 0.45)))
        meta["fpo"] = {
            "source": fpo_label, "ok": fpo_res.ok, "status": fpo_res.status,
            "wall_s": fpo_res.wall_s, "twoq": fpo_res.twoq_after, "cx": fpo_res.cx_after,
        }
        if fpo_res.ok and fpo_res.qc is not None:
            _, _, sr2 = _route_over_seeds(fpo_res.qc, topo, seeds, sel, fpo_label, deadline, reserve_s=0.3)
            meta["fpo"]["seeds_run"] = sr2

    if sel.best is not None and time.perf_counter() < deadline - 0.4:
        b = sel.best
        sel.consider(twoq_kak_cleanup(b["qc_phys"], topo), "kak_polish", ip=b["ip"], fp=b["fp"])
    meta["logical_wall_charge"] = logical_charge
    return sel.build_result("H_pzx_fpo", t0, meta)


def _cached_logical(qc_k: QuantumCircuit, kind: str, timeout_s: float, logical_cache: Any) -> tuple[Any, float]:
    """Return (LogicalResult, logical_wall_charge) using optional cache.

    logical_wall_charge is the original compute wall time of this logical variant,
    used to compute fair total compute time when cached results are supplied.
    """
    if logical_cache is not None:
        d = logical_cache.get(qc_k, (kind,), fpo_timeout=max(15.0, timeout_s), pzx_timeout=max(10.0, timeout_s), tzap_o3_timeout=max(6.0, timeout_s))
        r = d[kind]
        # Cached: charge original logical compute wall since it was not spent in this call.
        return r, float(r.wall_s)
    # Inline: wall already elapsed in this call (counted via time.perf_counter()-t0).
    if kind == "tzap_O1":
        r = tzap_logical(qc_k, level="O1", timeout_s=timeout_s)
    elif kind == "tzap_O3":
        r = tzap_logical(qc_k, level="O3", timeout_s=timeout_s)
    elif kind == "FPO":
        r = fpo_logical(qc_k, timeout_s=timeout_s)
    elif kind == "pzx":
        r = pyzx_logical(qc_k, timeout_s=timeout_s)
    else:
        raise ValueError(kind)
    return r, 0.0


def fpo_cost_est(budget_s: float) -> float:
    return min(6.0, max(2.0, budget_s * 0.25))


# ---------------------------------------------------------------------------
# Pipeline 2: H_bqskit_topo
# ---------------------------------------------------------------------------
def optimize_h_bqskit_topo(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    block_max: int = 6,
    min_twoq: int = 5,
    max_layer: int = 6,
    per_block_timeout_s: float = 8.0,
    rounds: int = 2,
    bq_enabled: bool = True,
    logical_cache: Any = None,
) -> OptResult:
    """Fixed-seed L3 anchor plus KAK cleanup and bounded topology-aware BQSKit 3q blocks.

    Effective on small circuit slices, but synchronous BQSKit compiles can exceed
    the soft budget; run under a hard-killable worker for untrusted sizes.
    """
    t0 = time.perf_counter()
    deadline = t0 + budget_s
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)

    _, l3_n, _ = _route_over_seeds(qc_k, topo, seeds, sel, "orig_L3", deadline, min_seeds=len(seeds), reserve_s=0.0)
    l3_anchor_twoq = int(sel.best["twoq_native"]) if sel.best is not None else None
    l3_anchor_phys = sel.best["qc_phys"] if sel.best is not None else None
    l3_anchor_ip = list(sel.best["ip"]) if sel.best is not None else None
    l3_anchor_fp = list(sel.best["fp"]) if sel.best is not None else None

    meta: dict[str, Any] = {"kernel": km, "l3_anchor_twoq": l3_anchor_twoq, "l3_seeds_run": l3_n}
    # Optional cheap tzap O1 logical branch if budget leaves room for BQSKit polish
    if budget_s >= 14.0 and time.perf_counter() < t0 + budget_s * 0.3:
        t1_res, t1c = _cached_logical(qc_k, "tzap_O1", min(4.0, budget_s * 0.15), logical_cache)
        if logical_cache is not None:
            meta["logical_wall_charge"] = float(t1_res.wall_s)
        meta["tzap_O1"] = {"ok": t1_res.ok, "status": t1_res.status, "wall_s": t1_res.wall_s, "twoq": t1_res.twoq_after}
        if t1_res.ok and t1_res.qc is not None:
            _route_over_seeds(t1_res.qc, topo, seeds, sel, "tzap_O1_L3", t0 + budget_s * 0.45, min_seeds=2, reserve_s=0.5)

    if sel.best is None or l3_anchor_phys is None:
        raise RuntimeError("H_bqskit_topo: no initial verified routed circuit")

    # BQSKit topology-aware resynthesis directly on the L3 anchor circuit (clean ablation:
    # same layout, same seeds as Qiskit_L3 best-of-5).
    bq_input_phys = l3_anchor_phys
    kak_on_anchor = twoq_kak_cleanup(bq_input_phys, topo)
    sel.consider(kak_on_anchor, "l3_kak_polish", ip=l3_anchor_ip, fp=l3_anchor_fp)
    meta["kak_on_l3_twoq"] = int(sel.best["twoq_native"])

    bq_rounds_stats = []
    if bq_enabled:
        bq_cur = bq_input_phys.copy()
        for r in range(rounds):
            rem = deadline - time.perf_counter() - 0.6
            if rem < 0.8:
                break
            target = bq_cur
            slice_budget = rem if r == rounds - 1 else rem * 0.65
            polished, bstats = polish_with_bqskit_3q(
                target,
                topo,
                budget_s=slice_budget,
                max_blocks=block_max,
                min_twoq=min_twoq,
                max_layer=max_layer,
                per_block_timeout_s=per_block_timeout_s,
            )
            bstats["round"] = r
            raw_twoq = native_twoq_count(polished)
            bstats["raw_output_twoq"] = raw_twoq
            improved = False
            if raw_twoq < native_twoq_count(target):
                bq_cur = polished
                improved = sel.consider(polished, f"bqskit_on_l3_r{r}", ip=l3_anchor_ip, fp=l3_anchor_fp)
            bstats["globally_verified_accepted"] = bool(improved)
            bq_rounds_stats.append(bstats)
    meta["bqskit_rounds"] = bq_rounds_stats
    meta["bqskit_raw_best_twoq"] = min(
        [native_twoq_count(l3_anchor_phys)] + [b["raw_output_twoq"] for b in bq_rounds_stats if "raw_output_twoq" in b]
    )
    meta["direct_bq_gain_vs_l3_anchor"] = int(l3_anchor_twoq - meta["bqskit_raw_best_twoq"]) if l3_anchor_twoq is not None else 0
    return sel.build_result("H_bqskit_topo", t0, meta)


class _BudgetClock:
    """Tracks total compute budget, including cached logical wall charges."""

    def __init__(self, budget_s: float, cached_mode: bool) -> None:
        self.t0 = time.perf_counter()
        self.budget_s = budget_s
        self.cached_mode = cached_mode
        self.charge = 0.0

    def add_charge(self, c: float) -> None:
        if self.cached_mode:
            self.charge += float(c)

    def rem(self) -> float:
        # budget_s bounds actual wall time spent inside this optimize_circuit call.
        # Cached logical precompute cost is recorded separately in logical_wall_charge.
        return self.budget_s - (time.perf_counter() - self.t0)

    def deadline(self) -> float:
        return time.perf_counter() + max(0.05, self.rem())


# ---------------------------------------------------------------------------
# Pipeline 3: H_murm_topo_sched (logical MURM x routing/layout portfolio)
# ---------------------------------------------------------------------------
def optimize_h_murm_topo_sched(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    extra_layouts: tuple[str, ...] = ("trivial",),
    run_tzap_o3: bool = True,
    use_lookahead: bool = True,
    logical_cache: Any = None,
) -> OptResult:
    """tzap O3/O1 logical branches and layout/routing variants over an L3 anchor."""
    clock = _BudgetClock(budget_s, logical_cache is not None)
    t0 = clock.t0
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)
    meta: dict[str, Any] = {"kernel": km, "logical": {}}

    # Protected anchor: plain Qiskit L3 on all fixed seeds first
    _, l3_n, _ = _route_over_seeds(qc_k, topo, seeds, sel, "orig_L3", clock.deadline(), min_seeds=len(seeds), reserve_s=0.0)
    l3_anchor_twoq = int(sel.best["twoq_native"]) if sel.best is not None else None
    per_seed_est = max(0.05, (time.perf_counter() - t0) / max(1, l3_n))
    meta["l3_anchor_twoq"] = l3_anchor_twoq

    # Strongest scout branch: tzap O3 (MURM) logical pre-opt
    t_o3 = None
    if run_tzap_o3 and clock.rem() > per_seed_est * 2 + 1.5:
        t_o3, c_o3 = _cached_logical(qc_k, "tzap_O3", min(15.0, max(2.0, clock.rem() * 0.35)), logical_cache)
        clock.add_charge(c_o3)
        meta["logical"]["tzap_O3"] = {"ok": t_o3.ok, "status": t_o3.status, "wall_s": t_o3.wall_s, "twoq": t_o3.twoq_after, "cx": t_o3.cx_after}
        if t_o3.ok and t_o3.qc is not None and clock.rem() > per_seed_est:
            _, _, sr3 = _route_over_seeds(
                t_o3.qc, topo, seeds, sel, "tzap_O3_L3", clock.deadline(),
                min_seeds=min(2, len(seeds)), reserve_s=0.5,
            )
            meta["logical"]["tzap_O3"]["seeds_run"] = len(sr3)
            # Lookahead routing variant on MURM O3 branch if budget allows
            if use_lookahead and clock.rem() > per_seed_est * 2 + 0.5:
                _, _, srl = _route_over_seeds(
                    t_o3.qc, topo, seeds, sel, "tzap_O3_lookahead", clock.deadline(),
                    routing_method="lookahead", min_seeds=1, reserve_s=0.5,
                )
                meta["logical"]["tzap_O3"]["lookahead_seeds"] = len(srl)

    # Cheap tzap O1 phase-folding branch
    if clock.rem() > per_seed_est + 0.5:
        t_o1, c_o1 = _cached_logical(qc_k, "tzap_O1", min(5.0, max(1.0, clock.rem() * 0.2)), logical_cache)
        clock.add_charge(c_o1)
        meta["logical"]["tzap_O1"] = {"ok": t_o1.ok, "status": t_o1.status, "wall_s": t_o1.wall_s, "twoq": t_o1.twoq_after, "cx": t_o1.cx_after}
        if t_o1.ok and t_o1.qc is not None:
            _, _, sr1 = _route_over_seeds(t_o1.qc, topo, seeds, sel, "tzap_O1_L3", clock.deadline(), min_seeds=1, reserve_s=0.5)
            meta["logical"]["tzap_O1"]["seeds_run"] = len(sr1)

    # Secondary layout methods on MURM O3 logical circuit while budget allows
    q_o3 = t_o3.qc if (t_o3 is not None and t_o3.ok) else None
    for lmeth in extra_layouts:
        if clock.rem() < per_seed_est + 0.5:
            break
        for bname, qlog in (("orig", qc_k), ("tzap_O3", q_o3)):
            if qlog is None or clock.rem() < per_seed_est * 0.5:
                continue
            _, _, srl = _route_over_seeds(
                qlog, topo, seeds, sel, f"{bname}_{lmeth}", clock.deadline(),
                layout_method=lmeth, min_seeds=1, reserve_s=0.5,
            )
            meta.setdefault("extra_layout_seeds", {})[f"{bname}_{lmeth}"] = len(srl)

    if sel.best is not None and clock.rem() > 0.4:
        b = sel.best
        sel.consider(twoq_kak_cleanup(b["qc_phys"], topo), "kak_polish", ip=b["ip"], fp=b["fp"])

    meta["logical_wall_charge"] = clock.charge if clock.cached_mode else 0.0
    return sel.build_result("H_murm_topo_sched", t0, meta)


# ---------------------------------------------------------------------------
# Pipeline 4: H_full_orchestra
# ---------------------------------------------------------------------------
def optimize_h_full_orchestra(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    use_bqskit: bool = True,
    use_fpo: bool = True,
    use_tzap: bool = True,
    use_pzx: bool = True,
    use_kak: bool = True,
    bq_max_blocks: int = 5,
    bq_min_twoq: int = 5,
    bq_max_layer: int = 6,
    bq_timeout: float = 8.0,
    logical_cache: Any = None,
) -> OptResult:
    """Full portfolio: fixed-seed L3 + tzap O3/O1 + FPO + PyZX + KAK (+ optional BQSKit).

    On the Arm A holdout, ``use_bqskit=False`` (reported as
    ``H_full_orchestra_no_bqskit``) beat plain L3 and FPO on paired W/T/L but tied
    the per-instance best-of-portfolio oracle. Default behavior is unchanged.
    """
    clock = _BudgetClock(budget_s, logical_cache is not None)
    t0 = clock.t0
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)
    meta: dict[str, Any] = {"kernel": km, "stages": {}}

    # Stage A: protected anchor Qiskit L3 on ALL fixed seeds
    _, l3_n, _ = _route_over_seeds(qc_k, topo, seeds, sel, "L3_orig", clock.deadline(), min_seeds=len(seeds), reserve_s=0.0)
    l3_fixed_best = int(sel.best["twoq_native"]) if sel.best is not None else None
    per_seed_est = max(0.05, (time.perf_counter() - t0) / max(1, l3_n))
    meta["stages"]["L3_orig"] = {"seeds_run": l3_n, "best_twoq": l3_fixed_best}
    meta["l3_fixed_seeds_anchor_twoq"] = l3_fixed_best

    # Stage B: tzap O3 (MURM) logical branch — strongest scout branch
    if use_tzap and clock.rem() > per_seed_est * 2 + 2.0:
        r_o3, c_o3 = _cached_logical(qc_k, "tzap_O3", min(12.0, max(2.0, clock.rem() * 0.3)), logical_cache)
        clock.add_charge(c_o3)
        meta["stages"]["tzap_O3"] = {"ok": r_o3.ok, "status": r_o3.status, "wall_s": r_o3.wall_s, "twoq": r_o3.twoq_after, "cx": r_o3.cx_after}
        if r_o3.ok and r_o3.qc is not None:
            _, _, sro = _route_over_seeds(
                r_o3.qc, topo, seeds, sel, "L3_tzap_O3", clock.deadline(),
                min_seeds=min(3, len(seeds)), reserve_s=0.5,
            )
            meta["stages"]["tzap_O3"]["seeds_run"] = len(sro)

    # Stage C: FPO branch (peephole + 2/3q resynthesis)
    if use_fpo and clock.rem() > max(4.0, per_seed_est * 2 + 2.0):
        if logical_cache is not None:
            r_fpo = logical_cache.get(qc_k, ("FPO",), fpo_timeout=25.0)["FPO"]
            clock.add_charge(r_fpo.wall_s)
        else:
            r_fpo = fpo_logical(qc_k, timeout_s=min(25.0, max(5.0, clock.rem() * 0.4)))
        meta["stages"]["fpo"] = {"ok": r_fpo.ok, "status": r_fpo.status, "wall_s": r_fpo.wall_s, "twoq": r_fpo.twoq_after}
        if r_fpo.ok and r_fpo.qc is not None and clock.rem() > per_seed_est:
            _, _, srf = _route_over_seeds(r_fpo.qc, topo, seeds, sel, "L3_fpo", clock.deadline(), reserve_s=0.5)
            meta["stages"]["fpo"]["seeds_run"] = len(srf)

    # Stage D: cheap tzap O1 and PyZX branches if budget remains
    if use_tzap and clock.rem() > per_seed_est + 0.5:
        r_o1, c_o1 = _cached_logical(qc_k, "tzap_O1", min(4.0, max(1.0, clock.rem() * 0.2)), logical_cache)
        clock.add_charge(c_o1)
        meta["stages"]["tzap_O1"] = {"ok": r_o1.ok, "status": r_o1.status, "wall_s": r_o1.wall_s, "twoq": r_o1.twoq_after}
        if r_o1.ok and r_o1.qc is not None:
            _, _, sr1 = _route_over_seeds(r_o1.qc, topo, seeds, sel, "L3_tzap_O1", clock.deadline(), reserve_s=0.4)
            meta["stages"]["tzap_O1"]["seeds_run"] = len(sr1)

    if use_pzx and clock.rem() > per_seed_est * 2 + 0.5:
        r_pz, c_pz = _cached_logical(qc_k, "pzx", min(8.0, max(1.0, clock.rem() * 0.25)), logical_cache)
        clock.add_charge(c_pz)
        meta["stages"]["pyzx"] = {"ok": r_pz.ok, "status": r_pz.status, "wall_s": r_pz.wall_s, "twoq": r_pz.twoq_after}
        if r_pz.ok and r_pz.qc is not None:
            _, _, srp = _route_over_seeds(r_pz.qc, topo, seeds, sel, "L3_pyzx", clock.deadline(), reserve_s=0.4)
            meta["stages"]["pyzx"]["seeds_run"] = len(srp)

    # Stage E: local 2q KAK polish and bounded topology-aware BQSKit 3q polish
    if use_kak and sel.best is not None and clock.rem() > 0.5:
        b = sel.best
        sel.consider(twoq_kak_cleanup(b["qc_phys"], topo), "orchestra_kak", ip=b["ip"], fp=b["fp"])

    bq_pairs = []
    if use_bqskit and sel.best is not None and clock.rem() > 1.2:
        rem_bq = min(clock.rem() - 0.5, max(1.0, min(budget_s * 0.2, 4.0)))
        b = sel.best
        target_phys = b["qc_phys"]
        input_twoq = native_twoq_count(target_phys)
        polished, bstats = polish_with_bqskit_3q(
            target_phys,
            topo,
            budget_s=rem_bq,
            max_blocks=min(bq_max_blocks, 2),
            min_twoq=bq_min_twoq,
            max_layer=min(bq_max_layer, 5),
            per_block_timeout_s=min(bq_timeout, 2.5),
        )
        raw_twoq = native_twoq_count(polished)
        verified_gain = False
        if raw_twoq < input_twoq:
            verified_gain = sel.consider(polished, "orchestra_bqskit", ip=b["ip"], fp=b["fp"])
        bq_pairs.append({"input_twoq": input_twoq, "raw_output_twoq": raw_twoq, "verified_accepted": verified_gain, "stats": bstats})
    meta["bq_pairs"] = bq_pairs
    meta["orchestra_gain_vs_l3_fixed_seeds"] = int((l3_fixed_best or 0) - sel.best["twoq_native"]) if sel.best is not None and l3_fixed_best is not None else 0
    meta["logical_wall_charge"] = clock.charge
    return sel.build_result("H_full_orchestra" if use_bqskit else "H_full_orchestra_no_bqskit", t0, meta)


PIPELINE_REGISTRY = {
    "H_pzx_fpo": optimize_h_pzx_fpo,
    "H_bqskit_topo": optimize_h_bqskit_topo,
    "H_murm_topo_sched": optimize_h_murm_topo_sched,
    "H_full_orchestra": optimize_h_full_orchestra,
}


def optimize_circuit(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    pipeline: str = "H_full_orchestra",
    **kwargs: Any,
) -> OptResult:
    """Unified pipeline entry point (default ``H_full_orchestra``, called by CLI ``hybrid``)."""
    if pipeline not in PIPELINE_REGISTRY:
        raise ValueError(f"Unknown pipeline {pipeline!r}; choose from {sorted(PIPELINE_REGISTRY)}")
    fn = PIPELINE_REGISTRY[pipeline]
    return fn(qc, backend_or_coupling, budget_s=budget_s, seed=seed, **kwargs)
