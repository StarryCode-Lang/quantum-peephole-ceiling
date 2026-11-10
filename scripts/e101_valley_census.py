"""E101: valley census of the certified escape landscape (2026-11-11 round).

Question
--------
Every certified escape in the v16 panel is a *witness*: a finite action list
whose endpoint is cheaper than the baseline.  A witness says nothing about the
cost profile along the way.  A reviewer's first objection to a bounded search
is therefore "you may have missed the escapes that require climbing first".
This experiment answers that objection with the frozen certificates alone: it
recomputes the full cost profile of all 69 certified escapes and asks whether
any of them ever rises above its own baseline.

It also audits a bookkeeping defect found while reading the column
(``D12``): ``classification_complete.csv:barrier_height`` carries **two
different quantities** under one name.

Method
------
For each of the 69 escapes (35 enumerated compact + 34 witness-bounded), take
the canonical compact witness from
``data/v16/e45_full_development/certificates.jsonl``, accumulate
``cost_delta`` and compare against the baseline cost.  Nothing is re-searched;
the only inputs are frozen files.

Definitions used here (stated because the project has been bitten by symbol
collisions before, see ``docs/theory/THEOREM_REGISTRY.md``):

    peak(w)      = baseline + max(0, cumsum(deltas))     absolute cost
    climb(w)     = peak(w) - baseline                    height above start
    uphill steps = #{i : delta_i > 0}
    plateau      = maximal prefix with all deltas == 0

``barrier_height`` in the frozen CSV is ``climb`` for the 35 enumerated cells
and ``peak`` for the 34 witness-bounded cells (D12).

Outputs (``docs/review/science_boost/2026-11-11_valley_census/``)
    valley_census.csv   one row per certified escape
    summary.json        tier split, profile shape, D12 audit, self-checks
    MANIFEST.json       sha256 of every artifact
"""

from __future__ import annotations

import collections
import csv
import hashlib
import importlib
import itertools
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

e52 = importlib.import_module("e52_escape_mechanism_census")
e95 = importlib.import_module("e95_source_axis_partition")

OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-11_valley_census"
EXPERIMENT_ID = "E101_VALLEY_CENSUS_2026_11_11"
V16 = ROOT / "data" / "v16"
CLASSIFICATION = V16 / "e45_landscape_integration" / "classification_complete.csv"
COMPACT_CERTS = V16 / "e45_full_development" / "certificates.jsonl"
E95_SUMMARY = (
    ROOT / "docs" / "review" / "science_boost" / "2026-11-06_source_axis_partition" / "summary.json"
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def profile(baseline: int, witness: list[dict[str, Any]]) -> dict[str, Any]:
    deltas = [int(step["cost_delta"]) for step in witness]
    cumulative = list(itertools.accumulate(deltas))
    peak_offset = max([0, *cumulative])
    plateau = 0
    for delta in deltas:
        if delta != 0:
            break
        plateau += 1
    reducing_indices = [index for index, delta in enumerate(deltas) if delta < 0]
    return {
        "steps": len(deltas),
        "endpoint": baseline + sum(deltas),
        "peak": baseline + peak_offset,
        "climb": peak_offset,
        "net_delta": sum(deltas),
        "uphill_steps": sum(1 for delta in deltas if delta > 0),
        "neutral_steps": sum(1 for delta in deltas if delta == 0),
        "reducing_steps": len(reducing_indices),
        "plateau_length": plateau,
        "first_reducing_index": reducing_indices[0] if reducing_indices else "",
        "last_reducing_index": reducing_indices[-1] if reducing_indices else "",
        "monotone": all(delta <= 0 for delta in deltas),
        "reduction_at_last_step": -deltas[-1] if deltas and deltas[-1] < 0 else 0,
    }


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    classification = list(csv.DictReader(CLASSIFICATION.open(encoding="utf-8", newline="")))
    escapes = [row for row in classification if row["classification_status"] == "EXACT_ESCAPE"]
    certificates = e95.load_certificates(COMPACT_CERTS)
    e95_summary = json.loads(E95_SUMMARY.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for row in sorted(escapes, key=lambda item: item["source_id"]):
        source_id = row["source_id"]
        certificate = certificates[source_id]["certificate"]
        witness = (certificate.get("witnesses") or {}).get("escape") or []
        baseline = int(row["baseline_cost"])
        measured = profile(baseline, witness)
        axis = "content_first" if int(witness[0]["cost_delta"]) < 0 else (
            "reorder_first" if int(witness[0]["cost_delta"]) == 0 else "positive_first"
        )
        rows.append(
            {
                "source_id": source_id,
                "circuit_family": row["circuit_family"],
                "certificate_tier": row["certificate_tier"],
                "barrier_exactness": row["barrier_exactness"],
                "baseline_cost": baseline,
                "axis": axis,
                "barrier_height_column": int(row["barrier_height"]),
                "stored_witness_peak_cost": int(row["witness_peak_cost"]),
                "stored_witness_endpoint_cost": int(row["witness_endpoint_cost"]),
                "stored_witness_step_count": int(row["witness_step_count"]),
                **measured,
            }
        )

    # ---- D12 audit ---------------------------------------------------------
    enumerated = [row for row in rows if row["barrier_exactness"].startswith("EXACT")]
    bounded = [row for row in rows if row["barrier_exactness"].startswith("BOUNDED")]
    d12 = {
        "definition": (
            "classification_complete.csv:barrier_height is climb (=peak-baseline) for the "
            "EXACT_ENUMERATED_COMPLETE_BALL tier and peak (absolute cost) for the "
            "BOUNDED_ABOVE_BY_CERTIFIED_WITNESS tier"
        ),
        "enumerated_rows": len(enumerated),
        "bounded_rows": len(bounded),
        "enumerated_column_equals_climb": all(
            row["barrier_height_column"] == row["climb"] for row in enumerated
        ),
        "bounded_column_equals_peak": all(
            row["barrier_height_column"] == row["peak"] for row in bounded
        ),
        "bounded_column_equals_climb": all(
            row["barrier_height_column"] == row["climb"] for row in bounded
        ),
        "aggregation_hazard": (
            "any pooled mean/sum over barrier_height mixes a height (0 for all enumerated "
            "cells) with an absolute gate count (equal to baseline_cost for every bounded "
            "cell); the correct height-above-start is 0 in both tiers"
        ),
        "downstream_consumers_checked": [
            "docs/review/science_boost/2026-10-25_escape_geometry/summary.json "
            "(window-level, values 0/1, unaffected)"
        ],
    }

    # ---- profile shape -----------------------------------------------------
    def share(subset: list[dict[str, Any]], predicate) -> float:
        return round(sum(1 for row in subset if predicate(row)) / len(subset), 6) if subset else 0.0

    shape = {
        "certified_escapes": len(rows),
        "valley_free_witness": sum(1 for row in rows if row["climb"] == 0),
        "strictly_monotone_witness": sum(1 for row in rows if row["monotone"]),
        "with_uphill_step": sum(1 for row in rows if row["uphill_steps"] > 0),
        "max_climb": max(row["climb"] for row in rows),
        "max_uphill_steps": max(row["uphill_steps"] for row in rows),
        "by_tier": {
            tier: {
                "count": len(subset),
                "valley_free_share": share(subset, lambda row: row["climb"] == 0),
                "monotone_share": share(subset, lambda row: row["monotone"]),
            }
            for tier, subset in {
                "enumerated": enumerated,
                "witness_bounded": bounded,
            }.items()
        },
        "by_axis": {
            axis: {
                "count": len(subset),
                "valley_free_share": share(subset, lambda row: row["climb"] == 0),
                "monotone_share": share(subset, lambda row: row["monotone"]),
                "median_plateau": sorted(row["plateau_length"] for row in subset)[
                    len(subset) // 2
                ]
                if subset
                else 0,
            }
            for axis, subset in {
                axis: [row for row in rows if row["axis"] == axis]
                for axis in sorted({row["axis"] for row in rows})
            }.items()
        },
        "reduction_concentration": {
            "median_steps": sorted(row["steps"] for row in rows)[len(rows) // 2],
            "median_reducing_steps": sorted(row["reducing_steps"] for row in rows)[len(rows) // 2],
            "escapes_whose_whole_reduction_is_one_step": sum(
                1 for row in rows if row["reducing_steps"] == 1
            ),
            "median_share_of_reduction_in_last_step": round(
                sorted(
                    (row["reduction_at_last_step"] / -row["net_delta"]) if row["net_delta"] else 0.0
                    for row in rows
                )[len(rows) // 2],
                6,
            ),
            "net_delta_histogram": {
                str(delta): count
                for delta, count in sorted(collections.Counter(row["net_delta"] for row in rows).items())
            },
            "steps_histogram": {
                str(steps): count
                for steps, count in sorted(collections.Counter(row["steps"] for row in rows).items())
            },
            "plateau_equals_steps_minus_one": all(
                row["steps"] == row["plateau_length"] + 1 for row in rows
            ),
        },
        "payoff": {
            "relative_reduction_percent": {
                "median": round(
                    100.0
                    * sorted(-row["net_delta"] / row["baseline_cost"] for row in rows)[len(rows) // 2],
                    4,
                ),
                "max": round(
                    100.0 * max(-row["net_delta"] / row["baseline_cost"] for row in rows), 4
                ),
                "min": round(
                    100.0 * min(-row["net_delta"] / row["baseline_cost"] for row in rows), 6
                ),
            },
            "absolute_reduction": {
                "median": sorted(-row["net_delta"] for row in rows)[len(rows) // 2],
                "max": max(-row["net_delta"] for row in rows),
            },
            "baseline_cost": {
                "median": sorted(row["baseline_cost"] for row in rows)[len(rows) // 2],
                "min": min(row["baseline_cost"] for row in rows),
                "max": max(row["baseline_cost"] for row in rows),
            },
        },
    }

    # ---- self-checks -------------------------------------------------------
    checks = {
        "escape_count_is_69": len(rows) == 69,
        "peak_recomputed_matches_stored": all(
            row["peak"] == row["stored_witness_peak_cost"] for row in rows
        ),
        "endpoint_recomputed_matches_stored": all(
            row["endpoint"] == row["stored_witness_endpoint_cost"] for row in rows
        ),
        "step_count_recomputed_matches_stored": all(
            row["steps"] == row["stored_witness_step_count"] for row in rows
        ),
        "all_witnesses_improve": all(row["net_delta"] < 0 for row in rows),
        "every_witness_stays_at_or_below_baseline": all(row["climb"] == 0 for row in rows),
        "d12_enumerated_column_is_climb": d12["enumerated_column_equals_climb"],
        "d12_bounded_column_is_peak": d12["bounded_column_equals_peak"],
        "axis_counts_match_e95": (
            sum(1 for row in rows if row["axis"] == "content_first")
            == e95_summary["headline"]["content_first"]
            and sum(1 for row in rows if row["axis"] == "reorder_first")
            == e95_summary["headline"]["reorder_first"]
        ),
    }

    with (OUTPUT_ROOT / "valley_census.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "experiment": EXPERIMENT_ID,
        "inputs": {
            "classification": str(CLASSIFICATION.relative_to(ROOT)).replace("\\", "/"),
            "classification_sha256": sha256_file(CLASSIFICATION),
            "certificates": str(COMPACT_CERTS.relative_to(ROOT)).replace("\\", "/"),
            "certificates_sha256": sha256_file(COMPACT_CERTS),
        },
        "shape": shape,
        "d12": d12,
        "checks": checks,
        "checks_passed": sum(1 for value in checks.values() if value),
        "checks_total": len(checks),
    }
    (OUTPUT_ROOT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    manifest = {
        name: sha256_file(OUTPUT_ROOT / name)
        for name in ("valley_census.csv", "summary.json")
        if (OUTPUT_ROOT / name).exists()
    }
    (OUTPUT_ROOT / "MANIFEST.json").write_text(
        json.dumps(
            {"experiment": EXPERIMENT_ID, "artifacts": manifest, "script": Path(__file__).name},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(json.dumps(shape, ensure_ascii=False, indent=1))
    print(json.dumps(d12, ensure_ascii=False, indent=1)[:1200])
    print(f"[E101] checks {summary['checks_passed']}/{summary['checks_total']}: {checks}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
