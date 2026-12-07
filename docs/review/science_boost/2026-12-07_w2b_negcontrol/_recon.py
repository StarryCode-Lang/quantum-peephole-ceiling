"""W2b recon (not a deliverable): enumerate outer-blocked filler placements."""
from __future__ import annotations
import importlib.util, sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from src.optimisation.certified_landscape import StateGate, _commutes  # noqa: E402

spec = importlib.util.spec_from_file_location("e110", ROOT / "scripts" / "e110_gap_sum_probe.py")
e110 = importlib.util.module_from_spec(spec); spec.loader.exec_module(e110)
rules = {r["rule_id"]: r for r in e110.load_rules()}
FILLERS = ("h", "x", "rz"); ANG = 0.37
rows = []
for rid, rule in sorted(rules.items()):
    ops = e110.source_ops(rule); L = len(ops)
    cand = sorted({q for g in ops for q in g[1]})
    for k in range(1, L):
        lg, rg = ops[k - 1], ops[k]
        for name in FILLERS:
            ang = ANG if name == "rz" else None
            for q in cand:
                f = StateGate(name, (q,), ang)
                if _commutes(f, StateGate(*lg)) is None or _commutes(f, StateGate(*rg)) is None:
                    continue
                lb = [j for j in range(1, k) if _commutes(f, StateGate(*ops[j - 1])) is None]
                rb = [j for j in range(k + 2, L + 1) if _commutes(f, StateGate(*ops[j - 1])) is None]
                if not lb and not rb:
                    continue
                rows.append({"rule_id": rid, "L": L, "gap1": k, "filler": name + "(" + str(q) + ")",
                             "lb": ";".join(map(str, lb)), "rb": ";".join(map(str, rb)),
                             "verdict": "BOTH" if lb and rb else "ONE"})
print("blocked placements:", len(rows))
print("by L:", dict(Counter(r["L"] for r in rows)))
print("by verdict:", dict(Counter(r["verdict"] for r in rows)))
print("rules affected by L:", {L: len({r["rule_id"] for r in rows if r["L"] == L}) for L in (3, 4, 5)})
print("gap1 dist L=3:", dict(Counter(r["gap1"] for r in rows if r["L"] == 3)))
print("gap1 dist L=5:", dict(Counter(r["gap1"] for r in rows if r["L"] == 5)))
print("gap1 dist L=4:", dict(Counter(r["gap1"] for r in rows if r["L"] == 4)))
