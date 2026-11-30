"""E105: QASMBench as a THIRD independent panel -- transfer of DF-7 and the
effect-size law of T-10.

Motivation
----------
The T4 gate needs two things the project does not yet have (TIER_LEDGER, 2026-11-24):

(i)  the law measured on >= 3 independent benchmarks -- today only the project's
     own E39/E46 panel and a 30-circuit MQT Bench census (E97);
(ii) the ability to predict the **effect size** (gates saved), not just the
     escape depth -- today the 0.64%/2-gate median is a main-panel number only.

QASMBench's protocol was registered in round 22 (``benchmark_accounting_protocol``)
and never executed.  This experiment executes it as a *transfer* test: the same
criterion (``DF-7`` L0/L1/L2), the same search contract, the same rule scope,
on circuits this project neither generated nor tuned against.

The new piece is Part E.  ``T-10`` says a pattern of length ``L`` that closes a
rewrite saves ``L - 1`` gates.  If that is a law and not a coincidence, then the
criterion -- which knows *which* rule closes, without searching -- predicts the
saving before the search runs.  Part E scores that prediction.

Parts
-----
A  acquisition + normalization census, fail-closed: every refusal is a row.
B  root census (the E97/E90 analogue on this panel).
C  window panel (preregistered widths/horizons/stride) + exact search ground truth.
D  ``DF-7`` ladder transfer: L0/L1/L2 confusion, depth exactness.
E  **effect-size prediction**: ``s_pred = L_witness - 1`` vs ``baseline - best``.
F  negative control: GHZ_n n=4..20 rebuilt inside this panel's own basis.

Pre-registration (fixed before any search ran; see ROUND_PLAN.md sec. 4)
-----------------------------------------------------------------------
* roster: every QASMBench ``small`` circuit with n <= 5, alphabetically;
* windows: widths {8, 16}, horizons {2, 3}, at most 60 windows per
  (circuit, width) with ``stride = ceil(available / 60)`` (deterministic);
* ground truth: ``search_landscape_horizons_compact``, state_budget 20000,
  time_budget 30 s; any non-exact status is reported separately and excluded
  from the confusion-matrix denominator;
* failure handling: if FP > 0 the law does not transfer, the T4 gate does not
  flip, and the round is recorded as a negative result.

Contract
--------
Read-only on ``data/``, ``release/`` and ``docs/manuscript/``.  Instances are
downloaded once into this package and hash-pinned in ``MANIFEST.json``.

Outputs (``docs/review/science_boost/2026-11-30_qasmbench_third_panel/``)
    census_circuit.csv      one row per downloaded circuit (normalization + equivalence)
    root_census.csv         root-level legal-action census per circuit
    window_ladder.csv       one row per window row + L0/L1/L2 verdicts
    ladder_summary.csv      coverage / FP / FN per level
    effect_size.csv         per-TP-window predicted vs measured saving
    negative_control.csv    GHZ_n: criterion vs exhaustive search
    summary.json            aggregates, self-checks, input hashes
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from qiskit import qasm2  # noqa: E402

from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY,
    _strip_terminal_nonunitary,
    normalize_circuit,
    state_from_circuit,
)
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from e56_closure_criterion import exposable_pairs_complete  # noqa: E402
from e90_rule_utilisation import rule_source_lengths  # noqa: E402
from src.circuits.real_benchmarks import make_ghz  # noqa: E402
from src.equivalence import certify_equivalence  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    iter_legal_actions,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E105_QASMBENCH_THIRD_PANEL_2026_11_30"
OUTPUT_ROOT = Path(os.environ.get(
    "E105_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"))
INSTANCES = Path(os.environ.get("E105_INSTANCES", OUTPUT_ROOT / "instances"))
RULE_SCOPE = "e44_core_v1"
WINDOW_WIDTHS = (8, 16)
HORIZONS = (2, 3)
WINDOW_STATE_BUDGET = 20_000
WINDOW_TIME_BUDGET_SECONDS = 30.0
MAX_WINDOWS_PER_WIDTH = 60


# --------------------------------------------------------------------- helpers
def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text_lf(path: Path, payload: str) -> None:
    """Write UTF-8 with LF endings; ``.gitattributes`` pins ``data/**`` to LF, so a
    CRLF file would not round-trip to the same hash after checkout (D16 class)."""

    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(payload)


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    if fieldnames is None:
        fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


# ------------------------------------------------------------------- Part A
def load_circuit(path: Path) -> tuple[Any | None, str]:
    """Parse a QASM2 file; a parse failure is a recorded refusal, never a crash."""

    text = path.read_text(encoding="utf-8", errors="replace")
    if text.lstrip().startswith("404"):
        return None, "HTTP_404_BODY"
    try:
        return qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), ""
    except Exception as exc:  # noqa: BLE001
        return None, f"PARSE_FAIL:{type(exc).__name__}"


def barrier_free(circuit) -> Any:
    """Drop mid-circuit barriers.  A barrier is not a gate: this is an identity
    map on the unitary, not a semantics change.  Registered as D14."""

    from qiskit import QuantumCircuit

    out = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)
    for instruction in circuit.data:
        if instruction.operation.name == "barrier":
            continue
        out.append(instruction.operation, instruction.qubits, instruction.clbits)
    return out


def part_a() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    kept: dict[str, Any] = {}
    for path in sorted(INSTANCES.glob("*.qasm")):
        circuit, parse_error = load_circuit(path)
        row: dict[str, Any] = {
            "circuit": path.stem,
            "file": path.name,
            "sha256": sha256_file(path),
            "source_gate_count": "",
            "normalized_gate_count": "",
            "status": "",
            "reason": "",
            "equivalence": "",
            "variant": "as_downloaded",
        }
        if circuit is None:
            row.update({"status": "UNSUPPORTED_INPUT", "reason": parse_error})
            rows.append(row)
            continue
        normalized, meta = normalize_circuit(circuit)
        row["source_gate_count"] = meta.get("source_gate_count", "")
        if normalized is None and "barrier" in str(meta.get("reason", "")):
            # D14: the only blocker is a non-gate pseudo-instruction.
            normalized, meta = normalize_circuit(barrier_free(circuit))
            row["variant"] = "barrier_stripped"
        if normalized is None:
            row.update({"status": "UNSUPPORTED_INPUT", "reason": meta.get("reason", "")})
            rows.append(row)
            continue
        row["normalized_gate_count"] = meta.get("normalized_gate_count", "")
        stripped, _, _ = _strip_terminal_nonunitary(circuit)
        source = stripped if row["variant"] == "as_downloaded" else barrier_free(stripped)
        certificate = certify_equivalence(source, normalized)
        row["equivalence"] = str(getattr(certificate.status, "value", certificate.status))
        row["status"] = meta.get("status", "")
        if row["equivalence"] != "verified_equivalent":
            row["status"] = "EQUIVALENCE_NOT_VERIFIED"
            rows.append(row)
            continue
        kept[path.stem] = {"state": state_from_circuit(normalized), "row": row}
        rows.append(row)
    return rows, kept


# ------------------------------------------------------------------- Part B
def part_b(kept: dict[str, Any], lengths: dict[str, int], families: dict[str, str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in sorted(kept):
        state = kept[name]["state"]
        actions = list(iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE))
        reducing = [a for a in actions if a.cost_delta < 0]
        neutral = [a for a in actions if a.cost_delta == 0]
        rows.append(
            {
                "circuit": name,
                "gates": len(state.gates),
                "qubits": state.num_qubits,
                "actions_total": len(actions),
                "actions_reducing": len(reducing),
                "actions_neutral": len(neutral),
                "actions_positive": len(actions) - len(reducing) - len(neutral),
                "min_reducing_source_length": min(
                    (lengths.get(a.rule_id, 0) for a in reducing), default=""
                ),
                "reducing_families": ";".join(
                    sorted({families.get(a.rule_id, "unknown") for a in reducing})
                ),
                "rule_usage": ";".join(
                    f"{k}:{v}" for k, v in sorted(Counter(a.rule_id for a in actions).items())
                ),
            }
        )
    return rows


# --------------------------------------------------------------- ladder core
_MISSING = object()
_EMPTY_CERT = {"depth": None, "rule_id": None, "pattern_len": None, "saving": None}


def closing_pair(node) -> dict[str, Any] | None:
    """The pair the span certificate would close on (minimum distance first)."""

    pairs = exposable_pairs_complete(node)
    if not pairs:
        return None
    best = min(item["distance"] for item in pairs)
    at_min = [item for item in pairs if item["distance"] == best]
    return min(at_min, key=lambda item: (item["i"], item["rule_id"]))


def best_local_delta(node) -> tuple[int | None, str]:
    """Cheapest legal action *at this state*, no search.

    This is the effect-size carrier of ``T-10``: a pattern of length ``L``
    saves ``L - 1`` gates, so the magnitude of the cheapest local action is the
    prediction.  Reading it costs one action enumeration, not a BFS.
    """

    best: tuple[int, str] | None = None
    for action in iter_legal_actions(node, RULE_LIBRARY, RULE_SCOPE):
        if action.cost_delta >= 0:
            continue
        if best is None or action.cost_delta < best[0]:
            best = (int(action.cost_delta), action.rule_id)
    return (None, "") if best is None else (-best[0], best[1])


def certify(state, budget: int, deadline: float | None, root_pairs=_MISSING,
            lengths: dict[str, int] | None = None) -> dict[str, Any]:
    """Smallest span certificate over neutral prefixes of length <= budget.

    Returns {"depth", "rule_id", "pattern_len", "saving"}.  Sound by
    construction: a neutral prefix leaves cost unchanged, so a pair
    cancellation after it still yields a strictly cheaper state.
    """

    lengths = lengths or {}

    def evaluate(node, used, pairs):
        pair = (closing_pair(node) if pairs is _MISSING else
                (min(pairs, key=lambda item: (item["distance"], item["i"], item["rule_id"])) if pairs else None))
        if pair is None:
            return None
        saving, action_rule = best_local_delta(node)
        return {
            "depth": used + pair["distance"] + 1,
            "rule_id": pair["rule_id"],
            "pattern_len": lengths.get(pair["rule_id"], 2),
            "saving": saving,
            "saving_rule": action_rule,
        }

    frontier = [state]
    seen = {state.state_hash: 0}
    result: dict[str, Any] = dict(_EMPTY_CERT)
    for used in range(budget + 1):
        for node in frontier:
            candidate = evaluate(node, used, root_pairs if used == 0 else _MISSING)
            if candidate is None:
                continue
            # Same depth: keep the largest predicted saving.  The criterion is
            # allowed to be as predictive as it can; a weaker tie-break would
            # under-report magnitude by construction.
            if (result["depth"] is None
                    or candidate["depth"] < result["depth"]
                    or (candidate["depth"] == result["depth"]
                        and (candidate["saving"] or 0) > (result["saving"] or 0))):
                result = candidate
        if result["depth"] is not None and result["depth"] <= used + 2:
            return result
        if used == budget:
            return result
        if deadline is not None and time.perf_counter() > deadline:
            return result
        nxt = []
        for node in frontier:
            for action in iter_legal_actions(node, RULE_LIBRARY, RULE_SCOPE):
                if action.cost_delta != 0:
                    continue
                post = action.post_state
                previous = seen.get(post.state_hash)
                if previous is not None and previous <= used + 1:
                    continue
                seen[post.state_hash] = used + 1
                nxt.append(post)
        frontier = nxt
        if not frontier:
            return result
    return result


def ladder(state, budget: int, deadline: float | None,
           lengths: dict[str, int] | None = None) -> dict[str, Any]:
    pairs = exposable_pairs_complete(state)
    out: dict[str, Any] = {}
    l0 = certify(state, 0, deadline, pairs, lengths)
    out["L0"] = l0
    if l0["depth"] is not None and l0["depth"] <= 2:
        out["L1"] = out["L2"] = l0
        return out
    l1 = certify(state, 1, deadline, _MISSING, lengths) if budget >= 1 else dict(_EMPTY_CERT)
    l2 = l1 if (budget < 2 or (l1["depth"] is not None and l1["depth"] <= 2)) else certify(state, 2, deadline, _MISSING, lengths)
    out["L1"] = l1
    out["L2"] = l2
    return out


# ------------------------------------------------------------------- Part C
_WORKER: dict[str, Any] = {}


def _init_worker(states: dict[str, Any], lengths: dict[str, int]) -> None:
    _WORKER["states"] = states
    _WORKER["lengths"] = lengths
    _WORKER["deadline"] = time.perf_counter() + 7200.0


def _eval_key(job: tuple[str, int, int]) -> tuple[tuple[str, int, int], dict[str, Any]]:
    name, width, start = job
    state = window_state(_WORKER["states"][name], start, width)
    levels = ladder(state, 2, _WORKER["deadline"], _WORKER["lengths"])
    per_horizon: dict[str, Any] = {}
    for horizon in HORIZONS:
        found = search_landscape_horizons_compact(
            state,
            RULE_LIBRARY,
            (horizon,),
            state_budget=WINDOW_STATE_BUDGET,
            rule_scope=RULE_SCOPE,
            time_budget_seconds=WINDOW_TIME_BUDGET_SECONDS,
        )[str(horizon)]
        per_horizon[str(horizon)] = {
            "status": found.get("status", ""),
            "baseline_cost": found.get("baseline_cost"),
            "best_cost": found.get("best_cost"),
            "escape_depth": found.get("escape_depth"),
            "barrier_height": found.get("barrier_height"),
            # ``witnesses`` is a dict of paths; the escape path is the one that
            # actually leaves the local optimum.
            "witness_rules": ";".join(
                str(action.get("rule_id", ""))
                for action in ((found.get("witnesses") or {}).get("escape") or [])
                if isinstance(action, dict)
            ),
            "witness_delta_sum": sum(
                int(action.get("cost_delta", 0))
                for action in ((found.get("witnesses") or {}).get("escape") or [])
                if isinstance(action, dict)
            ),
        }
    return (name, width, start), {"levels": levels, "search": per_horizon}


def part_c(states: dict[str, Any], lengths: dict[str, int], workers: int) -> list[dict[str, Any]]:
    jobs: list[tuple[str, int, int]] = []
    plan: list[dict[str, Any]] = []
    for name in sorted(states):
        size = len(states[name].gates)
        for width in WINDOW_WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_WIDTH))
            starts = list(range(0, available, stride))
            for start in starts:
                jobs.append((name, width, start))
            plan.append({"circuit": name, "width": width, "available": available,
                         "stride": stride, "windows": len(starts)})
    print(f"[E105] {len(jobs)} window jobs over {len(plan)} (circuit,width) cells", flush=True)
    results: list[dict[str, Any]] = []
    if workers > 1 and len(jobs) >= 256:
        chunk = max(8, len(jobs) // (workers * 16))
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                                 initargs=(states, lengths)) as pool:
            for index, (key, payload) in enumerate(pool.map(_eval_key, jobs, chunksize=chunk), 1):
                results.extend(_row(key, payload))
                if index % 200 == 0:
                    print(f"[E105] {index}/{len(jobs)} windows", flush=True)
    else:
        _init_worker(states, lengths)
        for key in jobs:
            _, payload = _eval_key(key)
            results.extend(_row(key, payload))
    results.sort(key=lambda r: (r["circuit"], r["window_width"], r["window_start"], r["horizon"]))
    return results, plan


def _row(job: tuple[str, int, int], payload: dict[str, Any]) -> list[dict[str, Any]]:
    name, width, start = job
    rows = []
    for horizon in HORIZONS:
        found = payload["search"][str(horizon)]
        actual = found["status"] == "EXACT_ESCAPE"
        exact = str(found["status"]).startswith("EXACT")
        row: dict[str, Any] = {
            "circuit": name,
            "window_width": width,
            "window_start": start,
            "horizon": horizon,
            "actual_status": found["status"],
            "exact": int(exact),
            "baseline_cost": found["baseline_cost"] if found["baseline_cost"] is not None else "",
            "best_cost": found["best_cost"] if found["best_cost"] is not None else "",
            "actual_depth": found["escape_depth"] if found["escape_depth"] is not None else "",
            "barrier_height": found["barrier_height"] if found["barrier_height"] is not None else "",
            "witness_rules": found["witness_rules"],
        }
        for level in ("L0", "L1", "L2"):
            info = payload["levels"][level]
            depth = info["depth"]
            predicted = depth is not None and depth <= horizon
            row[f"predicted_depth_{level}"] = "" if depth is None else depth
            row[f"predicted_rule_{level}"] = info["rule_id"] or ""
            row[f"predicted_pattern_{level}"] = "" if info["pattern_len"] is None else info["pattern_len"]
            row[f"predicted_saving_{level}"] = "" if info.get("saving") is None else info["saving"]
            row[f"predicted_saving_rule_{level}"] = info.get("saving_rule", "") or ""
            row[f"verdict_{level}"] = (
                "TP" if predicted and actual and exact else
                "FP" if predicted and exact else
                "FN" if actual and exact else
                "TN" if exact else "TRUNCATED"
            )
        rows.append(row)
    return rows


# ------------------------------------------------------------------- Part D
def confusion(rows: list[dict[str, Any]], level: str) -> dict[str, Any]:
    scored = [r for r in rows if r[f"verdict_{level}"] != "TRUNCATED"]
    counts = Counter(r[f"verdict_{level}"] for r in scored)
    tp, fp, fn, tn = (counts.get(k, 0) for k in ("TP", "FP", "FN", "TN"))
    total = tp + fp + fn + tn
    return {
        "level": level,
        "rows": total,
        "excluded_truncated": len(rows) - len(scored),
        "TP": tp, "FP": fp, "FN": fn, "TN": tn,
        "precision": round(tp / (tp + fp), 6) if tp + fp else None,
        "recall": round(tp / (tp + fn), 6) if tp + fn else None,
        "accuracy": round((tp + tn) / total, 6) if total else None,
    }


# ------------------------------------------------------------------- Part E
def part_e(rows: list[dict[str, Any]], level: str = "L2") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score the magnitude prediction: does the criterion's cheapest local action
    equal the best saving the full search finds?"""

    out: list[dict[str, Any]] = []
    for row in rows:
        if row[f"verdict_{level}"] != "TP":
            continue
        predicted = row[f"predicted_saving_{level}"]
        if predicted == "" or row["best_cost"] == "" or row["baseline_cost"] == "":
            continue
        predicted = int(predicted)
        measured = int(row["baseline_cost"]) - int(row["best_cost"])
        out.append(
            {
                "circuit": row["circuit"],
                "window_width": row["window_width"],
                "window_start": row["window_start"],
                "horizon": row["horizon"],
                "closing_rule": row[f"predicted_rule_{level}"],
                "pattern_len": row[f"predicted_pattern_{level}"],
                "saving_rule": row[f"predicted_saving_rule_{level}"],
                "predicted_saving": predicted,
                "measured_saving": measured,
                "exact_match": int(predicted == measured),
                "signed_error": predicted - measured,
                "abs_error": abs(predicted - measured),
            }
        )
    if not out:
        return out, {"rows": 0}
    errors = [item["abs_error"] for item in out]
    within_one = sum(1 for e in errors if e <= 1)
    stats = {
        "level": level,
        "rows": len(out),
        "exact_match": sum(item["exact_match"] for item in out),
        "exact_rate": round(sum(item["exact_match"] for item in out) / len(out), 6),
        "within_one": within_one,
        "within_one_rate": round(within_one / len(out), 6),
        "mae": round(sum(errors) / len(errors), 4),
        "max_abs_error": max(errors),
        "mean_predicted": round(sum(item["predicted_saving"] for item in out) / len(out), 4),
        "mean_measured": round(sum(item["measured_saving"] for item in out) / len(out), 4),
    }
    return out, stats


# ------------------------------------------------------------------- Part F
def part_f(workers: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Negative control: GHZ_n (n = 4..20) has no reducible pair at all, so both
    the criterion and an exhaustive search must report zero escapes."""

    roots = {}
    for n in range(4, 21):
        circuit = make_ghz(n)
        normalized, meta = normalize_circuit(circuit)
        if normalized is None:
            roots[f"ghz_n{n}"] = None
            continue
        roots[f"ghz_n{n}"] = state_from_circuit(normalized)
    rows = []
    for name, state in sorted(roots.items()):
        if state is None:
            rows.append({"circuit": name, "gates": "", "criterion_escape": "", "search_status": "NORMALIZATION_FAILED"})
            continue
        levels = ladder(state, 2, time.perf_counter() + 120.0)
        found = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (3,), state_budget=WINDOW_STATE_BUDGET,
            rule_scope=RULE_SCOPE, time_budget_seconds=WINDOW_TIME_BUDGET_SECONDS,
        )["3"]
        rows.append(
            {
                "circuit": name,
                "gates": len(state.gates),
                "criterion_escape": int(levels["L2"]["depth"] is not None),
                "criterion_depth": levels["L2"]["depth"] if levels["L2"]["depth"] is not None else "",
                "search_status": found.get("status", ""),
                "search_escape": int(found.get("status") == "EXACT_ESCAPE"),
                "baseline_cost": found.get("baseline_cost", ""),
                "best_cost": found.get("best_cost", ""),
            }
        )
    agree = sum(1 for r in rows if r["search_status"].startswith("EXACT") and r["criterion_escape"] == r["search_escape"] == 0)
    return rows, {"circuits": len(rows), "clean": agree}


# ------------------------------------------------------------------- Part G
def part_g(rows: list[dict[str, Any]], lengths: dict[str, int], families: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """``T-10`` corollary: a rewrite with source length ``L`` saves ``L - 1`` gates.

    Part E asks whether the *criterion* can predict the magnitude.  Part G asks
    the prior question: given the rule that actually fires (the search's own
    witness), is the saving exactly ``L - 1``?  If yes, magnitude is fixed by
    the pattern, not by the path -- and Part E's shortfall is a visibility
    limit of a pair-only criterion, not randomness.
    """

    out: list[dict[str, Any]] = []
    for row in rows:
        if row["verdict_L2"] not in ("TP", "FN"):
            continue
        rules = [r for r in str(row["witness_rules"]).split(";") if r]
        if len(rules) != 1:
            continue  # multi-action paths are scored by Part E, not here
        rule = rules[0]
        if rule not in lengths or row["baseline_cost"] == "" or row["best_cost"] == "":
            continue
        measured = int(row["baseline_cost"]) - int(row["best_cost"])
        predicted = lengths[rule] - 1
        out.append(
            {
                "circuit": row["circuit"],
                "witness_cost_delta": row.get("witness_delta_sum", ""),
                "window_width": row["window_width"],
                "window_start": row["window_start"],
                "horizon": row["horizon"],
                "witness_rule": rule,
                "family": families.get(rule, "unknown"),
                "pattern_len": lengths[rule],
                "predicted_saving": predicted,
                "measured_saving": measured,
                "exact_match": int(predicted == measured),
            }
        )
    if not out:
        return out, {"rows": 0}
    by_family: dict[str, list[int]] = defaultdict(list)
    for item in out:
        by_family[item["family"]].append(item["exact_match"])
    stats = {
        "rows": len(out),
        "exact_match": sum(item["exact_match"] for item in out),
        "exact_rate": round(sum(item["exact_match"] for item in out) / len(out), 6),
        "by_family": {k: {"rows": len(v), "exact": sum(v), "rate": round(sum(v) / len(v), 6)}
                      for k, v in sorted(by_family.items())},
        "skipped_multi_witness": sum(1 for r in rows if len([x for x in str(r["witness_rules"]).split(";") if x]) > 1),
    }
    return out, stats


# ---------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument("--skip-search", action="store_true")
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    lengths, families, deltas = rule_source_lengths()
    # ``pair_v1`` rules are synthetic two-gate cancellations built by the engine,
    # not entries of the quartz JSON, so they have no declared length there.
    for name in ("pair_v1.rotation_merge", "pair_v1.rotation_zero", "pair_v1.self_inverse",
                 "pair_v1.t_tdg", "pair_v1.s_sdg"):
        lengths.setdefault(name, 2)
        families.setdefault(name, "pair_v1")
        deltas.setdefault(name, -1)

    print("[E105] Part A: acquisition census", flush=True)
    census, kept = part_a()
    write_csv(OUTPUT_ROOT / "census_circuit.csv", census)

    print(f"[E105] Part B: root census over {len(kept)} circuits", flush=True)
    root_rows = part_b(kept, lengths, families)
    write_csv(OUTPUT_ROOT / "root_census.csv", root_rows)

    states = {name: kept[name]["state"] for name in kept}

    print("[E105] Part C: window panel", flush=True)
    window_rows, plan = part_c(states, lengths, args.workers) if not args.skip_search else ([], [])
    if window_rows:
        write_csv(OUTPUT_ROOT / "window_ladder.csv", window_rows)

    summary: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "rule_scope": RULE_SCOPE,
        "preregistration": {
            "roster": "QASMBench small, n <= 5, alphabetical",
            "widths": list(WINDOW_WIDTHS),
            "horizons": list(HORIZONS),
            "max_windows_per_width": MAX_WINDOWS_PER_WIDTH,
            "state_budget": WINDOW_STATE_BUDGET,
            "time_budget_seconds": WINDOW_TIME_BUDGET_SECONDS,
        },
        "part_a": {
            "circuits_downloaded": len(census),
            "passed": sum(1 for r in census if r["status"] == "PASS"),
            "refused": sum(1 for r in census if r["status"] != "PASS"),
            "barrier_stripped": sum(1 for r in census if r["variant"] == "barrier_stripped"),
            "refusal_reasons": dict(sorted(Counter(
                r["reason"].split(":")[0] for r in census if r["status"] != "PASS").items())),
        },
    }

    if window_rows:
        ladder_table = [confusion(window_rows, level) for level in ("L0", "L1", "L2")]
        write_csv(OUTPUT_ROOT / "ladder_summary.csv", ladder_table)
        depth_exact = {}
        for level in ("L0", "L1", "L2"):
            both = [r for r in window_rows if r[f"verdict_{level}"] == "TP"]
            exact = sum(1 for r in both if r[f"predicted_depth_{level}"] != ""
                        and int(r[f"predicted_depth_{level}"]) == int(r["actual_depth"]))
            depth_exact[level] = {"tp_rows": len(both), "depth_exact": exact,
                                  "rate": round(exact / len(both), 6) if both else None}
        effect_rows, effect_stats = part_e(window_rows)
        write_csv(OUTPUT_ROOT / "effect_size.csv", effect_rows)
        law_rows, law_stats = part_g(window_rows, lengths, families)
        write_csv(OUTPUT_ROOT / "effect_law.csv", law_rows)
        by_circuit = defaultdict(list)
        for row in window_rows:
            by_circuit[row["circuit"]].append(row[f"verdict_L2"])
        summary.update(
            {
                "window_plan": plan,
                "windows": len(window_rows),
                "cells": len({(r["circuit"], r["window_width"]) for r in window_rows}),
                "exact_share": round(
                    sum(r["exact"] for r in window_rows) / len(window_rows), 6),
                "ladder": {block["level"]: block for block in ladder_table},
                "depth_exactness": depth_exact,
                "effect_size": effect_stats,
                "effect_size_missing_prediction": sum(
                    1 for r in window_rows if r["verdict_L2"] == "TP" and r["predicted_saving_L2"] == ""),
                "effect_law": law_stats,
                "escapes_by_circuit": {
                    name: dict(sorted(Counter(v).items())) for name, v in sorted(by_circuit.items())
                },
            }
        )

    print("[E105] Part F: negative control", flush=True)
    control_rows, control_stats = part_f(args.workers)
    write_csv(OUTPUT_ROOT / "negative_control.csv", control_rows)
    summary["negative_control"] = control_stats

    # self-checks
    checks = {
        "census_rows_equal_files": len(census) == len(list(INSTANCES.glob("*.qasm"))),
        "every_pass_has_verified_equivalence": all(
            r["equivalence"] == "verified_equivalent" for r in census if r["status"] == "PASS"),
        "no_false_positive_at_any_level": (
            all(summary["ladder"][level]["FP"] == 0 for level in ("L0", "L1", "L2"))
            if "ladder" in summary else None),
        "negative_control_clean": control_stats["clean"] == control_stats["circuits"],
        "effect_size_rows_accounted": (
            summary.get("effect_size", {}).get("rows", 0)
            == summary.get("ladder", {}).get("L2", {}).get("TP", -1)
            if "ladder" in summary else None),
    }
    summary["self_checks"] = checks
    summary["self_checks_passed"] = sum(1 for v in checks.values() if v) 
    summary["self_checks_total"] = sum(1 for v in checks.values() if v is not None)
    # Wall-clock time is printed, never persisted: outputs must be byte-stable
    # across reruns (same rule as scripts/generate_lf_manifests.py).
    elapsed = round(time.perf_counter() - started, 1)
    summary["inputs"] = {
        "rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)), "sha256": sha256_file(RULE_LIBRARY)},
        "instances": {p.name: sha256_file(p) for p in sorted(INSTANCES.glob("*.qasm"))},
    }
    write_text_lf(OUTPUT_ROOT / "summary.json", json.dumps(summary, indent=2, sort_keys=True))
    write_text_lf(
        OUTPUT_ROOT / "MANIFEST.json",
        json.dumps(
            {
                "experiment_id": EXPERIMENT_ID,
                "files": {p.name: sha256_file(p) for p in sorted(OUTPUT_ROOT.glob("*"))
                          if p.is_file() and p.name != "MANIFEST.json"},
                "instances": {p.name: sha256_file(p) for p in sorted(INSTANCES.glob("*.qasm"))},
            },
            indent=2, sort_keys=True))

    print(f"[E105] runtime {elapsed}s")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("inputs",)}, indent=2, sort_keys=True)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
