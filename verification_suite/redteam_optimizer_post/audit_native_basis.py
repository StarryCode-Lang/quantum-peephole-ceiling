"""Independent red-team reproduction of native_basis_frontends claims (ecr / cz native basis).

Recomputes transpile routing + gate counts + independent layout-aligned equivalence
for orig, tzap_o3, fpo, tzap_then_fpo on 20 circuits x 2 devices (40 units x 4 methods x 5 seeds).
Also mechanically verifies archived JSONL vs archived summary JSON over all 40 circuits.
"""
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"

import sys, json, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT_DIR = Path(__file__).resolve().parent

from qiskit import QuantumCircuit, transpile, qasm2
from pytket.passes import FullPeepholeOptimise
import tzap

from baselines.load_suite import load_suite_circuit
from src.benchmarks.topologies import list_real_topologies, induced_subgraph_topology
from src.wire_contract import run_pytket_adapter, pure_relabel_to_ref_order

# import our OWN independent verifier from audit_pkl_equiv
sys.path.insert(0, str(OUT_DIR))
from audit_pkl_equiv import own_verify

SEEDS = [0, 1, 2, 3, 4]
METHODS4 = ["orig", "tzap_o3", "fpo", "tzap_then_fpo"]


def clean_unitary_own(qc):
    out = QuantumCircuit(qc.num_qubits, name=qc.name)
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("measure", "barrier", "delay", "reset"):
            continue
        out.append(inst.operation, [qc.find_bit(q).index for q in inst.qubits], [])
    out.global_phase = qc.global_phase
    return out


def my_tzap_o3(qc):
    b = transpile(clean_unitary_own(qc), basis_gates=["cx", "h", "x", "rz"], optimization_level=1)
    b = pure_relabel_to_ref_order(b, qc.qregs)
    res = tzap.optimize_qasm(qasm2.dumps(b), level="O3", decompose_cz=True)
    out = qasm2.loads(res.qasm)
    return pure_relabel_to_ref_order(clean_unitary_own(out), qc.qregs)


def my_fpo(qc):
    out, _, _ = run_pytket_adapter(clean_unitary_own(qc), lambda: FullPeepholeOptimise(), "materialize_swaps_aligned")
    return clean_unitary_own(out)


def my_count_2q(qc):
    c = qc.count_ops()
    native_sum = int(sum(int(c.get(g, 0)) for g in ("ecr", "cz", "cx", "swap")))
    ecr_cz = int(int(c.get("ecr", 0)) + int(c.get("cz", 0)))
    other_2q = sum(1 for inst in qc.data if inst.operation.num_qubits == 2 and inst.operation.name not in ("ecr", "cz", "cx", "swap", "barrier", "delay"))
    return native_sum, ecr_cz, other_2q, {k: int(v) for k, v in c.items() if k in ("ecr", "cz", "cx", "swap")}


def ip_fp_own(qp, n_log):
    lay = qp.layout
    ip = [int(x) for x in lay.initial_index_layout(filter_ancillas=True)]
    fp = [int(x) for x in lay.final_index_layout(filter_ancillas=True)]
    return ip, fp


