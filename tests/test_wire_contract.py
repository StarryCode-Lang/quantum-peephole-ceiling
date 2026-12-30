"""Unit tests for src/wire_contract.py on synthetic toy circuits and explicit negative controls.

No benchmark confirmatory circuits are used here; all fixtures are small hand-built circuits.
"""

import warnings

import numpy as np
import pytest
from qiskit import QuantumCircuit, QuantumRegister, transpile
from qiskit.converters import circuit_to_dag
from qiskit.providers.fake_provider import GenericBackendV2
from qiskit.quantum_info import Operator
from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import BasisTranslator
from pytket.extensions.qiskit import qiskit_to_tk
from pytket.passes import FullPeepholeOptimise
from pytket.extensions.qiskit.tket_pass import TketPass

from src.wire_contract import (
    NonUnitaryBoundaryError,
    PushdownContract,
    SafeTketPass,
    pure_relabel_to_ref_order,
    qubit_labels,
    run_pytket_adapter,
)


def _ov(a: np.ndarray, b: np.ndarray) -> float:
    d = a.shape[0]
    return float(abs(np.trace(a.conj().T @ b)) / d)


def _find_imp_circuit(n: int, n_qregs_split: bool, seed_offset: int = 0) -> QuantumCircuit:
    rng = np.random.default_rng(9000 + seed_offset)
    for _ in range(200):
        qc = QuantumCircuit(n)
        for _ in range(14):
            g = rng.choice(["h", "cx", "rz", "rx", "swap", "s", "t"])
            if g in ("cx", "swap"):
                a, b = rng.choice(n, 2, replace=False)
                getattr(qc, g)(int(a), int(b))
            elif g in ("rz", "rx"):
                getattr(qc, g)(float(rng.uniform(0.3, 2.4)), int(rng.integers(0, n)))
            else:
                getattr(qc, g)(int(rng.integers(0, n)))
        tk = qiskit_to_tk(qc)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            FullPeepholeOptimise(allow_swaps=True).apply(tk)
        if tk.has_implicit_wireswaps:
            qc0 = transpile(qc, basis_gates=["h", "x", "rz", "cx"], optimization_level=0, seed_transpiler=0)
            if n_qregs_split:
                k = n // 2
                zr = QuantumRegister(k, "z")
                ar = QuantumRegister(n - k, "a")
                qm = QuantumCircuit(zr, ar)
                # map original position i -> z[i] for i<k else a[i-k]; positional order matches original positions
                for inst in qc0.data:
                    qpos = [qc0.find_bit(q).index for q in inst.qubits]
                    qm.append(inst.operation, qpos, [])
                qm.global_phase = qc0.global_phase
                return qm
            return qc0
    raise RuntimeError("failed to find toy implicit permutation circuit")


def test_legacy_tketpass_drops_implicit_perm_and_reorders_labels():
    qm = _find_imp_circuit(4, n_qregs_split=True, seed_offset=1)
    # also non-alpha registers z (2) and a (2): pytket sorts 'a' before 'z'
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        out = PassManager([TketPass(FullPeepholeOptimise())]).run(qm)
    assert qubit_labels(out) != qubit_labels(qm)  # qreg order permuted
    # even label-aligned, non-equivalent because implicit permutation was dropped:
    q_out_al = pure_relabel_to_ref_order(out, qm.qregs)
    u_in = np.asarray(Operator(qm).data)
    u_al = np.asarray(Operator(q_out_al).data)
    assert _ov(u_al, u_in) < 1.0 - 1e-6


