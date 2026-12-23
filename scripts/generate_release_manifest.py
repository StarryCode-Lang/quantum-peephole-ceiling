"""Generate or verify the clean-snapshot manifest ``release/release_manifest.json``.

Pins:
* ``datasets``: the 35 active canonical result CSVs under ``data/canonical/`` with
  their experiment IDs, row counts, schemas, and pre-cleanup provenance paths;
* ``files``: every other pinned file under ``data/`` (Quartz rule library and source,
  benchmark QASM panels, compact certified-landscape tables, effect-size packages,
  and cited supporting tables), excluding ``DATA_CANONICAL.md``.

The output is byte-for-byte deterministic (no wall-clock timestamps or git HEAD
fields that drift after committing), and ``--check`` fails if the manifest on disk
does not match a fresh recomputation.

Row count convention: non-header physical lines, matching ``pandas.read_csv`` row
counts and the historical canonical totals on all 35 datasets.

Usage:
    python scripts/generate_release_manifest.py            # regenerate
    python scripts/generate_release_manifest.py --check    # verify manifest currency
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = Path("release") / "release_manifest.json"
SCHEMA_VERSION = "q-research-release-v1"
RELEASE_ID = "q-research-clean-snapshot-2026-12-23"
SOURCE_ARCHIVE_TAG = "pre-cleanup-2026-12-23"
SOURCE_ARCHIVE_COMMIT = "85e52e3d1fe939c38ad88fbb3340b3a49816ac9f"

# (experiment_id, canonical filename under data/canonical/, schema, expected rows, original pre-cleanup path)
CANONICAL_SPECS: tuple[tuple[str, str, str, int, str], ...] = (
    ('CEILING_REPAIR', 'lofo_cv_results.csv', 'results_v6', 20, 'data/v6/ceiling_repair/lofo_cv_results.csv'),
    ('E1', 'e01_phase_transition_v2.csv', 'legacy_v2_v3', 25000, 'data/v2_fixed/e01/e01_phase_transition_v2_20260613_132653.csv'),
    ('E10', 'e10_expanded_phase1_vs_phase2.csv', 'results_v2', 1905, 'data/v5/e10/e10_expanded_phase1_vs_phase2_20260613_131601.csv'),
    ('E10_PHASE2B_FULL', 'e10_phase2b_full_validation.csv', 'results_v7', 624, 'data/v7/e10_phase2b_full/e10_phase2b_full_validation.csv'),
    ('E10_phase2b', 'e10_phase2b_validation.csv', 'results_v6', 1017, 'data/v6/e10_phase2b/e10_phase2b_validation_20260622_115818.csv'),
    ('E10_real_variance', 'e10_real_variance.csv', 'results_v6', 700, 'data/v6/e10_real_variance/e10_real_variance_20260623_012636.csv'),
    ('E11', 'e11_merged_powered.csv', 'results_v1', 519, 'data/v4/e11/e11_merged_powered.csv'),
    ('E12', 'e12_compiler_baseline_e12_full_nocoupling.csv', 'results_v1', 568, 'data/v4/e12/e12_compiler_baseline_e12_full_20260626_000134_nocoupling.csv'),
    ('E13', 'e13_structural_ceiling_e13_full.csv', 'results_v1', 56, 'data/v4/e13/e13_structural_ceiling_e13_full_20260609_043322.csv'),
    ('E14', 'e14_extended_benchmark_e14_full.csv', 'results_v2', 2130, 'data/v5/e14/e14_extended_benchmark_e14_full_20260611_114726.csv'),
    ('E15', 'e15_multi_compiler_e15_full.csv', 'results_v2', 994, 'data/v5/e15/e15_multi_compiler_e15_full_20260611_150934.csv'),
    ('E16', 'e16_window_scaling_e16_full.csv', 'results_v2', 696, 'data/v5/e16/e16_window_scaling_e16_full_20260610_142547.csv'),
    ('E17', 'e17_connectivity_e17_full.csv', 'results_v2', 755, 'data/v5/e17/e17_connectivity_e17_full_20260610_150935.csv'),
    ('E18', 'e18_clifford_t_e18_full.csv', 'results_v2', 270, 'data/v5/e18/e18_clifford_t_e18_full_20260610_052140.csv'),
    ('E19_EXTENDED', 'e19_wcl_full_family.csv', 'results_v7', 960, 'data/v7/e19_extended/e19_wcl_full_family.csv'),
    ('E2', 'e02_entanglement_density_v2.csv', 'legacy_v2_v3', 2100, 'data/v2_fixed/e02/e02_entanglement_density_v2_20260613_130455.csv'),
    ('E21', 'ceiling_aware_comparison.csv', 'results_v6', 1140, 'data/v6/e21/ceiling_aware_comparison.csv'),
    ('E22', 'e22_gate_shuffle_ablation.csv', 'results_v7', 2240, 'data/v7/e22/e22_gate_shuffle_ablation.csv'),
    ('E23', 'e23_ag_canonical_results.csv', 'results_v7', 160, 'data/v7/e23/e23_ag_canonical_results.csv'),
    ('E24', 'e24_theorem7_results.csv', 'results_v7', 75, 'data/v7/e24/e24_theorem7_results.csv'),
    ('E25', 'e25_industry_benchmarks_e25_industry_proxies.csv', 'results_v6', 66, 'data/v6/e25/e25_industry_benchmarks_e25_industry_proxies_20260711_042550.csv'),
    ('E26', 'phase2b_full_validation_v8.csv', 'results_v8', 2427, 'data/v8/phase2b_full/phase2b_full_validation_v8.csv'),
    ('E27_new_families', 'e27_new_families_v8.csv', 'results_v8', 675, 'data/v8/e27_new_families/e27_new_families_v8.csv'),
    ('E29', 'e29_multi_seed_e04_full.csv', 'results_v7', 800, 'data/v7/e29/e29_multi_seed_e04_full.csv'),
    ('E3', 'e03_scaling_v2.csv', 'legacy_v2_v3', 12000, 'data/v2_fixed/e03/e03_scaling_v2_20260611_224540.csv'),
    ('E30', 'e30_thm1a_wcl_results.csv', 'results_v10', 13500, 'data/v10/e30/e30_thm1a_wcl_results.csv'),
    ('E4', 'e04_algorithm_comparison_v2.csv', 'legacy_v2_v3', 400, 'data/v2_fixed/e04/e04_algorithm_comparison_v2_20260613_132653.csv'),
    ('E5', 'e05_landscape_v2.csv', 'legacy_v2_v3', 6000, 'data/v2_fixed/e05/e05_landscape_v2_20260613_130355.csv'),
    ('E_listing_sensitivity_v8', 'listing_sensitivity_v8.csv', 'results_v8', 6720, 'data/v8/listing_sensitivity/listing_sensitivity_v8.csv'),
    ('HARDWARE_VALIDATION', 'ehw_runs_full.csv', 'results_v8', 288, 'data/v8/hardware_validation/ehw_runs_full_20260720_150931.csv'),
    ('HELDOUT', 'new_families_heldout.csv', 'results_v2', 125, 'data/v5/new_families_heldout.csv'),
    ('ISOLATION', 'qiskit_pass_isolation.csv', 'results_v2', 100, 'data/v5/qiskit_pass_isolation.csv'),
    ('MC-E20', 'multi_compiler_full.csv', 'results_v6', 1070, 'data/v6/e20/multi_compiler_full.csv'),
    ('SOTA_BENCHMARK', 'sota_comparison_aggregated.csv', 'results_v6', 105, 'data/v6/sota_benchmark/aggregated/sota_comparison_aggregated.csv'),
    ('WCL-E19', 'e19_wcl_listing_full_e19_full.csv', 'results_v6', 10000, 'data/v6/e19/e19_wcl_listing_full_e19_full_20260620_123825.csv'),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def csv_row_count(path: Path) -> int:
    with path.open("rb") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def _role_for(rel: str) -> str:
    if rel.startswith("data/rules/"):
        return "rule_library"
    if rel.startswith("data/benchmarks/"):
        return "benchmark_panel"
    if rel.startswith("data/effect_size/"):
        return "effect_size"
    if rel.startswith("data/certified_landscape/"):
        return "certified_landscape_summary"
    if rel.startswith("data/supporting/"):
        return "supporting_table"
    return "data_other"


def build_manifest(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root).resolve()
    if len(CANONICAL_SPECS) != 35:
        raise RuntimeError(f"expected 35 canonical specs, found {len(CANONICAL_SPECS)}")
    datasets: list[dict[str, Any]] = []
    covered: set[str] = set()
    for experiment_id, filename, schema, expected_rows, original_path in sorted(CANONICAL_SPECS):
        rel = f"data/canonical/{filename}"
        path = root / rel
        if not path.is_file():
            raise RuntimeError(f"canonical_missing:{rel}")
        rows = csv_row_count(path)
        if rows != expected_rows:
            raise RuntimeError(f"canonical_row_count_mismatch:{rel}: got {rows}, expected {expected_rows}")
        covered.add(rel)
        datasets.append(
            {
                "experiment_id": experiment_id,
                "file": rel,
                "rows": rows,
                "schema": schema,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
                "original_path": original_path,
            }
        )

    files: list[dict[str, Any]] = []
    data_root = root / "data"
    for path in sorted(data_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel == "data/DATA_CANONICAL.md" or rel in covered:
            continue
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        files.append(
            {
                "file": rel,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
                "role": _role_for(rel),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "release_id": RELEASE_ID,
        "line_ending_policy": "git -text on data/**; digests pin exact worktree bytes",
        "source_archive_tag": SOURCE_ARCHIVE_TAG,
        "source_archive_commit": SOURCE_ARCHIVE_COMMIT,
        "row_count_method": "non-header physical lines (matches pandas row counts for all 35 datasets)",
        "canonical_dataset_count": len(datasets),
        "canonical_row_count": sum(d["rows"] for d in datasets),
        "pinned_file_count": len(datasets) + len(files),
        "datasets": datasets,
        "files": files,
    }


def render_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--check", action="store_true", help="verify manifest is current without writing")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    manifest_path = args.manifest if args.manifest.is_absolute() else root / args.manifest
    payload = build_manifest(root)
    expected = render_bytes(payload)

    if args.check:
        if not manifest_path.is_file():
            print(f"MANIFEST MISSING: {manifest_path}")
            return 1
        actual = manifest_path.read_bytes()
        if actual != expected:
            print(f"MANIFEST STALE: {manifest_path} ({len(actual)} B on disk != {len(expected)} B recomputed)")
            return 1
        print(
            f"MANIFEST CURRENT: {payload['canonical_dataset_count']} canonical datasets "
            f"({payload['canonical_row_count']:,} rows), {payload['pinned_file_count']} pinned files"
        )
        return 0

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = manifest_path.with_suffix(".json.tmp")
    tmp.write_bytes(expected)
    tmp.replace(manifest_path)
    print(
        f"Wrote {manifest_path}: {payload['canonical_dataset_count']} canonical datasets, "
        f"{payload['pinned_file_count']} pinned files"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
