"""Topology-aware quantum circuit optimization and verified selection.

Primary pipeline: ``optimize_h_leapfrog`` (multi-view logical composition with zero-SWAP
FPO pushdown, tzap O3 and multi-view routing portfolio under a hard wall budget).
Legacy control: ``optimize_h_full_orchestra`` (pre-registered ``LegacyPortfolio_B`` baseline).
All selected candidates pass native basis, strict directed-edge and tight equivalence checks.

Public entry point: ``optimize_circuit`` (exposed via ``src.cli --methods hybrid``).
"""
from .equiv import (
    native_twoq_count,
    operator_overlap,
    verify_equivalence,
    verify_routed_equivalence,
)
from .pipelines import (
    PIPELINE_REGISTRY,
    OptResult,
    optimize_circuit,
    optimize_h_full_orchestra,
    optimize_h_leapfrog,
)
from .topologies import TopologySpec, ibm_brisbane_20q_spec, resolve_topology

__all__ = [
    "OptResult",
    "PIPELINE_REGISTRY",
    "optimize_circuit",
    "optimize_h_leapfrog",
    "optimize_h_full_orchestra",
    "TopologySpec",
    "resolve_topology",
    "ibm_brisbane_20q_spec",
    "native_twoq_count",
    "operator_overlap",
    "verify_equivalence",
    "verify_routed_equivalence",
]
