"""Independent circuit-level integrity audit for hybrid_opt Arm A saved .pkl circuits and baselines.

- Own two-qubit counting and coupling-edge checks (directed and undirected).
- Own layout-aware equivalence verifier (exact Qiskit Operator projection when n_phys<=10,
  Aer C++ SetStatevector probes with full-2^n overlap otherwise). Does NOT call src.hybrid_opt.equiv.
- Per-circuit negative controls (append X on final layout wire fp[0]; swap fp[0]/fp[1]).
- Reference-integrity check: pkl['qc_ref'] vs corpus circuit canonical kernel.
- Baseline routing re-execution from logical inputs with fresh transpile (no route_cache).
"""
import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"

import sys, json, pickle, base64, io, time, collections
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

import qiskit_aer  # registers save_statevector
from qiskit import QuantumCircuit, transpile, qpy
from qiskit.quantum_info import Operator, Statevector
from qiskit_aer import AerSimulator
from qiskit_aer.library.set_instructions.set_statevector import SetStatevector
from qiskit_ibm_runtime.fake_provider import FakeBrisbane

from src.hybrid_opt.logical import canonical_kernel
from src.hybrid_opt.cache import LogicalCache

SIM = AerSimulator(method="statevector", max_parallel_threads=1)
SIM_BASIS = ["cx", "u", "u3", "rz", "h", "x", "sx", "cz", "ecr", "p"]
SKIP = {"barrier", "delay"}


def build_edges():
    fb = FakeBrisbane()
    nodes = [0, 1, 2, 3, 4, 5, 6, 7, 14, 15, 18, 19, 20, 21, 22, 23, 33, 38, 39, 40]
    remap = {p: i for i, p in enumerate(nodes)}
    directed = {(remap[u], remap[v]) for u, v in fb.coupling_map.get_edges() if u in remap and v in remap}
    undir = {(min(u, v), max(u, v)) for u, v in directed}
    return directed, undir


IBM20_DIR, IBM20_UNDIR = build_edges()


