"""Round-31 W3 post-processing: deterministic summary.json, stratified tables,
round-30 regression comparison and MANIFEST.json.

Reads only files written by w3_l5_census.py plus the frozen round-30 artifacts.
No wall-clock fields anywhere.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[4]
R30 = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w3_external"
ROUND = 31


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def i(value: Any) -> int:
    return int(value) if value not in ("", None) else 0


# --------------------------------------------------------------- round-30 refs
R30_EXPECTED = {
    "windows": 17893,
    "windows_with_l3plus_occurrence": 10470,
    "windows_with_hypothesis_holds": 7494,
    "windows_with_hypothesis_holds_with_gap": 1637,
    "windows_with_l4_middle_gap_hypothesis_holds": 227,
    "windows_with_blocked_occurrence": 0,
    "occurrences_total": 1060235,
    "occurrences_hypothesis_holds": 44755,
    "occurrences_blocked": 0,
    "occurrences_near_side_blocked": 0,
    "occurrences_forced_side": 521,
    "windows_with_forced_side": 422,
    "windows_cap_truncated": 0,
}


def regression_comparison(rows: list[dict[str, str]]) -> dict[str, Any]:
    """Compare this round's regression mode against the frozen round-30 numbers."""
    observed = {
        "windows": len(rows),
        "windows_with_l3plus_occurrence": sum(i(r["has_occurrence"]) for r in rows),
        "windows_with_hypothesis_holds": sum(i(r["has_hypothesis_holds"]) for r in rows),
        "windows_with_hypothesis_holds_with_gap": sum(i(r["has_hypothesis_holds_with_gap"]) for r in rows),
        "windows_with_l4_middle_gap_hypothesis_holds": sum(i(r["has_at_risk"]) for r in rows),
        "windows_with_blocked_occurrence": sum(i(r["has_blocked"]) for r in rows),
        "occurrences_total": sum(i(r["occurrences"]) for r in rows),
        "occurrences_hypothesis_holds": sum(i(r["hypothesis_holds_occurrences"]) for r in rows),
        "occurrences_blocked": sum(i(r["blocked_occurrences"]) for r in rows),
        "occurrences_near_side_blocked": sum(i(r["near_side_blocked_occurrences"]) for r in rows),
        "occurrences_forced_side": sum(i(r["forced_side_occurrences"]) for r in rows),
        "windows_with_forced_side": sum(i(r["has_forced_side"]) for r in rows),
        "windows_cap_truncated": sum(i(r["occurrence_cap_truncated"]) for r in rows),
    }
    table = []
    all_match = True
    for key in sorted(R30_EXPECTED):
        exp = R30_EXPECTED[key]
        got = observed[key]
        match = exp == got
        all_match = all_match and match
        table.append({"quantity": key, "round30": exp, "round31_regression": got, "match": match})
    return {"all_match": all_match, "table": table, "observed": observed,
            "round30_reference": R30_EXPECTED}


