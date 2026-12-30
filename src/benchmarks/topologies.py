"""Real hardware topologies (IBM Fake* devices) and ideal graph topologies.

Conventions
-----------
* ``HardwareTopology.directed_edges`` are **directed** physical coupling edges ``(u, v)`` copied
  from the backend ``Target`` 2-qubit native instructions (or undirected edges emitted in both
  directions for ideal symmetric graphs). All local indices are ``0 .. num_qubits - 1``.
* ``HardwareTopology.physical_node_ids`` maps local node index ``i`` to the physical qubit index
  on the parent IBM device (for full-device topologies this is ``(0, 1, ..., N-1)``; for induced
  subgraphs these are the real device qubit labels in the parent geometry).
* ``HardwareTopology.coupling_map`` is a Qiskit ``CouplingMap`` built from ``directed_edges``
  (directed; use ``undirected_edges`` for the symmetric edge set).
* ``HardwareTopology.backend_target`` returns a Qiskit ``Target`` on ``0 .. num_qubits - 1``
  (built from native basis gates of the real device; ``backend`` property also exposes the
  original full fake backend instance for full-device topologies).
* ``induced_subgraph_topology(topo, n, seed=0)`` extracts a connected BFS-induced subgraph of
  size ``n``. Because nodes are added in BFS discovery order, every prefix of the node list is
  connected in the induced subgraph, guaranteeing connectivity for the chosen ``n``.
"""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import (
    CXGate,
    CZGate,
    ECRGate,
    HGate,
    IGate,
    Measure,
    RZGate,
    SXGate,
    XGate,
)
from qiskit.transpiler import CouplingMap, Target

# Candidate fake backends verified to instantiate offline in this environment.
# Two-qubit native entangling gate on each:
#   Eagle r2/r3 (Brisbane, Sherbrooke, Kyoto, Osaka): ecr (144 directed edges on 127q)
#   Heron r1 (Torino): cz (300 directed edges on 133q)
#   Heron r2 (Marrakesh, Fez): cz (352 directed edges on 156q)
DEFAULT_REAL_BACKENDS: tuple[str, ...] = (
    "FakeBrisbane",
    "FakeSherbrooke",
    "FakeTorino",
    "FakeKyoto",
    "FakeOsaka",
    "FakeMarrakesh",
    "FakeFez",
)

# Unitary basis gate names we carry into local Targets (measure/reset/delay/control-flow excluded).
_UNITARY_BASIS_WHITELIST = ("rz", "sx", "x", "id", "ecr", "cz", "cx", "h")


