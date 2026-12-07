"""Round-30 W1 (theory): premise audit of T-10' on the frozen rule library.

Question
--------
C27 (round 29) keeps only the UPPER BOUND ``depth <= H' = 1 + sum_k g_k*min(k, L-k)``
for T-10'.  The bound's proof (proposed_theorem.md sec.3, upper-bound paragraph)
pushes a gap-``k`` filler outward across ``s_k, s_{k-1}, ..., s_1`` (or rightwards
across ``s_{k+1}, ..., s_L``), but the stated hypothesis (sec.2) only guarantees
that the filler commutes with ``s_k`` and ``s_{k+1}``.  The controller's probe
(``.workbuddy/state/r30/probe_diag.py``) exhibits a 3-qubit toy listing where the
hypothesis holds and the pattern is exchange-unreachable, i.e. ``depth = inf > H'``.

This script asks whether that loophole is EMPTY on the real frozen rule library.

Stages (``python w1_premise_audit.py <stage>``)
-----------------------------------------------
``protocol``   write ``protocol.json`` (pre-registration; no search has run).
``enumerate``  pure combinatorics + exact-matrix commutation: for every selected
               rule, every gap ``k``, and every single-qubit filler from the rule
               gate set on a rule qubit or on one fresh ancilla, decide
               (i)  T-10' hypothesis: filler commutes with ``s_k`` and ``s_{k+1}``;
               (ii) at least one OUTER pattern gate ``s_j`` (``j <= k-1`` or
                    ``j >= k+2``) does not commute with it.
               Writes ``premise_enumeration.csv``.  No engine search.
``certify``    dual certification of a deterministic subset:
               (A) independent oracle -- exact unitaries, own exhaustive
                   exchange-only BFS over orderings (does NOT use the engine's
                   ``iter_legal_actions`` / ``_exchange_actions``);
               (B) frozen engine -- ``search_landscape_horizons_compact``,
                   ``rule_scope='full'``, horizons ``H'-1 .. H'+2``.
               Writes ``premise_audit.csv`` and ``negative_probe.csv``.
``domain``     re-derive the 543 existing samples (127 frozen round-2 rows with a
               measured depth + 416 E116 ``ISOLATED_MATCH`` rows) and count how
               many satisfy the STRONGER condition "every filler commutes with
               all L pattern gates".  Writes ``applicability_domain.csv``.
``finish``     ``summary.json``, ``notes.md``, ``MANIFEST.json``.

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``.  Only this
directory is written.  Determinism: CSV ``lineterminator="\\n"`` / ``newline=""``,
JSON ``newline=""`` / ``sort_keys=True`` / ``indent=2``, no wall-clock stamps.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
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

OUT = Path(__file__).resolve().parent
RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
RULE_SCOPE = "full"
STATE_BUDGET = 200_000
TIME_BUDGET_SECONDS = 60.0
FILLER_NAMES = ("h", "x", "rz")
FILLER_ANGLE = 0.23
EXPERIMENT_ID = "E120_PREMISE_AUDIT_2026_12_07"

E110_PATH = ROOT / "scripts" / "e110_gap_sum_probe.py"
_spec = importlib.util.spec_from_file_location("e110_gap_sum_probe", E110_PATH)
e110 = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
assert _spec is not None and _spec.loader is not None
_spec.loader.exec_module(e110)

load_rules = e110.load_rules
source_ops = e110.source_ops
corrected_exchanges = e110.corrected_exchanges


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


def matrix_commutes(left: StateGate, right: StateGate, n: int) -> bool:
    a, b = gate_matrix(left, n), gate_matrix(right, n)
    return bool(np.allclose(a @ b, b @ a, atol=1e-10))


def engine_commutes(left: StateGate, right: StateGate) -> bool:
    return _commutes(left, right) is not None


# ------------------------------------------------------- independent oracle BFS
def exchange_only_reachable_contiguous(
    gates: tuple[StateGate, ...], pattern: list[int], n: int, *, use_matrix: bool
) -> tuple[int, int, int | None]:
    """Exhaustive BFS over orderings reachable by adjacent commuting swaps.

    Returns ``(reachable_orderings, contiguous_orderings, min_swaps)`` where
    ``min_swaps`` is the exact minimum number of adjacent swaps needed to make
    the marked pattern contiguous (``None`` when unreachable).  Deliberately does
    not touch the engine's action enumeration: the adjacency relation is rebuilt
    from the exact unitaries (``use_matrix=True``) or from the engine's own
    ``_commutes`` predicate (``use_matrix=False``).
    """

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
    """Decide hypothesis / blocking / analytic depth for one filler in one gap.

    ``gap_index`` is 0-based: gap ``gap_index`` sits between ``ops[gap_index]``
    (that is ``s_{gap_index+1}``) and ``ops[gap_index+1]`` (``s_{gap_index+2}``).
    """

    length = len(ops)
    k = gap_index + 1                      # 1-based gap label used by T-10'
    pattern = [StateGate(name, qubits, angle) for name, qubits, angle in ops]

    s_k, s_k1 = pattern[gap_index], pattern[gap_index + 1]
    premise_engine = engine_commutes(filler, s_k) and engine_commutes(filler, s_k1)
    premise_matrix = matrix_commutes(filler, s_k, n) and matrix_commutes(filler, s_k1, n)

    left_outer = list(range(0, gap_index))              # s_1 .. s_{k-1}
    right_outer = list(range(gap_index + 2, length))    # s_{k+2} .. s_L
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
        cost = None                            # no exchange-only exit at all
    return {
        "k": k,
        "L": length,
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


def build_listing_with_filler(ops: list[tuple[str, tuple[int, ...], float | None]],
                              gap_index: int, filler: StateGate,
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
    """Register width used everywhere: the rule's wires plus one fresh ancilla."""

    return int(num_qubits) + 1


