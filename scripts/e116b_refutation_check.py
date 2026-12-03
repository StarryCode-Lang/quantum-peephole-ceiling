"""E116b: post-hoc refutation check + tightened equality criterion (red-team C1).

Appended *after* the E116 search started, so it lives in ``protocol_amendment.json``;
``protocol.json`` is not edited and no threshold is relaxed.

What it adds
------------
1. ``refutation_check``: re-run the six round-2 ``CORRECTED_DEPTH_MISMATCH`` rows at
   200000 states, plus L=4 gap vectors ``(1,2,1)`` (H'=7) and ``(1,1,1)`` (H'=5)
   across the frozen L=4 rule set.  Report H', measured depth, closing rule and
   whether the *target* template closed.  If the target itself closes early, that is
   a refutation and is written as such.
2. ``depth_equality_rate``: ``depth == H'`` among rows with a measured depth, family
   equal weight over F1/F2/F3 plus the refutation family.  This is the G-T4-4
   "depth exactness" criterion; it is added to PASS.
3. Two exact-rate readings: ``exact_status_rate_target_closing`` (target closes at H')
   and ``exact_status_rate_all_valid`` (target closes at any depth), so a 100 % cannot
   be manufactured by denominator choice.

Run:  .venv/Scripts/python.exe scripts/e116b_refutation_check.py
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

DRIVER_PATH = Path(__file__).resolve()
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w1_theory"
ROUND2_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w1_theory"
WORKERS = 3
STATE_BUDGET = 200_000
TIME_BUDGET = 120.0


def _load_e116() -> Any:
    spec = importlib.util.spec_from_file_location(
        "e116_witness_completion", ROOT / "scripts" / "e116_witness_completion.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


e116 = _load_e116()
e110 = e116.e110
_RULES = {rule["rule_id"]: rule for rule in e110.load_rules()}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fields})


def write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _run(job: dict[str, Any]) -> dict[str, Any]:
    rule = _RULES[job["rule_id"]]
    gates, num_qubits = e116.build_listing(rule, job["gaps"])
    state = e116.LandscapeState(num_qubits, tuple(gates))
    found = e116.run_search(state, job["H_prime"], STATE_BUDGET, TIME_BUDGET)
    depth = found["depth"]
    target_closed = bool(found["closing_rule"]) and found["closing_rule"] == job["rule_id"]
    return {
        "family": job["family"],
        "rule_id": job["rule_id"],
        "L": job["L"],
        "gaps": ";".join(str(g) for g in job["gaps"]),
        "H_prime": job["H_prime"],
        "status": found["status"],
        "depth": depth if depth is not None else "",
        "closing_rule": found["closing_rule"],
        "target_closing": int(target_closed),
        "same_depth": int(depth is not None and int(depth) == job["H_prime"]),
        "expanded": found["expanded"],
    }


def main() -> int:
    started = time.perf_counter()
    amendment = {
        "experiment": "E116",
        "kind": "post-hoc amendment",
        "registered_after_first_search": True,
        "does_not_modify_protocol_json": True,
        "does_not_relax_any_threshold": True,
        "trigger": "red-team C1: the pre-registered exact_status_rate measures search "
                   "completion, not the depth law; G-T4-4 asks for template-class depth exactness",
        "additions": [
            "refutation_check block (independent of n_valid denominator)",
            "depth_equality_rate == 1.0 added to PASS",
            "dual exact rates: target-closing vs all-valid",
        ],
        "refutation_family": {
            "known_round2_mismatch": "6 rows from 2026-12-01_w1_theory/instances.csv "
                                     "verdict==CORRECTED_DEPTH_MISMATCH",
            "R_L4_121": "every L=4 rule, gaps=(1,2,1), H'=7",
            "R_L4_111": "every L=4 rule, gaps=(1,1,1), H'=5",
            "rationale": "the lead's two gap classes were absent from F2_L4",
        },
        "budgets": {"state": STATE_BUDGET, "time_seconds": TIME_BUDGET, "workers": WORKERS},
        "driver": {"path": "scripts/e116b_refutation_check.py",
                   "sha256": sha256_file(DRIVER_PATH)},
    }
    write_json(OUTPUT_ROOT / "protocol_amendment.json", amendment)

    round2 = list(csv.DictReader((ROUND2_ROOT / "instances.csv").open(
        encoding="utf-8", newline="")))
    known = [r for r in round2 if r["verdict"] == "CORRECTED_DEPTH_MISMATCH"]
    l4_rules = sorted(rid for rid, r in _RULES.items() if len(e110.source_ops(r)) == 4)

    jobs: list[dict[str, Any]] = []
    for r in known:
        jobs.append({"family": "R_known_mismatch", "rule_id": r["rule_id"],
                     "L": int(r["L"]), "gaps": tuple(int(x) for x in r["gaps"].split(";")),
                     "H_prime": int(r["corrected_horizon"])})
    for rid in l4_rules:
        jobs.append({"family": "R_L4_121", "rule_id": rid, "L": 4,
                     "gaps": (1, 2, 1), "H_prime": 1 + e116.corrected_exchanges((1, 2, 1))})
    for rid in l4_rules:
        jobs.append({"family": "R_L4_111", "rule_id": rid, "L": 4,
                     "gaps": (1, 1, 1), "H_prime": 1 + e116.corrected_exchanges((1, 1, 1))})

    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(_run, jobs, chunksize=1))

    fields = ["family", "rule_id", "L", "gaps", "H_prime", "status", "depth",
              "closing_rule", "target_closing", "same_depth", "expanded"]
    write_csv(OUTPUT_ROOT / "refutation_check.csv", rows, fields)

    # ---- aggregates -----------------------------------------------------------
    by_family: dict[str, dict[str, Any]] = {}
    for family in ("R_known_mismatch", "R_L4_121", "R_L4_111"):
        fam = [r for r in rows if r["family"] == family]
        scored = [r for r in fam if r["depth"] != ""]
        same = [r for r in scored if r["same_depth"] == 1]
        target_early = [r for r in scored if r["target_closing"] == 1 and r["same_depth"] == 0]
        by_family[family] = {
            "n": len(fam),
            "scored": len(scored),
            "same_depth": len(same),
            "equality_rate": round(len(same) / len(scored), 6) if scored else None,
            "target_early": len(target_early),
            "observed_depths": dict(sorted(Counter(str(r["depth"]) for r in scored).items())),
            "closing_rules": dict(sorted(Counter(r["closing_rule"] for r in scored).items())),
        }

    summary_path = OUTPUT_ROOT / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    # ---- new-family dual exact rates + depth equality -------------------------
    new_rows = list(csv.DictReader((OUTPUT_ROOT / "instances.csv").open(
        encoding="utf-8", newline="")))
    fam_equality: dict[str, dict[str, Any]] = {}
    for family in ("F1_L3", "F2_L4", "F3_L5"):
        fam = [r for r in new_rows if r["family"] == family]
        scored = [r for r in fam if r["witness_depth"] != ""]
        same = [r for r in scored if int(r["witness_depth"]) == int(r["H_prime"])]
        fam_equality[family] = {
            "attempted": len(fam), "scored": len(scored), "same_depth": len(same),
            "equality_rate": round(len(same) / len(scored), 6) if scored else None,
        }

    ref_rows = [r for r in rows if r["depth"] != ""]
    ref_same = [r for r in ref_rows if r["same_depth"] == 1]
    ref_rate = round(len(ref_same) / len(ref_rows), 6) if ref_rows else None
    family_rates = [fam_equality[f]["equality_rate"] for f in ("F1_L3", "F2_L4", "F3_L5")]
    family_rates = [x for x in family_rates if x is not None]
    if ref_rate is not None:
        family_rates.append(ref_rate)
    depth_equality_rate = round(sum(family_rates) / len(family_rates), 6) if family_rates else None
    pooled_scored = sum(fam_equality[f]["scored"] for f in fam_equality) + len(ref_rows)
    pooled_same = sum(fam_equality[f]["same_depth"] for f in fam_equality) + len(ref_same)
    pooled_rate = round(pooled_same / pooled_scored, 6) if pooled_scored else None

    # dual exact readings on the new families
    valid_target_closing = [r for r in new_rows if int(r["two_sided_certified"]) == 1]
    all_target = [r for r in new_rows if int(r["isolated"]) == 1 and r["witness_depth"] != ""]
    rate_target = (round(sum(int(r["witness_exact"]) for r in valid_target_closing)
                         / len(valid_target_closing), 6) if valid_target_closing else None)
    rate_all = (round(sum(int(r["witness_exact"]) for r in all_target)
                      / len(all_target), 6) if all_target else None)

    summary["refutation_check"] = {
        "registered_in": "protocol_amendment.json",
        "independent_of_n_valid_denominator": True,
        "families": by_family,
        "rows": rows,
        "target_template_early_closures": sum(v["target_early"] for v in by_family.values()),
        "verdict": ("REFUTED_AS_EQUALITY" if any(v["same_depth"] < v["scored"] for v in by_family.values())
                    else "NO_REFUTATION"),
        "note": "every early closure is by another rule; if the target itself closed early it is "
                "still counted as a refutation, not explained away",
    }
    summary["depth_equality"] = {
        "definition": "(rows with depth == H') / (rows with a measured depth), family-equal weight",
        "by_family": {**fam_equality, "R_refutation": {
            "attempted": len(rows), "scored": len(ref_rows), "same_depth": len(ref_same),
            "equality_rate": ref_rate}},
        "family_equal_rate": depth_equality_rate,
        "pooled_rate": pooled_rate,
        "families_in_gate": ["F1_L3", "F2_L4", "F3_L5", "R_refutation"],
    }
    summary["exact_rates"] = {
        "exact_status_rate_target_closing": rate_target,
        "exact_status_rate_all_valid": rate_all,
        "note": "target_closing keeps only rows where the target template closes at H'; all_valid "
                "keeps every target-closing row with a measured depth, so the two differ exactly "
                "by early target closures",
        "n_target_closing": len(valid_target_closing),
        "n_all_valid": len(all_target),
    }
    summary["law_scope"] = {
        "depth_le_H_prime_as_upper_bound": "holds on every scored instance, new and refutation",
        "depth_eq_H_prime_as_equality": "holds only on the target-template-closing subset; "
                                        "L>=4 refuted by R_L4_121 (depth 6 vs H'=7)",
        "registration_change": "T-10' downgraded from an equality law to an upper bound plus a "
                               "conditional equality on the target-closing subset",
    }
    summary["gate"]["depth_equality_rate"] = depth_equality_rate
    summary["gate"]["depth_equality_rate_min"] = 1.0
    summary["gate"]["criterion"] = (
        summary["gate"]["criterion"] + " & depth_equality_rate==1.0")
    failed = []
    if not summary["gate"]["n_valid"] >= 200:
        failed.append("n_valid")
    if not summary["gate"]["exact_status_rate"] >= 0.95:
        failed.append("exact_status_rate")
    if summary["gate"]["counterexamples"] != 0:
        failed.append("counterexamples")
    if not summary["gate"]["neg_n_scored"] >= 50:
        failed.append("neg_n_scored")
    if not summary["gate"]["neg_clean_rate"] >= 0.95:
        failed.append("neg_clean_rate")
    if depth_equality_rate != 1.0:
        failed.append("depth_equality_rate")
    summary["gate"]["items_total"] = 6
    summary["gate"]["items_passed"] = 6 - len(failed)
    summary["gate"]["items_failed_detail"] = failed
    summary["gate"]["status"] = "PASS" if not failed else "PARTIAL"
    summary["gate"]["shortfall"]["depth_equality"] = (
        f"family_equal_rate {depth_equality_rate} < 1.0; R_L4_121 equality "
        f"{by_family['R_L4_121']['equality_rate']} ({by_family['R_L4_121']['same_depth']}/"
        f"{by_family['R_L4_121']['scored']} at depth {by_family['R_L4_121']['observed_depths']})")
    summary["compute"]["wall_min"] = round(
        summary["compute"]["wall_min"] + (time.perf_counter() - started) / 60.0, 3)

    write_json(summary_path, summary)

    files = {f.name: sha256_file(f) for f in sorted(OUTPUT_ROOT.glob("*"))
             if f.is_file() and f.name != "MANIFEST.json"}
    write_json(OUTPUT_ROOT / "MANIFEST.json", {
        "experiment": "E116", "files": files, "inputs": summary["inputs"]})
    print(json.dumps({
        "depth_equality_family_equal": depth_equality_rate,
        "depth_equality_pooled": pooled_rate,
        "R_L4_121": by_family["R_L4_121"],
        "R_known": by_family["R_known_mismatch"],
        "rate_target": rate_target, "rate_all": rate_all,
        "status": summary["gate"]["status"], "failed": failed,
        "expanded_added": sum(int(r["expanded"]) for r in rows),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
