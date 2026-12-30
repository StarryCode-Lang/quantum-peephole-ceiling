"""Tests for cleaned parametric rules, engine parameter binding, RHS RPN eval and unitary soundness."""
from __future__ import annotations

import math
import struct
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.engine.rules import expr_to_tokens, load_discovered_rules
from src.engine.search import EngineSession
from src.rules_discovery.param_generalize import simulate_dephased

ROOT = Path(__file__).resolve().parents[1]
PARAM_JSON = ROOT / "data" / "discovered_rules" / "parametric_rules.json"


def _eval_rpn(toks, src_vals):
    stack = []
    for kind, payload in toks:
        if kind == 0:
            stack.append(float(src_vals[payload]))
        elif kind == 1:
            stack.append(struct.unpack("<d", struct.pack("<Q", payload & 0xFFFFFFFFFFFFFFFF))[0])
        elif kind == 2:
            b = stack.pop(); stack[-1] += b
        elif kind == 3:
            b = stack.pop(); stack[-1] -= b
        elif kind == 4:
            b = stack.pop(); stack[-1] *= b
        elif kind == 5:
            stack[-1] = -stack[-1]
        elif kind == 6:
            b = stack.pop(); stack[-1] /= b
        else:
            raise AssertionError(f"unexpected token kind {kind}")
    assert len(stack) == 1
    return stack[0]


def _lhs_param_names(r):
    out = []
    for op in r["lhs"]:
        p = op.get("param")
        if p is not None and p not in out:
            out.append(p)
    return out


def _qc_unitary(nq, ops, tmap=None, binding=None):
    qc = QuantumCircuit(nq)
    for op in ops:
        nm = op["name"]
        qs = list(op["qubits"])
        if nm == "rz":
            prm = op.get("param")
            if tmap is not None and prm in tmap:
                th = tmap[prm]
            elif tmap is not None and prm in (binding or {}):
                th = _eval_simple_linear(binding[prm], tmap)
            else:
                th = float(op.get("angle") or 0.0)
            qc.rz(th, qs[0])
        elif nm == "cx":
            qc.cx(*qs)
        elif nm == "x":
            qc.x(*qs)
        elif nm == "h":
            qc.h(*qs)
        else:
            raise ValueError(nm)
    return Operator(qc).data


def _eval_simple_linear(expr: str, tmap: dict[str, float]) -> float:
    # Test-only AST whitelist evaluation
    import ast
    tree = ast.parse(expr, mode="eval")

    def rec(n):
        if isinstance(n, ast.Expression):
            return rec(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name) and n.id in tmap:
            return float(tmap[n.id])
        if isinstance(n, ast.Name) and n.id == "pi":
            return math.pi
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = rec(n.left), rec(n.right)
            if isinstance(n.op, ast.Add): return a + b
            if isinstance(n.op, ast.Sub): return a - b
            if isinstance(n.op, ast.Mult): return a * b
            return a / b
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -rec(n.operand)
        raise ValueError(ast.dump(n))

    return float(rec(tree))


def _proj_overlap(u0, u1):
    return float(abs(np.trace(u0.conj().T @ u1)) / u0.shape[0])


@pytest.fixture(scope="module")
def param_data():
    import json
    return json.loads(PARAM_JSON.read_text(encoding="utf-8"))


def test_cleaned_param_rules_load_and_rpn_compile(param_data):
    rules = param_data["rules"]
    assert len(rules) >= 700  # cleaned library (824 before cleaning if all pass)
    loaded = load_discovered_rules(rules)
    assert len(loaded) == len(rules)
    # All 824 pass audit -> original fields preserved plus independent audit block
    assert "independent_audit" in param_data["summary"]

    rng = np.random.default_rng(1234)
    for r in rules[::7]:
        lp = _lhs_param_names(r)
        slots = {p: i for i, p in enumerate(lp)}
        for lbl, expr in (r.get("parameter_binding") or {}).items():
            toks = expr_to_tokens(expr, slots)
            for _ in range(5):
                t = rng.uniform(-10, 10, size=len(lp))
                tmap = {p: float(t[i]) for i, p in enumerate(lp)}
                got = _eval_rpn(toks, t)
                exp = _eval_simple_linear(expr, tmap)
                assert abs(got - exp) < 1e-12


def test_expr_compiler_supports_linear_syntax_variants():
    slots = {"t0": 0, "t1": 1}
    samples = {
        "t0 - t1 + 1.5707963267948966": lambda a, b: a - b + 1.5707963267948966,
        "-2*t0 + 0.5*t1": lambda a, b: -2 * a + 0.5 * b,
        "t0/2 - t1 + pi": lambda a, b: a / 2 - b + math.pi,
        "0.0": lambda a, b: 0.0,
    }
    for expr, fn in samples.items():
        toks = expr_to_tokens(expr, slots)
        for a, b in ((0.3, -1.7), (2.2, 0.9), (-4.1, 3.3)):
            assert abs(_eval_rpn(toks, [a, b]) - fn(a, b)) < 1e-12
    toks_d = expr_to_tokens({"t0": 2, "t1": -3}, slots)
    assert abs(_eval_rpn(toks_d, [0.5, 1.0]) - (2 * 0.5 - 3 * 1.0)) < 1e-12


