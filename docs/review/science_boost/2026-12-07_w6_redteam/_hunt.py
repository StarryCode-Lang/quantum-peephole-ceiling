"""W6 red-team: hunt a LEGITIMATE T-10' counterexample (marked pattern IS a quartz_v1 rule word).

Trap criterion: gap gate g sits in an interior gap, commutes with both flanking pattern
gates s_k, s_{k+1} (so T-10' hypothesis holds), but commutes with NEITHER s_1 NOR s_L,
so it can never leave the span -> pattern can never become contiguous -> depth = infinity.
"""
import json
import sys

sys.path.insert(0, "src")
from optimisation.certified_landscape import _commutes, StateGate  # noqa: E402

LIB = "data/v13/e43_quartz_rule_import/generation_a/rule_library.json"
d = json.load(open(LIB))
R = [r for r in d["rules"] if "source" in r]

SINGLE = ["h", "x", "y", "z", "s", "t"]
TWO = ["cx", "cz"]


def mk(name, q):
    return StateGate(name=name, qubits=tuple(q))


def C(a, b):
    try:
        return _commutes(a, b) is not None
    except Exception:
        return False


found = []
for r in R:
    for side in ("source", "target"):
        ops = r[side]["operations"]
        L = len(ops)
        if L < 4:
            continue
        n = max(max(o["qubits"]) for o in ops) + 1
        pat = [mk(o["name"], o["qubits"]) for o in ops]
        # interior gaps only: gap between pat[k] and pat[k+1], with 1 <= k <= L-3
        for k in range(1, L - 2):
            cands = [(nm, (a,)) for nm in SINGLE for a in range(n + 1)]
            cands += [(nm, (a, b)) for nm in TWO for a in range(n + 1) for b in range(n + 1) if a != b]
            for name, q in cands:
                g = mk(name, q)
                if not (C(g, pat[k]) and C(g, pat[k + 1])):
                    continue
                if C(g, pat[0]) or C(g, pat[-1]):
                    continue
                found.append(
                    dict(
                        rule_id=r["rule_id"],
                        side=side,
                        L=L,
                        gap_index_0based=k,
                        gap_index_1based=k + 1,
                        gate=name,
                        qubits=list(q),
                        pattern=[[o["name"], o["qubits"]] for o in ops],
                        cost_delta=r["cost_delta"],
                        src_n=r["source_gate_count"],
                        tgt_n=r["target_gate_count"],
                        reversible=r["reversible"],
                    )
                )

print("TRAPPED CANDIDATES:", len(found))
uniq = {}
for f in found:
    key = (f["rule_id"], f["side"], f["gap_index_0based"], f["gate"], tuple(f["qubits"]))
    uniq.setdefault(key, f)
print("UNIQUE:", len(uniq))
rows = list(uniq.values())
# prefer cheap/short patterns and cost-reducing rules
rows.sort(key=lambda f: (f["L"], f["cost_delta"], f["rule_id"]))
for f in rows[:30]:
    print(
        f["L"], "gap1b=", f["gap_index_1based"], f["gate"], f["qubits"],
        "cost_delta=", f["cost_delta"], f["src_n"], "->", f["tgt_n"],
        f["rule_id"][:60], f["side"],
    )
json.dump(rows, open("docs/review/science_boost/2026-12-07_w6_redteam/_trap_candidates.json", "w"), indent=1)
print("wrote _trap_candidates.json")
