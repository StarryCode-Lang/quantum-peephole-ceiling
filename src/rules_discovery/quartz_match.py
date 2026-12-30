"""Quartz rule loading/matching, beyond-Quartz analysis, BFS and local search."""

from __future__ import annotations

import json
import math
from collections import defaultdict, deque
from typing import Sequence

from .gates import Gate, canon_angle, canonicalize_single, make_gate, norm_angle
from .simulator import unitary_fingerprint, unitary, overlap

QuartzRule = dict


def _conv_quartz_ops(ops: list[dict]) -> list[tuple]:
    out = []
    for op in ops:
        params = op.get("params") or []
        if params:
            p = params[0]
            ang = p if isinstance(p, str) else canon_angle(float(p))
        else:
            ang = None
        out.append((op["name"], tuple(op["qubits"]), ang))
    return out


def _canonicalize_quartz_side(src: list[tuple], dst: list[tuple]):
    mapping: dict[int, int] = {}
    for g in src:
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(mapping)
    k = len(mapping)
    def conv(seq):
        res = []
        for name, qs, ang in seq:
            nqs = tuple(mapping[q] for q in qs)
            res.append((name, nqs, ang))
        return tuple(res)
    return conv(src), conv(dst), k


def _struct_key(src: tuple[tuple, ...]) -> tuple:
    return tuple((g[0], g[1], "SYM" if isinstance(g[2], str) else g[2]) for g in src)


def load_quartz(path: str = "data/rules/quartz_rule_library.json"):
    data = json.loads(open(path, encoding="utf-8").read())
    full = []
    for r in data["rules"]:
        if "source" not in r or "target" not in r:
            continue
        src = _conv_quartz_ops(r["source"]["operations"])
        dst = _conv_quartz_ops(r["target"]["operations"])
        if not src:
            continue
        cs, cd, k = _canonicalize_quartz_side(src, dst)
        entry: QuartzRule = {
            "rule_id": r.get("rule_id", ""),
            "num_qubits": k,
            "lhs": cs,
            "rhs": cd,
            "skey": _struct_key(cs),
            "cost_delta": len(cd) - len(cs),
            "cx_delta": sum(1 for g in cd if g[0] == "cx") - sum(1 for g in cs if g[0] == "cx"),
        }
        full.append(entry)
    e44 = [
        e for e in full
        if _src_orig_nq(e) <= 2
    ]
    # Use exact e44_core_v1 definition from original source metadata
    raw_by_id = {r.get("rule_id"): r for r in data["rules"] if "source" in r}
    e44 = []
    for e in full:
        orig = raw_by_id[e["rule_id"]]["source"]
        tlen = len(raw_by_id[e["rule_id"]]["target"]["operations"])
        if int(orig["num_qubits"]) <= 2 and len(orig["operations"]) <= 4 and tlen <= 6:
            e44.append(e)
    return e44, full


def _src_orig_nq(e: QuartzRule) -> int:
    return max((q for g in e["lhs"] for q in g[1]), default=-1) + 1


def _seg_canon(seg: Sequence[Gate]):
    mapping: dict[int, int] = {}
    can = []
    for name, qs, ang in seg:
        nqs = []
        for q in qs:
            if q not in mapping:
                mapping[q] = len(mapping)
            nqs.append(mapping[q])
        a = canon_angle(ang) if ang is not None else None
        can.append((name, tuple(nqs), a))
    return tuple(can), mapping  # mapping: actual q -> local port


def _inv_mapping(mapping: dict[int, int]) -> dict[int, int]:
    return {v: k for k, v in mapping.items()}


