"""Regression tests for KAK unitary decomposition, selector guards, and real CLI benchmark."""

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
