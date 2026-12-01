"""E112: three-engine concurrent comparison on the QASMBench third panel --
"criterion prediction vs measured saving" (carry-over CO-4; admission item 4).

Question
--------
The project's criterion layer claims it can say, before any search, how many
gates an optimizer will remove (T-10 / E105 Part E).  A reviewer's cheapest
objection is that both sides of that comparison live in the project's own
optimizer.  This experiment removes the project from the measured side: three
independent engines, same inputs, same counting convention, and the criterion's
prediction computed without running any of them.

Protocol (fixed before the run; mirrored verbatim in ``protocol.json``)
----------------------------------------------------------------------
roster      the 24 QASMBench instances that E105's census marked ``PASS``
            (``census_circuit.csv``, sha256-pinned in the panel MANIFEST),
            sorted alphabetically; the first 20 are used, the remaining 4 are
            named in the output.  Read-only: no download, no re-parse policy
            change (E105's ``load_circuit`` + the D14 barrier-strip fallback
            are reused by import).
engines     exactly three, run on the SAME normalized circuit:
              qiskit_l3        -- qiskit.transpile(basis_gates=NAM_BASIS,
                                  optimization_level=3, seed_transpiler=42)
              pytket_fpo       -- e48.run_pytket_fpo (imported, not copied)
              pyzx_full_reduce -- e48.run_pyzx_full_reduce (imported, not copied)
counting    every engine output is projected into the frozen basis
            {h, x, rz, cx} with the SAME ``optimization_level=0`` rebase that
            defines the baseline in E99/E100 (pure basis translation, no
            re-optimization), then counted with the E99 exclusion set
            (barrier/snapshot/delay/measure/reset dropped).  Input count is the
            normalized gate count of the same circuit, so
            ``saving = input_gates - output_gates`` and
            ``saving_fraction = 1 - output/input``.
equivalence ``src.equivalence.certify_equivalence`` on (normalized, counted
            output).  Anything not ``verified_equivalent`` is labelled
            UNCERTIFIED, kept in ``engine_rows.csv``, and excluded from the
            saving statistics (fail-closed; never guessed).
prediction  deterministic greedy closure over the whole circuit: enumerate
            ``iter_legal_actions``, take the action with the smallest
            ``cost_delta`` (ties broken by (rule_id, location, binding)),
            apply its post-state, repeat; at most 200 steps.  The gates thus
            removed are ``predicted_saving``.  It is the criterion's answer, not
            a search over engine outputs.
statistics  per engine over certified rows: n, MAE, RMSE, mean signed bias
            (predicted - measured), Spearman rho with its p-value.  No
            denominator is changed; uncertified rows are listed separately.
fail-closed an engine that cannot be imported, times out, or raises is recorded
            per row with its status and error text; no engine is ever stood in
            for by another.

Contract
    Read-only on ``data/``, ``release/``, ``docs/manuscript/`` and on the input
    package.  Only the dated output directory below is written.  No git action.

Outputs (``docs/review/science_boost/2026-12-01_w3_external/``)
    engine_rows.csv  one row per (circuit, engine): counts, saving, status,
                     equivalence verdict, prediction, error text
    scatter.csv      circuit, engine, predicted, measured (certified rows only)
    protocol.json    the preregistered protocol above, machine-readable
    summary.json     per-engine statistics, self-checks, excluded rows, inputs
    MANIFEST.json    sha256 + bytes of every other artifact (self not hashed)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import multiprocessing as mp
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _path in (ROOT, ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import numpy as np  # noqa: E402
from qiskit import qasm2, transpile  # noqa: E402
from scipy import stats as sstats  # noqa: E402

from e105_qasmbench_third_panel import barrier_free, load_circuit  # noqa: E402
from e48_external_falsifier import run_pytket_fpo, run_pyzx_full_reduce  # noqa: E402
from experiments.e45_development_grid.run import (  # noqa: E402
    NAM_BASIS,
    RULE_LIBRARY,
    normalize_circuit,
    state_from_circuit,
)
from src.equivalence import certify_equivalence  # noqa: E402
from src.optimisation.certified_landscape import iter_legal_actions  # noqa: E402

EXPERIMENT_ID = "E112_THREE_ENGINE_QASMBENCH_2026_12_01"
PANEL = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"
INSTANCES = PANEL / "instances"
PANEL_MANIFEST = PANEL / "MANIFEST.json"
PANEL_CENSUS = PANEL / "census_circuit.csv"
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w3_external"

RULE_SCOPE = "e44_core_v1"
SEED = 42
TARGET_N = 20
GREEDY_MAX_STEPS = 200
GREEDY_TIME_BUDGET_S = 60.0
PER_CALL_TIMEOUT_S = {"qiskit_l3": 240.0, "pyzx_full_reduce": 240.0, "pytket_fpo": 360.0}
ENGINE_ORDER = ("qiskit_l3", "pyzx_full_reduce", "pytket_fpo")  # riskiest last
COUNT_EXCLUDED = frozenset({"barrier", "snapshot", "delay", "measure", "reset"})
REBASE_KWARGS = {
    "basis_gates": NAM_BASIS,
    "optimization_level": 0,
    "layout_method": "trivial",
    "routing_method": "basic",
    "seed_transpiler": SEED,
}


def run_qiskit_l3(circuit: Any) -> Any:
    """Qiskit transpiler, optimization_level=3, into the frozen basis."""

    return transpile(
        circuit,
        basis_gates=NAM_BASIS,
        optimization_level=3,
        layout_method="trivial",
        routing_method="basic",
        seed_transpiler=SEED,
    )


ENGINE_RUNNERS = {
    "qiskit_l3": run_qiskit_l3,
    "pytket_fpo": run_pytket_fpo,
    "pyzx_full_reduce": run_pyzx_full_reduce,
}

ENGINE_CONFIGS = {
    "qiskit_l3": {
        "impl": "local run_qiskit_l3 (qiskit.transpile)",
        "config": "basis_gates={h,x,rz,cx}, optimization_level=3, layout_method=trivial, "
                  "routing_method=basic, seed_transpiler=42",
        "package": "qiskit",
    },
    "pytket_fpo": {
        "impl": "scripts/e48_external_falsifier.py run_pytket_fpo (imported, not copied)",
        "config": "qiskit_to_tk -> FullPeepholeOptimise(target_2qb_gate=CX, allow_swaps=True) "
                  "-> tk_to_qiskit(replace_implicit_swaps=True)",
        "package": "pytket",
    },
    "pyzx_full_reduce": {
        "impl": "scripts/e48_external_falsifier.py run_pyzx_full_reduce (imported, not copied)",
        "config": "from_qasm -> to_graph -> full_reduce(quiet=True) -> extract_circuit "
                  "-> to_basic_gates -> gate remap",
        "package": "pyzx",
    },
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def count_gates(circuit: Any) -> dict[str, Any]:
    """E99 counting convention: gates only, pseudo-instructions excluded."""

    counts: dict[str, int] = {}
    for instruction in circuit.data:
        name = instruction.operation.name
        if name in COUNT_EXCLUDED:
            continue
        counts[name] = counts.get(name, 0) + 1
    return {
        "total": int(sum(counts.values())),
        "other": {name: n for name, n in counts.items() if name not in NAM_BASIS},
    }


# ---------------------------------------------------------------------------
# engine worker (spawn-safe: the whole path is rebuilt inside the child)
# ---------------------------------------------------------------------------
def _engine_worker(engine: str, qasm_text: str) -> str:
    """Run one engine and return the frozen-basis rebased output as QASM2."""

    import e112_three_engine_qasmbench as self_module

    circuit = qasm2.loads(qasm_text)
    output = self_module.ENGINE_RUNNERS[engine](circuit)
    rebased = transpile(output, **self_module.REBASE_KWARGS)
    return qasm2.dumps(rebased)


# ---------------------------------------------------------------------------
# roster
# ---------------------------------------------------------------------------
def load_roster() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The 24 E105-PASS instances, alphabetically; first 20 are used."""

    manifest = json.loads(PANEL_MANIFEST.read_text(encoding="utf-8"))
    pinned = manifest["instances"]
    passed: list[str] = []
    with PANEL_CENSUS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["status"] == "PASS":
                passed.append(row["circuit"])
    passed.sort()
    used = passed[:TARGET_N]
    unused = passed[TARGET_N:]

    records: list[dict[str, Any]] = []
    for name in used:
        path = INSTANCES / f"{name}.qasm"
        actual = sha256_file(path)
        expected = pinned.get(path.name, "")
        circuit, parse_error = load_circuit(path)
        record: dict[str, Any] = {
            "circuit": name,
            "file": path.name,
            "sha256": actual,
            "sha256_match": bool(expected) and expected == actual,
            "variant": "as_downloaded",
            "input_valid": False,
            "input_note": "",
            "normalized": None,
            "input_gates": None,
        }
        if circuit is None:
            record["input_note"] = parse_error or "PARSE_FAIL"
        else:
            normalized, meta = normalize_circuit(circuit)
            if normalized is None and "barrier" in str(meta.get("reason", "")):
                normalized, meta = normalize_circuit(barrier_free(circuit))
                record["variant"] = "barrier_stripped"
            if normalized is None:
                record["input_note"] = str(meta.get("reason", "NORMALIZE_FAIL"))
            else:
                counts = count_gates(normalized)
                record.update({
                    "normalized": normalized,
                    "input_gates": counts["total"],
                    "input_other_gates": counts["other"],
                    "input_valid": record["sha256_match"],
                    "input_note": "" if record["sha256_match"] else "sha256_mismatch_vs_panel_manifest",
                })
        records.append(record)
    roster_meta = {
        "census_pass_count": len(passed),
        "used_count": len(used),
        "used": used,
        "unused_after_first_20": unused,
        "census_total_rows": sum(1 for _ in csv.DictReader(PANEL_CENSUS.open(encoding="utf-8", newline=""))),
    }
    return records, roster_meta


