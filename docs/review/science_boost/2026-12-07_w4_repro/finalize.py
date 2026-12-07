"""Write summary.json (no wall clock) and MANIFEST.json (never hashes itself)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path("C:/Users/Saturn/Desktop/Q-research")
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w4_repro"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load(name: str) -> dict:
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def main() -> int:
    repro = load("reproduce_report.json")
    repro_ext = load("reproduce_report_ext.json")
    wheel = load("wheel_offline.json")
    v19 = load("v19_byte_rerun.json")
    verify = load("wheelhouse_verify.json")

    git = subprocess.run(
        ["git", "status", "--porcelain", "data", "release", "docs/manuscript"],
        cwd=ROOT, capture_output=True, text=True)
    dirty = [line for line in git.stdout.splitlines() if line.strip()]

    cmp_ = repro["comparison"]
    checks = [
        {"id": "S1", "description": "raw .qasm sha256 recorded for every re-searched circuit",
         "passed": all("qasm_sha256" in c for c in repro["inputs_from_raw"]["raw_circuits"])},
        {"id": "S2", "description": "rule library sha256 equals data/v18 protocol inputs.rule_library",
         "passed": bool(repro["inputs_from_raw"]["rule_library_sha256_matches_v18_protocol"])},
        {"id": "S3", "description": "recomputed window-start set equals the frozen start set for every cell",
         "passed": all(p["start_set_equal"] == 1 for p in repro["plan_check"])},
        {"id": "S4", "description": "every compared row matches on measured_saving",
         "passed": cmp_["rows_mismatching_measured_saving"] == 0 and cmp_["rows_compared"] > 0},
        {"id": "S5", "description": "every compared row matches on baseline_cost, best_cost and actual_status",
         "passed": cmp_["rows_mismatching_any_field"] == 0},
        {"id": "S5b", "description": "tier-2 extension (all 54 width-4 cells) also matches row-by-row",
         "passed": (repro_ext["comparison"]["rows_mismatching_any_field"] == 0
                    and repro_ext["comparison"]["rows_compared"] > 0)},
        {"id": "S5c", "description": "tier-2 plan check: recomputed start set equals frozen start set for all 54 cells",
         "passed": all(p["start_set_equal"] == 1 for p in repro_ext["plan_check"])},
        {"id": "S6", "description": "data/, release/ and docs/manuscript/ untouched",
         "passed": not dirty, "detail": dirty},
        {"id": "S7", "description": "wheel installed offline with full dependency resolution (no --no-deps)",
         "passed": (wheel["exit_codes"].get("sync") == 0
                    and not wheel["no_deps_used"]
                    and wheel["installed"]["distribution_count"] >= verify["locked_packages"])},
        {"id": "S8", "description": "v19 three-piece sha256 identical across the two runs",
         "passed": bool(v19["all_three_identical"])},
    ]
    failed = [c["id"] for c in checks if not c["passed"]]

    summary = {
        "round": 30,
        "workstream": "W4 reproduction / artifact",
        "date": "2026-12-07",
        "CO-4": {
            "search_rerun": repro["search_rerun"],
            "reproduction_level": repro["reproduction_level"],
            "levels_not_claimed": repro["levels_not_claimed"],
            "cells_rerun": repro["cells"],
            "rows_compared": cmp_["rows_compared"],
            "rows_matching_measured_saving": cmp_["rows_matching_measured_saving"],
            "rows_mismatching_measured_saving": cmp_["rows_mismatching_measured_saving"],
            "rows_matching_all_compared_fields":
                cmp_["rows_matching_all_16_compared_fields"],
            "evidence": ["search_rerun.csv", "reproduce_report.json"],
            "tier2_extension": {
                "preregistered": False,
                "rule": repro_ext["cells"] and "every (panel, circuit) cell at window_width == 4",
                "cells": len(repro_ext["cells"]),
                "rows_compared": repro_ext["comparison"]["rows_compared"],
                "rows_matching_measured_saving":
                    repro_ext["comparison"]["rows_matching_measured_saving"],
                "rows_matching_all_compared_fields":
                    repro_ext["comparison"]["rows_matching_all_16_compared_fields"],
                "evidence": ["search_rerun_ext.csv", "reproduce_report_ext.json"],
            },
        },
        "CO-5": {
            "wheel_offline": {
                "verdict": wheel["verdict"],
                "install_mode": wheel["install_mode"],
                "no_deps_used": wheel["no_deps_used"],
                "exit_codes": wheel["exit_codes"],
                "distribution_count": wheel["installed"]["distribution_count"],
                "wheelhouse_listing_manifest_sha256":
                    wheel["wheelhouse"]["listing_manifest_sha256"],
                "residual_requirements": wheel["residual_requirements"],
                "evidence": ["wheel_offline.json", "wheelhouse_verify.json",
                             "wheel_offline.log"],
            },
            "v19_byte_rerun": {
                "all_three_identical": v19["all_three_identical"],
                "files": {k: {"run1_sha256": v.get("run1_sha256"),
                              "run2_sha256": v.get("run2_sha256"),
                              "identical": v.get("identical")}
                          for k, v in v19["three_piece"].items()},
                "phase_exit_codes": v19["phase_exit_codes"],
                "evidence": ["v19_byte_rerun.json", "v19_rerun.log"],
            },
        },
        "self_checks": {
            "total": len(checks),
            "passed": len(checks) - len(failed),
            "failed": failed,
            "items": checks,
        },
        "not_achieved": [
            "other-machine execution of the search rerun (L4)",
            "independent-team reproduction (L5)",
            "full 232-cell coverage of the E107 search (tier 1: 4 cells / 110 windows; "
            "tier 2 extension: all 54 width-4 cells / 3962 windows / 7924 rows; "
            "widths 6/8/16/32 are not re-searched)",
            "second-machine wheel install",
            "a `qreach reproduce --search` flag inside src/cli.py (outside this "
            "workstream's writable scope; delivered as a standalone driver instead)",
        ],
    }
    with (OUT / "summary.json").open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    files = {}
    for path in sorted(OUT.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.json":
            continue
        files[path.relative_to(OUT).as_posix()] = sha256_file(path)
    manifest = {
        "round": 30,
        "workstream": "W4",
        "excludes": ["MANIFEST.json"],
        "file_count": len(files),
        "files": files,
    }
    with (OUT / "MANIFEST.json").open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    print("self_checks", summary["self_checks"]["passed"], "/",
          summary["self_checks"]["total"], "failed:", failed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
