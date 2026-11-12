"""E103b: blast radius of D13 on the commutation closure (E56 consumer).

D13 (``scripts/e56_closure_criterion.py``): ``exposable_pairs`` iterates
``range(size - 2)``, so the final adjacent pair of a listing is never examined.
The frozen landscape is unaffected (the engine's own generator uses
``zip(gates, gates[1:])``); the review-grade criterion is.

This script recomputes the E56 closure on the 128 hash-checked panel roots with
both criteria and reports the difference.  It is separated from E103 because the
three 12,422-gate sources need ~24 s per pass set, which would dominate the main
experiment's runtime.

Contract: read-only on ``data/``, ``release/``, ``docs/manuscript/``.  The E56
evidence package is **not** rewritten -- sealed historical evidence stays as it
was produced; the corrected totals live here.

Outputs (``docs/review/science_boost/2026-11-13_span_law_exact/``)
    closure_blast_radius.csv   per source: initial cost, legacy final, complete final
    closure_blast_radius.json  aggregates + self-checks
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import e56_closure_criterion as e56  # noqa: E402
from experiments.e46_window_landscape.run import load_root_states  # noqa: E402

EXPERIMENT_ID = "E103B_CLOSURE_BLAST_RADIUS_2026_11_13"
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-13_span_law_exact"
PER_SOURCE_SECONDS = 60.0


def main() -> int:
    roots = {item["source_id"]: item["state"] for item in load_root_states()}
    original = e56.exposable_pairs
    rows: dict[str, dict[str, Any]] = {}
    totals: dict[str, dict[str, Any]] = {}

    for label, fn in (("legacy", original), ("complete", e56.exposable_pairs_complete)):
        e56.exposable_pairs = fn
        start = time.perf_counter()
        initial = final = 0
        truncated = 0
        for sid, state in sorted(roots.items()):
            result = e56.closure_run(state, deadline=time.perf_counter() + PER_SOURCE_SECONDS)
            initial += result["initial_cost"]
            final += result["final_cost"]
            truncated += int(bool(result["truncated"]))
            rows.setdefault(sid, {"source_id": sid, "initial_cost": result["initial_cost"]})
            rows[sid][f"final_{label}"] = result["final_cost"]
            rows[sid][f"passes_{label}"] = result["passes"]
        totals[label] = {
            "initial": initial,
            "final": final,
            "reduction_pct": round(100 * (final - initial) / initial, 4),
            "truncated_sources": truncated,
            "seconds": round(time.perf_counter() - start, 1),
        }
        print(label, totals[label], flush=True)

    e56.exposable_pairs = original  # restore the module default

    ordered = [rows[sid] for sid in sorted(rows)]
    for row in ordered:
        row["delta_complete_minus_legacy"] = row["final_complete"] - row["final_legacy"]

    improved = [row for row in ordered if row["delta_complete_minus_legacy"] < 0]
    worse = [row for row in ordered if row["delta_complete_minus_legacy"] > 0]
    unchanged = [row for row in ordered if row["delta_complete_minus_legacy"] == 0]

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "as_of": "2026-11-13",
        "totals": totals,
        "sources": len(ordered),
        "sources_improved": len(improved),
        "sources_worse": len(worse),
        "sources_unchanged": len(unchanged),
        "extra_gates_removed": totals["legacy"]["final"] - totals["complete"]["final"],
        "largest_improvement": min(
            (row["delta_complete_minus_legacy"] for row in ordered), default=0
        ),
        "self_checks": {
            "legacy_reproduces_e56_total": totals["legacy"]["final"] == 62952,
            "complete_never_worse": len(worse) == 0,
            "complete_is_better": totals["complete"]["final"] < totals["legacy"]["final"],
        },
        "note": (
            "The E56/E57/E58/E62 packages stay as produced (sealed evidence). "
            "Any future run that needs the corrected criterion must call "
            "exposable_pairs_complete explicitly."
        ),
    }
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT_ROOT / "closure_blast_radius.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ordered[0].keys()))
        writer.writeheader()
        writer.writerows(ordered)
    (OUTPUT_ROOT / "closure_blast_radius.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0 if all(summary["self_checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
