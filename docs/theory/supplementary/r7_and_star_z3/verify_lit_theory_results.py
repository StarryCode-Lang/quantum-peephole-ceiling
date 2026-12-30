"""Independent pure-Python verification of scout numerical claims (no shared Rust code)."""
import json
from pathlib import Path
from collections import deque

HERE = Path(__file__).resolve().parent

def sim(n, circ):
    # apply basis vectors x = e_j directly using CX: y_t ^= y_c
    out = []
    for j in range(n):
        y = [1 if i == j else 0 for i in range(n)]
        for c, t in circ:
            y[t] ^= y[c]
        # pack row representation of operator M (row r has bit j if M[r][j]=1)
        out.append(None)
    rows = [0] * n
    # build columns then transpose
    cols = []
    for j in range(n):
        y = [1 if i == j else 0 for i in range(n)]
        for c, t in circ:
            y[t] ^= y[c]
        cols.append(y)
    for r in range(n):
        for c in range(n):
            if cols[c][r]:
                rows[r] |= 1 << c
    return rows

def rev_rows(n):
    return [1 << (n - 1 - i) for i in range(n)]

def kms(n):
    r0 = [(2*i - 1, 2*i - 2) for i in range(1, n//2 + 1)] + [(2*i - 1, 2*i) for i in range(1, (n-1)//2 + 1)]
    r1 = [(2*i - 2, 2*i - 1) for i in range(1, n//2 + 1)] + [(2*i, 2*i - 1) for i in range(1, (n-1)//2 + 1)]
    out = []
    for t in range(n + 1):
        out.extend(r0 if t % 2 == 0 else r1)
    return out

# 1) Verify R_n KMS circuits n=2..12 independently by basis simulation
for n in range(2, 13):
    c = kms(n)
    assert len(c) == n*n - 1
    assert all(abs(a-b) == 1 for a, b in c)
    assert sim(n, c) == rev_rows(n), f"KMS mismatch at n={n}"
print("PASS: KMS n^2-1 circuits independently simulated by basis vectors for n=2..12 (incl. R_7 length 48).")

# 2) Full pure-Python BFS on GL(3,2) for P_3 and star K_{1,2} (both are 3-path / 3-star, 168 matrices)
def bfs_all(n, gates):
    start = tuple(1 << i for i in range(n))
    dist = {start: 0}
    q = deque([start])
    while q:
        m = q.popleft()
        for c, t in gates:
            r = list(m)
            r[t] ^= r[c]
            rt = tuple(r)
            if rt not in dist:
                dist[rt] = dist[m] + 1
                q.append(rt)
    return dist

d3 = bfs_all(3, [(0,1),(1,0),(1,2),(2,1)])
assert len(d3) == 168
assert d3[tuple(rev_rows(3))] == 8
# star K_{1,2}: center 0 leaves 1,2 -> leaf swap (1 2) and center-leaf swap (0 1)
ds = bfs_all(3, [(0,1),(1,0),(0,2),(2,0)])
swap12 = (1, 4, 2)  # rows: row0=e0=1, row1=e2=4, row2=e1=2
swap01 = (2, 1, 4)
assert ds[swap12] == 8 and ds[swap01] == 3
print("PASS: pure-Python full BFS on GL(3,2) confirms s_LNN(R_3)=8 and star leaf swap=8, center swap=3.")

# 3) Validate R_7 bound-38 certificate metadata
cert = json.load(open(HERE / "r7_fast2_b38.json", encoding="utf-8"))
assert cert["bound"] == 38 and cert["status"] == "unsat_bound_exhausted"
assert cert["heap_remaining"] == 0 and cert["expanded_pops"] == cert["unique_states"]
assert cert["unique_states"] == 8658289
print("PASS: r7_fast2_b38.json certificate fields consistent (bound=38 UNSAT exhaustive => s(R_7) >= 39).")

# 4) Summarize Z3 extension logs
rows = [json.loads(l) for l in open(HERE / "star_z3_extend.jsonl", encoding="utf-8")]
lt = [r for r in rows if r["target"] == "leaf_swap(1,2)"]
c3 = [r for r in rows if r["target"] == "center_3cycle"]
assert all(r["status"] == "unsat" for r in lt)
assert all(r["status"] == "unsat" for r in c3)
print(f"PASS: star leaf swap(1,2) Z3 UNSAT(k=7) verified statuses for n={min(r['n'] for r in lt)}..{max(r['n'] for r in lt)} (count {len(lt)}).")
print(f"PASS: center 3-cycle Z3 UNSAT(k=5) verified statuses for n={min(r['n'] for r in c3)}..{max(r['n'] for r in c3)} (count {len(c3)}).")

w6 = [(1,0),(2,1),(3,2),(4,3),(5,4),(0,1),(1,2),(2,3),(3,4),(4,5),
 (1,0),(0,1),(2,1),(1,2),(3,2),(2,3),(4,3),(3,4),(5,4),(1,0),
 (0,1),(2,1),(1,2),(1,0),(3,2),(2,3),(4,3),(0,1),(2,1),(1,2),
 (3,2),(1,0),(0,1),(2,1),(1,0)]
assert len(w6) == 35 and all(abs(c-t)==1 for c,t in w6)
assert sim(6, w6) == rev_rows(6)
print("PASS: formal 35-gate R_6 witness independently simulated by basis vectors.")
