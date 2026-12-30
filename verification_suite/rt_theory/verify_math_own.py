"""Independent red-team mathematical verification (written from scratch by rt-theory).
No repository verifier code imported. Does not touch formal/.
"""
import itertools
import json
import math
import os
import random
import time
from collections import deque, Counter

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import z3

OUT = {}


def rows_to_key(rows, n):
    k = 0
    for i, r in enumerate(rows):
        k |= (r & ((1 << n) - 1)) << (n * i)
    return k


def key_to_rows(k, n):
    return [(k >> (n * i)) & ((1 << n) - 1) for i in range(n)]


def sim_rows(n, circ):
    rows = [1 << i for i in range(n)]
    for c, t in circ:
        assert 0 <= c < n and 0 <= t < n and c != t
        rows[t] ^= rows[c]
    return rows


def sim_scalar(n, circ):
    """Independent basis-ket simulation: apply gate unitary permutation to |x> for every x."""
    # Track mapping on each basis ket independently
    out_cols = []
    for j in range(n):
        x = 1 << j
        for c, t in circ:
            if (x >> c) & 1:
                x ^= 1 << t
        out_cols.append(x)
    # Convert column images to row bitmasks: (M)_{r,j} = 1 iff bit r of col_image[j]
    rows = [0] * n
    for j in range(n):
        for r in range(n):
            if (out_cols[j] >> r) & 1:
                rows[r] |= 1 << j
    return rows


def legal_circ(circ, edges):
    es = {tuple(sorted(e)) for e in edges}
    return all(c != t and tuple(sorted((c, t))) in es for c, t in circ)


def line_edges(n):
    return [(i, i + 1) for i in range(n - 1)]


def star_edges(n):
    return [(0, i) for i in range(1, n)]


def gates_from_edges(edges, bidir=True):
    g = []
    for u, v in edges:
        g.append((u, v))
        if bidir:
            g.append((v, u))
    return g


def py_bfs(n, gates):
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


def gf2_rank(rows, col_indices):
    # project rows onto col_indices
    rr = []
    for r in rows:
        v = 0
        for j, c in enumerate(col_indices):
            if (r >> c) & 1:
                v |= 1 << j
        rr.append(v)
    piv = 0
    m = len(col_indices)
    for col in range(m):
        p = None
        for i in range(piv, len(rr)):
            if (rr[i] >> col) & 1:
                p = i
                break
        if p is not None:
            rr[piv], rr[p] = rr[p], rr[piv]
            for i in range(len(rr)):
                if i != piv and ((rr[i] >> col) & 1):
                    rr[i] ^= rr[piv]
            piv += 1
    return piv


def perm_matrix_rows(pi):
    n = len(pi)
    rows = [0] * n
    for j, pj in enumerate(pi):
        rows[pj] |= 1 << j
    return tuple(rows)


def cycle_struct(pi):
    n = len(pi)
    vis = [False] * n
    c0 = 0
    x = 0
    while not vis[x]:
        vis[x] = True
        c0 += 1
        x = pi[x]
    rem = []
    for s in range(1, n):
        if not vis[s]:
            l = 0
            y = s
            while not vis[y]:
                vis[y] = True
                l += 1
                y = pi[y]
            rem.append(l)
    rem.sort(reverse=True)
    return (c0, tuple(rem))


def check_equal(desc, cond, detail=""):
    OUT[desc] = {"passed": bool(cond), "detail": detail}
    if not cond:
        print("FAIL:", desc, detail)


