"""Topology builders for pre-registered leapfrog benchmark (exact n-node subgraphs)."""

from __future__ import annotations

import networkx as nx
from qiskit.transpiler import CouplingMap

from src.hybrid_opt.topologies import TopologySpec, line_spec


def make_bench_topology(name: str, n: int) -> TopologySpec:
    if name == "line":
        return line_spec(int(n))
    if name == "grid":
        w = max(1, int(n**0.5) + (1 if int(n**0.5) ** 2 != n else 0))
        coords = [(i // w, i % w) for i in range(n)]
        pos = {rc: idx for idx, rc in enumerate(coords)}
        edges = []
        for idx, (r, c) in enumerate(coords):
            for nb in ((r + 1, c), (r, c + 1)):
                if nb in pos:
                    edges.extend([(idx, pos[nb]), (pos[nb], idx)])
        return TopologySpec(f"grid{n}_cx", int(n), CouplingMap(edges), ["cx", "u"])
    if name == "ibm_ecr":
        from qiskit_ibm_runtime.fake_provider import FakeBrisbane

        fb = FakeBrisbane()
        g = nx.Graph()
        for u, v in fb.coupling_map.get_edges():
            g.add_edge(int(u), int(v))
        root = (
            62
            if 62 in g
            else sorted(nx.degree(g), key=lambda kv: (-kv[1], kv[0]))[0][0]
        )
        bfs_nodes = list(nx.bfs_tree(g, source=root).nodes())[: int(n)]
        remap = {p: i for i, p in enumerate(bfs_nodes)}
        edges = [
            (remap[int(u)], remap[int(v)])
            for u, v in fb.coupling_map.get_edges()
            if int(u) in remap and int(v) in remap
        ]
        return TopologySpec(
            f"ibm_ecr_{n}", int(n), CouplingMap(edges), ["ecr", "rz", "sx", "x"]
        )
    if name == "ibm_cz":
        from qiskit_ibm_runtime.fake_provider import FakeTorino

        ft = FakeTorino()
        g = nx.Graph()
        for u, v in ft.coupling_map.get_edges():
            g.add_edge(int(u), int(v))
        root = sorted(nx.degree(g), key=lambda kv: (-kv[1], kv[0]))[0][0]
        bfs_nodes = list(nx.bfs_tree(g, source=root).nodes())[: int(n)]
        remap = {p: i for i, p in enumerate(bfs_nodes)}
        edges = [
            (remap[int(u)], remap[int(v)])
            for u, v in ft.coupling_map.get_edges()
            if int(u) in remap and int(v) in remap
        ]
        return TopologySpec(
            f"ibm_cz_{n}", int(n), CouplingMap(edges), ["cz", "rz", "sx", "x"]
        )
    raise ValueError(f"unknown bench topology: {name}")


def audit_native_directed(qc, topo: TopologySpec) -> dict:
    """Strict structural audit of a physical native circuit."""
    cm_edges = set(topo.coupling_map.get_edges())
    bg = set(topo.basis_gates) | {"id"}
    twoq_named = 0
    twoq_all = 0
    non_basis = []
    off_directed = []
    over_2q = []
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        ar = inst.operation.num_qubits
        if ar > 2:
            over_2q.append(nm)
            continue
        if nm not in bg:
            non_basis.append(nm)
        if ar == 2:
            twoq_all += 1
            if nm in ("cx", "ecr", "cz"):
                twoq_named += 1
            a, b = (qc.find_bit(q).index for q in inst.qubits)
            if (a, b) not in cm_edges:
                off_directed.append((nm, a, b))
    return {
        "twoq_native": int(twoq_named),
        "twoq_all": int(twoq_all),
        "twoq_name_match": twoq_named == twoq_all,
        "no_over_2q": not over_2q,
        "basis_ok": not non_basis,
        "directed_ok": not off_directed,
        "structural_ok": (twoq_named == twoq_all)
        and (not over_2q)
        and (not non_basis)
        and (not off_directed),
        "off_directed_sample": off_directed[:5],
        "non_basis_sample": non_basis[:5],
    }