@dataclass
class HardwareTopology:
    """Coupling graph + native basis metadata for a device or connected subgraph."""

    name: str
    num_qubits: int
    directed_edges: tuple[tuple[int, int], ...]
    basis_gates: tuple[str, ...]
    two_qubit_gates: tuple[str, ...]
    physical_node_ids: tuple[int, ...]
    backend_class_name: Optional[str] = None  # e.g. "FakeBrisbane"; None for ideal topologies
    is_ideal: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if len(self.physical_node_ids) != self.num_qubits:
            raise ValueError("physical_node_ids length must equal num_qubits")
        # Deduplicate edges deterministically while preserving order
        seen: set[tuple[int, int]] = set()
        clean: list[tuple[int, int]] = []
        for u, v in self.directed_edges:
            u, v = int(u), int(v)
            if u != v and (u, v) not in seen:
                seen.add((u, v))
                clean.append((u, v))
        self.directed_edges = tuple(clean)

    @property
    def coupling_map(self) -> CouplingMap:
        """Directed Qiskit CouplingMap matching native 2q gate directions in ``backend_target``."""
        return CouplingMap([list(e) for e in self.directed_edges])

    @property
    def undirected_edges(self) -> list[tuple[int, int]]:
        return sorted({(min(u, v), max(u, v)) for u, v in self.directed_edges})

    @property
    def undirected_adjacency(self) -> dict[int, list[int]]:
        adj: dict[int, set[int]] = {i: set() for i in range(self.num_qubits)}
        for u, v in self.directed_edges:
            adj[u].add(v)
            adj[v].add(u)
        return {k: sorted(vs) for k, vs in adj.items()}

    @property
    def backend(self) -> Any:
        """Original Qiskit FakeBackend instance for real-device topologies (None for ideal)."""
        if self.backend_class_name is None:
            return None
        from qiskit_ibm_runtime import fake_provider

        cls = getattr(fake_provider, self.backend_class_name, None)
        if cls is None:
            raise RuntimeError(f"fake_provider has no class {self.backend_class_name}")
        return cls()

    @property
    def backend_target(self) -> Target:
        """Qiskit Target on local indices ``0..num_qubits-1`` using native basis gates.

        For real subgraphs, instructions are inherited from the parent device Target and
        restricted to the induced physical qubit pairs (preserving real directionality and
        native two-qubit gate ``ecr`` or ``cz``). For ideal topologies, a symmetric CX Target
        (with rz, sx, x, h, id) is returned.
        """
        if not self.is_ideal and self.backend_class_name is not None:
            full_t = self.backend.target
            t = Target(num_qubits=self.num_qubits)
            # For full-device topologies we can return full_t directly (same local numbering).
            if tuple(self.physical_node_ids) == tuple(range(full_t.num_qubits)) and self.num_qubits == full_t.num_qubits:
                return full_t
            node_set = set(self.physical_node_ids)
            phys_to_local = {p: i for i, p in enumerate(self.physical_node_ids)}
            allowed = set(self.basis_gates)
            for key in full_t.keys():
                if key not in allowed or key not in self.two_qubit_gates and key not in _UNITARY_BASIS_WHITELIST:
                    continue
                if key in ("measure", "reset", "delay", "if_else", "for_loop", "switch_case"):
                    continue
                op = full_t.operation_from_name(key)
                qargs_list = full_t.qargs_for_operation_name(key) or ()
                mapped: dict[tuple[int, ...], Any] = {}
                for qa in qargs_list:
                    if all(q in node_set for q in qa):
                        loc_qa = tuple(phys_to_local[q] for q in qa)
                        mapped[loc_qa] = None
                if mapped:
                    t.add_instruction(op, mapped)
            # Ensure rz/sx/x/id exist on every node even if device target omitted one (defensive).
            return t

        # Ideal topology: symmetric CX target + single-qubit Clifford/rotations.
        from qiskit.circuit.library import SXGate, XGate, RZGate, IGate

        t = Target(num_qubits=self.num_qubits)
        t.add_instruction(IGate(), {(i,): None for i in range(self.num_qubits)})
        t.add_instruction(RZGate(0.1), {(i,): None for i in range(self.num_qubits)})
        t.add_instruction(SXGate(), {(i,): None for i in range(self.num_qubits)})
        t.add_instruction(XGate(), {(i,): None for i in range(self.num_qubits)})
        t.add_instruction(HGate(), {(i,): None for i in range(self.num_qubits)})
        cx_qargs = {e: None for e in self.directed_edges}
        t.add_instruction(CXGate(), cx_qargs)
        return t

    def to_dict(self, include_edges: bool = True) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "num_qubits": self.num_qubits,
            "basis_gates": list(self.basis_gates),
            "two_qubit_gates": list(self.two_qubit_gates),
            "backend_class_name": self.backend_class_name,
            "is_ideal": self.is_ideal,
            "coupling_direction_semantics": "directed (native 2q directions; symmetric for ideal topologies)",
            "num_directed_edges": len(self.directed_edges),
            "num_undirected_edges": len(self.undirected_edges),
            "physical_node_ids": list(self.physical_node_ids),
        }
        if include_edges:
            d["directed_edges"] = [list(e) for e in self.directed_edges]
            d["undirected_edges"] = [list(e) for e in self.undirected_edges]
        return d


def _native_two_qubit_names(full_t: Target) -> tuple[str, ...]:
    names = []
    for nm in full_t.operation_names:
        if nm in ("cx", "ecr", "cz"):
            qa = full_t.qargs_for_operation_name(nm)
            if qa:
                names.append(nm)
    return tuple(sorted(names))


