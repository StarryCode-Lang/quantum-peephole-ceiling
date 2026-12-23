"""``qreach`` -- verify pinned datasets and reproduce effect-size results.

Subcommands
-----------
``qreach verify``
    Hash every entry in ``release/release_manifest.json`` via :mod:`src.audit`.
``qreach reproduce``
    Re-aggregate ``data/effect_size/window_effect.csv`` into the three E107
    summary artefacts and compare them byte-for-byte with ``MANIFEST.json``.
    With ``--from-circuits`` it *also* re-runs horizon search and the closure
    predictor from raw QASM benchmark circuits on a deterministic sample of rows.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import tempfile
from pathlib import Path
from typing import Any

from src.audit import run_audit

AUDIT_MANIFEST = Path("release") / "release_manifest.json"
DEFAULT_TIMEOUT = 1800

E107_DIR = Path("data") / "effect_size"
REPRO_FILES = ("window_effect.csv", "effect_summary.csv", "summary.json")


def verify(root: str | Path, timeout: int = DEFAULT_TIMEOUT, *, allow_crlf: bool = False) -> int:
    """Audit ``release/release_manifest.json`` under *root* (0 on pass, 1 on fail)."""

    del timeout  # in-process pure-stdlib audit; parameter kept for API compatibility
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        print(f"qreach verify: root does not exist: {base}")
        return 1
    manifest = base / AUDIT_MANIFEST
    if not manifest.is_file():
        print(f"qreach verify: missing manifest: {manifest}")
        return 1
    with tempfile.TemporaryDirectory(prefix="qreach-verify-") as scratch:
        report_path = Path(scratch) / "audit_report.json"
        try:
            run_audit(base, AUDIT_MANIFEST, allow_crlf=allow_crlf, report=report_path, quiet=True)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"qreach verify: audit failed: {type(exc).__name__}: {exc}")
            return 1
        report = json.loads(report_path.read_text(encoding="utf-8"))

    counts = report["counts"]
    ok = bool(report["ok"]) and report["entries"] > 0
    matched = counts.get("MATCH", 0)
    print(
        f"qreach verify: {'PASS' if ok else 'FAIL'} | "
        f"{matched}/{report['entries']} MATCH | counts={counts} | {report['manifest']}"
    )
    for problem in report["problems"][:20]:
        print(f"  {problem['status']:11s} {problem['path']}")
    return 0 if ok else 1


# ------------------------------------------------------------------ reproduce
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


def reproduce(
    root: str | Path,
    out: str | Path | None = None,
    *,
    from_circuits: bool = False,
    sample: int = 8,
    seed: int = 0,
) -> int:
    """Reproduce E107 artefacts (byte-level), optionally with raw-QASM search replay."""

    base = Path(root).expanduser().resolve()
    src_dir = base / E107_DIR
    input_csv = src_dir / "window_effect.csv"
    manifest_path = src_dir / "MANIFEST.json"
    receipt_path = src_dir / "receipt.json"
    if not input_csv.is_file() or not manifest_path.is_file():
        print(f"qreach reproduce: missing input under {src_dir}")
        return 1

    header, results = _load_window_rows(input_csv)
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

    out_dir = (
        Path(out).expanduser().resolve()
        if out is not None
        else Path(tempfile.mkdtemp(prefix="qreach-reproduce-"))
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in produced.items():
        (out_dir / name).write_bytes(payload)

    expected = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", {})
    actual = {name: _sha256(produced[name]) for name in REPRO_FILES}

    matches: dict[str, bool] = {}
    for name in REPRO_FILES:
        want = expected.get(name, "")
        got = actual.get(name, "")
        matches[name] = bool(want) and want == got
        print(f"{name:<20} {'MATCH' if matches[name] else 'MISMATCH'}")

    receipt_ok = True
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        summary = json.loads(produced["summary.json"].decode("utf-8"))
        for field in ("effect", "by_horizon", "subgroups"):
            same = receipt.get(field) == summary.get(field)
            receipt_ok = receipt_ok and same

    repro_manifest: dict[str, Any] = {
        "experiment_id": _E107_EXPERIMENT_ID,
        "reproduction_level": (
            "hash-level (re-aggregation from window_effect.csv), search_rerun=false: "
            "the horizon search itself is not re-run"
        ),
        "search_rerun": False,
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

    search_ok = True
    if from_circuits:
        from src.window_search import replay_window_rows, select_replay_rows

        eligible = [
            r for r in results
            if r["exact"] == 1 and r["measured_saving"] != ""
        ]
        chosen = select_replay_rows(eligible, max(1, sample), seed)
        records = replay_window_rows(base, chosen)
        all_row_match = bool(records) and all(r["all_match"] for r in records)
        search_ok = all_row_match and len(records) == min(max(1, sample), len(eligible))
        replay_payload = {
            "experiment_id": _E107_EXPERIMENT_ID,
            "mode": "raw-QASM horizon-search and closure-predictor replay",
            "sample_requested": sample,
            "sample_actual": len(records),
            "seed": seed,
            "all_match": all_row_match,
            "scope_note": (
                "Replays the exact search on sampled QASM windows and recomputes closure "
                "predictions. Both use the same engine action semantics and rule library, "
                "and inherit the syntactic commutation predicate and panel scope."
            ),
            "records": records,
        }
        (out_dir / "search_replay.json").write_bytes(
            (json.dumps(replay_payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
        )
        for rec in records:
            if rec["loaded"]:
                print(
                    f"[replay] {rec['panel']}:{rec['circuit']} "
                    f"w={rec['window_width']}@{rec['window_start']} h={rec['horizon']} "
                    f"search={rec['measured_saving_replayed']}(exp {rec['measured_saving_expected']}) "
                    f"closure={rec['closure_pred_replayed']}(exp {rec['closure_pred_expected']}) "
                    f"{'OK' if rec['all_match'] else 'FAIL'}"
                )
            else:
                print(f"[replay] LOAD FAIL {rec['panel']}:{rec['circuit']} {rec['load_error']}")
        print(f"qreach reproduce --from-circuits: search replay {'PASS' if search_ok else 'FAIL'}")
        repro_manifest["search_rerun"] = True
        repro_manifest["reproduction_level"] = (
            "hash-level aggregation + sampled raw-QASM horizon-search replay"
        )
        repro_manifest["search_replay"] = {
            "rows_checked": len(records),
            "all_match": all_row_match,
            "report": "search_replay.json",
        }
        repro_manifest["all_match"] = bool(repro_manifest["all_match"] and search_ok)

    (out_dir / "repro_manifest.json").write_bytes(
        (json.dumps(repro_manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    ok = all(matches.values()) and receipt_ok and search_ok
    print(f"qreach reproduce: {'PASS' if ok else 'FAIL'} -> {out_dir}")
    return 0 if ok else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qreach", description=__doc__.splitlines()[0])
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify_parser = subparsers.add_parser(
        "verify", help="hash-check every dataset and pinned file in release/release_manifest.json"
    )
    verify_parser.add_argument(
        "--root", default=".", help="repository root containing data/ and release/ (default: .)"
    )
    verify_parser.add_argument(
        "--allow-crlf", action="store_true", help="treat pure line-ending drift as non-fatal"
    )
    verify_parser.add_argument(
        "--timeout", type=int, default=DEFAULT_TIMEOUT, help=argparse.SUPPRESS
    )

    reproduce_parser = subparsers.add_parser(
        "reproduce",
        help="re-aggregate E107 effect-size outputs and optionally replay search from raw QASM",
    )
    reproduce_parser.add_argument(
        "--root", default=".", help="repository root containing data/effect_size (default: .)"
    )
    reproduce_parser.add_argument(
        "--out",
        default=None,
        help="output directory (default: a fresh temporary directory)",
    )
    reproduce_parser.add_argument(
        "--from-circuits",
        action="store_true",
        help="also re-run horizon search and closure prediction from raw QASM benchmark files",
    )
    reproduce_parser.add_argument(
        "--sample", type=int, default=8, help="number of exact rows to replay with --from-circuits"
    )
    reproduce_parser.add_argument(
        "--seed", type=int, default=0, help="deterministic sampling seed (default: 0)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "verify":
        return verify(args.root, args.timeout, allow_crlf=args.allow_crlf)
    if args.command == "reproduce":
        return reproduce(
            args.root,
            args.out,
            from_circuits=args.from_circuits,
            sample=args.sample,
            seed=args.seed,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
