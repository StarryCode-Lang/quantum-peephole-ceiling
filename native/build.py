"""Build the pure-std Rust cdylib with rustc (no cargo, no network, no crates).

Usage:
    python native/build.py            # release build -> native/bin/qreach_engine.dll
    python native/build.py --check    # build and print path
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "native" / "src" / "lib.rs"
OUT_DIR = ROOT / "native" / "bin"


def dll_suffix() -> str:
    if sys.platform.startswith("win"):
        return ".dll"
    if sys.platform == "darwin":
        return ".dylib"
    return ".so"


def output_path() -> Path:
    return OUT_DIR / f"qreach_engine{dll_suffix()}"


def build() -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = output_path()
    cmd = [
        "rustc",
        "-O",
        "--edition=2021",
        "--crate-type=cdylib",
        "-C", "opt-level=3",
        "-C", "codegen-units=1",
        str(SRC),
        "-o", str(out),
    ]
    print("[build]", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)
    print(f"[build] wrote {out} ({out.stat().st_size} bytes)", flush=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    p = build()
    return 0 if p.is_file() else 1


if __name__ == "__main__":
    raise SystemExit(main())
