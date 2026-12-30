"""OpenQASM 2 parsing and real/random circuit window sampling for engine verification.

Supports the 14 standard gate names (``SUPPORTED_GATES``), ignores barriers, splits
segments at ``measure``/``reset`` or unsupported gates, and compacts each sampled
window onto consecutive active qubits ``0..k-1``. Used by ``verify_crosscheck``,
``native/crosswalk.py`` and ``native/symbolic_check.py``.
"""
from __future__ import annotations

import ast
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from src.optimisation.certified_landscape import LandscapeState, StateGate

REPO_ROOT = Path(__file__).resolve().parents[2]
SUPPORTED_GATES = frozenset({"h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap"})
RANDOM_GATE_POOL = ("h", "x", "rz", "cx", "s", "t", "cz")


def _eval_angle(expr: str) -> float:
    expr = expr.strip()
    if not expr:
        return 0.0
    tree = ast.parse(expr, mode="eval")

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id == "pi":
            return math.pi
        if isinstance(node, ast.BinOp):
            l, r = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return l + r
            if isinstance(node.op, ast.Sub):
                return l - r
            if isinstance(node.op, ast.Mult):
                return l * r
            if isinstance(node.op, ast.Div):
                return l / r
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.USub):
                return -ev(node.operand)
            if isinstance(node.op, ast.UAdd):
                return ev(node.operand)
        raise ValueError(f"unsupported_angle_expr:{expr}")

    return ev(tree)


_OP_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:\((.*)\))?\s*(.+)$")
_Q_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\[(\d+)\]")


def load_qasm_segments(path: Path | str) -> list[tuple[int, tuple[StateGate, ...]]]:
    """Parse OpenQASM 2 into unitary segments split by measure/reset directives.

    Fast pure-Python parser (no qiskit import needed); supports standard gate names
    and arithmetic ``pi`` angle expressions.  ``barrier`` is ignored (unitary identity).
    """
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    if text.lstrip().startswith("404"):
        return []
    text = re.sub(r"//[^\n]*", "", text)
    nq_total = 0
    reg_offsets: dict[str, int] = {}
    body_parts: list[str] = []
    for stmt in text.split(";"):
        s = stmt.strip()
        if not s or s.lower().startswith("openqasm") or s.lower().startswith("include"):
            continue
        if s.startswith("qreg"):
            m = re.match(r"qreg\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(\d+)\s*\]", s)
            if m:
                reg_offsets[m.group(1)] = nq_total
                nq_total += int(m.group(2))
            continue
        if s.startswith("creg"):
            continue
        body_parts.append(s)

    segments: list[list[StateGate]] = [[]]
    for s in body_parts:
        head = s.split(None, 1)[0].split("(", 1)[0].strip().lower()
        if head in ("measure", "reset"):
            segments.append([])
            continue
        if head == "barrier":
            continue
        m = _OP_RE.match(s)
        if not m:
            continue
        name, param_s, qpart = m.group(1).lower(), m.group(2), m.group(3)
        qs = []
        ok = True
        for qm in _Q_RE.finditer(qpart):
            reg, idx = qm.group(1), int(qm.group(2))
            if reg not in reg_offsets:
                ok = False
                break
            qs.append(reg_offsets[reg] + idx)
        if not ok or not qs:
            continue
        angle = _eval_angle(param_s) if param_s else None
        if name not in SUPPORTED_GATES:
            # Stop current segment at unsupported gate to keep segments strictly unitary.
            segments.append([])
            continue
        segments[-1].append(StateGate(name, tuple(qs), angle))

    return [(nq_total, tuple(seg)) for seg in segments if seg]


def compact_gates(gates: Sequence[StateGate]) -> tuple[int, tuple[StateGate, ...]]:
    """Relabel active qubits in a gate slice to 0..k-1 in sorted order.

    Relabeling is a tensor-factor permutation applied identically to input and
    output, so unitary equivalence is preserved; matrices have size 2^k.
    """
    uq = sorted({q for g in gates for q in g.qubits})
    mp = {q: i for i, q in enumerate(uq)}
    return len(uq), tuple(StateGate(g.name, tuple(mp[q] for q in g.qubits), g.angle) for g in gates)


