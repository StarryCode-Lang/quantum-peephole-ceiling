"""Integer gate encoding and lossless angle representation for the native engine.

External (Python <-> Rust) gate record: two ``u64`` words per gate::

    word0 = gate_type_id | (q0 << 8) | (q1 << 16) | (q2 << 24)
            (absent q1/q2 use sentinel 255; supported qubit indices are 0..254)
    word1 = IEEE-754 little-endian bits of the float angle, or NAN_ANGLE_BITS if None

Inside Rust each gate is packed into **one** ``u64`` by replacing ``word1`` with a
dense 32-bit ``angle_id`` allocated by a Rust-side exact angle intern table:
``normalize_angle`` (bit-for-bit port of CPython float modulo used by
``certified_landscape``) is applied once on insertion, canonical bits ``-> u32``.
This is a **bijective, lossless** mapping over canonical normalized float64 values
(error = 0, not an approximation like pi/256 quantization).  Output gates are
converted back to ``word0`` + exact ``float64`` bits, so angle round-trips are exact.
"""
from __future__ import annotations

import ctypes
import math
import struct
from typing import Any, Iterable, Mapping, Sequence

from src.optimisation.certified_landscape import StateGate, normalize_angle

NAN_ANGLE_BITS: int = 0x7FF8000000000000
UNMAPPED_Q: int = 255
MAX_QUBIT_INDEX: int = 254

STANDARD_GATE_NAMES: tuple[str, ...] = (
    "h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap",
)
EXTRA_DEFAULT_GATE_NAMES: tuple[str, ...] = (
    "ecr", "id", "u1", "u2", "u3", "sx", "sxdg", "p",
)
STANDARD_NAMES_FOR_STD_IDS: tuple[str, ...] = STANDARD_GATE_NAMES  # exact 14 order used by Rust

GateLike = Any


def float_to_bits(value: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", float(value)))[0]


def bits_to_float(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", int(bits) & 0xFFFFFFFFFFFFFFFF))[0]


def to_state_gate(gate: GateLike) -> StateGate:
    """Normalize any GateLike into a baseline ``StateGate``.

    Accepted forms: ``StateGate``; mapping with ``name`` and ``qubits`` (or ``qargs``)
    plus optional ``angle`` or numeric ``params[0]``; tuple ``(name, qubits)`` or
    ``(name, qubits, angle)``.
    """
    if isinstance(gate, StateGate):
        return StateGate(gate.name, tuple(int(q) for q in gate.qubits), None if gate.angle is None else normalize_angle(gate.angle))
    if isinstance(gate, Mapping):
        name = str(gate["name"])
        qubits = tuple(int(q) for q in gate.get("qubits", gate.get("qargs", ())))
        angle = gate.get("angle", None)
        if angle is None and gate.get("params"):
            p0 = gate["params"][0]
            if isinstance(p0, (int, float)):
                angle = float(p0)
        angle_val = None if angle is None else normalize_angle(float(angle))
        return StateGate(name, qubits, angle_val)
    if isinstance(gate, (tuple, list)) and len(gate) in (2, 3):
        name = str(gate[0])
        qubits = tuple(int(q) for q in gate[1])
        angle = gate[2] if len(gate) == 3 else None
        angle_val = None if angle is None else normalize_angle(float(angle))
        return StateGate(name, qubits, angle_val)
    raise TypeError(f"unsupported_gate_type:{type(gate).__name__}")


def normalize_gates(gates: Iterable[GateLike]) -> tuple[StateGate, ...]:
    return tuple(to_state_gate(g) for g in gates)


class GateEncoder:
    """Maps gate names to compact integer IDs and packs external 2-word records."""

    def __init__(self, extra_names: Iterable[str] = ()) -> None:
        names = list(STANDARD_GATE_NAMES) + list(EXTRA_DEFAULT_GATE_NAMES)
        for n in extra_names:
            s = str(n)
            if s not in names:
                names.append(s)
        if len(names) > 255:
            raise ValueError("too_many_gate_types")
        self.names: tuple[str, ...] = tuple(names)
        self.name_to_id: dict[str, int] = {n: i for i, n in enumerate(self.names)}
        self.id_to_name: dict[int, str] = {i: n for i, n in enumerate(self.names)}

    def gate_type_id(self, name: str) -> int:
        if name not in self.name_to_id:
            idx = len(self.names)
            if idx > 254:
                raise ValueError(f"gate_type_table_full:{name}")
            self.name_to_id[name] = idx
            self.id_to_name[idx] = name
            self.names = self.names + (name,)
        return self.name_to_id[name]

    def ensure_names(self, names: Iterable[str]) -> None:
        for n in names:
            self.gate_type_id(str(n))

    def encode_meta32(self, name: str, qubits: Sequence[int]) -> int:
        if name not in self.name_to_id:
            raise ValueError(f"gate_name_not_registered_in_session:{name}")
        gt = self.name_to_id[name]
        qs = tuple(int(q) for q in qubits)
        if not (1 <= len(qs) <= 3):
            raise ValueError(f"gate_arity_unsupported:{name}:{len(qs)}")
        for q in qs:
            if q < 0 or q > MAX_QUBIT_INDEX:
                raise ValueError(f"qubit_index_out_of_range:{q}")
        q0 = qs[0]
        q1 = qs[1] if len(qs) > 1 else UNMAPPED_Q
        q2 = qs[2] if len(qs) > 2 else UNMAPPED_Q
        return gt | (q0 << 8) | (q1 << 16) | (q2 << 24)

    def pack_external_array(self, gates: Sequence[StateGate]) -> ctypes.Array[ctypes.c_uint64]:
        arr = (ctypes.c_uint64 * (2 * len(gates)))()
        for i, g in enumerate(gates):
            arr[2 * i] = self.encode_meta32(g.name, g.qubits)
            arr[2 * i + 1] = NAN_ANGLE_BITS if g.angle is None else float_to_bits(g.angle)
        return arr

    def decode_external(self, words: Sequence[int]) -> tuple[StateGate, ...]:
        n = len(words) // 2
        out: list[StateGate] = []
        for i in range(n):
            meta = int(words[2 * i])
            abits = int(words[2 * i + 1])
            gt = meta & 0xFF
            q0 = (meta >> 8) & 0xFF
            q1 = (meta >> 16) & 0xFF
            q2 = (meta >> 24) & 0xFF
            qs = tuple(q for q in (q0, q1, q2) if q != UNMAPPED_Q)
            angle = None if abits == NAN_ANGLE_BITS else bits_to_float(abits)
            out.append(StateGate(self.id_to_name[gt], qs, angle))
        return tuple(out)


def pack_external_list(encoder: GateEncoder, gates: Sequence[StateGate]) -> list[int]:
    words: list[int] = []
    for g in gates:
        words.append(encoder.encode_meta32(g.name, g.qubits))
        words.append(NAN_ANGLE_BITS if g.angle is None else float_to_bits(g.angle))
    return words


def gates_weight(gates: Sequence[StateGate], weights: Mapping[str, float] | Sequence[int] | None = None, encoder: GateEncoder | None = None) -> int:
    if weights is None:
        return len(gates)
    if isinstance(weights, Mapping):
        return sum(int(weights.get(g.name, 1)) for g in gates)
    if encoder is None:
        raise ValueError("encoder_required_for_sequence_weights")
    return sum(int(weights[encoder.name_to_id[g.name]]) for g in gates)
