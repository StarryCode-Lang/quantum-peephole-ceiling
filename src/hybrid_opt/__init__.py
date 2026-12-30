"""Topology-aware hybrid circuit optimization portfolio.

Combines logical pre-optimizers (tzap O1/O3, pytket FPO, PyZX), fixed-seed Qiskit
routing, local 2q KAK consolidation and optional BQSKit 3q block resynthesis.
Every candidate is gated on layout-contract equivalence and topology legality,
with a fixed-seed Qiskit L3 anchor protected by `_Selector`.

Public entry point: ``optimize_circuit`` (exposed via ``src.cli --methods hybrid``).
Holdout finding: the orchestra branch without BQSKit beat plain L3 and FPO on
paired wins but tied the best-of-portfolio oracle; BQSKit 3q polish is bounded
and mainly useful on small structured slices (with hard process-tree timeouts).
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
    optimize_h_bqskit_topo,
    optimize_h_full_orchestra,
    optimize_h_murm_topo_sched,
    optimize_h_pzx_fpo,
)
from .topologies import TopologySpec, ibm_brisbane_20q_spec, resolve_topology

__all__ = [
    "OptResult",
    "PIPELINE_REGISTRY",
    "optimize_circuit",
    "optimize_h_pzx_fpo",
    "optimize_h_bqskit_topo",
    "optimize_h_murm_topo_sched",
    "optimize_h_full_orchestra",
    "TopologySpec",
    "resolve_topology",
    "ibm_brisbane_20q_spec",
    "native_twoq_count",
    "operator_overlap",
    "verify_equivalence",
    "verify_routed_equivalence",
]
