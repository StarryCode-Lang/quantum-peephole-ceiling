"""Merge the affected-window census, the stratified measurement and the
action-count self-check into summary.json / notes.md / MANIFEST.json."""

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
    selfcheck = read_csv(OUT / "action_count_selfcheck.csv")
    affected = read_csv(OUT / "affected_windows.csv")
    measured = read_csv(OUT / "affected_instances.csv")

    exact = [r for r in measured
             if r["status_syn"].startswith("EXACT") and r["status_sem"].startswith("EXACT")]
    strict = [r for r in exact
              if as_int(r["depth_sem"]) is not None and as_int(r["depth_syn"]) is not None
              and as_int(r["depth_sem"]) < as_int(r["depth_syn"])]
    false_negative = [r for r in exact
                      if as_int(r["depth_sem"]) is not None and as_int(r["depth_syn"]) is None]
    false_positive = [r for r in exact
                      if as_int(r["depth_syn"]) is not None and as_int(r["depth_sem"]) is None]
    changed = strict + false_negative

    by_circuit: dict[str, dict[str, int]] = {}
    for cell in sorted({r["cell"] for r in exact}):
        subset = [r for r in exact if r["cell"] == cell]
        by_circuit[cell] = {
            "rows": len(subset),
            "windows": len({(r["width"], r["start"]) for r in subset}),
            "n_changed": sum(1 for r in subset if r in changed),
        }

    summary["action_count_selfcheck"] = {
        "rows": len(selfcheck),
        "all_sem_gt_syn": all(as_int(r["delta_sem_minus_syn"]) > 0 for r in selfcheck) if selfcheck else None,
        "all_syn_matches_engine": all(r["syn_matches_engine"] == "1" for r in selfcheck) if selfcheck else None,
        "min_delta": min((as_int(r["delta_sem_minus_syn"]) for r in selfcheck), default=None),
        "max_delta": max((as_int(r["delta_sem_minus_syn"]) for r in selfcheck), default=None),
        "detail_csv": "action_count_selfcheck.csv",
    }
    summary["affected_window_census"] = {
        "source": "data/v18/e107_effect_size_law/window_effect.csv (all unique frozen windows)",
        "affected_windows": len(affected),
        "affected_circuits": len({r["cell"] for r in affected}),
        "affected_circuits_list": sorted({r["cell"] for r in affected}),
        "by_width": dict(Counter(r["width"] for r in affected)),
        "max_sem_only_pairs_root": max((as_int(r["sem_only_pairs_root"]) or 0 for r in affected), default=0),
    }
    summary["affected_stratified_measurement"] = {
        "sampling": "per-circuit cap on affected windows (result-blind, evenly spaced over the sorted affected list of that circuit)",
        "measured_windows": len({(r["cell"], r["width"], r["start"]) for r in measured}),
        "measured_circuits": len({r["cell"] for r in measured}),
        "D2_rows": len(exact),
        "n_strict_depth_sem_lt_depth_syn": len(strict),
        "n_syntactic_false_negative": len(false_negative),
        "n_semantic_false_positive": len(false_positive),
        "syn_only_pairs": sum(as_int(r["syn_only_pairs"]) or 0 for r in measured),
        "sem_witness_replay_failures": sum(1 for r in measured if r["sem_witness_sound"] not in ("", "1")),
        "depth_distribution": {
            "syn": dict(Counter(r["depth_syn"] or "NONE" for r in exact)),
            "sem": dict(Counter(r["depth_sem"] or "NONE" for r in exact)),
        },
        "by_circuit": by_circuit,
        "detail_csv": "affected_instances.csv",
    }
    if changed:
        summary["affected_stratified_measurement"]["changed_rows_csv"] = "affected_changed_rows.csv"
        fields = list(changed[0].keys())
        with (OUT / "affected_changed_rows.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for row in changed:
                writer.writerow(row)

    total_changed = (summary["n_strict_depth_sem_lt_depth_syn"]
                     + summary["n_syntactic_false_negative"]
                     + len(strict) + len(false_negative))
    summary["verdict"] = "H1_CONFIRMED" if total_changed else summary["verdict"]
    write_json(OUT / "summary.json", summary)

    manifest = {}
    for path in sorted(OUT.iterdir()):
        if path.is_file() and path.name != "MANIFEST.json":
            manifest[path.name] = sha256_file(path)
    write_json(OUT / "MANIFEST.json", manifest)

    print(json.dumps({k: summary[k] for k in
                      ("verdict", "action_count_selfcheck", "affected_window_census",
                       "affected_stratified_measurement")}, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