# ------------------------------------------------------------ stratified tables
def stratify(rows: list[dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
    def agg(group: list[dict[str, str]]) -> dict[str, Any]:
        n = len(group)
        return {
            "windows": n,
            "windows_with_occurrence": sum(i(r["has_occurrence"]) for r in group),
            "windows_with_hypothesis_holds": sum(i(r["has_hypothesis_holds"]) for r in group),
            "windows_with_at_risk": sum(i(r["has_at_risk"]) for r in group),
            "windows_with_at_risk_semantic": sum(i(r["has_at_risk_semantic"]) for r in group),
            "windows_with_blocked": sum(i(r["has_blocked"]) for r in group),
            "windows_with_sem_blocked": sum(i(r["has_sem_blocked"]) for r in group),
            "occurrences_total": sum(i(r["occurrences"]) for r in group),
            "occurrences_hypothesis_holds": sum(i(r["hypothesis_holds_occurrences"]) for r in group),
            "occurrences_sem_hypothesis_holds": sum(i(r["sem_hypothesis_holds_occurrences"]) for r in group),
            "occurrences_at_risk": sum(i(r["at_risk_occurrences"]) for r in group),
            "occurrences_at_risk_semantic": sum(i(r["at_risk_occurrences_semantic"]) for r in group),
            "occurrences_blocked": sum(i(r["blocked_occurrences"]) for r in group),
            "occurrences_sem_blocked": sum(i(r["sem_blocked_occurrences"]) for r in group),
        }

    def by(field: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in rows:
            buckets[row[field]].append(row)
        out = []
        for key in sorted(buckets, key=lambda v: (len(v), v)):
            entry = {"stratum": key}
            entry.update(agg(buckets[key]))
            out.append(entry)
        return out

    return {"by_panel": by("panel"), "by_width": by("window_width"), "by_circuit": by("circuit")}


def gap_position_table(occ_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Occurrences with a non-empty gap, stratified by pattern length L and gap index k.

    Built from the at-risk occurrence CSV (every occurrence with a non-empty
    at-risk gap and a holding hypothesis is a row there), so this table covers
    exactly the structure that can be blocked.
    """
    table: Counter = Counter()
    blocked: Counter = Counter()
    for row in occ_rows:
        L = i(row["L"])
        gaps = json.loads(row["gaps"])
        eng = json.loads(row["taxonomy_engine"])
        sem = json.loads(row["taxonomy_semantic"])
        for k, g in enumerate(gaps, start=1):
            if g == 0:
                continue
            key = (L, k)
            table[key] += 1
            if sem.get(str(k)) == "BOTH_BLOCKED" or i(row["blocked_semantic"]):
                pass
        for k in json.loads(row["blocked_gaps_semantic"]):
            blocked[(L, int(k))] += 1
    out = []
    for (L, k) in sorted(table):
        out.append({"L": L, "gap_k": k, "occurrences_with_nonempty_gap": table[(L, k)],
                    "occurrences_blocked_semantic": blocked.get((L, k), 0),
                    "taxonomy_engine": "", "taxonomy_semantic": ""})
    return out


def taxonomy_table(rows: list[dict[str, str]], field: str) -> list[dict[str, Any]]:
    counter: Counter = Counter()
    for row in rows:
        counter.update(json.loads(row[field]))
    out = []
    for key in sorted(counter):
        k, label = key.split(":", 1)
        out.append({"gap_k": k.replace("k=", ""), "label": label, "occurrences": counter[key]})
    return out


def main() -> int:
    census = json.loads((OUT / "census_summary.json").read_text(encoding="utf-8"))
    reg_rows = read_csv(OUT / "census_regression.csv")
    l5_rows = read_csv(OUT / "census_l5.csv")
    l5_occ = read_csv(OUT / "at_risk_occurrences_l5.csv")
    l5_blocked = read_csv(OUT / "blocked_occurrences_l5.csv")

    regression = regression_comparison(reg_rows)
    l5_mode = census["modes"]["l5"]
    reg_mode = census["modes"]["regression"]

    l5_summary = l5_mode
    at_risk_windows = l5_summary["windows_with_at_risk_semantic"]
    total_windows = l5_summary["windows"]

    summary = {
        "experiment_id": census["experiment_id"],
        "round": ROUND,
        "worker": "w3-external",
        "question": "on the MQT Bench + QASMBench window panel, using source-length >=5 patterns of the SAME frozen rule library, does an occurrence that satisfies the T-10' hypothesis yet has no open exchange route out of the span (blocked by OUTER pattern gates) occur?",
        "headline": {
            "l5_windows": total_windows,
            "l5_patterns": l5_summary["patterns"],
            "l5_occurrences_total": l5_summary["occurrences_total"],
            "l5_occurrences_hypothesis_holds": l5_summary["occurrences_hypothesis_holds"],
            "l5_occurrences_sem_hypothesis_holds": l5_summary["occurrences_sem_hypothesis_holds"],
            "l5_occurrences_at_risk": l5_summary["occurrences_at_risk"],
            "l5_occurrences_at_risk_semantic": l5_summary["occurrences_at_risk_semantic"],
            "l5_windows_with_at_risk_semantic": at_risk_windows,
            "l5_share_at_risk_windows": (at_risk_windows / total_windows) if total_windows else 0.0,
            "l5_occurrences_blocked_engine": l5_summary["occurrences_blocked"],
            "l5_occurrences_blocked_semantic": l5_summary["occurrences_sem_blocked"],
            "l5_windows_with_blocked_engine": l5_summary["windows_with_blocked_occurrence"],
            "l5_windows_with_blocked_semantic": l5_summary["windows_with_sem_blocked_occurrence"],
            "l5_share_blocked_of_at_risk_windows": (
                l5_summary["windows_with_sem_blocked_occurrence"] / at_risk_windows
                if at_risk_windows else 0.0),
            "l5_windows_cap_truncated": l5_summary["windows_cap_truncated"],
        },
        "verdict": {
            "blocked_occurrences_l5_semantic": l5_summary["occurrences_sem_blocked"],
            "blocked_occurrences_l5_engine": l5_summary["occurrences_blocked"],
            "round30_external_validity_falsified": l5_summary["occurrences_sem_blocked"] >= 1,
            "informative": at_risk_windows > 0,
            "reading": (
                "BLOCKED OCCURRENCES FOUND: the round-30 statement that the T-10' hypothesis defect "
                "does not show up on real corpora is FALSIFIED for L>=5."
                if l5_summary["occurrences_sem_blocked"] >= 1 else
                ("zero blocked occurrences on a NON-EMPTY at-risk stratum: the round-30 external-validity "
                 "boundary upgrades from 'not extrapolable' to 'measured 0 on L>=5 on this panel'."
                 if at_risk_windows > 0 else
                 "zero blocked occurrences on an EMPTY at-risk stratum: the experiment is NON-INFORMATIVE "
                 "and must not be read as evidence either way.")),
        },
        "round30_regression": regression,
        "stratified": {
            "l5_by_panel": stratify(l5_rows)["by_panel"],
            "l5_by_width": stratify(l5_rows)["by_width"],
            "l5_by_circuit": stratify(l5_rows)["by_circuit"],
            "l5_gap_taxonomy_engine": taxonomy_table(l5_rows, "taxonomy_engine"),
            "l5_gap_taxonomy_semantic": taxonomy_table(l5_rows, "taxonomy_semantic"),
            "l5_by_L_and_gap_position": gap_position_table(l5_occ),
            "regression_by_panel": stratify(reg_rows)["by_panel"],
            "regression_by_width": stratify(reg_rows)["by_width"],
        },
        "blocked_witnesses_l5": l5_blocked[:50],
        "blocked_witness_count_l5": len(l5_blocked),
        "self_checks": census["self_checks"],
        "self_check_count": len(census["self_checks"]),
        "self_check_failures": census["self_check_failures"],
        "semantic_unknown_gate_pairs": census.get("semantic_unknown_gate_pairs", {}),
        "inputs": census["inputs"],
        "panel_rows": census["panel_rows"],
        "definitions": {
            "hypothesis_holds": "every gate inside gap k commutes with s_k and s_{k+1}",
            "left_open": "every gate inside gap k commutes with every s_j, j<=k",
            "right_open": "every gate inside gap k commutes with every s_j, j>=k+1",
            "occurrence_blocked": "hypothesis_holds and some gap has a gate with neither route open",
            "at_risk_gap_positions": "1-based k with 2 <= k <= L-2; only these can be blocked",
            "authoritative_oracle": "matrix semantics (commutator norm <= 1e-9); the engine relation _commutes is reported for round-30 comparability only",
            "occurrence_cap": census["occurrence_cap"],
        },
        "deviations": ["D1 taxonomy labels", "D2 rule_scope widened to full for L>=5 (same library file)",
                       "D3 gate-driven occurrence enumeration (guarded by fast_matcher_equals_round30_reference)",
                       "D4 matrix-semantics oracle added as the authoritative blocked verdict",
                       "D5 extra census CSV columns"],
        "cannot_claim": [
            "no second rule library: the SAME frozen library file is used, only the scope/length filter changes",
            "no different implementation: same normalize_circuit, same window_state, same engine relation",
            "no Docker / containerised reproduction; no QPU",
            "a blocked occurrence would only show that the exchange-only route of T-10' is closed; this census runs no search and says nothing about depth or about reachability in the full action space",
            "the panel is the e107 window panel (QASMBench 24 + MQT 30 circuits); the project's own E39/E44/E46 panel is NOT covered",
            "a zero count on this panel bounds nothing on any other corpus",
        ],
        "outputs": {},
    }

    produced = [
        "census_regression.csv", "census_l5.csv",
        "at_risk_occurrences_regression.csv", "at_risk_occurrences_l5.csv",
        "blocked_occurrences_regression.csv", "blocked_occurrences_l5.csv",
        "census_summary.json", "protocol.json", "protocol.json.sha256.txt",
        "stratified_l5_by_panel.csv", "stratified_l5_by_width.csv",
        "stratified_l5_by_circuit.csv", "stratified_l5_by_L_and_gap.csv",
        "stratified_l5_taxonomy_semantic.csv", "stratified_l5_taxonomy_engine.csv",
        "round30_regression_table.csv", "w3_l5_census.py", "w3_summarize.py", "notes.md",
    ]
    write_csv(OUT / "stratified_l5_by_panel.csv", summary["stratified"]["l5_by_panel"],
              ["stratum"] + [k for k in summary["stratified"]["l5_by_panel"][0] if k != "stratum"])
    write_csv(OUT / "stratified_l5_by_width.csv", summary["stratified"]["l5_by_width"],
              ["stratum"] + [k for k in summary["stratified"]["l5_by_width"][0] if k != "stratum"])
    write_csv(OUT / "stratified_l5_by_circuit.csv", summary["stratified"]["l5_by_circuit"],
              ["stratum"] + [k for k in summary["stratified"]["l5_by_circuit"][0] if k != "stratum"])
    gap_cols = ["L", "gap_k", "occurrences_with_nonempty_gap", "occurrences_blocked_semantic",
                "taxonomy_engine", "taxonomy_semantic"]
    write_csv(OUT / "stratified_l5_by_L_and_gap.csv", summary["stratified"]["l5_by_L_and_gap_position"], gap_cols)
    write_csv(OUT / "stratified_l5_taxonomy_semantic.csv",
              summary["stratified"]["l5_gap_taxonomy_semantic"], ["gap_k", "label", "occurrences"])
    write_csv(OUT / "stratified_l5_taxonomy_engine.csv",
              summary["stratified"]["l5_gap_taxonomy_engine"], ["gap_k", "label", "occurrences"])
    write_csv(OUT / "round30_regression_table.csv", regression["table"],
              ["quantity", "round30", "round31_regression", "match"])

    for name in produced:
        path = OUT / name
        if path.is_file():
            summary["outputs"][name] = sha256_file(path)
    write_json(OUT / "summary.json", summary)

    manifest_entries = []
    for path in sorted(OUT.iterdir()):
        if not path.is_file():
            continue
        if path.name == "MANIFEST.json":
            continue
        manifest_entries.append({"name": path.name, "sha256": sha256_file(path),
                                "bytes": path.stat().st_size})
    write_json(OUT / "MANIFEST.json", {
        "experiment_id": census["experiment_id"],
        "round": ROUND,
        "worker": "w3-external",
        "files": manifest_entries,
    })

    print(json.dumps(summary["headline"], indent=2, sort_keys=True))
    print(json.dumps(summary["verdict"], indent=2, sort_keys=True, ensure_ascii=False))
    print("regression all_match:", regression["all_match"])
    for row in regression["table"]:
        if not row["match"]:
            print("  MISMATCH", row)
    print("self_check_failures:", summary["self_check_failures"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
