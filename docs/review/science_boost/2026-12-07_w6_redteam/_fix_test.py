"""W6 red-team: is the PLANNED FIX ('every gap gate commutes with ALL L pattern gates')
actually sufficient for depth <= H' = 1 + sum_k g_k min(k, L-k)?

Construction: gap-1 gate a and gap-2 gate b both live on a FRESH ANCILLA that no pattern
gate touches, so BOTH commute with ALL L pattern gates (the strengthened hypothesis holds).
But a = h(anc) and b = x(anc) do NOT commute with each other.  Then:
  a can only exit left (1 swap)  -- exiting right would require crossing b
  b can only exit right (3 swaps) -- exiting left would require crossing a
  => 4 swaps, depth 5, while H' = 1 + 1*min(1,4) + 1*min(2,3) = 4.  VIOLATION.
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


def C(a, b):
    try:
        return _commutes(a, b) is not None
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


results = []
for r in R:
    ops = r["source"]["operations"]
    if len(ops) != 5:
        continue
    pat = [mk(o["name"], o["qubits"]) for o in ops]
    used = {q for p in pat for q in p.qubits}
    anc = max(used) + 1
    a = mk("h", (anc,))
    b = mk("x", (anc,))
    if not all(C(a, p) and C(b, p) for p in pat):
        continue
    if C(a, b):
        continue
    listing = tuple([pat[0], a, pat[1], b, pat[2], pat[3], pat[4]])
    gaps = [1, 1, 0, 0]
    L = 5
    Hp = 1 + sum(g * min(i + 1, L - (i + 1)) for i, g in enumerate(gaps))
    seen = reachable(listing)
    pt = tuple(pat)
    contig = [s for s in seen if any(s[i : i + 5] == pt for i in range(len(s) - 4))]
    mind = min((seen[s] for s in contig), default=None)
    results.append(
        dict(
            rule_id=r["rule_id"],
            cost_delta=r["cost_delta"],
            listing=[[g.name, list(g.qubits)] for g in listing],
            anc=anc,
            H_prime=Hp,
            reachable=len(seen),
            n_contiguous=len(contig),
            min_swaps_to_contiguous=mind,
            depth_if_rule=(1 + mind) if mind is not None else None,
            violates=(mind is None) or (1 + mind > Hp),
        )
    )
    if len(results) >= 400:
        break

print("L=5 rules scanned, admissible constructions:", len(results))
viol = [x for x in results if x["violates"]]
print("VIOLATIONS OF THE STRENGTHENED ('commute with ALL L') BOUND:", len(viol))
finite = [x for x in viol if x["min_swaps_to_contiguous"] is not None]
print("  of which finite depth > H':", len(finite))
print("  of which depth = infinity:", len(viol) - len(finite))
for x in sorted(viol, key=lambda z: (z["H_prime"], z["rule_id"]))[:10]:
    print(
        "  H'=", x["H_prime"], "min_swaps=", x["min_swaps_to_contiguous"],
        "depth=", x["depth_if_rule"], "reach=", x["reachable"], x["rule_id"][:50],
    )
json.dump(results[:200], open("docs/review/science_boost/2026-12-07_w6_redteam/_fix_insufficient.json", "w"), indent=1)
print("wrote _fix_insufficient.json")
