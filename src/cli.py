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

ALL_METHODS: tuple[str, ...] = ("qiskit_l3", "tzap", "hybrid", "phase")
_BARRIER_LIKE = ("barrier", "delay")
_FROBENIUS_REL_TOL = 1e-10


def parse_methods(spec: str) -> list[str]:
    """Expand a comma-separated ``--methods`` list; ``all`` expands to every supported method."""
    out: list[str] = []
    for raw in str(spec).split(","):
        m = raw.strip().lower()
        if not m:
            continue
        if m == "all":
            for am in ALL_METHODS:
                if am not in out:
                    out.append(am)
        elif m not in out:
            out.append(m)
    return out


def count_two_qubit_ops(qc) -> int:
    """Count genuine 2-qubit instructions (excludes barrier/delay and 3q+ gates)."""
    return sum(
        1
        for inst in qc.data
        if inst.operation.num_qubits == 2 and inst.operation.name not in _BARRIER_LIKE
    )


def audit_two_qubit_ops(qc, basis: list[str] | None, cm) -> dict[str, int]:
    """Audit 2-qubit instructions for basis compliance and coupling-map edges.

    ``non_basis_or_off_topology_2q`` counts genuine 2-qubit gates whose name is not in the
    declared native ``basis`` (e.g. un-decomposed ``unitary``/``swap``) or, when a coupling map
    is present, whose qubit pair is not an edge of that coupling map.
    """
    basis_set = set(basis or [])
    directed_edges: set[tuple[int, int]] | None = None
    undirected_edges: set[tuple[int, int]] | None = None
    if cm is not None:
        directed_edges = {(int(u), int(v)) for (u, v) in cm.get_edges()}
        undirected_edges = {(min(u, v), max(u, v)) for (u, v) in directed_edges}
    two_q_total = 0
    bad = 0
    for inst in qc.data:
        op = inst.operation
        if op.num_qubits != 2 or op.name in _BARRIER_LIKE:
            continue
        two_q_total += 1
        off_basis = bool(basis_set) and op.name not in basis_set
        off_topology = False
        if directed_edges is not None:
            a = int(qc.find_bit(inst.qubits[0]).index)
            b = int(qc.find_bit(inst.qubits[1]).index)
            if (
                (a, b) not in directed_edges
                and (b, a) not in directed_edges
                and (min(a, b), max(a, b)) not in (undirected_edges or set())
            ):
                off_topology = True
        if off_basis or off_topology:
            bad += 1
    return {
        "two_q_all_2q_ops": int(two_q_total),
        "non_basis_or_off_topology_2q": int(bad),
    }


def _phase_aligned_frobenius_metrics(u0, u1) -> tuple[float, float]:
    """Return ``(overlap, frobenius_rel_error)`` for two dxd unitaries.

    ``frobenius_rel_error = ||U0 - exp(i*phi) U1||_F / sqrt(d)`` where
    ``phi = angle(Tr(U0^dag U1))``.  Unlike the bare ``|Tr(U0^dag U1)|/d`` overlap this
    rejects tiny rotations (e.g. ``rz(1e-4)`` vs identity), which differ by O(1e-4) in
    Frobenius norm while their overlap stays within 1e-8 of 1.
    """
    import numpy as np

    d = int(u0.shape[0])
    if d == 0:
        return 1.0, 0.0
    tr = np.vdot(u0, u1)  # Tr(U0^dag U1) without forming the product
    phi = float(np.angle(tr))
    overlap = float(abs(tr) / d)
    # tr = Tr(U0^dag U1) = exp(i*phi)*d means U1 ≈ exp(i*phi) U0, so U0 ≈ exp(-i*phi) U1 -> use exp(-1j*phi).
    phase = complex(np.exp(-1j * phi))
    acc = 0.0
    chunk = max(1, min(d, 256))
    for start in range(0, d, chunk):
        stop = min(d, start + chunk)
        blk = u0[start:stop] - phase * u1[start:stop]
        acc += float(np.vdot(blk, blk).real)
    frob_rel = float(np.sqrt(max(0.0, acc)) / np.sqrt(d))
    return overlap, frob_rel


