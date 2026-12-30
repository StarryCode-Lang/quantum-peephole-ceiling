"""Independent adversarial test harness for formal/verifiers/pdb_exact_prover.rs (compiled by us).
Generates our own queries from our own Python BFS, checks soundness negative controls and witnesses.
"""
import json
import os
import random
import subprocess
import time
from collections import deque

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

BIN = os.path.abspath("runs/rt_theory_build/pdb_exact_prover.exe")
OUTDIR = os.path.abspath("runs/rt_theory_build/pdb_tests")
os.makedirs(OUTDIR, exist_ok=True)


def line_edges(n):
    return [(i, i + 1) for i in range(n - 1)]


def star_edges(n):
    return [(0, i) for i in range(1, n)]


def gates_of(edges):
    return [(u, v) for e in edges for (u, v) in (e, (e[1], e[0]))]


def rows_to_key(rows, n):
    k = 0
    for i, r in enumerate(rows):
        k |= (r & ((1 << n) - 1)) << (n * i)
    return k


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


def py_bfs(n, gates):
    idk = rows_to_key([1 << i for i in range(n)], n)
    dist = {idk: 0}
    q = deque([idk])
    while q:
        k = q.popleft()
        d = dist[k]
        r = [(k >> (n * i)) & ((1 << n) - 1) for i in range(n)]
        for c, t in gates:
            r2 = list(r)
            r2[t] ^= r2[c]
            k2 = rows_to_key(r2, n)
            if k2 not in dist:
                dist[k2] = d + 1
                q.append(k2)
    return dist


def run_prover(topo, n, s4_limit, queries, tag):
    qf = os.path.join(OUTDIR, f"{tag}_q.txt")
    of = os.path.join(OUTDIR, f"{tag}_o.jsonl")
    with open(qf, "w") as f:
        for lab, k, b, mode in queries:
            f.write(f"{lab} {k} {b} {mode}\n")
    t0 = time.time()
    env = dict(os.environ)
    p = subprocess.run([BIN, topo, str(n), str(s4_limit), qf, of], capture_output=True, text=True, env=env, timeout=1500)
    dt = time.time() - t0
    if p.returncode != 0:
        raise RuntimeError(f"prover exited {p.returncode}: {p.stderr[-2000:]}")
    res = [json.loads(l) for l in open(of) if l.strip()]
    return res, dt, p.stdout


def verify_wit(n, edges, target_key, wit, max_len):
    es = {tuple(sorted(e)) for e in edges}
    if len(wit) > max_len:
        return False
    for c, t in wit:
        if tuple(sorted((c, t))) not in es:
            return False
    rows = sim_scalar(n, wit)
    return rows_to_key(rows, n) == target_key


