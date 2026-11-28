"""Workspace hygiene audit: separates regenerable junk from frozen evidence.

The repository is 1.2 GB of *evidence*, so "cleanup" cannot mean deleting data.
This audit therefore only calls something **junk** when it is regenerable and
provably outside the evidence chain:

* build/test caches (``__pycache__``, ``.pytest_cache``, ``.mypy_cache``, ...)
* ``*.egg-info``, ``*.pyc`` / ``*.pyo``
* editor/OS scratch files (``*.tmp``, ``*.bak``, ``*.orig``)
* throwaway virtualenvs created under ``.workbuddy/`` (``venv*``)
* quarantine directories older than the retention window

Everything else is **report-only**: unbound data files, zero-reference scripts
and duplicated content are listed with sizes so a human can decide, but they are
never deleted automatically.  Paths under ``data/``, ``release/`` and
``docs/manuscript/`` are refused by ``--prune`` even if they look like junk.

Usage::

    python scripts/audit_workspace_hygiene.py              # human report
    python scripts/audit_workspace_hygiene.py --json        # machine report
    python scripts/audit_workspace_hygiene.py --check       # exit 1 if junk exists
    python scripts/audit_workspace_hygiene.py --prune       # delete junk only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
PROTECTED_PREFIXES = ("data/", "release/", "docs/manuscript/")
SKIP_DIRS = {".git", ".venv", ".hg", ".svn"}
CACHE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".ipynb_checkpoints"}
JUNK_SUFFIXES = {".pyc", ".pyo", ".tmp", ".bak", ".orig", ".rej"}
QUARANTINE_RETENTION_DAYS = 30
# A repo under active work always has fresh ``__pycache__``; only stale caches
# indicate accumulation.  ``--prune`` ignores this and removes them regardless.
CHECK_MIN_AGE_DAYS = 7
UNBOUND_DATA_REPORT_BYTES = 1_000_000
DUP_REPORT_BYTES = 1_000_000


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _is_protected(rel: str) -> bool:
    return rel.startswith(PROTECTED_PREFIXES)


def _walk(root: Path) -> Iterable[tuple[Path, list[str], list[str]]]:
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        yield Path(current), dirs, files


def find_junk(root: Path = ROOT, *, min_age_days: float = 0.0) -> list[dict[str, Any]]:
    """Return regenerable, non-evidence paths (safe to delete).

    ``min_age_days`` filters by modification time so a routine ``--check`` does not
    fail on the ``__pycache__`` that the same session just created.
    """

    findings: list[dict[str, Any]] = []
    now = time.time()
    for current, dirs, files in _walk(root):
        rel_dir = _rel(current, root)
        for name in list(dirs):
            child = current / name
            rel = _rel(child, root)
            if _is_protected(rel):
                continue
            if name in CACHE_DIR_NAMES or name.endswith(".egg-info"):
                age_days = (now - child.stat().st_mtime) / 86400
                if age_days >= min_age_days:
                    findings.append(
                        {"kind": "cache_dir", "path": rel, "bytes": _dir_bytes(child),
                         "age_days": round(age_days, 1)}
                    )
            elif rel.startswith(".workbuddy/") and name.startswith("venv"):
                findings.append({"kind": "throwaway_venv", "path": rel, "bytes": _dir_bytes(child)})
            elif rel.startswith(".workbuddy/quarantine/"):
                age_days = (now - child.stat().st_mtime) / 86400 if child.exists() else 0
                if age_days > QUARANTINE_RETENTION_DAYS:
                    findings.append(
                        {
                            "kind": "expired_quarantine",
                            "path": rel,
                            "bytes": _dir_bytes(child),
                            "age_days": round(age_days, 1),
                        }
                    )
        for name in files:
            path = current / name
            rel = _rel(path, root)
            if _is_protected(rel):
                continue
            if path.suffix in JUNK_SUFFIXES:
                age_days = (now - path.stat().st_mtime) / 86400
                if age_days >= min_age_days:
                    findings.append(
                        {"kind": "scratch_file", "path": rel, "bytes": path.stat().st_size,
                         "age_days": round(age_days, 1)}
                    )
    return sorted(findings, key=lambda item: item["bytes"], reverse=True)


def _dir_bytes(path: Path) -> int:
    total = 0
    for current, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            try:
                total += (Path(current) / name).stat().st_size
            except OSError:
                pass
    return total


def load_bound_paths(root: Path = ROOT) -> set[str]:
    """Paths pinned by the current release manifests (empty set if unavailable)."""

    bound: set[str] = set()
    release = root / "release" / "release_manifest_2026-11-28.json"
    prepaper = root / "release" / "prepaper_release_manifest_2026-11-28.json"
    if release.is_file():
        bound |= {entry["file"] for entry in json.loads(release.read_text(encoding="utf-8"))["datasets"]}
    if prepaper.is_file():
        payload = json.loads(prepaper.read_text(encoding="utf-8"))
        for key in ("source_files", "evidence", "project_evidence"):
            bound |= {entry["file"] for entry in payload.get(key, [])}
    return bound


def missing_manifest_artifacts(root: Path = ROOT) -> list[dict[str, Any]]:
    """Evidence packages whose checked-in MANIFEST.json promises an absent file.

    Report-only: the file may be a deliberately local-only artefact (GitHub's
    100 MB limit), but the gap must be visible rather than silently assumed.
    """

    gaps: list[dict[str, Any]] = []
    for manifest_path in sorted((root / "docs" / "review" / "science_boost").glob("*/MANIFEST.json")):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        artifacts = payload.get("artifacts")
        if not isinstance(artifacts, dict):
            continue
        for name in artifacts:
            target = manifest_path.parent / name
            if not target.exists():
                gaps.append(
                    {
                        "manifest": _rel(manifest_path, root),
                        "missing": _rel(target, root) if target.exists() else str(
                            (manifest_path.parent / name).relative_to(root).as_posix()
                        ),
                    }
                )
    return gaps


def report(root: Path = ROOT) -> dict[str, Any]:
    junk = find_junk(root)
    bound = load_bound_paths(root)

    unbound_large: list[dict[str, Any]] = []
    for version in sorted((root / "data").glob("v*")):
        if not version.is_dir():
            continue
        for current, dirs, files in os.walk(version):
            for name in files:
                path = Path(current) / name
                rel = _rel(path, root)
                if rel in bound:
                    continue
                size = path.stat().st_size
                if size >= UNBOUND_DATA_REPORT_BYTES:
                    unbound_large.append({"path": rel, "bytes": size})

    duplicates: list[dict[str, Any]] = []
    seen: dict[str, list[str]] = {}
    for current, dirs, files in _walk(root):
        rel_dir = _rel(current, root)
        if rel_dir.startswith(("data/", ".workbuddy/")):
            continue
        for name in files:
            path = Path(current) / name
            size = path.stat().st_size
            if size < DUP_REPORT_BYTES:
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            seen.setdefault(digest, []).append(_rel(path, root))
    for digest, paths in seen.items():
        if len(paths) > 1:
            duplicates.append({"sha256": digest, "paths": paths})

    return {
        "root": str(root),
        "junk": junk,
        "junk_bytes": sum(item["bytes"] for item in junk),
        "unbound_data_over_1mb": sorted(unbound_large, key=lambda item: item["bytes"], reverse=True),
        "duplicate_files_over_1mb": duplicates,
        "missing_manifest_artifacts": missing_manifest_artifacts(root),
        "bound_paths": len(bound),
        "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def prune(root: Path = ROOT) -> list[str]:
    """Delete junk findings; refuse anything under a protected prefix."""

    removed: list[str] = []
    for item in find_junk(root):
        rel = item["path"]
        if _is_protected(rel):
            continue
        target = root / rel
        if not target.exists():
            continue
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        removed.append(rel)
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--check", action="store_true", help="exit 1 when junk is present")
    parser.add_argument("--prune", action="store_true", help="delete junk (never evidence)")
    args = parser.parse_args()

    if args.prune:
        removed = prune()
        print(json.dumps({"removed": removed, "count": len(removed)}, indent=2))
        return 0

    payload = report()
    if args.check:
        # A routine check ignores caches younger than the working window.
        payload["junk"] = find_junk(min_age_days=CHECK_MIN_AGE_DAYS)
        payload["junk_bytes"] = sum(item["bytes"] for item in payload["junk"])
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"workspace: {payload['root']}")
        print(f"bound evidence paths: {payload['bound_paths']:,}")
        print(f"junk: {len(payload['junk'])} paths / {payload['junk_bytes'] / 1e6:.1f} MB")
        for item in payload["junk"][:20]:
            print(f"  {item['bytes'] / 1e6:8.2f} MB  {item['kind']:18s} {item['path']}")
        print(f"unbound data files >= 1 MB (report only): {len(payload['unbound_data_over_1mb'])}")
        for item in payload["unbound_data_over_1mb"][:10]:
            print(f"  {item['bytes'] / 1e6:8.2f} MB  {item['path']}")
        print(f"duplicate files >= 1 MB (report only): {len(payload['duplicate_files_over_1mb'])}")
        gaps = payload["missing_manifest_artifacts"]
        print(f"evidence manifests with missing artefacts (report only): {len(gaps)}")
        for gap in gaps[:10]:
            print(f"  {gap['manifest']} -> {gap['missing']}")

    if args.check and payload["junk"]:
        print("HYGIENE FAIL: regenerable junk is present; run --prune or delete it.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
