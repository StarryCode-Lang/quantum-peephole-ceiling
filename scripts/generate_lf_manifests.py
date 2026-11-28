"""Emit LF-pinned manifest snapshots (2026-11-28).

The 2026-08-06 manifests were generated on a CRLF checkout.  This script writes
new snapshot files whose SHA-256 values are computed from the current LF
worktree, leaving the historical manifests byte-unchanged:

    release/release_manifest_2026-11-28.json
    release/prepaper_release_manifest_2026-11-28.json

Every entry is re-hashed; missing files fail the run.  The new files carry
``repinned_utc``, ``line_ending`` and ``supersedes`` metadata so the snapshot is
self-describing.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "2026-11-28"
RELEASE_OLD = ROOT / "release" / "release_manifest.json"
RELEASE_NEW = ROOT / "release" / f"release_manifest_{SNAPSHOT_DATE}.json"
PREPAPER_OLD = ROOT / "release" / "prepaper_release_manifest.json"
PREPAPER_NEW = ROOT / "release" / f"prepaper_release_manifest_{SNAPSHOT_DATE}.json"
LISTS = ("source_files", "evidence", "project_evidence")
# Files created after the 2026-08-06 snapshot that a rebuild needs but that the
# historical manifest never listed.  They are appended, never substituted.
EXTRA_SOURCES = ("requirements-lock.in",)


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def refresh(entries: list[dict[str, Any]]) -> tuple[int, list[str]]:
    changed = 0
    missing: list[str] = []
    for entry in entries:
        relative = str(entry.get("file", ""))
        path = ROOT / relative
        if not path.is_file():
            missing.append(relative)
            continue
        digest = sha(path)
        if digest != entry.get("sha256"):
            entry["sha256"] = digest
            changed += 1
        if "bytes" in entry:
            entry["bytes"] = path.stat().st_size
    return changed, missing


def write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def ensure_sources(prepaper: dict[str, Any]) -> int:
    """Append entries for files the historical snapshot could not have listed."""

    entries = prepaper.setdefault("source_files", [])
    known = {str(entry.get("file", "")) for entry in entries}
    added = 0
    for relative in EXTRA_SOURCES:
        path = ROOT / relative
        if relative in known or not path.is_file():
            continue
        entries.append(
            {
                "file": relative,
                "sha256": sha(path),
                "bytes": path.stat().st_size,
                "note": "added in the 2026-11-28 LF snapshot (absent from the 2026-08-06 one)",
            }
        )
        added += 1
    return added


def main() -> int:
    # No wall-clock stamp: the snapshot must be byte-deterministic so that two
    # runs over an unchanged worktree produce identical manifest files.
    release = json.loads(RELEASE_OLD.read_text(encoding="utf-8"))
    prepaper = json.loads(PREPAPER_OLD.read_text(encoding="utf-8"))

    p_added = ensure_sources(prepaper)
    r_changed, r_missing = refresh(release["datasets"])
    p_changed = 0
    p_missing: list[str] = []
    for key in LISTS:
        changed, missing = refresh(prepaper.get(key, []))
        p_changed += changed
        p_missing.extend(missing)

    prepaper["counts"] = {
        "source_files": len(prepaper.get("source_files", [])),
        "evidence_files": len(prepaper.get("evidence", [])),
        "project_evidence_files": len(prepaper.get("project_evidence", [])),
    }
    release.update(
        {
            "repinned": SNAPSHOT_DATE,
            "line_ending": "lf",
            "supersedes": "release/release_manifest.json",
        }
    )
    prepaper.update(
        {
            "repinned": SNAPSHOT_DATE,
            "line_ending": "lf",
            "supersedes": "release/prepaper_release_manifest.json",
        }
    )

    print(
        json.dumps(
            {
                "release_changed": r_changed,
                "release_missing": r_missing,
                "prepaper_changed": p_changed,
                "prepaper_added": p_added,
                "prepaper_missing": p_missing,
                "snapshot": SNAPSHOT_DATE,
            },
            indent=2,
            sort_keys=True,
        )
    )
    if r_missing or p_missing:
        return 1
    write(RELEASE_NEW, release)
    write(PREPAPER_NEW, prepaper)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
