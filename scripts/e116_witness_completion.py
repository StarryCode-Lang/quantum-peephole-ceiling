"""E116: complete the ``T-10'`` two-sided certificate sample to ``n >= 200`` (``G-T4-4``).

Round 29 carry-over.  Round 28 (E110 round 2) produced 204 instances:

* 121 ``CORRECTED_MATCH`` (98 closed by the target template -> *isolated*);
* 77 ``CORRECTED_VACUOUS`` (exact no-escape at ``H'-1``, witness search exhausted
  the ``state_budget=20000`` at ``H'``);
* 6 ``DEPTH_MISMATCH`` (closed early by *another* rule -> non-isolating).

``D22``: ``98 + 77 = 175 < 200``, so re-running witnesses alone can never reach the
gate.  New instances are required.  This driver does three things, all
pre-registered in ``protocol.json`` *before* the first search:

(a) recovery  -- re-run the 77 ``VACUOUS`` rows at ``state_budget=200000`` and record
    each row's raw status (``EXACT_ESCAPE`` / ``WITNESS_CERTIFIED_SEARCH_INCOMPLETE``
    / ``RESOURCE_BOUNDED``).  The ``H'-1`` lower bound is *not* recomputed: round 2
    already ran it at the same 200000 budget and its outcome is carried over with
    provenance;
(b) new families -- three pre-registered gap-vector families over the frozen rule
    library (L=3/4/5, different ``sum g`` and different distributions).  The gate
    sample is these new instances;
(c) negative control -- pattern mutation with a pre-registered *pair-rule redraw*:
    a mutation that puts the mutated gate into a ``pair_v1`` rule with a
    same-qubit neighbour is void and redrawn.

Gate (pre-registered, not adjusted afterwards)
    n_valid >= 200      isolated two-sided certificates among the new families
    exact_status_rate >= 0.95   share of those whose H' search returned EXACT_*
    counterexamples == 0
    neg_n_scored >= 50, neg_clean >= 0.95
The original-scope negative control (40/47 = 0.851) is reported alongside and is
never overwritten by the redrawn figure.

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``; the E110
driver is imported, never modified.  CSV ``lineterminator="\\n"``, JSON
``newline=""``, ``summary.json`` carries no wall-clock timestamp (only aggregate
``wall_min`` as a compute datum), ``MANIFEST.json`` never hashes itself.
"""

from __future__ import annotations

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

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeState,
    iter_legal_actions,
)

DRIVER_PATH = Path(__file__).resolve()
EXPERIMENT_ID = "E116_WITNESS_COMPLETION_2026_12_03"
OUTPUT_ROOT = Path(os.environ.get(
    "E116_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory"))
ROUND2_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory"

# ---- pre-registered budgets (state budgets; time budgets cap wall only) -------
WITNESS_STATE_BUDGET = 200_000
LOWER_STATE_BUDGET = 200_000
NEG_STATE_BUDGET = 120_000
RECOVERY_STATE_BUDGET = 200_000
WITNESS_TIME_SECONDS = 120.0
LOWER_TIME_SECONDS = 120.0
RECOVERY_TIME_SECONDS = 75.0
NEG_TIME_SECONDS = 90.0
WORKERS = 3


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
build_listing = e110.build_listing
source_ops = e110.source_ops
corrected_exchanges = e110.corrected_exchanges
occurrence_positions = e110.occurrence_positions

# ---- pre-registered instance families ----------------------------------------
FAMILIES: dict[str, dict[str, Any]] = {
    "F1_L3": {"length": 3, "gaps": ((1, 2), (2, 2), (1, 3), (2, 1))},
    "F2_L4": {"length": 4, "gaps": ((0, 1, 0), (0, 2, 0), (1, 1, 0), (0, 1, 1))},
    "F3_L5": {"length": 5, "gaps": ((0, 1, 0, 0), (1, 1, 0, 0))},
}

GATE = {
    "n_valid_min": 200,
    "exact_status_rate_min": 0.95,
    "counterexamples_max": 0,
    "neg_n_scored_min": 50,
    "neg_clean_min": 0.95,
}
NEG_JOBS_TARGET = 120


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


