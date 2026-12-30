import os, sys, json
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_pkl_equiv import own_verify
from qiskit import transpile
from src.benchmarks.topologies import list_real_topologies, induced_subgraph_topology
from baselines.load_suite import load_suite_circuit

OUT_DIR = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[2]

# 1. Fix summary typo in pkl_equiv_audit.json using actual baseline_results
p = OUT_DIR / "pkl_equiv_audit.json"
d = json.loads(p.read_text(encoding="utf-8"))
n_best_ok = sum(1 for x in d["baseline_results"] if x.get("own_equiv_best_ok"))
d["summary"]["baseline_reroute"]["n_own_equiv_best_ok"] = n_best_ok
d["summary"]["baseline_reroute"]["n_own_equiv_ok"] = n_best_ok
p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

eqr = d["eq_results"]
nlog_range = [min(x["n_log"] for x in eqr), max(x["n_log"] for x in eqr)]
method_counts = {}
for x in eqr:
    method_counts[x["own_method"]] = method_counts.get(x["own_method"], 0) + 1
bmethod_counts = {}
for x in d["baseline_results"]:
    m = x.get("own_meth")
    bmethod_counts[m] = bmethod_counts.get(m, 0) + 1

# 2. Native-basis routed circuit negative controls using our own_verify
devs = list_real_topologies(["FakeBrisbane", "FakeTorino"])
dev_list = [("brisbane", devs["brisbane"]), ("torino", devs["torino"])]
manifest = json.load(open(ROOT / "baselines" / "benchmark_suite_v1.json", encoding="utf-8"))
from collections import Counter
fam_cnt = Counter()
picked = []
for e in manifest:
    if 5 <= e["num_qubits"] <= 12 and 30 <= e["num_gates_initial"] <= 600 and fam_cnt[e["family"]] < 3:
        picked.append(e)
        fam_cnt[e["family"]] += 1
    if len(picked) >= 40:
        break
picked = picked[::2][:6]

from audit_native_basis import clean_unitary_own, my_count_2q, ip_fp_own
nat_neg = []
for i, entry in enumerate(picked):
    qc = clean_unitary_own(load_suite_circuit(entry, ROOT))
    dkey, dev = dev_list[i % 2]
    sub = induced_subgraph_topology(dev, qc.num_qubits, seed=42)
    qp = transpile(qc, target=sub.backend_target, optimization_level=3, seed_transpiler=2)
    ip, fp = ip_fp_own(qp, qc.num_qubits)
    ok_pos, m_pos, ov_pos = own_verify(qc, qp, ip, fp)
    cbad = qp.copy()
    cbad.x(int(fp[0]))
    ok_neg, _, ov_neg = own_verify(qc, cbad, ip, fp)
    # also pure CNOT swap/neg on a non-ancilla physical wire pair to test layout blindness
    nat_neg.append({"bench_id": entry["bench_id"], "device": dkey, "pos_ok": bool(ok_pos), "neg_caught": not ok_neg, "ov_pos": ov_pos, "ov_neg": ov_neg})

out = {
    "hybrid_pkl_n_log_range": nlog_range,
    "hybrid_pkl_own_method_counts": method_counts,
    "hybrid_base_own_method_counts": bmethod_counts,
    "native_basis_extra_neg_controls": nat_neg,
    "native_basis_extra_neg_caught": sum(1 for x in nat_neg if x["neg_caught"]),
    "native_basis_extra_pos_pass": sum(1 for x in nat_neg if x["pos_ok"]),
    "fixed_pkl_summary_n_own_equiv_ok": n_best_ok,
}
(OUT_DIR / "final_extra_checks.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2))
