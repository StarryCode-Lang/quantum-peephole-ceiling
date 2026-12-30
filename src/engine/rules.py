"""Rule loaders, parameter-expression compiler and binary rule serialization.

Supported rule representations
------------------------------
1. **Quartz library format** (``data/rules/quartz_rule_library.json``):
   ``{"source": {"num_qubits", "operations":[{"name","qubits","params"}], ...},
      "target": {...}, "parameter_binding": {"P0": {"P0": 1}, ...}}``.
   Source string ``params`` entries bind source parameter labels from the matched
   actual gate angles; target ``params`` entries look up ``parameter_binding``
   expressions (linear ``{src_label: coeff}`` dicts, or math strings / RPN lists).
   The library has 1488 entries: 1474 ``quartz_v1`` pattern rules, 5 ``pair_v1``
   metadata entries and 9 ``structural_exchange_v1`` metadata entries. The pair
   simplifications and adjacent commuting exchanges are implemented procedurally
   in Rust (toggled via ``include_pair`` and ``commutation_mode`` in
   ``{"none", "syntactic", "syntactic_cx"}``), matching
   ``certified_landscape.legal_actions`` for those modes. ``load_quartz_rules``
   skips the 12 empty-source ``quartz_v1`` rules (1462 loaded under ``"full"``).

2. **Discovered / miner format** (also ``{"schema": "qreach.rules.v1", ...}``)::

       {"rules": [{"id": str, "num_qubits": int,
                   "lhs": [{"name": str, "qubits": [int, ...], "angle": float|null}, ...],
                   "rhs": [ ... same ... ],
                   "angle_key": ..., "proof_overlap": ..., "family": ...}]}

   Extra keys (``cost_delta``, ``non_adjacent``, ``span``, ``proof_overlap``, ``angle_key``,
   ``params``/``parameters`` on gates) are ignored or parsed tolerantly.  Rules in
   Quartz ``source``/``target`` format are accepted too.

Matching semantics and wire-order contract
------------------------------------------
* ``match_mode="contiguous"`` (default): ``lhs`` must match a **consecutive slice** of
  the gate listing.  Physical qubits are mapped by an injective bijection from rule
  ports to **arbitrary** actual qubit indices (they need NOT be physically adjacent
  on hardware).  Template qubits appearing in ``lhs`` are fixed by operand pairing;
  template qubits used only in ``rhs`` range over permutations of unused circuit
  qubits (identical to ``_iter_quartz_rule_actions``).
* ``match_mode="subsequence"``: ``lhs`` matches an ordered but non-contiguous
  subsequence of the listing.  For unitary soundness a candidate is emitted **only
  if every intervening unselected gate acts on qubits disjoint from all matched
  gates** (so matched gates commute left and the pattern identity applies cleanly).
  Replaced gates are removed and ``rhs`` inserted at the first matched position.
* **Conjugation / context rules** ``L ; S -> S' ; R`` are native: pass ``lhs = L + S``
  and ``rhs = S' + R`` (with ``match_mode="contiguous"``).
* ``wire_perm``: rules must preserve external line order.  Non-identity ``wire_perm``
  is **rejected** (never silently permutes wires).  Use :func:`materialize_wire_perm`
  to append explicit SWAP gates to ``rhs`` and re-verify unitarity before searching.
"""
from __future__ import annotations

import ast
import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.optimisation.certified_landscape import filter_rule_scope

from .encoding import GateEncoder, float_to_bits

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_QUARTZ_PATH = REPO_ROOT / "data" / "rules" / "quartz_rule_library.json"

# angle_kind codes shared with native/src/rule.rs
AK_NONE = 0
AK_SRC = 1
AK_FIXED = 2
AK_EXPR = 3

# RPN token kinds
TK_SRC = 0
TK_CONST = 1
TK_ADD = 2
TK_SUB = 3
TK_MUL = 4
TK_NEG = 5
TK_DIV = 6

MATCH_CONTIGUOUS = 0
MATCH_SUBSEQUENCE = 1


