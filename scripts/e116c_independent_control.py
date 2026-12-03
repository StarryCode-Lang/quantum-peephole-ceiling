"""E116c: near-miss negative control on an instance space disjoint from R_L4_121 (red-team C7).

Runs the pre-registered mutation control (incl. pair-root redraw) on L=3 rules with gap
vectors (0,2),(2,0),(0,1),(1,0) -- none of which appear in F1_L3, F2_L4, F3_L5 or any
refutation family.  Rule set (L=3) is disjoint from R_L4_121 (L=4).  Reported separately;
the original gate denominator is untouched.
"""
from __future__ import annotations
import csv, hashlib, importlib.util, json, sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory"
VECTORS = ((0, 2), (2, 0), (0, 1), (1, 0))

spec = importlib.util.spec_from_file_location("e116", ROOT / "scripts" / "e116_witness_completion.py")
e116 = importlib.util.module_from_spec(spec); spec.loader.exec_module(e116)
rules = {r["rule_id"]: r for r in e116.e110.load_rules()}
l3 = sorted(rid for rid, r in rules.items() if len(e116.source_ops(r)) == 3)

jobs = []
for i, rid in enumerate(l3):
    for gaps in VECTORS:
        jobs.append({"family": "C7_L3_disjoint", "rule_id": rid, "ordinal": len(jobs),
                     "gaps": gaps, "H_prime": 1 + e116.corrected_exchanges(gaps)})

def init(rs): e116._WORKER["rules"] = rs

with ProcessPoolExecutor(max_workers=3, initializer=init, initargs=(rules,)) as pool:
    rows = list(pool.map(e116._run_neg, jobs, chunksize=1))

fields = ["family","rule_id","ordinal","L","gaps","H_prime","mutation","pair_rejected",
          "redraws","horizon","status","depth","exact","escape","closing_rule","verdict","expanded_states"]
with (OUT / "negative_control_independent.csv").open("w", encoding="utf-8", newline="") as h:
    w = csv.DictWriter(h, fieldnames=fields, lineterminator="\n"); w.writeheader()
    for r in rows: w.writerow({k: r.get(k, "") for k in fields})

scored = [r for r in rows if r["verdict"] in ("CONTROL_CLEAN","CONTROL_LEAK")]
clean = [r for r in scored if r["verdict"] == "CONTROL_CLEAN"]
res = {
    "instance_space": "L=3 rules x gaps (0,2),(2,0),(0,1),(1,0)",
    "disjoint_from": ["R_L4_121 (rule set)", "F1_L3 (gap vectors)", "F2_L4", "F3_L5"],
    "attempted": len(rows), "scored": len(scored), "clean": len(clean),
    "clean_rate": round(len(clean)/len(scored), 6) if scored else None,
    "leaks": [r["rule_id"] for r in scored if r["verdict"] == "CONTROL_LEAK"],
    "no_valid_mutation": sum(1 for r in rows if r["verdict"] == "NO_VALID_MUTATION"),
    "truncated": sum(1 for r in rows if r["verdict"] == "TRUNCATED"),
    "pair_redraw_rejections": sum(int(r["pair_rejected"]) for r in rows),
    "expanded_states": sum(int(r["expanded_states"]) for r in rows),
}
s = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
s["negative_control_independent"] = res
s["compute"]["breakdown"]["negative_control_independent"] = res["expanded_states"]
s["compute"]["expanded_states"] += res["expanded_states"]
s["compute"]["shortfall"] = 6_000_000 - s["compute"]["expanded_states"]
with (OUT / "summary.json").open("w", encoding="utf-8", newline="") as h:
    h.write(json.dumps(s, indent=2, sort_keys=True) + "\n")
files = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(OUT.glob("*"))
         if f.is_file() and f.name != "MANIFEST.json"}
with (OUT / "MANIFEST.json").open("w", encoding="utf-8", newline="") as h:
    h.write(json.dumps({"experiment": "E116", "files": files, "inputs": s["inputs"]},
                       indent=2, sort_keys=True) + "\n")
print(json.dumps(res, indent=2, sort_keys=True))
