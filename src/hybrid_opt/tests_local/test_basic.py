"""Local unit tests for hybrid_opt contracts and segment replacement soundness."""

from __future__ import annotations

import numpy as np
from qiskit import QuantumCircuit

from src.hybrid_opt.bqskit_blocks import (
    apply_block_replacement,
    extract_3q_segments,
    twoq_kak_cleanup,
)
from src.hybrid_opt.equiv import (
    native_twoq_count,
    verify_equivalence,
    verify_routed_equivalence,
)
from src.hybrid_opt.logical import canonical_kernel, tzap_logical
from src.hybrid_opt.topologies import ibm_brisbane_20q_spec, line_spec
from src.hybrid_opt.baselines import layout_indices, route_qiskit


def _rand_qc(n: int, m: int, seed: int = 0) -> QuantumCircuit:
    rng = np.random.default_rng(seed)
    qc = QuantumCircuit(n)
    for _ in range(m):
        a, b = rng.choice(n, 2, replace=False)
        qc.cx(int(a), int(b))
        qc.rz(float(rng.uniform(0.1, 2.8)), int(rng.integers(n)))
        qc.h(int(rng.integers(n)))
    return qc


def test_layout_equivalence_and_negative_control() -> None:
    qc = _rand_qc(6, 25, 3)
    t = line_spec(6)
    qr, _ = route_qiskit(qc, t, seed=0)
    ip, fp = layout_indices(qr, 6)
    ok, method, ov = verify_routed_equivalence(qc, qr, ip, fp)
    assert (
        ok and method.startswith("full_unitary") and ov < 1e-10
    )  # ov now reports L2 residual (0 = exact)
    qbad = qr.copy()
    qbad.x(ip[0])
    ok2, _, _ = verify_routed_equivalence(qc, qbad, ip, fp)
    assert not ok2


def test_ibm_statevector_layout_check() -> None:
    qc = _rand_qc(11, 30, 7)
    t = ibm_brisbane_20q_spec()
    qr, _ = route_qiskit(qc, t, seed=1)
    ip, fp = layout_indices(qr, 11)
    ok, method, ov = verify_routed_equivalence(qc, qr, ip, fp)
    assert (
        ok and method.startswith("statevector_samples") and ov < 1e-7
    )  # L2 residual < 1e-7
    qbad = qr.copy()
    qbad.x(0)
    ok2, _, _ = verify_routed_equivalence(qc, qbad, ip, fp)
    assert not ok2


def test_segment_self_replacement_exactness() -> None:
    qc = _rand_qc(5, 45, 11)
    t = line_spec(5)
    qr, _ = route_qiskit(qc, t, seed=2)
    ip, fp = layout_indices(qr, 5)
    segs = extract_3q_segments(qr, t, min_twoq=2, max_segments=20)
    assert len(segs) > 0
    # Replace non-overlapping segments by their OWN seg_qc -> must be identity-equivalent
    chosen = []
    used = set()
    for s in segs:
        if any(p in used for p in s["positions"]):
            continue
        chosen.append(s)
        used.update(s["positions"])
    # Apply sequentially re-extracting to avoid index shifts: test single-block replacements
    for s in chosen[:4]:
        cur = apply_block_replacement(qr, s["positions"], s["S"], s["seg_qc"])
        ok, _, ov = verify_routed_equivalence(qc, cur, ip, fp)
        assert ok, f"self-replacement broke unitary: ov={ov}"


def test_kak_and_canonical_kernel_and_tzap() -> None:
    qc = QuantumCircuit(5)
    qc.h(0)
    qc.cx(0, 1)
    qc.cx(1, 2)
    qc.rz(0.3, 2)
    qc.cx(2, 4)
    qm = QuantumCircuit(5, 1)
    qm.compose(qc, inplace=True)
    qm.measure(0, 0)
    qk, meta = canonical_kernel(qm, seed=0)
    assert qk.num_clbits == 0 and meta["measure_stripped"]
    t = line_spec(5)
    qr, _ = route_qiskit(qk, t, seed=0)
    ip, fp = layout_indices(qr, 5)
    qkak = twoq_kak_cleanup(qr, t)
    ok, _, _ = verify_routed_equivalence(qk, qkak, ip, fp)
    assert ok and native_twoq_count(qkak) <= native_twoq_count(qr)
    rt = tzap_logical(qk, "O1", timeout_s=10.0)
    assert rt.ok and rt.qc is not None and verify_equivalence(qk, rt.qc)[0]


def test_optimize_circuit_portfolio_anchor() -> None:
    from src.hybrid_opt.pipelines import optimize_circuit

    qc = _rand_qc(4, 10, 21)
    res = optimize_circuit(
        qc,
        line_spec(4),
        budget_s=15.0,
        seed=0,
        pipeline="H_full_orchestra",
        use_bqskit=False,
    )
    assert res.equiv_ok
    assert res.twoq_native <= res.meta["l3_fixed_seeds_anchor_twoq"]
    ok, _, _ = verify_routed_equivalence(
        qc, res.circuit, res.initial_layout, res.final_layout
    )
    assert ok
