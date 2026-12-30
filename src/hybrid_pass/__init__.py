"""Self-verified native search + mined-rule circuit-level peephole pass.

Kept as an ablation control: measured to underperform `tzap` O3 front end on general
routed circuits (see `runs/peephole_pass_eval/summary.json`); not the primary optimizer.
"""

from .peephole import PeepholeResult, SelfVerifiedPeepholePass

__all__ = ["SelfVerifiedPeepholePass", "PeepholeResult"]
