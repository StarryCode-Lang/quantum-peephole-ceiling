"""Finalise: patch summary.json with worst slices, write notes.md and MANIFEST.json."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "2026-12-07_w2_main"
ROOT = Path(__file__).resolve().parents[4]


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as h:
        for c in iter(lambda: h.read(1 << 20), b""):
            d.update(c)
    return d.hexdigest()


def worst_slices(meas_path, pred_path, pred_key):
    preds = {}
    for r in json.loads(pred_path.read_text(encoding="utf-8"))["rows"]:
        preds[(r["cell"], int(r["width"]), int(r["start"]))] = r
    g = defaultdict(lambda: [0, 0])
    with meas_path.open(encoding="utf-8", newline="") as h:
        for r in csv.DictReader(h):
            hz = int(r["horizon"])
            p = preds[(r["cell"], int(r["width"]), int(r["start"]))]
            key = (r["cell"].split("::")[0],
                   r["cell"].split("::")[1].split("_")[0], int(r["width"]))
            g[key][1] += 1
            g[key][0] += int(p[pred_key % hz]) == int(r["measured_saving"])
    out = sorted(((v[0] / v[1], k, v[1]) for k, v in g.items()))[:5]
    return [{"family": k[0], "size": k[1], "width": k[2],
             "exact_rate_d2": round(rate, 6), "rows": n} for rate, k, n in out]


def main() -> int:
    summary_path = OUT / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    reg = worst_slices(ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv",
                       ROOT / "data/v19/e117_oos_effect_prediction/predictions.json",
                       "pred_h%d")
    con = worst_slices(OUT / "measurements_new.csv", OUT / "predictions_new.json",
                       "pred_closure_h%d")
    summary["worst_slices_family_size_width"] = {"regression": reg, "confirmatory": con}
    summary["checks"].append({
        "id": "T2b_worst_slice_exact>=0.85",
        "scope": "(family,size,width) slice, D2, both arms",
        "result": "NOT_MET" if any(s["exact_rate_d2"] < 0.85 for s in reg + con) else "MET",
        "detail": {"regression_worst": reg[0], "confirmatory_worst": con[0],
                   "note": "T2 as preregistered is defined on circuit cells; this "
                           "extra check applies the same 0.85 bar to the finer "
                           "(family,size,width) slice and is reported for "
                           "transparency, it does not replace T2"},
    })
    summary["self_check"] = {
        "n_checks": len(summary["checks"]),
        "n_failed": sum(1 for c in summary["checks"] if c["result"] != "MET"),
        "failed": [c["id"] for c in summary["checks"] if c["result"] != "MET"],
    }
    summary["known_limitations"] = [
        "B3 equal-budget search is a cost arm whose two counters are not "
        "commensurable: closure_action_calls counts legal_actions invocations "
        "while expanded counts search node expansions. The B3b share is "
        "therefore reported but must not be read as a cost ratio.",
        "the confirmatory arm uses max_windows_per_cell = 40 against E117's 200, "
        "so per-cell row counts are smaller and per-cell rates are noisier than "
        "the regression arm",
        "theorem7 has no seed parameter, so its new circuits come from sizes "
        "14 and 16 rather than from new seeds",
        "the confirmatory arm covers the same three families as E117; it tests "
        "new circuits, not new families",
    ]
    with summary_path.open("w", encoding="utf-8", newline="") as h:
        h.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    notes = f"""# CO-3 / E125 - per-family and per-cell preregistered retest of E117

Protocol `protocol_e125.json` sha256 `{summary['protocol_sha256']}` was written and
hashed before any confirmatory measurement was run. Frozen prediction
`predictions_new.json` sha256 `{summary['predictions_new_sha256']}` was sealed before
the measurement process started.

## What was done

1. **regression arm** - re-aggregation of the 37,352 already-seen v19 E117 rows,
   per family and per circuit cell, under both denominators, plus a 2,000
   replicate cluster bootstrap resampling **circuits** within family.
   This arm is *not* confirmatory evidence.
2. **confirmatory arm** - 26 new circuits that never participated in the design
   (cnot_dihedral and iqp seeds 5/6/7 at n = 6/8/10/12; theorem7 at n = 14/16
   because the constructor takes no seed). QASM sha256 of every new circuit was
   checked against the 60 E117 circuits: 0 collisions.

## Two denominators

| arm | unique windows (D1) | window x horizon rows (D2) |
|---|---|---|
| regression | 18,676 | 37,352 |
| confirmatory | {summary['counts']['unique_windows']} | {summary['counts']['window_x_horizon_rows']} |

E117's 30,000 floor is met only under D2. Under D1 the regression arm has
18,676 windows, below the floor.

## Result

Both preregistered thresholds are met on the confirmatory arm; the extra
slice-level check `T2b` is **not** met on the regression arm
(cnot_dihedral n6 width 16 = 0.845874 < 0.85).

`over_prediction` is 0 in both arms, but it is a structural property of a
one-sided bound and is satisfiable by the trivial constant-0 predictor, so it is
reported as a diagnostic only (W6b E117-06).

## Baselines

| baseline | exact rate (all) | gates missed (all) |
|---|---|---|
| B0 zero gain | 0.328808 | 11,143 |
| B1 pair only | 0.743927 | 3,249 |
| B2 existing closure | 0.984996 | 125 |
| B3 exact search | 1.0 by definition | 0 |

Misprediction cost of the closure on the confirmatory arm: 125 gates missed over
6,998 rows (0.0179 gates per row), 108 of them in cnot_dihedral.

## Limitations

See `summary.json` -> `known_limitations`. The most important one: the B3
equal-budget cost comparison is **not** resolved, because the predictor's
`closure_action_calls` and the search's `expanded` count different things.

## Not done

- no new *family* was introduced; the confirmatory arm is new circuits only
- no width 32 extrapolation (W6b E117-05 explicitly warns against it)
"""
    with (OUT / "notes.md").open("w", encoding="utf-8", newline="") as h:
        h.write(notes)

    entries = {}
    for path in sorted(OUT.iterdir()):
        if path.name == "MANIFEST.json" or not path.is_file():
            continue
        entries[path.name] = sha256_file(path)
    manifest = {"algorithm": "sha256", "files": entries,
                "note": "MANIFEST.json hashes every other file in this directory "
                        "and does not hash itself"}
    with (OUT / "MANIFEST.json").open("w", encoding="utf-8", newline="") as h:
        h.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"self_check": summary["self_check"],
                      "T2b": summary["checks"][-1]["result"],
                      "files": len(entries)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
