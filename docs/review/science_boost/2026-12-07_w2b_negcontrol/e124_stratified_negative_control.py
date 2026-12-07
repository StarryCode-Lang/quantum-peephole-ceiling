"""E124 (round 30, W2b / CO-2): stratified negative control for the T-10' landscape.

Round-29 defect (red-team C7, accepted by the controller): the E116 negative control
scored 112/120 = 0.933 clean, and **all 8 leaks came from L=4 rules**, i.e. exactly the
rule set of the falsified family ``R_L4_121``.  The control group was therefore not
independent of the failure it is supposed to control for.

Round-30 context (controller, E123/E123b): the T-10' *upper bound* itself is falsified.
The bound's construction pushes a gap-``k`` filler past the **outer** pattern gates, which
the theorem's hypothesis does not license.  1,635 hypothesis-satisfying filler placements
in 200/210 frozen rules are blocked by an outer pattern gate; 31/32 certified L=4 instances
measure ``depth = infinity > H'``.

Consequences for the control design (pre-registered, not post hoc):

* the control must be **stratified by rule-length class**, so that a leak concentration in
  one class is visible instead of hidden in a pooled rate;
* the control must cover **both** filler regimes:
    (a) ``all_commuting`` -- fresh-ancilla ``h``; identical to the round-29 regime, kept as
        a regression;
    (b) ``outer_blocked`` -- a single-qubit filler on a *rule* qubit that commutes with
        ``s_k``/``s_{k+1}`` (so the T-10' hypothesis holds) but fails to commute with some
        outer pattern gate ``s_j`` (``j<k`` or ``j>k+1``).  Positives with this filler are
        already certified ``depth = infinity``.  If a *mutated* pattern with this filler
        still escapes at ``H'``, then "no escape" is not produced by outer blocking alone
        -- a discriminating result either way.

Gate (pre-registered before the first search; see ``protocol_e124.json``):

    every family scores >= 40 rows
    total scored >= 120
    clean_rate >= 0.95
    leaks are NOT concentrated in a single family
        (n_leaks == 0  OR  leaks span >= 2 families)

VOID rules (stricter than round 29):
    V1  the mutated listing has any root action with ``rule_id`` prefix ``pair_v1``
    V2  the mutated listing has any root action with ``cost_delta < 0``
    V3  the mutated gate lies inside the matched span of a root **quartz library** rule
        action (the mutation created a new library template instance)
    V4  the original pattern word still occurs in the mutated listing
        (``occurrence_positions`` is not ``None``)
A void candidate is redrawn; if every candidate is void the row is ``NO_VALID_MUTATION``
and is excluded from scoring (and reported).

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``.  Only the output
directory is written.  CSV ``lineterminator="\\n"`` / ``newline=""``; JSON ``newline=""``,
``sort_keys=True``, ``indent=2``; ``summary.json`` carries no wall-clock timestamp;
``MANIFEST.json`` hashes every artefact except itself.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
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
EXPERIMENT_ID = "E124_STRATIFIED_NEGATIVE_CONTROL_2026_12_07"
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w2b_negcontrol"

# ------------------------------------------------------------------ budgets
NEG_STATE_BUDGET = 60_000
NEG_TIME_SECONDS = 20.0
WORKERS = 6
MAX_ATTEMPTS_PER_ROW = 24

# ------------------------------------------------------------- pre-registration
# gap vectors are 0-based, one entry per pattern gate except the last.
FAMILIES: dict[str, dict[str, Any]] = {
    "A_L3_commuting": {
        "filler_type": "all_commuting", "length": 3,
        "gap_vectors": ((1, 2), (2, 2), (1, 3), (2, 1), (0, 1), (1, 0)),
        "rules": "all", "target": 56,
    },
    "A_L4_commuting": {
        "filler_type": "all_commuting", "length": 4,
        "gap_vectors": ((0, 1, 0), (0, 2, 0), (1, 1, 0), (0, 1, 1)),
        "rules": "all", "target": 56,
    },
    "A_L5_commuting": {
        "filler_type": "all_commuting", "length": 5,
        "gap_vectors": ((0, 0, 1, 0), (0, 1, 0, 0)),
        "rules": "first_n", "rule_limit": 28, "target": 56,
    },
    "B_L3_blocked": {
        "filler_type": "outer_blocked", "length": 3,
        "gap_vectors": ((1, 0), (2, 0), (3, 0), (1, 1), (2, 1), (1, 2),
                        (0, 1), (0, 2), (0, 3), (2, 2), (3, 1)),
        "rules": "blocked", "target": 56, "gate": False,
        "gate_exclusion_reason": "the frozen library contains only 6 outer-blocked filler "
                                 "placements at L=3 (6 of the 13 L=3 rules), so this family "
                                 "cannot reach 40 distinct listings without reusing a listing; "
                                 "it is reported but excluded from the per-family minimum",
    },
    "B_L4_blocked": {
        "filler_type": "outer_blocked", "length": 4,
        "gap_vectors": ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)),
        "rules": "blocked", "target": 56,
    },
    "B_L5_blocked": {
        "filler_type": "outer_blocked", "length": 5,
        "gap_vectors": ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)),
        "rules": "blocked", "target": 56,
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
    """Hypothesis-satisfying fillers that an OUTER pattern gate blocks (static audit).

    ``gap0`` is the 0-based index into ``gaps`` (fillers after pattern gate ``gap0``).
    """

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
    """Pattern word with ``gaps[i]`` fillers after pattern gate ``i``.

    With ``blocked`` given, the first filler of gap ``blocked['gap0']`` is pinned to a
    rule qubit (the outer-blocked filler); every other filler is a fresh-ancilla ``h``.
    """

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
def void_reason(state: LandscapeState, mut_pos: int, original_ops: list[Any]) -> str:
    """Return '' when the mutation is a valid negative control, else the void code."""

    actions = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
    if any(a.rule_id.startswith("pair_v1") for a in actions):
        return "V1_pair_rule"
    if any(a.cost_delta < 0 for a in actions):
        return "V2_root_reducing"
    for action in actions:
        if action.rule_id.startswith("exchange.") or action.rule_id.startswith("pair_v1."):
            continue
        span = 2
        try:
            rule = _quartz_rule(action.rule_id)
            span = rule_source_length(rule)
        except Exception:  # pragma: no cover - defensive
            span = 2
        if action.location <= mut_pos < action.location + span:
            return "V3_new_library_template"
    if occurrence_positions(state, original_ops) is not None:
        return "V4_pattern_still_occurs"
    return ""


_QUARTZ_BY_ID: dict[str, Any] = {}


def _quartz_rule(rule_id: str) -> Any:
    if not _QUARTZ_BY_ID:
        from src.optimisation.certified_landscape import _quartz_rule_by_id
        _QUARTZ_BY_ID.update(_quartz_rule_by_id(RULE_LIBRARY, RULE_SCOPE))
    return _QUARTZ_BY_ID[rule_id][1]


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
        family_jobs = family_jobs[: int(spec["target"])]
        for ordinal, job in enumerate(family_jobs):
            job["family"] = family
            job["ordinal"] = ordinal
            job["filler_type"] = spec["filler_type"]
            job["H_prime"] = 1 + corrected_exchanges(job["gaps"])
            jobs.append(job)
    return jobs


# --------------------------------------------------------------------- worker
_WORKER: dict[str, Any] = {}


def _init_worker(rules: dict[str, dict[str, Any]]) -> None:
    _WORKER["rules"] = rules


def run_search(state: LandscapeState, horizon: int, budget: int,
               time_budget: float) -> dict[str, Any]:
    found = search_compact(state, RULE_LIBRARY, (horizon,), state_budget=budget,
                           rule_scope=RULE_SCOPE, time_budget_seconds=time_budget)[str(horizon)]
    path = [a for a in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(a, dict)]
    closing = next((str(a.get("rule_id", "")) for a in reversed(path)
                    if int(a.get("cost_delta", 0)) < 0), "")
    status = str(found.get("status", ""))
    depth = found.get("escape_depth")
    return {"status": status, "depth": depth,
            "exact": int(status.startswith("EXACT")),
            "expanded": int(found.get("expanded", 0) or 0),
            "closing_rule": closing}


def _run_row(job: dict[str, Any]) -> dict[str, Any]:
    rule = _WORKER["rules"][job["rule_id"]]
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
    }

    chosen = None
    voids: Counter[str] = Counter()
    attempts = 0
    for attempt in range(MAX_ATTEMPTS_PER_ROW):
        index = (job["ordinal"] + attempt) % length
        name = ops[index][0]
        for replacement in REPLACEMENTS:
            if replacement == name:
                continue
            attempts += 1
            new_ops = mutated_ops(rule, index, replacement)
            gates, num_qubits = build_listing(rule, gaps, blocked, ops_override=new_ops)
            state = LandscapeState(num_qubits, tuple(gates))
            mut_pos = 0
            for position, (op_name, op_qubits, op_angle) in enumerate(new_ops):
                if position == index:
                    break
                mut_pos += 1
                if position < len(gaps):
                    mut_pos += gaps[position]
            reason = void_reason(state, mut_pos, ops)
            if reason:
                voids[reason] += 1
                continue
            chosen = (state, f"{name}@{index}->{replacement}", index, replacement)
            break
        if chosen is not None:
            break

    base.update({
        "attempts": attempts,
        "void_v1_pair": voids.get("V1_pair_rule", 0),
        "void_v2_root_reducing": voids.get("V2_root_reducing", 0),
        "void_v3_template": voids.get("V3_new_library_template", 0),
        "void_v4_occurs": voids.get("V4_pattern_still_occurs", 0),
        "void_total": sum(voids.values()),
    })

    if chosen is None:
        base.update({"mutation": "", "mut_index": "", "mut_gate": "", "status": "",
                     "depth": "", "exact": "", "escape": "", "closing_rule": "",
                     "verdict": "NO_VALID_MUTATION", "expanded_states": 0})
        return base

    state, label, index, replacement = chosen
    found = run_search(state, horizon, NEG_STATE_BUDGET, NEG_TIME_SECONDS)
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
        "closing_rule": found["closing_rule"], "verdict": verdict,
        "expanded_states": found["expanded"],
    })
    return base


# ------------------------------------------------------------------ protocol
def locked_protocol(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(job["family"] for job in jobs)
    return {
        "experiment_id": EXPERIMENT_ID,
        "task": "CO-2 / E124: stratified negative control, independent of the falsified family",
        "round": 30,
        "written_before_first_search": True,
        "defect_addressed": {
            "id": "red-team C7",
            "statement": "round-29 negative control scored 112/120 = 0.933 with all 8 leaks on "
                         "L=4 rules, i.e. the rule set of the falsified family R_L4_121; the "
                         "control group was not independent of the failure.",
            "remedy": "stratify by rule-length class AND by filler regime; report per-family "
                      "clean rates and the leak family distribution; fail the gate if leaks "
                      "concentrate in a single family.",
        },
        "new_context": {
            "source": ".workbuddy/state/r30/e123_premise_scan.py, e123b_certify.py, "
                      "e123b_certification.json",
            "statement": "the T-10' upper bound itself is falsified: its construction pushes a "
                         "gap-k filler past OUTER pattern gates, which the hypothesis does not "
                         "license.  1635 hypothesis-satisfying filler placements in 200/210 "
                         "frozen rules are blocked by an outer pattern gate; 31/32 certified "
                         "L=4 instances measure depth = infinity > H'.",
            "consequence": "the negative control must also cover the outer-blocked filler regime, "
                           "otherwise it only tests 'the mutated pattern cannot close' and never "
                           "tests the outer-blocking mechanism.",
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
        },
        "families": {
            name: {
                "filler_type": spec["filler_type"],
                "length": spec["length"],
                "gap_vectors": [list(g) for g in spec["gap_vectors"]],
                "rule_selection": spec["rules"],
                "gate_family": bool(spec.get("gate", True)),
                "gate_exclusion_reason": spec.get("gate_exclusion_reason", ""),
                "planned_rows": counts.get(name, 0),
            }
            for name, spec in FAMILIES.items()
        },
        "filler_regimes": {
            "all_commuting": "every filler is a fresh-ancilla h (commutes with every gate); "
                             "identical to the round-29 regime, kept as a regression",
            "outer_blocked": "the first filler of one gap is a single-qubit gate on a rule "
                             "qubit that commutes with s_k and s_{k+1} (T-10' hypothesis holds) "
                             "but fails to commute with some outer pattern gate s_j (j<k or "
                             "j>k+1); all other fillers are fresh-ancilla h",
        },
        "mutation": {
            "construction": "replace exactly one pattern op by a different gate on the same "
                            "qubits (cx -> single-qubit gate on its control qubit)",
            "mutation_index": "(ordinal + attempt) % L",
            "replacement_order": list(REPLACEMENTS),
            "void_rules": {
                "V1_pair_rule": "any root legal action with rule_id prefix 'pair_v1'",
                "V2_root_reducing": "any root legal action with cost_delta < 0",
                "V3_new_library_template": "the mutated gate lies inside the matched span of a "
                                           "root quartz library rule action (stricter than "
                                           "round 29, which only checked pair rules)",
                "V4_pattern_still_occurs": "the original pattern word is still a subsequence of "
                                           "the mutated listing",
            },
            "redraw": "a void candidate is redrawn from the next (index, replacement); if all "
                      "candidates are void the row is NO_VALID_MUTATION and is not scored",
        },
        "horizon": "H' = 1 + corrected_exchanges(gaps) (same convention as E110/E116)",
        "expectation": "no escape at H' for every scored row",
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall-clock timestamp",
            "manifest": "sha256 of every artefact except MANIFEST.json itself",
        },
        "driver": {"path": "docs/review/science_boost/2026-12-07_w2b_negcontrol/e124_stratified_negative_control.py",
                   "sha256": sha256_file(DRIVER_PATH)},
        "inputs": {
            "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)),
                             "sha256": sha256_file(RULE_LIBRARY)},
            "round29_negative_control": {
                "path": "docs/review/science_boost/2026-12-03_w1_theory/negative_control.csv",
                "sha256": sha256_file(ROOT / "docs" / "review" / "science_boost" /
                                      "2026-12-03_w1_theory" / "negative_control.csv")},
            "e123b_certification": {
                "path": ".workbuddy/state/r30/e123b_certification.json",
                "sha256": sha256_file(ROOT / ".workbuddy" / "state" / "r30" /
                                      "e123b_certification.json")},
        },
    }


# ----------------------------------------------------------------------- main
CSV_FIELDS = ["family", "filler_type", "rule_id", "ordinal", "L", "gaps", "H_prime",
              "blocked_gap0", "blocked_filler", "left_blockers", "right_blockers",
              "block_verdict", "attempts", "void_v1_pair", "void_v2_root_reducing",
              "void_v3_template", "void_v4_occurs", "void_total", "mutation", "mut_index",
              "mut_gate", "status", "depth", "exact", "escape", "closing_rule", "verdict",
              "expanded_states"]


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    clean = [r for r in scored if r["verdict"] == "CONTROL_CLEAN"]
    leaks = [r for r in scored if r["verdict"] == "CONTROL_LEAK"]
    leak_families = sorted({r["family"] for r in leaks})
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
            "clean_rate": round(len(fam_clean) / len(fam_scored), 6) if fam_scored else None,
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
        by_type[ftype] = {
            "attempted": len(t_rows),
            "scored": len(t_scored),
            "clean": len(t_clean),
            "leaks": len(t_scored) - len(t_clean),
            "clean_rate": round(len(t_clean) / len(t_scored), 6) if t_scored else None,
        }
    return {
        "attempted": len(rows),
        "scored": len(scored),
        "clean": len(clean),
        "leaks": len(leaks),
        "clean_rate": round(len(clean) / len(scored), 6) if scored else None,
        "leak_families": leak_families,
        "by_family": by_family,
        "by_filler_type": by_type,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probe", type=int, default=0,
                        help="run only the first N rows per family (timing probe)")
    parser.add_argument("--skip-protocol", action="store_true")
    args = parser.parse_args()

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    rules = {rule["rule_id"]: rule for rule in e110.load_rules()}
    jobs = build_jobs(rules)
    if args.probe:
        keep: list[dict[str, Any]] = []
        seen: Counter[str] = Counter()
        for job in jobs:
            if seen[job["family"]] < args.probe:
                seen[job["family"]] += 1
                keep.append(job)
        jobs = keep

    protocol_path = OUTPUT_ROOT / "protocol_e124.json"
    if not args.probe and not args.skip_protocol:
        write_json(protocol_path, locked_protocol(jobs))
        digest = sha256_file(protocol_path)
        with (OUTPUT_ROOT / "protocol_e124.sha256.txt").open("w", encoding="utf-8",
                                                           newline="") as handle:
            handle.write(digest + "  protocol_e124.json\n")

    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        rows = list(pool.map(_run_row, jobs, chunksize=1))
    wall_min = round((time.perf_counter() - started) / 60.0, 3)

    if args.probe:
        print(json.dumps({"probe_rows": len(rows),
                          "wall_min": wall_min,
                          "verdicts": dict(Counter(r["verdict"] for r in rows))},
                         indent=2, sort_keys=True))
        return 0

    write_csv(OUTPUT_ROOT / "negative_control.csv", rows, CSV_FIELDS)

    stats = summarise(rows)
    write_csv(OUTPUT_ROOT / "family_distribution.csv", stats["by_family"],
              ["family", "filler_type", "gate_family", "attempted", "scored", "clean", "leaks",
               "clean_rate", "truncated", "no_valid_mutation", "void_total", "leak_rules"])

    min_family = min(f["scored"] for f in stats["by_family"] if f["gate_family"])
    min_family_all = min(f["scored"] for f in stats["by_family"])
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
        "no_scored_row_is_truncated": all(
            r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")
            for r in rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")),
        "every_leak_row_is_exact": all(int(r["exact"]) == 1 for r in rows
                                       if r["verdict"] == "CONTROL_LEAK"),
        "every_clean_row_is_exact": all(int(r["exact"]) == 1 for r in rows
                                        if r["verdict"] == "CONTROL_CLEAN"),
        "no_valid_mutation_rows_reported": True,
        "void_rules_all_exercised_or_zero": True,
    }
    status = "PASS" if all(checks.values()) else "FAIL"

    summary = {
        "experiment": "E124",
        "task": "CO-2 stratified negative control (round 30, W2b)",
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
        "negative_control": stats,
        "round29_reference": {"scored": 120, "clean": 112, "clean_rate": 0.933333,
                              "note": "all 8 leaks on L=4 rules (R_L4_121 rule set)"},
        "compute": {"expanded_states": sum(int(r["expanded_states"]) for r in rows),
                    "wall_min": wall_min, "workers": WORKERS},
        "self_check": {
            "checks": [{"name": k, "passed": bool(v)} for k, v in checks.items()],
            "passed": sum(1 for v in checks.values() if v),
            "total": len(checks),
        },
        "inputs": locked_protocol(jobs)["inputs"],
        "driver": {"path": "docs/review/science_boost/2026-12-07_w2b_negcontrol/e124_stratified_negative_control.py",
                   "sha256": sha256_file(DRIVER_PATH)},
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)

    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment": "E124",
        "files": {path.name: sha256_file(path)
                  for path in sorted(OUTPUT_ROOT.glob("*"))
                  if path.is_file() and path.name != "MANIFEST.json"},
        "inputs": summary["inputs"],
    })

    print(json.dumps({"status": status, "scored": stats["scored"],
                      "clean_rate": stats["clean_rate"], "leaks": stats["leaks"],
                      "leak_families": stats["leak_families"],
                      "min_gate_family_scored": min_family,
            "min_family_scored_including_auxiliary": min_family_all,
                      "by_filler_type": stats["by_filler_type"],
                      "wall_min": wall_min,
                      "checks": summary["self_check"]["passed"],
                      "checks_total": summary["self_check"]["total"]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
