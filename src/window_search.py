"""Window-local search and neutral-prefix closure helpers for certified peephole search.

This module collects the small, reusable routines that previously lived inside
one-off experiment drivers (E45/E46/E56/E107) so library users and ``qreach`` can
call them directly from ``src`` without importing experiment scripts:

* unitary-core QASM normalisation and ``LandscapeState`` construction;
* contiguous window slicing and deterministic window grids;
* the greedy / neutral-prefix closure saving predictor;
* the D13-corrected commutation-closure exposable-pair criterion;
* replaying window-level search certificates from raw QASM inputs.
"""

from __future__ import annotations

import json
import math
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from qiskit import QuantumCircuit, qasm2, transpile

from src.equivalence import certify_equivalence
from src.optimisation.certified_landscape import (
    ANGLE_TOLERANCE,
    LandscapeState,
    StateGate,
    _commutes,
    filter_rule_scope,
    iter_legal_actions,
    load_rule_library,
    normalize_angle,
    rule_source_length,
    search_landscape_horizons_compact,
    state_from_spec,
)

NAM_BASIS = ("h", "x", "rz", "cx")
DEFAULT_RULE_LIBRARY = Path("data") / "rules" / "quartz_rule_library.json"
DEFAULT_RULE_SCOPE = "e44_core_v1"
DEFAULT_WINDOW_WIDTHS = (4, 6, 8, 16, 32)
DEFAULT_HORIZONS = (2, 3)
DEFAULT_NEUTRAL_CAP = 64
DEFAULT_STATE_BUDGET = 20_000
DEFAULT_TIME_BUDGET_SECONDS = 30.0
DEFAULT_MAX_WINDOWS_PER_WIDTH = 240
CLOSURE_MAX_D = 512

SELF_INVERSE = frozenset({"h", "x", "y", "z", "cx", "cz", "swap"})
PAIR_ROTATIONS = frozenset({"rx", "ry", "rz"})

# Directories of the curated benchmark panels relative to a repository root.
PANEL_QASM_DIRS = {
    "qasmbench": Path("data") / "benchmarks" / "qasmbench_panel" / "instances",
    "mqt": Path("data") / "benchmarks" / "mqt_panel" / "instances",
}


# ------------------------------------------------------------------ QASM I/O
def _strip_terminal_nonunitary(
    circuit: QuantumCircuit,
) -> tuple[QuantumCircuit, dict[str, int], str | None]:
    """Strip only trailing measurements/barriers; refuse mid-circuit non-unitary ops."""

    names = [instruction.operation.name for instruction in circuit.data]
    measurement_positions = [i for i, name in enumerate(names) if name == "measure"]
    reset_positions = [i for i, name in enumerate(names) if name == "reset"]
    dynamic_names = {"if_else", "while_loop", "for_loop", "switch_case", "initialize", "store"}
    blockers: list[str] = []
    if reset_positions:
        blockers.append("reset")
    if any(name in dynamic_names for name in names):
        blockers.extend(sorted({name for name in names if name in dynamic_names}))
    if any(
        instruction.clbits for instruction in circuit.data
        if instruction.operation.name != "measure"
    ):
        blockers.append("classical_operands")
    if measurement_positions:
        last_non_measure = max(
            (i for i, name in enumerate(names) if name != "measure"), default=-1
        )
        if any(i < last_non_measure for i in measurement_positions):
            blockers.append("mid_circuit_measurement")
    counts = {
        "measurement_count": len(measurement_positions),
        "reset_count": len(reset_positions),
        "barrier_count": sum(name == "barrier" for name in names),
    }
    if blockers:
        return circuit, counts, ";".join(sorted(set(blockers)))

    stripped = circuit.remove_final_measurements(inplace=False)
    if any(instruction.operation.name == "measure" for instruction in stripped.data):
        return circuit, counts, "terminal_measurement_removal_failed"
    while stripped.data and stripped.data[-1].operation.name == "barrier":
        stripped.data.pop()
    return stripped, counts, None


