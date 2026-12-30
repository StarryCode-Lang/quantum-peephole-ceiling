"""Self-tests for the Rust native engine (encoding, rules, wire safety, algorithms, memory).

Run: python src/engine/selftest.py
"""
from __future__ import annotations

import ctypes
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

from src.optimisation import certified_landscape as cl
from src.engine import (
    EngineSession,
    PatternOp,
    PatternRule,
    load_discovered_rules,
    materialize_wire_perm,
    pattern_rule_from_generic,
    search_window,
)
from src.engine.encoding import GateEncoder, StateGate, normalize_gates
from src.engine.rules import build_config_blob


def working_set_bytes() -> int | None:
    if not sys.platform.startswith("win"):
        return None
    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [
            (name, ctypes.c_size_t)
            for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                         "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                         "PagefileUsage", "PeakPagefileUsage")
        ]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
    psapi.GetProcessMemoryInfo.restype = ctypes.c_int
    ok = psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return int(pmc.WorkingSetSize) if ok else None


def test_encoding_and_interning() -> None:
    enc = GateEncoder()
    gates = normalize_gates([("h", (0,)), ("cx", (0, 3)), ("rz", (3,), math.pi / 7), ("t", (2,), None)])
    arr = enc.pack_external_array(gates)
    back = enc.decode_external(list(arr))
    assert back == gates, (back, gates)

    # Lossless angle round-trip through native interner (not quantized to pi/256).
    sess = EngineSession(rules=[], include_pair=False, commutation_mode="none")
    weird = [("rz", (0,), math.pi * 0.12345678901234567), ("rz", (0,), math.pi * 0.1234567890123456)]
    r = sess.search(weird, num_qubits=1, method="bfs", horizon=0)
    assert r.best_gates == normalize_gates(weird), "angles must round-trip losslessly"
    sess.close()


def test_wire_perm_safety_and_materialization() -> None:
    bad = {"id": "bad_perm", "num_qubits": 2, "lhs": [{"name": "x", "qubits": [0], "angle": None}],
           "rhs": [{"name": "x", "qubits": [0], "angle": None}], "wire_perm": [1, 0]}
    try:
        pattern_rule_from_generic(bad)
        raise AssertionError("non-identity wire_perm must be rejected")
    except ValueError:
        pass

    # Verify materialize_wire_perm convention directly by simulating basis states.
    for perm in ([1, 0], [2, 0, 1], [1, 2, 0]):
        n = len(perm)
        sw_ops = materialize_wire_perm((), perm)
        st = cl.LandscapeState(n, tuple(StateGate("swap", s.qubits, None) for s in sw_ops))
        u = cl.state_unitary(st)
        for basis in range(1 << n):
            out_vec = u[:, basis]
            out_idx = int(np.argmax(np.abs(out_vec)))
            # Expected: external wire i gets bit originally at wire perm[i].
            expected_bits = [(basis >> perm[i]) & 1 for i in range(n)]
            expected_idx = sum(b << i for i, b in enumerate(expected_bits))
            assert out_idx == expected_idx, (perm, basis, out_idx, expected_idx)


def test_conjugation_and_nonadjacent_rules() -> None:
    # Conjugation rule h;x -> z;h (XH == HZ) as L=h, S=x -> S'=z, R=h (conjugate relation).
    conj = PatternRule("conj_hx_zh", 1, (PatternOp("h", (0,)), PatternOp("x", (0,))),
                       (PatternOp("z", (0,)), PatternOp("h", (0,))))
    sess = EngineSession([conj], include_pair=False, commutation_mode="none")
    r = sess.search([("h", (2,)), ("x", (2,))], num_qubits=3, method="bfs", horizon=2)
    assert cl.semantically_equivalent(r.landscape_state, cl.LandscapeState(3, (StateGate("h", (2,), None), StateGate("x", (2,), None))))

    # Non-adjacent physical qubit mapping: rule on ports (0,1) maps to (3,1).
    # CX(0,1); X(1); CX(0,1) == X(1) because X on target commutes with CX.
    init_st = cl.LandscapeState(2, (StateGate("cx", (0, 1), None), StateGate("x", (1,), None), StateGate("cx", (0, 1), None)))
    end_st = cl.LandscapeState(2, (StateGate("x", (1,), None),))
    assert cl.semantically_equivalent(init_st, end_st)
    rule = PatternRule("cx_x_cx_collapse", 2,
                       (PatternOp("cx", (0, 1)), PatternOp("x", (1,)), PatternOp("cx", (0, 1))),
                       (PatternOp("x", (1,)),))
    s2 = EngineSession([rule], include_pair=False, commutation_mode="none")
    init = [("cx", (3, 1)), ("x", (1,)), ("cx", (3, 1))]
    r2 = s2.search(init, num_qubits=4, method="bfs", horizon=1)
    assert r2.best_gates == (StateGate("x", (1,), None),), r2.best_gates
    assert r2.path and r2.path[0]["location"] == 0
    assert cl.semantically_equivalent(cl.LandscapeState(4, tuple(StateGate(n, q) for n, q in init)), r2.landscape_state)
    s2.close()
    sess.close()


