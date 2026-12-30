import json
import os
import subprocess
import time

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

BIN = os.path.abspath("runs/rt_theory_build/own_astar_unsat.exe")
BD = os.path.abspath("runs/rt_theory_build/own_astar")
os.makedirs(BD, exist_ok=True)

fixture = json.load(open("formal/certificates/theorem_witnesses.json", encoding="utf-8"))
out = {}

for topo in ("line", "star"):
    qs = []
    expect = {}
    if topo == "line":
        it = fixture["lnn6_reversal"]
        qs.append((f"lnn6_reversal_b34", it["target_key"], 34))
        expect["lnn6_reversal_b34"] = "own_unsat"
        for i, x in enumerate(fixture["lnn6_extra_exact"]):
            qs.append((f"lnn6_extra_{i}_b{x['cost']-1}", x["target_key"], x["cost"] - 1))
            expect[f"lnn6_extra_{i}_b{x['cost']-1}"] = "own_unsat"
        # positive controls at bound=cost
        for i in (0, 1, 2, 5):
            x = fixture["lnn6_extra_exact"][i]
            qs.append((f"lnn6_pos_{i}_b{x['cost']}", x["target_key"], x["cost"]))
            expect[f"lnn6_pos_{i}_b{x['cost']}"] = "own_sat"
    else:
        for i, x in enumerate(fixture["star6_orbits"]):
            if x["cost"] >= 1:
                qs.append((f"star6_orbit_{i}_b{x['cost']-1}", x["target_key"], x["cost"] - 1))
                expect[f"star6_orbit_{i}_b{x['cost']-1}"] = "own_unsat"
        for i in (7, 8, 11):
            x = fixture["star6_orbits"][i]
            qs.append((f"star6_pos_{i}_b{x['cost']}", x["target_key"], x["cost"]))
            expect[f"star6_pos_{i}_b{x['cost']}"] = "own_sat"

    qf = os.path.join(BD, f"{topo}_q.txt")
    of = os.path.join(BD, f"{topo}_o.jsonl")
    with open(qf, "w") as f:
        for lab, k, b in qs:
            f.write(f"{lab} {k} {b}\n")
    t0 = time.time()
    p = subprocess.run([BIN, topo, "6", of, qf], capture_output=True, text=True, timeout=1800)
    print(p.stdout, flush=True)
    if p.returncode != 0:
        print("ERR stderr", p.stderr, flush=True)
        out[topo] = {"error": p.stderr}
        continue
    res = [json.loads(l) for l in open(of) if l.strip()]
    for r in res:
        r["expected"] = expect[r["label"]]
        r["match"] = r["status"] == r["expected"]
    out[topo] = {"wall_s": time.time() - t0, "results": res,
                 "all_match": all(r["match"] for r in res)}
    print(f"SUMMARY {topo}: all_match={out[topo]['all_match']}, wall={time.time()-t0:.1f}s", flush=True)
    json.dump(out, open("verification_suite/rt_theory/own_astar_results.json", "w"), indent=2)
