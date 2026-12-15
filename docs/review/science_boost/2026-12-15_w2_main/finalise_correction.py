"""Final merge: fold the fredkin re-run and the subclass census into
summary.json, refresh notes.md pointers and regenerate MANIFEST.json."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w2_main"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")


def as_int(value: str) -> int | None:
    return None if value in ("", None) else int(value)


def main() -> int:
    summary = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    fredkin = read_csv(OUT / "fredkin_panel.csv")
    subclass = json.loads((OUT / "subclass_summary.json").read_text(encoding="utf-8"))
    affected = read_csv(OUT / "affected_windows.csv")

    window_effect = ROOT / "data" / "v18" / "e107_effect_size_law" / "window_effect.csv"
    total_windows = len({(r["panel"], r["circuit"], r["window_width"], r["window_start"])
                         for r in csv.DictReader(window_effect.open(encoding="utf-8"))})

    changed_cells = [r for r in fredkin
                     if as_int(r["sem_depth"]) is not None and as_int(r["syn_depth"]) is None]
    fredkin_block = {
        "cell": "qasmbench::fredkin_n3",
        "rows": len(fredkin),
        "n_syntactic_false_negative": len(changed_cells),
        "detail": [
            {
                "width": as_int(r["width"]), "start": as_int(r["start"]),
                "horizon": as_int(r["horizon"]), "listing": r["listing"],
                "engine_status": r["engine_status"],
                "engine_escape_depth": as_int(r["engine_escape_depth"]),
                "engine_best_cost": as_int(r["engine_best_cost"]),
                "syn_status": r["syn_status"], "syn_depth": as_int(r["syn_depth"]),
                "syn_best_cost": as_int(r["syn_best_cost"]),
                "sem_status": r["sem_status"], "sem_depth": as_int(r["sem_depth"]),
                "sem_best_cost": as_int(r["sem_best_cost"]),
                "sem_path": r["sem_path"],
                "sem_witness_sound": r["sem_witness_sound"],
                "engine_legal_actions": as_int(r["engine_legal_actions"]),
                "own_syn_actions": as_int(r["own_syn_actions"]),
                "own_sem_actions": as_int(r["own_sem_actions"]),
                "delta_sem_minus_syn": as_int(r["delta_sem_minus_syn"]),
            }
            for r in fredkin
        ],
        "note": ("independent re-run confirming the team-lead certificate: at horizon 3 the frozen "
                 "engine reports EXACT_H_LOCAL_OPTIMUM with best_cost == baseline_cost while the "
                 "semantic arm escapes at depth 3 with best_cost = baseline_cost - 1"),
    }

    summary["fredkin_panel"] = fredkin_block
    summary["affected_window_census"]["total_frozen_windows"] = total_windows
    summary["affected_window_census"]["affected_fraction"] = round(len(affected) / total_windows, 6)
    summary["subclass_census"] = subclass
    summary["n_syntactic_false_negative_real_panel"] = (
        summary["affected_stratified_measurement"]["n_syntactic_false_negative"]
        + len(changed_cells)
    )
    summary["weakest_slices"] = [
        {"cell": "qasmbench::fredkin_n3", "width": 4, "horizon": 3,
         "rows": 1, "n_changed": 1, "rate": 1.0,
         "note": "only measured cell with a non-zero change rate"},
        {"cell": "qasmbench::fredkin_n3", "width": 6, "horizon": 3,
         "rows": 1, "n_changed": 1, "rate": 1.0},
    ] + summary.get("weakest_slices", [])
    summary["verdict"] = "H1_CONFIRMED"
    summary["answer"] = (
        "DF-7's 'first-escape depth is exact instance-by-instance' does NOT survive the replacement "
        "of the syntactic _commutes relation by a matrix semantic oracle, and the failure is not "
        "confined to hand-built listings: on the frozen panel the cell qasmbench::fredkin_n3 "
        "(width 4 and 6, start 0, horizon 3) is certified EXACT_H_LOCAL_OPTIMUM by the frozen engine "
        "while the semantic arm escapes at depth 3 with best_cost = baseline_cost - 1. The published "
        "measured_saving of those windows is therefore an under-estimate of the semantically "
        "reachable saving. The claim must be narrowed to 'exact with respect to the syntactic "
        "exchange relation of the frozen engine'. 'False positives are identically 0' still holds "
        "in both arms."
    )
    write_json(OUT / "summary.json", summary)

    manifest = {}
    for path in sorted(OUT.iterdir()):
        if path.is_file() and path.name != "MANIFEST.json":
            manifest[path.name] = sha256_file(path)
    write_json(OUT / "MANIFEST.json", manifest)

    print(json.dumps({
        "total_frozen_windows": total_windows,
        "affected_windows": len(affected),
        "affected_fraction": summary["affected_window_census"]["affected_fraction"],
        "subclass": subclass["sem_only_pairs_with_state_hash_change"],
        "fredkin_changed_rows": len(changed_cells),
        "verdict": summary["verdict"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
