"""Self-test suite for benchmark atlas infrastructure.

Run from repository root:
    .venv/Scripts/python.exe -m src.benchmarks.tests_selftest

Writes ``runs/benchmark_atlas/selftest_report.json`` and prints a concise summary.
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import random
import sys
import time
import warnings
from pathlib import Path
from typing import Any

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister, ClassicalRegister, transpile
from qiskit.circuit.library import RZGate
from qiskit.quantum_info import Operator
from qiskit.transpiler import CouplingMap, PassManager
from qiskit.transpiler.passes import CheckMap

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.benchmarks import equivalence as eq
from src.benchmarks import runner as runner_mod
from src.benchmarks import stats as stats_mod
from src.benchmarks import topologies as topo_mod

REPORT_PATH = ROOT / "runs" / "benchmark_atlas" / "selftest_report.json"


def _random_unitary_circuit(
    rng: random.Random, n: int, depth: int = 40
) -> QuantumCircuit:
    qc = QuantumCircuit(n, name=f"rand_{n}")
    one_gates = ["h", "x", "s", "t", "sdg", "tdg", "z", "rx", "rz", "ry"]
    for _ in range(depth):
        g = rng.choice(one_gates)
        q = rng.randrange(n)
        if g in ("h", "x", "s", "t", "sdg", "tdg", "z"):
            getattr(qc, g)(q)
        elif g in ("rx", "ry", "rz"):
            ang = rng.choice([math.pi / 4, -math.pi / 8, 0.37, -0.91, math.pi / 2])
            getattr(qc, g)(ang, q)
        else:
            a, b = rng.sample(range(n), 2)
            getattr(qc, g)(a, b)
    if rng.random() < 0.5:
        qc.global_phase = rng.choice([0.13, -0.27, math.pi / 5])
    return qc


def _relabel_to_new_registers(
    qc: QuantumCircuit, new_reg_specs: list[tuple[str, int]]
) -> QuantumCircuit:
    """Build circuit with given new quantum register order carrying identical (reg_name, index) gates."""
    new_regs = [QuantumRegister(sz, nm) for nm, sz in new_reg_specs]
    out = QuantumCircuit(*new_regs)
    out.global_phase = qc.global_phase
    # Map (reg_name, old_idx) -> new Qubit
    label_to_new_q = {}
    for r in new_regs:
        for idx in range(r.size):
            label_to_new_q[(r.name, idx)] = r[idx]
    for inst in qc.data:
        if inst.operation.name in ("measure", "barrier", "delay"):
            continue
        mapped_qs = []
        for q in inst.qubits:
            f = qc.find_bit(q)
            reg, idx = f.registers[0]
            mapped_qs.append(label_to_new_q[(reg.name, int(idx))])
        out.append(inst.operation, mapped_qs, [])
    return out


def run_e141_regression() -> dict[str, Any]:
    rng = random.Random(141142)
    # Multi-register q(7) + psi(1) circuit designed to have non-trivial cross-register mixing
    qr = QuantumRegister(7, "q")
    pr = QuantumRegister(1, "psi")
    cr = ClassicalRegister(8, "c")
    qc_full = QuantumCircuit(qr, pr, cr, name="e141_multi_reg")
    for op, args in [
        ("h", [qr[0]]),
        ("cx", [qr[0], qr[3]]),
        ("cx", [qr[3], pr[0]]),
        ("t", [qr[2]]),
        ("cz", [qr[1], qr[5]]),
        ("rx", [0.37, qr[4]]),
        ("cx", [qr[6], qr[2]]),
        ("swap", [qr[1], pr[0]]),
        ("cx", [pr[0], qr[0]]),
        ("ccx", [qr[0], qr[4], qr[6]]),
        ("s", [pr[0]]),
        ("cx", [qr[5], qr[1]]),
    ]:
        getattr(qc_full, op)(*args)
    qc_full.barrier()
    qc_full.measure(qr, cr[:7])
    qc_full.measure(pr, cr[7])

    qc_u = eq_unitary_strip(qc_full)

    from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit
    from pytket.passes import FullPeepholeOptimise

    tk = qiskit_to_tk(qc_u)
    FullPeepholeOptimise().apply(tk)
    had_implicit = bool(tk.has_implicit_wireswaps)

    tk_mat = tk.copy()
    tk_mat.replace_implicit_wire_swaps()
    q_fpo_mat = tk_to_qiskit(tk_mat, replace_implicit_swaps=False, perm_warning=False)
    qregs_order = [r.name for r in q_fpo_mat.qregs]

    # 1. Label-aligned equivalence via check_logical_equivalence / overlap
    cmp = eq.compare_logical(qc_u, q_fpo_mat, tol=1e-10)
    aligned_ov = cmp["overlap"]
    aligned_ok = eq.check_logical_equivalence(qc_u, q_fpo_mat, tol=1e-10)

    # 2. Naive position-blind bare matrix overlap (the E141 failure mode)
    U_a_pos = np.array(Operator(qc_u))
    U_b_pos = np.array(Operator(q_fpo_mat))
    posblind_ov = eq.unitary_overlap(U_a_pos, U_b_pos)

    # 3. Pure register-list reorder test (no pytket, exact same labeled gates in order psi, q)
    q_reord = _relabel_to_new_registers(qc_u, [("psi", 1), ("q", 7)])
    reord_cmp = eq.compare_logical(qc_u, q_reord, tol=1e-12)
    reord_posblind_ov = eq.unitary_overlap(
        np.array(Operator(qc_u)), np.array(Operator(q_reord))
    )

    # 4. Explicit label_map test: rename register q -> q_renamed (build directly with explicit label map)
    qr_new = QuantumRegister(7, "q_renamed")
    pr_new = QuantumRegister(1, "psi")
    q_renamed = QuantumCircuit(qr_new, pr_new)
    q_renamed.global_phase = qc_u.global_phase
    for inst in qc_u.data:
        if inst.operation.name in ("measure", "barrier", "delay"):
            continue
        mapped_qs = []
        for q in inst.qubits:
            f = qc_u.find_bit(q)
            rname, ridx = f.registers[0][0].name, f.registers[0][1]
            mapped_qs.append(qr_new[ridx] if rname == "q" else pr_new[ridx])
        q_renamed.append(inst.operation, mapped_qs, [])
    lmap = {("q", i): ("q_renamed", i) for i in range(7)}
    lmap_ok = eq.check_logical_equivalence(qc_u, q_renamed, label_map=lmap, tol=1e-10)
    lmap_missing_rejected = not eq.check_logical_equivalence(qc_u, q_renamed, tol=1e-10)

    # 5. Negative controls: perturb angle by 1e-3 and swap two wires -> must reject 100%
    q_pert = q_fpo_mat.copy()
    # find first parameterized gate with a float param or append a new gate on active label
    qc_a_mod = qc_u.copy()
    qc_a_mod.rz(1e-3, qr[4])
    neg_angle_rejected = not eq.check_logical_equivalence(qc_u, qc_a_mod, tol=1e-10)
    qc_b_swap = q_fpo_mat.copy()
    qc_b_swap.swap(0, 2)
    neg_swap_rejected = not eq.check_logical_equivalence(qc_u, qc_b_swap, tol=1e-10)

    # 6. Cross-check pure numpy canonical matrix vs Qiskit Operator on 100 random multi-register circuits
    max_matrix_diff = 0.0
    for t in range(100):
        n = rng.randint(2, 8)
        qc_r = _random_unitary_circuit(rng, n, depth=30)
        # split into two registers with non-alphabetical names to force order inversion
        if n >= 2:
            nq = n - 1
            qr_a = QuantumRegister(nq, "zz")
            pr_a = QuantumRegister(1, "aa")
            qc2 = QuantumCircuit(qr_a, pr_a)
            for inst in qc_r.data:
                qpos = [qc_r.find_bit(q).index for q in inst.qubits]
                # original wire i maps to qr_a[i] for i<n-1 else pr_a[0] -> labels ('zz',i) and ('aa',0)
                new_qs = [qr_a[i] if i < nq else pr_a[0] for i in qpos]
                qc2.append(inst.operation, new_qs, [])
            qc2.global_phase = qc_r.global_phase
            labs = eq.qubit_labels(qc2)
            # Both sides mapped to canonical sorted(label) order (team-lead calibration formula)
            qc_rev = _relabel_to_new_registers(qc2, [("aa", 1), ("zz", nq)])
            cmp_two_sides = eq.compare_logical(qc2, qc_rev, tol=1e-12)
            if not cmp_two_sides["equivalent"]:
                max_matrix_diff = max(max_matrix_diff, 1.0)
            # Pure numpy unitary engine cross-check against Qiskit Operator (positional)
            U_np_raw = eq._numpy_unitary(qc2, n)
            max_matrix_diff = max(
                max_matrix_diff,
                float(np.max(np.abs(U_np_raw - np.array(Operator(qc2))))),
            )

    passed = (
        aligned_ok
        and aligned_ov > 1.0 - 1e-10
        and reord_cmp["equivalent"]
        and reord_cmp["overlap"] > 1.0 - 1e-12
        and lmap_ok
        and lmap_missing_rejected
        and neg_angle_rejected
        and neg_swap_rejected
        and posblind_ov < 0.2
        and reord_posblind_ov < 0.2
        and max_matrix_diff < 1e-10
        and qregs_order[0] == "psi"  # pytket returned lexicographic order psi before q
    )
    return {
        "passed": bool(passed),
        "pytket_qregs_order_after_fpo": qregs_order,
        "had_implicit_wireswaps_after_fpo": had_implicit,
        "aligned_overlap": aligned_ov,
        "aligned_tolerance_1e-10_ok": aligned_ok,
        "position_blind_overlap_pytket_roundtrip": posblind_ov,
        "pure_register_reorder_aligned_overlap": reord_cmp["overlap"],
        "pure_register_reorder_posblind_overlap": reord_posblind_ov,
        "label_map_ok": lmap_ok,
        "label_map_missing_correctly_false": lmap_missing_rejected,
        "negative_angle_1e-3_rejected": neg_angle_rejected,
        "negative_swap_rejected": neg_swap_rejected,
        "numpy_engine_vs_operator_max_abs_diff_100_circuits": max_matrix_diff,
    }


def eq_unitary_strip(qc: QuantumCircuit) -> QuantumCircuit:
    """Return circuit with ``measure``, ``barrier``, ``delay`` removed, preserving qregs, global_phase, labels."""
    core = QuantumCircuit(*qc.qregs, name=f"{qc.name}_core")
    core.global_phase = qc.global_phase
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("measure", "barrier", "delay"):
            continue
        core.append(inst.operation, list(inst.qubits), inst.clbits)
    return core


def _fast_statevector_batch(qc: QuantumCircuit, psi: np.ndarray) -> np.ndarray:
    """Independent tensor-reshape statevector evolution (psi shape: (dim, n_states))."""
    n = qc.num_qubits
    v = psi.copy()
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        M = eq._gate_to_matrix(inst.operation)
        k = len(inst.qubits)
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        shape = [2] * n + [v.shape[1]]
        vr = v.reshape(shape)
        perm_axes = qpos + [i for i in range(n) if i not in qpos] + [n]
        vt = np.transpose(vr, perm_axes).reshape(1 << k, -1)
        vt2 = M @ vt
        # inverse permutation back to [2]*n + [batch]
        inv_perm = np.argsort(perm_axes)
        v = np.transpose(vt2.reshape([2] * n + [v.shape[1]]), inv_perm).reshape(
            -1, psi.shape[1]
        )
    if qc.global_phase:
        v = np.exp(1j * float(qc.global_phase)) * v
    return v


def _statevector_logical_overlap(
    orig: QuantumCircuit,
    routed_mod: QuantumCircuit,
    ip: list[int],
    fp: list[int],
    seed: int,
) -> float:
    """Independent ground-truth check via official Qiskit Statevector.evolve on random inputs.

    Embeds random input vector ``v`` on physical positions ``ip`` (other physical wires in |0>),
    evolves ``routed_mod`` with Qiskit ``Statevector.evolve``, and extracts logical positions ``fp``.
    Compares with expected logical output ``U_orig @ v``. Returns min overlap across 4 test states.
    """
    from qiskit.quantum_info import Statevector

    n_log = orig.num_qubits
    n_phys = routed_mod.num_qubits
    u_o = np.array(Operator(orig))
    rng = np.random.default_rng(seed)
    dim_log = 1 << n_log
    dim_phys = 1 << n_phys

    def phys_index(log_b: int, pos_map: list[int]) -> int:
        p = 0
        for i in range(n_log):
            if (log_b >> i) & 1:
                p |= 1 << pos_map[i]
        return p

    min_ov = 1.0
    for _ in range(4):
        v = rng.normal(size=dim_log) + 1j * rng.normal(size=dim_log)
        v /= np.linalg.norm(v)
        v_phys = np.zeros(dim_phys, dtype=np.complex128)
        for b in range(dim_log):
            v_phys[phys_index(b, ip)] = v[b]
        sv = Statevector(v_phys).evolve(routed_mod).data
        out_log = np.array(
            [sv[phys_index(y, fp)] for y in range(dim_log)], dtype=np.complex128
        )
        expected = u_o @ v
        ov = abs(np.vdot(expected, out_log)) / (
            np.linalg.norm(expected) * np.linalg.norm(out_log) + 1e-30
        )
        min_ov = min(min_ov, float(ov))
    return min_ov


def run_routed_equivalence() -> dict[str, Any]:
    rng = random.Random(2026142)
    n_ok = 0
    n_total = 0
    fp_neg = 0
    n_neg = 0
    n_swapped_ignored_fp_overlap_lt1 = 0
    min_ov = 1.0
    min_sv_overlap_positives = 1.0

    for trial in range(40):
        n = rng.randint(3, 8)
        # Use linear chain to force genuine SWAP routing with reversed initial layout
        n_phys = min(10, n + rng.choice([0, 1, 2]))
        qc = _random_unitary_circuit(rng, n, depth=30)
        # Force a long-range CNOT to guarantee non-local interaction on a line
        qc.cx(0, n - 1)
        cm = CouplingMap(
            [(i, i + 1) for i in range(n_phys - 1)]
            + [(i + 1, i) for i in range(n_phys - 1)]
        )
        if trial % 3 == 0:
            init_phys = list(reversed(range(n_phys)))[:n]
        else:
            init_phys = rng.sample(range(n_phys), n)
        routed = transpile(
            qc,
            coupling_map=cm,
            basis_gates=["cx", "rz", "sx", "x", "id"],
            initial_layout=init_phys,
            optimization_level=1,
            seed_transpiler=100 + trial,
        )
        ip_l = list(routed.layout.initial_index_layout(filter_ancillas=True))
        fp_l = list(routed.layout.final_index_layout(filter_ancillas=True))

        det = eq.check_routed_equivalence(
            qc, routed, coupling_map=cm, return_details=True
        )
        n_total += 1
        if det["equivalent"]:
            n_ok += 1
        min_ov = min(min_ov, det["overlap"])
        if ip_l != fp_l and det["overlap_if_final_layout_ignored"] < 1.0 - 1e-9:
            n_swapped_ignored_fp_overlap_lt1 += 1

        # Independent statevector ground-truth check of positive routed circuit
        sv_ov_pos = _statevector_logical_overlap(
            qc, routed, ip_l, fp_l, seed=1000 + trial
        )
        min_sv_overlap_positives = min(min_sv_overlap_positives, sv_ov_pos)

        # Negative controls: explicit physical swap or angle gate on logical-carrying wires.
        logical_phys_positions = sorted(set(fp_l))
        cand_pairs = [
            (logical_phys_positions[0], logical_phys_positions[-1]),
            (logical_phys_positions[0], logical_phys_positions[1]),
        ]
        for u, v in cand_pairs:
            if u == v:
                continue
            rc = routed.copy()
            rc.swap(u, v)
            # Ground-truth non-equivalence from independent Statevector evolution:
            sv_ov_neg = _statevector_logical_overlap(
                qc, rc, ip_l, fp_l, seed=2000 + trial
            )
            if sv_ov_neg < 1.0 - 1e-6:
                n_neg += 1
                if eq.check_routed_equivalence(qc, rc, coupling_map=cm, tol=1e-9):
                    fp_neg += 1
        # Angle perturbation negative control on a logical output wire
        rc_ang = routed.copy()
        rc_ang.rz(0.23456, logical_phys_positions[0])
        sv_ov_ang = _statevector_logical_overlap(
            qc, rc_ang, ip_l, fp_l, seed=3000 + trial
        )
        if sv_ov_ang < 1.0 - 1e-6:
            n_neg += 1
            if eq.check_routed_equivalence(qc, rc_ang, coupling_map=cm, tol=1e-10):
                fp_neg += 1

    # Multi-register orig labels + explicit layout_info object support
    qr = QuantumRegister(3, "q")
    pr = QuantumRegister(1, "psi")
    qc_m = QuantumCircuit(qr, pr)
    qc_m.h(0)
    qc_m.cx(qr[0], pr[0])
    qc_m.cx(pr[0], qr[2])
    cm4 = CouplingMap([(i, j) for i in range(4) for j in range(4) if i != j])
    r_m = transpile(
        qc_m,
        coupling_map=cm4,
        initial_layout=[3, 1, 0, 2],
        optimization_level=1,
        seed_transpiler=5,
    )
    det_m = eq.check_routed_equivalence(
        qc_m, r_m, layout_info=r_m.layout, coupling_map=cm4, return_details=True
    )

    return {
        "passed": (
            n_ok == n_total
            and fp_neg == 0
            and det_m["equivalent"]
            and n_neg >= 60
            and n_swapped_ignored_fp_overlap_lt1 > 0
            and min_sv_overlap_positives > 1.0 - 1e-10
        ),
        "positive_routed_ok": f"{n_ok}/{n_total}",
        "min_positive_overlap": min_ov,
        "min_independent_statevector_overlap_positives": min_sv_overlap_positives,
        "ground_truth_negative_controls_tested": n_neg,
        "negative_controls_false_passes": fp_neg,
        "negative_controls_false_pass_rate": fp_neg / max(1, n_neg),
        "count_routing_swapped_and_layout_ignored_fails": n_swapped_ignored_fp_overlap_lt1,
        "multireg_explicit_layout_ok": det_m["equivalent"],
    }


def run_phase_polynomial_verifier() -> dict[str, Any]:
    rng = random.Random(777123)
    # A. Cross-check against Qiskit Operator on 300 random circuits n=2..8 (all supported gates + global phase)
    max_diff_op = 0.0
    for _ in range(300):
        n = rng.randint(2, 8)
        qc = QuantumCircuit(n)
        for _g in range(rng.randint(10, 60)):
            g = rng.choice(["x", "cx", "rz", "s", "sdg", "t", "tdg", "z", "p", "swap"])
            if g == "cx":
                a, b = rng.sample(range(n), 2)
                qc.cx(a, b)
            elif g == "swap":
                a, b = rng.sample(range(n), 2)
                qc.swap(a, b)
            elif g in ("rz", "p"):
                frac_pi = Fraction_rng(rng)
                if g == "rz":
                    qc.rz(frac_pi * math.pi, rng.randrange(n))
                else:
                    qc.p(frac_pi * math.pi, rng.randrange(n))
            else:
                getattr(qc, g)(rng.randrange(n))
        if rng.random() < 0.5:
            qc.global_phase = rng.choice([0.2, -math.pi / 4, 1.3])
        res = eq.simulate_phase_polynomial(qc)
        U_sim = eq.phase_polynomial_unitary(res)
        U_op = np.array(Operator(qc))
        max_diff_op = max(max_diff_op, float(np.max(np.abs(U_sim - U_op))))

    # B. 1000 random N in {5..60} {x, cx, rz} circuits: self/no-op/product equivalence + perturbation negatives
    N_pos_ok = 0
    N_neg_angle_ok = 0
    N_neg_swap_ok = 0
    N_trials = 1000
    t0 = time.perf_counter()
    for trial in range(N_trials):
        n = rng.randint(5, 60)
        qca = QuantumCircuit(n)
        for _ in range(rng.randint(30, 150)):
            g = rng.choice(["x", "cx", "rz"])
            if g == "x":
                qca.x(rng.randrange(n))
            elif g == "cx":
                a, b = rng.sample(range(n), 2)
                qca.cx(a, b)
            else:
                k = rng.randint(1, 8)
                num = rng.randint(-100, 100)
                theta = (num / (2**k)) * math.pi
                qca.rz(theta, rng.randrange(n))
        # Equivalent partner: insert algebraic identities C * C^-1 and cancelling cx/x pairs at random positions
        qcb = QuantumCircuit(n)
        n_instr = len(qca.data)
        insert_at = {rng.randrange(n_instr + 1) for _ in range(6)}
        for i, inst in enumerate(qca.data):
            if i in insert_at:
                a, b = rng.sample(range(n), 2)
                qcb.cx(a, b)
                qcb.cx(a, b)
                # sub-block C followed by exact C.inverse() (multiplicative identity C C^-1)
                cblock = QuantumCircuit(n)
                for _ in range(5):
                    if rng.random() < 0.5:
                        cblock.x(rng.randrange(n))
                    else:
                        u, v = rng.sample(range(n), 2)
                        cblock.cx(u, v)
                    if rng.random() < 0.5:
                        cblock.rz(math.pi / 8, rng.randrange(n))
                qcb.compose(cblock, inplace=True)
                qcb.compose(cblock.inverse(), inplace=True)
            qcb.append(inst.operation, list(inst.qubits))
        # Both exact global phase (mod_phase=False) and global-phase-invariant must hold
        ok_mod0 = eq.check_phase_polynomial_equivalence(qca, qcb, mod_phase=False)
        ok_mod1 = eq.check_phase_polynomial_equivalence(qca, qcb, mod_phase=True)
        # Also self equivalence
        ok_self = eq.check_phase_polynomial_equivalence(qca, qca.copy(), mod_phase=True)
        if ok_mod0 and ok_mod1 and ok_self:
            N_pos_ok += 1

        # Negative 1: perturb a random rz angle by 1e-3 radians (rebuild fresh circuit, no attr mutation)
        rz_indices = [
            i for i, inst in enumerate(qca.data) if inst.operation.name == "rz"
        ]
        qca_pert = QuantumCircuit(n)
        target_idx = rng.choice(rz_indices) if rz_indices else -1
        for i, inst in enumerate(qca.data):
            qpos = [qca.find_bit(q).index for q in inst.qubits]
            if i == target_idx:
                old_ang = float(inst.operation.params[0])
                qca_pert.rz(old_ang + 1e-3, qpos[0])
            else:
                qca_pert.append(inst.operation, qpos, [])
        if not rz_indices:
            qca_pert.rz(1e-3, 0)
        if not eq.check_phase_polynomial_equivalence(qca, qca_pert, mod_phase=True):
            N_neg_angle_ok += 1

        # Negative 2: append an explicit swap of two wires (changes final GF(2) linear map)
        qca_swap = qca.copy()
        u, v = rng.sample(range(n), 2)
        qca_swap.swap(u, v)
        if not eq.check_phase_polynomial_equivalence(qca, qca_swap, mod_phase=True):
            N_neg_swap_ok += 1
    dt_1k = time.perf_counter() - t0

    # C. Scale killer benchmark: N=100 qubits, 10,000 gates, exact verification time (ms)
    n_big = 100
    big = QuantumCircuit(n_big)
    for _ in range(10000):
        r = rng.random()
        if r < 0.3:
            big.x(rng.randrange(n_big))
        elif r < 0.75:
            a, b = rng.sample(range(n_big), 2)
            big.cx(a, b)
        else:
            big.rz(
                math.pi * rng.choice([1 / 2, 1 / 4, -1 / 4, 3 / 16]),
                rng.randrange(n_big),
            )
    # Multiplicative partner A + (C C^-1) with C 500 gates
    mid = QuantumCircuit(n_big)
    for _ in range(500):
        a, b = rng.sample(range(n_big), 2)
        mid.cx(a, b)
        mid.rz(math.pi / 16, rng.randrange(n_big))
    partner = QuantumCircuit(n_big)
    partner.compose(big, inplace=True)
    partner.compose(mid, inplace=True)
    partner.compose(mid.inverse(), inplace=True)
    tb0 = time.perf_counter()
    big_equiv_ok = eq.check_phase_polynomial_equivalence(big, partner, mod_phase=False)
    big_verify_ms = (time.perf_counter() - tb0) * 1000.0

    passed = (
        max_diff_op < 1e-10
        and N_pos_ok == N_trials
        and N_neg_angle_ok == N_trials
        and N_neg_swap_ok == N_trials
        and big_equiv_ok
        and big_verify_ms < 5000.0
    )
    return {
        "passed": bool(passed),
        "operator_crosscheck_300_circuits_max_abs_diff_incl_global_phase": max_diff_op,
        "n_1000_trials": N_trials,
        "positive_self_and_product_equivalence_pass": f"{N_pos_ok}/{N_trials}",
        "negative_angle_perturbation_1e-3_detected": f"{N_neg_angle_ok}/{N_trials}",
        "negative_wire_swap_detected": f"{N_neg_swap_ok}/{N_trials}",
        "elapsed_1000_trials_s": round(dt_1k, 3),
        "large_N100_10000gates_exact_equiv_ok": big_equiv_ok,
        "large_N100_10000gates_verify_ms": round(big_verify_ms, 3),
    }


def Fraction_rng(rng: random.Random) -> float:
    # rational multiples of pi with small denominators -> exact fractions in simulator
    den = rng.choice([1, 2, 4, 8, 16, 32, 64])
    num = rng.randint(-2 * den, 2 * den)
    return num / den


def run_reversible_verifier() -> dict[str, Any]:
    rng = random.Random(99123)
    # Independent exact ground-truth check via full Operator overlap on 200 random cases
    gt_errors = 0
    for _ in range(200):
        n = rng.randint(3, 7)
        q1 = QuantumCircuit(n)
        for _ in range(20):
            a, b = rng.sample(range(n), 2)
            q1.cx(a, b)
            if rng.random() < 0.4:
                c = (set(range(n)) - {a, b}).pop()
                q1.ccx(a, b, c)
            if rng.random() < 0.3:
                q1.x(rng.randrange(n))
        q2 = q1.copy()
        pos = rng.random() < 0.5
        if pos:
            q2.cx(0, 1)
            q2.cx(0, 1)
        else:
            q2.ccx(0, 1, 2)
        ov = eq.unitary_overlap(np.array(Operator(q1)), np.array(Operator(q2)))
        gt_eq = ov > 1 - 1e-9
        got_eq = eq.check_reversible_equivalence(q1, q2, max_exact_qubits=12)
        if gt_eq != got_eq:
            gt_errors += 1

    # Large N exact GF(2) test N=128, 5000 gates
    n_lin = 128
    ql1 = QuantumCircuit(n_lin)
    for _ in range(5000):
        a, b = rng.sample(range(n_lin), 2)
        ql1.cx(a, b)
        if rng.random() < 0.2:
            ql1.x(rng.randrange(n_lin))
    ql2 = ql1.copy()
    ql2.cx(0, 1)
    ql2.cx(0, 1)
    lin_pos = eq.check_reversible_equivalence(ql1, ql2)
    ql2.x(0)
    lin_neg = not eq.check_reversible_equivalence(ql1, ql2)

    # Large N Toffoli sampled test (explicitly labeled exact=False in report)
    qn1 = QuantumCircuit(60)
    for _ in range(300):
        a, b, c = rng.sample(range(60), 3)
        qn1.ccx(a, b, c)
    qn2 = qn1.copy()
    qn2.ccx(0, 1, 2)
    qn2.ccx(0, 1, 2)
    sample_pos_rep = eq.compare_reversible(qn1, qn2)
    qn2.x(0)
    sample_neg_rep = eq.compare_reversible(qn1, qn2)

    return {
        "passed": gt_errors == 0
        and lin_pos
        and lin_neg
        and sample_pos_rep["equivalent"]
        and not sample_neg_rep["equivalent"],
        "ground_truth_operator_agreement_200_cases_errors": gt_errors,
        "large_linear_N128_exact_ok": lin_pos and lin_neg,
        "large_toffoli_N60_sampled_pos_and_neg_ok": bool(
            sample_pos_rep["equivalent"] and not sample_neg_rep["equivalent"]
        ),
        "large_toffoli_sampled_exact_flag_honest": sample_pos_rep["exact"] is False,
    }


def run_topologies() -> dict[str, Any]:
    real = topo_mod.list_real_topologies()
    details_real = {}
    all_ok = len(real) >= 6
    qc_test = QuantumCircuit(12, name="topo_test")
    qc_test.h(0)
    for i in range(11):
        qc_test.cx(i, i + 1)
    qc_test.cx(0, 11)
    qc_test.rz(0.3, 5)

    for name, t in real.items():
        sub = topo_mod.induced_subgraph_topology(t, n=12, seed=3)
        # Connectivity check of induced subgraph
        adj = sub.undirected_adjacency
        vis, stack = {0}, [0]
        while stack:
            x = stack.pop()
            for y in adj[x]:
                if y not in vis:
                    vis.add(y)
                    stack.append(y)
        connected = len(vis) == 12 and sub.num_qubits == 12
        t_sub = sub.backend_target
        routed_sub = topo_mod.transpile_for_topology(
            qc_test, sub, optimization_level=1, seed_transpiler=11
        )
        # Check native 2q gate used matches device two_qubit_gates (at least one native entangling op present)
        ops = routed_sub.count_ops()
        has_native_2q = any(g in ops for g in sub.two_qubit_gates)
        # Check physical indices in subgraph mapping are valid device nodes
        phys_ok = all(0 <= p < t.num_qubits for p in sub.physical_node_ids)
        ok = (
            connected
            and has_native_2q
            and phys_ok
            and set(routed_sub.count_ops().keys()) <= set(t.basis_gates) | {"measure"}
        )
        details_real[name] = {
            "num_qubits_full": t.num_qubits,
            "two_qubit_gates": list(t.two_qubit_gates),
            "basis_gates": list(t.basis_gates),
            "sub12_connected": connected,
            "sub12_routed_ops": dict(ops),
            "sub12_ok": bool(ok),
        }
        all_ok = all_ok and ok and len(t.two_qubit_gates) >= 1

    ideal_details = {}
    for name, fn, exp_und_edges in [
        ("line_n", topo_mod.line_n, 11),
        ("ring_n", topo_mod.ring_n, 12),
        ("grid_n", topo_mod.grid_n, None),
        ("complete_n", topo_mod.complete_n, 66),
        ("star_n", topo_mod.star_n, 11),
    ]:
        t = fn(12)
        routed = topo_mod.transpile_for_topology(qc_test, t)
        ok_edges = (
            (len(t.undirected_edges) == exp_und_edges)
            if exp_und_edges is not None
            else len(t.undirected_edges) > 0
        )
        ok = t.num_qubits == 12 and ok_edges and routed.num_qubits == 12
        ideal_details[name] = {
            "n": t.num_qubits,
            "undirected_edges": len(t.undirected_edges),
            "ok": bool(ok),
        }
        all_ok = all_ok and ok

    # Full-size routing capability test on full Brisbane target (small circuit routed on full 127q target)
    full_br = real["brisbane"]
    qc_small = QuantumCircuit(4)
    qc_small.h(0)
    qc_small.cx(0, 1)
    qc_small.cx(1, 2)
    qc_small.cx(2, 3)
    rt_full = transpile(
        qc_small, target=full_br.backend_target, optimization_level=1, seed_transpiler=7
    )
    full_transpile_ok = rt_full.num_qubits == 127 and "ecr" in rt_full.count_ops()
    all_ok = all_ok and full_transpile_ok

    return {
        "passed": bool(all_ok),
        "num_real_devices": len(real),
        "real_devices": details_real,
        "ideal_topologies": ideal_details,
        "full_size_127q_brain_target_transpile_ok": full_transpile_ok,
        "full_size_rt_num_qubits": rt_full.num_qubits,
    }




def run_parallel_runner_and_resume(tmp_dir: Path) -> dict[str, Any]:
    ckpt = tmp_dir / "parallel_runner_test.jsonl"
    if ckpt.exists():
        ckpt.unlink()

    # Batch 1: 6 fast tasks + 1 slow task with 0.8s timeout + 1 failing task
    tasks1 = [
        {
            "task_id": "fast_0",
            "fn": "src.benchmarks.runner:_selftest_square",
            "args": (5,),
            "kwargs": {"scale": 2.0},
        },
        {
            "task_id": "slow_timeout",
            "fn": "src.benchmarks.runner:_selftest_sleep",
            "args": (10.0,),
            "timeout": 0.8,
        },
    ]
    for i in range(1, 7):
        tasks1.append(
            {"task_id": f"fast_{i}", "fn": runner_mod._selftest_square, "args": (i,)}
        )
    tasks1.append(
        {
            "task_id": "err_1",
            "fn": "src.benchmarks.runner:_selftest_fail",
            "args": ("expected_error",),
        }
    )

    r1 = runner_mod.ParallelRunner(
        max_workers=4, task_timeout=20.0, checkpoint_path=ckpt
    )
    t0 = time.perf_counter()
    out1 = r1.run(tasks1)
    dt1 = time.perf_counter() - t0
    by_id1 = {r["task_id"]: r for r in out1}
    ok_timeout = by_id1["slow_timeout"]["status"] == "TIMEOUT" and dt1 < 8.0
    ok_err = by_id1["err_1"]["status"] == "ERROR"
    # fast_0 has scale 2.0 so square = 50
    ok_fast = (
        all(by_id1[f"fast_{i}"]["status"] == "OK" for i in range(7))
        and by_id1["fast_0"]["result"]["square"] == 50
        and all(by_id1[f"fast_{i}"]["result"]["square"] == i * i for i in range(1, 7))
    )

    # Resume idempotency: run exact same task list again -> all skipped, identical checkpointed_at timestamps
    r2 = runner_mod.ParallelRunner(
        max_workers=2, task_timeout=20.0, checkpoint_path=ckpt
    )
    out2 = r2.run(tasks1)
    same_timestamps = all(
        a["checkpointed_at"] == b["checkpointed_at"] for a, b in zip(out1, out2)
    )
    same_len = len(out2) == len(tasks1) and len(
        open(ckpt, encoding="utf-8").read().strip().splitlines()
    ) == len(tasks1)

    # Partial pre-existing checkpoint: 3 new tasks (1 already done) -> only 2 executed
    partial_tasks = [
        {"task_id": "fast_2", "fn": runner_mod._selftest_square, "args": (2,)},
        {"task_id": "new_a", "fn": runner_mod._selftest_square, "args": (10,)},
        {"task_id": "new_b", "fn": runner_mod._selftest_square, "args": (11,)},
    ]
    out3 = r2.run(partial_tasks)
    ok_partial = (
        len(out3) == 3
        and out3[0]["checkpointed_at"] == by_id1["fast_2"]["checkpointed_at"]
        and out3[1]["result"]["square"] == 100
    )

    return {
        "passed": bool(
            ok_timeout
            and ok_err
            and ok_fast
            and same_timestamps
            and same_len
            and ok_partial
        ),
        "batch1_wall_time_s": round(dt1, 3),
        "timeout_task_status": by_id1["slow_timeout"]["status"],
        "failing_task_status": by_id1["err_1"]["status"],
        "fast_tasks_unaffected_by_timeout": bool(ok_fast),
        "resume_skips_completed_idempotent": bool(same_timestamps and same_len),
        "partial_resume_executes_only_missing": bool(ok_partial),
    }


def run_stats() -> dict[str, Any]:
    rng = np.random.default_rng(42)
    # 1. Cluster bootstrap on clustered data with cluster effect: mean=1.5
    G = 40
    cluster_eff = rng.normal(1.5, 1.0, size=G)
    vals, cids = [], []
    for g in range(G):
        n_g = int(rng.integers(1, 5))
        for _ in range(n_g):
            vals.append(cluster_eff[g] + rng.normal(0, 0.5))
            cids.append(f"c{g}")
    bs_p = stats_mod.cluster_bootstrap(
        vals, cluster_ids=cids, B=5000, seed=1, method="percentile"
    )
    bs_bca = stats_mod.cluster_bootstrap(
        vals, cluster_ids=cids, B=5000, seed=1, method="bca"
    )
    covers_p = bs_p["ci_low"] <= np.mean(vals) <= bs_p["ci_high"]
    covers_bca = bs_bca["ci_low"] <= bs_bca["mean"] <= bs_bca["ci_high"]

    # 2. Small sample warning test
    with warnings.catch_warnings(record=True) as wlist:
        warnings.simplefilter("always")
        bs_small = stats_mod.cluster_bootstrap([0.01, 0.02, 0.03, 0.04], B=500, seed=2)
    small_warn_ok = bs_small["small_sample_warning"] and len(wlist) >= 1

    # 3. Holm-Bonferroni exact values: p=[0.01, 0.03, 0.06] -> adj=[0.03, 0.06, 0.06]
    holm = stats_mod.holm_bonferroni([0.01, 0.03, 0.06], alpha=0.05)
    holm_expected = np.allclose(holm["adjusted_pvalues"], [0.03, 0.06, 0.06]) and holm[
        "reject"
    ] == [True, False, False]

    # 4. Sign test exact: 10 plus, 0 minus -> 2*(0.5)^10 = 0.001953125
    st = stats_mod.exact_sign_test([1.0] * 10, [0.0] * 10)
    sign_ok = abs(st["p_value"] - 2 * (0.5**10)) < 1e-15

    # 5. W/T/L directions
    w_min = stats_mod.wtl_counts([1, 3, 2, 2], [2, 2, 2, 2], lower_is_better=True)
    w_max = stats_mod.wtl_counts([3, 1, 2, 2], [2, 2, 2, 2], lower_is_better=False)
    wtl_ok = (w_min["W"], w_min["T"], w_min["L"]) == (1, 2, 1) and (
        w_max["W"],
        w_max["T"],
        w_max["L"],
    ) == (1, 2, 1)

    # 6. Top1/top3 concentration
    conc = stats_mod.top1_top3_concentration([10, 5, 5, 0, -2])
    conc_ok = (
        abs(conc["top1_share_of_positive"] - 0.5) < 1e-12
        and abs(conc["top3_share_of_positive"] - 1.0) < 1e-12
    )

    # 7. LOCO + Wilcoxon + compare_methods bundle
    loco = stats_mod.loco_analysis(list(range(1, 21)))
    wil = stats_mod.wilcoxon_signed_rank(
        [0.5, 0.3, 0.4, 0.6, 0.2, 0.7], [0.1, 0.2, 0.1, 0.3, 0.2, 0.4]
    )
    cmp = stats_mod.compare_methods(
        [1.02, 1.0, 0.91, 1.1, 0.97, 0.88, 1.01, 0.94, 0.9, 1.05, 0.96, 0.92],
        [1.1, 1.1, 1.02, 1.22, 1.1, 1.02, 1.13, 1.06, 1.03, 1.2, 1.1, 1.05],
        B=1000,
    )
    bundle_ok = (
        cmp["W"] == 12
        and cmp["T"] == 0
        and cmp["L"] == 0
        and cmp["gain_ci_low"] > 0
        and cmp["small_sample_warning"] is False
    )

    ok = all(
        [
            covers_p,
            covers_bca,
            small_warn_ok,
            holm_expected,
            sign_ok,
            wtl_ok,
            conc_ok,
            loco["n"] == 20,
            bundle_ok,
        ]
    )
    return {
        "passed": bool(ok),
        "cluster_bootstrap_percentile_ci": [bs_p["ci_low"], bs_p["ci_high"]],
        "cluster_bootstrap_bca_ci": [bs_bca["ci_low"], bs_bca["ci_high"]],
        "small_sample_warning_triggered": small_warn_ok,
        "holm_correct": holm_expected,
        "sign_test_exact": sign_ok,
        "wtl_directions_ok": wtl_ok,
        "top1_top3_concentration_ok": conc_ok,
        "compare_methods_all_win_bundle_ok": bundle_ok,
    }


def _assert_passed(result: dict[str, Any]) -> dict[str, Any]:
    """Assert a selftest result passed; returns the dict for programmatic callers."""
    assert isinstance(result, dict), result
    assert bool(result.get("all_passed", result.get("passed", True))), result
    return result


# Pytest-facing wrappers: collected as tests, assert on failure, and return None so pytest does
# not emit PytestReturnNotNoneWarning. Programmatic callers use the run_* functions (which keep
# returning the result dict exactly as before, and main() uses them).
def test_e141_regression() -> None:
    _assert_passed(run_e141_regression())


def test_routed_equivalence() -> None:
    _assert_passed(run_routed_equivalence())


def test_phase_polynomial_verifier() -> None:
    _assert_passed(run_phase_polynomial_verifier())


def test_reversible_verifier() -> None:
    _assert_passed(run_reversible_verifier())


def test_topologies() -> None:
    _assert_passed(run_topologies())




def test_parallel_runner_and_resume(tmp_path: Path) -> None:
    _assert_passed(run_parallel_runner_and_resume(tmp_path))


def test_stats() -> None:
    _assert_passed(run_stats())


def main() -> int:
    t_start = time.perf_counter()
    report: dict[str, Any] = {"started_at_unix": t_start, "tests": {}}

    suites = [
        ("e141_label_alignment_regression", run_e141_regression),
        ("routed_equivalence_and_layout", run_routed_equivalence),
        ("phase_polynomial_exact_largeN", run_phase_polynomial_verifier),
        ("classical_reversible_equivalence", run_reversible_verifier),
        ("real_and_ideal_topologies", run_topologies),
        ("stats_toolbox", run_stats),
    ]
    for name, fn in suites:
        t0 = time.perf_counter()
        print(f"Running selftest: {name} ...", flush=True)
        try:
            res = fn()
        except Exception as e:
            import traceback

            res = {
                "passed": False,
                "exception": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(limit=12),
            }
        res["duration_s"] = round(time.perf_counter() - t0, 3)
        report["tests"][name] = res
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        print(f"  -> passed={res.get('passed')} ({res['duration_s']}s)", flush=True)

    # ParallelRunner selftest needs to run outside __main__ spawn import issues -> functions are in src.benchmarks.runner
    t0 = time.perf_counter()
    name = "parallel_runner_timeout_and_resume"
    print(f"Running selftest: {name} ...", flush=True)
    try:
        tmp_dir = ROOT / "runs" / "benchmark_atlas" / "selftest_runner_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        res = run_parallel_runner_and_resume(tmp_dir)
    except Exception as e:
        import traceback

        res = {
            "passed": False,
            "exception": f"{type(e).__name__}: {e}",
            "traceback": traceback.format_exc(limit=12),
        }
    res["duration_s"] = round(time.perf_counter() - t0, 3)
    report["tests"][name] = res
    print(f"  -> passed={res.get('passed')} ({res['duration_s']}s)", flush=True)

    report["all_passed"] = all(t.get("passed", False) for t in report["tests"].values())
    report["total_duration_s"] = round(time.perf_counter() - t_start, 2)
    REPORT_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(f"\nALL_PASSED={report['all_passed']}  report={REPORT_PATH}", flush=True)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    mp.freeze_support()
    sys.exit(main())
