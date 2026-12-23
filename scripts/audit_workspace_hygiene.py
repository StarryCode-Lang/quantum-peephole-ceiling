"""Workspace hygiene auditor: distinguishes caches/scratch files from pinned evidence.

Never treats ``data/``, ``release/``, ``docs/`` or ``.git`` contents as junk.
Also checks that files referenced by ``release/release_manifest.json`` exist on disk.

Usage:
    python scripts/audit_workspace_hygiene.py            # report junk candidates
    python scripts/audit_workspace_hygiene.py --prune    # remove only classified junk
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTECTED_TOP = frozenset({"data", "release", "docs", ".git", ".venv", "venv"})
SCRATCH_SUFFIXES = (".tmp", ".bak", ".orig", ".rej")
CACHE_DIR_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def _is_protected(path: Path, root: Path) -> bool:
    parts = path.relative_to(root).parts
    if not parts:
        return True
    top = parts[0]
    return top in PROTECTED_TOP or top == "release" or (top == "docs" and parts[:2] == ("docs", "manuscript"))


def find_junk(root: Path) -> list[dict[str, str]]:
    """Classify cache directories, scratch files, and throwaway local venvs outside protected paths."""

    root = Path(root).resolve()
    junk: list[dict[str, str]] = []
    seen_dirs: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(parent in path.parents for parent in seen_dirs):
            continue
        if _is_protected(path, root):
            continue
        if path.is_dir() and path.name in CACHE_DIR_NAMES:
            junk.append({"kind": "cache_dir", "path": path.relative_to(root).as_posix()})
            seen_dirs.append(path)
        elif path.is_dir() and (path / "pyvenv.cfg").is_file():
            junk.append({"kind": "throwaway_venv", "path": path.relative_to(root).as_posix()})
            seen_dirs.append(path)
        elif path.is_file() and path.suffix in SCRATCH_SUFFIXES:
            junk.append({"kind": "scratch_file", "path": path.relative_to(root).as_posix()})
    return junk


def load_bound_paths(root: Path, manifest: Path | None = None) -> set[str]:
    """Return repository-relative file paths pinned by ``release/release_manifest.json``."""

    root = Path(root).resolve()
    mp = manifest if manifest is not None else root / "release" / "release_manifest.json"
    if not mp.is_absolute():
        mp = root / mp
    payload = json.loads(mp.read_text(encoding="utf-8"))
    bound: set[str] = set()
    for key in ("datasets", "files", "artifacts"):
        entries = payload.get(key) or []
        if isinstance(entries, dict):
            for name in entries:
                if not str(name).startswith("data/v"):
                    bound.add(str(name).replace("\\", "/"))
            continue
        for entry in entries:
            if isinstance(entry, str) and not entry.startswith("data/v"):
                bound.add(entry.replace("\\", "/"))
            elif isinstance(entry, dict):
                value = entry.get("file") or entry.get("path")
                if value:
                    bound.add(str(value).replace("\\", "/"))
    return bound


def missing_manifest_artifacts(root: Path, manifest: Path | None = None) -> list[str]:
    """Return pinned paths that do not exist on disk under ``root``."""

    root = Path(root).resolve()
    return sorted(rel for rel in load_bound_paths(root, manifest) if not (root / rel).is_file())


def prune(root: Path) -> list[str]:
    removed: list[str] = []
    for item in find_junk(root):
        target = Path(root).resolve() / item["path"]
        if _is_protected(target, Path(root).resolve()):
            continue
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        else:
            target.unlink(missing_ok=True)
        if not target.exists():
            removed.append(item["path"])
    return sorted(removed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--prune", action="store_true", help="remove classified junk files/directories")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if not root.is_dir():
        print(f"root does not exist: {root}")
        return 2
    junk = find_junk(root)
    missing = missing_manifest_artifacts(root)
    removed = prune(root) if args.prune else []
    print(f"junk_items={len(junk)} removed={len(removed)} missing_pinned_files={len(missing)}")
    for item in missing[:20]:
        print(f"  missing: {item}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
