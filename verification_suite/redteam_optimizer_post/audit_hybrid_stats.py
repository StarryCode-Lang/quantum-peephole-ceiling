"""Independent red-team recomputation of hybrid_opt holdout Arm A stats from raw JSONL checkpoints.

Does NOT import src.hybrid_opt.runner or analyze_kill_clean.
"""
import os, json, collections
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
SEEDS = [0, 1, 2, 3, 4]
TOPOS = ["ibm20", "line", "grid"]


def read_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def dedup_ckpt(records):
    best = {}
    for r in records:
        tid = r.get("task_id")
        prev = best.get(tid)
        if prev is None or prev.get("status") != "OK" or r.get("status") == "OK":
            best[tid] = r
    return best


def row_val(r):
    if not r or not r.get("ok") or r.get("twoq_native") is None:
        return None
    if "equiv_ok_independent_recheck" in r and not r["equiv_ok_independent_recheck"]:
        return None
    return float(r["twoq_native"])


def cluster_ci(cl_d, n_boot=10000, seed=12345):
    keys = sorted(cl_d.keys())
    if not keys:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    n = len(keys)
    sums = np.array([sum(cl_d[k]) for k in keys], dtype=float)
    cnts = np.array([len(cl_d[k]) for k in keys], dtype=float)
    idx = rng.integers(0, n, size=(n_boot, n))
    means = sums[idx].sum(axis=1) / np.maximum(1.0, cnts[idx].sum(axis=1))
    return [float(x) for x in np.percentile(means, [2.5, 97.5])]


def paired(u_tab, b_tab):
    keys = sorted(k for k in (set(u_tab) & set(b_tab)) if u_tab[k] is not None and b_tab[k] is not None)
    if not keys:
        return {"n_pairs": 0}
    ours = np.array([u_tab[k] for k in keys], dtype=float)
    base = np.array([b_tab[k] for k in keys], dtype=float)
    d = base - ours
    w, l = int(np.sum(d > 1e-9)), int(np.sum(d < -1e-9))
    cl = collections.defaultdict(list)
    for k, dv in zip(keys, d):
        cl[k[0]].append(float(dv))
    return {
        "n_pairs": len(keys), "W": w, "T": len(keys) - w - l, "L": l,
        "ours_mean": float(ours.mean()), "base_mean": float(base.mean()),
        "mean_reduction_2q": float(d.mean()), "median_reduction_2q": float(np.median(d)),
        "aggregate_rel_reduction_pct": float(100.0 * (base.mean() - ours.mean()) / base.mean()),
        "ci": [round(x, 4) for x in cluster_ci(cl)],
    }


