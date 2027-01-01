"""Whole-circuit pass API for phase polynomial / CNOT block optimization.

Splits a circuit into maximal Hadamard-free phase blocks (flushed at any
non-supported gate such as H/measurement/control), synthesizes candidate
replacements via ``coords_engine.generate_block_candidates``, and only replaces
a block when its logical CNOT count strictly decreases and symbolic phase-
polynomial equivalence (masks, flips, phase coefficients, global phase) holds.
"""

from __future__ import annotations

import math
import time

from qiskit import QuantumCircuit
from qiskit.transpiler import CouplingMap

from .polynomial import SUPPORTED_BLOCK_GATES, TWO_PI
from .synthesize import TopologyGraph

_HEAVY_EDGES_CACHE = None


def _heavy_hex_undirected_edges():
    global _HEAVY_EDGES_CACHE
    if _HEAVY_EDGES_CACHE is None:
        import networkx as nx
        from qiskit_ibm_runtime.fake_provider import FakeBrisbane

        g = nx.Graph()
        for u, v in FakeBrisbane().coupling_map.get_edges():
            g.add_edge(int(u), int(v))
        _HEAVY_EDGES_CACHE = g
    return _HEAVY_EDGES_CACHE


def build_topology_edges(topology: str, n: int) -> list[tuple[int, int]]:
    """Undirected connected N-node topology edge list on labels 0..n-1."""
    t = (topology or "line").lower().replace("_", "-")
    if t == "line":
        return [(i, i + 1) for i in range(n - 1)]
    if t in ("grid", "2d-grid", "square-grid"):
        c = max(1, int(math.ceil(math.sqrt(n))))
        coords = [(i // c, i % c) for i in range(n)]
        index = {xy: i for i, xy in enumerate(coords)}
        edges = []
        for i, (r, cc) in enumerate(coords):
            for dr, dc in ((1, 0), (0, 1)):
                nb = (r + dr, cc + dc)
                if nb in index:
                    edges.append((i, index[nb]))
        return edges
    if t in ("heavy-hex", "heavyhex", "hex"):
        g = _heavy_hex_undirected_edges()
        import networkx as nx

        # BFS from central node 62 (prefix of BFS order is connected)
        tree = nx.bfs_tree(g, 62)
        nodes = list(tree.nodes())[:n]
        mp = {old: i for i, old in enumerate(nodes)}
        return [(mp[int(u)], mp[int(v)]) for u, v in g.subgraph(nodes).edges()]
    raise ValueError(f"Unknown topology: {topology}")


def make_coupling_map(topology: str, n: int, bidirectional: bool = True) -> CouplingMap:
    edges = build_topology_edges(topology, n)
    if bidirectional:
        full = sorted(set(edges) | {(v, u) for u, v in edges})
    else:
        full = sorted(set(edges))
    return CouplingMap(full)


def _coupling_to_topology_graph(
    n: int, coupling_map, topology: str | None
) -> TopologyGraph:
    if coupling_map is not None:
        if isinstance(coupling_map, CouplingMap):
            edges = [
                (int(u), int(v))
                for u, v in coupling_map.get_edges()
                if int(u) < n and int(v) < n
            ]
        elif hasattr(coupling_map, "edges"):
            edges = list(coupling_map.edges())
        else:
            edges = list(coupling_map)
        return TopologyGraph(n, edges)
    return TopologyGraph(n, build_topology_edges(topology or "line", n))


def _pyzx_to_qiskit(circ, n: int) -> QuantumCircuit:
    out = QuantumCircuit(n)
    for g in circ.gates:
        name = g.name
        if hasattr(g, "qubits"):
            qubits = list(g.qubits)
        elif getattr(g, "control", None) is not None:
            qubits = [g.control, g.target]
        else:
            qubits = [g.target]
        phase = float(getattr(g, "phase", 0)) * math.pi
        if name in ("CNOT", "CX"):
            out.cx(qubits[0], qubits[1])
        elif name == "CZ":
            out.cz(qubits[0], qubits[1])
        elif name == "SWAP":
            out.swap(qubits[0], qubits[1])
        elif name in ("Rz", "ZPhase"):
            out.rz(phase, qubits[0])
        elif name in ("Rx", "XPhase"):
            out.rx(phase, qubits[0])
        elif name in ("CRz", "CRZ"):
            out.crz(phase, qubits[0], qubits[1])
        elif name in ("H", "HAD", "Hadamard"):
            out.h(qubits[0])
        elif name == "X":
            out.x(qubits[0])
        elif name == "Z":
            out.z(qubits[0])
        elif name == "S":
            out.s(qubits[0])
        elif name == "Sdg":
            out.sdg(qubits[0])
        elif name == "T":
            out.t(qubits[0])
        elif name == "Tdg":
            out.tdg(qubits[0])
        else:
            raise ValueError(f"Unsupported pyzx gate name {name}")
    out.global_phase = float(getattr(circ, "phase", 0)) * math.pi
    return out


def pyzx_push_simplify(qc: QuantumCircuit, full_reduce: bool = True) -> QuantumCircuit:
    import pyzx
    from qiskit import qasm2, transpile

    if qc.parameters:
        raise ValueError("Unbound parameters")
    flat = transpile(qc, basis_gates=["cx", "rz", "h", "x"], optimization_level=1)
    qs = qasm2.dumps(flat)
    circ = pyzx.Circuit.from_qasm(qs)
    g = circ.to_graph()
    if full_reduce:
        pyzx.full_reduce(g)
    else:
        pyzx.clifford_simp(g)
    out_circ = pyzx.extract_circuit(g)
    return _pyzx_to_qiskit(out_circ, flat.num_qubits)


def _verify_whole_circuit(
    qc_ref: QuantumCircuit, qc_cand: QuantumCircuit, tol_l2: float = 1e-9
) -> bool:
    """Strict whole-circuit equivalence check for preprocessing guards.

    Exact symbolic / Clifford proof first; dense Operator next when small;
    otherwise phase-aligned L2 residual on diverse basis+Haar probes with tight 1e-9 bound
    (never uses loose `1 - |<v|w>|` thresholds that accept O(1e-4) rad angle drift).
    """
    if qc_ref.num_qubits != qc_cand.num_qubits:
        return False
    try:
        from verification_suite.independent_equiv import exact_equivalent

        r = exact_equivalent(qc_ref, qc_cand, mod_global_phase=True)
        if r.get("supported"):
            return bool(r.get("equivalent"))
    except Exception:
        pass
    try:
        import numpy as np
        from qiskit import transpile
        from qiskit.quantum_info import Operator
        import qiskit_aer  # noqa: F401
        from qiskit_aer import AerSimulator
        from qiskit_aer.library.set_instructions.set_statevector import SetStatevector

        def sim_clean(q):
            out = QuantumCircuit(q.num_qubits)
            for inst in q.data:
                if inst.operation.name in ("barrier", "delay"):
                    continue
                out.append(
                    inst.operation, [q.find_bit(b).index for b in inst.qubits], []
                )
            return transpile(
                out,
                basis_gates=["cx", "rz", "h", "x", "u", "cz", "ecr"],
                optimization_level=0,
            )

        cr, cc = sim_clean(qc_ref), sim_clean(qc_cand)
        n = qc_ref.num_qubits
        if n <= 8 and len(cr.data) <= 150 and len(cc.data) <= 150:
            u1, u2 = Operator(cr).data, Operator(cc).data
            ip = np.trace(u1.conj().T @ u2)
            phase = np.exp(-1j * np.angle(ip))
            return float(np.linalg.norm(u1 - phase * u2) / np.sqrt(2**n)) <= tol_l2
        rng = np.random.default_rng(20261231)
        dim = 1 << n
        probes = []
        for _ in range(2):
            v = np.zeros(dim, dtype=np.complex128)
            v[int(rng.integers(0, dim))] = 1.0
            probes.append(v)
        for _ in range(8):
            v = rng.normal(size=dim) + 1j * rng.normal(size=dim)
            probes.append(v / np.linalg.norm(v))
        outs = []
        for qc_s in (cr, cc):
            circs = []
            for psi in probes:
                c = QuantumCircuit(n)
                c.append(SetStatevector(psi), list(range(n)))
                c.compose(qc_s, inplace=True)
                c.save_statevector()
                circs.append(c)
            res = (
                AerSimulator(method="statevector")
                .run(circs, max_parallel_threads=1)
                .result()
            )
            outs.append(
                [
                    np.asarray(res.get_statevector(i), dtype=np.complex128)
                    for i in range(len(circs))
                ]
            )
        for v1, v2 in zip(outs[0], outs[1]):
            ph = np.exp(1j * np.angle(np.vdot(v1, v2)))
            if float(np.linalg.norm(v2 - ph * v1)) > tol_l2:
                return False
        return True
    except Exception:
        return False


def _emit_block_gates(out: QuantumCircuit, ops, active_sorted):
    for nm, pr, qa in ops:
        gq = [out.qubits[active_sorted[q]] for q in qa]
        if nm == "cx":
            out.cx(gq[0], gq[1])
        elif nm == "rz":
            out.rz(pr[0], gq[0])
        elif nm == "x":
            out.x(gq[0])
        elif nm in ("p", "u1"):
            out.p(pr[0], gq[0])
        elif nm in ("z", "s", "sdg", "t", "tdg"):
            getattr(out, nm)(gq[0])
        elif nm == "cz":
            out.cz(gq[0], gq[1])
        elif nm == "cp":
            out.cp(pr[0], gq[0], gq[1])
        elif nm == "swap":
            out.swap(gq[0], gq[1])
        else:
            raise RuntimeError(f"Unexpected block gate {nm}")


def optimize_phase_blocks(
    qc: QuantumCircuit,
    coupling_map=None,
    topology: str | None = None,
    method: str = "auto",
    seed: int = 0,
    budget_s: float | None = None,
    push_h: bool = False,
    min_block_cx: int = 2,
    require_topology: bool = False,
    prefer_topology: bool = False,
) -> QuantumCircuit:
    """Optimize maximal {x,cx,swap,rz,p,z,s,sdg,t,tdg,cz,cp} blocks.

    Never increases block logical CNOT count (ties are left untouched); every
    replacement block is verified by exact symbolic phase-polynomial equivalence
    (masks, flips, phase dict, global phase).

    `method`:
      - 'auto' (default): consider all generated candidates (peephole, coords_*,
        and uncompute ladder variants) and pick fewest CNOTs;
      - 'peephole': only commutation-aware CNOT cancellation candidates;
      - 'coords': only coordinate-reduction candidates (labels starting 'coords');
      - any other string: exact candidate label match (e.g. 'coords_topo',
        'coords_full', 'uncomp_0').
    `require_topology`: only accept block replacements whose CNOTs all lie on topology edges.
    `push_h`: optional PyZX full_reduce preprocessing (best for Clifford+T circuits);
        note `push_h` changes the whole circuit and is not restricted to per-block CNOTs.
    """
    from .coords_engine import generate_block_candidates

    t_start = time.perf_counter()
    base_qc = qc
    if push_h:
        try:
            cand_qc = pyzx_push_simplify(qc, full_reduce=True)
            if _verify_whole_circuit(qc, cand_qc):
                base_qc = cand_qc
        except Exception:
            pass

    n_total = base_qc.num_qubits
    topo_full = _coupling_to_topology_graph(n_total, coupling_map, topology)

    out = base_qc.copy_empty_like()
    out.global_phase = float(base_qc.global_phase)
    stats = {
        "blocks_seen": 0,
        "blocks_optimized": 0,
        "cx_before_blocks": 0,
        "cx_after_blocks": 0,
    }

    cur_gates: list = []
    cur_qubits: set[int] = set()
    total_gp = 0.0

    def flush_block():
        nonlocal total_gp
        if not cur_gates:
            return
        stats["blocks_seen"] += 1
        gates = list(cur_gates)
        cur_gates.clear()
        qset = set(cur_qubits)
        cur_qubits.clear()

        cx_before = sum(1 for g in gates if g[0] == "cx")
        stats["cx_before_blocks"] += cx_before
        active_sorted = sorted(qset)
        g2l = {g: i for i, g in enumerate(active_sorted)}
        m = len(active_sorted)
        local_gates = [(nm, pr, tuple(g2l[q] for q in qa)) for (nm, pr, qa) in gates]

        induced_edges = [
            (g2l[u], g2l[v]) for u, v in topo_full.und_edges if u in qset and v in qset
        ]
        gsub = TopologyGraph(m, induced_edges)
        # For logical mode (prefer_topology=False), the coordinate/uncomp synthesis uses complete-graph
        # or induced-subgraph structure depending on block topology density; preserve complete-graph
        # freedom for mode='logical' by letting Candidate C/D use complete graph as designed.

        if cx_before < min_block_cx or m < 2:
            _emit_block_gates(out, local_gates, active_sorted)
            stats["cx_after_blocks"] += cx_before
            return

        remaining_time = (
            None
            if budget_s is None
            else max(0.0, budget_s - (time.perf_counter() - t_start))
        )
        if remaining_time is not None and remaining_time < 0.02:
            _emit_block_gates(out, local_gates, active_sorted)
            stats["cx_after_blocks"] += cx_before
            return

        gen_mode = "topology" if (require_topology or prefer_topology) else "logical"
        # In logical mode, provide a dense local topology graph to _finish_and_verify / coords search
        # only when prefer_topology=False: logical blocks are later routed by Qiskit L3, so restricting
        # their internal coordinate synthesis to physical induced edges defeats CNOT reduction.
        topo_for_gen = gsub
        if gen_mode == "logical" and not coupling_map and topology is not None:
            # When caller passed topology="line" merely as a placeholder with coupling_map=None,
            # use full graph for logical synthesis? Keep explicit: caller in H_leapfrog passes
            # coupling_map=None, topology="line"; use complete graph for logical CNOT reduction.
            comp_e = [(i, j) for i in range(m) for j in range(m) if i != j]
            topo_for_gen = TopologyGraph(m, comp_e)
        try:
            cands = generate_block_candidates(
                local_gates, m, topo_for_gen, seed=seed, mode=gen_mode
            )
        except Exception:
            cands = []

        # Filter by method and topology requirement and never-regress.
        valid = []
        for c in cands:
            if method == "coords":
                if not c["label"].startswith("coords"):
                    continue
            elif method != "auto" and c["label"] != method:
                continue
            if (require_topology or prefer_topology) and not c["topo_legal"]:
                continue
            if c["cx"] < cx_before:
                if prefer_topology:
                    pen = 0
                    for op in c["ops"]:
                        if op[0] == "cx":
                            u, v = int(op[1]), int(op[2])
                            if (min(u, v), max(u, v)) not in gsub.edge_set:
                                d = int(gsub.dist[u][v])
                                pen += 2 * max(1, d) - 1
                    c["_est_cx"] = c["cx"] + pen
                else:
                    c["_est_cx"] = c["cx"]
                valid.append(c)

        if not valid:
            _emit_block_gates(out, local_gates, active_sorted)
            stats["cx_after_blocks"] += cx_before
            return

        best = min(
            valid,
            key=lambda c: (
                c.get("_est_cx", c["cx"]),
                c["cx"],
                sum(1 for g in c["ops"] if g[0] == "rz"),
                len(c["ops"]),
            ),
        )
        _emit_block_gates(out, best["ops"], active_sorted)
        total_gp += float(best["dgp"])
        stats["blocks_optimized"] += 1
        stats["cx_after_blocks"] += best["cx"]

    for inst in base_qc.data:
        name = inst.operation.name
        qidx = [base_qc.find_bit(q).index for q in inst.qubits]
        cidx = [base_qc.find_bit(c).index for c in inst.clbits]
        ok_block = name in SUPPORTED_BLOCK_GATES and not cidx
        params = []
        if ok_block:
            try:
                params = [float(p) for p in inst.operation.params]
                if any(not math.isfinite(p) for p in params):
                    ok_block = False
            except Exception:
                ok_block = False
        if ok_block:
            cur_gates.append((name, tuple(params), tuple(qidx)))
            cur_qubits.update(qidx)
        else:
            flush_block()
            out.append(inst.operation, qidx, cidx)
    flush_block()

    out.global_phase = (float(out.global_phase) + total_gp) % TWO_PI
    out.metadata = dict(out.metadata or {})
    out.metadata["phaseopt_stats"] = stats
    return out
