"""Fast QASM2 parsing / emission and basis normalization into {h, x, rz, cx}."""

from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Sequence

from qiskit import QuantumCircuit, transpile

from .gates import Gate, canon_angle, make_gate

_SAFE_EXPR = re.compile(r"^[0-9eE\.\+\-\*/\(\)\s]+$")
_GATE_LINE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:\((.*)\))?\s+([^;]+);$")
_QREG_LINE = re.compile(r"^qreg\s+([a-zA-Z_][a-zA-Z0-9_]*)\[(\d+)\];$")


_ALLOWED_FUNCS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "sqrt": math.sqrt,
    "exp": math.exp,
    "log": math.log,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
}


def eval_expr(expr: str) -> float:
    """Safe arithmetic expression evaluator supporting pi, tau and standard math functions."""
    import ast as _ast

    _bin = {
        _ast.Add: lambda a, b: a + b,
        _ast.Sub: lambda a, b: a - b,
        _ast.Mult: lambda a, b: a * b,
        _ast.Div: lambda a, b: a / b,
        _ast.Pow: lambda a, b: a**b,
    }
    _un = {_ast.USub: lambda a: -a, _ast.UAdd: lambda a: +a}

    def visit(node):
        if isinstance(node, _ast.Expression):
            return visit(node.body)
        if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, _ast.Name):
            if node.id == "pi":
                return math.pi
            if node.id == "tau":
                return math.tau
            raise ValueError(f"Unknown constant {node.id}")
        if isinstance(node, _ast.BinOp) and type(node.op) in _bin:
            return _bin[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, _ast.UnaryOp) and type(node.op) in _un:
            return _un[type(node.op)](visit(node.operand))
        if (
            isinstance(node, _ast.Call)
            and isinstance(node.func, _ast.Name)
            and node.func.id in _ALLOWED_FUNCS
            and len(node.args) == 1
            and not node.keywords
        ):
            return float(_ALLOWED_FUNCS[node.func.id](visit(node.args[0])))
        raise ValueError(f"Unsupported expression AST: {type(node).__name__}")

    return float(visit(_ast.parse(expr.strip(), mode="eval")))


def _split_operands(s: str) -> list[str]:
    out, cur, depth = [], [], 0
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur).strip())
    return out


@lru_cache(maxsize=32768)
def _decomp_template(
    name: str, arity: int, params: tuple[float, ...]
) -> tuple[Gate, ...]:
    qc = QuantumCircuit(arity)
    inst_map = {
        "s": lambda c, q: c.s(q[0]),
        "sdg": lambda c, q: c.sdg(q[0]),
        "t": lambda c, q: c.t(q[0]),
        "tdg": lambda c, q: c.tdg(q[0]),
        "y": lambda c, q: c.y(q[0]),
        "z": lambda c, q: c.z(q[0]),
        "sx": lambda c, q: c.sx(q[0]),
        "sxdg": lambda c, q: c.sxdg(q[0]),
        "rx": lambda c, q: c.rx(params[0], q[0]),
        "ry": lambda c, q: c.ry(params[0], q[0]),
        "u1": lambda c, q: c.p(params[0], q[0]),
        "p": lambda c, q: c.p(params[0], q[0]),
        "cz": lambda c, q: c.cz(q[0], q[1]),
        "cy": lambda c, q: c.cy(q[0], q[1]),
        "ch": lambda c, q: c.ch(q[0], q[1]),
        "swap": lambda c, q: c.swap(q[0], q[1]),
        "ccx": lambda c, q: c.ccx(q[0], q[1], q[2]),
        "cp": lambda c, q: c.cp(params[0], q[0], q[1]),
        "cphase": lambda c, q: c.cp(params[0], q[0], q[1]),
        "crz": lambda c, q: c.crz(params[0], q[0], q[1]),
    }
    if name == "u3":
        from qiskit.circuit.library import U3Gate

        qc.append(U3Gate(*params), [0])
    elif name == "u":
        from qiskit.circuit.library import UGate

        qc.append(UGate(*params), [0])
    elif name == "u2":
        from qiskit.circuit.library import U2Gate

        qc.append(U2Gate(*params), [0])
    elif name in inst_map:
        inst_map[name](qc, list(range(arity)))
    else:
        raise ValueError(f"No template for gate {name}")
    tqc = transpile(qc, basis_gates=["h", "x", "rz", "cx"], optimization_level=0)
    out = []
    for item in tqc.data:
        iname = item.operation.name
        if iname in ("barrier", "measure"):
            continue
        qs = tuple(tqc.find_bit(q).index for q in item.qubits)
        ang = float(item.operation.params[0]) if item.operation.params else None
        out.append(make_gate(iname, qs, ang))
    return tuple(out)


