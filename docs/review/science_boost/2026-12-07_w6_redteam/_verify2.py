"""W6 red-team: (a) enumerate the 3 reachable arrangements of the legit counterexample,
(b) confirm the rule DOES fire (cost reduction) once the pattern is contiguous,
(c) confirm the strengthened 'commute with all L' condition excludes it,
(d) confirm engine cost == gate count."""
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
)

LIB = Path("data/v13/e43_quartz_rule_import/generation_a/rule_library.json")
d = json.load(open("docs/review/science_boost/2026-12-07_w6_redteam/_legit_counterexample.json"))
listing = [StateGate(n, tuple(q)) for n, q in d["listing"]]
pat = [StateGate(n, tuple(q)) for n, q in d["pattern"]]
nq = d["num_qubits"]


def C(a, b):
    try:
        return _commutes(a, b) is not None
    except Exception:
        return False


seen = {tuple(listing): 0}
q = deque([tuple(listing)])
while q:
    s = q.popleft()
    for i in range(len(s) - 1):
        if C(s[i], s[i + 1]):
            t = s[:i] + (s[i + 1], s[i]) + s[i + 2:]
            if t not in seen:
                seen[t] = seen[s] + 1
                q.append(t)
print("REACHABLE ARRANGEMENTS (%d):" % len(seen))
for s, dist in sorted(seen.items(), key=lambda kv: kv[1]):
    print("  d=%d" % dist, [(x.name, x.qubits) for x in s])
print()
print("gap gate h(1) positions reachable:", sorted({i for s in seen for i, x in enumerate(s) if x == StateGate("h", (1,))}))
print()
print("--- hypothesis check (T-10' as stated: commutes with s_k, s_{k+1}) ---")
g = StateGate("h", (1,))
for j, p in enumerate(pat, 1):
    print("  h(1) vs s_%d = %s%s : commutes=%s" % (j, p.name, p.qubits, C(g, p)))
print("  T-10' hypothesis (s_2,s_3) holds:", C(g, pat[1]) and C(g, pat[2]))
print("  strengthened 'all L' holds:", all(C(g, p) for p in pat))
print()
print("--- does the rule fire when contiguous? ---")
st4 = LandscapeState(num_qubits=nq, gates=tuple(pat))
print("  contiguous pattern state cost:", st4.cost)
acts = legal_actions(st4, LIB, "full")
neg = [a for a in acts if a.cost_delta < 0]
print("  legal actions:", len(acts), " cost-reducing:", len(neg))
for a in neg[:5]:
    print("   ", a.rule_id, "loc=", a.location, "delta=", a.cost_delta)
print()
st5 = LandscapeState(num_qubits=nq, gates=tuple(listing))
print("--- counterexample listing ---")
print("  cost:", st5.cost, " (gate count:", len(listing), ")")
acts5 = legal_actions(st5, LIB, "full")
print("  legal actions:", len(acts5), " cost-reducing:", len([a for a in acts5 if a.cost_delta < 0]))
print("  cost-neutral exchange actions:", len([a for a in acts5 if a.cost_delta == 0]))