def topo_edges(topo_name, n_phys):
    if topo_name in ("ibm20", "ibm20_ecr") or topo_name.startswith("ibm20"):
        return IBM20_DIR, IBM20_UNDIR
    if topo_name.startswith("line"):
        d = set()
        for i in range(n_phys - 1):
            d.add((i, i + 1)); d.add((i + 1, i))
        return d, {(min(a, b), max(a, b)) for a, b in d}
    if topo_name.startswith("grid"):
        w = max(1, int(np.ceil(np.sqrt(n_phys))))
        pos = [(idx // w, idx % w) for idx in range(n_phys)]
        p2i = {rc: i for i, rc in enumerate(pos)}
        d = set()
        for i, (r, c) in enumerate(pos):
            for nb in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
                if nb in p2i:
                    d.add((i, p2i[nb]))
        return d, {(min(a, b), max(a, b)) for a, b in d}
    raise ValueError(topo_name)


def own_gate_and_topo_audit(qc, topo_name, expected_n_phys):
    ops = qc.count_ops()
    n_by_name = {k: int(ops.get(k, 0)) for k in ("cx", "ecr", "cz", "swap")}
    twoq_native = sum(n_by_name[k] for k in ("cx", "ecr", "cz"))
    twoq_all = 0
    non_unitary = 0
    names_2q_other = collections.Counter()
    for inst in qc.data:
        nm = inst.operation.name
        nq = inst.operation.num_qubits
        if nm in SKIP:
            continue
        if nm in ("measure", "reset") or getattr(inst.operation, "condition", None) is not None:
            non_unitary += 1
        if nq == 2:
            twoq_all += 1
            if nm not in ("cx", "ecr", "cz", "swap"):
                names_2q_other[nm] += 1
    n_phys = qc.num_qubits
    d_edges, u_edges = topo_edges(topo_name, n_phys)
    bad_undir = 0
    bad_dir = 0
    rev_ecr_or_cx = 0
    bad_edges_list = []
    for inst in qc.data:
        if inst.operation.num_qubits == 2 and inst.operation.name not in SKIP:
            qpos = [qc.find_bit(q).index for q in inst.qubits]
            a, b = int(qpos[0]), int(qpos[1])
            if (min(a, b), max(a, b)) not in u_edges:
                bad_undir += 1
                if len(bad_edges_list) < 5:
                    bad_edges_list.append((inst.operation.name, a, b))
            # direction rule: ecr/cx directed, cz/swap symmetric
            if inst.operation.name in ("ecr", "cx"):
                if (a, b) in d_edges:
                    pass
                elif (b, a) in d_edges:
                    rev_ecr_or_cx += 1
                    bad_dir += 1
                else:
                    bad_dir += 1
    return {
        "twoq_native_calc": int(twoq_native),
        "twoq_all_calc": int(twoq_all),
        "counts_by_2q_name": n_by_name,
        "other_2q_names": dict(names_2q_other),
        "non_unitary_ops": non_unitary,
        "bad_undir_edges": bad_undir,
        "bad_dir_edges": bad_dir,
        "rev_ecr_or_cx": rev_ecr_or_cx,
        "bad_edge_examples": bad_edges_list,
        "n_phys": n_phys,
        "expected_n_phys": expected_n_phys,
        "n_phys_match": (n_phys == expected_n_phys),
    }


def to_aer_leaf(qc):
    c = QuantumCircuit(qc.num_qubits)
    c.global_phase = qc.global_phase
    for inst in qc.data:
        if inst.operation.name in SKIP:
            continue
        pos = [qc.find_bit(q).index for q in inst.qubits]
        c.append(inst.operation, pos, [])
    out = transpile(c, basis_gates=SIM_BASIS, optimization_level=0)
    for _ in range(8):
        bad = [i for i in out.data if i.operation.name not in ("cx", "u", "u3", "rz", "h", "x", "sx", "cz", "ecr", "p")]
        if not bad:
            return out
        out = transpile(out.decompose(), basis_gates=SIM_BASIS, optimization_level=0)
    raise RuntimeError("unexpanded gates remain: " + str([i.operation.name for i in bad[:5]]))


def phys_int_for_logical(log_int, mapping):
    n = len(mapping)
    out = np.zeros_like(log_int, dtype=np.int64)
    for i in range(n):
        out |= (((log_int >> i) & 1).astype(np.int64) << int(mapping[i]))
    return out


def own_verify(qc_ref, qc_phys, ip, fp, probes_log=None, tol_op=1e-9, tol_sv=1e-8):
    """Returns (passed, method, min_overlap)."""
    n_log = qc_ref.num_qubits
    n_phys = qc_phys.num_qubits
    if len(ip) != n_log or len(fp) != n_log:
        return False, "layout_len_mismatch", 0.0
    if len(set(ip)) != n_log or len(set(fp)) != n_log:
        return False, "layout_not_injective", 0.0
    if any(p < 0 or p >= n_phys for p in list(ip) + list(fp)):
        return False, "layout_out_of_range", 0.0
    # Unitary / non-unitary check
    for qc in (qc_ref, qc_phys):
        for inst in qc.data:
            if inst.operation.name in ("measure", "reset") or getattr(inst.operation, "condition", None) is not None:
                return False, "non_unitary", 0.0
    r_sim = to_aer_leaf(qc_ref)
    p_sim = to_aer_leaf(qc_phys)
    if n_phys <= 9 and p_sim.count_ops().get("ecr", 0) >= 0 and sum(len(i.qubits) == 2 for i in p_sim.data) <= 300:
        try:
            u_ref = Operator(r_sim).data
            u_phys = Operator(p_sim).data
            dim = 1 << n_log
            idx = np.arange(dim, dtype=np.int64)
            rows = phys_int_for_logical(idx, fp)
            cols = phys_int_for_logical(idx, ip)
            u_proj = u_phys[np.ix_(rows, cols)]
            ov = float(abs(np.trace(u_ref.conj().T @ u_proj)) / dim)
            return bool(ov >= 1.0 - tol_op), "own_full_unitary_projected", ov
        except Exception:
            pass
    # Statevector probes via Aer C++ SetStatevector
    rng = np.random.default_rng(987654 + n_log)
    dim_log = 1 << n_log
    dim_phys = 1 << n_phys
    if probes_log is None:
        probes_log = []
        v0 = np.zeros(dim_log, dtype=np.complex128); v0[0] = 1.0
        probes_log.append(v0)
        alt = sum(1 << i for i in range(0, n_log, 2))
        vb = np.zeros(dim_log, dtype=np.complex128); vb[alt] = 1.0
        probes_log.append(vb)
        for _ in range(4):
            v = rng.normal(size=dim_log) + 1j * rng.normal(size=dim_log)
            v /= np.linalg.norm(v)
            probes_log.append(v)
    col_map = phys_int_for_logical(np.arange(dim_log, dtype=np.int64), ip)
    row_map = phys_int_for_logical(np.arange(dim_log, dtype=np.int64), fp)
    c_ref_list, c_phys_list = [], []
    for v_log in probes_log:
        v_in = np.zeros(dim_phys, dtype=np.complex128)
        v_in[col_map] = v_log
        cr = QuantumCircuit(n_log)
        cr.append(SetStatevector(v_log), list(range(n_log)))
        cr.compose(r_sim, inplace=True)
        cr.save_statevector()
        c_ref_list.append(cr)
        cp = QuantumCircuit(n_phys)
        cp.append(SetStatevector(v_in), list(range(n_phys)))
        cp.compose(p_sim, inplace=True)
        cp.save_statevector()
        c_phys_list.append(cp)
    res_r = SIM.run(c_ref_list, max_parallel_threads=1).result()
    res_p = SIM.run(c_phys_list, max_parallel_threads=1).result()
    min_ov = 1.0
    for k in range(len(probes_log)):
        v_ref = np.asarray(res_r.get_statevector(k), dtype=np.complex128)
        v_p = np.asarray(res_p.get_statevector(k), dtype=np.complex128)
        exp_phys = np.zeros(dim_phys, dtype=np.complex128)
        exp_phys[row_map] = v_ref
        ov = float(abs(np.vdot(exp_phys, v_p)))
        min_ov = min(min_ov, ov)
    return bool(min_ov >= 1.0 - tol_sv), "own_aer_setstatevector_6probes", min_ov


def load_ckpt(path):
    best = {}
    for l in open(path, encoding="utf-8"):
        if not l.strip():
            continue
        r = json.loads(l)
        tid = r["task_id"]
        prev = best.get(tid)
        if prev is None or prev.get("status") != "OK" or r.get("status") == "OK":
            best[tid] = r
    return best


def read_qpy_item(item):
    return pickle.loads(base64.b64decode(item["qpy_b64"]))


def main():
    t0 = time.time()
    rd = os.path.join(ROOT, "runs", "hybrid_opt")
    b_ck = load_ckpt(os.path.join(rd, "arm_a_holdout_base_ckpt.jsonl"))
    p_ck = load_ckpt(os.path.join(rd, "arm_a_holdout_pipe_ckpt.jsonl"))
    q_ck = load_ckpt(os.path.join(rd, "arm_a_holdout_bq_ckpt.jsonl"))

    b_rows = [x for r in b_ck.values() if r["status"] == "OK" and isinstance(r.get("result"), list) for x in r["result"]]
    p_rows = []
    for ck in (p_ck, q_ck):
        for r in ck.values():
            if r.get("status") == "OK" and isinstance(r.get("result"), dict):
                p_rows.append(r["result"])
    bmap = {(r["id"], r["topo"], r["method"]): r for r in b_rows}

    corpus = {it["id"]: it for it in json.load(open(os.path.join(rd, "corpus_selected.json"), encoding="utf-8"))["holdout"]}
    qk_cache = {}

    def get_qk(cid):
        if cid not in qk_cache:
            qk_cache[cid] = canonical_kernel(read_qpy_item(corpus[cid]), seed=0)[0]
        return qk_cache[cid]

    # 1. Exhaustive cheap audit on ALL saved pipeline .pkl files referenced by checkpoints
    exhaustive = []
    for r in p_rows:
        if r.get("twoq_native") is None:
            continue
        pkl_rel = r.get("circuit_pkl_path")
        if not pkl_rel:
            continue
        pkl_path = os.path.normpath(os.path.join(ROOT, pkl_rel.replace("/", os.sep)))
        if not os.path.exists(pkl_path):
            exhaustive.append({"id": r["id"], "method": r["method"], "topo": r["topo"], "missing_pkl": True, "pkl_path": pkl_rel})
            continue
        d = pickle.load(open(pkl_path, "rb"))
        ga = own_gate_and_topo_audit(d["circuit"], r["topo"], r["topo_n_phys"])
        rec = {
            "id": r["id"], "method": r["method"], "topo": r["topo"],
            "twoq_ckpt": r["twoq_native"], "twoq_pkl_calc": ga["twoq_native_calc"],
            "twoq_match": ga["twoq_native_calc"] == r["twoq_native"],
            "twoq_all_ckpt": r.get("twoq_all"), "twoq_all_pkl_calc": ga["twoq_all_calc"],
            "twoq_all_match": ga["twoq_all_calc"] == r.get("twoq_all"),
            "twoq_names": ga["counts_by_2q_name"], "other_2q_names": ga["other_2q_names"],
            "bad_undir_edges": ga["bad_undir_edges"], "bad_dir_edges": ga["bad_dir_edges"],
            "rev_ecr_or_cx": ga["rev_ecr_or_cx"], "non_unitary_ops": ga["non_unitary_ops"],
            "n_phys_match": ga["n_phys_match"], "topo_edge_ok_ckpt": r.get("topo_edge_ok"),
            "pkl_ip_eq_ckpt": list(d["ip"]) == list(r["initial_layout"]),
            "pkl_fp_eq_ckpt": list(d["fp"]) == list(r["final_layout"]),
            "qc_ref_nq_eq_row_n": d["qc_ref"].num_qubits == r["n"],
            "win_vs_l3": (r["twoq_native"] < bmap[(r["id"], r["topo"], "Qiskit_L3")]["twoq_native"]
                          if bmap.get((r["id"], r["topo"], "Qiskit_L3"), {}).get("twoq_native") is not None else None),
        }
        exhaustive.append(rec)

    n_ex_ok = sum(1 for x in exhaustive if not x.get("missing_pkl"))
    ex_summary = {
        "n_pipeline_rows_with_twoq": sum(1 for r in p_rows if r.get("twoq_native") is not None),
        "n_pkl_checked_exhaustive": n_ex_ok,
        "n_missing_pkl": sum(1 for x in exhaustive if x.get("missing_pkl")),
        "twoq_native_mismatches": [x for x in exhaustive if not x.get("missing_pkl") and not x["twoq_match"]],
        "twoq_all_mismatches_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and not x["twoq_all_match"]),
        "bad_undir_edge_rows_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and x["bad_undir_edges"] > 0),
        "bad_dir_edge_rows_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and x["bad_dir_edges"] > 0),
        "total_rev_ecr_or_cx": sum(x.get("rev_ecr_or_cx", 0) for x in exhaustive),
        "n_phys_mismatch_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and not x["n_phys_match"]),
        "ip_fp_layout_mismatch_with_ckpt_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and (not x["pkl_ip_eq_ckpt"] or not x["pkl_fp_eq_ckpt"])),
        "qc_ref_nq_mismatch_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and not x["qc_ref_nq_eq_row_n"]),
        "non_unitary_rows_count": sum(1 for x in exhaustive if not x.get("missing_pkl") and x["non_unitary_ops"] > 0),
        "other_2q_gate_names_totals": dict(sum((collections.Counter(x.get("other_2q_names") or {}) for x in exhaustive if not x.get("missing_pkl")), collections.Counter())),
        "cx_ecr_cz_presence_by_topo": {},
    }
    by_topo_ops = collections.defaultdict(lambda: collections.Counter())
    for x in exhaustive:
        if x.get("missing_pkl"):
            continue
        for g, c in x["twoq_names"].items():
            if c > 0:
                by_topo_ops[x["topo"]][f"{g}_present_rows"] += 1
        if x["other_2q_names"]:
            by_topo_ops[x["topo"]]["other_2q_present_rows"] += 1
    ex_summary["cx_ecr_cz_presence_by_topo"] = {k: dict(v) for k, v in by_topo_ops.items()}

    # 2. Stratified equivalence sample >=60 .pkl covering winners/non-winners and all methods/topos
    rng = np.random.default_rng(20261230)
    sample_plan = [
        ("H_full_orchestra_no_bq", 18),
        ("H_murm_topo_sched", 14),
        ("H_pzx_fpo", 8),
        ("H_bqskit_topo", 12),
        ("H_full_orchestra_plus_bq", 12),
    ]
    picked = []
    for m, k in sample_plan:
        rows_m = [r for r in p_rows if r["method"] == m and r.get("twoq_native") is not None and r.get("circuit_pkl_path")]
        # group into win vs non-win vs L3
        wins = [r for r in rows_m if (bmap.get((r["id"], r["topo"], "Qiskit_L3"), {}).get("twoq_native") or 10**9) > r["twoq_native"]]
        nonw = [r for r in rows_m if r not in wins]
        n_w = min(len(wins), max(k // 2, 1))
        n_nw = min(len(nonw), k - n_w)
        sel_w = [wins[i] for i in rng.choice(len(wins), size=n_w, replace=False)] if n_w else []
        sel_nw = [nonw[i] for i in rng.choice(len(nonw), size=n_nw, replace=False)] if n_nw else []
        picked.extend(sel_w + sel_nw)

    eq_results = []
    ref_integrity_results = []
    for idx, r in enumerate(picked):
        pkl_path = os.path.normpath(os.path.join(ROOT, r["circuit_pkl_path"].replace("/", os.sep)))
        d = pickle.load(open(pkl_path, "rb"))
        circ, ip, fp, qref = d["circuit"], list(d["ip"]), list(d["fp"]), d["qc_ref"]
        ok, meth, ov = own_verify(qref, circ, ip, fp)
        # Neg control 1: append X on final location of logical wire 0
        cbad = circ.copy()
        cbad.x(int(fp[0]))
        ok_neg1, _, ov_neg1 = own_verify(qref, cbad, ip, fp)
        # Neg control 2: swap fp[0], fp[1] in layout mapping (only if n_log>=2)
        fp_sw = list(fp)
        if len(fp_sw) >= 2:
            fp_sw[0], fp_sw[1] = fp_sw[1], fp_sw[0]
            ok_neg2, _, ov_neg2 = own_verify(qref, circ, ip, fp_sw)
        else:
            ok_neg2, ov_neg2 = False, None
        # Reference integrity: qref vs corpus canonical kernel on identity layout
        qk = get_qk(r["id"])
        ok_ref, ref_meth, ref_ov = own_verify(qk, qref, list(range(qk.num_qubits)), list(range(qk.num_qubits)))
        # Also verify checkpoint's own ip/fp match pkl's ip/fp (checked exhaustively above)
        eq_results.append({
            "method": r["method"], "id": r["id"], "topo": r["topo"],
            "n_log": qref.num_qubits, "n_phys": circ.num_qubits,
            "twoq_ckpt": r["twoq_native"],
            "win_vs_l3": (bmap.get((r["id"], r["topo"], "Qiskit_L3"), {}).get("twoq_native") or 10**9) > r["twoq_native"],
            "equiv_ok_ckpt": bool(r.get("equiv_ok_independent_recheck") and r.get("ok")),
            "own_equiv_ok": bool(ok), "own_method": meth, "own_min_ov": ov,
            "neg1_x_at_fp0_caught": not ok_neg1, "neg1_ov": ov_neg1,
            "neg2_fp_swap_caught": not ok_neg2, "neg2_ov": ov_neg2,
            "ckpt_equiv_flag_agrees": bool(ok) == bool(r.get("equiv_ok_independent_recheck")),
        })
        ref_integrity_results.append({"method": r["method"], "id": r["id"], "topo": r["topo"], "qref_eq_corpus_qk": bool(ok_ref), "ov": ref_ov, "method_used": ref_meth})
        if (idx + 1) % 10 == 0:
            print(f"[pkl equiv] {idx+1}/{len(picked)} elapsed={time.time()-t0:.1f}s", flush=True)

    # 3. Baseline fresh re-route + independent equivalence (no route_cache)
    # Choose 24 rows stratified across methods and topos with n<=22
    base_sample = []
    for m in ("Qiskit_L3", "tzap_O3", "pytket_FPO"):
        cand = [r for r in b_rows if r["method"] == m and r.get("ok") and r["n"] <= 22]
        # stratify by topo round-robin
        by_t = {t: [r for r in cand if r["topo"] == t] for t in ("ibm20", "line", "grid")}
        chosen = []
        ti = 0
        tl = ["ibm20", "line", "grid"]
        while len(chosen) < 8 and ti < 200:
            t = tl[ti % 3]
            if by_t[t]:
                chosen.append(by_t[t].pop(int(rng.integers(0, len(by_t[t])))))
            ti += 1
        base_sample.extend(chosen)

    lc = LogicalCache(os.path.join(rd, "logical_cache"))
    base_results = []
    for r in base_sample:
        cid, tname, m = r["id"], r["topo"], r["method"]
        qk = get_qk(cid)
        if m == "Qiskit_L3":
            qc_in = qk
        else:
            ckey = {"tzap_O3": "tzap_O3", "pytket_FPO": "FPO"}[m]
            lr_map = lc.load(qk)
            lr = lr_map.get(ckey)
            if lr is None or not lr.ok:
                base_results.append({"id": cid, "topo": tname, "method": m, "skipped": "logical_cache_miss"})
                continue
            qc_in = lr.qc
        # build coupling & basis ourselves
        n_phys = 20 if tname == "ibm20" else qk.num_qubits
        from qiskit.transpiler import CouplingMap
        d_edges, u_edges = topo_edges(tname, n_phys)
        cm = CouplingMap(sorted(d_edges))
        basis = ["ecr", "rz", "sx", "x"] if tname == "ibm20" else ["cx", "u"]
        per_seed = []
        best_qp = None
        best_key = None
        for s in (0, 1, 2, 3, 4):
            qp = transpile(qc_in, coupling_map=cm, basis_gates=basis, optimization_level=3, seed_transpiler=s)
            ga = own_gate_and_topo_audit(qp, tname, n_phys)
            per_seed.append(ga["twoq_native_calc"])
            k = (ga["twoq_native_calc"], qp.depth())
            if best_key is None or k < best_key:
                best_key = k
                best_qp = qp
        ip_b = list(best_qp.layout.initial_index_layout(filter_ancillas=True))
        fp_b = list(best_qp.layout.final_index_layout(filter_ancillas=True))
        ok_b, m_b, ov_b = own_verify(qk, best_qp, ip_b, fp_b)
        cbad = best_qp.copy()
        cbad.x(int(fp_b[0]))
        ok_neg_b, _, ov_neg_b = own_verify(qk, cbad, ip_b, fp_b)
        base_results.append({
            "id": cid, "topo": tname, "method": m, "n_log": qk.num_qubits,
            "per_seed_ckpt": r.get("per_seed_twoq"), "per_seed_reroute": per_seed,
            "per_seed_exact_match": list(r.get("per_seed_twoq") or []) == per_seed,
            "best5_ckpt": r.get("twoq_native"), "best5_reroute": min(per_seed),
            "best5_match": min(per_seed) == r.get("twoq_native"),
            "ckpt_equiv_ok": r.get("ok"), "own_equiv_best_ok": bool(ok_b), "own_ov_best": ov_b, "own_meth": m_b,
            "neg_x_caught": not ok_neg_b,
        })
        print(f"[base reroute] {m} {cid} {tname} match={per_seed == list(r.get('per_seed_twoq') or [])} eq={ok_b} elapsed={time.time()-t0:.1f}s", flush=True)

    summary = {
        "elapsed_s": round(time.time() - t0, 2),
        "exhaustive_pkl_audit": ex_summary,
        "sampled_pkl_equiv": {
            "n_sampled": len(eq_results),
            "n_own_equiv_pass": sum(1 for x in eq_results if x["own_equiv_ok"]),
            "n_ckpt_equiv_true_and_own_false": sum(1 for x in eq_results if x["equiv_ok_ckpt"] and not x["own_equiv_ok"]),
            "n_non_equiv_marked_ok": sum(1 for x in eq_results if x["equiv_ok_ckpt"] and not x["own_equiv_ok"]),
            "ckpt_equiv_flag_agree_count": sum(1 for x in eq_results if x["ckpt_equiv_flag_agrees"]),
            "neg1_x_caught": sum(1 for x in eq_results if x["neg1_x_at_fp0_caught"]),
            "neg2_fp_swap_caught": sum(1 for x in eq_results if x["neg2_fp_swap_caught"]),
            "min_positive_ov": min(x["own_min_ov"] for x in eq_results),
            "by_method_count": dict(collections.Counter(x["method"] for x in eq_results)),
            "by_topo_count": dict(collections.Counter(x["topo"] for x in eq_results)),
            "winner_vs_l3_count": sum(1 for x in eq_results if x["win_vs_l3"]),
            "failures_detail": [x for x in eq_results if not x["own_equiv_ok"] or not x["neg1_x_at_fp0_caught"]],
        },
        "ref_integrity": {
            "n_checked": len(ref_integrity_results),
            "n_qref_matches_corpus_qk": sum(1 for x in ref_integrity_results if x["qref_eq_corpus_qk"]),
            "min_ov": min(x["ov"] for x in ref_integrity_results),
            "failures": [x for x in ref_integrity_results if not x["qref_eq_corpus_qk"]],
        },
        "baseline_reroute": {
            "n_attempted": len(base_results),
            "n_checked": sum(1 for x in base_results if not x.get("skipped")),
            "n_per_seed_exact_match": sum(1 for x in base_results if x.get("per_seed_exact_match")),
            "n_best5_match": sum(1 for x in base_results if x.get("best5_match")),
            "n_own_equiv_ok": sum(1 for x in base_results if x.get("own_equiv_ok")),
            "n_neg_x_caught": sum(1 for x in base_results if x.get("neg_x_caught")),
            "mismatches_or_fails": [x for x in base_results if not x.get("skipped") and (not x["per_seed_exact_match"] or not x["own_equiv_best_ok"])],
        },
    }
    out_all = {"summary": summary, "exhaustive_records": exhaustive, "eq_results": eq_results, "ref_results": ref_integrity_results, "baseline_results": base_results}
    with open(os.path.join(OUT_DIR, "pkl_equiv_audit.json"), "w", encoding="utf-8") as f:
        json.dump(out_all, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
