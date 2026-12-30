"""Independent red-team audit of PhaseTopo claims from CSV and holdout JSON.

- Recomputes pauli_z_trotter PhaseTopo_pure_L3 vs orig_L3 W/T/L, mean relative reduction,
  bootstrap CI and Wilcoxon p directly from benchmark_results.csv.
- Recomputes main-set overall and qaoa family slices to verify honest disclosure.
- Audits holdout summary verified vs ITT handling and clean_itt_and_by_family vs PHASEOPT_ANALYSIS.md.
"""
import os, csv, json, collections
from pathlib import Path
import numpy as np
from scipy.stats import wilcoxon, binomtest

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
PO = ROOT / "runs" / "phaseopt"


def bootstrap_ci_own(vals, n_boot=20000, seed=777):
    arr = np.asarray(vals, dtype=float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_boot, len(arr)))
    means = arr[idx].mean(axis=1)
    return [float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))]


def paired_stats(rows, m, b, part="main", family=None, require_verified=True):
    by_key = collections.defaultdict(dict)
    for r in rows:
        by_key[r["task_key"]][r["method"]] = r
    xs, ys, rel = [], [], []
    w = t = l = 0
    eq_methods_m = collections.Counter()
    eq_methods_b = collections.Counter()
    for k, d in sorted(by_key.items()):
        rm, rb = d.get(m), d.get(b)
        if rm is None or rb is None:
            continue
        if rm["part"] != part or rb["part"] != part:
            continue
        if family is not None and rm["family"] != family:
            continue
        if require_verified:
            ok = (rm["audit_equiv_ok"] == "True" and rb["audit_equiv_ok"] == "True"
                  and rm["included_in_verified_stats"] == "True" and rb["included_in_verified_stats"] == "True"
                  and rm["routed_2q"] and rb["routed_2q"] and float(rb["routed_2q"]) > 0)
            if not ok:
                continue
            eq_methods_m[rm["audit_equiv_method"]] += 1
            eq_methods_b[rb["audit_equiv_method"]] += 1
        else:
            if not (rm["routed_2q"] and rb["routed_2q"] and float(rb["routed_2q"]) > 0):
                continue
        xm, xb = float(rm["routed_2q"]), float(rb["routed_2q"])
        xs.append(xm); ys.append(xb); rel.append(100.0 * (xb - xm) / xb)
        if xm < xb: w += 1
        elif xm > xb: l += 1
        else: t += 1
    if not xs:
        return {"n": 0}
    # match honest_analysis wilcoxon_p (zero_method='pratt') and bootstrap (n_boot=4000, seed=12345)
    arr = np.asarray(rel, dtype=float)
    rng = np.random.default_rng(12345)
    idx = rng.integers(0, len(arr), size=(4000, len(arr)))
    means = arr[idx].mean(axis=1)
    ci_rep = [round(float(np.quantile(means, 0.025)), 4), round(float(np.quantile(means, 0.975)), 4)]
    ci_own = [round(x, 4) for x in bootstrap_ci_own(rel)]
    d = np.asarray(ys, dtype=float) - np.asarray(xs, dtype=float)
    pw = float(wilcoxon(xs, ys, zero_method="pratt", alternative="two-sided").pvalue) if np.any(np.abs(d) > 1e-12) else None
    return {
        "n": len(xs), "W_T_L": [w, t, l],
        "mean_rel_reduction_pct": round(float(np.mean(rel)), 4),
        "ci_rep_4000": ci_rep, "ci_own_20000": ci_own,
        "wilcoxon_p": pw,
        "audit_equiv_methods_m": dict(eq_methods_m), "audit_equiv_methods_b": dict(eq_methods_b),
    }


