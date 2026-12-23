"""Regression tests for direct-dependency declaration of scanned Python sources."""

from pathlib import Path

import pytest

from scripts.audit_direct_dependencies import DEFAULT_REQUIREMENTS, audit


def test_all_detected_third_party_imports_have_direct_requirements():
    report = audit()
    assert report["status"] == "VERIFIED"
    assert report["third_party_imports"], "expected at least one third-party import in scanned sources"
    for import_name, info in report["third_party_imports"].items():
        if "optional_reason" in info:
            continue
        assert info["declared"] is True, f"undeclared dependency: {import_name}"


def test_audit_rejects_a_removed_direct_requirement(tmp_path: Path):
    lines = DEFAULT_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    path = tmp_path / "requirements.txt"
    path.write_text(
        "\n".join(line for line in lines if not line.lower().startswith("qiskit==")) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="qiskit->qiskit"):
        audit(path)
