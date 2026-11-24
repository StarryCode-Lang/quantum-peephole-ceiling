"""Line-ending normalisation is not data drift, but any other byte change is.

Regression for D14 (2026-11-24): the release manifest was generated on a CRLF
checkout, so a clean LF checkout made 35/37 canonical files look like REAL_DRIFT.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_audit_module():
    spec = importlib.util.spec_from_file_location(
        "audit_frozen_bytes", ROOT / "scripts" / "audit_frozen_bytes.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_lf_file_matches_crlf_digest(tmp_path: Path) -> None:
    path = tmp_path / "sample.csv"
    path.write_bytes(b"a,b\n1,2\n")
    expected = hashlib.sha256(b"a,b\r\n1,2\r\n").hexdigest()

    variant, digest = _load_audit_module().eol_variant_sha256(path)

    assert variant == "lf_to_crlf"
    assert digest == expected


def test_crlf_file_matches_lf_digest(tmp_path: Path) -> None:
    path = tmp_path / "sample.csv"
    path.write_bytes(b"a,b\r\n1,2\r\n")
    expected = hashlib.sha256(b"a,b\n1,2\n").hexdigest()

    variant, digest = _load_audit_module().eol_variant_sha256(path)

    assert variant == "crlf_to_lf"
    assert digest == expected


def test_non_eol_change_still_fails(tmp_path: Path) -> None:
    path = tmp_path / "sample.csv"
    path.write_bytes(b"a,b\n1,3\n")
    expected = hashlib.sha256(b"a,b\r\n1,2\r\n").hexdigest()

    _, digest = _load_audit_module().eol_variant_sha256(path)

    assert digest != expected


def test_single_line_file_has_no_variant(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_bytes(b"no-newline")

    assert _load_audit_module().eol_variant_sha256(path) == (None, None)
