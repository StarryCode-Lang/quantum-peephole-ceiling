"""qreach -- scientific CLI for quantum circuit optimization and equivalence.

Subcommands
-----------
``qreach optimize``       Optimize a QASM circuit and compare with strong baselines.
``qreach benchmark``      Run a benchmark suite across methods and topologies.
``qreach verify-equiv``   Label-aligned unitary equivalence check between two QASMs.
``qreach search-window``  Run the native (Rust) rewrite search engine on a QASM window.

Design rules:
- Importing this module or running ``--help`` has zero file/network side effects.
- Heavy backends are imported lazily inside subcommand handlers only.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any


def load_qasm_circuit(path: str | Path):
    from qiskit import qasm2, qasm3

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"QASM file not found: {p}")
    errors: list[str] = []
    for loader in (lambda s: qasm2.loads(s), lambda s: qasm3.loads(s)):
        try:
            return loader(p.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - try next parser
            errors.append(f"{type(exc).__name__}: {exc}")
    raise ValueError(f"Could not parse QASM {p}: {' | '.join(errors)}")


def unitary_core(qc, strip_measurements: bool = True):
    """Return pure-unitary part, terminal measurement mapping note, and clbit info."""
    from qiskit import QuantumCircuit

    has_measure = any(inst.operation.name == "measure" for inst in qc.data)
    if not strip_measurements or not has_measure:
        return qc.copy(), has_measure
    out = qc.copy()
    out.remove_final_measurements()
    # Also strip non-final measurements only if none exist; caller decides policy.
    remaining_meas = sum(1 for inst in out.data if inst.operation.name == "measure")
    if remaining_meas:
        # Non-terminal measurements present: keep original circuit unchanged.
        return qc.copy(), True
    # Re-wrap on plain quantum circuit with identical qubits/registers.
    clean = QuantumCircuit(*qc.qregs, name=qc.name)
    mapping = {q: clean.qubits[qc.find_bit(q).index] for q in qc.qubits}
    for inst in out.data:
        clean.append(
            inst.operation,
            [mapping[q] for q in inst.qubits],
            [clean.find_bit(c).index for c in inst.clbits] if inst.clbits else [],
        )
    return clean, True


def counts_on_basis(qc, basis: list[str]) -> dict[str, Any]:
    from qiskit import transpile

    tqc = transpile(qc, basis_gates=basis, optimization_level=0) if basis else qc
    ops = tqc.count_ops()
    two_q = sum(v for k, v in ops.items() if k in {"cx", "ecr", "cz", "rzz"})
    t_count = sum(ops.get(k, 0) for k in ("t", "tdg"))
    return {
        "two_q": int(two_q),
        "cx": int(ops.get("cx", 0)),
        "rz": int(ops.get("rz", 0)),
        "total_gates": int(sum(ops.values())),
        "depth": int(tqc.depth()),
        "t_count": int(t_count),
    }


def build_topology(spec: str, n_qubits: int):
    """Return (coupling_map, native_basis_gates, canonical_name)."""
    from qiskit.transpiler import CouplingMap

    key = spec.lower()
    if key in {"full", "none", "complete"}:
        return None, ["cx", "h", "x", "rz"], "full"
    if key.startswith("line"):
        return CouplingMap.from_line(n_qubits), ["cx", "h", "x", "rz"], f"line_{n_qubits}"
    if key.startswith("grid"):
        rows = max(2, int(n_qubits**0.5))
        cols = (n_qubits + rows - 1) // rows
        return CouplingMap.from_grid(rows, cols), ["cx", "h", "x", "rz"], f"grid_{rows}x{cols}"
    if key in {"ibm_heavy_hex", "heavy_hex", "ibm", "brisbane", "sherbrooke", "torino"}:
        from qiskit_ibm_runtime.fake_provider import (
            FakeBrisbane,
            FakeSherbrooke,
            FakeTorino,
        )

        cls = FakeTorino if key == "torino" else FakeSherbrooke if key == "sherbrooke" else FakeBrisbane
        backend = cls()
        cm_full = backend.coupling_map
        two_q_native = "cz" if cls is FakeTorino else "ecr"
        basis_native = [two_q_native, "sx", "rz", "x"]
        if n_qubits >= (cm_full.size() or 0):
            cm = cm_full
        else:
            import networkx as nx

            g = nx.Graph()
            g.add_edges_from(tuple(e) for e in cm_full.get_edges())
            # Connected BFS ball from a high-degree core node.
            start = sorted(nx.degree(g), key=lambda kv: (-kv[1], kv[0]))[0][0]
            bfs = list(nx.bfs_tree(g, source=start).nodes())[:n_qubits]
            keep = set(bfs)
            relabel = {phys: i for i, phys in enumerate(bfs)}
            sub_edges = [
                (relabel[u], relabel[v])
                for (u, v) in cm_full.get_edges()
                if u in keep and v in keep
            ]
            cm = CouplingMap(sub_edges)
            # Ensure contiguous node indices 0..n_qubits-1 even if isolated node edge cases arise.
            if cm.graph.num_nodes() != n_qubits:
                import rustworkx as rx

                g_new = rx.PyDiGraph()
                g_new.add_nodes_from([None] * n_qubits)
                for u in range(n_qubits):
                    for v in range(n_qubits):
                        if u != v and cm.graph.has_edge(u, v):
                            g_new.add_edge(u, v, None)
                from qiskit.transpiler import CouplingMap as _CM

                cm = _CM(cm.get_edges()) if False else _CM(list(g_new.edge_list()))
        return cm, basis_native, f"{key}_n{n_qubits}"
    raise ValueError(f"Unknown topology spec: {spec}")


def _clean_unitary_circuit(qc):
    out = qc.copy()
    if any(inst.operation.name == "measure" for inst in out.data):
        out.remove_final_measurements()
    return out


def _positions_labels(qc) -> list[tuple[str, int]]:
    labels: list[tuple[str, int]] = []
    for q in qc.qubits:
        info = qc.find_bit(q)
        if info.registers:
            reg, local_idx = info.registers[0]
            labels.append((reg.name, int(local_idx)))
        else:
            labels.append(("_", int(info.index)))
    return labels


def verify_pair(orig, cand, max_unitary_qubits: int = 10) -> dict[str, Any]:
    """Label/layout-aware equivalence check.

    - If ``cand`` carries Qiskit ``TranspileLayout`` (from routing), extracts the exact
      logical unitary block via ``initial_index_layout`` / ``final_index_layout``.
    - Otherwise aligns qubits by ``(reg_name, index)`` label (falling back to position
      order when register labels differ).
    """
    import numpy as np
    from qiskit.quantum_info import Operator

    qa = _clean_unitary_circuit(orig)
    qb = _clean_unitary_circuit(cand)
    na = qa.num_qubits
    n_phys = qb.num_qubits

    lay = getattr(qb, "layout", None)
    if lay is not None:
        try:
            ip = list(lay.initial_index_layout(filter_ancillas=True))
            fp = list(lay.final_index_layout(filter_ancillas=True))
            if len(ip) == na and len(fp) == na and n_phys <= max_unitary_qubits:
                d = 1 << na
                xs = np.arange(d)
                cols = np.zeros(d, dtype=np.int64)
                rows = np.zeros(d, dtype=np.int64)
                for k in range(na):
                    bit = (xs >> k) & 1
                    cols |= bit << ip[k]
                    rows |= bit << fp[k]
                u0 = Operator(qa).data
                u1 = Operator(qb).data[np.ix_(rows, cols)]
                ov = float(abs(np.trace(u0.conj().T @ u1)) / d)
                return {
                    "equivalent": bool(ov >= 1.0 - 1e-8),
                    "method": "layout_aligned_unitary_block",
                    "overlap": ov,
                }
            # Routed onto more physical wires than we can dense-simulate.
            try:
                from src.benchmarks.equivalence import check_routed_equivalence

                res = check_routed_equivalence(qa, qb)
                if isinstance(res, dict):
                    return res
            except Exception:
                pass
            return {
                "equivalent": None,
                "method": "skipped_large_routed_n",
                "overlap": None,
                "n_logical": na,
                "n_physical": n_phys,
            }
        except Exception as exc:  # noqa: BLE001
            return {"equivalent": None, "method": "layout_check_error", "error": str(exc)}

    if na == n_phys and na <= max_unitary_qubits:
        la = _positions_labels(qa)
        lb = _positions_labels(qb)
        canonical = sorted(la)
        mode = "label_aligned_unitary_trace"
        if sorted(lb) == canonical:
            pos_a = [la.index(l) for l in canonical]
            pos_b = [lb.index(l) for l in canonical]
        else:
            pos_a = list(range(na))
            pos_b = list(range(na))
            mode = "position_aligned_unitary_trace"
        d = 1 << na
        xs = np.arange(d)
        idx_a = np.zeros(d, dtype=np.int64)
        idx_b = np.zeros(d, dtype=np.int64)
        for k in range(na):
            bit = (xs >> k) & 1
            idx_a |= bit << pos_a[k]
            idx_b |= bit << pos_b[k]
        u0 = Operator(qa).data[np.ix_(idx_a, idx_a)]
        u1 = Operator(qb).data[np.ix_(idx_b, idx_b)]
        ov = float(abs(np.trace(u0.conj().T @ u1)) / d)
        return {"equivalent": bool(ov >= 1.0 - 1e-8), "method": mode, "overlap": ov}

    try:
        from verification_suite.independent_equiv import exact_equivalent

        r = exact_equivalent(qa, qb)
        if r.get("supported") and r.get("equivalent") is not None:
            return {
                "equivalent": bool(r["equivalent"]),
                "method": "exact_phase_polynomial_symbolic",
                "overlap": 1.0 if r["equivalent"] else None,
            }
    except Exception:
        pass
    return {"equivalent": None, "method": "skipped_large_n", "overlap": None, "n_qubits": na}


def cmd_optimize(args: argparse.Namespace) -> int:
    from qiskit import qasm2, transpile

    qc_full = load_qasm_circuit(args.input)
    qc, had_meas = unitary_core(qc_full, strip_measurements=not args.keep_measurements)
    cm, basis, topo_name = build_topology(args.topology, qc.num_qubits)

    rows: list[dict[str, Any]] = []
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    two_q_gate_names = [g for g in (basis or ["cx"]) if g in ("cx", "ecr", "cz")]

    def record(method: str, tqc, wall_s: float, extra: dict[str, Any] | None = None):
        ops_raw = tqc.count_ops()
        native_two_q = sum(int(ops_raw.get(g, 0)) for g in two_q_gate_names)
        all_2q_inst = sum(1 for inst in tqc.data if inst.operation.num_qubits >= 2)
        item = {
            "method": method,
            "wall_s": round(wall_s, 6),
            "two_q_output_basis": native_two_q,
            "two_q_all_2q_ops": int(all_2q_inst),
            "ops": {k: int(v) for k, v in tqc.count_ops().items()},
            "depth": int(tqc.depth()),
            "total_gates": int(sum(tqc.count_ops().values())),
            "equiv": verify_pair(qc, tqc),
        }
        if extra:
            item.update(extra)
        rows.append(item)
        qasm_out = out_dir / f"optimized_{method}.qasm"
        try:
            qasm2.dump(tqc, str(qasm_out))
            item["qasm_out"] = str(qasm_out)
        except Exception as exc:  # noqa: BLE001
            item["qasm_write_error"] = str(exc)
        return tqc

    # Baselines: Qiskit L3 (always), tzap O3 and pytket FPO when requested/available.
    methods = [m.strip().lower() for m in args.methods.split(",") if m.strip()]
    if "qiskit_l3" in methods or "all" in methods:
        t0 = time.perf_counter()
        tqc = transpile(
            qc, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed
        )
        record("qiskit_l3", tqc, time.perf_counter() - t0)

    if "tzap" in methods or "all" in methods:
        try:
            import tzap

            src_qasm = qasm2.dumps(transpile(qc, basis_gates=["cx", "x", "h", "s", "t", "tdg", "rz"], optimization_level=0))
            t0 = time.perf_counter()
            res = tzap.optimize_qasm(src_qasm)
            wall = time.perf_counter() - t0
            qasm_txt = res if isinstance(res, str) else getattr(res, "qasm", None) or getattr(res, "optimized_qasm", None)
            if qasm_txt is None and hasattr(res, "__dict__"):
                for v in res.__dict__.values():
                    if isinstance(v, str) and "OPENQASM" in v:
                        qasm_txt = v
                        break
            cand = qasm2.loads(qasm_txt) if qasm_txt else None
            if cand is not None:
                tcand = transpile(
                    cand, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed
                )
                record("tzap_o3_routed", tcand, time.perf_counter() - t0, {"tzap_wall_s": round(wall, 6)})
        except Exception as exc:  # noqa: BLE001
            rows.append({"method": "tzap_o3_routed", "error": f"{type(exc).__name__}: {exc}"})

    for m in methods:
        if m in ("qiskit_l3", "tzap", "all"):
            continue
        t0 = time.perf_counter()
        try:
            if m == "hybrid":
                from src.hybrid_opt import optimize_circuit
                from src.hybrid_opt.topologies import TopologySpec

                h_spec = TopologySpec(
                    name=topo_name, n_phys=cm.size(), coupling_map=cm, basis_gates=list(basis)
                )
                res = optimize_circuit(qc, h_spec, budget_s=args.budget, seed=args.seed)
                tqc = res.circuit
                item_eq = None
                try:
                    from src.hybrid_opt.equiv import verify_routed_equivalence

                    ok, meth, ov = verify_routed_equivalence(qc, tqc, res.initial_layout, res.final_layout)
                    item_eq = {"equivalent": bool(ok), "method": meth, "overlap": ov}
                except Exception:
                    item_eq = verify_pair(qc, tqc)
                wall_h = time.perf_counter() - t0
                record(
                    "hybrid",
                    tqc,
                    wall_h,
                    {
                        "equiv": item_eq,
                        "winning_branch": getattr(res, "winning_branch", ""),
                        "budget_s_requested": float(args.budget),
                        "budget_wall_exceeded": bool(wall_h > args.budget * 1.05),
                    },
                )
            elif m == "phase":
                from src.phaseopt.pass_api import optimize_phase_blocks

                cand = optimize_phase_blocks(qc, coupling_map=cm, seed=args.seed, budget_s=args.budget)
                tqc = transpile(cand, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed)
                wall_p = time.perf_counter() - t0
                record(
                    "phase",
                    tqc,
                    wall_p,
                    {"budget_s_requested": float(args.budget), "budget_wall_exceeded": bool(wall_p > args.budget * 1.05)},
                )
            else:
                rows.append({"method": m, "error": f"unknown method {m}"})
        except Exception as exc:  # noqa: BLE001
            rows.append({"method": m, "error": f"{type(exc).__name__}: {exc}", "wall_s": round(time.perf_counter() - t0, 6)})

    summary = {
        "input": str(Path(args.input).resolve()),
        "num_qubits": qc.num_qubits,
        "had_terminal_measurement": had_meas,
        "measurements_kept": args.keep_measurements,
        "topology": topo_name,
        "seed": args.seed,
        "rows": rows,
    }
    (out_dir / "result.json").write_text(json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    for r in rows:
        if "error" in r:
            print(f"{r['method']:<18} ERROR {r['error'][:100]}")
        else:
            eq = r["equiv"].get("equivalent") if isinstance(r.get("equiv"), dict) else r.get("equiv")
            print(
                f"{r['method']:<18} twoq={r['two_q_output_basis']:<6} total={r['total_gates']:<6} "
                f"depth={r['depth']:<6} wall={r['wall_s']:.3f}s equiv={eq}"
            )
    return 0


def cmd_verify_equiv(args: argparse.Namespace) -> int:
    qa = load_qasm_circuit(args.a)
    qb = load_qasm_circuit(args.b)
    res = verify_pair(qa, qb, max_unitary_qubits=12)
    # Also attempt exact symbolic phase-polynomial equivalence for diagonal/CNOT circuits.
    try:
        from src.benchmarks.equivalence import check_phase_polynomial_equivalence

        pp = check_phase_polynomial_equivalence(qa, qb, raise_on_unsupported=False)
        res["phase_polynomial_exact"] = pp
    except Exception:
        pass
    print(json.dumps(res, indent=2, default=str))
    return 0 if res.get("equivalent") is True or res.get("phase_polynomial_exact") is True else 2


def cmd_search_window(args: argparse.Namespace) -> int:
    from src.engine.rules import load_quartz_rules, load_discovered_rules

    qc = load_qasm_circuit(args.input)
    from qiskit import transpile

    qc = transpile(qc, basis_gates=["h", "x", "rz", "cx", "s", "t", "cz"], optimization_level=0)
    gates = []
    for inst in qc.data:
        name = inst.operation.name
        if name == "barrier":
            continue
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        params = getattr(inst.operation, "params", []) or []
        angle = float(params[0]) if params else None
        gates.append((name, qs, angle))
    win = gates[args.start : args.start + args.width]
    rules = []
    if args.rules in ("quartz", "combined"):
        rules.extend(load_quartz_rules(rule_scope=args.rule_scope))
    if args.rules in ("discovered", "combined"):
        p = args.discovered_path or "data/discovered_rules/verified_rules.json"
        rules.extend(load_discovered_rules(p))
    from src.engine.search import search_window

    res = search_window(
        win,
        rules,
        method=args.method,
        max_expansions=args.budget_states,
        time_budget_s=args.time_budget,
        seed=args.seed,
    )
    payload = {
        "input": args.input,
        "start": args.start,
        "width": len(win),
        "rules": args.rules,
        "num_rules": len(rules),
        "method": args.method,
        "result": res.to_dict() if hasattr(res, "to_dict") else str(res),
    }
    print(json.dumps(payload, indent=2, default=str))
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    import csv

    suite_path = Path(args.suite)
    entries = json.loads(suite_path.read_text(encoding="utf-8"))
    if isinstance(entries, dict):
        entries = entries.get("circuits") or entries.get("entries") or entries.get("suite") or []
    if args.limit and args.limit > 0:
        entries = entries[: args.limit]
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_path = out_dir / "benchmark_rows.csv"
    import baselines.load_suite as ls  # type: ignore  # noqa: F401

    results: list[dict[str, Any]] = []
    for i, entry in enumerate(entries):
        try:
            qc_full = ls.load_suite_circuit(entry) if hasattr(ls, "load_suite_circuit") else None
            if qc_full is None:
                raise RuntimeError("load_suite_circuit unavailable")
        except Exception as exc:  # noqa: BLE001
            results.append({"index": i, "error": str(exc)})
            continue
        qc, _ = unitary_core(qc_full)
        topo_names = [t.strip() for t in args.topologies.split(",") if t.strip()]
        for topo_spec in topo_names:
            cm, basis, topo_name = build_topology(topo_spec, qc.num_qubits)
            two_q_gate_names = [g for g in basis if g in ("cx", "ecr", "cz")]
            from qiskit import transpile

            t0 = time.perf_counter()
            base_qc = transpile(qc, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed)
            base_wall = time.perf_counter() - t0
            base_two_q = sum(int(base_qc.count_ops().get(g, 0)) for g in two_q_gate_names)
            results.append({
                "index": i,
                "family": entry.get("family", ""),
                "num_qubits": qc.num_qubits,
                "topology": topo_name,
                "method": "qiskit_l3",
                "two_q": base_two_q,
                "two_q_all_2q_ops": sum(1 for inst in base_qc.data if inst.operation.num_qubits >= 2),
                "equiv_ok": verify_pair(qc, base_qc).get("equivalent"),
                "budget_s": None,
                "budget_wall_exceeded": False,
                "wall_s": round(base_wall, 4),
            })
            for m in [x.strip() for x in args.methods.split(",") if x.strip()]:
                t1 = time.perf_counter()
                try:
                    if m == "hybrid":
                        from src.hybrid_opt import optimize_circuit
                        from src.hybrid_opt.topologies import TopologySpec

                        h_spec = TopologySpec(
                            name=topo_name, n_phys=cm.size(), coupling_map=cm, basis_gates=list(basis)
                        )
                        res = optimize_circuit(qc, h_spec, budget_s=args.budget, seed=args.seed)
                        # optimize_circuit already returns a routed circuit on h_spec; never re-route blindly.
                        tqc = res.circuit
                    elif m == "phase":
                        from src.phaseopt.pass_api import optimize_phase_blocks

                        cand = optimize_phase_blocks(qc, coupling_map=cm, seed=args.seed, budget_s=args.budget)
                        tqc = transpile(cand, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed)
                    elif m == "tzap":
                        import tzap
                        from qiskit import qasm2

                        flat = transpile(qc, basis_gates=["cx", "x", "h", "s", "t", "tdg", "rz"], optimization_level=1)
                        res_t = tzap.optimize_qasm(qasm2.dumps(flat))
                        qtxt = res_t if isinstance(res_t, str) else res_t.qasm
                        tqc = transpile(qasm2.loads(qtxt), coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=args.seed)
                    else:
                        raise ValueError(f"unknown method {m}")
                    wall_m = time.perf_counter() - t1
                    eq_val = None
                    if m == "hybrid":
                        try:
                            from src.hybrid_opt.equiv import verify_routed_equivalence

                            ok, _, _ = verify_routed_equivalence(qc, tqc, res.initial_layout, res.final_layout)
                            eq_val = bool(ok)
                        except Exception:
                            eq_val = None
                    if eq_val is None:
                        eq_val = verify_pair(qc, tqc).get("equivalent")
                    if eq_val is None:
                        try:
                            from src.hybrid_opt.equiv import verify_routed_equivalence
                            from src.hybrid_opt.baselines import layout_indices

                            ip, fp = layout_indices(tqc, qc.num_qubits)
                            ok, _, _ = verify_routed_equivalence(qc, tqc, ip, fp)
                            eq_val = bool(ok)
                        except Exception:
                            eq_val = None
                    results.append({
                        "index": i,
                        "family": entry.get("family", ""),
                        "num_qubits": qc.num_qubits,
                        "topology": topo_name,
                        "method": m,
                        "two_q": sum(int(tqc.count_ops().get(g, 0)) for g in two_q_gate_names),
                        "two_q_all_2q_ops": sum(1 for inst in tqc.data if inst.operation.num_qubits >= 2),
                        "equiv_ok": eq_val,
                        "budget_s": float(args.budget),
                        "budget_wall_exceeded": bool(wall_m > args.budget * 1.05),
                        "wall_s": round(wall_m, 4),
                    })
                except Exception as exc:  # noqa: BLE001
                    results.append({"index": i, "topology": topo_name, "method": m, "error": f"{type(exc).__name__}: {exc}"})
        if (i + 1) % 10 == 0:
            print(f"[benchmark] {i + 1}/{len(entries)} circuits done", flush=True)

    keys = sorted({k for r in results for k in r.keys()})
    with rows_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    # Verified paired W/T/L summary against qiskit_l3 on same (index, topology)
    ref_map = {(r["index"], r["topology"]): r["two_q"] for r in results if r.get("method") == "qiskit_l3" and r.get("equiv_ok") is True and "two_q" in r}
    comp_summary: dict[str, Any] = {}
    for r in results:
        if r.get("method") in (None, "qiskit_l3") or "error" in r:
            continue
        key = (r["index"], r["topology"])
        if r.get("equiv_ok") is not True or key not in ref_map:
            continue
        mname = r["method"]
        slot = comp_summary.setdefault(mname, {"n_equiv_ok_paired": 0, "W": 0, "T": 0, "L": 0, "sum_diff_cand_minus_qiskit_l3": 0})
        slot["n_equiv_ok_paired"] += 1
        diff = r["two_q"] - ref_map[key]
        slot["sum_diff_cand_minus_qiskit_l3"] += diff
        if diff < 0:
            slot["W"] += 1
        elif diff > 0:
            slot["L"] += 1
        else:
            slot["T"] += 1
    summary_out = {
        "suite": str(suite_path),
        "n_entries": len(entries),
        "equiv_ok_rows": sum(1 for r in results if r.get("equiv_ok") is True),
        "total_rows": len(results),
        "vs_qiskit_l3_verified_paired": comp_summary,
    }
    (out_dir / "benchmark_summary.json").write_text(json.dumps(summary_out, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"[benchmark] wrote {len(results)} rows -> {rows_path}")
    print(json.dumps(summary_out, indent=2, default=str))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qreach", description="Quantum circuit optimization and verified benchmark CLI")
    sub = p.add_subparsers(dest="command", required=True)

    po = sub.add_parser("optimize", help="Optimize a QASM circuit and compare with strong baselines")
    po.add_argument("--input", required=True, help="Input OpenQASM 2 or 3 file")
    po.add_argument("--methods", default="qiskit_l3,tzap,hybrid,phase", help="Comma-separated methods or 'all'")
    po.add_argument("--topology", default="line", help="full | line | grid | ibm_heavy_hex | brisbane | torino")
    po.add_argument("--budget", type=float, default=5.0, help="Per-method wall-clock budget in seconds")
    po.add_argument("--seed", type=int, default=0)
    po.add_argument("--keep-measurements", action="store_true")
    po.add_argument("--out", default="runs/qreach_cli/optimize")
    po.set_defaults(func=cmd_optimize)

    pb = sub.add_parser("benchmark", help="Run benchmark suite comparing methods")
    pb.add_argument("--suite", default="baselines/benchmark_suite_v1.json")
    pb.add_argument("--limit", type=int, default=20)
    pb.add_argument("--topologies", default="line,ibm_heavy_hex")
    pb.add_argument("--methods", default="hybrid,phase")
    pb.add_argument("--budget", type=float, default=5.0)
    pb.add_argument("--seed", type=int, default=0)
    pb.add_argument("--out", default="runs/qreach_cli/benchmark")
    pb.set_defaults(func=cmd_benchmark)

    pv = sub.add_parser("verify-equiv", help="Label-aligned unitary equivalence check between two QASMs")
    pv.add_argument("--a", required=True)
    pv.add_argument("--b", required=True)
    pv.set_defaults(func=cmd_verify_equiv)

    ps = sub.add_parser("search-window", help="Run native rewrite search engine on a QASM window")
    ps.add_argument("--input", required=True)
    ps.add_argument("--start", type=int, default=0)
    ps.add_argument("--width", type=int, default=10)
    ps.add_argument("--method", default="beam", help="bfs | beam | ida | sa")
    ps.add_argument("--rules", default="combined", choices=["quartz", "discovered", "combined"])
    ps.add_argument("--rule-scope", default="full")
    ps.add_argument("--discovered-path", default=None)
    ps.add_argument("--budget-states", type=int, default=100000)
    ps.add_argument("--time-budget", type=float, default=5.0)
    ps.add_argument("--seed", type=int, default=0)
    ps.set_defaults(func=cmd_search_window)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