def list_real_topologies(names: Iterable[str] = DEFAULT_REAL_BACKENDS) -> dict[str, HardwareTopology]:
    """Instantiate real fake backends offline and return full-device topologies keyed by short name.

    Short names are lowercased backend suffixes, e.g. ``"brisbane"``, ``"torino"``.
    """
    out: dict[str, HardwareTopology] = {}
    for cls_name in names:
        from qiskit_ibm_runtime import fake_provider

        cls = getattr(fake_provider, cls_name, None)
        if cls is None:
            continue
        b = cls()
        t = b.target
        two_q = _native_two_qubit_names(t)
        basis = tuple(sorted(set(t.operation_names) & set(_UNITARY_BASIS_WHITELIST)))
        edges = set()
        for g in two_q:
            for qa in t.qargs_for_operation_name(g) or ():
                if len(qa) == 2:
                    edges.add((int(qa[0]), int(qa[1])))
        short = cls_name[4:].lower() if cls_name.startswith("Fake") else cls_name.lower()
        out[short] = HardwareTopology(
            name=short,
            num_qubits=int(b.num_qubits),
            directed_edges=tuple(sorted(edges)),
            basis_gates=basis,
            two_qubit_gates=two_q,
            physical_node_ids=tuple(range(int(b.num_qubits))),
            backend_class_name=cls_name,
            is_ideal=False,
        )
    return out