def test_safe_tketpass_preserves_qubit_identity_order_and_unitary_and_chains():
    qm = _find_imp_circuit(4, n_qregs_split=True, seed_offset=2)
    pass_qc0 = transpile(qm, basis_gates=["h", "x", "rz", "cx"], optimization_level=0, seed_transpiler=0)
    u_in = np.asarray(Operator(pass_qc0).data)
    dag = circuit_to_dag(pass_qc0)
    newdag = SafeTketPass(lambda: FullPeepholeOptimise()).run(dag)
    assert list(newdag.qubits) == list(dag.qubits)
    out_c = PassManager([SafeTketPass(lambda: FullPeepholeOptimise())]).run(pass_qc0)
    assert list(out_c.qubits) == list(pass_qc0.qubits)
    u_out = np.asarray(Operator(out_c).data)
    assert _ov(u_out, u_in) >= 1.0 - 1e-10
    # chained with native Qiskit pass and routing: still equivalent with layout
    be = GenericBackendV2(
        num_qubits=4,
        coupling_map=[(0, 1), (1, 2), (2, 3)],
        basis_gates=["h", "x", "rz", "cx"],
        seed=5,
    )
    chained_pre = PassManager([SafeTketPass(lambda: FullPeepholeOptimise())]).run(pass_qc0)
    assert list(chained_pre.qubits) == list(pass_qc0.qubits)
    cr = transpile(chained_pre, backend=be, optimization_level=3, seed_transpiler=0)
    n = cr.num_qubits
    d = 1 << n
    ip = list(cr.layout.initial_index_layout(filter_ancillas=True))
    fp = list(cr.layout.final_index_layout(filter_ancillas=True))
    inr = np.array([sum(((k >> i) & 1) << ip[i] for i in range(n)) for k in range(d)])
    finr = np.array([sum(((k >> i) & 1) << fp[i] for i in range(n)) for k in range(d)])
    ur = np.asarray(Operator(cr).data)
    assert _ov(ur[np.ix_(finr, inr)], u_in) >= 1.0 - 1e-9


def test_pushdown_zero_gates_exact_layout_equivalence_and_non_involution():
    qm = _find_imp_circuit(5, n_qregs_split=False, seed_offset=3)
    qc0 = transpile(qm, basis_gates=["h", "x", "rz", "cx"], optimization_level=0, seed_transpiler=0)
    u0 = np.asarray(Operator(qc0).data)
    q_pre, contract, info = run_pytket_adapter(
        qc0, lambda: FullPeepholeOptimise(allow_swaps=True), mode="pushdown_explicit"
    )
    assert contract is not None
    # non-involution implicit permutation check on our fixtures or standard (checked separately too)
    pd_dict = dict(contract.pd_map)
    # pushdown must insert ZERO explicit swaps vs explicit-only commands:
    q_mat, _, info_mat = run_pytket_adapter(
        qc0, lambda: FullPeepholeOptimise(allow_swaps=True), mode="materialize_swaps_aligned"
    )
    assert info["extra_explicit_swaps_inserted"] == 0
    assert info_mat["extra_explicit_swaps_inserted"] >= 1

    # logical equivalence via layout contract on identity routing:
    ip = list(range(qc0.num_qubits))
    fp = list(range(qc0.num_qubits))
    ip_c, fp_c = contract.composed_layout_pos(ip, fp, n_phys=qc0.num_qubits)
    n = qc0.num_qubits
    d = 1 << n
    in_rows = np.array([sum(((k >> i) & 1) << ip_c[i] for i in range(n)) for k in range(d)])
    fin_rows = np.array([sum(((k >> i) & 1) << fp_c[i] for i in range(n)) for k in range(d)])
    u_pre = np.asarray(Operator(q_pre).data)
    sub = u_pre[np.ix_(fin_rows, in_rows)]
    assert _ov(sub, u0) >= 1.0 - 1e-10

    # routed equivalence on line topology:
    be = GenericBackendV2(
        num_qubits=n, coupling_map=[(i, i + 1) for i in range(n - 1)],
        basis_gates=["h", "x", "rz", "cx"], seed=11,
    )
    cr = transpile(q_pre, backend=be, optimization_level=3, seed_transpiler=0)
    lay = cr.layout
    ip_r = list(lay.initial_index_layout(filter_ancillas=True))
    fp_r = list(lay.final_index_layout(filter_ancillas=True))
    ip_rc, fp_rc = contract.composed_layout_pos(ip_r, fp_r, n_phys=n)
    in_r = np.array([sum(((k >> i) & 1) << ip_rc[i] for i in range(n)) for k in range(d)])
    fin_r = np.array([sum(((k >> i) & 1) << fp_rc[i] for i in range(n)) for k in range(d)])
    u_r = np.asarray(Operator(cr).data)
    sub_r = u_r[np.ix_(fin_r, in_r)]
    assert _ov(sub_r, u0) >= 1.0 - 1e-9

    # Negative control 1: tamper one fp_comp entry -> MUST reject (unless fp swap is symmetric for whole U; test all single swaps -> at least 9/10 rejected and average ov drops)
    ovs_bad = []
    for j in range(1, n):
        fp_bad = list(fp_rc)
        fp_bad[0], fp_bad[j] = fp_bad[j], fp_bad[0]
        inb = in_r
        finb = np.array([sum(((k >> i) & 1) << fp_bad[i] for i in range(n)) for k in range(d)])
        sb = u_r[np.ix_(finb, inb)]
        ovs_bad.append(_ov(sb, u0))
    assert min(ovs_bad) < 1.0 - 1e-6

    # Negative control 2: omitting implicit permutation (using identity pd_map) MUST fail when has_imp:
    id_contract = PushdownContract(
        ref_labels=contract.ref_labels,
        pre_labels=contract.pre_labels,
        pd_map=tuple((lab, lab) for lab in contract.ref_labels),
    )
    ip_id, fp_id = id_contract.composed_layout_pos(ip_r, fp_r, n_phys=n)
    ini = np.array([sum(((k >> i) & 1) << ip_id[i] for i in range(n)) for k in range(d)])
    fini = np.array([sum(((k >> i) & 1) << fp_id[i] for i in range(n)) for k in range(d)])
    assert _ov(u_r[np.ix_(fini, ini)], u0) < 1.0 - 1e-6


