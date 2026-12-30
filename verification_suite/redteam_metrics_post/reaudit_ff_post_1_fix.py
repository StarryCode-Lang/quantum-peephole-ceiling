"""Independent red-team re-audit of FF_POST_1 remediation in independent_equiv.py.

BLAS=1, single-threaded, writes ONLY inside verification_suite/redteam_metrics_post/.
"""
from __future__ import annotations

import os

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import hashlib
import inspect
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(OUT_DIR))

import verification_suite.independent_equiv as ie
from verification_suite.independent_equiv import exact_equivalent, _clifford_conjugation_images, _clifford_conjugation_rules
from reaudit_probe_bug2 import circuit_matrix, proj_diff
from reaudit_verify_minimal_fp import mp_clifford_unitary, mp_projective_residual

t0 = time.time()


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def describe(qc: QuantumCircuit) -> list:
    return [(inst.operation.name, [qc.find_bit(q).index for q in inst.qubits]) for inst in qc.data]


def strict_diff(Ua: np.ndarray, Ub: np.ndarray) -> float:
    return float(np.max(np.abs(Ua - Ub)))


def verdict_stats():
    return {"n_comparisons": 0, "verdict_True": 0, "verdict_False": 0, "abstain": 0, "FP": 0, "FN": 0, "correct": 0, "method_counts": {}}


def update_stats(st, r, truth_eq):
    st["n_comparisons"] += 1
    m = r.get("method")
    st["method_counts"][m] = st["method_counts"].get(m, 0) + 1
    eq = r.get("equivalent") if r.get("supported") else None
    if eq is True:
        st["verdict_True"] += 1
        if truth_eq:
            st["correct"] += 1
        else:
            st["FP"] += 1
    elif eq is False:
        st["verdict_False"] += 1
        if truth_eq:
            st["FN"] += 1
        else:
            st["correct"] += 1
    else:
        st["abstain"] += 1


def build_qc(n: int, ops: list) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for g, qpos in ops:
        getattr(qc, g)(*qpos)
    return qc


def rand_pure_clifford_ops(rng: random.Random, n: int, ng: int, allow_cx_cy: bool = True) -> list:
    ops = []
    g1 = ["x", "y", "z", "h", "s", "sdg"]
    g2 = ["cx", "cy", "cz", "swap"] if allow_cx_cy else ["cz", "swap"]
    for _ in range(ng):
        if rng.random() < 0.45 or n < 2:
            ops.append((rng.choice(g1), [rng.randrange(n)]))
        else:
            a, b = rng.sample(range(n), 2)
            ops.append((rng.choice(g2), [a, b]))
    return ops


def rand_pure_clifford(rng: random.Random, n: int, ng: int, allow_cx_cy: bool = True) -> QuantumCircuit:
    return build_qc(n, rand_pure_clifford_ops(rng, n, ng, allow_cx_cy))


def rewrite_one_op(n: int, g: str, qpos: list, rng: random.Random) -> list:
    """Return an exact algebraic equivalent replacement for one Clifford gate."""
    if g == "cx":
        a, b = qpos
        # CNOT(a,b) = H(b) CZ(a,b) H(b)
        return [("h", [b]), ("cz", [a, b]), ("h", [b])]
    if g == "cz":
        a, b = qpos
        return [("h", [b]), ("cx", [a, b]), ("h", [b])]
    if g == "swap":
        a, b = qpos
        return [("cx", [a, b]), ("cx", [b, a]), ("cx", [a, b])]
    if g == "z":
        return [("s", qpos), ("s", qpos)]  # S^2 = Z exactly
    if g == "s":
        return [("sdg", qpos), ("z", qpos)]  # Z * Sdg = S exactly (apply sdg then z)
    return [(g, qpos)]


