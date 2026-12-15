"""Round 31 / W1-theory, task A: three-way cross-validation of exchange-only
contiguity reachability criteria.

  DF-7      this project's matrix oracle (BFS over orderings, adjacent commuting swaps)
  ITEN-2.3  independent re-implementation of Iten et al. Lemma 2.3
            ([i,j]_C = 0  <=>  G_j not in Succ(G_i, G)), DAG + transitive closure
  HG-HONG   SELF-IMPLEMENTED minimal hypernode-collapse template matcher standing in
            for Hong et al. (arXiv:2610.29095 / DAC'26) -- NOT their code.

Read-only on data/, release/, docs/manuscript/, src/.  Writes only into
docs/review/science_boost/2026-12-15_w1_theory/.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import deque
from itertools import combinations
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.optimisation.certified_landscape import StateGate

OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w1_theory"
LIB = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
W6B_CSV = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w6b_redteam" / "independent_recompute.csv"
ATOL = 1e-12
MAX_ORDERINGS = 200_000
N_BOTH = 14
N_SHORTER = 14
NAMED_RULE = "quartz_v1:155_2:47d8994e9695->32801e2d5768:to_anchor"


# ------------------------------------------------------------------ utilities
def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


_U_CACHE: dict[tuple[str, tuple[int, ...], float | None, int], np.ndarray] = {}


def unitary(gate: StateGate, n: int) -> np.ndarray:
    key = (gate.name, tuple(gate.qubits),
           None if gate.angle is None else round(float(gate.angle), 12), n)
    hit = _U_CACHE.get(key)
    if hit is not None:
        return hit
    qc = QuantumCircuit(n)
    if gate.name == "h":
        qc.h(gate.qubits[0])
    elif gate.name == "x":
        qc.x(gate.qubits[0])
    elif gate.name == "z":
        qc.z(gate.qubits[0])
    elif gate.name == "rz":
        qc.rz(float(gate.angle or 0.0), gate.qubits[0])
    elif gate.name == "cx":
        qc.cx(*gate.qubits)
    elif gate.name == "cz":
        qc.cz(*gate.qubits)
    else:
        raise ValueError(gate.name)
    mat = Operator(qc).data
    _U_CACHE[key] = mat
    return mat


def comm_matrix(gates: list[StateGate], n: int) -> list[list[bool]]:
    mats = [unitary(g, n) for g in gates]
    m = len(gates)
    return [[bool(np.allclose(mats[i] @ mats[j], mats[j] @ mats[i], atol=ATOL))
             for j in range(m)] for i in range(m)]


def gate_str(g: StateGate) -> str:
    if g.angle is None:
        return f"{g.name}({','.join(map(str, g.qubits))})"
    return f"{g.name}({g.angle:.6g};{','.join(map(str, g.qubits))})"


# ------------------------------------------------------- criterion 1: DF-7
def df7(gates: list[StateGate], pat: list[int], n: int
        ) -> dict[str, Any]:
    """Matrix oracle: BFS over orderings, adjacent commuting transpositions only."""
    cm = comm_matrix(gates, n)
    m = len(gates)
    pat_set = set(pat)

    def contig(order: tuple[int, ...], strict: bool) -> bool:
        pos = [order.index(p) for p in pat]
        if strict and pos != sorted(pos):
            return False
        pos = sorted(pos)
        return pos == list(range(pos[0], pos[0] + len(pat)))

    start = tuple(range(m))
    seen = {start: 0}
    queue = deque([start])
    best_strict: int | None = 0 if contig(start, True) else None
    best_weak: int | None = 0 if contig(start, False) else None
    truncated = False
    while queue:
        order = queue.popleft()
        depth = seen[order]
        if len(seen) > MAX_ORDERINGS:
            truncated = True
            break
        for i in range(m - 1):
            a, b = order[i], order[i + 1]
            if not cm[a][b]:
                continue
            nxt = list(order)
            nxt[i], nxt[i + 1] = b, a
            nxt = tuple(nxt)
            if nxt in seen:
                continue
            seen[nxt] = depth + 1
            if best_strict is None and contig(nxt, True):
                best_strict = depth + 1
            if best_weak is None and contig(nxt, False):
                best_weak = depth + 1
            queue.append(nxt)
    return {
        "reachable_strict": int(best_strict is not None),
        "reachable_weak": int(best_weak is not None),
        "min_swaps_strict": "" if best_strict is None else best_strict,
        "min_swaps_weak": "" if best_weak is None else best_weak,
        "orderings_explored": len(seen),
        "truncated": int(truncated),
        "_reachable_set": set(seen),
        "_cm": cm,
    }


# ------------------------------------------------- criterion 2: Iten Lemma 2.3
def iten(gates: list[StateGate], pat: list[int], n: int) -> dict[str, Any]:
    """DAG over NON-commuting pairs only; Succ = transitive closure (DFS).

    Lemma 2.3: [i,j]_C = 0  <=>  G_j not in Succ(G_i, G).
    Contiguity is then decided by enumerating the linear extensions of the closure.
    """
    cm = comm_matrix(gates, n)
    m = len(gates)
    adj: list[set[int]] = [set() for _ in range(m)]
    n_edges = 0
    for i in range(m):
        for j in range(i + 1, m):
            if not cm[i][j]:
                adj[i].add(j)
                n_edges += 1
    succ: list[set[int]] = []
    for s in range(m):
        seen: set[int] = set()
        stack = list(adj[s])
        while stack:
            v = stack.pop()
            if v in seen:
                continue
            seen.add(v)
            stack.extend(adj[v] - seen)
        succ.append(seen)

    # Lemma 2.3 pairwise predicate
    lemma_pairs = 0
    for i in range(m):
        for j in range(i + 1, m):
            if j not in succ[i]:
                lemma_pairs += 1

    # linear extensions of the closure (topological sorts), exact enumeration
    indeg = [0] * m
    for i in range(m):
        for j in succ[i]:
            indeg[j] += 1
    extensions = 0
    found_strict = False
    found_weak = False

    def contig(order: tuple[int, ...], strict: bool) -> bool:
        pos = [order.index(p) for p in pat]
        if strict and pos != sorted(pos):
            return False
        pos = sorted(pos)
        return pos == list(range(pos[0], pos[0] + len(pat)))

    def rec(order: tuple[int, ...], indeg: list[int], avail: list[int]) -> None:
        nonlocal extensions, found_strict, found_weak
        if found_strict and found_weak:
            return
        if len(order) == m:
            extensions += 1
            if not found_strict and contig(order, True):
                found_strict = True
            if not found_weak and contig(order, False):
                found_weak = True
            return
        for v in list(avail):
            nxt_indeg = list(indeg)
            for w in succ[v]:
                nxt_indeg[w] -= 1
            nxt_avail = [x for x in avail if x != v] + [w for w in succ[v]
                                                          if nxt_indeg[w] == 0 and w not in avail]
            rec(order + (v,), nxt_indeg, sorted(nxt_avail))

    rec((), indeg, sorted(i for i in range(m) if indeg[i] == 0))
    return {
        "reachable_strict": int(found_strict),
        "reachable_weak": int(found_weak),
        "linear_extensions_tested": extensions,
        "n_dag_edges": n_edges,
        "n_lemma_swappable_pairs": lemma_pairs,
        "_succ": succ,
        "_cm": cm,
    }


# ------------------------------ criterion 3: hypernode-collapse template match
def maximal_cliques(cm: list[list[bool]], nodes: list[int]) -> list[frozenset[int]]:
    """Brute-force maximal cliques of the commutation graph restricted to `nodes`."""
    best: set[frozenset[int]] = set()
    k = len(nodes)
    for size in range(k, 0, -1):
        for sub in combinations(nodes, size):
            fs = frozenset(sub)
            if any(fs < c for c in best):
                continue
            if all(cm[a][b] for a, b in combinations(sub, 2)):
                best.add(fs)
    return sorted(best, key=lambda c: (-len(c), sorted(c)))


def hg(gates: list[StateGate], pat: list[int], n: int) -> dict[str, Any]:
    """SELF-IMPLEMENTED stand-in for Hong et al. hypernode-collapse matching.

    Hypernodes = maximal cliques of the semantic commutation graph.
    Dependency relation = Floyd-Warshall closure of the non-commutation adjacency
    (a different closure algorithm from ITEN-2.3's DFS).
    Template match = order-convexity: the pattern is matchable iff no non-pattern
    gate is trapped between two pattern gates.
    """
    cm = comm_matrix(gates, n)
    m = len(gates)
    pat_set = set(pat)
    non_pat = [i for i in range(m) if i not in pat_set]

    reach = [[i == j for j in range(m)] for i in range(m)]
    for i in range(m):
        for j in range(i + 1, m):
            if not cm[i][j]:
                reach[i][j] = True
    for kk in range(m):
        for i in range(m):
            if not reach[i][kk]:
                continue
            for j in range(m):
                if reach[kk][j]:
                    reach[i][j] = True

    trapped: list[int] = []
    for z in non_pat:
        before = [p for p in pat if reach[p][z]]
        after = [p for p in pat if reach[z][p]]
        if before and after:
            trapped.append(z)

    cliques = maximal_cliques(cm, list(range(m)))
    return {
        "reachable": int(not trapped),
        "n_hypernodes": len(cliques),
        "trapped_gates": ";".join(map(str, trapped)),
        "n_trapped": len(trapped),
        "_reach": reach,
    }


# ------------------------------------------------------------- instance sets
def select_rules() -> dict[str, dict[str, Any]]:
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    sel = [r for r in lib["rules"]
           if "source" in r and r.get("rule_family") == "quartz_v1"
           and r.get("symbolic_status") == "PASS"
           and int(r.get("cost_delta", 0)) < 0
           and int(r.get("source_gate_count", 0)) >= 3]
    sel.sort(key=lambda r: r["rule_id"])
    return {r["rule_id"]: r for r in sel}


def source_ops(rule: dict[str, Any]) -> list[StateGate]:
    labels = list(rule["source"].get("parameter_labels") or [])
    angles = {lab: 0.11 + 0.07 * i for i, lab in enumerate(sorted(set(labels)))}
    out: list[StateGate] = []
    rz_i = 0
    for op in rule["source"]["operations"]:
        name = str(op["name"])
        qubits = tuple(int(q) for q in op["qubits"])
        angle = None
        if name == "rz":
            lab = labels[rz_i] if rz_i < len(labels) else "rz_default"
            rz_i += 1
            angle = angles.get(lab, 0.11)
        out.append(StateGate(name, qubits, angle))
    return out


def build_listing(ops: list[StateGate], gap: int, filler: StateGate
                  ) -> tuple[list[StateGate], list[int]]:
    gates: list[StateGate] = []
    pat: list[int] = []
    for i, g in enumerate(ops):
        pat.append(len(gates))
        gates.append(g)
        if i == gap - 1:
            gates.append(filler)
    return gates, pat


def minimal_family() -> list[dict[str, Any]]:
    H0 = StateGate("h", (0,), None)
    X1 = StateGate("x", (1,), None)
    X2 = StateGate("x", (2,), None)
    H0b = StateGate("h", (0,), None)
    pat4 = [H0, X1, X2, H0b]
    specs = [
        ("MIN01", pat4, 2, StateGate("z", (0,), None), 3, "canonical minimal counterexample"),
        ("MIN02", pat4, 2, StateGate("x", (0,), None), 3, "x filler on the H qubit"),
        ("MIN03", pat4, 2, StateGate("rz", (0,), 0.37), 3, "rz filler on the H qubit"),
        ("MIN04", pat4, 2, StateGate("h", (1,), None), 3, "h on a pattern qubit (one-sided)"),
        ("MIN05", pat4, 2, StateGate("h", (2,), None), 3, "h on the other pattern qubit"),
        ("MIN06", pat4, 2, StateGate("h", (3,), None), 4, "fresh-ancilla h (fully commuting)"),
        ("MIN07", pat4, 2, StateGate("rz", (1,), 0.0), 3, "degenerate rz(0) = identity"),
        ("MIN08", pat4, 2, StateGate("x", (1,), None), 3, "x on a pattern qubit"),
        ("MIN09", pat4, 2, StateGate("cx", (0, 1), None), 3, "cx filler touching H and X qubits"),
        ("MIN10", pat4, 2, StateGate("cz", (0, 1), None), 3, "cz filler touching H and X qubits"),
        ("MIN11", pat4, 1, StateGate("z", (0,), None), 3, "gap k=1 (edge gap), z filler"),
        ("MIN12", pat4, 3, StateGate("z", (0,), None), 3, "gap k=3 (edge gap), z filler"),
    ]
    rows: list[dict[str, Any]] = []
    for iid, ops, gap, filler, nq, note in specs:
        gates, pat = build_listing(ops, gap, filler)
        rows.append({"instance_id": iid, "family": "MIN", "rule_id": "SYNTHETIC",
                     "note": note, "gates": gates, "pattern_idx": pat,
                     "num_qubits": nq, "gap_k": gap,
                     "H_prime": 1 + min(gap, len(ops) - gap)})
    # L=5 variant
    pat5 = [StateGate("h", (0,), None), StateGate("x", (1,), None),
            StateGate("x", (2,), None), StateGate("x", (3,), None),
            StateGate("h", (0,), None)]
    for iid, gap, filler, note in [
        ("MIN13", 2, StateGate("z", (0,), None), "L=5, gap 2, z filler"),
        ("MIN14", 3, StateGate("z", (0,), None), "L=5, gap 3, z filler"),
        ("MIN15", 2, StateGate("h", (4,), None), "L=5, gap 2, fresh ancilla"),
    ]:
        gates, pat = build_listing(pat5, gap, filler)
        rows.append({"instance_id": iid, "family": "MIN", "rule_id": "SYNTHETIC",
                     "note": note, "gates": gates, "pattern_idx": pat,
                     "num_qubits": 5 if filler.qubits[0] == 4 else 4, "gap_k": gap,
                     "H_prime": 1 + min(gap, 5 - gap)})
    # L=3 variant
    pat3 = [StateGate("h", (0,), None), StateGate("x", (1,), None),
            StateGate("h", (0,), None)]
    gates, pat = build_listing(pat3, 1, StateGate("z", (0,), None))
    rows.append({"instance_id": "MIN16", "family": "MIN", "rule_id": "SYNTHETIC",
                 "note": "L=3, gap 1, z filler", "gates": gates, "pattern_idx": pat,
                 "num_qubits": 2, "gap_k": 1, "H_prime": 1 + min(1, 2)})
    return rows


def real_family() -> list[dict[str, Any]]:
    rules = select_rules()
    with W6B_CSV.open(encoding="utf-8", newline="") as fh:
        w6b = list(csv.DictReader(fh))
    both = [r for r in w6b if r["class"] == "BOTH_BLOCKED"][:N_BOTH]
    shorter = [r for r in w6b if r["class"] == "SHORTER_SIDE_BLOCKED"][:N_SHORTER]
    chosen = [{"rule_id": NAMED_RULE, "gap_k": "2", "filler": "h(1)",
               "site": "rule_qubit", "class": "NAMED_R30_CERTIFIED"}] + both + shorter
    rows: list[dict[str, Any]] = []
    for idx, row in enumerate(chosen):
        rule = rules[row["rule_id"]]
        ops = source_ops(rule)
        L = len(ops)
        gap = int(row["gap_k"])
        nq = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        if row["site"] == "ancilla":
            nq += 1
        fname, fq = row["filler"].rstrip(")").split("(")
        filler = StateGate(fname, (int(fq),), 0.37 if fname == "rz" else None)
        gates, pat = build_listing(ops, gap, filler)
        rows.append({
            "instance_id": f"R{idx:02d}", "family": "REAL", "rule_id": row["rule_id"],
            "note": f"w6b class={row['class']}", "gates": gates, "pattern_idx": pat,
            "num_qubits": nq, "gap_k": gap, "H_prime": 1 + min(gap, L - gap),
        })
    return rows


# ---------------------------------------------------------------------- main
def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    instances = minimal_family() + real_family()

    rows: list[dict[str, Any]] = []
    pair_rows: list[dict[str, Any]] = []
    for inst in instances:
        gates, pat, nq = inst["gates"], inst["pattern_idx"], inst["num_qubits"]
        a = df7(gates, pat, nq)
        b = iten(gates, pat, nq)
        c = hg(gates, pat, nq)

        # Lemma 2.3 pairwise validation against the DF-7 reachable set
        m = len(gates)
        reach_set = a["_reachable_set"]
        lemma_mismatch = 0
        for i in range(m):
            for j in range(i + 1, m):
                predicted_swappable = int(j not in b["_succ"][i])
                actual_swappable = int(any(o.index(j) < o.index(i) for o in reach_set))
                if predicted_swappable != actual_swappable:
                    lemma_mismatch += 1
                pair_rows.append({
                    "instance_id": inst["instance_id"], "i": i, "j": j,
                    "lemma23_swappable": predicted_swappable,
                    "oracle_swappable": actual_swappable,
                    "agree": int(predicted_swappable == actual_swappable),
                })

        agree = int(a["reachable_strict"] == b["reachable_strict"] == c["reachable"])
        rows.append({
            "instance_id": inst["instance_id"],
            "family": inst["family"],
            "rule_id": inst["rule_id"],
            "note": inst["note"],
            "num_qubits": nq,
            "n_gates": m,
            "gap_k": inst["gap_k"],
            "H_prime": inst["H_prime"],
            "listing": " ".join(gate_str(g) for g in gates),
            "pattern_idx": ";".join(map(str, pat)),
            "df7_reachable_strict": a["reachable_strict"],
            "df7_reachable_weak": a["reachable_weak"],
            "df7_min_swaps_strict": a["min_swaps_strict"],
            "df7_min_swaps_weak": a["min_swaps_weak"],
            "df7_orderings_explored": a["orderings_explored"],
            "df7_truncated": a["truncated"],
            "iten_reachable_strict": b["reachable_strict"],
            "iten_reachable_weak": b["reachable_weak"],
            "iten_linear_extensions": b["linear_extensions_tested"],
            "iten_dag_edges": b["n_dag_edges"],
            "iten_lemma_swappable_pairs": b["n_lemma_swappable_pairs"],
            "iten_lemma_mismatches_vs_oracle": lemma_mismatch,
            "hg_reachable": c["reachable"],
            "hg_n_hypernodes": c["n_hypernodes"],
            "hg_trapped_gates": c["trapped_gates"],
            "three_way_agree": agree,
            "df7_vs_iten_agree": int(a["reachable_strict"] == b["reachable_strict"]),
            "df7_vs_hg_agree": int(a["reachable_strict"] == c["reachable"]),
        })

    write_csv(OUT / "three_way_instances.csv", rows, list(rows[0].keys()))
    write_csv(OUT / "iten_lemma23_pairs.csv", pair_rows, list(pair_rows[0].keys()))

    disagreements = [r for r in rows if r["three_way_agree"] == 0]
    min_family = [r for r in rows if r["family"] == "MIN"]
    summary = {
        "experiment_id": "W1_THEORY_THREEWAY_CROSSVALIDATION_2026_12_15",
        "protocol_sha256": sha256_file(OUT / "protocol.json"),
        "inputs": {
            "rule_library_sha256": sha256_file(LIB),
            "w6b_recompute_sha256": sha256_file(W6B_CSV),
        },
        "n_instances": len(rows),
        "n_min_family": len(min_family),
        "n_real_family": len(rows) - len(min_family),
        "agreement": {
            "three_way_agree": sum(r["three_way_agree"] for r in rows),
            "three_way_agreement_rate": round(
                sum(r["three_way_agree"] for r in rows) / len(rows), 6),
            "df7_vs_iten_agree": sum(r["df7_vs_iten_agree"] for r in rows),
            "df7_vs_hg_agree": sum(r["df7_vs_hg_agree"] for r in rows),
            "disagreeing_instances": [
                {"instance_id": r["instance_id"], "rule_id": r["rule_id"],
                 "listing": r["listing"],
                 "df7": r["df7_reachable_strict"], "iten": r["iten_reachable_strict"],
                 "hg": r["hg_reachable"]} for r in disagreements],
        },
        "minimal_counterexample_family": {
            "definition": "listing H(0) X(1) Z(0) X(2) H(0), marked pattern H(0) X(1) X(2) H(0)",
            "canonical_instance": "MIN01",
            "df7_reachable": rows[0]["df7_reachable_strict"],
            "iten_reachable": rows[0]["iten_reachable_strict"],
            "hg_reachable": rows[0]["hg_reachable"],
            "all_min_instances_df7_unreachable": [
                r["instance_id"] for r in min_family if r["df7_reachable_strict"] == 0],
            "all_min_instances_iten_unreachable": [
                r["instance_id"] for r in min_family if r["iten_reachable_strict"] == 0],
            "all_min_instances_hg_unreachable": [
                r["instance_id"] for r in min_family if r["hg_reachable"] == 0],
        },
        "iten_lemma23_validation": {
            "pairs_tested": len(pair_rows),
            "pairs_agree": sum(p["agree"] for p in pair_rows),
            "pairs_disagree": len(pair_rows) - sum(p["agree"] for p in pair_rows),
            "note": ("Lemma 2.3 pairwise predicate [i,j]_C = 0 <=> G_j not in Succ(G_i,G) "
                     "is checked against the DF-7 reachable-ordering set, pair by pair."),
        },
        "strict_vs_weak": {
            "instances_where_strict_differs_from_weak": [
                r["instance_id"] for r in rows
                if r["df7_reachable_strict"] != r["df7_reachable_weak"]],
            "note": ("strict = pattern must also keep its relative order; weak = only "
                     "contiguity.  Both are reported for DF-7 and ITEN-2.3."),
        },
        "df7_false_positive_claim": {
            "refuted": int(any(r["family"] == "MIN" and r["df7_reachable_strict"] == 0
                               and r["iten_reachable_strict"] == 1 for r in rows)),
            "statement": (
                "DF-7's 'false positives are identically 0' would be REFUTED if ITEN-2.3 "
                "reported reachable on an instance where DF-7 reports unreachable. "
                "The `refuted` flag above is 1 iff that happened on the minimal "
                "counterexample family."
            ),
        },
        "honesty": {
            "iten": "independent re-implementation of Lemma 2.3, not the authors' code",
            "hg": ("SELF-IMPLEMENTED minimal hypernode-collapse stand-in; the Hong et al. "
                   "reference implementation was NOT obtained.  Must not be cited as their "
                   "implementation."),
        },
    }
    write_json(OUT / "summary.json", summary)

    artefacts = sorted(p for p in OUT.iterdir() if p.is_file() and p.name != "MANIFEST.json")
    write_json(OUT / "MANIFEST.json", {
        "experiment_id": "W1_THEORY_THREEWAY_CROSSVALIDATION_2026_12_15",
        "files": {p.name: sha256_file(p) for p in artefacts},
    })
    print(json.dumps({
        "n_instances": summary["n_instances"],
        "agreement": summary["agreement"],
        "minimal": summary["minimal_counterexample_family"],
        "lemma": summary["iten_lemma23_validation"],
        "strict_vs_weak": summary["strict_vs_weak"],
        "fp_refuted": summary["df7_false_positive_claim"]["refuted"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