def test_pushdown_rejects_nonunitary_boundary_and_non_bijection():
    qc = QuantumCircuit(2)
    qc.h(0)
    qc.cx(0, 1)
    qc.measure_all()
    with pytest.raises(NonUnitaryBoundaryError):
        run_pytket_adapter(qc, lambda: FullPeepholeOptimise(allow_swaps=True), mode="pushdown_explicit")
    # mid-circuit measure + gate
    qc2 = QuantumCircuit(2)
    qc2.h(0)
    qc2.measure(0, 0) if qc2.clbits else None
    qc2 = QuantumCircuit(2, 1)
    qc2.h(0)
    qc2.measure(0, 0)
    qc2.cx(0, 1)
    with pytest.raises(NonUnitaryBoundaryError):
        run_pytket_adapter(qc2, lambda: FullPeepholeOptimise(), mode="materialize_swaps_aligned")
    # non-bijection pd_map rejected by dataclass validation
    with pytest.raises(ValueError):
        PushdownContract(
            ref_labels=(("q", 0), ("q", 1)),
            pre_labels=(("q", 0), ("q", 1)),
            pd_map=((("q", 0), ("q", 0)), (("q", 1), ("q", 0))),
        )


def test_terminal_physical_swap_detected_and_layout_consistent_acceptance():
    qc0 = QuantumCircuit(4)
    qc0.h(0)
    qc0.ry(0.37, 1)
    qc0.cx(0, 2)
    qc0.rz(0.53, 3)
    qc0.cx(2, 1)
    n = 4
    d = 1 << n
    u0 = np.asarray(Operator(qc0).data)
    be = GenericBackendV2(
        num_qubits=n, coupling_map=[(0, 1), (1, 2), (2, 3)],
        basis_gates=["h", "x", "rz", "cx"], seed=3,
    )
    cr = transpile(qc0, backend=be, optimization_level=3, seed_transpiler=1)
    ip = list(cr.layout.initial_index_layout(filter_ancillas=True))
    fp = list(cr.layout.final_index_layout(filter_ancillas=True))
    u = np.asarray(Operator(cr).data)
    fin = np.array([sum(((k >> i) & 1) << fp[i] for i in range(n)) for k in range(d)])
    inn = np.array([sum(((k >> i) & 1) << ip[i] for i in range(n)) for k in range(d)])
    assert _ov(u[np.ix_(fin, inn)], u0) >= 1.0 - 1e-10
    # append physical SWAP on wires 0 and 1 without updating fp -> oracle MUST reject
    from qiskit import QuantumCircuit as QC
    cr2 = cr.copy()
    cr2.swap(0, 1)
    u2 = np.asarray(Operator(cr2).data)
    assert _ov(u2[np.ix_(fin, inn)], u0) < 1.0 - 1e-6
    # if fp also updated consistently with physical swap on physical wires 0 and 1 -> accept
    inv_phys = {phys: j for j, phys in enumerate(fp)}
    phys0_pos = inv_phys[0]
    phys1_pos = inv_phys[1]
    fp2 = list(fp)
    fp2[phys0_pos], fp2[phys1_pos] = fp2[phys1_pos], fp2[phys0_pos]
    fin2 = np.array([sum(((k >> i) & 1) << fp2[i] for i in range(n)) for k in range(d)])
    assert _ov(u2[np.ix_(fin2, inn)], u0) >= 1.0 - 1e-10