def normalize_circuit(source: QuantumCircuit) -> tuple[QuantumCircuit | None, dict[str, Any]]:
    """Translate to the fixed ``h/x/rz/cx`` basis with deterministic Qiskit settings."""

    stripped, counts, blocker = _strip_terminal_nonunitary(source)
    if blocker:
        return None, {**counts, "status": "UNSUPPORTED_INPUT", "reason": blocker}
    try:
        normalized = transpile(
            stripped,
            basis_gates=list(NAM_BASIS),
            optimization_level=0,
            layout_method="trivial",
            routing_method="basic",
            seed_transpiler=0,
        )
    except Exception as exc:  # noqa: BLE001
        return None, {
            **counts,
            "status": "UNSUPPORTED_INPUT",
            "reason": f"basis_translation:{type(exc).__name__}",
        }
    unsupported = sorted(
        {instruction.operation.name for instruction in normalized.data} - set(NAM_BASIS)
    )
    if unsupported:
        return None, {
            **counts,
            "status": "UNSUPPORTED_INPUT",
            "reason": f"post_basis_operations:{unsupported}",
        }
    return normalized, {
        **counts,
        "status": "PASS",
        "reason": "",
        "source_gate_count": int(source.size()),
        "stripped_gate_count": int(stripped.size()),
        "normalized_gate_count": int(normalized.size()),
    }


def state_from_circuit(circuit: QuantumCircuit) -> LandscapeState:
    """Convert a circuit already in ``NAM_BASIS`` to a ``LandscapeState``."""

    operations = []
    for instruction in circuit.data:
        name = instruction.operation.name
        qubits = [circuit.find_bit(q).index for q in instruction.qubits]
        params = [] if name in {"h", "x", "cx"} else [float(instruction.operation.params[0])]
        operations.append({"name": name, "qubits": qubits, "params": params})
    return LandscapeState(
        circuit.num_qubits,
        tuple(
            gate
            for gate in state_from_spec(
                {"num_qubits": circuit.num_qubits, "operations": operations}
            ).gates
        ),
    )


def _barrier_free(circuit: QuantumCircuit) -> QuantumCircuit:
    out = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)
    for instruction in circuit.data:
        if instruction.operation.name != "barrier":
            out.append(instruction.operation, instruction.qubits, instruction.clbits)
    return out


def load_qasm_state(path: Path) -> tuple[LandscapeState | None, str]:
    """Load a QASM file into a ``LandscapeState`` under the certified unitary contract.

    Returns ``(state, "")`` on success or ``(None, reason)`` when the file cannot
    be parsed, falls outside unitary scope, or fails equivalence certification.
    """

    path = Path(path)
    if not path.is_file():
        return None, "MISSING_QASM"
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.lstrip().startswith("404"):
        return None, "HTTP_404_BODY"
    try:
        circuit = qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    except Exception as exc:  # noqa: BLE001
        return None, f"PARSE_FAIL:{type(exc).__name__}"
    normalized, meta = normalize_circuit(circuit)
    variant = "as_downloaded"
    if normalized is None and "barrier" in str(meta.get("reason", "")):
        normalized, meta = normalize_circuit(_barrier_free(circuit))
        variant = "barrier_stripped"
    if normalized is None:
        return None, f"UNSUPPORTED:{meta.get('reason', '')}"
    stripped, _, blocker = _strip_terminal_nonunitary(circuit)
    if blocker:
        return None, f"UNSUPPORTED:{blocker}"
    source = stripped if variant == "as_downloaded" else _barrier_free(stripped)
    certificate = certify_equivalence(source, normalized)
    status = str(getattr(certificate.status, "value", certificate.status))
    if status != "verified_equivalent":
        return None, f"EQUIVALENCE_NOT_VERIFIED:{status}"
    return state_from_circuit(normalized), ""


# ------------------------------------------------------------------ windows
def window_starts(
    gate_count: int, width: int, max_windows: int = DEFAULT_MAX_WINDOWS_PER_WIDTH
) -> list[int]:
    """Deterministic result-blind window start positions (stride = ceil(available / cap))."""

    if width < 1 or max_windows < 1:
        raise ValueError("width_and_max_windows_must_be_positive")
    available = max(0, gate_count - width + 1)
    if available == 0:
        return []
    stride = max(1, math.ceil(available / max_windows))
    return list(range(0, available, stride))


