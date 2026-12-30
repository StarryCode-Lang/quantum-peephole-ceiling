"""Gate tuple helpers and local-port canonicalization.

A gate is represented as a tuple ``(name, qubits_tuple, angle_or_None)`` where
``angle`` is a canonical float in [-pi, pi) produced by ``canon_angle`` (near-rational
multiples of pi snapped to exact float pi fractions, otherwise full precision; or None).
Canonical port labels are assigned by order of first appearance in ``lhs``
(shared mapping for ``lhs`` and ``rhs``), so any relabeling of wires that
preserves first-appearance order matches identically.
"""

from __future__ import annotations

import math
from typing import Sequence

Gate = tuple[str, tuple[int, ...], float | None]

TWO_PI = 2.0 * math.pi

# Universal rule basis: matches Quartz (h, x, cx, rz).
CORE_BASIS = ("h", "x", "rz", "cx")


def norm_angle(angle: float) -> float:
    a = (float(angle) + math.pi) % TWO_PI - math.pi
    if abs(a) <= 1e-12:
        a = 0.0
    return a


def canon_angle(angle: float) -> float:
    """Full-precision normalized angle; snaps near-rational pi multiples to exact float pi fractions.

    Avoids 10-decimal rounding artifacts like 0.7853981634 so fixed-angle rules
    match standard circuit angles (e.g. pi/4) exactly in engines.
    """
    from fractions import Fraction
    a = norm_angle(angle)
    if abs(a) <= 1e-12:
        return 0.0
    fr = Fraction(a / math.pi).limit_denominator(96)
    val = float(fr) * math.pi
    if abs(a - val) <= 1e-11:
        v = norm_angle(val)
        return 0.0 if abs(v) <= 1e-12 else v
    return a


def make_gate(name: str, qubits: Sequence[int], angle: float | None = None) -> Gate:
    if angle is not None:
        return (name, tuple(int(q) for q in qubits), canon_angle(angle))
    return (name, tuple(int(q) for q in qubits), None)


def canonicalize_ports(
    lhs: Sequence[Gate], rhs: Sequence[Gate] = ()
) -> tuple[list[Gate], list[Gate], int, tuple[int, ...]]:
    """Relabel wires so ports are 0..num_qubits-1 in first-appearance order of lhs (then rhs)."""
    mapping: dict[int, int] = {}
    order: list[int] = []
    for g in list(lhs) + list(rhs):
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(order)
                order.append(q)
    inv_order = tuple(order)
    def conv(seq: Sequence[Gate]) -> list[Gate]:
        return [(g[0], tuple(mapping[q] for q in g[1]), g[2]) for g in seq]
    return conv(lhs), conv(rhs), len(order), inv_order


def canonicalize_single(seq: Sequence[Gate]) -> list[Gate]:
    mapping: dict[int, int] = {}
    out = []
    for g in seq:
        nq = []
        for q in g[1]:
            if q not in mapping:
                mapping[q] = len(mapping)
            nq.append(mapping[q])
        out.append((g[0], tuple(nq), g[2]))
    return out


def seq_str(seq: Sequence[Gate]) -> str:
    parts = []
    for name, qs, ang in seq:
        if ang is None:
            parts.append(f"{name}{qs}")
        else:
            parts.append(f"{name}({ang:.10g}){qs}")
    return ";".join(parts)
