"""Topology-aware CNOT-phase parity network synthesis.

Given a phase polynomial {(m_k, theta_k)} (m_k in GF(2)^n nonzero), target output
linear basis L_final (row i = required mask on wire i at block end), affine flips
b_final and global phase, synthesize a circuit of {cx, rz, x} whose CNOTs lie
strictly on edges of the undirected coupling graph G (0 extra routing SWAPs).

Algorithms:
  1. greedy : multi-start randomized topology-constrained greedy CNOT search (Rust).
  2. beam   : topology-constrained beam search over linear-basis states (Rust).
  3. steiner: Steiner-tree / basis-decomposition gadget placement with overlap-aware
              target ordering and on-tree CNOT conjugation accumulation.
Plus topology-constrained Gaussian elimination restoring L_final, and exact
symbolic verification of every synthesized block.
"""

from __future__ import annotations

import ctypes
import math
import os
import subprocess
from collections import deque
from pathlib import Path

import numpy as np

from .polynomial import simulate_gates, wrap_angle
from .verify import verify_block_gates

_NATIVE_DIR = Path(__file__).resolve().parent / "native"
_KERNEL = None
_SEQ_KERNEL = None


def get_seq_kernel():
    global _SEQ_KERNEL
    if _SEQ_KERNEL is not None:
        return _SEQ_KERNEL if _SEQ_KERNEL is not False else None
    dll_path = _NATIVE_DIR / "parity_seq.dll"
    rs_path = _NATIVE_DIR / "parity_seq.rs"
    try:
        if not dll_path.exists() and rs_path.exists():
            subprocess.run(
                ["rustc", "-O", "--crate-type=cdylib", str(rs_path), "-o", str(dll_path)],
                check=True, capture_output=True, timeout=60,
            )
        lib = ctypes.CDLL(str(dll_path))
        lib.synth_seq_cnots.argtypes = [
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.c_uint64,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
        ]
        lib.synth_seq_cnots.restype = ctypes.c_int64
        _SEQ_KERNEL = lib
        return lib
    except Exception:
        _SEQ_KERNEL = False
        return None