@dataclass(frozen=True)
class PatternOp:
    name: str
    qubits: tuple[int, ...]
    angle: float | None = None
    param: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "qubits", tuple(int(q) for q in self.qubits))
        if self.param is not None:
            object.__setattr__(self, "param", str(self.param))
        elif self.angle is not None:
            object.__setattr__(self, "angle", float(self.angle))

    @property
    def arity(self) -> int:
        return len(self.qubits)


@dataclass(frozen=True)
class PatternRule:
    rule_id: str
    num_qubits: int
    lhs: tuple[PatternOp, ...]
    rhs: tuple[PatternOp, ...]
    parameter_binding: dict[str, Any] = field(default_factory=dict)
    family: str = "pattern"
    match_mode: str = "contiguous"

    def __post_init__(self) -> None:
        object.__setattr__(self, "lhs", tuple(self.lhs))
        object.__setattr__(self, "rhs", tuple(self.rhs))
        mode = str(self.match_mode)
        if mode not in ("contiguous", "subsequence"):
            raise ValueError(f"unknown_match_mode:{mode}")
        object.__setattr__(self, "match_mode", mode)
        if len(self.lhs) == 0:
            raise ValueError(f"rule_has_empty_lhs:{self.rule_id}")
        nq = int(self.num_qubits)
        if not (1 <= nq <= 64):
            raise ValueError(f"rule_num_qubits_out_of_range:{self.rule_id}:{nq}")
        object.__setattr__(self, "num_qubits", nq)
        for side, ops in (("lhs", self.lhs), ("rhs", self.rhs)):
            for op in ops:
                if len(op.qubits) not in (1, 2, 3):
                    raise ValueError(f"unsupported_op_arity:{self.rule_id}:{op.name}:{len(op.qubits)}")
                if len(set(op.qubits)) != len(op.qubits):
                    raise ValueError(f"duplicate_qubit_in_rule_op:{self.rule_id}:{op.name}:{op.qubits}")
                if any(q < 0 or q >= nq for q in op.qubits):
                    raise ValueError(f"rule_op_qubit_out_of_range:{self.rule_id}:{op.qubits} for {nq}")

    @property
    def cost_delta_len(self) -> int:
        return len(self.rhs) - len(self.lhs)

    def to_binary(self, encoder: GateEncoder) -> bytes:
        return encode_rule_record(self, encoder)


def _parse_generic_op(raw: Mapping[str, Any]) -> PatternOp:
    name = str(raw["name"])
    qubits = tuple(int(q) for q in raw["qubits"])
    angle: float | None = None
    param: str | None = None
    if "param" in raw and raw["param"] is not None:
        param = str(raw["param"])
    elif "params" in raw and raw["params"]:
        p0 = raw["params"][0]
        if isinstance(p0, str):
            param = p0
        elif isinstance(p0, (int, float)):
            angle = float(p0)
    elif "angle" in raw and raw["angle"] is not None:
        a = raw["angle"]
        if isinstance(a, str):
            param = a
        else:
            angle = float(a)
    return PatternOp(name, qubits, angle=angle, param=param)


def _match_mode_from_dict(d: Mapping[str, Any]) -> str:
    mm = d.get("match_mode")
    if mm in ("subsequence", "subseq", 1):
        return "subsequence"
    return "contiguous"


def _check_wire_perm(d: Mapping[str, Any], num_qubits: int, rule_id: str) -> None:
    """Reject non-identity implicit output permutations (never silently reorder wires)."""
    wp = d.get("wire_perm")
    if wp is None and isinstance(d.get("target"), Mapping):
        wp = d["target"].get("wire_perm")
    if wp is None:
        return
    wp_list = list(wp)
    if wp_list != list(range(len(wp_list))) or (len(wp_list) != num_qubits and wp_list):
        raise ValueError(
            f"rule {rule_id} declares non-identity wire_perm={wp_list}; "
            "engine never silently permutes external wires. Materialize the permutation "
            "as explicit SWAP gates in rhs via materialize_wire_perm() first."
        )


