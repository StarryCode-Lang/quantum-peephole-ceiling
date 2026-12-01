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
import subprocess
import sys
import tempfile
from pathlib import Path

AUDIT_SCRIPT = Path("scripts") / "audit_frozen_bytes.py"
AUDIT_MANIFEST = Path("release") / "release_manifest_2026-11-28.json"
CHAIN_SCRIPT = Path("scripts") / "verify_release_chain_with_dispositions.py"

DEFAULT_TIMEOUT = 1800


def _run_script(script: Path, args: list[str], root: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    """Run one verifier with ``sys.executable`` and capture its output."""

    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(root),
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

    audit_script = base / AUDIT_SCRIPT
    chain_script = base / CHAIN_SCRIPT
    manifest = base / AUDIT_MANIFEST
    for required in (audit_script, chain_script, manifest):
        if not required.exists():
            print(f"qreach verify: missing required file: {required}")
            return 1

    # The chain verifier writes a report; keep it out of the tracked tree.
    with tempfile.TemporaryDirectory(prefix="qreach-verify-") as scratch:
        chain_report = Path(scratch) / "release_chain_verification.json"

        audit_proc = _run_script(
            audit_script,
            ["--manifest", str(manifest.relative_to(base))],
            base,
            timeout,
        )
        audit_ok = (
            audit_proc.returncode == 0
            and "MATCH" in audit_proc.stdout
            and '"ok": true' in audit_proc.stdout
        )

        chain_proc = _run_script(
            chain_script,
            ["--report", str(chain_report), "--summary-only"],
            base,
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
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "verify":
        try:
            return verify(args.root, args.timeout)
        except subprocess.TimeoutExpired as exc:
            print(f"qreach verify: timed out after {exc.timeout}s")
            return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
