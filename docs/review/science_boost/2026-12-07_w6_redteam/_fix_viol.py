"""W6 red-team: the PLANNED FIX ('every gap gate commutes with ALL L pattern gates')
is STILL INSUFFICIENT.

L=5, gaps g=(0,0,1,1,0): gate A in gap 3, gate B in gap 4, both on a FRESH ANCILLA
untouched by the pattern, so BOTH commute with ALL 5 pattern gates (strengthened
hypothesis holds).  A=h(anc), B=x(anc) do NOT commute with each other.

  H' = 1 + min(3,2) + min(4,1) = 1 + 2 + 1 = 4
  B: right = 1 swap (cross s_5); left = 4
  A: right = 2 swaps (cross s_4, s_5) but MUST pass B  -> blocked
     left  = 3 swaps (cross s_3, s_2, s_1)
  => min total 4 swaps, depth 5 > H' = 4.  VIOLATION.
"""
import json
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, "src")
from optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
    _commutes,
    legal_actions,
    search_landscape_horizons_compact,
)

LIB = Path("data/v13/e43_quartz_rule_import/generation_a/rule_library.json")
lib = json.load(open(LIB))
R = [r for r in lib["rules"] if "source" in r]


def mk(n, q):
    return StateGate(name=n, qubits=tuple(q))


def C(p, q):
    try:
        return _commutes(p, q) is not None
    except Exception:
        return False


def reachable(listing):
    start = tuple(listing)
    seen = {start: 0}
    q = deque([start])
    while q:
        s = q.popleft()
        for i in range(len(s) - 1):
            if C(s[i], s[i + 1]):
                t = s[:i] + (s[i + 1], s[i]) + s[i + 2:]
                if t not in seen:
                    seen[t] = seen[s] + 1
                    q.append(t)
    return seen


L = 5
GAPS = [0, 0, 1, 1, 0]
Hp = 1 + sum(g * min(i + 1, L - (i + 1)) for i, g in enumerate(GAPS))
print("L=%d gaps=%s  H' = %d" % (L, GAPS, Hp))

out = []
for r in R:
    ops = r["source"]["operations"]
    if len(ops) != L:
        continue
    pat = [mk(o["name"], o["qubits"]) for o in ops]
    used = {q for p in pat for q in p.qubits}
    anc = max(used) + 1
    A, B = mk("h", (anc,)), mk("x", (anc,))
    if not all(C(A, p) and C(B, p) for p in pat):
        continue
    if C(A, B):
        continue
    listing = tuple([pat[0], pat[1], pat[2], A, pat[3], B, pat[4]])
    seen = reachable(listing)
    pt = tuple(pat)
    contig = [s for s in seen if any(s[i : i + L] == pt for i in range(len(s) - L + 1))]
    mind = min((seen[s] for s in contig), default=None)
    depth = (1 + mind) if mind is not None else None
    out.append(
        dict(
            rule_id=r["rule_id"],
            cost_delta=r["cost_delta"],
            anc=anc,
            listing=[[g.name, list(g.qubits)] for g in listing],
            pattern=[[p.name, list(p.qubits)] for p in pat],
            H_prime=Hp,
            reachable=len(seen),
            min_swaps=mind,
            depth=depth,
            violates=depth is None or depth > Hp,
        )
    )

print("admissible L=5 rules:", len(out))
viol = [x for x in out if x["violates"]]
print("VIOLATIONS of the 'commute with ALL L' bound:", len(viol), "/", len(out))
fin = [x for x in viol if x["depth"] is not None]
print("  finite depth > H':", len(fin), " depth = infinity:", len(viol) - len(fin))
for x in sorted(fin, key=lambda z: (z["depth"], z["rule_id"]))[:8]:
    print("   depth=", x["depth"], "H'=", x["H_prime"], "swaps=", x["min_swaps"], x["rule_id"][:46])
json.dump(out[:300], open("docs/review/science_boost/2026-12-07_w6_redteam/_fix_violation.json", "w"), indent=1)

if fin:
    best = sorted(fin, key=lambda z: (z["cost_delta"], z["depth"], z["rule_id"]))[0]
    print()
    print("=== ENGINE CHECK on a violating instance ===")
    print("rule:", best["rule_id"], " cost_delta:", best["cost_delta"])
    print("listing:", best["listing"])
    print("depth(closure) =", best["depth"], " H' =", best["H_prime"])
    st = LandscapeState(
        num_qubits=max(q for _, qs in best["listing"] for q in qs) + 1,
        gates=tuple(mk(n, q) for n, q in best["listing"]),
    )
    print("state cost:", st.cost)
    res = search_landscape_horizons_compact(st, LIB, horizons=[Hp, Hp + 1, Hp + 2, Hp + 3], rule_scope="full")
    for h, cert in res.items():
        print(
            "  h=", h, cert.get("status"), "depth=", cert.get("escape_depth"),
            "best=", cert.get("best_cost"), "base=", cert.get("baseline_cost"),
            cert.get("resource_status"), cert.get("exactness_status"),
        )
    json.dump(best, open("docs/review/science_boost/2026-12-07_w6_redteam/_fix_violation_best.json", "w"), indent=1)
print("done")