def pattern_rule_from_quartz(d: Mapping[str, Any]) -> PatternRule | None:
    """Convert one Quartz rule dict. Returns None for empty-source rules (never matchable)."""
    source = d["source"]
    target = d["target"]
    if not source.get("operations"):
        return None
    nq = int(source["num_qubits"])
    lhs = tuple(_parse_generic_op(op) for op in source["operations"])
    rhs = tuple(_parse_generic_op(op) for op in target["operations"])
    binding = dict(d.get("parameter_binding") or {})
    _check_wire_perm(d, nq, str(d.get("rule_id") or d.get("id") or "quartz_rule"))
    return PatternRule(
        rule_id=str(d.get("rule_id") or d.get("id") or f"quartz_{abs(hash(json.dumps(d, sort_keys=True))) % 10**12}"),
        num_qubits=nq,
        lhs=lhs,
        rhs=rhs,
        parameter_binding=binding,
        family=str(d.get("rule_family", "quartz_v1")),
        match_mode=_match_mode_from_dict(d),
    )


def pattern_rule_from_generic(d: Mapping[str, Any], index: int = 0) -> PatternRule:
    if "source" in d and "target" in d:
        rule = pattern_rule_from_quartz(d)
        if rule is None:
            raise ValueError("quartz_rule_has_empty_source")
        return rule
    lhs = tuple(_parse_generic_op(op) for op in d["lhs"])
    rhs = tuple(_parse_generic_op(op) for op in d["rhs"])
    rid = str(d.get("id") or d.get("rule_id") or f"discovered_{index}")
    nq_raw = d.get("num_qubits")
    if nq_raw is None:
        max_q = max((q for op in lhs + rhs for q in op.qubits), default=0)
        nq = max_q + 1
    else:
        nq = int(nq_raw)
        max_q = max((q for op in lhs + rhs for q in op.qubits), default=-1)
        if nq <= max_q:
            nq = max_q + 1
    binding = dict(d.get("parameter_binding") or d.get("bindings") or {})
    _check_wire_perm(d, nq, rid)
    # If a param label appears in rhs without explicit binding, identity binding is implied
    # (handled by target compiler fallback). Extra keys are intentionally ignored.
    return PatternRule(
        rule_id=rid,
        num_qubits=nq,
        lhs=lhs,
        rhs=rhs,
        parameter_binding=binding,
        family=str(d.get("family", "discovered")),
        match_mode=_match_mode_from_dict(d),
    )


def load_quartz_rules(
    rule_scope: str = "full",
    path: Path | str | None = None,
    *,
    return_stats: bool = False,
) -> list[PatternRule] | tuple[list[PatternRule], dict[str, int]]:
    """Load Quartz pattern rules using ``certified_landscape.filter_rule_scope``.

    ``rule_scope``: ``"full"`` (all 1474 ``quartz_v1`` entries; 12 empty-source
    entries skipped -> 1462 loaded) or ``"e44_core_v1"`` (num_qubits<=2,
    source<=4 ops, target<=6 ops). Any other scope raises ``ValueError``.
    """
    p = Path(path) if path is not None else DEFAULT_QUARTZ_PATH
    library = json.loads(p.read_text(encoding="utf-8"))
    all_rules = library["rules"]
    quartz = [r for r in all_rules if r.get("rule_family") == "quartz_v1" or ("source" in r and "target" in r and r.get("rule_family") not in ("pair_v1", "structural_exchange_v1"))]
    scoped = filter_rule_scope(quartz, rule_scope)
    out: list[PatternRule] = []
    skipped_empty = 0
    for d in scoped:
        r = pattern_rule_from_quartz(d)
        if r is None:
            skipped_empty += 1
            continue
        out.append(r)
    stats = {"input_rules": len(scoped), "loaded_rules": len(out), "skipped_empty_source": skipped_empty}
    if return_stats:
        return out, stats
    return out


