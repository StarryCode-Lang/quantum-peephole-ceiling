"""High-level Python API for the native Rust rewrite search engine.

Methods (``method``): ``"bfs"`` (exact frontier BFS, default horizon 4),
``"ida"`` (exact-depth IDA* with admissible cost-drop bound, default horizon 8),
``"beam"`` (layered beam search, default horizon 20) and ``"sa"`` (simulated
annealing with plateau restarts; a few aliases such as ``"exact_bfs"`` and
``"simulated_annealing"`` are also accepted in ``METHOD_CODES``).

``commutation_mode`` selects the Rust adjacent-exchange action family:
``"syntactic"`` (default, baseline ``structural_exchange_v1`` rules), ``"none"``
(no exchange rules) or ``"syntactic_cx"`` (syntactic plus CNOT shared-control /
shared-target exchanges). Note that the Python-only ``"semantic_exact"`` and
``"semantic_phase"`` modes of ``certified_landscape`` are **not** native modes.

For many searches on the same rule set, create one :class:`EngineSession` and call
``session.search(...)`` repeatedly to amortize rule compilation and FFI setup.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from src.optimisation.certified_landscape import LandscapeState, StateGate

from ._native import NativeLib, get_native
from .encoding import GateEncoder, GateLike, normalize_gates
from .rules import PatternRule, build_config_blob, coerce_rules

METHOD_CODES = {
    "bfs": 0,
    "exact_bfs": 0,
    "ida": 1,
    "idastar": 1,
    "ida_star": 1,
    "beam": 2,
    "beam_search": 2,
    "sa": 3,
    "annealing": 3,
    "simulated_annealing": 3,
}

STATUS_NAMES = {
    1: "EXACT_ESCAPE",
    2: "EXACT_BEST_AT_BUDGET",
    3: "NO_ESCAPE_WITHIN_EXACT_FRONTIER",
    4: "BEAM_COMPLETE",
    5: "BEAM_BEST_AT_BUDGET",
    6: "SA_COMPLETE",
    7: "SA_BEST_AT_BUDGET",
}

BUILTIN_TAG_NAMES = {
    0x80000001: "pair_v1.self_inverse",
    0x80000002: "pair_v1.t_tdg",
    0x80000003: "pair_v1.s_sdg",
    0x80000004: "pair_v1.rotation_merge",
    0x80000005: "pair_v1.rotation_zero",
    0x80010000: "structural_exchange_v1.exchange",
}


@dataclass
class SearchResult:
    best_gates: tuple[StateGate, ...]
    initial_cost: int
    best_cost: int
    cost_metric: str
    expanded: int
    generated: int
    pruned: int
    status: str
    horizon_steps: int
    wall_time_s: float
    path: tuple[dict[str, Any], ...]
    states_seen: int = 0
    num_qubits: int = 0
    path_states: tuple[LandscapeState, ...] = ()
    method: str = "bfs"
    resource_reason: str = ""
    exactness: str = ""
    extra: int = 0
    end_to_end_wall_s: float = 0.0

    @property
    def improved(self) -> bool:
        return self.best_cost < self.initial_cost

    @property
    def gate_savings(self) -> int:
        """Gate-count savings (only equal to cost_savings under unit weights).

        Returns a meaningful non-negative/zero integer for unit weights; under custom
        or '2q' weights use ``cost_savings`` and ``gate_count_savings`` explicitly.
        """
        return self.initial_cost - len(self.best_gates)

    @property
    def gate_count_savings(self) -> int:
        """Difference in raw gate count relative to the initial gate list length."""
        return self._initial_gate_count - len(self.best_gates)  # type: ignore[attr-defined]

    @property
    def cost_savings(self) -> int:
        return self.initial_cost - self.best_cost

    @property
    def truncated(self) -> bool:
        return self.exactness == "TRUNCATED" or self.status in (
            "EXACT_BEST_AT_BUDGET",
            "BEAM_BEST_AT_BUDGET",
            "SA_BEST_AT_BUDGET",
        )

    @property
    def landscape_state(self) -> LandscapeState:
        return LandscapeState(self.num_qubits, self.best_gates)

    def to_dict(self, include_gates: bool = True) -> dict[str, Any]:
        d: dict[str, Any] = {
            "initial_cost": self.initial_cost,
            "best_cost": self.best_cost,
            "cost_metric": self.cost_metric,
            "expanded": self.expanded,
            "generated": self.generated,
            "pruned": self.pruned,
            "states_seen": self.states_seen,
            "status": self.status,
            "horizon_steps": self.horizon_steps,
            "wall_time_s": self.wall_time_s,
            "end_to_end_wall_s": self.end_to_end_wall_s,
            "method": self.method,
            "num_qubits": self.num_qubits,
            "resource_reason": self.resource_reason,
            "exactness": self.exactness,
            "extra": self.extra,
            "improved": self.improved,
            "gate_savings": self.gate_savings,
            "path": list(self.path),
        }
        if include_gates:
            d["best_gates"] = [
                {"name": g.name, "qubits": list(g.qubits), "angle": g.angle}
                for g in self.best_gates
            ]
        return d


class EngineSession:
    """Compiled rule set + persistent Rust engine handle, reusable across many windows.

    ``weights`` may be ``None``/``"gate_count"`` (unit cost per gate, default),
    ``"2q"`` (aliases ``"two_qubit"``, ``"two_qubit_10"``, ``"cx10"``: cx/cz/swap/ecr
    cost 10, others 1), a ``{gate_name: weight}`` mapping, or a sequence of weights
    ordered by gate-type ID.

    Thread-safety: calls on one session are serialized with an internal lock because
    the Rust engine shares a lossless angle intern table across calls.
    """

    def __init__(
        self,
        rules: Any = None,
        *,
        rule_scope: str = "full",
        rule_library_path: Any = None,
        include_pair: bool = True,
        commutation_mode: str = "syntactic",
        weights: Mapping[str, int] | Sequence[int] | str | None = None,
        extra_gate_names: Sequence[str] = (),
        native: NativeLib | None = None,
    ) -> None:
        self.rules: list[PatternRule] = coerce_rules(
            rules, rule_scope=rule_scope, rule_library_path=rule_library_path
        )
        self.rule_ids: tuple[str, ...] = tuple(r.rule_id for r in self.rules)
        self.include_pair = bool(include_pair)
        self.commutation_mode = commutation_mode

        rule_gate_names = [op.name for r in self.rules for op in (r.lhs + r.rhs)]
        self.encoder = GateEncoder(list(extra_gate_names) + rule_gate_names)

        self.cost_metric = "gate_count"
        if weights is None or weights == "gate_count":
            w = [1] * len(self.encoder.names)
        elif isinstance(weights, str) and weights in (
            "2q",
            "two_qubit",
            "two_qubit_10",
            "cx10",
        ):
            w = [
                10 if n in ("cx", "cz", "swap", "ecr") else 1
                for n in self.encoder.names
            ]
            self.cost_metric = f"weighted:{weights}"
        elif isinstance(weights, Mapping):
            w = [int(weights.get(n, 1)) for n in self.encoder.names]
            self.cost_metric = "weighted_by_gate_type"
        elif isinstance(weights, Sequence):
            w = [int(x) for x in weights] + [1] * max(
                0, len(self.encoder.names) - len(weights)
            )
            w = w[: len(self.encoder.names)]
            self.cost_metric = "weighted_by_gate_type"
        else:
            raise ValueError(f"unsupported_weights:{weights!r}")

        self.weights_tuple = tuple(w)
        self._native = native or get_native()
        self._lock = threading.Lock()
        self._closed = False

        blob = build_config_blob(
            self.rules,
            self.encoder,
            weights=self.weights_tuple,
            include_pair=self.include_pair,
            commutation_mode=self.commutation_mode,
        )
        self._handle = self._native.create_engine(blob)

    def __enter__(self) -> "EngineSession":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def close(self) -> None:
        if not getattr(self, "_closed", True):
            self._closed = True
            h = getattr(self, "_handle", 0)
            self._handle = 0
            if h:
                self._native.free_engine(h)

    def search(
        self,
        gates: Sequence[GateLike],
        *,
        num_qubits: int | None = None,
        method: str = "bfs",
        horizon: int | None = None,
        max_expansions: int | None = None,
        time_budget_s: float | None = None,
        beam_width: int = 32,
        stop_on_escape: bool = False,
        max_gates: int | None = None,
        seed: int = 0,
        temperature: float = 1.0,
        cooling: float = 0.9995,
        restart_steps: int = 4000,
        include_path: bool = True,
    ) -> SearchResult:
        t_outer = time.perf_counter()
        if self._closed or not self._handle:
            raise RuntimeError("engine_session_closed")
        mkey = method.lower()
        if mkey not in METHOD_CODES:
            raise ValueError(f"unknown_method:{method} (expected bfs|beam|ida|sa)")
        mcode = METHOD_CODES[mkey]
        method_name = {0: "bfs", 1: "ida", 2: "beam", 3: "sa"}[mcode]

        sg = normalize_gates(gates)
        inferred_nq = max((q for g in sg for q in g.qubits), default=-1) + 1
        nq = int(num_qubits) if num_qubits is not None else inferred_nq
        if nq < 1:
            nq = 1
        if nq > 254:
            raise ValueError(f"num_qubits_exceeds_encoding_capacity:{nq}")
        for g in sg:
            if g.name not in self.encoder.name_to_id:
                raise ValueError(
                    f"gate_name_not_registered_in_session:{g.name}; pass extra_gate_names"
                )
            if any(q < 0 or q >= nq for q in g.qubits):
                raise ValueError(
                    f"gate_qubit_out_of_range:{g.qubits} for num_qubits={nq}"
                )

        sg_init_count = len(sg)
        # Method-specific defaults (documented in README).
        if horizon is None:
            horizon = 4 if method_name == "bfs" else (8 if method_name == "ida" else 20)
        horizon = max(0, int(horizon))
        if max_expansions is None:
            if time_budget_s is not None and method_name in ("beam", "sa"):
                max_expansions = 0  # governed by time budget
            elif time_budget_s is not None and method_name == "bfs":
                max_expansions = 1_000_000
            else:
                max_expansions = 100_000 if method_name == "beam" else 200_000
        max_exp = max(0, int(max_expansions))
        time_ms = 0.0 if time_budget_s is None else float(time_budget_s) * 1000.0
        mg = 0 if max_gates is None else int(max_gates)

        input_arr = self.encoder.pack_external_array(sg)
        with self._lock:
            t0 = time.perf_counter()
            words = self._native.search(
                self._handle,
                input_arr,
                len(sg),
                nq,
                mcode,
                horizon,
                max_exp,
                time_ms,
                max(1, int(beam_width)),
                bool(stop_on_escape),
                mg,
                int(seed),
                float(temperature),
                float(cooling),
                int(restart_steps),
            )
            wall = time.perf_counter() - t0

        status_code = int(words[0])
        flags = int(words[1])
        initial_cost = (
            int(words[2]) if words[2] < (1 << 63) else int(words[2]) - (1 << 64)
        )
        best_cost = int(words[3]) if words[3] < (1 << 63) else int(words[3]) - (1 << 64)
        expanded = int(words[4])
        generated = int(words[5])
        pruned = int(words[6])
        states_seen = int(words[7])
        best_depth = int(words[8])
        best_len = int(words[9])
        extra = int(words[10])
        reason_code = int(words[11])

        cursor = 16
        best_gates = self.encoder.decode_external(words[cursor : cursor + 2 * best_len])
        cursor += 2 * best_len

        raw_path: list[tuple[int, int]] = []
        for _ in range(best_depth):
            raw_path.append((int(words[cursor]), int(words[cursor + 1])))
            cursor += 2

        path_states_list: list[LandscapeState] = []
        for _ in range(best_depth):
            slen = int(words[cursor])
            cursor += 1
            if include_path:
                gs = self.encoder.decode_external(words[cursor : cursor + 2 * slen])
                path_states_list.append(LandscapeState(nq, gs))
            cursor += 2 * slen

        path_dicts: list[dict[str, Any]] = []
        for tag, loc in raw_path:
            if tag in BUILTIN_TAG_NAMES:
                rid = BUILTIN_TAG_NAMES[tag]
                kind = "auxiliary"
            elif tag < len(self.rule_ids):
                rid = self.rule_ids[tag]
                kind = "pattern"
            else:
                rid = f"unknown_tag_{tag:#x}"
                kind = "unknown"
            path_dicts.append(
                {"rule_id": rid, "rule_tag": tag, "location": loc, "kind": kind}
            )

        status = STATUS_NAMES.get(status_code, f"UNKNOWN_STATUS_{status_code}")
        reason_map = {0: "", 1: "state_budget_or_arena_cap", 2: "time_budget"}
        reason = reason_map.get(reason_code, "")
        if flags & (1 << 2):
            reason = reason + "+max_gates" if reason else "max_gates"

        if method_name == "bfs":
            if flags & (1 << 4):
                exactness = (
                    "EXACT_SHORTEST_ESCAPE"
                    if (status == "EXACT_ESCAPE")
                    else "TRUNCATED"
                )
            elif flags & (1 << 3):
                exactness = "EXACT_FINITE_HORIZON"
            else:
                exactness = "TRUNCATED"
        elif method_name == "ida":
            exactness = (
                "EXACT_MIN_ESCAPE_DEPTH"
                if status == "EXACT_ESCAPE"
                else (
                    "EXACT_FINITE_HORIZON"
                    if flags & (1 << 3) and not reason
                    else "TRUNCATED"
                )
            )
            if status == "EXACT_ESCAPE":
                reason = ""
        else:
            exactness = "HEURISTIC"

        res = SearchResult(
            best_gates=best_gates,
            initial_cost=initial_cost,
            best_cost=best_cost,
            cost_metric=self.cost_metric,
            expanded=expanded,
            generated=generated,
            pruned=pruned,
            status=status,
            horizon_steps=best_depth,
            wall_time_s=wall,
            path=tuple(path_dicts),
            states_seen=states_seen,
            num_qubits=nq,
            path_states=tuple(path_states_list),
            method=method_name,
            resource_reason=reason,
            exactness=exactness,
            extra=extra,
            end_to_end_wall_s=time.perf_counter() - t_outer,
        )
        object.__setattr__(res, "_initial_gate_count", sg_init_count)
        return res


_SESSION_CACHE: dict[tuple, EngineSession] = {}


def _cached_default_session(
    rule_scope: str,
    rule_library_path: Any,
    include_pair: bool,
    commutation_mode: str,
    weights: Any,
) -> EngineSession:
    wkey = None
    if isinstance(weights, Mapping):
        wkey = tuple(sorted((str(k), int(v)) for k, v in weights.items()))
    elif isinstance(weights, (list, tuple)):
        wkey = tuple(int(v) for v in weights)
    else:
        wkey = weights
    key = (
        str(rule_scope),
        str(rule_library_path),
        bool(include_pair),
        str(commutation_mode),
        wkey,
    )
    sess = _SESSION_CACHE.get(key)
    if sess is None or sess._closed:
        if len(_SESSION_CACHE) >= 8:
            # Evict oldest session cleanly.
            old_k = next(iter(_SESSION_CACHE))
            _SESSION_CACHE.pop(old_k).close()
        sess = EngineSession(
            None,
            rule_scope=rule_scope,
            rule_library_path=rule_library_path,
            include_pair=include_pair,
            commutation_mode=commutation_mode,
            weights=weights,
        )
        _SESSION_CACHE[key] = sess
    return sess


def search_window(
    gates: Sequence[GateLike],
    rules: Any = None,
    *,
    num_qubits: int | None = None,
    method: str = "bfs",
    rule_scope: str = "full",
    rule_library_path: Any = None,
    include_pair: bool = True,
    commutation_mode: str = "syntactic",
    weights: Mapping[str, int] | Sequence[int] | str | None = None,
    session: EngineSession | None = None,
    horizon: int | None = None,
    max_expansions: int | None = None,
    time_budget_s: float | None = None,
    beam_width: int = 32,
    stop_on_escape: bool = False,
    max_gates: int | None = None,
    seed: int = 0,
    temperature: float = 1.0,
    cooling: float = 0.9995,
    restart_steps: int = 4000,
) -> SearchResult:
    """One-call convenience wrapper around :meth:`EngineSession.search`.

    Pass a prebuilt ``session`` for tight loops.  For default rule loads
    (``rules=None`` or ``"full"``/``"e44_core_v1"``) a small bounded session cache
    (FIFO eviction, at most 8 sessions) is reused so repeated calls skip rule
    compilation and config serialization.  Default cost is ``len(gates)`` (unit
    weight per gate), matching ``search_landscape``.  Budget semantics: in Rust
    ``max_expansions=0`` means unlimited expansions; ``horizon=0`` for BFS searches
    only the root state.  ``commutation_mode`` is passed through to the native
    config (``"none"``, ``"syntactic"``, ``"syntactic_cx"``).
    """
    owns_session = False
    if session is not None:
        sess = session
    elif rules is None or (isinstance(rules, str) and rules in ("full", "e44_core_v1")):
        sess = _cached_default_session(
            rules if isinstance(rules, str) else rule_scope,
            rule_library_path,
            include_pair,
            commutation_mode,
            weights,
        )
    else:
        owns_session = True
        sess = EngineSession(
            rules,
            rule_scope=rule_scope,
            rule_library_path=rule_library_path,
            include_pair=include_pair,
            commutation_mode=commutation_mode,
            weights=weights,
        )
    try:
        return sess.search(
            gates,
            num_qubits=num_qubits,
            method=method,
            horizon=horizon,
            max_expansions=max_expansions,
            time_budget_s=time_budget_s,
            beam_width=beam_width,
            stop_on_escape=stop_on_escape,
            max_gates=max_gates,
            seed=seed,
            temperature=temperature,
            cooling=cooling,
            restart_steps=restart_steps,
        )
    finally:
        if owns_session:
            sess.close()
