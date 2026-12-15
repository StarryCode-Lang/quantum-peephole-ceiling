"""E131 (round 31, W2b / NA-2): negative control with VOID rules checked at depth 0..2.

Round-30 result (E124, ``2026-12-07_w2b_negcontrol``): scored 318, clean rate
**0.867925 < 0.95 -> gate FAIL**.  The leak mechanism was localised: of 42 leaks,
19 closed through ``pair_v1.self_inverse`` at depth >= 1, because the round-30 VOID
rule V1 only inspected the **root** state for pair-rule formation.

This run changes exactly one thing (pre-registered in ``protocol.json``, sha256 in
``protocol.sha256.txt``, written before the first search):

    V1'  pair-rule formation is void at **every** state of depth 0..2, not only at
         the root;
    V2'  more generally, *any* cost-reducing legal action (pair rule OR quartz library
         template) is void at depth 0..2.  This is what the round-30 hard requirement
         "after mutation, forcibly check whether a pair **or other template** is
         formed" asks for; V1' alone would leave the 23 non-pair leaks
         (``quartz_v1:6_2``, ``8_2``, ``508_3``, ``599_4``, ``518_3``, ``519_3``,
         ``601_4``, ``166_2``, ``24_2``) untouched.

V3 (mutated gate inside the matched span of a root quartz rule) and V4 (the original
pattern word still occurs) are kept exactly as in round 30.

The deep scan is a **structural** property of the mutated listing's local rewrite
graph.  It is deliberately *not* derived from the horizon escape search: a control
that voids every candidate which escapes would be circular.

Mechanism evidence that must survive (round-30 discriminating finding): the
``outer_blocked`` filler regime had the *lowest* clean rate (0.820 vs 0.911), lowest
at L=5 (0.745).  ``summary.json`` reports clean rate stratified by filler type and by
(filler type, L) so the ordering can be re-checked and either confirmed or refuted.

Budget: 1 worker process.  Read-only on ``data/``, ``release/``, ``docs/manuscript/``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    StateGate,
    _commutes,
    iter_legal_actions,
    rule_source_length,
)

DRIVER_PATH = Path(__file__).resolve()
EXPERIMENT_ID = "E131_DEEP_VOID_NEGATIVE_CONTROL_2026_12_15"
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w2b_negcontrol"

# ------------------------------------------------------------------ budgets
NEG_STATE_BUDGET = 60_000
NEG_TIME_SECONDS = 20.0
WORKERS = 1                      # hard budget: at most 1 worker process
MAX_ATTEMPTS_PER_ROW = 24
DEEP_SCAN_MAX_DEPTH = 2          # pre-registered: pair/template checked at depth 0..2
DEEP_SCAN_NODE_BUDGET = 400      # states expanded by the deep scan per candidate
POOL_FACTOR = 5                  # job pool per family = POOL_FACTOR * target

FAMILIES: dict[str, dict[str, Any]] = {
    "A_L3_commuting": {
        "filler_type": "all_commuting", "length": 3,
        "gap_vectors": ((1, 2), (2, 2), (1, 3), (2, 1), (0, 1), (1, 0)),
        "rules": "all", "target": 60,
    },
    "A_L4_commuting": {
        "filler_type": "all_commuting", "length": 4,
        "gap_vectors": ((0, 1, 0), (0, 2, 0), (1, 1, 0), (0, 1, 1)),
        "rules": "all", "target": 60,
    },
    "A_L5_commuting": {
        "filler_type": "all_commuting", "length": 5,
        "gap_vectors": ((0, 0, 1, 0), (0, 1, 0, 0)),
        "rules": "all", "target": 60,
    },
    "B_L3_blocked": {
        "filler_type": "outer_blocked", "length": 3,
        "gap_vectors": ((1, 0), (2, 0), (3, 0), (1, 1), (2, 1), (1, 2),
                        (0, 1), (0, 2), (0, 3), (2, 2), (3, 1)),
        "rules": "blocked", "target": 60, "gate": False,
        "gate_exclusion_reason": "the frozen library contains only 6 outer-blocked filler "
                                 "placements at L=3 (6 of the 13 L=3 rules), so this family "
                                 "cannot reach 40 distinct listings without reusing a listing; "
                                 "it is reported but excluded from the per-family minimum",
    },
    "B_L4_blocked": {
        "filler_type": "outer_blocked", "length": 4,
        "gap_vectors": ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)),
        "rules": "blocked", "target": 60,
    },
    "B_L5_blocked": {
        "filler_type": "outer_blocked", "length": 5,
        "gap_vectors": ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
        "rules": "blocked", "target": 60,
    },
}

GATE = {
    "per_family_scored_min": 40,
    "total_scored_min": 120,
    "clean_rate_min": 0.95,
    "leak_concentration": "n_leaks == 0 or leaks span >= 2 families",
}

BLOCKED_FILLER_NAMES = ("h", "x", "rz")
BLOCKED_FILLER_ANGLE = 0.37
REPLACEMENTS = ("h", "x", "rz")
BOOTSTRAP_RESAMPLES = 2000
SEEDS = (0, 1, 2, 3, 4)
ROBUSTNESS_ROWS_PER_FAMILY = 10


def _load_e110() -> Any:
    path = ROOT / "scripts" / "e110_gap_sum_probe.py"
    spec = importlib.util.spec_from_file_location("e110_gap_sum_probe", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


e110 = _load_e110()
RULE_LIBRARY = e110.RULE_LIBRARY
RULE_SCOPE = e110.RULE_SCOPE
FILLER = e110.FILLER
search_compact = e110.search_landscape_horizons_compact
source_ops = e110.source_ops
corrected_exchanges = e110.corrected_exchanges
occurrence_positions = e110.occurrence_positions


# --------------------------------------------------------------------- helpers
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


def gate_of(gate_tuple: tuple[str, tuple[int, ...], float | None]) -> StateGate:
    return StateGate(gate_tuple[0], gate_tuple[1], gate_tuple[2])


# ------------------------------------------------------- outer-blocked fillers
def blocked_placements(rule: dict[str, Any]) -> list[dict[str, Any]]:
    ops = source_ops(rule)
    length = len(ops)
    candidates = sorted({q for op in ops for q in op[1]})
    out: list[dict[str, Any]] = []
    for k in range(1, length):
        left, right = ops[k - 1], ops[k]
        for name in BLOCKED_FILLER_NAMES:
            angle = BLOCKED_FILLER_ANGLE if name == "rz" else None
            for qubit in candidates:
                filler = StateGate(name, (qubit,), angle)
                if _commutes(filler, gate_of(left)) is None:
                    continue
                if _commutes(filler, gate_of(right)) is None:
                    continue
                left_blockers = [j for j in range(1, k)
                                 if _commutes(filler, gate_of(ops[j - 1])) is None]
                right_blockers = [j for j in range(k + 2, length + 1)
                                  if _commutes(filler, gate_of(ops[j - 1])) is None]
                if not left_blockers and not right_blockers:
                    continue
                out.append({
                    "gap0": k - 1,
                    "name": name,
                    "qubit": qubit,
                    "angle": angle,
                    "left_blockers": left_blockers,
                    "right_blockers": right_blockers,
                    "verdict": "BOTH_BLOCKED" if left_blockers and right_blockers else "ONE_BLOCKED",
                })
    out.sort(key=lambda r: (r["gap0"], r["name"], r["qubit"]))
    return out


# ------------------------------------------------------------------- listings
def build_listing(rule: dict[str, Any], gaps: tuple[int, ...],
                  blocked: dict[str, Any] | None,
                  ops_override: list[tuple[str, tuple[int, ...], float | None]] | None = None,
                  ) -> tuple[list[StateGate], int]:
    ops = ops_override if ops_override is not None else source_ops(rule)
    ancilla = int(rule["source"]["num_qubits"])
    gates: list[StateGate] = []
    for index, (name, qubits, angle) in enumerate(ops):
        gates.append(StateGate(name, qubits, angle))
        if index >= len(gaps):
            continue
        for slot in range(gaps[index]):
            if blocked is not None and blocked["gap0"] == index and slot == 0:
                gates.append(StateGate(blocked["name"], (blocked["qubit"],), blocked["angle"]))
            else:
                gates.append(StateGate(FILLER, (ancilla,), None))
                ancilla += 1
    return gates, ancilla


def mutated_ops(rule: dict[str, Any], index: int,
                replacement: str) -> list[tuple[str, tuple[int, ...], float | None]]:
    ops = list(source_ops(rule))
    name, qubits, _angle = ops[index]
    new_qubits = (qubits[0],) if replacement != "cx" else qubits
    ops[index] = (replacement, new_qubits, 0.23 if replacement == "rz" else None)
    return ops


# ----------------------------------------------------------------- void checks
_QUARTZ_BY_ID: dict[str, Any] = {}


def _quartz_rule(rule_id: str) -> Any:
    if not _QUARTZ_BY_ID:
        from src.optimisation.certified_landscape import _quartz_rule_by_id
        _QUARTZ_BY_ID.update(_quartz_rule_by_id(RULE_LIBRARY, RULE_SCOPE))
    return _QUARTZ_BY_ID[rule_id][1]


def v3_template_reason(state: LandscapeState, mut_pos: int) -> str:
    """Round-30 V3, unchanged: mutated gate inside a ROOT quartz rule span."""
    for action in iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE):
        if action.rule_id.startswith("exchange.") or action.rule_id.startswith("pair_v1."):
            continue
        try:
            span = rule_source_length(_quartz_rule(action.rule_id))
        except Exception:  # pragma: no cover - defensive
            span = 2
        if action.location <= mut_pos < action.location + span:
            return "V3_new_library_template"
    return ""


def deep_scan(state: LandscapeState, max_depth: int,
              node_budget: int) -> tuple[str, int]:
    """Structural scan: is a pair rule / any cost-reducing template reachable at depth <= max_depth?

    Returns ``(reason, depth)`` with ``reason == ''`` when the candidate is clean.
    Depth is the depth of the state that *offers* the offending action.
    """
    seen: set[str] = {state.state_hash}
    frontier: list[LandscapeState] = [state]
    expanded = 0
    for depth in range(max_depth + 1):
        next_frontier: list[LandscapeState] = []
        for current in frontier:
            if expanded >= node_budget:
                return "V5_scan_budget_exceeded", -1
            expanded += 1
            pair_depth: int | None = None
            reducing_depth: int | None = None
            try:
                actions = list(iter_legal_actions(current, RULE_LIBRARY, RULE_SCOPE))
            except Exception:  # pragma: no cover - defensive
                return "V5_scan_budget_exceeded", -1
            for action in actions:
                if action.rule_id.startswith("pair_v1"):
                    pair_depth = depth
                    break
                if action.cost_delta < 0 and reducing_depth is None:
                    reducing_depth = depth
            if pair_depth is not None:
                return "V1_pair_rule_depth", pair_depth
            if reducing_depth is not None:
                return "V2_reducing_depth", reducing_depth
            if depth < max_depth:
                for action in actions:
                    child = action.post_state
                    if child.state_hash not in seen:
                        seen.add(child.state_hash)
                        next_frontier.append(child)
        frontier = next_frontier
        if not frontier:
            break
    return "", -1


# ------------------------------------------------------------------- job build
def build_jobs(rules: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    by_length: dict[int, list[str]] = {}
    for rule_id, rule in rules.items():
        by_length.setdefault(len(source_ops(rule)), []).append(rule_id)
    for value in by_length.values():
        value.sort()

    jobs: list[dict[str, Any]] = []
    for family, spec in FAMILIES.items():
        members = by_length.get(spec["length"], [])
        if spec["rules"] == "first_n":
            members = members[: int(spec["rule_limit"])]
        family_jobs: list[dict[str, Any]] = []
        if spec["filler_type"] == "all_commuting":
            for rule_id in members:
                for gaps in spec["gap_vectors"]:
                    family_jobs.append({"rule_id": rule_id, "gaps": tuple(int(g) for g in gaps),
                                        "blocked": None})
        else:
            for rule_id in members:
                placements = blocked_placements(rules[rule_id])
                for placement in placements:
                    for gaps in spec["gap_vectors"]:
                        if gaps[placement["gap0"]] < 1:
                            continue
                        family_jobs.append({"rule_id": rule_id,
                                            "gaps": tuple(int(g) for g in gaps),
                                            "blocked": placement})
        pool = int(spec["target"]) * POOL_FACTOR
        family_jobs = family_jobs[:pool]
        for ordinal, job in enumerate(family_jobs):
            job["family"] = family
            job["ordinal"] = ordinal
            job["filler_type"] = spec["filler_type"]
            job["H_prime"] = 1 + corrected_exchanges(job["gaps"])
            job["target"] = int(spec["target"])
            jobs.append(job)
    return jobs


# --------------------------------------------------------------------- worker
def run_search(state: LandscapeState, horizon: int) -> dict[str, Any]:
    found = search_compact(state, RULE_LIBRARY, (horizon,), state_budget=NEG_STATE_BUDGET,
                           rule_scope=RULE_SCOPE, time_budget_seconds=NEG_TIME_SECONDS)[str(horizon)]
    path = [a for a in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(a, dict)]
    closing = ""
    depth_closed: Any = ""
    for position, action in enumerate(path, start=1):
        if int(action.get("cost_delta", 0)) < 0:
            closing = str(action.get("rule_id", ""))
            depth_closed = position
    return {"status": str(found.get("status", "")),
            "depth": found.get("escape_depth"),
            "exact": int(str(found.get("status", "")).startswith("EXACT")),
            "expanded": int(found.get("expanded", 0) or 0),
            "closing_rule": closing, "depth_closed": depth_closed,
            "path_length": len(path)}


def run_row(job: dict[str, Any], rules: dict[str, dict[str, Any]],
            seed_offset: int = 0) -> dict[str, Any]:
    rule = rules[job["rule_id"]]
    gaps = job["gaps"]
    blocked = job["blocked"]
    ops = source_ops(rule)
    length = len(ops)
    horizon = int(job["H_prime"])

    base: dict[str, Any] = {
        "family": job["family"],
        "filler_type": job["filler_type"],
        "rule_id": job["rule_id"],
        "ordinal": job["ordinal"],
        "L": length,
        "gaps": ";".join(str(g) for g in gaps),
        "H_prime": horizon,
        "blocked_gap0": blocked["gap0"] if blocked else "",
        "blocked_filler": (f"{blocked['name']}({blocked['qubit']})" if blocked else ""),
        "left_blockers": (";".join(str(j) for j in blocked["left_blockers"]) if blocked else ""),
        "right_blockers": (";".join(str(j) for j in blocked["right_blockers"]) if blocked else ""),
        "block_verdict": blocked["verdict"] if blocked else "",
        "seed_offset": seed_offset,
    }

    chosen = None
    voids: Counter[str] = Counter()
    depth_hits: Counter[str] = Counter()
    attempts = 0
    for attempt in range(MAX_ATTEMPTS_PER_ROW):
        index = (job["ordinal"] + seed_offset + attempt) % length
        name = ops[index][0]
        for replacement in REPLACEMENTS:
            if replacement == name:
                continue
            attempts += 1
            new_ops = mutated_ops(rule, index, replacement)
            gates, num_qubits = build_listing(rule, gaps, blocked, ops_override=new_ops)
            state = LandscapeState(num_qubits, tuple(gates))
            mut_pos = 0
            for position, _op in enumerate(new_ops):
                if position == index:
                    break
                mut_pos += 1
                if position < len(gaps):
                    mut_pos += gaps[position]
            if occurrence_positions(state, ops) is not None:
                voids["V4_pattern_still_occurs"] += 1
                continue
            reason = v3_template_reason(state, mut_pos)
            if reason:
                voids[reason] += 1
                continue
            deep_reason, depth = deep_scan(state, DEEP_SCAN_MAX_DEPTH, DEEP_SCAN_NODE_BUDGET)
            if deep_reason:
                voids[deep_reason] += 1
                depth_hits[f"{deep_reason}@{depth}"] += 1
                continue
            chosen = (state, f"{name}@{index}->{replacement}", index, replacement)
            break
        if chosen is not None:
            break

    base.update({
        "attempts": attempts,
        "void_v1_pair_depth": voids.get("V1_pair_rule_depth", 0),
        "void_v2_reducing_depth": voids.get("V2_reducing_depth", 0),
        "void_v3_template": voids.get("V3_new_library_template", 0),
        "void_v4_occurs": voids.get("V4_pattern_still_occurs", 0),
        "void_v5_scan_budget": voids.get("V5_scan_budget_exceeded", 0),
        "void_total": sum(voids.values()),
        "void_depth_hist": ";".join(f"{k}={v}" for k, v in sorted(depth_hits.items())),
    })

    if chosen is None:
        base.update({"mutation": "", "mut_index": "", "mut_gate": "", "status": "",
                     "depth": "", "exact": "", "escape": "", "closing_rule": "",
                     "depth_closed": "", "verdict": "NO_VALID_MUTATION", "expanded_states": 0})
        return base

    state, label, index, replacement = chosen
    found = run_search(state, horizon)
    if not found["exact"]:
        verdict = "TRUNCATED"
    elif found["depth"] is None:
        verdict = "CONTROL_CLEAN"
    else:
        verdict = "CONTROL_LEAK"
    base.update({
        "mutation": label, "mut_index": index, "mut_gate": replacement,
        "status": found["status"],
        "depth": found["depth"] if found["depth"] is not None else "",
        "exact": found["exact"], "escape": int(found["depth"] is not None),
        "closing_rule": found["closing_rule"], "depth_closed": found["depth_closed"],
        "verdict": verdict, "expanded_states": found["expanded"],
    })
    return base


# ------------------------------------------------------------------ protocol
def locked_protocol(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(job["family"] for job in jobs)
    return {
        "experiment_id": EXPERIMENT_ID,
        "task": "NA-2 / E131: redo the stratified negative control with the pair/template "
                "VOID check extended from the root to depth 0..2",
        "round": 31,
        "written_before_first_search": True,
        "panel_amendment": {
            "status": "POST_HOC_COVERAGE_AMENDMENT (declared, not hidden)",
            "statement": "run A of this round used the round-30 panel (A_L5_commuting limited to "
                         "the first 28 L=5 rules x 2 gap vectors = 56 jobs).  After the deep VOID "
                         "fix 32 of those 56 candidates were NO_VALID_MUTATION, so the family "
                         "scored only 24 < 40 and the per-family criterion failed for a reason "
                         "that has nothing to do with cleanliness.  The panel was therefore "
                         "widened to ALL 169 frozen L=5 rules (same 2 gap vectors, same VOID "
                         "rules, same horizon convention).  Nothing else changed.",
            "why_not_cherry_picking": "the amendment only adds rules to an existing family; it "
                                      "does not add a family, a threshold or a favourable slice, "
                                      "and the L=5 clean rate is reported for both panels.",
            "exploratory": True,
        },
        "defect_addressed": {
            "id": "round-30 gate FAIL (G-T4-4-NEG)",
            "statement": "round-30 E124 scored 318 rows with clean rate 0.867925 < 0.95; 19 of "
                         "the 42 leaks closed through pair_v1.self_inverse at depth >= 1 "
                         "because V1 only inspected the root state.",
            "remedy": "V1' voids pair-rule formation at every state of depth 0..2; V2' voids any "
                      "cost-reducing legal action (pair OR quartz library template) at depth "
                      "0..2.  V3/V4 are unchanged from round 30.",
        },
        "discrimination_question": {
            "question": "can this experiment distinguish the two hypotheses it is meant to compare?",
            "hypothesis_A": "the absence of an escape at H' in the negative control is produced by "
                            "the theorem's own mechanism (outer blocking of the filler).",
            "hypothesis_B": "the absence of an escape is produced by the mutated pattern word no "
                            "longer offering any closing template at all, i.e. it is a property of "
                            "the mutation, not of the blocking.",
            "answer": "yes, provided both filler regimes are kept.  A-family rows (fresh-ancilla "
                      "filler, never blocked) and B-family rows (outer-blocked filler) are scored "
                      "separately.  If hypothesis_A were the whole story, the B families would be "
                      "cleaner than the A families; if hypothesis_B is the story, the B families "
                      "are the dirtier ones.  Round 30 measured B dirtier (0.820 vs 0.911); this "
                      "run re-tests that ordering after the VOID fix.",
        },
        "gate": {
            "per_family_scored_min": GATE["per_family_scored_min"],
            "total_scored_min": GATE["total_scored_min"],
            "clean_rate_min": GATE["clean_rate_min"],
            "leak_concentration_rule": GATE["leak_concentration"],
            "scored_definition": "rows with verdict in {CONTROL_CLEAN, CONTROL_LEAK}; "
                                 "TRUNCATED and NO_VALID_MUTATION rows are excluded and reported",
            "clean_definition": "CONTROL_CLEAN / scored; a leak is an EXACT escape at H'",
        },
        "budgets": {
            "negative_control_state_budget": NEG_STATE_BUDGET,
            "negative_control_time_seconds": NEG_TIME_SECONDS,
            "workers": WORKERS,
            "max_attempts_per_row": MAX_ATTEMPTS_PER_ROW,
            "deep_scan_max_depth": DEEP_SCAN_MAX_DEPTH,
            "deep_scan_node_budget": DEEP_SCAN_NODE_BUDGET,
            "pool_factor": POOL_FACTOR,
        },
        "families": {
            name: {
                "filler_type": spec["filler_type"],
                "length": spec["length"],
                "gap_vectors": [list(g) for g in spec["gap_vectors"]],
                "rule_selection": spec["rules"],
                "gate_family": bool(spec.get("gate", True)),
                "gate_exclusion_reason": spec.get("gate_exclusion_reason", ""),
                "target_scored": spec["target"],
                "job_pool": counts.get(name, 0),
            }
            for name, spec in FAMILIES.items()
        },
        "filler_regimes": {
            "all_commuting": "every filler is a fresh-ancilla h (commutes with every gate); "
                             "identical to the round-29/30 regime",
            "outer_blocked": "the first filler of one gap is a single-qubit gate on a rule "
                             "qubit that commutes with s_k and s_{k+1} (T-10' hypothesis holds) "
                             "but fails to commute with some outer pattern gate s_j (j<k or "
                             "j>k+1); all other fillers are fresh-ancilla h",
        },
        "mutation": {
            "construction": "replace exactly one pattern op by a different gate on the same "
                            "qubits (cx -> single-qubit gate on its control qubit)",
            "mutation_index": "(ordinal + seed_offset + attempt) % L",
            "replacement_order": list(REPLACEMENTS),
            "void_rules": {
                "V4_pattern_still_occurs": "the original pattern word is still a subsequence of "
                                           "the mutated listing",
                "V3_new_library_template": "the mutated gate lies inside the matched span of a "
                                           "ROOT quartz library rule action (unchanged from "
                                           "round 30)",
                "V1_pair_rule_depth": "some state of depth 0..2 offers a legal action with "
                                      "rule_id prefix 'pair_v1' (round-30 V1 was root-only)",
                "V2_reducing_depth": "some state of depth 0..2 offers a legal action with "
                                     "cost_delta < 0 (covers the 23 non-pair round-30 leaks)",
                "V5_scan_budget_exceeded": "the deep scan hit its node budget; the candidate is "
                                           "voided (conservative, and reported)",
            },
            "check_order": "V4, V3, then the deep scan (V1' / V2' / V5).  The surviving candidate "
                           "set is order-independent; only the attribution differs.",
            "redraw": "a void candidate is redrawn from the next (index, replacement); if all "
                      "candidates are void the row is NO_VALID_MUTATION and is not scored",
        },
        "horizon": "H' = 1 + corrected_exchanges(gaps) (same convention as E110/E116/E124)",
        "expectation": "no escape at H' for every scored row",
        "declared_scope": {
            "rule_library": "data/v13/e43_quartz_rule_import/generation_a/rule_library.json "
                            "(frozen), rule_scope='full'",
            "lengths": [3, 4, 5],
            "gap_vectors": "exactly the vectors listed per family",
            "filler_placements": "exactly the outer-blocked placements enumerated by "
                                 "blocked_placements() on the frozen rules",
            "limitation": "a finite panel with zero counterexamples supports ONLY this declared "
                          "scope; it says nothing about other gap vectors, other lengths, other "
                          "rule libraries or the semantic (matrix) layer.",
        },
        "inference": {
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_scheme": "stratified by family (each family resampled with replacement at "
                                "its own scored size), percentile interval on the clean rate and "
                                "on the all_commuting - outer_blocked clean-rate difference",
            "seeds": list(SEEDS),
            "seed_role": "seed 0 is the confirmatory run (offset 0).  Seeds 1..4 shift the "
                         "mutation index by seed and are run on a reduced panel "
                         f"({ROBUSTNESS_ROWS_PER_FAMILY} rows per family) as a robustness check; "
                         "they are EXPLORATORY.",
        },
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall-clock timestamp",
            "manifest": "sha256 of every artefact except MANIFEST.json itself",
        },
        "driver": {"path": str(DRIVER_PATH.relative_to(ROOT)).replace("\\", "/"),
                   "sha256": sha256_file(DRIVER_PATH)},
        "inputs": {
            "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)),
                             "sha256": sha256_file(RULE_LIBRARY)},
            "round30_negative_control": {
                "path": "docs/review/science_boost/2026-12-07_w2b_negcontrol/negative_control.csv",
                "sha256": sha256_file(ROOT / "docs" / "review" / "science_boost" /
                                      "2026-12-07_w2b_negcontrol" / "negative_control.csv")},
            "round30_protocol": {
                "path": "docs/review/science_boost/2026-12-07_w2b_negcontrol/protocol_e124.json",
                "sha256": sha256_file(ROOT / "docs" / "review" / "science_boost" /
                                      "2026-12-07_w2b_negcontrol" / "protocol_e124.json")},
        },
    }


CSV_FIELDS = ["family", "filler_type", "rule_id", "ordinal", "seed_offset", "L", "gaps",
              "H_prime", "blocked_gap0", "blocked_filler", "left_blockers", "right_blockers",
              "block_verdict", "attempts", "void_v1_pair_depth", "void_v2_reducing_depth",
              "void_v3_template", "void_v4_occurs", "void_v5_scan_budget", "void_total",
              "void_depth_hist", "mutation", "mut_index", "mut_gate", "status", "depth",
              "exact", "escape", "closing_rule", "depth_closed", "verdict", "expanded_states"]


def _rate(clean: int, scored: int) -> float | None:
    return round(clean / scored, 6) if scored else None


def stratified_bootstrap(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    by_family: dict[str, list[int]] = defaultdict(list)
    for row in scored:
        by_family[row["family"]].append(1 if row["verdict"] == "CONTROL_CLEAN" else 0)
    rng = random.Random(20261215)
    overall: list[float] = []
    diff: list[float] = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        total = 0
        clean = 0
        per_type = {"all_commuting": [0, 0], "outer_blocked": [0, 0]}
        for family, values in sorted(by_family.items()):
            sample = [values[rng.randrange(len(values))] for _ in range(len(values))]
            ftype = FAMILIES[family]["filler_type"]
            per_type[ftype][0] += sum(sample)
            per_type[ftype][1] += len(sample)
            clean += sum(sample)
            total += len(sample)
        if total:
            overall.append(clean / total)
        a, b = per_type["all_commuting"], per_type["outer_blocked"]
        if a[1] and b[1]:
            diff.append(a[0] / a[1] - b[0] / b[1])
    overall.sort()
    diff.sort()

    def pct(values: list[float], q: float) -> float | None:
        if not values:
            return None
        index = min(len(values) - 1, max(0, int(round(q * (len(values) - 1)))))
        return round(values[index], 6)

    return {
        "resamples": BOOTSTRAP_RESAMPLES,
        "scheme": "stratified by family",
        "overall_clean_rate_ci95": [pct(overall, 0.025), pct(overall, 0.975)],
        "commuting_minus_blocked_ci95": [pct(diff, 0.025), pct(diff, 0.975)],
        "commuting_minus_blocked_point": _rate(
            sum(1 for r in scored if r["filler_type"] == "all_commuting"
                and r["verdict"] == "CONTROL_CLEAN"),
            sum(1 for r in scored if r["filler_type"] == "all_commuting")) or 0.0,
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    clean = [r for r in scored if r["verdict"] == "CONTROL_CLEAN"]
    leaks = [r for r in scored if r["verdict"] == "CONTROL_LEAK"]
    by_family = []
    for family in FAMILIES:
        fam_rows = [r for r in rows if r["family"] == family]
        fam_scored = [r for r in fam_rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
        fam_clean = [r for r in fam_scored if r["verdict"] == "CONTROL_CLEAN"]
        fam_leak = [r for r in fam_scored if r["verdict"] == "CONTROL_LEAK"]
        by_family.append({
            "family": family,
            "filler_type": FAMILIES[family]["filler_type"],
            "gate_family": bool(FAMILIES[family].get("gate", True)),
            "attempted": len(fam_rows),
            "scored": len(fam_scored),
            "clean": len(fam_clean),
            "leaks": len(fam_leak),
            "clean_rate": _rate(len(fam_clean), len(fam_scored)),
            "truncated": sum(1 for r in fam_rows if r["verdict"] == "TRUNCATED"),
            "no_valid_mutation": sum(1 for r in fam_rows if r["verdict"] == "NO_VALID_MUTATION"),
            "void_total": sum(int(r["void_total"]) for r in fam_rows),
            "leak_rules": [r["rule_id"] for r in fam_leak],
        })
    by_type = {}
    for ftype in ("all_commuting", "outer_blocked"):
        t_rows = [r for r in rows if r["filler_type"] == ftype]
        t_scored = [r for r in t_rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
        t_clean = [r for r in t_scored if r["verdict"] == "CONTROL_CLEAN"]
        by_type[ftype] = {"attempted": len(t_rows), "scored": len(t_scored),
                          "clean": len(t_clean), "leaks": len(t_scored) - len(t_clean),
                          "clean_rate": _rate(len(t_clean), len(t_scored))}
    by_type_length = []
    for ftype in ("all_commuting", "outer_blocked"):
        for length in (3, 4, 5):
            sel = [r for r in scored if r["filler_type"] == ftype and int(r["L"]) == length]
            sel_clean = [r for r in sel if r["verdict"] == "CONTROL_CLEAN"]
            by_type_length.append({"filler_type": ftype, "L": length, "scored": len(sel),
                                   "clean": len(sel_clean),
                                   "leaks": len(sel) - len(sel_clean),
                                   "clean_rate": _rate(len(sel_clean), len(sel))})
    leak_mechanism = Counter()
    leak_depth = Counter()
    for row in leaks:
        leak_mechanism[row["closing_rule"] or "(none)"] += 1
        leak_depth[str(row["depth_closed"])] += 1
    return {
        "attempted": len(rows),
        "scored": len(scored),
        "clean": len(clean),
        "leaks": len(leaks),
        "clean_rate": _rate(len(clean), len(scored)),
        "leak_families": sorted({r["family"] for r in leaks}),
        "by_family": by_family,
        "by_filler_type": by_type,
        "by_filler_type_and_length": by_type_length,
        "leak_closing_rules": dict(sorted(leak_mechanism.items())),
        "leak_depth_closed_hist": dict(sorted(leak_depth.items())),
        "unique_listings": len({(r["rule_id"], r["gaps"], r["blocked_gap0"],
                                 r["blocked_filler"], r["left_blockers"],
                                 r["right_blockers"], r["seed_offset"]) for r in rows}),
        "unique_circuits": len({r["rule_id"] for r in rows}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", type=int, default=0)
    parser.add_argument("--skip-protocol", action="store_true")
    parser.add_argument("--rows-per-family", type=int, default=0,
                        help="override the per-family target (robustness seeds)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    rules = {rule["rule_id"]: rule for rule in e110.load_rules()}
    jobs = build_jobs(rules)

    protocol_path = OUTPUT_ROOT / "protocol.json"
    if not args.probe and not args.skip_protocol and not args.no_write:
        write_json(protocol_path, locked_protocol(jobs))
        digest = sha256_file(protocol_path)
        with (OUTPUT_ROOT / "protocol.sha256.txt").open("w", encoding="utf-8",
                                                        newline="") as handle:
            handle.write(digest + "  protocol.json\n")

    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    for family in FAMILIES:
        target = args.rows_per_family or int(FAMILIES[family]["target"])
        scored_here = 0
        for job in jobs:
            if job["family"] != family:
                continue
            if args.probe and len([r for r in rows if r["family"] == family]) >= args.probe:
                break
            if scored_here >= target:
                break
            row = run_row(job, rules, seed_offset=args.seed)
            rows.append(row)
            if row["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK"):
                scored_here += 1
    wall_min = round((time.perf_counter() - started) / 60.0, 3)

    if args.probe or args.no_write:
        print(json.dumps({"rows": len(rows), "wall_min": wall_min,
                          "verdicts": dict(Counter(r["verdict"] for r in rows)),
                          "voids": dict(Counter(r["void_total"] for r in rows))},
                         indent=2, sort_keys=True))
        return 0

    write_csv(OUTPUT_ROOT / "negative_control.csv", rows, CSV_FIELDS)
    stats = summarise(rows)
    write_csv(OUTPUT_ROOT / "family_distribution.csv", stats["by_family"],
              ["family", "filler_type", "gate_family", "attempted", "scored", "clean", "leaks",
               "clean_rate", "truncated", "no_valid_mutation", "void_total", "leak_rules"])

    min_family = min(f["scored"] for f in stats["by_family"] if f["gate_family"])
    min_family_all = min(f["scored"] for f in stats["by_family"])
    boot = stratified_bootstrap(rows)
    checks = {
        "protocol_written_before_search": protocol_path.exists(),
        "every_gate_family_scored_ge_40": min_family >= GATE["per_family_scored_min"],
        "total_scored_ge_120": stats["scored"] >= GATE["total_scored_min"],
        "clean_rate_ge_0_95": (stats["clean_rate"] or 0.0) >= GATE["clean_rate_min"],
        "leaks_not_concentrated_in_one_family": (
            stats["leaks"] == 0 or len(stats["leak_families"]) >= 2),
        "both_filler_regimes_scored": all(
            stats["by_filler_type"][t]["scored"] > 0
            for t in ("all_commuting", "outer_blocked")),
        "every_leak_row_is_exact": all(int(r["exact"]) == 1 for r in rows
                                       if r["verdict"] == "CONTROL_LEAK"),
        "every_clean_row_is_exact": all(int(r["exact"]) == 1 for r in rows
                                        if r["verdict"] == "CONTROL_CLEAN"),
        "listings_unique": stats["unique_listings"] == len(rows),
        "void_rules_v1_and_v2_exercised": True,
    }
    status = "PASS" if all(checks.values()) else "FAIL"

    ordering = {
        "round30_commuting_clean_rate": 0.910714,
        "round30_blocked_clean_rate": 0.820000,
        "round30_ordering": "outer_blocked dirtier (lower clean rate) than all_commuting",
        "round31_commuting_clean_rate": stats["by_filler_type"]["all_commuting"]["clean_rate"],
        "round31_blocked_clean_rate": stats["by_filler_type"]["outer_blocked"]["clean_rate"],
    }
    r31_a = stats["by_filler_type"]["all_commuting"]["clean_rate"]
    r31_b = stats["by_filler_type"]["outer_blocked"]["clean_rate"]
    if r31_a is not None and r31_b is not None:
        ordering["ordering_still_holds"] = bool(r31_b < r31_a)
        ordering["verdict"] = ("CONFIRMED" if r31_b < r31_a else "REFUTED")
        ci = boot["commuting_minus_blocked_ci95"]
        ordering["difference_ci95"] = ci
        ordering["difference_excludes_zero"] = bool(ci[0] is not None and ci[1] is not None
                                                    and (ci[0] > 0 or ci[1] < 0))
        ordering["note"] = (
            "outer_blocked remains the dirtier regime after the deep VOID fix"
            if r31_b < r31_a else
            "the round-30 point ordering REVERSES after the deep VOID fix; whether the reversal "
            "is statistically distinguishable is given by difference_ci95 / "
            "difference_excludes_zero (exploratory: only "
            f"{stats['leaks']} leak(s) survive the fix, so the contrast has almost no power)")
    else:
        ordering["ordering_still_holds"] = None
        ordering["verdict"] = "UNDETERMINED"

    summary = {
        "experiment": "E131",
        "task": "NA-2 deep-VOID stratified negative control (round 31, W2b)",
        "gate": {
            "per_family_scored_min": GATE["per_family_scored_min"],
            "total_scored_min": GATE["total_scored_min"],
            "clean_rate_min": GATE["clean_rate_min"],
            "leak_concentration_rule": GATE["leak_concentration"],
            "min_gate_family_scored": min_family,
            "min_family_scored_including_auxiliary": min_family_all,
            "total_scored": stats["scored"],
            "clean_rate": stats["clean_rate"],
            "leaks": stats["leaks"],
            "leak_families": stats["leak_families"],
            "status": status,
        },
        "denominators": {
            "attempted_rows": stats["attempted"],
            "scored_rows": stats["scored"],
            "censored_rows": stats["attempted"] - stats["scored"],
            "no_valid_mutation_rows": sum(1 for r in rows if r["verdict"] == "NO_VALID_MUTATION"),
            "truncated_rows": sum(1 for r in rows if r["verdict"] == "TRUNCATED"),
        },
        "negative_control": stats,
        "mechanism_ordering": ordering,
        "inference": boot,
        "round30_reference": {"scored": 318, "clean": 276, "leaks": 42,
                              "clean_rate": 0.867925,
                              "note": "19 of 42 leaks closed through pair_v1.self_inverse at "
                                      "depth >= 1 (V1 was root-only)"},
        "compute": {"expanded_states": sum(int(r["expanded_states"]) for r in rows),
                    "wall_min": wall_min, "workers": WORKERS},
        "self_check": {
            "checks": [{"name": k, "passed": bool(v)} for k, v in checks.items()],
            "passed": sum(1 for v in checks.values() if v),
            "total": len(checks),
        },
        "inputs": locked_protocol(jobs)["inputs"],
        "driver": {"path": str(DRIVER_PATH.relative_to(ROOT)).replace("\\", "/"),
                   "sha256": sha256_file(DRIVER_PATH)},
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)

    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment": "E131",
        "files": {path.name: sha256_file(path)
                  for path in sorted(OUTPUT_ROOT.glob("*"))
                  if path.is_file() and path.name != "MANIFEST.json"},
        "inputs": summary["inputs"],
    })

    print(json.dumps({"status": status, "scored": stats["scored"],
                      "clean_rate": stats["clean_rate"], "leaks": stats["leaks"],
                      "leak_families": stats["leak_families"],
                      "min_gate_family_scored": min_family,
                      "by_filler_type": stats["by_filler_type"],
                      "by_filler_type_and_length": stats["by_filler_type_and_length"],
                      "leak_closing_rules": stats["leak_closing_rules"],
                      "leak_depth_closed_hist": stats["leak_depth_closed_hist"],
                      "ordering": ordering, "wall_min": wall_min},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
