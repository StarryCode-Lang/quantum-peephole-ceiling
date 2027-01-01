"""Pre-registered confirmation benchmark package for topology-aware quantum circuit optimization."""
from __future__ import annotations
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_PANEL = "data/panels/leapfrog_confirm_v1.json"


def resolve_run_dir(tag: str) -> str:
    """Prefer fresh runs/leapfrog_bench/<tag>; fall back to archived verification_suite/results/<tag>."""
    fresh = os.path.join(ROOT, "runs", "leapfrog_bench", tag)
    arch = os.path.join(ROOT, "verification_suite", "results", tag)
    if os.path.isdir(fresh):
        return fresh
    if os.path.isdir(arch):
        return arch
    return fresh