def map_witness_status(raw: str, has_witness: bool) -> str:
    """Collapse an engine status onto the three pre-registered recovery labels."""

    raw = (raw or "").upper()
    if raw.startswith("EXACT_ESCAPE"):
        return "EXACT_ESCAPE"
    if raw.startswith("EXACT_H_LOCAL"):
        return "EXACT_NO_ESCAPE_AT_HP"
    if has_witness:
        return "WITNESS_CERTIFIED_SEARCH_INCOMPLETE"
    if raw.startswith("RESOURCE"):
        return "RESOURCE_BOUNDED"
    return raw or "UNKNOWN"


def run_search(state: LandscapeState, horizon: int, budget: int,
               time_budget: float) -> dict[str, Any]:
    """One exact finite-horizon search; return the fields E116 needs."""

    found = search_compact(
        state, RULE_LIBRARY, (horizon,), state_budget=budget,
        rule_scope=RULE_SCOPE, time_budget_seconds=time_budget)[str(horizon)]
    path = [a for a in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(a, dict)]
    closing = next((str(a.get("rule_id", "")) for a in reversed(path)
                    if int(a.get("cost_delta", 0)) < 0), "")
    status = str(found.get("status", ""))
    depth = found.get("escape_depth")
    return {
        "status": status,
        "depth": depth,
        "exact": int(status.startswith("EXACT")),
        "states_seen": int(found.get("states_seen", 0) or 0),
        "expanded": int(found.get("expanded", 0) or 0),
        "closing_rule": closing,
        "path_len": len(path),
    }


# ------------------------------------------------------------- job construction
_WORKER: dict[str, Any] = {}


def _init_worker(rules: dict[str, dict[str, Any]]) -> None:
    _WORKER["rules"] = rules