def test_subsequence_safety() -> None:
    # Synthetic lhs [h, x] -> [] (just to test subsequence mechanics on 1-qubit self-inverse pair?)
    # Use sound pair h;h -> [] with subsequence matching across a disjoint gate.
    hh = PatternRule("subseq_hh", 1, (PatternOp("h", (0,)), PatternOp("h", (0,))), (), match_mode="subsequence")
    sess = EngineSession([hh], include_pair=False, commutation_mode="none")
    # h(0), x(1) [disjoint intervening], h(0) -> allowed; h(0), x(0) [overlapping intervening] -> blocked.
    init = [("h", (0,)), ("x", (1,)), ("h", (0,))]
    r = sess.search(init, num_qubits=2, method="bfs", horizon=1, stop_on_escape=True)
    assert r.best_gates == (StateGate("x", (1,), None),), r.best_gates
    init_bad = [("h", (0,)), ("x", (0,)), ("h", (0,))]
    r_bad = sess.search(init_bad, num_qubits=2, method="bfs", horizon=1)
    # Must NOT drop non-adjacent h with overlapping x(0) in between (x != I).
    assert len(r_bad.best_gates) == 3, r_bad.best_gates
    assert cl.semantically_equivalent(r.landscape_state, cl.LandscapeState(2, tuple(StateGate(n, q) for n, q in init)))
    sess.close()


def test_discovered_and_param_rules() -> None:
    data = {"rules": [
        {"id": "d1", "num_qubits": 2, "lhs": [{"name": "h", "qubits": [0], "angle": None}, {"name": "h", "qubits": [0], "angle": None}],
         "rhs": [], "family": "test", "cost_delta": -2},
        {"id": "d2_quartz_style", "num_qubits": 1,
         "source": {"num_qubits": 1, "operations": [{"name": "rz", "qubits": [0], "params": ["P0"]}, {"name": "rz", "qubits": [0], "params": ["P0"]}]},
         "target": {"num_qubits": 1, "operations": [{"name": "rz", "qubits": [0], "params": ["P2"]}]},
         "parameter_binding": {"P2": "2 * P0"}},
    ]}
    rules = load_discovered_rules(data)
    assert len(rules) == 2 and rules[0].family == "test"
    sess = EngineSession(rules, include_pair=False, commutation_mode="none")
    r = sess.search([("rz", (0,), 0.37), ("rz", (0,), 0.37)], num_qubits=1, method="bfs", horizon=1)
    assert r.best_cost == 1
    assert cl.semantically_equivalent(r.landscape_state, cl.LandscapeState(1, tuple(StateGate("rz", (0,), 0.37) for _ in range(2))))
    sess.close()


def test_algorithms_and_weights() -> None:
    gates = [("h", (0,)), ("h", (0,)), ("cx", (0, 1)), ("cx", (0, 1)), ("t", (1,)), ("tdg", (1,))]
    s = EngineSession(rule_scope="e44_core_v1", weights={"cx": 10, "cz": 10}, include_pair=True, commutation_mode="syntactic")
    for m in ("bfs", "beam", "sa", "ida"):
        r = s.search(gates, num_qubits=2, method=m, horizon=6, max_expansions=20000, beam_width=16)
        assert r.best_cost <= r.initial_cost
    assert search_window(gates, num_qubits=2, method="bfs", horizon=3).initial_cost == 6  # default cached session path
    s.close()


def test_memory_stability() -> None:
    s = EngineSession(rule_scope="e44_core_v1", include_pair=True, commutation_mode="syntactic")
    g = [("h", (0,)), ("cx", (0, 1)), ("rz", (1,), 0.4), ("cx", (0, 1)), ("h", (0,))]
    for _ in range(200):
        s.search(g, num_qubits=2, method="bfs", horizon=3, max_expansions=500)
    ws0 = working_set_bytes()
    for i in range(3000):
        r = s.search(g, num_qubits=2, method="bfs", horizon=4, max_expansions=300)
        assert r.status
    ws1 = working_set_bytes()
    s.close()
    if ws0 is not None and ws1 is not None:
        growth_mb = (ws1 - ws0) / (1024 * 1024)
        print(f"[selftest] working set growth over 3000 searches: {growth_mb:.2f} MB")
        assert growth_mb < 64.0, f"possible memory leak: +{growth_mb:.1f} MB"


def main() -> int:
    tests = [
        test_encoding_and_interning,
        test_wire_perm_safety_and_materialization,
        test_conjugation_and_nonadjacent_rules,
        test_subsequence_safety,
        test_discovered_and_param_rules,
        test_algorithms_and_weights,
        test_memory_stability,
    ]
    for t in tests:
        t()
        print(f"[selftest] PASS {t.__name__}", flush=True)
    print(f"[selftest] all {len(tests)} test groups passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
