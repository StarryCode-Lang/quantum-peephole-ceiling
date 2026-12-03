"""Tests for ``qreach reproduce`` (E120): one command re-derives the E107
three-piece artefact from the read-only row input and must match byte-for-byte.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.cli import REPRO_FILES, main, reproduce

ROOT = Path(__file__).resolve().parents[1]
E107_DIR = ROOT / "data" / "v18" / "e107_effect_size_law"


def test_reproduce_matches_manifest(tmp_path: Path) -> None:
    out = tmp_path / "repro"
    exit_code = reproduce(ROOT, out)
    assert exit_code == 0

    for name in REPRO_FILES:
        assert (out / name).is_file()

    manifest = json.loads((out / "repro_manifest.json").read_text(encoding="utf-8"))
    assert manifest["all_match"] is True
    assert manifest["receipt_key_fields_match"] is True
    for name in REPRO_FILES:
        assert manifest["files"][name]["match"] is True
        assert manifest["files"][name]["expected_sha256"] == manifest["files"][name]["actual_sha256"]


def test_reproduce_inputs_are_read_only(tmp_path: Path) -> None:
    """Reproduction must not mutate the frozen inputs under data/."""

    before = {name: (E107_DIR / name).read_bytes() for name in REPRO_FILES}
    reproduce(ROOT, tmp_path / "repro")
    after = {name: (E107_DIR / name).read_bytes() for name in REPRO_FILES}
    assert before == after


def test_reproduce_missing_root_fails(tmp_path: Path) -> None:
    assert main(["reproduce", "--root", str(tmp_path / "nope"), "--out", str(tmp_path / "o")]) == 1