def new_jobs(rules: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    by_length: dict[int, list[str]] = {}
    for rule_id, rule in rules.items():
        by_length.setdefault(len(source_ops(rule)), []).append(rule_id)
    jobs: list[dict[str, Any]] = []
    ordinal = 0
    for family, spec in FAMILIES.items():
        members = sorted(by_length.get(spec["length"], []))
        for rule_id in members:
            for gaps in spec["gaps"]:
                jobs.append({
                    "family": family, "rule_id": rule_id, "ordinal": ordinal,
                    "gaps": tuple(int(g) for g in gaps),
                })
                ordinal += 1
    return jobs


# ------------------------------------------------------------------ new family
def _run_new(job: dict[str, Any]) -> dict[str, Any]:
    rule = _WORKER["rules"][job["rule_id"]]
    gaps = job["gaps"]
    gates, num_qubits = build_listing(rule, gaps)
    state = LandscapeState(num_qubits, tuple(gates))
    ops = source_ops(rule)
    positions = occurrence_positions(state, ops)
    h_prime = 1 + corrected_exchanges(gaps)
    h_old = 1 + int(sum(gaps))

    root = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
    cheaper = [a for a in root if a.cost_delta < 0]

    witness = run_search(state, h_prime, WITNESS_STATE_BUDGET, WITNESS_TIME_SECONDS)
    if h_prime - 1 >= 0:
        lower = run_search(state, h_prime - 1, LOWER_STATE_BUDGET, LOWER_TIME_SECONDS)
    else:
        lower = {"status": "EXACT_H_LOCAL_OPTIMUM", "depth": None, "exact": 1,
                 "states_seen": 0, "expanded": 0, "closing_rule": "", "path_len": 0}

    depth = witness["depth"]
    target_closed = witness["closing_rule"] == job["rule_id"] and bool(witness["closing_rule"])
    lb_clean = bool(lower["exact"]) and lower["depth"] is None

    if witness["depth"] is not None and int(witness["depth"]) == h_prime and target_closed:
        verdict = "ISOLATED_MATCH"
    elif witness["depth"] is not None and target_closed:
        verdict = "COUNTEREXAMPLE_TARGET_EARLY"      # target closes at depth != H'
    elif witness["depth"] is None and witness["exact"] and lb_clean:
        verdict = "COUNTEREXAMPLE_NO_ESCAPE_AT_HP"   # target never closes at H'
    elif witness["depth"] is not None:
        verdict = "NON_ISOLATING"                    # witness exists, wrong rule closes
    elif witness["exact"]:
        verdict = "EXACT_NO_ESCAPE_OTHER"
    else:
        verdict = "RESOURCE_BOUNDED"

    certified = int(verdict == "ISOLATED_MATCH" and lb_clean)
    return {
        "family": job["family"],
        "rule_id": job["rule_id"],
        "ordinal": job["ordinal"],
        "L": len(ops),
        "gaps": ";".join(str(g) for g in gaps),
        "sum_g": int(sum(gaps)),
        "H_old": h_old,
        "H_prime": h_prime,
        "gates": len(state.gates),
        "qubits": num_qubits,
        "positions": ";".join(str(p) for p in positions) if positions else "",
        "occurrence_ok": int(positions is not None),
        "root_reducing": len(cheaper),
        "root_reducing_rules": ";".join(sorted({a.rule_id for a in cheaper})),
        "witness_status": witness["status"],
        "witness_depth": witness["depth"] if witness["depth"] is not None else "",
        "witness_exact": witness["exact"],
        "witness_closing": witness["closing_rule"],
        "isolated": int(target_closed),
        "lb_status": lower["status"],
        "lb_exact": lower["exact"],
        "lb_no_escape": int(lb_clean),
        "lb_depth": lower["depth"] if lower["depth"] is not None else "",
        "two_sided_certified": certified,
        "discriminating": int(h_prime != h_old),
        "verdict": verdict,
        "expanded_witness": witness["expanded"],
        "expanded_lower": lower["expanded"],
    }


# -------------------------------------------------------------------- recovery
def _run_recovery(job: dict[str, Any]) -> dict[str, Any]:
    """Re-run the H' witness search on a round-2 VACUOUS row; reuse its lower bound."""

    rule = _WORKER["rules"][job["rule_id"]]
    gaps = job["gaps"]
    gates, num_qubits = build_listing(rule, gaps)
    state = LandscapeState(num_qubits, tuple(gates))
    h_prime = int(job["H_prime"])
    witness = run_search(state, h_prime, RECOVERY_STATE_BUDGET, RECOVERY_TIME_SECONDS)
    depth = witness["depth"]
    target_closed = witness["closing_rule"] == job["rule_id"] and bool(witness["closing_rule"])
    mapped = map_witness_status(witness["status"], depth is not None)
    valid = (
        mapped in ("EXACT_ESCAPE", "WITNESS_CERTIFIED_SEARCH_INCOMPLETE")
        and depth is not None and int(depth) == h_prime and target_closed
        and int(job["lb_exact"]) == 1 and int(job["lb_escape"]) == 0
    )
    return {
        "rule_id": job["rule_id"],
        "ordinal": job["ordinal"],
        "L": job["L"],
        "gaps": job["gaps"],
        "H_prime": h_prime,
        "witness_budget": RECOVERY_STATE_BUDGET,
        "witness_time_s": int(RECOVERY_TIME_SECONDS),
        "status_raw": witness["status"],
        "status": mapped,
        "depth": depth if depth is not None else "",
        "closing_rule": witness["closing_rule"],
        "isolated": int(target_closed),
        "lower_bound_source": "round2_instances.csv (below_status/below_exact/below_escape @200000)",
        "lb_status": job["lb_status"],
        "lb_exact": job["lb_exact"],
        "lb_escape": job["lb_escape"],
        "two_sided_valid": int(valid),
        "expanded_states": witness["expanded"],
    }


# ------------------------------------------------------------ negative control
def _mutated_gates(rule: dict[str, Any], gaps: tuple[int, ...], index: int,
                   replacement: str) -> tuple[list[Any], int, str]:
    ops = source_ops(rule)
    name, qubits, _angle = ops[index]
    new_ops = list(ops)
    new_qubits = (qubits[0],) if replacement != "cx" else qubits
    new_ops[index] = (replacement, new_qubits, 0.23 if replacement == "rz" else None)
    ancilla = int(rule["source"]["num_qubits"])
    gates = []
    for position, (op_name, op_qubits, op_angle) in enumerate(new_ops):
        gates.append(e110.StateGate(op_name, op_qubits, op_angle))
        if position < len(gaps):
            for _ in range(gaps[position]):
                gates.append(e110.StateGate(FILLER, (ancilla,), None))
                ancilla += 1
    return gates, ancilla, f"{name}@{index}->{replacement}"


def _run_neg(job: dict[str, Any]) -> dict[str, Any]:
    rule = _WORKER["rules"][job["rule_id"]]
    gaps = job["gaps"]
    ops = source_ops(rule)
    horizon = int(job["H_prime"])
    chosen = None
    redraws = 0
    pair_rejected = 0
    max_tries = len(ops) * 3 + 3
    for attempt in range(max_tries):
        index = (job["ordinal"] + attempt) % len(ops)
        name = ops[index][0]
        for replacement in ("h", "x", "rz"):
            if replacement == name:
                continue
            redraws += 1 if chosen is None else 0
            gates, num_qubits, label = _mutated_gates(rule, gaps, index, replacement)
            state = LandscapeState(num_qubits, tuple(gates))
            actions = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
            pair_hit = [a for a in actions if a.rule_id.startswith("pair_v1")]
            root_cheap = [a for a in actions if a.cost_delta < 0]
            if pair_hit or root_cheap:
                if pair_hit:
                    pair_rejected += 1
                continue
            chosen = (state, label)
            break
        if chosen is not None:
            break

    base = {
        "family": job["family"], "rule_id": job["rule_id"], "ordinal": job["ordinal"],
        "L": len(ops), "gaps": ";".join(str(g) for g in gaps), "H_prime": horizon,
        "pair_rejected": pair_rejected, "redraws": max(0, redraws - 1) if redraws else 0,
    }
    if chosen is None:
        base.update({"mutation": "", "horizon": horizon, "status": "", "depth": "",
                     "exact": "", "escape": "", "closing_rule": "",
                     "verdict": "NO_VALID_MUTATION", "expanded_states": 0})
        return base

    state, label = chosen
    found = run_search(state, horizon, NEG_STATE_BUDGET, NEG_TIME_SECONDS)
    if not found["exact"]:
        verdict = "TRUNCATED"
    elif found["depth"] is None:
        verdict = "CONTROL_CLEAN"
    else:
        verdict = "CONTROL_LEAK"
    base.update({
        "mutation": label, "horizon": horizon, "status": found["status"],
        "depth": found["depth"] if found["depth"] is not None else "",
        "exact": found["exact"], "escape": int(found["depth"] is not None),
        "closing_rule": found["closing_rule"], "verdict": verdict,
        "expanded_states": found["expanded"],
    })
    return base


# ----------------------------------------------------------------------- main
def locked_protocol(rules: dict[str, dict[str, Any]], jobs: list[dict[str, Any]]) -> dict[str, Any]:
    family_counts = Counter(job["family"] for job in jobs)
    return {
        "experiment_id": EXPERIMENT_ID,
        "task": "E116 / G-T4-4: complete the T-10' two-sided certificate sample to n>=200",
        "hypothesis": "T-10': depth == 1 + sum_k g_k * min(k, L-k), two-sided certificate",
        "written_before_first_search": True,
        "gate": {
            "criterion": "n_valid>=200 & exact_status_rate>=0.95 & counterexamples==0 & "
                         "neg_n_scored>=50 & neg_clean>=0.95",
            "n_valid_min": GATE["n_valid_min"],
            "exact_status_rate_min": GATE["exact_status_rate_min"],
            "counterexamples_max": GATE["counterexamples_max"],
            "neg_n_scored_min": GATE["neg_n_scored_min"],
            "neg_clean_min": GATE["neg_clean_min"],
            "n_valid_denominator": (
                "isolated two-sided certificates among the NEW families only (F1/F2/F3).  The 77 "
                "round-2 VACUOUS rows are re-scored and reported in witness_completion.csv as a "
                "carry-over consistency study; they are NOT counted in n_valid because they are "
                "the same 77 instances already published in round 2, so counting them would reuse "
                "round-2 evidence rather than add to it (D22).  A combined figure is also reported."
            ),
            "exact_status_definition": (
                "share of n_valid rows whose H' witness search returned an EXACT_* status; "
                "WITNESS_CERTIFIED_SEARCH_INCOMPLETE and RESOURCE_BOUNDED count as non-exact"
            ),
        },
        "budgets": {
            "witness_state_budget": WITNESS_STATE_BUDGET,
            "lower_bound_state_budget": LOWER_STATE_BUDGET,
            "negative_control_state_budget": NEG_STATE_BUDGET,
            "recovery_state_budget": RECOVERY_STATE_BUDGET,
            "witness_time_seconds": WITNESS_TIME_SECONDS,
            "lower_bound_time_seconds": LOWER_TIME_SECONDS,
            "recovery_time_seconds": RECOVERY_TIME_SECONDS,
            "negative_control_time_seconds": NEG_TIME_SECONDS,
            "workers": WORKERS,
        },
        "families": {
            name: {
                "length": spec["length"],
                "gap_vectors": [list(g) for g in spec["gaps"]],
                "count": family_counts.get(name, 0),
                "H_prime": [1 + corrected_exchanges(g) for g in spec["gaps"]],
                "rule_selection": f"every selected rule with L={spec['length']}, rule_id ascending",
            }
            for name, spec in FAMILIES.items()
        },
        "new_instances_planned": len(jobs),
        "recovery": {
            "source": "docs/review/science_boost/2026-12-01_w1_theory/instances.csv verdict==CORRECTED_VACUOUS",
            "count": "all 77",
            "witness_search": "H', state_budget=200000, time_budget=75s",
            "lower_bound": "carried over from round 2 (same 200000 budget); not recomputed",
        },
        "negative_control": {
            "construction": "replace exactly one pattern op by a different gate on the same qubits",
            "mutation_index": "(ordinal + attempt) % L",
            "replacement_order": ["h", "x", "rz"],
            "pair_redraw": (
                "if the mutated listing has any root legal action with rule_id prefix 'pair_v1' "
                "(the mutated gate formed a pair rule with a same-qubit neighbour), the mutation is "
                "VOID and the next (index, replacement) candidate is drawn; root-reducing mutations "
                "are likewise void; if all candidates are exhausted the row is NO_VALID_MUTATION"
            ),
            "horizon": "H'",
            "expectation": "no escape at H'",
            "state_budget": NEG_STATE_BUDGET,
            "original_scope_reported_alongside": {"clean": 40, "scored": 47, "rate": 0.851064},
        },
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall-clock timestamp",
            "manifest": "sha256 of every artefact except MANIFEST.json itself",
        },
        "driver": {"path": "scripts/e116_witness_completion.py",
                   "sha256": sha256_file(DRIVER_PATH)},
        "inputs": {
            "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)),
                             "sha256": sha256_file(RULE_LIBRARY)},
            "round2_instances": {"path": str((ROUND2_ROOT / "instances.csv").relative_to(ROOT)),
                                 "sha256": sha256_file(ROUND2_ROOT / "instances.csv")},
        },
    }


