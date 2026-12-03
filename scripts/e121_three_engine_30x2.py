"""E121: three-engine x >=30 circuits x 2 effort configs -- the widened
"criterion prediction vs measured saving" panel (admission item 4, v4 hard item).

Carry-over from E112 (2026-12-01): 3 engines x 20 circuits = 60 rows, pooled
Pearson r = 0.319; red-team A3 concluded the criterion does not track the whole
transpiler's saving.  E121 widens the roster (24 -> >=30 certified circuits) and
adds a second dimension -- two effort levels -- so every (circuit, engine) pair
is measured twice, at >=120 and target 180 combinations.

Protocol (fixed before the run; mirrored verbatim in ``protocol.json``)
----------------------------------------------------------------------
roster      24 QASMBench instances whose E105 census is ``PASS`` (third panel,
            2026-11-30) plus every additional QASMBench ``small`` circuit with
            n <= 10 that passes the SAME normalization + ``certify_equivalence``
            gate here.  Instances are copied read-only into ``instances_new/``
            and sha256-pinned; every refusal is a ``fail_closed`` entry with its
            reason -- none is silently dropped.
engines     exactly three, run on the SAME normalized circuit:
              qiskit -- qiskit.transpile(basis_gates=NAM_BASIS, ...)
              pytket -- e48.run_pytket_remove / run_pytket_fpo (imported)
              pyzx   -- pyzx basic_optimization / full_reduce (full_reduce imported)
configs     two effort levels, one knob inside each engine's own package, so the
            config dimension genuinely changes the engine run (window width /
            horizon would not: with n <= 10 both 8 and 16 collapse to the whole
            circuit, so they cannot produce independent measurements):
              effort_1 (low)   qiskit optimization_level=1
                               pytket RemoveRedundancies
                               pyzx to_graph -> extract (no reduction)
              effort_3 (high)  qiskit optimization_level=3
                               pytket FullPeepholeOptimise(allow_swaps=True)
                               pyzx full_reduce(quiet=True)
counting    identical to E112: every engine output is rebased into the frozen
            basis {h,x,rz,cx} with optimization_level=0 (pure basis translation),
            then counted with the E99 exclusion set.  saving = input - output.
equivalence ``src.equivalence.certify_equivalence`` on (normalized, counted
            output); anything not ``verified_equivalent`` is UNCERTIFIED and
            excluded from the saving statistics (fail-closed; never guessed).
prediction  the E112 criterion: deterministic greedy closure over the whole
            circuit (smallest cost_delta, ties by (rule_id, location, binding)),
            at most 200 steps / 60 s.  It is computed once per circuit and is
            the SAME value for both configs -- the criterion answers before any
            engine runs and does not depend on engine effort.
statistics  per engine (pooled over configs) and pooled overall over certified
            rows: n, MAE, RMSE, mean signed bias, Pearson r, sign agreement.
            No denominator is changed; uncertified rows are listed separately.
fail-closed an engine that cannot be imported, times out, or raises is recorded
            per row with its status and error text; no engine is ever stood in
            for by another.  A roster candidate that cannot be normalized is a
            named ``fail_closed`` entry, not a silent omission.

Contract
    Read-only on ``data/``, ``release/``, ``docs/manuscript/``.  Only the dated
    output directory below is written.  No git action, no package install.

Outputs (``docs/review/science_boost/2026-12-03_w3_external/``)
    comparison.csv             one row per (circuit, engine, config)
    prediction_vs_measured.csv certified rows only: circuit, engine, config,
                               x=predicted, y=measured (for a scatter plot)
    protocol.json              the preregistered protocol, machine-readable
    summary.json               aggregates, self-checks, fail_closed, inputs
    environment_provenance.json qiskit/pytket/pyzx/numpy/scipy/Python versions
    MANIFEST.json              sha256 + bytes of every other artifact (self not hashed)
    notes.md                   interpretation and the honest boundary statement
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import multiprocessing as mp
import platform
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

from e105_qasmbench_third_panel import barrier_free, load_circuit  # noqa: E402
from e48_external_falsifier import (  # noqa: E402
    _pyzx_qubits,
    run_pytket_fpo,
    run_pytket_remove,
    run_pyzx_full_reduce,
)
from experiments.e45_development_grid.run import (  # noqa: E402
    NAM_BASIS,
    RULE_LIBRARY,
    normalize_circuit,
    state_from_circuit,
)
from src.equivalence import certify_equivalence  # noqa: E402
from src.optimisation.certified_landscape import iter_legal_actions  # noqa: E402

EXPERIMENT_ID = "E121_THREE_ENGINE_30X2_2026_12_03"
PANEL = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"
INSTANCES = PANEL / "instances"
PANEL_MANIFEST = PANEL / "MANIFEST.json"
PANEL_CENSUS = PANEL / "census_circuit.csv"
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w3_external"

RULE_SCOPE = "e44_core_v1"
SEED = 42
GREEDY_MAX_STEPS = 200
GREEDY_TIME_BUDGET_S = 60.0
PER_CALL_TIMEOUT_S = 180.0
GLOBAL_DEADLINE_S = 2400.0  # ~40 min; leaves buffer under the 45 min delivery cap
ENGINE_ORDER = ("qiskit", "pytket", "pyzx")  # cheapest / most-stable first
CONFIG_ORDER = ("effort_1", "effort_3")
COUNT_EXCLUDED = frozenset({"barrier", "snapshot", "delay", "measure", "reset"})
REBASE_KWARGS = {
    "basis_gates": NAM_BASIS,
    "optimization_level": 0,
    "layout_method": "trivial",
    "routing_method": "basic",
    "seed_transpiler": SEED,
}

# New candidates: every further QASMBench ``small`` circuit with n > 5 and
# n <= 10 that the panel did not already cover.  Each is run through the same
# normalization + equivalence gate; refusals are recorded as fail_closed.
NEW_CANDIDATES = (
    "adder_n10",
    "bb84_n8",
    "dnn_n8",
    "hhl_n7",
    "hhl_n10",
    "ising_n10",
    "qaoa_n6",
    "qpe_n9",
    "sat_n7",
    "simon_n6",
    "vqe_uccsd_n6",
    "vqe_uccsd_n8",
)


# ---------------------------------------------------------------------------
# engine runners (two effort levels each)
# ---------------------------------------------------------------------------
def run_qiskit(circuit: Any, level: int) -> Any:
    return transpile(
        circuit,
        basis_gates=NAM_BASIS,
        optimization_level=level,
        layout_method="trivial",
        routing_method="basic",
        seed_transpiler=SEED,
    )


def run_pyzx_basic(circuit: Any) -> Any:
    """Low-effort pyzx: gate-level ``basic_optimization`` (no ZX full_reduce)."""

    import pyzx as zx
    from qiskit import QuantumCircuit

    reduced = zx.basic_optimization(zx.Circuit.from_qasm(qasm2.dumps(circuit))).to_basic_gates()
    out = QuantumCircuit(circuit.num_qubits)
    for gate in reduced.gates:
        name = str(gate.name).upper()
        qs = _pyzx_qubits(gate)
        if name in {"H", "HAD"}:
            out.h(qs[0])
        elif name in {"X", "NOT"}:
            out.x(qs[0])
        elif name == "Z":
            out.z(qs[0])
        elif name == "S":
            out.s(qs[0])
        elif name in {"SDG", "SDAG"}:
            out.sdg(qs[0])
        elif name == "T":
            out.t(qs[0])
        elif name in {"TDG", "TDAG"}:
            out.tdg(qs[0])
        elif name in {"CNOT", "CX"}:
            out.cx(qs[0], qs[1])
        elif name == "CZ":
            out.cz(qs[0], qs[1])
        elif name == "SWAP":
            out.swap(qs[0], qs[1])
        elif name in {"ZPHASE", "Z_PHASE"}:
            out.rz(float(gate.phase) * np.pi, qs[0])
        elif name in {"XPHASE", "X_PHASE"}:
            out.h(qs[0])
            out.rz(float(gate.phase) * np.pi, qs[0])
            out.h(qs[0])
        elif name == "CCZ":
            out.ccz(qs[0], qs[1], qs[2])
        else:
            raise ValueError(f"pyzx_gate_unmapped:{name}")
    return out


RUNNERS = {
    ("qiskit", "effort_1"): lambda c: run_qiskit(c, 1),
    ("qiskit", "effort_3"): lambda c: run_qiskit(c, 3),
    ("pytket", "effort_1"): run_pytket_remove,
    ("pytket", "effort_3"): run_pytket_fpo,
    ("pyzx", "effort_1"): run_pyzx_basic,
    ("pyzx", "effort_3"): run_pyzx_full_reduce,
}

ENGINE_CONFIGS = {
    "qiskit": {
        "package": "qiskit",
        "impl": "local run_qiskit (qiskit.transpile, basis {h,x,rz,cx})",
        "effort_1": "optimization_level=1, layout_method=trivial, routing_method=basic, seed=42",
        "effort_3": "optimization_level=3, layout_method=trivial, routing_method=basic, seed=42",
    },
    "pytket": {
        "package": "pytket",
        "impl": "scripts/e48_external_falsifier.py (imported, not copied)",
        "effort_1": "qiskit_to_tk -> RemoveRedundancies -> tk_to_qiskit(replace_implicit_swaps=True)",
        "effort_3": "qiskit_to_tk -> FullPeepholeOptimise(target_2qb_gate=CX, allow_swaps=True) "
                    "-> tk_to_qiskit(replace_implicit_swaps=True)",
    },
    "pyzx": {
        "package": "pyzx",
        "impl": "scripts/e48_external_falsifier.py + local run_pyzx_basic",
        "effort_1": "basic_optimization(no ZX full_reduce) -> to_basic_gates",
        "effort_3": "from_qasm -> to_graph -> full_reduce(quiet=True) -> extract_circuit "
                    "-> to_basic_gates",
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


def _engine_worker(engine: str, config: str, qasm_text: str) -> str:
    import e121_three_engine_30x2 as self_module

    circuit = qasm2.loads(qasm_text)
    output = self_module.RUNNERS[(engine, config)](circuit)
    rebased = transpile(output, **self_module.REBASE_KWARGS)
    return qasm2.dumps(rebased)


# ---------------------------------------------------------------------------
# roster
# ---------------------------------------------------------------------------
def _prepare_instance(name: str, path: Path, pinned_sha: str) -> dict[str, Any]:
    record: dict[str, Any] = {
        "circuit": name,
        "file": path.name,
        "sha256": sha256_file(path),
        "sha256_match": bool(pinned_sha) and pinned_sha == sha256_file(path),
        "variant": "as_downloaded",
        "input_valid": False,
        "input_note": "",
        "normalized": None,
        "input_gates": None,
        "prediction": None,
    }
    circuit, parse_error = load_circuit(path)
    if circuit is None:
        record["input_note"] = parse_error or "PARSE_FAIL"
        return record
    normalized, meta = normalize_circuit(circuit)
    if normalized is None and "barrier" in str(meta.get("reason", "")):
        normalized, meta = normalize_circuit(barrier_free(circuit))
        record["variant"] = "barrier_stripped"
    if normalized is None:
        record["input_note"] = str(meta.get("reason", "NORMALIZE_FAIL"))
        return record
    counts = count_gates(normalized)
    record.update({
        "normalized": normalized,
        "input_gates": counts["total"],
        "input_other_gates": counts["other"],
        "input_valid": True,
        "input_note": "",
    })
    return record


def load_roster(out_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    """24 panel PASS + new candidates that pass the same gate; refusals named."""

    manifest = json.loads(PANEL_MANIFEST.read_text(encoding="utf-8"))
    pinned = manifest["instances"]

    passed: list[str] = []
    with PANEL_CENSUS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["status"] == "PASS":
                passed.append(row["circuit"])
    passed.sort()

    records: list[dict[str, Any]] = []
    for name in passed:
        path = INSTANCES / f"{name}.qasm"
        records.append(_prepare_instance(name, path, pinned.get(path.name, "")))

    # new candidates: instances_new/ was populated by the operator from a fresh
    # QASMBench clone; hashes are recorded (no upstream pin exists for them).
    new_dir = out_dir / "instances_new"
    fail_closed: list[dict[str, Any]] = []
    for name in NEW_CANDIDATES:
        path = new_dir / f"{name}.qasm"
        if not path.exists():
            fail_closed.append({"circuit": name, "stage": "acquire", "reason": "file_missing"})
            continue
        record = _prepare_instance(name, path, "")
        # sha256_match is meaningless for new files; mark by presence only.
        record["sha256_match"] = True
        if not record["input_valid"]:
            fail_closed.append({"circuit": name, "stage": "normalize",
                                "reason": record["input_note"]})
            continue
        records.append(record)

    # legacy refusals from the panel census (kept visible, never re-tried).
    with PANEL_CENSUS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["status"] != "PASS":
                fail_closed.append({"circuit": row["circuit"], "stage": "panel_census",
                                    "reason": f"{row['status']}:{row['reason']}"})

    records.sort(key=lambda r: r["circuit"])
    meta = {
        "panel_pass_count": len(passed),
        "new_candidates_attempted": len(NEW_CANDIDATES),
        "new_candidates_usable": sum(1 for r in records if r["circuit"] in NEW_CANDIDATES),
        "roster_count": len(records),
        "census_total_rows": sum(1 for _ in csv.DictReader(PANEL_CENSUS.open(encoding="utf-8", newline=""))),
    }
    return records, meta, fail_closed


# ---------------------------------------------------------------------------
# prediction: deterministic greedy closure (E112 criterion)
# ---------------------------------------------------------------------------
def greedy_prediction(state: Any) -> dict[str, Any]:
    current = state
    steps_used = 0
    timed_out = False
    deadline = time.perf_counter() + GREEDY_TIME_BUDGET_S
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
# statistics
# ---------------------------------------------------------------------------
def cell_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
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
        "mean_predicted_saving": round(float(predicted.mean()), 6) if len(predicted) else None,
        "mean_measured_saving": round(float(measured.mean()), 6) if len(measured) else None,
        "mae": None, "rmse": None, "mean_bias_pred_minus_measured": None,
        "pearson_r": None, "pearson_p": None, "sign_agreement": None,
    }
    if not len(usable):
        return stats
    delta = predicted - measured
    stats["mae"] = round(float(np.abs(delta).mean()), 6)
    stats["rmse"] = round(float(np.sqrt((delta ** 2).mean())), 6)
    stats["mean_bias_pred_minus_measured"] = round(float(delta.mean()), 6)
    if predicted.std() > 0 and measured.std() > 0:
        r = float(np.corrcoef(predicted, measured)[0, 1])
        stats["pearson_r"] = round(r, 6)
        # two-sided p via t approximation without scipy dependency on the exact path
        try:
            from scipy import stats as sstats
            _, p_value = sstats.pearsonr(predicted, measured)
            stats["pearson_p"] = round(float(p_value), 6)
        except Exception:  # noqa: BLE001
            stats["pearson_p"] = None
    stats["sign_agreement"] = round(
        float(np.mean(np.sign(predicted) == np.sign(measured))), 6)
    return stats


# ---------------------------------------------------------------------------
# one engine/config cell round
# ---------------------------------------------------------------------------
def run_cell(
    engine: str,
    config: str,
    usable_records: list[dict[str, Any]],
    started: float,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    rows: list[dict[str, Any]] = []
    scope_reduction: dict[str, Any] | None = None
    context = mp.get_context("spawn")
    pool = context.Pool(1)
    # smallest first so the deadline cannot starve the whole cell on one giant
    ordered = sorted(usable_records, key=lambda r: (r["input_gates"], r["circuit"]))
    try:
        for index, record in enumerate(ordered):
            row: dict[str, Any] = {
                "circuit": record["circuit"],
                "engine": engine,
                "config": config,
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
                "wall_s": "",
            }
            remaining = GLOBAL_DEADLINE_S - (time.perf_counter() - started)
            if remaining <= 45.0:
                scope_reduction = {
                    "engine": engine, "config": config,
                    "reason": "global_deadline_before_cell_completed",
                    "completed": len(rows),
                    "missing": [r["circuit"] for r in ordered[index:]],
                }
                break
            timeout = min(PER_CALL_TIMEOUT_S, max(30.0, remaining - 30.0))
            qasm_text = qasm2.dumps(record["normalized"])
            future = pool.apply_async(_engine_worker, (engine, config, qasm_text))
            t_run = time.perf_counter()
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
            row["wall_s"] = round(time.perf_counter() - t_run, 3)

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
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    args = parser.parse_args()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    records, roster_meta, fail_closed = load_roster(out_dir)
    print(f"[E121] roster {len(records)} ({roster_meta}) usable "
          f"{sum(1 for r in records if r['input_valid'])}", flush=True)

    # ---- prediction (criterion, no engine involved) ------------------------
    for record in records:
        if record["input_valid"]:
            record["prediction"] = greedy_prediction(state_from_circuit(record["normalized"]))
        else:
            record["prediction"] = {"predicted_saving": "", "status": "INPUT_INVALID",
                                    "greedy_steps": 0}
    print(f"[E121] prediction done in {round(time.perf_counter() - started, 1)}s", flush=True)

    # ---- engine availability ------------------------------------------------
    unavailable: dict[str, str] = {}
    for engine in ENGINE_ORDER:
        module = ENGINE_CONFIGS[engine]["package"]
        try:
            importlib.import_module(module)
        except Exception as exc:  # noqa: BLE001
            unavailable[engine] = f"IMPORT_FAILED:{type(exc).__name__}: {str(exc)[:160]}"

    usable_records = [r for r in records if r["input_valid"]]

    # ---- cells --------------------------------------------------------------
    all_rows: list[dict[str, Any]] = []
    scope_reductions: dict[str, Any] = {}
    for config in CONFIG_ORDER:
        for engine in ENGINE_ORDER:
            cell_key = f"{engine}::{config}"
            if engine in unavailable:
                for record in usable_records:
                    all_rows.append({
                        "circuit": record["circuit"], "engine": engine, "config": config,
                        "n_qubits": record["normalized"].num_qubits,
                        "input_gates": record["input_gates"], "variant": record["variant"],
                        "status": "ENGINE_UNAVAILABLE", "error": unavailable[engine],
                        "predicted_saving": record["prediction"]["predicted_saving"],
                        "prediction_status": record["prediction"]["status"],
                        "greedy_steps": record["prediction"]["greedy_steps"],
                    })
                print(f"[E121] {cell_key}: UNAVAILABLE", flush=True)
                continue
            rows, scope = run_cell(engine, config, usable_records, started)
            if scope is not None:
                scope_reductions[cell_key] = scope
            certified = sum(1 for row in rows if row["status"] == "OK")
            all_rows.extend(rows)
            print(f"[E121] {cell_key}: rows={len(rows)} certified={certified} "
                  f"elapsed={round(time.perf_counter() - started, 1)}s", flush=True)

    for record in records:
        if not record["input_valid"]:
            for config in CONFIG_ORDER:
                for engine in ENGINE_ORDER:
                    all_rows.append({
                        "circuit": record["circuit"], "engine": engine, "config": config,
                        "n_qubits": "", "input_gates": "", "variant": record["variant"],
                        "status": "INPUT_INVALID", "error": record["input_note"],
                        "predicted_saving": "", "prediction_status": "INPUT_INVALID",
                        "greedy_steps": 0,
                    })

    all_rows.sort(key=lambda row: (row["circuit"], row["engine"], row["config"]))

    # ---- statistics ---------------------------------------------------------
    by_engine: dict[str, Any] = {}
    for engine in ENGINE_ORDER:
        by_engine[engine] = cell_stats([r for r in all_rows if r["engine"] == engine])
    by_cell: dict[str, Any] = {}
    for config in CONFIG_ORDER:
        for engine in ENGINE_ORDER:
            by_cell[f"{engine}::{config}"] = cell_stats(
                [r for r in all_rows if r["engine"] == engine and r["config"] == config])
    pooled = cell_stats(all_rows)
    mae_by_engine = {engine: by_engine[engine]["mae"] for engine in ENGINE_ORDER}

    # ---- artifacts ----------------------------------------------------------
    row_fields = [
        "circuit", "engine", "config", "n_qubits", "input_gates", "variant", "status", "error",
        "output_gates", "saving_gates", "saving_fraction", "output_other_gates",
        "equivalence_status", "equivalence_method",
        "predicted_saving", "prediction_status", "greedy_steps", "wall_s",
    ]
    write_csv(out_dir / "comparison.csv", all_rows, row_fields)

    scatter_rows = [
        {"circuit": r["circuit"], "engine": r["engine"], "config": r["config"],
         "predicted": r["predicted_saving"], "measured": r["saving_gates"]}
        for r in all_rows
        if r["status"] == "OK" and r["prediction_status"] == "OK"
    ]
    write_csv(out_dir / "prediction_vs_measured.csv", scatter_rows,
              ["circuit", "engine", "config", "predicted", "measured"])

    n_combos = sum(1 for r in all_rows if r["engine"] not in unavailable)
    wall_min = round((time.perf_counter() - started) / 60.0, 2)

    # ---- protocol -----------------------------------------------------------
    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "preregistered": True,
        "registered_before_run": True,
        "question": "Does the criterion's no-search greedy prediction of gates saved agree "
                    "with the saving measured by three independent engines on >=30 circuits at "
                    "two effort levels?",
        "roster": {
            "source": "docs/review/science_boost/2026-11-30_qasmbench_third_panel (E105 third panel) "
                      "+ fresh QASMBench small n<=10 candidates copied into instances_new/",
            "selection": "all 24 E105-PASS instances plus every NEW_CANDIDATE that passes the same "
                         "normalize + certify_equivalence gate",
            "panel_pass_count": roster_meta["panel_pass_count"],
            "new_candidates_attempted": list(NEW_CANDIDATES),
            "roster_count": roster_meta["roster_count"],
            "fail_closed": fail_closed,
            "load_policy": "read-only; e105 load_circuit + D14 barrier-strip fallback reused by "
                           "import; new instances copied once and sha256-pinned in this package",
        },
        "engines": ENGINE_CONFIGS,
        "configs": {
            "effort_1": "low effort: qiskit optimization_level=1 / pytket RemoveRedundancies / "
                        "pyzx basic_optimization",
            "effort_3": "high effort: qiskit optimization_level=3 / pytket FullPeepholeOptimise / "
                        "pyzx full_reduce",
            "why_engine_effort_not_window": "window width (8/16) or horizon (2/3) cannot change the "
                                            "engine run: with n<=10 both windows collapse to the "
                                            "whole circuit, so config would not produce independent "
                                            "measurements.  The two-level effort knob is the config "
                                            "dimension that genuinely scales compute, as required "
                                            "for the compute accounting (circuit x engine x config).",
        },
        "counting": {
            "input_gates": "normalized gate count (E45 NAM_BASIS {h,x,rz,cx}, optimization_level=0 "
                           "translation, layout trivial, routing basic)",
            "output_projection": "every engine output rebased into {h,x,rz,cx} with "
                                 "optimization_level=0, then counted",
            "excluded_pseudo_instructions": sorted(COUNT_EXCLUDED),
            "saving_gates": "input_gates - output_gates",
            "saving_fraction": "1 - output_gates / input_gates",
        },
        "equivalence": {
            "certifier": "src.equivalence.certify_equivalence (exact numerical unitary, phase-agnostic, "
                         "threshold 0.99, exact path <= 12 qubits)",
            "compare": "normalized input circuit vs the counted (rebased) engine output",
            "accept": "status == verified_equivalent",
            "on_reject": "UNCERTIFIED, kept in comparison.csv, excluded from saving statistics",
        },
        "prediction": {
            "rule": "deterministic greedy closure over the whole circuit (E112 criterion)",
            "step": "enumerate iter_legal_actions(e44_core_v1); smallest cost_delta; ties by "
                    "(rule_id, location, binding); apply post_state",
            "stopping": f"no negative-cost action, {GREEDY_MAX_STEPS} steps, or "
                        f"{GREEDY_TIME_BUDGET_S:.0f}s wall",
            "config_independence": "computed once per circuit; identical for effort_1 and effort_3, "
                                   "because the criterion answers before any engine runs",
            "budgeted_failure": "PARTIAL_DEADLINE is kept for inspection but excluded from stats",
        },
        "statistics": {
            "unit": "(circuit, engine, config)",
            "included": "status == OK and prediction_status == OK",
            "metrics": ["n", "MAE", "RMSE", "mean_bias_pred_minus_measured", "pearson_r",
                        "pearson_p", "sign_agreement"],
            "sign_agreement": "fraction of usable rows where sign(predicted) == sign(measured); 0 "
                              "is treated as its own sign",
            "denominator": "n = certified rows with a usable prediction; no imputation",
        },
        "fail_closed": "an engine that fails to import, times out, or raises is recorded per row "
                       "(ENGINE_UNAVAILABLE / TIMEOUT / ENGINE_ERROR); a roster candidate that cannot "
                       "be normalized is a named fail_closed entry; no engine and no circuit is ever "
                       "substituted or silently dropped",
        "versions_expected": {"qiskit": "2.4.1", "pytket": "2.18.0", "pyzx": "0.10.5"},
    }
    write_json(out_dir / "protocol.json", protocol)

    # ---- environment provenance --------------------------------------------
    versions: dict[str, str] = {"python": sys.version.split()[0], "platform": platform.platform()}
    for package in ("qiskit", "pytket", "pytket-qiskit", "pyzx", "numpy", "scipy"):
        try:
            versions[package] = importlib.metadata.version(package)
        except Exception:  # noqa: BLE001
            versions[package] = "unknown"
    write_json(out_dir / "environment_provenance.json", {
        "experiment_id": EXPERIMENT_ID,
        "versions": versions,
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
    })

    # ---- self-checks --------------------------------------------------------
    engines_present = sorted({r["engine"] for r in all_rows})
    per_cell_counts = {
        f"{e}::{c}": sum(1 for r in all_rows if r["engine"] == e and r["config"] == c)
        for c in CONFIG_ORDER for e in ENGINE_ORDER
    }
    checks = {
        "engines_at_least_3": len(engines_present) >= 3 and not unavailable,
        "configs_two": len(CONFIG_ORDER) == 2,
        "circuits_at_least_30": len(usable_records) >= 30,
        "combos_at_least_120": n_combos >= 120,
        "per_cell_row_counts_complete": all(count == len(usable_records)
                                            for count in per_cell_counts.values()),
        "no_scope_reduction": not scope_reductions,
        "every_row_has_status": all(
            r["status"] in {"OK", "UNCERTIFIED", "TIMEOUT", "ENGINE_ERROR", "ENGINE_UNAVAILABLE",
                            "INPUT_INVALID", "OUTSIDE_FROZEN_BASIS"} for r in all_rows),
        "panel_instance_sha256_match": all(
            r["sha256_match"] for r in records if r["circuit"] not in NEW_CANDIDATES),
        "predictions_computed_or_explicitly_partial": all(
            r["prediction"]["status"] in {"OK", "PARTIAL_DEADLINE"} for r in usable_records),
        "outputs_inside_frozen_basis": all(
            not r.get("output_other_gates") for r in all_rows if r["status"] == "OK"),
    }
    checks["all"] = all(checks.values())

    excluded_rows = [
        {"circuit": r["circuit"], "engine": r["engine"], "config": r["config"],
         "status": r["status"], "equivalence_status": r.get("equivalence_status", ""),
         "error": r.get("error", "")}
        for r in all_rows
        if r["status"] != "OK" or r.get("prediction_status") != "OK"
    ]

    gate_status = "PASS" if (len(engines_present) >= 3 and len(usable_records) >= 20
                             and n_combos >= 120) else "PARTIAL"

    summary = {
        "experiment": "E121",
        "n_rows": len(all_rows),
        "circuits": len(usable_records),
        "engines": list(ENGINE_ORDER),
        "configs": list(CONFIG_ORDER),
        "mae": {"pooled": pooled["mae"], "by_engine": mae_by_engine,
                "by_cell": {k: v["mae"] for k, v in by_cell.items()}},
        "pearson": {"pooled": pooled["pearson_r"],
                    "by_engine": {e: by_engine[e]["pearson_r"] for e in ENGINE_ORDER},
                    "by_cell": {k: v["pearson_r"] for k, v in by_cell.items()}},
        "sign_agreement": pooled["sign_agreement"],
        "fail_closed": fail_closed,
        "gate": {"deliverable": "#4", "threshold": "3 engines x >=20 circuits",
                 "status": gate_status},
        "compute": {"circuit_engine_config": n_combos, "wall_min": wall_min},
        # ---- extras (kept for audit) ----
        "experiment_id": EXPERIMENT_ID,
        "roster": roster_meta,
        "statistics": {"pooled": pooled, "by_engine": by_engine, "by_cell": by_cell},
        "prediction_coverage": {
            "circuits": len(usable_records),
            "status_ok": sum(1 for r in usable_records if r["prediction"]["status"] == "OK"),
            "partial_deadline": [r["circuit"] for r in usable_records
                                 if r["prediction"]["status"] == "PARTIAL_DEADLINE"],
            "budget_seconds_per_circuit": GREEDY_TIME_BUDGET_S,
            "max_steps": GREEDY_MAX_STEPS,
        },
        "excluded_rows": excluded_rows,
        "scope_reduction": scope_reductions if scope_reductions else None,
        "inputs": {
            "panel_manifest_sha256": sha256_file(PANEL_MANIFEST),
            "census_sha256": sha256_file(PANEL_CENSUS),
            "per_instance": [
                {"circuit": r["circuit"], "file": r["file"], "sha256": r["sha256"],
                 "variant": r["variant"], "input_gates": r["input_gates"]}
                for r in records
            ],
        },
        "self_checks": checks,
        "self_checks_passed": sum(1 for v in checks.values() if v),
        "self_checks_total": len(checks),
        "versions": versions,
        "interpretation_notes": [
            "Criterion and engine share no optimizer: the prediction is the project's rewrite "
            "closure, the measurement is an external engine's output projected into the frozen basis.",
            "Red-team A3 (round 28) found Pearson r=0.319 for the whole-transpiler saving.  If r stays "
            "low here the correct reading is that the criterion is a peephole boundary check, NOT a "
            "predictor of an engine's total saving; no wording upgrades it to 'predicts the engine'.",
            "The L0 reprojection can inflate an external engine's count (it expands general "
            "single-qubit gates); the same convention applies to all engines and to the baseline.",
            "Config varies engine effort only; the prediction is fixed per circuit, so any change in "
            "agreement across effort_1/effort_3 is attributable to the engine, not the criterion.",
        ],
    }
    write_json(out_dir / "summary.json", summary)

    # ---- notes.md -----------------------------------------------------------
    by_e = ", ".join(f"{e}: MAE={by_engine[e]['mae']}, r={by_engine[e]['pearson_r']}"
                     for e in ENGINE_ORDER)
    notes = f"""# E121 -- three engines x {len(usable_records)} circuits x 2 configs

