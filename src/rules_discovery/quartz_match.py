"""Quartz rule loading/matching, beyond-Quartz analysis, BFS and local search.

Soundness & completeness contract for matching:
- Fixed-angle rules match only identical angles (mod 2*pi within 1e-8 tolerance).
- Symbolic-angle rules (`param` labels in JSON) are wildcards with repeated-label
  equality constraints, indexed by `(k, L, gate_names_and_ports)` so concrete angles
  never key-collide with the literal string labels.
- Target angles are evaluated from the JSON `parameter_binding` expressions (linear
  combinations or arithmetic expressions of LHS labels); if a target label has no
  binding, fall back to identity binding ONLY when that label is itself bound in LHS,
  otherwise REJECT the match (never silently substitute 0.0).
"""

from __future__ import annotations

import ast
import json
import math
from collections import defaultdict
from typing import Any, Sequence

from .gates import Gate, canon_angle, canonicalize_single, norm_angle

QuartzRule = dict

_ALLOWED_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
}
_ALLOWED_UNARY = {ast.USub: lambda a: -a, ast.UAdd: lambda a: +a}


def _eval_param_expr(expr: Any, binds: dict[str, float]) -> float:
    if isinstance(expr, (int, float)):
        return float(expr)
    if isinstance(expr, dict):
        total = 0.0
        for lbl, coeff in expr.items():
            key = str(lbl)
            if key not in binds:
                raise KeyError(f"unbound source label {key}")
            total += float(coeff) * binds[key]
        return total
    if isinstance(expr, str):
        tree = ast.parse(expr.strip(), mode="eval")

        def visit(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return visit(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.Name):
                if node.id == "pi":
                    return math.pi
                if node.id in binds:
                    return binds[node.id]
                raise KeyError(f"unknown parameter name {node.id}")
            if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
                return _ALLOWED_BINOPS[type(node.op)](
                    visit(node.left), visit(node.right)
                )
            if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
                return _ALLOWED_UNARY[type(node.op)](visit(node.operand))
            raise ValueError(
                f"unsupported parameter expression node {type(node).__name__}"
            )

        return float(visit(tree))
    raise ValueError(f"unsupported parameter binding spec: {expr!r}")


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
            # If dst introduces a template port absent from src, keep original (guarded in match).
            nqs = tuple(mapping.get(q, q) for q in qs)
            res.append((name, nqs, ang))
        return tuple(res)

    return conv(src), conv(dst), k


def _struct_key(src: tuple[tuple, ...]) -> tuple:
    """Exact structural key for NON-symbolic LHS (angles exact, qubits canonical)."""
    return tuple((g[0], g[1], g[2]) for g in src)


def _topo_key(src: tuple[tuple, ...]) -> tuple:
    """Angle-agnostic key for symbolic-index lookup: (name, canonical_qubits) only."""
    return tuple((g[0], g[1]) for g in src)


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
            "parameter_binding": dict(r.get("parameter_binding") or {}),
            "skey": _struct_key(cs),
            "tkey": _topo_key(cs),
            "has_sym": any(isinstance(g[2], str) for g in cs),
            "cost_delta": len(cd) - len(cs),
            "cx_delta": sum(1 for g in cd if g[0] == "cx")
            - sum(1 for g in cs if g[0] == "cx"),
        }
        full.append(entry)
    raw_by_id = {r.get("rule_id"): r for r in data["rules"] if "source" in r}
    e44 = []
    for e in full:
        orig = raw_by_id[e["rule_id"]]["source"]
        tlen = len(raw_by_id[e["rule_id"]]["target"]["operations"])
        if int(orig["num_qubits"]) <= 2 and len(orig["operations"]) <= 4 and tlen <= 6:
            e44.append(e)
    return e44, full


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
    """Indexes processed Quartz rules for contiguous matching (fixed + symbolic)."""

    def __init__(self, rules: Sequence[QuartzRule]):
        self.fixed_index: dict[tuple[int, int, tuple], list[QuartzRule]] = defaultdict(
            list
        )
        self.sym_index: dict[tuple[int, int, tuple], list[QuartzRule]] = defaultdict(
            list
        )
        self.rules_by_tkey: dict[tuple[int, int, tuple], list[QuartzRule]] = (
            defaultdict(list)
        )
        self.lengths: set[int] = set()
        for r in rules:
            k, L = r["num_qubits"], len(r["lhs"])
            if r.get("has_sym", False):
                self.sym_index[(k, L, r.get("tkey", _topo_key(r["lhs"])))].append(r)
            else:
                self.fixed_index[(k, L, r["skey"])].append(r)
            self.rules_by_tkey[(k, L, r.get("tkey", _topo_key(r["lhs"])))].append(r)
            self.lengths.add(L)
        self.lengths_sorted = sorted(self.lengths)

    def match_at(
        self,
        state: Sequence[Gate],
        i: int,
        L: int,
        rule: QuartzRule,
        can=None,
        loc_to_act=None,
    ) -> list[Gate] | None:
        if can is None:
            seg = state[i : i + L]
            if len(seg) != L:
                return None
            can, act_to_loc = _seg_canon(seg)
            loc_to_act = _inv_mapping(act_to_loc)
        binds: dict[str, float] = {}
        for (sn, sqs, sang), (cn, cqs, cang) in zip(rule["lhs"], can):
            if sn != cn or sqs != cqs:
                return None
            if isinstance(sang, str):
                if sang in binds:
                    if cang is None or abs(norm_angle(binds[sang] - cang)) > 1e-8:
                        return None
                else:
                    if cang is None:
                        return None
                    binds[sang] = cang
            elif sang is not None:
                if cang is None or abs(norm_angle(sang - cang)) > 1e-8:
                    return None
        pb = rule.get("parameter_binding") or {}
        out = []
        for name, qs, ang in rule["rhs"]:
            if any(q not in loc_to_act for q in qs):
                return None
            if isinstance(ang, str):
                try:
                    if ang in pb:
                        a = canon_angle(_eval_param_expr(pb[ang], binds))
                    elif ang in binds:
                        a = canon_angle(binds[ang])
                    else:
                        # Unbound target parameter: REJECT (never silently 0.0)
                        return None
                except Exception:
                    return None
            else:
                a = ang
            out.append((name, tuple(loc_to_act[q] for q in qs), a))
        return out

    def successors(self, state: tuple[Gate, ...]) -> list[tuple[Gate, ...]]:
        out = []
        n = len(state)
        seen_nxt: set[tuple] = set()
        for i in range(n):
            for L in self.lengths_sorted:
                if i + L > n:
                    break
                seg = state[i : i + L]
                can, act_to_loc = _seg_canon(seg)
                k = len(act_to_loc)
                tkey = _topo_key(can)
                loc_to_act = _inv_mapping(act_to_loc)
                for rule in self.fixed_index.get((k, L, _struct_key(can)), ()):
                    rhs_inst = self.match_at(
                        state, i, L, rule, can=can, loc_to_act=loc_to_act
                    )
                    if rhs_inst is not None:
                        nxt = state[:i] + tuple(rhs_inst) + state[i + L :]
                        if nxt not in seen_nxt:
                            seen_nxt.add(nxt)
                            out.append(nxt)
                for rule in self.sym_index.get((k, L, tkey), ()):
                    rhs_inst = self.match_at(
                        state, i, L, rule, can=can, loc_to_act=loc_to_act
                    )
                    if rhs_inst is not None:
                        nxt = state[:i] + tuple(rhs_inst) + state[i + L :]
                        if nxt not in seen_nxt:
                            seen_nxt.add(nxt)
                            out.append(nxt)
        return out

    def is_direct_lhs(self, lhs: Sequence[Gate]) -> bool:
        """True iff `lhs` itself matches ANY loaded Quartz rule's LHS (fixed or symbolic)."""
        seq = tuple(lhs)
        L = len(seq)
        if L == 0:
            return False
        can, act_to_loc = _seg_canon(seq)
        k = len(act_to_loc)
        tkey = _topo_key(can)
        loc_to_act = _inv_mapping(act_to_loc)
        for r in self.rules_by_tkey.get((k, L, tkey), ()):
            if self.match_at(seq, 0, L, r, can=can, loc_to_act=loc_to_act) is not None:
                return True
        return False


def bfs_reaches_sequence(
    lhs: Sequence[Gate],
    rhs: Sequence[Gate],
    matcher: QuartzMatcher,
    max_depth: int = 6,
    max_states: int = 8000,
    extra_rule_matcher: QuartzMatcher | None = None,
):
    """Bounded BFS over concrete gate sequences on fixed relative port labels."""
    start = tuple(canonicalize_single(lhs))
    mapping: dict[int, int] = {}
    for g in lhs:
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(mapping)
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
