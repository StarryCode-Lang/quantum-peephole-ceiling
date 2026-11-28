"""Tests for the bounded largest-width E31 PyZX semantic audit."""

import pytest
from qiskit import QuantumCircuit, qasm2

from analysis.e31_pyzx_large_semantic_audit import _bounded_proof, build_audit


def test_pyzx_proves_selected_large_cells_and_rejects_mutants(tmp_path):
    audit = build_audit(tmp_path, min_qubits=10, timeout_seconds=30.0)
    assert audit["status"] == "PASS_ALL_SELECTED_LARGE_E31_CELLS_ZX_REDUCED_TO_IDENTITY"
    assert audit["scope"]["cells"] == 9
    assert audit["scope"]["width_counts"] == {"10": 9}
    assert audit["results"]["proved_equal"] == 9
    assert audit["results"]["one_x_mutants"] == 1
    assert audit["results"]["mutants_not_proved_equal"] == 1
    assert audit["metric_dispositions"]["7.25"].startswith("PASS:")


def _bell_qasm() -> str:
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.cx(0, 1)
    return qasm2.dumps(circuit)


def test_bounded_proof_separates_startup_from_the_compute_budget():
    """D17: a tight budget must report TIMEOUT, never STARTUP_TIMEOUT.

    Windows spawn re-imports pyzx and qiskit in the child.  If that startup cost
    is charged to the proof budget, a provable cell is reported as a timeout on a
    loaded machine -- which silently flips metric 7.25 from PASS to PARTIAL.
    """

    result = _bounded_proof(_bell_qasm(), _bell_qasm(), mutate=False, timeout_seconds=0.001)

    assert result["status"] == "TIMEOUT"
    assert result["timeout_seconds"] == pytest.approx(0.001)
    assert result["startup_seconds"] > 0.0


def test_bounded_proof_proves_identical_circuits():
    result = _bounded_proof(_bell_qasm(), _bell_qasm(), mutate=False, timeout_seconds=60.0)

    assert result["status"] == "PROVED_EQUAL"
    assert result["decision"] is True
    assert "startup_seconds" in result
