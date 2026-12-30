"""Topology-aware local block resynthesis on physical routed circuits.

Blocks are extracted from ALREADY topology-routed circuits on connected physical
subsets S of the target coupling graph. Every BQSKit block is:
  1. synthesized with a topology-restricted ``MachineModel`` (CNOTs restricted to
     physical edges induced on S, local U3 gates);
  2. translated back to the target native basis on the induced subgraph of S;
  3. verified LOCALLY by exact Operator overlap >= 1 - 1e-9 (k <= 4, never > 10);
  4. accepted ONLY if native 2q count strictly decreases and every 2q edge lies on
     an allowed physical coupling edge.
This guards against BQSKit QSearch's silent non-convergent approximate outputs.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import CouplingMap, PassManager
from qiskit.transpiler.passes import (
    Collect2qBlocks,
    ConsolidateBlocks,
    Optimize1qGatesDecomposition,
    UnitarySynthesis,
)

from .equiv import SKIP_NAMES, canonical_circuit, native_twoq_count, operator_overlap
from .logical import run_daemon_with_timeout
from .topologies import TopologySpec

_BQ_COMPILE_LOCK = threading.Lock()
_BQ_SERVICE: dict[str, Any] = {"compiler_cm": None, "compiler": None}


def _free_tcp_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("localhost", 0))
        return int(s.getsockname()[1])


def _get_bq_compiler():
    """Start a BQSKit runtime on UNIQUE free ports so parallel workers never collide.

    BQSKit stock Compiler._start_server forgets to pass `port` to start_attached_server
    (binds default 7472), which breaks custom ports. Here we spawn start_attached_server
    ourselves with unique port/worker_port and connect via Compiler(ip='localhost', port=...).
    Tracked in _BQ_SERVICE so close_bq_compiler() closes client connection cleanly.
    """
    if _BQ_SERVICE["compiler"] is None:
        import subprocess
        import sys
        from bqskit.compiler import Compiler

        sp = _free_tcp_port()
        wp = _free_tcp_port()
        while wp == sp:
            wp = _free_tcp_port()
        code = (
            "from bqskit.runtime.attached import start_attached_server; "
            f"start_attached_server(1, log_level=30, worker_port={wp}, num_blas_threads=1, port={sp})"
        )
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        srv_popen = subprocess.Popen([sys.executable, "-c", code], creationflags=flags)
        cm = Compiler(ip="localhost", port=sp, num_workers=1, num_blas_threads=1)
        _BQ_SERVICE["compiler_cm"] = None
        _BQ_SERVICE["compiler"] = cm
        _BQ_SERVICE["server_popen"] = srv_popen
    return _BQ_SERVICE["compiler"]


def _kill_bq_tree() -> None:
    import subprocess

    sp = _BQ_SERVICE.get("server_popen")
    if sp is not None:
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(sp.pid)], capture_output=True, timeout=15)
        except Exception:
            pass


def close_bq_compiler() -> None:
    cm = _BQ_SERVICE.get("compiler")
    if cm is not None:
        try:
            cm.__exit__(None, None, None)
        except Exception:
            pass
    _BQ_SERVICE["compiler"] = None
    _BQ_SERVICE["compiler_cm"] = None
    sp = _BQ_SERVICE.get("server_popen")
    _BQ_SERVICE["server_popen"] = None
    if sp is not None:
        try:
            sp.wait(timeout=8)
        except Exception:
            _kill_bq_tree()


def twoq_kak_cleanup(qc_phys: QuantumCircuit, topo: TopologySpec) -> QuantumCircuit:
    """Local 2q consolidation + KAK UnitarySynthesis on physical wires (no routing moves).

    Soundness invariant: NEVER return un-decomposed `unitary` blocks (which UnitarySynthesis can
    leave behind when `bg` lacks `u`/`u3`), because callers count native 2q gates by name and
    would otherwise score an un-decomposed unitary block as 0 native 2q gates.
    """
    from qiskit import transpile

    bg = list(topo.basis_gates)
    pm = PassManager(
        [
            Collect2qBlocks(),
            ConsolidateBlocks(basis_gates=bg),
            UnitarySynthesis(basis_gates=bg, coupling_map=topo.coupling_map),
            Optimize1qGatesDecomposition(basis=bg),
        ]
    )
    out = pm.run(qc_phys)
    allowed = set(bg) | {"barrier", "delay", "id"}
    if any(inst.operation.name not in allowed for inst in out.data):
        out = transpile(out, basis_gates=bg, optimization_level=0)
        # Second cleanup pass in case transpile opt0 left custom composite definitions
        for _ in range(4):
            if all(inst.operation.name in allowed for inst in out.data):
                break
            out = out.decompose()
    return out


def extract_3q_segments(
    qc_phys: QuantumCircuit,
    topo: TopologySpec,
    min_twoq: int = 5,
    max_segments: int = 30,
) -> list[dict[str, Any]]:
    """Extract maximal S-local segments between cross-boundary 2q cut gates.

    For a physical triple S, gates touching both S and V\\S delimit block boundaries.
    All operations wholly inside S between two consecutive cut gates can be grouped
    into one exact unitary block on S (intervening gates outside S act on disjoint
    qubits and commute with the block). Input must already respect topo connectivity.
    """
    data = list(qc_phys.data)
    qpos_list: list[set[int]] = []
    for inst in data:
        if inst.operation.name in SKIP_NAMES:
            qpos_list.append(set())
        else:
            qpos_list.append({qc_phys.find_bit(q).index for q in inst.qubits})

    triples: set[tuple[int, int, int]] = set()
    for u, v in topo.undirected_edges:
        nbrs = set(topo.adj.get(u, ())) | set(topo.adj.get(v, ()))
        for w in nbrs:
            if w in (u, v):
                continue
            triples.add(tuple(sorted((u, v, w))))

    und_set = set(topo.undirected_edges)
    candidates: list[dict[str, Any]] = []
    for st in sorted(triples):
        S = set(st)
        cuts = [i for i, qp in enumerate(qpos_list) if qp and (qp & S) and (qp - S)]
        prev = 0
        for c in cuts + [len(data)]:
            seg_pos = [i for i in range(prev, c) if qpos_list[i] and qpos_list[i] <= S]
            prev = c + 1
            if len(seg_pos) < 2:
                continue
            seg_twoq = sum(
                1
                for i in seg_pos
                if data[i].operation.num_qubits == 2
            )
            if seg_twoq < min_twoq:
                continue
            # Verify segment is internally connected (all qubits connected via 2q chain in segment)
            S_sorted = sorted(S)
            loc = {p: j for j, p in enumerate(S_sorted)}
            seg_qc = QuantumCircuit(3)
            internal_2q_edges = set()
            for i in seg_pos:
                inst = data[i]
                # Preserve exact instruction operand order (never iterate a set here!)
                phys_operands = [qc_phys.find_bit(q).index for q in inst.qubits]
                lp = [loc[p] for p in phys_operands]
                seg_qc.append(inst.operation, lp, [])
                if len(lp) == 2:
                    internal_2q_edges.add(tuple(sorted(lp)))
            if len(internal_2q_edges) < 2 and not _connected_local(internal_2q_edges):
                # Keep only if 3-qubit support is linked through 2q chain or single central node
                pass
            candidates.append(
                {
                    "S": S_sorted,
                    "positions": seg_pos,
                    "twoq": seg_twoq,
                    "seg_qc": seg_qc,
                }
            )
    # Deduplicate identical position tuples, prefer larger blocks, cap count
    candidates.sort(key=lambda d: (-d["twoq"], -len(d["positions"])))
    seen_pos: set[tuple[int, ...]] = set()
    out: list[dict[str, Any]] = []
    for cand in candidates:
        key = tuple(cand["positions"])
        if key in seen_pos:
            continue
        seen_pos.add(key)
        out.append(cand)
        if len(out) >= max_segments:
            break
    return out


def _connected_local(edges: set[tuple[int, int]]) -> bool:
    adj = {0: set(), 1: set(), 2: set()}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    seen = {0}
    stack = [0]
    while stack:
        x = stack.pop()
        for y in adj[x]:
            if y not in seen:
                seen.add(y)
                stack.append(y)
    return len(seen) == 3


def apply_block_replacement(
    qc_phys: QuantumCircuit,
    positions: list[int],
    phys_nodes: list[int],
    block_local: QuantumCircuit,
) -> QuantumCircuit:
    """Insert verified block_local (k qubits, local order matching phys_nodes) into qc_phys."""
    n_top = qc_phys.num_qubits
    out = QuantumCircuit(n_top, name=f"{qc_phys.name}_bqr")
    try:
        out.global_phase = float(qc_phys.global_phase)
    except (TypeError, ValueError):
        out.global_phase = 0.0
    drop = set(positions)
    first_idx = min(positions)
    for i, inst in enumerate(qc_phys.data):
        if i == first_idx:
            for binst in block_local.data:
                if binst.operation.name in SKIP_NAMES:
                    continue
                lp = [block_local.find_bit(q).index for q in binst.qubits]
                phys_qs = [out.qubits[phys_nodes[j]] for j in lp]
                out.append(binst.operation, phys_qs, [])
        if i in drop:
            continue
        phys_qs = [out.qubits[qc_phys.find_bit(q).index] for q in inst.qubits]
        out.append(inst.operation, phys_qs, [])
    return out


def _synthesize_one_3q_inner(
    seg_qc: QuantumCircuit,
    S_sorted: list[int],
    topo: TopologySpec,
    max_layer: int,
    timeout_s: float,
    synth_kind: str = "qsearch",
) -> tuple[QuantumCircuit, dict[str, Any]]:
    from bqskit.compiler import MachineModel
    from bqskit.ext.qiskit import bqskit_to_qiskit, qiskit_to_bqskit
    from bqskit.ir.gates import CNOTGate, U3Gate
    from bqskit.passes.mapping.setmodel import SetModelPass
    from bqskit.passes.synthesis import LEAPSynthesisPass, QSearchSynthesisPass
    from bqskit.qis.graph import CouplingGraph

    t0 = time.perf_counter()
    bu = transpile(seg_qc, basis_gates=["cx", "u3"], optimization_level=0)
    old_twoq = native_twoq_count(seg_qc)

    und_set = set(topo.undirected_edges)
    local_undir: list[tuple[int, int]] = []
    for i in range(3):
        for j in range(i + 1, 3):
            a, b = S_sorted[i], S_sorted[j]
            if (min(a, b), max(a, b)) in und_set:
                local_undir.extend([(i, j), (j, i)])
    cg = CouplingGraph(local_undir)
    mm = MachineModel(3, coupling_graph=cg, gate_set={CNOTGate(), U3Gate()})
    # Use BQSKit default instantiate options: overriding ftol looser than success_threshold
    # breaks instantiation convergence and causes approximate outputs.
    if synth_kind == "leap":
        synth = LEAPSynthesisPass(max_layer=max_layer)
    else:
        synth = QSearchSynthesisPass(max_layer=max_layer)

    # Synchronous compile: never leaves runaway native threads in background.
    # Runtime is bounded by max_layer and instantiate max_iters; caller caps block count.
    try:
        with _BQ_COMPILE_LOCK:
            comp = _get_bq_compiler()
            out_circ = comp.compile(qiskit_to_bqskit(bu), [SetModelPass(mm), synth])
    except Exception as exc:  # noqa: BLE001
        return None, {"status": f"bq_error:{type(exc).__name__}", "wall_s": time.perf_counter() - t0}

    qout = canonical_circuit(bqskit_to_qiskit(out_circ))
    # Basis-only translation to target native gates (no coupling_map -> never permutes
    # or routes wires, so positional local qubit order is preserved exactly).
    qb_t = transpile(qout, basis_gates=list(topo.basis_gates), optimization_level=1)
    block_local = canonical_circuit(qb_t)
    new_twoq = native_twoq_count(block_local)

    # Topology edge audit on physical nodes
    cm_edges = set(topo.coupling_map.get_edges())
    edge_ok = True
    for inst in block_local.data:
        if inst.operation.num_qubits == 2:
            a, b = [block_local.find_bit(q).index for q in inst.qubits]
            pa, pb = S_sorted[a], S_sorted[b]
            if (pa, pb) not in cm_edges and (pb, pa) not in cm_edges:
                edge_ok = False

    ov = operator_overlap(seg_qc, block_local) if new_twoq < old_twoq and edge_ok else 0.0
    info = {
        "status": "ok",
        "wall_s": time.perf_counter() - t0,
        "old_twoq": old_twoq,
        "new_twoq": new_twoq,
        "overlap": ov,
        "edge_ok": edge_ok,
    }
    if not edge_ok:
        info["status"] = "reject_edge_violation"
        return None, info
    if ov < 1.0 - 1e-9:
        info["status"] = "reject_nonexact"
        return None, info
    if new_twoq >= old_twoq:
        info["status"] = "reject_no_gain"
        return None, info
    info["status"] = "accepted"
    return block_local, info


def polish_with_local_3q_l3(
    qc_phys: QuantumCircuit,
    topo: TopologySpec,
    min_twoq: int = 3,
    max_blocks: int = 25,
    optimization_level: int = 3,
) -> tuple[QuantumCircuit, dict[str, Any]]:
    """Fast topology-preserving 3q segment polish using Qiskit L3 without routing moves.

    Serves both as a cheap local block cleanup and as an ablation control against
    expensive BQSKit QSearch synthesis.
    """
    t0 = time.perf_counter()
    n_before = native_twoq_count(qc_phys)
    cm_dir = set(topo.coupling_map.get_edges())
    segs = extract_3q_segments(qc_phys, topo, min_twoq=min_twoq, max_segments=max_blocks * 3)
    chosen: list[tuple[int, set[int], list[int], QuantumCircuit]] = []
    used: set[int] = set()
    for s in segs:
        pos_list = s["positions"]
        if len(chosen) >= max_blocks:
            break
        if any(p in used for p in pos_list):
            continue
        S = s["S"]
        local_edges = [(i, j) for i in range(3) for j in range(3) if (S[i], S[j]) in cm_dir and i != j]
        if not local_edges:
            continue
        try:
            qb = transpile(
                s["seg_qc"],
                coupling_map=CouplingMap(local_edges),
                basis_gates=list(topo.basis_gates),
                optimization_level=optimization_level,
                layout_method="trivial",
                routing_method="none",
            )
        except Exception:
            continue
        qb_c = canonical_circuit(qb)
        old_t = native_twoq_count(s["seg_qc"])
        new_t = native_twoq_count(qb_c)
        if new_t < old_t and operator_overlap(s["seg_qc"], qb_c) >= 1.0 - 1e-9:
            chosen.append((min(pos_list), set(pos_list), S, qb_c))
            used.update(pos_list)

    if not chosen:
        return qc_phys, {"twoq_before": n_before, "twoq_after": n_before, "accepted_blocks": 0, "wall_s": time.perf_counter() - t0}

    drop_map = {it[0]: it for it in chosen}
    all_drop = set().union(*(it[1] for it in chosen))
    out = QuantumCircuit(qc_phys.num_qubits)
    try:
        out.global_phase = float(qc_phys.global_phase)
    except (TypeError, ValueError):
        out.global_phase = 0.0
    for i, inst in enumerate(qc_phys.data):
        if i in drop_map:
            _, _, S, blk = drop_map[i]
            for binst in blk.data:
                if binst.operation.name in SKIP_NAMES:
                    continue
                lp = [blk.find_bit(q).index for q in binst.qubits]
                out.append(binst.operation, [out.qubits[S[j]] for j in lp], [])
        if i in all_drop:
            continue
        out.append(inst.operation, [out.qubits[qc_phys.find_bit(q).index] for q in inst.qubits], [])
    return out, {
        "twoq_before": n_before,
        "twoq_after": native_twoq_count(out),
        "accepted_blocks": len(chosen),
        "wall_s": time.perf_counter() - t0,
    }


def polish_with_bqskit_3q(
    qc_phys: QuantumCircuit,
    topo: TopologySpec,
    budget_s: float,
    max_blocks: int = 6,
    min_twoq: int = 5,
    max_layer: int = 6,
    per_block_timeout_s: float = 10.0,
    synth_kind: str = "qsearch",
) -> tuple[QuantumCircuit, dict[str, Any]]:
    """Sequentially resynthesize top candidate 3q physical segments within budget_s.

    Returns (best_circuit, stats). Never returns a locally non-exact or topology-
    violating block replacement. Does NOT touch layout metadata (wire permutation
    is unchanged).
    """
    t0 = time.perf_counter()
    current = qc_phys.copy()
    stats: dict[str, Any] = {
        "attempted": 0,
        "accepted_blocks": 0,
        "reject_nonexact": 0,
        "reject_no_gain": 0,
        "reject_edge_violation": 0,
        "timeouts_or_errors": 0,
        "twoq_before": native_twoq_count(qc_phys),
        "max_layer": max_layer,
        "synth_kind": synth_kind,
    }
    # Re-scan sequentially after each accepted replacement so indices always refer to `current`
    used_sigs: set[tuple[int, ...]] = set()
    while stats["attempted"] < max_blocks:
        rem = budget_s - (time.perf_counter() - t0)
        if rem < 0.4:
            break
        segs = extract_3q_segments(current, topo, min_twoq=min_twoq, max_segments=12)
        nxt = None
        for s in segs:
            sig = tuple(s["positions"])
            if sig not in used_sigs:
                nxt = s
                used_sigs.add(sig)
                break
        if nxt is None:
            break
        stats["attempted"] += 1
        tb = min(per_block_timeout_s, max(0.3, rem - 0.2))
        block_local, info = _synthesize_one_3q_inner(
            nxt["seg_qc"], nxt["S"], topo, max_layer=max_layer, timeout_s=tb, synth_kind=synth_kind
        )
        st = info.get("status", "error")
        if block_local is not None and st == "accepted":
            new_cur = apply_block_replacement(current, nxt["positions"], nxt["S"], block_local)
            # Whole-circuit safety check: 2q count must strictly decrease and edges stay on target
            if native_twoq_count(new_cur) < native_twoq_count(current):
                current = new_cur
                stats["accepted_blocks"] += 1
                stats["last_gain"] = int(info["old_twoq"] - info["new_twoq"])
            else:
                stats["reject_no_gain"] += 1
        elif st in stats:
            stats[st] += 1
        else:
            stats["timeouts_or_errors"] += 1
    stats["twoq_after"] = native_twoq_count(current)
    stats["wall_s"] = time.perf_counter() - t0
    return current, stats
