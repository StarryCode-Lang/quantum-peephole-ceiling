"""Independent end-to-end held-out benchmark for quantum circuit optimizers.

Protocol A (identical back-end compiler):
  Every front-end pass produces a LOGICAL circuit on original labels; then the exact
  same ``transpile(..., coupling_map=cm, basis_gates=basis_native, optimization_level=3)``
  is applied with identical seeds. Primary metric = native 2q count in the final circuit.

Protocol B (equal wall-clock budget, end-to-end pipelines):
  ``hybrid_opt`` runs with budget B; baselines get the SAME budget B (wall-clock on the
  same machine, single-thread BLAS) to run best-of-seeds Qiskit L3 / tzap+route combinations.

Every result is independently verified via layout-aligned equivalence. Non-equivalent
candidate outputs NEVER count as wins.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import os

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import argparse
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
TWOQ_NAMES = ("cx", "ecr", "cz")


def native_2q(qc) -> int:
    c = qc.count_ops()
    return int(sum(int(c.get(k, 0)) for k in TWOQ_NAMES))


def get_topology_info(topo: str, n_qubits: int):
    """Return (cm, basis_native, topo_key)."""
    from qiskit.transpiler import CouplingMap

    key = topo.lower()
    if key == "line":
        return CouplingMap.from_line(n_qubits), ["cx", "h", "x", "rz"], "line"
    if key == "grid":
        rows = max(2, int(math.sqrt(n_qubits)))
        cols = (n_qubits + rows - 1) // rows
        # Build exact connected n_qubits-node induced subgraph of rectangular grid.
        grid_nodes = [(r, c) for r in range(rows) for c in range(cols)]
        # Pick top-left connected BFS ball.
        import networkx as nx

        g = nx.Graph()
        for r, c in grid_nodes:
            if r + 1 < rows:
                g.add_edge((r, c), (r + 1, c))
            if c + 1 < cols:
                g.add_edge((r, c), (r, c + 1))
        bfs = list(nx.bfs_tree(g, source=(0, 0)).nodes())[:n_qubits]
        rel = {node: i for i, node in enumerate(bfs)}
        edges = [(rel[u], rel[v]) for u, v in g.edges() if u in rel and v in rel]
        return CouplingMap(edges), ["cx", "h", "x", "rz"], "grid"
    if key in ("ibm_heavy_hex", "ecr", "ibm"):
        from qiskit_ibm_runtime.fake_provider import FakeBrisbane

        import networkx as nx

        b = FakeBrisbane()
        cm_full = b.coupling_map
        g = nx.Graph()
        for u, v in cm_full.get_edges():
            g.add_edge(u, v)
        if n_qubits >= (cm_full.graph.num_nodes() if hasattr(cm_full.graph, "num_nodes") else 127):
            return cm_full, ["ecr", "sx", "rz", "x"], "ibm_heavy_hex_full"
        # Deterministic BFS from node 1 (Eagle degree-2/3 chain) - pick high-degree core node
        start = sorted(nx.degree(g), key=lambda kv: (-kv[1], kv[0]))[0][0]
        bfs = list(nx.bfs_tree(g, source=start).nodes())[:n_qubits]
        rel = {phys: i for i, phys in enumerate(bfs)}
        edges = [(rel[u], rel[v]) for u, v in cm_full.get_edges() if u in rel and v in rel]
        return CouplingMap(edges), ["ecr", "sx", "rz", "x"], "ibm_heavy_hex"
    raise ValueError(f"Unknown topology {topo}")


def make_heldout_circuits(count: int = 200, seed_offset: int = 900000) -> list[dict[str, Any]]:
    """Generate fresh held-out circuit specs (seeds disjoint from typical tuning seeds)."""
    import sys

    sys.path.insert(0, str(ROOT / "runs" / "vendor"))
    import mqt.bench.benchmarks as pkg  # noqa: F401
    import pkgutil, importlib

    import mqt.bench.benchmarks as bpkg

    for m in pkgutil.iter_modules(bpkg.__path__):
        if not m.name.startswith("_"):
            try:
                importlib.import_module(f"{bpkg.__name__}.{m.name}")
            except Exception:
                pass
    from mqt.bench.benchmarks._registry import registered_benchmarks

    reg = registered_benchmarks()
    # Families well-suited to unitary optimization with diverse structure.
    families = [
        ("qaoa", [6, 8, 10, 12, 16, 20, 24, 32]),
        ("qft", [6, 8, 10, 12, 16, 20, 24, 32]),
        ("grover", [6, 8, 10, 12, 16, 20]),
        ("qpeexact", [6, 8, 10, 12, 16, 20]),
        ("qpeinexact", [6, 8, 10, 12, 16, 20]),
        ("bv", [8, 12, 16, 20, 24, 32]),
        ("graphstate", [6, 10, 14, 18, 24]),
        ("vqe_su2", [6, 8, 10, 12, 16, 20]),
        ("vqe_real_amp", [6, 8, 10, 12, 16, 20]),
        ("vqe_two_local", [6, 8, 10, 12, 16, 20]),
        ("randomcircuit", [8, 10, 12, 16, 20, 24]),
        ("wstate", [6, 10, 14, 20]),
        ("draper_qft_adder", [8, 12, 16, 20]),
        ("rg_qft_multiplier", [8, 12, 16, 20]),
        ("qwalk", [6, 8, 10, 12, 16]),
        ("iqpe", [8, 10, 12, 16, 20]),
        ("ae", [8, 10, 12, 16]),
        ("qnn", [6, 8, 10, 12, 16]),
    ]
    specs = []
    idx = 0
    for fam, widths in families:
        if fam not in reg:
            continue
        for w in widths:
            for rep in range(2):
                if len(specs) >= count:
                    break
                specs.append({
                    "bench_id": f"HO_{idx:04d}",
                    "source": "mqtbench_heldout",
                    "family": fam,
                    "size_param": w,
                    "rep": rep,
                    "seed": seed_offset + idx * 17,
                })
                idx += 1
            if len(specs) >= count:
                break
        if len(specs) >= count:
            break
    # Also add PNNL QASMBench circuits for external QASM diversity (not vendor generated).
    qasm_files = sorted((ROOT / "runs" / "corpus_raw" / "qasmbench").rglob("*.qasm"))
    extra = []
    for i, qp in enumerate(qasm_files[::3]):
        if len(specs) + len(extra) >= count:
            break
        rel = str(qp.resolve())
        extra.append({
            "bench_id": f"QHO_{i:04d}",
            "source": "qasmbench_pnnl",
            "family": qp.parent.name,
            "qasm_path": rel,
            "seed": seed_offset + 5000 + i,
        })
    return specs[:count]


def build_circuit_from_spec(spec: dict[str, Any]):
    """Return pure-unitary logical circuit with canonical single register 'q'."""
    import random

    from qiskit import QuantumCircuit, qasm2, transpile

    if spec["source"] == "mqtbench_heldout":
        import sys

        vendor = str(ROOT / "runs" / "vendor")
        if vendor not in sys.path:
            sys.path.insert(0, vendor)
        import pkgutil, importlib
        import mqt.bench.benchmarks as bpkg

        for m in pkgutil.iter_modules(bpkg.__path__):
            if not m.name.startswith("_"):
                try:
                    importlib.import_module(f"{bpkg.__name__}.{m.name}")
                except Exception:
                    pass
        from mqt.bench.benchmarks._registry import registered_benchmarks
        import inspect

        factory = registered_benchmarks()[spec["family"]].factory
        sig = inspect.signature(factory)
        params = {}
        if "num_qubits" in sig.parameters:
            params["num_qubits"] = spec["size_param"]
        elif "circuit_size" in sig.parameters:
            # Shor circuit_size constraint: pass multiple of 4 or safe integer.
            params["circuit_size"] = max(4, (spec["size_param"] // 4) * 4)
        if "seed" in sig.parameters:
            params["seed"] = spec["seed"]
        qc = factory(**params)
    else:
        # Use robust corpus QASM loader with custom instruction support.
        from src.benchmarks.corpus import load_qasm_file

        qc = load_qasm_file(spec["qasm_path"])

    # Strip final measurements and classical registers; bind symbolic parameters.
    qc_core = qc.copy()
    if any(inst.operation.name == "measure" for inst in qc_core.data):
        qc_core.remove_final_measurements()
    if any(inst.operation.name == "measure" for inst in qc_core.data):
        raise ValueError("contains non-terminal measurement")
    if any(inst.operation.name in ("if_else", "for_loop", "while_loop", "switch_case") for inst in qc_core.data):
        raise ValueError("contains control flow")
    # Remove classical registers completely by rebuilding on pure QuantumCircuit with n qubits.
    n = qc_core.num_qubits
    clean = QuantumCircuit(n, name=qc_core.name or spec["bench_id"])
    pos_of = {qc_core.find_bit(q).index: i for i, q in enumerate(qc_core.qubits)}
    for inst in qc_core.data:
        nm = inst.operation.name
        if nm in ("barrier", "measure", "reset", "delay"):
            continue
        clean.append(inst.operation, [pos_of[qc_core.find_bit(q).index] for q in inst.qubits], [])
    # Bind parameters deterministically.
    if clean.parameters:
        rng = random.Random(spec["seed"])
        pmap = {p: rng.uniform(-math.pi, math.pi) for p in clean.parameters}
        clean = clean.assign_parameters(pmap)
    # Transpile to canonical basis with optimization_level=0 to unfold custom instructions.
    basis = ["cx", "h", "x", "rz", "s", "t", "sdg", "tdg", "cz"]
    clean = transpile(clean, basis_gates=basis, optimization_level=0)
    return clean


def run_in_daemon_with_timeout(fn, timeout_s: float):
    """Run fn in a daemon thread with timeout; returns (value, timed_out_flag)."""
    import threading

    box: dict[str, Any] = {}

    def target():
        try:
            box["val"] = fn()
        except Exception as exc:  # noqa: BLE001
            box["err"] = f"{type(exc).__name__}: {str(exc)[:160]}"

    th = threading.Thread(target=target, daemon=True)
    th.start()
    th.join(timeout_s)
    if th.is_alive():
        return None, True
    if "err" in box:
        raise RuntimeError(box["err"])
    return box.get("val"), False


def front_end_logical(name: str, qc, cm, seed: int, timeout_s: float = 25.0):
    """Produce logical circuit on original qubit labels; raise on failure or non-equivalence."""
    from qiskit import transpile

    if name == "orig":
        return qc.copy()
    if name == "tzap_o3":
        import tzap.qiskit

        def go():
            pre = transpile(qc, basis_gates=["h", "x", "rz", "cx", "s", "t", "sdg", "tdg", "cz", "p"], optimization_level=0)
            return tzap.qiskit.optimize(pre, level="O3")

        res, to = run_in_daemon_with_timeout(go, timeout_s)
        if to or res is None:
            raise TimeoutError("tzap_o3 timeout")
        cand = res
        # Ensure pure logical labels (no TranspileLayout or identity on logical labels).
        if hasattr(cand, "layout") and cand.layout is not None:
            # tzap.qiskit rebuilds on dag.qubits without layout; guard anyway
            cand.layout = None
        return cand
    if name == "pytket_fpo":
        from pytket import passes as tkpasses
        from src.wire_contract import SafeTketPass

        dag_pass = SafeTketPass(lambda: tkpasses.FullPeepholeOptimise())
        tqc = transpile(qc, basis_gates=["cx", "h", "x", "rz"], optimization_level=0)
        # Run SafeTketPass via PassManager
        from qiskit.transpiler import PassManager

        pm = PassManager([dag_pass])
        out = pm.run(tqc)
        out.layout = None
        return out
    if name == "phase_topo":
        from src.phaseopt.pass_api import optimize_phase_blocks

        out = optimize_phase_blocks(qc, coupling_map=cm, method="auto", seed=seed, budget_s=20.0)
        return out
    if name == "phase_topo_logical":
        from src.phaseopt.pass_api import optimize_phase_blocks

        out = optimize_phase_blocks(qc, method="auto", seed=seed, budget_s=20.0)
        return out
    raise ValueError(f"unknown front end {name}")


def verify_cand_logical(orig, cand, max_n_dense: int = 10):
    """Independent logical equivalence verification (label-aligned for n<=10; phase poly for larger)."""
    from src.cli import verify_pair

    r = verify_pair(orig, cand, max_unitary_qubits=max_n_dense)
    if r.get("equivalent") is not None:
        return bool(r["equivalent"]), r.get("method", "verify_pair"), r.get("overlap")
    try:
        from verification_suite.independent_equiv import exact_equivalent

        pr = exact_equivalent(orig, cand)
        if pr.get("supported") and pr.get("equivalent") is not None:
            return bool(pr["equivalent"]), "phase_poly_symbolic", None
    except Exception:
        pass
        # Aer statevector check on random complex initial states for moderate n<=20.
    try:
        from qiskit_aer import AerSimulator
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Statevector

        n = orig.num_qubits
        if n > 20:
            return False, "skipped_dense_statevector_n_gt_20", None
        sim = AerSimulator(method="statevector", max_parallel_threads=1)
        rng = np.random.default_rng(123)
        for _ in range(3):
            vec = (rng.standard_normal(1 << n) + 1j * rng.standard_normal(1 << n)).astype(np.complex128)
            vec /= np.linalg.norm(vec)
            qa = QuantumCircuit(n)
            qb = QuantumCircuit(n)
            qa.initialize(Statevector(vec), range(n))
            qb.initialize(Statevector(vec), range(n))
            qa.compose(orig, inplace=True)
            qb.compose(cand, inplace=True)
            qa.save_statevector()
            qb.save_statevector()
            sa = sim.run(qa).result().data()["statevector"]
            sb = sim.run(qb).result().data()["statevector"]
            inner = np.vdot(sa, sb)
            if abs(abs(inner) - 1.0) > 1e-7:
                return False, "statevector_samples_fail", float(abs(inner))
        return True, "statevector_samples", 1.0
    except Exception as exc:  # noqa: BLE001
        return False, f"verify_error:{type(exc).__name__}", None


def verify_routed_cand(orig, routed, max_n_dense: int = 10):
    """Verify routed circuit against original logical circuit via layout ip/fp."""
    lay = getattr(routed, "layout", None)
    if lay is None:
        return verify_cand_logical(orig, routed, max_n_dense)
    try:
        ip = list(lay.initial_index_layout(filter_ancillas=True))
        fp = list(lay.final_index_layout(filter_ancillas=True))
    except Exception as exc:  # noqa: BLE001
        return False, f"layout_read_fail:{exc}", None
    from src.hybrid_opt.equiv import verify_routed_equivalence

    passed, method, ov = verify_routed_equivalence(orig, routed, ip, fp)
    return bool(passed), method, ov


def eval_circuit_task(task: dict[str, Any]) -> list[dict[str, Any]]:
    """Worker for one circuit: returns list of raw result rows across topologies and arms."""
    import time

    from qiskit import transpile

    spec = task["spec"]
    topologies = task["topologies"]
    seeds = list(range(task["n_seeds"]))
    protocols = task["protocols"]
    budget_b = task["budget_b"]
    front_ends = task["front_ends"]

    try:
        qc = build_circuit_from_spec(spec)
    except Exception as exc:  # noqa: BLE001
        return [{
            "bench_id": spec["bench_id"], "family": spec["family"], "source": spec["source"],
            "topology": "BUILD", "protocol": "BUILD", "arm": "all", "error": f"{type(exc).__name__}: {str(exc)[:200]}",
        }]

    nq = qc.num_qubits
    all_rows: list[dict[str, Any]] = []
    common = {
        "bench_id": spec["bench_id"], "source": spec["source"], "family": spec["family"],
        "num_qubits": nq,
    }

    for topo in topologies:
        cm, basis, tkey = get_topology_info(topo, nq)
        # ---- Protocol A ----
        if "A" in protocols:
            for fe in front_ends:
                t0 = time.perf_counter()
                try:
                    c_front = front_end_logical(fe, qc, cm, seeds[0])
                    fe_wall = time.perf_counter() - t0
                    # Check front-end itself preserves logical equivalence before routing.
                    fe_eq, fe_m, _ = verify_cand_logical(qc, c_front)
                    if not fe_eq:
                        all_rows.append({**common, "topology": tkey, "protocol": "A", "arm": fe, "equiv_ok": False, "fail_stage": "front_end_equiv", "wall_s": fe_wall})
                        continue
                    per_seed = []
                    route_walls = []
                    for s in seeds:
                        ts = time.perf_counter()
                        c_r = transpile(c_front, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=s)
                        route_walls.append(time.perf_counter() - ts)
                        eq, meth, ov = verify_routed_cand(qc, c_r)
                        per_seed.append((native_2q(c_r), eq, s, int(c_r.depth())))
                    valid = [x for x in per_seed if x[1]]
                    best_2q = min((x[0] for x in valid), default=None)
                    mean_2q = float(np.mean([x[0] for x in valid])) if valid else None
                    all_rows.append({
                        **common, "topology": tkey, "protocol": "A", "arm": fe,
                        "twoq_best": best_2q, "twoq_mean": mean_2q,
                        "per_seed_twoq": [x[0] for x in per_seed],
                        "equiv_ok": len(valid) == len(per_seed) and len(valid) > 0,
                        "n_seeds_equiv_ok": len(valid),
                        "depth_best_seed": min((x[3] for x in valid), default=None),
                        "front_wall_s": round(fe_wall, 4),
                        "route_wall_mean_s": round(float(np.mean(route_walls)), 4),
                        "wall_s": round(time.perf_counter() - t0, 4),
                        "equiv_method": fe_m,
                    })
                except Exception as exc:  # noqa: BLE001
                    all_rows.append({**common, "topology": tkey, "protocol": "A", "arm": fe, "equiv_ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}", "wall_s": round(time.perf_counter() - t0, 4)})

        # ---- Protocol B: Equal ACTUAL wall-clock budget end-to-end ----
        # Run hybrid first, measure its actual wall time wall_h; then give every
        # baseline EXACTLY wall_h seconds (measured on the same machine right after,
        # single-thread) to run best-of-seeds optimizations. This eliminates any
        # internal overrun bias against baselines.
        if "B" in protocols:
            for pipe_name in task.get("hybrid_pipelines", ["H_full_orchestra"]):
                t0 = time.perf_counter()
                hybrid_ok = False
                wall_h = budget_b
                try:
                    from src.hybrid_opt import optimize_circuit

                    res = optimize_circuit(qc, cm, budget_s=budget_b, seed=0, pipeline=pipe_name)
                    wall_h = time.perf_counter() - t0
                    eq, meth, ov = False, "no_layout", 0.0
                    try:
                        from src.hybrid_opt.equiv import verify_routed_equivalence

                        passed, m, o = verify_routed_equivalence(qc, res.circuit, res.initial_layout, res.final_layout)
                        eq, meth, ov = bool(passed), m, o
                    except Exception as vex:  # noqa: BLE001
                        meth = f"verify_exc:{type(vex).__name__}"
                    twoq_val = native_2q(res.circuit)
                    hybrid_ok = True
                    all_rows.append({
                        **common, "topology": tkey, "protocol": "B", "arm": pipe_name,
                        "twoq_best": twoq_val,
                        "twoq_native_reported": int(res.twoq_native),
                        "equiv_ok": bool(eq and twoq_val == int(res.twoq_native)),
                        "equiv_method": meth, "overlap": ov,
                        "winning_branch": getattr(res, "winning_branch", ""),
                        "wall_s": round(wall_h, 4),
                    })
                except Exception as exc:  # noqa: BLE001
                    wall_h = time.perf_counter() - t0
                    all_rows.append({**common, "topology": tkey, "protocol": "B", "arm": pipe_name, "equiv_ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}", "wall_s": round(wall_h, 4)})

                # Budget for baselines = actual measured hybrid wall time (never less).
                base_budget = wall_h

                def run_qiskit_budget():
                    best = None
                    seed_i = 0
                    t_start = time.perf_counter()
                    while time.perf_counter() - t_start < base_budget and seed_i < 300:
                        c_r = transpile(qc, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=seed_i)
                        val = native_2q(c_r)
                        if best is None or val < best[0]:
                            best = (val, c_r, seed_i)
                        seed_i += 1
                    return best, seed_i

                t0b = time.perf_counter()
                best_q, n_ev_q = run_qiskit_budget()
                wall_q = time.perf_counter() - t0b
                if best_q is not None:
                    eq, meth, ov = verify_routed_cand(qc, best_q[1])
                    all_rows.append({**common, "topology": tkey, "protocol": "B", "arm": "budget_qiskit_l3", "twoq_best": best_q[0], "equiv_ok": eq, "wall_s": round(wall_q, 4), "base_budget_target_s": round(base_budget, 4), "n_configs_evaluated": n_ev_q, "equiv_method": meth})

                def run_tzap_budget():
                    t_start = time.perf_counter()
                    c_tk = None
                    try:
                        c_tk = front_end_logical("tzap_o3", qc, cm, 0, timeout_s=min(base_budget, 30.0))
                    except Exception:
                        c_tk = None
                    if c_tk is None:
                        return None, 0
                    best = None
                    seed_i = 0
                    while time.perf_counter() - t_start < base_budget and seed_i < 300:
                        c_r = transpile(c_tk, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=seed_i)
                        val = native_2q(c_r)
                        if best is None or val < best[0]:
                            best = (val, c_r, seed_i)
                        seed_i += 1
                    return best, seed_i

                t0t = time.perf_counter()
                best_t, n_ev_t = run_tzap_budget()
                wall_t = time.perf_counter() - t0t
                if best_t is not None:
                    eq, meth, ov = verify_routed_cand(qc, best_t[1])
                    all_rows.append({**common, "topology": tkey, "protocol": "B", "arm": "budget_tzap_qiskit", "twoq_best": best_t[0], "equiv_ok": eq, "wall_s": round(wall_t, 4), "base_budget_target_s": round(base_budget, 4), "n_configs_evaluated": n_ev_t, "equiv_method": meth})

    return all_rows


def paired_stats(diffs: list[float], wins: int, ties: int, losses: int, n_boot: int = 10000, seed: int = 42) -> dict[str, Any]:
    from scipy import stats as spstats

    arr = np.asarray(diffs, dtype=float)
    n = len(arr)
    if n == 0:
        return {"n": 0}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_boot, n))
    means = arr[idx].mean(axis=1)
    ci_lo, ci_hi = float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))
    nz = arr[np.abs(arr) > 1e-12]
    try:
        w_p = float(spstats.wilcoxon(nz).pvalue) if len(nz) >= 5 else None
    except Exception:
        w_p = None
    sign_p = float(spstats.binomtest(int(wins), int(wins + losses), 0.5).pvalue) if (wins + losses) > 0 else 1.0
    pos_gains = np.sort(np.maximum(-arr, 0.0))[::-1]
    tot_gain = float(pos_gains.sum())
    return {
        "n": n,
        "mean_diff_cand_minus_base": float(arr.mean()),
        "mean_rel_improvement_pct": float(np.mean(-arr / np.maximum(1.0, np.asarray([max(1.0, x) for x in np.abs(arr)]))) * 100) if False else None,
        "ci95_mean_diff": [ci_lo, ci_hi],
        "wins_ties_losses": [int(wins), int(ties), int(losses)],
        "win_rate": float(wins / n),
        "wilcoxon_p": w_p,
        "sign_test_p": sign_p,
        "top1_share_of_savings": float(pos_gains[0] / tot_gain) if tot_gain > 0 else 0.0,
        "top3_share_of_savings": float(pos_gains[:3].sum() / tot_gain) if tot_gain > 0 else 0.0,
    }


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    valid = [r for r in rows if "twoq_best" in r and r.get("twoq_best") is not None]
    out: dict[str, Any] = {"n_rows_valid_metric": len(valid), "comparisons": {}}

    # Protocol A comparisons vs 'orig' and vs each external front-end.
    a_rows = [r for r in valid if r.get("protocol") == "A"]
    by_ta = {}
    for r in a_rows:
        by_ta.setdefault((r["topology"], r["arm"]), {})[r["bench_id"]] = r
    if ("A",) == ("A",):
        pass
    topologies_a = sorted({r["topology"] for r in a_rows})
    arms_a = sorted({r["arm"] for r in a_rows})
    for topo in topologies_a:
        for arm in arms_a:
            if arm == "orig":
                continue
            arm_map = by_ta.get((topo, arm), {})
            for ref_arm in [a for a in ("orig", "tzap_o3", "pytket_fpo") if a != arm and (topo, a) in by_ta]:
                ref_map = by_ta[(topo, ref_arm)]
                common_ids = sorted(set(arm_map) & set(ref_map))
                ids_ok = [b for b in common_ids if arm_map[b].get("equiv_ok") and ref_map[b].get("equiv_ok")]
                diffs = [float(arm_map[b]["twoq_best"] - ref_map[b]["twoq_best"]) for b in ids_ok]
                w = sum(1 for d in diffs if d < 0)
                t = sum(1 for d in diffs if d == 0)
                l = sum(1 for d in diffs if d > 0)
                st = paired_stats(diffs, w, t, l)
                st["n_paired_attempted"] = len(common_ids)
                st["equiv_pass_fraction"] = len(ids_ok) / max(1, len(common_ids))
                out["comparisons"][f"A::{topo}::{arm}_vs_{ref_arm}"] = st
            # Also vs per-circuit oracle best of external front-ends (orig, tzap_o3, pytket_fpo).
            ext_arms = [a for a in ("orig", "tzap_o3", "pytket_fpo") if (topo, a) in by_ta]
            if ext_arms:
                common_ids = sorted(set(arm_map) & set.intersection(*(set(by_ta[(topo, a)]) for a in ext_arms)))
                ids_ok = [b for b in common_ids if arm_map[b].get("equiv_ok") and all(by_ta[(topo, a)][b].get("equiv_ok") for a in ext_arms)]
                diffs_oracle = [float(arm_map[b]["twoq_best"] - min(by_ta[(topo, a)][b]["twoq_best"] for a in ext_arms)) for b in ids_ok]
                w = sum(1 for d in diffs_oracle if d < 0)
                t = sum(1 for d in diffs_oracle if d == 0)
                l = sum(1 for d in diffs_oracle if d > 0)
                out["comparisons"][f"A::{topo}::{arm}_vs_best_external_frontends"] = paired_stats(diffs_oracle, w, t, l)

    # Protocol B comparisons: hybrid pipelines vs budget-matched baselines.
    b_rows = [r for r in valid if r.get("protocol") == "B"]
    by_tb = {}
    for r in b_rows:
        by_tb.setdefault((r["topology"], r["arm"]), {})[r["bench_id"]] = r
    topologies_b = sorted({r["topology"] for r in b_rows})
    arms_b = sorted({r["arm"] for r in b_rows})
    hybrid_arms = [a for a in arms_b if a.startswith("H_")]
    for topo in topologies_b:
        for ha in hybrid_arms:
            hm = by_tb[(topo, ha)]
            for ref_arm in ("budget_qiskit_l3", "budget_tzap_qiskit"):
                if (topo, ref_arm) not in by_tb:
                    continue
                rm = by_tb[(topo, ref_arm)]
                common_ids = sorted(set(hm) & set(rm))
                ids_ok = [b for b in common_ids if hm[b].get("equiv_ok") and rm[b].get("equiv_ok")]
                diffs = [float(hm[b]["twoq_best"] - rm[b]["twoq_best"]) for b in ids_ok]
                w = sum(1 for d in diffs if d < 0)
                t = sum(1 for d in diffs if d == 0)
                l = sum(1 for d in diffs if d > 0)
                st = paired_stats(diffs, w, t, l)
                st["n_paired_attempted"] = len(common_ids)
                st["equiv_pass_fraction"] = len(ids_ok) / max(1, len(common_ids))
                st["mean_wall_hybrid_s"] = float(np.mean([hm[b]["wall_s"] for b in ids_ok])) if ids_ok else None
                st["mean_wall_base_s"] = float(np.mean([rm[b]["wall_s"] for b in ids_ok])) if ids_ok else None
                out["comparisons"][f"B::{topo}::{ha}_vs_{ref_arm}"] = st
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=120)
    ap.add_argument("--topologies", default="line,ibm_heavy_hex,grid")
    ap.add_argument("--protocols", default="A,B")
    ap.add_argument("--front-ends", default="orig,tzap_o3,pytket_fpo,phase_topo,phase_topo_logical")
    ap.add_argument("--hybrid-pipelines", default="H_full_orchestra")
    ap.add_argument("--budget-b", type=float, default=20.0, help="Equal wall budget per method in Protocol B (s)")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="runs/end_to_end_eval/run1")
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    specs = make_heldout_circuits(count=max(args.count * 2, 240))
    specs = specs[: args.count]
    # Save exact held-out spec manifest.
    (out_dir / "heldout_specs.json").write_text(json.dumps(specs, indent=2) + "\n", encoding="utf-8")

    tasks = []
    for sp in specs:
        for topo in [t.strip() for t in args.topologies.split(",") if t.strip()]:
            pass
    # One task per circuit (loops topologies inside worker for circuit reuse).
    for sp in specs:
        tasks.append({
            "spec": sp,
            "topologies": [t.strip() for t in args.topologies.split(",") if t.strip()],
            "protocols": [p.strip() for p in args.protocols.split(",") if p.strip()],
            "front_ends": [f.strip() for f in args.front_ends.split(",") if f.strip()],
            "hybrid_pipelines": [p.strip() for p in args.hybrid_pipelines.split(",") if p.strip()],
            "budget_b": args.budget_b,
            "n_seeds": args.seeds,
        })

    jsonl_path = out_dir / "rows.jsonl"
    done_ids: set[str] = set()
    all_rows: list[dict[str, Any]] = []
    if args.resume and jsonl_path.is_file():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            for r in json.loads(line):
                all_rows.append(r)
                done_ids.add(r["bench_id"])
        tasks = [t for t in tasks if t["spec"]["bench_id"] not in done_ids]
        print(f"Resume: {len(done_ids)} circuits already completed, {len(tasks)} remaining", flush=True)

    t0 = time.perf_counter()
    with jsonl_path.open("a", encoding="utf-8") as fh, ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=2) as ex:
        futs = {ex.submit(eval_circuit_task, t): t["spec"]["bench_id"] for t in tasks}
        for i, fut in enumerate(as_completed(futs), 1):
            bid = futs[fut]
            try:
                rows = fut.result(timeout=60)
            except Exception as exc:  # noqa: BLE001
                rows = [{"bench_id": bid, "protocol": "WORKER", "arm": "crash", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}]
            fh.write(json.dumps(rows) + "\n")
            fh.flush()
            all_rows.extend(rows)
            if i % 5 == 0 or i == len(tasks):
                print(f"[end2end] {i}/{len(tasks)} circuits done, elapsed={time.perf_counter()-t0:.1f}s", flush=True)

    summary = summarize_rows(all_rows)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary["comparisons"].items() if "vs_orig" in k or "vs_budget" in k}, indent=2)[:6000])
    print(f"Saved summary -> {out_dir / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