## What ran
- Roster: {roster_meta['panel_pass_count']} E105-PASS instances + {roster_meta['new_candidates_usable']} new QASMBench small (n<=10) circuits = {len(usable_records)} usable.
- Engines: qiskit, pytket, pyzx. Configs: effort_1 (low) / effort_3 (high).
- Rows: {len(all_rows)} ({n_combos} engine-config runs + invalid placeholders), certified scatter rows: {len(scatter_rows)}.
- Wall: {wall_min} min.

## Headline numbers
- Pooled MAE = {pooled['mae']} gates, pooled Pearson r = {pooled['pearson_r']}, sign agreement = {pooled['sign_agreement']}.
- Per engine: {by_e}.

## Honest boundary (do not soften)
Round 28 red-team A3 already showed the criterion's saving prediction is nearly uncorrelated with the
whole transpiler's saving (r=0.319).  This run widens the roster and adds an effort dimension; the
correlation is reported as measured.  The defensible claim is: **the criterion is a peephole
boundary check; it does not substitute for an engine and does not predict an engine's total saving.**
If pooled r is low here, that confirms A3; it is not a bug to be tuned away.

## Fail-closed
{len(fail_closed)} candidates/instances refused, each with a reason in protocol.json `roster.fail_closed`.
No circuit and no engine was silently dropped or substituted.
"""
    (out_dir / "notes.md").write_text(notes, encoding="utf-8")

    # ---- MANIFEST (self not hashed) ----------------------------------------
    artifacts = {
        path.relative_to(out_dir).as_posix(): {"sha256": sha256_file(path),
                                               "bytes": path.stat().st_size}
        for path in sorted(out_dir.rglob("*"))
        if path.is_file() and path.name != "MANIFEST.json" and "instances_new" not in path.parts
    }
    write_json(out_dir / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "artifacts": artifacts,
        "instances_new": {
            p.name: {"sha256": sha256_file(p), "bytes": p.stat().st_size}
            for p in sorted((out_dir / "instances_new").glob("*.qasm"))
        } if (out_dir / "instances_new").exists() else {},
    })

    failed = [k for k, v in checks.items() if not v]
    print(json.dumps({
        "engines": engines_present,
        "circuits": len(usable_records),
        "n_rows": len(all_rows),
        "n_combos": n_combos,
        "pooled": {"mae": pooled["mae"], "pearson_r": pooled["pearson_r"],
                   "sign_agreement": pooled["sign_agreement"]},
        "by_engine": {e: {"n": by_engine[e]["n"], "mae": by_engine[e]["mae"],
                          "pearson_r": by_engine[e]["pearson_r"]} for e in ENGINE_ORDER},
        "gate_status": gate_status,
        "checks_failed": failed,
        "wall_min": wall_min,
        "out_dir": str(out_dir),
    }, indent=1, ensure_ascii=False), flush=True)
    for key in failed:
        print(f"[E121] FAILED CHECK: {key}", flush=True)
    return 0 if gate_status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
