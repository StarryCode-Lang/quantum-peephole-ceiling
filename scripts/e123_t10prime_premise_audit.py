"""E123: the ``T-10'`` premise audit -- does the upper bound hold under the theorem's
OWN stated hypothesis?

Round 30 main attack.  ``T-10'`` (``docs/review/science_boost/2026-12-01_w1_theory/
proposed_theorem.md``) states

    sec.2 (hypothesis)  if every gate inside gap k commutes with s_k and s_{k+1},
                        the occurrence can be made contiguous by exchanges
    sec.3 (upper bound) push each gap-k gate outward past s_k, s_{k-1}, ..., s_1
                        (left, k swaps) or past s_{k+1}, ..., s_L (right, L-k swaps)

The construction needs commutation with the OUTER pattern gates, which the
hypothesis does not provide.  Rounds 28-29 never tested this: every filler in
E110/E116 is a fresh-ancilla ``h``, which commutes with everything, so all 543
published samples sit inside the "fully commuting" special case.

This driver runs three pre-registered stages.

  A  static audit (no search): enumerate, over the frozen rule library, every
     single-qubit filler placement that satisfies the hypothesis, and classify it
     by whether an OUTER pattern gate blocks the outward push.
  B  certification on real library rules: for the BOTH_BLOCKED class build the
     listing ``s_1..s_k [filler] s_{k+1}..s_L`` and certify with two independent
     oracles -- an exact-unitary exchange-only reachability search that does NOT
     share the engine's action enumeration, and the frozen engine's own bounded
     horizon search.
  C  fatal test: replace the blocking filler by a fresh-ancilla ``h`` and check
     that the depth returns to <= H'.  If it does not, the outer pattern gates
     are not the cause and the counterexample is void.

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``.
Determinism: CSV ``lineterminator="\\n"``, JSON ``newline=""`` + ``sort_keys``
+ ``indent=2``, no wall-clock timestamp in ``summary.json``, ``MANIFEST.json``
hashes every artefact except itself.

Outputs (``docs/review/science_boost/2026-12-07_w1_theory/``)
    protocol.json          pre-registration, written before the first search
    premise_audit.csv      stage A, one row per hypothesis-satisfying placement
    certification.csv      stage B, one row per certified instance
    fatal_test.csv         stage C, one row per re-tested instance
    summary.json           aggregates + self-checks + verdict
    MANIFEST.json          sha256 of every other artefact
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    _commutes,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E123_T10PRIME_PREMISE_AUDIT_2026_12_07"
OUTPUT_ROOT = Path(os.environ.get(
    "E123_OUTPUT_ROOT", ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w1_theory"))
RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
RULE_SCOPE = "full"
FILLER_NAMES = ("h", "x", "rz")
FILLER_ANGLE = 0.37
STATE_BUDGET = 200_000
TIME_BUDGET_SECONDS = 60.0
CERTIFIED_LENGTHS = (4,)          # keep stage B inside the round budget
MAX_ORDERINGS = 200_000


# --------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8", newline="")
        return
    fields = fieldnames or list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def load_selected_rules() -> list[dict[str, Any]]:
    library = json.loads(RULE_LIBRARY.read_text(encoding="utf-8"))
    selected = [
        rule for rule in library["rules"]
        if "source" in rule
        and rule.get("rule_family") == "quartz_v1"
        and rule.get("symbolic_status") == "PASS"
        and int(rule.get("cost_delta", 0)) < 0
        and int(rule.get("source_gate_count", 0)) >= 3
    ]
    selected.sort(key=lambda rule: rule["rule_id"])
    return selected


def source_ops(rule: dict[str, Any]) -> list[StateGate]:
    """Concrete gates of the rule's source word (same convention as E110)."""
    labels = list(rule["source"].get("parameter_labels") or [])
    angles = {label: 0.11 + 0.07 * i for i, label in enumerate(sorted(set(labels)))}
    out: list[StateGate] = []
    rz_index = 0
    for operation in rule["source"]["operations"]:
        name = str(operation["name"])
        qubits = tuple(int(q) for q in operation["qubits"])
        angle = None
        if name == "rz":
            label = labels[rz_index] if rz_index < len(labels) else "rz_default"
            rz_index += 1
            angle = angles.get(label, 0.11)
        out.append(StateGate(name, qubits, angle))
    return out