def main():
    t_start = time.time()
    summary = json.load(open("formal/certificates/verification_summary.json", encoding="utf-8"))
    fixture = json.load(open("formal/certificates/theorem_witnesses.json", encoding="utf-8"))

    # 1. Pure Python BFS n=2,3,4 line and star, compare group order & summary
    for n in (2, 3, 4):
        gl_order = math.prod((1 << n) - (1 << i) for i in range(n))
        for name, edges in (("line", line_edges(n)), ("star", star_edges(n))):
            d = py_bfs(n, gates_from_edges(edges))
            hist = [0] * (max(d.values()) + 1)
            for v in d.values():
                hist[v] += 1
            maxd = max(d.values())
            ex = sorted(k for k, v in d.items() if v == maxd)
            srec = [c for c in summary["stages"]["full_gl_bfs"]["cases"] if c["topo"] == name and c["n"] == n][0]
            check_equal(f"py_bfs_{name}_{n}", len(d) == gl_order and maxd == srec["diameter"] and hist == srec["hist"] and [list(k) for k in ex] == srec["extremes_rows"],
                        f"states={len(d)} gl={gl_order} D={maxd} #ex={len(ex)}")
            if name == "line":
                rev = tuple(1 << (n - 1 - i) for i in range(n))
                check_equal(f"line_{n}_unique_rev", ex == [rev] and maxd == n * n - 1)

    # Also extract all states of GL(4,2) once for cut-rank exhaustive checks
    d_line4 = py_bfs(4, gates_from_edges(line_edges(4)))
    all_states4 = list(d_line4.keys())

    # Precompute cut terms on all 7 canonical bipartitions (fix 0 in A)
    cuts4 = []
    for r in range(1, 4):
        for sub in itertools.combinations([1, 2, 3], r - 1):
            A = tuple(sorted((0,) + sub))
            B = tuple(i for i in range(4) if i not in A)
            term_map = {}
            for m in all_states4:
                rw = gf2_rank_rows_cols(m, A, A)
                rz = gf2_rank_rows_cols(m, B, B)
                term_map[m] = abs(rw - len(A)) + abs(rz - len(B))
            cuts4.append((frozenset(A), term_map))
    cut_lookup = {A: tm for A, tm in cuts4}

    # Enumerate all 16 labeled trees on 4 vertices
    all_edges4 = list(itertools.combinations(range(4), 2))
    labeled_trees = []
    for comb in itertools.combinations(all_edges4, 3):
        adj = {i: [] for i in range(4)}
        for u, v in comb:
            adj[u].append(v)
            adj[v].append(u)
        seen = {0}
        stack = [0]
        while stack:
            x = stack.pop()
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        if len(seen) == 4:
            labeled_trees.append(list(comb))
    assert len(labeled_trees) == 16
    # Check isomorphism classes are only P4 and K1,3
    path_cnt = sum(1 for es in labeled_trees if sorted(Counter(x for e in es for x in e).values()) == [1, 1, 2, 2])
    star_cnt = sum(1 for es in labeled_trees if sorted(Counter(x for e in es for x in e).values()) == [1, 1, 1, 3])
    check_equal("n4_trees_16_iso_classes", path_cnt == 12 and star_cnt == 4, f"path={path_cnt}, star={star_cnt}")

    total_exhaustive_checks = 0
    for ti, es in enumerate(labeled_trees):
        dist = py_bfs(4, gates_from_edges(es))
        cut_sets = []
        for u, v in es:
            adj = {i: [] for i in range(4)}
            for a, b in es:
                adj[a].append(b)
                adj[b].append(a)
            seen = {u}
            stack = [u]
            while stack:
                x = stack.pop()
                for y in adj[x]:
                    if y != v and y not in seen:
                        seen.add(y)
                        stack.append(y)
            # canonical cut key with 0 in A
            A = frozenset(seen if 0 in seen else set(range(4)) - seen)
            cut_sets.append(A)
        bad = 0
        for m in all_states4:
            lb = sum(cut_lookup[A][m] for A in cut_sets)
            total_exhaustive_checks += 1
            if lb > dist[m]:
                bad += 1
        if bad:
            print("LB violation on tree", ti, es, bad)
        OUT.setdefault("cut_rank_16_trees_exhaustive", {"passed": True, "violations": 0, "checked": 0})
        OUT["cut_rank_16_trees_exhaustive"]["violations"] += bad
    OUT["cut_rank_16_trees_exhaustive"]["checked"] = total_exhaustive_checks
    OUT["cut_rank_16_trees_exhaustive"]["passed"] = OUT["cut_rank_16_trees_exhaustive"]["violations"] == 0

    # Relabeling equivariance check for LB_tree on random relabelings and trees n=2..8
    rng = random.Random(20261230)
    def lb_tree_direct(n, tree_edges, rows):
        tot = 0
        for (u, v) in tree_edges:
            adj = {i: [] for i in range(n)}
            for a, b in tree_edges:
                adj[a].append(b)
                adj[b].append(a)
            A = {u}
            stack = [u]
            while stack:
                x = stack.pop()
                for y in adj[x]:
                    if y != v and y not in A:
                        A.add(y)
                        stack.append(y)
            B = set(range(n)) - A
            rw = gf2_rank_rows_cols(rows, sorted(A), sorted(A))
            rz = gf2_rank_rows_cols(rows, sorted(B), sorted(B))
            tot += abs(rw - len(A)) + abs(rz - len(B))
        return tot

    equiv_bad = 0
    for _ in range(500):
        n = rng.randint(2, 7)
        # random tree via random Pruefer sequence
        pr = [rng.randrange(n) for _ in range(n - 2)]
        deg = [1] * n
        for p in pr:
            deg[p] += 1
        es = []
        for p in pr:
            leaf = next(i for i in range(n) if deg[i] == 1)
            es.append((leaf, p))
            deg[leaf] -= 1
            deg[p] -= 1
        l1, l2 = [i for i in range(n) if deg[i] == 1]
        es.append((l1, l2))
        rows = sim_rows(n, [(rng.randrange(n), rng.randrange(n)) for _ in range(0)])  # identity
        # random invertible matrix from random circuit
        circ = []
        for _ in range(20):
            c, t = rng.sample(range(n), 2)
            circ.append((c, t))
        rows = sim_rows(n, circ)
        q = list(range(n))
        rng.shuffle(q)
        # relabel: conjugate rows by permutation matrix P_q: (Q M Q^-1)_{i,j} = M_{q^-1(i), q^-1(j)}
        qinv = [q.index(i) for i in range(n)]
        rows2 = [0] * n
        for i in range(n):
            oldr = rows[qinv[i]]
            nr = 0
            for j in range(n):
                if (oldr >> qinv[j]) & 1:
                    nr |= 1 << j
            rows2[i] = nr
        es2 = [(q[a], q[b]) for a, b in es]
        if lb_tree_direct(n, es, rows) != lb_tree_direct(n, es2, rows2):
            equiv_bad += 1
    check_equal("LB_tree_relabel_equivariance_500", equiv_bad == 0)

    # TR-2b reversal closed form n=2..60
    bad_rev_lb = []
    for n in range(2, 61):
        rev = [1 << (n - 1 - i) for i in range(n)]
        es = line_edges(n)
        lb = lb_tree_direct(n, es, rev)
        if lb != 2 * ((n * n) // 4):
            bad_rev_lb.append(n)
    check_equal("LB_tree_line_reversal_closed_form_2_60", not bad_rev_lb, f"bad={bad_rev_lb}")

    # C4 counterexample: verify exact BFS distance on C4 = 3, and LB_indep(S={1,2}) = 4, S={0,2} <= 3
    c4_edges = [(0, 1), (1, 2), (2, 3), (3, 0)]
    d_c4 = py_bfs(4, gates_from_edges(c4_edges))
    M_swap12 = (1, 4, 2, 8)
    def lb_indep(n, rows, S):
        tot = 0
        for u in S:
            A = [u]
            B = [i for i in range(n) if i != u]
            w = (rows[u] >> u) & 1
            rz = gf2_rank_rows_cols(rows, B, B)
            tot += (1 - w) + abs(rz - (n - 1))
        return tot
    lb_adj = lb_indep(4, M_swap12, [1, 2])
    lb_ind = lb_indep(4, M_swap12, [0, 2])
    check_equal("C4_counterexample_exact", d_c4[M_swap12] == 3 and lb_adj == 4 and lb_ind <= 3,
                f"d_C4={d_c4[M_swap12]}, LB_adj={lb_adj}, LB_ind={lb_ind}")

    # TR-G / TR-GI exhaustive on random non-tree graphs at n=4 (exact BFS over all 20160)
    def lb_cutfam(n, rows, cut_As):
        tot = 0
        for A in cut_As:
            A_set = set(A)
            B = [i for i in range(n) if i not in A_set]
            A_l = sorted(A_set)
            tot += abs(gf2_rank_rows_cols(rows, A_l, A_l) - len(A_l)) + abs(gf2_rank_rows_cols(rows, B, B) - len(B))
        return tot
    trg_checked = 0
    trg_bad = 0
    for gidx in range(12):
        # random connected graph n=4 with cycles
        extra = [e for e in all_edges4 if e not in [(0, 1), (1, 2), (2, 3)]]
        es = list([(0, 1), (1, 2), (2, 3)] + rng.sample(extra, rng.randint(1, 3)))
        d_g = py_bfs(4, gates_from_edges(es))
        # cut families satisfying (D): enumerate all singleton/pair/triple cuts, find random valid non-overlap families
        cand_As = []
        for r in range(1, 4):
            for comb in itertools.combinations(range(4), r):
                A_set = frozenset(comb)
                # straddled physical edges bitmask
                smask = 0
                for idx, (u, v) in enumerate(es):
                    if (u in A_set) != (v in A_set):
                        smask |= 1 << idx
                cand_As.append((A_set, smask))
        for _ in range(5):
            k = rng.randint(1, 4)
            sel = [rng.choice(cand_As) for _ in range(k)]
            okD = True
            used = 0
            for _, sm in sel:
                if used & sm:
                    okD = False
                used |= sm
            if not okD:
                continue
            cut_As = [list(A) for A, _ in sel]
            for m in all_states4:
                trg_checked += 1
                if lb_cutfam(4, list(m), cut_As) > d_g[m]:
                    trg_bad += 1
    check_equal("TRG_exhaustive_random_c4_graphs", trg_bad == 0 and trg_checked > 50000,
                f"checked={trg_checked}, violations={trg_bad}")

    # TR-GI random circuits n=4,5,6,7 on random graphs, all independent sets
    trgi_checks = 0
    trgi_bad = 0
    for n in (4, 5, 6, 7):
        for _ in range(6):
            es = [(i, i + 1) for i in range(n - 1)]
            for i in range(n):
                for j in range(i + 2, n):
                    if rng.random() < 0.3:
                        es.append((i, j))
            eset = {tuple(sorted(e)) for e in es}
            indep_sets = []
            for r in range(0, n + 1):
                for S in itertools.combinations(range(n), r):
                    if all(tuple(sorted((u, v))) not in eset for u, v in itertools.combinations(S, 2)):
                        indep_sets.append(S)
            for _c in range(80):
                circ = []
                for _ in range(rng.randint(1, 40)):
                    u, v = rng.choice(es)
                    circ.append((u, v) if rng.random() < 0.5 else (v, u))
                rows = sim_rows(n, circ)
                for S in indep_sets:
                    trgi_checks += 1
                    if lb_indep(n, rows, S) > len(circ):
                        trgi_bad += 1
    check_equal("TRGI_random_circuits", trgi_bad == 0, f"checks={trgi_checks}, bad={trgi_bad}")

    # U-1 unidirectional line BFS and W_d^2 construction + random unit lower triangular synthesis
    u1_counts = {}
    for n in range(2, 6):
        es = [(i, i + 1) for i in range(n - 1)]
        d = py_bfs(n, gates_from_edges(es, bidir=False))
        ult_ok = all((row >> r) == 1 for rows in d for r, row in enumerate(rows))
        u1_counts[n] = len(d)
        if len(d) != 2 ** (n * (n - 1) // 2) or not ult_ok:
            check_equal(f"U1_bfs_n{n}", False)
    check_equal("U1_bfs_counts_and_ult", u1_counts == {2: 2, 3: 8, 4: 64, 5: 1024}, str(u1_counts))

    def W_d_block(offset, d):
        # U_0..U_{d-1} then U_{d-2}..U_1 where U_k = CX(offset+k, offset+k+1)
        seq = [offset + k for k in range(d)] + [offset + k for k in range(d - 2, 0, -1)]
        return [(k, k + 1) for k in seq]

    wd_ok = True
    for d in range(2, 30):
        n = d + 1
        circ = W_d_block(0, d) * 2
        got = sim_scalar(n, circ)
        exp = [1 << i for i in range(n)]
        exp[d] = (1 << 0) | (1 << d)
        if got != exp:
            wd_ok = False
    check_equal("U1_remote_row_add_Wd2_scalar", wd_ok)

    ult_synth_ok = True
    for n in range(2, 21):
        for _ in range(15):
            # direct random unit lower triangular target: row r = (1<<r) XOR subset of bits 0..r-1
            target = []
            for r in range(n):
                v = 1 << r
                for c in range(r):
                    if rng.random() < 0.5:
                        v |= 1 << c
                target.append(v)
            # synthesize by Gaussian elimination: clear below-pivot entries using remote additions row_t += row_c (c<t)?
            # In reduction direction from target to I: for col c from 0..n-1, for row r > c with bit c set, do row_r ^= row_c
            # row_r ^= row_c with r > c IS a unidirectional remote addition c -> r! (row index r gets row c added)
            # Remote addition row_t ^= row_c (t > c) via W_{t-c} on interval [c..t] twice, gates (k,k+1).
            red = []
            cur = list(target)
            for c in range(n):
                for r in range(c + 1, n):
                    if (cur[r] >> c) & 1:
                        blk = [(c, r)] if r - c == 1 else W_d_block(c, r - c) * 2
                        red.extend(blk)
                        cur[r] ^= cur[c]
            assert cur == [1 << i for i in range(n)]
            # If L_{g_k}...L_{g_1} target = I, then target = L_{g_1}...L_{g_k} I, so chronological circuit from I is reverse(red)!
            chron = list(reversed(red))
            if sim_scalar(n, chron) != target or sim_rows(n, chron) != target or not legal_circ(chron, [(i, i + 1) for i in range(n - 1)]):
                ult_synth_ok = False
    check_equal("U1_random_ult_synthesis_300", ult_synth_ok)

    # LNN-GEN-UB reversal formula n=2..80
    def kms_rev_circ(n):
        r0 = [(2 * i - 1, 2 * i - 2) for i in range(1, n // 2 + 1)] + [(2 * i - 1, 2 * i) for i in range(1, (n - 1) // 2 + 1)]
        r1 = [(2 * i - 2, 2 * i - 1) for i in range(1, n // 2 + 1)] + [(2 * i, 2 * i - 1) for i in range(1, (n - 1) // 2 + 1)]
        out = []
        for T in range(n + 1):
            out.extend(r0 if T % 2 == 0 else r1)
        return out
    ub_ok = True
    for n in range(2, 81):
        circ = kms_rev_circ(n)
        exp = [1 << (n - 1 - i) for i in range(n)]
        if len(circ) != n * n - 1 or not legal_circ(circ, line_edges(n)) or sim_scalar(n, circ) != exp or sim_rows(n, circ) != exp:
            ub_ok = False
            print("KMS UB fail at n=", n)
    check_equal("LNN_GEN_UB_circuit_n2_80", ub_ok)

    # S-CENTER-1 lower bound >= 3 via exhaustive 2-gate BFS (done in BFS) + S-CENTER-2 + leaf swap 8 + B3 10 general constructions
    sc2_ok = True
    cnt_sc2 = 0
    for n in range(3, 31):
        for _ in range(30):
            r = rng.randint(2, n)
            leaves = rng.sample(range(1, n), r - 1)
            pi = list(range(n))
            cyc = [0] + leaves
            for a, b in zip(cyc, cyc[1:] + cyc[:1]):
                pi[a] = b
            circ = []
            for v in leaves:
                circ.extend([(0, v), (v, 0), (0, v)])
            cnt_sc2 += 1
            if sim_scalar(n, circ) != list(perm_matrix_rows(pi)) or len(circ) != 3 * (r - 1) or not legal_circ(circ, star_edges(n)):
                sc2_ok = False
    check_equal("S_CENTER_2_circuits", sc2_ok, f"verified={cnt_sc2}")

    lswap_ok = True
    lpairs = 0
    for n in range(3, 31):
        for i in range(1, n):
            for j in range(i + 1, n):
                circ = [(0, i), (i, 0), (j, 0), (0, i), (0, j), (i, 0), (j, 0), (0, i)]
                pi = list(range(n))
                pi[i], pi[j] = pi[j], pi[i]
                lpairs += 1
                if sim_scalar(n, circ) != list(perm_matrix_rows(pi)) or not legal_circ(circ, star_edges(n)):
                    lswap_ok = False
    check_equal("star_leaf_swap_8gate_block", lswap_ok, f"pairs={lpairs}")

    b3 = [(0, 2), (3, 0), (0, 1), (2, 0), (0, 3), (1, 0), (0, 2), (3, 0), (0, 1), (2, 0)]
    b3_ok = True
    for n in range(4, 31):
        pi = list(range(n))
        pi[1], pi[2], pi[3] = 2, 3, 1
        if sim_scalar(n, b3) != list(perm_matrix_rows(pi)) or not legal_circ(b3, star_edges(n)):
            b3_ok = False
    check_equal("star_3cycle_B3_10gate", b3_ok)

    # S-ISO exhaustive check over permutations n<=5 and all generators
    siso_ok = True
    for n in range(2, 6):
        for pi in itertools.permutations(range(n)):
            rows = perm_matrix_rows(pi)
            for u, v in line_edges(n) + star_edges(n):
                for c, t in ((u, v), (v, u)):
                    r2 = list(rows)
                    r2[t] ^= r2[c]
                    if sorted(r2) == sorted([1 << i for i in range(n)]):
                        # sorted rows == unit vectors iff permutation matrix
                        siso_ok = False
    check_equal("S_ISO_permutation_independence", siso_ok)

    # S-1, S-2 and fixture checks: n=2..6 orbits, orbit sizes, partition of S_n
    def conj_perm(pi, q):
        # q pi q^-1 as function composition
        qinv = [q.index(i) for i in range(len(pi))]
        return [q[pi[qinv[i]]] for i in range(len(pi))]

    summary_orbits = summary["stages"]["star_orbits_and_perm_tables"]["orbits"]
    for n in (2, 3, 4, 5, 6):
        leaf_qs = [ (0,) + tuple(q) for q in itertools.permutations(range(1, n)) ]
        classes = summary_orbits[str(n)]["classes"]
        seen_all = set()
        for cls in classes:
            # build rep pi from c0 and leaf_cycles
            c0 = cls["c0"]
            lcs = list(cls["leaf_cycles"])
            cyc0 = [0] + list(range(1, c0))
            pi = list(range(n))
            for a, b in zip(cyc0, cyc0[1:] + cyc0[:1]):
                pi[a] = b
            rest = list(range(c0, n))
            pos = 0
            for L in lcs:
                sub = rest[pos:pos + L]
                pos += L
                for a, b in zip(sub, sub[1:] + sub[:1]):
                    pi[a] = b
            assert cycle_struct(pi) == (c0, tuple(sorted(lcs, reverse=True)))
            orb = set(tuple(conj_perm(pi, q)) for q in leaf_qs)
            assert len(orb) == cls["orbit_size"], (n, c0, lcs, len(orb), cls["orbit_size"])
            assert not (orb & seen_all)
            seen_all |= orb
        assert len(seen_all) == math.factorial(n)
        check_equal(f"S2_orbit_partition_n{n}", True, f"{len(classes)} orbits, sum={len(seen_all)}")

    # n=2..5 permutation distances from pure-python BFS checked for orbit constancy & match summary tables
    # (we already have full py BFS for n<=4; compute n=5 perm distances from our Rust n=5 BFS output later in aggregator)

    # Fixture: all witnesses independently verified by scalar basis simulation and row XOR, exact cycle type, orbit size
    wit_checks = []
    all_fx = [("lnn6_reversal", fixture["lnn6_reversal"], "line")]
    all_fx += [(f"star6_orbit_{i}", it, "star") for i, it in enumerate(fixture["star6_orbits"])]
    all_fx += [(f"lnn6_extra_{i}_{it['label']}", it, "line") for i, it in enumerate(fixture["lnn6_extra_exact"])]
    for name, it, topo in all_fx:
        n = 6
        edges = line_edges(6) if topo == "line" else star_edges(6)
        circ = [tuple(g) for g in it["witness"]]
        ok = (len(circ) == it["cost"] and legal_circ(circ, edges)
              and sim_rows(6, circ) == it["target_rows"]
              and sim_scalar(6, circ) == it["target_rows"]
              and rows_to_key(it["target_rows"], 6) == it["target_key"])
        if "c0" in it:
            ok = ok and cycle_struct_from_rows(it["target_rows"]) == (it["c0"], tuple(sorted(it["leaf_cycles"], reverse=True)))
            # verify explicit orbit size by conjugating pi
            pi = perm_from_rows(it["target_rows"])
            orb = set(tuple(conj_perm(pi, q)) for q in [(0,) + tuple(q) for q in itertools.permutations(range(1, 6))])
            ok = ok and len(orb) == it["orbit_size"]
        wit_checks.append({"name": name, "cost": it["cost"], "ok": ok})
    check_equal("all_fixture_witnesses_independent_scalar_sim", all(w["ok"] for w in wit_checks), f"{len(wit_checks)} fixtures verified")

    OUT["z3_cross_checks"] = "see z3_indep_results.json"
    OUT["elapsed_s"] = time.time() - t_start
    with open("verification_suite/rt_theory/math_own_results.json", "w", encoding="utf-8") as f:
        json.dump(OUT, f, indent=2, ensure_ascii=False)
    print("Saved math_own_results.json. Failures:", [k for k, v in OUT.items() if isinstance(v, dict) and v.get("passed") is False])
    print("Pure math checks finished. See z3_indep_results.json for Z3 cross-checks.")


def gf2_rank_rows_cols(rows, r_indices, c_indices):
    rr = []
    for r in r_indices:
        v = 0
        for j, c in enumerate(c_indices):
            if (rows[r] >> c) & 1:
                v |= 1 << j
        rr.append(v)
    piv = 0
    for col in range(len(c_indices)):
        p = None
        for i in range(piv, len(rr)):
            if (rr[i] >> col) & 1:
                p = i
                break
        if p is not None:
            rr[piv], rr[p] = rr[p], rr[piv]
            for i in range(len(rr)):
                if i != piv and ((rr[i] >> col) & 1):
                    rr[i] ^= rr[piv]
            piv += 1
    return piv


def perm_from_rows(rows):
    n = len(rows)
    pi = [0] * n
    for r, row in enumerate(rows):
        for j in range(n):
            if (row >> j) & 1:
                # row r has 1 at col j -> row_{pi(j)} has bit j, so pi(j) = r
                pi[j] = r
    return pi


def cycle_struct_from_rows(rows):
    return cycle_struct(perm_from_rows(rows))


if __name__ == "__main__":
    main()
