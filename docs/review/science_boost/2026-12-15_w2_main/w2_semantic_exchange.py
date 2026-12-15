"""E131 / Q-R31-1: does DF-7's certified first-escape depth survive the
replacement of the syntactic ``_commutes`` relation by a matrix semantic
commutation oracle?

The driver is self-contained: it builds its own BFS over landscape states and
its own exchange relation.  The only thing it reuses from the frozen engine is
(a) the Quartz rule matcher and (b) the pair rules -- both are *rewrite* rules
and are byte-identical between the two arms, so the exchange relation is the
single manipulated variable.  The syntactic arm's escape depth is cross
validated against the frozen engine on every sampled instance.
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
from collections import Counter, deque
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from qiskit import QuantumCircuit  # noqa: E402
from qiskit.quantum_info import Operator  # noqa: E402
from qiskit.circuit.library import (  # noqa: E402
    CXGate, CZGate, HGate, RXGate, RYGate, RZGate, SdgGate, SGate,
    SwapGate, TdgGate, TGate, XGate, YGate, ZGate,
)

from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    LandscapeAction, LandscapeState, StateGate, _action_semantically_equivalent,
    _commutes, _pair_actions, _quartz_actions, _quartz_index, _state_from_splice,
    search_landscape_horizons_compact, semantically_equivalent,
)

OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w2_main"
RULE_SCOPE = "e44_core_v1"
STATE_BUDGET = 20_000
TIME_BUDGET = 15.0
SEMANTIC_ATOL = 1e-9
HORIZONS = (2, 3)
WIDTHS = (6, 16)
WINDOWS_PER_CELL = 6
WALL_STOP_SECONDS = 540.0

_FIXED = {
    "h": HGate, "x": XGate, "y": YGate, "z": ZGate, "s": SGate, "sdg": SdgGate,
    "t": TGate, "tdg": TdgGate, "cx": CXGate, "cz": CZGate, "swap": SwapGate,
}
_ROT = {"rx": RXGate, "ry": RYGate, "rz": RZGate}


# --------------------------------------------------------------- semantic oracle
_UNIT_CACHE: dict[tuple, np.ndarray] = {}


def _gate_on_joint(gate: StateGate, joint: tuple[int, ...]) -> np.ndarray:
    """Exact unitary of ``gate`` on the joint qubit subspace ``joint`` (qiskit)."""
    key = (gate.name, gate.qubits, gate.angle, joint)
    cached = _UNIT_CACHE.get(key)
    if cached is not None:
        return cached
    index = {q: i for i, q in enumerate(joint)}
    circuit = QuantumCircuit(len(joint))
    if gate.name in _FIXED:
        operation = _FIXED[gate.name]()
    elif gate.name in _ROT:
        # angle=None is normalised to 0.0 exactly as the frozen engine does
        # (`gate.angle or 0.0`), so rz(None) and rz(0.0) are both the identity.
        operation = _ROT[gate.name](float(gate.angle or 0.0))
    else:
        raise ValueError(f"unsupported_gate:{gate.name}")
    circuit.append(operation, [index[q] for q in gate.qubits])
    matrix = Operator(circuit).data
    _UNIT_CACHE[key] = matrix
    return matrix


def semantic_commutes(left: StateGate, right: StateGate) -> bool:
    """True iff the two gates commute as operators on their joint subspace."""
    if set(left.qubits).isdisjoint(right.qubits):
        return True
    joint = tuple(sorted(set(left.qubits) | set(right.qubits)))
    u1 = _gate_on_joint(left, joint)
    u2 = _gate_on_joint(right, joint)
    return bool(np.max(np.abs(u1 @ u2 - u2 @ u1)) <= SEMANTIC_ATOL)


# ------------------------------------------------------------------ action sets
def _exchange_actions(state: LandscapeState, relation: Callable[[StateGate, StateGate], bool],
                      tag: str) -> list[LandscapeAction]:
    out: list[LandscapeAction] = []
    for location, (left, right) in enumerate(zip(state.gates, state.gates[1:])):
        if not relation(left, right):
            continue
        post = _state_from_splice(state, location, 2, (right, left))
        if post.state_hash == state.state_hash:
            continue  # swapping identical gates is a no-op listing
        out.append(LandscapeAction(
            rule_id=tag, family="structural_exchange_v1", location=location,
            binding="{}", pre_state_sha256=state.state_hash,
            post_state_sha256=post.state_hash, local_proof_hash=tag,
            post_state=post, cost_delta=0,
        ))
    return out


def _syntactic_relation(left: StateGate, right: StateGate) -> bool:
    return _commutes(left, right) is not None


def _children(state: LandscapeState, arm: str) -> list[LandscapeAction]:
    index = _quartz_index(RULE_LIBRARY, RULE_SCOPE)
    actions = _quartz_actions(state, index) + _pair_actions(state)
    if arm == "syn":
        actions += _exchange_actions(state, _syntactic_relation, "exchange.syntactic")
    else:
        actions += _exchange_actions(state, semantic_commutes, "exchange.semantic")
    dedup: dict[tuple, LandscapeAction] = {}
    for action in actions:
        dedup[action.sort_key] = action
    return sorted(dedup.values(), key=lambda a: a.sort_key)


# ------------------------------------------------------------------------- BFS
def bfs_escape(state: LandscapeState, arm: str, horizon: int,
               state_budget: int = STATE_BUDGET,
               time_budget: float = TIME_BUDGET) -> dict[str, Any]:
    """Own finite-horizon BFS.  Returns the first-escape depth and a witness."""
    start = time.perf_counter()
    deadline = start + time_budget
    states = {state.state_hash: state}
    dist = {state.state_hash: 0}
    parent: dict[str, tuple[str, LandscapeAction]] = {}
    queue = deque([state.state_hash])
    truncated = False
    reason = ""
    census = Counter()
    while queue:
        current_hash = queue.popleft()
        current = states[current_hash]
        depth = dist[current_hash]
        if depth >= horizon:
            continue
        if len(states) >= state_budget:
            truncated, reason = True, "state_budget"
            break
        if time.perf_counter() >= deadline:
            truncated, reason = True, "time_budget"
            break
        for action in _children(current, arm):
            if action.family == "structural_exchange_v1":
                left, right = current.gates[action.location], current.gates[action.location + 1]
                syn = _commutes(left, right) is not None
                sem = semantic_commutes(left, right)
                census["both" if (syn and sem) else ("syn_only" if syn else "sem_only")] += 1
            child = action.post_state_sha256
            if child in states:
                continue
            if len(states) >= state_budget:
                truncated, reason = True, "state_budget"
                break
            states[child] = action.post_state
            dist[child] = depth + 1
            parent[child] = (current_hash, action)
            queue.append(child)
        if truncated:
            break

    visible = {h: s for h, s in states.items() if dist[h] <= horizon}
    improving = [s for s in visible.values() if dist[s.state_hash] > 0 and s.cost < state.cost]
    escape = min(improving, key=lambda s: (dist[s.state_hash], s.state_hash), default=None)
    path: list[LandscapeAction] = []
    if escape is not None:
        cursor = escape.state_hash
        while cursor != state.state_hash:
            prev, action = parent[cursor]
            path.append(action)
            cursor = prev
        path.reverse()
    if truncated:
        status = "WITNESS_CERTIFIED_SEARCH_INCOMPLETE" if escape else "RESOURCE_BOUNDED_NO_WITNESS"
    else:
        status = "EXACT_ESCAPE" if escape else "EXACT_H_LOCAL_OPTIMUM"
    return {
        "arm": arm, "horizon": horizon, "status": status,
        "escape_depth": dist[escape.state_hash] if escape else None,
        "best_cost": min(s.cost for s in visible.values()),
        "baseline_cost": state.cost,
        "states_seen": len(visible),
        "resource_status": "TRUNCATED" if truncated else "COMPLETE",
        "resource_reason": reason,
        "census": dict(census),
        "path": path,
        "path_rules": [a.rule_id for a in path],
    }


def witness_is_sound(state: LandscapeState, path: Iterable[LandscapeAction]) -> bool:
    current = state
    for action in path:
        if not _action_semantically_equivalent(current, action, RULE_LIBRARY, RULE_SCOPE):
            return False
        current = action.post_state
    return current.cost < state.cost


# --------------------------------------------------------- minimal counterfamily
def _g(name: str, *qubits: int, angle: float | None = None) -> StateGate:
    return StateGate(name, tuple(qubits), angle)


MINIMAL_FAMILY = [
    ("A1_rz0_filler", 3, [_g("h", 0), _g("x", 1), _g("rz", 0, angle=0.0), _g("x", 2), _g("h", 0)]),
    ("A2_z_filler_control", 3, [_g("h", 0), _g("x", 1), _g("z", 0), _g("x", 2), _g("h", 0)]),
    ("B1_rz0_filler_155_2", 3, [_g("cx", 2, 1), _g("x", 2), _g("rz", 1, angle=0.0), _g("cx", 2, 0), _g("cx", 2, 1)]),
    ("B2_h_filler_155_2_certified", 3, [_g("cx", 2, 1), _g("x", 2), _g("h", 1), _g("cx", 2, 0), _g("cx", 2, 1)]),
    ("B3_rz_generic_filler_155_2", 3, [_g("cx", 2, 1), _g("x", 2), _g("rz", 1, angle=0.37), _g("cx", 2, 0), _g("cx", 2, 1)]),
]


def run_minimal_family() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, nq, gates in MINIMAL_FAMILY:
        state = LandscapeState(nq, tuple(gates))
        listing = " ".join(
            f"{g.name}({','.join(map(str, g.qubits))})" + (f"[{g.angle}]" if g.angle is not None else "")
            for g in gates
        )
        for horizon in (2, 3):
            syn = bfs_escape(state, "syn", horizon)
            sem = bfs_escape(state, "sem", horizon)
            engine = search_landscape_horizons_compact(
                state, RULE_LIBRARY, (horizon,), state_budget=STATE_BUDGET,
                rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET,
            )[str(horizon)]
            rows.append({
                "case": name, "listing": listing, "horizon": horizon,
                "status_syn": syn["status"], "status_sem": sem["status"],
                "depth_syn": syn["escape_depth"], "depth_sem": sem["escape_depth"],
                "depth_engine": engine.get("escape_depth"),
                "states_syn": syn["states_seen"], "states_sem": sem["states_seen"],
                "sem_only_pairs": sem["census"].get("sem_only", 0),
                "syn_only_pairs": sem["census"].get("syn_only", 0),
                "path_rules_sem": "|".join(sem["path_rules"]),
                "sem_witness_sound": int(witness_is_sound(state, sem["path"])) if sem["path"] else "",
                "engine_match": int(syn["escape_depth"] == engine.get("escape_depth")),
            })
    return rows


# ------------------------------------------------------------------ panel setup
def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_panel_states() -> dict[str, LandscapeState]:
    sys.path.insert(0, str(ROOT / "scripts"))
    from e107_effect_size_law import load_panel  # noqa: E402
    states, _rows = load_panel()
    return states


def pick_circuits(states: dict[str, LandscapeState]) -> list[str]:
    qasm = sorted(k for k in states if k.startswith("qasmbench::"))
    mqt = sorted(k for k in states if k.startswith("mqt::"))

    def spread(items: list[str], count: int) -> list[str]:
        if len(items) <= count:
            return items
        step = len(items) / count
        return [items[int(i * step)] for i in range(count)]

    return spread(qasm, 4) + spread(mqt, 4)


def build_jobs(states: dict[str, LandscapeState]) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    for key in pick_circuits(states):
        state = states[key]
        for width in WIDTHS:
            available = max(0, len(state.gates) - width + 1)
            if available <= 0:
                continue
            stride = max(1, math.ceil(available / WINDOWS_PER_CELL))
            for start in range(0, available, stride):
                if len([j for j in jobs if j["cell"] == key and j["width"] == width]) >= WINDOWS_PER_CELL:
                    break
                jobs.append({"cell": key, "width": width, "start": start,
                             "family": key.split("::", 1)[0]})
    return jobs


# ----------------------------------------------------------------- measurement
def evaluate(job: dict[str, Any], states: dict[str, LandscapeState]) -> list[dict[str, Any]]:
    state = window_state(states[job["cell"]], job["start"], job["width"])
    rows: list[dict[str, Any]] = []
    for horizon in HORIZONS:
        syn = bfs_escape(state, "syn", horizon)
        engine = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (horizon,), state_budget=STATE_BUDGET,
            rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET,
        )[str(horizon)]
        if syn["escape_depth"] == 1:
            # theorem: a root-level reducing action survives in the superset arm
            sem = {"status": syn["status"], "escape_depth": 1, "best_cost": syn["best_cost"],
                   "states_seen": "", "census": {}, "path": [], "path_rules": [],
                   "resource_status": "COMPLETE", "resource_reason": "",
                   "shortcut": "PROVABLE_DEPTH1"}
        else:
            sem = bfs_escape(state, "sem", horizon)
            sem["shortcut"] = ""
        rows.append({
            "cell": job["cell"], "family": job["family"], "width": job["width"],
            "start": job["start"], "horizon": horizon,
            "state_sha256": state.state_hash, "baseline_cost": state.cost,
            "status_syn": syn["status"], "status_sem": sem["status"],
            "resource_syn": syn["resource_status"], "resource_sem": sem["resource_status"],
            "depth_syn": syn["escape_depth"], "depth_sem": sem["escape_depth"],
            "depth_engine": engine.get("escape_depth"),
            "engine_match": int(syn["escape_depth"] == engine.get("escape_depth")),
            "best_cost_syn": syn["best_cost"], "best_cost_sem": sem["best_cost"],
            "states_syn": syn["states_seen"], "states_sem": sem["states_seen"],
            "sem_only_pairs": sem["census"].get("sem_only", 0),
            "syn_only_pairs": sem["census"].get("syn_only", 0),
            "both_pairs": sem["census"].get("both", 0),
            "shortcut": sem["shortcut"],
            "path_rules_syn": "|".join(syn["path_rules"]),
            "path_rules_sem": "|".join(sem["path_rules"]),
            "sem_witness_sound": int(witness_is_sound(state, sem["path"])) if sem["path"] else "",
        })
    return rows


def _worker(payload: tuple[dict[str, Any], dict[str, LandscapeState]]) -> list[dict[str, Any]]:
    job, states = payload
    return evaluate(job, states)


# ----------------------------------------------------------------------- output
def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--stage", default="all", choices=("minimal", "panel", "all"))
    parser.add_argument("--max-jobs", type=int, default=0)
    args = parser.parse_args()

    # confirmation gate: preregistration must verify before anything is measured
    recorded = (OUT / "protocol.sha256.txt").read_text(encoding="utf-8").strip().splitlines()
    for line in recorded:
        digest, name = line.split()
        if _sha256_file(OUT / name) != digest:
            raise SystemExit(f"preregistration_hash_mismatch:{name}")

    started = time.perf_counter()
    if args.stage in ("minimal", "all"):
        minimal = run_minimal_family()
        write_csv(OUT / "minimal_family.csv", minimal)
        print(f"[minimal] {len(minimal)} rows", flush=True)

    if args.stage in ("panel", "all"):
        states = load_panel_states()
        jobs = build_jobs(states)
        if args.max_jobs:
            jobs = jobs[: args.max_jobs]
        print(f"[panel] {len(jobs)} windows x {len(HORIZONS)} horizons", flush=True)
        rows: list[dict[str, Any]] = []
        if args.workers > 1:
            from concurrent.futures import ProcessPoolExecutor
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                payloads = [(job, states) for job in jobs]
                for index, result in enumerate(pool.map(_worker, payloads, chunksize=1)):
                    rows.extend(result)
                    if (index + 1) % 10 == 0:
                        print(f"[panel] {index + 1}/{len(jobs)}", flush=True)
                    if time.perf_counter() - started > WALL_STOP_SECONDS:
                        print("[panel] wall stop reached", flush=True)
                        break
        else:
            for index, job in enumerate(jobs):
                rows.extend(evaluate(job, states))
                if (index + 1) % 10 == 0:
                    print(f"[panel] {index + 1}/{len(jobs)}", flush=True)
                if time.perf_counter() - started > WALL_STOP_SECONDS:
                    print("[panel] wall stop reached", flush=True)
                    break
        rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
        write_csv(OUT / "per_instance.csv", rows)
        print(f"[panel] wrote {len(rows)} rows", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
