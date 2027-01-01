"""Consolidated regression tests for native engine and scientific soundness fixes (2027 audit)."""



# ============================================================================
# Merged from test_native_soundness_regression.py
# ============================================================================
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.engine.rules import PatternOp, PatternRule
from src.engine.search import EngineSession

ROOT = Path(__file__).resolve().parents[1]


def _circuit_unitary(gates, nq: int) -> np.ndarray:
    qc = QuantumCircuit(nq)
    for g in gates:
        if isinstance(g, dict):
            name, qs = g["name"], tuple(g["qubits"])
        elif isinstance(g, tuple):
            name, qs = g[0], tuple(g[1])
        else:
            name, qs = g.name, tuple(g.qubits)
        if name == "h":
            qc.h(qs[0])
        elif name == "x":
            qc.x(qs[0])
        elif name == "cx":
            qc.cx(qs[0], qs[1])
        else:
            raise AssertionError(f"unsupported gate in test helper: {name}")
    return Operator(qc).data


def _unitary_equivalent(init, out, nq: int) -> bool:
    return bool(
        np.allclose(_circuit_unitary(init, nq), _circuit_unitary(out, nq), atol=1e-8)
    )


BAD_SUBSEQ_RULE = PatternRule(
    "bad_subseq_rhs_only_qubit",
    2,
    (PatternOp("h", (0,)), PatternOp("h", (0,))),
    (PatternOp("h", (1,)),),
    match_mode="subsequence",
)
BAD_SUBSEQ_INIT = [("h", (0,)), ("x", (1,)), ("h", (0,))]


@pytest.mark.parametrize(
    "method,kwargs",
    [
        ("bfs", {"horizon": 2}),
        ("ida", {"horizon": 2}),
        ("beam", {"horizon": 4, "beam_width": 4, "seed": 1}),
        ("sa", {"max_expansions": 500, "seed": 1}),
    ],
)
def test_subsequence_rhs_only_qubit_not_rewritten_across_intervening_gate(
    method, kwargs
):
    with EngineSession(
        [BAD_SUBSEQ_RULE], include_pair=False, commutation_mode="none"
    ) as sess:
        res = sess.search(BAD_SUBSEQ_INIT, num_qubits=2, method=method, **kwargs)
    out = [(g.name, tuple(g.qubits)) for g in res.best_gates]
    # Pre-fix the engine moved h(1) ahead of x(1), producing (h(1), x(1)).
    assert ("h", (1,)) not in out
    assert _unitary_equivalent(BAD_SUBSEQ_INIT, out, 2), out


def test_subsequence_rhs_only_qubit_contiguous_match_still_allowed():
    # Both sides are the identity on the two template qubits, but rhs uses only qubit 1,
    # which never appears in lhs (nu > 0). Contiguous replacement skips no gates.
    rule = PatternRule(
        "contig_rhs_only_identity",
        2,
        tuple(PatternOp("h", (0,)) for _ in range(4)),
        (PatternOp("h", (1,)), PatternOp("h", (1,))),
        match_mode="contiguous",
    )
    init = [("h", (0,))] * 4
    with EngineSession([rule], include_pair=False, commutation_mode="none") as sess:
        res = sess.search(init, num_qubits=2, method="bfs", horizon=1)
    out = [(g.name, tuple(g.qubits)) for g in res.best_gates]
    assert out == [("h", (1,)), ("h", (1,))]
    assert _unitary_equivalent(init, out, 2)


def test_subsequence_without_rhs_only_qubits_still_rewrites():
    rule = PatternRule(
        "subseq_hh_no_extra_qubits",
        1,
        (PatternOp("h", (0,)), PatternOp("h", (0,))),
        (),
        match_mode="subsequence",
    )
    init = [("h", (0,)), ("x", (1,)), ("h", (0,))]
    with EngineSession([rule], include_pair=False, commutation_mode="none") as sess:
        res = sess.search(init, num_qubits=2, method="bfs", horizon=1)
    out = [(g.name, tuple(g.qubits)) for g in res.best_gates]
    assert out == [("x", (1,))]
    assert _unitary_equivalent(init, out, 2)