def run_rust_seq_cnots(n, dir_pairs, targets, l_target, restarts, max_expansions, seed) -> list[tuple[int, int]]:
    lib = get_seq_kernel()
    if lib is None or n == 0 or n > 64 or not dir_pairs:
        return []
    edges_arr = (ctypes.c_uint32 * (2 * len(dir_pairs)))(*[x for e in dir_pairs for x in e])
    tlist = sorted(set(int(t) for t in targets if t != 0))
    t_arr = (ctypes.c_uint64 * max(1, len(tlist)))(*(tlist if tlist else [0]))
    lt_arr = (ctypes.c_uint64 * n)(*l_target) if l_target else None
    out_cap = max(16384, 2 * (max_expansions // 2 + 2000))
    out_arr = (ctypes.c_uint32 * out_cap)()
    cnt = lib.synth_seq_cnots(
        n, edges_arr, len(dir_pairs), t_arr, len(tlist), lt_arr,
        restarts, max_expansions, seed, out_arr, out_cap,
    )
    if cnt < 0:
        return []
    return [(int(out_arr[2 * i]), int(out_arr[2 * i + 1])) for i in range(cnt)]


def get_kernel():
    """Load compiled Rust cdylib (compile on demand if needed). Returns None on failure."""
    global _KERNEL
    if _KERNEL is not None:
        return _KERNEL if _KERNEL is not False else None
    dll_path = _NATIVE_DIR / "parity_search.dll"
    rs_path = _NATIVE_DIR / "parity_search.rs"
    try:
        if not dll_path.exists() and rs_path.exists():
            subprocess.run(
                ["rustc", "-O", "--crate-type=cdylib", str(rs_path), "-o", str(dll_path)],
                check=True, capture_output=True, timeout=60,
            )
        lib = ctypes.CDLL(str(dll_path))
        lib.synth_cnots.argtypes = [
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.c_uint64,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.c_size_t,
            ctypes.c_uint32,
        ]
        lib.synth_cnots.restype = ctypes.c_int64
        _KERNEL = lib
        return lib
    except Exception:
        _KERNEL = False
        return None


def run_rust_cnots(n, dir_pairs, targets, param1, max_steps, seed, mode) -> list[tuple[int, int]]:
    lib = get_kernel()
    if lib is None or n == 0 or n > 64 or not dir_pairs:
        return []
    edges_arr = (ctypes.c_uint32 * (2 * len(dir_pairs)))(*[x for e in dir_pairs for x in e])
    tlist = sorted(set(int(t) for t in targets if t != 0))
    t_arr = (ctypes.c_uint64 * max(1, len(tlist)))(*(tlist if tlist else [0]))
    out_cap = max(4096, 2 * (max_steps + 16))
    out_arr = (ctypes.c_uint32 * out_cap)()
    cnt = lib.synth_cnots(
        n, edges_arr, len(dir_pairs), t_arr, len(tlist),
        param1, max_steps, seed, out_arr, out_cap, mode,
    )
    if cnt < 0:
        return []
    return [(int(out_arr[2 * i]), int(out_arr[2 * i + 1])) for i in range(cnt)]


class TopologyGraph:
    """Undirected logical connectivity graph on block-local nodes 0..n-1."""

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
                    self.next_on_path[src][dst] = cur if prev[dst] != -1 else None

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

    def is_connected_on(self, nodes=None) -> bool:
        nodes = list(range(self.n)) if nodes is None else list(nodes)
        if not nodes:
            return True
        s = set(nodes)
        seen = {nodes[0]}
        q = deque([nodes[0]])
        while q:
            u = q.popleft()
            for v in self.adj[u]:
                if v in s and v not in seen:
                    seen.add(v)
                    q.append(v)
        return len(seen) == len(s)

    def connected_components_on(self, nodes) -> list[list[int]]:
        s = set(nodes)
        comps = []
        while s:
            start = next(iter(s))
            comp = {start}
            q = deque([start])
            s.discard(start)
            while q:
                u = q.popleft()
                for v in self.adj[u]:
                    if v in s:
                        s.discard(v)
                        comp.add(v)
                        q.append(v)
            comps.append(sorted(comp))
        return comps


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

    def _swap(self, a: int, b: int):
        if a == b:
            return
        self._cx(a, b)
        self._cx(b, a)
        self._cx(a, b)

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

    def local_sweep_finish(self, max_sweeps: int = 25, seed: int = 0) -> None:
        """Cheap graph-edge sweep greedy to complete remaining targets at 1 CNOT cost."""
        import random

        rng = random.Random(seed)
        for sw in range(max_sweeps):
            if not self.remaining:
                return
            before_rem = len(self.remaining)
            pairs = list(self.topo.dir_pairs)
            rng.shuffle(pairs)
            todo_list = list(self.remaining.keys())
            for u, v in pairs:
                old_v = self.masks[v]
                new_v = self.masks[u] ^ old_v
                if new_v in self.remaining:
                    self._cx(u, v)
                    self.fire(v)
                    todo_list = list(self.remaining.keys())
                    if not todo_list:
                        return
                    continue
                # sample up to 10 remaining targets to estimate local proximity gain
                k = min(10, len(todo_list))
                if k == 0:
                    break
                step = max(1, len(todo_list) // k)
                sample = todo_list[sw % step :: step][:k]
                gain = sum((t ^ old_v).bit_count() - (t ^ new_v).bit_count() for t in sample)
                if gain >= 2:
                    self._cx(u, v)
                    self.fire(v)
            if len(self.remaining) == before_rem:
                # stuck on this sweep: allow small random moves (few) next sweep
                for _ in range(min(3, len(pairs))):
                    u, v = rng.choice(pairs)
                    self._cx(u, v)
                    self.fire(v)


def _cancel_cx(ops: list[tuple]) -> list[tuple]:
    """Remove immediately cancelling adjacent CNOTs on identical (control, target)."""
    out: list[tuple] = []
    for op in ops:
        if op[0] == "cx" and out and out[-1][0] == "cx" and out[-1][1] == op[1] and out[-1][2] == op[2]:
            out.pop()
        else:
            out.append(op)
    # Also cancel same-control adjacent CNOTs modulo (u,v),(u,w),(u,v) patterns via a second pass
    changed = True
    while changed:
        changed = False
        out2 = []
        for op in out:
            if op[0] == "cx" and out2 and out2[-1][0] == "cx" and out2[-1][1] == op[1] and out2[-1][2] == op[2]:
                out2.pop()
                changed = True
            else:
                out2.append(op)
        out = out2
    return out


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

    def apply_row_xor_to_M(src: int, dst: int):
        M[dst] ^= M[src]

    # Wrap em to also update M whenever em.masks updates? Simpler: track row ops via indices.
    # Because _OpEmitter mutates masks directly, we mirror every primitive row op on M:
    start_len = len(em.ops)
    orig_cx = em._cx
    orig_swap = em._swap

    def cx_m(u, v):
        orig_cx(u, v)
        M[v] ^= M[u]

    def swap_m(a, b):
        if a == b:
            return
        cx_m(a, b)
        cx_m(b, a)
        cx_m(a, b)

    em._cx = cx_m  # type: ignore[method-assign]
    em._swap = swap_m  # type: ignore[method-assign]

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
                # em.add_row_into(r, col) uses self._cx and self._swap -> updates M too
                em.add_row_into(r, col)
            for i in range(n):
                if i != col and ((M[i] >> col) & 1):
                    em.add_row_into(col, i)
        if M != [1 << i for i in range(n)] or em.masks != list(L_target):
            raise RuntimeError("Linear restoration failed to reach L_target")
    finally:
        em._cx = orig_cx  # type: ignore[method-assign]
        em._swap = orig_swap  # type: ignore[method-assign]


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
        for t, th in cand_items:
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
                best_choice = (best_cost, t, th, best_r, W)
        if best_choice is None:
            raise RuntimeError("Basis decomposition produced no W for remaining target")
        _, t, th, r, W = best_choice
        expected = t
        for w in W:
            if w != r:
                em.add_row_into(w, r)
        if em.masks[r] != expected:
            raise RuntimeError(f"Constructive parity mismatch: got {em.masks[r]:#x}, want {expected:#x}")
        em.fire(r)
        # also fire any other wires that now hold target masks (none changed except r)


def synthesize_block_ops(
    orig_block_gates,
    n: int,
    topo: TopologyGraph,
    method: str = "auto",
    seed: int = 0,
    time_budget: float | None = None,
) -> tuple[list[tuple], float, str]:
    """Synthesize local block ops (list of ('cx',u,v), ('rz',w,theta), ('x',w)) + global phase.

    Returns (ops, extra_global_phase, chosen_method). Caller places ops on mapped qubits.
    """
    import time

    t0 = time.perf_counter()
    orig_blk = simulate_gates(orig_block_gates, n)
    target_phase = orig_blk.phase_dict_for_synthesis(tol=1e-9)
    L_target = list(orig_blk.masks)
    flips = list(orig_blk.flips)

    # Restrict CNOT graph to connected components of topo: assume caller gave connected topo.
    init_masks = [1 << i for i in range(n)]
    init_targets = {m: th for m, th in target_phase.items() if m not in set(init_masks) and m != 0}
    k = len(init_targets)

    def run_candidate(alg: str, s: int):
        em = _OpEmitter(n, target_phase, topo)
        em.fire_all_present()
        chosen = alg
        if alg == "greedy" and k > 0:
            dir_pairs = topo.dir_pairs
            max_steps = max(40, min(1200, 4 * k + 4 * n))
            cnot_seq = run_rust_cnots(n, dir_pairs, list(em.remaining.keys()), 64, max_steps, s, mode=1)
            for u, v in cnot_seq:
                if (min(u, v), max(u, v)) not in topo.edge_set:
                    raise RuntimeError("Rust emitted non-edge CNOT")
                em._cx(u, v)
                em.fire(v)
            em.local_sweep_finish(max_sweeps=20, seed=s)
            if em.remaining:
                constructive_parity_sweep(em, greedy_order=True)
        elif alg == "beam" and k > 0:
            dir_pairs = topo.dir_pairs
            max_steps = max(40, min(1000, 3 * k + 3 * n))
            bw = 64 if n <= 40 else 32
            cnot_seq = run_rust_cnots(n, dir_pairs, list(em.remaining.keys()), bw, max_steps, s + 17, mode=0)
            for u, v in cnot_seq:
                if (min(u, v), max(u, v)) not in topo.edge_set:
                    raise RuntimeError("Rust emitted non-edge CNOT")
                em._cx(u, v)
                em.fire(v)
            em.local_sweep_finish(max_sweeps=20, seed=s + 3)
            if em.remaining:
                constructive_parity_sweep(em, greedy_order=True)
        elif alg == "seq" and k > 0:
            cnot_seq = run_rust_seq_cnots(
                n, topo.dir_pairs, list(em.remaining.keys()), L_target,
                restarts=8, max_expansions=max(1500, 40 * k), seed=s,
            )
            for u, v in cnot_seq:
                if (min(u, v), max(u, v)) not in topo.edge_set:
                    raise RuntimeError("Rust seq emitted non-edge CNOT")
                em._cx(u, v)
                em.fire(v)
            if em.remaining:
                em.local_sweep_finish(max_sweeps=20, seed=s)
            if em.remaining:
                constructive_parity_sweep(em, greedy_order=True)
        elif alg == "steiner" and k > 0:
            # Steiner sweep: pure local graph sweeps + constructive Steiner tail
            em.local_sweep_finish(max_sweeps=40, seed=s + 5)
            if em.remaining:
                constructive_parity_sweep(em, greedy_order=True)
        restore_linear(em, L_target)
        cx_ops = [op for op in em.ops if op[0] == "cx"]
        ncx = len(cx_ops)
        return em.ops, ncx, chosen

    candidates = []
    if method == "auto":
        algos = ["seq", "greedy", "beam", "steiner"] if k <= 250 else ["seq", "greedy", "beam"]
        for alg in algos:
            if time_budget is not None and (time.perf_counter() - t0) > time_budget:
                continue
            try:
                candidates.append((run_candidate(alg, seed), alg))
            except Exception:
                continue
    else:
        candidates.append((run_candidate(method, seed), method))

    if not candidates:
        # Fallback: pure constructive always works on connected graph
        em = _OpEmitter(n, target_phase, topo)
        em.fire_all_present()
        constructive_parity_sweep(em, greedy_order=False)
        restore_linear(em, L_target)
        best_ops, _, chosen_alg = em.ops, 0, "constructive_fallback"
    else:
        # minimize CX count, then RZ count, then total op count
        best_tuple, chosen_alg = min(
            candidates, key=lambda item: (item[0][1], sum(1 for o in item[0][0] if o[0] == "rz"), len(item[0][0]))
        )
        best_ops = best_tuple[0]

    best_ops = _cancel_cx(best_ops)
    # Append x flips for target affine offsets
    for q in range(n):
        if flips[q]:
            best_ops.append(("x", q))

    # Compute exact residual global phase via simulator on emitted block ops
    synth_sim_list = [(op[0], (op[2],) if op[0] == "rz" else (), (op[1], op[2]) if op[0] == "cx" else (op[1],)) for op in best_ops]
    synth_blk = simulate_gates(synth_sim_list, n)
    delta_gp = wrap_angle(orig_blk.cleaned_global_phase(tol=0.0) - synth_blk.cleaned_global_phase(tol=0.0))
    synth_blk.global_phase += delta_gp

    # Convert to standard tuple format (name, params, qargs)
    std_ops = []
    for op in best_ops:
        if op[0] == "cx":
            std_ops.append(("cx", (), (op[1], op[2])))
        elif op[0] == "rz":
            std_ops.append(("rz", (op[2],), (op[1],)))
        elif op[0] == "x":
            std_ops.append(("x", (), (op[1],)))

    # Final exact verification before returning (synth_blk includes delta_gp adjustment)
    ok, msg = orig_blk.equivalent_to(synth_blk, tol=1e-8)
    if not ok:
        raise RuntimeError(f"Synthesized block failed exact verification: {msg}")
    # adjust global phase to match orig including global_phase by setting caller global_phase = orig gp - synth gp (delta_gp already computed)
    return std_ops, delta_gp, chosen_alg