def main() -> int:
    started = time.perf_counter()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    rules = {rule["rule_id"]: rule for rule in e110.load_rules()}
    jobs = new_jobs(rules)

    # (1) PRE-REGISTRATION lands on disk before any search.
    protocol = locked_protocol(rules, jobs)
    write_json(OUTPUT_ROOT / "protocol.json", protocol)

    # (2) New families (the gate sample).
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        new_rows = list(pool.map(_run_new, jobs, chunksize=1))

    # (3) Recovery of the 77 round-2 VACUOUS rows.
    round2 = list(csv.DictReader((ROUND2_ROOT / "instances.csv").open(
        encoding="utf-8", newline="")))
    vac = [r for r in round2 if r["verdict"] == "CORRECTED_VACUOUS"]
    rec_jobs = [{
        "rule_id": r["rule_id"], "ordinal": int(r["ordinal"]), "L": r["L"],
        "gaps": tuple(int(x) for x in r["gaps"].split(";")),
        "H_prime": int(r["corrected_horizon"]),
        "lb_status": r["below_status"], "lb_exact": r["below_exact"],
        "lb_escape": r["below_escape"],
    } for r in vac]
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        rec_rows = list(pool.map(_run_recovery, rec_jobs, chunksize=1))

    # (4) Negative control on the cheap new families (H' <= 6).
    neg_pool_jobs = [
        {"family": r["family"], "rule_id": r["rule_id"], "ordinal": r["ordinal"],
         "gaps": tuple(int(x) for x in r["gaps"].split(";")), "H_prime": int(r["H_prime"])}
        for r in new_rows if int(r["H_prime"]) <= 6 and int(r["occurrence_ok"]) == 1
    ]
    neg_pool_jobs = neg_pool_jobs[:NEG_JOBS_TARGET]
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init_worker,
                             initargs=(rules,)) as pool:
        neg_rows = list(pool.map(_run_neg, neg_pool_jobs, chunksize=1))

    # (5) Artefacts.
    new_fields = ["family", "rule_id", "ordinal", "L", "gaps", "sum_g", "H_old", "H_prime",
                  "gates", "qubits", "positions", "occurrence_ok", "root_reducing",
                  "root_reducing_rules", "witness_status", "witness_depth", "witness_exact",
                  "witness_closing", "isolated", "lb_status", "lb_exact", "lb_no_escape",
                  "lb_depth", "two_sided_certified", "discriminating", "verdict",
                  "expanded_witness", "expanded_lower"]
    write_csv(OUTPUT_ROOT / "instances.csv", new_rows, new_fields)

    rec_fields = ["rule_id", "ordinal", "L", "gaps", "H_prime", "witness_budget",
                  "witness_time_s", "status_raw", "status", "depth", "closing_rule",
                  "isolated", "lower_bound_source", "lb_status", "lb_exact", "lb_escape",
                  "two_sided_valid", "expanded_states"]
    write_csv(OUTPUT_ROOT / "witness_completion.csv", rec_rows, rec_fields)

    neg_fields = ["family", "rule_id", "ordinal", "L", "gaps", "H_prime", "mutation",
                  "pair_rejected", "redraws", "horizon", "status", "depth", "exact",
                  "escape", "closing_rule", "verdict", "expanded_states"]
    write_csv(OUTPUT_ROOT / "negative_control.csv", neg_rows, neg_fields)

    # (6) Aggregates.
    valid = [r for r in new_rows if r["two_sided_certified"] == 1]
    exact_valid = [r for r in valid if r["witness_exact"] == 1]
    counterexamples = [r for r in new_rows if r["verdict"].startswith("COUNTEREXAMPLE")]
    by_family = []
    for family in FAMILIES:
        fam_rows = [r for r in new_rows if r["family"] == family]
        fam_valid = [r for r in fam_rows if r["two_sided_certified"] == 1]
        by_family.append({
            "family": family,
            "attempted": len(fam_rows),
            "occurrence_ok": sum(int(r["occurrence_ok"]) for r in fam_rows),
            "valid": len(fam_valid),
            "exact": sum(int(r["witness_exact"]) for r in fam_valid),
            "non_isolating": sum(1 for r in fam_rows if r["verdict"] == "NON_ISOLATING"),
            "counterexamples": sum(1 for r in fam_rows if r["verdict"].startswith("COUNTEREXAMPLE")),
            "resource_bounded": sum(1 for r in fam_rows if r["verdict"] == "RESOURCE_BOUNDED"),
            "discriminating": sum(int(r["discriminating"]) for r in fam_rows),
        })

    neg_scored = [r for r in neg_rows if r["verdict"] in ("CONTROL_CLEAN", "CONTROL_LEAK")]
    neg_clean = [r for r in neg_scored if r["verdict"] == "CONTROL_CLEAN"]

    n_valid = len(valid)
    exact_rate = round(len(exact_valid) / n_valid, 6) if n_valid else 0.0
    neg_rate = round(len(neg_clean) / len(neg_scored), 6) if neg_scored else 0.0
    n_cex = len(counterexamples)

    # Carry-over statistics (reported, not part of n_valid).
    rec_valid = [r for r in rec_rows if r["two_sided_valid"] == 1]
    rec_status_counts = Counter(r["status"] for r in rec_rows)
    rec_exact_valid = [r for r in rec_valid if r["status"] == "EXACT_ESCAPE"]
    combined_valid = n_valid + len(rec_valid)
    combined_exact = len(exact_valid) + len(rec_exact_valid)
    combined_rate = round(combined_exact / combined_valid, 6) if combined_valid else 0.0

    status = "PASS" if (
        n_valid >= GATE["n_valid_min"]
        and exact_rate >= GATE["exact_status_rate_min"]
        and n_cex <= GATE["counterexamples_max"]
        and len(neg_scored) >= GATE["neg_n_scored_min"]
        and neg_rate >= GATE["neg_clean_min"]
    ) else ("PARTIAL" if n_valid > 0 else "FAIL")

    expanded = (sum(int(r["expanded_witness"]) + int(r["expanded_lower"]) for r in new_rows)
                + sum(int(r["expanded_states"]) for r in rec_rows)
                + sum(int(r["expanded_states"]) for r in neg_rows))
    wall_min = round((time.perf_counter() - started) / 60.0, 3)

    checks = {
        "protocol_written_before_search": (OUTPUT_ROOT / "protocol.json").exists(),
        "n_valid_reaches_gate": n_valid >= GATE["n_valid_min"],
        "exact_status_rate_reaches_gate": exact_rate >= GATE["exact_status_rate_min"],
        "no_counterexamples": n_cex <= GATE["counterexamples_max"],
        "negative_control_n_reaches_gate": len(neg_scored) >= GATE["neg_n_scored_min"],
        "negative_control_clean_reaches_gate": neg_rate >= GATE["neg_clean_min"],
        "every_new_row_has_occurrence": all(int(r["occurrence_ok"]) == 1 for r in new_rows),
        "no_valid_row_has_cheap_root_action": all(int(r["root_reducing"]) == 0 for r in valid),
        "n_valid_equals_sum_over_families": n_valid == sum(f["valid"] for f in by_family),
        "compute_at_least_6e6": expanded >= 6_000_000,
        "wall_at_least_25min": wall_min >= 25.0,
    }

    summary = {
        "experiment": "E116",
        "theorem": "T-10' (weighted pattern-span depth), L >= 3",
        "gate": {
            "id": "G-T4-4",
            "criterion": "n_valid>=200 & exact_status_rate>=0.95 & counterexamples==0 & "
                         "neg_n_scored>=50 & neg_clean>=0.95",
            "n_valid": n_valid,
            "exact_status_rate": exact_rate,
            "counterexamples": n_cex,
            "neg_n_scored": len(neg_scored),
            "neg_clean_rate": neg_rate,
            "status": status,
        },
        "compute": {"expanded_states": expanded, "wall_min": wall_min, "workers": WORKERS},
        "by_family": by_family,
        "carry_over": {
            "recovery_rows": len(rec_rows),
            "status_counts": dict(sorted(rec_status_counts.items())),
            "two_sided_valid": len(rec_valid),
            "two_sided_valid_exact": len(rec_exact_valid),
            "n_valid_including_carryover": combined_valid,
            "exact_status_rate_including_carryover": combined_rate,
            "note": "carry-over rows not counted in gate n_valid; see protocol.json gate.n_valid_denominator",
        },
        "negative_control": {
            "attempted": len(neg_rows),
            "scored": len(neg_scored),
            "clean": len(neg_clean),
            "clean_rate": neg_rate,
            "leaks": [r["rule_id"] for r in neg_scored if r["verdict"] == "CONTROL_LEAK"],
            "excluded_no_valid_mutation": sum(1 for r in neg_rows if r["verdict"] == "NO_VALID_MUTATION"),
            "truncated": sum(1 for r in neg_rows if r["verdict"] == "TRUNCATED"),
            "pair_redraw_rejections": sum(int(r["pair_rejected"]) for r in neg_rows),
            "original_scope": {"clean": 40, "scored": 47, "rate": 0.851064,
                               "note": "round-2 result, reported alongside and never replaced"},
        },
        "counterexample_rows": [
            {"rule_id": r["rule_id"], "family": r["family"], "gaps": r["gaps"],
             "H_prime": r["H_prime"], "witness_depth": r["witness_depth"],
             "witness_closing": r["witness_closing"], "verdict": r["verdict"]}
            for r in counterexamples[:40]
        ],
        "self_check": {
            "checks": [{"name": k, "passed": bool(v)} for k, v in checks.items()],
            "passed": sum(1 for v in checks.values() if v),
            "total": len(checks),
        },
        "inputs": protocol["inputs"],
        "driver": protocol["driver"],
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)

    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment": "E116",
        "files": {
            path.name: sha256_file(path)
            for path in sorted(OUTPUT_ROOT.glob("*"))
            if path.is_file() and path.name != "MANIFEST.json"
        },
        "inputs": summary["inputs"],
    })

    print(json.dumps({
        "n_valid": n_valid, "exact_status_rate": exact_rate, "counterexamples": n_cex,
        "neg_n_scored": len(neg_scored), "neg_clean_rate": neg_rate,
        "expanded_states": expanded, "wall_min": wall_min, "status": status,
        "carryover_valid": len(rec_valid), "checks": summary["self_check"]["passed"],
        "checks_total": summary["self_check"]["total"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