# ---------------------------------------------------------------------------
# prediction: deterministic greedy closure
# ---------------------------------------------------------------------------
def greedy_prediction(state: Any) -> dict[str, Any]:
    """Preregistered deterministic greedy closure.

    ``iter_legal_actions`` enforces its deadline by raising the library's private
    resource-limit exception, so a circuit that cannot finish inside
    ``GREEDY_TIME_BUDGET_S`` yields ``PARTIAL_DEADLINE`` and is excluded from the
    statistics rather than being reported as a prediction.
    """

    current = state
    steps_used = 0
    timed_out = False
    deadline = time.perf_counter() + GREEDY_TIME_BUDGET_S
    if time.perf_counter() > deadline:
        timed_out = True
    while steps_used < GREEDY_MAX_STEPS and not timed_out:
        best = None
        best_key = None
        try:
            for action in iter_legal_actions(current, RULE_LIBRARY, RULE_SCOPE, deadline=deadline):
                if action.cost_delta >= 0:
                    continue
                key = (action.cost_delta, action.rule_id, action.location, action.binding)
                if best_key is None or key < best_key:
                    best, best_key = action, key
        except Exception as exc:  # noqa: BLE001
            if "ResourceLimit" not in type(exc).__name__:
                raise
            timed_out = True
            break
        if best is None:
            timed_out = time.perf_counter() > deadline
            break
        current = best.post_state
        steps_used += 1
    return {
        "predicted_saving": int(state.cost - current.cost),
        "predicted_gates_after": int(current.cost),
        "greedy_steps": steps_used,
        "status": "PARTIAL_DEADLINE" if timed_out else "OK",
    }


