"""Supplementary Z3 QF_BV lower-bound certificates for star leaf-swap and 3-cycle costs."""

import argparse
import json
import time
import os
from pathlib import Path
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

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    default_out = Path(__file__).resolve().with_name("star_z3_extend_repro.jsonl")
    parser.add_argument("--out", default=str(default_out), help="Output JSONL path")
    parser.add_argument("--budget-s", type=float, default=235.0, help="Overall time budget in seconds")
    args = parser.parse_args()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", encoding="utf-8") as out:
        t_all = time.time()
        for n in range(9, 25):
            if time.time() - t_all > args.budget_s * 0.85:
                break
            gates = [(0, i) for i in range(1, n)] + [(i, 0) for i in range(1, n)]
            target = [1 << i for i in range(n)]
            target[1], target[2] = target[2], target[1]
            r7 = z3_solve_cnot(n, target, gates, 7, timeout_ms=45000)
            rec = {"target": "leaf_swap(1,2)", "n": n, "k": 7, "status": r7[0], "time_s": round(r7[1], 3)}
            if r7[0] == "sat":
                assert sim_rows(n, r7[2]) == target
                rec["witness"] = r7[2]
            out.write(json.dumps(rec) + "\n")
            out.flush()
            print(rec, flush=True)
            if r7[0] != "unsat":
                break

        # Center-containing 3-cycle (0 1 2) exact cost 6 at k=5 for n = 4..20.
        for n in range(4, 22):
            if time.time() - t_all > args.budget_s:
                break
            gates = [(0, i) for i in range(1, n)] + [(i, 0) for i in range(1, n)]
            target = [1 << i for i in range(n)]
            target[0], target[1], target[2] = (1 << 1), (1 << 2), (1 << 0)
            r5 = z3_solve_cnot(n, target, gates, 5, timeout_ms=30000)
            rec = {"target": "center_3cycle", "n": n, "k": 5, "status": r5[0], "time_s": round(r5[1], 3)}
            if r5[0] == "sat":
                assert sim_rows(n, r5[2]) == target
            out.write(json.dumps(rec) + "\n")
            out.flush()
            print(rec, flush=True)
            if r5[0] != "unsat":
                break


if __name__ == "__main__":
    main()