def window_state(state: LandscapeState, start: int, width: int) -> LandscapeState:
    """Return the contiguous slice ``[start, start + width)`` as a standalone state.

    A window is evaluated independently of the rest of the circuit: actions that
    cross the slice boundary are not visible inside the window.
    """

    if start < 0 or width < 1 or start + width > len(state.gates):
        raise ValueError(f"window_out_of_bounds:{start},{width},{len(state.gates)}")
    return LandscapeState(state.num_qubits, state.gates[start : start + width]).normalized()


# ------------------------------------------------------- closure predictor
@lru_cache(maxsize=16)
def _rule_index(
    rule_library: Path, rule_scope: str
) -> tuple[dict[str, int], dict[str, str]]:
    quartz, _ = load_rule_library(Path(rule_library))
    scoped = filter_rule_scope(quartz, rule_scope)
    lengths: dict[str, int] = {}
    families: dict[str, str] = {}
    for rule in scoped:
        rule_id = rule["rule_id"]
        declared = int(rule["source_gate_count"])
        if declared != rule_source_length(rule):
            raise ValueError(f"rule_source_length_mismatch:{rule_id}")
        lengths[rule_id] = declared
        families[rule_id] = str(rule.get("rule_family", "quartz_v1"))
    return lengths, families


def _reducing_best(
    node: LandscapeState, rule_library: Path, rule_scope: str
) -> tuple[int, list[tuple[str, int, str]], Any] | None:
    best: tuple[tuple[int, int, str], Any] | None = None
    for action in iter_legal_actions(node, rule_library, rule_scope):
        if action.cost_delta >= 0:
            continue
        key = (action.cost_delta, action.location, action.rule_id)
        if best is None or key < best[0]:
            best = (key, action)
    if best is None:
        return None
    action = best[1]
    return -action.cost_delta, [(action.rule_id, -action.cost_delta, action.family)], action


def greedy_reduce(
    state: LandscapeState,
    budget: int,
    rule_library: Path,
    rule_scope: str = DEFAULT_RULE_SCOPE,
) -> tuple[int, list[tuple[str, int, str]]]:
    """Repeatedly apply the best strictly gate-reducing action up to ``budget`` steps."""

    rule_library = Path(rule_library)
    total = 0
    path: list[tuple[str, int, str]] = []
    node = state
    for _ in range(max(0, budget)):
        found = _reducing_best(node, rule_library, rule_scope)
        if found is None:
            break
        saving, step, action = found
        total += saving
        path.extend(step)
        node = action.post_state
    return total, path


def neutral_prefix_closure(
    state: LandscapeState,
    horizon: int,
    rule_library: Path,
    rule_scope: str = DEFAULT_RULE_SCOPE,
    cap: int = DEFAULT_NEUTRAL_CAP,
) -> tuple[int, list[tuple[str, int, str]]]:
    """Best greedy-closed saving reachable via up to ``horizon`` neutral prefixes.

    Neutral frontier nodes are deduplicated by state hash and capped at ``cap``
    states.  Because every candidate path is built from legal engine actions, a
    path's saving cannot exceed what the same action semantics can execute
    (sharing the action enumerator with search is a known structural limitation
    of this predictor, not an independent lower bound on search).
    """

    rule_library = Path(rule_library)
    best_total, best_path = greedy_reduce(state, horizon, rule_library, rule_scope)
    frontier = [state]
    seen = {state.state_hash}
    for used in range(1, horizon + 1):
        nxt: list[LandscapeState] = []
        for node in frontier:
            actions = [
                a
                for a in iter_legal_actions(node, rule_library, rule_scope)
                if a.cost_delta == 0
            ]
            actions.sort(key=lambda a: (a.location, a.rule_id, a.post_state.state_hash))
            for post in (a.post_state for a in actions):
                if post.state_hash in seen:
                    continue
                seen.add(post.state_hash)
                nxt.append(post)
                if len(seen) >= cap:
                    break
            if len(seen) >= cap:
                break
        for node in nxt:
            total, path = greedy_reduce(node, horizon - used, rule_library, rule_scope)
            if total > best_total:
                best_total, best_path = total, path
        frontier = nxt
        if not frontier or len(seen) >= cap:
            break
    return best_total, best_path


