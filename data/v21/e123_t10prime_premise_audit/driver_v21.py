"""E123 v20 (round 31, W4): deterministic, sealed re-run of the T-10' premise audit.

This driver re-implements the round-30 W1 pipeline (``docs/review/science_boost/
2026-12-07_w1_theory/w1_premise_audit.py``) with the sealing fixes required for
promotion P0 -> P1:

  * ``--out`` selects the output directory, so two runs never share one (r30 W6b A3).
  * ``TIME_BUDGET_SECONDS = None``: the only resource limit is the deterministic
    state budget (r30 defect: ``time_budget_seconds=60.0`` broke the declared
    determinism).
  * certification rows carry ``isolated`` / ``states_seen`` / ``expanded`` /
    ``pruned`` / ``exactness_status`` (r30 defect: these columns were missing).
  * ``MANIFEST.json`` hashes only files (``path.is_file()``), never directories.
  * no wall-clock value is written into any artefact; wall clock lives in the log.

Scope (pre-registered, see ``protocol.json``): the certification stratum is
``L <= 4`` -- every ``(rule_id, gap k)`` pair of the L=3 and L=4 selected rules
that carries a premise-ok + outer-blocked filler.  Round 32 (v21) adds the
L=5 stratum, so the certified scope is complete for L in (3, 4, 5).  (The L=5 stratum was NOT
re-certified here (CPU budget of this round: one worker process); it stays P0.

Usage:  python driver_v20.py --out <dir>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np  # noqa: E402
from qiskit import QuantumCircuit  # noqa: E402
from qiskit.quantum_info import Operator  # noqa: E402

from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
    _commutes,
    iter_legal_actions,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E123_T10PRIME_PREMISE_AUDIT_V21_2026_12_23"
RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
RULE_SCOPE = "full"
STATE_BUDGET = 200_000
TIME_BUDGET_SECONDS: float | None = None      # determinism: state budget only
FILLER_NAMES = ("h", "x", "rz")
FILLER_ANGLE = 0.23
CERTIFY_LENGTHS = (3, 4, 5)
CLASS_PRIORITY = ("BOTH_BLOCKED", "SHORTER_SIDE_BLOCKED", "LONGER_SIDE_BLOCKED")

E110_PATH = ROOT / "scripts" / "e110_gap_sum_probe.py"
_spec = importlib.util.spec_from_file_location("e110_gap_sum_probe", E110_PATH)
e110 = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
assert _spec is not None and _spec.loader is not None
_spec.loader.exec_module(e110)

load_rules = e110.load_rules
source_ops = e110.source_ops
corrected_exchanges = e110.corrected_exchanges

D1 = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory" / "instances.csv"
D3 = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory" / "instances.csv"


# ------------------------------------------------------------------- io utils
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# ------------------------------------------------------------- matrix oracle
_MATRIX_CACHE: dict[tuple[str, tuple[int, ...], float | None, int], np.ndarray] = {}


def gate_matrix(gate: StateGate, n: int) -> np.ndarray:
    key = (gate.name, tuple(gate.qubits), None if gate.angle is None else float(gate.angle), n)
    cached = _MATRIX_CACHE.get(key)
    if cached is not None:
        return cached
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
    else:
        raise ValueError(f"unsupported gate {gate.name!r}")
    matrix = Operator(qc).data
    _MATRIX_CACHE[key] = matrix
    return matrix


_PAIR_CACHE: dict[tuple, bool] = {}


def matrix_commutes(left: StateGate, right: StateGate, n: int) -> bool:
    """Exact-unitary commutation.  Memoised on the (gate, gate, width) key only --
    a pure speed cache, it cannot change any result."""
    key = ((left.name, tuple(left.qubits), None if left.angle is None else float(left.angle)),
           (right.name, tuple(right.qubits), None if right.angle is None else float(right.angle)),
           n)
    cached = _PAIR_CACHE.get(key)
    if cached is not None:
        return cached
    a, b = gate_matrix(left, n), gate_matrix(right, n)
    result = bool(np.allclose(a @ b, b @ a, atol=1e-10))
    _PAIR_CACHE[key] = result
    return result


def engine_commutes(left: StateGate, right: StateGate) -> bool:
    return _commutes(left, right) is not None


# ------------------------------------------------------- independent oracle BFS
def exchange_only_reachable_contiguous(
    gates: tuple[StateGate, ...], pattern: list[int], n: int, *, use_matrix: bool
) -> tuple[int, int, int | None]:
    size = len(gates)
    if use_matrix:
        table = [[matrix_commutes(gates[i], gates[j], n) for j in range(size)] for i in range(size)]
    else:
        table = [[engine_commutes(gates[i], gates[j]) for j in range(size)] for i in range(size)]

    def contiguous(order: tuple[int, ...]) -> bool:
        pos = sorted(order.index(p) for p in pattern)
        return pos == list(range(pos[0], pos[0] + len(pos)))

    start = tuple(range(size))
    seen = {start: 0}
    queue = deque([start])
    closings = 0
    min_swaps: int | None = None
    while queue:
        order = queue.popleft()
        distance = seen[order]
        if contiguous(order):
            closings += 1
            if min_swaps is None or distance < min_swaps:
                min_swaps = distance
        for i in range(size - 1):
            a, b = order[i], order[i + 1]
            if not table[a][b]:
                continue
            nxt = list(order)
            nxt[i], nxt[i + 1] = b, a
            nxt_t = tuple(nxt)
            if nxt_t not in seen:
                seen[nxt_t] = distance + 1
                queue.append(nxt_t)
    return len(seen), closings, min_swaps


# ------------------------------------------------------------------ geometry
def analyse_placement(ops: list[tuple[str, tuple[int, ...], float | None]],
                      gap_index: int, filler: StateGate, n: int) -> dict[str, Any]:
    length = len(ops)
    k = gap_index + 1
    pattern = [StateGate(name, qubits, angle) for name, qubits, angle in ops]
    s_k, s_k1 = pattern[gap_index], pattern[gap_index + 1]
    premise_engine = engine_commutes(filler, s_k) and engine_commutes(filler, s_k1)
    premise_matrix = matrix_commutes(filler, s_k, n) and matrix_commutes(filler, s_k1, n)

    left_outer = list(range(0, gap_index))
    right_outer = list(range(gap_index + 2, length))
    left_blockers = [j + 1 for j in left_outer if not engine_commutes(filler, pattern[j])]
    right_blockers = [j + 1 for j in right_outer if not engine_commutes(filler, pattern[j])]
    left_blockers_m = [j + 1 for j in left_outer if not matrix_commutes(filler, pattern[j], n)]
    right_blockers_m = [j + 1 for j in right_outer if not matrix_commutes(filler, pattern[j], n)]

    left_free = not left_blockers_m
    right_free = not right_blockers_m
    if left_free and right_free:
        cost: int | None = min(k, length - k)
    elif left_free:
        cost = k
    elif right_free:
        cost = length - k
    else:
        cost = None
    return {
        "k": k, "L": length,
        "premise_engine": int(premise_engine),
        "premise_matrix": int(premise_matrix),
        "premise_ok": int(premise_engine and premise_matrix),
        "left_blockers": ";".join(str(v) for v in left_blockers),
        "right_blockers": ";".join(str(v) for v in right_blockers),
        "left_blockers_matrix": ";".join(str(v) for v in left_blockers_m),
        "right_blockers_matrix": ";".join(str(v) for v in right_blockers_m),
        "has_outer_blocker": int(bool(left_blockers_m or right_blockers_m)),
        "left_free": int(left_free),
        "right_free": int(right_free),
        "predicted_exchanges": "" if cost is None else cost,
        "predicted_depth": "" if cost is None else 1 + cost,
        "h_prime": 1 + min(k, length - k),
    }


def build_listing_with_filler(ops, gap_index: int, filler: StateGate,
                              num_qubits: int) -> tuple[tuple[StateGate, ...], int, list[int]]:
    gates: list[StateGate] = []
    pattern_positions: list[int] = []
    for index, (name, qubits, angle) in enumerate(ops):
        pattern_positions.append(len(gates))
        gates.append(StateGate(name, qubits, angle))
        if index == gap_index:
            gates.append(filler)
    return tuple(gates), num_qubits, pattern_positions


def filler_candidates(rule: dict[str, Any]) -> list[StateGate]:
    num_qubits = int(rule["source"]["num_qubits"])
    used = {int(q) for op in rule["source"]["operations"] for q in op["qubits"]}
    qubits = sorted(used | {num_qubits})
    out: list[StateGate] = []
    for name in FILLER_NAMES:
        for qubit in qubits:
            angle = FILLER_ANGLE if name == "rz" else None
            out.append(StateGate(name, (qubit,), angle))
    return out


def oracle_n(num_qubits: int) -> int:
    return int(num_qubits) + 1


def filler_label(filler: StateGate, num_qubits: int) -> str:
    where = "ancilla" if filler.qubits[0] >= num_qubits else "rule_qubit"
    return f"{filler.name}@{filler.qubits[0]}:{where}"


def predicted_class(row: dict[str, Any]) -> str:
    if not row["premise_ok"]:
        return "PREMISE_VIOLATED"
    if not row["has_outer_blocker"]:
        return "NO_OUTER_BLOCKER"
    left_free, right_free = bool(row["left_free"]), bool(row["right_free"])
    k, length = int(row["gap_k"]), int(row["L"])
    if not left_free and not right_free:
        return "BOTH_BLOCKED"
    blocked_length = (length - k) if left_free else k
    return "SHORTER_SIDE_BLOCKED" if blocked_length < length - blocked_length else "LONGER_SIDE_BLOCKED"


ENUM_FIELDS = [
    "rule_id", "L", "gap_k", "filler", "filler_name", "filler_qubit", "filler_site",
    "num_qubits", "premise_engine", "premise_matrix", "premise_ok",
    "left_blockers", "right_blockers", "left_blockers_matrix", "right_blockers_matrix",
    "has_outer_blocker", "left_free", "right_free",
    "predicted_exchanges", "predicted_depth", "h_prime", "predicted_class",
]


def enumerate_placements() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in load_rules():
        ops = source_ops(rule)
        num_qubits = int(rule["source"]["num_qubits"])
        for gap_index in range(len(ops) - 1):
            for filler in filler_candidates(rule):
                info = analyse_placement(ops, gap_index, filler, oracle_n(num_qubits))
                row = {
                    "rule_id": rule["rule_id"], "L": info["L"], "gap_k": info["k"],
                    "filler": filler_label(filler, num_qubits),
                    "filler_name": filler.name, "filler_qubit": filler.qubits[0],
                    "filler_site": "ancilla" if filler.qubits[0] >= num_qubits else "rule_qubit",
                    "num_qubits": num_qubits,
                    "premise_engine": info["premise_engine"],
                    "premise_matrix": info["premise_matrix"],
                    "premise_ok": info["premise_ok"],
                    "left_blockers": info["left_blockers"],
                    "right_blockers": info["right_blockers"],
                    "left_blockers_matrix": info["left_blockers_matrix"],
                    "right_blockers_matrix": info["right_blockers_matrix"],
                    "has_outer_blocker": info["has_outer_blocker"],
                    "left_free": info["left_free"], "right_free": info["right_free"],
                    "predicted_exchanges": info["predicted_exchanges"],
                    "predicted_depth": info["predicted_depth"],
                    "h_prime": info["h_prime"],
                }
                row["predicted_class"] = predicted_class(row)
                rows.append(row)
    return rows


def select_instances(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keep = [r for r in rows
            if r["premise_ok"] == 1 and r["has_outer_blocker"] == 1
            and int(r["L"]) in CERTIFY_LENGTHS]
    best: dict[tuple[str, int], dict[str, Any]] = {}
    for row in keep:
        key = (row["rule_id"], int(row["gap_k"]))
        rank = CLASS_PRIORITY.index(row["predicted_class"])
        current = best.get(key)
        if current is None or rank < CLASS_PRIORITY.index(current["predicted_class"]):
            best[key] = row
    return sorted(best.values(), key=lambda r: (r["rule_id"], int(r["gap_k"])))


# -------------------------------------------------------------------- certify
AUDIT_FIELDS = [
    "instance_id", "rule_id", "L", "gap_k", "gaps", "filler", "filler_name", "filler_qubit",
    "filler_site", "num_qubits", "gates", "h_prime", "predicted_depth", "predicted_class",
    "premise_engine", "premise_matrix", "premise_ok", "has_outer_blocker",
    "left_blockers_matrix", "right_blockers_matrix",
    "oracle_matrix_reachable", "oracle_matrix_contiguous", "oracle_matrix_min_swaps",
    "oracle_engine_reachable", "oracle_engine_contiguous", "oracle_engine_min_swaps",
    "oracle_contiguous_reachable",
    "root_actions", "root_reducing", "root_reducing_rules",
    "status_h_minus_1", "depth_h_minus_1", "status_h", "depth_h",
    "status_h_plus_1", "depth_h_plus_1", "status_h_plus_2", "depth_h_plus_2",
    "baseline_cost", "best_cost", "resource_status", "exactness_status",
    "states_seen", "expanded", "pruned", "closing_rule", "isolated", "classification",
]

NEG_FIELDS = [
    "instance_id", "rule_id", "L", "gap_k", "gaps", "blocked_filler", "blocked_predicted_depth",
    "h_prime", "control_filler", "control_status_h", "control_depth_h",
    "control_status_h_plus_1", "control_depth_h_plus_1", "control_best_cost",
    "control_resource_status", "control_exactness_status", "control_states_seen",
    "control_expanded", "control_pruned", "control_closing_rule", "control_within_bound",
    "verdict",
]


def _search(state: LandscapeState, horizons: tuple[int, ...]) -> dict[str, dict[str, Any]]:
    return search_landscape_horizons_compact(
        state, RULE_LIBRARY, horizons, state_budget=STATE_BUDGET,
        rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET_SECONDS)


def _closing_rule(result: dict[str, Any]) -> str:
    path = [a for a in ((result.get("witnesses") or {}).get("escape") or []) if isinstance(a, dict)]
    closing = [a for a in path if int(a.get("cost_delta", 0)) < 0]
    return str(closing[-1].get("rule_id", "")) if closing else ""


def certify_one(job: dict[str, Any]) -> dict[str, Any]:
    rule = job["rule"]
    ops = source_ops(rule)
    num_qubits = int(rule["source"]["num_qubits"])
    gap_index = int(job["gap_k"]) - 1
    filler = StateGate(job["filler_name"], (int(job["filler_qubit"]),),
                       FILLER_ANGLE if job["filler_name"] == "rz" else None)
    gates, _, pattern_positions = build_listing_with_filler(ops, gap_index, filler, num_qubits)
    n = oracle_n(num_qubits)
    state = LandscapeState(n, gates)

    reachable_m, contiguous_m, swaps_m = exchange_only_reachable_contiguous(
        gates, pattern_positions, n, use_matrix=True)
    reachable_e, contiguous_e, swaps_e = exchange_only_reachable_contiguous(
        gates, pattern_positions, n, use_matrix=False)

    root_actions = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
    cheaper = [a for a in root_actions if a.cost_delta < 0]

    h_prime = int(job["h_prime"])
    horizons = tuple(range(max(1, h_prime - 1), h_prime + 3))
    results = _search(state, horizons)

    def cell(horizon: int) -> tuple[str, Any]:
        res = results.get(str(horizon), {})
        return str(res.get("status", "")), res.get("escape_depth")

    st_m1, dp_m1 = cell(max(1, h_prime - 1))
    st_0, dp_0 = cell(h_prime)
    st_p1, dp_p1 = cell(h_prime + 1)
    st_p2, dp_p2 = cell(h_prime + 2)

    top = results.get(str(h_prime + 2), {})
    exact_top = str(top.get("status", "")).startswith("EXACT")
    depth_top = dp_p2
    if not job["premise_ok"]:
        classification = "PREMISE_VIOLATED"
    elif not exact_top:
        classification = "TRUNCATED"
    elif depth_top is None or int(depth_top) > h_prime:
        classification = "PREMISE_OK_BOUND_VIOLATED"
    else:
        classification = "PREMISE_OK_BOUND_HOLDS"

    gaps = [0] * (len(ops) - 1)
    gaps[gap_index] = 1
    return {
        "instance_id": job["instance_id"], "rule_id": rule["rule_id"], "L": len(ops),
        "gap_k": int(job["gap_k"]), "gaps": ";".join(str(g) for g in gaps),
        "filler": filler_label(filler, num_qubits), "filler_name": filler.name,
        "filler_qubit": filler.qubits[0], "filler_site": job["filler_site"],
        "num_qubits": n, "gates": len(gates), "h_prime": h_prime,
        "predicted_depth": job["predicted_depth"], "predicted_class": job["predicted_class"],
        "premise_engine": job["premise_engine"], "premise_matrix": job["premise_matrix"],
        "premise_ok": job["premise_ok"], "has_outer_blocker": job["has_outer_blocker"],
        "left_blockers_matrix": job["left_blockers_matrix"],
        "right_blockers_matrix": job["right_blockers_matrix"],
        "oracle_matrix_reachable": reachable_m, "oracle_matrix_contiguous": contiguous_m,
        "oracle_matrix_min_swaps": "" if swaps_m is None else swaps_m,
        "oracle_engine_reachable": reachable_e, "oracle_engine_contiguous": contiguous_e,
        "oracle_engine_min_swaps": "" if swaps_e is None else swaps_e,
        "oracle_contiguous_reachable": int(contiguous_m > 0),
        "root_actions": len(root_actions), "root_reducing": len(cheaper),
        "root_reducing_rules": ";".join(sorted({a.rule_id for a in cheaper})),
        "status_h_minus_1": st_m1, "depth_h_minus_1": "" if dp_m1 is None else dp_m1,
        "status_h": st_0, "depth_h": "" if dp_0 is None else dp_0,
        "status_h_plus_1": st_p1, "depth_h_plus_1": "" if dp_p1 is None else dp_p1,
        "status_h_plus_2": st_p2, "depth_h_plus_2": "" if dp_p2 is None else dp_p2,
        "baseline_cost": top.get("baseline_cost", ""), "best_cost": top.get("best_cost", ""),
        "resource_status": top.get("resource_status", ""),
        "exactness_status": top.get("exactness_status", ""),
        "states_seen": top.get("states_seen", ""),
        "expanded": top.get("expanded", ""),
        "pruned": top.get("pruned", ""),
        "closing_rule": _closing_rule(top),
        "isolated": int(not cheaper),
        "classification": classification,
    }


def negative_one(job: dict[str, Any]) -> dict[str, Any]:
    rule = job["rule"]
    ops = source_ops(rule)
    num_qubits = int(rule["source"]["num_qubits"])
    gap_index = int(job["gap_k"]) - 1
    control = StateGate("h", (num_qubits,), None)
    gates, _, _ = build_listing_with_filler(ops, gap_index, control, num_qubits)
    n = oracle_n(num_qubits)
    state = LandscapeState(n, gates)
    h_prime = int(job["h_prime"])
    results = _search(state, (h_prime, h_prime + 1))
    res_h = results.get(str(h_prime), {})
    res_p1 = results.get(str(h_prime + 1), {})
    depth_h = res_h.get("escape_depth")
    return {
        "instance_id": job["instance_id"], "rule_id": rule["rule_id"], "L": len(ops),
        "gap_k": int(job["gap_k"]), "gaps": job["gaps"],
        "blocked_filler": job["filler"], "blocked_predicted_depth": job["predicted_depth"],
        "h_prime": h_prime, "control_filler": filler_label(control, num_qubits),
        "control_status_h": str(res_h.get("status", "")),
        "control_depth_h": "" if depth_h is None else depth_h,
        "control_status_h_plus_1": str(res_p1.get("status", "")),
        "control_depth_h_plus_1": "" if res_p1.get("escape_depth") is None
                                  else res_p1.get("escape_depth"),
        "control_best_cost": res_p1.get("best_cost", ""),
        "control_resource_status": res_p1.get("resource_status", ""),
        "control_exactness_status": res_p1.get("exactness_status", ""),
        "control_states_seen": res_p1.get("states_seen", ""),
        "control_expanded": res_p1.get("expanded", ""),
        "control_pruned": res_p1.get("pruned", ""),
        "control_closing_rule": _closing_rule(res_p1),
        "control_within_bound": int(depth_h is not None and int(depth_h) <= h_prime),
        "verdict": (
            "CONTROL_TRUNCATED" if not str(res_h.get("status", "")).startswith("EXACT")
            else "CONTROL_BOUND_RESTORED" if depth_h is not None and int(depth_h) <= h_prime
            else "CONTROL_BOUND_STILL_VIOLATED"),
    }


# -------------------------------------------------------------- domain/construct
DOMAIN_FIELDS = [
    "source", "rule_id", "L", "gaps", "fillers", "all_fillers_commute_all_pattern",
    "engine_matrix_agree", "note",
]

CONSTRUCTION_FIELDS = [
    "source", "rule_id", "L", "gaps", "strong_condition_ok", "swaps_required",
    "swaps_performed", "all_swaps_legal", "pattern_contiguous_after",
    "pattern_order_preserved", "matches_H_prime_minus_1", "oracle_min_swaps", "note",
]


def bubble_construction(gates: tuple[StateGate, ...], pattern_positions: list[int],
                        n: int) -> dict[str, Any]:
    length = len(pattern_positions)
    order = list(range(len(gates)))
    position_of = {label: index for index, label in enumerate(order)}
    filler_of_gap: dict[int, list[int]] = {}
    for k in range(1, length):
        lo, hi = pattern_positions[k - 1], pattern_positions[k]
        filler_of_gap[k] = list(range(lo + 1, hi))

    swaps = 0
    legal = True

    def swap_at(index: int) -> None:
        nonlocal swaps, legal
        a, b = order[index], order[index + 1]
        if not matrix_commutes(gates[a], gates[b], n):
            legal = False
        order[index], order[index + 1] = b, a
        position_of[a], position_of[b] = index + 1, index
        swaps += 1

    left_gaps = [k for k in range(1, length) if k <= length - k]
    right_gaps = [k for k in range(1, length) if k > length - k]

    for k in left_gaps:
        s1 = pattern_positions[0]
        for filler in filler_of_gap[k]:
            while position_of[filler] > position_of[s1] - 1:
                swap_at(position_of[filler] - 1)
    for k in reversed(right_gaps):
        s_last = pattern_positions[-1]
        for filler in reversed(filler_of_gap[k]):
            while position_of[filler] < position_of[s_last] + 1:
                swap_at(position_of[filler])

    final_positions = sorted(position_of[p] for p in pattern_positions)
    contiguous = final_positions == list(range(final_positions[0], final_positions[0] + length))
    order_preserved = all(
        position_of[pattern_positions[i]] < position_of[pattern_positions[i + 1]]
        for i in range(length - 1))
    return {"swaps_performed": swaps, "all_swaps_legal": int(legal),
            "pattern_contiguous_after": int(contiguous),
            "pattern_order_preserved": int(order_preserved)}


def _domain_population() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    frozen = [r for r in read_csv(D1) if r["corrected_depth"] != ""]
    e116 = [r for r in read_csv(D3) if r["verdict"] == "ISOLATED_MATCH"]
    return frozen, e116


def build_domain_and_construction() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    frozen, e116 = _domain_population()
    rules = {rule["rule_id"]: rule for rule in load_rules()}
    domain_rows: list[dict[str, Any]] = []
    construction_rows: list[dict[str, Any]] = []
    for source, group in (("round2_frozen_2026-12-01", frozen),
                          ("e116_isolated_match_2026-12-03", e116)):
        for record in group:
            rule = rules.get(record["rule_id"])
            if rule is None:
                domain_rows.append({
                    "source": source, "rule_id": record["rule_id"], "L": record["L"],
                    "gaps": record["gaps"], "fillers": "",
                    "all_fillers_commute_all_pattern": "", "engine_matrix_agree": "",
                    "note": "RULE_NOT_IN_SELECTION"})
                continue
            gaps = tuple(int(v) for v in record["gaps"].split(";"))
            ops = source_ops(rule)
            pattern = [StateGate(name, qubits, angle) for name, qubits, angle in ops]
            gates, num_qubits = e110.build_listing(rule, gaps)
            n = oracle_n(num_qubits)
            pattern_positions: list[int] = []
            fillers: list[StateGate] = []
            cursor = 0
            for index in range(len(ops)):
                pattern_positions.append(cursor)
                cursor += 1
                for _ in range(gaps[index] if index < len(gaps) else 0):
                    fillers.append(gates[cursor])
                    cursor += 1
            ok_engine = all(engine_commutes(f, s) for f in fillers for s in pattern)
            ok_matrix = all(matrix_commutes(f, s, n) for f in fillers for s in pattern)
            domain_rows.append({
                "source": source, "rule_id": record["rule_id"], "L": len(ops),
                "gaps": record["gaps"],
                "fillers": ";".join(f"{f.name}@{f.qubits[0]}" for f in fillers),
                "all_fillers_commute_all_pattern": int(ok_engine and ok_matrix),
                "engine_matrix_agree": int(ok_engine == ok_matrix), "note": ""})
            result = bubble_construction(gates, pattern_positions, n)
            _, _, min_swaps = exchange_only_reachable_contiguous(
                gates, pattern_positions, n, use_matrix=True)
            required = corrected_exchanges(gaps)
            construction_rows.append({
                "source": source, "rule_id": record["rule_id"], "L": len(ops),
                "gaps": record["gaps"],
                "strong_condition_ok": int(ok_engine and ok_matrix),
                "swaps_required": required,
                "swaps_performed": result["swaps_performed"],
                "all_swaps_legal": result["all_swaps_legal"],
                "pattern_contiguous_after": result["pattern_contiguous_after"],
                "pattern_order_preserved": result["pattern_order_preserved"],
                "matches_H_prime_minus_1": int(result["swaps_performed"] == required),
                "oracle_min_swaps": "" if min_swaps is None else min_swaps,
                "note": "" if min_swaps is None or min_swaps == required
                        else "ORACLE_BELOW_CONSTRUCTION"})
    return domain_rows, construction_rows


# ----------------------------------------------------------------------- main
def build_protocol(n_rules: int, by_length: dict[str, int]) -> dict[str, Any]:
    return {
        "experiment_id": EXPERIMENT_ID,
        "round": 32,
        "worker": "w4-repro",
        "question": ("Is the T-10' UPPER BOUND depth <= H' = 1 + sum_k g_k*min(k,L-k) valid under "
                    "its own stated hypothesis (every filler in gap k commutes with s_k and "
                    "s_{k+1})?  If not, is the loophole non-empty on the frozen rule library?"),
        "supersedes": {
            "round30_driver": "docs/review/science_boost/2026-12-07_w1_theory/w1_premise_audit.py",
            "round30_formal_driver": "scripts/e123_t10prime_premise_audit.py",
            "note": ("round 30 wrote into a shared output root (W6b A3) and used "
                     "time_budget_seconds=60.0, which broke the declared determinism; v20 uses "
                     "one output directory per run and a state-budget-only limit"),
        },
        "rule_selection": {
            "path": str(RULE_LIBRARY.relative_to(ROOT)).replace("\\", "/"),
            "filters": {"rule_family": "quartz_v1", "symbolic_status": "PASS",
                        "cost_delta": "< 0", "source_gate_count": ">= 3"},
            "selected": n_rules,
            "by_length": by_length,
            "ordering": "rule_id ascending",
        },
        "instance_construction": {
            "listing": ("the rule's own source word (pattern) in order, with exactly ONE filler "
                        "spliced into exactly ONE gap (all other gaps empty)"),
            "filler_gate_set": list(FILLER_NAMES),
            "filler_qubits": "every qubit used by the rule, plus one fresh ancilla",
            "filler_angle": FILLER_ANGLE,
        },
        "premise": {
            "T10prime_as_stated": "filler in gap k commutes with s_k and with s_{k+1}",
            "commutation_primary": "engine predicate src.optimisation.certified_landscape._commutes",
            "commutation_cross_check": "exact unitary matrices (qiskit Operator), atol 1e-10",
            "premise_ok": "both agree",
            "outer_gate": "s_j with j <= k-1 or j >= k+2",
            "has_outer_blocker": "at least one outer gate does not commute (matrix oracle)",
        },
        "certification": {
            "scope": f"complete (rule_id, gap k) stratum with L in {list(CERTIFY_LENGTHS)}",
            "scope_note": ("v21 (round 32) supersedes v20: complete stratum for L in "
                           "[3, 4, 5]; v20 sealed only L<=4 because of a one-worker CPU budget"),
            "oracle_A": ("own exhaustive BFS over orderings under adjacent commuting swaps; "
                         "adjacency from exact unitaries and, separately, from the engine "
                         "predicate; does NOT reuse iter_legal_actions / _exchange_actions"),
            "oracle_B": {
                "function": "search_landscape_horizons_compact",
                "rule_scope": RULE_SCOPE,
                "horizons": "H'-1, H', H'+1, H'+2 (single BFS to H'+2)",
                "state_budget": STATE_BUDGET,
                "time_budget_seconds": TIME_BUDGET_SECONDS,
                "time_budget_note": ("None on purpose: a wall-clock limit makes the run "
                                     "non-deterministic (r30 defect)"),
            },
        },
        "classification": {
            "PREMISE_VIOLATED": "premise_ok == 0; excluded from every denominator",
            "PREMISE_OK_BOUND_VIOLATED": ("premise_ok == 1 and (engine escape_depth empty at H'+2 "
                                          "with an EXACT status, or escape_depth > H')"),
            "PREMISE_OK_BOUND_HOLDS": "premise_ok == 1 and engine escape_depth <= H'",
            "TRUNCATED": "premise_ok == 1 but the engine status is not EXACT*; reported, not scored",
        },
        "negative_probe": {
            "construction": ("same rule, same gap, filler replaced by 'h' on a fresh ancilla "
                             "(commutes with every pattern gate)"),
            "expectation": "engine escape_depth <= H' (the bound must come back)",
        },
        "applicability_domain": {
            "population": ("127 frozen round-2 rows with a measured depth + 416 E116 "
                           "ISOLATED_MATCH rows"),
            "test": "every filler of the reconstructed listing commutes with all L pattern gates",
        },
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall clock",
            "manifest": "sha256 of every FILE in the output directory except MANIFEST.json",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    rules = load_rules()
    by_length = {str(k): v for k, v in sorted(Counter(len(source_ops(r)) for r in rules).items())}
    protocol = build_protocol(len(rules), by_length)
    write_json(out / "protocol.json", protocol)
    print("[protocol]", out / "protocol.json", sha256_file(out / "protocol.json"))

    enum_rows = enumerate_placements()
    write_csv(out / "premise_enumeration.csv", enum_rows, ENUM_FIELDS)
    print("[enumerate]", len(enum_rows), "placements")

    selected = select_instances(enum_rows)
    by_id = {rule["rule_id"]: rule for rule in rules}
    jobs = []
    for index, row in enumerate(selected):
        job = dict(row)
        job["rule"] = by_id[row["rule_id"]]
        job["instance_id"] = f"I{index:04d}"
        gaps = [0] * (int(row["L"]) - 1)
        gaps[int(row["gap_k"]) - 1] = 1
        job["gaps"] = ";".join(str(g) for g in gaps)
        jobs.append(job)
    write_json(out / "certify_selection.json", {
        "certified_lengths": list(CERTIFY_LENGTHS),
        "class_priority": list(CLASS_PRIORITY),
        "selected": len(jobs),
        "instance_ids": [job["instance_id"] for job in jobs],
    })
    print("[select]", len(jobs), "instances, L <=", max(CERTIFY_LENGTHS))

    audit = [certify_one(job) for job in jobs]
    write_csv(out / "premise_audit.csv", audit, AUDIT_FIELDS)
    print("[certify]", len(audit), "rows",
          dict(sorted(Counter(r["classification"] for r in audit).items())))

    negative = [negative_one(job) for job in jobs]
    write_csv(out / "negative_probe.csv", negative, NEG_FIELDS)
    print("[negative]", dict(sorted(Counter(r["verdict"] for r in negative).items())))

    domain_rows, construction_rows = build_domain_and_construction()
    write_csv(out / "applicability_domain.csv", domain_rows, DOMAIN_FIELDS)
    write_csv(out / "construction_check.csv", construction_rows, CONSTRUCTION_FIELDS)
    print("[domain]", len(domain_rows), "rows; [construction]", len(construction_rows), "rows")

    # ---------------------------------------------------------------- summary
    enum_csv = read_csv(out / "premise_enumeration.csv")
    audit_csv = read_csv(out / "premise_audit.csv")
    neg_csv = read_csv(out / "negative_probe.csv")
    dom_csv = read_csv(out / "applicability_domain.csv")
    con_csv = read_csv(out / "construction_check.csv")

    keep = [r for r in enum_csv if r["premise_ok"] == "1" and r["has_outer_blocker"] == "1"]
    keep_scope = [r for r in keep if int(r["L"]) in CERTIFY_LENGTHS]
    violated = [r for r in audit_csv if r["classification"] == "PREMISE_OK_BOUND_VIOLATED"]
    holds = [r for r in audit_csv if r["classification"] == "PREMISE_OK_BOUND_HOLDS"]
    truncated = [r for r in audit_csv if r["classification"] == "TRUNCATED"]

    summary: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "round": 32,
        "worker": "w4-repro",
        "question": "Is the T-10' upper bound depth <= H' valid under its own stated hypothesis?",
        "scope": {
            "certified_lengths": list(CERTIFY_LENGTHS),
            "l5_stratum_certified": False,
        },
        "enumeration": {
            "rules_selected": len({r["rule_id"] for r in enum_csv}),
            "placements_enumerated": len(enum_csv),
            "premise_ok": sum(1 for r in enum_csv if r["premise_ok"] == "1"),
            "premise_engine_matrix_disagree": sum(
                1 for r in enum_csv if r["premise_engine"] != r["premise_matrix"]),
            "premise_ok_and_outer_blocked": len(keep),
            "premise_ok_and_outer_blocked_rules": len({r["rule_id"] for r in keep}),
            "premise_ok_and_outer_blocked_by_L": dict(sorted(Counter(r["L"] for r in keep).items())),
            "premise_ok_and_outer_blocked_by_class": dict(
                sorted(Counter(r["predicted_class"] for r in keep).items())),
            "analytic_bound_violation_predicted": sum(
                1 for r in keep
                if r["predicted_depth"] == "" or int(r["predicted_depth"]) > int(r["h_prime"])),
            "analytic_bound_violation_rules": len({
                r["rule_id"] for r in keep
                if r["predicted_depth"] == "" or int(r["predicted_depth"]) > int(r["h_prime"])}),
        },
        "certification": {
            "certified": len(audit_csv),
            "certified_pairs_in_scope": len({(r["rule_id"], r["gap_k"]) for r in keep_scope}),
            "isolated": sum(1 for r in audit_csv if r["isolated"] == "1"),
            "PREMISE_OK_BOUND_VIOLATED": len(violated),
            "PREMISE_OK_BOUND_HOLDS": len(holds),
            "TRUNCATED": len(truncated),
            "PREMISE_VIOLATED": sum(1 for r in audit_csv
                                    if r["classification"] == "PREMISE_VIOLATED"),
            "violated_by_L": dict(sorted(Counter(r["L"] for r in violated).items())),
            "violated_by_class": dict(sorted(Counter(r["predicted_class"] for r in violated).items())),
            "violated_rules": len({r["rule_id"] for r in violated}),
            "violated_no_escape_at_all": sum(1 for r in violated if r["depth_h_plus_2"] == ""),
            "violated_depth_gt_h_prime": sum(
                1 for r in violated
                if r["depth_h_plus_2"] != "" and int(r["depth_h_plus_2"]) > int(r["h_prime"])),
            "violated_all_isolated": sum(1 for r in violated if r["isolated"] == "1"),
            "oracle_reachability_agreement": sum(
                1 for r in audit_csv
                if (r["oracle_matrix_contiguous"] != "0") == (r["oracle_engine_contiguous"] != "0")),
            "oracle_unreachable_and_violated": sum(
                1 for r in violated if r["oracle_contiguous_reachable"] == "0"),
            "violated_examples": [
                {k: r[k] for k in ("instance_id", "rule_id", "L", "gap_k", "gaps", "filler",
                                   "h_prime", "predicted_depth", "status_h", "depth_h",
                                   "status_h_plus_2", "depth_h_plus_2",
                                   "oracle_matrix_contiguous", "root_reducing")}
                for r in violated[:25]],
        },
        "negative_probe": {
            "n": len(neg_csv),
            "verdicts": dict(sorted(Counter(r["verdict"] for r in neg_csv).items())),
            "bound_restored": sum(1 for r in neg_csv if r["verdict"] == "CONTROL_BOUND_RESTORED"),
            "still_violated": [r["instance_id"] for r in neg_csv
                               if r["verdict"] == "CONTROL_BOUND_STILL_VIOLATED"],
        },
        "applicability_domain": {
            "population": len(dom_csv),
            "in_stronger_condition": sum(
                1 for r in dom_csv if r["all_fillers_commute_all_pattern"] == "1"),
            "not_in_stronger_condition": sum(
                1 for r in dom_csv if r["all_fillers_commute_all_pattern"] == "0"),
            "unknown": sum(1 for r in dom_csv if r["all_fillers_commute_all_pattern"] == ""),
            "by_source": {s: sum(1 for r in dom_csv if r["source"] == s)
                          for s in sorted({r["source"] for r in dom_csv})},
        },
        "construction_check": {
            "rows": len(con_csv),
            "strong_condition_ok": sum(1 for r in con_csv if r["strong_condition_ok"] == "1"),
            "swaps_equal_sum_g_min": sum(1 for r in con_csv if r["matches_H_prime_minus_1"] == "1"),
            "all_swaps_legal": sum(1 for r in con_csv if r["all_swaps_legal"] == "1"),
            "pattern_contiguous_after": sum(1 for r in con_csv
                                           if r["pattern_contiguous_after"] == "1"),
            "pattern_order_preserved": sum(1 for r in con_csv
                                          if r["pattern_order_preserved"] == "1"),
            "oracle_min_swaps_equals_required": sum(
                1 for r in con_csv
                if r["oracle_min_swaps"] != "" and int(r["oracle_min_swaps"]) == int(r["swaps_required"])),
            "oracle_min_swaps_below_required": sum(
                1 for r in con_csv
                if r["oracle_min_swaps"] != "" and int(r["oracle_min_swaps"]) < int(r["swaps_required"])),
        },
    }

    checks = {
        "every_audited_instance_has_premise_ok": all(r["premise_ok"] == "1" for r in audit_csv),
        "every_audited_instance_has_outer_blocker": all(r["has_outer_blocker"] == "1"
                                                        for r in audit_csv),
        "every_audited_instance_has_a_classification": all(r["classification"] for r in audit_csv),
        "every_audited_instance_has_exactness_status": all(r["exactness_status"] for r in audit_csv),
        "every_audited_instance_has_states_seen": all(r["states_seen"] != "" for r in audit_csv),
        "oracle_and_engine_agree_on_reachability": all(
            (r["oracle_matrix_contiguous"] != "0") == (r["oracle_engine_contiguous"] != "0")
            for r in audit_csv),
        "oracle_min_swaps_never_beats_prediction": all(
            r["oracle_matrix_min_swaps"] == "" or r["predicted_depth"] == ""
            or int(r["oracle_matrix_min_swaps"]) + 1 <= int(r["predicted_depth"])
            for r in audit_csv),
        "no_violation_without_exact_status": all(r["status_h_plus_2"].startswith("EXACT")
                                                 for r in violated),
        "negative_probe_covers_every_audited_instance": len(neg_csv) == len(audit_csv),
        "negative_probe_restores_bound_where_predicted": all(
            r["verdict"] != "CONTROL_BOUND_STILL_VIOLATED" for r in neg_csv),
        "domain_population_is_543": len(dom_csv) == 543,
        "enumeration_covers_every_selected_rule": len({r["rule_id"] for r in enum_csv}) == 210,
        "construction_optimal_on_every_domain_row": all(
            r["matches_H_prime_minus_1"] == "1" and r["all_swaps_legal"] == "1"
            and r["pattern_contiguous_after"] == "1" for r in con_csv),
        "certified_set_is_complete_within_scope": len(audit_csv) == len(
            {(r["rule_id"], r["gap_k"]) for r in keep_scope}),
        "time_budget_is_none": TIME_BUDGET_SECONDS is None,
    }
    summary["self_checks"] = checks
    summary["self_checks_passed"] = sum(1 for v in checks.values() if v)
    summary["self_checks_total"] = len(checks)
    summary["inputs"] = {
        "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)).replace("\\", "/"),
                         "sha256": sha256_file(RULE_LIBRARY)},
        "round2_instances": {"path": str(D1.relative_to(ROOT)).replace("\\", "/"),
                             "sha256": sha256_file(D1)},
        "e116_instances": {"path": str(D3.relative_to(ROOT)).replace("\\", "/"),
                           "sha256": sha256_file(D3)},
        "e110_driver": {"path": "scripts/e110_gap_sum_probe.py", "sha256": sha256_file(E110_PATH)},
    }
    summary["verdict"] = (
        "T-10' upper bound refuted on the frozen rule library under its own stated hypothesis "
        "(certified stratum L<=5)"
        if violated else
        "no certified violation inside the L<=4 stratum; the L=5 stratum was not re-certified")
    write_json(out / "summary.json", summary)

    write_json(out / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {path.name: sha256_file(path) for path in sorted(out.glob("*"))
                  if path.is_file() and path.name != "MANIFEST.json"},
    })
    print("[summary]", summary["self_checks_passed"], "/", summary["self_checks_total"])
    print("[verdict]", summary["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
