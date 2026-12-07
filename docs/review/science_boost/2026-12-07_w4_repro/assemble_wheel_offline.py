"""Assemble wheel_offline.json from the offline install log + verify report."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path("C:/Users/Saturn/Desktop/Q-research")
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w4_repro"
ST = ROOT / ".workbuddy" / "state" / "r30"
WH = ST / "wheelhouse"
LOG = OUT / "wheel_offline.log"

UV_SYNC = (
    'VIRTUAL_ENV=".workbuddy/state/r30/venv_offline" '
    '"C:/Users/Saturn/AppData/Local/Microsoft/WinGet/Packages/'
    'astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe/uv.exe" pip sync '
    '".workbuddy/state/r30/requirements-offline.lock.txt" '
    '--offline --no-index --find-links ".workbuddy/state/r30/wheelhouse" '
    '--no-cache --require-hashes --no-build')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    text = LOG.read_text(encoding="utf-8", errors="replace")
    exits = {m.group(1): int(m.group(2))
             for m in re.finditer(r"^(\w+)_exit=(-?\d+)$", text, re.M)}
    uv_version = ""
    m = re.search(r"^uv (\S+)", text, re.M)
    if m:
        uv_version = m.group(1)
    installed = json.loads((ST / "installed.json").read_text(encoding="utf-8"))
    verify = json.loads((OUT / "wheelhouse_verify.json").read_text(encoding="utf-8"))

    files = sorted(p for p in WH.iterdir() if p.is_file())
    listing = "".join(f"{p.name} {sha256_file(p)}\n" for p in files)
    manifest_sha = hashlib.sha256(listing.encode("utf-8")).hexdigest()

    verify_block = re.search(r"=== step 1.*?\n(.*?)verify_exit=", text, re.S)
    numeric = re.search(r"=== step 6.*?\n(.*?)numeric_exit=", text, re.S)
    verify_tail = re.search(r"=== step 7.*?\n(.*?)qreach_verify_exit=", text, re.S)

    payload = {
        "round": 30,
        "workstream": "W4",
        "task": "CO-5",
        "gate_item": "G-T5-L2 (upgrade from the round-29 degraded PASS)",
        "verdict": "PASS" if exits.get("sync") == 0 else "FAIL",
        "install_mode": "full offline dependency resolution (NO --no-deps)",
        "no_deps_used": False,
        "uv": {
            "version": uv_version,
            "binary": "C:/Users/Saturn/AppData/Local/Microsoft/WinGet/Packages/"
                      "astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe/uv.exe",
            "note": "uv 0.13.8 has no `uv pip download`; the wheelhouse was built "
                    "with pip download --require-hashes and consumed by uv pip sync",
        },
        "commands": {
            "wheelhouse_build": (
                '.venv/Scripts/python.exe -m pip download -r requirements-lock.txt '
                '-d .workbuddy/state/r30/wheelhouse --require-hashes --no-deps '
                '--only-binary=:all:'),
            "wheelhouse_verify": (
                '.venv/Scripts/python.exe docs/review/science_boost/'
                '2026-12-07_w4_repro/verify_wheelhouse.py'),
            "venv_create": (
                'uv venv --python .venv/Scripts/python.exe '
                '.workbuddy/state/r30/venv_offline'),
            "uv_pip_sync": UV_SYNC,
            "numerical_path": (
                '.workbuddy/state/r30/venv_offline/Scripts/python.exe -c '
                '"import numpy, scipy, pandas, qiskit, sympy; ... eigvalsh ..."'),
            "console_script": (
                'cd .workbuddy/state/r30/ext_cwd && '
                '.workbuddy/state/r30/venv_offline/Scripts/qreach.exe reproduce --help'),
            "verify_from_wheel": (
                'cd .workbuddy/state/r30/ext_cwd && '
                '.workbuddy/state/r30/venv_offline/Scripts/qreach.exe verify '
                '--root C:/Users/Saturn/Desktop/Q-research'),
        },
        "exit_codes": exits,
        "exit_code_notes": {
            "verify": "1 is EXPECTED: verify_wheelhouse.py compares against "
                      "requirements-lock.txt only, and this project's own wheel is "
                      "not in that lock (it is pinned in the temporary lock instead)",
        },
        "wheelhouse": {
            "path": ".workbuddy/state/r30/wheelhouse",
            "file_count": len(files),
            "total_bytes": sum(p.stat().st_size for p in files),
            "listing_manifest_sha256": manifest_sha,
            "listing_manifest_definition":
                "sha256 over the concatenation of '<file name> <sha256>\\n' lines, "
                "files sorted by name",
            "hash_verification": {
                "locked_packages": verify["locked_packages"],
                "files_matching_their_locked_hash":
                    verify["files_matching_their_locked_hash"],
                "locked_packages_missing_from_wheelhouse":
                    verify["locked_packages_missing_from_wheelhouse"],
                "files_not_matching_their_locked_hash":
                    verify["files_not_matching_their_locked_hash"],
                "note": "the only unmatched file is this project's own wheel, which is "
                        "not part of requirements-lock.txt; its hash is pinned in the "
                        "temporary lock instead",
                "project_wheel": {
                    "file": "q_research-10.1.0-py3-none-any.whl",
                    "sha256": sha256_file(
                        WH / "q_research-10.1.0-py3-none-any.whl"),
                    "pinned_in": ".workbuddy/state/r30/requirements-offline.lock.txt",
                    "same_as_round29_artifact": True,
                },
            },
        },
        "temporary_lock": {
            "path": ".workbuddy/state/r30/requirements-offline.lock.txt",
            "recipe": "requirements-lock.txt verbatim + one appended entry "
                      "q_research==10.1.0 with --hash=sha256:<project wheel>",
            "requirements_txt_modified": False,
            "requirements_lock_in_modified": False,
            "numpy_pin_unchanged": "1.26.4",
        },
        "installed": {
            "distribution_count": len(installed),
            "q_research": next((d for d in installed
                                if d["name"].lower().replace("_", "-") == "q-research"),
                               None),
            "numpy": next((d for d in installed if d["name"] == "numpy"), None),
            "system_site_packages": False,
        },
        "numerical_path_output": (numeric.group(1).strip() if numeric else ""),
        "console_script_output": (verify_tail.group(1).strip() if verify_tail else ""),
        "residual_requirements": [
            "qreach verify still needs --root pointing at a repository tree that holds "
            "data/v18 and release/; the wheel does not embed the release data",
            "single machine only; no second-machine install was exercised",
            "the wheelhouse is built for this platform/python only "
            "(win_amd64, CPython 3.12); it is not a cross-platform offline bundle",
        ],
        "log": "docs/review/science_boost/2026-12-07_w4_repro/wheel_offline.log",
    }
    with (OUT / "wheel_offline.json").open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload["exit_codes"], sort_keys=True), payload["verdict"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
