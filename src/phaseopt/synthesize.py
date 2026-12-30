"""Topology graph and constructive GF(2) parity/linear synthesis primitives.

Used by ``coords_engine`` (candidate generation for ``pass_api``) to assemble and
complete verified phase-polynomial block circuits on a coupling graph:
  * ``TopologyGraph``: undirected connectivity, shortest paths and BFS distances;
  * ``gf2_inv`` / ``coords_in_basis``: GF(2) matrix inversion and basis coordinates;
  * ``_OpEmitter``: topology-legal CNOT emitter and parity target firing, with
    exact row-XOR isolation along shortest paths (`add_row_into`);
  * ``restore_linear`` and ``constructive_parity_sweep``: transform a current
    wire-basis matrix to a target linear basis and realize remaining parity masks.
"""

from __future__ import annotations

from collections import deque


class TopologyGraph:
    """Undirected connectivity graph on block-local nodes 0..n-1."""

    def __init__(self, n: int, edges):
        self.n = n
        und = set()
        for u, v in edges:
            if u == v:
                continue
            u, v = int(u), int(v)
            und.add((min(u, v), max(u, v)))
        self.und_edges = sorted(und)
        self.edge_set = set(self.und_edges)
        self.dir_pairs = sorted([(u, v) for (u, v) in und] + [(v, u) for (u, v) in und])
        self.adj = {i: [] for i in range(n)}
        for u, v in und:
            if 0 <= u < n and 0 <= v < n:
                self.adj[u].append(v)
                self.adj[v].append(u)
        for i in self.adj:
            self.adj[i].sort()
        # BFS shortest paths from every node (n is small).
        self.dist = [[999999] * n for _ in range(n)]
        self.next_on_path = [[None] * n for _ in range(n)]
        self._compute_bfs()

    def _compute_bfs(self):
        n = self.n
        for src in range(n):
            d = [999999] * n
            prev = [-1] * n
            d[src] = 0
            q = deque([src])
            while q:
                u = q.popleft()
                for v in self.adj[u]:
                    if d[v] == 999999:
                        d[v] = d[u] + 1
                        prev[v] = u
                        q.append(v)
            self.dist[src] = d
            for dst in range(n):
                if dst == src:
                    self.next_on_path[src][dst] = src
                elif prev[dst] != -1:
                    cur = dst
                    while prev[cur] != src and prev[cur] != -1:
                        cur = prev[cur]
                    self.next_on_path[src][dst] = cur

    def shortest_path(self, src: int, dst: int) -> list[int]:
        if src == dst:
            return [src]
        if self.dist[src][dst] >= 999999:
            raise ValueError(f"No path in G between {src} and {dst}")
        path = [src]
        cur = src
        while cur != dst:
            nxt = self.next_on_path[cur][dst]
            if nxt is None or nxt == cur:
                # fallback walk along decreasing dist
                cands = [w for w in self.adj[cur] if self.dist[w][dst] < self.dist[cur][dst]]
                if not cands:
                    raise ValueError("BFS path reconstruction failed")
                nxt = min(cands, key=lambda w: self.dist[w][dst])
            cur = nxt
            path.append(cur)
        return path


# ---------------------------------------------------------------------------
# GF(2) linear algebra helpers
# ---------------------------------------------------------------------------

def gf2_inv(rows: list[int]) -> list[int]:
    n = len(rows)
    cur = list(rows)
    inv = [1 << i for i in range(n)]
    for c in range(n):
        piv = None
        for r in range(c, n):
            if (cur[r] >> c) & 1:
                piv = r
                break
        if piv is None:
            raise ValueError("Singular GF(2) matrix")
        cur[c], cur[piv] = cur[piv], cur[c]
        inv[c], inv[piv] = inv[piv], inv[c]
        for r in range(n):
            if r != c and ((cur[r] >> c) & 1):
                cur[r] ^= cur[c]
                inv[r] ^= inv[c]
    return inv


def coords_in_basis(target_mask: int, basis_rows: list[int], inv_basis: list[int]) -> list[int]:
    """Indices w such that XOR_{w in out} basis_rows[w] == target_mask.

    Solves c @ B = t with B rows = basis_rows, so c = t @ B^{-1}: coefficient c_i is
    the dot product of t with column i of B^{-1}.
    """
    n = len(basis_rows)
    out = []
    acc = 0
    for i in range(n):
        col_dot = 0
        for j in range(n):
            if ((target_mask >> j) & 1) and ((inv_basis[j] >> i) & 1):
                col_dot ^= 1
        if col_dot:
            out.append(i)
            acc ^= basis_rows[i]
    if acc != target_mask:
        raise RuntimeError("coords_in_basis verification failed")
    return out


# ---------------------------------------------------------------------------
# Linear restoration and constructive parity accumulation
# ---------------------------------------------------------------------------