def load_discovered_rules(path_or_data: Path | str | Mapping[str, Any] | Sequence[Mapping[str, Any]]) -> list[PatternRule]:
    """Load discovered rules from a JSON file path, a ``{"rules": [...]}`` dict, or a list.

    Supports both ``lhs``/``rhs`` and ``source``/``target`` formats, numeric ``angle``
    values, symbolic ``params``/``param`` strings, and optional ``parameter_binding``.
    """
    data: Any
    if isinstance(path_or_data, (str, Path)):
        data = json.loads(Path(path_or_data).read_text(encoding="utf-8"))
    else:
        data = path_or_data
    if isinstance(data, Mapping):
        raw_rules = data.get("rules")
        if raw_rules is None and "lhs" in data:
            raw_rules = [data]
    elif isinstance(data, Sequence):
        raw_rules = list(data)
    else:
        raise TypeError("unsupported_discovered_rules_input")
    if not isinstance(raw_rules, list):
        raise ValueError("rules_key_missing_or_not_list")
    out: list[PatternRule] = []
    for i, d in enumerate(raw_rules):
        out.append(pattern_rule_from_generic(d, i))
    return out


def coerce_rules(rules: Any, rule_scope: str = "full", rule_library_path: Path | str | None = None) -> list[PatternRule]:
    if rules is None:
        return list(load_quartz_rules(rule_scope=rule_scope, path=rule_library_path))  # type: ignore[arg-type]
    if isinstance(rules, str) and rules in ("full", "e44_core_v1"):
        return list(load_quartz_rules(rule_scope=rules, path=rule_library_path))  # type: ignore[arg-type]
    if isinstance(rules, (str, Path, Mapping)):
        return load_discovered_rules(rules)
    out: list[PatternRule] = []
    for i, r in enumerate(rules):
        if isinstance(r, PatternRule):
            out.append(r)
        elif isinstance(r, Mapping):
            out.append(pattern_rule_from_generic(r, i))
        else:
            raise TypeError(f"unsupported_rule_object:{type(r).__name__}")
    return out


# ------------------------------------------------------------------ parameter expressions


def _push_const(val: float) -> tuple[int, int]:
    return (TK_CONST, float_to_bits(float(val)))


def _ast_to_tokens(node: ast.AST, src_slots: Mapping[str, int]) -> list[tuple[int, int]]:
    if isinstance(node, ast.Expression):
        return _ast_to_tokens(node.body, src_slots)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return [_push_const(float(node.value))]
    if isinstance(node, ast.Name):
        if node.id in src_slots:
            return [(TK_SRC, src_slots[node.id])]
        if node.id == "pi":
            return [_push_const(math.pi)]
        if node.id == "tau":
            return [_push_const(2.0 * math.pi)]
        raise ValueError(f"unknown_symbol_in_param_expr:{node.id}")
    if isinstance(node, ast.BinOp):
        op_map = {ast.Add: TK_ADD, ast.Sub: TK_SUB, ast.Mult: TK_MUL, ast.Div: TK_DIV}
        for typ, code in op_map.items():
            if isinstance(node.op, typ):
                return _ast_to_tokens(node.left, src_slots) + _ast_to_tokens(node.right, src_slots) + [(code, 0)]
        raise ValueError(f"unsupported_operator_in_param_expr:{type(node.op).__name__}")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _ast_to_tokens(node.operand, src_slots) + [(TK_NEG, 0)]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _ast_to_tokens(node.operand, src_slots)
    raise ValueError(f"unsupported_ast_node_in_param_expr:{type(node).__name__}")


