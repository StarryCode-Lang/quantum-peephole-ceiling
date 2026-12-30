"""Transparency sensitivity report for the 10x scorecard (never modifies metrics_spec.json or verify_claims.py).

Writes:
  verification_suite/results/scorecard_sensitivity.json
  verification_suite/results/parametric_rules_summary.json
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verification_suite.verify_claims import compute_scorecard


def gmean(vals):
    vals = [v for v in vals if v is not None and v > 0]
    if len(vals) != 6:
        return None
    return math.exp(sum(math.log(v) for v in vals) / 6.0)


def main():
    card = compute_scorecard()
    disc = json.loads((ROOT / "data/discovered_rules/verified_rules.json").read_text(encoding="utf-8"))
    disc_rules = disc["rules"] if isinstance(disc, dict) else disc
    quartz = json.loads((ROOT / "data/rules/quartz_rule_library.json").read_text(encoding="utf-8"))
    q_rules = quartz["rules"] if isinstance(quartz, dict) else quartz

    def side_info(r, side):
        """Return (gate_count, num_qubits) for quartz (dict source/target) or discovered (lhs/rhs)."""
        key_map = {"lhs": ("lhs", "source"), "rhs": ("rhs", "target")}[side]
        for k in key_map:
            if k in r:
                v = r[k]
                if isinstance(v, dict):
                    gc = v.get("gate_count", len(v.get("operations", [])))
                    nq = v.get("num_qubits", 99)
                    return int(gc), int(nq)
                if isinstance(v, list):
                    return len(v), int(r.get("num_qubits", 99))
        return 999, 99

    q_v1 = [r for r in q_rules if r.get("rule_family") == "quartz_v1"]
    q_nonempty = [r for r in q_v1 if side_info(r, "lhs")[0] > 0]
    q_e44 = [r for r in q_nonempty if side_info(r, "lhs")[1] <= 2 and side_info(r, "lhs")[0] <= 4 and side_info(r, "rhs")[0] <= 6]
    disc_e44 = [r for r in disc_rules if side_info(r, "lhs")[1] <= 2 and side_info(r, "lhs")[0] <= 4 and side_info(r, "rhs")[0] <= 6]

    active_usable = 1462 + len(disc_rules)
    r4_off = card["ratios"]["r4"]
    r4_vs_1474 = active_usable / 1474.0
    r4_vs_1462 = active_usable / 1462.0
    r4_e44_sym_num = len(q_e44) + len(disc_e44)
    r4_e44_sym = r4_e44_sym_num / 149.0

    win = card["details"]["r2_r3"]
    w20 = json.loads((ROOT / "verification_suite/results/window_hard_w20.json").read_text(encoding="utf-8"))

    r_base = dict(card["ratios"])

    def scenario(name, **overrides):
        r = dict(r_base)
        r.update(overrides)
        return {
            "name": name,
            "ratios": r,
            "G": gmean(list(r.values())),
            "n_axes_ge_10": sum(1 for v in r.values() if v is not None and v >= 10.0),
        }

    scenarios = [
        scenario("pre_registered_official (metrics_spec.json + verify_claims.py unchanged)"),
        scenario("r4 symmetric full-vs-full denominator 1474 (Quartz total library)", r4=r4_vs_1474),
        scenario("r4 vs 1462 loaded Quartz denominator", r4=r4_vs_1462),
        scenario(f"r4 strict e44-scope-matched symmetric ({len(q_e44)} Quartz-e44 + {len(disc_e44)} disc-e44 vs 149)", r4=r4_e44_sym),
        scenario("non-saturated w20 sensitivity r2=2.31x, r3=2.63x + r4 vs 1474", r2=w20["r2_ratio_full_budget"], r3=w20["r3_ratio_vs_tzap_fullB"], r4=r4_vs_1474),
        scenario("non-saturated w20 r2/r3 + official r4 (upper sensitivity)", r2=w20["r2_ratio_full_budget"], r3=w20["r3_ratio_vs_tzap_fullB"]),
    ]

    out = {
        "note": "Sensitivity disclosure only. Pre-registered official scorecard is computed unchanged by verification_suite/verify_claims.py from metrics_spec.json; nothing here overrides official axes or claims pre-registered pass on altered denominators.",
        "official_scorecard_summary": {
            "ratios": card["ratios"],
            "composite_geometric_mean": card["composite_geometric_mean"],
            "axes_at_least_10x_count": card["axes_at_least_10x_count"],
            "theory_gate_passed": card["theory_gate"].get("passed"),
            "integrity_gate_passed": card["integrity_gate"].get("passed"),
            "composite_10x_pass": card["composite_10x_pass"],
        },
        "r4_scope_breakdown": {
            "quartz_json_total_entries": len(q_rules),
            "quartz_v1_family_rules": len(q_v1),
            "quartz_non_v1_family_entries_in_json": len(q_rules) - len(q_v1),
            "quartz_v1_nonempty_engine_loaded_rules": len(q_nonempty),
            "quartz_e44_scope_nonempty_count": len(q_e44),
            "discovered_total": len(disc_rules),
            "discovered_e44_scope_count": len(disc_e44),
            "pre_default_e44_rules": 149,
            "r4_official_numerator_over_149": r4_off,
            "r4_over_full_quartz_1474": r4_vs_1474,
            "r4_over_loaded_quartz_1462": r4_vs_1462,
            "r4_strict_e44_symmetric_numerator": r4_e44_sym_num,
            "r4_strict_e44_symmetric": r4_e44_sym,
        },
        "window_sensitivity_w20": w20,
        "scenarios": scenarios,
    }
    (ROOT / "verification_suite/results/scorecard_sensitivity.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Archive compact parametric rules evidence
    pr_dir = ROOT / "runs/param_rules_eval"
    pr_summary = json.loads((pr_dir / "summary.json").read_text(encoding="utf-8")) if (pr_dir / "summary.json").exists() else {}
    trig = json.loads((pr_dir / "trigger_eval.json").read_text(encoding="utf-8"))
    sbench = json.loads((pr_dir / "search_benchmark_summary.json").read_text(encoding="utf-8"))
    parch = {
        "note": "Parametric rewrite rules generalized from fixed-angle mined rules and proved by discrete Fourier Laurent-polynomial grid method with corrected unitary CNOT simulator; audited with Qiskit Operator on 31 angle vectors per rule.",
        "file": "data/discovered_rules/parametric_rules.json",
        "count": len(json.loads((ROOT / "data/discovered_rules/parametric_rules.json").read_text(encoding="utf-8"))["rules"]),
        "param_rules_summary": pr_summary,
        "trigger_rate_comparison_500_windows": trig,
        "search_benchmark_protocol": sbench["protocol"],
        "search_benchmark_tzap_o3": sbench["tzap_o3"],
        "search_benchmark_arms_summary": {
            k: {sk: sv for sk, sv in v.items() if isinstance(sv, dict)} for k, v in sbench["arms"].items()
        },
        "search_pairwise_wtl": sbench["pairwise_wtl"],
        "full_report": "runs/param_rules_eval/PARAM_RULES_REPORT.md",
    }
    (ROOT / "verification_suite/results/parametric_rules_summary.json").write_text(json.dumps(parch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("Official G:", card["composite_geometric_mean"])
    print("r4 scope breakdown:", json.dumps(out["r4_scope_breakdown"], indent=2))
    for s in scenarios:
        print(f"{s['name']}: G={s['G']:.4f}, n>=10x={s['n_axes_ge_10']}")


if __name__ == "__main__":
    main()
