"""Independently recompute PhaseTopo holdout strict-verified and symmetric ITT from holdout_raw.jsonl."""
import json, collections
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
FUP = ROOT / "runs" / "phaseopt" / "followup"


def main():
    rows = [json.loads(l) for l in open(FUP / "holdout_raw.jsonl", encoding="utf-8") if l.strip()]
    methods = sorted({r["method"] for r in rows})
    bases = sorted({r["basis_name"] for r in rows})
    # group by (basis, task_id, method) -> list of (seed, routed_2q, included_verified, equiv_logical_ok, equiv_routed_sv_ok)
    g = collections.defaultdict(list)
    for r in rows:
        g[(r["basis_name"], r["task_id"], r["method"])].append(r)

    out = {"methods": methods, "bases": bases, "by_basis": {}, "method_row_equiv_summary": {}}
    for m in methods:
        rs = [r for r in rows if r["method"] == m]
        out["method_row_equiv_summary"][m] = {
            "n_rows": len(rs),
            "n_tasks": len({r["task_id"] for r in rs}),
            "included_verified_true_rows": sum(1 for r in rs if r.get("included_verified") is True),
            "included_verified_values": sorted({str(r.get("included_verified")) for r in rs}),
            "equiv_logical_ok_values": dict(collections.Counter(str(r.get("equiv_logical_ok")) for r in rs)),
            "equiv_logical_methods": dict(collections.Counter(str(r.get("equiv_logical_method"))[:50] for r in rs)),
        }

    for b in bases:
        tids = sorted({r["task_id"] for r in rows if r["basis_name"] == b})
        res = {}
        for t in tids:
            # check per-method mean5 over seeds: require all seeds present? Inspect seed counts
            pass
        # Inspect seed count per (task, method)
        seed_counts = collections.Counter(len(g[(b, t, m)]) for t in tids for m in methods if (b, t, m) in g)
        out.setdefault("seed_count_dist", {})[b] = {str(k): v for k, v in seed_counts.items()}

        def m_mean5(t, m, verified_only=True):
            rs = g.get((b, t, m), [])
            if verified_only and any(not r.get("included_verified") for r in rs):
                return None
            if not rs:
                return None
            vals = [r["routed_2q"] for r in rs if r.get("routed_2q") is not None]
            if len(vals) != len(rs) or len(vals) == 0:
                return None
            return float(np.mean(vals))

        strict_n, strict_w, strict_t, strict_l, strict_rel = 0, 0, 0, 0, []
        for t in tids:
            vals4 = [m_mean5(t, m, True) for m in ("PT_pure", "tzap_PT", "orig", "tzap")]
            if any(v is None for v in vals4):
                continue
            a = min(vals4[0], vals4[1])
            c = min(vals4[2], vals4[3])
            if c <= 0:
                continue
            strict_n += 1
            if a < c: strict_w += 1
            elif a > c: strict_l += 1
            else: strict_t += 1
            strict_rel.append(100.0 * (c - a) / c)

        # Symmetric ITT: fallback to orig reference or 0% tie (check clean_itt formula)
        # Compute fallback-to-orig score: if candidate portfolio unavailable/unverified, impute its score as orig's score -> 0% gain
        itt_n, itt_w, itt_t, itt_l, itt_rel = 0, 0, 0, 0, []
        orig_map = {t: m_mean5(t, "orig", False) for t in tids}
        for t in tids:
            # strict availability for each portfolio: both members verified -> min(mean5); else fallback to common orig verified? Use 0% change tie on unverified
            o = orig_map[t]
            vals_pt = [m_mean5(t, m, True) for m in ("PT_pure", "tzap_PT")]
            vals_b = [m_mean5(t, m, True) for m in ("orig", "tzap")]
            if o is None or o <= 0:
                continue
            # Symmetric fallback to orig reference mean5 score -> 0% relative gain when portfolio member unverified
            a = min([v for v in vals_pt if v is not None], default=None)
            c = min([v for v in vals_b if v is not None], default=None)
            # Use clean_itt logic: symmetric fallback to common orig reference
            # check PHASEOPT_ANALYSIS.md description: 'ITT 采用对称回退到共同 orig 参考口径'
            a_fb = a if a is not None else o
            c_fb = c if c is not None else o
            itt_n += 1
            rel = 100.0 * (c_fb - a_fb) / c_fb
            itt_rel.append(rel)
            if a_fb < c_fb - 1e-9: itt_w += 1
            elif a_fb > c_fb + 1e-9: itt_l += 1
            else: itt_t += 1

        res["PT_port2_vs_base_port2_strict4_verified_mean5"] = {
            "n": strict_n, "W_T_L": [strict_w, strict_t, strict_l],
            "mean_rel_reduction_pct": round(float(np.mean(strict_rel)), 3) if strict_rel else None,
        }
        res["PT_port2_vs_base_port2_itt_fallback_to_orig_mean5"] = {
            "n": itt_n, "W_T_L": [itt_w, itt_t, itt_l],
            "mean_rel_reduction_pct": round(float(np.mean(itt_rel)), 3) if itt_rel else None,
        }
        out["by_basis"][b] = res
    with open(OUT_DIR / "phaseopt_holdout_raw_recomputed.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2)[:5000])


if __name__ == "__main__":
    main()
