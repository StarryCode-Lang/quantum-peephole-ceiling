"""Topology-preserving local CNOT-phase window resynthesis and CNOT peephole cleanup.

Every replacement window is verified by exact symbolic phase-polynomial equivalence
(including output affine masks, phase dictionary and global phase) before acceptance,
and all emitted CNOTs are checked to lie on allowed topology edges (0 routing SWAPs).
"""

from __future__ import annotations

import math

from qiskit import QuantumCircuit

from .polynomial import PhasePolyBlock, simulate_gates, wrap_angle
from .synthesize import TopologyGraph, _OpEmitter, constructive_parity_sweep, restore_linear


def commutes(op1: tuple, op2: tuple) -> bool:
    """Commutation for cx/rz tuples: ('cx', u, v) or ('rz', w, th)."""
    k1, k2 = op1[0], op2[0]
    if k1 == "cx" and k2 == "cx":
        return op1[2] != op2[1] and op2[2] != op1[1]
    if k1 == "cx" and k2 == "rz":
        return op1[2] != op2[1]
    if k1 == "rz" and k2 == "cx":
        return op2[2] != op1[1]
    return True


def peephole_cx_rz(ops: list[tuple], window: int = 80) -> list[tuple]:
    """Cancel CNOTs across commuting intervening CNOTs and RZs on non-target wires."""
    stack: list[tuple] = []
    for op in ops:
        if op[0] == "cx":
            limit = max(0, len(stack) - window)
            found = None
            for j in range(len(stack) - 1, limit - 1, -1):
                prev = stack[j]
                if prev[0] == "cx" and prev[1] == op[1] and prev[2] == op[2]:
                    ok = True
                    for k in range(j + 1, len(stack)):
                        if not commutes(prev, stack[k]):
                            ok = False
                            break
                    if ok:
                        found = j
                    break
                if not commutes(op, stack[j]):
                    break
            if found is not None:
                stack.pop(found)
                continue
        stack.append(op)
    return stack


def _convert_window_gates(gates, mapping) -> list[tuple]:
    out = []
    for nm, pr, qa in gates:
        mqa = tuple(mapping[q] for q in qa)
        out.append((nm, tuple(pr), mqa))
    return out


def _ops_to_gate_tuples(ops) -> list[tuple]:
    res = []
    for o in ops:
        if o[0] == "cx":
            res.append(("cx", (), (o[1], o[2])))
        elif o[0] == "rz":
            res.append(("rz", (o[2],), (o[1],)))
        elif o[0] == "x":
            res.append(("x", (), (o[1],)))
    return res


def optimize_local_block_peephole(gates, n_local: int) -> tuple[list[tuple], float]:
    """Peephole cleanup on pure cx/rz runs inside a block. Returns (new_gates, dgp=0)."""
    out = []
    run = []
    for g in gates:
        if g[0] in ("cx", "rz"):
            if g[0] == "cx":
                run.append(("cx", g[2][0], g[2][1]))
            else:
                run.append(("rz", g[2][0], float(g[1][0])))
        else:
            if run:
                for o in peephole_cx_rz(run):
                    out.append(_ops_to_gate_tuples([o])[0])
                run = []
            out.append(g)
    if run:
        for o in peephole_cx_rz(run):
            out.append(_ops_to_gate_tuples([o])[0])
    return out, 0.0


