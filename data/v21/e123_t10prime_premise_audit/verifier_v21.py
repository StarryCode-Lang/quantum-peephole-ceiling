"""Independent verifier for the sealed E123 v20 artefact set (round 31, W4).

Independence contract
---------------------
This script does NOT import ``driver_v20.py``, does NOT import
``scripts/e110_gap_sum_probe.py`` and does NOT touch
``src.optimisation.certified_landscape`` (neither ``iter_legal_actions``,
``_exchange_actions`` nor ``_commutes``).  It rebuilds everything it checks from
the frozen inputs with its own code:

  * gate unitaries are built with plain numpy (kron / permutation matrices), not
    with qiskit ``Operator``;
  * exchange-only reachability is computed with a level-set frontier over
    permutations, not with the driver's deque BFS;
  * the enumeration, the certified selection, the matrix-oracle columns, the
    summary aggregates and the manifest are all re-derived and compared.

Columns that can only be produced by the frozen engine (``premise_engine``,
``status_*``, ``depth_*``, ``states_seen``, ``expanded``, ``pruned``,
``isolated``, ``root_*``, ``exactness_status``) are checked for internal
consistency only; they are NOT re-derived here.

Usage:  python verifier_v20.py --dir <sealed artefact directory>
Exit 0 = every check passed; exit 1 = at least one check failed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"

FILLER_NAMES = ("h", "x", "rz")
FILLER_ANGLE = 0.23
CERTIFY_LENGTHS = (3, 4, 5)
CLASS_PRIORITY = ("BOTH_BLOCKED", "SHORTER_SIDE_BLOCKED", "LONGER_SIDE_BLOCKED")
ATOL = 1e-10

FAILURES: list[str] = []


def fail(msg: str) -> None:
    FAILURES.append(msg)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


# --------------------------------------------------------------- own unitaries
_I2 = np.array([[1.0 + 0j, 0j], [0j, 1.0 + 0j]])
_X = np.array([[0j, 1.0 + 0j], [1.0 + 0j, 0j]])
_H = np.array([[1 / math.sqrt(2) + 0j, 1 / math.sqrt(2) + 0j],
               [1 / math.sqrt(2) + 0j, -1 / math.sqrt(2) + 0j]])
_Z = np.array([[1.0 + 0j, 0j], [0j, -1.0 + 0j]])


def _embed_single(mat2: np.ndarray, qubit: int, n: int) -> np.ndarray:
    """Big-endian embedding: qubit 0 is the most significant tensor factor."""
    out = np.array([[1.0 + 0j]])
    for index in range(n):
        out = np.kron(out, mat2 if index == qubit else _I2)
    return out


def _embed_cx(control: int, target: int, n: int) -> np.ndarray:
    dim = 1 << n
    out = np.zeros((dim, dim), dtype=complex)
    for state in range(dim):
        bit_c = (state >> (n - 1 - control)) & 1
        out_state = state
        if bit_c:
            out_state = state ^ (1 << (n - 1 - target))
        out[out_state][state] = 1.0 + 0j
    return out


_U_CACHE: dict[tuple, np.ndarray] = {}


def unitary(op: tuple[str, tuple[int, ...], float | None], n: int) -> np.ndarray:
    key = (op[0], tuple(op[1]), None if op[2] is None else float(op[2]), n)
    cached = _U_CACHE.get(key)
    if cached is not None:
        return cached
    name, qubits, angle = op
    if name == "h":
        mat = _embed_single(_H, qubits[0], n)
    elif name == "x":
        mat = _embed_single(_X, qubits[0], n)
    elif name == "z":
        mat = _embed_single(_Z, qubits[0], n)
    elif name == "rz":
        theta = float(angle or 0.0)
        e = complex(math.cos(-theta / 2), math.sin(-theta / 2))
        f = complex(math.cos(theta / 2), math.sin(theta / 2))
        mat = _embed_single(np.array([[e, 0j], [0j, f]]), qubits[0], n)
    elif name == "cx":
        mat = _embed_cx(qubits[0], qubits[1], n)
    else:
        raise ValueError(f"unsupported gate {name!r}")
    _U_CACHE[key] = mat
    return mat


def commutes(a, b, n: int) -> bool:
    ua, ub = unitary(a, n), unitary(b, n)
    return bool(np.allclose(ua @ ub, ub @ ua, atol=ATOL))


# ------------------------------------------------------------ own rule loading
def load_selected_rules() -> list[dict[str, Any]]:
    library = json.loads(RULE_LIBRARY.read_text(encoding="utf-8"))
    selected = [rule for rule in library["rules"]
                if rule.get("rule_family") == "quartz_v1"
                and rule.get("symbolic_status") == "PASS"
                and int(rule.get("cost_delta", 0)) < 0
                and int(rule.get("source_gate_count", 0)) >= 3]
    selected.sort(key=lambda rule: rule["rule_id"])
    return selected


def source_ops(rule: dict[str, Any]) -> list[tuple[str, tuple[int, ...], float | None]]:
    labels = list(rule["source"].get("parameter_labels") or [])
    table = {label: 0.11 + 0.07 * index for index, label in enumerate(sorted(set(labels)))}
    out: list[tuple[str, tuple[int, ...], float | None]] = []
    rz_index = 0
    for operation in rule["source"]["operations"]:
        name = str(operation["name"])
        qubits = tuple(int(q) for q in operation["qubits"])
        angle = None
        if name == "rz":
            label = labels[rz_index] if rz_index < len(labels) else "rz_default"
            rz_index += 1
            angle = table.get(label, 0.11)
        out.append((name, qubits, angle))
    return out


# ------------------------------------------- own exchange-only reachability
def reachable_contiguous(gates: list[tuple[str, tuple[int, ...], float | None]],
                         pattern: list[int], n: int) -> tuple[int, int, int | None]:
    size = len(gates)
    adj = [[commutes(gates[i], gates[j], n) if i != j else True
            for j in range(size)] for i in range(size)]

    def is_contiguous(order: tuple[int, ...]) -> bool:
        positions = sorted(order.index(p) for p in pattern)
        return positions == list(range(positions[0], positions[0] + len(pattern)))

    start = tuple(range(size))
    distance = {start: 0}
    frontier = {start}
    closings = 0
    best: int | None = None
    depth = 0
    while frontier:
        next_frontier = set()
        for order in frontier:
            if is_contiguous(order):
                closings += 1
                if best is None or depth < best:
                    best = depth
            for slot in range(size - 1):
                left, right = order[slot], order[slot + 1]
                if not adj[left][right]:
                    continue
                swapped = order[:slot] + (right, left) + order[slot + 2:]
                if swapped not in distance:
                    distance[swapped] = depth + 1
                    next_frontier.add(swapped)
        frontier = next_frontier
        depth += 1
    return len(distance), closings, best


# ------------------------------------------------------------------ re-derive
def expected_class(premise_ok: int, has_outer: int, left_free: int, right_free: int,
                   k: int, length: int) -> str:
    if not premise_ok:
        return "PREMISE_VIOLATED"
    if not has_outer:
        return "NO_OUTER_BLOCKER"
    if not left_free and not right_free:
        return "BOTH_BLOCKED"
    blocked_length = (length - k) if left_free else k
    return "SHORTER_SIDE_BLOCKED" if blocked_length < length - blocked_length else "LONGER_SIDE_BLOCKED"


def derive_enumeration() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rule in load_selected_rules():
        ops = source_ops(rule)
        num_qubits = int(rule["source"]["num_qubits"])
        n = num_qubits + 1
        used = sorted({q for op in ops for q in op[1]})
        qubits = sorted(set(used) | {num_qubits})
        for gap_index in range(len(ops) - 1):
            for name in FILLER_NAMES:
                for qubit in qubits:
                    angle = FILLER_ANGLE if name == "rz" else None
                    filler = (name, (qubit,), angle)
                    length = len(ops)
                    k = gap_index + 1
                    p_ok = int(commutes(filler, ops[gap_index], n)
                               and commutes(filler, ops[gap_index + 1], n))
                    left_blockers = [j + 1 for j in range(0, gap_index)
                                     if not commutes(filler, ops[j], n)]
                    right_blockers = [j + 1 for j in range(gap_index + 2, length)
                                      if not commutes(filler, ops[j], n)]
                    left_free = int(not left_blockers)
                    right_free = int(not right_blockers)
                    has_outer = int(bool(left_blockers or right_blockers))
                    if left_free and right_free:
                        cost = min(k, length - k)
                    elif left_free:
                        cost = k
                    elif right_free:
                        cost = length - k
                    else:
                        cost = None
                    row = {
                        "rule_id": rule["rule_id"], "L": length, "gap_k": k,
                        "filler": f"{name}@{qubit}:" + ("ancilla" if qubit >= num_qubits
                                                        else "rule_qubit"),
                        "filler_name": name, "filler_qubit": qubit,
                        "filler_site": "ancilla" if qubit >= num_qubits else "rule_qubit",
                        "num_qubits": num_qubits,
                        "premise_matrix": p_ok, "premise_ok": p_ok,
                        "left_blockers_matrix": ";".join(str(v) for v in left_blockers),
                        "right_blockers_matrix": ";".join(str(v) for v in right_blockers),
                        "has_outer_blocker": has_outer,
                        "left_free": left_free, "right_free": right_free,
                        "predicted_exchanges": "" if cost is None else cost,
                        "predicted_depth": "" if cost is None else 1 + cost,
                        "h_prime": 1 + min(k, length - k),
                    }
                    row["predicted_class"] = expected_class(
                        p_ok, has_outer, left_free, right_free, k, length)
                    rows.append(row)
    return rows


# --------------------------------------------------------------------- checks
def verify_manifest(directory: Path) -> None:
    manifest_path = directory / "MANIFEST.json"
    if not manifest_path.is_file():
        fail("MANIFEST.json missing")
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", {})
    check("MANIFEST.json" not in files, "MANIFEST.json must not hash itself")
    for name, digest in files.items():
        target = directory / name
        if not target.is_file():
            fail(f"manifest entry {name} is not a file")
            continue
        actual = sha256_file(target)
        check(actual == digest, f"sha256 mismatch for {name}")
    on_disk = {p.name for p in directory.glob("*") if p.is_file() and p.name != "MANIFEST.json"}
    check(on_disk == set(files), f"manifest file set mismatch: {sorted(on_disk ^ set(files))}")


def verify_protocol(directory: Path) -> None:
    protocol = json.loads((directory / "protocol.json").read_text(encoding="utf-8"))
    oracle_b = protocol.get("certification", {}).get("oracle_B", {})
    check(oracle_b.get("time_budget_seconds") is None,
          "protocol must declare time_budget_seconds = null (determinism)")
    check("state_budget" in oracle_b, "protocol must declare a state budget")
    check(protocol.get("certification", {}).get("scope", "").startswith("complete"),
          "protocol must declare the certification scope")


def verify_enumeration(directory: Path) -> list[dict[str, str]]:
    rows = read_csv(directory / "premise_enumeration.csv")
    expected = derive_enumeration()
    check(len(rows) == len(expected),
          f"enumeration row count {len(rows)} != re-derived {len(expected)}")
    if len(rows) != len(expected):
        return rows
    keys = ("rule_id", "L", "gap_k", "filler", "filler_name", "filler_qubit", "filler_site",
            "num_qubits", "premise_matrix", "premise_ok", "left_blockers_matrix",
            "right_blockers_matrix", "has_outer_blocker", "left_free", "right_free",
            "predicted_exchanges", "predicted_depth", "h_prime", "predicted_class")
    mismatches = 0
    for index, (got, want) in enumerate(zip(rows, expected)):
        for key in keys:
            if str(got[key]) != str(want[key]):
                mismatches += 1
                if mismatches <= 5:
                    fail(f"enumeration row {index} column {key}: file={got[key]!r} "
                         f"re-derived={want[key]!r}")
    check(mismatches == 0, f"{mismatches} enumeration cell mismatches")
    for row in rows:
        check(row["premise_ok"] in ("0", "1"), "premise_ok must be 0/1")
        check(int(row["premise_ok"]) == (int(row["premise_engine"]) & int(row["premise_matrix"])),
              f"premise_ok not equal to premise_engine AND premise_matrix for {row['filler']}")
    return rows


def verify_selection(directory: Path, enum_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    keep = [r for r in enum_rows
            if r["premise_ok"] == "1" and r["has_outer_blocker"] == "1"
            and int(r["L"]) in CERTIFY_LENGTHS]
    best: dict[tuple[str, int], dict[str, str]] = {}
    for row in keep:
        key = (row["rule_id"], int(row["gap_k"]))
        current = best.get(key)
        if current is None or (CLASS_PRIORITY.index(row["predicted_class"])
                               < CLASS_PRIORITY.index(current["predicted_class"])):
            best[key] = row
    ordered = sorted(best.values(), key=lambda r: (r["rule_id"], int(r["gap_k"])))
    selection = json.loads((directory / "certify_selection.json").read_text(encoding="utf-8"))
    check(selection["selected"] == len(ordered),
          f"certify_selection selected={selection['selected']} != re-derived {len(ordered)}")
    audit = read_csv(directory / "premise_audit.csv")
    check(len(audit) == len(ordered), f"premise_audit rows {len(audit)} != {len(ordered)}")
    if len(audit) == len(ordered):
        for index, (got, want) in enumerate(zip(audit, ordered)):
            check(got["instance_id"] == f"I{index:04d}", f"instance_id order broken at {index}")
            check(got["rule_id"] == want["rule_id"] and got["gap_k"] == want["gap_k"],
                  f"audit row {index} does not match the re-derived selection")
            check(got["filler"] == want["filler"], f"audit row {index} filler mismatch")
            check(got["predicted_class"] == want["predicted_class"],
                  f"audit row {index} class mismatch")
    return audit


def verify_oracle_columns(directory: Path, audit: list[dict[str, str]]) -> None:
    rules = {rule["rule_id"]: rule for rule in load_selected_rules()}
    for row in audit:
        rule = rules.get(row["rule_id"])
        if rule is None:
            fail(f"audit rule {row['rule_id']} not in the frozen selection")
            continue
        ops = source_ops(rule)
        num_qubits = int(rule["source"]["num_qubits"])
        n = num_qubits + 1
        gap_index = int(row["gap_k"]) - 1
        name = row["filler_name"]
        qubit = int(row["filler_qubit"])
        filler = (name, (qubit,), FILLER_ANGLE if name == "rz" else None)
        gates: list[tuple[str, tuple[int, ...], float | None]] = []
        pattern: list[int] = []
        for index, op in enumerate(ops):
            pattern.append(len(gates))
            gates.append(op)
            if index == gap_index:
                gates.append(filler)
        reachable, closings, best = reachable_contiguous(gates, pattern, n)
        check(str(reachable) == row["oracle_matrix_reachable"],
              f"{row['instance_id']}: oracle_matrix_reachable {row['oracle_matrix_reachable']} "
              f"!= {reachable}")
        check(str(closings) == row["oracle_matrix_contiguous"],
              f"{row['instance_id']}: oracle_matrix_contiguous {row['oracle_matrix_contiguous']} "
              f"!= {closings}")
        want = "" if best is None else str(best)
        check(want == row["oracle_matrix_min_swaps"],
              f"{row['instance_id']}: oracle_matrix_min_swaps {row['oracle_matrix_min_swaps']!r} "
              f"!= {want!r}")
        check(row["oracle_contiguous_reachable"] == ("1" if closings > 0 else "0"),
              f"{row['instance_id']}: oracle_contiguous_reachable inconsistent")
        check(row["h_prime"] == str(1 + min(gap_index + 1, len(ops) - (gap_index + 1))),
              f"{row['instance_id']}: h_prime mismatch")


def verify_audit_consistency(audit: list[dict[str, str]]) -> None:
    required = ("isolated", "states_seen", "expanded", "pruned", "exactness_status")
    for row in audit:
        for column in required:
            check(row.get(column, "") != "", f"{row['instance_id']}: column {column} is empty")
        check(row["classification"] in (
            "PREMISE_VIOLATED", "PREMISE_OK_BOUND_VIOLATED", "PREMISE_OK_BOUND_HOLDS",
            "TRUNCATED"), f"{row['instance_id']}: unknown classification")
        exact = row["status_h_plus_2"].startswith("EXACT")
        if row["classification"] == "PREMISE_OK_BOUND_VIOLATED":
            check(exact, f"{row['instance_id']}: violation without an EXACT status")
            check(row["depth_h_plus_2"] == "" or int(row["depth_h_plus_2"]) > int(row["h_prime"]),
                  f"{row['instance_id']}: violation row does not violate the bound")
        if row["classification"] == "TRUNCATED":
            check(not exact, f"{row['instance_id']}: TRUNCATED but status is EXACT")
        if row["classification"] == "PREMISE_OK_BOUND_HOLDS":
            check(row["depth_h_plus_2"] != "" and int(row["depth_h_plus_2"]) <= int(row["h_prime"]),
                  f"{row['instance_id']}: BOUND_HOLDS but depth is not <= H'")
        if row["isolated"] == "1":
            check(int(row["root_reducing"]) == 0,
                  f"{row['instance_id']}: isolated flag contradicts root_reducing")


def verify_negative(directory: Path, audit: list[dict[str, str]]) -> list[dict[str, str]]:
    negative = read_csv(directory / "negative_probe.csv")
    check(len(negative) == len(audit),
          f"negative_probe rows {len(negative)} != audit rows {len(audit)}")
    ids = {row["instance_id"] for row in negative}
    check(ids == {row["instance_id"] for row in audit}, "negative_probe instance ids differ")
    for row in negative:
        check(row["verdict"] in ("CONTROL_TRUNCATED", "CONTROL_BOUND_RESTORED",
                                 "CONTROL_BOUND_STILL_VIOLATED"),
              f"{row['instance_id']}: unknown negative verdict")
        if row["verdict"] == "CONTROL_BOUND_RESTORED":
            check(row["control_depth_h"] != ""
                  and int(row["control_depth_h"]) <= int(row["h_prime"]),
                  f"{row['instance_id']}: restored verdict but depth > H'")
        check(row["control_filler"].endswith(":ancilla"),
              f"{row['instance_id']}: control filler must sit on a fresh ancilla")
    return negative


def verify_domain(directory: Path) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    domain = read_csv(directory / "applicability_domain.csv")
    construction = read_csv(directory / "construction_check.csv")
    check(len(domain) == 543, f"applicability_domain population {len(domain)} != 543")
    for row in construction:
        gaps = tuple(int(v) for v in row["gaps"].split(";"))
        length = len(gaps) + 1
        required = sum(g * min(k + 1, length - (k + 1)) for k, g in enumerate(gaps))
        check(int(row["swaps_required"]) == required,
              f"construction row {row['rule_id']}: swaps_required != sum g_k*min(k,L-k)")
        check(row["all_swaps_legal"] == "1", f"construction row {row['rule_id']}: illegal swap")
        check(row["pattern_contiguous_after"] == "1",
              f"construction row {row['rule_id']}: pattern not contiguous")
        check(row["pattern_order_preserved"] == "1",
              f"construction row {row['rule_id']}: pattern order broken")
        check(row["matches_H_prime_minus_1"] == "1",
              f"construction row {row['rule_id']}: construction not optimal")
    return domain, construction


def verify_summary(directory: Path, enum_rows: list[dict[str, str]],
                   audit: list[dict[str, str]], negative: list[dict[str, str]],
                   domain: list[dict[str, str]],
                   construction: list[dict[str, str]]) -> None:
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    keep = [r for r in enum_rows if r["premise_ok"] == "1" and r["has_outer_blocker"] == "1"]
    violated = [r for r in audit if r["classification"] == "PREMISE_OK_BOUND_VIOLATED"]
    en = summary["enumeration"]
    check(en["placements_enumerated"] == len(enum_rows), "summary placements_enumerated")
    check(en["premise_ok"] == sum(1 for r in enum_rows if r["premise_ok"] == "1"),
          "summary premise_ok")
    check(en["premise_ok_and_outer_blocked"] == len(keep), "summary premise_ok_and_outer_blocked")
    check(en["rules_selected"] == len({r["rule_id"] for r in enum_rows}), "summary rules_selected")
    check(en["analytic_bound_violation_predicted"] == sum(
        1 for r in keep if r["predicted_depth"] == ""
        or int(r["predicted_depth"]) > int(r["h_prime"])),
        "summary analytic_bound_violation_predicted")
    ce = summary["certification"]
    check(ce["certified"] == len(audit), "summary certified")
    check(ce["PREMISE_OK_BOUND_VIOLATED"] == len(violated), "summary violated count")
    check(ce["PREMISE_OK_BOUND_HOLDS"] == sum(
        1 for r in audit if r["classification"] == "PREMISE_OK_BOUND_HOLDS"), "summary holds")
    check(ce["TRUNCATED"] == sum(1 for r in audit if r["classification"] == "TRUNCATED"),
          "summary truncated")
    check(ce["isolated"] == sum(1 for r in audit if r["isolated"] == "1"), "summary isolated")
    check(ce["violated_rules"] == len({r["rule_id"] for r in violated}), "summary violated_rules")
    check(ce["violated_all_isolated"] == sum(1 for r in violated if r["isolated"] == "1"),
          "summary violated_all_isolated")
    check(summary["negative_probe"]["n"] == len(negative), "summary negative n")
    check(summary["negative_probe"]["bound_restored"] == sum(
        1 for r in negative if r["verdict"] == "CONTROL_BOUND_RESTORED"),
        "summary bound_restored")
    check(summary["applicability_domain"]["population"] == len(domain), "summary domain population")
    check(summary["applicability_domain"]["in_stronger_condition"] == sum(
        1 for r in domain if r["all_fillers_commute_all_pattern"] == "1"),
        "summary in_stronger_condition")
    check(summary["construction_check"]["rows"] == len(construction), "summary construction rows")
    check(summary["construction_check"]["swaps_equal_sum_g_min"] == sum(
        1 for r in construction if r["matches_H_prime_minus_1"] == "1"),
        "summary swaps_equal_sum_g_min")
    check(summary["self_checks_passed"] == summary["self_checks_total"],
          "driver self-checks did not all pass")
    check(all(summary["self_checks"].values()), "a driver self-check is false")
    for key in ("verdict", "question", "inputs"):
        check(key in summary, f"summary missing {key}")
    text = json.dumps(summary)
    for banned in ("elapsed", "wall_clock", "timestamp", "seconds"):
        check(banned not in text, f"summary must not carry wall-clock field {banned!r}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", required=True)
    args = parser.parse_args()
    directory = Path(args.dir).resolve()

    verify_manifest(directory)
    verify_protocol(directory)
    enum_rows = verify_enumeration(directory)
    audit = verify_selection(directory, enum_rows)
    verify_oracle_columns(directory, audit)
    verify_audit_consistency(audit)
    negative = verify_negative(directory, audit)
    domain, construction = verify_domain(directory)
    verify_summary(directory, enum_rows, audit, negative, domain, construction)

    if FAILURES:
        print(f"VERIFIER FAILED: {len(FAILURES)} problem(s)")
        for message in FAILURES[:40]:
            print("  -", message)
        return 1
    print("VERIFIER OK: every independent check passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
