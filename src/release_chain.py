"""Release-chain verifier, shipped inside the ``qreach`` wheel (G-T5-L2).

Root-parameterised port of ``scripts/verify_release_chain_with_dispositions.py``
so a wheel-only install can verify a repository tree without its ``scripts/``
directory.  The algorithm, verdict strings, and report shape match the script;
the script is kept unchanged for direct and test use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

LISTS = ("source_files", "evidence", "project_evidence")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _paths(root: Path) -> tuple[Path, Path, Path]:
    return (
        root / "release" / "prepaper_release_manifest_2026-11-28.json",
        root / "docs" / "review" / "release_drift_register.json",
        root / "docs" / "review" / "release_chain_verification_2026-10-22.json",
    )


def load_register(register: Path) -> dict[str, dict[str, Any]]:
    if not register.exists():
        raise SystemExit(f"register_missing:{register}")
    payload = json.loads(register.read_text(encoding="utf-8"))
    entries = payload.get("entries", [])
    if not isinstance(entries, list):
        raise SystemExit("register_malformed:entries_not_a_list")
    return {str(entry["file"]): entry for entry in entries}


def check(root: Path, item: dict[str, Any], registered: dict[str, dict[str, Any]]) -> dict[str, Any]:
    relative = str(item["file"])
    path = root / relative
    record: dict[str, Any] = {
        "file": relative,
        "expected_sha256": str(item.get("sha256", "")),
        "expected_bytes": item.get("bytes"),
    }
    if not path.exists():
        record.update({"status": "MISSING", "observed_sha256": None, "observed_bytes": None})
        return record
    observed_bytes = path.stat().st_size
    observed_sha = sha256_file(path)
    record.update({"observed_sha256": observed_sha, "observed_bytes": observed_bytes})
    if observed_sha == record["expected_sha256"]:
        record["status"] = "MATCH"
        return record
    entry = registered.get(relative)
    if entry is not None and str(entry.get("observed_sha256")) == observed_sha:
        record.update({
            "status": "KNOWN_DRIFT_ACCEPTED",
            "disposition": entry.get("disposition", ""),
            "attribution_commit": entry.get("attribution_commit", ""),
            "recommended_option": entry.get("recommended_option", ""),
        })
        return record
    record["status"] = "DRIFT_UNREGISTERED"
    if entry is not None:
        record["register_note"] = "registered but observed hash differs from the register"
    return record


def run_chain(root: Path, report: Path | None = None, *, workers: int = 16,
              summary_only: bool = False) -> int:
    manifest_path, register_path, default_report = _paths(root)
    report = report or default_report

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registered = load_register(register_path)

    items: list[dict[str, Any]] = []
    for key in LISTS:
        for entry in manifest.get(key, []):
            if isinstance(entry, dict) and "file" in entry:
                items.append(entry)

    print(f"[verify] {len(items)} manifest entries, {len(registered)} registered drifts", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda item: check(root, item, registered), items))

    counts: dict[str, int] = {}
    for record in results:
        counts[record["status"]] = counts.get(record["status"], 0) + 1

    failures = [r for r in results if r["status"] in {"MISSING", "DRIFT_UNREGISTERED"}]
    accepted = any(r["status"] == "KNOWN_DRIFT_ACCEPTED" for r in results)
    verdict = "FAIL" if failures else ("PASS_WITH_ACCEPTED_DRIFT" if accepted else "PASS")
    payload = {
        "schema_version": "release-chain-verification-v1",
        "date": date.today().isoformat(),
        "manifest": str(manifest_path.relative_to(root)).replace("\\", "/"),
        "register": str(register_path.relative_to(root)).replace("\\", "/"),
        "entry_count": len(results),
        "status_counts": counts,
        "verdict": verdict,
        "failures": failures if not summary_only else failures[:20],
        "accepted_drift": [r for r in results if r["status"] == "KNOWN_DRIFT_ACCEPTED"],
        "note": (
            "PASS_WITH_ACCEPTED_DRIFT means every mismatch is registered and attributed. "
            "It does not mean the manifest is correct: the owner still has to re-pin or "
            "supersede the entry in release/, which this project's write scope excludes. "
            "The 2026-11-28 LF snapshot is expected to report MATCH for every entry."
        ),
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\r\n"
    )

    print(f"[verify] {counts}", flush=True)
    for record in failures[:20]:
        print(f"[verify] FAIL {record['status']}: {record['file']}", flush=True)
    print(f"[verify] verdict={payload['verdict']} report={report}", flush=True)
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="src.release_chain")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args(argv)
    return run_chain(args.root.resolve(), args.report, workers=args.workers,
                     summary_only=args.summary_only)


if __name__ == "__main__":
    raise SystemExit(main())
