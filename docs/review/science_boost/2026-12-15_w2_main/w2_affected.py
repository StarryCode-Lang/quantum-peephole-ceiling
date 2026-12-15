"""E131 follow-up: (1) action-count self-check proving the semantic arm really
enumerates more actions, (2) a full-panel census of windows whose root listing
contains an adjacent pair that the frozen ``_commutes`` rejects but the matrix
oracle accepts (with a state_hash change), and (3) a circuit-stratified
two-arm depth measurement on those affected windows.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    _commutes, _state_from_splice, iter_legal_actions, legal_actions,
)

from w2_semantic_exchange import (  # noqa: E402
    HORIZONS, OUT, RULE_SCOPE, _children, bfs_escape, load_panel_states,
    semantic_commutes, witness_is_sound, write_csv, write_json,
)

WINDOW_EFFECT = ROOT / "data" / "v18" / "e107_effect_size_law" / "window_effect.csv"
WALL_STOP = 540.0


# ------------------------------------------------------------- 1. self-check
def action_count_selfcheck(states: dict[str, Any], keys: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key in keys:
        state = states[key]
        for width in (6, 16):
            if len(state.gates) < width:
                continue
            window = window_state(state, 0, width)
            engine = len(list(iter_legal_actions(window, RULE_LIBRARY, RULE_SCOPE)))
            engine_sorted = len(legal_actions(window, RULE_LIBRARY, RULE_SCOPE))
            syn = len(_children(window, "syn"))
            sem = len(_children(window, "sem"))
            rows.append({
                "cell": key, "width": width, "start": 0,
                "window_state_sha256": window.state_hash,
                "engine_iter_legal_actions": engine,
                "engine_legal_actions": engine_sorted,
                "own_syn_actions": syn,
                "own_sem_actions": sem,
                "delta_sem_minus_syn": sem - syn,
                "syn_matches_engine": int(syn == engine_sorted),
            })
            if len(rows) >= 6:
                return rows
    return rows


# ------------------------------------------------- 2. affected-window census
def sem_only_pairs_at_root(state) -> tuple[int, list[str]]:
    count = 0
    labels: list[str] = []
    for location, (left, right) in enumerate(zip(state.gates, state.gates[1:])):
        if _commutes(left, right) is not None:
            continue
        if not semantic_commutes(left, right):
            continue
        post = _state_from_splice(state, location, 2, (right, left))
        if post.state_hash == state.state_hash:
            continue
        count += 1
        labels.append(f"{left.name}({','.join(map(str, left.qubits))})"
                      f"|{right.name}({','.join(map(str, right.qubits))})")
    return count, labels


def frozen_windows() -> list[tuple[str, str, int, int]]:
    seen: set[tuple[str, str, int, int]] = set()
    with WINDOW_EFFECT.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["panel"], row["circuit"], int(row["window_width"]), int(row["window_start"]))
            seen.add(key)
    return sorted(seen)


def census(states: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel, circuit, width, start in frozen_windows():
        key = f"{panel}::{circuit}"
        state = states.get(key)
        if state is None:
            continue
        if start + width > len(state.gates):
            continue
        window = window_state(state, start, width)
        count, labels = sem_only_pairs_at_root(window)
        if count == 0:
            continue
        rows.append({
            "panel": panel, "circuit": circuit, "cell": key, "width": width,
            "start": start, "window_state_sha256": window.state_hash,
            "baseline_cost": window.cost,
            "sem_only_pairs_root": count,
            "example_pairs": ";".join(labels[:4]),
        })
    return rows


# ------------------------------------------- 3. stratified measurement
def stratified_pick(rows: list[dict[str, Any]], per_circuit: int, cap: int) -> list[dict[str, Any]]:
    by_circuit: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_circuit[row["cell"]].append(row)
    picked: list[dict[str, Any]] = []
    for cell in sorted(by_circuit):
        items = sorted(by_circuit[cell], key=lambda r: (r["width"], r["start"]))
        if len(items) <= per_circuit:
            picked.extend(items)
        else:
            step = len(items) / per_circuit
            picked.extend(items[int(i * step)] for i in range(per_circuit))
    picked.sort(key=lambda r: (r["cell"], r["width"], r["start"]))
    return picked[:cap]


def measure(job: dict[str, Any], states: dict[str, Any]) -> list[dict[str, Any]]:
    state = window_state(states[job["cell"]], job["start"], job["width"])
    rows: list[dict[str, Any]] = []
    for horizon in HORIZONS:
        syn = bfs_escape(state, "syn", horizon)
        if syn["escape_depth"] == 1:
            sem = {"status": syn["status"], "escape_depth": 1, "best_cost": syn["best_cost"],
                   "states_seen": "", "census": {}, "path": [], "path_rules": [],
                   "resource_status": "COMPLETE", "resource_reason": "",
                   "shortcut": "PROVABLE_DEPTH1"}
        else:
            sem = bfs_escape(state, "sem", horizon)
            sem["shortcut"] = ""
        rows.append({
            "cell": job["cell"], "panel": job["panel"], "circuit": job["circuit"],
            "width": job["width"], "start": job["start"], "horizon": horizon,
            "window_state_sha256": state.state_hash, "baseline_cost": state.cost,
            "sem_only_pairs_root": job["sem_only_pairs_root"],
            "status_syn": syn["status"], "status_sem": sem["status"],
            "resource_syn": syn["resource_status"], "resource_sem": sem["resource_status"],
            "depth_syn": syn["escape_depth"], "depth_sem": sem["escape_depth"],
            "best_cost_syn": syn["best_cost"], "best_cost_sem": sem["best_cost"],
            "states_syn": syn["states_seen"], "states_sem": sem["states_seen"],
            "sem_only_pairs": sem["census"].get("sem_only", 0),
            "syn_only_pairs": sem["census"].get("syn_only", 0),
            "shortcut": sem["shortcut"],
            "path_rules_syn": "|".join(syn["path_rules"]),
            "path_rules_sem": "|".join(sem["path_rules"]),
            "sem_witness_sound": int(witness_is_sound(state, sem["path"])) if sem["path"] else "",
        })
    return rows


def _worker(payload: tuple[dict[str, Any], dict[str, Any]]) -> list[dict[str, Any]]:
    job, states = payload
    return measure(job, states)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--per-circuit", type=int, default=3)
    parser.add_argument("--cap", type=int, default=120)
    args = parser.parse_args()

    started = time.perf_counter()
    states = load_panel_states()
    print(f"[load] {len(states)} circuit states", flush=True)

    keys = sorted(states)[:4]
    check = action_count_selfcheck(states, keys)
    write_csv(OUT / "action_count_selfcheck.csv", check)
    print("[selfcheck]", json.dumps(check, indent=1), flush=True)

    affected = census(states)
    write_csv(OUT / "affected_windows.csv", affected)
    circuits = sorted({r["cell"] for r in affected})
    print(f"[census] affected windows={len(affected)} circuits={len(circuits)}", flush=True)

    picked = stratified_pick(affected, args.per_circuit, args.cap)
    print(f"[pick] {len(picked)} windows over {len({r['cell'] for r in picked})} circuits", flush=True)

    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for index, result in enumerate(pool.map(_worker, [(job, states) for job in picked], chunksize=1)):
            rows.extend(result)
            if (index + 1) % 10 == 0:
                print(f"[measure] {index + 1}/{len(picked)}", flush=True)
            if time.perf_counter() - started > WALL_STOP:
                print("[measure] wall stop", flush=True)
                break
    rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
    write_csv(OUT / "affected_instances.csv", rows)
    print(f"[measure] wrote {len(rows)} rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
