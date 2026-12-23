"""NB-4 / E135 (round 32, W1 theory): finite-depth re-check at H'+1 for the
13 TRUNCATED rows that the round-31 recertification certified as
BOTH_BLOCKED bound violations at horizon H' (state_budget 1,000,000).

Round-31 report said the 13 violations have depth = infinity, but the run only
covered horizons H'-1 and H' (the extra offset was -1).  Here each row is
re-run at horizons H' and H'+1 with the same construction (w1_engine_certify),
state_budget 1,000,000, time_budget_seconds=None.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "docs/review/science_boost/2026-12-15_w1_theory"))

import w1_engine_certify as W  # noqa: E402

BUDGET = 1000000
OUT = HERE


def main() -> int:
    rules = W.select_rules()
    src = ROOT / "docs/review/science_boost/2026-12-15_w1_theory/truncated_recertification.csv"
    rows = [r for r in csv.DictReader(src.open(encoding="utf-8"))
            if r["bound_violated"] == "1"]
    print(f"[e135] violations to re-check: {len(rows)}", flush=True)
    out = []
    t0 = time.time()
    for i, row in enumerate(rows):
        fname, fq = row["filler"].rstrip(")").split("(")
        rec = W.certify(rules, row["rule_id"], int(row["gap_k"]), fname, int(fq),
                        row["site"], BUDGET, (1,))
        rec["r30_instance_id"] = row["r30_instance_id"]
        rec["r30_predicted_class"] = row["r30_predicted_class"]
        # explicit H'+1 columns
        hp1 = rec["H_prime"] + 1
        rec["at_Hp_status"] = rec["engine_h_status"]
        rec["at_Hp_depth"] = rec["engine_h_depth"]
        rec["at_Hp_resource"] = rec["engine_h_resource"]
        rec["at_Hp1_status"] = rec.get(f"engine_h{hp1}_status", "")
        rec["at_Hp1_depth"] = rec.get(f"engine_h{hp1}_depth", "")
        rec["at_Hp1_resource"] = rec.get(f"engine_h{hp1}_resource", "")
        rec["finite_escape_at_Hp1"] = int(rec["at_Hp1_depth"] not in ("", None))
        out.append(rec)
        print(f"[e135 {i+1}/{len(rows)}] {row['r30_instance_id']} {row['rule_id'][:32]} "
              f"H'={rec['H_prime']} H'+1 -> {rec['at_Hp1_status']}/{rec['at_Hp1_depth']}/"
              f"{rec['at_Hp1_resource']} finite={rec['finite_escape_at_Hp1']} "
              f"t={time.time()-t0:.1f}s", flush=True)

    fields = list(out[0].keys()) if out else []
    with (OUT / "truncated_hplus1_recheck.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in out:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})
    summary = {
        "rows": len(out),
        "state_budget": BUDGET,
        "finite_escape_at_Hp1": sum(r["finite_escape_at_Hp1"] for r in out),
        "still_no_escape_at_Hp1": sum(1 - r["finite_escape_at_Hp1"] for r in out),
        "Hp1_complete": sum(1 for r in out if r["at_Hp1_resource"] == "COMPLETE"),
        "Hp1_truncated": sum(1 for r in out if r["at_Hp1_resource"] != "COMPLETE"),
        "depth_gt_H_prime_at_Hp1": sum(
            1 for r in out if r["at_Hp1_depth"] not in ("", None)
            and int(r["at_Hp1_depth"]) > int(r["H_prime"])),
        "note": ("round-31 truncated_recertification.csv ran horizons H'-1 and H' only; "
                 "its 'depth = infinity' label was an inference, not a search result"),
    }
    (OUT / "truncated_hplus1_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