def single_step_saving(
    state: LandscapeState,
    rule_library: Path,
    rule_scope: str = DEFAULT_RULE_SCOPE,
) -> int:
    """Best single-action gate reduction at the root (0 if none)."""

    found = _reducing_best(state, Path(rule_library), rule_scope)
    return 0 if found is None else found[0]


# --------------------------------------------- commutation exposable pairs
def _pair_rule(left: StateGate, right: StateGate) -> str | None:
    if left.qubits != right.qubits:
        return None
    if left.name == right.name and left.name in SELF_INVERSE:
        return "pair_v1.self_inverse"
    if {left.name, right.name} == {"t", "tdg"}:
        return "pair_v1.t_tdg"
    if {left.name, right.name} == {"s", "sdg"}:
        return "pair_v1.s_sdg"
    if left.name == right.name and left.name in PAIR_ROTATIONS:
        total = normalize_angle((left.angle or 0.0) + (right.angle or 0.0))
        return "pair_v1.rotation_zero" if abs(total) <= ANGLE_TOLERANCE else "pair_v1.rotation_merge"
    return None


def _adaptive_cap(size: int) -> int:
    if size > 4000:
        return 64
    if size > 1500:
        return 128
    return CLOSURE_MAX_D


def exposable_pairs(
    state: LandscapeState,
    max_d: int = CLOSURE_MAX_D,
    deadline: float | None = None,
) -> list[dict[str, Any]]:
    """D13-corrected commutation-closure pair criterion.

    Every pair ``i < j`` (including the final adjacent pair ``size-2, size-1``)
    is examined.  A pair is exposable when it reduces by a ``pair_v1`` rule and
    no intervening gate fails to commute with both endpoints under the engine's
    own ``_commutes`` predicate.  ``predicted_horizon`` is ``distance + 1``.
    """

    gates = state.gates
    size = len(gates)
    if size < 2:
        return []
    effective_d = min(max_d, _adaptive_cap(size))
    first_dep = [size] * size
    last_dep = [-1] * size
    for i in range(size):
        if deadline is not None and (i & 127) == 0 and time.perf_counter() > deadline:
            break
        for k in range(i + 1, min(size, i + 1 + effective_d)):
            if _commutes(gates[i], gates[k]) is None:
                first_dep[i] = k
                break
    for j in range(size):
        for k in range(j - 1, max(-1, j - 1 - effective_d), -1):
            if _commutes(gates[k], gates[j]) is None:
                last_dep[j] = k
                break

    found: list[dict[str, Any]] = []
    for i in range(size - 1):
        if deadline is not None and (i & 255) == 0 and time.perf_counter() > deadline:
            break
        limit = min(first_dep[i], size - 1)
        for j in range(i + 1, limit + 1):
            if last_dep[j] > i:
                continue
            rule = _pair_rule(gates[i], gates[j])
            if rule is None:
                continue
            distance = j - i - 1
            if distance > effective_d:
                continue
            found.append(
                {
                    "i": i,
                    "j": j,
                    "distance": distance,
                    "rule_id": rule,
                    "predicted_horizon": distance + 1,
                }
            )
    return found


# --------------------------------------------------------- search replay
def select_replay_rows(
    rows: Iterable[dict[str, Any]], sample: int, seed: int = 0
) -> list[dict[str, Any]]:
    """Deterministically pick exact rows spread across distinct circuits."""

    import random

    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        if int(row["exact"]) == 1 and row.get("measured_saving") != "":
            key = (str(row["panel"]), str(row["circuit"]))
            groups.setdefault(key, []).append(row)
    keys = sorted(groups)
    rng = random.Random(seed)
    rng.shuffle(keys)
    for key in keys:
        rng.shuffle(groups[key])
    chosen: list[dict[str, Any]] = []
    round_idx = 0
    while len(chosen) < sample and keys:
        added = False
        for key in keys:
            if round_idx < len(groups[key]) and len(chosen) < sample:
                chosen.append(groups[key][round_idx])
                added = True
        if not added:
            break
        round_idx += 1
    return chosen


