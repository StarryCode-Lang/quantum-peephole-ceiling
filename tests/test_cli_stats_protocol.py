"""Consolidated tests: qreach CLI, statistics, selector guards and pre-registered benchmark protocol."""



# ============================================================================
# Merged from test_cli_smoke.py
# ============================================================================
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator
from qiskit.transpiler import CouplingMap

from src.cli import build_topology, verify_pair

ROOT = Path(__file__).resolve().parents[1]


def _position_blind_overlap(qa: QuantumCircuit, qb: QuantumCircuit) -> float:
    ua = Operator(qa).data
    ub = Operator(qb).data
    return float(abs(np.trace(ua.conj().T @ ub)) / ua.shape[0])


def test_cli_help_has_no_side_effects(tmp_path: Path) -> None:
    for args in (
        ["--help"],
        ["optimize", "--help"],
        ["benchmark", "--help"],
        ["verify-equiv", "--help"],
        ["search-window", "--help"],
    ):
        proc = subprocess.run(
            [sys.executable, "-m", "src.cli", *args],
            cwd=tmp_path,
            env={**__import__("os").environ, "PYTHONPATH": str(ROOT)},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert proc.returncode == 0, proc.stderr
    assert list(tmp_path.iterdir()) == []


def test_pytket_register_reorder_label_alignment_regression() -> None:
    from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

    from qiskit import QuantumRegister

    qr = QuantumRegister(7, "q")
    ps = QuantumRegister(1, "psi")
    qc = QuantumCircuit(qr, ps)
    for i in range(6):
        qc.cx(qr[i], qr[i + 1])
    qc.h(qr[0])
    qc.rz(0.37, qr[2])
    qc.cx(ps[0], qr[3])
    qc.x(qr[1])

    tk = qiskit_to_tk(qc)
    qc_back = tk_to_qiskit(tk)
    # Register listing order in qc_back should be alphabetical ('psi' before 'q').
    names_back = [r.name for r in qc_back.qregs]
    assert names_back == sorted(names_back)
    # Position-blind raw Operator comparison must fail on non-symmetric input (registers q,psi vs psi,q).
    assert _position_blind_overlap(qc, qc_back) < 0.9
    res = verify_pair(qc, qc_back)
    assert res["equivalent"] is True, res
    assert res["overlap"] > 1.0 - 1e-9

    # Negative control: apply an extra non-trivial gate on a logical qubit.
    qc_bad = qc_back.copy()
    # Find position of q[0] in qc_back and flip it.
    reg_q_back = next(r for r in qc_back.qregs if r.name == "q")
    pos_q0 = qc_back.find_bit(reg_q_back[0]).index
    qc_bad.rz(0.9137, pos_q0)
    res_bad = verify_pair(qc, qc_bad)
    assert res_bad["equivalent"] is False, res_bad


def test_routed_layout_alignment_positive_and_negative() -> None:
    qc = QuantumCircuit(5)
    qc.h(0)
    qc.cx(0, 1)
    qc.rz(0.41, 2)
    qc.cx(2, 4)
    qc.s(3)
    qc.cx(4, 0)
    cm = CouplingMap.from_line(5)
    tqc = transpile(qc, coupling_map=cm, basis_gates=["cx", "h", "x", "rz"], optimization_level=3, seed_transpiler=1)
    res = verify_pair(qc, tqc)
    assert res["method"] == "layout_aligned_unitary_block", res
    assert res["equivalent"] is True and res["overlap"] > 1.0 - 1e-9

    # Position-blind comparison on physical layout often fails; check ours catches tampering.
    fp = list(tqc.layout.final_index_layout(filter_ancillas=True))
    bad = tqc.copy()
    bad.x(fp[0])
    bad_res = verify_pair(qc, bad)
    assert bad_res["equivalent"] is False, bad_res


def test_qiskit_complete_graph_final_layout_permutation_alignment() -> None:
    # Qiskit optimization_level>=2 on complete graph can permute final_layout (zero-SWAP relabel).
    # Position-blind Operator overlap is 0.5, layout-aligned overlap must be 1.0.
    qc = QuantumCircuit(2)
    qc.cx(0, 1)
    qc.cx(1, 0)
    qc.cx(0, 1)
    qc.h(0)
    tc = transpile(qc, basis_gates=["h", "x", "rz", "cx", "s", "t", "cz"], optimization_level=3, seed_transpiler=0)
    assert _position_blind_overlap(qc, tc) < 0.9
    res = verify_pair(qc, tc)
    assert res["equivalent"] is True and res["overlap"] > 1.0 - 1e-12


def test_build_topology_native_basis_and_connectivity() -> None:
    import networkx as nx

    cm, basis, name = build_topology("ibm_heavy_hex", 12)
    assert "ecr" in basis and "heavy_hex" in name
    assert cm is not None
    assert cm.graph.num_nodes() == 12, cm.graph.num_nodes()
    g_undir = nx.Graph()
    g_undir.add_nodes_from(range(12))
    g_undir.add_edges_from(cm.get_edges())
    assert nx.is_connected(g_undir)
    cm_t, basis_t, _ = build_topology("torino", 9)
    assert "cz" in basis_t and cm_t is not None and cm_t.graph.num_nodes() == 9


def test_cli_optimize_qiskit_only_end_to_end(tmp_path: Path) -> None:
    qasm_path = tmp_path / "in.qasm"
    qasm_path.write_text(
        "OPENQASM 2.0;\ninclude \"qelib1.inc\";\nqreg q[4];\n"
        "h q[0]; cx q[0],q[1]; t q[2]; cx q[2],q[3]; rz(0.3) q[1]; h q[3];\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable, "-m", "src.cli", "optimize",
            "--input", str(qasm_path), "--methods", "qiskit_l3",
            "--topology", "line", "--out", str(out_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    assert data["rows"][0]["equiv"]["equivalent"] is True



# ============================================================================
# Merged from test_cli_and_selector_regression.py
# ============================================================================
import json
import csv
from pathlib import Path

from qiskit import QuantumCircuit, transpile

from src.cli import main as cli_main
from src.hybrid_opt.baselines import route_qiskit
from src.hybrid_opt.bqskit_blocks import twoq_kak_cleanup
from src.hybrid_opt.pipelines import _Selector
from src.hybrid_opt.topologies import TopologySpec


def test_kak_cleanup_decomposes_unitary_without_u_basis():
    n = 4
    qc = QuantumCircuit(n)
    qc.h(0); qc.cx(0, 1); qc.rz(0.7, 1); qc.cx(1, 2); qc.rz(0.3, 2); qc.cx(2, 3); qc.h(3)
    cm_edges = [(i, i + 1) for i in range(n - 1)] + [(i + 1, i) for i in range(n - 1)]
    from qiskit.transpiler import CouplingMap

    cm = CouplingMap(cm_edges)
    basis = ["cx", "h", "x", "rz"]  # deliberately no 'u'/'u3'
    spec = TopologySpec(name="line4_test", n_phys=n, coupling_map=cm, basis_gates=basis)
    qr = route_qiskit(qc, spec, 0)
    qr = qr[0] if isinstance(qr, tuple) else qr
    k = twoq_kak_cleanup(qr, spec)
    assert "unitary" not in k.count_ops()
    assert all(inst.operation.name in set(basis) for inst in k.data)

    # Selector must reject un-decomposed unitary candidates and accept native basis ones without NameError
    sel = _Selector(qc, spec)
    fake = qr.copy()
    from qiskit.circuit.library import UnitaryGate
    import numpy as np

    ug = UnitaryGate(np.eye(4, dtype=complex))
    fake.append(ug, [0, 1])
    assert sel.consider(fake, "fake_unitary", list(range(n)), list(range(n))) is False

    ok = sel.consider(qr, "valid_native", *route_qiskit.__globals__["layout_indices"](qr, n))
    assert ok is True


def test_cli_benchmark_real_end_to_end(tmp_path: Path):
    qc = QuantumCircuit(4)
    qc.h(0)
    qc.cx(0, 1)
    qc.rz(0.6, 1)
    qc.cx(1, 2)
    qc.h(3)
    qc.cx(2, 3)
    qasm_path = tmp_path / "c4.qasm"
    from qiskit import qasm2

    qasm2.dump(qc, str(qasm_path))
    entry = {
        "bench_id": "T000",
        "family": "unit_test",
        "num_qubits": 4,
        "num_gates_initial": len(qc.data),
        "cx_count_initial": 2,
        "qasm_file": str(qasm_path),
        "source_class": "synthetic",
    }
    # load_suite_circuit reads entry from benchmark_suite loader; test through main with monkeypatched loader
    import baselines.load_suite as ls

    orig_loader = ls.load_suite_circuit
    ls.load_suite_circuit = lambda e: qc.copy()
    try:
        suite_path = tmp_path / "suite.json"
        suite_path.write_text(json.dumps([entry]), encoding="utf-8")
        out_dir = tmp_path / "bench_out"
        rc = cli_main([
            "benchmark", "--suite", str(suite_path), "--limit", "1",
            "--topologies", "line", "--methods", "phase", "--budget", "2.0",
            "--out", str(out_dir),
        ])
        assert rc == 0
        rows = list(csv.DictReader((out_dir / "benchmark_rows.csv").open(encoding="utf-8")))
        methods = {r["method"] for r in rows}
        assert "qiskit_l3" in methods and "phase" in methods
        for r in rows:
            assert r["equiv_ok"] in ("True", "False")  # populated, never blank
            if r["two_q"] and r["two_q_all_2q_ops"]:
                assert int(r["two_q"]) == int(r["two_q_all_2q_ops"])
        assert (out_dir / "benchmark_summary.json").is_file()
    finally:
        ls.load_suite_circuit = orig_loader



# ============================================================================
# Merged from test_audit_cli_stats.py
# ============================================================================
import argparse
import json
import sys
import types
from pathlib import Path

import numpy as np
import pytest
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from qiskit.transpiler import CouplingMap

from src.benchmarks.stats import compare_methods, exact_sign_test, holm_bonferroni

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# 1. verify_pair: phase-aligned Frobenius criterion rejects tiny rotations
# ---------------------------------------------------------------------------


def test_verify_pair_rejects_rz_1e4_vs_identity_and_accepts_equivalent():
    from src.cli import verify_pair

    qc = QuantumCircuit(2)
    qc.h(0)
    qc.cx(0, 1)
    qc.rz(0.37, 1)
    qc.t(0)
    qc.cx(1, 0)

    ok = verify_pair(qc, qc.copy())
    assert ok["equivalent"] is True, ok
    assert ok["phase_aligned_frobenius_rel_error"] <= 1e-10, ok
    assert ok["overlap"] > 1.0 - 1e-12

    # rz(1e-4) vs identity: old |Tr|/d overlap = 0.99999999875 passed 1e-8; must now be False.
    tiny = qc.copy()
    tiny.rz(1e-4, 0)
    bad_tiny = verify_pair(qc, tiny)
    assert bad_tiny["equivalent"] is False, bad_tiny
    assert bad_tiny["phase_aligned_frobenius_rel_error"] > 1e-10, bad_tiny

    # Ordinary non-equivalent perturbation stays False too.
    big = qc.copy()
    big.rz(1e-3, 0)
    assert verify_pair(qc, big)["equivalent"] is False

    # An exactly equivalent but syntactically different circuit stays True.
    alt = QuantumCircuit(2)
    alt.h(0)
    alt.cx(0, 1)
    alt.rz(0.37, 1)
    alt.t(0)
    alt.cx(1, 0)
    assert verify_pair(qc, alt)["equivalent"] is True

    # 1-qubit direct case (the minimal reproduction).
    a = QuantumCircuit(1)
    a.h(0)
    b = a.copy()
    b.rz(1e-4, 0)
    res = verify_pair(a, b)
    assert res["equivalent"] is False, res


def test_verify_pair_large_n_outside_symbolic_domain_abstains():
    from src.cli import verify_pair

    n = 11
    qa = QuantumCircuit(n)
    for i in range(n):
        qa.h(i)
        qa.rz(0.123, i)
    qb = qa.copy()
    # H + arbitrary rz lies outside the exact phase-polynomial / Clifford symbolic domains and
    # n > max_unitary_qubits: must abstain (None), never True.
    res = verify_pair(qa, qb, max_unitary_qubits=10)
    assert res["equivalent"] is None, res


# ---------------------------------------------------------------------------
# 2. Topology: grid size exact, full topology hybrid spec non-crashing
# ---------------------------------------------------------------------------


def test_build_topology_grid_size_matches_qubits():
    from src.cli import build_topology

    for n in (5, 7, 3):
        cm, basis, name = build_topology("grid", n)
        assert cm is not None
        assert cm.size() == n, (n, cm.size(), name)
        assert cm.graph.num_nodes() == n
        # connectivity of undirected filtered grid
        adj = {i: set() for i in range(n)}
        for u, v in cm.get_edges():
            adj[u].add(v)
            adj[v].add(u)
        seen = {0}
        stack = [0]
        while stack:
            cur = stack.pop()
            for nxt in adj[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        assert len(seen) == n
    cm4, _, _ = build_topology("grid", 4)
    assert cm4.size() == 4  # exact grid unchanged


def test_full_topology_hybrid_spec_and_methods_all_execution(
    tmp_path, monkeypatch, capsys
):
    from src.cli import _hybrid_topology_spec, cmd_optimize, parse_methods

    assert parse_methods("all") == ["qiskit_l3", "tzap", "hybrid", "phase"]
    assert parse_methods("ALL, phase, all") == ["qiskit_l3", "tzap", "hybrid", "phase"]

    # Fake hybrid package (avoids loading/running the real hybrid pipeline in this audit test).
    opt_calls = []

    def fake_optimize(qc, spec, budget_s=0.0, seed=0):
        opt_calls.append(spec)
        return types.SimpleNamespace(
            circuit=qc.copy(),
            initial_layout=list(range(qc.num_qubits)),
            final_layout=list(range(qc.num_qubits)),
            winning_branch="stub",
        )

    fake_pkg = types.ModuleType("src.hybrid_opt")
    fake_pkg.__path__ = [str(ROOT / "src" / "hybrid_opt")]
    fake_pkg.optimize_circuit = fake_optimize
    monkeypatch.setitem(sys.modules, "src.hybrid_opt", fake_pkg)

    def _boom(*args, **kwargs):
        raise RuntimeError("stub verify_routed_equivalence falls back to verify_pair")

    fake_equiv = types.ModuleType("src.hybrid_opt.equiv")
    fake_equiv.verify_routed_equivalence = _boom
    monkeypatch.setitem(sys.modules, "src.hybrid_opt.equiv", fake_equiv)

    # Fake phaseopt package.
    phase_calls = []

    def fake_phase(qc, coupling_map=None, seed=0, budget_s=0.0):
        phase_calls.append(coupling_map)
        return qc.copy()

    fake_phase_pkg = types.ModuleType("src.phaseopt")
    fake_phase_pkg.__path__ = [str(ROOT / "src" / "phaseopt")]
    fake_phase_api = types.ModuleType("src.phaseopt.pass_api")
    fake_phase_api.optimize_phase_blocks = fake_phase
    monkeypatch.setitem(sys.modules, "src.phaseopt", fake_phase_pkg)
    monkeypatch.setitem(sys.modules, "src.phaseopt.pass_api", fake_phase_api)

    # Fake tzap module: identity qasm optimizer.
    fake_tzap = types.ModuleType("tzap")
    fake_tzap.optimize_qasm = lambda qasm_txt: qasm_txt
    monkeypatch.setitem(sys.modules, "tzap", fake_tzap)

    # Direct helper check: cm None (full) constructs a complete graph TopologySpec.
    spec = _hybrid_topology_spec("full", None, None, 4)
    assert spec.n_phys == 4
    assert spec.coupling_map.size() == 4
    assert sorted(spec.basis_gates) == ["cx", "u"]
    assert len(spec.coupling_map.get_edges()) == 12

    qasm_path = tmp_path / "in3.qasm"
    qasm_path.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\n'
        "h q[0];\ncx q[0],q[1];\nt q[2];\ncx q[1],q[2];\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "opt_all"
    rc = cmd_optimize(
        argparse.Namespace(
            input=str(qasm_path),
            methods="all",
            topology="full",
            budget=0.5,
            seed=0,
            keep_measurements=False,
            out=str(out_dir),
        )
    )
    assert rc == 0
    data = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    rows = {r["method"]: r for r in data["rows"]}
    assert {"qiskit_l3", "tzap_o3_routed", "hybrid", "phase"}.issubset(rows.keys()), (
        rows
    )
    for r in rows.values():
        assert "error" not in r, r
        assert "two_q_all_2q_ops" in r and "non_basis_or_off_topology_2q" in r, r
        assert r["equiv"]["equivalent"] is True, r
    assert len(opt_calls) == 1
    assert opt_calls[0].n_phys == 3
    assert opt_calls[0].coupling_map.size() == 3
    assert sorted(opt_calls[0].basis_gates) == ["cx", "u"]
    assert phase_calls == [None]
    _ = capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. 2q gate audit excludes barrier/3q and flags non-basis/off-topology 2q
# ---------------------------------------------------------------------------


def test_two_qubit_count_audit_excludes_barrier_and_flags_non_native():
    from src.cli import audit_two_qubit_ops, count_two_qubit_ops

    qc = QuantumCircuit(3)
    qc.h(0)
    qc.cx(0, 1)
    qc.ccx(0, 1, 2)  # 3q gate must not count as 2q
    qc.barrier()  # spans 3 wires; must not count
    qc.swap(0, 2)  # genuine 2q, not in basis, off line topology
    assert count_two_qubit_ops(qc) == 2

    cm = CouplingMap([(0, 1), (1, 0), (1, 2), (2, 1)])
    audit = audit_two_qubit_ops(qc, ["cx", "h", "x", "rz"], cm)
    assert audit["two_q_all_2q_ops"] == 2
    assert audit["non_basis_or_off_topology_2q"] == 1

    # Un-decomposed unitary 2q gate is counted and flagged as non-basis.
    from qiskit.circuit.library import UnitaryGate

    qc2 = QuantumCircuit(2)
    qc2.append(UnitaryGate(np.eye(4, dtype=complex)), [0, 1])
    audit2 = audit_two_qubit_ops(qc2, ["cx", "h", "rz"], None)
    assert audit2["two_q_all_2q_ops"] == 1
    assert audit2["non_basis_or_off_topology_2q"] == 1


# ---------------------------------------------------------------------------
# 4. verify-equiv: position-only phase polynomial not used when label order differs
# ---------------------------------------------------------------------------


def test_verify_pair_phase_polynomial_eligibility_and_verify_equiv_cli(
    tmp_path, capsys
):
    from src.cli import (
        load_qasm_circuit,
        main as cli_main,
        phase_polynomial_positional_eligible,
    )

    # Same register names but different declaration order -> labels are not position-aligned.
    a = tmp_path / "a.qasm"
    b = tmp_path / "b.qasm"
    a.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nqreg r[1];\n'
        "x q[0];\ncx q[0],q[1];\n",
        encoding="utf-8",
    )
    b.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg r[1];\nqreg q[2];\n'
        "x r[0];\ncx r[0],q[0];\n",
        encoding="utf-8",
    )
    qa = load_qasm_circuit(a)
    qb = load_qasm_circuit(b)
    assert phase_polynomial_positional_eligible(qa, qb) is False
    # Position-wise gate sequences are identical (so old position-only phase polynomial would
    # report True and OR it into a false exit-0), but label-aligned unitaries differ.
    rc = cli_main(["verify-equiv", "--a", str(a), "--b", str(b)])
    payload = json.loads(capsys.readouterr().out)
    assert payload["equivalent"] is False, payload
    assert payload["phase_polynomial_exact"] is None, payload
    assert (
        payload["phase_polynomial_exact_scope"]
        == "skipped_layout_or_label_order_mismatch"
    )
    assert rc == 2

    # Same order -> eligible; equivalent circuits return 0 and report phase_polynomial_exact.
    c = tmp_path / "c.qasm"
    c.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nqreg r[1];\n'
        "x q[0];\ncx q[0],q[1];\n",
        encoding="utf-8",
    )
    qc = load_qasm_circuit(c)
    assert phase_polynomial_positional_eligible(qa, qc) is True
    rc_ok = cli_main(["verify-equiv", "--a", str(a), "--b", str(c)])
    payload_ok = json.loads(capsys.readouterr().out)
    assert rc_ok == 0, payload_ok
    assert payload_ok["phase_polynomial_exact"] is True
    assert payload_ok["phase_polynomial_exact_scope"] == "position_aligned_no_layout"


# ---------------------------------------------------------------------------
# 5. search-window: terminal measure stripped, mid-circuit measure rejected,
#    output verified unitarily, inequivalent output returns non-zero
# ---------------------------------------------------------------------------


def test_search_window_strips_terminal_measure_and_verifies(tmp_path, capsys):
    from src.cli import main as cli_main

    qasm_path = tmp_path / "with_measure.qasm"
    qasm_path.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\ncreg c[3];\n'
        "h q[0];\ncx q[0],q[1];\nt q[1];\ncx q[1],q[2];\nh q[2];\n"
        "measure q -> c;\n",
        encoding="utf-8",
    )
    empty_rules = tmp_path / "empty_rules.json"
    empty_rules.write_text('{"rules": []}', encoding="utf-8")
    rc = cli_main(
        [
            "search-window",
            "--input",
            str(qasm_path),
            "--width",
            "5",
            "--method",
            "bfs",
            "--rules",
            "discovered",
            "--discovered-path",
            str(empty_rules),
            "--budget-states",
            "500",
            "--time-budget",
            "2",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, payload
    assert payload["had_terminal_measurement_stripped"] is True
    assert payload["width"] == 5
    assert payload["verified_unitary_equivalent"] is True, payload
    assert payload["verification_method"] == "operator_phase_aligned_frobenius"
    assert payload["verification_overlap"] > 1.0 - 1e-9


def test_search_window_rejects_mid_circuit_measure(tmp_path, capsys):
    from src.cli import main as cli_main

    qasm_path = tmp_path / "mid_measure.qasm"
    qasm_path.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\ncreg c[2];\n'
        "h q[0];\nmeasure q[0] -> c[0];\nx q[1];\nmeasure q -> c;\n",
        encoding="utf-8",
    )
    rc = cli_main(
        [
            "search-window",
            "--input",
            str(qasm_path),
            "--width",
            "4",
            "--rules",
            "discovered",
            "--discovered-path",
            str(tmp_path / "empty.json"),
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert payload["error"] == "mid_circuit_measure_rejected"


def test_search_window_inequivalent_engine_output_fails_nonzero(
    tmp_path, monkeypatch, capsys
):
    from src.cli import main as cli_main
    import src.engine.search as engine_search

    qasm_path = tmp_path / "simple.qasm"
    qasm_path.write_text(
        'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\ncx q[0],q[1];\n',
        encoding="utf-8",
    )

    def fake_search(gates, rules, **kwargs):
        out = [
            types.SimpleNamespace(name=n, qubits=tuple(qs), angle=ang)
            for (n, qs, ang) in gates
        ]
        # Add an extra X gate: output is not unitarily equivalent to the input window.
        out.append(types.SimpleNamespace(name="x", qubits=(0,), angle=None))
        return types.SimpleNamespace(
            best_gates=tuple(out), to_dict=lambda: {"fake": True}
        )

    monkeypatch.setattr(engine_search, "search_window", fake_search)
    empty_rules = tmp_path / "empty.json"
    empty_rules.write_text('{"rules": []}', encoding="utf-8")
    rc = cli_main(
        [
            "search-window",
            "--input",
            str(qasm_path),
            "--width",
            "2",
            "--rules",
            "discovered",
            "--discovered-path",
            str(empty_rules),
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert rc != 0
    assert payload["verified_unitary_equivalent"] is False, payload


# ---------------------------------------------------------------------------
# 6. benchmark stats: cluster-mean tests, family Holm, rank-biserial
# ---------------------------------------------------------------------------


def test_compare_methods_cluster_aggregation_and_family_holm():
    rng = np.random.default_rng(7)
    n_clusters = 8
    cluster_ids = []
    a_vals = []
    b_vals = []
    for g in range(n_clusters):
        a_mean = 1.0 + 0.05 * g
        b_mean = 1.25 + 0.05 * g  # all cluster-mean differences = -0.25
        for _ in range(2):
            cluster_ids.append(f"circ{g}")
            a_vals.append(a_mean + rng.normal(0, 0.01))
            b_vals.append(b_mean + rng.normal(0, 0.01))
    assert len(a_vals) == 16

    family = [0.01, 0.04, 0.03, 0.5]
    res = compare_methods(
        a_vals,
        b_vals,
        cluster_ids=cluster_ids,
        B=200,
        seed=3,
        family_pvalues=family,
    )
    assert res["n_obs"] == 16
    assert res["n_clusters"] == n_clusters
    assert res["test_unit"] == "cluster_mean"
    # Primary Wilcoxon/sign tests run on the 8 cluster means, not the 16 raw observations.
    assert res["wilcoxon"]["n"] == n_clusters, res["wilcoxon"]
    assert res["sign_test"]["n"] == n_clusters, res["sign_test"]
    assert res["wilcoxon_obs_level_reference_only"]["n"] == 16
    assert res["sign_test_obs_level_reference_only"]["n"] == 16

    # Holm internal to compare_methods only covers its 2 tests.
    expected_internal = holm_bonferroni(
        [res["wilcoxon"]["p_value"], res["sign_test"]["p_value"]], alpha=0.05
    )
    assert np.allclose(
        res["holm_pvalues_wilcoxon_sign"], expected_internal["adjusted_pvalues"]
    )

    # Full-family Holm correction provided by the caller.
    expected_family = holm_bonferroni(family, alpha=0.05)
    assert np.allclose(
        res["family_holm_adjusted_p"], expected_family["adjusted_pvalues"]
    )
    assert res["family_holm_m"] == len(family)

    res_no_family = compare_methods(
        a_vals, b_vals, cluster_ids=cluster_ids, B=100, seed=3
    )
    assert res_no_family["family_holm_adjusted_p"] is None
    assert res_no_family["test_unit"] == "cluster_mean"

    # Without clusters, test unit is observation-level and behavior is backwards compatible.
    res_obs = compare_methods(a_vals[:2], b_vals[:2], B=100, seed=3)
    assert res_obs["test_unit"] == "observation"
    assert res_obs["wilcoxon"]["n"] == 2
    assert "n" in exact_sign_test([1.0, 2.0], [0.0, 1.0])


def test_rank_biserial_formula_and_compare_paired_clusters_fields():
    from src.hybrid_opt.stats import (
        compare_paired_clusters,
        holm_bonferroni as hybrid_holm,
        rank_biserial,
    )

    assert rank_biserial([1.0, 2.0, 3.0]) == pytest.approx(1.0)
    assert rank_biserial([-1.0, -2.0, -3.0]) == pytest.approx(-1.0)
    assert rank_biserial([0.0, 0.0, 0.0]) == pytest.approx(0.0)
    # Zero deltas dropped; ties get average ranks: abs=[1,1,2] -> ranks [1.5,1.5,3]
    # w+ = 1.5 + 3 = 4.5, w- = 1.5 => (4.5 - 1.5) / 6 = 0.5.
    assert rank_biserial([1.0, -1.0, 2.0, 0.0]) == pytest.approx(0.5)

    vals = {f"c{i}": {"ours": 10.0 + i, "base": 12.0 + 1.1 * i} for i in range(10)}
    deltas = [vals[f"c{i}"]["base"] - vals[f"c{i}"]["ours"] for i in range(10)]
    res = compare_paired_clusters(
        vals,
        "ours",
        "base",
        n_boot=300,
        seed=1,
        family_pvalues=[0.01, 0.04, 0.2],
    )
    for key in (
        "n_clusters",
        "ours_mean",
        "base_mean",
        "mean_reduction",
        "W",
        "T",
        "L",
        "bootstrap95_ci_reduction",
        "wilcoxon_p_two_sided",
        "sign_test_p_two_sided",
    ):
        assert key in res, key
    assert res["n_clusters"] == 10
    assert res["rank_biserial"] == pytest.approx(rank_biserial(deltas))
    assert res["rank_biserial_details"]["w_plus"] > 0
    exp = hybrid_holm([0.01, 0.04, 0.2], alpha=0.05)
    assert np.allclose(res["family_holm_adjusted_p"], exp["adjusted_pvalues"])
    assert res["family_holm_m"] == 3



# ============================================================================
# Merged from test_leapfrog_benchmark_protocol.py
# ============================================================================
import base64
import pickle

from qiskit import QuantumCircuit

from verification_suite.leapfrog_benchmark.topology_defs import (
    audit_native_directed,
    make_bench_topology,
)
from verification_suite.leapfrog_benchmark.analyze import build_matrix


def test_exact_n_node_topologies_and_directed_audit():
    for topo_name in ("line", "grid", "ibm_ecr", "ibm_cz"):
        t = make_bench_topology(topo_name, 7)
        assert t.n_phys == 7 and t.coupling_map.size() == 7
        q = QuantumCircuit(7)
        edge = sorted(t.coupling_map.get_edges())[0]
        if "ecr" in t.basis_gates:
            q.ecr(edge[0], edge[1])
        elif "cz" in t.basis_gates:
            q.cz(edge[0], edge[1])
        else:
            q.cx(edge[0], edge[1])
        a = audit_native_directed(q, t)
        assert a["structural_ok"] and a["twoq_native"] == 1
        # Reverse direction must fail directed_ok for ECR (non-symmetric edges)
        q_rev = QuantumCircuit(7)
        if "ecr" in t.basis_gates:
            # find a non-bidirectional edge
            edges = set(t.coupling_map.get_edges())
            one_way = next((e for e in edges if (e[1], e[0]) not in edges), None)
            if one_way is not None:
                q_rev.ecr(one_way[1], one_way[0])
                assert not audit_native_directed(q_rev, t)["directed_ok"]


def test_itt_symmetric_imputation_and_holm():
    B = 12.0
    panel = [{"id": f"c{i}", "logical_cx": 50} for i in range(12)]
    records = []
    for c in panel:
        for t in ("line", "ibm_ecr"):
            records.append(
                {
                    "key": f"{c['id']}|{t}|L3_b5",
                    "id": c["id"],
                    "topo": t,
                    "method": "L3_b5",
                    "completed": True,
                    "ok": True,
                    "structural_ok": True,
                    "twoq_native": 100,
                }
            )
            # Our method wins 5 on 10 circuits, times out on 1 (imputed tie 100), loses 2 on... make mixed
            if c["id"] == "c11":
                records.append(
                    {
                        "key": f"{c['id']}|{t}|H_leapfrog",
                        "id": c["id"],
                        "topo": t,
                        "method": "H_leapfrog",
                        "completed": True,
                        "ok": False,
                        "status": "hard_process_kill_timeout",
                    }
                )
            else:
                records.append(
                    {
                        "key": f"{c['id']}|{t}|H_leapfrog",
                        "id": c["id"],
                        "topo": t,
                        "method": "H_leapfrog",
                        "completed": True,
                        "ok": True,
                        "structural_ok": True,
                        "twoq_native": 95 if int(c["id"][1:]) % 3 != 0 else 103,
                    }
                )
    res = build_matrix(records, panel, B)
    assert res["n_circuit_clusters"] == 12
    assert (
        res["l3b5_failed_units_count"] == 0
        if "l3b5_failed_units_count" in res
        else True
    )
    assert res["hard_integrity_gates"]["l3b5_failed_units_count"] == 0
    s = res["comparisons_itt_cluster_level"]["L3_b5"]
    # Timeouts imputed as 100 so mean reduction uses imputed ties, W/T/L includes that cluster's ties
    assert s["W"] + s["T"] + s["L"] == 12