def _hybrid_topology_spec(topo_name: str, cm, basis: list[str] | None, n_qubits: int):
    """Build TopologySpec for hybrid optimization; full topology (``cm is None``) gets a complete graph."""
    from qiskit.transpiler import CouplingMap

    from src.hybrid_opt.topologies import TopologySpec

    if cm is None:
        complete = CouplingMap.from_full(int(n_qubits))
        return TopologySpec(
            name=topo_name,
            n_phys=int(n_qubits),
            coupling_map=complete,
            basis_gates=["cx", "u"],
        )
    return TopologySpec(
        name=topo_name,
        n_phys=int(cm.size()),
        coupling_map=cm,
        basis_gates=list(basis or ["cx", "u"]),
    )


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
    """Return pure-unitary part, terminal measurement mapping note, and clbit info.

    Only genuinely terminal measurements are stripped.  Mid-circuit measurements or
    classical control are left untouched in the returned circuit (so callers can reject
    them explicitly); note that Qiskit's ``remove_final_measurements`` alone would
    silently drop mid-circuit measurements as well.
    """
    from qiskit import QuantumCircuit

    data = list(qc.data)
    has_measure = any(inst.operation.name == "measure" for inst in data)
    if not strip_measurements or not has_measure:
        return qc.copy(), has_measure
    first_measure_idx = next(
        i for i, inst in enumerate(data) if inst.operation.name == "measure"
    )
    nonterminal_measure = any(
        inst.operation.name not in ("measure", "barrier", "delay")
        for inst in data[first_measure_idx + 1 :]
    )
    has_classical_ops = any(
        getattr(inst, "clbits", None)
        for inst in data
        if inst.operation.name != "measure"
    )
    if nonterminal_measure or has_classical_ops:
        return qc.copy(), True
    out = qc.copy()
    out.remove_final_measurements()
    # Keep non-final measurements or classical control untouched (caller decides policy).
    if any(inst.operation.name == "measure" or inst.clbits for inst in out.data):
        return qc.copy(), True
    clean = QuantumCircuit(*out.qregs, name=out.name)
    clean.global_phase = out.global_phase
    for inst in out.data:
        if inst.operation.name in ("barrier", "delay"):
            continue
        clean.append(inst.operation, [out.find_bit(q).index for q in inst.qubits], [])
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
        return (
            CouplingMap.from_line(n_qubits),
            ["cx", "h", "x", "rz"],
            f"line_{n_qubits}",
        )
    if key.startswith("grid"):
        rows = max(2, int(n_qubits**0.5))
        cols = (n_qubits + rows - 1) // rows
        full_cm = CouplingMap.from_grid(rows, cols)
        if rows * cols == n_qubits:
            cm = full_cm
        elif n_qubits <= 1:
            cm = CouplingMap.from_line(n_qubits)
        else:
            # Grid was padded (rows*cols > n_qubits): keep only edges inside 0..n_qubits-1.
            edges = [
                (int(u), int(v))
                for (u, v) in full_cm.get_edges()
                if u < n_qubits and v < n_qubits
            ]
            cm = CouplingMap(edges)
            if cm.size() != n_qubits:
                # Defensive fallback so cm.size() always matches n_qubits exactly.
                cm = CouplingMap.from_line(n_qubits)
        return cm, ["cx", "h", "x", "rz"], f"grid_{rows}x{cols}"
    if key in {"ibm_heavy_hex", "heavy_hex", "ibm", "brisbane", "sherbrooke", "torino"}:
        from qiskit_ibm_runtime.fake_provider import (
            FakeBrisbane,
            FakeSherbrooke,
            FakeTorino,
        )

        cls = (
            FakeTorino
            if key == "torino"
            else FakeSherbrooke
            if key == "sherbrooke"
            else FakeBrisbane
        )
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
                cm = CouplingMap(list(g_new.edge_list()))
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