def resynthesize_window_on_graph(
    win_gates: list[tuple],
    win_qubits: list[int],
    topo_sub: TopologyGraph,
    allow_cx_pairs: set[tuple[int, int]] | None = None,
) -> tuple[list[tuple], float] | None:
    """Try topology-local synthesis candidates for a window on m local qubits.

    Returns (ops_gate_tuples, delta_global_phase) or None if no improvement found.
    """
    m = len(win_qubits)
    l2s = {q: i for i, q in enumerate(win_qubits)}
    local_g = [(nm, pr, tuple(l2s[q] for q in qa)) for nm, pr, qa in win_gates]
    orig_blk = simulate_gates(local_g, m)
    tp = orig_blk.phase_dict_for_synthesis(tol=1e-9)
    L_target = orig_blk.masks
    flips = orig_blk.flips

    candidates: list[tuple[list, float]] = []

    # Candidate 1: pure commutation-aware CNOT peephole on window cx/rz runs
    p_g, _ = optimize_local_block_peephole(local_g, m)
    ncx1 = sum(1 for g in p_g if g[0] == "cx")
    orig_cx = sum(1 for g in local_g if g[0] == "cx")
    if ncx1 < orig_cx:
        candidates.append((_ops_to_gate_tuples_from_gates(p_g), 0.0))

    # Candidate 2: constructive basis-decomposition synthesis on induced topology graph
    if m >= 2 and tp:
        em = _OpEmitter(m, dict(tp), topo_sub)
        em.fire_all_present()
        try:
            constructive_parity_sweep(em, greedy_order=True)
            restore_linear(em, L_target)
            for q in range(m):
                if flips[q]:
                    em.ops.append(("x", q))
            ops2 = em.ops
            if allow_cx_pairs is not None:
                ok_topo = all((min(o[1], o[2]), max(o[1], o[2])) in allow_cx_pairs for o in ops2 if o[0] == "cx")
            else:
                ok_topo = True
            ncx2 = sum(1 for o in ops2 if o[0] == "cx")
            if ok_topo and ncx2 < orig_cx:
                gt2 = _ops_to_gate_tuples(ops2)
                sb = simulate_gates(gt2, m)
                dgp = wrap_angle(orig_blk.cleaned_global_phase(tol=0.0) - sb.cleaned_global_phase(tol=0.0))
                sb.global_phase += dgp
                ok, _ = orig_blk.equivalent_to(sb, tol=1e-8)
                if ok:
                    candidates.append((gt2, dgp))
        except Exception:
            pass

    if not candidates:
        return None

    # Verify candidate 1 exactness too and pick minimum CNOT count
    best = None
    for gt, dgp in candidates:
        sb = simulate_gates(gt, m)
        if dgp == 0.0:
            dgp = wrap_angle(orig_blk.cleaned_global_phase(tol=0.0) - sb.cleaned_global_phase(tol=0.0))
            sb.global_phase += dgp
        ok, _ = orig_blk.equivalent_to(sb, tol=1e-8)
        if not ok:
            continue
        ncx = sum(1 for g in gt if g[0] == "cx")
        key = ncx
        if best is None or key < best[0]:
            # map back from sub indices to original local qubit indices
            mapped = [(nm, pr, tuple(win_qubits[q] for q in qa)) for nm, pr, qa in gt]
            best = (key, mapped, dgp)
    if best is None:
        return None
    return best[1], best[2]


def _ops_to_gate_tuples_from_gates(gates):
    return list(gates)


