import json
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, "src")
from optimisation.certified_landscape import StateGate, _commutes  # noqa: E402

d = json.load(open("docs/review/science_boost/2026-12-07_w6_redteam/_fix_insufficient.json"))
x = d[0]
listing = [StateGate(n, tuple(q)) for n, q in x["listing"]]
pat = [listing[0], listing[2], listing[4], listing[5], listing[6]]
a, b = listing[1], listing[3]
print("pattern:", [(g.name, g.qubits) for g in pat])
print("a =", a.name, a.qubits, " b =", b.name, b.qubits)
print("a commutes with all pattern gates:", all(_commutes(a, p) for p in pat))
print("b commutes with all pattern gates:", all(_commutes(b, p) for p in pat))
print("a commutes with b:", _commutes(a, b) is not None)
print()


def C(p, q):
    return _commutes(p, q) is not None


start = tuple(listing)
seen = {start: (0, None)}
q = deque([start])
while q:
    s = q.popleft()
    for i in range(len(s) - 1):
        if C(s[i], s[i + 1]):
            t = s[:i] + (s[i + 1], s[i]) + s[i + 2:]
            if t not in seen:
                seen[t] = (seen[s][0] + 1, (s, i))
                q.append(t)
pt = tuple(pat)
contig = {s: v[0] for s, v in seen.items() if any(s[i : i + 5] == pt for i in range(len(s) - 4))}
print("reachable:", len(seen), " contiguous states:", len(contig), " min dist:", min(contig.values()))
for s, dist in sorted(contig.items(), key=lambda kv: kv[1]):
    print("  d=%d" % dist, [(g.name, g.qubits) for g in s])
# reconstruct shortest path
target = min(contig, key=lambda s: contig[s])
path = []
cur = target
while seen[cur][1] is not None:
    prev, i = seen[cur][1]
    path.append((i, cur))
    cur = prev
path.reverse()
print("SHORTEST PATH:")
print("  start", [(g.name, g.qubits) for g in start])
for i, st in path:
    print("   swap@%d ->" % i, [(g.name, g.qubits) for g in st])