class QuartzMatcher:
    """Indexes a list of processed Quartz rules for contiguous subsequence matching."""

    def __init__(self, rules: Sequence[QuartzRule]):
        self.index: dict[tuple[int, int, tuple], list[QuartzRule]] = defaultdict(list)
        self.exact_lhs: set[tuple] = set()
        self.lengths: set[int] = set()
        for r in rules:
            k = r["num_qubits"]
            L = len(r["lhs"])
            self.index[(k, L, r["skey"])].append(r)
            self.exact_lhs.add((k, r["lhs"]))
            self.lengths.add(L)
        self.lengths_sorted = sorted(self.lengths)

    def match_at(self, state: Sequence[Gate], i: int, L: int, rule: QuartzRule, can=None, loc_to_act=None) -> list[Gate] | None:
        if can is None:
            seg = state[i:i + L]
            can, act_to_loc = _seg_canon(seg)
            loc_to_act = _inv_mapping(act_to_loc)
        binds: dict[str, float] = {}
        for (sn, sqs, sang), (cn, cqs, cang) in zip(rule["lhs"], can):
            if sn != cn or sqs != cqs:
                return None
            if isinstance(sang, str):
                if sang in binds and (cang is None or abs(norm_angle(binds[sang] - cang)) > 1e-8):
                    return None
                if cang is not None:
                    binds[sang] = cang
            elif sang is not None:
                if cang is None or abs(norm_angle(sang - cang)) > 1e-8:
                    return None
        out = []
        for name, qs, ang in rule["rhs"]:
            if isinstance(ang, str):
                a = canon_angle(binds[ang]) if ang in binds else 0.0
            else:
                a = ang
            out.append((name, tuple(loc_to_act[q] for q in qs), a))
        return out

    def successors(self, state: tuple[Gate, ...]) -> list[tuple[Gate, ...]]:
        out = []
        n = len(state)
        for i in range(n):
            for L in self.lengths_sorted:
                if i + L > n:
                    break
                seg = state[i:i + L]
                can, act_to_loc = _seg_canon(seg)
                k = len(act_to_loc)
                skey = _struct_key(can)
                cands = self.index.get((k, L, skey))
                if not cands:
                    continue
                loc_to_act = _inv_mapping(act_to_loc)
                for rule in cands:
                    rhs_inst = self.match_at(state, i, L, rule, can=can, loc_to_act=loc_to_act)
                    if rhs_inst is None:
                        continue
                    nxt = state[:i] + tuple(rhs_inst) + state[i + L:]
                    out.append(nxt)
        return out

    def is_direct_lhs(self, lhs: Sequence[Gate]) -> bool:
        can = tuple(canonicalize_single(lhs))
        k = len({q for g in can for q in g[1]})
        return (k, can) in self.exact_lhs


def bfs_reaches_sequence(
    lhs: Sequence[Gate],
    rhs: Sequence[Gate],
    matcher: QuartzMatcher,
    max_depth: int = 6,
    max_states: int = 8000,
    extra_rule_matcher: QuartzMatcher | None = None,
):
    """Bounded BFS over concrete gate sequences on fixed relative port labels.

    Goal is exact gate-sequence equality with canonicalized ``rhs`` (up to the
    global canonical port labeling shared with ``lhs``). Visited pruning uses
    exact sequence tuples, never unitary equivalence (since lhs ==rhs unitarily).
    Returns (reached, found_depth, states_explored, budget_exhausted).
    """
    start = tuple(canonicalize_single(lhs))
    # Remap rhs into the same canonical port labeling as canonicalized lhs
    mapping: dict[int, int] = {}
    for g in lhs:
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(mapping)
    # Also include ports appearing only in rhs (should not happen for our rules)
    for g in rhs:
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(mapping)
    target = tuple((g[0], tuple(mapping[q] for q in g[1]), g[2]) for g in rhs)
    if start == target:
        return True, 0, 1, False
    visited = {start}
    frontier = [start]
    explored = 1
    for depth in range(1, max_depth + 1):
        next_frontier = []
        for st in frontier:
            succs = matcher.successors(st)
            if extra_rule_matcher is not None:
                succs += extra_rule_matcher.successors(st)
            for nx in succs:
                if nx in visited:
                    continue
                if nx == target:
                    return True, depth, explored + 1, False
                visited.add(nx)
                next_frontier.append(nx)
                explored += 1
                if explored >= max_states:
                    return False, depth, explored, True
        frontier = next_frontier
        if not frontier:
            break
    return False, max_depth, explored, False


def greedy_beam_search(
    initial: Sequence[Gate],
    matchers: Sequence[QuartzMatcher],
    max_states: int = 5000,
    max_iter: int = 40,
    beam_width: int = 8,
):
    """Greedy/beam local rewrite optimizing gate count (tie-break: CX count, then length)."""
    def cost(s: tuple[Gate, ...]):
        cx = sum(1 for g in s if g[0] == "cx")
        return (len(s) + 0.05 * cx, len(s), cx)

    start = tuple(initial)
    best = start
    best_cost = cost(start)
    beam = [start]
    seen = {start}
    expanded = 0
    for _ in range(max_iter):
        candidates = list(beam)
        new_beam = []
        for st in beam:
            if expanded >= max_states:
                break
            expanded += 1
            for m in matchers:
                for nx in m.successors(st):
                    if nx in seen:
                        continue
                    seen.add(nx)
                    c = cost(nx)
                    if c < best_cost:
                        best, best_cost = nx, c
                    new_beam.append((c, nx))
        if not new_beam:
            break
        new_beam.sort(key=lambda x: x[0])
        beam = [nx for _, nx in new_beam[:beam_width]]
        if expanded >= max_states:
            break
    return list(best), expanded
