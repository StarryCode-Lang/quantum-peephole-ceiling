import json, time, os
import z3

os.environ["OMP_NUM_THREADS"] = "1"

def z3_solve_cnot(n, target_rows, gates, k, timeout_ms=30000):
    ng = len(gates)
    nbits = max(1, (ng - 1).bit_length())
    S = 1 << nbits
    s = z3.SolverFor("QF_BV")
    s.set(timeout=timeout_ms)
    gvars = [z3.BitVec(f"g_{i}", nbits) for i in range(k)]
    def mux_tree(idx, vals):
        cur = list(vals)
        for bit in range(nbits):
            nxt = []
            for j in range(0, len(cur), 2):
                cond = ((gvars[idx] >> bit) & 1) == 1
                nxt.append(z3.If(cond, cur[j + 1], cur[j]))
            cur = nxt
        return cur[0]
    rows = [z3.BitVecVal(1 << i, n) for i in range(n)]
    zero = z3.BitVecVal(0, n)
    for i in range(k):
        new_rows = []
        for t in range(n):
            leaves = [zero] * S
            for gi, (c, tt) in enumerate(gates):
                if tt == t:
                    leaves[gi] = rows[c]
            new_rows.append(rows[t] ^ mux_tree(i, leaves))
        rows = new_rows
    for t in range(n):
        s.add(rows[t] == target_rows[t])
    t0 = time.time()
    res = s.check()
    dt = time.time() - t0
    if res == z3.sat:
        m = s.model()
        circ = []
        for v in gvars:
            ev = m[v]
            idx = ev.as_long() if ev is not None else ng
            if idx < ng:
                circ.append(gates[idx])
        return "sat", dt, circ
    if res == z3.unsat:
        return "unsat", dt, None
    return "unknown", dt, None

def sim_rows(n, circ):
    rows = [1 << i for i in range(n)]
    for c, t in circ:
        rows[t] ^= rows[c]
    return rows

out = open("runs/lit_theory/star_z3_extend.jsonl", "w", encoding="utf-8")
t_all = time.time()
for n in range(9, 25):
    if time.time() - t_all > 200:
        break
    gates = [(0, i) for i in range(1, n)] + [(i, 0) for i in range(1, n)]
    # SWAP leaves 1 and 2
    target = [1 << i for i in range(n)]
    target[1], target[2] = target[2], target[1]
    r7 = z3_solve_cnot(n, target, gates, 7, timeout_ms=45000)
    rec = {"target": "leaf_swap(1,2)", "n": n, "k": 7, "status": r7[0], "time_s": round(r7[1], 3)}
    if r7[0] == "sat":
        assert sim_rows(n, r7[2]) == target
        rec["witness"] = r7[2]
    out.write(json.dumps(rec) + "\n"); out.flush()
    print(rec, flush=True)
    if r7[0] != "unsat":
        break

# Also test center-containing 3-cycle (0 1 2) exact cost 6 at k=5 (n up to 20)
for n in range(4, 22):
    if time.time() - t_all > 235:
        break
    gates = [(0, i) for i in range(1, n)] + [(i, 0) for i in range(1, n)]
    # permutation (0 1 2): x0->? Row permutation matrix for cycle: row_0 = e_2? Use explicit basis mapping: operator rows r_k such that y = M x.
    # Use permutation matrix of permutation p with p = mapping of positions: just test transposition-free target row_0=e_1, row_1=e_2, row_2=e_0 (cycle permutation)
    target = [1 << i for i in range(n)]
    target[0], target[1], target[2] = (1 << 1), (1 << 2), (1 << 0)
    r5 = z3_solve_cnot(n, target, gates, 5, timeout_ms=30000)
    rec = {"target": "center_3cycle", "n": n, "k": 5, "status": r5[0], "time_s": round(r5[1], 3)}
    if r5[0] == "sat":
        assert sim_rows(n, r5[2]) == target
    out.write(json.dumps(rec) + "\n"); out.flush()
    print(rec, flush=True)
    if r5[0] != "unsat":
        break
out.close()
