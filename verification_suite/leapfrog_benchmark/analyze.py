"""Pre-registered statistical analysis for leapfrog benchmark.

Implements ITT symmetric imputation with L3_b5, circuit-clustered inference,
Holm-Bonferroni family correction across the 7 pre-registered baselines,
BCa/percentile cluster bootstrap CIs, Wilcoxon, exact sign test, rank-biserial,
and the pre-registered hard integrity and budget compliance gates.
"""

from __future__ import annotations

import json
import math
import os
import sys
from collections import defaultdict
from typing import Any

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.benchmarks.stats import holm_bonferroni
from src.hybrid_opt.stats import compare_paired_clusters, rank_biserial

PRIMARY_TOPOS = ("line", "ibm_ecr")
PRIMARY_FAMILY = [
    "L3_b5",
    "L3_B",
    "tzap_L3_B",
    "FPO_L3_B",
    "FPO_push_L3_B",
    "L3_multilayout_B",
    "LegacyPortfolio_B",
]
BUDGET_ARMS = [m for m in PRIMARY_FAMILY if m != "L3_b5"] + ["H_leapfrog"]


def bc_bootstrap_ci(deltas: np.ndarray, B: int = 10000, seed: int = 20270101) -> dict:
    x = np.asarray(deltas, dtype=float)
    n = len(x)
    if n == 0:
        return {}
    rng = np.random.default_rng(seed)
    obs = float(x.mean())
    boots = np.empty(B, dtype=float)
    chunk = 1000
    pos = 0
    while pos < B:
        b = min(chunk, B - pos)
        idx = rng.integers(0, n, size=(b, n))
        boots[pos : pos + b] = x[idx].mean(axis=1)
        pos += b
    # BCa acceleration via leave-one-out jackknife
    tot = float(x.sum())
    jack = (tot - x) / (n - 1) if n > 1 else np.array([obs])
    jm = float(jack.mean())
    num = float(np.sum((jm - jack) ** 3))
    den = 6.0 * (float(np.sum((jm - jack) ** 2)) ** 1.5)
    a = num / den if den > 1e-30 else 0.0
    from scipy.stats import norm

    prop = float(np.clip(np.mean(boots < obs), 1.0 / (2 * B), 1.0 - 1.0 / (2 * B)))
    z0 = float(norm.ppf(prop))

    def adj(al):
        za = float(norm.ppf(al))
        return float(
            np.clip(norm.cdf(z0 + (z0 + za) / (1 - a * (z0 + za))), 1e-6, 1 - 1e-6)
        )

    lo_p, hi_p = np.percentile(boots, [2.5, 97.5])
    lo_b, hi_b = np.percentile(boots, [100 * adj(0.025), 100 * adj(0.975)])
    return {
        "observed": obs,
        "pct_low": float(lo_p),
        "pct_high": float(hi_p),
        "bca_low": float(lo_b),
        "bca_high": float(hi_b),
        "B": int(B),
        "n": int(n),
    }


def load_records(run_dir: str, prefer_audited_ckpt: bool = True) -> list[dict]:
    pa = os.path.join(run_dir, "ckpt_audited.jsonl")
    p = (
        pa
        if (prefer_audited_ckpt and os.path.exists(pa))
        else os.path.join(run_dir, "ckpt.jsonl")
    )
    rows = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    # If re-audit updated only subset, audit fields present only where audited; dedupe keeping last
    last = {}
    for r in rows:
        last[r["key"]] = r
    return list(last.values())


def rec_map_methods(records):
    return {r["method"] for r in records}


