"""Pin the tzap adapter to the API that the installed wheel actually exposes.

E53 (2026-10-22) recorded tzap as a gap: "no wheel for this interpreter; not
installed. Reported as a gap, not as a negative result."  tzap 0.8.0 now ships a
cp312 wheel, but it exposes ``tzap.qiskit.optimize`` / ``tzap.optimize_qasm`` and
has no ``tzap.framework.gauss``, so the original adapter raised on import.

These tests keep the adapter honest: it must return an equivalent circuit, must
be deterministic on the same input, and must never silently change the qubit
count.  They do not re-run the sealed panel; the sealed CSV stays untouched.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

tzap = pytest.importorskip("tzap", reason="tzap is optional at runtime")

from e48_external_falsifier import build_ghz, equivalent, metrics  # noqa: E402
from e53_bqskit_tzap_falsifier import run_tzap  # noqa: E402


def test_tzap_adapter_is_equivalent_on_ghz4():
    circuit = build_ghz(4)
    optimised = run_tzap(circuit)

    assert optimised.num_qubits == circuit.num_qubits
    assert equivalent(circuit, optimised) is True


def test_tzap_adapter_is_deterministic_and_reports_metrics():
    circuit = build_ghz(4)
    first = metrics(run_tzap(circuit))
    second = metrics(run_tzap(circuit))

    assert first == second
    assert set(first) == {"cost_fair", "cost_declared", "two_qubit"}


def test_tzap_adapter_does_not_increase_two_qubit_count_on_ghz6():
    circuit = build_ghz(6)
    before = metrics(circuit)
    after = metrics(run_tzap(circuit))

    # tzap is a CNOT minimiser: it may leave GHZ alone but must not add gates.
    assert after["two_qubit"] <= before["two_qubit"]
