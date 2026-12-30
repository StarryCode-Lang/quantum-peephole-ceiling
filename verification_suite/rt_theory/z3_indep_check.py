import itertools
import json
import os
import time

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
import z3


def legal_circ(circ, edges):
    es = {tuple(sorted(e)) for e in edges}
    return all(c != t and tuple(sorted((c, t))) in es for c, t in circ)


def line_edges(n):
    return [(i, i + 1) for i in range(n - 1)]


def star_edges(n):
    return [(0, i) for i in range(1, n)]


def gates_from_edges(edges):
    g = []
    for u, v in edges:
        g.append((u, v))
        g.append((v, u))
    return g


def sim_scalar(n, circ):
    out_cols = []
    for j in range(n):
        x = 1 << j
        for c, t in circ:
            if (x >> c) & 1:
                x ^= 1 << t
        out_cols.append(x)
    rows = [0] * n
    for j in range(n):
        for r in range(n):
            if (out_cols[j] >> r) & 1:
                rows[r] |= 1 << j
    return rows


def perm_matrix_rows(pi):
    n = len(pi)
    rows = [0] * n
    for j, pj in enumerate(pi):
        rows[pj] |= 1 << j
    return rows


def py_bfs(n, gates):
    from collections import deque
    id_rows = tuple(1 << i for i in range(n))
    dist = {id_rows: 0}
    q = deque([id_rows])
    while q:
        r = q.popleft()
        d = dist[r]
        for c, t in gates:
            r2 = list(r)
            r2[t] ^= r2[c]
            r2 = tuple(r2)
            if r2 not in dist:
                dist[r2] = d + 1
                q.append(r2)
    return dist


def z3_synth(n, edges, target_rows, k, timeout_ms=20000):
    """Own QF_BV gate-selector encoding. Selectors 0..len(gates)-1 are gates, value len(gates) = no-op."""
    gates = gates_from_edges(edges)
    s = z3.SolverFor("QF_BV")
    s.set(timeout=timeout_ms)
    num_opts = len(gates) + 1
    sbits = max(1, (num_opts - 1).bit_length())
    rows = [z3.BitVecVal(1 << i, n) for i in range(n)]
    sel_vars = []
    for step in range(k):
        sel = z3.BitVec(f"s_{step}", sbits)
        sel_vars.append(sel)
        vec = list(rows)
        for gi, (c, tt) in enumerate(gates):
            vec_after = list(vec)
            vec_after[tt] = vec[tt] ^ vec[c]
            vec = [z3.If(sel == gi, vec_after[r], vec[r]) for r in range(n)]
        rows = vec
    for r in range(n):
        s.add(rows[r] == z3.BitVecVal(target_rows[r], n))
    res = s.check()
    if res == z3.sat:
        m = s.model()
        sels = [m.eval(v).as_long() for v in sel_vars]
        wit = [gates[v] for v in sels if v != len(gates)]
        ok = sim_scalar(n, wit) == target_rows and legal_circ(wit, edges)
        return "sat", len(wit), ok
    return ("unsat" if res == z3.unsat else "unknown"), None, None


def main():
    t0 = time.time()
    fixture = json.load(open("formal/certificates/theorem_witnesses.json", encoding="utf-8"))
    d_l4 = py_bfs(4, gates_from_edges(line_edges(4)))
    d_s4 = py_bfs(4, gates_from_edges(star_edges(4)))

    z3_results = []
    for topo, dist, edges in (("line", d_l4, line_edges(4)), ("star", d_s4, star_edges(4))):
        for dtarget in (3, 5, 8):
            cand = next(rows for rows, d in dist.items() if d == dtarget)
            st_d, wl, wok = z3_synth(4, edges, list(cand), dtarget)
            st_dm, _, _ = z3_synth(4, edges, list(cand), dtarget - 1)
            ok = st_d == "sat" and wok and st_dm == "unsat"
            z3_results.append({"case": f"n4_{topo}_d{dtarget}", "sat_at_d": st_d, "unsat_at_dm1": st_dm, "witness_ok": wok, "passed": ok})

    for n in range(4, 9):
        pi = list(range(n))
        pi[1], pi[2] = 2, 1
        trows = list(perm_matrix_rows(pi))
        st8, _, wok = z3_synth(n, star_edges(n), trows, 8)
        st7, _, _ = z3_synth(n, star_edges(n), trows, 7)
        z3_results.append({"case": f"star_leaf_swap_n{n}_exact8", "sat_at_8": st8, "unsat_at_7": st7, "passed": st8 == "sat" and wok and st7 == "unsat"})
        print("done leaf swap n=", n, flush=True)

    z3_n6 = []
    for i, it in enumerate(fixture["star6_orbits"]):
        if it["cost"] in (3, 6, 8, 9, 10, 12):
            st_u, _, _ = z3_synth(6, star_edges(6), it["target_rows"], it["cost"] - 1, 25000)
            st_s, wl, wok = z3_synth(6, star_edges(6), it["target_rows"], it["cost"], 25000)
            ok = st_u == "unsat" and st_s == "sat" and wok
            z3_n6.append({"topo": "star", "idx": i, "c0": it["c0"], "lc": it["leaf_cycles"], "cost": it["cost"],
                          "z3_cost_minus_1": st_u, "z3_cost": st_s, "witness_ok": wok, "independently_proven_exact": ok})
            print("done star6 class", i, it["c0"], it["leaf_cycles"], st_u, st_s, flush=True)
    for i, it in enumerate(fixture["lnn6_extra_exact"]):
        if it["cost"] <= 12:
            st_u, _, _ = z3_synth(6, line_edges(6), it["target_rows"], it["cost"] - 1, 25000)
            st_s, wl, wok = z3_synth(6, line_edges(6), it["target_rows"], it["cost"], 25000)
            ok = st_u == "unsat" and st_s == "sat" and wok
            z3_n6.append({"topo": "line", "label": it["label"], "cost": it["cost"],
                          "z3_cost_minus_1": st_u, "z3_cost": st_s, "witness_ok": wok, "independently_proven_exact": ok})
            print("done lnn6", it["label"], st_u, st_s, flush=True)

    out = {"results": z3_results, "n6_independent_checks": z3_n6,
           "n6_independently_proven_count": sum(1 for x in z3_n6 if x.get("independently_proven_exact")),
           "n6_attempted_exact_count": sum(1 for x in z3_n6 if "independently_proven_exact" in x),
           "elapsed_s": time.time() - t0}
    json.dump(out, open("verification_suite/rt_theory/z3_indep_results.json", "w"), indent=2)
    print("DONE z3 proven:", out["n6_independently_proven_count"], "/", out["n6_attempted_exact_count"], flush=True)


if __name__ == "__main__":
    main()
