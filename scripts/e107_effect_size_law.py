"""E107: effect-size law -- the criterion's neutral-prefix closure predicts the
saving of the horizon search, without running that search.

Why this experiment
-------------------
Round 27 (E105 Part E) tested a single-step predictor: the best local action's
saving at the window root.  It predicted 1.33 gates where the horizon search
measured 2.52 (exact 23.7%, MAE 1.19).  The failure was dimensional (D19): a
window saving is the minimum over a *path* of up to h actions, while a single
action sees only step one.

The fix is not a new law but the same object that already produces the depth
certificate.  ``DF-7``'s L1/L2 ladder explores neutral prefixes (actions with
``cost_delta == 0``) before closing on a reducing action.  If that object is
extended to *accumulate* the savings of the closure -- greedy over reducing
actions, with the remaining horizon budget, from every neutral prefix -- then
one criterion yields both the escape depth and the effect size.

Pre-registration (fixed before any search ran; protocol.json is written first)
------------------------------------------------------------------------------
* panels: QASMBench 24 normalized circuits (E105, sha256-pinned) + MQT Bench
  30 circuits (E97, sha256-pinned);
* widths {4, 6, 8, 16, 32}, at most 240 windows per (circuit, width),
  ``stride = ceil(available / 240)`` (deterministic, result-blind);
* horizons {2, 3}; ground truth ``search_landscape_horizons_compact`` with
  state_budget 20000 and a 30 s per-window cap; non-exact rows are reported
  separately and excluded from the denominator;
* predictor: neutral-prefix closure, neutral frontier deduplicated by state
  hash and capped at 64 states, greedy tie-break ``(cost_delta, location,
  rule_id)``; all legal actions, including ``quartz_v1`` templates with
  source length ``L >= 3``;
* pass criterion: window-level exact >= 0.90 and MAE <= 0.20 on the pooled
  scored rows, reported per horizon and pooled;
* failure handling: if either threshold is missed, G-T4-3 stays PARTIAL and
  the round records a negative result.  No threshold is moved after the run.

Outputs (``docs/review/science_boost/2026-12-01_w2_main/``)
    protocol.json           preregistration, written before the search
    window_effect.csv       one row per (panel, circuit, width, start, horizon)
    effect_summary.csv      pooled / per-horizon / subgroup scores
    summary.json            aggregates, self-checks, input hashes
    MANIFEST.json           sha256 of every output except itself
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
from collections import Counter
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
from e90_rule_utilisation import rule_source_lengths  # noqa: E402
from src.equivalence import certify_equivalence  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    iter_legal_actions,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E107_EFFECT_SIZE_LAW_2026_12_01"
OUTPUT_ROOT = Path(os.environ.get(
    "E107_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w2_main"))
RULE_SCOPE = "e44_core_v1"
WIDTHS = (4, 6, 8, 16, 32)
HORIZONS = (2, 3)
MAX_WINDOWS_PER_WIDTH = 240
NEUTRAL_CAP = 64
STATE_BUDGET = 20_000
TIME_BUDGET_SECONDS = 30.0
EXACT_THRESHOLD = 0.90
MAE_THRESHOLD = 0.20

QASMBENCH_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"
MQT_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-06_mqt_second_panel"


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
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(payload)


def write_json(path: Path, payload: Any) -> None:
    write_text_lf(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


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


def load_qasm(path: Path) -> tuple[Any | None, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.lstrip().startswith("404"):
        return None, "HTTP_404_BODY"
    try:
        return qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), ""
    except Exception as exc:  # noqa: BLE001
        return None, f"PARSE_FAIL:{type(exc).__name__}"


def barrier_free(circuit) -> Any:
    from qiskit import QuantumCircuit

    out = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)
    for instruction in circuit.data:
        if instruction.operation.name == "barrier":
            continue
        out.append(instruction.operation, instruction.qubits, instruction.clbits)
    return out


def state_of(path: Path) -> tuple[Any | None, str]:
    circuit, error = load_qasm(path)
    if circuit is None:
        return None, error
    normalized, meta = normalize_circuit(circuit)
    variant = "as_downloaded"
    if normalized is None and "barrier" in str(meta.get("reason", "")):
        normalized, meta = normalize_circuit(barrier_free(circuit))
        variant = "barrier_stripped"
    if normalized is None:
        return None, f"UNSUPPORTED:{meta.get('reason', '')}"
    stripped, _, _ = _strip_terminal_nonunitary(circuit)
    source = stripped if variant == "as_downloaded" else barrier_free(stripped)
    certificate = certify_equivalence(source, normalized)
    status = str(getattr(certificate.status, "value", certificate.status))
    if status != "verified_equivalent":
        return None, f"EQUIVALENCE_NOT_VERIFIED:{status}"
    return state_from_circuit(normalized), ""


def load_panel() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    states: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []

    # QASMBench: only circuits E105 certified as passed.
    with (QASMBENCH_PKG / "census_circuit.csv").open(encoding="utf-8") as handle:
        passed = [row["circuit"] for row in csv.DictReader(handle)
                  if row.get("status") == "PASS"]
    for name in sorted(set(passed)):
        path = QASMBENCH_PKG / "instances" / f"{name}.qasm"
        state, error = state_of(path)
        rows.append({"panel": "qasmbench", "circuit": name, "file": path.name,
                     "status": "PASS" if state is not None else "REFUSED", "reason": error})
        if state is not None:
            states[f"qasmbench::{name}"] = state

    # MQT: every cached instance that parses and certifies.
    for path in sorted(MQT_PKG.glob("instances/*.qasm")):
        state, error = state_of(path)
        rows.append({"panel": "mqt", "circuit": path.stem, "file": path.name,
                     "status": "PASS" if state is not None else "REFUSED", "reason": error})
        if state is not None:
            states[f"mqt::{path.stem}"] = state
    return states, rows


# ----------------------------------------------------------------- predictor
def _reducing_best(node) -> tuple[int, list[tuple[str, int, str]]] | None:
    best = None
    for action in iter_legal_actions(node, RULE_LIBRARY, RULE_SCOPE):
        if action.cost_delta >= 0:
            continue
        key = (action.cost_delta, action.location, action.rule_id)
        if best is None or key < best[0]:
            best = (key, action)
    if best is None:
        return None
    action = best[1]
    return -action.cost_delta, [(action.rule_id, -action.cost_delta, action.family)], action


def greedy_reduce(node, budget: int) -> tuple[int, list[tuple[str, int, str]]]:
    total = 0
    path: list[tuple[str, int, str]] = []
    for _ in range(max(0, budget)):
        found = _reducing_best(node)
        if found is None:
            break
        saving, step, action = found
        total += saving
        path.extend(step)
        node = action.post_state
    return total, path


def _neutral_children(node) -> list[Any]:
    actions = [a for a in iter_legal_actions(node, RULE_LIBRARY, RULE_SCOPE)
               if a.cost_delta == 0]
    actions.sort(key=lambda a: (a.location, a.rule_id, a.post_state.state_hash))
    return [a.post_state for a in actions]


def closure(state, horizon: int, cap: int = NEUTRAL_CAP) -> tuple[int, list[tuple[str, int, str]]]:
    best_total, best_path = greedy_reduce(state, horizon)
    frontier = [state]
    seen = {state.state_hash}
    for used in range(1, horizon + 1):
        nxt: list[Any] = []
        for node in frontier:
            for post in _neutral_children(node):
                digest = post.state_hash
                if digest in seen:
                    continue
                seen.add(digest)
                nxt.append(post)
                if len(seen) >= cap:
                    break
            if len(seen) >= cap:
                break
        for node in nxt:
            total, path = greedy_reduce(node, horizon - used)
            if total > best_total:
                best_total, best_path = total, path
        frontier = nxt
        if not frontier or len(seen) >= cap:
            break
    return best_total, best_path


def single_step_saving(state) -> int:
    found = _reducing_best(state)
    return 0 if found is None else found[0]


# ----------------------------------------------------------------- evaluation
_WORKER: dict[str, Any] = {}


def _init_worker(states: dict[str, Any], lengths: dict[str, int], families: dict[str, str]) -> None:
    _WORKER["states"] = states
    _WORKER["lengths"] = lengths
    _WORKER["families"] = families
    _WORKER["deadline"] = time.perf_counter() + 7200.0


def _evaluate(job: tuple[str, int, int]) -> list[dict[str, Any]]:
    key, width, start = job
    state = window_state(_WORKER["states"][key], start, width)
    panel, circuit = key.split("::", 1)
    single = single_step_saving(state)
    pred_by_h = {h: closure(state, h) for h in HORIZONS}
    rows = []
    for horizon in HORIZONS:
        found = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (horizon,),
            state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE,
            time_budget_seconds=TIME_BUDGET_SECONDS,
        )[str(horizon)]
        status = str(found.get("status", ""))
        baseline = found.get("baseline_cost")
        best = found.get("best_cost")
        measured = (int(baseline) - int(best)
                    if baseline is not None and best is not None else None)
        pred, path = pred_by_h[horizon]
        witness = [
            str(action.get("rule_id", ""))
            for action in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(action, dict)
        ]
        witness_has_l3 = any(
            _WORKER["families"].get(rule) == "quartz_v1" and _WORKER["lengths"].get(rule, 0) >= 3
            for rule in witness)
        closure_uses_l3 = any(
            _WORKER["families"].get(rule) == "quartz_v1" and _WORKER["lengths"].get(rule, 0) >= 3
            for rule, _, _ in path)
        rows.append({
            "panel": panel,
            "circuit": circuit,
            "window_width": width,
            "window_start": start,
            "horizon": horizon,
            "actual_status": status,
            "exact": int(status.startswith("EXACT")),
            "baseline_cost": "" if baseline is None else int(baseline),
            "best_cost": "" if best is None else int(best),
            "measured_saving": "" if measured is None else measured,
            "pred_saving_closure": pred,
            "pred_saving_single": single,
            "error_closure": "" if measured is None else pred - measured,
            "error_single": "" if measured is None else single - measured,
            "exact_closure": "" if measured is None else int(pred == measured),
            "exact_single": "" if measured is None else int(single == measured),
            "witness_rules": ";".join(witness),
            "witness_has_l3_template": int(witness_has_l3),
            "closure_uses_l3_template": int(closure_uses_l3),
            "escape_depth": "" if found.get("escape_depth") is None else found.get("escape_depth"),
            "barrier_height": "" if found.get("barrier_height") is None else found.get("barrier_height"),
        })
    return rows


def plan_jobs(states: dict[str, Any]) -> tuple[list[tuple[str, int, int]], list[dict[str, Any]]]:
    jobs: list[tuple[str, int, int]] = []
    plan: list[dict[str, Any]] = []
    for key in sorted(states):
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_WIDTH))
            starts = list(range(0, available, stride))
            for start in starts:
                jobs.append((key, width, start))
            plan.append({"cell": key, "width": width, "available": available,
                         "stride": stride, "windows": len(starts)})
    return jobs, plan


# --------------------------------------------------------------------- scoring
def score(rows: list[dict[str, Any]], column: str) -> dict[str, Any]:
    scored = [r for r in rows if r["measured_saving"] != "" and r["exact"] == 1]
    if not scored:
        return {"rows": 0}
    errors = [int(r[f"error_{column}"]) for r in scored]
    exact = sum(int(r[f"exact_{column}"]) for r in scored)
    pred = [int(r[f"pred_saving_{column}"]) for r in scored]
    meas = [int(r["measured_saving"]) for r in scored]
    return {
        "rows": len(scored),
        "exact": exact,
        "exact_rate": round(exact / len(scored), 6),
        "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
        "rmse": round((sum(e * e for e in errors) / len(errors)) ** 0.5, 6),
        "max_abs_error": max(abs(e) for e in errors),
        "mean_predicted": round(sum(pred) / len(pred), 4),
        "mean_measured": round(sum(meas) / len(meas), 4),
        "under_predictions": sum(1 for e in errors if e < 0),
        "over_predictions": sum(1 for e in errors if e > 0),
        "within_one": sum(1 for e in errors if abs(e) <= 1),
    }


def subgroup(rows: list[dict[str, Any]], flag: str) -> list[dict[str, Any]]:
    return [r for r in rows if int(r[flag]) == 1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--limit", type=int, default=0, help="debug: first N jobs only")
    parser.add_argument("--stride", type=int, default=1, help="deterministic job subsample stride")
    parser.add_argument("--from-csv", action="store_true", help="regenerate summary/MANIFEST from an existing window_effect.csv (no search)")
    args = parser.parse_args()

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    lengths, families, _deltas = rule_source_lengths()
    states, census = load_panel()
    jobs, plan = plan_jobs(states)

    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "preregistered": True,
        "panels": ["qasmbench (E105, 24 passed)", "mqt (E97, 30 instances)"],
        "widths": list(WIDTHS),
        "horizons": list(HORIZONS),
        "max_windows_per_width": MAX_WINDOWS_PER_WIDTH,
        "neutral_cap": NEUTRAL_CAP,
        "state_budget": STATE_BUDGET,
        "time_budget_seconds": TIME_BUDGET_SECONDS,
        "rule_scope": RULE_SCOPE,
        "predictor": "neutral-prefix closure (greedy reducing actions, all legal rules incl. quartz L>=3)",
        "pass_criterion": {"exact_rate": EXACT_THRESHOLD, "mae": MAE_THRESHOLD},
        "failure_handling": "G-T4-3 stays PARTIAL; negative result recorded; no threshold moved",
        "excluded_from_denominator": "rows whose search status is not EXACT_*",
        "inputs": {
            "qasmbench_manifest": sha256_file(QASMBENCH_PKG / "MANIFEST.json"),
            "mqt_manifest": sha256_file(MQT_PKG / "MANIFEST.json"),
            "rule_library": sha256_file(RULE_LIBRARY),
        },
        "driver_sha256": sha256_file(Path(__file__)),
        "argv": sys.argv[1:],
    }
    write_json(OUTPUT_ROOT / "protocol.json", protocol)

    if args.from_csv:
        csv_path = OUTPUT_ROOT / "window_effect.csv"
        with csv_path.open(encoding="utf-8", newline="") as handle:
            raw = list(csv.DictReader(handle))
        int_fields = ("window_width", "window_start", "horizon", "exact",
                      "measured_saving", "pred_saving_closure", "pred_saving_single",
                      "error_closure", "error_single", "exact_closure", "exact_single",
                      "witness_has_l3_template", "closure_uses_l3_template")
        results = []
        for row in raw:
            converted = dict(row)
            for field in int_fields:
                converted[field] = int(row[field]) if row[field] != "" else ""
            results.append(converted)
        jobs = []
        plan = [{"cell": key, "width": width,
                 "windows": len({r["window_start"] for r in results
                                 if r["panel"] + "::" + r["circuit"] == key
                                 and r["window_width"] == width})}
                for key, width in sorted({(r["panel"] + "::" + r["circuit"], r["window_width"])
                                          for r in results})]
        print(f"[E107] from-csv: {len(results)} rows", flush=True)
    else:
        results = []

    if args.stride > 1:
        jobs = jobs[::args.stride]
    if args.limit:
        jobs = jobs[:args.limit]
    print(f"[E107] {len(jobs)} window jobs over {len(plan)} cells "
          f"({len(states)} circuits)", flush=True)

    if not args.from_csv:
        results = []
        if args.workers > 1 and len(jobs) >= 256:
            chunk = max(4, len(jobs) // (args.workers * 16))
            with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker,
                                     initargs=(states, lengths, families)) as pool:
                for index, rows in enumerate(pool.map(_evaluate, jobs, chunksize=chunk), 1):
                    results.extend(rows)
                    if index % 200 == 0:
                        print(f"[E107] {index}/{len(jobs)} windows "
                              f"({time.perf_counter() - started:.0f}s)", flush=True)
        else:
            _init_worker(states, lengths, families)
            for index, job in enumerate(jobs, 1):
                results.extend(_evaluate(job))
        write_csv(OUTPUT_ROOT / "window_effect.csv", results)

    results.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"],
                                r["window_start"], r["horizon"]))

    pooled_closure = score(results, "closure")
    pooled_single = score(results, "single")
    table: list[dict[str, Any]] = []
    for label, subset in (("pooled", results),
                          ("qasmbench", [r for r in results if r["panel"] == "qasmbench"]),
                          ("mqt", [r for r in results if r["panel"] == "mqt"]),
                          ("witness_l3_template", subgroup(results, "witness_has_l3_template")),
                          ("closure_l3_template", subgroup(results, "closure_uses_l3_template")),
                          ("pair_only_witness", [r for r in results if r["witness_has_l3_template"] == 0])):
        for horizon in HORIZONS:
            block = [r for r in subset if r["horizon"] == horizon]
            for column in ("closure", "single"):
                stats = score(block, column)
                if stats["rows"] == 0:
                    continue
                table.append({"subset": label, "horizon": horizon, "predictor": column, **stats})
    write_csv(OUTPUT_ROOT / "effect_summary.csv", table)

    truncated = sum(1 for r in results if r["exact"] == 0)
    total_rows = len(results)
    scored_rows = pooled_closure["rows"]
    # monotonicity: the h=3 prediction must be >= the h=2 prediction per window
    by_window: dict[tuple[str, str, int, int], dict[int, int]] = {}
    for row in results:
        key = (row["panel"], row["circuit"], row["window_width"], row["window_start"])
        by_window.setdefault(key, {})[row["horizon"]] = row["pred_saving_closure"]
    monotone = all(values.get(2, 0) <= values.get(3, 0) for values in by_window.values())

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "cells": len(plan),
        "circuits": len(states),
        "windows": len(by_window),
        "rows": total_rows,
        "scored_rows": scored_rows,
        "excluded_non_exact": truncated,
        "census": {
            "passed": sum(1 for r in census if r["status"] == "PASS"),
            "refused": sum(1 for r in census if r["status"] != "PASS"),
            "refusal_reasons": dict(Counter(r["reason"] for r in census if r["status"] != "PASS")),
        },
        "effect": pooled_closure,
        "single_step_baseline": pooled_single,
        "by_horizon": {h: score([r for r in results if r["horizon"] == h], "closure")
                       for h in HORIZONS},
        "subgroups": {
            "witness_l3_template": score(subgroup(results, "witness_has_l3_template"), "closure"),
            "closure_l3_template": score(subgroup(results, "closure_uses_l3_template"), "closure"),
            "pair_only_witness": score(
                [r for r in results if r["witness_has_l3_template"] == 0], "closure"),
        },
        "l3_template_windows": sum(1 for r in results if r["witness_has_l3_template"] == 1),
        "self_checks": {
            "rows_accounted": scored_rows + truncated == total_rows,
            "no_over_prediction": pooled_closure.get("over_predictions", 0) == 0,
            "horizon_monotone": monotone,
            "both_horizons_per_window": all(set(v) == set(HORIZONS) for v in by_window.values()),
        },
        "pass": bool(pooled_closure.get("exact_rate", 0) >= EXACT_THRESHOLD
                     and pooled_closure.get("mae", 1e9) <= MAE_THRESHOLD),
        "verdict": ("PASS" if (pooled_closure.get("exact_rate", 0) >= EXACT_THRESHOLD
                               and pooled_closure.get("mae", 1e9) <= MAE_THRESHOLD)
                    else "FAIL"),
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)

    manifest = {
        "experiment_id": EXPERIMENT_ID,
        "files": {path.name: sha256_file(path)
                  for path in sorted(OUTPUT_ROOT.iterdir())
                  if path.is_file() and path.name != "MANIFEST.json"},
    }
    write_json(OUTPUT_ROOT / "MANIFEST.json", manifest)

    print(f"[E107] scored={scored_rows} exact={pooled_closure.get('exact_rate')} "
          f"mae={pooled_closure.get('mae')} verdict={summary['verdict']}", flush=True)
    print(f"[E107] single-step exact={pooled_single.get('exact_rate')} "
          f"mae={pooled_single.get('mae')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
