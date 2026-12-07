"""Verify every file in the wheelhouse against the hashes in requirements-lock.txt.

Emits a JSON report (path from argv[1], default wheelhouse_verify.json) and
exits non-zero if any file has no matching hash or if a locked package is
missing from the wheelhouse.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path("C:/Users/Saturn/Desktop/Q-research")
LOCK = ROOT / "requirements-lock.txt"
WH = ROOT / ".workbuddy" / "state" / "r30" / "wheelhouse"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w4_repro"
    / "wheelhouse_verify.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_lock() -> dict[str, set[str]]:
    locked: dict[str, set[str]] = {}
    current = None
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        head = re.match(r"^([A-Za-z0-9._-]+)==([^\s\\]+)", line)
        if head:
            current = head.group(1).lower().replace("_", "-")
            locked.setdefault(current, set())
            continue
        for digest in re.findall(r"--hash=sha256:([0-9a-f]{64})", line):
            if current is not None:
                locked[current].add(digest)
    return locked


def normalise(name: str) -> str:
    return name.lower().replace("_", "-")


def main() -> int:
    locked = parse_lock()
    files = sorted(p for p in WH.iterdir() if p.is_file())
    by_name: dict[str, list[Path]] = {}
    for path in files:
        stem = path.name.split("-")[0]
        by_name.setdefault(normalise(stem), []).append(path)

    verified: list[dict[str, object]] = []
    unmatched: list[str] = []
    hash_index = {d for ds in locked.values() for d in ds}
    for path in files:
        digest = sha256_file(path)
        name = normalise(path.name.split("-")[0])
        in_lock = digest in locked.get(name, set())
        anywhere = digest in hash_index
        verified.append({
            "file": path.name,
            "sha256": digest,
            "package": name,
            "matches_locked_hash_for_package": bool(in_lock),
            "matches_some_locked_hash": bool(anywhere),
        })
        if not in_lock:
            unmatched.append(path.name)

    missing_packages = sorted(p for p in locked if p not in by_name)
    report = {
        "lock": LOCK.relative_to(ROOT).as_posix(),
        "wheelhouse": WH.relative_to(ROOT).as_posix(),
        "locked_packages": len(locked),
        "wheelhouse_files": len(files),
        "files_matching_their_locked_hash": sum(
            1 for v in verified if v["matches_locked_hash_for_package"]),
        "files_not_matching_their_locked_hash": unmatched,
        "locked_packages_missing_from_wheelhouse": missing_packages,
        "total_bytes": sum(p.stat().st_size for p in files),
        "files": verified,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"[verify] locked={len(locked)} files={len(files)} "
          f"ok={report['files_matching_their_locked_hash']} "
          f"unmatched={len(unmatched)} missing={len(missing_packages)}")
    if unmatched:
        print("[verify] unmatched:", unmatched)
    if missing_packages:
        print("[verify] missing:", missing_packages)
    return 0 if not unmatched and not missing_packages else 1


if __name__ == "__main__":
    raise SystemExit(main())
