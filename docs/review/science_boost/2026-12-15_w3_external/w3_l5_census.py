"""Round-31 W3 (external validity): blocked-gap census extended to source length L>=5.

Question (Q-R31-3)
-------------------
Round 30 measured, on the frozen e107 window panel (MQT Bench + QASMBench),
how often a real window contains a rule-pattern occurrence that satisfies the
``T-10'`` hypothesis (every gate inside gap ``k`` commutes with ``s_k`` and
``s_{k+1}``) yet has no open exchange route out of the span because it would
have to cross OUTER pattern gates.  Result: 0 blocked occurrences -- but the
declared scope ``e44_core_v1`` caps the source length at 4, so the census could
not see ``L>=5`` at all, and the round-30 notes registered that limitation
explicitly ("L>=5 is where outer blocking really lives").

This script re-runs the SAME census with the SAME definitions on the SAME panel
and the SAME frozen rule library, but with the source-length filter moved to
``L>=5`` (which requires widening the scope filter from ``e44_core_v1`` to
``full``; the library file is unchanged -- see deviation D2).

Two runs are produced by one invocation:

* ``regression`` -- byte-for-byte the round-30 pattern set (scope
  ``e44_core_v1``, ``L>=3``).  Every headline number must reproduce round 30.
* ``l5`` -- scope ``full``, ``L>=5`` only.  This is the new evidence.

Deviations from round 30 are registered in protocol.json (D1 taxonomy labels,
D2 scope widening, D3 fast index-based matcher, D4 semantic oracle).

Nothing is filtered: every window cell of the frozen panel is a row.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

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
    StateGate,
    _commutes,
    angles_equal,
    filter_rule_scope,
    load_rule_library,
    normalize_angle,
    rule_source_length,
)

EXPERIMENT_ID = "W3_BLOCKED_GAP_CENSUS_L5_2026_12_15"
OUT = Path(__file__).resolve().parent
QASMBENCH_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_qasmbench_third_panel"
MQT_PKG = ROOT / "docs" / "review" / "science_boost" / "2026-11-06_mqt_second_panel"
FROZEN_E107 = ROOT / "data" / "v18" / "e107_effect_size_law" / "window_effect.csv"
WIDTHS = (4, 6, 8, 16, 32)
MAX_WINDOWS_PER_WIDTH = 240
OCCURRENCE_CAP = 200_000          # identical to round 30
AT_RISK_ROW_CAP = 400_000         # per-occurrence CSV cap (reported, never silent)
SEMANTIC_TOL = 1e-9

MODES = {
    # name: (rule_scope, min_len, max_len)
    "regression": ("e44_core_v1", 3, 99),
    "l5": ("full", 5, 99),
}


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
def build_patterns(rule_scope: str, min_len: int, max_len: int) -> list[dict[str, Any]]:
    """Distinct source patterns inside the requested scope / length band.

    For ``rule_scope='e44_core_v1'`` and ``min_len=3`` this is byte-for-byte the
    round-30 pattern set (127 patterns).
    """
    quartz, _ = load_rule_library(RULE_LIBRARY)
    scoped = filter_rule_scope(quartz, rule_scope)
    by_ops: dict[str, dict[str, Any]] = {}
    for rule in scoped:
        length = rule_source_length(rule)
        if length < min_len or length > max_len:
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
                "num_qubits": int(source["num_qubits"]),
            }
            entry = by_ops[key]
        entry["rule_ids"].append(rule["rule_id"])
    out = [by_ops[key] for key in sorted(by_ops)]
    for entry in out:
        entry["rule_ids"] = sorted(entry["rule_ids"])
    return out


# --------------------------------------------------- reference (round-30) DFS
def enumerate_occurrences_reference(gates: list[Any], pattern: dict[str, Any], num_qubits: int):
    """Round-30 enumerator, verbatim.  Used only by the equivalence self-check."""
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
        yield from _dfs(ops, candidates, 0, -1, [], {}, gates)


def _dfs(ops, candidates, depth, last, chosen, params, gates):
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
        yield from _dfs(ops, candidates, depth + 1, position, chosen, next_params, gates)
        chosen.pop()


# ------------------------------------------------------- fast index enumerator
class WindowIndex:
    """``(name, ordered qubits) -> ascending positions`` for one window."""

    __slots__ = ("by_key", "by_name", "n")

    def __init__(self, gates: list[Any]) -> None:
        self.by_key: dict[tuple[str, tuple[int, ...]], list[int]] = defaultdict(list)
        self.by_name: dict[str, list[tuple[int, tuple[int, ...]]]] = defaultdict(list)
        for index, gate in enumerate(gates):
            key = (gate.name, tuple(gate.qubits))
            self.by_key[key].append(index)
            self.by_name[gate.name].append((index, tuple(gate.qubits)))
        self.n = len(gates)


def enumerate_occurrences_fast(gates: list[Any], pattern: dict[str, Any], index: WindowIndex):
    """Same occurrence set as the reference enumerator, driven by actual gates.

    Instead of enumerating all ``n!/(n-k)!`` injective qubit maps and scanning the
    listing for each one (the round-30 cost driver), the map is built by a join
    over the operations: each operation either constrains already-assigned
    template qubits or binds new ones to the qubits of a real gate of that name.
    Mappings are de-duplicated so every occurrence is yielded exactly once, as
    in the reference enumerator.
    """
    ops = pattern["ops"]
    order: list[int] = []
    for op in ops:
        for q in op["qubits"]:
            if q not in order:
                order.append(q)
    results: list[list[list[int]]] = []
    seen: set[tuple[int, ...]] = set()

    def step(i: int, mapping: dict[int, int], taken: set[int]) -> None:
        if i == len(ops):
            key = tuple(mapping[q] for q in order)
            if key in seen:
                return
            seen.add(key)
            results.append([index.by_key[(op["name"], tuple(mapping[q] for q in op["qubits"]))]
                            for op in ops])
            return
        op = ops[i]
        tq = op["qubits"]
        if all(q in mapping for q in tq):
            if index.by_key.get((op["name"], tuple(mapping[q] for q in tq))):
                step(i + 1, mapping, taken)
            return
        for _pos, actual in index.by_name.get(op["name"], ()):
            newmap = dict(mapping)
            newtaken = set(taken)
            ok = True
            for t, q in enumerate(tq):
                a = actual[t]
                if q in newmap:
                    if newmap[q] != a:
                        ok = False
                        break
                else:
                    if a in newtaken:
                        ok = False
                        break
                    newmap[q] = a
                    newtaken.add(a)
            if not ok:
                continue
            good = True
            for j, other in enumerate(ops):
                if j == i:
                    continue
                if all(q in newmap for q in other["qubits"]):
                    if not index.by_key.get((other["name"], tuple(newmap[q] for q in other["qubits"]))):
                        good = False
                        break
            if good:
                step(i + 1, newmap, newtaken)

    step(0, {}, set())
    for candidates in results:
        yield from _dfs(ops, candidates, 0, -1, [], {}, gates)


# ------------------------------------------------------- semantic commute oracle
_SQRT2_INV = 1.0 / math.sqrt(2.0)


def _one_qubit_matrix(name: str, angle: float | None) -> np.ndarray:
    if name == "h":
        return np.array([[1, 1], [1, -1]], dtype=complex) * _SQRT2_INV
    if name == "x":
        return np.array([[0, 1], [1, 0]], dtype=complex)
    if name == "y":
        return np.array([[0, -1j], [1j, 0]], dtype=complex)
    if name == "z":
        return np.array([[1, 0], [0, -1]], dtype=complex)
    if name == "s":
        return np.array([[1, 0], [0, 1j]], dtype=complex)
    if name == "sdg":
        return np.array([[1, 0], [0, -1j]], dtype=complex)
    if name == "t":
        return np.array([[1, 0], [0, complex(math.cos(math.pi / 4), math.sin(math.pi / 4))]], dtype=complex)
    if name == "tdg":
        return np.array([[1, 0], [0, complex(math.cos(math.pi / 4), -math.sin(math.pi / 4))]], dtype=complex)
    if name in ("rx", "ry", "rz"):
        theta = 0.0 if angle is None else float(angle)
        c = math.cos(theta / 2.0)
        s = math.sin(theta / 2.0)
        if name == "rx":
            return np.array([[c, -1j * s], [-1j * s, c]], dtype=complex)
        if name == "ry":
            return np.array([[c, -s], [s, c]], dtype=complex)
        return np.array([[complex(c, -s), 0], [0, complex(c, s)]], dtype=complex)
    raise KeyError(name)


_CX = np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]], dtype=complex)
_CZ = np.diag([1, 1, 1, -1]).astype(complex)
_SWAP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], dtype=complex)


def _gate_matrix(gate: StateGate) -> np.ndarray:
    if gate.name == "cx":
        return _CX
    if gate.name == "cz":
        return _CZ
    if gate.name == "swap":
        return _SWAP
    return _one_qubit_matrix(gate.name, gate.angle)


def _embed(mat: np.ndarray, positions: list[int], m: int) -> np.ndarray:
    """Embed ``mat`` (acting on its listed qubits, first listed = MSB) into ``m`` qubits."""
    k = len(positions)
    dim = 1 << m
    idx = np.arange(dim)
    sub = np.zeros(dim, dtype=np.int64)
    for t, pos in enumerate(positions):
        sub |= ((idx >> pos) & 1) << (k - 1 - t)
    out = np.zeros((dim, dim), dtype=complex)
    for sub2 in range(1 << k):
        rows = idx.copy()
        for t, pos in enumerate(positions):
            bit = (sub2 >> (k - 1 - t)) & 1
            rows = (rows & ~(1 << pos)) | (bit << pos)
        out[rows, idx] = mat[sub2, sub]
    return out


_SEM_UNKNOWN: Counter = Counter()


def engine_commutes(left: StateGate, right: StateGate, cache: dict) -> bool:
    """Round-30 relation ``_commutes(...) is not None``, memoised per window."""
    key = (
        (left.name, tuple(left.qubits), None if left.angle is None else round(float(left.angle), 12)),
        (right.name, tuple(right.qubits), None if right.angle is None else round(float(right.angle), 12)),
    )
    hit = cache.get(key)
    if hit is None:
        hit = _commutes(left, right) is not None
        cache[key] = hit
    return hit


def semantic_commutes(left: StateGate, right: StateGate, cache: dict) -> bool:
    """Matrix-semantics oracle: ``U V == V U`` on the union of the two supports."""
    key = (
        (left.name, tuple(left.qubits), None if left.angle is None else round(float(left.angle), 12)),
        (right.name, tuple(right.qubits), None if right.angle is None else round(float(right.angle), 12)),
    )
    if key in cache:
        return cache[key]
    union = sorted(set(left.qubits) | set(right.qubits))
    if not union:
        cache[key] = True
        return True
    local = {q: i for i, q in enumerate(union)}
    m = len(union)
    try:
        u = _embed(_gate_matrix(left), [local[q] for q in left.qubits], m)
        v = _embed(_gate_matrix(right), [local[q] for q in right.qubits], m)
    except KeyError:
        _SEM_UNKNOWN[f"{left.name}|{right.name}"] += 1
        cache[key] = False
        return False
    diff = float(np.max(np.abs(u @ v - v @ u)))
    result = diff <= SEMANTIC_TOL
    cache[key] = result
    return result


# --------------------------------------------------------------- gap taxonomy
def _taxonomy(L: int, k: int, all_left: bool, all_right: bool, stuck: bool) -> str:
    """Per-gap outer-blocker label (deviation D1).

    ``k`` is the 1-based gap index, so the shorter side is the left one when
    ``k <= L-k`` and the right one otherwise.
    """
    if stuck:
        return "BOTH_BLOCKED"
    if all_left and all_right:
        return "NO_OUTER_BLOCKER"
    if all_left == all_right:
        # neither side is fully open, yet no single gate is stuck: the gap can be
        # cleared only by sending gates out on different sides.
        return "MIXED_ROUTES_BLOCK_MOVE_BLOCKED"
    left_len, right_len = k, L - k
    if left_len == right_len:
        return "TIE_ONE_SIDE_BLOCKED"
    open_is_left = all_left
    short_is_left = left_len < right_len
    if open_is_left == short_is_left:
        return "LONGER_SIDE_BLOCKED"
    return "SHORTER_SIDE_BLOCKED"


def at_risk_gap_positions(L: int) -> list[int]:
    """1-based gap indices whose outer gates are not covered by the hypothesis.

    Left route needs ``s_1..s_k`` (hypothesis only gives ``s_k``) and the right
    route needs ``s_{k+1}..s_L`` (hypothesis only gives ``s_{k+1}``), so a gap can
    be blocked exactly when ``k >= 2`` and ``k <= L-2``.
    """
    return [k for k in range(1, L) if 2 <= k <= L - 2]


def classify(gates: list[Any], positions: tuple[int, ...], sem_cache: dict,
             eng_cache: dict, with_semantic: bool) -> dict[str, Any]:
    """Round-30 definitions (engine relation) plus the semantic oracle variant."""
    L = len(positions)
    pattern_gates = [gates[p] for p in positions]
    gaps = [positions[k + 1] - positions[k] - 1 for k in range(L - 1)]
    hyp_engine = True
    hyp_sem = True
    engine_rows = []
    sem_rows = []
    for k in range(L - 1):
        if gaps[k] == 0:
            row = {"k": k + 1, "g": 0, "blocked": False, "block_move_blocked": False,
                   "near_side_blocked": False, "forced_side": False, "taxonomy": "EMPTY_GAP"}
            engine_rows.append(row)
            sem_rows.append(dict(row))
            continue
        inside = gates[positions[k] + 1: positions[k + 1]]
        left = pattern_gates[: k + 1]
        right = pattern_gates[k + 1:]

        def side_test(inside_gates, comm):
            per_left = [all(comm(gate, s) for s in left) for gate in inside_gates]
            per_right = [all(comm(gate, s) for s in right) for gate in inside_gates]
            return per_left, per_right

        def build(comm):
            hyp = True
            for gate in inside:
                if not comm(gate, pattern_gates[k]) or not comm(gate, pattern_gates[k + 1]):
                    hyp = False
            per_left, per_right = side_test(inside, comm)
            all_left, all_right = all(per_left), all(per_right)
            stuck = any(not lo and not ro for lo, ro in zip(per_left, per_right))
            block_move_blocked = not (all_left or all_right)
            forced_side = all_left != all_right
            nearer_left = (k + 1) <= (L - (k + 1))
            near_side_blocked = not (all_left if nearer_left else all_right)
            return {
                "k": k + 1, "g": gaps[k], "hypothesis": hyp, "blocked": stuck,
                "block_move_blocked": block_move_blocked,
                "near_side_blocked": near_side_blocked, "forced_side": forced_side,
                "taxonomy": _taxonomy(L, k + 1, all_left, all_right, stuck),
            }

        eng = build(lambda a, b: engine_commutes(a, b, eng_cache))
        engine_rows.append(eng)
        if with_semantic:
            sem = build(lambda a, b: semantic_commutes(a, b, sem_cache))
            sem_rows.append(sem)
        else:
            sem_rows.append(dict(eng))

    def roll(rows, hyp):
        blocked = [r["k"] for r in rows if r["blocked"]]
        near = [r["k"] for r in rows if r["near_side_blocked"]]
        return {
            "hypothesis_holds": hyp,
            "blocked_gaps": blocked,
            "near_side_blocked_gaps": near,
            "occurrence_blocked": bool(hyp and blocked),
            "occurrence_near_side_blocked": bool(hyp and near),
            "occurrence_block_move_blocked": bool(hyp and any(r["block_move_blocked"] for r in rows)),
            "occurrence_forced_side": bool(hyp and any(r["forced_side"] for r in rows)),
            "taxonomies": {r["k"]: r["taxonomy"] for r in rows},
        }

    hyp_engine = all(r.get("hypothesis", True) for r in engine_rows)
    hyp_sem = all(r.get("hypothesis", True) for r in sem_rows)
    out = {"L": L, "gaps": gaps,
           "H_prime": 1 + sum(gaps[k] * min(k + 1, L - (k + 1)) for k in range(L - 1)),
           "engine": roll(engine_rows, hyp_engine),
           "semantic": roll(sem_rows, hyp_sem)}
    risk = set(at_risk_gap_positions(L))
    out["at_risk_gaps_nonempty"] = [k for k in range(1, L) if k in risk and gaps[k - 1] > 0]
    return out


# ------------------------------------------------------------------- panel load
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
        rows.append({"panel": "qasmbench", "circuit": name,
                     "status": "PASS" if state is not None else "REFUSED", "reason": error})
        if state is not None:
            states[f"qasmbench::{name}"] = state
    for path in sorted(MQT_PKG.glob("instances/*.qasm")):
        state, error = state_of(path)
        rows.append({"panel": "mqt", "circuit": path.stem,
                     "status": "PASS" if state is not None else "REFUSED", "reason": error})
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


def gate_listing(gates: list[Any]) -> str:
    parts = []
    for gate in gates:
        if gate.angle is None:
            parts.append(f"{gate.name}{list(gate.qubits)}")
        else:
            parts.append(f"{gate.name}({format(normalize_angle(gate.angle), '.6g')}){list(gate.qubits)}")
    return " ".join(parts)


# ------------------------------------------------------------------ one window
def census_cell(state: Any, key: str, width: int, start: int,
                patterns: list[dict[str, Any]], with_semantic: bool,
                occ_rows: list[dict[str, Any]], blocked_rows: list[dict[str, Any]],
                use_fast: bool) -> dict[str, Any]:
    window = window_state(state, start, width)
    gates = list(window.gates)
    index = WindowIndex(gates)
    sem_cache: dict = {}
    eng_cache: dict = {}
    listing = gate_listing(gates)
    n_occ = 0
    n_hyp = 0
    n_hyp_gap = 0
    n_contig = 0
    n_blocked = 0
    n_near_blocked = 0
    n_block_move_blocked = 0
    n_forced = 0
    n_sem_hyp = 0
    n_sem_blocked = 0
    n_sem_near_blocked = 0
    n_sem_block_move = 0
    n_sem_forced = 0
    n_at_risk = 0
    n_at_risk_sem = 0
    truncated = 0
    occ_rows_capped = 0
    max_L = 0
    first_blocked = ""
    first_sem_blocked = ""
    tax_counter: Counter = Counter()
    tax_sem_counter: Counter = Counter()
    for pattern in patterns:
        if n_occ >= OCCURRENCE_CAP:
            truncated = 1
            break
        iterator = (enumerate_occurrences_fast(gates, pattern, index) if use_fast
                    else enumerate_occurrences_reference(gates, pattern, window.num_qubits))
        for positions, _mapping in iterator:
            n_occ += 1
            if n_occ > OCCURRENCE_CAP:
                truncated = 1
                break
            info = classify(gates, positions, sem_cache, eng_cache, with_semantic)
            max_L = max(max_L, info["L"])
            has_gap = any(g > 0 for g in info["gaps"])
            if not has_gap:
                n_contig += 1
            eng = info["engine"]
            sem = info["semantic"]
            if eng["hypothesis_holds"]:
                n_hyp += 1
                if has_gap:
                    n_hyp_gap += 1
                if eng["occurrence_near_side_blocked"]:
                    n_near_blocked += 1
                if eng["occurrence_block_move_blocked"]:
                    n_block_move_blocked += 1
                if eng["occurrence_forced_side"]:
                    n_forced += 1
                if eng["occurrence_blocked"]:
                    n_blocked += 1
                    if not first_blocked:
                        first_blocked = (f"{pattern['serialized_ops']}@{list(positions)}"
                                         f"|L={info['L']}|gaps={info['gaps']}|blocked_gaps={eng['blocked_gaps']}")
            if with_semantic and sem["hypothesis_holds"]:
                n_sem_hyp += 1
                if sem["occurrence_near_side_blocked"]:
                    n_sem_near_blocked += 1
                if sem["occurrence_block_move_blocked"]:
                    n_sem_block_move += 1
                if sem["occurrence_forced_side"]:
                    n_sem_forced += 1
                if sem["occurrence_blocked"]:
                    n_sem_blocked += 1
                    if not first_sem_blocked:
                        first_sem_blocked = (f"{pattern['serialized_ops']}@{list(positions)}"
                                             f"|L={info['L']}|gaps={info['gaps']}|blocked_gaps={sem['blocked_gaps']}")
            at_risk = bool(info["at_risk_gaps_nonempty"])
            if at_risk and eng["hypothesis_holds"]:
                n_at_risk += 1
            if at_risk and sem["hypothesis_holds"]:
                n_at_risk_sem += 1
            if has_gap:
                for k, label in eng["taxonomies"].items():
                    if label != "EMPTY_GAP":
                        tax_counter[f"k={k}:{label}"] += 1
                for k, label in sem["taxonomies"].items():
                    if label != "EMPTY_GAP":
                        tax_sem_counter[f"k={k}:{label}"] += 1
            if at_risk and (eng["hypothesis_holds"] or sem["hypothesis_holds"]):
                if len(occ_rows) < AT_RISK_ROW_CAP:
                    occ_rows.append({
                        "panel": key.split("::", 1)[0], "circuit": key.split("::", 1)[1],
                        "window_width": width, "window_start": start,
                        "rule_id": pattern["rule_ids"][0],
                        "pattern": pattern["serialized_ops"], "L": info["L"],
                        "positions": json.dumps(list(positions)),
                        "gaps": json.dumps(info["gaps"]),
                        "H_prime": info["H_prime"],
                        "hypothesis_engine": int(eng["hypothesis_holds"]),
                        "hypothesis_semantic": int(sem["hypothesis_holds"]),
                        "blocked_engine": int(eng["occurrence_blocked"]),
                        "blocked_semantic": int(sem["occurrence_blocked"]),
                        "blocked_gaps_engine": json.dumps(eng["blocked_gaps"]),
                        "blocked_gaps_semantic": json.dumps(sem["blocked_gaps"]),
                        "taxonomy_engine": json.dumps(eng["taxonomies"], sort_keys=True),
                        "taxonomy_semantic": json.dumps(sem["taxonomies"], sort_keys=True),
                    })
                else:
                    occ_rows_capped += 1
            if sem["occurrence_blocked"] or eng["occurrence_blocked"]:
                blocked_rows.append({
                    "panel": key.split("::", 1)[0], "circuit": key.split("::", 1)[1],
                    "window_width": width, "window_start": start,
                    "rule_id": pattern["rule_ids"][0],
                    "pattern": pattern["serialized_ops"], "L": info["L"],
                    "positions": json.dumps(list(positions)),
                    "gaps": json.dumps(info["gaps"]),
                    "H_prime": info["H_prime"],
                    "blocked_engine": int(eng["occurrence_blocked"]),
                    "blocked_semantic": int(sem["occurrence_blocked"]),
                    "blocked_gaps_engine": json.dumps(eng["blocked_gaps"]),
                    "blocked_gaps_semantic": json.dumps(sem["blocked_gaps"]),
                    "taxonomy_engine": json.dumps(eng["taxonomies"], sort_keys=True),
                    "taxonomy_semantic": json.dumps(sem["taxonomies"], sort_keys=True),
                    "listing": listing,
                })
        if truncated:
            break
    panel, circuit = key.split("::", 1)
    return {
        "panel": panel, "circuit": circuit, "window_width": width, "window_start": start,
        "window_gate_count": len(gates), "num_qubits": window.num_qubits,
        "occurrences": n_occ,
        "contiguous_occurrences": n_contig,
        "hypothesis_holds_occurrences": n_hyp,
        "hypothesis_holds_with_gap_occurrences": n_hyp_gap,
        "at_risk_occurrences": n_at_risk,
        "at_risk_occurrences_semantic": n_at_risk_sem,
        "blocked_occurrences": n_blocked,
        "near_side_blocked_occurrences": n_near_blocked,
        "block_move_blocked_occurrences": n_block_move_blocked,
        "forced_side_occurrences": n_forced,
        "sem_hypothesis_holds_occurrences": n_sem_hyp,
        "sem_blocked_occurrences": n_sem_blocked,
        "sem_near_side_blocked_occurrences": n_sem_near_blocked,
        "sem_block_move_blocked_occurrences": n_sem_block_move,
        "sem_forced_side_occurrences": n_sem_forced,
        "has_occurrence": int(n_occ > 0),
        "has_hypothesis_holds": int(n_hyp > 0),
        "has_hypothesis_holds_with_gap": int(n_hyp_gap > 0),
        "has_at_risk": int(n_at_risk > 0),
        "has_at_risk_semantic": int(n_at_risk_sem > 0),
        "has_blocked": int(n_blocked > 0),
        "has_sem_blocked": int(n_sem_blocked > 0),
        "has_forced_side": int(n_forced > 0),
        "has_sem_forced_side": int(n_sem_forced > 0),
        "max_pattern_L": max_L,
        "occurrence_cap_truncated": truncated,
        "at_risk_row_capped": occ_rows_capped,
        "first_blocked_witness": first_blocked,
        "first_sem_blocked_witness": first_sem_blocked,
        "taxonomy_engine": json.dumps(dict(sorted(tax_counter.items()))),
        "taxonomy_semantic": json.dumps(dict(sorted(tax_sem_counter.items()))),
        "window_listing": listing,
    }


# ------------------------------------------------------------------ self check
def self_checks() -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    reg = build_patterns(*MODES["regression"])
    l5 = build_patterns(*MODES["l5"])
    checks.append({"name": "regression_pattern_count", "expected": 127,
                   "observed": len(reg), "ok": len(reg) == 127})
    checks.append({"name": "l5_pattern_count", "expected": ">0",
                   "observed": len(l5), "ok": len(l5) > 0})
    checks.append({"name": "l5_all_len_ge_5", "expected": True,
                   "observed": sorted({p["L"] for p in l5}),
                   "ok": all(p["L"] >= 5 for p in l5)})

    # semantic oracle sanity
    cache: dict = {}
    pairs = [
        (StateGate("h", (0,), None), StateGate("h", (1,), None), True),
        (StateGate("h", (0,), None), StateGate("z", (0,), None), False),
        (StateGate("rz", (0,), 0.0), StateGate("h", (0,), None), True),      # engine says NO
        (StateGate("rz", (1,), 0.0), StateGate("cx", (0, 1), None), True),    # engine says NO (target bit)
        (StateGate("cx", (0, 1), None), StateGate("cx", (0, 1), None), True),  # engine says NO
        (StateGate("cx", (0, 1), None), StateGate("cx", (1, 0), None), False),
        (StateGate("z", (1,), None), StateGate("cx", (1, 0), None), True),
        (StateGate("z", (1,), None), StateGate("cx", (0, 1), None), False),
        (StateGate("x", (1,), None), StateGate("cx", (0, 1), None), True),
        (StateGate("x", (0,), None), StateGate("cx", (0, 1), None), False),
    ]
    oracle_rows = []
    ok = True
    for a, b, want in pairs:
        got = semantic_commutes(a, b, cache)
        engine = _commutes(a, b) is not None
        oracle_rows.append({"a": a.to_dict(), "b": b.to_dict(), "want": want,
                            "semantic": got, "engine": engine})
        ok = ok and (got == want)
    checks.append({"name": "semantic_oracle_table", "expected": "all match",
                   "observed": oracle_rows, "ok": ok})
    checks.append({
        "name": "semantic_oracle_strictly_more_permissive_than_engine",
        "expected": "at least the 3 known conservative rejections flip to True",
        "observed": sum(1 for r in oracle_rows if r["semantic"] and not r["engine"]),
        "ok": sum(1 for r in oracle_rows if r["semantic"] and not r["engine"]) >= 3,
    })

    # round-30 in-scope counterexample, engine relation
    target_ops = ('[{"name":"cx","params":[],"qubits":[0,1]},{"name":"cx","params":[],"qubits":[1,0]},'
                  '{"name":"h","params":[],"qubits":[0]},{"name":"cx","params":[],"qubits":[0,1]}]')
    target = [p for p in reg if p["serialized_ops"] == target_ops]
    listing = [StateGate("cx", (0, 1), None), StateGate("cx", (1, 0), None),
               StateGate("z", (1,), None), StateGate("h", (0,), None), StateGate("cx", (0, 1), None)]
    found = None
    if target:
        idx = WindowIndex(listing)
        for positions, _m in enumerate_occurrences_fast(listing, target[0], idx):
            if positions == (0, 1, 3, 4):
                found = classify(listing, positions, {}, {}, True)
    checks.append({
        "name": "in_scope_counterexample_detected",
        "expected": {"hypothesis_holds": True, "occurrence_blocked": True, "H_prime": 3},
        "observed": None if found is None else {
            "engine_hypothesis": found["engine"]["hypothesis_holds"],
            "engine_blocked": found["engine"]["occurrence_blocked"],
            "semantic_hypothesis": found["semantic"]["hypothesis_holds"],
            "semantic_blocked": found["semantic"]["occurrence_blocked"],
            "H_prime": found["H_prime"],
        },
        "ok": bool(found and found["engine"]["hypothesis_holds"]
                   and found["engine"]["occurrence_blocked"] and found["H_prime"] == 3),
    })

    # L=5 blocked-occurrence detector: the enumeration must be ABLE to see one.
    # Search, over real L>=5 library patterns, at-risk gap positions and a fixed
    # candidate filler set, for any listing that the classifier calls blocked.
    names1 = ("h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz")
    fillers = [StateGate(n, (q,), 0.5 if n in ("rx", "ry", "rz") else None)
               for q in range(3) for n in names1]
    fillers += [StateGate(n, (a, b), None)
                for a, b in itertools.permutations(range(3), 2) for n in ("cx", "cz")]
    fillers += [StateGate("swap", (a, b), None) for a, b in itertools.combinations(range(3), 2)]
    witness = None
    tested = 0
    for pattern in l5[:120]:
        ops = pattern["ops"]
        base = [StateGate(o["name"], o["qubits"], 0.5 if o["params"] else None) for o in ops]
        L = len(base)
        for k in at_risk_gap_positions(L):
            for filler in fillers:
                listing5 = base[:k] + [filler] + base[k:]
                positions = tuple(range(0, k)) + tuple(range(k + 1, L + 1))
                info = classify(listing5, positions, {}, {}, True)
                tested += 1
                if info["engine"]["occurrence_blocked"]:
                    witness = {
                        "pattern": pattern["serialized_ops"],
                        "rule_id": pattern["rule_ids"][0],
                        "gap_k": k, "filler": filler.to_dict(),
                        "positions": list(positions),
                        "engine_hypothesis": info["engine"]["hypothesis_holds"],
                        "semantic_hypothesis": info["semantic"]["hypothesis_holds"],
                        "semantic_blocked": info["semantic"]["occurrence_blocked"],
                        "H_prime": info["H_prime"],
                    }
                    break
            if witness:
                break
        if witness:
            break
    checks.append({
        "name": "l5_detector_can_see_a_blocked_occurrence",
        "expected": "at least one blocked occurrence found among library L>=5 patterns",
        "observed": {"configurations_tested": tested, "witness": witness},
        "ok": witness is not None,
    })

    # at-risk gap positions must reduce to the round-30 claim at L=4
    checks.append({
        "name": "at_risk_gap_positions_match_round30_at_L4",
        "expected": {"L4": [2], "L3": [], "L5": [2, 3]},
        "observed": {"L3": at_risk_gap_positions(3), "L4": at_risk_gap_positions(4),
                     "L5": at_risk_gap_positions(5)},
        "ok": at_risk_gap_positions(3) == [] and at_risk_gap_positions(4) == [2]
        and at_risk_gap_positions(5) == [2, 3],
    })
    return checks


def matcher_equivalence_check(states: dict[str, Any], jobs: list[tuple[str, int, int]],
                              patterns: list[dict[str, Any]], n_cells: int) -> dict[str, Any]:
    """D3: the fast enumerator must produce exactly the round-30 occurrence set.

    Restricted to windows with at most 8 qubits (and width <= 8) because the
    round-30 reference enumerator costs ``O(n!/(n-k)!)`` scans per pattern; the
    restriction is on the CHECK, not on the census.
    """
    mismatches = 0
    compared = 0
    cells = 0
    for key, width, start in jobs:
        if cells >= n_cells:
            break
        if width > 8 or states[key].num_qubits > 8:
            continue
        cells += 1
        window = window_state(states[key], start, width)
        gates = list(window.gates)
        idx = WindowIndex(gates)
        for pattern in patterns:
            fast = sorted(p for p, _ in enumerate_occurrences_fast(gates, pattern, idx))
            ref = sorted(p for p, _ in enumerate_occurrences_reference(gates, pattern, window.num_qubits))
            compared += 1
            if fast != ref:
                mismatches += 1
    return {"name": "fast_matcher_equals_round30_reference",
            "cells_compared": cells, "pattern_cells_compared": compared,
            "mismatches": mismatches, "ok": mismatches == 0 and compared > 0}


# ------------------------------------------------------------------------ main
def run_mode(mode: str, states: dict[str, Any], jobs: list[tuple[str, int, int]],
             with_semantic: bool, limit: int, stride: int) -> dict[str, Any]:
    rule_scope, min_len, max_len = MODES[mode]
    patterns = build_patterns(rule_scope, min_len, max_len)
    use_jobs = jobs[:limit] if limit else (jobs[::stride] if stride > 1 else jobs)
    rows: list[dict[str, Any]] = []
    occ_rows: list[dict[str, Any]] = []
    blocked_rows: list[dict[str, Any]] = []
    for key, width, start in use_jobs:
        rows.append(census_cell(states[key], key, width, start, patterns,
                                with_semantic, occ_rows, blocked_rows, True))
    rows.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"], r["window_start"]))
    occ_rows.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"], r["window_start"],
                                r["pattern"], r["positions"]))
    blocked_rows.sort(key=lambda r: (r["panel"], r["circuit"], r["window_width"], r["window_start"],
                                    r["pattern"], r["positions"]))
    write_csv(OUT / f"census_{mode}.csv", rows, list(rows[0].keys()) if rows else [])
    occ_fields = ["panel", "circuit", "window_width", "window_start", "rule_id", "pattern", "L",
                  "positions", "gaps", "H_prime", "hypothesis_engine", "hypothesis_semantic",
                  "blocked_engine", "blocked_semantic", "blocked_gaps_engine",
                  "blocked_gaps_semantic", "taxonomy_engine", "taxonomy_semantic"]
    write_csv(OUT / f"at_risk_occurrences_{mode}.csv", occ_rows, occ_fields)
    write_csv(OUT / f"blocked_occurrences_{mode}.csv", blocked_rows, occ_fields + ["listing"])

    total = len(rows)
    sum_of = lambda field: sum(r[field] for r in rows)  # noqa: E731
    tax: Counter = Counter()
    tax_sem: Counter = Counter()
    for r in rows:
        tax.update(json.loads(r["taxonomy_engine"]))
        tax_sem.update(json.loads(r["taxonomy_semantic"]))
    summary = {
        "mode": mode,
        "rule_scope": rule_scope,
        "source_length_band": [min_len, max_len],
        "patterns": len(patterns),
        "patterns_by_L": {str(k): v for k, v in sorted(Counter(p["L"] for p in patterns).items())},
        "panel_stride": stride,
        "panel_cells_available": len(jobs),
        "windows": total,
        "windows_with_occurrence": sum_of("has_occurrence"),
        "windows_with_hypothesis_holds": sum_of("has_hypothesis_holds"),
        "windows_with_hypothesis_holds_with_gap": sum_of("has_hypothesis_holds_with_gap"),
        "windows_with_at_risk": sum_of("has_at_risk"),
        "windows_with_at_risk_semantic": sum_of("has_at_risk_semantic"),
        "windows_with_blocked_occurrence": sum_of("has_blocked"),
        "windows_with_sem_blocked_occurrence": sum_of("has_sem_blocked"),
        "windows_with_forced_side": sum_of("has_forced_side"),
        "windows_with_sem_forced_side": sum_of("has_sem_forced_side"),
        "share_blocked_of_all_windows": (sum_of("has_blocked") / total) if total else 0.0,
        "share_sem_blocked_of_all_windows": (sum_of("has_sem_blocked") / total) if total else 0.0,
        "share_at_risk_of_all_windows": (sum_of("has_at_risk") / total) if total else 0.0,
        "share_at_risk_semantic_of_all_windows": (sum_of("has_at_risk_semantic") / total) if total else 0.0,
        "occurrences_total": sum_of("occurrences"),
        "occurrences_contiguous": sum_of("contiguous_occurrences"),
        "occurrences_hypothesis_holds": sum_of("hypothesis_holds_occurrences"),
        "occurrences_hypothesis_holds_with_gap": sum_of("hypothesis_holds_with_gap_occurrences"),
        "occurrences_at_risk": sum_of("at_risk_occurrences"),
        "occurrences_at_risk_semantic": sum_of("at_risk_occurrences_semantic"),
        "occurrences_blocked": sum_of("blocked_occurrences"),
        "occurrences_near_side_blocked": sum_of("near_side_blocked_occurrences"),
        "occurrences_block_move_blocked": sum_of("block_move_blocked_occurrences"),
        "occurrences_forced_side": sum_of("forced_side_occurrences"),
        "occurrences_sem_hypothesis_holds": sum_of("sem_hypothesis_holds_occurrences"),
        "occurrences_sem_blocked": sum_of("sem_blocked_occurrences"),
        "occurrences_sem_near_side_blocked": sum_of("sem_near_side_blocked_occurrences"),
        "occurrences_sem_block_move_blocked": sum_of("sem_block_move_blocked_occurrences"),
        "occurrences_sem_forced_side": sum_of("sem_forced_side_occurrences"),
        "windows_cap_truncated": sum_of("occurrence_cap_truncated"),
        "at_risk_rows_written": len(occ_rows),
        "at_risk_rows_capped": sum_of("at_risk_row_capped"),
        "blocked_rows_written": len(blocked_rows),
        "gap_taxonomy_engine": dict(sorted(tax.items())),
        "gap_taxonomy_semantic": dict(sorted(tax_sem.items())),
        "max_pattern_L_observed": max((r["max_pattern_L"] for r in rows), default=0),
        "by_panel": {}, "by_width": {}, "by_circuit": {},
    }
    for name, field in (("by_panel", "panel"), ("by_width", "window_width"), ("by_circuit", "circuit")):
        buckets: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            buckets[row[field]].append(row)
        for bucket in sorted(buckets, key=lambda v: (str(type(v)), v)):
            group = buckets[bucket]
            n = len(group)
            summary[name][str(bucket)] = {
                "windows": n,
                "windows_with_occurrence": sum(r["has_occurrence"] for r in group),
                "windows_with_at_risk": sum(r["has_at_risk"] for r in group),
                "windows_with_at_risk_semantic": sum(r["has_at_risk_semantic"] for r in group),
                "windows_with_blocked": sum(r["has_blocked"] for r in group),
                "windows_with_sem_blocked": sum(r["has_sem_blocked"] for r in group),
                "occurrences_total": sum(r["occurrences"] for r in group),
                "occurrences_hypothesis_holds": sum(r["hypothesis_holds_occurrences"] for r in group),
                "occurrences_sem_hypothesis_holds": sum(r["sem_hypothesis_holds_occurrences"] for r in group),
                "occurrences_blocked": sum(r["blocked_occurrences"] for r in group),
                "occurrences_sem_blocked": sum(r["sem_blocked_occurrences"] for r in group),
            }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modes", default="regression,l5")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--stride", type=int, default=1,
                        help="preregistered deterministic panel subsample: keep jobs[::stride]")
    parser.add_argument("--matcher-check-cells", type=int, default=40)
    parser.add_argument("--no-semantic", action="store_true")
    args = parser.parse_args()
    with_semantic = not args.no_semantic

    checks = self_checks()
    states, panel_rows = load_panel()
    jobs = plan_jobs(states)

    frozen_cells: set[tuple[str, str, int, int]] = set()
    with FROZEN_E107.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            frozen_cells.add((row["panel"], row["circuit"], int(row["window_width"]), int(row["window_start"])))
    regen_cells = {(k.split("::", 1)[0], k.split("::", 1)[1], w, s) for k, w, s in jobs}
    checks.append({
        "name": "frozen_e107_cell_set_match",
        "expected": len(frozen_cells), "observed": len(regen_cells),
        "missing": len(frozen_cells - regen_cells), "extra": len(regen_cells - frozen_cells),
        "ok": frozen_cells == regen_cells or bool(args.limit),
    })
    checks.append(matcher_equivalence_check(states, jobs, build_patterns(*MODES["regression"]),
                                           args.matcher_check_cells))

    modes = [m for m in args.modes.split(",") if m]
    results = {}
    for mode in modes:
        results[mode] = run_mode(mode, states, jobs, with_semantic, args.limit, args.stride)

    payload = {
        "experiment_id": EXPERIMENT_ID,
        "round": 31,
        "worker": "w3-external",
        "semantic_oracle_enabled": with_semantic,
        "semantic_tolerance": SEMANTIC_TOL,
        "semantic_unknown_gate_pairs": dict(sorted(_SEM_UNKNOWN.items())),
        "occurrence_cap": OCCURRENCE_CAP,
        "at_risk_row_cap": AT_RISK_ROW_CAP,
        "panel_stride": args.stride,
        "modes": results,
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
    }
    write_json(OUT / "census_summary.json", payload)
    for mode in modes:
        s = results[mode]
        print(json.dumps({k: s[k] for k in (
            "mode", "patterns", "windows", "windows_with_occurrence",
            "windows_with_at_risk", "windows_with_at_risk_semantic",
            "windows_with_blocked_occurrence", "windows_with_sem_blocked_occurrence",
            "occurrences_total", "occurrences_hypothesis_holds",
            "occurrences_sem_hypothesis_holds", "occurrences_blocked",
            "occurrences_sem_blocked", "windows_cap_truncated")},
            indent=2, sort_keys=True))
    print("self_check_failures:", payload["self_check_failures"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
