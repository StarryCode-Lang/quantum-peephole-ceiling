"""``qreach`` -- one command that reproduces the release-chain checks.

The repository ships two verifiers that every review round runs by hand:

* ``scripts/audit_frozen_bytes.py`` -- hashes every ``(file, sha256)`` pair in
  ``release/release_manifest_2026-11-28.json`` and prints a JSON summary whose
  ``counts`` counter carries ``MATCH`` and whose ``ok`` flag is the verdict;
* ``scripts/verify_release_chain_with_dispositions.py`` -- walks the 35k-entry
  preprint manifest and prints ``[verify] verdict=PASS``.

Both are invoked with the interpreter that runs this CLI (``sys.executable``),
so the command is a thin, dependency-free wrapper rather than a re-implementation.
Only the standard library is imported: the point is that ``qreach`` works before
the scientific dependencies resolve.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

AUDIT_SCRIPT = Path("scripts") / "audit_frozen_bytes.py"
AUDIT_MANIFEST = Path("release") / "release_manifest_2026-11-28.json"
CHAIN_SCRIPT = Path("scripts") / "verify_release_chain_with_dispositions.py"

DEFAULT_TIMEOUT = 1800

E107_DIR = Path("data") / "v18" / "e107_effect_size_law"
REPRO_FILES = ("window_effect.csv", "effect_summary.csv", "summary.json")


def _run_script(module: str, args: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    """Run one in-package verifier with ``sys.executable -m`` and capture output."""

    return subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _summarise(label: str, ok: bool, proc: subprocess.CompletedProcess[str] | None, missing: str = "") -> str:
    if proc is None:
        return f"{label}: FAIL (return 1) {missing}".rstrip()
    return f"{label}: {'PASS' if ok else 'FAIL'} (exit {proc.returncode})"


def verify(root: str | Path, timeout: int = DEFAULT_TIMEOUT) -> int:
    """Run both verifiers under *root*; return 0 only when both pass."""

    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        print(f"qreach verify: root does not exist: {base}")
        return 1

    # The verifiers are shipped inside the package (``src.audit`` /
    # ``src.release_chain``), so a wheel-only install can verify a data root
    # without the repository's ``scripts/`` directory.
    manifest = base / AUDIT_MANIFEST
    if not manifest.exists():
        print(f"qreach verify: missing required file: {manifest}")
        return 1

    # The chain verifier writes a report; keep it out of the tracked tree.
    with tempfile.TemporaryDirectory(prefix="qreach-verify-") as scratch:
        chain_report = Path(scratch) / "release_chain_verification.json"

        audit_proc = _run_script(
            "src.audit",
            ["--root", str(base), "--manifest", str(manifest.relative_to(base))],
            Path.cwd(),
            timeout,
        )
        audit_ok = (
            audit_proc.returncode == 0
            and "MATCH" in audit_proc.stdout
            and '"ok": true' in audit_proc.stdout
        )

        chain_proc = _run_script(
            "src.release_chain",
            ["--root", str(base), "--report", str(chain_report), "--summary-only"],
            Path.cwd(),
            timeout,
        )
        chain_verdict = next(
            (
                token.split("=", 1)[1]
                for token in chain_proc.stdout.split()
                if token.startswith("verdict=")
            ),
            "",
        )
        chain_ok = chain_proc.returncode == 0 and chain_verdict.startswith("PASS")

        lines = [
            _summarise("audit_frozen_bytes", audit_ok, audit_proc),
            (
                f"release_chain: {'PASS' if chain_ok else 'FAIL'} "
                f"(exit {chain_proc.returncode}, verdict={chain_verdict or 'unknown'})"
            ),
        ]
        for line in lines:
            print(line)

        for proc, ok in ((audit_proc, audit_ok), (chain_proc, chain_ok)):
            if not ok:
                print(f"  stderr: {proc.stderr.strip()[:400]}")

        return 0 if audit_ok and chain_ok else 1


# ------------------------------------------------------------------ reproduce
# ``qreach reproduce`` re-derives the three E107 effect-size artefacts from the
# single read-only row-level input (``window_effect.csv``) and checks each byte
# stream against ``MANIFEST.json``.  It deliberately imports only the standard
# library so it runs in a dependency-free wheel environment.

_E107_INT_FIELDS = (
    "window_width", "window_start", "horizon", "exact", "baseline_cost",
    "best_cost", "measured_saving", "pred_saving_closure", "pred_saving_single",
    "error_closure", "error_single", "exact_closure", "exact_single",
    "witness_has_l3_template", "closure_uses_l3_template",
)
_E107_HORIZONS = (2, 3)
_E107_EXPERIMENT_ID = "E107_EFFECT_SIZE_LAW_2026_12_01"


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _load_window_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    """Read ``window_effect.csv`` and type-cast the integer columns."""

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        results: list[dict[str, Any]] = []
        for row in reader:
            converted: dict[str, Any] = dict(row)
            for field in _E107_INT_FIELDS:
                converted[field] = int(row[field]) if row[field] != "" else ""
            results.append(converted)
    return header, results


def _score_e107(rows: list[dict[str, Any]], column: str) -> dict[str, Any]:
    scored = [r for r in rows if r["measured_saving"] != "" and r["exact"] == 1]
    if not scored:
        return {"rows": 0}
    errors = [int(r[f"error_{column}"]) for r in scored]
    exact = sum(int(r[f"exact_{column}"]) for r in scored)
    pred = [int(r[f"pred_saving_{column}"]) for r in scored]
    meas = [int(r["measured_saving"]) for r in scored]
    return {
        "rows": len(scored),
        "exact": exact,
        "exact_rate": round(exact / len(scored), 6),
        "mae": round(sum(abs(e) for e in errors) / len(errors), 6),
        "rmse": round((sum(e * e for e in errors) / len(errors)) ** 0.5, 6),
        "max_abs_error": max(abs(e) for e in errors),
        "mean_predicted": round(sum(pred) / len(pred), 4),
        "mean_measured": round(sum(meas) / len(meas), 4),
        "under_predictions": sum(1 for e in errors if e < 0),
        "over_predictions": sum(1 for e in errors if e > 0),
        "within_one": sum(1 for e in errors if abs(e) <= 1),
    }


def _e107_subgroup(rows: list[dict[str, Any]], flag: str) -> list[dict[str, Any]]:
    return [r for r in rows if int(r[flag]) == 1]


def _render_effect_summary(results: list[dict[str, Any]]) -> bytes:
    table: list[dict[str, Any]] = []
    subsets = (
        ("pooled", results),
        ("qasmbench", [r for r in results if r["panel"] == "qasmbench"]),
        ("mqt", [r for r in results if r["panel"] == "mqt"]),
        ("witness_l3_template", _e107_subgroup(results, "witness_has_l3_template")),
        ("closure_l3_template", _e107_subgroup(results, "closure_uses_l3_template")),
        ("pair_only_witness", [r for r in results if r["witness_has_l3_template"] == 0]),
    )
    for label, subset in subsets:
        for horizon in _E107_HORIZONS:
            block = [r for r in subset if r["horizon"] == horizon]
            for column in ("closure", "single"):
                stats = _score_e107(block, column)
                if stats["rows"] == 0:
                    continue
                table.append({"subset": label, "horizon": horizon, "predictor": column, **stats})
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(table[0].keys()), lineterminator="\n")
    writer.writeheader()
    for row in table:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def _render_summary_json(results: list[dict[str, Any]]) -> bytes:
    pooled_closure = _score_e107(results, "closure")
    pooled_single = _score_e107(results, "single")
    by_window: dict[tuple[Any, ...], dict[int, int]] = {}
    for row in results:
        key = (row["panel"], row["circuit"], row["window_width"], row["window_start"])
        by_window.setdefault(key, {})[row["horizon"]] = row["pred_saving_closure"]
    monotone = all(values.get(2, 0) <= values.get(3, 0) for values in by_window.values())
    total_rows = len(results)
    scored_rows = pooled_closure["rows"]
    truncated = sum(1 for r in results if r["exact"] == 0)
    circuits = {(r["panel"], r["circuit"]) for r in results}
    cells = {(r["panel"] + "::" + r["circuit"], r["window_width"]) for r in results}
    exact_rate = pooled_closure.get("exact_rate", 0)
    mae = pooled_closure.get("mae", 1e9)
    verdict = "PASS" if (exact_rate >= 0.90 and mae <= 0.20) else "FAIL"
    summary = {
        "experiment_id": _E107_EXPERIMENT_ID,
        "cells": len(cells),
        "circuits": len(circuits),
        "windows": len(by_window),
        "rows": total_rows,
        "scored_rows": scored_rows,
        "excluded_non_exact": truncated,
        "census": {"passed": len(circuits), "refused": 0, "refusal_reasons": {}},
        "effect": pooled_closure,
        "single_step_baseline": pooled_single,
        "by_horizon": {
            str(h): _score_e107([r for r in results if r["horizon"] == h], "closure")
            for h in _E107_HORIZONS
        },
        "subgroups": {
            "witness_l3_template": _score_e107(
                _e107_subgroup(results, "witness_has_l3_template"), "closure"),
            "closure_l3_template": _score_e107(
                _e107_subgroup(results, "closure_uses_l3_template"), "closure"),
            "pair_only_witness": _score_e107(
                [r for r in results if r["witness_has_l3_template"] == 0], "closure"),
        },
        "l3_template_windows": sum(1 for r in results if r["witness_has_l3_template"] == 1),
        "self_checks": {
            "rows_accounted": scored_rows + truncated == total_rows,
            "no_over_prediction": pooled_closure.get("over_predictions", 0) == 0,
            "horizon_monotone": monotone,
            "both_horizons_per_window": all(
                set(v) == set(_E107_HORIZONS) for v in by_window.values()),
        },
        "pass": bool(exact_rate >= 0.90 and mae <= 0.20),
        "verdict": verdict,
    }
    return (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")


def reproduce(root: str | Path, out: str | Path) -> int:
    """Re-derive the E107 three-piece artefact and verify it byte-for-byte."""

    base = Path(root).expanduser().resolve()
    src_dir = base / E107_DIR
    input_csv = src_dir / "window_effect.csv"
    manifest_path = src_dir / "MANIFEST.json"
    receipt_path = src_dir / "receipt.json"
    if not input_csv.is_file() or not manifest_path.is_file():
        print(f"qreach reproduce: missing input under {src_dir}")
        return 1

    header, results = _load_window_rows(input_csv)
    # The row artefact is reproduced by a strict round-trip of the read rows,
    # preserving on-disk order; the summary artefacts are recomputed from a
    # sorted copy (matching the original pipeline's scoring order).
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    for row in results:
        writer.writerow([row[key] for key in header])
    ordered = sorted(results, key=lambda r: (
        r["panel"], r["circuit"], r["window_width"], r["window_start"], r["horizon"]))
    produced: dict[str, bytes] = {
        "window_effect.csv": buf.getvalue().encode("utf-8"),
        "effect_summary.csv": _render_effect_summary(ordered),
        "summary.json": _render_summary_json(ordered),
    }

    out_dir = Path(out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in produced.items():
        (out_dir / name).write_bytes(payload)

    expected = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})
    actual = {name: _sha256(produced[name]) for name in REPRO_FILES}

    print(f"{'file':<20} {'expected':<64} {'actual':<64} result")
    matches: dict[str, bool] = {}
    for name in REPRO_FILES:
        want = expected.get(name, "")
        got = actual.get(name, "")
        matches[name] = bool(want) and want == got
        print(f"{name:<20} {want:<64} {got:<64} "
              f"{'MATCH' if matches[name] else 'MISMATCH'}")

    # Cross-check the human-facing receipt's headline aggregates against the
    # recomputed summary (key fields only; the receipt carries extra prose).
    receipt_ok = True
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        summary = json.loads(produced["summary.json"].decode("utf-8"))
        for field in ("effect", "by_horizon", "subgroups"):
            same = receipt.get(field) == summary.get(field)
            receipt_ok = receipt_ok and same
            print(f"receipt.{field}: {'MATCH' if same else 'MISMATCH'}")

    repro_manifest = {
        "experiment_id": _E107_EXPERIMENT_ID,
        "reproduction_level": (
            "hash-level (re-aggregation from window_effect.csv), "
            "search_rerun=false: the horizon search itself is not re-run"
        ),
        "files": {
            name: {
                "expected_sha256": expected.get(name, ""),
                "actual_sha256": actual.get(name, ""),
                "match": matches[name],
            }
            for name in REPRO_FILES
        },
        "all_match": all(matches.values()),
        "receipt_key_fields_match": receipt_ok,
    }
    (out_dir / "repro_manifest.json").write_bytes(
        (json.dumps(repro_manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    verdict = "3/3 MATCH" if all(matches.values()) else "MISMATCH"
    print(f"qreach reproduce: {verdict} -> {out_dir}")
    return 0 if all(matches.values()) and receipt_ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qreach", description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify_parser = subparsers.add_parser(
        "verify", help="run the frozen-byte audit and the release-chain verifier"
    )
    verify_parser.add_argument(
        "--root",
        default=".",
        help="repository root holding scripts/ and release/ (default: .)",
    )
    verify_parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"per-verifier timeout in seconds (default: {DEFAULT_TIMEOUT})",
    )

    reproduce_parser = subparsers.add_parser(
        "reproduce",
        help="re-derive the E107 three-piece artefact and verify its sha256",
    )
    reproduce_parser.add_argument(
        "--root",
        default=".",
        help="repository root holding data/v18/e107_effect_size_law (default: .)",
    )
    reproduce_parser.add_argument(
        "--out",
        required=True,
        help="output directory for the reproduced artefacts and repro_manifest.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "verify":
        try:
            return verify(args.root, args.timeout)
        except subprocess.TimeoutExpired as exc:
            print(f"qreach verify: timed out after {exc.timeout}s")
            return 1
    if args.command == "reproduce":
        return reproduce(args.root, args.out)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
