"""Large-scale benchmark atlas, real-device topologies, label-safe equivalence, and parallel runner.

Public submodules:
  - ``src.benchmarks.corpus``: MQTBench + QASMBench (PNNL) + local corpus builder, manifest, ``load_circuit``.
  - ``src.benchmarks.topologies``: IBM Fake* device coupling/Targets, connected induced subgraphs, ideal graphs.
  - ``src.benchmarks.equivalence``: label-aligned unitary equivalence, routed equivalence, exact
    phase-polynomial (large-N) and bit-packed reversible equivalence checkers.
  - ``src.benchmarks.runner``: Windows-spawn-safe parallel runner with timeout and resume.
  - ``src.benchmarks.stats``: cluster bootstrap (percentile/BCa), Wilcoxon, sign test, Holm, W/T/L, LOCO.
"""

from __future__ import annotations

__all__ = [
    "corpus",
    "topologies",
    "equivalence",
    "runner",
    "stats",
]
