"""Contract tests for the ``qreach`` console entry point.

The verifiers themselves are covered elsewhere and take ~20 s on the real tree,
so these tests never launch them: they pin the *wrapper* contract instead --
missing roots fail closed, subprocess results are classified correctly, and the
module exposes ``main`` for the ``[project.scripts]`` hook in ``pyproject.toml``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import src.cli as cli


def _completed(returncode: int, stdout: str, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["fake"], returncode=returncode, stdout=stdout, stderr=stderr)


def _fake_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    (root / "release").mkdir(parents=True)
    (root / "scripts" / "audit_frozen_bytes.py").write_text("", encoding="utf-8")
    (root / "scripts" / "verify_release_chain_with_dispositions.py").write_text("", encoding="utf-8")
    (root / "release" / "release_manifest_2026-11-28.json").write_text("{}", encoding="utf-8")
    return root


def test_module_exposes_main_for_project_scripts() -> None:
    assert callable(cli.main)
    parser = cli._build_parser()
    assert parser.prog == "qreach"


def test_verify_fails_closed_on_missing_root(tmp_path: Path) -> None:
    absent = tmp_path / "does-not-exist"
    assert not absent.exists()
    assert cli.verify(absent) == 1


def test_verify_fails_closed_on_incomplete_tree(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cli.verify(empty) == 1


def test_verify_returns_zero_when_both_verifiers_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fake_root(tmp_path)
    outputs = iter(
        [
            _completed(0, '{\n  "counts": {"MATCH": 37},\n  "ok": true\n}'),
            _completed(0, "[verify] {'MATCH': 35043}\n[verify] verdict=PASS report=x\n"),
        ]
    )
    monkeypatch.setattr(cli, "_run_script", lambda *args, **kwargs: next(outputs))
    assert cli.verify(root) == 0


def test_verify_returns_one_on_unregistered_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fake_root(tmp_path)
    outputs = iter(
        [
            _completed(0, '{"counts": {"MATCH": 37}, "ok": true}'),
            _completed(1, "[verify] FAIL DRIFT_UNREGISTERED: pyproject.toml\n[verify] verdict=FAIL\n"),
        ]
    )
    monkeypatch.setattr(cli, "_run_script", lambda *args, **kwargs: next(outputs))
    assert cli.verify(root) == 1


def test_verify_returns_one_when_audit_reports_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fake_root(tmp_path)
    outputs = iter(
        [
            _completed(1, '{"counts": {"REAL_DRIFT": 1}, "ok": false}'),
            _completed(0, "[verify] verdict=PASS\n"),
        ]
    )
    monkeypatch.setattr(cli, "_run_script", lambda *args, **kwargs: next(outputs))
    assert cli.verify(root) == 1


def test_cli_main_dispatches_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _fake_root(tmp_path)
    outputs = iter(
        [
            _completed(0, '{"counts": {"MATCH": 1}, "ok": true}'),
            _completed(0, "[verify] verdict=PASS\n"),
        ]
    )
    monkeypatch.setattr(cli, "_run_script", lambda *args, **kwargs: next(outputs))
    assert cli.main(["verify", "--root", str(root)]) == 0