def test_simulate_dephased_cx_is_unitary_and_matches_qiskit():
    u = simulate_dephased([("cx", (0, 1), None, None)], 2)
    assert np.allclose(u.conj().T @ u, np.eye(4), atol=1e-12)
    qc = QuantumCircuit(2)
    qc.cx(0, 1)
    uq = Operator(qc).data
    assert np.allclose(u, uq, atol=1e-12)


def test_lhs_repeated_label_strict_equality_and_rhs_angles(param_data):
    # Find a parametric rule with a repeated LHS label and cost reduction for unambiguous selection
    chosen = None
    for r in param_data["rules"]:
        cnt = {}
        for op in r["lhs"]:
            if op.get("param"):
                cnt[op["param"]] = cnt.get(op["param"], 0) + 1
        if any(v >= 2 for v in cnt.values()) and len(r["rhs"]) < len(r["lhs"]):
            chosen = r
            break
    assert chosen is not None
    pr = load_discovered_rules([chosen])[0]
    lp = _lhs_param_names(chosen)
    rng = np.random.default_rng(77)
    t = rng.uniform(-2.5, 2.5, size=len(lp))
    tmap = {p: float(t[i]) for i, p in enumerate(lp)}
    lhs_g = []
    for op in chosen["lhs"]:
        a = tmap[op["param"]] if op.get("param") in tmap else (float(op["angle"]) if op.get("angle") is not None else None)
        lhs_g.append({"name": op["name"], "qubits": list(op["qubits"]), "angle": a})

    sess = EngineSession(rules=[pr], include_pair=False, commutation_mode="none")
    try:
        r_eq = sess.search(lhs_g, num_qubits=chosen["num_qubits"], method="bfs", horizon=1, max_expansions=10000)
        assert r_eq.best_cost < r_eq.initial_cost
        assert _proj_overlap(_qc_unitary(chosen["num_qubits"], lhs_g, tmap, chosen.get("parameter_binding")),
                             _qc_unitary(chosen["num_qubits"], [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in r_eq.best_gates])) >= 1 - 1e-9

        # Perturb second occurrence of a repeated label by +0.37 -> must NOT match
        rep_lbl = next(p for p in lp if sum(1 for op in chosen["lhs"] if op.get("param") == p) >= 2)
        seen = False
        bad = [dict(g) for g in lhs_g]
        for i, op in enumerate(chosen["lhs"]):
            if op.get("param") == rep_lbl:
                if not seen:
                    seen = True
                else:
                    bad[i]["angle"] += 0.37
                    break
        r_neq = sess.search(bad, num_qubits=chosen["num_qubits"], method="bfs", horizon=1, max_expansions=10000)
        assert not any(st["rule_id"] == pr.rule_id for st in r_neq.path)
        assert r_neq.best_cost == r_neq.initial_cost

        # Modulo-2pi equality IS accepted by engine angles_equal (consistent with constant global phase audit)
        bad2 = [dict(g) for g in lhs_g]
        seen = False
        for i, op in enumerate(chosen["lhs"]):
            if op.get("param") == rep_lbl:
                if not seen:
                    seen = True
                else:
                    bad2[i]["angle"] += 2.0 * math.pi
                    break
        r_mod = sess.search(bad2, num_qubits=chosen["num_qubits"], method="bfs", horizon=1, max_expansions=10000)
        assert r_mod.best_cost < r_mod.initial_cost
    finally:
        sess.close()