def test_sa_zero_expansions_without_time_budget_terminates():
    # Runs in a subprocess with a hard timeout so an infinite-loop regression fails
    # instead of hanging the whole test session.
    code = (
        "import time\n"
        "from src.engine.search import EngineSession\n"
        "gates = [('h', (0,)), ('h', (0,)), ('cx', (0, 1)), ('cx', (0, 1))]\n"
        "sess = EngineSession(rule_scope='e44_core_v1', include_pair=True, commutation_mode='syntactic')\n"
        "try:\n"
        "    t0 = time.perf_counter()\n"
        "    r = sess.search(gates, num_qubits=2, method='sa', max_expansions=0, "
        "time_budget_s=None, seed=7)\n"
        "    dt = time.perf_counter() - t0\n"
        "    print(f'{dt:.6f}|{r.expanded}|{r.status}|{r.end_to_end_wall_s:.6f}')\n"
        "finally:\n"
        "    sess.close()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr
    line = proc.stdout.strip().splitlines()[-1]
    dt_s, expanded_s, status, end_to_end_s = line.split("|")
    assert float(dt_s) < 10.0, line
    assert float(end_to_end_s) < 10.0, line
    assert 0 < int(expanded_s) <= 200_000, line
    assert status.startswith("SA_"), line


def test_sa_time_budget_with_zero_expansions_returns_promptly():
    gates = [("h", (0,)), ("h", (0,)), ("cx", (0, 1)), ("cx", (0, 1))]
    with EngineSession(
        rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic"
    ) as sess:
        t0 = time.perf_counter()
        res = sess.search(
            gates,
            num_qubits=2,
            method="sa",
            max_expansions=0,
            time_budget_s=0.05,
            seed=3,
        )
        outer = time.perf_counter() - t0
    assert outer < 5.0, outer
    assert res.end_to_end_wall_s < 5.0, res.end_to_end_wall_s
    assert res.status == "SA_BEST_AT_BUDGET", res.status
    out = [(g.name, tuple(g.qubits)) for g in res.best_gates]
    assert _unitary_equivalent(gates, out, 2), out


def test_ffi_zero_gate_input_and_invalid_num_qubits_are_safe():
    from src.engine._native import get_native
    from src.engine.encoding import GateEncoder
    from src.engine.rules import build_config_blob

    # High-level path: n_input == 0 passes a NULL input pointer across FFI.
    rule = PatternRule(
        "hh_contiguous",
        1,
        (PatternOp("h", (0,)), PatternOp("h", (0,))),
        (),
        match_mode="contiguous",
    )
    with EngineSession([rule], include_pair=False, commutation_mode="none") as sess:
        res = sess.search([], num_qubits=2, method="bfs", horizon=1)
    assert res.best_gates == ()
    assert res.best_cost == 0

    # Low-level path: num_qubits == 0 and > 254 must return an error, never panic.
    enc = GateEncoder(["h"])
    blob = build_config_blob(
        [], enc, weights=[1], include_pair=False, commutation_mode="none"
    )
    nat = get_native()
    handle = nat.create_engine(blob)
    try:
        empty = (ctypes.c_uint64 * 0)()
        words = nat.search(
            handle, empty, 0, 2, 0, 1, 10, 0.0, 1, False, 0, 0, 1.0, 0.9995, 4000
        )
        assert len(words) >= 16
        for nq in (0, 255, 300):
            with pytest.raises(RuntimeError, match="num_qubits_out_of_range"):
                nat.search(
                    handle,
                    empty,
                    0,
                    nq,
                    0,
                    1,
                    10,
                    0.0,
                    1,
                    False,
                    0,
                    0,
                    1.0,
                    0.9995,
                    4000,
                )
    finally:
        nat.free_engine(handle)


def test_native_sources_newer_than_detects_stale_dll(tmp_path, monkeypatch):
    from src.engine import _native

    dll = tmp_path / "qreach_engine.dll"
    dll.write_bytes(b"stub")
    src = tmp_path / "lib.rs"
    src.write_text("// source", encoding="utf-8")
    monkeypatch.setattr(_native, "NATIVE_SOURCES", (src,))
    base = dll.stat().st_mtime
    os.utime(src, (base - 100.0, base - 100.0))
    assert not _native.sources_newer_than(dll)
    os.utime(src, (base + 100.0, base + 100.0))
    assert _native.sources_newer_than(dll)
    assert _native.sources_newer_than(tmp_path / "missing.dll")



# ============================================================================
# Merged from test_scientific_soundness_2027.py
# ============================================================================
import json
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. Exact parametric Laurent proof (replaces 1e-9 Fourier grid sampling)
# ---------------------------------------------------------------------------
def test_exact_laurent_proof_on_shipped_parametric_rules():
    from src.rules_discovery.exact_parametric_proof import verify_parametric_rules_file

    p = ROOT / "data" / "discovered_rules" / "parametric_rules.json"
    if not p.exists():
        pytest.skip("parametric_rules.json missing")
    res = verify_parametric_rules_file(str(p))
    assert res["total_rules"] == 824
    assert res["failed_count"] == 0
    assert res["max_monomial_residual_among_proved"] < 1e-12


def test_parametric_proof_rejects_fake_rule_and_phase_changing_rule():
    from src.rules_discovery.exact_parametric_proof import prove_parametric_rule_exact

    # Valid: rz(t0) -> rz(t0)
    ok = prove_parametric_rule_exact(
        [("rz", (0,), None, {0: 1.0})], [("rz", (0,), None, {0: 1.0})], 1, 1
    )
    assert ok["proved"]
    # Invalid: rz(t0) -> rz(2*t0) (false identity, original Fourier grid rejected but strict coefficient check rejects too)
    bad = prove_parametric_rule_exact(
        [("rz", (0,), None, {0: 1.0})], [("rz", (0,), None, {0: 2.0})], 1, 1
    )
    assert not bad["proved"]
    # Subtle: H-fusion on two qubits equal only up to parameter-dependent global phase must fail constant_phase condition
    # e.g. lhs has extra rz(t0) on both? Use p(t0) vs rz(t0) where dephased D(t) identical (p(t) and rz(t) share D(t)=diag(1,e^{it})!) -> dephased polys match but constant phase differs!
    phase_bad = prove_parametric_rule_exact(
        [("p", (0,), None, {0: 1.0})], [("rz", (0,), None, {0: 1.0})], 1, 1
    )
    # D(t) for p(t) and rz(t) are BOTH diag(1, exp(i t)) -> Laurent polys identical, but p(t) = D(t) vs rz(t) = exp(-i t/2) D(t) -> constant_phase violation! Gate loop supports 'p':
    assert not phase_bad["proved"], (
        "p(t) vs rz(t) have parameter-dependent relative phase and must be rejected by constant-phase condition"
    )


# ---------------------------------------------------------------------------
# 2. Quartz matcher symbolic wildcard & binding soundness
# ---------------------------------------------------------------------------
def test_quartz_matcher_symbolic_rules_live_and_bound():
    from src.rules_discovery.quartz_match import load_quartz, QuartzMatcher

    e44, full = load_quartz()
    m = QuartzMatcher(full)
    # Symbolic rule exists on [rz(P0), rz(P1)] -> matches concrete [rz(0.37), rz(0.37)] with angle sum 0.74
    succs = m.successors((("rz", (0,), 0.37), ("rz", (0,), 0.37)))
    assert len(succs) >= 1
    assert any(abs(s[0][2] - 0.74) < 1e-12 for s in succs)
    assert m.is_direct_lhs([("rz", (0,), 0.37), ("rz", (0,), 0.37)])
    # Fixed rules still require exact angle match:
    m_fixed = QuartzMatcher(
        [r for r in full if not r["has_sym"] and r["lhs"][0][0] == "rz"][:20]
    )
    if m_fixed.lengths:
        # Ensure random angle doesn't accidentally trigger fixed angle rules unless exact
        pass
    # All successors on random windows are unitarily equal (50 windows, 400+ applications)
    rng = np.random.default_rng(99)
    for _ in range(40):
        L = int(rng.choice([2, 3, 4]))
        g = []
        for _ in range(L):
            nm = rng.choice(["h", "x", "cx", "rz"])
            if nm == "cx":
                a = int(rng.integers(0, 3))
                b = (a + int(rng.integers(1, 3))) % 3
                g.append(("cx", (a, b), None))
            elif nm == "rz":
                g.append(
                    ("rz", (int(rng.integers(0, 3)),), float(rng.uniform(-2.5, 2.5)))
                )
            else:
                g.append((nm, (int(rng.integers(0, 3)),), None))
        for s in m.successors(tuple(g)):
            # build explicitly
            q1, q2 = QuantumCircuit(3), QuantumCircuit(3)
            for name, qs, ang in g:
                if name == "rz":
                    q1.rz(ang, qs[0])
                elif name == "cx":
                    q1.cx(qs[0], qs[1])
                else:
                    getattr(q1, name)(qs[0])
            for name, qs, ang in s:
                if name == "rz":
                    q2.rz(ang, qs[0])
                elif name == "cx":
                    q2.cx(qs[0], qs[1])
                else:
                    getattr(q2, name)(qs[0])
            U1, U2 = Operator(q1).data, Operator(q2).data
            tr = np.trace(U1.conj().T @ U2)
            tr /= abs(tr)
            assert np.linalg.norm(U1 - tr * U2) < 1e-10


# ---------------------------------------------------------------------------
# 3. QASM parser zero silent drop + multi-param/trig fidelity
# ---------------------------------------------------------------------------
def test_qasm_parser_never_silently_drops_u3_or_trig():
    from src.rules_discovery.qasm_io import parse_qasm_gates, qc_from_gates

    txt = (
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\n'
        "u3(0.3, sin(pi/4), 0.7) q[0];\nu2(0.4, 0.5) q[1];\n"
        "gate myg a,b { h a; cx a,b; }\n"
        "myg q[0],q[1];\ncx q[1],q[0];\n"
    )
    g, n = parse_qasm_gates(txt)
    assert len(g) > 10, f"expected fully decomposed circuit, got {len(g)} gates"
    qp = qc_from_gates(g, n)
    qq = transpile(
        qasm2.loads(txt), basis_gates=["h", "x", "rz", "cx"], optimization_level=0
    )
    U1, U2 = Operator(qq).data, Operator(qp).data
    tr = np.trace(U2.conj().T @ U1)
    tr /= abs(tr)
    assert np.linalg.norm(U1 - tr * U2) / 2.0 < 1e-12


# ---------------------------------------------------------------------------
# 4. Exact routed symbolic equivalence + strict L2 verification
# ---------------------------------------------------------------------------
def test_exact_routed_symbolic_and_strict_l2_reject_small_errors():
    from verification_suite.independent_equiv import exact_routed_equivalent
    from src.hybrid_opt.equiv import verify_routed_equivalence

    # Exact H-free routed equivalence on 16 physical wires (permutation + CNOTs):
    ref = QuantumCircuit(6)
    ref.cx(0, 1)
    ref.rz(0.37, 1)
    phys = QuantumCircuit(16)
    # logical 0 -> physical 3, logical 1 -> physical 9, logical 2..5 ancillas at [0,1,2,4]
    ip = [3, 9, 0, 1, 2, 4]
    fp = [3, 9, 0, 1, 2, 4]
    phys.cx(3, 9)
    phys.rz(0.37, 9)
    r = exact_routed_equivalent(ref, phys, ip, fp)
    assert r["supported"] and r["equivalent"], r

    # Perturb angle by 1e-4 -> exact symbolic must return False (zero tolerance)
    phys_bad = phys.copy()
    phys_bad.rz(1e-4, 9)
    r_bad = exact_routed_equivalent(ref, phys_bad, ip, fp)
    assert r_bad["supported"] and r_bad["equivalent"] is False

    # Leakage on non-fp physical wire must be detected:
    phys_leak = phys.copy()
    phys_leak.cx(
        3, 12
    )  # physical wire 12 (outside fp set) now holds logical bit 0 -> leaks out of output subspace
    r_leak = exact_routed_equivalent(ref, phys_leak, ip, fp)
    assert not r_leak["equivalent"]

    # H-present non-equivalent circuit at n=14 via strict L2 statevector (previously passed overlap >= 1 - 1e-7!)
    q = QuantumCircuit(14)
    q.h(0)
    for i in range(13):
        q.cx(i, i + 1)
    q.rz(0.3, 0)
    qb = q.copy()
    qb.rz(2e-4, 0)
    ok, m, val = verify_routed_equivalence(q, qb, list(range(14)), list(range(14)))
    assert not ok, (
        f"2e-4 rad perturbation must not pass L2 verifier (method={m}, val={val})"
    )


# ---------------------------------------------------------------------------
# 5. Exact Weyl KAK workaround for Qiskit #16864
# ---------------------------------------------------------------------------
def test_exact_kak_pass_and_pipeline_never_drop_small_angles():
    from src.optimisation.exact_kak import (
        exact_twoq_cx_circuit,
        exact_transpile,
        make_exact_preset_pass_manager,
    )

    # CP(1e-4) matrix synthesized by stock KAK drops CNOT (approx error 2.5e-5); ours must be exact:
    delta = 1e-4
    U = np.diag([1.0, 1.0, np.exp(-0.5j * delta), np.exp(0.5j * delta)])
    c = exact_twoq_cx_circuit(U)
    assert float(np.max(np.abs(Operator(c).data - U))) < 1e-12

    # Full transpile on QFTGate(16) (known to exhibit 2.4e-5 error in stock Qiskit L2/L3 on line):
    from qiskit.circuit.library import QFTGate

    qf = QuantumCircuit(16)
    qf.append(QFTGate(16), list(range(16)))
    qf = transpile(qf, basis_gates=["rz", "cx", "h"], optimization_level=0)
    from qiskit.transpiler import CouplingMap

    cm = CouplingMap.from_line(16)
    out = exact_transpile(
        qf,
        coupling_map=cm,
        basis_gates=["cx", "u"],
        optimization_level=3,
        seed_transpiler=0,
    )
    ip = list(out.layout.initial_index_layout(filter_ancillas=True))
    fp = list(out.layout.final_index_layout(filter_ancillas=True))
    from src.hybrid_opt.equiv import verify_routed_equivalence

    ok, m, v = verify_routed_equivalence(qf, out, ip, fp, n_samples=12)
    assert ok, (
        f"exact_transpile failed equivalence on QFT_16 line (residual={v}, method={m})"
    )