def build_matrix(records: list[dict], panel: list[dict], B: float) -> dict:
    # Map (id, topo, method) -> record; analyze only circuits present in the supplied records
    # (supports partial smoke runs as well as full-panel runs).
    rec_map = {(r["id"], r["topo"], r["method"]): r for r in records}
    present_cids = {r["id"] for r in records}
    panel_sub = [c for c in panel if c["id"] in present_cids] or panel[:0]
    unit_ids = sorted(
        {
            (c["id"], t)
            for c in panel_sub
            for t in PRIMARY_TOPOS
            if (c["id"], t, "L3_b5") in rec_map
            or any((c["id"], t, m) in rec_map for m in rec_map_methods(records))
        }
    )
    l3b5_map = {u: rec_map.get((u[0], u[1], "L3_b5")) for u in unit_ids}

    def usable_value(r) -> tuple[int | None, bool]:
        if r is None or not r.get("completed"):
            return None, False
        rea = r.get("reaudit")
        if rea is not None:
            ok_eq = bool(rea.get("reaudit_pass"))
        else:
            ok_eq = bool(r.get("ok"))
        st_ok = bool(r.get("structural_ok", True))
        twoq = r.get("twoq_native")
        if not (ok_eq and st_ok and twoq is not None):
            return None, False
        # Pre-registered ITT rule: budget-matched arms exceeding B by >10% are imputed (L3_b5 is fixed-seed NA).
        mname = r.get("method")
        if mname in BUDGET_ARMS:
            ow = r.get("opt_wall_s")
            if ow is None or float(ow) > 1.10 * B:
                return None, False
        return int(twoq), True

    methods = list(PRIMARY_FAMILY) + ["H_leapfrog", "BQSKit_standalone_opt1"]
    present_methods = sorted({r["method"] for r in records})
    methods = [
        m for m in methods if m in present_methods or m == "L3_b5" or m == "H_leapfrog"
    ]

    # ITT imputation uses L3_b5 verified value when available; if L3_b5 itself failed, use median of verified L3_B or max logical? Track missing L3_b5 explicitly
    itt_vals: dict[str, dict[tuple, float]] = {m: {} for m in methods}
    raw_vals: dict[str, dict[tuple, float]] = {m: {} for m in methods}
    reasons_missing: dict[str, dict[str, int]] = {m: defaultdict(int) for m in methods}
    l3b5_fail_units = []

    for u in unit_ids:
        r_l3 = l3b5_map[u]
        l3_val, l3_ok = usable_value(r_l3)
        if not l3_ok:
            l3b5_fail_units.append(u)
        for m in methods:
            r = rec_map.get((u[0], u[1], m))
            v, ok = usable_value(r)
            if ok:
                itt_vals[m][u] = float(v)
                raw_vals[m][u] = float(v)
            else:
                status = (r or {}).get("status", "missing_job")
                reasons_missing[m][str(status)[:60]] += 1
                # Symmetric fallback: L3_b5 verified value; if L3_b5 failed use min verified external among L3_B/tzap_L3_B else 0 imputation flagged
                if l3_ok:
                    itt_vals[m][u] = float(l3_val)
                else:
                    fb = [
                        usable_value(rec_map.get((u[0], u[1], mm)))[0]
                        for mm in ("L3_B", "tzap_L3_B")
                    ]
                    fb = [x for x in fb if x is not None]
                    if fb:
                        itt_vals[m][u] = float(min(fb))
                    else:
                        # Non-zero structural fallback (never impute 0 native 2q gates for a non-trivial circuit):
                        # use L3_b5's structural twoq_native (or median of L3_B structural twoq) identically for all arms
                        # on this unit so paired deltas remain identical while absolute means are not depressed.
                        r_l3_struct = (r_l3 or {}).get("twoq_native")
                        struct_pool = [
                            rec_map.get((u[0], u[1], mm), {}).get("twoq_native")
                            for mm in ("L3_b5", "L3_B", "tzap_L3_B", "FPO_L3_B")
                        ]
                        struct_pool = [float(x) for x in struct_pool if x is not None]
                        itt_vals[m][u] = (
                            float(r_l3_struct)
                            if r_l3_struct is not None
                            else (float(np.median(struct_pool)) if struct_pool else 2.0 * float(next((c.get("logical_cx", 10) for c in panel_sub if c["id"] == u[0]), 10)))
                        )

    def cluster_mean_map(d: dict[tuple, float], pair_filter=None) -> dict[str, float]:
        per_c = defaultdict(list)
        for (cid, topo), v in d.items():
            if pair_filter is not None and (cid, topo) not in pair_filter:
                continue
            per_c[cid].append(float(v))
        return {cid: sum(vs) / len(vs) for cid, vs in per_c.items()}

    comparisons_itt = {}
    comparisons_verified = {}
    p_wilcox = {}
    families_order = []
    for base in PRIMARY_FAMILY:
        if base not in methods:
            continue
        # Cluster-level mean 2q values for H_leapfrog and baseline on same circuits
        ours_u = itt_vals["H_leapfrog"]
        base_u = itt_vals[base]
        c_ours = cluster_mean_map(ours_u)
        c_base = cluster_mean_map(base_u)
        cluster_dict = {
            k: {"H_leapfrog": c_ours[k], base: c_base[k]} for k in sorted(c_ours)
        }
        stats_d = compare_paired_clusters(
            cluster_dict, "H_leapfrog", base, n_boot=10000
        )
        delta = np.array([c_base[k] - c_ours[k] for k in sorted(c_ours)])
        ci = bc_bootstrap_ci(delta)
        stats_d["bootstrap_bca_and_pct"] = ci
        stats_d["wilcoxon_p_two_sided"] = stats_d.get("wilcoxon_p_two_sided", 1.0)
        stats_d["test_unit"] = "circuit_mean_over_topologies"
        comparisons_itt[base] = stats_d
        p_wilcox[base] = float(stats_d.get("wilcoxon_p_two_sided", 1.0))
        families_order.append(base)

        # Verified-only subset on units where BOTH pass verification (circuits with >=1 complete pair)
        complete_units = {
            u
            for u in unit_ids
            if usable_value(rec_map.get((u[0], u[1], "H_leapfrog")))[1]
            and usable_value(rec_map.get((u[0], u[1], base)))[1]
        }
        co_v = cluster_mean_map(ours_u, complete_units)
        cb_v = cluster_mean_map(base_u, complete_units)
        if co_v:
            v_dict = {k: {"H_leapfrog": co_v[k], base: cb_v[k]} for k in sorted(co_v)}
            sv = compare_paired_clusters(v_dict, "H_leapfrog", base, n_boot=10000)
            sv["test_unit"] = "circuit_mean_over_fully_verified_topologies"
            comparisons_verified[base] = sv

    holm = (
        holm_bonferroni([p_wilcox[b] for b in families_order], alpha=0.05)
        if families_order
        else {"adjusted_pvalues": [], "reject": []}
    )
    for i, b in enumerate(families_order):
        comparisons_itt[b]["holm_adjusted_wilcoxon_p"] = holm["adjusted_pvalues"][i]
        comparisons_itt[b]["holm_reject_alpha_0_05"] = holm["reject"][i]

    # Budget compliance gate: median opt_wall_s in [0.5*B, 1.15*B] for budget-matched arms on jobs that completed without hard kill
    budget_compliance = {}
    for m in BUDGET_ARMS:
        ws = [
            r.get("opt_wall_s")
            for r in records
            if r["method"] == m
            and r.get("opt_wall_s") is not None
            and r.get("status") != "hard_process_kill_timeout"
        ]
        n_hard_kill = sum(
            1
            for r in records
            if r["method"] == m and r.get("status") == "hard_process_kill_timeout"
        )
        if ws:
            med = float(np.median(ws))
            budget_compliance[m] = {
                "n_jobs_with_wall": len(ws),
                "median_opt_wall_s": med,
                "mean_opt_wall_s": float(np.mean(ws)),
                "p90_opt_wall_s": float(np.percentile(ws, 90)),
                "in_band_0_5B_to_1_15B": bool(0.5 * B <= med <= 1.15 * B),
                "hard_killed_jobs": n_hard_kill,
            }

    # Hard integrity gates summary
    claimed_ok = [r for r in records if r.get("ok")]
    audited = [r for r in records if r.get("reaudit") is not None]
    audit_pass_all = sum(
        1
        for r in audited
        if r["reaudit"]["reaudit_pass"]
        and r["reaudit"]["twoq_recomputed"] == r.get("twoq_native")
    )
    hard_gates = {
        "n_claimed_ok_rows": len(claimed_ok),
        "n_independently_reaudited_rows": len(audited),
        "n_reaudit_pass_rows": audit_pass_all,
        "reaudit_pass_rate_among_reaudited": (audit_pass_all / len(audited))
        if audited
        else None,
        "l3b5_failed_units_count": len(l3b5_fail_units),
        "l3b5_failed_units": l3b5_fail_units,
    }

    # Check prereg pass criteria (vs tzap_L3_B, vs at least one FPO baseline, vs LegacyPortfolio_B >= 0)
    crit = {}
    if "tzap_L3_B" in comparisons_itt:
        ct = comparisons_itt["tzap_L3_B"]
        crit["tzap_holm_sig_and_bca_pos"] = bool(
            ct["holm_reject_alpha_0_05"] and ct["bootstrap_bca_and_pct"]["bca_low"] > 0
        )
    for fpo_name in ("FPO_L3_B", "FPO_push_L3_B"):
        if fpo_name in comparisons_itt:
            cf = comparisons_itt[fpo_name]
            crit[f"{fpo_name}_holm_sig_and_bca_pos"] = bool(
                cf["holm_reject_alpha_0_05"]
                and cf["bootstrap_bca_and_pct"]["bca_low"] > 0
            )
    crit["any_fpo_sig"] = bool(
        crit.get("FPO_L3_B_holm_sig_and_bca_pos")
        or crit.get("FPO_push_L3_B_holm_sig_and_bca_pos")
    )
    if "LegacyPortfolio_B" in comparisons_itt:
        crit["legacy_mean_reduction_nonnegative"] = bool(
            comparisons_itt["LegacyPortfolio_B"]["mean_reduction"] >= 0
        )

    # Per-topology descriptive summary (raw verified & ITT means)
    per_topo = {}
    for topo in PRIMARY_TOPOS:
        u_sub = {(c, t) for (c, t) in unit_ids if t == topo}
        per_topo[topo] = {}
        for m in methods:
            if m not in itt_vals:
                continue
            vals = [itt_vals[m][u] for u in u_sub if u in itt_vals[m]]
            per_topo[topo][m] = {
                "mean_twoq_itt": float(np.mean(vals)) if vals else None,
                "n": len(vals),
            }

    # Descriptive per-topology ITT Wilcoxon exploratory (labeled post-hoc/exploratory, Holm separately)
    return {
        "B": B,
        "n_circuit_clusters": len({u[0] for u in unit_ids}),
        "n_units": len(unit_ids),
        "methods_analyzed": methods,
        "itt_unit_level_summary_descriptive": {
            m: {
                "mean_twoq": float(np.mean(list(itt_vals[m].values()))),
                "W_T_L_vs_H_leapfrog": [
                    sum(
                        1
                        for u in unit_ids
                        if itt_vals[m][u] > itt_vals["H_leapfrog"][u]
                        and itt_vals["H_leapfrog"][u] < itt_vals[m][u]
                    ),
                    sum(
                        1
                        for u in unit_ids
                        if itt_vals[m][u] == itt_vals["H_leapfrog"][u]
                    ),
                    sum(
                        1
                        for u in unit_ids
                        if itt_vals[m][u] < itt_vals["H_leapfrog"][u]
                    ),
                ],
            }
            for m in methods
            if m in itt_vals
        },
        "comparisons_itt_cluster_level": comparisons_itt,
        "comparisons_verified_only_secondary": comparisons_verified,
        "per_topology_means_itt": per_topo,
        "missing_and_failure_statuses_by_method": {
            m: dict(v) for m, v in reasons_missing.items()
        },
        "budget_compliance_gate": budget_compliance,
        "all_budget_arms_in_band": all(
            v["in_band_0_5B_to_1_15B"] for v in budget_compliance.values()
        ),
        "hard_integrity_gates": hard_gates,
        "prereg_capability_criteria_results": crit,
    }


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "conf_v1"
    panel_p = sys.argv[2] if len(sys.argv) > 2 else "data/panels/leapfrog_confirm_v1.json"
    B = float(sys.argv[3]) if len(sys.argv) > 3 else 12.0
    from . import resolve_run_dir
    run_dir = resolve_run_dir(tag)
    panel = json.load(open(panel_p, encoding="utf-8"))
    key = "circuits" if "circuits" in panel else "holdout"
    records = load_records(run_dir)
    out = build_matrix(records, panel[key], B)
    out_name = "analysis_summary.json"
    target = os.path.join(run_dir, out_name)
    if os.path.exists(target) and run_dir.startswith(os.path.join(ROOT, "verification_suite", "results")):
        target = os.path.join(run_dir, "analysis_summary_recheck.json")
    with open(target, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    print("=== ITT cluster-level comparisons (H_leapfrog vs baseline) ===")
    for b, s in out["comparisons_itt_cluster_level"].items():
        ci = s["bootstrap_bca_and_pct"]
        print(
            f"vs {b:22s}: mean_red={s['mean_reduction']:7.3f} ({s['mean_rel_reduction_pct']:+6.2f}%) W/T/L(cl)={s['W']}/{s['T']}/{s['L']} "
            f"BCa95=[{ci['bca_low']:.3f},{ci['bca_high']:.3f}] wil_p={s.get('wilcoxon_p_two_sided', 1):.4g} holm_p={s.get('holm_adjusted_wilcoxon_p', 1):.4g} rej={s.get('holm_reject_alpha_0_05')}"
        )
    print("Budget compliance in band?", out["all_budget_arms_in_band"])
    for m, bc in out["budget_compliance_gate"].items():
        print(
            f"  {m:22s}: median={bc['median_opt_wall_s']:.2f}s mean={bc['mean_opt_wall_s']:.2f}s p90={bc['p90_opt_wall_s']:.2f}s hard_kills={bc['hard_killed_jobs']} ok={bc['in_band_0_5B_to_1_15B']}"
        )
    print("Hard gates:", out["hard_integrity_gates"])
    print("Prereg criteria:", out["prereg_capability_criteria_results"])


if __name__ == "__main__":
    main()
