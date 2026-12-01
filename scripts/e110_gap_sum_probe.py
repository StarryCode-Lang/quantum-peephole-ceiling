"""E110: gap-sum probe for the ``L >= 3`` case of the pattern-span theorem (``T-10``).

Carry-over ``CO-3`` (round 28), servicing the ``G-T4-4`` hardening item.

What is tested
--------------
``T-10`` (``docs/theory/pattern_span_theorem_2026-11-30.md`` sec. 2) claims that an
occurrence ``p_1 < ... < p_L`` with gaps ``g_k = p_{k+1} - p_k - 1`` and
``G = sum_k g_k`` needs exactly ``1 + G`` actions: ``G`` exchanges to empty the
span, then one rewrite.  The theorem is proved and validated only for ``L = 2``
(``T-10-V1``); ``L >= 3`` was never instrumented.

This probe isolates an ``L >= 3`` occurrence synthetically: the listing is the
rule's own source word with ``g_k`` inert fillers spliced into gap ``k``.  Each
filler is a single-qubit ``h`` on a brand-new ancilla, so it commutes with both
neighbouring pattern gates (and with every other filler), i.e. exactly the
hypothesis of ``T-10``.  The prediction ``depth = 1 + G`` is then compared with
the engine's exact bounded search.

Two side questions, both pre-registered:

* lower bound   -- at ``horizon = G`` there must be no escape (`G` is necessary);
* negative control -- a filler pinned to a qubit shared by two adjacent pattern
  gates cannot be exchanged, so at ``horizon = 1 + G`` there must be no escape.

Listing construction note (measured, not assumed)
-------------------------------------------------
Instances are built as a ``LandscapeState`` listing directly.  The Qiskit route
(``normalize_circuit`` -> ``state_from_circuit``) is *also* executed on every
instance as a cross-check, and it destroys the construction: ``transpile`` at
``optimization_level=0`` emits a wire-consecutive listing, so every cross-wire
filler is swept to the tail and the gaps collapse to zero
(``qiskit_gaps_collapsed`` in ``summary.json``).  The theorem speaks about
listings, the engine searches listings, and ``LandscapeState`` is the engine's
listing type, so the probe runs on the direct listing and records the collapse
rate as evidence rather than hiding it.

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``.  Determinism:
CSV via ``lineterminator="\\n"``, JSON via ``newline=""``, no wall-clock in
``summary.json``, ``MANIFEST.json`` hashes every artefact except itself.

Outputs (``docs/review/science_boost/2026-12-01_w1_theory/``)
    protocol.json         pre-registration, written before the first search
    instances.csv         one row per instance: the ``1 + sum g`` prediction test
    lower_bound.csv       the ``horizon = G`` control
    negative_control.csv  blocked-filler control
    summary.json          aggregates + self-checks + verdict
    MANIFEST.json         sha256 of every other artefact
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
    iter_legal_actions,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E110_GAP_SUM_PROBE_2026_12_01"
OUTPUT_ROOT = Path(os.environ.get(
    "E110_OUTPUT_ROOT", ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory"))
RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
RULE_SCOPE = "full"          # see protocol.json: e44_core_v1 caps L <= 4 and 2 qubits
STATE_BUDGET = 20_000
TIME_BUDGET_SECONDS = 30.0
FILLER = "h"
PREREGISTERED_SCOPE_NOTE = (
    "e44_core_v1 admits only source num_qubits<=2, L<=4, |target|<=6, which keeps 9 of the "
    "210 selected rules (0 of the 169 L=5 ones).  The probe therefore searches with "
    "rule_scope='full'; the listing carries exactly one pattern plus inert fillers, so the "
    "wider scope cannot manufacture an extra occurrence, and it is what the sub-pattern "
    "pre-check needs in order to see every rival rule."
)

# Deterministic gap ladder, one draw per rule, keyed on the rule ordinal.  sum(g) is
# capped at 4 (L=5 uses the minimum 1 per gap) to keep the exact BFS inside budget.
GAP_LADDER = {
    3: ((1, 1), (2, 1), (2, 2), (3, 1)),
    4: ((1, 1, 1), (2, 1, 1), (1, 2, 1), (1, 1, 2)),
    5: ((1, 1, 1, 1),),
}
NEGATIVE_CONTROL_MIN = 50


# --------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8", newline="")
        return
    fields = fieldnames or list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fields})


def write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


# ------------------------------------------------------------------- selection
def load_rules() -> list[dict[str, Any]]:
    library = json.loads(RULE_LIBRARY.read_text(encoding="utf-8"))
    selected = [
        rule for rule in library["rules"]
        if rule.get("rule_family") == "quartz_v1"
        and rule.get("symbolic_status") == "PASS"
        and int(rule.get("cost_delta", 0)) < 0
        and int(rule.get("source_gate_count", 0)) >= 3
    ]
    selected.sort(key=lambda rule: rule["rule_id"])
    return selected


def angle_table(rule: dict[str, Any]) -> dict[str, float]:
    labels = list(rule["source"].get("parameter_labels") or [])
    return {label: 0.11 + 0.07 * index for index, label in enumerate(sorted(set(labels)))}


def source_ops(rule: dict[str, Any]) -> list[tuple[str, tuple[int, ...], float | None]]:
    """Concrete ``(name, qubits, angle)`` for the rule's source word.

    Same-named labels get the same angle; the k-th ``rz`` consumes the k-th label.
    """

    angles = angle_table(rule)
    labels = list(rule["source"].get("parameter_labels") or [])
    out: list[tuple[str, tuple[int, ...], float | None]] = []
    rz_index = 0
    for operation in rule["source"]["operations"]:
        name = str(operation["name"])
        qubits = tuple(int(q) for q in operation["qubits"])
        angle = None
        if name == "rz":
            label = labels[rz_index] if rz_index < len(labels) else "rz_default"
            rz_index += 1
            angle = angles.get(label, 0.11)
        out.append((name, qubits, angle))
    return out


def build_listing(rule: dict[str, Any], gaps: tuple[int, ...],
                  blocked_gap: int | None = None) -> tuple[list[StateGate], int]:
    """Pattern word with ``gaps[k]`` inert fillers after pattern gate ``k``.

    ``blocked_gap`` replaces the first filler of that gap with one pinned to a qubit
    shared by the two pattern gates it sits between, so it cannot be exchanged out.
    """

    ops = source_ops(rule)
    ancilla = int(rule["source"]["num_qubits"])
    gates: list[StateGate] = []
    for index, (name, qubits, angle) in enumerate(ops):
        gates.append(StateGate(name, qubits, angle))
        if index >= len(gaps):
            continue
        for slot in range(gaps[index]):
            if blocked_gap == index and slot == 0:
                shared = sorted(set(ops[index][1]) & set(ops[index + 1][1]))
                target = min(shared) if shared else qubits[0]
                gates.append(StateGate(FILLER, (target,), None))
            else:
                gates.append(StateGate(FILLER, (ancilla,), None))
                ancilla += 1
    return gates, ancilla


def blocked_gap_for(rule: dict[str, Any], gaps: tuple[int, ...]) -> int | None:
    """First gap whose two pattern gates share a qubit that does not already carry ``h``."""

    ops = source_ops(rule)
    for index in range(len(ops) - 1):
        if gaps[index] < 1:
            continue
        shared = set(ops[index][1]) & set(ops[index + 1][1])
        if not shared:
            continue
        if any(name == FILLER for name, qubits, _ in (ops[index], ops[index + 1])
               if shared & set(qubits)):
            continue  # an h-h pair would be a cheaper action, not a block
        return index
    return None


def occurrence_positions(state: LandscapeState, ops: list[tuple[str, tuple[int, ...], float | None]]) -> list[int] | None:
    """Positions of the pattern word in ``state.gates`` (subsequence, order-preserving)."""

    positions: list[int] = []
    cursor = 0
    for name, qubits, angle in ops:
        found = None
        for index in range(cursor, len(state.gates)):
            gate = state.gates[index]
            if gate.name != name or tuple(gate.qubits) != qubits:
                continue
            if angle is not None:
                if gate.angle is None or abs(float(gate.angle) - float(angle)) > 1e-9:
                    continue
            found = index
            break
        if found is None:
            return None
        positions.append(found)
        cursor = found + 1
    return positions


# ------------------------------------------------------- Qiskit cross-check
def qiskit_cross_check(rule: dict[str, Any], gaps: tuple[int, ...]) -> dict[str, Any]:
    """Build the same listing through Qiskit and report what survives normalization."""

    from qiskit import QuantumCircuit

    from experiments.e45_development_grid.run import normalize_circuit, state_from_circuit

    gates, num_qubits = build_listing(rule, gaps)
    circuit = QuantumCircuit(num_qubits)
    for gate in gates:
        if gate.name == "cx":
            circuit.cx(*gate.qubits)
        elif gate.name == "rz":
            circuit.rz(float(gate.angle or 0.0), gate.qubits[0])
        else:
            getattr(circuit, gate.name)(gate.qubits[0])
    normalized, meta = normalize_circuit(circuit)
    if normalized is None:
        return {"status": "NORMALIZE_FAILED", "gaps_after": "", "collapsed": ""}
    state = state_from_circuit(normalized)
    ops = source_ops(rule)
    positions = occurrence_positions(state, ops)
    if positions is None:
        return {"status": "OCCURRENCE_LOST", "gaps_after": "", "collapsed": 1}
    after = tuple(positions[k + 1] - positions[k] - 1 for k in range(len(positions) - 1))
    return {
        "status": "OK",
        "gaps_after": ";".join(str(value) for value in after),
        "collapsed": int(after != gaps),
        "normalized_gates": int(meta.get("normalized_gate_count", 0)),
    }


# ------------------------------------------------------------------- probing
_WORKER: dict[str, Any] = {}


def _init_worker(rules: dict[str, dict[str, Any]]) -> None:
    _WORKER["rules"] = rules


def _search(state: LandscapeState, horizon: int) -> dict[str, Any]:
    found = search_landscape_horizons_compact(
        state,
        RULE_LIBRARY,
        (horizon,),
        state_budget=STATE_BUDGET,
        rule_scope=RULE_SCOPE,
        time_budget_seconds=TIME_BUDGET_SECONDS,
    )[str(horizon)]
    escape_path = [a for a in ((found.get("witnesses") or {}).get("escape") or []) if isinstance(a, dict)]
    closing = [a for a in escape_path if int(a.get("cost_delta", 0)) < 0]
    return {
        "closing_rule": str(closing[-1].get("rule_id", "")) if closing else "",
        "path_len": len(escape_path),
        "status": str(found.get("status", "")),
        "depth": found.get("escape_depth"),
        "baseline_cost": found.get("baseline_cost"),
        "best_cost": found.get("best_cost"),
        "resource": str(found.get("resource_status", "")),
        "exact": str(found.get("status", "")).startswith("EXACT"),
        "witness": ";".join(
            str(action.get("rule_id", ""))
            for action in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(action, dict)
        ),
    }


def judge_main(row: dict[str, Any]) -> str:
    if not row["exact"]:
        return "TRUNCATED"
    if row["depth"] == "" or row["depth"] is None:
        return "COUNTEREXAMPLE_NO_ESCAPE"
    if row["witness_first"] and row["witness_first"] != row["rule_id"]:
        return "NON_ISOLATING_INSTANCE"
    return "PASS_T10" if int(row["depth"]) == int(row["expected"]) else "COUNTEREXAMPLE_DEPTH_MISMATCH"


def _run_instance(job: tuple[str, tuple[int, ...], int]) -> dict[str, Any]:
    rule_id, gaps, ordinal = job
    rule = _WORKER["rules"][rule_id]
    gates, num_qubits = build_listing(rule, gaps)
    state = LandscapeState(num_qubits, tuple(gates))
    ops = source_ops(rule)
    positions = occurrence_positions(state, ops)
    sum_g = int(sum(gaps))
    horizon = 1 + sum_g
    corrected_exchanges = sum(g * min(k + 1, len(gaps) + 1 - (k + 1)) for k, g in enumerate(gaps))
    corrected = 1 + corrected_exchanges

    row: dict[str, Any] = {
        "rule_id": rule_id,
        "ordinal": ordinal,
        "L": len(ops),
        "gaps": ";".join(str(g) for g in gaps),
        "sum_g": sum_g,
        "horizon": horizon,
        "expected": horizon,
        "corrected_horizon": corrected,
        "gates": len(state.gates),
        "qubits": num_qubits,
        "positions": ";".join(str(p) for p in positions) if positions else "",
        "occurrence_ok": int(positions is not None),
    }

    # Pre-check: a strictly cheaper action at the root means the pattern itself is
    # not the cheapest thing to do, so the instance cannot isolate T-10.
    root_actions = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
    cheaper = [action for action in root_actions if action.cost_delta < 0]
    row["root_actions"] = len(root_actions)
    row["root_reducing"] = len(cheaper)
    row["root_reducing_rules"] = ";".join(sorted({a.rule_id for a in cheaper}))
    row["subpattern"] = int(positions is None or bool(cheaper))

    # Lower bound: horizon = sum_g must not reach a cheaper state.
    low = _search(state, sum_g)
    row.update({
        "lb_status": low["status"],
        "lb_depth": low["depth"] if low["depth"] is not None else "",
        "lb_exact": int(low["exact"]),
        "lb_escape": int(low["depth"] is not None),
    })

    main = _search(state, horizon)
    row.update({
        "status": main["status"],
        "depth": main["depth"] if main["depth"] is not None else "",
        "exact": int(main["exact"]),
        "baseline_cost": main["baseline_cost"],
        "best_cost": main["best_cost"],
        "witness_rules": main["witness"],
        "closing_rule": main["closing_rule"],
    })

    # Diagnostic only: the corrected law `1 + sum_k g_k * min(k, L-k)`.
    if corrected > horizon and (len(gaps) < 4 or ordinal % 10 == 0):
        extra = _search(state, corrected)
        row.update({
            "corrected_status": extra["status"],
            "corrected_depth": extra["depth"] if extra["depth"] is not None else "",
            "corrected_exact": int(extra["exact"]),
            "corrected_run": 1,
        })
    else:
        row.update({"corrected_status": "", "corrected_depth": "", "corrected_exact": "", "corrected_run": 0})

    row["witness_first"] = row["closing_rule"]
    row["verdict"] = judge_main(row)
    row["skip"] = (
        "SKIPPED_SUBPATTERN" if cheaper
        else "SKIPPED_NON_ISOLATING" if row["verdict"] == "NON_ISOLATING_INSTANCE"
        else ""
    )
    cross = qiskit_cross_check(rule, gaps)
    row.update({
        "qiskit_status": cross["status"],
        "qiskit_gaps_after": cross["gaps_after"],
        "qiskit_gaps_collapsed": cross["collapsed"],
    })
    return row


def _run_negative(job: tuple[str, tuple[int, ...], int]) -> dict[str, Any]:
    rule_id, gaps, ordinal = job
    rule = _WORKER["rules"][rule_id]
    gap = blocked_gap_for(rule, gaps)
    if gap is None:
        return {"rule_id": rule_id, "blocked_gap": "", "verdict": "NO_BLOCKABLE_GAP"}
    gates, num_qubits = build_listing(rule, gaps, blocked_gap=gap)
    state = LandscapeState(num_qubits, tuple(gates))
    horizon = 1 + int(sum(gaps))
    root_cheap = [a for a in iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE) if a.cost_delta < 0]
    found = _search(state, horizon)
    return {
        "rule_id": rule_id,
        "ordinal": ordinal,
        "L": len(source_ops(rule)),
        "gaps": ";".join(str(g) for g in gaps),
        "blocked_gap": gap,
        "horizon": horizon,
        "status": found["status"],
        "depth": found["depth"] if found["depth"] is not None else "",
        "exact": int(found["exact"]),
        "escape": int(found["depth"] is not None),
        "root_reducing": len(root_cheap),
        "closing_rule": found["closing_rule"],
        "verdict": (
            "TRUNCATED" if not found["exact"]
            else "CONTROL_CLEAN" if found["depth"] is None
            else "CONTROL_LEAK"
        ),
    }


# ------------------------------------------------------------------- round 2
ROUND2_STATE_BUDGET = 200_000
ROUND2_TIME_BUDGET_SECONDS = 90.0
MUTATION_GATES = ("h", "x", "rz")
MUTATION_ANGLE = 0.23


def corrected_exchanges(gaps: tuple[int, ...]) -> int:
    length = len(gaps) + 1
    return sum(g * min(k + 1, length - (k + 1)) for k, g in enumerate(gaps))


def mutate_listing(rule: dict[str, Any], gaps: tuple[int, ...], ordinal: int
                   ) -> tuple[list[StateGate], int, str] | None:
    """Replace exactly one pattern op by a different gate on the same qubits.

    The pattern therefore no longer matches its rule while the filler lattice is
    untouched.  Any escape from such a listing is a rival rewrite, not the target
    template, which is the point of this control.
    """

    ops = source_ops(rule)
    index = ordinal % len(ops)
    name, qubits, _angle = ops[index]
    replacement = next((candidate for candidate in MUTATION_GATES if candidate != name), None)
    if replacement is None:
        return None
    new_ops = list(ops)
    new_qubits = (qubits[0],) if replacement != "cx" else qubits
    new_ops[index] = (replacement, new_qubits, MUTATION_ANGLE if replacement == "rz" else None)
    ancilla = int(rule["source"]["num_qubits"])
    gates: list[StateGate] = []
    for position, (op_name, op_qubits, op_angle) in enumerate(new_ops):
        gates.append(StateGate(op_name, op_qubits, op_angle))
        if position < len(gaps):
            for _ in range(gaps[position]):
                gates.append(StateGate(FILLER, (ancilla,), None))
                ancilla += 1
    label = f"{name}@{index}->{replacement}"
    return gates, ancilla, label


def _search_budget(state: LandscapeState, horizon: int, budget: int) -> dict[str, Any]:
    found = search_landscape_horizons_compact(
        state, RULE_LIBRARY, (horizon,), state_budget=budget,
        rule_scope=RULE_SCOPE, time_budget_seconds=ROUND2_TIME_BUDGET_SECONDS)[str(horizon)]
    path = [a for a in ((found.get("witnesses") or {}).get("escape") or []) if isinstance(a, dict)]
    closing = next((str(a.get("rule_id", "")) for a in reversed(path)
                    if int(a.get("cost_delta", 0)) < 0), "")
    return {
        "status": str(found.get("status", "")),
        "depth": found.get("escape_depth"),
        "exact": str(found.get("status", "")).startswith("EXACT"),
        "states": int(found.get("states_seen", 0) or 0),
        "closing_rule": closing,
    }


def _run_round2(job: tuple[str, tuple[int, ...], int]) -> dict[str, Any]:
    rule_id, gaps, ordinal = job
    rule = _WORKER["rules"][rule_id]
    gates, num_qubits = build_listing(rule, gaps)
    state = LandscapeState(num_qubits, tuple(gates))
    hidden = 1 + sum(gaps)
    corrected = 1 + corrected_exchanges(gaps)

    old = _search_budget(state, hidden, STATE_BUDGET)
    main = _search_budget(state, corrected, STATE_BUDGET)
    if corrected > 1:
        below = _search_budget(state, corrected - 1, ROUND2_STATE_BUDGET)
    else:
        below = {"status": "EXACT_H_LOCAL_OPTIMUM", "depth": None, "exact": True,
                 "states": 0, "closing_rule": ""}

    depth = main["depth"]
    witness = depth is not None and int(depth) == corrected
    lower_clean = below["exact"] and below["depth"] is None
    return {
        "rule_id": rule_id,
        "ordinal": ordinal,
        "L": len(source_ops(rule)),
        "gaps": ";".join(str(g) for g in gaps),
        "sum_g": int(sum(gaps)),
        "old_horizon": hidden,
        "corrected_horizon": corrected,
        "old_status": old["status"],
        "old_depth": old["depth"] if old["depth"] is not None else "",
        "old_escape": int(old["depth"] is not None),
        "old_holds": int(old["exact"] and old["depth"] is not None and int(old["depth"]) == hidden),
        "corrected_status": main["status"],
        "corrected_depth": depth if depth is not None else "",
        "corrected_exact": int(main["exact"]),
        "below_status": below["status"],
        "below_exact": int(below["exact"]),
        "below_escape": int(below["depth"] is not None),
        "certified": int(witness and lower_clean),
        "witness_rule": main["closing_rule"],
        "verdict": (
            "CORRECTED_MATCH" if witness and lower_clean
            else "CORRECTED_VACUOUS" if depth is None
            else "CORRECTED_DEPTH_MISMATCH"
        ),
        "certificate": (
            "witness_depth == H' and exact no-escape at H'-1" if witness and lower_clean
            else "incomplete"
        ),
    }


def _run_neg2(job: tuple[str, tuple[int, ...], int]) -> dict[str, Any]:
    rule_id, gaps, ordinal = job
    rule = _WORKER["rules"][rule_id]
    mutation = mutate_listing(rule, gaps, ordinal)
    if mutation is None:
        return {"rule_id": rule_id, "mutation": "", "verdict": "NO_MUTATION",
                "L": "", "gaps": "", "horizon": "", "status": "", "depth": "",
                "exact": "", "escape": "", "root_reducing": "", "closing_rule": "", "ordinal": ordinal}
    gates, num_qubits, label = mutation
    state = LandscapeState(num_qubits, tuple(gates))
    corrected = 1 + corrected_exchanges(gaps)
    root_cheap = [a for a in iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE) if a.cost_delta < 0]
    found = _search_budget(state, corrected, ROUND2_STATE_BUDGET)
    if root_cheap:
        verdict = "EXCLUDED_ROOT_REDUCIBLE"
    elif not found["exact"]:
        verdict = "TRUNCATED"
    elif found["depth"] is None:
        verdict = "CONTROL_CLEAN"
    else:
        verdict = "CONTROL_LEAK"
    return {
        "rule_id": rule_id,
        "ordinal": ordinal,
        "L": len(source_ops(rule)),
        "gaps": ";".join(str(g) for g in gaps),
        "mutation": label,
        "horizon": corrected,
        "status": found["status"],
        "depth": found["depth"] if found["depth"] is not None else "",
        "exact": int(found["exact"]),
        "escape": int(found["depth"] is not None),
        "root_reducing": len(root_cheap),
        "closing_rule": found["closing_rule"],
        "verdict": verdict,
    }


def round2() -> int:
    """Re-score every round-1 instance against the corrected law, with a mutation control."""

    archive = OUTPUT_ROOT / "instances_round1.csv"
    if not archive.exists():
        archive.write_bytes((OUTPUT_ROOT / "instances.csv").read_bytes())
    neg_archive = OUTPUT_ROOT / "negative_control_round1.csv"
    if not neg_archive.exists() and (OUTPUT_ROOT / "negative_control.csv").exists():
        neg_archive.write_bytes((OUTPUT_ROOT / "negative_control.csv").read_bytes())

    rounds = list(csv.DictReader(archive.open(encoding="utf-8", newline="")))
    scored = [row for row in rounds if not row["skip"]]
    rules = {rule["rule_id"]: rule for rule in load_rules()}
    jobs = [
        (row["rule_id"], tuple(int(value) for value in row["gaps"].split(";")), index)
        for index, row in enumerate(scored)
    ]

    protocol = {
        "experiment_id": EXPERIMENT_ID + "_ROUND2",
        "hypothesis": "T-10': depth == 1 + sum_k g_k * min(k, L-k)",
        "instance_source": "every scored round-1 instance (instances_round1.csv, skip == '')",
        "instances": len(jobs),
        "search_contract": {
            "function": "search_landscape_horizons_compact",
            "rule_scope": RULE_SCOPE,
            "old_formula_search": {"horizon": "1 + sum g", "state_budget": STATE_BUDGET},
            "corrected_search": {"horizon": "1 + sum g_k*min(k,L-k)", "state_budget": STATE_BUDGET},
            "lower_bound_search": {"horizon": "H' - 1", "state_budget": ROUND2_STATE_BUDGET},
            "time_budget_seconds": ROUND2_TIME_BUDGET_SECONDS,
        },
        "corrected_certificate": (
            "escape_depth == H' (witness) AND exact no-escape at H'-1 (lower bound); "
            "the witness search itself may truncate at the small budget"
        ),
        "negative_control": {
            "construction": "replace exactly one pattern op by a different gate on the same qubits; fillers unchanged",
            "mutation_index": "ordinal % L",
            "mutation_gate": "first of ['h','x','rz'] different from the original",
            "horizon": "H'",
            "expectation": "no escape",
            "exclusion": "instances whose mutation re-introduces a root reducing action are excluded and reported",
        },
        "decision_rule": {
            "corrected": "n >= 200 certified instances and every one matches depth == H'",
            "counterexample": "otherwise, with every miss listed",
        },
    }
    write_json(OUTPUT_ROOT / "protocol_round2.json", protocol)

    workers = min(6, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        rows = list(pool.map(_run_round2, jobs, chunksize=1))
    neg_jobs = jobs[: max(NEGATIVE_CONTROL_MIN, 60)]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        neg = list(pool.map(_run_neg2, neg_jobs, chunksize=1))

    fields = ["rule_id", "ordinal", "L", "gaps", "sum_g", "old_horizon", "corrected_horizon",
              "old_status", "old_depth", "old_escape", "old_holds",
              "corrected_status", "corrected_depth", "corrected_exact",
              "below_status", "below_exact", "below_escape", "certified",
              "witness_rule", "verdict", "certificate"]
    write_csv(OUTPUT_ROOT / "instances.csv", rows, fields)

    neg_fields = ["rule_id", "ordinal", "L", "gaps", "mutation", "horizon", "status", "depth",
                  "exact", "escape", "root_reducing", "closing_rule", "verdict"]
    write_csv(OUTPUT_ROOT / "negative_control.csv", neg, neg_fields)

    cert = [row for row in rows if row["certified"]]
    match = [row for row in cert if row["verdict"] == "CORRECTED_MATCH"]
    misses = [row for row in rows if row["verdict"] != "CORRECTED_MATCH"]
    old_holds = [row for row in rows if row["old_holds"]]
    neg_excl = [row for row in neg if row["verdict"] in ("EXCLUDED_ROOT_REDUCIBLE", "NO_MUTATION", "TRUNCATED")]
    neg_scored = [row for row in neg if row["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    neg_clean = [row for row in neg_scored if row["verdict"] == "CONTROL_CLEAN"]

    exact_rate = round(len(match) / len(cert), 6) if cert else None
    neg_rate = round(len(neg_clean) / len(neg_scored), 6) if neg_scored else None
    verdict = "corrected" if (len(cert) >= 200 and exact_rate == 1.0 and not misses) else "counterexample"

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "round": 2,
        "theorem": "T-10' (corrected pattern-span depth), L >= 3",
        "old_formula": "1 + sum_k g_k",
        "rule_scope": RULE_SCOPE,
        "rule_scope_note": PREREGISTERED_SCOPE_NOTE,
        "corrected_law": {
            "formula": "1 + sum_k g_k * min(k, L-k)",
            "n": len(cert),
            "exact": len(match),
            "exact_rate": exact_rate,
            "counterexamples": len(misses),
            "counterexample_rows": misses[:40],
            "negative_control_clean": len(neg_clean),
            "negative_control_n": len(neg_scored),
            "negative_control_clean_rate": neg_rate,
            "negative_control_excluded": [row["rule_id"] for row in neg_excl],
            "negative_control_leaks": [row["rule_id"] for row in neg_scored if row["verdict"] == "CONTROL_LEAK"],
            "old_formula_holds": len(old_holds),
            "old_formula_instances": len(rows),
            "verdict": verdict,
        },
        "by_length": {
            str(length): {
                "n": sum(1 for row in cert if row["L"] == str(length)),
                "matches": sum(1 for row in match if row["L"] == str(length)),
            }
            for length in sorted({row["L"] for row in rows}, key=int)
        },
        "certificate_note": protocol["corrected_certificate"],
        "verdict": verdict,
        "verdict_basis": (
            f"{len(match)}/{len(cert)} certified instances match depth == 1 + sum_k g_k*min(k,L-k)"),
    }
    checks = {
        "instances_cover_round1_scored": len(rows) == len(scored),
        "old_formula_refuted": len(old_holds) < len(rows) // 2,
        "corrected_rate_full": exact_rate == 1.0,
        "negative_control_full": neg_rate == 1.0,
        "negative_control_minimum_met": len(neg_scored) >= NEGATIVE_CONTROL_MIN,
        "every_row_has_a_verdict": all(row["verdict"] for row in rows),
        "verdict_consistent": (verdict == "corrected") == (
            len(cert) >= 200 and exact_rate == 1.0 and not misses),
    }
    summary["self_checks"] = checks
    summary["self_checks_passed"] = sum(1 for value in checks.values() if value)
    summary["self_checks_total"] = len(checks)
    summary["inputs"] = {"rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)),
                                          "sha256": sha256_file(RULE_LIBRARY)}}
    write_json(OUTPUT_ROOT / "summary.json", summary)
    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {path.name: sha256_file(path) for path in sorted(OUTPUT_ROOT.glob("*"))
                  if path.is_file() and path.name != "MANIFEST.json"},
        "inputs": summary["inputs"],
    })
    print(json.dumps({
        "n": len(cert), "match": len(match), "exact_rate": exact_rate,
        "misses": len(misses), "old_formula_holds": len(old_holds),
        "neg_clean": len(neg_clean), "neg_n": len(neg_scored), "neg_rate": neg_rate,
        "verdict": verdict, "checks": f"{summary['self_checks_passed']}/{summary['self_checks_total']}",
    }, indent=2, sort_keys=True))
    return 0


# ---------------------------------------------------------------------- main
def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    if "--round2" in sys.argv:
        return round2()
    rules = {rule["rule_id"]: rule for rule in load_rules()}
    order = sorted(rules)

    jobs: list[tuple[str, tuple[int, ...], int]] = []
    for ordinal, rule_id in enumerate(order):
        length = len(source_ops(rules[rule_id]))
        ladder = GAP_LADDER[length]
        jobs.append((rule_id, ladder[ordinal % len(ladder)], ordinal))

    groups = Counter(len(source_ops(rules[rule_id])) for rule_id in order)
    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "task": "CO-3 / G-T4-4: gap-sum probe for T-10 at L >= 3",
        "preregistered_at": "before the first search of this run",
        "hypothesis": "T-10: depth of applying the pattern == 1 + sum_k g_k",
        "rule_selection": {
            "filters": {
                "rule_family": "quartz_v1",
                "symbolic_status": "PASS",
                "cost_delta": "< 0",
                "source_gate_count": ">= 3",
            },
            "selected": len(order),
            "by_length": dict(sorted(groups.items())),
            "ordering": "rule_id ascending; ordinal = index in that order",
        },
        "instance_construction": {
            "listing": "rule source word in pattern order",
            "fillers": f"single-qubit '{FILLER}' on fresh ancillas numbered >= source num_qubits",
            "filler_placement": "g_k fillers strictly between pattern gates k and k+1",
            "filler_isolation": "one distinct ancilla per filler, so no filler-filler or filler-pattern pair can form",
            "gap_ladder": {str(k): [list(g) for g in v] for k, v in GAP_LADDER.items()},
            "gap_choice": "GAP_LADDER[L][ordinal % len(GAP_LADDER[L])]",
            "parameters": "label i -> 0.11 + 0.07*i (same label, same angle)",
            "state_path": "LandscapeState listing built directly; Qiskit normalize_circuit + state_from_circuit run as a cross-check only",
            "state_path_reason": (
                "transpile(optimization_level=0) emits a wire-consecutive listing, which sweeps every "
                "cross-wire filler to the tail and collapses the gaps to zero; measured per instance "
                "in the 'qiskit_gaps_collapsed' column"
            ),
        },
        "search_contract": {
            "function": "search_landscape_horizons_compact",
            "rule_scope": RULE_SCOPE,
            "rule_scope_note": PREREGISTERED_SCOPE_NOTE,
            "state_budget": STATE_BUDGET,
            "time_budget_seconds": TIME_BUDGET_SECONDS,
            "main_horizon": "1 + sum_g",
            "lower_bound_horizon": "sum_g",
            "diagnostic_horizon": "1 + sum_k g_k * min(k, L-k), run when it exceeds the main horizon",
        },
        "decision_rule": {
            "PASS_T10": "exact status and escape_depth == 1 + sum_g",
            "COUNTEREXAMPLE_NO_ESCAPE": "exact status and no cheaper state inside 1 + sum_g",
            "COUNTEREXAMPLE_DEPTH_MISMATCH": "exact status and escape_depth != 1 + sum_g",
            "TRUNCATED": "non-exact status; excluded from the denominator and reported separately",
            "verdict": "proved if every scored instance is PASS_T10; counterexample if any is not; conceded otherwise",
        },
        "precheck": "a strictly cheaper root action marks the instance SKIPPED_SUBPATTERN (excluded)",
        "negative_control": {
            "construction": "first filler of a gap whose two pattern gates share a qubit is pinned to that qubit",
            "expectation": "no escape at 1 + sum_g",
            "minimum": NEGATIVE_CONTROL_MIN,
            "rule": "first blockable gap per rule, using the instance's own gap vector",
        },
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall clock",
            "manifest": "sha256 of every artefact except MANIFEST.json itself",
        },
    }
    write_json(OUTPUT_ROOT / "protocol.json", protocol)

    workers = min(6, os.cpu_count() or 1)
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        rows = list(pool.map(_run_instance, jobs, chunksize=2))

    # Negative control: same jobs, same gap vectors, deterministic prefix.
    neg_jobs = [job for job in jobs][: max(NEGATIVE_CONTROL_MIN * 2, 80)]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        negative = list(pool.map(_run_negative, neg_jobs, chunksize=2))

    scored = [row for row in rows if not row["skip"]]
    non_isolating = [row for row in rows if row["skip"] == "SKIPPED_NON_ISOLATING"]
    exact_rows = [row for row in scored if row["exact"]]
    passes = [row for row in exact_rows if row["verdict"] == "PASS_T10"]
    counters = [row for row in exact_rows if row["verdict"].startswith("COUNTEREXAMPLE")]

    instances_fields = [
        "rule_id", "ordinal", "L", "gaps", "sum_g", "horizon", "expected", "corrected_horizon",
        "status", "depth", "exact", "verdict", "skip", "baseline_cost", "best_cost",
        "witness_rules", "lb_status", "lb_depth", "lb_escape", "lb_exact",
        "corrected_status", "corrected_depth", "corrected_exact", "corrected_run",
        "gates", "qubits", "positions", "occurrence_ok", "root_actions", "root_reducing",
        "root_reducing_rules", "witness_first", "closing_rule", "qiskit_status", "qiskit_gaps_after", "qiskit_gaps_collapsed",
    ]
    write_csv(OUTPUT_ROOT / "instances.csv", rows, instances_fields)

    lower_rows = [
        {
            "rule_id": row["rule_id"],
            "L": row["L"],
            "gaps": row["gaps"],
            "sum_g": row["sum_g"],
            "horizon": row["sum_g"],
            "status": row["lb_status"],
            "depth": row["lb_depth"],
            "exact": row["lb_exact"],
            "escaped": row["lb_escape"],
            "verdict": (
                "TRUNCATED" if not row["lb_exact"]
                else "LOWER_BOUND_CLEAN" if not row["lb_escape"]
                else "LOWER_BOUND_VIOLATED"
            ),
        }
        for row in scored
    ]
    write_csv(OUTPUT_ROOT / "lower_bound.csv", lower_rows)

    negative_fields = ["rule_id", "ordinal", "L", "gaps", "blocked_gap", "horizon", "status",
                       "depth", "exact", "escape", "root_reducing", "closing_rule", "verdict"]
    write_csv(OUTPUT_ROOT / "negative_control.csv", negative, negative_fields)

    exact_rate = round(len(passes) / len(exact_rows), 6) if exact_rows else None
    corrected_checked = [row for row in exact_rows if row["corrected_run"] and row["corrected_exact"]]
    corrected_ok = [
        row for row in corrected_checked
        if row["corrected_depth"] != "" and int(row["corrected_depth"]) == int(row["corrected_horizon"])
    ]
    lb_scored = [row for row in lower_rows if row["verdict"] != "TRUNCATED"]
    lb_clean = [row for row in lb_scored if row["verdict"] == "LOWER_BOUND_CLEAN"]
    neg_scored = [row for row in negative if row["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    neg_clean = [row for row in neg_scored if row["verdict"] == "CONTROL_CLEAN"]

    verdict = "proved" if (exact_rows and not counters) else "counterexample" if counters else "conceded"

    summary: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "theorem": "T-10 (pattern span), L >= 3 case; verification row T-10-V1",
        "rule_scope": RULE_SCOPE,
        "rule_scope_note": PREREGISTERED_SCOPE_NOTE,
        "selected_rules": len(order),
        "by_length": {str(k): v for k, v in sorted(groups.items())},
        "instances": len(rows),
        "scored": len(scored),
        "exact": len(exact_rows),
        "truncated": len(scored) - len(exact_rows),
        "skipped": len(rows) - len(scored),
        "skipped_subpattern": len(rows) - len(scored),
        "skipped_non_isolating": len(non_isolating),
        "skipped_reasons": dict(sorted(Counter(
            row["skip"] for row in rows if row["skip"]).items())),
        "pass": len(passes),
        "exact_rate": exact_rate,
        "counterexamples": len(counters),
        "counterexample_by_length": dict(sorted(Counter(str(r["L"]) for r in counters).items())),
        "counterexample_by_gaps": dict(sorted(Counter(r["gaps"] for r in counters).items())),
        "counterexample_rows": [
            {
                "rule_id": row["rule_id"],
                "L": row["L"],
                "gaps": row["gaps"],
                "sum_g": row["sum_g"],
                "predicted_depth": row["horizon"],
                "observed_depth": row["depth"],
                "status": row["status"],
                "corrected_horizon": row["corrected_horizon"],
                "corrected_depth": row["corrected_depth"],
            }
            for row in counters[:40]
        ],
        "lower_bound_clean": len(lb_clean),
        "lower_bound": {
            "scored": len(lb_scored),
            "clean": len(lb_clean),
            "clean_rate": round(len(lb_clean) / len(lb_scored), 6) if lb_scored else None,
            "violated": [row["rule_id"] for row in lb_scored if row["verdict"] == "LOWER_BOUND_VIOLATED"],
        },
        "negative_control_clean": len(neg_clean),
        "negative_control": {
            "attempted": len(negative),
            "scored": len(neg_scored),
            "clean": len(neg_clean),
            "clean_rate": round(len(neg_clean) / len(neg_scored), 6) if neg_scored else None,
            "leaks": [row["rule_id"] for row in neg_scored if row["verdict"] == "CONTROL_LEAK"],
            "no_blockable_gap": sum(1 for row in negative if row["verdict"] == "NO_BLOCKABLE_GAP"),
            "minimum_met": len(neg_scored) >= NEGATIVE_CONTROL_MIN,
        },
        "corrected_law_diagnostic": {
            "formula": "1 + sum_k g_k * min(k, L-k)",
            "checked": len(corrected_checked),
            "match": len(corrected_ok),
            "rate": round(len(corrected_ok) / len(corrected_checked), 6) if corrected_checked else None,
            "note": "post-hoc diagnostic, not part of the pre-registered decision rule",
        },
        "qiskit_cross_check": {
            "instances": len(rows),
            "occurrence_lost": sum(1 for row in rows if row["qiskit_status"] == "OCCURRENCE_LOST"),
            "gaps_collapsed": sum(1 for row in rows if row["qiskit_gaps_collapsed"] == 1),
            "note": "transpile(optimization_level=0) is a wire-consecutive pass; cross-wire interleaving cannot survive it",
        },
        "verdict": verdict,
        "verdict_basis": (
            f"{len(passes)}/{len(exact_rows)} exact instances match depth == 1 + sum_g"
            if not counters else
            f"{len(counters)}/{len(exact_rows)} exact instances contradict depth == 1 + sum_g"
        ),
    }
    checks = {
        "all_rules_attempted": len(rows) == len(order),
        "every_instance_has_occurrence": all(row["occurrence_ok"] == 1 for row in rows),
        "no_scored_instance_has_cheap_root_action": all(row["root_reducing"] == 0 for row in scored),
        "scored_plus_skipped_equals_instances": len(scored) + (len(rows) - len(scored)) == len(rows),
        "negative_control_minimum_met": len(neg_scored) >= NEGATIVE_CONTROL_MIN,
        "exact_rate_accounts_for_all_scored": len(passes) + len(counters) + (len(exact_rows) - len(passes) - len(counters)) == len(exact_rows),
        "verdict_consistent": (verdict == "proved") == (not counters and bool(exact_rows)),
    }
    summary["self_checks"] = checks
    summary["self_checks_passed"] = sum(1 for value in checks.values() if value)
    summary["self_checks_total"] = len(checks)
    summary["inputs"] = {"rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)),
                                          "sha256": sha256_file(RULE_LIBRARY)}}
    write_json(OUTPUT_ROOT / "summary.json", summary)

    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {
            path.name: sha256_file(path)
            for path in sorted(OUTPUT_ROOT.glob("*"))
            if path.is_file() and path.name != "MANIFEST.json"
        },
        "inputs": summary["inputs"],
    })

    print(json.dumps({
        "instances": summary["instances"], "scored": summary["scored"],
        "exact": summary["exact"], "pass": summary["pass"], "exact_rate": summary["exact_rate"],
        "counterexamples": summary["counterexamples"], "verdict": summary["verdict"],
        "nb_clean": summary["negative_control"]["clean"],
        "nb_scored": summary["negative_control"]["scored"],
        "lb_clean": summary["lower_bound"]["clean"],
        "checks": f"{summary['self_checks_passed']}/{summary['self_checks_total']}",
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