def topology_local_cleanup(
    qc: QuantumCircuit,
    coupling_map=None,
    topology_edges=None,
    max_window_cx: int = 12,
    rounds: int = 2,
    include_x: bool = True,
) -> QuantumCircuit:
    """Run sliding-window CNOT-phase resynthesis on {x,cx,rz} blocks of a circuit.

    All emitted CNOTs stay on the given topology edges; qubit labels unchanged.
    """
    n_total = qc.num_qubits
    if coupling_map is not None:
        edges = [(int(u), int(v)) for u, v in coupling_map.get_edges() if int(u) < n_total and int(v) < n_total]
    elif topology_edges is not None:
        edges = list(topology_edges)
    else:
        edges = []
    topo_full = TopologyGraph(n_total, edges)
    und_edges = topo_full.edge_set

    block_names = {"cx", "rz"} | ({"x"} if include_x else set())

    out = qc.copy_empty_like()
    out.global_phase = float(qc.global_phase)
    total_gp = 0.0

    cur: list = []
    cur_qs: set[int] = set()

    def flush():
        nonlocal total_gp
        if not cur:
            return
        gates = list(cur)
        cur.clear()
        qs = sorted(cur_qs)
        cur_qs.clear()
        # only keep window if graph induced on active qubits is connected? windows handle subsets anyway
        # process in overlapping windows bounded by CNOT count, only non-overlapping windows per pass
        m = len(qs)
        g2l = {g: i for i, g in enumerate(qs)}
        lg = [(nm, pr, tuple(g2l[q] for q in qa)) for nm, pr, qa in gates]
        if sum(1 for g in lg if g[0] == "cx") < 4:
            for nm, pr, qa in lg:
                _emit(out, nm, pr, [qs[q] for q in qa])
            return

        # sliding non-overlapping windows (pack gates into chunks of <= max_window_cx CNOTs)
        chunks: list[list] = []
        chunk = []
        ccx = 0
        for g in lg:
            if g[0] == "cx" and ccx >= max_window_cx:
                chunks.append(chunk)
                chunk = []
                ccx = 0
            chunk.append(g)
            if g[0] == "cx":
                ccx += 1
        if chunk:
            chunks.append(chunk)

        for ch in chunks:
            ch_qs = sorted({q for g in ch for q in g[2]})
            cm_set = set(ch_qs)
            sub_edges = []
            for u, v in und_edges:
                # u, v are global indices in topo_full; map to ch local
                pass
            # local indices 0..len(ch_qs)-1
            ch_local_pos = {q: i for i, q in enumerate(ch_qs)}
            sub_e = []
            for (u, v) in topo_full.und_edges:
                # map global edge endpoints to ch local indices if present in chunk qubit set
                # ch_qs are block-local q indices (in lg coordinates) - convert via qs[q]
                pass
            # Simpler: build induced topology directly on chunk-local qubits using global q indices
            glob_qs = [qs[q] for q in ch_qs]
            gset = set(glob_qs)
            sub_und = []
            for a_i, ga in enumerate(glob_qs):
                for gb in glob_qs[a_i + 1:]:
                    if (min(ga, gb), max(ga, gb)) in und_edges:
                        sub_und.append((a_i, glob_qs.index(gb)))
            if not sub_und and len(ch_qs) > 1:
                for nm, pr, qa in ch:
                    _emit(out, nm, pr, [qs[q] for q in qa])
                continue
            sub_topo = TopologyGraph(len(ch_qs), sub_und)
            ch_local = []
            chmap = {q: ch_local_pos[q] for q in ch_qs}
            for nm, pr, qa in ch:
                ch_local.append((nm, pr, tuple(chmap[q] for q in qa)))
            orig_cx = sum(1 for g in ch_local if g[0] == "cx")
            res = resynthesize_window_on_graph(ch_local, list(range(len(ch_qs))), sub_topo, sub_topo.edge_set)
            if res is not None:
                new_g, dgp = res
                new_cx = sum(1 for g in new_g if g[0] == "cx")
                if new_cx < orig_cx:
                    total_gp += dgp
                    for nm, pr, qa in new_g:
                        # qa indices refer to ch_qs positions (0..len(ch_qs)-1) -> map to block local q via ch_qs[q]
                        block_local_q = ch_qs[qa[0]] if nm != "cx" else ch_qs[qa[0]]
                        if nm == "cx":
                            ql = [ch_qs[qa[0]], ch_qs[qa[1]]]
                            _emit(out, nm, pr, [qs[q] for q in ql])
                        else:
                            ql = [ch_qs[q] for q in qa]
                            _emit(out, nm, pr, [qs[q] for q in ql])
                    continue
            for nm, pr, qa in ch:
                _emit(out, nm, pr, [qs[q] for q in qa])

    for inst in qc.data:
        name = inst.operation.name
        qidx = [qc.find_bit(q).index for q in inst.qubits]
        cidx = [qc.find_bit(c).index for c in inst.clbits]
        if name in block_names and not cidx:
            try:
                params = tuple(float(p) for p in inst.operation.params)
                cur.append((name, params, tuple(qidx)))
                cur_qs.update(qidx)
                continue
            except Exception:
                pass
        flush()
        out.append(inst.operation, qidx, cidx)
    flush()
    out.global_phase = (float(out.global_phase) + total_gp) % (2.0 * math.pi)
    return out


def _emit(out: QuantumCircuit, name: str, params, qlist):
    if name == "cx":
        out.cx(qlist[0], qlist[1])
    elif name == "rz":
        out.rz(params[0], qlist[0])
    elif name == "x":
        out.x(qlist[0])
    else:
        raise ValueError(name)
