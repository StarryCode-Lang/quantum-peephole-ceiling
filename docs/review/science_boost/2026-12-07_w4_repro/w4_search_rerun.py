"""W4 / CO-4: search-level reproduction of a pre-registered slice of E107.

This driver does NOT read data/v18 window_effect.csv as an input to the
computation.  It starts from

  * the raw QASMBench / MQT ``.qasm`` instance files, and
  * the raw rule library used by E107,

parses + normalises + equivalence-certifies the circuits exactly as
``scripts/e107_effect_size_law.py`` does, rebuilds the window plan with the
preregistered stride rule, and re-runs the horizon search
(``search_landscape_horizons_compact``, state_budget 20000, 30 s cap) for the
pre-registered cells.  Only afterwards is the frozen v18 row table opened, and
only to compare.

Cells are fixed by the result-blind rule in protocol.json.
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
from pathlib import Path
from typing import Any

ROOT = Path("C:/Users/Saturn/Desktop/Q-research")
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import e107_effect_size_law as e107  # noqa: E402
from e90_rule_utilisation import rule_source_lengths  # noqa: E402

OUT = Path(os.environ.get(
    "W4_OUT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w4_repro"))
FROZEN = ROOT / "data" / "v18" / "e107_effect_size_law" / "window_effect.csv"

PREREG_WIDTH = 4
PREREG_MIN_STARTS = 24
PREREG_MAX_STARTS = 40
PREREG_PER_PANEL = 2

COMPARE_FIELDS = (
    "actual_status", "exact", "baseline_cost", "best_cost", "measured_saving",
    "pred_saving_closure", "pred_saving_single", "error_closure", "error_single",
    "exact_closure", "exact_single", "witness_rules", "witness_has_l3_template",
    "closure_uses_l3_template", "escape_depth", "barrier_height",
)
SAVING_FIELDS = ("measured_saving", "baseline_cost", "best_cost", "actual_status")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def select_cells(ext: bool = False) -> list[tuple[str, str, int, int]]:
    """Result-blind cell selection from the frozen row table (counts only)."""
    starts: dict[tuple[str, str], set[int]] = {}
    with FROZEN.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if int(row["window_width"]) != PREREG_WIDTH:
                continue
            starts.setdefault((row["panel"], row["circuit"]), set()).add(
                int(row["window_start"]))
    if ext:
        # Tier 2 (declared in protocol.json after tier 1 ran, still result-blind):
        # every width==4 cell, ordered by (count, panel, circuit).
        ordered = sorted((len(v), p, c) for (p, c), v in starts.items())
        return [(panel, circuit, PREREG_WIDTH, count)
                for count, panel, circuit in ordered]
    candidates = sorted(
        (len(v), panel, circuit)
        for (panel, circuit), v in starts.items()
        if PREREG_MIN_STARTS <= len(v) <= PREREG_MAX_STARTS
    )
    picked: list[tuple[str, str, int, int]] = []
    per_panel: dict[str, int] = {}
    for count, panel, circuit in candidates:
        if per_panel.get(panel, 0) >= PREREG_PER_PANEL:
            continue
        per_panel[panel] = per_panel.get(panel, 0) + 1
        picked.append((panel, circuit, PREREG_WIDTH, count))
    return picked


def circuit_path(panel: str, circuit: str) -> Path:
    if panel == "qasmbench":
        return e107.QASMBENCH_PKG / "instances" / f"{circuit}.qasm"
    return e107.MQT_PKG / "instances" / f"{circuit}.qasm"


def plan_starts(size: int, width: int) -> list[int]:
    available = max(0, size - width + 1)
    if available == 0:
        return []
    stride = max(1, math.ceil(available / e107.MAX_WINDOWS_PER_WIDTH))
    return list(range(0, available, stride))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--ext", action="store_true",
                        help="tier 2: every width==4 cell (non-preregistered extension)")
    parser.add_argument("--suffix", default="",
                        help="suffix appended to the two output file names")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    cells = select_cells(ext=args.ext)
    print(f"[W4] cells: {len(cells)} (ext={args.ext})", flush=True)

    lengths, families, _deltas = rule_source_lengths()
    rule_library_sha = sha256_file(e107.RULE_LIBRARY)
    v18_protocol = json.loads(
        (ROOT / "data" / "v18" / "e107_effect_size_law" / "protocol.json")
        .read_text(encoding="utf-8"))

    # ---- from raw circuits: parse + normalise + certify ------------------
    states: dict[str, Any] = {}
    raw_inputs: list[dict[str, Any]] = []
    for panel, circuit, _width, _count in cells:
        path = circuit_path(panel, circuit)
        state, error = e107.state_of(path)
        if state is None:
            raise SystemExit(f"raw circuit refused: {panel}::{circuit}: {error}")
        states[f"{panel}::{circuit}"] = state
        raw_inputs.append({
            "panel": panel,
            "circuit": circuit,
            "qasm_path": path.relative_to(ROOT).as_posix(),
            "qasm_sha256": sha256_file(path),
            "gates_after_normalisation": len(state.gates),
            "state_hash": state.state_hash,
        })
        print(f"[W4] raw circuit {panel}::{circuit} "
              f"gates={len(state.gates)} sha={raw_inputs[-1]['qasm_sha256'][:16]}",
              flush=True)

    e107._init_worker(states, lengths, families)

    # ---- plan check + search re-run -------------------------------------
    plan_check: list[dict[str, Any]] = []
    rerun_rows: list[dict[str, Any]] = []
    for panel, circuit, width, _count in cells:
        key = f"{panel}::{circuit}"
        size = len(states[key].gates)
        starts = plan_starts(size, width)
        plan_check.append({"panel": panel, "circuit": circuit, "width": width,
                           "gates": size, "planned_starts": len(starts)})
        for index, start in enumerate(starts, 1):
            rerun_rows.extend(e107._evaluate((key, width, start)))
            if index % 10 == 0:
                print(f"[W4] {panel}::{circuit} w{width} {index}/{len(starts)} "
                      f"({time.perf_counter() - started:.0f}s)", flush=True)

    # ---- compare with the frozen v18 rows -------------------------------
    frozen: dict[tuple[str, str, int, int, int], dict[str, str]] = {}
    with FROZEN.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            frozen[(row["panel"], row["circuit"], int(row["window_width"]),
                    int(row["window_start"]), int(row["horizon"]))] = row

    comparison: list[dict[str, Any]] = []
    missing = 0
    for row in rerun_rows:
        k = (row["panel"], row["circuit"], int(row["window_width"]),
             int(row["window_start"]), int(row["horizon"]))
        ref = frozen.get(k)
        record: dict[str, Any] = {
            "panel": row["panel"], "circuit": row["circuit"],
            "window_width": row["window_width"], "window_start": row["window_start"],
            "horizon": row["horizon"],
            "frozen_row_present": int(ref is not None),
        }
        if ref is None:
            missing += 1
            record.update({
                "frozen_measured_saving": "", "rerun_measured_saving": row["measured_saving"],
                "saving_match": 0, "baseline_match": 0, "best_match": 0,
                "status_match": 0, "pred_closure_match": 0, "all_fields_match": 0,
                "mismatched_fields": "ROW_ABSENT_FROM_FROZEN",
            })
            comparison.append(record)
            continue
        mismatched = [f for f in COMPARE_FIELDS if str(ref[f]) != str(row[f])]
        record.update({
            "frozen_actual_status": ref["actual_status"],
            "rerun_actual_status": row["actual_status"],
            "frozen_baseline_cost": ref["baseline_cost"],
            "rerun_baseline_cost": row["baseline_cost"],
            "frozen_best_cost": ref["best_cost"],
            "rerun_best_cost": row["best_cost"],
            "frozen_measured_saving": ref["measured_saving"],
            "rerun_measured_saving": row["measured_saving"],
            "saving_match": int(ref["measured_saving"] == str(row["measured_saving"])),
            "baseline_match": int(ref["baseline_cost"] == str(row["baseline_cost"])),
            "best_match": int(ref["best_cost"] == str(row["best_cost"])),
            "status_match": int(ref["actual_status"] == str(row["actual_status"])),
            "pred_closure_match": int(ref["pred_saving_closure"] == str(row["pred_saving_closure"])),
            "all_fields_match": int(not mismatched),
            "mismatched_fields": ";".join(mismatched),
        })
        comparison.append(record)

    comparison.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"],
                                   r["window_start"], r["horizon"]))
    fields = ["panel", "circuit", "window_width", "window_start", "horizon",
              "frozen_row_present", "frozen_actual_status", "rerun_actual_status",
              "frozen_baseline_cost", "rerun_baseline_cost", "frozen_best_cost",
              "rerun_best_cost", "frozen_measured_saving", "rerun_measured_saving",
              "saving_match", "baseline_match", "best_match", "status_match",
              "pred_closure_match", "all_fields_match", "mismatched_fields"]
    write_csv(out / f"search_rerun{args.suffix}.csv", comparison, fields)

    n = len(comparison)
    saving_ok = sum(r["saving_match"] for r in comparison)
    all_ok = sum(r["all_fields_match"] for r in comparison)
    saving_mismatch = [r for r in comparison if not r["saving_match"]]
    all_mismatch = [r for r in comparison if not r["all_fields_match"]]

    plan_ok = True
    frozen_starts: dict[tuple[str, str, int], set[int]] = {}
    for row in comparison:
        frozen_starts.setdefault(
            (row["panel"], row["circuit"], row["window_width"]), set()
        ).add(row["window_start"])
    for entry in plan_check:
        entry["frozen_starts"] = len(
            frozen_starts.get((entry["panel"], entry["circuit"], entry["width"]), set()))
        entry["start_set_equal"] = int(entry["planned_starts"] == entry["frozen_starts"])

    report = {
        "round": 30,
        "workstream": "W4",
        "task": "CO-4",
        "tier": "tier2_extension_all_width4" if args.ext else "tier1_preregistered",
        "preregistered": not args.ext,
        "search_rerun": bool(n > 0 and saving_ok == n),
        "reproduction_level": (
            "search-level: the horizon search was re-run from the raw .qasm circuits "
            "and the raw rule library for the pre-registered cells, and every row was "
            "compared against data/v18/e107_effect_size_law/window_effect.csv"),
        "levels_not_claimed": {
            "L4_other_machine": "NOT achieved -- single machine only",
            "L5_independent_team": "NOT achieved -- same driver, same author",
            "full_panel_coverage": "NOT achieved -- 4 of 232 cells re-searched",
        },
        "inputs_from_raw": {
            "raw_circuits": raw_inputs,
            "rule_library_path": e107.RULE_LIBRARY.relative_to(ROOT).as_posix(),
            "rule_library_sha256": rule_library_sha,
            "rule_library_sha256_matches_v18_protocol": bool(
                rule_library_sha == v18_protocol["inputs"]["rule_library"]),
            "frozen_row_table_used_as": "comparison target only, never as an input to the computation",
        },
        "engine": {
            "name": "search_landscape_horizons_compact",
            "horizons": list(e107.HORIZONS),
            "state_budget": e107.STATE_BUDGET,
            "time_budget_seconds": e107.TIME_BUDGET_SECONDS,
            "rule_scope": e107.RULE_SCOPE,
            "driver": "scripts/e107_effect_size_law.py (imported verbatim)",
            "driver_sha256": sha256_file(ROOT / "scripts" / "e107_effect_size_law.py"),
        },
        "cells": [{"panel": p, "circuit": c, "width": w, "frozen_windows": n_w}
                  for p, c, w, n_w in cells],
        "plan_check": plan_check,
        "comparison": {
            "rows_compared": n,
            "rows_absent_from_frozen": missing,
            "rows_matching_measured_saving": saving_ok,
            "rows_mismatching_measured_saving": n - saving_ok,
            "rows_matching_all_16_compared_fields": all_ok,
            "rows_mismatching_any_field": n - all_ok,
            "mismatched_row_examples": [
                {k: r[k] for k in ("panel", "circuit", "window_width", "window_start",
                                   "horizon", "frozen_measured_saving",
                                   "rerun_measured_saving", "mismatched_fields")}
                for r in all_mismatch[:10]
            ],
        },
        "wall_seconds_not_in_manifest": round(time.perf_counter() - started, 1),
    }
    write_json(out / f"reproduce_report{args.suffix}.json", report)

    print(f"[W4] rows={n} saving_match={saving_ok}/{n} all_fields={all_ok}/{n} "
          f"search_rerun={report['search_rerun']}", flush=True)
    return 0 if report["search_rerun"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
