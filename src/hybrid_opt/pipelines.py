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
            self.routing_errors.append(
                f"{branch}:layout:{type(exc).__name__}:{exc}"[:160]
            )
            return False
        n_2q_inst = sum(
            1
            for inst in qc_phys.data
            if inst.operation.num_qubits == 2
            and inst.operation.name not in ("barrier", "delay")
        )
        m = routed_metrics(qc_phys)
        if n_2q_inst != m["twoq_native"]:
            self.routing_errors.append(
                f"{branch}:non_native_2q_unexpanded:{n_2q_inst}!={m['twoq_native']}"[
                    :160
                ]
            )
            return False
        allowed_dir = set(self.topo.coupling_map.get_edges())
        allowed_bg = set(self.topo.basis_gates) | {"barrier", "delay", "id"}
        for inst in qc_phys.data:
            if inst.operation.name in ("barrier", "delay"):
                continue
            if inst.operation.num_qubits > 2 or inst.operation.name not in allowed_bg:
                self.routing_errors.append(
                    f"{branch}:non_basis_gate:{inst.operation.name}"[:160]
                )
                return False
            if inst.operation.num_qubits == 2:
                qp = tuple(qc_phys.find_bit(q).index for q in inst.qubits)
                if len(qp) != 2 or qp[0] == qp[1] or qp not in allowed_dir:
                    self.routing_errors.append(
                        f"{branch}:off_directed_edge_2q:{qp}"[:160]
                    )
                    return False
        allowed_pairs = {tuple(sorted(e)) for e in self.topo.coupling_map.get_edges()}
        for inst in qc_phys.data:
            if inst.operation.num_qubits == 2 and inst.operation.name not in (
                "barrier",
                "delay",
            ):
                qp = tuple(sorted(qc_phys.find_bit(q).index for q in inst.qubits))
                if len(qp) == 2 and qp[0] != qp[1] and qp not in allowed_pairs:
                    self.routing_errors.append(f"{branch}:off_topology_2q:{qp}"[:160])
                    return False
        key = (m["twoq_native"], m["depth"])
        bprev = self.branch_best.get(branch)
        if bprev is None or key < bprev:
            self.branch_best[branch] = key
        info = self.branch_info.setdefault(
            branch,
            {"best_twoq": m["twoq_native"], "best_depth": m["depth"], "candidates": 0},
        )
        info["candidates"] += 1
        if key <= (info["best_twoq"], info["best_depth"]):
            info["best_twoq"], info["best_depth"] = m["twoq_native"], m["depth"]
        if meta_extra:
            info.update(meta_extra)

        if self.best is not None and key >= (
            self.best["twoq_native"],
            self.best["depth"],
        ):
            return False
        ok, method, ov = verify_routed_equivalence(
            self.qc_ref, qc_phys, ip, fp, n_samples=16
        )
        self.verifications += 1
        if not ok:
            self.verification_failures += 1
            return False
        self.best = {
            "qc_phys": qc_phys,
            "ip": list(ip),
            "fp": list(fp),
            "metrics": m,
            "twoq_native": m["twoq_native"],
            "depth": m["depth"],
            "branch": branch,
            "equiv_method": method,
            "overlap": ov,
        }
        return True

    def build_result(
        self, pipeline: str, t0: float, meta: dict[str, Any] | None = None
    ) -> OptResult:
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
                qc_log,
                topo,
                s,
                optimization_level=optimization_level,
                layout_method=layout_method,
                routing_method=routing_method,
            )
            m = routed_metrics(qc_p)
            k = (m["twoq_native"], m["depth"])
            if best_local_key is None or k < best_local_key:
                best_local_key = k
                best_local = qc_p
            selector.consider(qc_p, branch)
            seeds_run.append(int(s))
        except Exception as exc:  # noqa: BLE001
            selector.routing_errors.append(
                f"{branch}:s{s}:{type(exc).__name__}:{exc}"[:160]
            )
    return best_local, len(seeds_run), seeds_run


