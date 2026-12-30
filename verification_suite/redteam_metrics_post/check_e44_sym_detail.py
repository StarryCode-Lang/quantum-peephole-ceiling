"""Resolve exact PatternRule signatures for e44-symmetric r4 denominator/numerator."""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"

from src.engine import load_quartz_rules, load_discovered_rules
from src.engine.rules import pattern_rule_from_quartz


def prule_sig(r):
    return (
        int(r.num_qubits),
        tuple((op.name, tuple(op.qubits), None if op.angle is None else (float(op.angle) if isinstance(op.angle, (int, float)) else str(op.angle))) for op in r.lhs),
        tuple((op.name, tuple(op.qubits), None if op.angle is None else (float(op.angle) if isinstance(op.angle, (int, float)) else str(op.angle))) for op in r.rhs),
        tuple(sorted((str(k), str(v)) for k, v in (r.parameter_binding or {}).items())),
    )


def prule_sig_no_binding(r):
    nq, l, rr = prule_sig(r)[:3]
    return (nq, l, rr)


def main():
    qlib = json.loads((ROOT / "data/rules/quartz_rule_library.json").read_text(encoding="utf-8"))["rules"]
    q_only = [r for r in qlib if r.get("rule_family") == "quartz_v1"]
    e44_raw = [
        r for r in q_only
        if int(r["source"]["num_qubits"]) <= 2 and len(r["source"]["operations"]) <= 4 and len(r["target"]["operations"]) <= 6
    ]
    prules_e44 = [pattern_rule_from_quartz(r) for r in e44_raw]
    print("e44 raw count:", len(e44_raw), "non-none PatternRule:", sum(1 for r in prules_e44 if r is not None))
    s_full = set(prule_sig(r) for r in prules_e44 if r is not None)
    s_nob = set(prule_sig_no_binding(r) for r in prules_e44 if r is not None)
    print("distinct e44 PatternRule sigs (with binding):", len(s_full), "without binding:", len(s_nob))

    # Inspect duplicate no-binding pairs
    from collections import defaultdict
    by_nob = defaultdict(list)
    for i, r in enumerate(prules_e44):
        if r is not None:
            by_nob[prule_sig_no_binding(r)].append(i)
    dups = {str(k): v for k, v in by_nob.items() if len(v) > 1}
    print("num no-binding duplicate buckets:", len(dups))
    dup_examples = []
    for k, idxs in list(by_nob.items()):
        if len(idxs) > 1:
            r0, r1 = e44_raw[idxs[0]], e44_raw[idxs[1]]
            dup_examples.append({"ids": [r0.get("id"), r1.get("id")], "pb0": r0.get("parameter_binding"), "pb1": r1.get("parameter_binding"), "src0": r0["source"]["operations"], "src1": r1["source"]["operations"]})
    print("dup examples (first 2):", json.dumps(dup_examples[:2])[:1500])

    # Discovered PatternRule sigs with e44 numeric bounds
    disc_pr = load_discovered_rules(ROOT / "data/discovered_rules/verified_rules.json")
    disc_e44_pr = [r for r in disc_pr if r.num_qubits <= 2 and len(r.lhs) <= 4 and len(r.rhs) <= 6]
    sd_full = set(prule_sig(r) for r in disc_e44_pr)
    sd_nob = set(prule_sig_no_binding(r) for r in disc_e44_pr)
    overlap_nob = len(sd_nob & s_nob)
    q_loaded_full_pr = load_quartz_rules("full")
    sq_nob = set(prule_sig_no_binding(r) for r in q_loaded_full_pr)
    sd_all_nob = set(prule_sig_no_binding(r) for r in disc_pr)
    overlap_disc_with_full_quartz_nob = len(sd_all_nob & sq_nob)

    out = {
        "quartz_e44_rule_count": len(e44_raw),
        "quartz_e44_loaded_pattern_rule_count": sum(1 for r in prules_e44 if r is not None),
        "quartz_e44_distinct_template_sigs_with_binding": len(s_full),
        "quartz_e44_distinct_template_sigs_no_binding": len(s_nob),
        "quartz_e44_duplicate_examples": dup_examples[:5],
        "disc_e44_count": len(disc_e44_pr),
        "disc_e44_distinct_sigs_no_binding": len(sd_nob),
        "overlap_disc_e44_with_quartz_e44_no_binding": overlap_nob,
        "overlap_all_4800_disc_with_full_1462_quartz_no_binding": overlap_disc_with_full_quartz_nob,
        "e44_sym_r4_union_no_binding_over_148_or_149": (len(sd_nob - s_nob) + len(s_nob)) / len(s_nob),
        "e44_sym_r4_149_denom_union": (len(sd_nob | s_nob)) / 149.0,
        "e44_sym_r4_149_denom_149_plus_disc": (149 + len(disc_e44_pr)) / 149.0,
    }
    (OUT_DIR / "e44_sym_detail.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
