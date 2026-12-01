"""E111: exception search on n = 6..10 -- does DF-7 still have zero false
positives one size class above the existing panels?

G-T4-2 (zero exceptions) is already PASS on the three panels.  This experiment
is a *hardening* run, not a gate flip: it asks whether the same criterion keeps
its two invariants on circuits the project never tuned against, at qubit counts
6-10 (the existing QASMBench/MQT panels are n <= 5 and n = 4..20 but different
families).

Pre-registration
----------------
* circuits: ``generate_circuit(n, depth=12, seed=s)`` for n in {6,7,8,9,10}
  and s in {0..7} (40 circuits, deterministic generator);
* widths {8, 16}, at most 30 windows per (circuit, width), stride deterministic;
* horizons {2, 3}; ground truth ``search_landscape_horizons_compact`` with
  state_budget 20000 and a 30 s cap;
* verdict: PASS iff FP == 0 at L2, at least one new size has TP > 0, and the
  depth is exact on every TP row.  A vacuous panel (no TP anywhere) is FAIL,
  not PASS.

Outputs (``docs/review/science_boost/2026-12-01_e111_exceptions/``)
    protocol.json, window_rows.csv, by_size.csv, summary.json, MANIFEST.json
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

from e105_qasmbench_third_panel import ladder  # noqa: E402
from e90_rule_utilisation import rule_source_lengths  # noqa: E402
from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY, normalize_circuit, state_from_circuit,
)
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.circuits.generator_v2 import generate_circuit  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E111_EXCEPTION_SEARCH_N6_N10_2026_12_01"
OUTPUT_ROOT = Path(os.environ.get(
    "E111_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-01_e111_exceptions"))
RULE_SCOPE = "e44_core_v1"
SIZES = (6, 7, 8, 9, 10)
SEEDS = tuple(range(8))
WIDTHS = (8, 16)
HORIZONS = (2, 3)
MAX_WINDOWS = 30
STATE_BUDGET = 20_000
TIME_BUDGET_SECONDS = 30.0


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
    for n in SIZES:
        for seed in SEEDS:
            key = f"n{n}_s{seed}"
            circuit = generate_circuit(n, 12, seed=seed)
            normalized, meta = normalize_circuit(circuit)
            status = "PASS" if normalized is not None else f"REFUSED:{meta.get('reason', '')}"
            census.append({"circuit": key, "n": n, "seed": seed,
                           "source_gates": int(circuit.size()), "status": status})
            if normalized is not None:
                states[key] = state_from_circuit(normalized)
    return states, census


_WORKER: dict[str, Any] = {}


def _init_worker(states: dict[str, Any], lengths: dict[str, int]) -> None:
    _WORKER["states"] = states
    _WORKER["lengths"] = lengths
    _WORKER["deadline"] = time.perf_counter() + 7200.0


def _evaluate(job: tuple[str, int, int]) -> list[dict[str, Any]]:
    key, width, start = job
    state = window_state(_WORKER["states"][key], start, width)
    levels = ladder(state, 2, _WORKER["deadline"], _WORKER["lengths"])
    info = levels["L2"]
    predicted = info["depth"] is not None and info["depth"] <= max(HORIZONS)
    out = []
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
        depth_exact = ""
        if verdict == "TP":
            depth_exact = int(int(found.get("escape_depth")) == int(info["depth"]))
        out.append({
            "circuit": key, "n": int(key.split("_")[0][1:]), "width": width,
            "start": start, "horizon": horizon, "status": status,
            "predicted_depth": "" if info["depth"] is None else info["depth"],
            "actual_depth": "" if found.get("escape_depth") is None else found.get("escape_depth"),
            "verdict": verdict, "depth_exact": depth_exact,
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    lengths, _families, _deltas = rule_source_lengths()
    states, census = build_states()
    jobs: list[tuple[str, int, int]] = []
    for key in sorted(states):
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS))
            for start in range(0, available, stride):
                jobs.append((key, width, start))

    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "preregistered": True,
        "sizes": list(SIZES), "seeds": list(SEEDS),
        "widths": list(WIDTHS), "horizons": list(HORIZONS),
        "max_windows_per_cell": MAX_WINDOWS,
        "state_budget": STATE_BUDGET, "time_budget_seconds": TIME_BUDGET_SECONDS,
        "rule_scope": RULE_SCOPE,
        "verdict_rule": "PASS iff FP==0, at least one new size has TP>0, and depth exact on every TP",
        "inputs": {"rule_library": sha256_file(RULE_LIBRARY)},
    }
    write_json(OUTPUT_ROOT / "protocol.json", protocol)

    rows: list[dict[str, Any]] = []
    if args.workers > 1 and len(jobs) >= 256:
        chunk = max(4, len(jobs) // (args.workers * 16))
        with ProcessPoolExecutor(max_workers=args.workers, initializer=_init_worker,
                                 initargs=(states, lengths)) as pool:
            for index, part in enumerate(pool.map(_evaluate, jobs, chunksize=chunk), 1):
                rows.extend(part)
                if index % 200 == 0:
                    print(f"[E111] {index}/{len(jobs)} windows "
                          f"({time.perf_counter() - started:.0f}s)", flush=True)
    else:
        _init_worker(states, lengths)
        for job in jobs:
            rows.extend(_evaluate(job))
    rows.sort(key=lambda r: (r["n"], r["circuit"], r["width"], r["start"], r["horizon"]))
    write_csv(OUTPUT_ROOT / "window_rows.csv", rows)

    by_size: list[dict[str, Any]] = []
    for n in SIZES:
        block = [r for r in rows if r["n"] == n and r["verdict"] != "TRUNCATED"]
        counts = Counter(r["verdict"] for r in block)
        tps = [r for r in block if r["verdict"] == "TP"]
        by_size.append({
            "n": n, "rows": len(block), "TP": counts.get("TP", 0),
            "FP": counts.get("FP", 0), "FN": counts.get("FN", 0),
            "TN": counts.get("TN", 0),
            "depth_exact": sum(int(r["depth_exact"]) for r in tps),
            "depth_exact_rate": round(sum(int(r["depth_exact"]) for r in tps) / len(tps), 6)
            if tps else None,
        })
    write_csv(OUTPUT_ROOT / "by_size.csv", by_size)

    fp_total = sum(item["FP"] for item in by_size)
    tp_sizes = [item["n"] for item in by_size if item["TP"] > 0]
    depth_ok = all(item["depth_exact_rate"] in (1.0, None) for item in by_size)
    passed = fp_total == 0 and bool(tp_sizes) and depth_ok
    summary = {
        "experiment_id": EXPERIMENT_ID,
        "circuits": len(states),
        "refused": sum(1 for c in census if c["status"] != "PASS"),
        "windows": len({(r["circuit"], r["width"], r["start"]) for r in rows}),
        "rows": len(rows),
        "fp_total": fp_total,
        "tp_sizes": tp_sizes,
        "by_size": by_size,
        "depth_exact_all_tp": depth_ok,
        "pass": passed,
        "verdict": "PASS" if passed else "FAIL",
        "self_checks": {
            "fp_zero": fp_total == 0,
            "non_vacuous": bool(tp_sizes),
            "depth_exact_on_tp": depth_ok,
            "rows_accounted": len(rows) == len(jobs) * len(HORIZONS),
        },
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)
    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {p.name: sha256_file(p) for p in sorted(OUTPUT_ROOT.iterdir())
                  if p.is_file() and p.name != "MANIFEST.json"},
    })
    print(f"[E111] windows={summary['windows']} fp={fp_total} "
          f"tp_sizes={tp_sizes} verdict={summary['verdict']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
