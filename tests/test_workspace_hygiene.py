"""Tests for the workspace hygiene auditor (junk vs evidence classification).

The auditor must never treat a frozen evidence path as junk, and must never
delete anything under ``data/``, ``release/`` or ``docs/manuscript/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.audit_workspace_hygiene import find_junk, prune  # noqa: E402


def _touch(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_caches_and_scratch_files_are_junk(tmp_path):
    _touch(tmp_path / "src" / "__pycache__" / "mod.cpython-312.pyc")
    _touch(tmp_path / "tests" / ".pytest_cache" / "CACHEDIR.TAG")
    _touch(tmp_path / "notes.tmp")
    _touch(tmp_path / "old.bak")
    _touch(tmp_path / ".workbuddy" / "venv_probe" / "pyvenv.cfg")

    kinds = {item["kind"] for item in find_junk(tmp_path)}

    assert kinds == {"cache_dir", "scratch_file", "throwaway_venv"}


def test_protected_evidence_is_never_junk(tmp_path):
    _touch(tmp_path / "data" / "v99" / "run.tmp")
    _touch(tmp_path / "release" / "candidate.bak")
    _touch(tmp_path / "docs" / "manuscript" / "draft.orig")
    _touch(tmp_path / "data" / "v99" / "__pycache__" / "x.pyc")

    assert find_junk(tmp_path) == []


def test_prune_removes_junk_but_keeps_evidence(tmp_path):
    _touch(tmp_path / "src" / "__pycache__" / "mod.cpython-312.pyc")
    _touch(tmp_path / "scratch.tmp")
    _touch(tmp_path / "data" / "v99" / "frozen.csv", "a,b\n1,2\n")

    removed = prune(tmp_path)

    assert sorted(removed) == ["scratch.tmp", "src/__pycache__"]
    assert not (tmp_path / "scratch.tmp").exists()
    assert (tmp_path / "data" / "v99" / "frozen.csv").exists()
