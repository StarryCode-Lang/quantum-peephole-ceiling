"""Integration tests for newly built scientific modules (engine + discovered rules + benchmarks)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]


def test_discovered_rules_engine_integration_and_soundness() -> None:
    from src.engine import load_discovered_rules, load_quartz_rules, search_window

    p = ROOT / "data" / "discovered_rules" / "verified_rules.json"
    assert p.is_file(), "verified_rules.json must exist"
    disc = load_discovered_rules(str(p))
    assert len(disc) == 4800

    # Independent Operator check on 100 rules spanning different families.
    import json

    raw = json.loads(p.read_text(encoding="utf-8"))["rules"]

    def build(gops, nq):
        qc = QuantumCircuit(nq)
        for op in gops:
            nm, qs, ang = (op["name"], op["qubits"], op.get("angle")) if isinstance(op, dict) else (op[0], op[1], op[2] if len(op) > 2 else None)
            if nm == "rz":
                qc.rz(float(ang), qs[0])
            elif nm in ("h", "x", "s", "t"):
                qc.__getattribute__(nm)(qs[0])
            elif nm == "cx":
                qc.cx(qs[0], qs[1])
        return Operator(qc).data

    for r in raw[::48]:  # ~100 rules
        nq = int(r["num_qubits"])
        ul = build(r["lhs"], nq)
        ur = build(r["rhs"], nq)
        ov = abs(np.trace(ul.conj().T @ ur)) / ul.shape[0]
        assert ov >= 1.0 - 1e-9

    # Combined search soundness on small windows.
    qfull = load_quartz_rules("full")
    rules = qfull + disc[:600]
    rng = np.random.default_rng(11)
    for i in range(8):
        nq = 3
        gates = []
        qc = QuantumCircuit(nq)
        for _ in range(12):
            kind = int(rng.integers(4))
            if kind == 0:
                gates.append(("h", (int(rng.integers(nq)),), None))
            elif kind == 1:
                gates.append(("x", (int(rng.integers(nq)),), None))
            elif kind == 2:
                a, b = rng.choice(nq, 2, replace=False)
                gates.append(("cx", (int(a), int(b)), None))
            else:
                gates.append(("rz", (int(rng.integers(nq)),), float(np.pi / 4)))
        qc = QuantumCircuit(nq)
        for nm, qs, a in gates:
            if nm == "rz":
                qc.rz(a, qs[0])
            elif nm == "cx":
                qc.cx(*qs)
            else:
                qc.__getattribute__(nm)(qs[0])
        res = search_window(gates, rules, method="beam", time_budget_s=0.3, beam_width=32, seed=i)
        out_qc = QuantumCircuit(nq)
        for g in res.best_gates:
            nm = g.name if hasattr(g, "name") else g["name"] if isinstance(g, dict) else g[0]
            qs = tuple(g.qubits) if hasattr(g, "qubits") else tuple(g["qubits"]) if isinstance(g, dict) else tuple(g[1])
            a = g.angle if hasattr(g, "angle") else g.get("angle") if isinstance(g, dict) else g[2]
            if nm == "rz":
                out_qc.rz(a, qs[0])
            elif nm == "cx":
                out_qc.cx(*qs)
            else:
                out_qc.__getattribute__(nm)(qs[0])
        u0 = Operator(qc).data
        u1 = Operator(out_qc).data
        assert u0.shape == u1.shape
        assert abs(np.trace(u0.conj().T @ u1)) / u0.shape[0] >= 1.0 - 1e-9


def test_benchmarks_equivalence_public_api() -> None:
    from src.benchmarks.equivalence import (
        check_logical_equivalence,
        check_phase_polynomial_equivalence,
        check_routed_equivalence,
    )
    from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit
    from qiskit import QuantumRegister

    qr = QuantumRegister(5, "q")
    ps = QuantumRegister(1, "psi")
    qc = QuantumCircuit(qr, ps)
    qc.h(qr[0])
    qc.cx(qr[0], qr[2])
    qc.rz(0.43, ps[0])
    qc.cx(ps[0], qr[4])
    qc_back = tk_to_qiskit(qiskit_to_tk(qc))

    r_log = check_logical_equivalence(qc, qc_back)
    ok_log = r_log.get("equivalent") if isinstance(r_log, dict) else bool(r_log)
    assert ok_log is True

    from qiskit.transpiler import CouplingMap

    cm_tqc = transpile(qc, coupling_map=CouplingMap.from_line(qc.num_qubits), basis_gates=["cx", "h", "x", "rz"], optimization_level=3, seed_transpiler=0)
    r_rt = check_routed_equivalence(qc, cm_tqc)
    ok_rt = r_rt.get("equivalent") if isinstance(r_rt, dict) else bool(r_rt)
    assert ok_rt is True

    # Large-N phase polynomial exact equivalence.
    n = 40
    a = QuantumCircuit(n)
    for i in range(n - 1):
        a.cx(i, i + 1)
        a.rz(np.pi / 4, i)
    b = a.copy()
    b.cx(2, 30)
    b.cx(2, 30)
    assert check_phase_polynomial_equivalence(a, b) is True
    c = a.copy()
    c.rz(np.pi / 8, 10)
    assert check_phase_polynomial_equivalence(a, c) is False