def main():
    rd = os.path.join(ROOT, "runs", "hybrid_opt")
    b_ck_raw = read_jsonl(os.path.join(rd, "arm_a_holdout_base_ckpt.jsonl"))
    p_ck_raw = read_jsonl(os.path.join(rd, "arm_a_holdout_pipe_ckpt.jsonl"))
    q_ck_raw = read_jsonl(os.path.join(rd, "arm_a_holdout_bq_ckpt.jsonl"))
    b_ck = dedup_ckpt(b_ck_raw)
    p_ck = dedup_ckpt(p_ck_raw)
    q_ck = dedup_ckpt(q_ck_raw)

    b_rows = []
    for r in b_ck.values():
        if r.get("status") == "OK" and isinstance(r.get("result"), list):
            b_rows.extend(r["result"])
    p_rows = []
    for ck in (p_ck, q_ck):
        for r in ck.values():
            if r.get("status") == "OK" and isinstance(r.get("result"), dict):
                p_rows.append(r["result"])
    # include TIMEOUT task records as failed_task rows for sched accounting
    for ck in (q_ck,):
        for tid, r in ck.items():
            if r.get("status") != "OK":
                m = tid[len("pipe_"):] if tid.startswith("pipe_") else tid
                lab, rest = m.split("_", 1)
                # labels contain underscores: match known prefixes
                for label in ("H_bqskit_topo", "H_full_orchestra_plus_bq"):
                    pref = "pipe_" + label + "_"
                    if tid.startswith(pref):
                        rem = tid[len(pref):]
                        cid, _, tname = rem.rpartition("_")
                        p_rows.append({"id": cid, "topo": tname, "method": label, "failed_task": True, "status": r.get("status")})

    # Cross-check flattened jsonl used by analyze_kill_clean.py against ckpt-derived rows
    flat_b = read_jsonl(os.path.join(rd, "arm_a_holdout_baselines.jsonl"))
    flat_p = read_jsonl(os.path.join(rd, "arm_a_holdout_pipelines.jsonl"))
    bmap_flat = {(r.get("id"), r.get("topo"), r.get("method")): r.get("twoq_native") for r in flat_b if r.get("method")}
    bmap_ck = {(r["id"], r["topo"], r["method"]): r.get("twoq_native") for r in b_rows}
    pmap_ck = {(r["id"], r["topo"], r["method"]): r.get("twoq_native") for r in p_rows}
    pmap_flat = {(r.get("id"), r.get("topo"), r.get("method")): r.get("twoq_native") for r in flat_p if r.get("method")}
    flat_match = {
        "base_flat_vs_ckpt_same_keys": set(bmap_flat) == set(bmap_ck),
        "base_flat_vs_ckpt_diff_vals": sum(1 for k in bmap_ck if bmap_flat.get(k) != bmap_ck[k]),
        "pipe_flat_vs_ckpt_same_keys": set(pmap_flat) == set(pmap_ck),
        "pipe_flat_vs_ckpt_diff_vals": sum(1 for k in pmap_ck if pmap_flat.get(k) != pmap_ck[k]),
    }

    bmap = {(r["id"], r["topo"], r["method"]): r for r in b_rows}
    pmap = {(r["id"], r["topo"], r["method"]): r for r in p_rows if not r.get("failed_task")}
    ids = sorted({k[0] for k in bmap})
    all_units = [(c, t) for c in ids for t in TOPOS]

    BASE_METHODS = ["Qiskit_L3", "tzap_O3", "tzap_O1", "pytket_FPO", "pyzx_only_L3"]
    PIPE_METHODS = ["H_pzx_fpo", "H_murm_topo_sched", "H_full_orchestra_no_bq", "H_bqskit_topo", "H_full_orchestra_plus_bq"]
    NON_BQ = ["H_pzx_fpo", "H_murm_topo_sched", "H_full_orchestra_no_bq"]

    raw = {}
    for m in BASE_METHODS:
        raw[m] = {(c, t): row_val(bmap.get((c, t, m))) for c, t in all_units}
    for m in PIPE_METHODS:
        raw[m] = {(c, t): row_val(pmap.get((c, t, m))) for c, t in all_units}

    def min_ok(vals):
        vs = [v for v in vals if v is not None]
        return min(vs) if vs else None

    OR3 = ["Qiskit_L3", "tzap_O3", "pytket_FPO"]
    raw["baseline_oracle_3"] = {u: min_ok([raw[m][u] for m in OR3]) for u in all_units}
    raw["baseline_oracle_3_strict"] = {u: (min_ok([raw[m][u] for m in OR3]) if all(raw[m][u] is not None for m in OR3) else None) for u in all_units}
    raw["H_portfolio_nonbq_oracle"] = {u: min_ok([raw[m][u] for m in NON_BQ]) for u in all_units}
    raw["H_portfolio_all_sched_oracle"] = {u: min_ok([raw[m][u] for m in PIPE_METHODS]) for u in all_units}
    raw["hybrid_mix_HnonBQ_plus_FPO"] = {u: min_ok([raw["H_portfolio_nonbq_oracle"][u], raw["pytket_FPO"][u]]) for u in all_units}
    raw["hybrid_mix_HnonBQ_plus_baselines"] = {u: min_ok([raw["H_portfolio_nonbq_oracle"][u], raw["baseline_oracle_3"][u]]) for u in all_units}

    # Scheduled sets
    b_sched = set((r["id"], r["topo"]) for r in b_rows)
    p_sched = collections.defaultdict(set)
    for r in p_rows:
        p_sched[r["method"]].add((r["id"], r["topo"]))
    # also from timeout task_ids in q_ck
    for tid, r in q_ck.items():
        for m in ("H_bqskit_topo", "H_full_orchestra_plus_bq"):
            pref = f"pipe_{m}_"
            if tid.startswith(pref):
                cid, _, tname = tid[len(pref):].rpartition("_")
                p_sched[m].add((cid, tname))

    l3_tab = raw["Qiskit_L3"]
    sched_sets = {m: b_sched for m in BASE_METHODS}
    sched_sets.update({m: p_sched[m] for m in PIPE_METHODS})
    sched_sets["baseline_oracle_3"] = b_sched
    sched_sets["baseline_oracle_3_strict"] = b_sched
    sched_sets["H_portfolio_nonbq_oracle"] = set.union(*(p_sched[m] for m in NON_BQ))
    sched_sets["H_portfolio_all_sched_oracle"] = set.intersection(*[p_sched[m] for m in PIPE_METHODS])
    sched_sets["hybrid_mix_HnonBQ_plus_FPO"] = set(sched_sets["H_portfolio_nonbq_oracle"])
    sched_sets["hybrid_mix_HnonBQ_plus_baselines"] = set(sched_sets["H_portfolio_nonbq_oracle"])
    itt = {m: {u: (tab[u] if tab[u] is not None else l3_tab[u]) for u in all_units if u in sched_sets[m]} for m, tab in raw.items()}

    # Load reference summary for comparison
    summary_ref = json.load(open(os.path.join(rd, "kill_clean_summary.json"), encoding="utf-8"))["holdout_arm_a"]
    ref_comps = summary_ref["comparisons"]

    comparisons_bp = {}
    comparisons_itt = {}
    mismatches = []
    for pm in PIPE_METHODS + ["H_portfolio_nonbq_oracle", "H_portfolio_all_sched_oracle", "hybrid_mix_HnonBQ_plus_FPO", "hybrid_mix_HnonBQ_plus_baselines"]:
        comparisons_bp[pm] = {}
        comparisons_itt[pm] = {}
        for bm in ["Qiskit_L3", "tzap_O3", "pytket_FPO", "baseline_oracle_3", "baseline_oracle_3_strict"]:
            s_bp = paired(raw[pm], raw[bm])
            s_itt = paired(itt[pm], itt[bm])
            comparisons_bp[pm][bm] = s_bp
            comparisons_itt[pm][bm] = {k: s_itt[k] for k in ("n_pairs", "W", "T", "L", "mean_reduction_2q")}
            ref_bp = ref_comps.get(pm, {}).get(bm, {}).get("both_pass", {})
            if ref_bp:
                for f in ("n_pairs", "W", "T", "L"):
                    if s_bp.get(f) != ref_bp.get(f):
                        mismatches.append({"pm": pm, "bm": bm, "field": f, "ours": s_bp.get(f), "ref": ref_bp.get(f)})
                for f in ("ours_mean", "base_mean", "mean_reduction_2q"):
                    if abs(s_bp.get(f, 0) - ref_bp.get(f, 0)) > 1e-6:
                        mismatches.append({"pm": pm, "bm": bm, "field": f, "ours": s_bp.get(f), "ref": ref_bp.get(f)})
            ref_itt = ref_comps.get(pm, {}).get(bm, {}).get("itt_imputed", {})
            if ref_itt and s_itt:
                for f in ("W", "T", "L"):
                    if s_itt[f] != ref_itt.get(f):
                        mismatches.append({"pm": pm, "bm": bm, "field": "itt_" + f, "ours": s_itt[f], "ref": ref_itt.get(f)})

    # Quality
    quality = {}
    for m in BASE_METHODS:
        rs = [bmap.get((c, t, m)) for c in ids for t in TOPOS if (c, t) in b_sched]
        present = [r for r in rs if r is not None]
        ok_vals = [row_val(r) for r in present]
        ok_vals = [v for v in ok_vals if v is not None]
        quality[m] = {
            "n_sched": len(b_sched), "n_present": len(present), "n_ok_val": len(ok_vals),
            "mean_twoq_on_ok": float(np.mean(ok_vals)) if ok_vals else None,
            "status_dist": dict(collections.Counter(r.get("status") for r in present)),
            "ok_flag_false_but_counted": sum(1 for r in present if not r.get("ok")),
        }
    for m in PIPE_METHODS:
        rows = [pmap.get((c, t, m)) for (c, t) in sorted(p_sched[m]) if not pmap.get((c, t, m), {}).get("failed_task")]
        rows = [r for r in rows if r is not None]
        ok_vals = [row_val(r) for r in rows if row_val(r) is not None]
        quality[m] = {
            "n_sched": len(p_sched[m]), "n_present": len(rows), "n_ok_val": len(ok_vals),
            "mean_twoq_on_ok": float(np.mean(ok_vals)) if ok_vals else None,
            "status_dist": dict(collections.Counter(("task_" + str(r.get("status"))) if r.get("failed_task") else str(r.get("status")) for r in rows)),
            "equiv_ok_self_false": sum(1 for r in rows if not r.get("equiv_ok_self")),
            "equiv_ok_indep_false": sum(1 for r in rows if not r.get("equiv_ok_independent_recheck")),
            "topo_edge_ok_false": sum(1 for r in rows if not r.get("topo_edge_ok")),
        }

    # Seed budget audit
    base_seed_audit = {}
    for m in BASE_METHODS:
        rows = [bmap.get((c, t, m)) for (c, t) in all_units]
        rows = [r for r in rows if r is not None]
        sr_all = [r.get("seeds_run") for r in rows]
        sr = [x for x in sr_all if x is not None]
        lens = [len(r.get("per_seed_twoq") or []) for r in rows if r.get("ok")]
        fixed = [r.get("fixed_seeds") for r in rows]
        lt5 = sum(1 for x in sr if x < 5)
        base_seed_audit[m] = {
            "n_rows": len(rows), "n_error_rows_seeds_run_none": sum(1 for x in sr_all if x is None),
            "mean_seeds_run": float(np.mean(sr)) if sr else None,
            "min_seeds_run": min(sr) if sr else None, "rows_lt5": lt5,
            "per_seed_list_len_lt5": sum(1 for x in lens if x < 5),
            "seeds_run_dist": dict(collections.Counter(str(x) for x in sr)),
            "fixed_seeds_values": sorted(set(str(x) for x in fixed)),
            "seeds_run_lt5_examples": [{"id": r["id"], "topo": r["topo"], "seeds_run": r.get("seeds_run"), "status": r.get("status")} for r in rows if (r.get("seeds_run") or 5) < 5][:5],
        }

    pipe_seed_audit = {}
    for m in PIPE_METHODS:
        rows = [pmap.get((c, t, m)) for c in ids for t in TOPOS]
        rows = [r for r in rows if r and r.get("twoq_native") is not None]
        binfo_cand = collections.defaultdict(collections.Counter)
        branch_type_rows = collections.defaultdict(int)
        branch_type_lt5 = collections.defaultdict(int)
        l3_anchor_viol = 0
        min_branch_viol = 0
        for r in rows:
            bi = (r.get("compact_meta") or {}).get("branch_info") or {}
            for bn, info in bi.items():
                c = info.get("candidates")
                binfo_cand[bn][str(c)] += 1
            # classify routing seed branches (exclude pure polish / bq block / kak single-candidate branches)
            for bn, info in bi.items():
                c = info.get("candidates")
                branch_type_rows[bn] += 1
                if isinstance(c, (int, float)) and c < 5:
                    branch_type_lt5[bn] += 1
            cm = r.get("compact_meta") or {}
            bb = cm.get("branch_best") or {}
            if bb and r["twoq_native"] > min(v[0] for v in bb.values()):
                min_branch_viol += 1
            l3a = cm.get("l3_anchor_twoq")
            if l3a is not None and r["twoq_native"] > l3a:
                l3_anchor_viol += 1
        # min candidates among 5-seed routing branches (exclude known 1-candidate non-routing branches)
        non5_branches = ("kak", "bqskit", "polish")
        seed_branch_lt5_rows = 0
        seed_branch_counts_per_row = []
        for r in rows:
            bi = (r.get("compact_meta") or {}).get("branch_info") or {}
            routing_cands = [info.get("candidates") for bn, info in bi.items()
                             if not any(k in bn.lower() for k in non5_branches) and isinstance(info.get("candidates"), int)]
            if routing_cands:
                seed_branch_counts_per_row.append(min(routing_cands))
                if min(routing_cands) < 5:
                    seed_branch_lt5_rows += 1
        pipe_seed_audit[m] = {
            "n_rows_ok": len(rows),
            "branch_candidates_dist": {k: dict(v) for k, v in binfo_cand.items()},
            "rows_with_any_non5seed_branch_lt5": seed_branch_lt5_rows,
            "min_routing_candidates_per_row_dist": dict(collections.Counter(str(x) for x in seed_branch_counts_per_row)),
            "l3_anchor_violations": l3_anchor_viol,
            "portfolio_gt_min_branch_best_violations": min_branch_viol,
            "branch_coverage_vs_oracle_ref": summary_ref.get("branch_coverage_vs_oracle", {}).get(m),
        }

    # BQ subset selection check
    manifest = json.load(open(os.path.join(rd, "arm_a_holdout_manifest.json"), encoding="utf-8"))
    sub_ids = manifest["subset_ids"]
    bq_ids = manifest["bq_units_ids"]
    # size info from baseline rows
    meta_by_id = {}
    for r in b_rows:
        meta_by_id[r["id"]] = (r["n"], r["logical_2q"])
    sorted_sub = sorted(sub_ids, key=lambda c: (meta_by_id[c][0], meta_by_id[c][1], c))
    bq_check = {
        "manifest_subset_ids_first8_equals_bq_ids": sub_ids[:8] == bq_ids,
        "bq_ids_equal_smallest8_of_sorted_sub": sorted_sub[:8] == bq_ids,
        "bq_unit_sizes": {c: meta_by_id[c] for c in bq_ids},
        "nonbq_unit_min_n": min(meta_by_id[c][0] for c in sub_ids if c not in bq_ids),
        "bq_max_n": max(meta_by_id[c][0] for c in bq_ids),
        "bq_max_l2q": max(meta_by_id[c][1] for c in bq_ids),
    }

    # Find winning non-equivalent risk: rows counted in both-pass where ok True but twoq_native mismatch?
    out = {
        "checkpoint_counts": {
            "base_raw_lines": len(b_ck_raw), "base_dedup": len(b_ck), "base_statuses": dict(collections.Counter(r["status"] for r in b_ck.values())),
            "pipe_raw_lines": len(p_ck_raw), "pipe_dedup": len(p_ck), "pipe_statuses": dict(collections.Counter(r["status"] for r in p_ck.values())),
            "bq_raw_lines": len(q_ck_raw), "bq_dedup": len(q_ck), "bq_statuses": dict(collections.Counter(r["status"] for r in q_ck.values())),
            "b_rows_flattened": len(b_rows), "p_rows_flattened_non_timeout": len([r for r in p_rows if not r.get("failed_task")]),
        },
        "flat_vs_ckpt_check": flat_match,
        "quality": quality,
        "ref_quality_diffs": [
            {"m": m, "ours_n_ok": quality[m]["n_ok_val"], "ref_n_ok": summary_ref["quality"][m]["n_equiv_pass"],
             "ours_mean": quality[m]["mean_twoq_on_ok"], "ref_mean": summary_ref["quality"][m]["mean_twoq_native_on_ok"]}
            for m in BASE_METHODS + PIPE_METHODS
            if quality[m]["n_ok_val"] != summary_ref["quality"][m]["n_equiv_pass"]
            or abs((quality[m]["mean_twoq_on_ok"] or 0) - (summary_ref["quality"][m]["mean_twoq_native_on_ok"] or 0)) > 1e-9
        ],
        "comparison_mismatches_vs_summary": mismatches,
        "both_pass": comparisons_bp,
        "itt_selected": comparisons_itt,
        "seed_budget": {"baselines": base_seed_audit, "pipelines": pipe_seed_audit},
        "bq_selection": bq_check,
    }
    with open(os.path.join(OUT_DIR, "hybrid_stats_recomputed.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("mismatches vs summary count:", len(mismatches))
    print("quality ref diffs:", out["ref_quality_diffs"])
    print("flat_vs_ckpt:", flat_match)
    print("base seed audit:", json.dumps({k: {kk: v[kk] for kk in ('mean_seeds_run','rows_lt5','min_seeds_run')} for k,v in base_seed_audit.items()}))
    for m in PIPE_METHODS:
        print(m, "lt5 row frac:", pipe_seed_audit[m]["rows_with_any_non5seed_branch_lt5"], "/", pipe_seed_audit[m]["n_rows_ok"],
              "cand dist:", pipe_seed_audit[m]["branch_candidates_dist"])
    print("bq_check:", bq_check)
    for pm, bm in [("H_full_orchestra_no_bq", "Qiskit_L3"), ("H_full_orchestra_no_bq", "pytket_FPO"), ("H_full_orchestra_no_bq", "tzap_O3"), ("H_bqskit_topo", "Qiskit_L3")]:
        print(pm, "vs", bm, comparisons_bp[pm][bm])


if __name__ == "__main__":
    main()
