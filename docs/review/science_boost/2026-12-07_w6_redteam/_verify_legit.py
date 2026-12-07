"""W6 red-team: pick + verify a LEGITIMATE T-10' counterexample end-to-end.

Selection: L=4 pattern that IS a quartz_v1 rule word, cost_delta<0 (real escape if
contiguous), ONE gap gate in the interior gap, gap gate a single-qubit gate that
commutes with s_k,s_{k+1} but with neither s_1 nor s_L (=> trapped, depth = infinity).
Then run the frozen engine to confirm no escape at h = H'..H'+3.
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
    search_landscape_horizons_compact,
)

LIB = Path("data/v13/e43_quartz_rule_import/generation_a/rule_library.json")
cands = json.load(open("docs/review/science_boost/2026-12-07_w6_redteam/_trap_candidates.json"))

sel = [
    c
    for c in cands
    if c["L"] == 4
    and c["side"] == "source"
    and c["cost_delta"] < 0
    and len(c["qubits"]) == 1
    and c["gap_index_1based"] == 2
]
print("L=4 / source / cost_delta<0 / 1-qubit gap gate / gap k=2 :", len(sel))
by_rule = {}
for c in sel:
    by_rule.setdefault(c["rule_id"], c)
print("distinct rules:", len(by_rule))


def mk(name, q):
    return StateGate(name=name, qubits=tuple(q))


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


best = None
for rid, c in sorted(by_rule.items()):
    pat = [mk(o[0], o[1]) for o in c["pattern"]]
    g = mk(c["gate"], c["qubits"])
    k = c["gap_index_0based"]
    listing = tuple(pat[: k + 1] + [g] + pat[k + 1 :])
    nq = max(max(x.qubits) for x in listing) + 1
    seen = reachable(listing)
    pt = tuple(pat)
    contig = [s for s in seen if any(s[i : i + 4] == pt for i in range(len(s) - 3))]
    if contig:
        continue
    gaps = [0, 1, 0]
    Hp = 1 + sum(gg * min(i + 1, 4 - (i + 1)) for i, gg in enumerate(gaps))
    if best is None or nq < best[0]:
        best = (nq, rid, c, listing, len(seen), Hp)
    print(
        "OK", rid[:52], "gapgate=", c["gate"], c["qubits"], "nq=", nq,
        "reach=", len(seen), "contig=", len(contig), "H'=", Hp,
    )
    if len(by_rule) > 12 and best and best[0] <= 3:
        break

print()
print("=== SELECTED ===")
nq, rid, c, listing, nreach, Hp = best
print("rule_id:", rid)
print("pattern:", c["pattern"])
print("gap gate:", c["gate"], c["qubits"], " cost_delta:", c["cost_delta"])
print("listing:", [(x.name, x.qubits) for x in listing])
print("reachable arrangements:", nreach, " H' =", Hp)
state = LandscapeState(num_qubits=nq, gates=tuple(listing))
print("state cost:", state.cost)
res = search_landscape_horizons_compact(
    state, LIB, horizons=[Hp, Hp + 1, Hp + 2, Hp + 3], rule_scope="full"
)
for h, cert in res.items():
    print(
        "h=", h,
        "status=", cert.get("status"),
        "depth=", cert.get("escape_depth"),
        "best_cost=", cert.get("best_cost"),
        "baseline=", cert.get("baseline_cost"),
        "resource=", cert.get("resource_status"),
        "exactness=", cert.get("exactness_status"),
    )
json.dump(
    dict(
        rule_id=rid,
        pattern=c["pattern"],
        gap_gate=[c["gate"], c["qubits"]],
        cost_delta=c["cost_delta"],
        listing=[[x.name, list(x.qubits)] for x in listing],
        num_qubits=nq,
        reachable_arrangements=nreach,
        H_prime=Hp,
        engine={h: {k2: v2 for k2, v2 in cert.items() if k2 not in ("state_hashes", "witnesses")} for h, cert in res.items()},
    ),
    open("docs/review/science_boost/2026-12-07_w6_redteam/_legit_counterexample.json", "w"),
    indent=1,
)
print("wrote _legit_counterexample.json")
