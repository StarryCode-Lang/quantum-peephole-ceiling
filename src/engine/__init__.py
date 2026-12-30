"""Native Rust quantum-circuit rewrite search engine (ctypes + pure-std Rust cdylib).

Public API:
- ``search_window``, ``SearchResult``, ``EngineSession`` (``src.engine.search``)
- ``PatternRule``, ``PatternOp``, ``load_quartz_rules``, ``load_discovered_rules`` (``src.engine.rules``)
- ``GateEncoder``, ``to_state_gate`` (``src.engine.encoding``)
"""
from .encoding import GateEncoder, GateLike, normalize_gates, to_state_gate
from .rules import (
    PatternOp,
    PatternRule,
    load_discovered_rules,
    load_quartz_rules,
    materialize_wire_perm,
    pattern_rule_from_generic,
    pattern_rule_from_quartz,
)
from .search import EngineSession, SearchResult, search_window

__all__ = [
    "EngineSession",
    "SearchResult",
    "search_window",
    "PatternRule",
    "PatternOp",
    "load_quartz_rules",
    "load_discovered_rules",
    "pattern_rule_from_generic",
    "pattern_rule_from_quartz",
    "materialize_wire_perm",
    "GateEncoder",
    "GateLike",
    "normalize_gates",
    "to_state_gate",
]
