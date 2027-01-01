"""Verified block synthesis candidates combining coordinate-space reduction,
local CNOT commutation peephole, and topology-native Steiner constructive synthesis.
"""

from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

from .polynomial import simulate_gates, wrap_angle
from .synthesize import (
    TopologyGraph,
    _OpEmitter,
    constructive_parity_sweep,
    restore_linear,
)

_NATIVE = Path(__file__).resolve().parent / "native"
_CLIB = None


def get_coords_lib():
    global _CLIB
    if _CLIB is not None:
        return _CLIB if _CLIB is not False else None
    dll = _NATIVE / "coords_reduce.dll"
    rs = _NATIVE / "coords_reduce.rs"
    try:
        if not dll.exists() and rs.exists():
            subprocess.run(
                ["rustc", "-O", "--crate-type=cdylib", str(rs), "-o", str(dll)],
                check=True,
                capture_output=True,
                timeout=60,
            )
        lib = ctypes.CDLL(str(dll))
        lib.synth_coords_reduce.argtypes = [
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
        lib.synth_coords_reduce.restype = ctypes.c_int64
        _CLIB = lib
        return lib
    except Exception:
        _CLIB = False
        return None


def peephole_cx_rz(ops, window: int = 60):
    """Fast bitset-accelerated CNOT cancellation over commuting CNOT/RZ gates.

    Exact commutation relations (verified exhaustively on 2/3-qubit Pauli bases):
      - ``cx(u,v)`` commutes with ``cx(x,y)`` iff ``x != v`` and ``y != u``;
      - ``cx(u,v)`` commutes with ``rz(w, theta)`` iff ``w != v`` (RZ on the TARGET of a
        CNOT does NOT commute with the CNOT; RZ on the CONTROL does commute!).

    Maintains OR-bitmasks ``bt`` of intervening CNOT targets and ``bc`` of intervening
    CNOT controls plus intervening RZ wires, so a prior matching ``cx(u,v)`` can be
    popped iff ``bt & (1<<u) == 0`` and ``bc & (1<<v) == 0``. Any non-cx/rz instruction
    acts as an opaque barrier that cannot be crossed.
    """
    stack = []
    barrier_pos = 0  # indices < barrier_pos in stack are unreachable
    for op in ops:
        if op[0] == "cx":
            u, v = op[1], op[2]
            bu, bv = 1 << u, 1 << v
            limit = max(barrier_pos, len(stack) - window)
            found = None
            bt = 0  # OR of (1 << target) for intervening cx only
            bc = 0  # OR of (1 << control) for intervening cx, plus (1 << w) for intervening rz
            for j in range(len(stack) - 1, limit - 1, -1):
                prev = stack[j]
                if prev[0] == "cx":
                    if prev[1] == u and prev[2] == v and not ((bt & bu) or (bc & bv)):
                        found = j
                        break
                    bt |= 1 << prev[2]
                    bc |= 1 << prev[1]
                elif prev[0] == "rz":
                    # RZ on wire w commutes with current cx(u,v) iff w != v; folding w into bc
                    # tests `w == v` via `bc & bv` while never blocking control u via `bt & bu`.
                    bc |= 1 << prev[1]
                else:
                    # Opaque gate: cannot commute past it (restart barrier at j+1)
                    barrier_pos = j + 1
                    break
            if found is not None:
                stack.pop(found)
                # Removing element `found` shifts indices after it down by 1
                if found < barrier_pos:
                    barrier_pos = max(0, barrier_pos - 1)
                continue
        elif op[0] == "rz":
            stack.append(op)
            continue
        else:
            stack.append(op)
            barrier_pos = len(stack) - 1
            continue
        stack.append(op)
    return stack


def _ops_to_gates(ops):
    out = []
    for o in ops:
        if o[0] == "cx":
            out.append(("cx", (), (o[1], o[2])))
        elif o[0] == "rz":
            out.append(("rz", (float(o[2]),), (o[1],)))
        elif o[0] == "x":
            out.append(("x", (), (o[1],)))
    return out


def _peephole_block_gates(gates):
    out = []
    run = []
    for g in gates:
        if g[0] == "cx":
            run.append(("cx", g[2][0], g[2][1]))
        elif g[0] == "rz":
            run.append(("rz", g[2][0], float(g[1][0])))
        else:
            if run:
                out.extend(_ops_to_gates(peephole_cx_rz(run)))
                run = []
            out.append(g)
    if run:
        out.extend(_ops_to_gates(peephole_cx_rz(run)))
    return out


def _run_rust_coords_fast(n, pairs, target_dict, l_target, restarts, max_steps, seed):
    """Call Rust coordinate reducer with sampled candidate pairs for high speed."""
    lib = get_coords_lib()
    if lib is None or n < 2 or n > 64:
        return []
    # sample a fixed sparse superset of pairs (stride-based per call) of size <= 320 for speed
    pairs = list(pairs)
    if len(pairs) > 320:
        import random

        rng = random.Random(seed)
        pairs_sub = rng.sample(pairs, 320)
    else:
        pairs_sub = pairs
    targets = sorted(m for m in target_dict if m != 0)
    k = len(targets)
    if not pairs_sub or k == 0:
        return []
    pa = (ctypes.c_uint32 * (2 * len(pairs_sub)))(*[x for e in pairs_sub for x in e])
    ta = (ctypes.c_uint64 * k)(*targets)
    la = (ctypes.c_uint64 * n)(*l_target) if l_target else None
    cap = 131072
    oa = (ctypes.c_uint32 * cap)()
    cnt = lib.synth_coords_reduce(
        n, pa, len(pairs_sub), ta, k, la, restarts, max_steps, seed, oa, cap
    )
    if cnt <= 0 or cnt * 3 > cap:
        return []
    ops = []
    for idx in range(cnt):
        kind = int(oa[3 * idx])
        a, b = int(oa[3 * idx + 1]), int(oa[3 * idx + 2])
        if kind == 0:
            if a < n and b < n and a != b:
                ops.append(("cx", a, b))
        else:
            if a < n and b < len(targets):
                ops.append(("rz", a, target_dict[targets[b]]))
    return ops


def _finish_and_verify(orig_blk, prefix_ops, n, target_phase, L_target, flips, topo):
    """Simulate prefix, synthesize remaining phase targets from current basis, restore L_target, verify."""
    sim_prefix = _ops_to_gates(prefix_ops)
    blk = simulate_gates(sim_prefix, n)
    rem_phase = {}
    for m, th in target_phase.items():
        diff = wrap_angle(th - blk.cleaned_phase(tol=1e-12).get(m, 0.0))
        if abs(diff) > 1e-9:
            rem_phase[m] = diff
    em = _OpEmitter(n, dict(rem_phase), topo)
    em.masks = list(blk.masks)
    # also account for any extra phase coefficients emitted by prefix not in target_phase (shouldn't happen, but handle)
    for m, th in blk.cleaned_phase(tol=1e-9).items():
        if m not in target_phase and abs(wrap_angle(th)) > 1e-9:
            raise RuntimeError("Unexpected extra phase mask in prefix")
    em.fire_all_present()
    if em.remaining:
        constructive_parity_sweep(em, greedy_order=True)
    restore_linear(em, L_target)
    suffix_ops = _ops_to_gates(em.ops)
    full_ops = list(sim_prefix) + list(suffix_ops)
    # Prefix may itself contain X gates (blk.flips tracks them); emit X only where
    # the desired original-block flip differs from the prefix's current flip.
    for q in range(n):
        if int(flips[q]) ^ int(blk.flips[q]):
            full_ops.append(("x", (), (q,)))
    sb = simulate_gates(full_ops, n)
    dgp = wrap_angle(
        orig_blk.cleaned_global_phase(tol=0.0) - sb.cleaned_global_phase(tol=0.0)
    )
    sb.global_phase += dgp
    ok, msg = orig_blk.equivalent_to(sb, tol=1e-8)
    if not ok:
        raise RuntimeError(f"Candidate exactness check failed: {msg}")
    return full_ops, dgp


def generate_block_candidates(
    orig_gates, n, topo: TopologyGraph, seed: int = 0, mode: str = "logical"
):
    """Generate verified candidate circuits for a block.

    mode='logical': candidates for logical CNOT minimization (may use non-topology edges).
    mode='topology': candidates guaranteed to use only CNOTs on topo undirected edges.
    Returns list of dicts {ops, dgp, cx, rz, label, topo_legal}.
    """
    orig_blk = simulate_gates(orig_gates, n)
    target_phase = orig_blk.phase_dict_for_synthesis(tol=1e-9)
    L_target = list(orig_blk.masks)
    flips = list(orig_blk.flips)
    orig_cx = sum(1 for g in orig_gates if g[0] == "cx")
    out = []

    # Candidate A: commutation-aware CNOT peephole (always topology-preserving relative to input)
    p_gates = _peephole_block_gates(orig_gates)
    ncx_p = sum(1 for g in p_gates if g[0] == "cx")
    sb = simulate_gates(p_gates, n)
    ok, _ = orig_blk.equivalent_to(sb, tol=1e-8)
    if ok and ncx_p <= orig_cx:
        out.append(
            {
                "ops": p_gates,
                "dgp": 0.0,
                "cx": ncx_p,
                "label": "peephole",
                "topo_legal": _all_cx_on_topo(p_gates, topo),
            }
        )

    if n < 2 or n > 64 or not target_phase:
        return out

    # Candidate B: topology-restricted coordinate reduction on G directed pairs (only for dense-CNOT blocks).
    # Skip expensive coordinate search on already compact weight-2 ladders.
    if orig_cx >= 2.2 * max(1, len(target_phase)):
        try:
            raw = _run_rust_coords_fast(
                n,
                topo.dir_pairs,
                target_phase,
                L_target,
                restarts=8,
                max_steps=max(40, min(250, 4 * len(target_phase))),
                seed=seed + 101,
            )
            if raw:
                ops, dgp = _finish_and_verify(
                    orig_blk, raw, n, target_phase, L_target, flips, topo
                )
                ops_clean = _cleanup_ops(ops)
                sb = simulate_gates(ops_clean, n)
                sb.global_phase += dgp
                if orig_blk.equivalent_to(sb, tol=1e-8)[0]:
                    ncx = sum(1 for g in ops_clean if g[0] == "cx")
                    nrz = sum(1 for g in ops_clean if g[0] == "rz")
                    out.append(
                        {
                            "ops": ops_clean,
                            "dgp": dgp,
                            "cx": ncx,
                            "rz": nrz,
                            "label": "coords_topo",
                            "topo_legal": _all_cx_on_topo(ops_clean, topo),
                        }
                    )
        except Exception:
            pass

    # Candidate C: star-uncompute ladder synthesis with overlap target ordering + multi-seed roots
    # (complete-graph star ladders, uncomputed per gadget so L_target restoration is only run once
    # from a clean basis I -> usually tiny restoration; commutation peephole shares ladder prefixes).
    if mode == "logical" and len(target_phase) >= 3:
        import random

        comp_topo = TopologyGraph(
            n, [(i, j) for i in range(n) for j in range(i + 1, n)]
        )
        for s_idx in range(4):
            try:
                rng = random.Random(seed * 131 + s_idx * 17)
                remaining = list(target_phase.items())
                ops_em = []
                last_s = None
                while remaining:
                    if last_s is not None and s_idx % 2 == 0:
                        remaining.sort(
                            key=lambda kv: (
                                -len(last_s & {i for i in range(n) if (kv[0] >> i) & 1})
                                + rng.uniform(0, 0.35)
                            )
                        )
                    m, th = remaining.pop(0)
                    S = [i for i in range(n) if (m >> i) & 1]
                    last_s = set(S)
                    if s_idx in (0, 2):
                        # topology-aware medoid root: minimizes sum of coupling-graph distances
                        root = min(S, key=lambda r: sum(topo.dist[w][r] for w in S))
                    else:
                        root = S[0] if s_idx == 1 else rng.choice(S)
                    seq = [(w, root) for w in sorted(S) if w != root]
                    ops_em.extend(("cx", u, v) for u, v in seq)
                    ops_em.append(("rz", root, th))
                    ops_em.extend(("cx", u, v) for u, v in reversed(seq))
                # interleave-safe peephole on CNOT-only segments between RZs
                cleaned = []
                run = []
                for op in ops_em:
                    if op[0] == "cx":
                        run.append(op)
                    else:
                        cleaned.extend(peephole_cx_rz(run, window=80))
                        run = []
                        cleaned.append(op)
                cleaned.extend(peephole_cx_rz(run, window=80))
                g_u = _ops_to_gates(cleaned)
                # if basis already L_target (true when L_target == I since uncomputed), no restore needed
                sb = simulate_gates(g_u, n)
                if sb.masks != L_target:
                    em = _OpEmitter(n, {}, comp_topo)
                    em.masks = list(sb.masks)
                    restore_linear(em, L_target)
                    g_u.extend(_ops_to_gates(em.ops))
                # Affine flip correction is ALWAYS required (independent of whether linear masks
                # already equal L_target): emit X only where target flip differs from ladder flip.
                sb_lin = simulate_gates(g_u, n)
                for q in range(n):
                    if int(flips[q]) ^ int(sb_lin.flips[q]):
                        g_u.append(("x", (), (q,)))
                sb = simulate_gates(g_u, n)
                dgp = wrap_angle(
                    orig_blk.cleaned_global_phase(tol=0.0)
                    - sb.cleaned_global_phase(tol=0.0)
                )
                sb.global_phase += dgp
                if orig_blk.equivalent_to(sb, tol=1e-8)[0]:
                    ncx = sum(1 for g in g_u if g[0] == "cx")
                    if ncx <= orig_cx:
                        out.append(
                            {
                                "ops": g_u,
                                "dgp": dgp,
                                "cx": ncx,
                                "label": f"uncomp_{s_idx}",
                                "topo_legal": _all_cx_on_topo(g_u, topo),
                            }
                        )
            except Exception:
                continue

    # Candidate D: complete-graph coordinate reduction (logical pre-optimization)
    if mode == "logical" and n <= 40:
        try:
            all_pairs = [(u, v) for u in range(n) for v in range(n) if u != v]
            comp_topo = TopologyGraph(n, all_pairs)
            raw = _run_rust_coords_fast(
                n,
                all_pairs,
                target_phase,
                L_target,
                restarts=8,
                max_steps=max(40, min(250, 4 * len(target_phase))),
                seed=seed + 7,
            )
            if raw:
                ops, dgp = _finish_and_verify(
                    orig_blk, raw, n, target_phase, L_target, flips, comp_topo
                )
                ops_clean = _cleanup_ops(ops)
                sb = simulate_gates(ops_clean, n)
                sb.global_phase += dgp
                if orig_blk.equivalent_to(sb, tol=1e-8)[0]:
                    ncx = sum(1 for g in ops_clean if g[0] == "cx")
                    nrz = sum(1 for g in ops_clean if g[0] == "rz")
                    out.append(
                        {
                            "ops": ops_clean,
                            "dgp": dgp,
                            "cx": ncx,
                            "rz": nrz,
                            "label": "coords_full",
                            "topo_legal": _all_cx_on_topo(ops_clean, topo),
                        }
                    )
        except Exception:
            pass

    return out


def _all_cx_on_topo(gates, topo: TopologyGraph) -> bool:
    for g in gates:
        if g[0] == "cx":
            u, v = g[2]
            if (min(u, v), max(u, v)) not in topo.edge_set:
                return False
    return True


def _cleanup_ops(gates):
    """Remove adjacent duplicate CNOTs in (name, params, qargs) gate tuples."""
    out = []
    for g in gates:
        if g[0] == "cx" and out and out[-1][0] == "cx" and out[-1][2] == g[2]:
            out.pop()
        else:
            out.append(g)
    return out