def main():
    t0 = time.time()
    arch_rows = [json.loads(l) for l in open(ROOT / "verification_suite" / "results" / "native_basis_frontends_rows.jsonl", encoding="utf-8") if l.strip()]
    arch_sum = json.load(open(ROOT / "verification_suite" / "results" / "native_basis_frontends.json", encoding="utf-8"))

    # A. Mechanical audit of ALL archived JSONL rows (40 circuits x 2 devices x 6 methods = 480 rows)
    mech = {"n_rows": len(arch_rows), "seeds_len_not5": 0, "best5_ne_min": 0, "mean5_mismatch": 0, "equiv_all_ok_false": 0}
    for r in arch_rows:
        st = r["seeds_twoq"]
        if len(st) != 5:
            mech["seeds_len_not5"] += 1
        if r["best5_twoq"] != min(st):
            mech["best5_ne_min"] += 1
        if abs(r["mean5_twoq"] - float(np.mean(st))) > 1e-9:
            mech["mean5_mismatch"] += 1
        if not r.get("equiv_all_ok"):
            mech["equiv_all_ok_false"] += 1

    arch_recomputed = {}
    for dev in ("brisbane", "torino"):
        rdev = [r for r in arch_rows if r["device"] == dev]
        by_unit = {(r["bench_id"], r["method"]): r for r in rdev}
        bids = sorted({r["bench_id"] for r in rdev})
        ms = sorted({r["method"] for r in rdev})
        m_stats = {}
        for m in ms:
            sub = [r for r in rdev if r["method"] == m and r["equiv_all_ok"]]
            m_stats[m] = {
                "n_equiv_ok": len(sub),
                "mean_best5": round(float(np.mean([r["best5_twoq"] for r in sub])), 3),
                "mean_mean5": round(float(np.mean([r["mean5_twoq"] for r in sub])), 3),
            }
        wtl_best5 = {}
        for m, ref in [("fpo", "orig"), ("tzap_o3", "orig"), ("fpo", "tzap_o3"), ("tzap_then_fpo", "tzap_o3"), ("tzap_then_fpo", "orig")]:
            w = t = l = 0
            diffs = []
            for b in bids:
                rm, rr = by_unit.get((b, m)), by_unit.get((b, ref))
                if not rm or not rr or not rm["equiv_all_ok"] or not rr["equiv_all_ok"]:
                    continue
                a, c = rm["best5_twoq"], rr["best5_twoq"]
                if a < c: w += 1
                elif a > c: l += 1
                else: t += 1
                diffs.append(a - c)
            wtl_best5[f"{m}_vs_{ref}"] = {"n": len(diffs), "W": w, "T": t, "L": l, "mean_diff_cand_minus_ref": round(float(np.mean(diffs)), 3)}
        # also check archived summary values match
        s_dev = arch_sum["by_device"][dev]
        sum_mismatches = []
        for m in ms:
            for field_a, field_j in (("mean_best5", "mean_of_best5_twoq_on_equiv_ok"), ("mean_mean5", "mean_of_mean5_twoq_on_equiv_ok")):
                if abs(m_stats[m][field_a] - s_dev["methods"][m][field_j]) > 1e-6:
                    sum_mismatches.append((m, field_a, m_stats[m][field_a], s_dev["methods"][m][field_j]))
        for pair_key, st in wtl_best5.items():
            ref_entry = s_dev["wtl_vs"].get(pair_key)
            if ref_entry:
                for k1, k2 in (("n", "n_paired_both_equiv_ok"), ("W", "W"), ("T", "T"), ("L", "L")):
                    if st[k1] != ref_entry[k2]:
                        sum_mismatches.append((pair_key, k1, st[k1], ref_entry[k2]))
        arch_recomputed[dev] = {"method_stats": m_stats, "wtl_best5": wtl_best5, "summary_mismatches": sum_mismatches}

    # B. Fresh independent re-execution on 20 circuits x 2 devices x 4 methods x 5 seeds
    manifest = json.load(open(ROOT / "baselines" / "benchmark_suite_v1.json", encoding="utf-8"))
    from collections import Counter
    fam_cnt = Counter()
    picked_all = []
    for e in manifest:
        n, g, f = e["num_qubits"], e["num_gates_initial"], e["family"]
        if 5 <= n <= 12 and 30 <= g <= 600 and fam_cnt[f] < 3:
            picked_all.append(e)
            fam_cnt[f] += 1
        if len(picked_all) >= 40:
            break
    # deterministic stratified 20 of 40 (even indices)
    picked = picked_all[::2]
    assert len(picked) == 20

    arch_map = {(r["bench_id"], r["device"], r["method"]): r for r in arch_rows}
    devs = list_real_topologies(["FakeBrisbane", "FakeTorino"])
    dev_list = [("brisbane", devs["brisbane"]), ("torino", devs["torino"])]

    re_rows = []
    for idx, entry in enumerate(picked):
        bid = entry["bench_id"]
        qc = clean_unitary_own(load_suite_circuit(entry, ROOT))
        n = qc.num_qubits
        lvars = {"orig": qc}
        lvars["tzap_o3"] = my_tzap_o3(qc)
        lvars["fpo"] = my_fpo(qc)
        lvars["tzap_then_fpo"] = my_fpo(lvars["tzap_o3"])
        for dkey, d in dev_list:
            sub = induced_subgraph_topology(d, n, seed=42)
            tgt = sub.backend_target
            for m in METHODS4:
                lq = lvars[m]
                seeds_2q, ecr_cz_seeds, other2q_max = [], [], 0
                qps = []
                for s in SEEDS:
                    qp = transpile(lq, target=tgt, optimization_level=3, seed_transpiler=s)
                    nsum, ecz, oth, _ = my_count_2q(qp)
                    seeds_2q.append(nsum)
                    ecr_cz_seeds.append(ecz)
                    other2q_max = max(other2q_max, oth)
                    qps.append(qp)
                best_i = min(range(len(SEEDS)), key=lambda i: seeds_2q[i])
                # independent equivalence on best seed (and 2nd seed like original)
                order = sorted(range(len(SEEDS)), key=lambda i: seeds_2q[i])
                eq_best, m_eq, ov_best = False, "", 0.0
                eq_sec = False
                for label_i, ii in (("best", order[0]), ("second", order[1])):
                    qp = qps[ii]
                    ip, fp = ip_fp_own(qp, n)
                    ok, meth, ov = own_verify(qc, qp, ip, fp)
                    if label_i == "best":
                        eq_best, m_eq, ov_best = ok, meth, ov
                    else:
                        eq_sec = ok
                ar = arch_map.get((bid, dkey, m))
                rec = {
                    "bench_id": bid, "device": dkey, "method": m, "n": n,
                    "seeds_twoq_recomputed": seeds_2q,
                    "seeds_twoq_archived": ar["seeds_twoq"] if ar else None,
                    "seeds_exact_match": (seeds_2q == ar["seeds_twoq"]) if ar else False,
                    "ecr_cz_only_min": min(ecr_cz_seeds), "native_incl_cx_swap_min": min(seeds_2q),
                    "other_2q_max": other2q_max,
                    "best5_recomputed": min(seeds_2q), "best5_archived": ar["best5_twoq"] if ar else None,
                    "own_equiv_best_ok": bool(eq_best), "own_equiv_second_ok": bool(eq_sec),
                    "own_ov_best": ov_best, "own_eq_method": m_eq,
                    "arch_equiv_all_ok": ar["equiv_all_ok"] if ar else None,
                }
                re_rows.append(rec)
            print(f"[native basis] {idx+1}/20 {bid} {dkey} done elapsed={time.time()-t0:.1f}s", flush=True)

    # Check recomputed stats on the 20-circuit subset
    re_sub_summary = {}
    for dkey in ("brisbane", "torino"):
        rr = [r for r in re_rows if r["device"] == dkey]
        by_u = {(r["bench_id"], r["method"]): r for r in rr}
        bids = sorted({r["bench_id"] for r in rr})
        st = {m: round(float(np.mean([by_u[(b, m)]["best5_recomputed"] for b in bids])), 3) for m in METHODS4}
        wtl = {}
        for m, ref in [("fpo", "orig"), ("tzap_o3", "orig"), ("tzap_then_fpo", "tzap_o3")]:
            w = sum(1 for b in bids if by_u[(b, m)]["best5_recomputed"] < by_u[(b, ref)]["best5_recomputed"])
            l = sum(1 for b in bids if by_u[(b, m)]["best5_recomputed"] > by_u[(b, ref)]["best5_recomputed"])
            wtl[f"{m}_vs_{ref}"] = [w, len(bids) - w - l, l]
        re_sub_summary[dkey] = {"mean_best5_recomputed_subset20": st, "wtl_best5_subset20": wtl}

    out = {
        "elapsed_s": round(time.time() - t0, 2),
        "archived_jsonl_mechanical_check": mech,
        "archived_recomputed_full40": arch_recomputed,
        "fresh_rerun": {
            "n_units_method_rows": len(re_rows),
            "n_circuits": len(picked), "n_devices": 2, "n_methods": 4, "n_seeds": 5,
            "n_seeds_exact_match": sum(1 for r in re_rows if r["seeds_exact_match"]),
            "n_best5_match": sum(1 for r in re_rows if r["best5_recomputed"] == r["best5_archived"]),
            "n_own_equiv_best_and_second_ok": sum(1 for r in re_rows if r["own_equiv_best_ok"] and r["own_equiv_second_ok"]),
            "max_other_2q_gate_ops": max(r["other_2q_max"] for r in re_rows),
            "any_native_sum_differs_from_ecr_cz_min": sum(1 for r in re_rows if r["ecr_cz_only_min"] != r["native_incl_cx_swap_min"]),
            "mismatches_detail": [r for r in re_rows if not r["seeds_exact_match"] or not r["own_equiv_best_ok"] or not r["own_equiv_second_ok"]],
            "subset20_recomputed_summary": re_sub_summary,
        },
        "rerun_rows": re_rows,
    }
    with open(OUT_DIR / "native_basis_reaudit.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "rerun_rows"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