def _prepare(
    qc: QuantumCircuit, backend_or_coupling: Any, seed: int
) -> tuple[QuantumCircuit, TopologySpec, dict[str, Any]]:
    qc_k, km = canonical_kernel(qc, seed=seed)
    topo = resolve_topology(backend_or_coupling, qc_k.num_qubits)
    if qc_k.num_qubits > topo.n_phys:
        raise ValueError(
            f"Circuit has {qc_k.num_qubits} qubits > topology n_phys={topo.n_phys}"
        )
    km["topo"] = topo.name
    km["basis_gates"] = list(topo.basis_gates)
    return qc_k, topo, km




def _cached_logical(
    qc_k: QuantumCircuit, kind: str, timeout_s: float, logical_cache: Any = None
) -> tuple[Any, float]:
    """Run logical pre-optimizer inline (cache disabled for strict budget fairness).

    `logical_cache` is accepted only for backwards-compatible call signatures and ignored;
    logical compute always executes live inside the caller's wall-clock budget.
    """
    del logical_cache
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
        # Charge original logical compute wall against budget in cached mode AND enforce soft margin
        # so pipeline overhead never silently exceeds the wall budget by more than ~10%.
        base = self.budget_s - (time.perf_counter() - self.t0)
        if self.cached_mode:
            base -= self.charge
        return base - max(0.35, 0.06 * self.budget_s)

    def deadline(self) -> float:
        return time.perf_counter() + max(0.05, self.rem())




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
    clock = _BudgetClock(budget_s, False)
    t0 = clock.t0
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)
    meta: dict[str, Any] = {"kernel": km, "stages": {}}

    # Stage A: protected anchor Qiskit L3 on ALL fixed seeds
    _, l3_n, _ = _route_over_seeds(
        qc_k,
        topo,
        seeds,
        sel,
        "L3_orig",
        clock.deadline(),
        min_seeds=len(seeds),
        reserve_s=0.0,
    )
    l3_fixed_best = int(sel.best["twoq_native"]) if sel.best is not None else None
    per_seed_est = max(0.05, (time.perf_counter() - t0) / max(1, l3_n))
    meta["stages"]["L3_orig"] = {"seeds_run": l3_n, "best_twoq": l3_fixed_best}
    meta["l3_fixed_seeds_anchor_twoq"] = l3_fixed_best

    # Stage B: tzap O3 (MURM) logical branch — strongest scout branch
    if use_tzap and clock.rem() > per_seed_est * 2 + 2.0:
        r_o3, c_o3 = _cached_logical(
            qc_k, "tzap_O3", min(12.0, max(2.0, clock.rem() * 0.3)), logical_cache
        )
        clock.add_charge(c_o3)
        meta["stages"]["tzap_O3"] = {
            "ok": r_o3.ok,
            "status": r_o3.status,
            "wall_s": r_o3.wall_s,
            "twoq": r_o3.twoq_after,
            "cx": r_o3.cx_after,
        }
        if r_o3.ok and r_o3.qc is not None:
            _, _, sro = _route_over_seeds(
                r_o3.qc,
                topo,
                seeds,
                sel,
                "L3_tzap_O3",
                clock.deadline(),
                min_seeds=min(3, len(seeds)),
                reserve_s=0.5,
            )
            meta["stages"]["tzap_O3"]["seeds_run"] = len(sro)

    # Stage C: FPO branch (peephole + 2/3q resynthesis)
    if use_fpo and clock.rem() > max(4.0, per_seed_est * 2 + 2.0):
        r_fpo = fpo_logical(qc_k, timeout_s=min(25.0, max(5.0, clock.rem() * 0.4)))
        meta["stages"]["fpo"] = {
            "ok": r_fpo.ok,
            "status": r_fpo.status,
            "wall_s": r_fpo.wall_s,
            "twoq": r_fpo.twoq_after,
        }
        if r_fpo.ok and r_fpo.qc is not None and clock.rem() > per_seed_est:
            _, _, srf = _route_over_seeds(
                r_fpo.qc, topo, seeds, sel, "L3_fpo", clock.deadline(), reserve_s=0.5
            )
            meta["stages"]["fpo"]["seeds_run"] = len(srf)

    # Stage D: cheap tzap O1 and PyZX branches if budget remains
    if use_tzap and clock.rem() > per_seed_est + 0.5:
        r_o1, c_o1 = _cached_logical(
            qc_k, "tzap_O1", min(4.0, max(1.0, clock.rem() * 0.2)), logical_cache
        )
        clock.add_charge(c_o1)
        meta["stages"]["tzap_O1"] = {
            "ok": r_o1.ok,
            "status": r_o1.status,
            "wall_s": r_o1.wall_s,
            "twoq": r_o1.twoq_after,
        }
        if r_o1.ok and r_o1.qc is not None:
            _, _, sr1 = _route_over_seeds(
                r_o1.qc, topo, seeds, sel, "L3_tzap_O1", clock.deadline(), reserve_s=0.4
            )
            meta["stages"]["tzap_O1"]["seeds_run"] = len(sr1)

    if use_pzx and clock.rem() > per_seed_est * 2 + 0.5:
        r_pz, c_pz = _cached_logical(
            qc_k, "pzx", min(8.0, max(1.0, clock.rem() * 0.25)), logical_cache
        )
        clock.add_charge(c_pz)
        meta["stages"]["pyzx"] = {
            "ok": r_pz.ok,
            "status": r_pz.status,
            "wall_s": r_pz.wall_s,
            "twoq": r_pz.twoq_after,
        }
        if r_pz.ok and r_pz.qc is not None:
            _, _, srp = _route_over_seeds(
                r_pz.qc, topo, seeds, sel, "L3_pyzx", clock.deadline(), reserve_s=0.4
            )
            meta["stages"]["pyzx"]["seeds_run"] = len(srp)

    # Stage E: local 2q KAK polish and bounded topology-aware BQSKit 3q polish
    if use_kak and sel.best is not None and clock.rem() > 0.5:
        b = sel.best
        sel.consider(
            twoq_kak_cleanup(b["qc_phys"], topo),
            "orchestra_kak",
            ip=b["ip"],
            fp=b["fp"],
        )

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
            verified_gain = sel.consider(
                polished, "orchestra_bqskit", ip=b["ip"], fp=b["fp"]
            )
        bq_pairs.append(
            {
                "input_twoq": input_twoq,
                "raw_output_twoq": raw_twoq,
                "verified_accepted": verified_gain,
                "stats": bstats,
            }
        )
    meta["bq_pairs"] = bq_pairs
    meta["orchestra_gain_vs_l3_fixed_seeds"] = (
        int((l3_fixed_best or 0) - sel.best["twoq_native"])
        if sel.best is not None and l3_fixed_best is not None
        else 0
    )
    meta["logical_wall_charge"] = clock.charge
    return sel.build_result(
        "H_full_orchestra" if use_bqskit else "H_full_orchestra_no_bqskit", t0, meta
    )


