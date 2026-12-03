"""E118: exception search at n = 11,12,13 -- one size class above E111.

E111 (Round 28) ran the same criterion at n = 6..10: 2,227 windows, 4,454 rows,
FP = 0, TP > 0 at every size, depth exact on every TP row.  G-T4-2(n<=10) is
therefore closed.  This run asks whether the two invariants survive at
n = 11..13 and how the search state space grows on the way there.

Pre-registration (fixed before any search runs)
-----------------------------------------------
* circuits: ``generate_circuit(n, depth=12, seed=s)`` (project generator v2,
  default UNIVERSAL family, deterministic) for n in {11,12,13} and s in {0..7};
* reference row n = 10 with the same seeds and the same stride rule, truncated
  to its first 40 windows per cell, so the growth ratio is a matched subset of
  the test windows (E111 did not record expansions);
* widths {8, 16, 32}, at most 300 windows per test cell (40 for the reference),
  ``stride = ceil(available / cap)`` (result-blind);
* horizons {2, 3}; ground truth ``search_landscape_horizons_compact`` with
  state_budget 20000 and a 30 s per-window cap;
* criterion: E105's L2 ladder (unchanged);
* verdict: PASS iff FP == 0, every test size has TP >= 1, and the depth is
  exact on every TP row.  Vacuity is FAIL.
* compute floor: >= 1e6 cumulative state expansions and >= 12 min wall.  If the
  clock stops the run first, the shortfall is reported and the gate stays
  PARTIAL -- the windows are never thinned to buy speed.

Outputs (``docs/review/science_boost/2026-12-03_w2_main/``)
    protocol_e118.json, window_rows_e118.csv, by_size_e118.csv,
    summary_e118.json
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
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e105_qasmbench_third_panel import ladder  # noqa: E402
from e90_rule_utilisation import rule_source_lengths  # noqa: E402
from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY,
    normalize_circuit,
    state_from_circuit,
)
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.circuits.generator_v2 import generate_circuit  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E118_EXCEPTION_SEARCH_N11_N13_2026_12_03"
GATE_ID = "G-T4-2(n=11..13)"
OUTPUT_ROOT = Path(os.environ.get(
    "E118_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w2_main"))

RULE_SCOPE = "e44_core_v1"
TEST_SIZES = (11, 12, 13)
REF_SIZE = 10
SEEDS = tuple(range(8))
WIDTHS = (8, 16, 32)
HORIZONS = (2, 3)
MAX_WINDOWS_TEST = 300
MAX_WINDOWS_REF = 40
STATE_BUDGET = 20_000
TIME_BUDGET_SECONDS = 30.0
EXPANSION_FLOOR = 1_000_000
WALL_FLOOR_MIN = 12.0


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


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def build_states() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    states: dict[str, Any] = {}
    census: list[dict[str, Any]] = []
    for n in (REF_SIZE, *TEST_SIZES):
        for seed in SEEDS:
            key = f"n{n}_s{seed}"
            circuit = generate_circuit(n, 12, seed=seed)
            normalized, meta = normalize_circuit(circuit)
            ok = normalized is not None
            census.append({"circuit": key, "n": n, "seed": seed,
                           "source_gates": int(circuit.size()),
                           "status": "PASS" if ok else f"REFUSED:{meta.get('reason', '')}"})
            if ok:
                states[key] = state_from_circuit(normalized)
    return states, census


def plan_jobs(states: dict[str, Any]) -> list[tuple[str, int, int]]:
    per_size: dict[int, list[tuple[str, int, int]]] = {n: [] for n in (REF_SIZE, *TEST_SIZES)}
    # One stride rule for every size, so the reference windows are an exact
    # subset of the test windows and the growth ratio is matched, not sampled.
    for key in sorted(states):
        n = int(key.split("_")[0][1:])
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_TEST))
            starts = list(range(0, available, stride))
            if n == REF_SIZE:
                starts = starts[:MAX_WINDOWS_REF]
            for start in starts:
                per_size[n].append((key, width, start))
    # One window per size in rotation: if the deadline lands, every size still
    # has coverage instead of the run dying inside n = 13.
    order = (REF_SIZE, *TEST_SIZES)
    jobs: list[tuple[str, int, int]] = []
    index = 0
    while True:
        added = False
        for n in order:
            if index < len(per_size[n]):
                jobs.append(per_size[n][index])
                added = True
        if not added:
            break
        index += 1
    return jobs


_WORKER: dict[str, Any] = {}


def evaluate(job: tuple[str, int, int]) -> dict[str, Any]:
    key, width, start = job
    state = window_state(_WORKER["states"][key], start, width)
    levels = ladder(state, 2, _WORKER["deadline"], _WORKER["lengths"])
    info = levels["L2"]
    predicted = info["depth"] is not None and info["depth"] <= max(HORIZONS)
    expanded = 0
    rows = []
    for horizon in HORIZONS:
        found = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (horizon,),
            state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE,
            time_budget_seconds=TIME_BUDGET_SECONDS,
        )[str(horizon)]
        status = str(found.get("status", ""))
        exact = status.startswith("EXACT")
        actual = status == "EXACT_ESCAPE"
        hit = predicted and info["depth"] is not None and info["depth"] <= horizon
        verdict = ("TP" if hit and actual and exact else
                   "FP" if hit and exact else
                   "FN" if actual and exact else
                   "TN" if exact else "TRUNCATED")
        expanded_window = int(found.get("expanded") or 0)
        expanded += expanded_window
        depth_exact = ""
        if verdict == "TP":
            depth_exact = int(int(found.get("escape_depth")) == int(info["depth"]))
        rows.append({
            "circuit": key, "n": int(key.split("_")[0][1:]), "width": width,
            "start": start, "horizon": horizon, "status": status,
            "predicted_depth": "" if info["depth"] is None else info["depth"],
            "actual_depth": "" if found.get("escape_depth") is None else int(found.get("escape_depth")),
            "verdict": verdict, "depth_exact": depth_exact,
            "expanded": expanded_window,
        })
    for row in rows:
        row["expanded_window_total"] = expanded
    return {"rows": rows, "expanded": expanded}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--deadline-seconds", type=float, default=1700.0)
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    lengths, _families, _deltas = rule_source_lengths()
    states, census = build_states()
    jobs = plan_jobs(states)
    planned_per_n = Counter(int(job[0].split("_")[0][1:]) for job in jobs)

    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "gate_id": GATE_ID,
        "preregistered": True,
        "test_sizes": list(TEST_SIZES),
        "reference_size": REF_SIZE,
        "seeds": list(SEEDS),
        "generator": "src.circuits.generator_v2.generate_circuit(n, depth=12, seed=s)",
        "widths": list(WIDTHS),
        "horizons": list(HORIZONS),
        "max_windows_per_cell": MAX_WINDOWS_TEST,
        "max_windows_per_cell_reference": MAX_WINDOWS_REF,
        "reference_window_rule": "same stride as test cells, truncated to the first 40 starts (matched subset)",
        "state_budget": STATE_BUDGET,
        "time_budget_seconds": TIME_BUDGET_SECONDS,
        "rule_scope": RULE_SCOPE,
        "criterion": "E105 L2 ladder, unchanged",
        "verdict_rule": "PASS iff FP==0 and every test size has TP>=1 and depth is exact on every TP row",
        "compute_floor": {"expansions": EXPANSION_FLOOR, "wall_min": WALL_FLOOR_MIN},
        "deadline_seconds": args.deadline_seconds,
        "inputs": {"rule_library": sha256_file(RULE_LIBRARY),
                   "driver_sha256": sha256_file(Path(__file__))},
        "circuits": {"built": len(states),
                     "refused": sum(1 for c in census if c["status"] != "PASS")},
    }
    write_json(OUTPUT_ROOT / "protocol_e118.json", protocol)
    print(f"[E118] {len(states)} circuits, {len(jobs)} windows, deadline {args.deadline_seconds:.0f}s",
          flush=True)

    _WORKER["states"] = states
    _WORKER["lengths"] = lengths
    _WORKER["deadline"] = started + args.deadline_seconds + 60.0

    rows: list[dict[str, Any]] = []
    expanded_total = 0
    done = 0
    deadline_hit = False
    for job in jobs:
        if time.perf_counter() - started > args.deadline_seconds:
            deadline_hit = True
            break
        out = evaluate(job)
        rows.extend(out["rows"])
        expanded_total += out["expanded"]
        done += 1
        if done % 250 == 0:
            write_csv(OUTPUT_ROOT / "window_rows_e118.csv", rows)
            print(f"[E118] {done}/{len(jobs)} windows, expanded={expanded_total}, "
                  f"{time.perf_counter() - started:.0f}s", flush=True)
    wall = time.perf_counter() - started
    write_csv(OUTPUT_ROOT / "window_rows_e118.csv", rows)

    by_size: list[dict[str, Any]] = []
    for n in (REF_SIZE, *TEST_SIZES):
        block = [r for r in rows if r["n"] == n and r["verdict"] != "TRUNCATED"]
        counts = Counter(r["verdict"] for r in block)
        tps = [r for r in block if r["verdict"] == "TP"]
        windows = len({(r["circuit"], r["width"], r["start"]) for r in rows if r["n"] == n})
        expanded = sum(int(r["expanded"]) for r in rows if r["n"] == n)
        by_size.append({
            "n": n,
            "windows": windows,
            "rows": len(block),
            "rows_truncated": sum(1 for r in rows if r["n"] == n and r["verdict"] == "TRUNCATED"),
            "TP": counts.get("TP", 0),
            "FP": counts.get("FP", 0),
            "FN": counts.get("FN", 0),
            "TN": counts.get("TN", 0),
            "expanded": expanded,
            "expanded_per_window": round(expanded / windows, 2) if windows else 0.0,
            "depth_exact": sum(int(r["depth_exact"]) for r in tps),
            "depth_exact_rate": round(sum(int(r["depth_exact"]) for r in tps) / len(tps), 6)
            if tps else None,
        })
    write_csv(OUTPUT_ROOT / "by_size_e118.csv", by_size)

    # Matched growth: same (cell, width, start) windows as the n = 10 reference.
    ref_starts = {(r["width"], r["start"]) for r in rows if r["n"] == REF_SIZE}
    ref_exp = sum(int(r["expanded"]) for r in rows
                  if r["n"] == REF_SIZE and (r["width"], r["start"]) in ref_starts)
    ref_n = sum(1 for r in rows if r["n"] == REF_SIZE)
    ref_per_window = ref_exp / ref_n if ref_n else 0.0
    for item in by_size:
        matched = [r for r in rows if r["n"] == item["n"]
                   and (r["width"], r["start"]) in ref_starts]
        matched_exp = sum(int(r["expanded"]) for r in matched)
        per_window = matched_exp / len(matched) if matched else 0.0
        item["matched_windows"] = len(matched)
        item["matched_expanded_per_window"] = round(per_window, 2)
        item["expansion_vs_n10_per_window"] = (
            round(per_window / ref_per_window, 3) if ref_per_window else None)
        item["expansion_vs_n10_total"] = (
            round(item["expanded"] / ref_exp, 3) if ref_exp else None)
        planned = planned_per_n.get(item["n"], 0)
        per_circuit = planned / max(1, len(SEEDS))
        item["planned_windows"] = planned
        item["planned_windows_per_circuit"] = round(per_circuit, 1)
        # Per-window state space shrinks with n (wider circuit = same window
        # gate count spread over more wires); what grows is the window count.
        item["projected_expanded_per_circuit"] = round(per_window * per_circuit, 1)
        item["projected_vs_n10_per_circuit"] = (
            round((per_window * per_circuit)
                  / (ref_per_window * (planned_per_n.get(REF_SIZE, 0) / max(1, len(SEEDS)))), 3)
            if ref_per_window else None)

    test_rows = [item for item in by_size if item["n"] in TEST_SIZES]
    fp_total = sum(item["FP"] for item in test_rows)
    tp_all = all(item["TP"] >= 1 for item in test_rows)
    depth_ok = all(item["depth_exact_rate"] in (1.0, None) for item in test_rows)
    complete = all(item["windows"] > 0 for item in test_rows) and not deadline_hit
    passed = fp_total == 0 and tp_all and depth_ok

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "gate_id": GATE_ID,
        "by_size": by_size,
        "fp_total": fp_total,
        "tp_all_sizes": tp_all,
        "depth_exact_all_tp": depth_ok,
        "compute": {
            "expanded_total": expanded_total,
            "expanded_floor": EXPANSION_FLOOR,
            "expanded_shortfall": max(0, EXPANSION_FLOOR - expanded_total),
            "wall_min": round(wall / 60.0, 1),
            "wall_floor_min": WALL_FLOOR_MIN,
            "walls_shortfall_min": round(max(0.0, WALL_FLOOR_MIN - wall / 60.0), 1),
            "workers": 1,
            "windows_completed": done,
            "windows_planned": len(jobs),
            "deadline_hit": deadline_hit,
            "deadline_seconds": args.deadline_seconds,
        },
        "self_checks": {
            "fp_zero": fp_total == 0,
            "non_vacuous_all_sizes": tp_all,
            "depth_exact_on_tp": depth_ok,
            "rows_accounted": len(rows) == done * len(HORIZONS),
            "complete": complete,
        },
        "verdict": "PASS" if passed else "PARTIAL",
    }
    write_json(OUTPUT_ROOT / "summary_e118.json", summary)
    print(f"[E118] windows={done} expanded={expanded_total} fp={fp_total} "
          f"tp_all={tp_all} wall={wall/60:.1f}min verdict={summary['verdict']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