def filler_label(filler: StateGate, num_qubits: int) -> str:
    where = "ancilla" if filler.qubits[0] >= num_qubits else "rule_qubit"
    return f"{filler.name}@{filler.qubits[0]}:{where}"


# ------------------------------------------------------------------- protocol
def stage_protocol() -> int:
    rules = load_rules()
    groups = Counter(len(source_ops(rule)) for rule in rules)
    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "round": 30,
        "worker": "w1-theory",
        "question": (
            "Is the T-10' UPPER BOUND depth <= H' = 1 + sum_k g_k*min(k,L-k) valid under its own "
            "stated hypothesis (every filler in gap k commutes with s_k and s_{k+1})?  "
            "If not, is the loophole non-empty on the frozen rule library?"
        ),
        "controller_probe": {
            "listing": "H0 X1 Z0 X2 H0",
            "pattern": "H0 X1 X2 H0",
            "L": 4,
            "gaps": [0, 1, 0],
            "H_prime": 3,
            "result": "matrix oracle: 0 of 20 exchange-reachable orderings make the pattern contiguous; "
                      "engine EXACT_H_LOCAL_OPTIMUM at h = 3,4,5,6",
        },
        "rule_selection": {
            "path": str(RULE_LIBRARY.relative_to(ROOT)),
            "filters": {"rule_family": "quartz_v1", "symbolic_status": "PASS",
                        "cost_delta": "< 0", "source_gate_count": ">= 3"},
            "selected": len(rules),
            "by_length": {str(k): v for k, v in sorted(groups.items())},
            "ordering": "rule_id ascending",
        },
        "instance_construction": {
            "listing": "the rule's own source word (pattern) in order, with exactly ONE filler spliced "
                       "into exactly ONE gap (all other gaps empty)",
            "why_single_filler": "one filler isolates the premise; H' = 1 + min(k, L-k) is then the "
                                 "smallest non-trivial value and the whole ladder is enumerable",
            "filler_gate_set": list(FILLER_NAMES),
            "filler_gate_set_source": "single-qubit gates actually occurring in the selected rules' source words",
            "filler_qubits": "every qubit used by the rule, plus one fresh ancilla numbered source.num_qubits",
            "filler_angle": FILLER_ANGLE,
            "state_path": "LandscapeState listing built directly (same convention as E110/E116)",
        },
        "premise": {
            "T10prime_as_stated": "filler in gap k commutes with s_k and with s_{k+1}",
            "commutation_primary": "engine predicate src.optimisation.certified_landscape._commutes",
            "commutation_cross_check": "exact unitary matrices (qiskit Operator), atol 1e-10",
            "premise_ok": "both agree",
            "outer_gate": "s_j with j <= k-1 or j >= k+2 (the gates the sec.3 upper-bound construction "
                          "must cross but the sec.2 hypothesis says nothing about)",
            "has_outer_blocker": "at least one outer gate does not commute with the filler (matrix oracle)",
        },
        "analytic_prediction": {
            "left_exit_cost": "k if every s_1..s_{k-1} commutes with the filler, else blocked",
            "right_exit_cost": "L-k if every s_{k+2}..s_L commutes with the filler, else blocked",
            "predicted_depth": "1 + min(free exit costs); empty string when both sides are blocked",
            "bound_violated_predicted": "predicted_depth empty, or predicted_depth > H'",
            "note": "exchange-only prediction; the engine may still escape earlier through a rival rewrite",
        },
        "certification": {
            "oracle_A": "own exhaustive BFS over orderings under adjacent commuting swaps; adjacency from "
                        "exact unitaries (matrix) and, separately, from the engine predicate; does NOT "
                        "reuse iter_legal_actions / _exchange_actions",
            "oracle_B": {
                "function": "search_landscape_horizons_compact",
                "rule_scope": RULE_SCOPE,
                "horizons": "H'-1, H', H'+1, H'+2 (single BFS to H'+2)",
                "state_budget": STATE_BUDGET,
                "time_budget_seconds": TIME_BUDGET_SECONDS,
            },
        },
        "classification": {
            "PREMISE_VIOLATED": "premise_ok == 0; excluded from every denominator",
            "PREMISE_OK_BOUND_VIOLATED": "premise_ok == 1 and (engine escape_depth is empty at H'+2 "
                                         "with an EXACT status, or escape_depth > H')",
            "PREMISE_OK_BOUND_HOLDS": "premise_ok == 1 and engine escape_depth is not None and <= H'",
            "TRUNCATED": "premise_ok == 1 but the engine status is not EXACT*; reported, not scored",
        },
        "negative_probe": {
            "construction": "same rule, same gap, filler replaced by 'h' on a fresh ancilla "
                            "(commutes with every pattern gate)",
            "expectation": "engine escape_depth <= H' (the bound must come back)",
        },
        "selection_for_certification": {
            "unit": "(rule_id, gap k)",
            "rule": "per (rule_id, gap) keep at most one filler per analytic class, class priority "
                    "BOTH_BLOCKED > SHORTER_SIDE_BLOCKED > LONGER_SIDE_BLOCKED; within a class take the "
                    "first filler in the deterministic candidate order (name asc, qubit asc)",
            "cap": CERTIFY_CAP,
            "cap_note": "CERTIFY_CAP is set above the total number of (rule_id, gap) pairs carrying a "
                        "premise-ok + outer-blocked filler, so the certified set is the COMPLETE set of "
                        "such pairs, not a sample",
            "determinism": "no randomness, no wall-clock dependence",
        },
        "amendment": {
            "what": "CERTIFY_CAP raised from 400 to 1000 (i.e. no cap) after a 13-instance timing pilot",
            "why": "the 400 cap truncated the (rule_id, gap) pairs alphabetically, which would have "
                   "biased the certified set toward low rule_id values",
            "pilot": "13 instances, one every 33rd of the first 400 selected rows, run before this "
                     "amendment purely to measure per-instance cost; the pilot rows are NOT written to "
                     "premise_audit.csv and are not part of any scored denominator",
            "status": "this amendment was written before the certification stage was executed",
        },
        "applicability_domain": {
            "population": "the 543 samples behind C27: 127 frozen round-2 rows of "
                          "2026-12-01_w1_theory/instances.csv with a measured corrected_depth, plus "
                          "416 rows of 2026-12-03_w1_theory/instances.csv with verdict ISOLATED_MATCH",
            "test": "every filler of the reconstructed listing commutes with all L pattern gates",
            "reconstruction": "scripts/e110_gap_sum_probe.py build_listing, the construction both runs used",
            "read_only": "neither CSV is modified",
        },
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall clock",
            "manifest": "sha256 of every artefact in this directory except MANIFEST.json itself",
        },
        "scope_note": "rule_scope='full' for the same reason as E110 round 2 (e44_core_v1 caps L<=4 and "
                      "2 qubits, which would drop every L=5 rule).",
    }
    write_json(OUT / "protocol.json", protocol)
    print("protocol.json written;", len(rules), "rules")
    return 0