def to_core_gate(
    name: str, qubits: Sequence[int], angle: float | None = None, angles=None
) -> tuple[Gate, ...]:
    qs = tuple(int(q) for q in qubits)
    if name == "u1":
        name, angle = "rz", angle
    if name in ("h", "x", "cx") and not angles and angle is None:
        return (make_gate(name, qs),)
    if name == "rz" and angle is not None:
        a = canon_angle(angle)
        if a == 0.0:
            return ()
        return (make_gate("rz", qs, a),)
    if angles is not None:
        params = tuple(float(p) for p in angles)
    else:
        params = () if angle is None else (angle,)
    tmpl = _decomp_template(name, len(qs), tuple(float(p) for p in params))
    out = []
    for tname, tqs, tang in tmpl:
        mapped = tuple(qs[i] for i in tqs)
        g = make_gate(tname, mapped, tang)
        if tname == "rz" and g[2] == 0.0:
            continue
        out.append(g)
    return tuple(out)


def parse_qasm_gates(
    text: str, decompose: bool = True, max_gates: int | None = None
) -> tuple[list[Gate], int]:
    """Parse QASM2 body into gate tuples on global qubit indices 0..total_q-1.

    Non-unitary lines (measure, barrier, reset, classical ops) are skipped; custom
    opaque definitions outside the main body are ignored. If max_gates is set,
    stops collecting once that many unitary gate applications are collected.
    """
    # Qiskit high-fidelity parser for custom gate definitions; fast parser otherwise with zero-silent-drop fallback.
    if "gate " in text or "opaque " in text:
        try:
            return _parse_via_qiskit(text, decompose=decompose, max_gates=max_gates)
        except Exception:
            pass
    try:
        return _parse_qasm_fast_body(text, decompose=decompose, max_gates=max_gates)
    except _FastPathFallback:
        return _parse_via_qiskit(text, decompose=decompose, max_gates=max_gates)