@dataclass(frozen=True)
class WindowSample:
    id: str
    source: str
    num_qubits: int
    gates: tuple[StateGate, ...]
    start: int
    length: int

    @property
    def landscape_state(self) -> LandscapeState:
        return LandscapeState(self.num_qubits, self.gates)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "num_qubits": self.num_qubits,
            "start": self.start,
            "length": self.length,
            "gates": [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in self.gates],
        }


def sample_real_windows(
    count: int,
    *,
    min_len: int = 6,
    max_len: int = 20,
    nq_range: tuple[int, int] = (2, 5),
    seed: int = 12345,
    max_files: int = 90,
    min_gate_count: int = 0,
) -> list[WindowSample]:
    rng = random.Random(seed)
    files = sorted(REPO_ROOT.glob("data/benchmarks/**/*.qasm"))
    rng.shuffle(files)
    files = files[:max_files]
    segments: list[tuple[str, int, tuple[StateGate, ...]]] = []
    for f in files:
        try:
            segs = load_qasm_segments(f)
        except Exception:
            continue
        for nq, gates in segs:
            if len(gates) >= min_len and len(gates) >= min_gate_count:
                segments.append((str(f.relative_to(REPO_ROOT)), nq, gates))
    if not segments:
        raise RuntimeError("no_real_qasm_segments_loaded")

    out: list[WindowSample] = []
    seen_keys: set[tuple] = set()
    target_len_span = max(1, max_len - min_len + 1)
    attempts = 0
    while len(out) < count and attempts < count * 80:
        attempts += 1
        idx = (len(out) * 7 + rng.randrange(len(segments))) % len(segments)
        src, nq, gates = segments[idx]
        if len(gates) < min_len:
            continue
        L = min_len + (len(out) % target_len_span)
        L = min(L, len(gates), max_len)
        max_start = len(gates) - L
        start = rng.randint(0, max_start) if max_start > 0 else 0
        sl = gates[start:start + L]
        cnq, cg = compact_gates(sl)
        if not (nq_range[0] <= cnq <= nq_range[1]):
            continue
        key = (cnq, tuple((g.name, g.qubits, g.angle) for g in cg))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        out.append(WindowSample(f"real_{len(out):04d}", src, cnq, cg, start, L))
    return out


def random_windows(
    count: int,
    *,
    nq_range: tuple[int, int] = (2, 5),
    len_range: tuple[int, int] = (6, 20),
    seed: int = 98765,
) -> list[WindowSample]:
    rng = random.Random(seed)
    angles = [math.pi / 2, -math.pi / 2, math.pi / 4, -math.pi / 4, math.pi / 3, 0.3, -0.7, math.pi, 2 * math.pi / 3]
    out: list[WindowSample] = []
    for i in range(count):
        nq = rng.randint(nq_range[0], nq_range[1])
        L = rng.randint(len_range[0], len_range[1])
        gates: list[StateGate] = []
        for _ in range(L):
            name = rng.choice(RANDOM_GATE_POOL)
            if name == "cx" and nq >= 2:
                q0, q1 = rng.sample(range(nq), 2)
                gates.append(StateGate("cx", (q0, q1), None))
            elif name in ("rz",):
                a = rng.choice(angles) if rng.random() < 0.75 else rng.uniform(-math.pi, math.pi)
                gates.append(StateGate(name, (rng.randrange(nq),), a))
            elif name in ("h", "x", "s", "t"):
                gates.append(StateGate(name, (rng.randrange(nq),), None))
            elif name == "cz":
                q0, q1 = rng.sample(range(nq), 2)
                gates.append(StateGate("cz", (q0, q1), None))
        cnq, cg = compact_gates(gates)
        out.append(WindowSample(f"rand_{i:04d}", "random", cnq, cg, 0, len(cg)))
    return out


def gates_to_qasm(num_qubits: int, gates: Sequence[StateGate]) -> str:
    """Serialize gates to OpenQASM 2.0 with ``qreg q[num_qubits]``."""
    lines = ["OPENQASM 2.0;", 'include "qelib1.inc";', f"qreg q[{num_qubits}];"]
    for g in gates:
        qs = ",".join(f"q[{q}]" for q in g.qubits)
        if g.angle is not None and g.name in ("rx", "ry", "rz"):
            lines.append(f"{g.name}({g.angle:.17g}) {qs};")
        else:
            lines.append(f"{g.name} {qs};")
    return "\n".join(lines) + "\n"