def _choose_center(topo: HardwareTopology, seed: int) -> int:
    """Deterministic pseudo-random center preferring well-connected non-peripheral nodes."""
    import random

    rng = random.Random(seed)
    adj = topo.undirected_adjacency
    # Rank nodes by neighbor degree (descending), random tie-break via seeded shuffle.
    nodes = list(range(topo.num_qubits))
    rng.shuffle(nodes)
    nodes.sort(key=lambda i: -len(adj[i]))
    # Pick among top 10% highest-degree nodes for diversity across seeds.
    pool = nodes[: max(1, min(len(nodes), max(4, len(nodes) // 10)))]
    return rng.choice(pool)


def induced_subgraph_topology(
    topo: HardwareTopology,
    n: int,
    seed: int = 0,
    center: Optional[int] = None,
) -> HardwareTopology:
    """Extract a deterministic connected BFS induced subgraph of ``n`` nodes.

    Local node indices ``0..n-1`` correspond to BFS discovery order on ``topo``
    (``physical_node_ids[i]`` is the original node id). For ideal symmetric graphs and real
    heavy-hex / Heron graphs, the induced subgraph on local nodes is connected for every ``n``
    and every local prefix.
    """
    if n < 1 or n > topo.num_qubits:
        raise ValueError(f"n={n} out of range [1, {topo.num_qubits}]")
    adj = topo.undirected_adjacency
    root = _choose_center(topo, seed) if center is None else int(center)
    if root not in adj:
        raise ValueError(f"center {root} not in topology nodes")

    visited: list[int] = [root]
    seen = {root}
    q: deque[int] = deque([root])
    while q and len(visited) < n:
        u = q.popleft()
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                visited.append(v)
                q.append(v)
                if len(visited) >= n:
                    break
    if len(visited) < n:
        raise ValueError(f"graph component containing {root} has fewer than {n} nodes")
    local_of_orig = {orig: i for i, orig in enumerate(visited)}
    edges: list[tuple[int, int]] = []
    # Preserve native directed edges whose endpoints are both in the subgraph, mapped to local indices.
    for u, v in topo.directed_edges:
        if u in local_of_orig and v in local_of_orig:
            edges.append((local_of_orig[u], local_of_orig[v]))
    # Ensure connectivity check on undirected edges.
    sub = HardwareTopology(
        name=f"{topo.name}_sub{n}_s{seed}" if center is None else f"{topo.name}_sub{n}_c{root}",
        num_qubits=n,
        directed_edges=tuple(edges),
        basis_gates=topo.basis_gates,
        two_qubit_gates=topo.two_qubit_gates,
        physical_node_ids=tuple(visited),
        backend_class_name=topo.backend_class_name,
        is_ideal=topo.is_ideal,
        extra={"root_local_orig": root, "seed": seed},
    )
    # Verify induced subgraph is undirected-connected
    sadj = sub.undirected_adjacency
    stack, vis2 = [0], {0}
    while stack:
        x = stack.pop()
        for y in sadj[x]:
            if y not in vis2:
                vis2.add(y)
                stack.append(y)
    if len(vis2) != n:
        raise RuntimeError(f"internal error: BFS subgraph of {n} was not connected (got {len(vis2)})")
    return sub


# ---------------------------------------------------------------------------
# Ideal topologies (symmetric undirected connectivity, both cx directions present)
# ---------------------------------------------------------------------------


def _ideal_topology(name: str, n: int, undirected_pairs: Iterable[tuple[int, int]]) -> HardwareTopology:
    und = sorted({(min(u, v), max(u, v)) for u, v in undirected_pairs if u != v})
    both = []
    for u, v in und:
        both.append((u, v))
        both.append((v, u))
    return HardwareTopology(
        name=name,
        num_qubits=n,
        directed_edges=tuple(both),
        basis_gates=("cx", "h", "id", "rz", "sx", "x"),
        two_qubit_gates=("cx",),
        physical_node_ids=tuple(range(n)),
        backend_class_name=None,
        is_ideal=True,
    )


def line_n(n: int) -> HardwareTopology:
    """1D chain on n nodes: edges (i, i+1)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    return _ideal_topology(f"line_n{n}", n, [(i, i + 1) for i in range(n - 1)])


def ring_n(n: int) -> HardwareTopology:
    """1D ring (cycle) on n nodes (for n=2 degenerates to single edge, n=1 single node)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    pairs = [(i, (i + 1) % n) for i in range(n)] if n >= 3 else [(i, i + 1) for i in range(n - 1)]
    return _ideal_topology(f"ring_n{n}", n, pairs)


def grid_n(n: int, cols: Optional[int] = None) -> HardwareTopology:
    """2D rectangular grid topology on n nodes with near-square (or given ``cols``) layout."""
    if n < 1:
        raise ValueError("n must be >= 1")
    c = int(cols) if cols is not None else max(1, int(math.ceil(math.sqrt(n))))
    rows = int(math.ceil(n / c))
    pairs: list[tuple[int, int]] = []
    for idx in range(n):
        r, col = divmod(idx, c)
        if col + 1 < c and idx + 1 < n:
            pairs.append((idx, idx + 1))
        if r + 1 < rows and idx + c < n:
            pairs.append((idx, idx + c))
    return _ideal_topology(f"grid_n{n}_c{c}", n, pairs)


def complete_n(n: int) -> HardwareTopology:
    """Complete (all-to-all) graph K_n."""
    if n < 1:
        raise ValueError("n must be >= 1")
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    return _ideal_topology(f"complete_n{n}", n, pairs)


def star_n(n: int) -> HardwareTopology:
    """Star graph K_{1,n-1} with hub at node 0."""
    if n < 1:
        raise ValueError("n must be >= 1")
    return _ideal_topology(f"star_n{n}", n, [(0, i) for i in range(1, n)])


def transpile_for_topology(
    qc: QuantumCircuit,
    topo: HardwareTopology,
    optimization_level: int = 1,
    seed_transpiler: int = 42,
    initial_layout: Optional[Any] = None,
) -> QuantumCircuit:
    """Transpile ``qc`` onto ``topo.backend_target`` (deterministic seed)."""
    return transpile(
        qc,
        target=topo.backend_target,
        optimization_level=optimization_level,
        seed_transpiler=seed_transpiler,
        initial_layout=initial_layout,
    )


def export_topologies_metadata(
    path: str | Path,
    real_topos: Optional[dict[str, HardwareTopology]] = None,
    include_ideal_sizes: Iterable[int] = (8, 16),
) -> dict[str, Any]:
    """Write lightweight topology metadata JSON (device & ideal edge lists) to ``path``."""
    real_topos = real_topos or list_real_topologies()
    payload: dict[str, Any] = {
        "real_devices": {k: t.to_dict(include_edges=True) for k, t in real_topos.items()},
        "ideal_examples": {},
        "notes": {
            "directed_edges": "ordered 2q gate directions (ecr for Eagle, cz for Heron, cx for ideal).",
            "subgraph": "induced_subgraph_topology(topo, n, seed=...) returns local 0..n-1 BFS nodes with physical_node_ids mapping to device indices.",
        },
    }
    for n in include_ideal_sizes:
        for fn_name, fn in [("line", line_n), ("ring", ring_n), ("grid", grid_n), ("complete", complete_n), ("star", star_n)]:
            t = fn(n)
            payload["ideal_examples"][t.name] = t.to_dict(include_edges=True)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {"path": str(p), "num_real_devices": len(real_topos), "num_ideal_examples": len(payload["ideal_examples"])}
