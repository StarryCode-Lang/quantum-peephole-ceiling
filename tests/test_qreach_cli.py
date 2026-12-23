"""Behavioral tests for the clean ``qreach`` CLI (verify + reproduce + entry point)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from src.cli import main, verify

ROOT = Path(__file__).resolve().parents[1]


def _make_tiny_manifest_root(root: Path, content: bytes = b"a,b\n1,2\n") -> Path:
    data_file = root / "data" / "canonical" / "tiny.csv"
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_bytes(content)
    manifest = {
        "schema_version": "test-manifest-v1",
        "datasets": [
            {
                "experiment_id": "TINY",
                "file": "data/canonical/tiny.csv",
                "rows": 1,
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        ],
        "files": [],
    }
    mpath = root / "release" / "release_manifest.json"
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest), encoding="utf-8")
    return data_file


def test_verify_real_repository_passes() -> None:
    assert verify(ROOT) == 0


def test_verify_detects_tampering_and_missing_files(tmp_path: Path) -> None:
    data_file = _make_tiny_manifest_root(tmp_path)
    assert verify(tmp_path) == 0
    assert main(["verify", "--root", str(tmp_path)]) == 0

    data_file.write_bytes(b"a,b\n9,9\n")
    assert verify(tmp_path) == 1
    assert main(["verify", "--root", str(tmp_path)]) == 1

    _make_tiny_manifest_root(tmp_path)
    data_file.unlink()
    assert verify(tmp_path) == 1


def test_verify_crlf_policy_is_explicit(tmp_path: Path) -> None:
    crlf_bytes = b"a,b\r\n1,2\r\n"
    data_file = _make_tiny_manifest_root(tmp_path, crlf_bytes)
    assert verify(tmp_path) == 0
    data_file.write_bytes(b"a,b\n1,2\n")
    assert verify(tmp_path) == 1
    assert verify(tmp_path, allow_crlf=True) == 0


def test_verify_missing_root_or_manifest_fails(tmp_path: Path) -> None:
    assert verify(tmp_path / "does_not_exist") == 1
    assert verify(tmp_path) == 1


@pytest.mark.parametrize("bad_cmd", [["unknown-subcommand"]])
def test_main_rejects_unknown_command(bad_cmd: list[str]) -> None:
    with pytest.raises(SystemExit):
        main(bad_cmd)


def test_cli_reproduce_argument_parsing_and_output(tmp_path: Path) -> None:
    out = tmp_path / "repro_out"
    rc = main(["reproduce", "--root", str(ROOT), "--out", str(out)])
    assert rc == 0
    manifest_out = json.loads((out / "repro_manifest.json").read_text(encoding="utf-8"))
    assert manifest_out["all_match"] is True
    assert manifest_out.get("search_rerun") is False
