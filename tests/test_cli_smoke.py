"""Scientific smoke and regression tests for the rewritten qreach CLI and equivalence checks.

Includes permanent regression coverage for the E141 label-vs-position bug:
pytket's tk_to_qiskit lists registers alphabetically (issue #534 convention), so a
position-blind Operator comparison reports false non-equivalence while our label/layout
aligned check must confirm exact equivalence.
"""

from __future__ import annotations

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
