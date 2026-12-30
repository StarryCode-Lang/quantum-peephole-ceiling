import pytest
from qiskit import QuantumCircuit
from qiskit.transpiler import PassManager
from qiskit.transpiler.exceptions import TranspilerError

from src.integrations import QResearchOptimizationPass
from src.optimisation.base import BaseOptimizer, OptimizationResult


class _SelfInverseCanceller(BaseOptimizer):
    """Minimal adjacent self-inverse canceller for exercising the Qiskit adapter."""

    def optimize(self, circuit, target=None):
        kept = []
        for inst in circuit.data:
            if (
                inst.operation.name in {"h", "x", "cx", "cz"}
                and kept
                and kept[-1].operation.name == inst.operation.name
                and kept[-1].qubits == inst.qubits
            ):
                kept.pop()
            else:
                kept.append(inst)
        out = QuantumCircuit(circuit.num_qubits)
        for inst in kept:
            out.append(inst.operation, inst.qubits)
        return OptimizationResult(
            optimized_circuit=out,
            original_size=circuit.size(),
            optimized_size=out.size(),
            fidelity=1.0,
            iterations=1,
            runtime_seconds=0.0,
            success=True,
        )


def test_qiskit_pass_manager_adapter_cancels_and_records_certificate():
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.cx(0, 1)
    manager = PassManager([QResearchOptimizationPass(_SelfInverseCanceller())])
    optimized = manager.run(circuit)
    assert optimized.size() == 0
    metadata = manager.property_set["qresearch_optimization"]
    assert metadata["certificate"]["accepted"] is True
    assert metadata["original_size"] == 4
    assert metadata["optimized_size"] == 0


class _LyingOptimizer(_SelfInverseCanceller):
    def optimize(self, circuit, target=None):
        mutant = circuit.copy()
        mutant.x(0)
        return OptimizationResult(
            optimized_circuit=mutant,
            original_size=circuit.size(),
            optimized_size=mutant.size(),
            fidelity=1.0,
            iterations=1,
            runtime_seconds=0.0,
            success=True,
        )


def test_adapter_rejects_invalid_output_even_when_optimizer_claims_success():
    circuit = QuantumCircuit(1)
    with pytest.raises(TranspilerError, match="rejected"):
        PassManager([QResearchOptimizationPass(_LyingOptimizer())]).run(circuit)