def random_pure_clifford_pair(rng: random.Random, positive: bool, allow_cx_cy: bool = True):
    n = rng.choice([2, 3, 4])
    base_ops = rand_pure_clifford_ops(rng, n, rng.randint(4, 14), allow_cx_cy)
    ops = list(base_ops)
    gp_a = rng.choice([0.0, 0.13, -0.21]) if rng.random() < 0.35 else 0.0
    if positive:
        # Mix L;L^-1 insertions AND algebraic gate rewrites (CNOT<->CZ conjugation, swap->3 CNOT, s*s->z, disjoint commutation)
        for _ in range(rng.randint(2, 5)):
            mode = rng.random()
            if mode < 0.5:
                inv_map = {"h": "h", "s": "sdg", "sdg": "s", "x": "x", "y": "y", "z": "z", "cx": "cx", "cy": "cy", "cz": "cz", "swap": "swap"}
                pos = rng.randint(0, len(ops))
                block = rand_pure_clifford_ops(rng, n, rng.randint(1, 3), allow_cx_cy)
                inv = [(inv_map[g], qpos) for g, qpos in reversed(block)]
                ops = ops[:pos] + block + inv + ops[pos:]
            elif mode < 0.85 and ops:
                pos = rng.randrange(len(ops))
                g, qpos = ops[pos]
                repl = rewrite_one_op(n, g, qpos, rng)
                if allow_cx_cy or (g != "swap" and all(rg not in ("cx", "cy") for rg, _ in repl)):
                    ops = ops[:pos] + repl + ops[pos + 1:]
            else:
                # disjoint adjacent gates commute
                pos = rng.randint(0, max(0, len(ops) - 2))
                if pos + 1 < len(ops):
                    g1, q1 = ops[pos]
                    g2, q2 = ops[pos + 1]
                    if not set(q1) & set(q2):
                        ops[pos], ops[pos + 1] = ops[pos + 1], ops[pos]
        gp_b = rng.choice([0.37, -0.37, math.pi / 3]) if rng.random() < 0.5 else 0.0
        qa = build_qc(n, base_ops)
        qa.global_phase = float(qa.global_phase) + gp_a
        qb = build_qc(n, ops)
        qb.global_phase = float(qb.global_phase) + gp_a + gp_b
    else:
        choice = rng.random()
        if choice < 0.4 and len(ops) > 0:
            idx = rng.randrange(len(ops))
            qpos = ops[idx][1]
            nm_new = rng.choice(["x", "y", "z", "h", "s", "sdg", "cx", "cz", "cy"])
            if nm_new in ("cx", "cy", "cz"):
                a = qpos[0]
                b = qpos[1] if len(qpos) > 1 and qpos[1] != a else (a + 1) % n
                ops[idx] = (nm_new, [a, b])
            else:
                ops[idx] = (nm_new, [qpos[0]])
        elif choice < 0.75:
            pos = rng.randint(0, len(ops))
            extra = rand_pure_clifford_ops(rng, n, 1, allow_cx_cy)
            ops = ops[:pos] + extra + ops[pos:]
        else:
            if len(ops) >= 2:
                idx = rng.randrange(len(ops) - 1)
                ops[idx], ops[idx + 1] = ops[idx + 1], ops[idx]
        qa = build_qc(n, base_ops)
        qa.global_phase = float(qa.global_phase) + gp_a
        qb = build_qc(n, ops)
        qb.global_phase = float(qb.global_phase) + gp_a + (rng.choice([0.37, -0.29]) if rng.random() < 0.3 else 0.0)
    return qa, qb


