"""CO-3 confirmatory arm: new hold-out circuits, frozen prediction, then measurement.

Phases
    --phase predict   build new circuits, check disjointness, write
                      new_circuits.csv and predictions_new.json (+ its sha256)
    --phase measure   refuse unless predictions_new.json hash matches and the
                      file predates this process; write measurements_new.csv
    --phase analyse   aggregate, bootstrap, baselines, slices

Nothing is tuned after --phase predict has written its hash.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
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
from src.circuits.hardness_families import make_theorem7_hardness_family  # noqa: E402
from src.circuits.real_benchmarks import make_iqp  # noqa: E402

OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w2_main"
V19 = ROOT / "data" / "v19" / "e117_oos_effect_prediction"

WIDTHS = (4, 6, 8, 16)
HORIZONS = (2, 3)
MAX_WINDOWS = 40
NEUTRAL_CAP = 64
STATE_BUDGET = 20_000
TIME_BUDGET = 30.0
WORKERS = 4
RULE_SCOPE = "e44_core_v1"
MIGRATION_SCOPE = "full"
MIGRATION_FAMILY = "cnot_dihedral"
MIGRATION_WIDTHS = (4, 6)
REPLICATES = 2000
SEED = 20261207

NEW_FAMILIES = {
    "cnot_dihedral": {"sizes": (6, 8, 10, 12), "seeds": (5, 6, 7)},
    "iqp": {"sizes": (6, 8, 10, 12), "seeds": (5, 6, 7)},
    "theorem7": {"sizes": (14, 16), "seeds": (0,)},
}
E117_FAMILIES = {
    "cnot_dihedral": {"sizes": (6, 8, 10, 12), "seeds": (0, 1, 2, 3, 4)},
    "iqp": {"sizes": (6, 8, 10, 12), "seeds": (0, 1, 2, 3, 4)},
    "theorem7": {"sizes": (6, 8, 10, 12), "seeds": (0, 1, 2, 3, 4)},
}


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as h:
        for c in iter(lambda: h.read(1 << 20), b""):
            d.update(c)
    return d.hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as h:
        h.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def write_csv(path: Path, rows, fieldnames) -> None:
    with path.open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})


def make_circuit(family: str, n: int, seed: int):
    if family == "cnot_dihedral":
        return generate_circuit(n, 12, seed=seed, family=CircuitFamily.CNOT_DIHEDRAL)
    if family == "iqp":
        return make_iqp(n, 3, seed=seed)
    if family == "theorem7":
        return make_theorem7_hardness_family(n if n % 2 == 0 else n + 1)
    raise ValueError(family)


def circuit_hash(circuit) -> str:
    from qiskit import qasm2
    return hashlib.sha256(qasm2.dumps(circuit).encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ predictor
class Counter:
    def __init__(self) -> None:
        self.n = 0


def _actions(state, scope, counter: Counter):
    from src.optimisation.certified_landscape import legal_actions
    counter.n += 1
    return legal_actions(state, RULE_LIBRARY, scope)


def _reducing_best(node, scope, counter):
    best = None
    for a in _actions(node, scope, counter):
        if a.cost_delta >= 0:
            continue
        key = (a.cost_delta, a.location, a.rule_id)
        if best is None or key < best[0]:
            best = (key, a)
    if best is None:
        return None
    a = best[1]
    return -a.cost_delta, a


def greedy_reduce(node, budget, scope, counter):
    total = 0
    for _ in range(max(0, budget)):
        found = _reducing_best(node, scope, counter)
        if found is None:
            break
        saving, action = found
        total += saving
        node = action.post_state
    return total


def closure(state, horizon, scope, counter, cap=NEUTRAL_CAP):
    best = greedy_reduce(state, horizon, scope, counter)
    frontier = [state]
    seen = {state.state_hash}
    for used in range(1, horizon + 1):
        nxt = []
        for node in frontier:
            acts = [a for a in _actions(node, scope, counter) if a.cost_delta == 0]
            acts.sort(key=lambda a: (a.location, a.rule_id, a.post_state.state_hash))
            for a in acts:
                d = a.post_state.state_hash
                if d in seen:
                    continue
                seen.add(d)
                nxt.append(a.post_state)
                if len(seen) >= cap:
                    break
            if len(seen) >= cap:
                break
        for node in nxt:
            total = greedy_reduce(node, horizon - used, scope, counter)
            if total > best:
                best = total
        frontier = nxt
        if not frontier or len(seen) >= cap:
            break
    return best


def pair_only(state, horizon, counter: Counter):
    from src.optimisation.certified_landscape import _pair_actions
    node = state
    total = 0
    for _ in range(max(0, horizon)):
        counter.n += 1
        best = None
        for a in _pair_actions(node):
            if a.cost_delta >= 0:
                continue
            key = (a.cost_delta, a.location, a.rule_id)
            if best is None or key < best[0]:
                best = (key, a)
        if best is None:
            break
        total += -best[1].cost_delta
        node = best[1].post_state
    return total


# ------------------------------------------------------------------- workers
_W: dict = {}


def _init(states):
    _W["states"] = states


def _predict_job(job):
    state = window_state(_W["states"][job["cell"]], job["start"], job["width"])
    c = Counter()
    out = {"cell": job["cell"], "family": job["family"],
           "width": job["width"], "start": job["start"]}
    for h in HORIZONS:
        out[f"pred_closure_h{h}"] = int(closure(state, h, RULE_SCOPE, c))
    out["closure_action_calls"] = c.n
    c2 = Counter()
    for h in HORIZONS:
        out[f"pred_pair_only_h{h}"] = int(pair_only(state, h, c2))
    out["pair_only_action_calls"] = c2.n
    if (job["family"] == MIGRATION_FAMILY and job["width"] in MIGRATION_WIDTHS):
        c3 = Counter()
        for h in HORIZONS:
            out[f"pred_closure_full_h{h}"] = int(closure(state, h, MIGRATION_SCOPE, c3))
        out["closure_full_action_calls"] = c3.n
    return out


def _measure_job(job):
    from src.optimisation.certified_landscape import search_landscape_horizons_compact
    state = window_state(_W["states"][job["cell"]], job["start"], job["width"])
    rows = []
    for h in HORIZONS:
        found = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (h,), state_budget=STATE_BUDGET,
            rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET)[str(h)]
        status = str(found.get("status", ""))
        base = found.get("baseline_cost")
        best = found.get("best_cost")
        meas = int(base) - int(best) if base is not None and best is not None else None
        rows.append({
            "cell": job["cell"], "family": job["family"], "width": job["width"],
            "start": job["start"], "horizon": h, "status": status,
            "exact_search": int(status.startswith("EXACT")),
            "baseline_cost": "" if base is None else int(base),
            "best_cost": "" if best is None else int(best),
            "measured_saving": "" if meas is None else meas,
            "expanded": int(found.get("expanded") or 0),
            "escape_depth": "" if found.get("escape_depth") is None
                            else int(found.get("escape_depth")),
        })
    return rows


def run(fn, jobs, states, label):
    out = []
    t0 = time.perf_counter()
    chunk = max(4, len(jobs) // (WORKERS * 8))
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                             initargs=(states,)) as pool:
        for i, part in enumerate(pool.map(fn, jobs, chunksize=chunk), 1):
            out.append(part)
            if i % 500 == 0:
                print(f"[E125] {label} {i}/{len(jobs)} "
                      f"({time.perf_counter()-t0:.0f}s)", flush=True)
    return out


# -------------------------------------------------------------------- phases
def build_states():
    states, census = {}, []
    for family, spec in NEW_FAMILIES.items():
        for n in spec["sizes"]:
            for seed in spec["seeds"]:
                key = f"{family}::n{n}_s{seed}"
                circuit = make_circuit(family, n, seed)
                normalized, meta = normalize_circuit(circuit)
                ok = normalized is not None
                census.append({
                    "cell": key, "family": family, "n": n, "seed": seed,
                    "source_gates": int(circuit.size()),
                    "normalized_gates": int(normalized.size()) if ok else "",
                    "qasm_sha256": circuit_hash(circuit),
                    "status": "PASS" if ok else f"REFUSED:{meta.get('reason','')}",
                })
                if ok:
                    states[key] = state_from_circuit(normalized)
    return states, census


def e117_hashes():
    seen = {}
    for family, spec in E117_FAMILIES.items():
        for n in spec["sizes"]:
            for seed in spec["seeds"]:
                seen[circuit_hash(make_circuit(family, n, seed))] = f"{family}::n{n}_s{seed}"
    return seen


def plan_jobs(states):
    jobs = []
    for key in sorted(states):
        family = key.split("::")[0]
        size = len(states[key].gates)
        for width in WIDTHS:
            avail = max(0, size - width + 1)
            if avail == 0:
                continue
            stride = max(1, math.ceil(avail / MAX_WINDOWS))
            for start in range(0, avail, stride):
                jobs.append({"cell": key, "family": family,
                             "width": width, "start": start, "stride": stride})
    return jobs


def phase_predict() -> int:
    states, census = build_states()
    old = e117_hashes()
    for row in census:
        row["e117_collision"] = old.get(row["qasm_sha256"], "")
    collisions = [r for r in census if r["e117_collision"]]
    write_csv(OUT / "new_circuits.csv", census, list(census[0].keys()))
    if collisions:
        raise SystemExit(f"abort: {len(collisions)} new circuits collide with E117")
    jobs = plan_jobs(states)
    print(f"[E125] new circuits {len(states)}, windows {len(jobs)}", flush=True)
    res = run(_predict_job, jobs, states, "predict")
    res.sort(key=lambda r: (r["cell"], r["width"], r["start"]))
    payload = {"experiment_id": "E125", "phase": "predict",
               "horizons": list(HORIZONS), "neutral_cap": NEUTRAL_CAP,
               "rule_scope": RULE_SCOPE, "migration_scope": MIGRATION_SCOPE,
               "windows": len(res), "rows": res}
    path = OUT / "predictions_new.json"
    write_json(path, payload)
    print("[E125] predictions sha256", sha256_file(path), flush=True)
    return 0


def phase_measure() -> int:
    path = OUT / "predictions_new.json"
    digest = sha256_file(path)
    seal = OUT / "predictions_new.sha256.txt"
    if not seal.exists():
        raise SystemExit("abort: no prediction seal file")
    recorded = seal.read_text(encoding="utf-8").split()[0]
    if recorded != digest:
        raise SystemExit("abort: prediction hash mismatch")
    if path.stat().st_mtime > time.time():
        raise SystemExit("abort: prediction not older than measurement start")
    frozen = json.loads(path.read_text(encoding="utf-8"))
    states, _ = build_states()
    jobs = plan_jobs(states)
    parts = run(_measure_job, jobs, states, "measure")
    rows = [r for p in parts for r in p]
    rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
    write_csv(OUT / "measurements_new.csv", rows, list(rows[0].keys()))
    print(f"[E125] measured {len(rows)} rows", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True,
                    choices=["predict", "measure", "seal"])
    args = ap.parse_args()
    if args.phase == "predict":
        return phase_predict()
    if args.phase == "seal":
        d = sha256_file(OUT / "predictions_new.json")
        with (OUT / "predictions_new.sha256.txt").open("w", encoding="utf-8",
                                                      newline="") as h:
            h.write(f"{d}  predictions_new.json\n")
        print(d)
        return 0
    return phase_measure()


if __name__ == "__main__":
    raise SystemExit(main())
