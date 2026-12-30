"""Target topology specifications for topology-aware optimization."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import math
from typing import Any

from qiskit.transpiler import CouplingMap


@dataclass
class TopologySpec:
    name: str
    n_phys: int
    coupling_map: CouplingMap
    basis_gates: list[str]
    description: str = ""
    undirected_edges: list[tuple[int, int]] = field(default_factory=list)
    adj: dict[int, set[int]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        und: set[tuple[int, int]] = set()
        adj: dict[int, set[int]] = {i: set() for i in range(self.n_phys)}
        for u, v in self.coupling_map.get_edges():
            u, v = int(u), int(v)
            a, b = min(u, v), max(u, v)
            und.add((a, b))
            adj[u].add(v)
            adj[v].add(u)
        self.undirected_edges = sorted(und)
        self.adj = adj


@lru_cache(maxsize=1)
def ibm_brisbane_20q_spec() -> TopologySpec:
    """Fixed 20-node connected induced subgraph of IBM FakeBrisbane heavy-hex.

    Uses native ecr/rz/sx/x basis and native directed ecr coupling edges.
    """
    from qiskit_ibm_runtime.fake_provider import FakeBrisbane

    fb = FakeBrisbane()
    nodes = [0, 1, 2, 3, 4, 5, 6, 7, 14, 15, 18, 19, 20, 21, 22, 23, 33, 38, 39, 40]
    remap = {p: i for i, p in enumerate(nodes)}
    edges = [(remap[u], remap[v]) for u, v in fb.coupling_map.get_edges() if u in remap and v in remap]
    return TopologySpec(
        name="ibm20_ecr",
        n_phys=20,
        coupling_map=CouplingMap(edges),
        basis_gates=["ecr", "rz", "sx", "x"],
        description="Fixed 20-node heavy-hex induced subgraph of FakeBrisbane, native ecr basis",
    )


@lru_cache(maxsize=64)
def line_spec(n: int) -> TopologySpec:
    edges = []
    for i in range(n - 1):
        edges.extend([(i, i + 1), (i + 1, i)])
    return TopologySpec(
        name=f"line{n}_cx",
        n_phys=n,
        coupling_map=CouplingMap(edges),
        basis_gates=["cx", "u"],
        description=f"{n}-node bidirectional path graph, basis cx/u",
    )


@lru_cache(maxsize=64)
def grid_spec(n: int) -> TopologySpec:
    w = max(1, int(math.ceil(math.sqrt(n))))
    coords = [(idx // w, idx % w) for idx in range(n)]
    pos_of = {rc: idx for idx, rc in enumerate(coords)}
    edges = []
    for idx, (r, c) in enumerate(coords):
        for nb in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if nb in pos_of:
                edges.append((idx, pos_of[nb]))
    return TopologySpec(
        name=f"grid{n}_cx",
        n_phys=n,
        coupling_map=CouplingMap(edges),
        basis_gates=["cx", "u"],
        description=f"{n}-node 2D grid ({w} cols), basis cx/u",
    )


def resolve_topology(backend_or_coupling: Any, n_logical: int) -> TopologySpec:
    """Accept TopologySpec, str name, CouplingMap, or IBM-style backend."""
    if isinstance(backend_or_coupling, TopologySpec):
        return backend_or_coupling
    if isinstance(backend_or_coupling, str):
        k = backend_or_coupling.lower()
        if k in ("ibm", "ibm20", "ibm20_ecr", "brisbane"):
            return ibm_brisbane_20q_spec()
        if k == "line":
            return line_spec(n_logical)
        if k == "grid":
            return grid_spec(n_logical)
        raise ValueError(f"Unknown topology name {backend_or_coupling!r}")
    if isinstance(backend_or_coupling, CouplingMap):
        cm = backend_or_coupling
        bg = ["cx", "u"]
        return TopologySpec(name="custom_cm", n_phys=cm.size(), coupling_map=cm, basis_gates=bg)
    if hasattr(backend_or_coupling, "coupling_map"):
        b = backend_or_coupling
        cm = b.coupling_map if isinstance(b.coupling_map, CouplingMap) else CouplingMap(b.coupling_map)
        bg = list(getattr(b, "basis_gates", None) or ["cx", "u"])
        bg = [g for g in bg if g not in ("id", "delay", "measure", "reset", "barrier")] or ["cx"]
        return TopologySpec(name=str(getattr(b, "name", "backend")), n_phys=cm.size(), coupling_map=cm, basis_gates=bg)
    raise TypeError(f"Unsupported backend_or_coupling type: {type(backend_or_coupling)}")