def main():
    expected_sha = "0a451667c615f94c5d4f25db7f82c1e76b77ab7ec2e302b2495c482d6ad24507"
    actual_sha_start = sha256_file(ROOT / "verification_suite" / "independent_equiv.py")
    out = {
        "generated_at_epoch": time.time(),
        "expected_independent_equiv_sha256": expected_sha,
        "independent_equiv_sha256_at_start": actual_sha_start,
        "target_file_frozen_matches_expected_sha256": actual_sha_start == expected_sha,
    }
    paths = {
        "independent_equiv": ROOT / "verification_suite" / "independent_equiv.py",
        "benchmarks_equiv": ROOT / "src" / "benchmarks" / "equivalence.py",
        "equivalence_scale_json": ROOT / "verification_suite" / "results" / "equivalence_scale.json",
        "scorecard_json": ROOT / "verification_suite" / "results" / "scorecard.json",
    }
    out["file_integrity"] = {
        k: {"sha256": sha256_file(p), "mtime": p.stat().st_mtime} for k, p in paths.items()
    }

    # Source check on _fallback_outside_symbolic
    fb_src = inspect.getsource(ie._fallback_outside_symbolic)
    out["source_checks"] = {
        "fallback_mentions_dense_operator_exact_fallback": "dense_operator_exact_fallback" in fb_src,
        "fallback_mentions_Operator": "Operator" in fb_src,
        "fallback_mentions_1e_11": "1e-11" in fb_src,
        "module_has_exact_clifford_pauli_conjugation_method": "exact_clifford_pauli_conjugation" in fb_src,
        "fallback_has_no_n_le_10_cap": "10" not in fb_src,
    }

    # 1. Re-run all original FF_POST_1 failing probes
    ff1_probes = []
    for eps in [5e-11, 2e-11, 1e-11, 5e-12, 1e-12, 1e-13, 1e-14, 1e-15]:
        qa = QuantumCircuit(3); qa.h(0)
        qb = QuantumCircuit(3); qb.h(0); qb.rz(eps, 1)
        rt = exact_equivalent(qa, qb, True)
        rf = exact_equivalent(qa, qb, False)
        ff1_probes.append({
            "case": f"h(0) vs h(0);rz({eps},1) on n=3",
            "eps": eps,
            "mod_true_eq": rt.get("equivalent"), "mod_true_supported": rt.get("supported"), "mod_true_method": rt.get("method"),
            "mod_false_eq": rf.get("equivalent"), "mod_false_supported": rf.get("supported"), "mod_false_method": rf.get("method"),
            "no_longer_True": (rt.get("equivalent") is not True and rf.get("equivalent") is not True),
        })
    for n in (2, 3):
        for eps in [1e-11, 1e-12]:
            qa = QuantumCircuit(n); qa.cx(0, 1); qa.h(0)
            qb = QuantumCircuit(n); qb.cx(0, 1); qb.h(0); qb.cp(eps, 0, 1)
            rt = exact_equivalent(qa, qb, True)
            rf = exact_equivalent(qa, qb, False)
            ff1_probes.append({
                "case": f"cx(0,1);h(0) vs cx(0,1);h(0);cp({eps},0,1) on n={n}",
                "eps": eps,
                "mod_true_eq": rt.get("equivalent"), "mod_true_supported": rt.get("supported"), "mod_true_method": rt.get("method"),
                "mod_false_eq": rf.get("equivalent"), "mod_false_supported": rf.get("supported"), "mod_false_method": rf.get("method"),
                "no_longer_True": (rt.get("equivalent") is not True and rf.get("equivalent") is not True),
            })
    out["ff_post_1_original_probes"] = {
        "count": len(ff1_probes),
        "all_no_longer_True": all(p["no_longer_True"] for p in ff1_probes),
        "all_abstained_supported_false_eq_none": all(p["mod_true_eq"] is None and p["mod_true_supported"] is False and p["mod_false_eq"] is None for p in ff1_probes),
        "details": ff1_probes,
    }

    # 2a. Rule table local accuracy & single-gate propagation orientation audit
    rules = _clifford_conjugation_rules()
    # Single-gate circuits on n=3 for all 10 gates, several wire placements
    single_gate_checks = []
    mats = {"I": np.eye(2, dtype=complex), "X": np.array([[0,1],[1,0]], dtype=complex),
            "Y": np.array([[0,-1j],[1j,0]], dtype=complex), "Z": np.array([[1,0],[0,-1]], dtype=complex)}
    def full_pauli(letters, n):
        m = np.array([[1.0 + 0j]])
        for q in range(n - 1, -1, -1):
            m = np.kron(m, mats[letters[q]])
        return m
    for name, placements in [
        ("x", [(0,), (2,)]), ("y", [(0,), (2,)]), ("z", [(1,)]), ("h", [(0,), (1,), (2,)]),
        ("s", [(0,), (1,)]), ("sdg", [(2,)]),
        ("cx", [(0, 1), (1, 0), (0, 2), (2, 0), (1, 2), (2, 1)]),
        ("cy", [(0, 1), (1, 0), (0, 2), (2, 0)]),
        ("cz", [(0, 1), (1, 0), (2, 0)]), ("swap", [(0, 1), (2, 1)]),
    ]:
        for qpos in placements:
            qc = QuantumCircuit(3)
            getattr(qc, name)(*qpos)
            U = circuit_matrix(qc)
            imgs = _clifford_conjugation_images(qc)
            max_err = 0.0
            for idx, (sgn, letters) in enumerate(imgs):
                j = idx % 3
                pin = full_pauli(["X" if (idx < 3 and i == j) else ("Z" if idx >= 3 and i == j else "I") for i in range(3)], 3)
                pred = sgn * full_pauli(letters, 3)
                act = U @ pin @ U.conj().T
                max_err = max(max_err, float(np.max(np.abs(act - pred))))
            single_gate_checks.append({"gate": name, "qpos": qpos, "max_conjugation_image_err": max_err})
    bad_cx_cy = [c for c in single_gate_checks if c["gate"] in ("cx", "cy") and c["max_conjugation_image_err"] > 1e-10]
    bad_other = [c for c in single_gate_checks if c["gate"] not in ("cx", "cy") and c["max_conjugation_image_err"] > 1e-10]
    out["conjugation_image_orientation_audit"] = {
        "single_gate_circuits_tested": len(single_gate_checks),
        "cx_cy_cases_tested": sum(1 for c in single_gate_checks if c["gate"] in ("cx", "cy")),
        "cx_cy_cases_wrong_image": len(bad_cx_cy),
        "non_cx_cy_cases_wrong_image": len(bad_other),
        "max_err_among_cx_cy": max(c["max_conjugation_image_err"] for c in single_gate_checks if c["gate"] in ("cx", "cy")),
        "max_err_among_others": max(c["max_conjugation_image_err"] for c in single_gate_checks if c["gate"] not in ("cx", "cy")),
        "root_cause": "basis_k(2) builds kron(M(letters[0]), M(letters[1])) with letters[0] on the LEFTMOST Kronecker factor = Qiskit qubit 1 (high bit), while _clifford_conjugation_images indexes in_sub via qpos=[qubit_of_first_operand, ...] placing qpos[0] (control for cx/cy) in slot 0 and writes out_sub[0] back to qpos[0]. Thus every cx(a,b)/cy(a,b) is propagated as if control/target were reversed (or equivalently with local tensor factor order inverted).",
    }

    # Validate our fast numpy circuit_matrix against Qiskit Operator on 80 random circuits
    rng_v = random.Random(2026)
    max_np_vs_qiskit = 0.0
    for _ in range(80):
        q = rand_pure_clifford(rng_v, rng_v.choice([2, 3]), rng_v.randint(5, 12))
        q.global_phase = rng_v.choice([0.0, 0.37, -0.42])
        max_np_vs_qiskit = max(max_np_vs_qiskit, float(np.max(np.abs(circuit_matrix(q) - Operator(q).data))))
    out["numpy_oracle_vs_qiskit_operator_max_diff_80_circuits"] = max_np_vs_qiskit

    # 2b. Main >=500 pos + >=500 neg pure Clifford fuzz (all 10 gates) and CNOT/CY-free subset
    fuzz_results = {}
    for label, allow_cx_cy, seed in [
        ("all_10_pure_clifford_gates_n2_to_n4", True, 12345),
        ("without_cx_cy_only_8_gates_n2_to_n4", False, 54321),
    ]:
        rng = random.Random(seed)
        stats = {"mod_true_pos_pairs": verdict_stats(), "mod_true_neg_pairs": verdict_stats(),
                 "mod_false_pos_pairs": verdict_stats(), "mod_false_neg_pairs": verdict_stats()}
        fp_examples = []
        fn_examples = []
        n_pos = 600
        n_neg = 600
        for pos_flag in (True, False):
            target_n = n_pos if pos_flag else n_neg
            done = 0
            while done < target_n:
                qa, qb = random_pure_clifford_pair(rng, pos_flag, allow_cx_cy)
                Ua, Ub = circuit_matrix(qa), circuit_matrix(qb)
                truth_mod_t = proj_diff(Ua, Ub) < 1e-10
                truth_mod_f = strict_diff(Ua, Ub) < 1e-10
                rt = exact_equivalent(qa, qb, True)
                rf = exact_equivalent(qa, qb, False)
                if pos_flag:
                    update_stats(stats["mod_true_pos_pairs"], rt, truth_mod_t)
                    update_stats(stats["mod_false_pos_pairs"], rf, truth_mod_f)
                else:
                    update_stats(stats["mod_true_neg_pairs"], rt, truth_mod_t)
                    update_stats(stats["mod_false_neg_pairs"], rf, truth_mod_f)
                # Record fresh FP/FN examples with non-h global_phase and pure mod=True
                if truth_mod_t is False and rt.get("equivalent") is True and len(fp_examples) < 5:
                    fp_examples.append({"qa": describe(qa), "qb": describe(qb), "qa_global_phase": float(qa.global_phase), "qb_global_phase": float(qb.global_phase), "oracle_projective_unitary_diff": proj_diff(Ua, Ub), "verdict": rt})
                if truth_mod_t is True and rt.get("equivalent") is False and len(fn_examples) < 5:
                    fn_examples.append({"qa": describe(qa), "qb": describe(qb), "oracle_projective_unitary_diff": proj_diff(Ua, Ub), "verdict": rt})
                done += 1
        all_keys = ["mod_true_pos_pairs", "mod_true_neg_pairs", "mod_false_pos_pairs", "mod_false_neg_pairs"]
        fuzz_results[label] = {
            "pos_pairs_tested": n_pos, "neg_pairs_tested": n_neg,
            "stats": stats,
            "totals_mod_true": {k: sum(stats[key][k] for key in all_keys[:2]) for k in ("FP", "FN", "abstain", "correct", "n_comparisons")},
            "totals_mod_false": {k: sum(stats[key][k] for key in all_keys[2:]) for k in ("FP", "FN", "abstain", "correct", "n_comparisons")},
            "fp_examples": fp_examples,
            "fn_examples": fn_examples,
        }
    out["pure_clifford_fuzz"] = fuzz_results

    # 2c. Minimal FP and minimal FN verified with Qiskit Operator AND mpmath 80 digits
    def build_from_desc(n, desc):
        qc = QuantumCircuit(n)
        for name, qpos in desc:
            getattr(qc, name)(*qpos)
        return qc

    min_cases = [
        ("MINIMAL_FP_2_vs_2", [("h", [0]), ("cx", [0, 1])], [("cz", [0, 1]), ("h", [0])]),
        ("MINIMAL_FP_2_vs_2_alt", [("cz", [1, 0]), ("h", [1])], [("h", [1]), ("cx", [1, 0])]),
        ("MINIMAL_FN_2_vs_2", [("h", [0]), ("cx", [1, 0])], [("cz", [0, 1]), ("h", [0])]),
    ]
    min_verified = []
    for label, da, db in min_cases:
        qa = build_from_desc(2, da)
        qb = build_from_desc(2, db)
        Ua_qk, Ub_qk = Operator(qa).data, Operator(qb).data
        Ma, Mb = mp_clifford_unitary(qa), mp_clifford_unitary(qb)
        mp_proj_res = mp_projective_residual(Ma, Mb)
        rt = exact_equivalent(qa, qb, True)
        rf = exact_equivalent(qa, qb, False)
        min_verified.append({
            "label": label, "n": 2, "qa_ops": da, "qb_ops": db,
            "mod_true": rt, "mod_false": rf,
            "qiskit_operator_projective_diff": proj_diff(Ua_qk, Ub_qk),
            "mpmath_80digit_projective_residual": mp_proj_res,
            "mpmath_80digit_confirms_projective_equal": mp_proj_res < 1e-60,
            "mpmath_80digit_confirms_projective_unequal": mp_proj_res > 0.5,
        })
    out["minimal_examples_mpmath80_and_qiskit_verified"] = min_verified

    # 2d. mpmath 80-digit random cross-validation of True verdicts (20 projectively equal True + FPs)
    rng_mp = random.Random(999)
    mp_cross = []
    checked_mp = 0
    attempts = 0
    while checked_mp < 24 and attempts < 5000:
        attempts += 1
        qa, qb = random_pure_clifford_pair(rng_mp, positive=True, allow_cx_cy=True)
        rt = exact_equivalent(qa, qb, True)
        if rt.get("equivalent") is True and rt.get("method") == "exact_clifford_pauli_conjugation":
            Ua, Ub = circuit_matrix(qa), circuit_matrix(qb)
            oracle_eq = proj_diff(Ua, Ub) < 1e-10
            mp_res = mp_projective_residual(mp_clifford_unitary(qa), mp_clifford_unitary(qb))
            mp_cross.append({"numpy_oracle_eq": oracle_eq, "mpmath80_projective_residual": mp_res, "mpmath80_eq": mp_res < 1e-50, "agrees": (oracle_eq == (mp_res < 1e-50))})
            checked_mp += 1
    out["mpmath80_random_True_verdict_crosscheck"] = {
        "n_checked": len(mp_cross),
        "numpy_oracle_agreement_with_mpmath80": sum(1 for c in mp_cross if c["agrees"]),
        "mpmath80_confirmed_FP_among_True_verdicts": sum(1 for c in mp_cross if not c["mpmath80_eq"]),
    }

    # 2e. global_phase check isolated (no cx/cy)
    gp_stats = {"mod_true_True_correct": 0, "mod_true_FP": 0, "mod_true_tests": 0, "mod_false_abstain_or_correct": 0, "mod_false_tests": 0}
    rng_gp = random.Random(777)
    for _ in range(100):
        qa = rand_pure_clifford(rng_gp, rng_gp.choice([2, 3, 4]), 10, allow_cx_cy=False)
        qb = qa.copy()
        qa.global_phase = 0.37
        qb.global_phase = -0.29
        rt = exact_equivalent(qa, qb, True)
        rf = exact_equivalent(qa, qb, False)
        gp_stats["mod_true_tests"] += 1
        gp_stats["mod_false_tests"] += 1
        if rt.get("equivalent") is True:
            gp_stats["mod_true_True_correct"] += 1
        else:
            gp_stats["mod_true_FP"] += 1  # not FP of unitary, but failure to confirm; track separately below
        if rf.get("equivalent") is None and rf.get("supported") is False:
            gp_stats["mod_false_abstain_or_correct"] += 1
    gp_stats.pop("mod_true_FP")
    gp_stats["mod_true_failed_to_confirm"] = gp_stats["mod_true_tests"] - gp_stats["mod_true_True_correct"]
    out["global_phase_isolated_no_cx_cy_100_pairs"] = gp_stats

    # 3. Non-Clifford domain-outside equivalence: never returns True from fallback
    noncliff = {"n_pairs": 0, "pairs_with_nonclifford_gate": 0, "returned_True": 0, "returned_True_from_fallback": 0, "returned_False": 0, "abstained": 0}
    rng_nc = random.Random(31337)
    for _ in range(150):
        n = rng.choice([2, 3, 4])
        qa = QuantumCircuit(n)
        has_noncliff = False
        for _ in range(8):
            if rng.random() < 0.5:
                qa.h(rng.randrange(n))
            else:
                qa.rz(rng.choice([0.37, math.sqrt(2), 1e-12, math.pi / 5]), rng.randrange(n))
                has_noncliff = True
        if not has_noncliff:
            qa.rz(0.37, 0)
        qb = qa.copy()
        # insert h;h identity mid-circuit so genuinely equivalent but contains h and rz -> non-symbolic & non-Clifford
        pos = rng.randint(0, len(qb.data))
        extra = QuantumCircuit(n)
        extra.h(0); extra.h(0)
        new_data = list(qb.data[:pos]) + list(extra.data) + list(qb.data[pos:])
        qb.data = new_data
        if rng.random() < 0.5:
            qb.global_phase = 0.41  # still mod=True equivalent
        rt = exact_equivalent(qa, qb, True)
        noncliff["n_pairs"] += 1
        noncliff["pairs_with_nonclifford_gate"] += 1
        if rt.get("equivalent") is True:
            noncliff["returned_True"] += 1
            if rt.get("method") != "exact_symbolic_phase_polynomial_rational_and_dyadic_angles":
                noncliff["returned_True_from_fallback"] += 1
        elif rt.get("equivalent") is False:
            noncliff["returned_False"] += 1
        else:
            noncliff["abstained"] += 1
    out["non_clifford_outside_symbolic_mixed_h_rz_equivalent_150_pairs"] = noncliff

    # 4. equivalence_scale.json + r5=25.6 + N=16/256 symbolic spot checks
    scale_d = json.loads(paths["equivalence_scale_json"].read_text(encoding="utf-8"))
    sc_d = json.loads(paths["scorecard_json"].read_text(encoding="utf-8")) if paths["scorecard_json"].exists() else {}
    rng_s = random.Random(8888)
    scale_spot = {}
    for n in (16, 256):
        pos_ok = 0
        neg_rejected = 0
        for _ in range(5):
            qa = QuantumCircuit(n)
            for _ in range(40):
                g = rng_s.choice(["x", "cx", "rz", "p", "t", "s", "z"])
                if g == "cx":
                    a, b = rng_s.sample(range(n), 2)
                    qa.cx(a, b)
                elif g in ("rz", "p"):
                    getattr(qa, g)(rng_s.choice([math.sqrt(2), math.e, 0.7, math.pi / 4]), rng_s.randrange(n))
                else:
                    getattr(qa, g)(rng_s.randrange(n))
            qb = qa.copy()
            # mid-circuit exact L;L^-1 identity insertion
            pos = len(qb.data) // 2
            mid = QuantumCircuit(n)
            a, b = rng_s.sample(range(n), 2)
            mid.cx(a, b); mid.cx(a, b)
            mid.rz(math.sqrt(2), 0); mid.rz(-math.sqrt(2), 0)
            qb.data = list(qb.data[:pos]) + list(mid.data) + list(qb.data[pos:])
            rt = exact_equivalent(qa, qb, True)
            if rt["equivalent"] is True and rt["method"] == "exact_symbolic_phase_polynomial_rational_and_dyadic_angles":
                pos_ok += 1
            # negative: 1-ulp / 1e-15 perturbation on rz
            qn = qb.copy()
            qn.rz(1e-15, n - 1)
            rn = exact_equivalent(qa, qn, True)
            if rn["equivalent"] is False:
                neg_rejected += 1
        scale_spot[f"n_{n}"] = {"pos_passed_out_of_5": pos_ok, "neg_rejected_out_of_5": neg_rejected}
    out["equivalence_scale_and_r5_check"] = {
        "max_exact_qubit_width": scale_d.get("max_exact_qubit_width"),
        "verified_by_script": scale_d.get("verified_by_script"),
        "scorecard_r5_ratio": (sc_d.get("ratios") or {}).get("r5"),
        "symbolic_spot_checks": scale_spot,
        "equivalence_scale_sha256_after_all_checks": sha256_file(paths["equivalence_scale_json"]),
        "equivalence_scale_sha256_unchanged_during_audit": sha256_file(paths["equivalence_scale_json"]) == out["file_integrity"]["equivalence_scale_json"]["sha256"],
    }

    # 5. Large-n (n>10 old domain boundary) pure Clifford non-symbolic check vs Qiskit Clifford tableau
    from qiskit.quantum_info import Clifford
    large_cliff = {"n_pairs": 0, "mod_true_FP": 0, "mod_true_FN": 0, "mod_true_abstain": 0, "mod_false_FP": 0, "widths": sorted({11, 12, 16})}
    rng_lc = random.Random(4242)
    for n in (11, 12, 16):
        for _ in range(20):
            qa = rand_pure_clifford(rng_lc, n, 40, allow_cx_cy=True)
            qb = qa.copy() if rng_lc.random() < 0.5 else rand_pure_clifford(rng_lc, n, 40, allow_cx_cy=True)
            if rng_lc.random() < 0.5:
                qb.global_phase = float(qb.global_phase) + 0.37
            ca_t = Clifford(qa)
            cb_t = Clifford(qb)
            # projective Clifford equality: stabilizer tableaux equal (Clifford.__eq__ compares full stabilizer+destab tableau)
            eq_proj = (ca_t.tableau == cb_t.tableau).all()
            rt = exact_equivalent(qa, qb, True)
            rf = exact_equivalent(qa, qb, False)
            large_cliff["n_pairs"] += 1
            if rt.get("equivalent") is True and not eq_proj:
                large_cliff["mod_true_FP"] += 1
            if rt.get("equivalent") is False and eq_proj:
                large_cliff["mod_true_FN"] += 1
            if rt.get("equivalent") is None:
                large_cliff["mod_true_abstain"] += 1
            if rf.get("equivalent") is True:
                # strict global phase equality check for small enough? At n>=11 use statevector on |0> only not enough;
                # pure Clifford in fallback never returns True in mod=False mode (abstains when images match)
                large_cliff["mod_false_FP"] += 1
    out["large_n_pure_clifford_n11_12_16_tableau_crosscheck"] = large_cliff

    # 6. Non-unitary measure/reset and n>10 mixed abstention
    abst_extra = []
    qm1 = QuantumCircuit(3); qm1.h(0); qm1.measure(0, 0) if qm1.clbits else None
    qm1 = QuantumCircuit(3, 1); qm1.h(0); qm1.measure(0, 0)
    qm2 = qm1.copy()
    abst_extra.append(("measure_identical_circuits_mod_true", exact_equivalent(qm1, qm2, True)))
    qr1 = QuantumCircuit(3); qr1.h(0); qr1.reset(0)
    qr2 = qr1.copy()
    abst_extra.append(("reset_identical_circuits_mod_true", exact_equivalent(qr1, qr2, True)))
    for n in (12, 20):
        qa = QuantumCircuit(n); qa.h(0); qa.rz(math.sqrt(2), 1); qa.cx(0, 2)
        qb = qa.copy()
        abst_extra.append((f"n{n}_mixed_h_rz_identical_circuit", exact_equivalent(qa, qb, True)))
    out["nonunitary_and_large_n_mixed_abstention"] = [{"case": c, "result": r} for c, r in abst_extra]

    out["independent_equiv_sha256_at_end"] = sha256_file(ROOT / "verification_suite" / "independent_equiv.py")
    out["file_unchanged_during_audit"] = (
        out["independent_equiv_sha256_at_end"] == out["independent_equiv_sha256_at_start"]
        and out["equivalence_scale_and_r5_check"]["equivalence_scale_sha256_unchanged_during_audit"]
    )
    out["duration_seconds"] = time.time() - t0
    (OUT_DIR / "ff_post_1_reaudit_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Wrote ff_post_1_reaudit_results.json in", round(out["duration_seconds"], 2), "s")
    print("FF_POST_1 original probes all abstained:", out["ff_post_1_original_probes"]["all_abstained_supported_false_eq_none"])
    print("Orientation audit:", out["conjugation_image_orientation_audit"])
    for label, fr in fuzz_results.items():
        print("FUZZ", label, "mod_true totals:", fr["totals_mod_true"], "mod_false totals:", fr["totals_mod_false"])
    print("MP crosscheck:", out["mpmath80_random_True_verdict_crosscheck"])
    print("Non-Clifford mixed:", noncliff)
    print("Scale check:", out["equivalence_scale_and_r5_check"])


if __name__ == "__main__":
    main()
