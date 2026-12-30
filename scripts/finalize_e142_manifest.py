"""Deterministic MANIFEST.json writer for E142 (excludes MANIFEST.json itself; relative paths + SHA-256)."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib


def build_manifest(out_dir: pathlib.Path) -> dict:
    files = {}
    for p in sorted(out_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out_dir).as_posix()
        if rel == "MANIFEST.json":
            continue
        if rel.startswith("tamper_") or "__pycache__" in rel:
            continue
        files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return {"files": files, "n_files": len(files)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Write deterministic MANIFEST.json (excluding itself) for an E142 output directory.")
    ap.add_argument("out", help="Path to E142 output directory")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    m = build_manifest(out)
    (out / "MANIFEST.json").write_bytes(
        json.dumps(m, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    )
    print("MANIFEST_WRITTEN", m["n_files"])


if __name__ == "__main__":
    main()