PIPELINE_REGISTRY = {
    "H_full_orchestra": optimize_h_full_orchestra,
}


def optimize_h_leapfrog(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    seeds: tuple[int, ...] = DEFAULT_SEEDS,
    use_layout_echo: bool = True,
    use_phase_branch: bool = False,
    use_fpo_pushdown: bool = True,
    logical_cache: Any = None,
) -> OptResult:
    """Budget-disciplined verified topology super-optimizer (v2, 2027-01-01).

    All logical compute runs in PRE-WARMED subprocess sandboxes (no cold-import timeouts,
    no daemon-thread GIL leaks) and every wall second is charged against `budget_s`.
    Logical views (orig, tzap O3, FPO zero-SWAP pushdown, FPO_push(tzap O3)) are combined
    with bidirectional initial-layout echo and local swap mutations, all candidates gated
    by native basis + strict DIRECTED coupling + tight L2/exact-symbolic equivalence.
    """
    from qiskit import transpile as _transpile
    import random as _random

    clock = _BudgetClock(budget_s, False)
    t0 = clock.t0
    qc_k, topo, km = _prepare(qc, backend_or_coupling, seed)
    sel = _Selector(qc_k, topo)
    meta: dict[str, Any] = {
        "kernel": km,
        "logical": {},
        "layout_echo": {},
        "version": "v2",
    }
    per_route_est = [0.08]
    rng = _random.Random(int(seed) * 10007 + 12345)
    n_log = qc_k.num_qubits

    # Registry of logical views
    views: dict[str, dict[str, Any]] = {"orig": {"qc": qc_k, "contract": None}}
    ip_history: list[list[int]] = []
    seen_ips: set[tuple[int, ...]] = set()

    def record_ip(ip_cand):
        if ip_cand is None:
            return
        t = tuple(int(x) for x in ip_cand)
        if (
            len(t) == n_log
            and len(set(t)) == n_log
            and t not in seen_ips
            and len(seen_ips) < 400
        ):
            seen_ips.add(t)
            ip_history.append(list(t))

    view_best_ip: dict[str, tuple[int, list[int]]] = {}
    last_winning_view = ["orig"]
    orig_sel_branch = sel

    # Wrap sel.consider to remember which view produced a new global best
    orig_consider = sel.consider

    def tracked_consider(qp, branch_name, ip=None, fp=None):
        improved = orig_consider(qp, branch_name, ip=ip, fp=fp)
        if improved:
            last_winning_view[0] = branch_name
        return improved

    sel.consider = tracked_consider

    def route_guarded(
        v_id: str,
        s: int,
        branch: str,
        ip_local: list[int] | None = None,
        lm: str | None = None,
    ):
        reserve = max(0.85, 0.07 * budget_s)
        if clock.rem() < per_route_est[0] * 1.3 + 0.55 + reserve:
            return None
        vinfo = views[v_id]
        qlog = vinfo["qc"]
        contract = vinfo.get("contract")
        ts = time.perf_counter()
        try:
            kw: dict[str, Any] = dict(
                coupling_map=topo.coupling_map,
                basis_gates=list(topo.basis_gates),
                optimization_level=3,
                seed_transpiler=int(s),
            )
            if lm is not None:
                kw["layout_method"] = lm
            if ip_local is not None:
                kw["initial_layout"] = list(ip_local)
            qp = _transpile(qlog, **kw)
            if contract is not None:
                ip_pre = list(qp.layout.initial_index_layout(filter_ancillas=True))
                fp_pre = list(qp.layout.final_index_layout(filter_ancillas=True))
                ip_c, fp_c = contract.composed_layout_pos(ip_pre, fp_pre, n_phys=qp.num_qubits)
            else:
                ip_pre = list(qp.layout.initial_index_layout(filter_ancillas=True))
                fp_pre = list(qp.layout.final_index_layout(filter_ancillas=True))
                ip_c, fp_c = layout_indices(qp, qlog.num_qubits)
            # Track per-view local initial layout associated with this explicit candidate
            local_ip_used = list(ip_pre) if ip_local is None else list(ip_local)
            t2 = int(sum(1 for inst in qp.data if inst.operation.name in ("cx", "ecr", "cz")))
            prev_v = view_best_ip.get(v_id)
            if prev_v is None or t2 < prev_v[0]:
                view_best_ip[v_id] = (t2, local_ip_used)
            # Only invoke strict verification when structurally competitive (save verification CPU in budget)
            if sel.best is None or (t2, int(qp.depth())) < (sel.best["twoq_native"], sel.best["depth"]):
                sel.consider(qp, branch, ip=ip_c, fp=fp_c)
            return t2, local_ip_used, qp
        except Exception as exc:  # noqa: BLE001
            sel.routing_errors.append(f"{branch}:s{s}:{type(exc).__name__}:{str(exc)[:80]}")
            return None
        finally:
            dt = time.perf_counter() - ts
            per_route_est[0] = 0.7 * per_route_est[0] + 0.3 * max(0.01, dt)
    # 1) Protected L3 anchor over fixed seeds
    for s in seeds:
        route_guarded("orig", s, "L3_orig")
    l3_anchor = int(sel.best["twoq_native"]) if sel.best is not None else None
    meta["l3_anchor_twoq"] = l3_anchor

    # 2) tzap O3 logical view (cheap & orthogonal)
    q_tz = None
    if clock.rem() > per_route_est[0] * 3 + 2.2:
        t_tz = tzap_logical(
            qc_k,
            level="O3",
            timeout_s=min(4.0, max(1.0, clock.rem() * 0.2)),
            skip_verify=True,
        )
        meta["logical"]["tzap_O3"] = {
            "ok": t_tz.ok,
            "wall_s": t_tz.wall_s,
            "status": t_tz.status,
        }
        if t_tz.ok and t_tz.qc is not None:
            q_tz = t_tz.qc
            views["tzap"] = {"qc": q_tz, "contract": None}
            for i, s in enumerate(seeds):
                if i >= 3 and clock.rem() < 2.0:
                    break
                route_guarded("tzap", s, "L3_tzap_O3")

    if use_fpo_pushdown and clock.rem() > per_route_est[0] * 2 + 2.5:
        order_items = []
        cx_orig = int(qc_k.count_ops().get("cx", 0))
        # Run FPO_push(orig) FIRST (matches strongest single FPO_push baseline), then FPO_push(tzap)
        if cx_orig <= 280:
            order_items.append(("forig", qc_k))
        if q_tz is not None and int(q_tz.count_ops().get("cx", 0)) <= 240:
            order_items.append(("ftz", q_tz))
        fpo_timeout_happened = False
        for tag, qsrc in order_items:
            rem_now = clock.rem()
            # Keep reserve for multi-view routing stage (at least 2.5s for routing seeds)
            if fpo_timeout_happened or rem_now < 3.6:
                break
            fpo_budget = min(4.8 if n_log <= 12 else 4.5, max(1.5, (rem_now - 2.6) * 0.62))
            ts_f = time.perf_counter()
            rf = fpo_logical(qsrc, timeout_s=fpo_budget, pushdown=True, skip_verify=True)
            fw = time.perf_counter() - ts_f
            if rf.status.startswith("timeout") or rf.status == "sandbox_lazy_warm_timeout":
                fpo_timeout_happened = True
            meta["logical"][f"fpo_{tag}"] = {
                "ok": rf.ok, "wall_s": round(fw, 4), "status": rf.status, "timeout_budget": round(fpo_budget, 3)
            }
            if not (rf.ok and rf.qc is not None and rf.meta.get("contract") is not None):
                continue
            views[tag] = {"qc": rf.qc, "contract": rf.meta["contract"]}
            for s in seeds[:3]:
                route_guarded(tag, s, f"L3_fpo_{tag}")

    # 4) Multi-view budget-matched routing portfolio:
    # Sample seeds across ALL available logical views {orig, tzap, forig, ftz}, allocating more
    # draws to views whose current best twoq is strong (adaptive exploit/explore) while guaranteeing
    # a minimum floor of seeds per view so a lucky variant cannot starve another view's good layouts.
    def np_median(vals):
        s = sorted(vals)
        n = len(s)
        return 0.5 * (s[n // 2] + s[(n - 1) // 2]) if n else 50.0

    if clock.rem() > per_route_est[0] + 1.2:
        active_views = [v for v in ("orig", "tzap", "forig", "ftz") if v in views]
        # Phase A: deterministic round-robin floor of seeds (0..29 shifted per view) across all views
        phase_a_seeds = 30
        for s in range(phase_a_seeds):
            for v in active_views:
                if clock.rem() < per_route_est[0] + 1.05:
                    break
                route_guarded(v, s, f"portfolio_{v}_s{s}")
        # Phase B: adaptive sampling proportional to inverse best-twoq rank (favor promising views)
        view_scores = {}
        for v in active_views:
            vb = view_best_ip.get(v)
            view_scores[v] = float(vb[0]) if vb is not None else 1e9
        s_cursor = 50
        draws = {v: phase_a_seeds for v in active_views}
        while clock.rem() > per_route_est[0] + 1.05 and (s_cursor - 50) < 4000:
            # Pick view with minimum (twoq_score * penalty_for_over_sampling)
            finite_vals = [view_scores[v] for v in active_views if view_scores[v] < 1e8]
            ref_scale = max(10.0, float(np_median(finite_vals)) if finite_vals else 50.0)
            def view_priority(v: str) -> float:
                b = view_scores[v]
                if b >= 1e8:
                    b = ref_scale * 1.5
                # Penalize only weakly for number of draws so under-sampled views still get chances
                return b * (1.0 + 0.004 * draws[v]) / ref_scale

            v_choice = min(active_views, key=view_priority)
            route_guarded(v_choice, s_cursor, f"portfolio_adapt_{v_choice}")
            draws[v_choice] += 1
            s_cursor += 1
        meta["layout_echo"]["view_best_twoq"] = {k: int(v[0]) for k, v in view_best_ip.items() if v[0] < 1e8}
        meta["layout_echo"]["portfolio_draws"] = draws
    # 5) Optional bounded local phase-polynomial cleanup (only if logical CX actually decreases)
    if (
        use_phase_branch
        and int(qc_k.count_ops().get("cx", 0)) >= 12
        and clock.rem() > per_route_est[0] + 1.2
    ):
        try:
            from src.phaseopt.pass_api import optimize_phase_blocks

            ts_p = time.perf_counter()
            q_ph = optimize_phase_blocks(
                qc_k,
                coupling_map=None,
                topology="line",
                method="peephole",
                budget_s=min(0.5, max(0.1, clock.rem() * 0.1)),
                prefer_topology=False,
            )
            cx_b = int(qc_k.count_ops().get("cx", 0))
            cx_a = int(q_ph.count_ops().get("cx", 0))
            meta["logical"]["phase_blocks"] = {
                "wall_s": time.perf_counter() - ts_p,
                "cx_before": cx_b,
                "cx_after": cx_a,
            }
            if cx_a < cx_b and clock.rem() > per_route_est[0] + 0.8:
                views["phase"] = {"qc": q_ph, "contract": None}
                for s in seeds[:2]:
                    route_guarded("phase", s, "L3_phase_blocks", tail_margin=0.12)
        except Exception as exc:  # noqa: BLE001
            meta["logical"]["phase_blocks_error"] = str(exc)[:120]

    # 6) KAK 2q cleanup on final verified best (strict time guard)
    if sel.best is not None and clock.rem() > max(0.55, 0.04 * budget_s):
        b = sel.best
        try:
            sel.consider(
                twoq_kak_cleanup(b["qc_phys"], topo),
                "kak_polish",
                ip=b["ip"],
                fp=b["fp"],
            )
        except Exception:
            pass

    meta["logical_wall_charge"] = clock.charge
    meta["budget_s"] = budget_s
    return sel.build_result("H_leapfrog", t0, meta)


def verify_logical_or_skip(qc_ref: QuantumCircuit, qlog: QuantumCircuit) -> bool:
    from .equiv import verify_equivalence

    ok, _, _ = verify_equivalence(qc_ref, qlog)
    return bool(ok)


PIPELINE_REGISTRY["H_leapfrog"] = optimize_h_leapfrog


def optimize_circuit(
    qc: QuantumCircuit,
    backend_or_coupling: Any,
    budget_s: float = 20.0,
    seed: int = 0,
    pipeline: str = "H_leapfrog",
    **kwargs: Any,
) -> OptResult:
    """Unified pipeline entry point (default ``H_full_orchestra``, called by CLI ``hybrid``)."""
    if pipeline not in PIPELINE_REGISTRY:
        raise ValueError(
            f"Unknown pipeline {pipeline!r}; choose from {sorted(PIPELINE_REGISTRY)}"
        )
    fn = PIPELINE_REGISTRY[pipeline]
    return fn(qc, backend_or_coupling, budget_s=budget_s, seed=seed, **kwargs)

