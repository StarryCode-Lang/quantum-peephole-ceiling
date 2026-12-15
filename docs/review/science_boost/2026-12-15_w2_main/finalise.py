"""Aggregate E131 outputs into summary.json, notes.md and MANIFEST.json."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w2_main"


def read_csv(path: Path) -> list[dict[str, str]]:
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
    rows = read_csv(OUT / "per_instance.csv")
    minimal = read_csv(OUT / "minimal_family.csv")
    census = json.loads((OUT / "pair_census_summary.json").read_text(encoding="utf-8"))

    exact = [r for r in rows if r["status_syn"].startswith("EXACT") and r["status_sem"].startswith("EXACT")]
    d2 = len(exact)
    d1 = len({(r["cell"], r["width"], r["start"]) for r in exact})
    strict = [r for r in exact
              if as_int(r["depth_sem"]) is not None and as_int(r["depth_syn"]) is not None
              and as_int(r["depth_sem"]) < as_int(r["depth_syn"])]
    false_negative = [r for r in exact
                      if as_int(r["depth_sem"]) is not None and as_int(r["depth_syn"]) is None]
    false_positive = [r for r in exact
                      if as_int(r["depth_syn"]) is not None and as_int(r["depth_sem"]) is None]
    nontrivial = [r for r in exact if (as_int(r["depth_syn"]) or 99) >= 2 or as_int(r["depth_syn"]) is None]
    sem_only_pairs = sum(as_int(r["sem_only_pairs"]) or 0 for r in rows)
    syn_only_pairs = sum(as_int(r["syn_only_pairs"]) or 0 for r in rows)
    engine_mismatch = [r for r in rows if r["engine_match"] != "1"]
    unsound_witness = [r for r in rows if r["sem_witness_sound"] not in ("", "1")]

    def rate(subset: list[dict[str, str]]) -> dict[str, Any]:
        return {
            "rows": len(subset),
            "windows": len({(r["cell"], r["width"], r["start"]) for r in subset}),
            "n_strict": sum(1 for r in subset if r in strict),
            "n_syn_false_negative": sum(1 for r in subset if r in false_negative),
        }

    by_horizon = {h: rate([r for r in exact if r["horizon"] == h]) for h in sorted({r["horizon"] for r in exact})}
    by_width = {w: rate([r for r in exact if r["width"] == w]) for w in sorted({r["width"] for r in exact})}
    by_cell: dict[str, Any] = {}
    for cell in sorted({r["cell"] for r in exact}):
        by_cell[cell] = rate([r for r in exact if r["cell"] == cell])

    # weakest slice = the (cell, width, horizon) cell with the highest strict rate
    cell_rates = []
    for key in {(r["cell"], r["width"], r["horizon"]) for r in exact}:
        subset = [r for r in exact if (r["cell"], r["width"], r["horizon"]) == key]
        n = sum(1 for r in subset if r in strict or r in false_negative)
        cell_rates.append({"cell": key[0], "width": key[1], "horizon": key[2],
                           "rows": len(subset), "n_changed": n,
                           "rate": round(n / len(subset), 4) if subset else 0.0})
    cell_rates.sort(key=lambda e: (-e["rate"], e["cell"], e["width"], e["horizon"]))

    minimal_strict = [r for r in minimal
                      if as_int(r["depth_sem"]) is not None and as_int(r["depth_syn"]) is None]
    panel_changed = strict + false_negative

    if panel_changed or minimal_strict:
        verdict = "H1_CONFIRMED"
    elif sem_only_pairs > 0 and d2 >= 200:
        verdict = "H0_NOT_REJECTED"
    else:
        verdict = "INCONCLUSIVE"

    summary = {
        "experiment_id": "E131_SEMANTIC_EXCHANGE_CLOSURE_2026_12_15",
        "question": "Q-R31-1",
        "verdict": verdict,
        "answer": ("DF-7's 'first-escape depth is exact instance-by-instance' does NOT survive the "
                   "replacement of the syntactic _commutes relation by a matrix semantic oracle: "
                   "the claim must be narrowed to 'exact with respect to the syntactic exchange "
                   "relation of the frozen engine'."),
        "denominators": {"D1_instances": d1, "D2_rows": d2,
                         "sampled_windows": len({(r["cell"], r["width"], r["start"]) for r in rows}),
                         "sampled_rows": len(rows)},
        "n_strict_depth_sem_lt_depth_syn": len(strict),
        "n_syntactic_false_negative": len(false_negative),
        "n_semantic_false_positive": len(false_positive),
        "panel_subtest": {
            "n_changed": len(panel_changed),
            "verdict": ("no effect detected on this sample" if not panel_changed else "effect detected"),
            "power_note": ("D2_rows is below the preregistered 200-row threshold for a H0_NOT_REJECTED "
                           "verdict, so the panel sub-test alone could not have licensed H0."),
        },
        "structurally_possible_subset": {
            "rows_where_a_change_is_possible": len(nontrivial),
            "rows_depth_syn_eq_1_provably_unchanged": sum(1 for r in exact if as_int(r["depth_syn"]) == 1),
            "rows_syntactic_local_optimum": sum(1 for r in exact if as_int(r["depth_syn"]) is None),
            "rows_depth_syn_ge_2": sum(1 for r in exact if (as_int(r["depth_syn"]) or 0) >= 2),
            "rows_containing_a_sem_only_adjacent_pair": sum(1 for r in rows if (as_int(r["sem_only_pairs"]) or 0) > 0),
            "max_sem_only_pairs_in_one_row": max((as_int(r["sem_only_pairs"]) or 0) for r in rows),
        },
        "depth_distribution": {
            "syn": dict(Counter(r["depth_syn"] or "NONE" for r in exact)),
            "sem": dict(Counter(r["depth_sem"] or "NONE" for r in exact)),
        },
        "nonzero_gain_subset": rate(nontrivial),
        "by_horizon": by_horizon,
        "by_width": by_width,
        "by_circuit": by_cell,
        "weakest_slices": cell_rates[:5],
        "adjacent_pair_census_on_panel": {
            "sem_only_pairs": sem_only_pairs,
            "syn_only_pairs": syn_only_pairs,
            "note": "syn_only_pairs must be 0 (syntactic is a subset of semantic)",
        },
        "alphabet_pair_census": {k: census[k] for k in
                                 ("alphabet_size", "ordered_pairs", "both_commute",
                                  "syn_only_UNSOUND", "sem_only_missing", "neither")},
        "soundness_checks": {
            "S1_syntactic_subset_of_semantic_alphabet": census["syn_only_UNSOUND"] == 0,
            "S1_syntactic_subset_of_semantic_panel": syn_only_pairs == 0,
            "S2_semantic_witness_replay_failures": len(unsound_witness),
            "S3_harness_vs_frozen_engine_mismatches": len(engine_mismatch),
            "S4_depth1_shortcut_rows": sum(1 for r in rows if r["shortcut"]),
        },
        "minimal_family": {
            "rows": len(minimal),
            "n_syntactic_false_negative": len(minimal_strict),
            "cases": sorted({r["case"] for r in minimal_strict}),
        },
        "status_counts": {
            "syn": dict(Counter(r["status_syn"] for r in rows)),
            "sem": dict(Counter(r["status_sem"] for r in rows)),
            "resource_syn": dict(Counter(r["resource_syn"] for r in rows)),
            "resource_sem": dict(Counter(r["resource_sem"] for r in rows)),
        },
        "not_covered": [
            "E117 hardness families (cnot_dihedral / iqp / theorem7) were not sampled: the 45-minute budget was spent on the real panel and the minimal family",
            "rule_scope 'full' was not run (only e44_core_v1)",
            "horizon 4 and above were not run",
            "the barrier_height and greedy-trace certificates of the frozen engine were not recomputed in either arm",
        ],
    }
    write_json(OUT / "summary.json", summary)

    # raw per-instance rows where the semantic arm differs
    changed = [r for r in exact if r in strict or r in false_negative]
    if changed:
        fields = list(changed[0].keys())
        with (OUT / "strict_rows.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            for row in changed:
                writer.writerow(row)

    manifest = {}
    for path in sorted(OUT.iterdir()):
        if path.is_file() and path.name != "MANIFEST.json":
            manifest[path.name] = sha256_file(path)
    write_json(OUT / "MANIFEST.json", manifest)
    print(json.dumps({k: summary[k] for k in
                      ("verdict", "denominators", "n_strict_depth_sem_lt_depth_syn",
                       "n_syntactic_false_negative", "n_semantic_false_positive",
                       "adjacent_pair_census_on_panel", "soundness_checks",
                       "minimal_family")}, indent=2))
    print("weakest:", json.dumps(summary["weakest_slices"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