def _parse_qasm_fast_body(
    text: str, decompose: bool = True, max_gates: int | None = None
) -> tuple[list[Gate], int]:
    regs: dict[str, tuple[int, int]] = {}
    next_q = 0
    raw: list[tuple[str, list[int], tuple[float, ...]]] = []
    stopped = False
    for raw_line in text.splitlines():
        line = raw_line.split("//", 1)[0].strip()
        if (
            not line
            or line.startswith("OPENQASM")
            or line.startswith("include")
            or line.startswith("gate ")
            or line.startswith("opaque")
        ):
            continue
        m = _QREG_LINE.match(line)
        if m:
            rname, size = m.group(1), int(m.group(2))
            regs[rname] = (next_q, size)
            next_q += size
            continue
        gm = _GATE_LINE.match(line)
        if not gm:
            if line.startswith(("creg ", "}")):
                continue
            raise _FastPathFallback(f"unparsed line: {line[:60]}")
        name, argstr, opstr = gm.group(1).lower(), gm.group(2), gm.group(3)
        if name in ("measure", "barrier", "reset", "if", "creg", "id"):
            continue
        angles: list[float] = []
        if argstr:
            try:
                angles = [eval_expr(a) for a in _split_operands(argstr)]
            except Exception as exc:
                raise _FastPathFallback(str(exc)) from exc
        operands = _split_operands(opstr)
        op_lists: list[list[int]] = []
        bad = False
        for op in operands:
            if "[" in op:
                rm = re.match(r"^([a-zA-Z_][a-zA-Z0-9_]*)\[(\d+)\]$", op.strip())
                if not rm or rm.group(1) not in regs:
                    bad = True
                    break
                off, _sz = regs[rm.group(1)]
                op_lists.append([off + int(rm.group(2))])
            else:
                if op not in regs:
                    bad = True
                    break
                off, sz = regs[op]
                op_lists.append([off + i for i in range(sz)])
        if bad or not op_lists:
            raise _FastPathFallback(f"bad operands: {opstr}")
        # Broadcast register-wide operations.
        max_len = max(len(l) for l in op_lists)
        if max_len == 1:
            combos = [tuple(l[0] for l in op_lists)]
        else:
            combos = [
                tuple(l[i] if len(l) > 1 else l[0] for l in op_lists)
                for i in range(max_len)
            ]
        for qs in combos:
            if len(set(qs)) != len(qs):
                continue
            raw.append((name, list(qs), tuple(angles)))
        if max_gates is not None and len(raw) >= max_gates:
            raw = raw[:max_gates]
            stopped = True
            break
    out: list[Gate] = []
    for name, qs, angs in raw:
        ang0 = angs[0] if angs else None
        if not decompose:
            out.append(make_gate(name, qs, ang0))
            continue
        try:
            out.extend(to_core_gate(name, qs, ang0, angles=angs if angs else None))
        except Exception as exc:
            raise _FastPathFallback(f"decomp failed {name}: {exc}") from exc
    return out, next_q


class _FastPathFallback(Exception):
    pass


