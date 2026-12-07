"""Round-30 W3 (external validity): blocked-gap census on real circuit windows.

Question
--------
`T-10'` states: an occurrence of a length-`L` rule pattern at positions
``p_1 < ... < p_L`` with gaps ``g_k = p_{k+1} - p_k - 1`` needs
``depth <= 1 + sum_k g_k * min(k, L-k)`` exchanges, PROVIDED every gate inside
gap ``k`` commutes with ``s_k`` and ``s_{k+1}``.

Round-30 controller finding: that hypothesis is NOT sufficient.  The minimal
counterexample ``H0 X1 Z0 X2 H0`` (pattern ``H0 X1 X2 H0``, ``L=4``,
``gaps=(0,1,0)``, ``H'=3``) satisfies the hypothesis but can never be closed,
because the gap gate has to leave the span and every route crosses an OUTER
pattern gate (``s_1`` or ``s_L``) with which it does not commute.

This script measures, on the *existing frozen window panels*, how often that
situation occurs.  It is pure enumeration -- no search, no engine run.

Operational definitions (preregistered in protocol.json)
--------------------------------------------------------
* window = the same ``(panel, circuit, width, start)`` cells as
  ``data/v18/e107_effect_size_law/window_effect.csv`` (regenerated from the
  hash-pinned instances with the e107 pipeline; the regenerated cell set is
  cross-checked against the frozen CSV).
* occurrence = an injective template->actual qubit map plus strictly
  increasing positions ``p_1<...<p_L`` such that every source operation of a
  distinct ``e44_core_v1`` Quartz source pattern with ``L>=3`` matches the
  listing gate at that position (ordered qubits, consistent parameter labels).
  Occurrences are NOT required to be contiguous -- that is the whole point.
* hypothesis_holds = for every gap ``k`` with ``g_k>0``, every gate in the gap
  commutes (engine relation ``_commutes``) with ``s_k`` and ``s_{k+1}``.
* left_open(k)  = every gate in gap ``k`` commutes with every ``s_j``, ``j<=k``.
* right_open(k) = every gate in gap ``k`` commutes with every ``s_j``, ``j>=k+1``.
* gap_blocked(k) = ``g_k>0`` and not left_open(k) and not right_open(k).
* occurrence_blocked = hypothesis_holds and some gap_blocked(k).

Nothing is filtered: every window cell of the frozen panel is a row.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY,
    _strip_terminal_nonunitary,
    normalize_circuit,
    state_from_circuit,
)
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from src.equivalence import certify_equivalence  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    _commutes,
    filter_rule_scope,
    load_rule_library,
    normalize_angle,
    angles_equal,
    rule_source_length,
)

EXPERIMENT_ID = "W3_BLOCKED_GAP_CENSUS_2026_12_07"
OUT = Path(__file__).resolve().parent
QASMBENCH_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"
MQT_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-06_mqt_second_panel"
FROZEN_E107 = ROOT / "data" / "v18" / "e107_effect_size_law" / "window_effect.csv"
RULE_SCOPE = "e44_core_v1"
WIDTHS = (4, 6, 8, 16, 32)
MAX_WINDOWS_PER_WIDTH = 240
OCCURRENCE_CAP = 200_000  # preregistered safety cap; truncation is reported, never silent


# ------------------------------------------------------------------ utilities
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


# ------------------------------------------------------- rule pattern indexing
def build_patterns() -> list[dict[str, Any]]:
    """Distinct L>=3 source patterns inside the declared certification scope."""
    quartz, _ = load_rule_library(RULE_LIBRARY)
    core = filter_rule_scope(quartz, RULE_SCOPE)
    by_ops: dict[str, dict[str, Any]] = {}
    for rule in core:
        if rule_source_length(rule) < 3:
            continue
        source = rule["source"]
        key = source["serialized_ops"]
        entry = by_ops.get(key)
        if entry is None:
            ops = [
                {
                    "name": op["name"],
                    "qubits": tuple(int(q) for q in op["qubits"]),
                    "params": tuple(op.get("params", [])),
                }
                for op in source["operations"]
            ]
            used = sorted({q for op in ops for q in op["qubits"]})
            by_ops[key] = {
                "serialized_ops": key,
                "L": len(ops),
                "ops": ops,
                "used_template_qubits": tuple(used),
                "rule_ids": [],
            }
            entry = by_ops[key]
        entry["rule_ids"].append(rule["rule_id"])
    return [by_ops[key] for key in sorted(by_ops)]


# ------------------------------------------------------------------- matching
def enumerate_occurrences(gates: list[Any], pattern: dict[str, Any], num_qubits: int):
    """Yield ``(positions, mapping)`` for every matching occurrence."""
    ops = pattern["ops"]
    used = pattern["used_template_qubits"]
    for assignment in itertools.permutations(range(num_qubits), len(used)):
        mapping = dict(zip(used, assignment))
        candidates: list[list[int]] = []
        possible = True
        for op in ops:
            wanted = tuple(mapping[q] for q in op["qubits"])
            positions = [
                index for index, gate in enumerate(gates)
                if gate.name == op["name"] and tuple(gate.qubits) == wanted
            ]
            if not positions:
                possible = False
                break
            candidates.append(positions)
        if not possible:
            continue
        yield from _dfs(gates, ops, candidates, 0, -1, [], {})


def _dfs(gates, ops, candidates, depth, last, chosen, params):
    if depth == len(ops):
        yield tuple(chosen), None
        return
    op = ops[depth]
    for position in candidates[depth]:
        if position <= last:
            continue
        gate = gates[position]
        next_params = dict(params)
        ok = True
        for label in op["params"]:
            if gate.angle is None:
                ok = False
                break
            value = normalize_angle(gate.angle)
            if label in next_params and not angles_equal(next_params[label], value):
                ok = False
                break
            next_params[label] = value
        if not ok:
            continue
        chosen.append(position)
        yield from _dfs(gates, ops, candidates, depth + 1, position, chosen, next_params)
        chosen.pop()


def classify(gates: list[Any], positions: tuple[int, ...]) -> dict[str, Any]:
    """Apply the preregistered hypothesis / blocking definitions.

    ``gap_blocked`` uses the per-gate route test: a gap is clearable when every
    gate inside it has at least one open route (left = past ``s_1..s_k``,
    right = past ``s_{k+1}..s_L``); gates may leave on different sides.  A gap is
    blocked when some gate has neither route open.  The stricter "move the whole
    block to one side" test is also reported as ``block_move_blocked``.
    """
    L = len(positions)
    pattern_gates = [gates[p] for p in positions]
    gaps = [positions[k + 1] - positions[k] - 1 for k in range(L - 1)]
    hypothesis = True
    gap_rows = []
    for k in range(L - 1):
        if gaps[k] == 0:
            gap_rows.append({"k": k + 1, "g": 0, "blocked": False,
                             "block_move_blocked": False, "near_side_blocked": False,
                             "forced_side": False})
            continue
        inside = gates[positions[k] + 1: positions[k + 1]]
        left = pattern_gates[: k + 1]
        right = pattern_gates[k + 1:]
        for gate in inside:
            if _commutes(gate, pattern_gates[k]) is None or _commutes(gate, pattern_gates[k + 1]) is None:
                hypothesis = False
        per_gate_left = [all(_commutes(gate, s) is not None for s in left) for gate in inside]
        per_gate_right = [all(_commutes(gate, s) is not None for s in right) for gate in inside]
        blocked = any(not lo and not ro for lo, ro in zip(per_gate_left, per_gate_right))
        block_move_blocked = not (all(per_gate_left) or all(per_gate_right))
        forced_side = all(per_gate_left) != all(per_gate_right)
        # the side the T-10' upper bound actually uses: min(k, L-k)
        nearer_left = (k + 1) <= (L - (k + 1))
        near_side_blocked = not (all(per_gate_left) if nearer_left else all(per_gate_right))
        gap_rows.append({"k": k + 1, "g": gaps[k], "blocked": blocked,
                         "block_move_blocked": block_move_blocked,
                         "near_side_blocked": near_side_blocked,
                         "forced_side": forced_side})
    blocked_gaps = [row["k"] for row in gap_rows if row["blocked"]]
    near_blocked_gaps = [row["k"] for row in gap_rows if row["near_side_blocked"]]
    H_prime = 1 + sum(gaps[k] * min(k + 1, L - (k + 1)) for k in range(L - 1))
    return {
        "L": L,
        "gaps": gaps,
        "hypothesis_holds": hypothesis,
        "blocked_gaps": blocked_gaps,
        "near_side_blocked_gaps": near_blocked_gaps,
        "occurrence_blocked": bool(hypothesis and blocked_gaps),
        "occurrence_near_side_blocked": bool(hypothesis and near_blocked_gaps),
        "occurrence_block_move_blocked": bool(hypothesis and any(r["block_move_blocked"] for r in gap_rows)),
        "occurrence_forced_side": bool(hypothesis and any(r["forced_side"] for r in gap_rows)),
        "H_prime": H_prime,
    }


# ------------------------------------------------------------------ panel load
def load_qasm(path: Path):
    from qiskit import qasm2
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.lstrip().startswith("404"):
        return None, "HTTP_404_BODY"
    try:
        return qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), ""
    except Exception as exc:  # noqa: BLE001 - refusals stay as rows
        return None, f"PARSE_FAIL:{type(exc).__name__}"


def barrier_free(circuit):
    from qiskit import QuantumCircuit
    out = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)
    for instruction in circuit.data:
        if instruction.operation.name == "barrier":
            continue
        out.append(instruction.operation, instruction.qubits, instruction.clbits)
    return out


def state_of(path: Path):
    circuit, error = load_qasm(path)
    if circuit is None:
        return None, error
    normalized, meta = normalize_circuit(circuit)
    variant = "as_downloaded"
    if normalized is None and "barrier" in str(meta.get("reason", "")):
        normalized, meta = normalize_circuit(barrier_free(circuit))
        variant = "barrier_stripped"
    if normalized is None:
        return None, f"UNSUPPORTED:{meta.get('reason', '')}"
    stripped, _, _ = _strip_terminal_nonunitary(circuit)
    source = stripped if variant == "as_downloaded" else barrier_free(stripped)
    certificate = certify_equivalence(source, normalized)
    status = str(getattr(certificate.status, "value", certificate.status))
    if status != "verified_equivalent":
        return None, f"EQUIVALENCE_NOT_VERIFIED:{status}"
    return state_from_circuit(normalized), ""


def load_panel() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    states: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    with (QASMBENCH_PKG / "census_circuit.csv").open(encoding="utf-8", newline="") as handle:
        passed = [row["circuit"] for row in csv.DictReader(handle) if row.get("status") == "PASS"]
    for name in sorted(set(passed)):
        path = QASMBENCH_PKG / "instances" / f"{name}.qasm"
        state, error = state_of(path)
        rows.append({"panel": "qasmbench", "circuit": name, "status": "PASS" if state is not None else "REFUSED", "reason": error})
        if state is not None:
            states[f"qasmbench::{name}"] = state
    for path in sorted(MQT_PKG.glob("instances/*.qasm")):
        state, error = state_of(path)
        rows.append({"panel": "mqt", "circuit": path.stem, "status": "PASS" if state is not None else "REFUSED", "reason": error})
        if state is not None:
            states[f"mqt::{path.stem}"] = state
    return states, rows


def plan_jobs(states: dict[str, Any]) -> list[tuple[str, int, int]]:
    jobs: list[tuple[str, int, int]] = []
    for key in sorted(states):
        size = len(states[key].gates)
        for width in WIDTHS:
            available = max(0, size - width + 1)
            if available == 0:
                continue
            stride = max(1, math.ceil(available / MAX_WINDOWS_PER_WIDTH))
            for start in range(0, available, stride):
                jobs.append((key, width, start))
    return jobs


# --------------------------------------------------------------------- worker
_W: dict[str, Any] = {}


def _init_worker() -> None:
    _W["patterns"] = build_patterns()


def census_cell(job: tuple[str, int, int]) -> dict[str, Any]:
    key, width, start = job
    state = _W["states"][key]
    window = window_state(state, start, width)
    gates = list(window.gates)
    patterns = _W["patterns"]
    n_occ = 0
    n_hyp = 0
    n_blocked = 0
    n_near_blocked = 0
    n_block_move_blocked = 0
    n_forced_side = 0
    n_contiguous = 0
    n_l4_middle_gap = 0
    n_l4_middle_gap_hyp = 0
    n_hyp_with_gap = 0
    truncated = 0
    first_blocked = ""
    max_L = 0
    for pattern in patterns:
        if n_occ >= OCCURRENCE_CAP:
            truncated = 1
            break
        for positions, _mapping in enumerate_occurrences(gates, pattern, window.num_qubits):
            n_occ += 1
            if n_occ > OCCURRENCE_CAP:
                truncated = 1
                break
            info = classify(gates, positions)
            max_L = max(max_L, info["L"])
            has_gap = any(g > 0 for g in info["gaps"])
            if not has_gap:
                n_contiguous += 1
            if info["L"] == 4 and info["gaps"][1] > 0:
                n_l4_middle_gap += 1
            if info["hypothesis_holds"]:
                n_hyp += 1
                if has_gap:
                    n_hyp_with_gap += 1
                if info["L"] == 4 and info["gaps"][1] > 0:
                    n_l4_middle_gap_hyp += 1
                if info["occurrence_near_side_blocked"]:
                    n_near_blocked += 1
                if info["occurrence_block_move_blocked"]:
                    n_block_move_blocked += 1
                if info["occurrence_forced_side"]:
                    n_forced_side += 1
                if info["occurrence_blocked"]:
                    n_blocked += 1
                    if not first_blocked:
                        first_blocked = (
                            f"{pattern['serialized_ops']}@{list(positions)}"
                            f"|L={info['L']}|gaps={info['gaps']}|blocked_gaps={info['blocked_gaps']}"
                        )
        if truncated:
            break
    panel, circuit = key.split("::", 1)
    return {
        "panel": panel,
        "circuit": circuit,
        "window_width": width,
        "window_start": start,
        "window_gate_count": len(gates),
        "num_qubits": window.num_qubits,
        "l3plus_occurrences": n_occ,
        "contiguous_occurrences": n_contiguous,
        "hypothesis_holds_occurrences": n_hyp,
        "hypothesis_holds_with_gap_occurrences": n_hyp_with_gap,
        "l4_middle_gap_occurrences": n_l4_middle_gap,
        "l4_middle_gap_hypothesis_holds": n_l4_middle_gap_hyp,
        "blocked_occurrences": n_blocked,
        "near_side_blocked_occurrences": n_near_blocked,
        "block_move_blocked_occurrences": n_block_move_blocked,
        "forced_side_occurrences": n_forced_side,
        "has_forced_side": int(n_forced_side > 0),
        "has_l3plus": int(n_occ > 0),
        "has_hypothesis_holds": int(n_hyp > 0),
        "has_hypothesis_holds_with_gap": int(n_hyp_with_gap > 0),
        "has_l4_middle_gap_hypothesis_holds": int(n_l4_middle_gap_hyp > 0),
        "has_blocked": int(n_blocked > 0),
        "has_near_side_blocked": int(n_near_blocked > 0),
        "max_pattern_L": max_L,
        "occurrence_cap_truncated": truncated,
        "first_blocked_witness": first_blocked,
    }


def _census_chunk(payload):
    jobs, states = payload
    _W["patterns"] = build_patterns()
    _W["states"] = states
    return [census_cell(job) for job in jobs]


# ------------------------------------------------------------------ self check
def self_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    patterns = build_patterns()
    checks.append({
        "name": "pattern_count",
        "expected": ">0",
        "observed": len(patterns),
        "ok": len(patterns) > 0,
    })

    from src.optimisation.certified_landscape import StateGate

    target_ops = ('[{"name":"cx","params":[],"qubits":[0,1]},{"name":"cx","params":[],"qubits":[1,0]},'
                  '{"name":"h","params":[],"qubits":[0]},{"name":"cx","params":[],"qubits":[0,1]}]')
    target = [p for p in patterns if p["serialized_ops"] == target_ops]
    # in-scope analogue of the controller's minimal counterexample:
    # pattern cx(0,1) cx(1,0) h(0) cx(0,1) with filler z(1) in the middle gap.
    # z(1) commutes with cx(1,0) (control) and with h(0) (disjoint) -> hypothesis holds;
    # it does NOT commute with the outer gates cx(0,1) (target) -> both routes closed.
    listing = [
        StateGate("cx", (0, 1), None),
        StateGate("cx", (1, 0), None),
        StateGate("z", (1,), None),
        StateGate("h", (0,), None),
        StateGate("cx", (0, 1), None),
    ]
    found = None
    if target:
        for positions, _m in enumerate_occurrences(listing, target[0], 2):
            if positions == (0, 1, 3, 4):
                found = classify(listing, positions)
    checks.append({
        "name": "in_scope_counterexample_detected",
        "expected": {"hypothesis_holds": True, "occurrence_blocked": True, "H_prime": 3},
        "observed": None if found is None else {
            "hypothesis_holds": found["hypothesis_holds"],
            "occurrence_blocked": found["occurrence_blocked"],
            "H_prime": found["H_prime"],
        },
        "ok": bool(found and found["hypothesis_holds"] and found["occurrence_blocked"] and found["H_prime"] == 3),
    })
    # the 543-sample special case: a filler on a fresh auxiliary qubit commutes with everything
    listing2 = [
        StateGate("cx", (0, 1), None),
        StateGate("cx", (1, 0), None),
        StateGate("h", (2,), None),
        StateGate("h", (0,), None),
        StateGate("cx", (0, 1), None),
    ]
    found2 = None
    if target:
        for positions, _m in enumerate_occurrences(listing2, target[0], 3):
            if positions == (0, 1, 3, 4):
                found2 = classify(listing2, positions)
    checks.append({
        "name": "all_commuting_filler_not_blocked",
        "expected": {"hypothesis_holds": True, "occurrence_blocked": False},
        "observed": None if found2 is None else {
            "hypothesis_holds": found2["hypothesis_holds"],
            "occurrence_blocked": found2["occurrence_blocked"],
        },
        "ok": bool(found2 and found2["hypothesis_holds"] and not found2["occurrence_blocked"]),
    })

    # structural claim used in notes.md: inside e44_core_v1 (source length <= 4)
    # blocking is impossible for L=3 and, for L=4, only at the middle gap k=2.
    names1 = ("h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz")
    candidates = [StateGate(n, (q,), 0.5 if n in ("rx", "ry", "rz") else None)
                  for q in range(3) for n in names1]
    candidates += [StateGate(n, (a, b), None)
                   for a, b in itertools.permutations(range(3), 2) for n in ("cx", "cz")]
    candidates += [StateGate("swap", (a, b), None)
                   for a, b in itertools.combinations(range(3), 2)]
    l3_violations = 0
    l3_tested = 0
    for pattern in patterns:
        if pattern["L"] != 3:
            continue
        ops = pattern["ops"]
        base = [StateGate(o["name"], o["qubits"], 0.5 if o["params"] else None) for o in ops]
        for gap_index in (0, 1):
            for gate in candidates:
                listing3 = base[:gap_index + 1] + [gate] + base[gap_index + 1:]
                positions = tuple(range(0, gap_index + 1)) + tuple(range(gap_index + 2, 4))
                info = classify(listing3, positions)
                l3_tested += 1
                if info["occurrence_blocked"]:
                    l3_violations += 1
    checks.append({
        "name": "l3_never_blocked",
        "expected": {"violations": 0},
        "observed": {"violations": l3_violations, "tested": l3_tested},
        "ok": l3_violations == 0 and l3_tested > 0,
    })
    return checks


# ------------------------------------------------------------------------ main
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--limit", type=int, default=0, help="debug: first N cells only")
    args = parser.parse_args()

    checks = self_checks()
    states, panel_rows = load_panel()
    jobs = plan_jobs(states)
    if args.limit:
        jobs = jobs[: args.limit]

    # cross-check the regenerated cell set against the frozen e107 CSV
    frozen_cells: set[tuple[str, str, int, int]] = set()
    with FROZEN_E107.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            frozen_cells.add((row["panel"], row["circuit"], int(row["window_width"]), int(row["window_start"])))
    regen_cells = {(key.split("::", 1)[0], key.split("::", 1)[1], width, start) for key, width, start in jobs}
    checks.append({
        "name": "frozen_e107_cell_set_match",
        "expected": len(frozen_cells),
        "observed": len(regen_cells),
        "missing": len(frozen_cells - regen_cells),
        "extra": len(regen_cells - frozen_cells),
        "ok": frozen_cells == regen_cells or bool(args.limit),
    })

    # group jobs by circuit so each worker rebuilds one state
    by_circuit: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for job in jobs:
        by_circuit[job[0]].append(job)
    payloads = [(by_circuit[key], {key: states[key]}) for key in sorted(by_circuit)]

    rows: list[dict[str, Any]] = []
    if args.workers <= 1:
        for payload in payloads:
            rows.extend(_census_chunk(payload))
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for chunk in pool.map(_census_chunk, payloads):
                rows.extend(chunk)
    rows.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"], r["window_start"]))

    fields = list(rows[0].keys()) if rows else []
    write_csv(OUT / "blocked_gap_census.csv", rows, fields)

    total = len(rows)
    with_l3 = sum(r["has_l3plus"] for r in rows)
    with_hyp = sum(r["has_hypothesis_holds"] for r in rows)
    with_blocked = sum(r["has_blocked"] for r in rows)
    summary = {
        "experiment_id": EXPERIMENT_ID,
        "rule_scope": RULE_SCOPE,
        "windows": total,
        "windows_with_l3plus_occurrence": with_l3,
        "windows_with_hypothesis_holds": with_hyp,
        "windows_with_blocked_occurrence": with_blocked,
        "share_blocked_of_all_windows": (with_blocked / total) if total else 0.0,
        "share_blocked_of_l3plus_windows": (with_blocked / with_l3) if with_l3 else 0.0,
        "occurrences_total": sum(r["l3plus_occurrences"] for r in rows),
        "occurrences_hypothesis_holds": sum(r["hypothesis_holds_occurrences"] for r in rows),
        "occurrences_hypothesis_holds_with_gap": sum(r["hypothesis_holds_with_gap_occurrences"] for r in rows),
        "occurrences_l4_middle_gap": sum(r["l4_middle_gap_occurrences"] for r in rows),
        "occurrences_l4_middle_gap_hypothesis_holds": sum(r["l4_middle_gap_hypothesis_holds"] for r in rows),
        "occurrences_blocked": sum(r["blocked_occurrences"] for r in rows),
        "occurrences_near_side_blocked": sum(r["near_side_blocked_occurrences"] for r in rows),
        "occurrences_block_move_blocked": sum(r["block_move_blocked_occurrences"] for r in rows),
        "occurrences_forced_side": sum(r["forced_side_occurrences"] for r in rows),
        "windows_with_forced_side": sum(r["has_forced_side"] for r in rows),
        "occurrences_contiguous": sum(r["contiguous_occurrences"] for r in rows),
        "windows_with_hypothesis_holds_with_gap": sum(r["has_hypothesis_holds_with_gap"] for r in rows),
        "windows_with_l4_middle_gap_hypothesis_holds": sum(r["has_l4_middle_gap_hypothesis_holds"] for r in rows),
        "windows_with_near_side_blocked": sum(r["has_near_side_blocked"] for r in rows),
        "windows_cap_truncated": sum(r["occurrence_cap_truncated"] for r in rows),
        "by_panel": {},
        "by_width": {},
        "by_circuit": {},
        "panel_rows": panel_rows,
        "self_checks": checks,
        "self_check_failures": [c["name"] for c in checks if not c["ok"]],
        "inputs": {
            "rule_library": RULE_LIBRARY.relative_to(ROOT).as_posix(),
            "rule_library_sha256": sha256_file(RULE_LIBRARY),
            "frozen_e107_window_effect_sha256": sha256_file(FROZEN_E107),
            "qasmbench_manifest_sha256": sha256_file(QASMBENCH_PKG / "MANIFEST.json"),
            "mqt_manifest_sha256": sha256_file(MQT_PKG / "MANIFEST.json"),
        },
        "definitions": {
            "hypothesis_holds": "every gate inside gap k commutes (engine _commutes) with s_k and s_{k+1}",
            "left_open": "every gate inside gap k commutes with every s_j, j<=k",
            "right_open": "every gate inside gap k commutes with every s_j, j>=k+1",
            "occurrence_blocked": "hypothesis_holds and some gap has neither route open",
            "occurrence_cap": OCCURRENCE_CAP,
        },
    }
    for name, key in (("by_panel", "panel"), ("by_width", "window_width"), ("by_circuit", "circuit")):
        buckets: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            buckets[row[key]].append(row)
        for bucket in sorted(buckets, key=lambda v: (str(type(v)), v)):
            group = buckets[bucket]
            l3 = sum(r["has_l3plus"] for r in group)
            blocked = sum(r["has_blocked"] for r in group)
            summary[name][str(bucket)] = {
                "windows": len(group),
                "windows_with_l3plus": l3,
                "windows_with_blocked": blocked,
                "share_blocked_of_windows": blocked / len(group),
                "share_blocked_of_l3plus": (blocked / l3) if l3 else 0.0,
                "occurrences_blocked": sum(r["blocked_occurrences"] for r in group),
            }
    write_json(OUT / "census_summary.json", summary)
    print(json.dumps({k: summary[k] for k in (
        "windows", "windows_with_l3plus_occurrence", "windows_with_hypothesis_holds",
        "windows_with_hypothesis_holds_with_gap",
        "windows_with_l4_middle_gap_hypothesis_holds",
        "windows_with_blocked_occurrence", "windows_with_near_side_blocked",
        "share_blocked_of_all_windows", "share_blocked_of_l3plus_windows",
        "occurrences_total", "occurrences_hypothesis_holds",
        "occurrences_hypothesis_holds_with_gap",
        "occurrences_l4_middle_gap_hypothesis_holds",
        "occurrences_blocked", "occurrences_near_side_blocked",
        "occurrences_forced_side", "windows_with_forced_side",
        "windows_cap_truncated", "self_check_failures")}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