def expr_to_tokens(expr: Any, src_slots: Mapping[str, int]) -> list[tuple[int, int]]:
    """Compile a target parameter binding expression to a compact RPN token list."""
    if isinstance(expr, Mapping):
        # Mirror baseline: sum(int(coefficient) * source_values[label] for label, coefficient in expr.items())
        # Python sum() starts from integer 0 then adds terms left-to-right.
        toks: list[tuple[int, int]] = [_push_const(0.0)]
        for label, coeff in expr.items():
            key = str(label)
            if key not in src_slots:
                raise ValueError(f"binding_references_unknown_source_param:{label}")
            cval = float(coeff)
            if cval.is_integer():
                cval = float(int(coeff))
            toks.append((TK_SRC, src_slots[key]))
            toks.append(_push_const(cval))
            toks.append((TK_MUL, 0))
            toks.append((TK_ADD, 0))
        return toks
    if isinstance(expr, (int, float)):
        return [_push_const(float(expr))]
    if isinstance(expr, str):
        s = expr.strip()
        if s.startswith("RPN:"):
            expr = s[4:].split()
        else:
            return _ast_to_tokens(ast.parse(s, mode="eval"), src_slots)
    if isinstance(expr, (list, tuple)):
        toks = []
        for item in expr:
            if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], int):
                toks.append((item[0], item[1]))
                continue
            if isinstance(item, (int, float)):
                toks.append(_push_const(float(item)))
                continue
            s = str(item).strip()
            if s in src_slots:
                toks.append((TK_SRC, src_slots[s]))
            elif s in ("+", "*", "/", "neg", "u-"):
                toks.append(({"+": TK_ADD, "*": TK_MUL, "/": TK_DIV, "neg": TK_NEG, "u-": TK_NEG}[s], 0))
            elif s in ("-", "sub"):
                toks.append((TK_SUB, 0))
            elif s == "pi":
                toks.append(_push_const(math.pi))
            else:
                try:
                    toks.append(_push_const(float(s)))
                except ValueError as exc:
                    raise ValueError(f"bad_rpn_token:{item}") from exc
        return toks
    raise ValueError(f"unsupported_param_expr_type:{type(expr).__name__}")


# ------------------------------------------------------------------ binary serialization


def encode_rule_record(rule: PatternRule, encoder: GateEncoder) -> bytes:
    src_slots: dict[str, int] = {}
    for op in rule.lhs:
        if op.param is not None and op.param not in src_slots:
            if len(src_slots) >= 64:
                raise ValueError(f"too_many_source_param_labels:{rule.rule_id}")
            src_slots[op.param] = len(src_slots)

    fixed: list[float] = []
    fixed_index: dict[float, int] = {}

    def fixed_slot(val: float) -> int:
        if val not in fixed_index:
            fixed_index[val] = len(fixed)
            fixed.append(val)
        return fixed_index[val]

    exprs: list[list[tuple[int, int]]] = []
    expr_slot_for_label: dict[str, int] = {}

    def target_expr_slot(label: str) -> int:
        if label in expr_slot_for_label:
            return expr_slot_for_label[label]
        if label in rule.parameter_binding:
            spec = rule.parameter_binding[label]
        else:
            # Identity fallback if target label directly equals a source param label.
            if label not in src_slots:
                raise ValueError(f"target_param_missing_binding:{rule.rule_id}:{label}")
            spec = {label: 1}
        toks = expr_to_tokens(spec, src_slots)
        idx = len(exprs)
        exprs.append(toks)
        expr_slot_for_label[label] = idx
        return idx

    def op_record(op: PatternOp, is_lhs: bool) -> tuple[int, ...]:
        gt = encoder.gate_type_id(op.name)
        arity = len(op.qubits)
        qs = list(op.qubits) + [0xFFFFFFFF] * (3 - arity)
        if is_lhs:
            if op.param is not None:
                ak, aa = AK_SRC, src_slots[op.param]
            elif op.angle is not None:
                ak, aa = AK_FIXED, fixed_slot(op.angle)
            else:
                ak, aa = AK_NONE, 0
        else:
            if op.param is not None:
                ak, aa = AK_EXPR, target_expr_slot(op.param)
            elif op.angle is not None:
                ak, aa = AK_FIXED, fixed_slot(op.angle)
            else:
                ak, aa = AK_NONE, 0
        return (gt, arity, qs[0], qs[1], qs[2], ak, aa)

    lhs_recs = [op_record(op, True) for op in rule.lhs]
    rhs_recs = [op_record(op, False) for op in rule.rhs]
    mm = MATCH_CONTIGUOUS if rule.match_mode == "contiguous" else MATCH_SUBSEQUENCE

    buf = bytearray()
    buf += struct.pack("<IIII", rule.num_qubits, mm, len(lhs_recs), len(rhs_recs))
    buf += struct.pack("<I", len(fixed))
    for v in fixed:
        buf += struct.pack("<Q", float_to_bits(v))
    buf += struct.pack("<I", len(exprs))
    for toks in exprs:
        buf += struct.pack("<I", len(toks))
        for kind, payload in toks:
            buf += struct.pack("<QQ", int(kind), int(payload) & 0xFFFFFFFFFFFFFFFF)
    for rec in lhs_recs + rhs_recs:
        buf += struct.pack("<IIIIIII", *rec)
    return bytes(buf)