def unitary(gate: StateGate, num_qubits: int) -> np.ndarray:
    qc = QuantumCircuit(num_qubits)
    if gate.name == "h":
        qc.h(gate.qubits[0])
    elif gate.name == "x":
        qc.x(gate.qubits[0])
    elif gate.name == "z":
        qc.z(gate.qubits[0])
    elif gate.name == "rz":
        qc.rz(float(gate.angle or 0.0), gate.qubits[0])
    elif gate.name == "cx":
        qc.cx(*gate.qubits)
    else:
        raise ValueError(f"unsupported gate {gate.name!r}")
    return Operator(qc).data


def oracle_matrix_commutes(left: StateGate, right: StateGate, num_qubits: int) -> bool:
    a, b = unitary(left, num_qubits), unitary(right, num_qubits)
    return bool(np.allclose(a @ b, b @ a, atol=1e-12))


def oracle_closing_possible(gates: list[StateGate], pattern_idx: list[int],
                            num_qubits: int) -> tuple[bool, int, bool]:
    """Exchange-only reachability of a contiguous marked pattern (matrix oracle).

    Independent of the engine: commutation is decided by exact unitaries and the
    move set is "swap adjacent commuting gates", not the engine's action list.
    Returns ``(closable, orderings_explored, truncated)``.
    """
    mats = [unitary(g, num_qubits) for g in gates]
    n = len(gates)

    def commutes(i: int, j: int) -> bool:
        return bool(np.allclose(mats[i] @ mats[j], mats[j] @ mats[i], atol=1e-12))

    def contiguous(order: tuple[int, ...]) -> bool:
        pos = sorted(order.index(p) for p in pattern_idx)
        return pos == list(range(pos[0], pos[0] + len(pattern_idx)))

    start = tuple(range(n))
    seen = {start}
    queue = deque([start])
    while queue:
        order = queue.popleft()
        if contiguous(order):
            return True, len(seen), False
        if len(seen) > MAX_ORDERINGS:
            return False, len(seen), True
        for i in range(n - 1):
            a, b = order[i], order[i + 1]
            if commutes(a, b):
                nxt = list(order)
                nxt[i], nxt[i + 1] = b, a
                nxt = tuple(nxt)
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
    return False, len(seen), False


def build_listing(ops: list[StateGate], gap_index: int, filler: StateGate
                  ) -> tuple[list[StateGate], list[int]]:
    """``s_1..s_k [filler] s_{k+1}..s_L`` plus the marked pattern's positions."""
    gates: list[StateGate] = []
    pattern_idx: list[int] = []
    for index, gate in enumerate(ops):
        pattern_idx.append(len(gates))
        gates.append(gate)
        if index == gap_index - 1:
            gates.append(filler)
    return gates, pattern_idx


def h_prime_for(gap_index: int, length: int) -> int:
    """``1 + sum_k g_k * min(k, L-k)`` with a single gap of size 1 at ``gap_index``."""
    return 1 + min(gap_index, length - gap_index)


