"""Every retained command-line script in scripts/ and experiments/ compiles and answers --help."""

from __future__ import annotations

import py_compile
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SCRIPTS = sorted((ROOT / "scripts").glob("*.py")) + sorted((ROOT / "experiments").glob("*.py"))


def test_scripts_and_drivers_compile() -> None:
    assert SCRIPTS, "expected retained scripts and experiment drivers"
    for script in SCRIPTS:
        py_compile.compile(str(script), doraise=True)


@pytest.mark.parametrize("script", [p for p in SCRIPTS if p.name != "__init__.py"], ids=lambda p: f"{p.parent.name}/{p.name}")
def test_script_help_exits_zero(script: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"{script.name} --help failed:\n{proc.stderr[-1000:]}"