def main():
    report = {}
    rng = random.Random(99991)

    # Small n=3,4 adversarial cross-check vs own BFS
    for topo, edges in (("line", line_edges(3)), ("star", star_edges(3)), ("line", line_edges(4)), ("star", star_edges(4))):
        n = len(topo)  # dummy
    cases = [("line", 3, line_edges(3)), ("star", 3, star_edges(3)), ("line", 4, line_edges(4)), ("star", 4, star_edges(4))]
    for topo, n, edges in cases:
        g = gates_of(edges)
        dist = py_bfs(n, g)
        by_d = {}
        for k, d in dist.items():
            by_d.setdefault(d, []).append(k)
        queries = []
        meta = {}
        # every shell for n=4; all shells for n=3
        for d in sorted(by_d):
            pool = by_d[d]
            pick = pool if n == 3 and d in (d for d in (0, 1, 2)) else rng.sample(pool, min(len(pool), 6 if n == 4 else 8))
            for j, k in enumerate(pick):
                # negative control / exact lower bound at d-1 (skip d=0 since bound must be u32)
                if d >= 1:
                    lab_u = f"{topo}{n}_d{d}_{j}_dm1_uns"
                    queries.append((lab_u, k, d - 1, "unsat"))
                    meta[lab_u] = ("unsat_dm1", d, k)
                if d >= 1 and (j % 2 == 0 or n == 3):
                    # soundness negative control: unsat mode at bound d MUST NOT return unsat_bound
                    lab_neg = f"{topo}{n}_d{d}_{j}_d_uns_neg"
                    queries.append((lab_neg, k, d, "unsat"))
                    meta[lab_neg] = ("unsat_at_d_negcontrol", d, k)
                if j < 3:
                    # sat mode at bound d, witness must have exact length d (optimal)
                    lab_s = f"{topo}{n}_d{d}_{j}_d_sat"
                    queries.append((lab_s, k, d, "sat"))
                    meta[lab_s] = ("sat_at_d", d, k)
        res, dt, _ = run_prover(topo, n, 0, queries, f"n{n}_{topo}")
        fails = []
        counts = {"unsat_dm1_ok": 0, "negcontrol_d_ok": 0, "sat_d_ok": 0}
        for r in res:
            kind, d, k = meta[r["label"]]
            if kind == "unsat_dm1":
                ok = r["status"] == "unsat_bound"
                if ok:
                    counts["unsat_dm1_ok"] += 1
            elif kind == "unsat_at_d_negcontrol":
                # MUST return sat (and prover's internal sat has no witness in unsat mode, but we know k at distance d exists)
                ok = r["status"] == "sat"
                if ok:
                    counts["negcontrol_d_ok"] += 1
            elif kind == "sat_at_d":
                ok = r["status"] == "sat" and r["length"] == d and verify_wit(n, edges, k, r["witness"], d)
                if ok:
                    counts["sat_d_ok"] += 1
            if not ok:
                fails.append((r, kind, d))
        report[f"n{n}_{topo}"] = {"queries": len(queries), "wall_s": round(dt, 2), "counts": counts, "failures": fails, "passed": not fails}
        print(f"done n{n}_{topo}: {len(queries)} queries, fails={len(fails)}, dt={dt:.1f}s", flush=True)

    # n=6 full reproduction with our own query files + negative controls on selected targets
    fixture = json.load(open("formal/certificates/theorem_witnesses.json", encoding="utf-8"))
    summary = json.load(open("formal/certificates/verification_summary.json", encoding="utf-8"))

    # LNN n=6: all 21 unsat + 4 negative controls (unsat mode at bound=cost must return sat, never unsat_bound)
    lnn_qs = [("lnn6_reversal", fixture["lnn6_reversal"]["target_key"], 34, "unsat")]
    for i, it in enumerate(fixture["lnn6_extra_exact"]):
        lnn_qs.append((f"lnn6_extra_{i}", it["target_key"], it["cost"] - 1, "unsat"))
    for idx in (0, 1, 5, 15):
        it = fixture["lnn6_extra_exact"][idx]
        lnn_qs.append((f"lnn6_negctrl_{idx}", it["target_key"], it["cost"], "unsat"))
    res_l, dt_l, _ = run_prover("line", 6, 15, lnn_qs, "n6_lnn")
    lnn_fails = []
    for r in res_l:
        if r["label"].startswith("lnn6_negctrl_"):
            if r["status"] != "sat":
                lnn_fails.append(r)
        else:
            if r["status"] != "unsat_bound" or r["expanded_pops"] != r["unique_states"]:
                lnn_fails.append(r)
    rev_rec = res_l[0]
    ref_rev = summary["stages"]["pdb_exact_proofs"]["rev6_b34_certificate"]
    rev_cert_match = (rev_rec["unique_states"] == ref_rev["unique_states"] and rev_rec["checksum_xor"] == ref_rev["checksum_xor"]
                      and rev_rec["checksum_sum"] == ref_rev["checksum_sum"])
    report["n6_lnn_reproduction"] = {"queries": len(res_l), "wall_s": round(dt_l, 2), "failures": lnn_fails,
                                     "passed": not lnn_fails and rev_cert_match, "rev_matches_reference_checksums": rev_cert_match,
                                     "rev_rec": rev_rec}
    print(f"done n6_lnn: fails={len(lnn_fails)}, rev_match={rev_cert_match}, dt={dt_l:.1f}s", flush=True)

    st_qs = [(f"star6_orbit_{i}", it["target_key"], it["cost"] - 1, "unsat")
             for i, it in enumerate(fixture["star6_orbits"]) if it["cost"] >= 1]
    # negative controls at bound=cost for several star classes
    st_neg = []
    for i in (7, 9, 12, 17):
        it = fixture["star6_orbits"][i]
        st_neg.append((f"star6_negctrl_{i}", it["target_key"], it["cost"], "unsat"))
    st_sat = []
    for i in (3, 7, 8, 10, 12):
        it = fixture["star6_orbits"][i]
        st_sat.append((f"star6_sat_{i}", it["target_key"], it["cost"], "sat"))
    res_s, dt_s, _ = run_prover("star", 6, 15, st_qs + st_neg + st_sat, "n6_star")
    st_fails = []
    for r in res_s:
        if r["mode"] == "unsat" and r["label"].startswith("star6_negctrl_"):
            ok = r["status"] == "sat"
        elif r["mode"] == "unsat":
            ok = r["status"] == "unsat_bound" and r["expanded_pops"] == r["unique_states"]
        else:
            i = int(r["label"].split("_")[-1])
            ok = r["status"] == "sat" and r["length"] == fixture["star6_orbits"][i]["cost"] and verify_wit(6, star_edges(6), fixture["star6_orbits"][i]["target_key"], r["witness"], r["length"])
        if not ok:
            st_fails.append(r)
    report["n6_star_reproduction"] = {"queries": len(res_s), "wall_s": round(dt_s, 2), "failures": st_fails, "passed": not st_fails}
    print(f"done n6_star: fails={len(st_fails)}, dt={dt_s:.1f}s", flush=True)

    json.dump(report, open("verification_suite/rt_theory/pdb_own_results.json", "w"), indent=2)
    print("PDB overall all passed:", all(v["passed"] for v in report.values()), flush=True)


if __name__ == "__main__":
    main()
