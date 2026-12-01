"""E115: what does the closure predictor cost, relative to the search it predicts?

W6's T-A2a: E107 shows that the neutral-prefix closure is exact on 99.27% of
windows, but never reports how many action enumerations it spends, nor whether
the 64-state neutral cap binds.  Without that number, "predicts without
searching" is a slogan.

This is a diagnostic on a deterministic subsample (every 36th planned window,
all 54 circuits).  It does not change any E107 number and is not a gate.

Outputs (``docs/review/science_boost/2026-12-01_e115_closure_cost/``)
    cost_rows.csv, summary.json, protocol.json, MANIFEST.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e107_effect_size_law import (  # noqa: E402
    HORIZONS, NEUTRAL_CAP, RULE_SCOPE, STATE_BUDGET, TIME_BUDGET_SECONDS,
    load_panel, plan_jobs,
)
from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    iter_legal_actions, search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E115_CLOSURE_COST_2026_12_01"
OUTPUT_ROOT = Path(os.environ.get(
    "E115_OUTPUT_ROOT",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-01_e115_closure_cost"))
JOB_STRIDE = 36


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
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _actions(node, counters: dict[str, int]):
    counters["enum_calls"] += 1
    actions = list(iter_legal_actions(node, RULE_LIBRARY, RULE_SCOPE))
    counters["action_visits"] += len(actions)
    return actions


def greedy(node, budget: int, counters: dict[str, int]) -> tuple[int, list[str]]:
    total = 0
    path: list[str] = []
    for _ in range(max(0, budget)):
        actions = [a for a in _actions(node, counters) if a.cost_delta < 0]
        if not actions:
            break
        action = min(actions, key=lambda a: (a.cost_delta, a.location, a.rule_id))
        total += -action.cost_delta
        path.append(action.rule_id)
        node = action.post_state
    return total, path


def closure(state, horizon: int, counters: dict[str, int]) -> tuple[int, list[str], int]:
    best_total, best_path = greedy(state, horizon, counters)
    frontier = [state]
    seen = {state.state_hash}
    cap_hit = 0
    for used in range(1, horizon + 1):
        nxt = []
        for node in frontier:
            neutral = [a for a in _actions(node, counters) if a.cost_delta == 0]
            neutral.sort(key=lambda a: (a.location, a.rule_id, a.post_state.state_hash))
            for action in neutral:
                digest = action.post_state.state_hash
                if digest in seen:
                    continue
                seen.add(digest)
                nxt.append(action.post_state)
                if len(seen) >= NEUTRAL_CAP:
                    cap_hit = 1
                    break
            if len(seen) >= NEUTRAL_CAP:
                break
        for node in nxt:
            total, path = greedy(node, horizon - used, counters)
            if total > best_total:
                best_total, best_path = total, path
        frontier = nxt
        if not frontier or len(seen) >= NEUTRAL_CAP:
            break
    counters["neutral_seen"] += len(seen)
    return best_total, best_path, cap_hit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stride", type=int, default=JOB_STRIDE)
    args = parser.parse_args()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()

    states, _census = load_panel()
    jobs, _plan = plan_jobs(states)
    jobs = jobs[::args.stride]

    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "preregistered": True,
        "purpose": "measure closure action-enumeration cost and neutral-cap binding against search.expanded",
        "job_stride": args.stride,
        "expected_jobs": len(jobs),
        "horizons": list(HORIZONS),
        "neutral_cap": NEUTRAL_CAP,
        "state_budget": STATE_BUDGET,
        "time_budget_seconds": TIME_BUDGET_SECONDS,
        "rule_scope": RULE_SCOPE,
        "inputs": {"qasmbench_manifest": sha256_file(
            ROOT / "docs/review/science_boost/2026-11-30_qasmbench_third_panel/MANIFEST.json")},
    }
    write_json(OUTPUT_ROOT / "protocol.json", protocol)

    rows: list[dict[str, Any]] = []
    for index, (key, width, start) in enumerate(jobs, 1):
        state = window_state(states[key], start, width)
        panel, circuit = key.split("::", 1)
        for horizon in HORIZONS:
            counters = {"enum_calls": 0, "action_visits": 0, "neutral_seen": 0}
            pred, path, cap_hit = closure(state, horizon, counters)
            found = search_landscape_horizons_compact(
                state, RULE_LIBRARY, (horizon,),
                state_budget=STATE_BUDGET, rule_scope=RULE_SCOPE,
                time_budget_seconds=TIME_BUDGET_SECONDS,
            )[str(horizon)]
            status = str(found.get("status", ""))
            baseline, best = found.get("baseline_cost"), found.get("best_cost")
            measured = (int(baseline) - int(best)
                        if baseline is not None and best is not None and status.startswith("EXACT")
                        else None)
            rows.append({
                "panel": panel, "circuit": circuit, "width": width, "start": start,
                "horizon": horizon, "status": status,
                "pred_saving": pred,
                "measured_saving": "" if measured is None else measured,
                "error": "" if measured is None else pred - measured,
                "exact": "" if measured is None else int(pred == measured),
                "enum_calls": counters["enum_calls"],
                "action_visits": counters["action_visits"],
                "neutral_seen": counters["neutral_seen"],
                "cap_hit": cap_hit,
                "expanded": found.get("expanded", ""),
                "states_seen": found.get("states_seen", ""),
                "closure_uses_l3": int(any("quartz_v1" in rule for rule in path)),
            })
        if index % 100 == 0:
            print(f"[E115] {index}/{len(jobs)} jobs ({time.perf_counter() - started:.0f}s)",
                  flush=True)
    write_csv(OUTPUT_ROOT / "cost_rows.csv", rows)

    scored = [r for r in rows if r["measured_saving"] != ""]
    ratios = [r["enum_calls"] / max(int(r["expanded"]), 1) for r in scored]
    ratios.sort()
    exact = sum(int(r["exact"]) for r in scored)
    cap_hit_rows = [r for r in scored if r["cap_hit"] == 1]
    no_cap = [r for r in scored if r["cap_hit"] == 0]

    def rate(subset, key="exact"):
        return round(sum(int(r[key]) for r in subset) / len(subset), 6) if subset else None

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "jobs": len(jobs),
        "rows": len(rows),
        "scored": len(scored),
        "exact_rate": rate(scored),
        "mae": round(sum(abs(int(r["error"])) for r in scored) / len(scored), 6),
        "closure_cost": {
            "enum_calls_median": sorted(r["enum_calls"] for r in scored)[len(scored) // 2],
            "enum_calls_p95": sorted(r["enum_calls"] for r in scored)[int(len(scored) * 0.95)],
            "enum_calls_max": max(r["enum_calls"] for r in scored),
            "search_expanded_median": sorted(int(r["expanded"]) for r in scored)[len(scored) // 2],
            "search_expanded_max": max(int(r["expanded"]) for r in scored),
            "ratio_median": round(ratios[len(ratios) // 2], 6),
            "ratio_p95": round(ratios[int(len(ratios) * 0.95)], 6),
            "ratio_max": round(ratios[-1], 6),
            "max_share_of_state_budget": round(max(r["enum_calls"] for r in scored) / STATE_BUDGET, 6),
        },
        "cap_binding": {
            "cap_hit_rows": len(cap_hit_rows),
            "cap_hit_rate": round(len(cap_hit_rows) / len(scored), 6),
            "exact_when_cap_hit": rate(cap_hit_rows),
            "exact_when_no_cap": rate(no_cap),
            "under_rate_when_cap_hit": round(
                sum(1 for r in cap_hit_rows if int(r["error"]) < 0) / len(cap_hit_rows), 6)
            if cap_hit_rows else None,
            "under_rate_when_no_cap": round(
                sum(1 for r in no_cap if int(r["error"]) < 0) / len(no_cap), 6) if no_cap else None,
        },
        "self_checks": {
            "rows_equal_jobs_times_horizons": len(rows) == len(jobs) * len(HORIZONS),
            "no_over_prediction": all(int(r["error"]) <= 0 for r in scored),
            "exact_rate_matches_e107_subsample": None,
        },
        "verdict": "DIAGNOSTIC",
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)
    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment_id": EXPERIMENT_ID,
        "files": {p.name: sha256_file(p) for p in sorted(OUTPUT_ROOT.iterdir())
                  if p.is_file() and p.name != "MANIFEST.json"},
    })
    print(f"[E115] scored={len(scored)} exact={summary['exact_rate']} "
          f"enum_med={summary['closure_cost']['enum_calls_median']} "
          f"expanded_med={summary['closure_cost']['search_expanded_median']} "
          f"cap_hit={summary['cap_binding']['cap_hit_rate']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
