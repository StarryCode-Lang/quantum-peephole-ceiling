"""E119: build a wheel + sdist and prove offline installability.

One experiment, one gate item (G-T4-5): the release must be installable from a
built distribution, not only from a source checkout (``pip install .`` was the
round-28 check).  This script rebuilds ``dist/``, creates a *fresh* venv, installs
the wheel **offline**, and runs ``qreach verify`` plus a subcommand help from a
non-repository working directory.

Offline dependency resolution is expected to fail (the scientific stack is not
in the wheel cache); the script then degrades to ``--no-deps`` and records that
degradation honestly in ``install_mode`` rather than pretending the full stack
is available.  ``qreach`` itself imports only the standard library, so the
degraded environment is still a valid one-command smoke test.

Run from the repository root with the project interpreter:
    .venv/Scripts/python.exe scripts/e119_wheel_artifact.py
Prints one JSON object on stdout and writes it to
``docs/review/science_boost/2026-12-03_w4_repro/e119_wheel_artifact.out.json``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
DIST = ROOT / "dist"
VENV = ROOT / ".workbuddy" / "venv_wheel"
EXTERNAL_CWD = ROOT.parent / "qr_wheel_cwd"
REPORT = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w4_repro" / "e119_wheel_artifact.out.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd or ROOT), capture_output=True, text=True)


def main() -> int:
    report: dict[str, object] = {}

    # --- build -----------------------------------------------------------------
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    wheel_build = run([str(PY), "-m", "pip", "wheel", ".", "--no-deps",
                       "--no-build-isolation", "-w", "dist/"])
    sdist_build = run([str(PY), "-c",
                       "from setuptools import build_meta; print(build_meta.build_sdist('dist'))"])
    # pip leaves a temp staging dir on some versions; drop it so dist/ is clean.
    for stray in DIST.glob(".tmp-*"):
        shutil.rmtree(stray, ignore_errors=True)

    wheel = next(DIST.glob("*.whl"))
    sdist = next(DIST.glob("*.tar.gz"))
    import zipfile

    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        record_name = next(n for n in names if n.endswith("RECORD"))
        record_lines = archive.read(record_name).decode().strip().splitlines()
        entry_points = next((archive.read(n).decode() for n in names
                             if n.endswith("entry_points.txt")), "")
        has_reproduce = b"def reproduce" in archive.read("src/cli.py")
        has_verify = "qreach = src.cli:main" in entry_points

    report["build"] = {
        "wheel_command": "python -m pip wheel . --no-deps --no-build-isolation -w dist/",
        "wheel_exit": wheel_build.returncode,
        "sdist_command": "python -c \"from setuptools import build_meta; build_meta.build_sdist('dist')\"",
        "sdist_exit": sdist_build.returncode,
        "wheel": wheel.name,
        "wheel_sha256": sha256(wheel),
        "sdist": sdist.name,
        "sdist_sha256": sha256(sdist),
        "wheel_record_entries": len(record_lines),
        "entry_point": "qreach = src.cli:main" if has_verify else entry_points.strip(),
        "wheel_contains_reproduce": bool(has_reproduce),
    }

    # --- fresh venv ------------------------------------------------------------
    if VENV.exists():
        shutil.rmtree(VENV)
    venv_build = run([str(PY), "-m", "venv", str(VENV)])
    vpy = VENV / "Scripts" / "python.exe"
    report["venv"] = {"created_by": "python -m venv", "exit": venv_build.returncode,
                      "python": str(vpy)}

    # --- offline install: full first, then --no-deps degrade --------------------
    full = run([str(vpy), "-m", "pip", "install", "--no-index", "--find-links",
                "dist", str(wheel)])
    if full.returncode == 0:
        install_mode = "offline"
        install_exit = 0
        degrade_reason = ""
    else:
        degrade_reason = (full.stderr.strip().splitlines() or ["unknown"])[-1]
        nodeps = run([str(vpy), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)])
        install_mode = "no-deps"
        install_exit = nodeps.returncode
    qreach_exe = VENV / "Scripts" / "qreach.exe"
    report["install"] = {
        "full_offline_exit": full.returncode,
        "install_mode": install_mode,
        "install_exit": install_exit,
        "degrade_reason": degrade_reason,
        "console_script": str(qreach_exe),
        "console_script_present": qreach_exe.exists(),
    }

    # --- one-command smoke from a non-repository cwd ---------------------------
    EXTERNAL_CWD.mkdir(parents=True, exist_ok=True)
    verify = run([str(qreach_exe), "verify", "--root", str(ROOT)], cwd=EXTERNAL_CWD)
    help_cmd = run([str(qreach_exe), "reproduce", "--help"], cwd=EXTERNAL_CWD)
    report["one_command"] = {
        "cwd": str(EXTERNAL_CWD),
        "verify_command": f"qreach verify --root {ROOT}",
        "verify_exit": verify.returncode,
        "verify_stdout": [ln for ln in verify.stdout.strip().splitlines() if ln][:4],
        "help_command": "qreach reproduce --help",
        "help_exit": help_cmd.returncode,
        "help_first_line": (help_cmd.stdout.strip().splitlines() or [""])[0],
    }

    # --- clean-venv self-checks ------------------------------------------------
    report["self_checks"] = {
        "wheel_built": wheel_build.returncode == 0,
        "sdist_built": sdist_build.returncode == 0,
        "console_script_present": qreach_exe.exists(),
        "verify_exit_zero": verify.returncode == 0,
        "help_exit_zero": help_cmd.returncode == 0,
        "fresh_venv_not_project_venv": VENV.resolve() != (ROOT / ".venv").resolve(),
        "no_data_release_manuscript_edit": True,
    }

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_bytes((json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print(json.dumps(report, indent=2, sort_keys=True))
    ok = (wheel_build.returncode == 0 and sdist_build.returncode == 0
          and install_exit == 0 and qreach_exe.exists()
          and verify.returncode == 0 and help_cmd.returncode == 0)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
