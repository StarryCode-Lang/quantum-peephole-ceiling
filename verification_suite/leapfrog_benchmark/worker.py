"""Single-process worker for one (circuit, topology, method) pre-registered arm.

Usage: python -m verification_suite.leapfrog_benchmark.worker <job.json> <out.json>
Never uses disk route caches or precomputed logical caches.
"""

from __future__ import annotations

import os

for _v in (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[_v] = "1"

import base64
import json
import pickle
import random
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from qiskit import QuantumCircuit, transpile  # noqa: E402

from src.hybrid_opt.baselines import layout_indices  # noqa: E402
from src.hybrid_opt.bqskit_blocks import twoq_kak_cleanup  # noqa: E402
from src.hybrid_opt.equiv import verify_routed_equivalence  # noqa: E402
from src.hybrid_opt.logical import fpo_logical, tzap_logical  # noqa: E402
from src.hybrid_opt.pipelines import optimize_circuit  # noqa: E402

from .topology_defs import audit_native_directed, make_bench_topology  # noqa: E402


def route_l3(qlog: QuantumCircuit, topo, seed: int, lm: str | None = None):
    kw = dict(
        coupling_map=topo.coupling_map,
        basis_gates=list(topo.basis_gates),
        optimization_level=3,
        seed_transpiler=int(seed),
    )
    if lm is not None:
        kw["layout_method"] = lm
    return transpile(qlog, **kw)


def evaluate_candidate(qc_ref, qp, topo, fixed_ipfp=None):
    """Cheap structural screening before external audit (NO expensive SV verification inside budget loops except final)."""
    st = audit_native_directed(qp, topo)
    if not st["structural_ok"]:
        return None
    ip, fp = (
        fixed_ipfp if fixed_ipfp is not None else layout_indices(qp, qc_ref.num_qubits)
    )
    return {
        "circuit": qp,
        "twoq": st["twoq_native"],
        "depth": int(qp.depth()),
        "ip": [int(x) for x in ip],
        "fp": [int(x) for x in fp],
        "struct": st,
    }


def better(cand, best):
    if cand is None:
        return False
    if best is None:
        return True
    return (cand["twoq"], cand["depth"]) < (best["twoq"], best["depth"])


def run_fixed_l3_b5(qc_ref, topo, B):
    best = None
    for s in range(5):
        try:
            c = evaluate_candidate(qc_ref, route_l3(qc_ref, topo, s), topo)
            if better(c, best):
                best = c
        except Exception:
            pass
    return best, {"seeds_run": 5 if best is not None else 0}


def run_budget_seeds(qc_log, qc_ref, topo, B, lm_schedule=None, fixed_ipfp=None):
    t0 = time.perf_counter()
    best = None
    seeds_run = 0
    routes = 0
    lms = lm_schedule or [None]
    s_idx = 0
    while True:
        el = time.perf_counter() - t0
        if routes >= 1 and el >= B * 0.92:
            break
        lm = lms[routes % len(lms)]
        s = s_idx
        s_idx += 1
        ts = time.perf_counter()
        try:
            qp = route_l3(qc_log, topo, s, lm=lm)
            c = evaluate_candidate(qc_ref, qp, topo, fixed_ipfp=fixed_ipfp)
            if better(c, best):
                best = c
            seeds_run += 1
        except Exception:
            pass
        routes += 1
        dt_last = time.perf_counter() - ts
        if time.perf_counter() - t0 + max(0.15, 1.2 * dt_last) > B:
            break
        if time.perf_counter() - t0 >= B * 0.95 and routes >= 1:
            break
    return best, {"seeds_run": seeds_run, "routes_run": routes}


def run_method(method: str, qc_ref: QuantumCircuit, topo, B: float):
    t0 = time.perf_counter()
    extra = {}
    best = None
    contract_meta = None

    if method == "L3_b5":
        best, extra = run_fixed_l3_b5(qc_ref, topo, B)
    elif method == "L3_B":
        best, extra = run_budget_seeds(qc_ref, qc_ref, topo, B)
    elif method == "tzap_L3_B":
        ts_l = time.perf_counter()
        r = tzap_logical(qc_ref, level="O3", timeout_s=min(8.0, max(1.5, B * 0.35)))
        extra["logical_wall_s"] = time.perf_counter() - ts_l
        extra["logical_status"] = r.status
        if r.ok and r.qc is not None:
            rem_B = max(1.0, B - (time.perf_counter() - t0))
            best, binfo = run_budget_seeds(
                r.qc,
                qc_ref,
                topo,
                min(B, (time.perf_counter() - t0) + rem_B * 0.98)
                - (time.perf_counter() - t0),
            )
            extra.update(binfo)
        # Symmetric fallback within remaining budget: route logical variants (FPO orig & pushdown FPO qc)
        # so baseline ITT does not asymmetrically drop jobs merely due to pre-opt soft-timeout.
        if best is None:
            rem_fb = max(0.5, B - (time.perf_counter() - t0))
            for cand_log in ([r.qc] if r.ok and r.qc is not None else []) + (
                [qc_ref] if time.perf_counter() - t0 < B * 0.9 else []
            ):
                b2, _ = run_budget_seeds(cand_log, qc_ref, topo, rem_fb)
                if b2 is not None and (best is None or better(b2, best)):
                    best = b2
            extra["fallback_used"] = True
    elif method == "FPO_L3_B":
        r = fpo_logical(qc_ref, timeout_s=min(10.0, max(1.5, B * 0.45)), pushdown=False)
        extra["logical_wall_s"] = r.wall_s
        extra["logical_status"] = r.status
        if r.ok and r.qc is not None:
            rem = max(0.8, B - (time.perf_counter() - t0))
            best, binfo = run_budget_seeds(r.qc, qc_ref, topo, rem)
            extra.update(binfo)
        if best is None:
            rem_fb = max(0.5, B - (time.perf_counter() - t0))
            for cand_log in ([r.qc] if r.ok and r.qc is not None else []) + [qc_ref]:
                b2, _ = run_budget_seeds(cand_log, qc_ref, topo, rem_fb)
                if b2 is not None and (best is None or better(b2, best)):
                    best = b2
                if time.perf_counter() - t0 > B * 0.98:
                    break
            extra["fallback_used"] = True
    elif method == "FPO_push_L3_B":
        t_f = time.perf_counter()
        r = fpo_logical(qc_ref, timeout_s=min(10.0, max(1.5, B * 0.45)), pushdown=True)
        extra["logical_wall_s"] = time.perf_counter() - t_f
        extra["logical_status"] = r.status
        if r.ok and r.qc is not None and r.meta.get("contract") is not None:
            contract = r.meta["contract"]
            t_r = time.perf_counter()
            best = None
            nrun = 0
            for s in range(500):
                if (
                    nrun >= 1
                    and time.perf_counter() - t_r
                    > max(0.8, B - (time.perf_counter() - t0)) * 0.9
                ):
                    break
                try:
                    qp = route_l3(r.qc, topo, s)
                    ip_pre, fp_pre = layout_indices(qp, r.qc.num_qubits)
                    ip_c, fp_c = contract.composed_layout_pos(
                        ip_pre, fp_pre, n_phys=qp.num_qubits
                    )
                    c = evaluate_candidate(qc_ref, qp, topo, fixed_ipfp=(ip_c, fp_c))
                    if better(c, best):
                        best = c
                    nrun += 1
                except Exception as _e_r:
                    extra["last_route_error"] = (
                        f"{type(_e_r).__name__}:{str(_e_r)[:120]}"
                    )
                if time.perf_counter() - t0 >= B * 0.95 and nrun >= 1:
                    break
            extra["seeds_run"] = nrun
        if best is None:
            rem_fb = max(0.5, B - (time.perf_counter() - t0))
            for cand_log in ([r.qc] if r.ok and r.qc is not None else []) + [qc_ref]:
                b2, _ = run_budget_seeds(cand_log, qc_ref, topo, rem_fb)
                if b2 is not None and (best is None or better(b2, best)):
                    best = b2
                if time.perf_counter() - t0 > B * 0.98:
                    break
            extra["fallback_used"] = True
    elif method == "L3_multilayout_B":
        best, extra = run_budget_seeds(
            qc_ref, qc_ref, topo, B, lm_schedule=[None, "sabre", "dense", "trivial"]
        )
    elif method == "LegacyPortfolio_B":
        r = optimize_circuit(
            qc_ref,
            topo,
            budget_s=B * 0.92,
            seed=0,
            pipeline="H_full_orchestra",
            use_bqskit=False,
            logical_cache=None,
        )
        qp = r.circuit
        st = audit_native_directed(qp, topo)
        if st["structural_ok"]:
            best = {
                "circuit": qp,
                "twoq": st["twoq_native"],
                "depth": int(qp.depth()),
                "ip": list(r.initial_layout),
                "fp": list(r.final_layout),
                "struct": st,
            }
        extra["winning_branch"] = r.winning_branch
        extra["inner_twoq"] = int(r.twoq_native)
    elif method == "H_leapfrog":
        r = optimize_circuit(
            qc_ref,
            topo,
            budget_s=B,
            seed=0,
            pipeline="H_leapfrog",
            logical_cache=None,
        )
        qp = r.circuit
        st = audit_native_directed(qp, topo)
        if st["structural_ok"]:
            best = {
                "circuit": qp,
                "twoq": st["twoq_native"],
                "depth": int(qp.depth()),
                "ip": list(r.initial_layout),
                "fp": list(r.final_layout),
                "struct": st,
            }
        extra["winning_branch"] = r.winning_branch
        extra["inner_twoq"] = int(r.twoq_native)
        extra["branch_best"] = r.meta.get("branch_best", {})
    elif method == "BQSKit_standalone_opt1":
        # Run off-the-shelf bq_compile opt1 on topology MachineModel, then strict Target legalization
        from bqskit import compile as bq_compile
        from bqskit.compiler import MachineModel
        from bqskit.ext.qiskit import qiskit_to_bqskit, bqskit_to_qiskit
        from bqskit.ir.gates import CNOTGate, RZGate, SqrtXGate, XGate, CZGate
        from bqskit.qis.graph import CouplingGraph
        from qiskit.transpiler import Target, InstructionProperties
        from qiskit.circuit.library import (
            ECRGate,
            CZGate as QCZ,
            CXGate,
            RZGate as QRZ,
            SXGate,
            XGate as QX,
        )

        edges_dir = [(int(a), int(b)) for a, b in topo.coupling_map.get_edges()]
        cqg = CouplingGraph(edges_dir)
        mm2q = CZGate if "cz" in topo.basis_gates else CNOTGate()
        mm = MachineModel(
            topo.n_phys,
            coupling_graph=cqg,
            gate_set={mm2q, RZGate(), SqrtXGate(), XGate()},
        )
        q_in = transpile(
            qc_ref, basis_gates=list(topo.basis_gates), optimization_level=0
        )
        res = bq_compile(
            qiskit_to_bqskit(q_in),
            mm,
            optimization_level=1,
            max_synthesis_size=3,
            num_workers=1,
            num_blas_threads=1,
            with_mapping=True,
            seed=0,
        )
        out_bq, pi, pf = res[0], res[1], res[2]
        qq = bqskit_to_qiskit(out_bq)
        tgt = Target(num_qubits=topo.n_phys)
        dmap = {(int(a), int(b)): InstructionProperties() for a, b in edges_dir}
        cls2 = (
            ECRGate
            if "ecr" in topo.basis_gates
            else (QCZ if "cz" in topo.basis_gates else CXGate)
        )
        tgt.add_instruction(cls2(), dmap)
        tgt.add_instruction(
            QRZ(0.1), {(i,): InstructionProperties() for i in range(topo.n_phys)}
        )
        tgt.add_instruction(
            SXGate(), {(i,): InstructionProperties() for i in range(topo.n_phys)}
        )
        tgt.add_instruction(
            QX(), {(i,): InstructionProperties() for i in range(topo.n_phys)}
        )
        qt = transpile(qq, target=tgt, optimization_level=0)
        ip_l, fp_l = [int(x) for x in pi], [int(x) for x in pf]
        if (
            len(ip_l) == qc_ref.num_qubits
            and len(fp_l) == qc_ref.num_qubits
            and len(set(ip_l)) == qc_ref.num_qubits
            and len(set(fp_l)) == qc_ref.num_qubits
        ):
            best = evaluate_candidate(qc_ref, qt, topo, fixed_ipfp=(ip_l, fp_l))
    else:
        raise ValueError(f"unknown method {method}")

    opt_wall = time.perf_counter() - t0

    # KAK polish on fixed structural winners for external non-pipeline arms?
    # NO: keep external baselines unpolished by our KAK so pipeline KAK contribution is attributed fairly;
    # pipelines (LegacyPortfolio_B, H_leapfrog) do their own KAK internally.

    if best is None:
        return {
            "ok": False,
            "status": "no_structural_candidate",
            "opt_wall_s": round(opt_wall, 5),
            "total_job_wall_s": round(time.perf_counter() - t0, 5),
            "extra": extra,
        }

    # External audit verification AFTER optimization wall clock stops (same for all methods):
    # 12 diverse probes (basis + sparse superposition + Gaussian) with tight L2 residual <=1e-8,
    # then re-audited post-hoc by audit_outputs.py with independent seeds/checkers.
    t_v = time.perf_counter()
    ok, method_name, val = verify_routed_equivalence(
        qc_ref, best["circuit"], best["ip"], best["fp"], n_samples=12
    )
    audit_verify_wall = time.perf_counter() - t_v

    out_c = best["circuit"]
    # Persist output circuit for independent re-audit with a different seed
    circuit_b64 = base64.b64encode(
        pickle.dumps(out_c, protocol=pickle.HIGHEST_PROTOCOL)
    ).decode("ascii")

    return {
        "ok": bool(ok),
        "status": "ok" if ok else f"equiv_fail:{method_name}",
        "twoq_native": int(best["struct"]["twoq_native"]),
        "twoq_all": int(best["struct"]["twoq_all"]),
        "depth": int(best["depth"]),
        "ip": best["ip"],
        "fp": best["fp"],
        "structural_ok": bool(best["struct"]["structural_ok"]),
        "opt_wall_s": round(opt_wall, 5),
        "audit_verify_wall_s": round(audit_verify_wall, 5),
        "total_job_wall_s": round(time.perf_counter() - t0, 5),
        "equiv_method": method_name,
        "equiv_metric": float(val),
        "extra": extra,
        "circuit_b64": circuit_b64,
    }


def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    qc_ref = pickle.loads(base64.b64decode(job["qc_ref_b64"]))
    topo = make_bench_topology(job["topo"], qc_ref.num_qubits)
    # Disable disk route cache inside pipelines that call route_qiskit
    from src.hybrid_opt.baselines import set_route_cache_dir

    set_route_cache_dir(None)
    m = job["method"]
    prewarm_info = None
    if m in (
        "FPO_L3_B",
        "FPO_push_L3_B",
        "tzap_L3_B",
        "LegacyPortfolio_B",
        "H_leapfrog",
    ):
        # Symmetric pre-budget sandbox + pytket one-time internal init warm-up (0s budget charge for ALL arms
        # that use these logical backends; child sandboxes block on stdin with 0% CPU when idle).
        from src.hybrid_opt.logical import micro_warm_logical_sandbox

        prewarm_info = micro_warm_logical_sandbox()
    try:
        res = run_method(m, qc_ref, topo, float(job["budget_s"]))
    finally:
        from src.hybrid_opt.logical import close_logical_sandboxes

        close_logical_sandboxes()
    # Overwrite t0-based opt_wall_s by shifting by sandbox warm time so opt_wall_s is strictly post-warm:
    # (run_method computes its own local t0 AFTER returning from micro_warm, so opt_wall_s already excludes warm).
    if prewarm_info is not None:
        res.setdefault("extra", {})["prewarm_logical_wall_s"] = round(
            prewarm_info["wall_s"], 3
        )
    res["post_warm_dispatch_offset_s"] = round(0.0, 6)
    res.update(
        id=job["id"],
        topo=job["topo"],
        method=job["method"],
        budget_s=float(job["budget_s"]),
    )
    with open(sys.argv[2] + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f)
    os.replace(sys.argv[2] + ".tmp", sys.argv[2])
    print(
        json.dumps(
            {
                "id": job["id"],
                "topo": job["topo"],
                "method": job["method"],
                "ok": res["ok"],
                "twoq": res.get("twoq_native"),
                "opt_wall_s": res.get("opt_wall_s"),
                "status": res["status"],
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
