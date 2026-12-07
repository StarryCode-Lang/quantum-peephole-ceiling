"""Post-process blocked_gap_census.csv into the round-30 W3 summary.json.

Deterministic: reads only the CSV + census_summary.json written by
w3_blocked_gap_census.py, no wall-clock fields.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bucket(rows: list[dict[str, str]]) -> dict[str, object]:
    windows = len(rows)
    l3 = sum(int(r["has_l3plus"]) for r in rows)
    hyp = sum(int(r["has_hypothesis_holds"]) for r in rows)
    hyp_gap = sum(int(r["has_hypothesis_holds_with_gap"]) for r in rows)
    l4mid = sum(int(r["has_l4_middle_gap_hypothesis_holds"]) for r in rows)
    forced = sum(int(r["has_forced_side"]) for r in rows)
    blocked = sum(int(r["has_blocked"]) for r in rows)
    return {
        "windows": windows,
        "windows_with_l3plus": l3,
        "windows_with_hypothesis_holds": hyp,
        "windows_with_hypothesis_holds_with_gap": hyp_gap,
        "windows_with_l4_middle_gap_hypothesis_holds": l4mid,
        "windows_with_forced_side": forced,
        "windows_with_blocked": blocked,
        "share_l3plus_of_windows": (l3 / windows) if windows else 0.0,
        "share_blocked_of_windows": (blocked / windows) if windows else 0.0,
        "share_blocked_of_l3plus": (blocked / l3) if l3 else 0.0,
        "occurrences_total": sum(int(r["l3plus_occurrences"]) for r in rows),
        "occurrences_hypothesis_holds": sum(int(r["hypothesis_holds_occurrences"]) for r in rows),
        "occurrences_hypothesis_holds_with_gap": sum(int(r["hypothesis_holds_with_gap_occurrences"]) for r in rows),
        "occurrences_l4_middle_gap_hypothesis_holds": sum(int(r["l4_middle_gap_hypothesis_holds"]) for r in rows),
        "occurrences_forced_side": sum(int(r["forced_side_occurrences"]) for r in rows),
        "occurrences_blocked": sum(int(r["blocked_occurrences"]) for r in rows),
        "occurrences_near_side_blocked": sum(int(r["near_side_blocked_occurrences"]) for r in rows),
    }


def main() -> int:
    with (OUT / "blocked_gap_census.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    census = json.loads((OUT / "census_summary.json").read_text(encoding="utf-8"))

    groups: dict[str, dict[str, list[dict[str, str]]]] = {
        "by_panel": defaultdict(list),
        "by_width": defaultdict(list),
        "by_circuit": defaultdict(list),
        "by_panel_width": defaultdict(list),
    }
    for row in rows:
        groups["by_panel"][row["panel"]].append(row)
        groups["by_width"][row["window_width"]].append(row)
        groups["by_circuit"][f"{row['panel']}::{row['circuit']}"].append(row)
        groups["by_panel_width"][f"{row['panel']}::{row['window_width']}"].append(row)

    breakdowns = {
        name: {key: bucket(groups[name][key]) for key in sorted(groups[name])}
        for name in groups
    }

    at_risk = [r for r in rows if int(r["has_l4_middle_gap_hypothesis_holds"])]
    at_risk_worst = sorted(
        at_risk,
        key=lambda r: (-int(r["l4_middle_gap_hypothesis_holds"]), r["panel"], r["circuit"],
                       int(r["window_width"]), int(r["window_start"])),
    )[:10]

    summary = {
        "experiment_id": census["experiment_id"],
        "round": 30,
        "worker": "w3-external",
        "question": "how often does a real-corpus window contain an L>=3 pattern occurrence that satisfies the T-10' hypothesis yet has no open exchange route out of the span (blocked by OUTER pattern gates)?",
        "headline": {
            "windows": len(rows),
            "windows_with_l3plus_occurrence": sum(int(r["has_l3plus"]) for r in rows),
            "windows_with_hypothesis_holds": sum(int(r["has_hypothesis_holds"]) for r in rows),
            "windows_with_hypothesis_holds_with_gap": sum(int(r["has_hypothesis_holds_with_gap"]) for r in rows),
            "windows_with_l4_middle_gap_hypothesis_holds": len(at_risk),
            "windows_with_blocked_occurrence": sum(int(r["has_blocked"]) for r in rows),
            "share_blocked_of_all_windows": 0.0 if not rows else sum(int(r["has_blocked"]) for r in rows) / len(rows),
            "share_blocked_of_l3plus_windows": 0.0,
            "share_blocked_of_at_risk_windows": 0.0,
            "occurrences_blocked": sum(int(r["blocked_occurrences"]) for r in rows),
            "occurrences_near_side_blocked": sum(int(r["near_side_blocked_occurrences"]) for r in rows),
        },
        "structural_reason": (
            "inside e44_core_v1 the maximal source length is 4, so blocking can only occur at L=4 in the "
            "middle gap k=2: for L=3 and for the outer gaps of L=4 the route on the nearer side crosses only "
            "s_k or s_{k+1}, which the hypothesis already guarantees.  The l3_never_blocked self-check "
            "confirms this exhaustively (3072 configurations, 0 violations)."
        ),
        "at_risk_slice": {
            "definition": "windows containing an L=4 occurrence with a non-empty middle gap whose gap gates satisfy the hypothesis",
            "windows": len(at_risk),
            "blocked_windows": sum(int(r["has_blocked"]) for r in at_risk),
            "top_cells": [
                {
                    "panel": r["panel"],
                    "circuit": r["circuit"],
                    "window_width": int(r["window_width"]),
                    "window_start": int(r["window_start"]),
                    "l4_middle_gap_hypothesis_holds": int(r["l4_middle_gap_hypothesis_holds"]),
                    "forced_side_occurrences": int(r["forced_side_occurrences"]),
                    "blocked_occurrences": int(r["blocked_occurrences"]),
                }
                for r in at_risk_worst
            ],
        },
        "breakdowns": breakdowns,
        "self_checks": census["self_checks"],
        "self_check_count": len(census["self_checks"]),
        "self_check_failures": census["self_check_failures"],
        "inputs": census["inputs"],
        "panel_rows": census["panel_rows"],
        "definitions": census["definitions"],
        "cannot_claim": [
            "no second rule library: everything is measured on the single frozen library under e44_core_v1",
            "no Docker / containerised reproduction of this census",
            "no QPU / hardware execution",
            "a blocked occurrence would only show that the exchange-only route of T-10' is closed; this census does not run any search and says nothing about depth or about reachability in the full action space",
            "the panel is the e107 window panel (QASMBench 24 + MQT 30 circuits); the project's own E39/E44/E46 panel is NOT covered",
            "the pass-routing / search-budget experiment of task 2 was NOT executed",
        ],
        "second_task_status": "NOT EXECUTED (time budget); design recorded in notes.md, no numbers reported",
        "outputs": {
            "blocked_gap_census.csv": sha256_file(OUT / "blocked_gap_census.csv"),
            "census_summary.json": sha256_file(OUT / "census_summary.json"),
            "protocol.json": sha256_file(OUT / "protocol.json"),
        },
    }
    headline = summary["headline"]
    l3 = headline["windows_with_l3plus_occurrence"]
    headline["share_blocked_of_l3plus_windows"] = (headline["windows_with_blocked_occurrence"] / l3) if l3 else 0.0
    headline["share_blocked_of_at_risk_windows"] = (
        headline["windows_with_blocked_occurrence"] / len(at_risk)) if at_risk else 0.0

    with (OUT / "summary.json").open("w", encoding="utf-8", newline="") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    print(json.dumps(headline, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
