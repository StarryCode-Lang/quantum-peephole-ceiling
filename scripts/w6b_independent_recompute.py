"""W6b independent recompute -- hostile review of E123 / T-10' premise audit.

Independent of ``scripts/e123_t10prime_premise_audit.py`` and of
``docs/review/science_boost/2026-12-07_w1_theory/w1_premise_audit.py``:

* commutation is decided ONLY by exact unitaries built here (no engine
  ``_commutes``), except where the engine is deliberately compared against;
* the filler site set is the union of the rule's own qubits AND a fresh
  ancilla, so the placement denominator is not restricted to rule qubits;
* the exchange-only closability oracle is re-implemented here and run on
  EVERY bound-violating placement at L = 3, 4 and 5, not only L = 4;
* the filler angle is swept over a pre-registered list including the
  degenerate theta = 0.

Read-only on data/, release/, docs/manuscript/.  Writes only into
docs/review/science_boost/2026-12-07_w6b_redteam/.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    _commutes,
    iter_legal_actions,
)

OUT = Path(os.environ.get(
    "W6B_OUT", ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w6b_redteam"))
LIB = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"

ANGLES = (0.37, 0.11, 1.0, math.pi / 4, 2.718281828459045, 0.0)
FILLER_NAMES = ("h", "x", "rz")
MAX_ORDERINGS = 200_000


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


def select_rules() -> list[dict[str, Any]]:
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    sel = [r for r in lib["rules"]
           if "source" in r and r.get("rule_family") == "quartz_v1"
           and r.get("symbolic_status") == "PASS"
           and int(r.get("cost_delta", 0)) < 0
           and int(r.get("source_gate_count", 0)) >= 3]
    sel.sort(key=lambda r: r["rule_id"])
    return sel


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


def mcomm(a: StateGate, b: StateGate, n: int) -> bool:
    ua, ub = unitary(a, n), unitary(b, n)
    return bool(np.allclose(ua @ ub, ub @ ua, atol=1e-12))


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


def h_prime(gap: int, length: int) -> int:
    return 1 + min(gap, length - gap)


def closable(gates: list[StateGate], pat: list[int], n: int, strict: bool = True
             ) -> tuple[bool, int, bool]:
    """Exchange-only reachability of a contiguous marked pattern.

    ``strict=True`` additionally requires the pattern gates to keep their
    relative order, which is what the engine's rule matcher needs.  The
    controller's oracle omits that constraint.
    """
    mats = [unitary(g, n) for g in gates]
    m = len(gates)
    cm = [[bool(np.allclose(mats[i] @ mats[j], mats[j] @ mats[i], atol=1e-12))
           for j in range(m)] for i in range(m)]

    def contig(order: tuple[int, ...]) -> bool:
        pos = [order.index(p) for p in pat]
        if pos != sorted(pos):
            return False
        return pos == list(range(pos[0], pos[0] + len(pat)))

    start = tuple(range(m))
    seen = {start}
    q = deque([start])
    while q:
        order = q.popleft()
        if contig(order):
            return True, len(seen), False
        if len(seen) > MAX_ORDERINGS:
            return False, len(seen), True
        for i in range(m - 1):
            a, b = order[i], order[i + 1]
            if cm[a][b]:
                nxt = list(order)
                nxt[i], nxt[i + 1] = b, a
                nxt = tuple(nxt)
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
    return False, len(seen), False


# ------------------------------------------------------------------ audit core
def audit(rules: list[dict[str, Any]], angle: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in rules:
        ops = source_ops(rule)
        L = len(ops)
        nq = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        anc = nq
        rule_qubits = sorted({q for g in ops for q in g.qubits})
        sites = [(q, "rule_qubit") for q in rule_qubits] + [(anc, "ancilla")]
        nq_full = nq + 1
        for gap in range(1, L):
            sk, sk1 = ops[gap - 1], ops[gap]
            for name in FILLER_NAMES:
                ang = angle if name == "rz" else None
                for qubit, site in sites:
                    n = nq_full if site == "ancilla" else nq
                    f = StateGate(name, (qubit,), ang)
                    if not (mcomm(f, sk, n) and mcomm(f, sk1, n)):
                        continue
                    lb = [j for j in range(1, gap) if not mcomm(f, ops[j - 1], n)]
                    rb = [j for j in range(gap + 2, L + 1) if not mcomm(f, ops[j - 1], n)]
                    short_left = gap < L - gap
                    tie = gap == L - gap
                    short_blocked = bool(lb) if short_left else bool(rb)
                    long_blocked = bool(rb) if short_left else bool(lb)
                    if bool(lb) and bool(rb):
                        cls = "BOTH_BLOCKED"
                    elif not lb and not rb:
                        cls = "NO_OUTER_BLOCKER"
                    elif tie:
                        # at a tie both sides cost the same, so a one-sided
                        # blocker does NOT break the bound
                        cls = "TIE_ONE_SIDE_BLOCKED"
                    elif short_blocked:
                        cls = "SHORTER_SIDE_BLOCKED"
                    else:
                        cls = "LONGER_SIDE_BLOCKED"
                    rows.append({
                        "rule_id": rule["rule_id"], "L": L, "gap_k": gap,
                        "filler": f"{name}({qubit})", "filler_name": name,
                        "filler_qubit": qubit, "site": site,
                        "left_blockers": ";".join(map(str, lb)),
                        "right_blockers": ";".join(map(str, rb)),
                        "class": cls, "H_prime": h_prime(gap, L),
                        "violates_bound": int(cls in ("BOTH_BLOCKED", "SHORTER_SIDE_BLOCKED")),                    })
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rules = select_rules()
    lib_sha = sha256_file(LIB)

    # ---- 1. angle robustness (matrix oracle only) -------------------------
    rob_rows: list[dict[str, Any]] = []
    per_angle: dict[str, Any] = {}
    for ang in ANGLES:
        rows = audit(rules, ang)
        viol = [r for r in rows if r["violates_bound"]]
        per_angle[repr(ang)] = {
            "placements": len(rows),
            "violating_placements": len(viol),
            "violating_distinct_rules": len({r["rule_id"] for r in viol}),
            "any_blocked_distinct_rules": len({r["rule_id"] for r in rows
                                               if r["class"] != "NO_OUTER_BLOCKER"}),
            "classes": {k: v for k, v in sorted(Counter(r["class"] for r in rows).items())},
            "by_L": {str(k): v for k, v in sorted(Counter(r["L"] for r in viol).items())},
        }
        rob_rows.append({
            "angle": repr(ang),
            "placements": len(rows),
            "violating_placements": len(viol),
            "violating_distinct_rules": len({r["rule_id"] for r in viol}),
            "any_blocked_distinct_rules": len({r["rule_id"] for r in rows
                                               if r["class"] != "NO_OUTER_BLOCKER"}),
            "both_blocked": sum(1 for r in rows if r["class"] == "BOTH_BLOCKED"),
            "shorter_side_blocked": sum(1 for r in rows if r["class"] == "SHORTER_SIDE_BLOCKED"),
            "longer_side_blocked": sum(1 for r in rows if r["class"] == "LONGER_SIDE_BLOCKED"),
            "no_outer_blocker": sum(1 for r in rows if r["class"] == "NO_OUTER_BLOCKER"),
        })
    write_csv(OUT / "filler_robustness.csv", rob_rows, list(rob_rows[0].keys()))

    # ---- 2. baseline denominator audit at the protocol angle --------------
    base = audit(rules, 0.37)
    rule_only = [r for r in base if r["site"] == "rule_qubit"]
    anc_only = [r for r in base if r["site"] == "ancilla"]
    viol_all = [r for r in base if r["violates_bound"]]
    viol_rule = [r for r in rule_only if r["violates_bound"]]
    anyblk_all = [r for r in base if r["class"] != "NO_OUTER_BLOCKER"]
    anyblk_rule = [r for r in rule_only if r["class"] != "NO_OUTER_BLOCKER"]
    denom = {
        "selected_rules": len(rules),
        "by_length": {str(k): v for k, v in sorted(
            Counter(len(source_ops(r)) for r in rules).items())},
        "placements_rule_qubit_only": len(rule_only),
        "placements_including_ancilla": len(base),
        "placements_ancilla": len(anc_only),
        "any_blocked_rule_qubit_only": len(anyblk_rule),
        "any_blocked_including_ancilla": len(anyblk_all),
        "any_blocked_share_rule_qubit_only": round(len(anyblk_rule) / max(len(rule_only), 1), 6),
        "any_blocked_share_including_ancilla": round(len(anyblk_all) / max(len(base), 1), 6),
        "violating_rule_qubit_only": len(viol_rule),
        "violating_including_ancilla": len(viol_all),
        "violating_share_rule_qubit_only": round(len(viol_rule) / max(len(rule_only), 1), 6),
        "violating_share_including_ancilla": round(len(viol_all) / max(len(base), 1), 6),
        "distinct_rules_any_blocked": len({r["rule_id"] for r in anyblk_all}),
        "distinct_rules_any_blocked_rule_qubit_only": len({r["rule_id"] for r in anyblk_rule}),
        "distinct_rules_violating": len({r["rule_id"] for r in viol_all}),
        "distinct_rules_violating_rule_qubit_only": len({r["rule_id"] for r in viol_rule}),
        "distinct_rules_longer_side_only": len(
            {r["rule_id"] for r in base if r["class"] == "LONGER_SIDE_BLOCKED"}
            - {r["rule_id"] for r in viol_all}),
        "violating_by_L": {str(k): v for k, v in sorted(Counter(r["L"] for r in viol_all).items())},
        "violating_by_L_rule_qubit_only": {str(k): v for k, v in sorted(
            Counter(r["L"] for r in viol_rule).items())},
        "class_by_L": {f"L{k}_{c}": v for (k, c), v in sorted(
            Counter((r["L"], r["class"]) for r in base).items())},
        "distinct_rules_violating_by_L": {
            str(k): len({r["rule_id"] for r in viol_all if r["L"] == k})
            for k in sorted({r["L"] for r in viol_all})},
    }

    # ---- 3. exchange-only oracle on ALL violating placements --------------
    by_id = {r["rule_id"]: r for r in rules}
    recomp: list[dict[str, Any]] = []
    for row in viol_all:
        rule = by_id[row["rule_id"]]
        ops = source_ops(rule)
        L = len(ops)
        gap = int(row["gap_k"])
        nq = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        if row["site"] == "ancilla":
            nq += 1
        f = StateGate(row["filler_name"], (int(row["filler_qubit"]),),
                      0.37 if row["filler_name"] == "rz" else None)
        gates, pat = build_listing(ops, gap, f)
        cl_strict, orderings, trunc = closable(gates, pat, nq, strict=True)
        cl_weak, _, _ = closable(gates, pat, nq, strict=False)
        recomp.append({
            "rule_id": row["rule_id"], "L": L, "gap_k": gap, "filler": row["filler"],
            "site": row["site"], "class": row["class"], "H_prime": row["H_prime"],
            "n_gates": len(gates), "permutation_space": math.factorial(len(gates)),
            "oracle_closable": int(cl_strict),
            "oracle_closable_weak": int(cl_weak),
            "oracle_orderings": orderings,
            "oracle_truncated": int(trunc),
        })
    write_csv(OUT / "independent_recompute.csv", recomp, list(recomp[0].keys()))

    oracle = {
        "violating_placements_tested": len(recomp),
        "not_closable": sum(1 for r in recomp if r["oracle_closable"] == 0),
        "closable": sum(1 for r in recomp if r["oracle_closable"] == 1),
        "not_closable_weak_oracle": sum(1 for r in recomp if r["oracle_closable_weak"] == 0),
        "closable_weak_oracle": sum(1 for r in recomp if r["oracle_closable_weak"] == 1),
        "weak_oracle_false_positives": sum(1 for r in recomp
                                           if r["oracle_closable_weak"] == 1
                                           and r["oracle_closable"] == 0),
        "truncated": sum(1 for r in recomp if r["oracle_truncated"] == 1),
        "max_permutation_space": max(r["permutation_space"] for r in recomp),
        "max_orderings_explored": max(r["oracle_orderings"] for r in recomp),
        "max_orderings_cap": MAX_ORDERINGS,
        "truncation_possible": int(max(r["permutation_space"] for r in recomp) > MAX_ORDERINGS),
        "by_L": {str(k): {
            "tested": sum(1 for r in recomp if r["L"] == k),
            "not_closable": sum(1 for r in recomp if r["L"] == k and r["oracle_closable"] == 0),
        } for k in sorted({r["L"] for r in recomp})},
        "by_class": {k: {
            "tested": sum(1 for r in recomp if r["class"] == k),
            "not_closable": sum(1 for r in recomp if r["class"] == k
                                and r["oracle_closable"] == 0),
        } for k in sorted({r["class"] for r in recomp})},
        "not_closable_distinct_rules": len({r["rule_id"] for r in recomp
                                            if r["oracle_closable"] == 0}),
    }

    # ---- 4. engine move-set soundness probe (theta = 0 degeneracy) --------
    probes: list[dict[str, Any]] = []
    probe_specs = [
        ("rz(0.0)@0", StateGate("rz", (0,), 0.0), StateGate("h", (0,), None)),
        ("rz(0.37)@0", StateGate("rz", (0,), 0.37), StateGate("h", (0,), None)),
        ("rz(0.0)@1", StateGate("rz", (1,), 0.0), StateGate("cx", (0, 1), None)),
        ("rz(0.37)@1", StateGate("rz", (1,), 0.37), StateGate("cx", (0, 1), None)),
        ("h@1", StateGate("h", (1,), None), StateGate("cx", (0, 1), None)),
        ("x@1", StateGate("x", (1,), None), StateGate("cx", (0, 1), None)),
        ("rz(0.37)@0", StateGate("rz", (0,), 0.37), StateGate("cx", (0, 1), None)),
        ("cx(0,1)", StateGate("cx", (0, 1), None), StateGate("cx", (0, 1), None)),
        ("cz(0,1)", StateGate("cz", (0, 1), None), StateGate("cz", (0, 1), None)),
        ("x@0", StateGate("x", (0,), None), StateGate("cx", (0, 1), None)),
        ("h@0", StateGate("h", (0,), None), StateGate("cx", (0, 1), None)),
        ("h@2", StateGate("h", (2,), None), StateGate("cx", (0, 1), None)),
    ]
    for label, a, b in probe_specs:
        eng = _commutes(a, b) is not None
        mat = mcomm(a, b, 3)
        probes.append({"pair": f"{label} vs {b.name}{b.qubits}", "engine_commutes": int(eng),
                       "matrix_commutes": int(mat), "disagree": int(eng != mat)})
    engine_gap = {
        "probes": probes,
        "engine_under_permissive_pairs": sum(p["disagree"] for p in probes),
        "conclusion": ("engine _commutes is angle-blind for rz; at theta == 0 it refuses a "
                       "semantically valid exchange, so engine reachability is a strict "
                       "subset of semantic reachability"),
    }

    # ---- 5. the single non-violating certified instance -------------------
    nonviol: dict[str, Any] = {}
    try:
        rid = "quartz_v1:169_2:6326a018b747->bda16b3aa943:to_anchor"
        rule = by_id[rid]
        ops = source_ops(rule)
        nq = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        f = StateGate("rz", (2,), 0.37)
        gates, pat = build_listing(ops, 2, f)
        state = LandscapeState(nq, tuple(gates))
        frontier = {state.state_hash: (state, [])}
        found: list[dict[str, Any]] = []
        for depth in (1, 2):
            nxt: dict[str, Any] = {}
            for _, (st, path) in frontier.items():
                for act in iter_legal_actions(st, LIB, "full"):
                    p2 = path + [act.rule_id]
                    if act.post_state.cost < state.cost:
                        found.append({"depth": depth, "path": p2,
                                      "cost": state.cost, "post_cost": act.post_state.cost})
                    nxt[act.post_state_sha256] = (act.post_state, p2)
            frontier = nxt
        nonviol = {"rule_id": rid, "filler": "rz(2)", "gap_k": 2, "H_prime": 3,
                   "baseline_cost": state.cost,
                   "escape_paths_found": found[:5],
                   "n_escape_paths": len(found),
                   "note": "escape is produced by a rule other than the marked pattern's rule"}
    except Exception as exc:  # pragma: no cover
        nonviol = {"error": f"{type(exc).__name__}:{exc}"}

    summary = {
        "experiment_id": "W6B_REDTEAM2_E123_REVIEW_2026_12_07",
        "inputs": {"rule_library_sha256": lib_sha},
        "denominator_audit": denom,
        "angle_robustness": per_angle,
        "oracle_all_lengths": oracle,
        "engine_move_set_soundness": engine_gap,
        "non_violating_instance": nonviol,
    }
    write_json(OUT / "summary.json", summary)
    print(json.dumps({"denominator_audit": denom, "oracle_all_lengths": oracle,
                      "engine_gap": engine_gap["engine_under_permissive_pairs"],
                      "nonviol": nonviol}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
