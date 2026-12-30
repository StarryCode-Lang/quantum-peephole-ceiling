"""Topology-aware phase polynomial / CNOT block optimizer (PhaseTopo)."""

from .polynomial import PhasePolyBlock, simulate_gates, SUPPORTED_BLOCK_GATES
from .pass_api import optimize_phase_blocks

__all__ = [
    "PhasePolyBlock",
    "simulate_gates",
    "SUPPORTED_BLOCK_GATES",
    "optimize_phase_blocks",
]