class _OpEmitter:
    """Emits topology-legal CNOTs and tracks wire parity masks; fires target RZs."""

    def __init__(self, n: int, remaining: dict[int, float], topo: TopologyGraph):
        self.n = n
        self.masks = [1 << i for i in range(n)]
        self.remaining = dict(remaining)
        self.topo = topo
        self.ops: list[tuple] = []  # ('cx', u, v) or ('rz', w, angle)
        self.rz_count = 0

    def _cx(self, u: int, v: int):
        if u == v:
            return
        self.ops.append(("cx", u, v))
        self.masks[v] ^= self.masks[u]

    def fire(self, w: int):
        m = self.masks[w]
        th = self.remaining.pop(m, None)
        if th is not None:
            self.ops.append(("rz", w, th))
            self.rz_count += 1

    def fire_all_present(self):
        for w in range(self.n):
            self.fire(w)

    def add_row_into(self, src: int, dst: int):
        """Exact physical operation mask[dst] ^= mask[src], restoring all other wires.

        Uses an exact closed-form path CNOT sequence of length 1 (d=1) or 4*(d-1)
        (d>=2) along shortest_path(src, dst), with zero SWAPs.
        """
        if src == dst:
            return
        before = list(self.masks)
        path = self.topo.shortest_path(src, dst)
        d = len(path) - 1
        if d == 1:
            self._cx(path[0], path[1])
        else:
            half = [(path[i], path[i + 1]) for i in range(1, d)]
            half += [(path[i], path[i + 1]) for i in range(d - 2, 0, -1)]
            half.append((path[0], path[1]))
            seq = half + half
            for u, v in seq:
                self._cx(u, v)
        expected = list(before)
        expected[dst] ^= before[src]
        if self.masks != expected:
            raise RuntimeError("add_row_into failed to isolate row XOR")


def restore_linear(em: _OpEmitter, L_target: list[int]) -> None:
    """Transform em.masks to L_target using G-edge CNOTs (exact)."""
    n = em.n
    if em.masks == list(L_target):
        return
    inv_lt = gf2_inv(list(L_target))
    # M rows: coefficients of current masks in target basis: row_i(M) has bits for L_target[k].
    # Compute M = B @ inv(L_target) (row i of M = sum over set bits j of B[i] of inv_lt[j]).
    M = []
    for i in range(n):
        b = em.masks[i]
        row = 0
        j = 0
        bb = b
        while bb:
            if bb & 1:
                row ^= inv_lt[j]
            bb >>= 1
            j += 1
        M.append(row)

    # Because _OpEmitter mutates masks directly, mirror every emitted row XOR on M.
    orig_cx = em._cx

    def cx_m(u, v):
        orig_cx(u, v)
        M[v] ^= M[u]

    em._cx = cx_m  # type: ignore[method-assign]

    try:
        for col in range(n):
            if not ((M[col] >> col) & 1):
                # pivot must come from UNPROCESSED rows r >= col (rows < col are pivot rows
                # and must never be added into other rows or they re-pollute earlier columns)
                r = None
                for rr in range(col, n):
                    if rr != col and ((M[rr] >> col) & 1):
                        r = rr
                        break
                if r is None:
                    raise RuntimeError(f"Singular matrix during linear restoration at col {col}")
                em.add_row_into(r, col)
            for i in range(n):
                if i != col and ((M[i] >> col) & 1):
                    em.add_row_into(col, i)
        if M != [1 << i for i in range(n)] or em.masks != list(L_target):
            raise RuntimeError("Linear restoration failed to reach L_target")
    finally:
        em._cx = orig_cx  # type: ignore[method-assign]


def constructive_parity_sweep(em: _OpEmitter, greedy_order: bool = True) -> None:
    """Synthesize remaining target parities by basis decomposition onto chosen wires."""
    guard = 0
    max_iter = len(em.remaining) + 2
    while em.remaining and guard < max_iter:
        guard += 1
        items = sorted(em.remaining.items(), key=lambda kv: (kv[0].bit_count(), kv[0]))
        inv_b = gf2_inv(em.masks)
        best_choice = None
        cand_items = items if (not greedy_order or len(items) <= 48) else items[:48]
        for t, _th in cand_items:
            W = coords_in_basis(t, em.masks, inv_b)
            if not W:
                continue
            # best root r in W minimizing sum of distances to other W nodes
            best_r = None
            best_cost = float("inf")
            for r in W:
                cost = 0
                for w in W:
                    if w != r:
                        cost += max(0, em.topo.dist[w][r] - 1) * 6 + 1
                if cost < best_cost:
                    best_cost = cost
                    best_r = r
            if best_choice is None or best_cost < best_choice[0]:
                best_choice = (best_cost, t, best_r, W)
        if best_choice is None:
            raise RuntimeError("Basis decomposition produced no W for remaining target")
        _, t, r, W = best_choice
        expected = t
        for w in W:
            if w != r:
                em.add_row_into(w, r)
        if em.masks[r] != expected:
            raise RuntimeError(f"Constructive parity mismatch: got {em.masks[r]:#x}, want {expected:#x}")
        em.fire(r)