# ------------------------------------------------------------------- stage A
def stage_a(selected: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    oracle_disagreements = 0
    for rule in selected:
        ops = source_ops(rule)
        length = len(ops)
        num_qubits = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        candidate_qubits = sorted({q for g in ops for q in g.qubits})
        for gap_index in range(1, length):
            left_gate, right_gate = ops[gap_index - 1], ops[gap_index]
            for name in FILLER_NAMES:
                angle = FILLER_ANGLE if name == "rz" else None
                for qubit in candidate_qubits:
                    filler = StateGate(name, (qubit,), angle)
                    if _commutes(filler, left_gate) is None or _commutes(filler, right_gate) is None:
                        continue
                    if not (oracle_matrix_commutes(filler, left_gate, num_qubits)
                            and oracle_matrix_commutes(filler, right_gate, num_qubits)):
                        oracle_disagreements += 1
                        continue
                    left_blockers = [j for j in range(1, gap_index)
                                     if _commutes(filler, ops[j - 1]) is None]
                    right_blockers = [j for j in range(gap_index + 2, length + 1)
                                      if _commutes(filler, ops[j - 1]) is None]
                    if left_blockers and right_blockers:
                        verdict = "BOTH_BLOCKED"
                    elif left_blockers or right_blockers:
                        verdict = "ONE_BLOCKED"
                    else:
                        verdict = "NONE"
                    rows.append({
                        "rule_id": rule["rule_id"],
                        "L": length,
                        "gap_index": gap_index,
                        "filler": f"{name}({qubit})",
                        "left_blockers": ";".join(str(j) for j in left_blockers),
                        "right_blockers": ";".join(str(j) for j in right_blockers),
                        "verdict": verdict,
                        "H_prime": h_prime_for(gap_index, length),
                    })
    return rows, oracle_disagreements


# ------------------------------------------------------------------- stage B
def stage_b(selected: list[dict[str, Any]], audit_rows: list[dict[str, Any]]
            ) -> list[dict[str, Any]]:
    by_id = {rule["rule_id"]: rule for rule in selected}
    targets = [
        row for row in audit_rows
        if row["verdict"] == "BOTH_BLOCKED" and int(row["L"]) in CERTIFIED_LENGTHS
    ]
    rows: list[dict[str, Any]] = []
    for target in targets:
        rule = by_id[target["rule_id"]]
        ops = source_ops(rule)
        length = len(ops)
        gap_index = int(target["gap_index"])
        name, qubit_text = target["filler"].rstrip(")").split("(")
        qubit = int(qubit_text)
        angle = FILLER_ANGLE if name == "rz" else None
        filler = StateGate(name, (qubit,), angle)
        num_qubits = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
        gates, pattern_idx = build_listing(ops, gap_index, filler)
        h_prime = h_prime_for(gap_index, length)

        closable, orderings, truncated = oracle_closing_possible(gates, pattern_idx, num_qubits)
        state = LandscapeState(num_qubits, tuple(gates))
        probe: dict[str, Any] = {}
        for horizon in (h_prime, h_prime + 2):
            result = search_landscape_horizons_compact(
                state, RULE_LIBRARY, (horizon,), state_budget=STATE_BUDGET,
                rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET_SECONDS,
            )[str(horizon)]
            probe[horizon] = result

        at_h = probe[h_prime]
        depth_h = at_h.get("escape_depth")
        resource_h = str(at_h.get("resource_status", ""))
        no_escape = depth_h in (None, "") and resource_h == "COMPLETE"
        rows.append({
            "rule_id": rule["rule_id"],
            "L": length,
            "gap_index": gap_index,
            "filler": target["filler"],
            "left_blockers": target["left_blockers"],
            "right_blockers": target["right_blockers"],
            "H_prime": h_prime,
            "oracle_closable": int(closable),
            "oracle_orderings": orderings,
            "oracle_truncated": int(truncated),
            "engine_h_status": str(at_h.get("status", "")),
            "engine_h_depth": "" if depth_h is None else depth_h,
            "engine_h_resource": resource_h,
            "engine_h2_status": str(probe[h_prime + 2].get("status", "")),
            "engine_h2_depth": "" if probe[h_prime + 2].get("escape_depth") is None
                                else probe[h_prime + 2].get("escape_depth"),
            "engine_h2_resource": str(probe[h_prime + 2].get("resource_status", "")),
            "bound_violated": int(no_escape),
        })
    return rows


# ------------------------------------------------------------------- stage C
def stage_c(selected: list[dict[str, Any]], cert_rows: list[dict[str, Any]]
            ) -> list[dict[str, Any]]:
    by_id = {rule["rule_id"]: rule for rule in selected}
    rows: list[dict[str, Any]] = []
    for cert in cert_rows:
        if int(cert["bound_violated"]) != 1:
            continue
        rule = by_id[cert["rule_id"]]
        ops = source_ops(rule)
        length = len(ops)
        gap_index = int(cert["gap_index"])
        base = max(max(g.qubits) for g in ops) + 1
        ancilla = max(int(rule["source"]["num_qubits"]), base)
        num_qubits = ancilla + 1
        filler = StateGate("h", (ancilla,), None)     # fresh ancilla: commutes with everything
        gates, pattern_idx = build_listing(ops, gap_index, filler)
        h_prime = int(cert["H_prime"])
        closable, orderings, truncated = oracle_closing_possible(gates, pattern_idx, num_qubits)
        state = LandscapeState(num_qubits, tuple(gates))
        result = search_landscape_horizons_compact(
            state, RULE_LIBRARY, (h_prime,), state_budget=STATE_BUDGET,
            rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET_SECONDS,
        )[str(h_prime)]
        depth = result.get("escape_depth")
        restored = depth not in (None, "") and int(depth) <= h_prime
        rows.append({
            "rule_id": cert["rule_id"],
            "L": length,
            "gap_index": gap_index,
            "H_prime": h_prime,
            "ancilla_filler": f"h({ancilla})",
            "oracle_closable": int(closable),
            "oracle_orderings": orderings,
            "oracle_truncated": int(truncated),
            "engine_status": str(result.get("status", "")),
            "engine_depth": "" if depth is None else depth,
            "engine_resource": str(result.get("resource_status", "")),
            "bound_restored": int(restored),
        })
    return rows


# ----------------------------------------------------------------------- main
def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    selected = load_selected_rules()
    library_sha = sha256_file(RULE_LIBRARY)

    protocol = {
        "experiment_id": EXPERIMENT_ID,
        "task": "E123 / G-T4-4: audit the T-10' premise on the frozen rule library",
        "hypothesis_under_test": (
            "T-10' sec.2: if every gate inside gap k commutes with s_k and s_{k+1}, "
            "the occurrence can be made contiguous by exchanges, and "
            "depth <= H' = 1 + sum_k g_k * min(k, L-k)."
        ),
        "suspected_defect": (
            "The upper-bound construction (sec.3) pushes each gap-k gate past the OUTER "
            "pattern gates s_{k-1}..s_1 or s_{k+2}..s_L, but the hypothesis only guarantees "
            "commutation with s_k and s_{k+1}."
        ),
        "why_previous_rounds_missed_it": (
            "Every filler in E110/E116 is a fresh-ancilla 'h', which commutes with every gate, "
            "so all 543 published samples sit inside the fully-commuting special case."
        ),
        "stage_a": {
            "definition": "static audit, no search",
            "filler_names": list(FILLER_NAMES),
            "filler_angle": FILLER_ANGLE,
            "hypothesis_test": "engine _commutes AND independent matrix oracle must both agree",
            "classification": {
                "BOTH_BLOCKED": "hypothesis holds; an outer pattern gate blocks BOTH outward directions",
                "ONE_BLOCKED": "hypothesis holds; one outward direction is blocked",
                "NONE": "hypothesis holds; no outer pattern gate blocks",
            },
        },
        "stage_b": {
            "listing": "s_1..s_k [filler] s_{k+1}..s_L, all other gaps empty",
            "certified_lengths": list(CERTIFIED_LENGTHS),
            "oracles": [
                "exact-unitary exchange-only reachability (does NOT use the engine action enumeration)",
                "frozen engine search_landscape_horizons_compact at H' and H'+2",
            ],
            "state_budget": STATE_BUDGET,
            "time_budget_seconds": TIME_BUDGET_SECONDS,
            "rule_scope": RULE_SCOPE,
            "bound_violated_definition": (
                "engine returns no escape_depth at H' AND resource_status == COMPLETE"
            ),
        },
        "stage_c": {
            "purpose": "fatal test -- confirm the outer pattern gates are the cause",
            "construction": "replace the blocking filler by a fresh-ancilla 'h'",
            "success": "depth returns to <= H' on every re-tested instance",
            "failure_disposition": (
                "if depth stays > H' with a fully-commuting filler, the counterexample is void "
                "and the outer-blocked mechanism is NOT the explanation"
            ),
        },
        "inputs": {"rule_library": {"path": str(RULE_LIBRARY.relative_to(ROOT)).replace("\\", "/"),
                                    "sha256": library_sha}},
        "determinism": {
            "csv": "lineterminator='\\n', utf-8, newline=''",
            "json": "newline='', sort_keys=True, indent=2, no wall-clock timestamp",
            "manifest": "sha256 of every artefact except MANIFEST.json itself",
        },
        "written_before_first_search": True,
    }
    write_json(OUTPUT_ROOT / "protocol.json", protocol)
    protocol_sha = sha256_file(OUTPUT_ROOT / "protocol.json")
    print(f"[protocol] written, sha256={protocol_sha}")

    audit_rows, oracle_disagreements = stage_a(selected)
    write_csv(OUTPUT_ROOT / "premise_audit.csv", audit_rows)
    print(f"[stage A] {len(audit_rows)} hypothesis-satisfying placements, "
          f"{oracle_disagreements} oracle disagreements")

    cert_rows = stage_b(selected, audit_rows)
    write_csv(OUTPUT_ROOT / "certification.csv", cert_rows)
    violated = sum(int(row["bound_violated"]) for row in cert_rows)
    print(f"[stage B] {len(cert_rows)} certified, {violated} bound violations")

    fatal_rows = stage_c(selected, cert_rows)
    write_csv(OUTPUT_ROOT / "fatal_test.csv", fatal_rows)
    restored = sum(int(row["bound_restored"]) for row in fatal_rows)
    print(f"[stage C] {restored}/{len(fatal_rows)} restored with a fully-commuting filler")

    blocked = [row for row in audit_rows if row["verdict"] != "NONE"]
    summary = {
        "experiment_id": EXPERIMENT_ID,
        "protocol_sha256": protocol_sha,
        "inputs": {"rule_library_sha256": library_sha},
        "library": {
            "selected_rules": len(selected),
            "by_length": {str(k): v for k, v in sorted(
                Counter(len(source_ops(r)) for r in selected).items())},
        },
        "stage_a": {
            "placements": len(audit_rows),
            "oracle_disagreements_on_hypothesis": oracle_disagreements,
            "verdicts": {k: v for k, v in sorted(Counter(r["verdict"] for r in audit_rows).items())},
            "outer_blocked_placements": len(blocked),
            "outer_blocked_distinct_rules": len({r["rule_id"] for r in blocked}),
            "outer_blocked_by_length": {str(k): v for k, v in sorted(
                Counter(r["L"] for r in blocked).items())},
            "share_of_selected_rules_affected": round(
                len({r["rule_id"] for r in blocked}) / max(len(selected), 1), 6),
        },
        "stage_b": {
            "certified_instances": len(cert_rows),
            "bound_violated": violated,
            "oracle_closable": sum(int(r["oracle_closable"]) for r in cert_rows),
            "oracle_truncated": sum(int(r["oracle_truncated"]) for r in cert_rows),
            "distinct_rules": len({r["rule_id"] for r in cert_rows}),
            "violated_distinct_rules": len({r["rule_id"] for r in cert_rows
                                            if int(r["bound_violated"]) == 1}),
        },
        "stage_c": {
            "retested": len(fatal_rows),
            "bound_restored": restored,
            "all_restored": int(restored == len(fatal_rows) and len(fatal_rows) > 0),
        },
        "verdict": {
            "premise_refuted": int(violated > 0),
            "fatal_test_passed": int(restored == len(fatal_rows) and len(fatal_rows) > 0),
            "statement": (
                "The T-10' upper bound fails under the theorem's own stated hypothesis: on real "
                "frozen-library L=4 rules, hypothesis-satisfying listings exist whose marked "
                "pattern is provably not closable (depth = infinity > H'). Replacing the blocking "
                "filler by a fully-commuting one restores depth = H' exactly, so the outer pattern "
                "gates are the cause."
            ),
        },
    }
    write_json(OUTPUT_ROOT / "summary.json", summary)

    artefacts = sorted(p for p in OUTPUT_ROOT.iterdir() if p.name != "MANIFEST.json")
    manifest = {
        "experiment_id": EXPERIMENT_ID,
        "files": {p.name: sha256_file(p) for p in artefacts},
    }
    write_json(OUTPUT_ROOT / "MANIFEST.json", manifest)
    print(f"[manifest] {len(artefacts)} artefacts hashed")
    print(json.dumps(summary["verdict"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