def build_config_blob(
    rules: Sequence[PatternRule],
    encoder: GateEncoder,
    *,
    weights: Sequence[int],
    include_pair: bool = True,
    commutation_mode: str = "syntactic",
) -> bytes:
    mode_map = {"none": 0, "syntactic": 1, "syntactic_cx": 2}
    if commutation_mode not in mode_map:
        raise ValueError(f"unknown_commutation_mode:{commutation_mode} (expected none|syntactic|syntactic_cx)")
    exchange_code = mode_map[commutation_mode]
    # Ensure every rule op name has an encoder ID before computing weights length.
    encoder.ensure_names(op.name for r in rules for op in (r.lhs + r.rhs))
    if len(weights) < len(encoder.names):
        weights = list(weights) + [1] * (len(encoder.names) - len(weights))

    from .encoding import STANDARD_GATE_NAMES
    std_ids = [encoder.name_to_id[n] for n in STANDARD_GATE_NAMES]

    rule_blobs = [r.to_binary(encoder) for r in rules]
    buf = bytearray()
    buf += b"QCFG"
    buf += struct.pack("<I", 1)
    for sid in std_ids:
        buf += struct.pack("<I", sid)
    buf += struct.pack("<II", exchange_code, 1 if include_pair else 0)
    buf += struct.pack("<I", len(encoder.names))
    for name in encoder.names:
        nb = name.encode("utf-8")
        buf += struct.pack("<I", len(nb)) + nb
    for i in range(len(encoder.names)):
        buf += struct.pack("<q", int(weights[i]))
    buf += struct.pack("<I", len(rule_blobs))
    for rb in rule_blobs:
        buf += rb
    return bytes(buf)


# ------------------------------------------------------------------ explicit wire permutation helper


def materialize_wire_perm(rhs_ops: Sequence[PatternOp], wire_perm: Sequence[int]) -> tuple[PatternOp, ...]:
    """Materialize an output port permutation into explicit trailing ``swap`` gates.

    Convention: ``wire_perm[i]`` is the internal rule port whose value must appear on
    external wire ``i`` after the rule.  Bare ``rhs`` followed by the returned SWAPs
    implements that permutation **without changing external line numbering**.
    Caller should still run unitary verification on the resulting rule.
    """
    n = len(wire_perm)
    if sorted(wire_perm) != list(range(n)):
        raise ValueError("wire_perm_must_be_permutation_of_0..n-1")
    token_at_wire = list(range(n))
    pos_of_token = list(range(n))
    swaps: list[PatternOp] = []
    for external_wire in range(n):
        wanted_token = int(wire_perm[external_wire])
        current_wire = pos_of_token[wanted_token]
        if current_wire != external_wire:
            other_token = token_at_wire[external_wire]
            swaps.append(PatternOp("swap", (external_wire, current_wire)))
            token_at_wire[external_wire], token_at_wire[current_wire] = (
                token_at_wire[current_wire], token_at_wire[external_wire],
            )
            pos_of_token[wanted_token] = external_wire
            pos_of_token[other_token] = current_wire
    return tuple(rhs_ops) + tuple(swaps)