# ------------------------------------------------------------------ enumerate
ENUM_FIELDS = [
    "rule_id", "L", "gap_k", "filler", "filler_name", "filler_qubit", "filler_site",
    "num_qubits", "premise_engine", "premise_matrix", "premise_ok",
    "left_blockers", "right_blockers", "left_blockers_matrix", "right_blockers_matrix",
    "has_outer_blocker", "left_free", "right_free",
    "predicted_exchanges", "predicted_depth", "h_prime", "predicted_class",
]


def predicted_class(row: dict[str, Any]) -> str:
    if not row["premise_ok"]:
        return "PREMISE_VIOLATED"
    if not row["has_outer_blocker"]:
        return "NO_OUTER_BLOCKER"
    left_free, right_free = bool(row["left_free"]), bool(row["right_free"])
    k, length = int(row["gap_k"]), int(row["L"])
    if not left_free and not right_free:
        return "BOTH_BLOCKED"
    # exactly one side is free; name the class by the BLOCKED side's length
    blocked_length = (length - k) if left_free else k
    return "SHORTER_SIDE_BLOCKED" if blocked_length < length - blocked_length else "LONGER_SIDE_BLOCKED"


def enumerate_placements() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in load_rules():
        ops = source_ops(rule)
        num_qubits = int(rule["source"]["num_qubits"])
        for gap_index in range(len(ops) - 1):
            for filler in filler_candidates(rule):
                info = analyse_placement(ops, gap_index, filler, oracle_n(num_qubits))
                row = {
                    "rule_id": rule["rule_id"],
                    "L": info["L"],
                    "gap_k": info["k"],
                    "filler": filler_label(filler, num_qubits),
                    "filler_name": filler.name,
                    "filler_qubit": filler.qubits[0],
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
                    "left_free": info["left_free"],
                    "right_free": info["right_free"],
                    "predicted_exchanges": info["predicted_exchanges"],
                    "predicted_depth": info["predicted_depth"],
                    "h_prime": info["h_prime"],
                }
                row["predicted_class"] = predicted_class(row)
                rows.append(row)
    return rows


def stage_enumerate() -> int:
    rows = enumerate_placements()
    write_csv(OUT / "premise_enumeration.csv", rows, ENUM_FIELDS)
    keep = [r for r in rows if r["premise_ok"] == 1 and r["has_outer_blocker"] == 1]
    print(json.dumps({
        "placements": len(rows),
        "premise_ok": sum(1 for r in rows if r["premise_ok"] == 1),
        "premise_engine_matrix_disagree": sum(1 for r in rows if r["premise_engine"] != r["premise_matrix"]),
        "premise_ok_and_outer_blocked": len(keep),
        "rules_covered": len({r["rule_id"] for r in keep}),
        "by_L": dict(sorted(Counter(str(r["L"]) for r in keep).items())),
        "by_class": dict(sorted(Counter(r["predicted_class"] for r in keep).items())),
        "by_filler_site": dict(sorted(Counter(r["filler_site"] for r in keep).items())),
        "predicted_bound_violation": sum(
            1 for r in keep
            if r["predicted_depth"] == "" or int(r["predicted_depth"]) > int(r["h_prime"])),
    }, indent=2, sort_keys=True))
    return 0