# ---------------------------------------------------------------------------
# one engine round
# ---------------------------------------------------------------------------
def run_engine_round(
    engine: str,
    records: list[dict[str, Any]],
    started: float,
    deadline_seconds: float,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    rows: list[dict[str, Any]] = []
    scope_reduction: dict[str, Any] | None = None
    context = mp.get_context("spawn")
    pool = context.Pool(1)
    try:
        for index, record in enumerate(records):
            row: dict[str, Any] = {
                "circuit": record["circuit"],
                "engine": engine,
                "n_qubits": record["normalized"].num_qubits,
                "input_gates": record["input_gates"],
                "variant": record["variant"],
                "status": "OK",
                "error": "",
                "output_gates": "",
                "saving_gates": "",
                "saving_fraction": "",
                "equivalence_status": "",
                "equivalence_method": "",
                "predicted_saving": record["prediction"]["predicted_saving"],
                "prediction_status": record["prediction"]["status"],
                "greedy_steps": record["prediction"]["greedy_steps"],
            }
            if not record["input_valid"]:
                row.update({"status": "INPUT_INVALID", "error": record["input_note"]})
                rows.append(row)
                continue
            remaining = deadline_seconds - (time.perf_counter() - started)
            if remaining <= 60.0:
                scope_reduction = {
                    "engine": engine,
                    "reason": "deadline_exceeded_before_round_completed",
                    "completed": len(rows),
                    "missing": [r["circuit"] for r in records[index:]],
                }
                break
            timeout = min(PER_CALL_TIMEOUT_S[engine], max(30.0, remaining - 60.0))
            qasm_text = qasm2.dumps(record["normalized"])
            future = pool.apply_async(_engine_worker, (engine, qasm_text))
            try:
                out_text = future.get(timeout=timeout)
            except mp.TimeoutError:
                pool.terminate()
                pool.join()
                pool = context.Pool(1)
                row.update({"status": "TIMEOUT", "error": f"exceeded_{round(timeout, 1)}s"})
                rows.append(row)
                continue
            except Exception as exc:  # noqa: BLE001 -- pickled back from the worker
                row.update({"status": "ENGINE_ERROR",
                            "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                rows.append(row)
                continue

            output = qasm2.loads(out_text)
            counts = count_gates(output)
            output_gates = counts["total"]
            saving = int(record["input_gates"] - output_gates)
            row.update({
                "output_gates": output_gates,
                "saving_gates": saving,
                "saving_fraction": round(1.0 - output_gates / record["input_gates"], 6),
                "output_other_gates": json.dumps(counts["other"], sort_keys=True) if counts["other"] else "",
            })
            certificate = certify_equivalence(record["normalized"], output)
            status_value = str(getattr(certificate.status, "value", certificate.status))
            row["equivalence_status"] = status_value
            row["equivalence_method"] = str(getattr(certificate.method, "value", certificate.method))
            if status_value != "verified_equivalent":
                row["status"] = "UNCERTIFIED"
                row["error"] = f"certify_equivalence:{status_value}"
            elif counts["other"]:
                row["status"] = "OUTSIDE_FROZEN_BASIS"
                row["error"] = f"other_gates:{sorted(counts['other'])}"
            rows.append(row)
    finally:
        pool.terminate()
        pool.join()
    return rows, scope_reduction


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------
def engine_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    usable = [
        row for row in rows
        if row["status"] == "OK" and row["prediction_status"] == "OK"
        and row["saving_gates"] != "" and row["predicted_saving"] != ""
    ]
    predicted = np.array([float(row["predicted_saving"]) for row in usable], dtype=float)
    measured = np.array([float(row["saving_gates"]) for row in usable], dtype=float)
    stats: dict[str, Any] = {
        "n": int(len(usable)),
        "rows_total": len(rows),
        "rows_uncertified": sum(1 for row in rows if row["status"] == "UNCERTIFIED"),
        "rows_failed": sum(1 for row in rows if row["status"] not in ("OK", "UNCERTIFIED")),
        "equivalence_rate": round(
            sum(1 for row in rows if row["equivalence_status"] == "verified_equivalent") / len(rows), 6
        ) if rows else None,
        "mean_predicted_saving": round(float(predicted.mean()), 6) if len(predicted) else None,
        "mean_measured_saving": round(float(measured.mean()), 6) if len(measured) else None,
        "mae": None, "rmse": None, "mean_bias_pred_minus_measured": None,
        "spearman_rho": None, "spearman_p": None,
    }
    if not len(usable):
        return stats
    delta = predicted - measured
    stats["mae"] = round(float(np.abs(delta).mean()), 6)
    stats["rmse"] = round(float(np.sqrt((delta ** 2).mean())), 6)
    stats["mean_bias_pred_minus_measured"] = round(float(delta.mean()), 6)
    if len(usable) >= 3 and predicted.std() > 0 and measured.std() > 0:
        rho, p_value = sstats.spearmanr(predicted, measured)
        stats["spearman_rho"] = round(float(rho), 6)
        stats["spearman_p"] = round(float(p_value), 6)
    else:
        stats["spearman_note"] = "undefined: n<3 or zero variance in predicted/measured"
    return stats


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--deadline-seconds", type=float, default=1140.0)
    args = parser.parse_args()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    records, roster_meta = load_roster()
    print(f"[E112] roster {len(records)} of {roster_meta['census_pass_count']} PASS "
          f"(unused {roster_meta['unused_after_first_20']})", flush=True)

    # ---- prediction (criterion, no engine involved) ------------------------
    for record in records:
        if record["input_valid"] and record["normalized"] is not None:
            record["prediction"] = greedy_prediction(state_from_circuit(record["normalized"]))
        else:
            record["prediction"] = {"predicted_saving": "", "status": "INPUT_INVALID",
                                    "greedy_steps": 0}
    print(f"[E112] prediction done in {round(time.perf_counter() - started, 1)}s", flush=True)

    # ---- engine availability ------------------------------------------------
    unavailable: dict[str, str] = {}
    for engine in ENGINE_ORDER:
        module = ENGINE_CONFIGS[engine]["package"]
        try:
            importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001
            unavailable[engine] = f"IMPORT_FAILED:{type(exc).__name__}: {str(exc)[:160]}"

    # ---- engine rounds ------------------------------------------------------
    all_rows: list[dict[str, Any]] = []
    scope_reductions: dict[str, Any] = {}
    for engine in ENGINE_ORDER:
        if engine in unavailable:
            for record in records:
                all_rows.append({
                    "circuit": record["circuit"], "engine": engine,
                    "n_qubits": record["normalized"].num_qubits if record["normalized"] else "",
                    "input_gates": record["input_gates"] or "", "variant": record["variant"],
                    "status": "ENGINE_UNAVAILABLE", "error": unavailable[engine],
                    "predicted_saving": record["prediction"]["predicted_saving"],
                    "prediction_status": record["prediction"]["status"],
                    "greedy_steps": record["prediction"]["greedy_steps"],
                })
            print(f"[E112] {engine}: UNAVAILABLE ({unavailable[engine]})", flush=True)
            continue
        round_records = [r for r in records if r["input_valid"]]
        rows, scope = run_engine_round(engine, round_records, started, args.deadline_seconds)
        for invalid in (r for r in records if not r["input_valid"]):
            rows.append({
                "circuit": invalid["circuit"], "engine": engine, "n_qubits": "",
                "input_gates": "", "variant": invalid["variant"], "status": "INPUT_INVALID",
                "error": invalid["input_note"],
                "predicted_saving": invalid["prediction"]["predicted_saving"],
                "prediction_status": invalid["prediction"]["status"],
                "greedy_steps": invalid["prediction"]["greedy_steps"],
            })
        rows.sort(key=lambda row: row["circuit"])
        all_rows.extend(rows)
        if scope is not None:
            scope_reductions[engine] = scope
        certified = sum(1 for row in rows if row["status"] == "OK")
        print(f"[E112] {engine}: rows={len(rows)} certified={certified} "
              f"elapsed={round(time.perf_counter() - started, 1)}s", flush=True)

    # ---- statistics ---------------------------------------------------------
    stats_by_engine: dict[str, Any] = {}
    for engine in ENGINE_ORDER:
        engine_rows = [row for row in all_rows if row["engine"] == engine]
        stats_by_engine[engine] = engine_stats(engine_rows)

    # ---- artifacts: CSV -----------------------------------------------------
    row_fields = [
        "circuit", "engine", "n_qubits", "input_gates", "variant", "status", "error",
        "output_gates", "saving_gates", "saving_fraction", "output_other_gates",
        "equivalence_status", "equivalence_method",
        "predicted_saving", "prediction_status", "greedy_steps",
    ]
    write_csv(out_dir / "engine_rows.csv", all_rows, row_fields)

    scatter_rows = [
        {"circuit": row["circuit"], "engine": row["engine"],
         "predicted": row["predicted_saving"], "measured": row["saving_gates"]}
        for row in all_rows
        if row["status"] == "OK" and row["prediction_status"] == "OK"
    ]
    write_csv(out_dir / "scatter.csv", scatter_rows,
              ["circuit", "engine", "predicted", "measured"])

    # ---- protocol -----------------------------------------------------------
    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "question": "Does the criterion's no-search greedy prediction of gates saved agree "
                    "with the saving measured by three independent engines on the same inputs?",
        "preregistered": True,
        "registered_before_run": True,
        "roster": {
            "source": "docs/review/science_boost/2026-11-30_qasmbench_third_panel (E105 third panel)",
            "selection": "every instance whose E105 census status is PASS, sorted alphabetically, "
                         f"first {TARGET_N} taken",
            "census_pass_count": roster_meta["census_pass_count"],
            "used": roster_meta["used"],
            "unused_after_first_20": roster_meta["unused_after_first_20"],
            "load_policy": "read-only; e105 load_circuit + D14 barrier-strip fallback reused by import; "
                           "no download",
        },
        "engines": ENGINE_CONFIGS,
        "engine_order_execution": list(ENGINE_ORDER),
        "counting": {
            "input_gates": "normalized gate count of the input circuit (E45 NAM_BASIS {h,x,rz,cx}, "
                           "optimization_level=0 basis translation, layout trivial, routing basic)",
            "output_projection": "every engine output rebased into {h,x,rz,cx} with optimization_level=0 "
                                 "(same operator that defines the baseline in E99/E100), then counted",
            "excluded_pseudo_instructions": sorted(COUNT_EXCLUDED),
            "saving_gates": "input_gates - output_gates",
            "saving_fraction": "1 - output_gates / input_gates",
            "note": "the L0 rebase is part of the audited convention and applies identically to all "
                    "three engines; rows whose output leaves the frozen basis are OUTSIDE_FROZEN_BASIS",
        },
        "equivalence": {
            "certifier": "src.equivalence.certify_equivalence (exact numerical unitary, phase-agnostic, "
                         "default threshold 0.99, exact path <= 12 qubits)",
            "compare": "normalized input circuit vs the counted (rebased) engine output",
            "accept": "status == verified_equivalent",
            "on_reject": "row kept in engine_rows.csv as UNCERTIFIED and excluded from all saving "
                         "statistics (fail-closed)",
        },
        "prediction": {
            "rule": "deterministic greedy closure over the whole circuit",
            "step": "enumerate iter_legal_actions(state, RULE_LIBRARY, e44_core_v1); take the action "
                    "with the smallest cost_delta; ties by (rule_id, location, binding); apply its "
                    "post_state",
            "stopping": f"no action with cost_delta < 0, or {GREEDY_MAX_STEPS} steps, or "
                        f"{GREEDY_TIME_BUDGET_S:.0f}s wall clock",
            "output": "predicted_saving = input gate count - greedy final gate count",
            "budgeted_failure": f"a circuit whose closure cannot finish inside "
                                f"{GREEDY_TIME_BUDGET_S:.0f}s is recorded PARTIAL_DEADLINE (the partial "
                                "saving is kept in engine_rows.csv for inspection but is not a "
                                "prediction and is excluded from every statistic)",
            "not_a_search": "no engine output is consulted; the criterion runs on the input alone",
        },
        "statistics": {
            "unit": "(circuit, engine)",
            "included": "status == OK and prediction_status == OK",
            "metrics": ["n", "MAE", "RMSE", "mean_bias_pred_minus_measured", "spearman_rho",
                        "spearman_p", "equivalence_rate"],
            "definitions": {
                "MAE": "mean(|predicted - measured|) in gates",
                "RMSE": "sqrt(mean((predicted - measured)^2)) in gates",
                "spearman": "scipy.stats.spearmanr(predicted, measured); undefined (null) if n<3 or "
                            "either side has zero variance",
            },
            "uncertified_handling": "listed per row and counted in engine_rows.csv and summary.json; "
                                    "never removed from the row set, never replaced",
            "denominator": "n per engine = certified rows with a usable prediction; no imputation",
        },
        "fail_closed": "an engine that fails to import, times out, or raises is recorded per row "
                       "(ENGINE_UNAVAILABLE / TIMEOUT / ENGINE_ERROR) with the error text; no engine "
                       "is substituted by another",
        "versions_expected": {"qiskit": "2.4.1", "pytket": "2.18.0", "pyzx": "0.10.5"},
    }
    write_json(out_dir / "protocol.json", protocol)

    # ---- self-checks --------------------------------------------------------
    engines_present = sorted({row["engine"] for row in all_rows})
    per_engine_counts = {engine: sum(1 for row in all_rows if row["engine"] == engine)
                         for engine in ENGINE_ORDER}
    usable_engines = [engine for engine in ENGINE_ORDER
                      if stats_by_engine[engine]["n"] and stats_by_engine[engine]["n"] > 0]
    checks = {
        "engines_at_least_3": len(engines_present) >= 3 and not unavailable,
        "circuits_at_least_20": len(records) >= TARGET_N,
        "per_engine_row_counts_complete": all(count == len(records)
                                              for count in per_engine_counts.values()),
        "no_scope_reduction": not scope_reductions,
        "every_row_has_status_and_equivalence_field": all(
            row["status"] in {"OK", "UNCERTIFIED", "TIMEOUT", "ENGINE_ERROR",
                              "ENGINE_UNAVAILABLE", "INPUT_INVALID", "OUTSIDE_FROZEN_BASIS"}
            for row in all_rows
        ),
        "instance_sha256_match_panel_manifest": all(record["sha256_match"] for record in records),
        "predictions_computed_or_explicitly_partial": all(
            record["input_valid"]
            and record["prediction"]["status"] in {"OK", "PARTIAL_DEADLINE"}
            for record in records
        ),
        "outputs_inside_frozen_basis": all(
            not row.get("output_other_gates") for row in all_rows if row["status"] == "OK"
        ),
        "usable_engines_have_rows": len(usable_engines) == len(ENGINE_ORDER),
    }
    checks["all"] = all(checks.values())

    versions: dict[str, str] = {"python": sys.version.split()[0]}
    for package in ("qiskit", "pytket", "pytket-qiskit", "pyzx", "numpy", "scipy"):
        try:
            versions[package] = importlib.metadata.version(package)
        except Exception:  # noqa: BLE001
            versions[package] = "unknown"

    excluded_rows = [
        {"circuit": row["circuit"], "engine": row["engine"], "status": row["status"],
         "equivalence_status": row.get("equivalence_status", ""), "error": row.get("error", "")}
        for row in all_rows
        if row["status"] != "OK" or row.get("prediction_status") != "OK"
    ]

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "purpose": "carry-over CO-4: prediction-vs-measured comparison of >=3 engines on >=20 "
                   "QASMBench circuits (admission table item 4)",
        "protocol_file": "protocol.json",
        "inputs": {
            "panel": "docs/review/science_boost/2026-11-30_qasmbench_third_panel",
            "panel_manifest_sha256": sha256_file(PANEL_MANIFEST),
            "census_sha256": sha256_file(PANEL_CENSUS),
            "per_instance": [
                {"circuit": record["circuit"], "file": record["file"],
                 "sha256": record["sha256"], "sha256_match": record["sha256_match"],
                 "input_gates": record["input_gates"], "variant": record["variant"],
                 "input_note": record["input_note"]}
                for record in records
            ],
        },
        "roster": roster_meta,
        "engines": {
            "available": [engine for engine in ENGINE_ORDER if engine not in unavailable],
            "unavailable": unavailable,
            "configs": ENGINE_CONFIGS,
        },
        "statistics": stats_by_engine,
        "predictions": [
            {"circuit": record["circuit"],
             "input_gates": record["input_gates"],
             "predicted_saving": record["prediction"]["predicted_saving"],
             "predicted_gates_after": record["prediction"].get("predicted_gates_after"),
             "greedy_steps": record["prediction"]["greedy_steps"],
             "prediction_status": record["prediction"]["status"]}
            for record in records
        ],
        "prediction_coverage": {
            "circuits": len(records),
            "status_ok": sum(1 for record in records if record["prediction"]["status"] == "OK"),
            "partial_deadline": [
                record["circuit"] for record in records
                if record["prediction"]["status"] == "PARTIAL_DEADLINE"
            ],
            "budget_seconds_per_circuit": GREEDY_TIME_BUDGET_S,
            "max_steps": GREEDY_MAX_STEPS,
        },
        "excluded_rows": excluded_rows,
        "scope_reduction": scope_reductions if scope_reductions else None,
        "self_checks": checks,
        "self_checks_passed": sum(1 for value in checks.values() if value),
        "self_checks_total": len(checks),
        "versions": versions,
        "contract": {
            "writes": [str(out_dir.relative_to(ROOT)).replace("\\", "/")
                       if out_dir.is_relative_to(ROOT) else str(out_dir)],
            "reads": {
                "instances": "docs/review/science_boost/2026-11-30_qasmbench_third_panel/instances/*.qasm",
                "panel_manifest": "docs/review/science_boost/2026-11-30_qasmbench_third_panel/MANIFEST.json",
                "panel_census": "docs/review/science_boost/2026-11-30_qasmbench_third_panel/census_circuit.csv",
                "adapters": ["scripts/e48_external_falsifier.py", "scripts/e105_qasmbench_third_panel.py"],
                "rule_library": str(RULE_LIBRARY.relative_to(ROOT)).replace("\\", "/")
                if Path(RULE_LIBRARY).is_relative_to(ROOT) else str(RULE_LIBRARY),
            },
            "read_only_scope": ["data/", "release/", "docs/manuscript/", "the input panel package"],
            "no_git_actions": True,
        },
        "interpretation_notes": [
            "Prediction and measurement are both gate counts, but not the same optimizers: the "
            "criterion is the project's rewrite closure, the measurement is an external engine's "
            "output after projection into the frozen basis.  A positive bias means the criterion "
            "promises more saving than the engine delivers.",
            "The L0 reprojection can inflate an external engine's count (it expands general "
            "single-qubit gates); this is the same convention applied to all engines and to the "
            "baseline in E99/E100, and it is stated rather than corrected.",
            "MAE/RMSE are in absolute gates; saving_fraction in engine_rows.csv gives the relative "
            "view.  Spearman is null when the prediction has zero variance.",
        ],
    }
    write_json(out_dir / "summary.json", summary)

    artifacts = {
        path.relative_to(out_dir).as_posix(): {"sha256": sha256_file(path),
                                               "bytes": path.stat().st_size}
        for path in sorted(out_dir.rglob("*"))
        if path.is_file() and path.name != "MANIFEST.json"
    }
    write_json(out_dir / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "artifacts": artifacts,
    })

    failed = [key for key, value in checks.items() if not value]
    print(json.dumps({
        "engines": engines_present,
        "circuits": len(records),
        "per_engine": {engine: {"n": stats_by_engine[engine]["n"],
                                "mae": stats_by_engine[engine]["mae"],
                                "equivalence_rate": stats_by_engine[engine]["equivalence_rate"]}
                       for engine in ENGINE_ORDER},
        "checks_failed": failed,
        "elapsed_s": round(time.perf_counter() - started, 1),
        "out_dir": str(out_dir),
    }, indent=1, ensure_ascii=False), flush=True)
    for key in failed:
        print(f"[E112] FAILED CHECK: {key}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