def test_rhs_linear_combination_emitted_by_rust_matches_ast(param_data):
    # Pick diverse rules with negative coefficients, constant offsets, K>=2 and cx/h structure
    neg_rules, const_rules, k3_rules = [], [], []
    for r in param_data["rules"]:
        lp = _lhs_param_names(r)
        has_neg = False
        has_const = False
        for expr in (r.get("parameter_binding") or {}).values():
            if "-" in str(expr):
                has_neg = True
        for expr in (r.get("parameter_binding") or {}).values():
            import re
            nums = re.findall(r"\(\d\.\d+e?-?\d*\)|\d+\.\d+", str(expr))
            if nums:
                has_const = True
        if has_neg and len(neg_rules) < 8 and len(r["rhs"]) < len(r["lhs"]):
            neg_rules.append(r)
        if has_const and len(const_rules) < 8 and len(r["rhs"]) < len(r["lhs"]):
            const_rules.append(r)
        if r["n_parameters"] == 3 and len(k3_rules) < 8 and len(r["rhs"]) < len(r["lhs"]):
            k3_rules.append(r)
    pool = {r["id"]: r for r in (neg_rules + const_rules + k3_rules)}
    assert len(pool) >= 10
    rng = np.random.default_rng(4242)
    for r in pool.values():
        lp = _lhs_param_names(r)
        t = rng.uniform(-3.0, 3.0, size=len(lp))
        tmap = {p: float(t[i]) for i, p in enumerate(lp)}
        lhs_g = []
        for op in r["lhs"]:
            a = tmap[op["param"]] if op.get("param") in tmap else (float(op["angle"]) if op.get("angle") is not None else None)
            lhs_g.append({"name": op["name"], "qubits": list(op["qubits"]), "angle": a})
        pr = load_discovered_rules([r])[0]
        sess = EngineSession(rules=[pr], include_pair=False, commutation_mode="none")
        try:
            res = sess.search(lhs_g, num_qubits=r["num_qubits"], method="bfs", horizon=1, max_expansions=10000)
        finally:
            sess.close()
        assert res.best_cost < res.initial_cost
        out_ops = [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in res.best_gates]
        ov = _proj_overlap(_qc_unitary(r["num_qubits"], r["lhs"], tmap, r.get("parameter_binding")),
                           _qc_unitary(r["num_qubits"], out_ops))
        assert ov >= 1 - 1e-9


def test_param_rules_20_random_angles_operator_and_constant_phase(param_data):
    # Stratified sample of 36 rules across n_parameters and with/without cx
    rng = np.random.default_rng(2026)
    pool = list(param_data["rules"])
    picks = []
    for k in (1, 2, 3):
        sub = [r for r in pool if r["n_parameters"] == k]
        idxs = rng.choice(len(sub), size=min(12, len(sub)), replace=False)
        picks.extend(sub[int(i)] for i in idxs)
    checked = 0
    for r in picks:
        nq = r["num_qubits"]
        lp = _lhs_param_names(r)
        t0 = rng.uniform(-3, 3, size=len(lp))
        tmap0 = {p: float(t0[i]) for i, p in enumerate(lp)}
        u0 = _qc_unitary(nq, r["lhs"], tmap0, r.get("parameter_binding"))
        v0 = _qc_unitary(nq, r["rhs"], tmap0, r.get("parameter_binding"))
        tr0 = np.trace(u0.conj().T @ v0) / (2 ** nq)
        assert abs(tr0) >= 1.0 - 1e-9
        phi0 = np.angle(tr0)
        for _ in range(20):
            tj = rng.uniform(-20, 20, size=len(lp))
            tmapj = {p: float(tj[i]) for i, p in enumerate(lp)}
            uj = _qc_unitary(nq, r["lhs"], tmapj, r.get("parameter_binding"))
            vj = _qc_unitary(nq, r["rhs"], tmapj, r.get("parameter_binding"))
            tr = np.trace(uj.conj().T @ vj) / (2 ** nq)
            assert abs(tr) >= 1.0 - 1e-9
            assert abs(np.angle(np.exp(1j * (np.angle(tr) - phi0)))) < 1e-8
        checked += 1
    assert checked == 36


def test_parametric_rules_in_search_produce_unitarily_equivalent_circuits(param_data):
    # Search with a subset of param rules on windows built from LHS patterns; all best paths must be unitarily equivalent
    sub = param_data["rules"][:40]
    prules = load_discovered_rules(sub)
    sess = EngineSession(rules=prules, include_pair=False, commutation_mode="none")
    rng = np.random.default_rng(99)
    try:
        n_checked = 0
        for i, r in enumerate(sub):
            lp = _lhs_param_names(r)
            t = rng.uniform(-3.0, 3.0, size=len(lp))
            tmap = {p: float(t[j]) for j, p in enumerate(lp)}
            lhs_g = []
            for op in r["lhs"]:
                a = tmap[op["param"]] if op.get("param") in tmap else (float(op["angle"]) if op.get("angle") is not None else None)
                lhs_g.append({"name": op["name"], "qubits": list(op["qubits"]), "angle": a})
            res = sess.search(lhs_g, num_qubits=r["num_qubits"], method="beam", horizon=6, max_expansions=20000, time_budget_s=None, beam_width=16)
            out_ops = [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in res.best_gates]
            ov = _proj_overlap(_qc_unitary(r["num_qubits"], r["lhs"], tmap, r.get("parameter_binding")),
                               _qc_unitary(r["num_qubits"], out_ops))
            assert ov >= 1 - 1e-9
            n_checked += 1
        assert n_checked == 40
    finally:
        sess.close()
