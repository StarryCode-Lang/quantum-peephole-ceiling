import json
import os
import random
import subprocess
from collections import deque

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
BIN = os.path.abspath("runs/rt_theory_build/own_astar_unsat.exe")
BD = os.path.abspath("runs/rt_theory_build/own_astar_calib")
os.makedirs(BD, exist_ok=True)

def rows_to_key(rows, n):
    k = 0
    for i, r in enumerate(rows):
        k |= r << (n * i)
    return k

def py_bfs(n, gates):
    idk = rows_to_key([1 << i for i in range(n)], n)
    dist = {idk: 0}
    q = deque([idk])
    while q:
        k = q.popleft()
        r = [(k >> (n * i)) & ((1 << n) - 1) for i in range(n)]
        for c, t in gates:
            r2 = list(r)
            r2[t] ^= r2[c]
            k2 = rows_to_key(r2, n)
            if k2 not in dist:
                dist[k2] = dist[k] + 1
                q.append(k2)
    return dist

rng = random.Random(12345)
summary = []
for n, topo in ((3, "line"), (3, "star"), (4, "line"), (4, "star")):
    edges = [(i, i + 1) for i in range(n - 1)] if topo == "line" else [(0, i) for i in range(1, n)]
    gates = [(u, v) for e in edges for (u, v) in (e, (e[1], e[0]))]
    dist = py_bfs(n, gates)
    keys = [k for k, d in dist.items() if d > 0]
    sample = rng.sample(keys, 40)
    qs = []
    exp = {}
    for i, k in enumerate(sample):
        d = dist[k]
        qs.append((f"t{i}_dm1", k, d - 1))
        exp[f"t{i}_dm1"] = "own_unsat"
        qs.append((f"t{i}_d", k, d))
        exp[f"t{i}_d"] = "own_sat"
    qf = os.path.join(BD, f"{topo}{n}.txt")
    of = os.path.join(BD, f"{topo}{n}.jsonl")
    with open(qf, "w") as f:
        for lab, k, b in qs:
            f.write(f"{lab} {k} {b}\n")
    p = subprocess.run([BIN, topo, str(n), of, qf], capture_output=True, text=True, check=True)
    res = [json.loads(l) for l in open(of)]
    bad = [r for r in res if r["status"] != exp[r["label"]]]
    summary.append({"n": n, "topo": topo, "queries": len(qs), "mismatches": len(bad)})
    print(f"calib own A* {topo} n={n}: {len(qs)} queries, mismatches={len(bad)}", flush=True)
json.dump(summary, open("verification_suite/rt_theory/own_astar_calib_results.json", "w"), indent=2)
