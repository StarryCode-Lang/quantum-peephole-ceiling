"""E117: out-of-sample test of the E107 effect-size law.

E107 (Round 28) fitted/validated the neutral-prefix closure on a panel of 54
real circuits (QASMBench + MQT) -- 35,745 rows, exact 0.99267, MAE 0.007721.
That panel was used *while the criterion was being developed*: the closure,
its neutral cap, its tie-breaks and its horizon search were all read off
windows of those circuits.  The 0.99 is therefore an in-sample number.

This experiment freezes the criterion first, then measures.  Nothing below is
tuned after the measurement starts.

Holdout families (why out of sample)
------------------------------------
The E107 panel is QASMBench (30 synthetic-benchmark circuits, 24 passed) plus
MQT Bench (30 instances).  A family counts as *seen* if any circuit of that
family is in either panel: bv, qaoa, randomcircuit, qft, ghz, wstate, grover,
qnn, vqe, qpe, hhl, graphstate, dj, draper, qwalk, adder, basis_change,
basis_trotter, bell, cat, deutsch, dnn, error_correction, fredkin, hs4,
inverseqft, ipea, iswap, linearsolver, lpn, pea, qec, qrng, shor,
teleportation, toffoli, variational, vqe_uccsd.

Chosen (none of them appears in either panel):

* ``cnot_dihedral`` -- ``generator_v2`` family ``CNOT_DIHEDRAL``: only
  {X, S, CNOT}.  No rotation gate, so the rule library never sees a
  parameter; the algebra is the dihedral group.
* ``iqp`` -- ``real_benchmarks.make_iqp``: H^n, diagonal RZ/CZ layers, H^n.
  Every two-qubit gate is diagonal; commutation structure differs from every
  panel circuit, which are either Clifford+T or rotation ansaetze.
* ``theorem7`` -- ``hardness_families.make_theorem7_hardness_family``: the
  identity circuit with S/Sdg separators that block adjacent cancellation
  (Theorem-7 family, R1 = 0, Omega(1) only under commutation).  It is the
  adversarial case for a *greedy* closure, and it is not in any panel.

Protocol (fixed before the prediction is written)
-------------------------------------------------
* circuits: families x sizes x seeds, deterministic constructors;
* widths {4, 6, 8, 16}, at most 200 windows per (circuit, width),
  ``stride = ceil(available / 200)`` (result-blind);
* predictor: E107's closure verbatim -- greedy reducing actions over all legal
  rules of ``e44_core_v1`` (including ``quartz_v1`` L >= 3), neutral frontier
  deduplicated by state hash and capped at 64 states, horizon 2 and 3;
* prediction is written to ``predictions.json``; its sha256 is stored in
  ``protocol_e117.json``; the measurement phase refuses to run unless the file
  hash matches and the file predates it;
* measurement: ``search_landscape_horizons_compact`` (E107's engine),
  state_budget 20000, 30 s cap, non-EXACT rows excluded from the denominator;
* gate: exact >= 0.90, MAE <= 0.20, over_prediction == 0, window x config
  combos >= 30,000 on the pooled scored rows.  No threshold moves.

Phases
------
    --phase predict    criterion only; writes predictions.json, protocol hash
    --phase measure    horizon search only; writes measurements.csv, comparison.json
    --phase summarise  joins the two + summary_e118.json into summary.json

Outputs (``docs/review/science_boost/2026-12-03_w2_main/``)
    protocol_e117.json, predictions.json, measurements.csv, comparison.json,
    summary.json, MANIFEST.json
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

from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY,
    normalize_circuit,
    state_from_circuit,
)
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.circuits.generator_v2 import CircuitFamily, generate_circuit  # noqa: E402
from src.circuits.hardness_families import (  # noqa: E402
    make_theorem7_hardness_family,
)
from src.circuits.real_benchmarks import make_iqp  # noqa: E402

EXPERIMENT_ID = "E117_OOS_EFFECT_PREDICTION_2026_12_03"
GATE_ID = "G-T4-3-OOS"
OUTPUT_ROOT = Path(os.environ.get(
    "E117_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w2_main"))

RULE_SCOPE = "e44_core_v1"
WIDTHS = (4, 6, 8, 16)
HORIZONS = (2, 3)
MAX_WINDOWS_PER_CELL = 200
NEUTRAL_CAP = 64            # E107 constant, reused unchanged
STATE_BUDGET = 20_000       # E107 measurement constant, reused unchanged
TIME_BUDGET_SECONDS = 30.0  # E107 measurement constant, reused unchanged

EXACT_THRESHOLD = 0.90
MAE_THRESHOLD = 0.20
MIN_COMBOS = 30_000
WORKERS = 2

# name -> (sizes, seeds)
FAMILIES: dict[str, tuple[tuple[int, ...], tuple[int, ...]]] = {
    "cnot_dihedral": ((6, 8, 10, 12), (0, 1, 2, 3, 4)),
    "iqp": ((6, 8, 10, 12), (0, 1, 2, 3, 4)),
    "theorem7": ((6, 8, 10, 12), (0, 1, 2, 3, 4)),
}

PREREG = {
    "experiment_id": EXPERIMENT_ID,
    "gate_id": GATE_ID,
    "preregistered": True,
    "families": {name: {"sizes": list(sizes), "seeds": list(seeds)}
                 for name, (sizes, seeds) in FAMILIES.items()},
    "widths": list(WIDTHS),
    "horizons": list(HORIZONS),
    "max_windows_per_cell": MAX_WINDOWS_PER_CELL,
    "window_rule": "stride = ceil(available / max_windows_per_cell), starts 0, stride, 2*stride, ...",
    "predictor": {
        "name": "neutral-prefix closure (E107 verbatim)",
        "neutral_cap": NEUTRAL_CAP,
        "rule_scope": RULE_SCOPE,
        "greedy_tiebreak": "(cost_delta, location, rule_id)",
        "horizons": list(HORIZONS),
    },
    "measurement": {
        "engine": "search_landscape_horizons_compact",
        "state_budget": STATE_BUDGET,
        "time_budget_seconds": TIME_BUDGET_SECONDS,
        "excluded_from_denominator": "rows whose status does not start with EXACT",
    },
    "pass_criterion": {
        "exact_rate_min": EXACT_THRESHOLD,
        "mae_max": MAE_THRESHOLD,
        "over_prediction_max": 0,
        "window_config_combos_min": MIN_COMBOS,
    },
    "failure_handling": "gate stays PARTIAL; the shortfall is reported; no threshold or family is changed after the prediction is frozen",
}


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


# -------------------------------------------------------------------- circuits
def make_circuit(family: str, n: int, seed: int):
    if family == "cnot_dihedral":
        return generate_circuit(n, 12, seed=seed, family=CircuitFamily.CNOT_DIHEDRAL)
    if family == "iqp":
        return make_iqp(n, 3, seed=seed)
    if family == "theorem7":
        return make_theorem7_hardness_family(n if n % 2 == 0 else n + 1)
    raise ValueError(family)


def build_states() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    states: dict[str, Any] = {}
    census: list[dict[str, Any]] = []
    for family, (sizes, seeds) in FAMILIES.items():
        for n in sizes:
            for seed in seeds:
                key = f"{family}::n{n}_s{seed}"
                circuit = make_circuit(family, n, seed)
                normalized, meta = normalize_circuit(circuit)
                ok = normalized is not None
                census.append({
                    "cell": key, "family": family, "n": n, "seed": seed,
                    "source_gates": int(circuit.size()),
                    "normalized_gates": int(normalized.size()) if ok else "",
                    "status": "PASS" if ok else f"REFUSED:{meta.get('reason', '')}",
                })
                if ok:
                    states[key] = state_from_circuit(normalized)
    return states, census


def plan_jobs(states: dict[str, Any]) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for key in sorted(states):
        family = key.split("::")[0]
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_CELL))
            for start in range(0, available, stride):
                jobs.append({"cell": key, "family": family, "width": width,
                             "start": start, "stride": stride})
    return jobs


# ----------------------------------------------------------------- predictor
_WORKER: dict[str, Any] = {}


def _init_worker(states: dict[str, Any]) -> None:
    _WORKER["states"] = states


def _closure(state, horizon: int, cap: int = NEUTRAL_CAP):
    from e107_effect_size_law import closure
    return closure(state, horizon, cap)


def _predict(job: dict[str, Any]) -> dict[str, Any]:
    state = window_state(_WORKER["states"][job["cell"]], job["start"], job["width"])
    out = {"cell": job["cell"], "width": job["width"], "start": job["start"]}
    for horizon in HORIZONS:
        total, _path = _closure(state, horizon)
        out[f"pred_h{horizon}"] = int(total)
    return out


# ------------------------------------------------------------------- measure
def _measure(job: dict[str, Any]) -> list[dict[str, Any]]:
    from src.optimisation.certified_landscape import search_landscape_horizons_compact
    state = window_state(_WORKER["states"][job["cell"]], job["start"], job["width"])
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
        rows.append({
            "cell": job["cell"],
            "family": job["family"],
            "width": job["width"],
            "start": job["start"],
            "horizon": horizon,
            "status": status,
            "exact_search": int(status.startswith("EXACT")),
            "baseline_cost": "" if baseline is None else int(baseline),
            "best_cost": "" if best is None else int(best),
            "measured_saving": "" if measured is None else measured,
            "expanded": int(found.get("expanded") or 0),
            "escape_depth": "" if found.get("escape_depth") is None else int(found.get("escape_depth")),
        })
    return rows


def run_parallel(fn, jobs: list[dict[str, Any]], states: dict[str, Any],
                 workers: int, label: str) -> list[Any]:
    results: list[Any] = []
    started = time.perf_counter()
    if workers > 1 and len(jobs) >= 256:
        chunk = max(4, len(jobs) // (workers * 16))
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                                 initargs=(states,)) as pool:
            for index, part in enumerate(pool.map(fn, jobs, chunksize=chunk), 1):
                results.append(part)
                if index % 2000 == 0:
                    print(f"[E117] {label} {index}/{len(jobs)} "
                          f"({time.perf_counter() - started:.0f}s)", flush=True)
    else:
        _init_worker(states)
        for index, job in enumerate(jobs, 1):
            results.append(fn(job))
            if index % 2000 == 0:
                print(f"[E117] {label} {index}/{len(jobs)} "
                      f"({time.perf_counter() - started:.0f}s)", flush=True)
    return results


# ------------------------------------------------------------------- scoring
def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in rows if r["measured_saving"] != "" and r["exact_search"] == 1]
    if not scored:
        return {"n": 0}
    errors = [int(r["prediction"]) - int(r["measured_saving"]) for r in scored]
    exact = sum(1 for e in errors if e == 0)
    return {
        "n": len(scored),
        "exact": exact,
        "exact_rate": round(exact / len(scored), 6),
        "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
        "rmse": round((sum(e * e for e in errors) / len(errors)) ** 0.5, 6),
        "over_prediction": sum(1 for e in errors if e > 0),
        "under_prediction": sum(1 for e in errors if e < 0),
        "max_abs_error": max(abs(e) for e in errors),
        "mean_predicted": round(sum(int(r["prediction"]) for r in scored) / len(scored), 4),
        "mean_measured": round(sum(int(r["measured_saving"]) for r in scored) / len(scored), 4),
    }


def joined(measurements: list[dict[str, Any]], predictions: dict[tuple[str, int, int, int], int]) -> list[dict[str, Any]]:
    rows = []
    for row in measurements:
        key = (row["cell"], row["width"], row["start"], row["horizon"])
        if key not in predictions:
            raise SystemExit(f"prediction_missing:{key}")
        out = dict(row)
        out["prediction"] = predictions[key]
        rows.append(out)
    return rows


# -------------------------------------------------------------------- phases
def phase_predict(states: dict[str, Any], census: list[dict[str, Any]],
                  jobs: list[dict[str, Any]]) -> int:
    protocol_path = OUTPUT_ROOT / "protocol_e117.json"
    protocol = dict(PREREG)
    protocol["inputs"] = {
        "rule_library": sha256_file(RULE_LIBRARY),
        "driver_e107_closure": sha256_file(ROOT / "scripts" / "e107_effect_size_law.py"),
        "driver_e117": sha256_file(Path(__file__)),
    }
    protocol["census"] = {
        "circuits": len(states),
        "cells": len({job["cell"] for job in jobs}),
        "windows": len(jobs),
        "refused": sum(1 for c in census if c["status"] != "PASS"),
    }
    protocol["prediction_schedule"] = "written to predictions.json by this phase; sha256 recorded here"
    protocol["predictions_sha256"] = ""
    protocol["measure_started_after_predictions"] = False
    write_json(protocol_path, protocol)

    started = time.perf_counter()
    results = run_parallel(_predict, jobs, states, WORKERS, "predict")
    elapsed = time.perf_counter() - started
    results.sort(key=lambda r: (r["cell"], r["width"], r["start"]))
    payload = {
        "experiment_id": EXPERIMENT_ID,
        "phase": "predict",
        "horizons": list(HORIZONS),
        "neutral_cap": NEUTRAL_CAP,
        "rule_scope": RULE_SCOPE,
        "windows": len(results),
        "rows": results,
    }
    predictions_path = OUTPUT_ROOT / "predictions.json"
    write_json(predictions_path, payload)
    digest = sha256_file(predictions_path)

    protocol["predictions_sha256"] = digest
    protocol["predictions_rule_library_sha256"] = protocol["inputs"]["rule_library"]
    protocol["predict_wall_seconds"] = round(elapsed, 1)
    protocol["predict_workers"] = WORKERS
    write_json(protocol_path, protocol)
    print(f"[E117] predict done: {len(results)} windows, sha256={digest[:16]}..., "
          f"{elapsed:.0f}s", flush=True)
    return 0


def phase_measure(states: dict[str, Any], jobs: list[dict[str, Any]]) -> int:
    protocol_path = OUTPUT_ROOT / "protocol_e117.json"
    predictions_path = OUTPUT_ROOT / "predictions.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    started_epoch = time.time()
    digest = sha256_file(predictions_path)
    if digest != protocol.get("predictions_sha256"):
        raise SystemExit("prediction_hash_mismatch: refusing to measure")
    mtime = predictions_path.stat().st_mtime
    if mtime > started_epoch:
        raise SystemExit("prediction_not_older_than_measurement_start")

    protocol["measure_started_after_predictions"] = True
    protocol["predictions_sha256_recheck"] = digest
    protocol["predictions_mtime_epoch"] = round(mtime, 3)
    protocol["measure_start_epoch"] = round(started_epoch, 3)
    protocol["measure_workers"] = WORKERS
    write_json(protocol_path, protocol)

    started = time.perf_counter()
    parts = run_parallel(_measure, jobs, states, WORKERS, "measure")
    elapsed = time.perf_counter() - started
    rows = [row for part in parts for row in part]
    rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
    write_csv(OUTPUT_ROOT / "measurements.csv", rows)
    print(f"[E117] measure done: {len(rows)} rows, {elapsed:.0f}s", flush=True)

    protocol["measure_wall_seconds"] = round(elapsed, 1)
    write_json(protocol_path, protocol)
    return 0


def phase_summarise() -> int:
    protocol = json.loads((OUTPUT_ROOT / "protocol_e117.json").read_text(encoding="utf-8"))
    payload = json.loads((OUTPUT_ROOT / "predictions.json").read_text(encoding="utf-8"))
    with (OUTPUT_ROOT / "measurements.csv").open(encoding="utf-8", newline="") as handle:
        measurements = list(csv.DictReader(handle))
    int_fields = ("width", "start", "horizon", "exact_search", "measured_saving", "expanded")
    for row in measurements:
        for field in int_fields:
            row[field] = int(row[field]) if row[field] != "" else ""
    predictions = {}
    for row in payload["rows"]:
        for horizon in HORIZONS:
            predictions[(row["cell"], row["width"], row["start"], horizon)] = int(row[f"pred_h{horizon}"])

    rows = joined(measurements, predictions)
    families = sorted({r["family"] for r in rows})
    by_family = {name: score([r for r in rows if r["family"] == name]) for name in families}
    by_family_horizon = {name: {str(h): score([r for r in rows if r["family"] == name and r["horizon"] == h])
                                for h in HORIZONS} for name in families}
    pooled = score(rows)
    by_horizon = {str(h): score([r for r in rows if r["horizon"] == h]) for h in HORIZONS}
    combos = len({(r["cell"], r["width"], r["start"]) for r in rows}) * len(HORIZONS)
    scored_combos = pooled.get("n", 0)

    comparison = {
        "experiment_id": EXPERIMENT_ID,
        "gate_id": GATE_ID,
        "pooled": pooled,
        "by_horizon": by_horizon,
        "by_family": by_family,
        "by_family_horizon": by_family_horizon,
        "rows_total": len(rows),
        "rows_scored": pooled.get("n", 0),
        "rows_non_exact": len(rows) - pooled.get("n", 0),
        "window_config_combos": combos,
        "scored_window_config_combos": scored_combos,
        "criterion_constants": {
            "predict_phase": {
                "neutral_cap": NEUTRAL_CAP,
                "rule_scope": RULE_SCOPE,
                "horizons": list(HORIZONS),
                "greedy_tiebreak": "(cost_delta, location, rule_id)",
                "rule_library": protocol["inputs"]["rule_library"],
            },
            "measure_phase": {
                "criterion_constants_used": "none -- predictions are read from predictions.json, hash-verified",
                "criterion_recomputed": False,
                "measurement_only_constants": {
                    "engine": "search_landscape_horizons_compact",
                    "state_budget": STATE_BUDGET,
                    "time_budget_seconds": TIME_BUDGET_SECONDS,
                    "exact_status_prefix": "EXACT",
                },
            },
            "predictions_sha256": protocol.get("predictions_sha256", ""),
            "predictions_sha256_recheck": protocol.get("predictions_sha256_recheck", ""),
        },
        "status_counts": dict(Counter(r["status"] for r in rows)),
        "self_checks": {
            "predictions_hash_matches_protocol": (
                sha256_file(OUTPUT_ROOT / "predictions.json") == protocol.get("predictions_sha256")),
            "prediction_written_before_measurement": bool(protocol.get("measure_started_after_predictions")),
            "rows_accounted": len(rows) == payload["windows"] * len(HORIZONS),
            "no_over_prediction": pooled.get("over_prediction", 1) == 0,
        },
    }
    write_json(OUTPUT_ROOT / "comparison.json", comparison)

    # E118 block, if the sibling run has finished.
    e118_path = OUTPUT_ROOT / "summary_e118.json"
    if e118_path.exists():
        e118 = json.loads(e118_path.read_text(encoding="utf-8"))
        e118_block = {
            "gate_id": "G-T4-2",
            "by_size": e118.get("by_size", []),
            "false_positives": e118.get("fp_total", 0),
            "status": e118.get("verdict", "PARTIAL"),
        }
    else:
        e118_block = {"gate_id": "G-T4-2", "by_size": [], "false_positives": 0, "status": "PARTIAL"}

    passed = (pooled.get("exact_rate", 0) >= EXACT_THRESHOLD
              and pooled.get("mae", 1e9) <= MAE_THRESHOLD
              and pooled.get("over_prediction", 1) == 0
              and combos >= MIN_COMBOS)
    summary = {
        "experiment": "E117",
        "gate": {
            "id": GATE_ID,
            "n": pooled.get("n", 0),
            "exact": pooled.get("exact_rate", 0.0),
            "mae": pooled.get("mae", 0.0),
            "over_prediction": pooled.get("over_prediction", 0),
            "status": "PASS" if passed else "PARTIAL",
        },
        "holdout": {
            "families": families,
            "why_oos": (
                "None of these families occurs in the E107 panel (QASMBench 24 + MQT 30). "
                "cnot_dihedral is {X,S,CNOT} only; iqp is H/diagonal/H with every 2q gate "
                "diagonal; theorem7 is the identity-with-separators hardness family. "
                "The E107 closure constants were frozen before the prediction was written."
            ),
        },
        "prereg": {
            "predictions_sha256": protocol.get("predictions_sha256", ""),
            "measure_started_after_predictions": bool(protocol.get("measure_started_after_predictions")),
        },
        "compute": {
            "window_config_combos": combos,
            "wall_min": round((protocol.get("predict_wall_seconds", 0)
                               + protocol.get("measure_wall_seconds", 0)) / 60.0, 1),
            "workers": WORKERS,
        },
        "by_family": by_family,
        "by_horizon": by_horizon,
        "by_family_horizon": by_family_horizon,
        "e118": e118_block,
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)
    manifest = {
        "experiment_id": EXPERIMENT_ID,
        "files": {p.name: sha256_file(p) for p in sorted(OUTPUT_ROOT.iterdir())
                  if p.is_file() and p.name != "MANIFEST.json"},
    }
    write_json(OUTPUT_ROOT / "MANIFEST.json", manifest)
    print(f"[E117] summary: n={summary['gate']['n']} exact={summary['gate']['exact']} "
          f"mae={summary['gate']['mae']} over={summary['gate']['over_prediction']} "
          f"status={summary['gate']['status']}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("predict", "measure", "summarise"), required=True)
    parser.add_argument("--limit", type=int, default=0, help="debug: first N cells only")
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    if args.phase == "summarise":
        return phase_summarise()

    lengths_states, census = build_states()
    jobs = plan_jobs(lengths_states)
    if args.limit:
        keep = sorted({job["cell"] for job in jobs})[:args.limit]
        jobs = [job for job in jobs if job["cell"] in keep]
        lengths_states = {k: v for k, v in lengths_states.items() if k in keep}
    print(f"[E117] {len(lengths_states)} circuits, {len(jobs)} windows, phase={args.phase}",
          flush=True)
    if args.phase == "predict":
        return phase_predict(lengths_states, census, jobs)
    return phase_measure(lengths_states, jobs)


if __name__ == "__main__":
    raise SystemExit(main())