def _parse_via_qiskit(
    text: str, decompose: bool = True, max_gates: int | None = None
) -> tuple[list[Gate], int]:
    """High-fidelity Qiskit QASM2 parser path: custom gates, u3/u2/u, trig expressions all preserved."""
    from qiskit import qasm2

    try:
        qc = qasm2.loads(text)
    except Exception:
        # Retry adding qelib1 include when omitted, or wrapping bare body in a single QASM2 header.
        import re as _re

        attempts = []
        if 'include "qelib1.inc"' not in text and "OPENQASM" in text:
            attempts.append(
                _re.sub(
                    r"(OPENQASM\s+2\.0\s*;)",
                    r'\1\ninclude "qelib1.inc";',
                    text,
                    count=1,
                )
            )
        if "OPENQASM" not in text:
            qregs = set(_re.findall(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*\[\s*\d+\s*\]", text))
            if qregs:
                hdr = ["OPENQASM 2.0;", 'include "qelib1.inc";']
                for rn in sorted(qregs):
                    mx = max(
                        int(m.group(1))
                        for m in _re.finditer(
                            _re.escape(rn) + r"\s*\[\s*(\d+)\s*\]", text
                        )
                    )
                    hdr.append(f"qreg {rn}[{mx + 1}];")
                attempts.append("\n".join(hdr) + "\n" + text)
        last_exc = None
        for t_try in attempts:
            try:
                qc = qasm2.loads(t_try)
                break
            except Exception as e2:
                last_exc = e2
        else:
            raise (
                last_exc if last_exc is not None else RuntimeError("QASM2 parse failed")
            )
    for inst in qc.data:
        if (
            inst.operation.name == "reset"
            or getattr(inst.operation, "condition", None) is not None
        ):
            raise ValueError(f"non-unitary instruction {inst.operation.name} in QASM")
    n = qc.num_qubits
    if decompose:
        low = transpile(qc, basis_gates=["h", "x", "rz", "cx"], optimization_level=0)
    else:
        low = qc
    out: list[Gate] = []
    for inst in low.data:
        nm = inst.operation.name
        if nm in ("measure", "barrier", "delay"):
            continue
        qs = tuple(low.find_bit(b).index for b in inst.qubits)
        if nm in ("h", "x", "cx"):
            out.append(make_gate(nm, qs, None))
        elif nm == "rz":
            ang = canon_angle(float(inst.operation.params[0]))
            if ang != 0.0:
                out.append(make_gate("rz", qs, ang))
        else:
            if decompose:
                raise ValueError(f"lowering left gate {nm}")
            out.append(
                make_gate(
                    nm,
                    qs,
                    float(inst.operation.params[0]) if inst.operation.params else None,
                )
            )
        if max_gates is not None and len(out) >= max_gates:
            out = out[:max_gates]
            break
    return out, n


def qreg_num_qubits(text: str) -> int:
    total = 0
    for line in text.splitlines():
        m = _QREG_LINE.match(line.split("//", 1)[0].strip())
        if m:
            total += int(m.group(2))
    return total


def emit_qasm(gates: Sequence[Gate], n: int) -> str:
    lines = ["OPENQASM 2.0;", 'include "qelib1.inc";', f"qreg q[{n}];"]
    for name, qs, ang in gates:
        if name == "rz":
            lines.append(f"rz({ang:.17g}) q[{qs[0]}];")
        elif name == "cx":
            lines.append(f"cx q[{qs[0]}],q[{qs[1]}];")
        elif len(qs) == 1 and name in ("h", "x", "y", "z", "s", "sdg", "t", "tdg"):
            lines.append(f"{name} q[{qs[0]}];")
        elif name in ("rx", "ry", "rz") and len(qs) == 1:
            lines.append(f"{name}({ang:.17g}) q[{qs[0]}];")
        elif name in ("cz", "cp", "swap") and len(qs) == 2:
            if name in ("cp",) and ang is not None:
                lines.append(f"cp({ang:.17g}) q[{qs[0]}],q[{qs[1]}];")
            else:
                lines.append(f"{name} q[{qs[0]}],q[{qs[1]}];")
        else:
            raise ValueError(f"Cannot emit gate {name} {qs} {ang}")
    return "\n".join(lines) + "\n"


def qc_from_gates(gates: Sequence[Gate], n: int) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for name, qs, ang in gates:
        if name == "rz":
            qc.rz(float(ang), qs[0])
        elif name == "cx":
            qc.cx(qs[0], qs[1])
        elif name == "h":
            qc.h(qs[0])
        elif name == "x":
            qc.x(qs[0])
        elif name == "rx":
            qc.rx(float(ang), qs[0])
        elif name == "ry":
            qc.ry(float(ang), qs[0])
        elif name == "s":
            qc.s(qs[0])
        elif name == "t":
            qc.t(qs[0])
        elif name == "sdg":
            qc.sdg(qs[0])
        elif name == "tdg":
            qc.tdg(qs[0])
        elif name == "z":
            qc.z(qs[0])
        elif name == "y":
            qc.y(qs[0])
        elif name == "cz":
            qc.cz(qs[0], qs[1])
        elif name == "swap":
            qc.swap(qs[0], qs[1])
        else:
            raise ValueError(f"Unsupported gate in qc_from_gates: {name}")
    return qc


def circuit_to_core_gates(qc: QuantumCircuit) -> tuple[list[Gate], int]:
    clean = QuantumCircuit(qc.num_qubits)
    for item in qc.data:
        iname = item.operation.name
        if iname in ("measure", "barrier", "reset", "delay"):
            continue
        qs = [qc.find_bit(q).index for q in item.qubits]
        op = item.operation
        try:
            clean.append(op, qs)
        except Exception:
            continue
    tqc = transpile(clean, basis_gates=["h", "x", "rz", "cx"], optimization_level=0)
    out: list[Gate] = []
    for item in tqc.data:
        iname = item.operation.name
        if iname in ("barrier", "measure"):
            continue
        qs = tuple(tqc.find_bit(q).index for q in item.qubits)
        ang = float(item.operation.params[0]) if item.operation.params else None
        g = make_gate(iname, qs, ang)
        if iname == "rz" and g[2] == 0.0:
            continue
        out.append(g)
    return out, qc.num_qubits