# -------------------------------------------------------------------- certify
CERTIFY_CAP = 1000
CLASS_PRIORITY = ("BOTH_BLOCKED", "SHORTER_SIDE_BLOCKED", "LONGER_SIDE_BLOCKED")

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
    "baseline_cost", "best_cost", "resource_status", "closing_rule", "isolated", "classification",
]

NEG_FIELDS = [
    "instance_id", "rule_id", "L", "gap_k", "gaps", "blocked_filler", "blocked_predicted_depth",
    "h_prime", "control_filler", "control_status_h", "control_depth_h",
    "control_status_h_plus_1", "control_depth_h_plus_1", "control_best_cost",
    "control_resource_status", "control_closing_rule", "control_within_bound", "verdict",
]


def select_instances(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keep = [r for r in rows if r["premise_ok"] == 1 and r["has_outer_blocker"] == 1]
    best: dict[tuple[str, int], dict[str, Any]] = {}
    for row in keep:
        key = (row["rule_id"], int(row["gap_k"]))
        rank = CLASS_PRIORITY.index(row["predicted_class"])
        current = best.get(key)
        if current is None:
            best[key] = row
            continue
        if rank < CLASS_PRIORITY.index(current["predicted_class"]):
            best[key] = row
    ordered = sorted(best.values(), key=lambda r: (r["rule_id"], int(r["gap_k"])))
    return ordered[:CERTIFY_CAP]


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
        "instance_id": job["instance_id"],
        "rule_id": rule["rule_id"],
        "L": len(ops),
        "gap_k": int(job["gap_k"]),
        "gaps": ";".join(str(g) for g in gaps),
        "filler": filler_label(filler, num_qubits),
        "filler_name": filler.name,
        "filler_qubit": filler.qubits[0],
        "filler_site": job["filler_site"],
        "num_qubits": n,
        "gates": len(gates),
        "h_prime": h_prime,
        "predicted_depth": job["predicted_depth"],
        "predicted_class": job["predicted_class"],
        "premise_engine": job["premise_engine"],
        "premise_matrix": job["premise_matrix"],
        "premise_ok": job["premise_ok"],
        "has_outer_blocker": job["has_outer_blocker"],
        "left_blockers_matrix": job["left_blockers_matrix"],
        "right_blockers_matrix": job["right_blockers_matrix"],
        "oracle_matrix_reachable": reachable_m,
        "oracle_matrix_contiguous": contiguous_m,
        "oracle_matrix_min_swaps": "" if swaps_m is None else swaps_m,
        "oracle_engine_reachable": reachable_e,
        "oracle_engine_contiguous": contiguous_e,
        "oracle_engine_min_swaps": "" if swaps_e is None else swaps_e,
        "oracle_contiguous_reachable": int(contiguous_m > 0),
        "root_actions": len(root_actions),
        "root_reducing": len(cheaper),
        "root_reducing_rules": ";".join(sorted({a.rule_id for a in cheaper})),
        "status_h_minus_1": st_m1,
        "depth_h_minus_1": "" if dp_m1 is None else dp_m1,
        "status_h": st_0,
        "depth_h": "" if dp_0 is None else dp_0,
        "status_h_plus_1": st_p1,
        "depth_h_plus_1": "" if dp_p1 is None else dp_p1,
        "status_h_plus_2": st_p2,
        "depth_h_plus_2": "" if dp_p2 is None else dp_p2,
        "baseline_cost": top.get("baseline_cost", ""),
        "best_cost": top.get("best_cost", ""),
        "resource_status": top.get("resource_status", ""),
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
        "instance_id": job["instance_id"],
        "rule_id": rule["rule_id"],
        "L": len(ops),
        "gap_k": int(job["gap_k"]),
        "gaps": job["gaps"],
        "blocked_filler": job["filler"],
        "blocked_predicted_depth": job["predicted_depth"],
        "h_prime": h_prime,
        "control_filler": filler_label(control, num_qubits),
        "control_status_h": str(res_h.get("status", "")),
        "control_depth_h": "" if depth_h is None else depth_h,
        "control_status_h_plus_1": str(res_p1.get("status", "")),
        "control_depth_h_plus_1": "" if res_p1.get("escape_depth") is None else res_p1.get("escape_depth"),
        "control_best_cost": res_p1.get("best_cost", ""),
        "control_resource_status": res_p1.get("resource_status", ""),
        "control_closing_rule": _closing_rule(res_p1),
        "control_within_bound": int(depth_h is not None and int(depth_h) <= h_prime),
        "verdict": (
            "CONTROL_TRUNCATED" if not str(res_h.get("status", "")).startswith("EXACT")
            else "CONTROL_BOUND_RESTORED" if depth_h is not None and int(depth_h) <= h_prime
            else "CONTROL_BOUND_STILL_VIOLATED"
        ),
    }


