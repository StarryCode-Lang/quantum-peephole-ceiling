"""Phase-polynomial / CNOT block optimizer (PhaseTopo).

Positioning: a gated specialist candidate, NOT a general-purpose default pre-pass.
On general holdout circuits it does not beat Qiskit L3 as a pre-pass (and regresses
on QAOA), but it shows a significant win on the predefined ``pauli_z_trotter``
family. Public entry point: ``optimize_phase_blocks`` (CLI ``--methods phase``).
Block replacements are checked by exact symbolic phase-polynomial equivalence.
"""

from .polynomial import PhasePolyBlock, simulate_gates, SUPPORTED_BLOCK_GATES
from .pass_api import optimize_phase_blocks

__all__ = [
    "PhasePolyBlock",
    "simulate_gates",
    "SUPPORTED_BLOCK_GATES",
    "optimize_phase_blocks",
]