def replay_window_rows(
    root: Path,
    rows: list[dict[str, Any]],
    *,
    rule_library: Path | None = None,
    rule_scope: str = DEFAULT_RULE_SCOPE,
    state_budget: int = DEFAULT_STATE_BUDGET,
    time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS,
) -> list[dict[str, Any]]:
    """Re-run horizon search and closure prediction from raw QASM files.

    Each returned record compares independently recomputed search savings and
    closure predictions against the values recorded in ``rows`` (E107 format).
    """

    root = Path(root)
    lib = Path(rule_library) if rule_library is not None else root / DEFAULT_RULE_LIBRARY
    lengths, families = _rule_index(lib, rule_scope)
    state_cache: dict[tuple[str, str], tuple[LandscapeState | None, str]] = {}
    records: list[dict[str, Any]] = []

    for row in rows:
        panel = str(row["panel"])
        circuit = str(row["circuit"])
        width = int(row["window_width"])
        start = int(row["window_start"])
        horizon = int(row["horizon"])
        qasm_path = root / PANEL_QASM_DIRS.get(panel, Path("data/benchmarks")) / f"{circuit}.qasm"
        cache_key = (panel, circuit)
        if cache_key not in state_cache:
            state_cache[cache_key] = load_qasm_state(qasm_path)
        state, load_error = state_cache[cache_key]

        if state is None:
            records.append(
                {
                    "panel": panel,
                    "circuit": circuit,
                    "window_width": width,
                    "window_start": start,
                    "horizon": horizon,
                    "loaded": False,
                    "load_error": load_error,
                    "all_match": False,
                }
            )
            continue

        window = window_state(state, start, width)
        pred, _path = neutral_prefix_closure(window, horizon, lib, rule_scope, DEFAULT_NEUTRAL_CAP)
        found = search_landscape_horizons_compact(
            window,
            lib,
            (horizon,),
            state_budget=state_budget,
            rule_scope=rule_scope,
            time_budget_seconds=time_budget_seconds,
        )[str(horizon)]
        status = str(found.get("status", ""))
        baseline = found.get("baseline_cost")
        best = found.get("best_cost")
        measured = (
            int(baseline) - int(best)
            if baseline is not None and best is not None
            else None
        )
        expected_measured = (
            int(row["measured_saving"]) if row.get("measured_saving") != "" else None
        )
        expected_pred = int(row["pred_saving_closure"]) if row.get("pred_saving_closure") != "" else None

        witness = [
            str(a.get("rule_id", ""))
            for a in ((found.get("witnesses") or {}).get("escape") or [])
            if isinstance(a, dict)
        ]
        witness_has_l3 = int(any(
            families.get(rid) == "quartz_v1" and lengths.get(rid, 0) >= 3
            for rid in witness
        ))
        closure_uses_l3 = int(any(
            families.get(rid) == "quartz_v1" and lengths.get(rid, 0) >= 3
            for rid, _, _ in _path
        ))

        search_match = (
            measured is not None
            and expected_measured is not None
            and measured == expected_measured
            and (int(row["exact"]) != 1 or status.startswith("EXACT"))
        )
        pred_match = expected_pred is not None and pred == expected_pred
        flag_match = (
            witness_has_l3 == int(row.get("witness_has_l3_template", witness_has_l3) or 0)
            and closure_uses_l3 == int(row.get("closure_uses_l3_template", closure_uses_l3) or 0)
        )
        records.append(
            {
                "panel": panel,
                "circuit": circuit,
                "window_width": width,
                "window_start": start,
                "horizon": horizon,
                "loaded": True,
                "search_status": status,
                "expected_status": row.get("actual_status", ""),
                "measured_saving_expected": expected_measured,
                "measured_saving_replayed": measured,
                "closure_pred_expected": expected_pred,
                "closure_pred_replayed": pred,
                "search_match": search_match,
                "closure_pred_match": pred_match,
                "l3_flag_match": flag_match,
                "all_match": bool(search_match and pred_match and flag_match),
            }
        )
    return records