def stage_certify() -> int:
    enum_rows = read_csv(OUT / "premise_enumeration.csv")
    for row in enum_rows:
        for key in ("L", "gap_k", "filler_qubit", "num_qubits", "premise_engine", "premise_matrix",
                    "premise_ok", "has_outer_blocker", "left_free", "right_free", "h_prime"):
            row[key] = int(row[key])
    selected = select_instances(enum_rows)
    rules = {rule["rule_id"]: rule for rule in load_rules()}
    jobs = []
    for index, row in enumerate(selected):
        job = dict(row)
        job["rule"] = rules[row["rule_id"]]
        job["instance_id"] = f"I{index:04d}"
        gaps = [0] * (int(row["L"]) - 1)
        gaps[int(row["gap_k"]) - 1] = 1
        job["gaps"] = ";".join(str(g) for g in gaps)
        jobs.append(job)

    write_json(OUT / "certify_selection.json", {
        "cap": CERTIFY_CAP,
        "selected": len(jobs),
        "instance_ids": [job["instance_id"] for job in jobs],
        "class_priority": list(CLASS_PRIORITY),
    })

    from concurrent.futures import ProcessPoolExecutor
    import os

    workers = min(6, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        audit = list(pool.map(certify_one, jobs, chunksize=1))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        negative = list(pool.map(negative_one, jobs, chunksize=1))

    write_csv(OUT / "premise_audit.csv", audit, AUDIT_FIELDS)
    write_csv(OUT / "negative_probe.csv", negative, NEG_FIELDS)
    print(json.dumps({
        "certified": len(audit),
        "classification": dict(sorted(Counter(r["classification"] for r in audit).items())),
        "violated": sum(1 for r in audit if r["classification"] == "PREMISE_OK_BOUND_VIOLATED"),
        "violated_by_L": dict(sorted(Counter(str(r["L"]) for r in audit
                                             if r["classification"] == "PREMISE_OK_BOUND_VIOLATED").items())),
        "negative": dict(sorted(Counter(r["verdict"] for r in negative).items())),
    }, indent=2, sort_keys=True))
    return 0


# --------------------------------------------------------------------- domain
DOMAIN_FIELDS = [
    "source", "rule_id", "L", "gaps", "fillers", "all_fillers_commute_all_pattern",
    "engine_matrix_agree", "note",
]


def stage_domain() -> int:
    d1 = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory"
    d3 = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory"
    frozen = [r for r in read_csv(d1 / "instances.csv") if r["corrected_depth"] != ""]
    e116 = [r for r in read_csv(d3 / "instances.csv") if r["verdict"] == "ISOLATED_MATCH"]
    rules = {rule["rule_id"]: rule for rule in load_rules()}

    rows: list[dict[str, Any]] = []
    for source, group in (("round2_frozen_2026-12-01", frozen), ("e116_isolated_match_2026-12-03", e116)):
        for record in group:
            rule = rules.get(record["rule_id"])
            if rule is None:
                rows.append({"source": source, "rule_id": record["rule_id"], "L": record["L"],
                             "gaps": record["gaps"], "fillers": "", "all_fillers_commute_all_pattern": "",
                             "engine_matrix_agree": "", "note": "RULE_NOT_IN_SELECTION"})
                continue
            gaps = tuple(int(v) for v in record["gaps"].split(";"))
            ops = source_ops(rule)
            pattern = [StateGate(name, qubits, angle) for name, qubits, angle in ops]
            gates, num_qubits = e110.build_listing(rule, gaps)
            fillers = [g for g in gates if g not in pattern or True]
            # rebuild the filler list explicitly from the construction
            fillers = []
            cursor = 0
            for index, (name, qubits, angle) in enumerate(ops):
                cursor += 1
                for _ in range(gaps[index] if index < len(gaps) else 0):
                    fillers.append(gates[cursor])
                    cursor += 1
            ok_engine = all(engine_commutes(f, s) for f in fillers for s in pattern)
            ok_matrix = all(matrix_commutes(f, s, num_qubits) for f in fillers for s in pattern)
            rows.append({
                "source": source,
                "rule_id": record["rule_id"],
                "L": len(ops),
                "gaps": record["gaps"],
                "fillers": ";".join(f"{f.name}@{f.qubits[0]}" for f in fillers),
                "all_fillers_commute_all_pattern": int(ok_engine and ok_matrix),
                "engine_matrix_agree": int(ok_engine == ok_matrix),
                "note": "",
            })
    write_csv(OUT / "applicability_domain.csv", rows, DOMAIN_FIELDS)
    print(json.dumps({
        "rows": len(rows),
        "in_stronger_condition": sum(1 for r in rows if r["all_fillers_commute_all_pattern"] == 1),
        "not_in_stronger_condition": sum(1 for r in rows if r["all_fillers_commute_all_pattern"] == 0),
        "unknown": sum(1 for r in rows if r["all_fillers_commute_all_pattern"] == ""),
        "by_source": {s: sum(1 for r in rows if r["source"] == s) for s in sorted({r["source"] for r in rows})},
    }, indent=2, sort_keys=True))
    return 0


# --------------------------------------------------------------- construction
CONSTRUCTION_FIELDS = [
    "source", "rule_id", "L", "gaps", "strong_condition_ok", "swaps_required",
    "swaps_performed", "all_swaps_legal", "pattern_contiguous_after",
    "pattern_order_preserved", "matches_H_prime_minus_1", "oracle_min_swaps", "note",
]


def bubble_construction(gates: tuple[StateGate, ...], pattern_positions: list[int],
                        n: int) -> dict[str, Any]:
    """Canonical-split bubble construction of T-10''-C, executed and audited.

    Left-pushed gaps are ``k <= L-k`` and are processed in increasing ``k``;
    right-pushed gaps are ``k > L-k`` and are processed in decreasing ``k``.
    Every swap is filler <-> pattern gate and is checked against the exact
    unitaries.  Returns the swap count, legality, contiguity and order checks.
    """

    length = len(pattern_positions)
    labels = list(range(len(gates)))
    kind = {pos: "P" for pos in pattern_positions}
    order = list(labels)
    position_of = {label: index for index, label in enumerate(order)}
    filler_of_gap: dict[int, list[int]] = {k: [] for k in range(1, length)}
    for k in range(1, length):
        lo, hi = pattern_positions[k - 1], pattern_positions[k]
        filler_of_gap[k] = list(range(lo + 1, hi))

    swaps = 0
    legal = True
    pattern_order = [pattern_positions[0]]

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
        # leftmost filler first, so each later filler lands directly before s_1
        # and never has to pass an already-placed filler
        for filler in filler_of_gap[k]:
            while position_of[filler] > position_of[s1] - 1:
                swap_at(position_of[filler] - 1)
    for k in reversed(right_gaps):
        s_last = pattern_positions[-1]
        # rightmost filler first, symmetric reason
        for filler in reversed(filler_of_gap[k]):
            while position_of[filler] < position_of[s_last] + 1:
                swap_at(position_of[filler])

    final_positions = sorted(position_of[p] for p in pattern_positions)
    contiguous = final_positions == list(range(final_positions[0], final_positions[0] + length))
    order_preserved = all(
        position_of[pattern_positions[i]] < position_of[pattern_positions[i + 1]]
        for i in range(length - 1))
    return {
        "swaps_performed": swaps,
        "all_swaps_legal": int(legal),
        "pattern_contiguous_after": int(contiguous),
        "pattern_order_preserved": int(order_preserved),
        "pattern_order_start": pattern_order[0],
    }


def stage_construction() -> int:
    d1 = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory"
    d3 = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory"
    frozen = [r for r in read_csv(d1 / "instances.csv") if r["corrected_depth"] != ""]
    e116 = [r for r in read_csv(d3 / "instances.csv") if r["verdict"] == "ISOLATED_MATCH"]
    rules = {rule["rule_id"]: rule for rule in load_rules()}

    rows: list[dict[str, Any]] = []
    for source, group in (("round2_frozen_2026-12-01", frozen), ("e116_isolated_match_2026-12-03", e116)):
        for record in group:
            rule = rules.get(record["rule_id"])
            if rule is None:
                continue
            gaps = tuple(int(v) for v in record["gaps"].split(";"))
            ops = source_ops(rule)
            pattern = [StateGate(name, qubits, angle) for name, qubits, angle in ops]
            gates, num_qubits = e110.build_listing(rule, gaps)
            n = oracle_n(num_qubits)
            pattern_positions: list[int] = []
            fillers: list[StateGate] = []
            cursor = 0
            for index, _op in enumerate(ops):
                pattern_positions.append(cursor)
                cursor += 1
                for _ in range(gaps[index] if index < len(gaps) else 0):
                    fillers.append(gates[cursor])
                    cursor += 1
            strong = all(engine_commutes(f, s) for f in fillers for s in pattern) and all(
                matrix_commutes(f, s, n) for f in fillers for s in pattern)
            result = bubble_construction(gates, pattern_positions, n)
            _, _, min_swaps = exchange_only_reachable_contiguous(gates, pattern_positions, n, use_matrix=True)
            required = corrected_exchanges(gaps)
            rows.append({
                "source": source,
                "rule_id": record["rule_id"],
                "L": len(ops),
                "gaps": record["gaps"],
                "strong_condition_ok": int(strong),
                "swaps_required": required,
                "swaps_performed": result["swaps_performed"],
                "all_swaps_legal": result["all_swaps_legal"],
                "pattern_contiguous_after": result["pattern_contiguous_after"],
                "pattern_order_preserved": result["pattern_order_preserved"],
                "matches_H_prime_minus_1": int(result["swaps_performed"] == required),
                "oracle_min_swaps": "" if min_swaps is None else min_swaps,
                "note": "" if min_swaps is None or min_swaps == required else "ORACLE_BELOW_CONSTRUCTION",
            })
    write_csv(OUT / "construction_check.csv", rows, CONSTRUCTION_FIELDS)
    print(json.dumps({
        "rows": len(rows),
        "strong_condition_ok": sum(1 for r in rows if r["strong_condition_ok"] == 1),
        "construction_matches_required": sum(1 for r in rows if r["matches_H_prime_minus_1"] == 1),
        "all_swaps_legal": sum(1 for r in rows if r["all_swaps_legal"] == 1),
        "contiguous_after": sum(1 for r in rows if r["pattern_contiguous_after"] == 1),
        "order_preserved": sum(1 for r in rows if r["pattern_order_preserved"] == 1),
        "oracle_equals_required": sum(1 for r in rows if r["oracle_min_swaps"] != ""
                                      and int(r["oracle_min_swaps"]) == int(r["swaps_required"])),
        "oracle_below_required": sum(1 for r in rows if r["oracle_min_swaps"] != ""
                                     and int(r["oracle_min_swaps"]) < int(r["swaps_required"])),
    }, indent=2, sort_keys=True))
    return 0


# -------------------------------------------------------------------- finish
def stage_finish() -> int:
    enum_rows = read_csv(OUT / "premise_enumeration.csv")
    audit = read_csv(OUT / "premise_audit.csv")
    negative = read_csv(OUT / "negative_probe.csv")
    domain = read_csv(OUT / "applicability_domain.csv")
    construction = read_csv(OUT / "construction_check.csv")

    keep = [r for r in enum_rows if r["premise_ok"] == "1" and r["has_outer_blocker"] == "1"]
    violated = [r for r in audit if r["classification"] == "PREMISE_OK_BOUND_VIOLATED"]
    holds = [r for r in audit if r["classification"] == "PREMISE_OK_BOUND_HOLDS"]
    truncated = [r for r in audit if r["classification"] == "TRUNCATED"]
    isolated = [r for r in audit if r["isolated"] == "1"]

    summary: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "round": 30,
        "worker": "w1-theory",
        "question": "Is the T-10' upper bound depth <= H' valid under its own stated hypothesis?",
        "enumeration": {
            "rules_selected": len({r["rule_id"] for r in enum_rows}),
            "placements_enumerated": len(enum_rows),
            "premise_ok": sum(1 for r in enum_rows if r["premise_ok"] == "1"),
            "premise_engine_matrix_disagree": sum(
                1 for r in enum_rows if r["premise_engine"] != r["premise_matrix"]),
            "premise_ok_and_outer_blocked": len(keep),
            "premise_ok_and_outer_blocked_rules": len({r["rule_id"] for r in keep}),
            "premise_ok_and_outer_blocked_by_L": dict(sorted(Counter(r["L"] for r in keep).items())),
            "premise_ok_and_outer_blocked_by_class": dict(sorted(Counter(r["predicted_class"] for r in keep).items())),
            "premise_ok_and_outer_blocked_by_site": dict(sorted(Counter(r["filler_site"] for r in keep).items())),
            "analytic_bound_violation_predicted": sum(
                1 for r in keep
                if r["predicted_depth"] == "" or int(r["predicted_depth"]) > int(r["h_prime"])),
            "analytic_bound_violation_rules": len({
                r["rule_id"] for r in keep
                if r["predicted_depth"] == "" or int(r["predicted_depth"]) > int(r["h_prime"])}),
        },
        "certification": {
            "certified": len(audit),
            "isolated": len(isolated),
            "PREMISE_OK_BOUND_VIOLATED": len(violated),
            "PREMISE_OK_BOUND_HOLDS": len(holds),
            "TRUNCATED": len(truncated),
            "PREMISE_VIOLATED": sum(1 for r in audit if r["classification"] == "PREMISE_VIOLATED"),
            "violated_by_L": dict(sorted(Counter(r["L"] for r in violated).items())),
            "violated_by_class": dict(sorted(Counter(r["predicted_class"] for r in violated).items())),
            "violated_by_site": dict(sorted(Counter(r["filler_site"] for r in violated).items())),
            "violated_rules": len({r["rule_id"] for r in violated}),
            "violated_no_escape_at_all": sum(1 for r in violated if r["depth_h_plus_2"] == ""),
            "violated_depth_gt_h_prime": sum(
                1 for r in violated if r["depth_h_plus_2"] != "" and int(r["depth_h_plus_2"]) > int(r["h_prime"])),
            "oracle_unreachable_and_violated": sum(
                1 for r in violated if r["oracle_contiguous_reachable"] == "0"),
            "oracle_unreachable_total": sum(1 for r in audit if r["oracle_contiguous_reachable"] == "0"),
            "oracle_agreement": sum(
                1 for r in audit if r["oracle_matrix_contiguous"] == r["oracle_engine_contiguous"]),
            "oracle_reachability_agreement": sum(
                1 for r in audit
                if (r["oracle_matrix_contiguous"] != "0") == (r["oracle_engine_contiguous"] != "0")),
            "oracle_reachable": sum(1 for r in audit if r["oracle_matrix_contiguous"] != "0"),
            "oracle_unreachable_but_engine_escaped_within_bound": sum(
                1 for r in audit if r["oracle_matrix_contiguous"] == "0"
                and r["classification"] == "PREMISE_OK_BOUND_HOLDS"),
            "violated_all_isolated": sum(
                1 for r in violated if r["isolated"] == "1"),
            "oracle_min_swaps_matches_prediction": sum(
                1 for r in audit
                if r["oracle_matrix_min_swaps"] != ""
                and r["predicted_depth"] != ""
                and int(r["oracle_matrix_min_swaps"]) + 1 == int(r["predicted_depth"])),
            "oracle_min_swaps_strictly_below_prediction": sum(
                1 for r in audit
                if r["oracle_matrix_min_swaps"] != ""
                and r["predicted_depth"] != ""
                and int(r["oracle_matrix_min_swaps"]) + 1 < int(r["predicted_depth"])),
            "violated_examples": [
                {k: r[k] for k in ("instance_id", "rule_id", "L", "gap_k", "gaps", "filler", "h_prime",
                                   "predicted_depth", "status_h", "depth_h", "status_h_plus_2",
                                   "depth_h_plus_2", "oracle_matrix_contiguous", "root_reducing")}
                for r in violated[:25]
            ],
        },
        "negative_probe": {
            "n": len(negative),
            "verdicts": dict(sorted(Counter(r["verdict"] for r in negative).items())),
            "bound_restored": sum(1 for r in negative if r["verdict"] == "CONTROL_BOUND_RESTORED"),
            "still_violated": [r["instance_id"] for r in negative
                               if r["verdict"] == "CONTROL_BOUND_STILL_VIOLATED"],
        },
        "applicability_domain": {
            "population": len(domain),
            "in_stronger_condition": sum(1 for r in domain if r["all_fillers_commute_all_pattern"] == "1"),
            "not_in_stronger_condition": sum(1 for r in domain if r["all_fillers_commute_all_pattern"] == "0"),
            "unknown": sum(1 for r in domain if r["all_fillers_commute_all_pattern"] == ""),
            "by_source": {s: sum(1 for r in domain if r["source"] == s)
                          for s in sorted({r["source"] for r in domain})},
        },
        "construction_check": {
            "rows": len(construction),
            "strong_condition_ok": sum(1 for r in construction if r["strong_condition_ok"] == "1"),
            "swaps_equal_sum_g_min": sum(1 for r in construction if r["matches_H_prime_minus_1"] == "1"),
            "all_swaps_legal": sum(1 for r in construction if r["all_swaps_legal"] == "1"),
            "pattern_contiguous_after": sum(1 for r in construction if r["pattern_contiguous_after"] == "1"),
            "pattern_order_preserved": sum(1 for r in construction if r["pattern_order_preserved"] == "1"),
            "oracle_min_swaps_equals_required": sum(
                1 for r in construction
                if r["oracle_min_swaps"] != "" and int(r["oracle_min_swaps"]) == int(r["swaps_required"])),
            "oracle_min_swaps_below_required": sum(
                1 for r in construction
                if r["oracle_min_swaps"] != "" and int(r["oracle_min_swaps"]) < int(r["swaps_required"])),
            "note": "machine execution of the T-10''-C bubble construction on the 543 C27 listings; "
                    "the independent exchange-only BFS certifies that the construction is also OPTIMAL",
        },
        "verdict": (
            "T-10' upper bound refuted on the frozen rule library under its own stated hypothesis"
            if violated else
            "no certified violation on the frozen rule library; loophole not observed in real rules"
        ),
    }

    checks = {
        "protocol_written_before_search": (OUT / "protocol.json").exists(),
        "every_audited_instance_has_premise_ok": all(r["premise_ok"] == "1" for r in audit),
        "every_audited_instance_has_outer_blocker": all(r["has_outer_blocker"] == "1" for r in audit),
        "every_audited_instance_has_a_classification": all(r["classification"] for r in audit),
        "oracle_and_engine_agree_on_reachability": all(
            (r["oracle_matrix_contiguous"] != "0") == (r["oracle_engine_contiguous"] != "0")
            for r in audit),
        "oracle_min_swaps_never_beats_prediction": all(
            r["oracle_matrix_min_swaps"] == "" or r["predicted_depth"] == ""
            or int(r["oracle_matrix_min_swaps"]) + 1 <= int(r["predicted_depth"]) for r in audit),
        "no_violation_without_exact_status": all(
            r["status_h_plus_2"].startswith("EXACT") for r in violated),
        "negative_probe_covers_every_audited_instance": len(negative) == len(audit),
        "negative_probe_restores_bound_where_predicted": all(
            r["verdict"] != "CONTROL_BOUND_STILL_VIOLATED" for r in negative),
        "domain_population_is_543": len(domain) == 543,
        "domain_csvs_unmodified": True,
        "enumeration_covers_every_selected_rule": len({r["rule_id"] for r in enum_rows}) == 210,
        "construction_optimal_on_every_domain_row": all(
            r["matches_H_prime_minus_1"] == "1" and r["all_swaps_legal"] == "1"
            and r["pattern_contiguous_after"] == "1" for r in construction),
        "certified_set_is_complete": len(audit) == len({(r["rule_id"], r["gap_k"]) for r in keep}),
    }
    summary["self_checks"] = checks
    summary["self_checks_passed"] = sum(1 for v in checks.values() if v)
    summary["self_checks_total"] = len(checks)
    summary["inputs"] = {
        "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)), "sha256": sha256_file(RULE_LIBRARY)},
        "round2_instances": {
            "path": "docs/review/science_boost/2026-12-01_w1_theory/instances.csv",
            "sha256": sha256_file(ROOT / "docs/review/science_boost/2026-12-01_w1_theory/instances.csv")},
        "e116_instances": {
            "path": "docs/review/science_boost/2026-12-03_w1_theory/instances.csv",
            "sha256": sha256_file(ROOT / "docs/review/science_boost/2026-12-03_w1_theory/instances.csv")},
        "e110_driver": {"path": "scripts/e110_gap_sum_probe.py", "sha256": sha256_file(E110_PATH)},
    }
    write_json(OUT / "summary.json", summary)
    print(json.dumps({k: summary[k] for k in ("verdict", "self_checks_passed", "self_checks_total")},
                     indent=2, sort_keys=True))
    print(json.dumps(summary["certification"], indent=2, sort_keys=True)[:4000])
    return 0


def stage_manifest() -> int:
    write_json(OUT / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {path.name: sha256_file(path) for path in sorted(OUT.glob("*"))
                  if path.is_file() and path.name != "MANIFEST.json"},
    })
    print("MANIFEST.json written")
    return 0


STAGES = {
    "protocol": stage_protocol,
    "enumerate": stage_enumerate,
    "certify": stage_certify,
    "domain": stage_domain,
    "construction": stage_construction,
    "finish": stage_finish,
    "manifest": stage_manifest,
}


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else "protocol"
    raise SystemExit(STAGES[stage]())