def phase_polynomial_positional_eligible(qa, qb) -> bool:
    """True iff a position-only phase-polynomial check is meaningful for ``qa`` vs ``qb``.

    Requires both circuits to have no ``TranspileLayout`` and identical qubit label order
    (same register names/indices in the same position order).
    """
    if (
        getattr(qa, "layout", None) is not None
        or getattr(qb, "layout", None) is not None
    ):
        return False
    return _positions_labels(qa) == _positions_labels(qb)


def verify_pair(orig, cand, max_unitary_qubits: int = 10) -> dict[str, Any]:
    """Label/layout-aware equivalence check.

    - If ``cand`` carries Qiskit ``TranspileLayout`` (from routing), extracts the exact
      logical unitary block via ``initial_index_layout`` / ``final_index_layout``.
    - Otherwise aligns qubits by ``(reg_name, index)`` label (falling back to position
      order when register labels differ).
    - Numerical decisions use the global-phase-aligned Frobenius relative error
      ``||U0 - exp(i*phi) U1||_F / sqrt(d) <= 1e-10`` (``phi = angle(Tr(U0^dag U1))``),
      which rejects small-angle perturbations such as ``rz(1e-4)`` vs identity.
    - Large circuits outside exact symbolic domains abstain with ``equivalent=None``.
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
                ov, frob_rel = _phase_aligned_frobenius_metrics(u0, u1)
                return {
                    "equivalent": bool(frob_rel <= _FROBENIUS_REL_TOL),
                    "method": "layout_aligned_unitary_block",
                    "overlap": ov,
                    "phase_aligned_frobenius_rel_error": frob_rel,
                    "tolerance": _FROBENIUS_REL_TOL,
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
            return {
                "equivalent": None,
                "method": "layout_check_error",
                "error": str(exc),
            }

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
        ov, frob_rel = _phase_aligned_frobenius_metrics(u0, u1)
        return {
            "equivalent": bool(frob_rel <= _FROBENIUS_REL_TOL),
            "method": mode,
            "overlap": ov,
            "phase_aligned_frobenius_rel_error": frob_rel,
            "tolerance": _FROBENIUS_REL_TOL,
        }

    # Large-n or mismatched-width path: only exact symbolic checks may return a verdict,
    # and position-only symbolic checks require aligned qubit label order with no layouts.
    labels_aligned = _positions_labels(qa) == _positions_labels(qb)
    no_layout_both = getattr(qa, "layout", None) is None and lay is None
    if no_layout_both and (labels_aligned or na != n_phys):
        try:
            from verification_suite.independent_equiv import exact_equivalent

            r = exact_equivalent(qa, qb)
            if r.get("supported") and r.get("equivalent") is not None:
                eq = bool(r["equivalent"])
                return {
                    "equivalent": eq,
                    "method": "exact_phase_polynomial_symbolic",
                    "overlap": 1.0 if eq else None,
                    "phase_aligned_frobenius_rel_error": 0.0 if eq else None,
                }
        except Exception:
            pass
    skipped_method = (
        "skipped_large_n_label_order_mismatch"
        if (no_layout_both and na == n_phys and not labels_aligned)
        else "skipped_large_n"
    )
    return {
        "equivalent": None,
        "method": skipped_method,
        "overlap": None,
        "n_qubits": na,
    }


def cmd_optimize(args: argparse.Namespace) -> int:
    from qiskit import qasm2, transpile

    qc_full = load_qasm_circuit(args.input)
    qc, had_meas = unitary_core(qc_full, strip_measurements=not args.keep_measurements)
    cm, basis, topo_name = build_topology(args.topology, qc.num_qubits)

    rows: list[dict[str, Any]] = []
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    two_q_gate_names = [g for g in (basis or ["cx"]) if g in ("cx", "ecr", "cz")]

    def record(
        method: str,
        tqc,
        wall_s: float,
        extra: dict[str, Any] | None = None,
        audit_basis: list[str] | None = None,
        audit_cm=None,
    ):
        ops_raw = tqc.count_ops()
        native_two_q = sum(int(ops_raw.get(g, 0)) for g in two_q_gate_names)
        audit = audit_two_qubit_ops(
            tqc,
            basis if audit_basis is None else audit_basis,
            cm if audit_cm is None else audit_cm,
        )
        item = {
            "method": method,
            "wall_s": round(wall_s, 6),
            "two_q_output_basis": native_two_q,
            "two_q_all_2q_ops": audit["two_q_all_2q_ops"],
            "non_basis_or_off_topology_2q": audit["non_basis_or_off_topology_2q"],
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

    # Baselines: Qiskit L3 (always), tzap O3 and pytket FPO when requested/available.
    methods = parse_methods(args.methods)
    if "qiskit_l3" in methods:
        t0 = time.perf_counter()
        tqc = transpile(
            qc,
            coupling_map=cm,
            basis_gates=basis,
            optimization_level=3,
            seed_transpiler=args.seed,
        )
        record("qiskit_l3", tqc, time.perf_counter() - t0)

    if "tzap" in methods:
        try:
            import tzap

            src_qasm = qasm2.dumps(
                transpile(
                    qc,
                    basis_gates=["cx", "x", "h", "s", "t", "tdg", "rz"],
                    optimization_level=0,
                )
            )
            t0 = time.perf_counter()
            res = tzap.optimize_qasm(src_qasm)
            wall = time.perf_counter() - t0
            qasm_txt = (
                res
                if isinstance(res, str)
                else getattr(res, "qasm", None) or getattr(res, "optimized_qasm", None)
            )
            if qasm_txt is None and hasattr(res, "__dict__"):
                for v in res.__dict__.values():
                    if isinstance(v, str) and "OPENQASM" in v:
                        qasm_txt = v
                        break
            cand = qasm2.loads(qasm_txt) if qasm_txt else None
            if cand is not None:
                tcand = transpile(
                    cand,
                    coupling_map=cm,
                    basis_gates=basis,
                    optimization_level=3,
                    seed_transpiler=args.seed,
                )
                record(
                    "tzap_o3_routed",
                    tcand,
                    time.perf_counter() - t0,
                    {"tzap_wall_s": round(wall, 6)},
                )
        except Exception as exc:  # noqa: BLE001
            rows.append(
                {"method": "tzap_o3_routed", "error": f"{type(exc).__name__}: {exc}"}
            )

    for m in methods:
        if m in ("qiskit_l3", "tzap"):
            continue
        t0 = time.perf_counter()
        try:
            if m == "hybrid":
                from src.hybrid_opt import optimize_circuit

                h_spec = _hybrid_topology_spec(topo_name, cm, basis, qc.num_qubits)
                res = optimize_circuit(qc, h_spec, budget_s=args.budget, seed=args.seed)
                tqc = res.circuit
                item_eq = None
                try:
                    from src.hybrid_opt.equiv import verify_routed_equivalence

                    ok, meth, ov = verify_routed_equivalence(
                        qc, tqc, res.initial_layout, res.final_layout
                    )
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
                    audit_basis=list(h_spec.basis_gates),
                    audit_cm=h_spec.coupling_map,
                )
            elif m == "phase":
                from src.phaseopt.pass_api import optimize_phase_blocks

                cand = optimize_phase_blocks(
                    qc, coupling_map=cm, seed=args.seed, budget_s=args.budget
                )
                tqc = transpile(
                    cand,
                    coupling_map=cm,
                    basis_gates=basis,
                    optimization_level=3,
                    seed_transpiler=args.seed,
                )
                wall_p = time.perf_counter() - t0
                record(
                    "phase",
                    tqc,
                    wall_p,
                    {
                        "budget_s_requested": float(args.budget),
                        "budget_wall_exceeded": bool(wall_p > args.budget * 1.05),
                    },
                )
            else:
                rows.append({"method": m, "error": f"unknown method {m}"})
        except Exception as exc:  # noqa: BLE001
            rows.append(
                {
                    "method": m,
                    "error": f"{type(exc).__name__}: {exc}",
                    "wall_s": round(time.perf_counter() - t0, 6),
                }
            )

    summary = {
        "input": str(Path(args.input).resolve()),
        "num_qubits": qc.num_qubits,
        "had_terminal_measurement": had_meas,
        "measurements_kept": args.keep_measurements,
        "topology": topo_name,
        "seed": args.seed,
        "rows": rows,
    }
    (out_dir / "result.json").write_text(
        json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8"
    )
    for r in rows:
        if "error" in r:
            print(f"{r['method']:<18} ERROR {r['error'][:100]}")
        else:
            eq = (
                r["equiv"].get("equivalent")
                if isinstance(r.get("equiv"), dict)
                else r.get("equiv")
            )
            print(
                f"{r['method']:<18} twoq={r['two_q_output_basis']:<6} total={r['total_gates']:<6} "
                f"depth={r['depth']:<6} wall={r['wall_s']:.3f}s equiv={eq}"
            )
    return 0


def cmd_verify_equiv(args: argparse.Namespace) -> int:
    qa = load_qasm_circuit(args.a)
    qb = load_qasm_circuit(args.b)
    res = verify_pair(qa, qb, max_unitary_qubits=12)
    # Position-only exact phase-polynomial check is only valid when neither circuit carries a
    # TranspileLayout and qubit label order matches position order on both sides.
    phase_poly_eligible = phase_polynomial_positional_eligible(qa, qb)
    if phase_poly_eligible:
        try:
            from src.benchmarks.equivalence import check_phase_polynomial_equivalence

            pp = check_phase_polynomial_equivalence(qa, qb, raise_on_unsupported=False)
            res["phase_polynomial_exact"] = pp
            res["phase_polynomial_exact_scope"] = "position_aligned_no_layout"
        except Exception as exc:  # noqa: BLE001
            res["phase_polynomial_exact"] = None
            res["phase_polynomial_exact_scope"] = f"error: {type(exc).__name__}: {exc}"
    else:
        res["phase_polynomial_exact"] = None
        res["phase_polynomial_exact_scope"] = "skipped_layout_or_label_order_mismatch"
    print(json.dumps(res, indent=2, default=str))
    ok = res.get("equivalent") is True
    if phase_poly_eligible and res.get("phase_polynomial_exact") is True:
        ok = True
    return 0 if ok else 2


def _circuit_from_gates(num_qubits: int, gates):
    """Build a Qiskit circuit from ``(name, qubits, angle)`` tuples or StateGate-like objects."""
    from qiskit import QuantumCircuit
    from qiskit.circuit.library.standard_gates import get_standard_gate_name_mapping

    qc = QuantumCircuit(int(num_qubits))
    mapping = get_standard_gate_name_mapping()
    for entry in gates:
        if isinstance(entry, tuple):
            name = str(entry[0])
            qs = [int(q) for q in entry[1]]
            angle = entry[2] if len(entry) > 2 else None
        else:
            name = str(entry.name)
            qs = [int(q) for q in entry.qubits]
            angle = getattr(entry, "angle", None)
        if name in _BARRIER_LIKE:
            continue
        if name in ("rx", "ry", "rz", "p", "u1"):
            cls = type(mapping[name])
            qc.append(cls(float(angle if angle is not None else 0.0)), qs)
        elif name in ("u", "u2", "u3"):
            raise ValueError(
                f"gate {name} has a multi-parameter template unsupported by window verification"
            )
        else:
            gate = mapping.get(name)
            if gate is None:
                raise ValueError(
                    f"gate {name} cannot be reconstructed for verification"
                )
            qc.append(gate, qs)
    return qc


def _verify_window_equivalence(win_gates, out_gates) -> dict[str, Any]:
    """Verify engine output gates against the input window unitary.

    Uses Operator-based phase-aligned Frobenius comparison when the touched qubit width is
    <= 10 (abstains with ``verified_unitary_equivalent=None`` otherwise), never claiming
    equivalence it could not check.
    """
    max_idx = -1
    for name, qs, _ang in win_gates:
        for q in qs:
            max_idx = max(max_idx, int(q))
    for g in out_gates:
        for q in getattr(g, "qubits", ()) or ():
            max_idx = max(max_idx, int(q))
    nq = max(1, max_idx + 1)
    out: dict[str, Any] = {
        "verified_unitary_equivalent": None,
        "verification_method": "unavailable",
        "verification_n_qubits": nq,
        "verification_overlap": None,
        "verification_phase_aligned_frobenius_rel_error": None,
    }
    try:
        win_entries = [
            (str(n), tuple(int(q) for q in qs), ang) for (n, qs, ang) in win_gates
        ]
        out_entries = [
            (str(g.name), tuple(int(q) for q in g.qubits), getattr(g, "angle", None))
            for g in out_gates
        ]
        qc_win = _circuit_from_gates(nq, win_entries)
        qc_out = _circuit_from_gates(nq, out_entries)
    except Exception as exc:  # noqa: BLE001
        out["verification_error"] = f"{type(exc).__name__}: {exc}"
        return out

    if nq <= 10:
        from qiskit.quantum_info import Operator

        u0 = Operator(qc_win).data
        u1 = Operator(qc_out).data
        ov, frob_rel = _phase_aligned_frobenius_metrics(u0, u1)
        out.update(
            {
                "verified_unitary_equivalent": bool(frob_rel <= _FROBENIUS_REL_TOL),
                "verification_method": "operator_phase_aligned_frobenius",
                "verification_overlap": ov,
                "verification_phase_aligned_frobenius_rel_error": frob_rel,
            }
        )
        return out

    try:
        from verification_suite.independent_equiv import exact_equivalent

        r = exact_equivalent(qc_win, qc_out)
        if r.get("supported") and r.get("equivalent") is not None:
            eq = bool(r["equivalent"])
            out.update(
                {
                    "verified_unitary_equivalent": eq,
                    "verification_method": "exact_phase_polynomial_symbolic",
                    "verification_overlap": 1.0 if eq else None,
                }
            )
            return out
    except Exception as exc:  # noqa: BLE001
        out["verification_error"] = f"{type(exc).__name__}: {exc}"
    out["verification_method"] = "skipped_nq_gt_10"
    return out


def _search_window_error_payload(
    args: argparse.Namespace, error: str, detail: str
) -> dict[str, Any]:
    return {
        "input": getattr(args, "input", None),
        "error": error,
        "detail": detail,
        "verified_unitary_equivalent": False,
    }


def cmd_search_window(args: argparse.Namespace) -> int:
    from src.engine.rules import load_quartz_rules, load_discovered_rules

    qc_full = load_qasm_circuit(args.input)
    if any(inst.operation.name == "reset" for inst in qc_full.data):
        payload = _search_window_error_payload(
            args,
            "reset_instruction_rejected",
            "search-window requires a pure unitary circuit; reset is not supported",
        )
        print(json.dumps(payload, indent=2, default=str))
        return 2
    qc_core, had_measure = unitary_core(qc_full, strip_measurements=True)
    if any(inst.operation.name == "measure" for inst in qc_core.data):
        payload = _search_window_error_payload(
            args,
            "mid_circuit_measure_rejected",
            "only terminal measurements can be stripped; mid-circuit measurements are not supported",
        )
        payload["had_measurement"] = bool(had_measure)
        print(json.dumps(payload, indent=2, default=str))
        return 2
    if any(getattr(inst, "clbits", None) for inst in qc_core.data):
        payload = _search_window_error_payload(
            args,
            "classical_control_rejected",
            "classical conditionals/measurements are outside the unitary search domain",
        )
        print(json.dumps(payload, indent=2, default=str))
        return 2

    from qiskit import transpile

    qc = transpile(
        qc_core,
        basis_gates=["h", "x", "rz", "cx", "s", "t", "cz"],
        optimization_level=0,
    )
    gates = []
    for inst in qc.data:
        name = inst.operation.name
        if name in _BARRIER_LIKE:
            continue
        if name in ("measure", "reset"):
            payload = _search_window_error_payload(
                args,
                "non_unitary_instruction_after_transpile",
                f"unexpected {name} instruction survived unitary preparation",
            )
            print(json.dumps(payload, indent=2, default=str))
            return 2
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
    out_gates = list(getattr(res, "best_gates", ()) or ())
    verification = _verify_window_equivalence(win, out_gates)
    payload = {
        "input": args.input,
        "start": args.start,
        "width": len(win),
        "rules": args.rules,
        "num_rules": len(rules),
        "method": args.method,
        "had_terminal_measurement_stripped": bool(had_measure),
        "result": res.to_dict() if hasattr(res, "to_dict") else str(res),
        **verification,
    }
    print(json.dumps(payload, indent=2, default=str))
    verified = verification.get("verified_unitary_equivalent")
    if verified is True:
        return 0
    return 3 if verified is False else 4


def cmd_benchmark(args: argparse.Namespace) -> int:
    import csv

    suite_path = Path(args.suite)
    entries = json.loads(suite_path.read_text(encoding="utf-8"))
    if isinstance(entries, dict):
        entries = (
            entries.get("circuits")
            or entries.get("entries")
            or entries.get("suite")
            or []
        )
    if args.limit and args.limit > 0:
        entries = entries[: args.limit]
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows_path = out_dir / "benchmark_rows.csv"
    import baselines.load_suite as ls  # type: ignore  # noqa: F401

    results: list[dict[str, Any]] = []
    for i, entry in enumerate(entries):
        try:
            qc_full = (
                ls.load_suite_circuit(entry)
                if hasattr(ls, "load_suite_circuit")
                else None
            )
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
            base_qc = transpile(
                qc,
                coupling_map=cm,
                basis_gates=basis,
                optimization_level=3,
                seed_transpiler=args.seed,
            )
            base_wall = time.perf_counter() - t0
            base_two_q = sum(
                int(base_qc.count_ops().get(g, 0)) for g in two_q_gate_names
            )
            base_audit = audit_two_qubit_ops(base_qc, basis, cm)
            results.append(
                {
                    "index": i,
                    "family": entry.get("family", ""),
                    "num_qubits": qc.num_qubits,
                    "topology": topo_name,
                    "method": "qiskit_l3",
                    "two_q": base_two_q,
                    "two_q_all_2q_ops": base_audit["two_q_all_2q_ops"],
                    "non_basis_or_off_topology_2q": base_audit[
                        "non_basis_or_off_topology_2q"
                    ],
                    "equiv_ok": verify_pair(qc, base_qc).get("equivalent"),
                    "budget_s": None,
                    "budget_wall_exceeded": False,
                    "wall_s": round(base_wall, 4),
                }
            )
            for m in parse_methods(args.methods):
                if m == "qiskit_l3":
                    continue  # baseline row above is the qiskit_l3 result
                t1 = time.perf_counter()
                h_spec = None
                try:
                    if m == "hybrid":
                        from src.hybrid_opt import optimize_circuit

                        h_spec = _hybrid_topology_spec(
                            topo_name, cm, basis, qc.num_qubits
                        )
                        res = optimize_circuit(
                            qc, h_spec, budget_s=args.budget, seed=args.seed
                        )
                        # optimize_circuit already returns a routed circuit on h_spec; never re-route blindly.
                        tqc = res.circuit
                    elif m == "phase":
                        from src.phaseopt.pass_api import optimize_phase_blocks

                        cand = optimize_phase_blocks(
                            qc, coupling_map=cm, seed=args.seed, budget_s=args.budget
                        )
                        tqc = transpile(
                            cand,
                            coupling_map=cm,
                            basis_gates=basis,
                            optimization_level=3,
                            seed_transpiler=args.seed,
                        )
                    elif m == "tzap":
                        import tzap
                        from qiskit import qasm2

                        flat = transpile(
                            qc,
                            basis_gates=["cx", "x", "h", "s", "t", "tdg", "rz"],
                            optimization_level=1,
                        )
                        res_t = tzap.optimize_qasm(qasm2.dumps(flat))
                        qtxt = res_t if isinstance(res_t, str) else res_t.qasm
                        tqc = transpile(
                            qasm2.loads(qtxt),
                            coupling_map=cm,
                            basis_gates=basis,
                            optimization_level=3,
                            seed_transpiler=args.seed,
                        )
                    else:
                        raise ValueError(f"unknown method {m}")
                    wall_m = time.perf_counter() - t1
                    eq_val = None
                    if m == "hybrid":
                        try:
                            from src.hybrid_opt.equiv import verify_routed_equivalence

                            ok, _, _ = verify_routed_equivalence(
                                qc, tqc, res.initial_layout, res.final_layout
                            )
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
                    aud_basis = (
                        list(h_spec.basis_gates) if h_spec is not None else basis
                    )
                    aud_cm = h_spec.coupling_map if h_spec is not None else cm
                    audit = audit_two_qubit_ops(tqc, aud_basis, aud_cm)
                    results.append(
                        {
                            "index": i,
                            "family": entry.get("family", ""),
                            "num_qubits": qc.num_qubits,
                            "topology": topo_name,
                            "method": m,
                            "two_q": sum(
                                int(tqc.count_ops().get(g, 0)) for g in two_q_gate_names
                            ),
                            "two_q_all_2q_ops": audit["two_q_all_2q_ops"],
                            "non_basis_or_off_topology_2q": audit[
                                "non_basis_or_off_topology_2q"
                            ],
                            "equiv_ok": eq_val,
                            "budget_s": float(args.budget),
                            "budget_wall_exceeded": bool(wall_m > args.budget * 1.05),
                            "wall_s": round(wall_m, 4),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        {
                            "index": i,
                            "topology": topo_name,
                            "method": m,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
        if (i + 1) % 10 == 0:
            print(f"[benchmark] {i + 1}/{len(entries)} circuits done", flush=True)

    keys = sorted({k for r in results for k in r.keys()})
    with rows_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    # Verified paired W/T/L summary against qiskit_l3 on same (index, topology)
    ref_map = {
        (r["index"], r["topology"]): r["two_q"]
        for r in results
        if r.get("method") == "qiskit_l3" and r.get("equiv_ok") is True and "two_q" in r
    }
    comp_summary: dict[str, Any] = {}
    for r in results:
        if r.get("method") in (None, "qiskit_l3") or "error" in r:
            continue
        key = (r["index"], r["topology"])
        if r.get("equiv_ok") is not True or key not in ref_map:
            continue
        mname = r["method"]
        slot = comp_summary.setdefault(
            mname,
            {
                "n_equiv_ok_paired": 0,
                "W": 0,
                "T": 0,
                "L": 0,
                "sum_diff_cand_minus_qiskit_l3": 0,
            },
        )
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
    (out_dir / "benchmark_summary.json").write_text(
        json.dumps(summary_out, indent=2, default=str) + "\n", encoding="utf-8"
    )
    print(f"[benchmark] wrote {len(results)} rows -> {rows_path}")
    print(json.dumps(summary_out, indent=2, default=str))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qreach",
        description="Quantum circuit optimization and verified benchmark CLI",
    )
    sub = p.add_subparsers(dest="command", required=True)

    po = sub.add_parser(
        "optimize", help="Optimize a QASM circuit and compare with strong baselines"
    )
    po.add_argument("--input", required=True, help="Input OpenQASM 2 or 3 file")
    po.add_argument(
        "--methods",
        default="qiskit_l3,tzap,hybrid,phase",
        help="Comma-separated methods or 'all'",
    )
    po.add_argument(
        "--topology",
        default="line",
        help="full | line | grid | ibm_heavy_hex | brisbane | torino",
    )
    po.add_argument(
        "--budget",
        type=float,
        default=5.0,
        help="Per-method wall-clock budget in seconds",
    )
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

    pv = sub.add_parser(
        "verify-equiv", help="Label-aligned unitary equivalence check between two QASMs"
    )
    pv.add_argument("--a", required=True)
    pv.add_argument("--b", required=True)
    pv.set_defaults(func=cmd_verify_equiv)

    ps = sub.add_parser(
        "search-window", help="Run native rewrite search engine on a QASM window"
    )
    ps.add_argument("--input", required=True)
    ps.add_argument("--start", type=int, default=0)
    ps.add_argument("--width", type=int, default=10)
    ps.add_argument("--method", default="beam", help="bfs | beam | ida | sa")
    ps.add_argument(
        "--rules", default="combined", choices=["quartz", "discovered", "combined"]
    )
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
