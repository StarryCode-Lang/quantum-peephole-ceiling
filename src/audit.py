"""Frozen-byte manifest audit shipped inside the ``qreach`` package.

Pure standard library so ``qreach verify`` works in a minimal installation.
By default every entry listed in the manifest must exist and match its SHA-256
byte-for-byte.  Line-ending-only differences are classified as ``CRLF_DRIFT``
and fail verification unless ``allow_crlf=True`` is explicitly requested.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

DIGEST_KEYS = ("sha256", "observed_sha256", "digest", "hash")
PATH_KEYS = ("file", "path", "relative_path")


def iter_entries(node: Any) -> Iterator[tuple[str, str]]:
    """Yield ``(path, digest)`` for every dict carrying a path and a 64-char digest."""

    if isinstance(node, dict):
        path = next((node[key] for key in PATH_KEYS if isinstance(node.get(key), str)), None)
        digest = next((node[key] for key in DIGEST_KEYS if isinstance(node.get(key), str)), None)
        if path and digest and len(digest) == 64:
            yield path, digest
            return
        for value in node.values():
            yield from iter_entries(value)
    elif isinstance(node, list):
        for value in node:
            yield from iter_entries(value)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def eol_variant_sha256(path: Path) -> tuple[str | None, str | None]:
    data = path.read_bytes()
    if b"\r\n" in data:
        return "crlf_to_lf", sha256_bytes(data.replace(b"\r\n", b"\n"))
    if b"\n" in data:
        return "lf_to_crlf", sha256_bytes(data.replace(b"\n", b"\r\n"))
    return None, None


def git_blob_sha(root: Path, relative: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "show", f"HEAD:{relative}"],
            cwd=root,
            capture_output=True,
            check=False,
        )
    except OSError:  # pragma: no cover - git absent
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    return sha256_bytes(proc.stdout)


def run_audit(
    root: Path,
    manifest: Path,
    *,
    allow_crlf: bool = False,
    allow_missing: bool = False,
    limit: int = 0,
    report: Path | None = None,
    quiet: bool = False,
) -> int:
    root = Path(root).resolve()
    manifest_path = manifest if manifest.is_absolute() else root / manifest
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))

    entries = list(dict.fromkeys(iter_entries(payload)))
    if limit:
        entries = entries[:limit]

    counts: Counter[str] = Counter()
    problems: list[dict[str, str]] = []
    for relative, expected in entries:
        path = root / relative
        if not path.is_file():
            counts["MISSING"] += 1
            problems.append({"path": relative, "status": "MISSING", "expected": expected})
            continue
        actual = sha256_file(path)
        if actual == expected:
            counts["MATCH"] += 1
            continue
        if git_blob_sha(root, relative) == expected:
            counts["CRLF_DRIFT"] += 1
            problems.append({"path": relative, "status": "CRLF_DRIFT", "expected": expected, "actual": actual})
            continue
        variant, variant_digest = eol_variant_sha256(path)
        if variant_digest == expected:
            counts["CRLF_DRIFT"] += 1
            problems.append(
                {
                    "path": relative,
                    "status": "CRLF_DRIFT",
                    "expected": expected,
                    "actual": actual,
                    "eol_variant": variant or "",
                }
            )
            continue
        counts["REAL_DRIFT"] += 1
        problems.append({"path": relative, "status": "REAL_DRIFT", "expected": expected, "actual": actual})

    ok = counts["REAL_DRIFT"] == 0
    if not allow_missing:
        ok = ok and counts["MISSING"] == 0
    if not allow_crlf:
        ok = ok and counts["CRLF_DRIFT"] == 0

    summary = {
        "manifest": (
            manifest_path.relative_to(root).as_posix()
            if manifest_path.is_relative_to(root)
            else str(manifest_path)
        ),
        "entries": len(entries),
        "counts": dict(sorted(counts.items())),
        "ok": ok,
        "problems": problems,
    }
    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not quiet:
        print(json.dumps({k: summary[k] for k in ("manifest", "entries", "counts", "ok")}, indent=2))
        for problem in problems[:20]:
            print(f"  {problem['status']:11s} {problem['path']}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="src.audit")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--manifest", type=Path, default=Path("release") / "release_manifest.json")
    parser.add_argument("--allow-crlf", action="store_true")
    parser.add_argument("--allow-missing", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    return run_audit(
        args.root.resolve(),
        args.manifest,
        allow_crlf=args.allow_crlf,
        allow_missing=args.allow_missing,
        limit=args.limit,
        report=args.report,
        quiet=args.quiet,
    )


if __name__ == "__main__":
    raise SystemExit(main())