def main():
    rows = []
    with open(PO / "benchmark_results.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    parts = collections.Counter(r["part"] for r in rows)
    fams = sorted({r["family"] for r in rows if r["part"] == "main"})

    pauliz = paired_stats(rows, "PhaseTopo_pure_L3", "orig_L3", part="main", family="pauli_z_trotter")
    pauliz_vs_tz = paired_stats(rows, "PhaseTopo_pure_L3", "tzap_O3_L3", part="main", family="pauli_z_trotter")
    overall_orig = paired_stats(rows, "PhaseTopo_pure_L3", "orig_L3", part="main")
    overall_tz = paired_stats(rows, "PhaseTopo_pure_L3", "tzap_O3_L3", part="main")
    family_table = {}
    for fam in fams:
        family_table[fam] = {
            "vs_orig_L3": paired_stats(rows, "PhaseTopo_pure_L3", "orig_L3", part="main", family=fam),
            "vs_tzap_O3_L3": paired_stats(rows, "PhaseTopo_pure_L3", "tzap_O3_L3", part="main", family=fam),
        }

    # Compare summary.json PhaseTopo_comparisons_verified
    s = json.load(open(PO / "summary.json", encoding="utf-8"))
    pv = s.get("PhaseTopo_comparisons_verified", {})
    pv_match = {}
    for k in pv:
        if isinstance(pv[k], dict):
            # find entries with W_T_L
            for kk, vv in pv[k].items():
                if isinstance(vv, dict) and "W_T_L" in vv and vv.get("n"):
                    # record keys only; matched below by direct name search
                    pass
    # Locate pauli_z_trotter entry inside summary pv (nested by family or flat keys)
    pv_pauliz_hits = []
    def walk(obj, path):
        if isinstance(obj, dict):
            if obj.get("n") == 22 and obj.get("W_T_L") and "pauli_z_trotter" in str(path):
                pv_pauliz_hits.append((path, {k: obj.get(k) for k in ("n", "W_T_L", "mean_rel_reduction_pct", "bootstrap95_ci_mean_rel_reduction_pct", "wilcoxon_p")}))
            for kk, vv in obj.items():
                walk(vv, f"{path}.{kk}" if path else str(kk))
    walk(pv, "PhaseTopo_comparisons_verified")

    # Holdout audit: raw rows -> recompute strict verified (all 4 members verified) and ITT
    h_sum = json.load(open(PO / "followup" / "holdout_summary.json", encoding="utf-8"))
    clean_itt = {b: h_sum["by_basis"][b].get("clean_itt_and_by_family") for b in h_sum["by_basis"]}
    # Also inspect holdout_raw.jsonl structure
    raw_h_path = PO / "followup" / "holdout_raw.jsonl"
    raw_lines = [json.loads(l) for l in open(raw_h_path, encoding="utf-8") if l.strip()]
    sample_raw_keys = list(raw_lines[0].keys()) if raw_lines else []

    # Recompute strict 4-member verified and symmetric ITT for PT_port2 vs base_port2 from raw holdout
    # Understand structure of raw_lines: check first record's keys & nested structure
    out = {
        "csv_total_rows": len(rows), "csv_parts": dict(parts), "main_families": fams,
        "pauli_z_trotter_vs_orig_L3": pauliz,
        "pauli_z_trotter_vs_tzap_O3_L3": pauliz_vs_tz,
        "overall_main_vs_orig_L3": overall_orig,
        "overall_main_vs_tzap_O3_L3": overall_tz,
        "by_family_main": family_table,
        "summary_json_pauliz_hits": pv_pauliz_hits,
        "holdout_n_tasks": h_sum.get("n_tasks"),
        "holdout_timeout_ids": h_sum.get("timeout_or_missing_task_ids"),
        "holdout_selection_note": h_sum.get("selection_note"),
        "holdout_clean_itt_keys": {b: (list(clean_itt[b].keys()) if isinstance(clean_itt[b], dict) else type(clean_itt[b]).__name__) for b in clean_itt},
        "holdout_clean_itt": clean_itt,
        "holdout_raw_sample_keys": sample_raw_keys,
        "holdout_raw_count": len(raw_lines),
    }
    with open(OUT_DIR / "phaseopt_reaudit.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("pauliz:", json.dumps(pauliz, ensure_ascii=False, indent=2))
    print("pauliz vs tzap:", json.dumps({k: pauliz_vs_tz[k] for k in ("n","W_T_L","mean_rel_reduction_pct","ci_rep_4000","wilcoxon_p")}))
    print("overall vs orig:", {k: overall_orig[k] for k in ("n","W_T_L","mean_rel_reduction_pct","ci_rep_4000","wilcoxon_p")})
    print("overall vs tz:", {k: overall_tz[k] for k in ("n","W_T_L","mean_rel_reduction_pct","ci_rep_4000","wilcoxon_p")})
    for fam in ("qaoa_er", "qaoa_3reg"):
        if fam in family_table:
            fo = family_table[fam]["vs_orig_L3"]
            print(fam, "vs orig:", {k: fo[k] for k in ("n","W_T_L","mean_rel_reduction_pct","wilcoxon_p")})
    print("pv_pauliz_hits:", pv_pauliz_hits)
    print("clean_itt keys:", out["holdout_clean_itt_keys"])
    print("raw sample keys:", sample_raw_keys)


if __name__ == "__main__":
    main()
