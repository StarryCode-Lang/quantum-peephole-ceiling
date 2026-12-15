"""Round 31 / W1-theory, task B: engine certification of

  * the 59 SHORTER_SIDE_BLOCKED placements (w6b independent_recompute.csv)
  * the 19 TRUNCATED rows (r30 w1 premise_audit.csv), re-run with a larger state budget

Determinism fix vs round 30: time_budget_seconds=None (the 60.0 s wall-clock budget was
registered as a defect).  Only state_budget bounds the search.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    search_landscape_horizons_compact,
)

OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w1_theory"
LIB = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"
W6B_CSV = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w6b_redteam" / "independent_recompute.csv"
AUDIT_CSV = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w1_theory" / "premise_audit.csv"
RULE_SCOPE = "full"
STATE_BUDGET_SS = int(os.environ.get("W1_STATE_BUDGET_SS", "200000"))
STATE_BUDGET_TR = int(os.environ.get("W1_STATE_BUDGET_TR", "1000000"))
LIMIT = int(os.environ.get("W1_LIMIT", "0"))


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


def union_fields(rows: list[dict[str, Any]]) -> list[str]:
    seen: dict[str, None] = {}
    for row in rows:
        for k in row:
            seen.setdefault(k, None)
    return list(seen)


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def select_rules() -> dict[str, dict[str, Any]]:
    lib = json.loads(LIB.read_text(encoding="utf-8"))
    sel = [r for r in lib["rules"]
           if "source" in r and r.get("rule_family") == "quartz_v1"
           and r.get("symbolic_status") == "PASS"
           and int(r.get("cost_delta", 0)) < 0
           and int(r.get("source_gate_count", 0)) >= 3]
    sel.sort(key=lambda r: r["rule_id"])
    return {r["rule_id"]: r for r in sel}


def source_ops(rule: dict[str, Any]) -> list[StateGate]:
    labels = list(rule["source"].get("parameter_labels") or [])
    angles = {lab: 0.11 + 0.07 * i for i, lab in enumerate(sorted(set(labels)))}
    out: list[StateGate] = []
    rz_i = 0
    for op in rule["source"]["operations"]:
        name = str(op["name"])
        qubits = tuple(int(q) for q in op["qubits"])
        angle = None
        if name == "rz":
            lab = labels[rz_i] if rz_i < len(labels) else "rz_default"
            rz_i += 1
            angle = angles.get(lab, 0.11)
        out.append(StateGate(name, qubits, angle))
    return out


def build_listing(ops: list[StateGate], gap: int, filler: StateGate
                  ) -> tuple[list[StateGate], list[int]]:
    gates: list[StateGate] = []
    pat: list[int] = []
    for i, g in enumerate(ops):
        pat.append(len(gates))
        gates.append(g)
        if i == gap - 1:
            gates.append(filler)
    return gates, pat


def certify(rules: dict[str, Any], rule_id: str, gap: int, fname: str, fqubit: int,
            site: str, budget: int, extra_offsets: tuple[int, ...]) -> dict[str, Any]:
    rule = rules[rule_id]
    ops = source_ops(rule)
    L = len(ops)
    nq = max(int(rule["source"]["num_qubits"]), max(max(g.qubits) for g in ops) + 1)
    if site == "ancilla":
        nq += 1
    filler = StateGate(fname, (fqubit,), 0.37 if fname == "rz" else None)
    gates, _ = build_listing(ops, gap, filler)
    h_prime = 1 + min(gap, L - gap)
    state = LandscapeState(nq, tuple(gates))
    horizons_extra = tuple(h_prime + o for o in extra_offsets)
    horizons = tuple(sorted({h_prime, *horizons_extra}))
    res = search_landscape_horizons_compact(
        state, LIB, horizons, state_budget=budget,
        rule_scope=RULE_SCOPE, time_budget_seconds=None,
    )
    at_h = res[str(h_prime)]
    depth = at_h.get("escape_depth")
    resource = str(at_h.get("resource_status", ""))
    row = {
        "rule_id": rule_id, "L": L, "gap_k": gap,
        "filler": f"{fname}({fqubit})", "site": site,
        "num_qubits": nq, "n_gates": len(gates), "H_prime": h_prime,
        "state_budget": budget,
        "engine_h_status": str(at_h.get("status", "")),
        "engine_h_depth": "" if depth is None else depth,
        "engine_h_resource": resource,
        "engine_h_baseline": at_h.get("baseline_cost"),
        "engine_h_best": at_h.get("best_cost"),
    }
    for hz in horizons_extra:
        r = res[str(hz)]
        row[f"engine_h{hz}_status"] = str(r.get("status", ""))
        row[f"engine_h{hz}_depth"] = "" if r.get("escape_depth") is None else r.get("escape_depth")
        row[f"engine_h{hz}_resource"] = str(r.get("resource_status", ""))
    # bound violated: no escape at H' AND the horizon-H' search completed
    row["bound_violated"] = int(depth in (None, "") and resource == "COMPLETE")
    finite_above = ""
    for hz in sorted(horizons_extra):
        if hz <= h_prime:
            continue
        d = row.get(f"engine_h{hz}_depth", "")
        if d not in ("", None):
            finite_above = d if finite_above == "" else min(int(finite_above), int(d))
    row["min_finite_depth_above_H_prime"] = finite_above
    row["depth_gt_H_prime"] = int(finite_above != "" and int(finite_above) > h_prime)
    return row


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rules = select_rules()
    t0 = time.time()

    with W6B_CSV.open(encoding="utf-8", newline="") as fh:
        w6b = [r for r in csv.DictReader(fh) if r["class"] == "SHORTER_SIDE_BLOCKED"]
    ss_rows: list[dict[str, Any]] = []
    for i, row in enumerate(w6b):
        if LIMIT and i >= LIMIT:
            break
        fname, fq = row["filler"].rstrip(")").split("(")
        rec = certify(rules, row["rule_id"], int(row["gap_k"]), fname, int(fq),
                      row["site"], STATE_BUDGET_SS, ())
        if rec["bound_violated"]:
            # second pass: look for a FINITE escape depth above H'
            deep = certify(rules, row["rule_id"], int(row["gap_k"]), fname, int(fq),
                           row["site"], STATE_BUDGET_SS, (1, 2, 3))
            for k, v in deep.items():
                if k.startswith("engine_h") and k not in ("engine_h_status", "engine_h_depth",
                                                           "engine_h_resource",
                                                           "engine_h_baseline", "engine_h_best"):
                    rec[k] = v
            rec["min_finite_depth_above_H_prime"] = deep["min_finite_depth_above_H_prime"]
            rec["depth_gt_H_prime"] = deep["depth_gt_H_prime"]
        rec["w6b_oracle_closable"] = row["oracle_closable"]
        rec["w6b_class"] = row["class"]
        ss_rows.append(rec)
        print(f"[SS {i+1}/{len(w6b)}] {row['rule_id'][:34]} k={row['gap_k']} "
              f"{row['filler']} H'={rec['H_prime']} -> {rec['engine_h_status']}/"
              f"{rec['engine_h_depth']}/{rec['engine_h_resource']} "
              f"viol={rec['bound_violated']} finite_above={rec['min_finite_depth_above_H_prime']} "
              f"t={time.time()-t0:.1f}s", flush=True)

    with AUDIT_CSV.open(encoding="utf-8", newline="") as fh:
        tr = [r for r in csv.DictReader(fh) if r["classification"] == "TRUNCATED"]
    tr_rows: list[dict[str, Any]] = []
    for i, row in enumerate(tr):
        if LIMIT and i >= LIMIT:
            break
        rec = certify(rules, row["rule_id"], int(row["gap_k"]), row["filler_name"],
                      int(row["filler_qubit"]), row["filler_site"], STATE_BUDGET_TR, (-1,))
        rec["r30_instance_id"] = row["instance_id"]
        rec["r30_predicted_class"] = row["predicted_class"]
        rec["r30_status_h"] = row["status_h"]
        rec["r30_depth_h"] = row["depth_h"]
        rec["r30_resource"] = row["resource_status"]
        tr_rows.append(rec)
        print(f"[TR {i+1}/{len(tr)}] {row['rule_id'][:34]} k={row['gap_k']} "
              f"{row['filler_name']}({row['filler_qubit']}) H'={rec['H_prime']} -> "
              f"{rec['engine_h_status']}/{rec['engine_h_depth']}/{rec['engine_h_resource']} "
              f"t={time.time()-t0:.1f}s", flush=True)

    if ss_rows:
        write_csv(OUT / "shorter_side_blocked_certification.csv", ss_rows,
                  union_fields(ss_rows))
    if tr_rows:
        write_csv(OUT / "truncated_recertification.csv", tr_rows, union_fields(tr_rows))
    summary = {
        "experiment_id": "W1_THEORY_ENGINE_CERTIFICATION_2026_12_15",
        "protocol_sha256": sha256_file(OUT / "protocol.json"),
        "inputs": {"rule_library_sha256": sha256_file(LIB),
                   "w6b_recompute_sha256": sha256_file(W6B_CSV),
                   "r30_audit_sha256": sha256_file(AUDIT_CSV)},
        "determinism": "time_budget_seconds=None; state_budget only",
        "shorter_side_blocked": {
            "certified": len(ss_rows),
            "of_total": len(w6b),
            "state_budget": STATE_BUDGET_SS,
            "bound_violated": sum(r["bound_violated"] for r in ss_rows),
            "depth_gt_H_prime": sum(r["depth_gt_H_prime"] for r in ss_rows),
            "escape_found_at_or_below_H_prime": sum(
                1 for r in ss_rows if r["engine_h_depth"] not in ("", None)
                and int(r["engine_h_depth"]) <= r["H_prime"]),
            "resource_complete": sum(1 for r in ss_rows if r["engine_h_resource"] == "COMPLETE"),
        },
        "truncated_recertification": {
            "certified": len(tr_rows),
            "of_total": len(tr),
            "state_budget": STATE_BUDGET_TR,
            "resource_complete": sum(1 for r in tr_rows if r["engine_h_resource"] == "COMPLETE"),
            "bound_violated": sum(r["bound_violated"] for r in tr_rows),
            "escape_at_or_below_H_prime": sum(
                1 for r in tr_rows if r["engine_h_depth"] not in ("", None)
                and int(r["engine_h_depth"]) <= r["H_prime"]),
        },
    }
    with (OUT / "task_b_summary.json").open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
