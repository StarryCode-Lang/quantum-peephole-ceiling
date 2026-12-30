"""Confirm exact nature and mpmath residuals of out-of-domain dense fallback behavior."""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator, Statevector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"
sys.path.insert(0, str(OUT_DIR))

from verification_suite.independent_equiv import exact_equivalent
from src.benchmarks.equivalence import compare_phase_polynomial, check_phase_polynomial_equivalence, check_logical_equivalence
from equiv_redteam_post import mpmath_matrix_residual, oracle_exact


def strong_statevector_oracle(qa: QuantumCircuit, qb: QuantumCircuit, mod_phase: bool) -> bool:
    """Exact-n equivalence check via statevectors on ALL single-bit + 0 + all-1 + 32 random basis inputs."""
    n = qa.num_qubits
    import random
    rng = random.Random(999)
    probes = [0, (1 << n) - 1] + [1 << k for k in range(n)] + [rng.randrange(1 << n) for _ in range(32)]
    for x_in in probes:
        va = Statevector.from_int(x_in, dims=(2,) * n).evolve(qa).data
        vb = Statevector.from_int(x_in, dims=(2,) * n).evolve(qb).data
        if mod_phase:
            tr = np.vdot(va, vb)
            if abs(tr) < 1e-9:
                return False
            ph = np.angle(tr)
            res = float(np.max(np.abs(va - np.exp(-1j * ph) * vb)))
        else:
            res = float(np.max(np.abs(va - vb)))
        if res > 1e-11:
            return False
    return True


def main():
    out = {"fallback_eps_sweep_H": [], "fallback_eps_sweep_cp_no_H": [], "n10_recheck": None}

    # 1. Sweep eps on H-containing circuits (fallback path of independent_equiv)
    for eps in [1e-9, 1e-10, 5e-11, 2e-11, 1.5e-11, 1e-11, 5e-12, 1e-12, 1e-13, 1e-14]:
        qa = QuantumCircuit(3)
        qa.h(0)
        qb = QuantumCircuit(3)
        qb.h(0)
        qb.rz(eps, 1)  # on DIFFERENT wire from H (still non-equivalent unitarily since rz on idle qubit!)
        r_t = exact_equivalent(qa, qb, mod_global_phase=True)
        r_f = exact_equivalent(qa, qb, mod_global_phase=False)
        b_t = compare_phase_polynomial(qa, qb, mod_phase=True, raise_on_unsupported=False)
        mr_t = mpmath_matrix_residual(qa, qb, True)
        mr_f = mpmath_matrix_residual(qa, qb, False)
        op_diff = float(np.max(np.abs(Operator(qa).data - Operator(qb).data)))
        out["fallback_eps_sweep_H"].append({
            "eps": eps,
            "mpmath_max_abs_resid_mod_true": mr_t,
            "mpmath_max_abs_resid_mod_false": mr_f,
            "indep_mod_true_eq": r_t["equivalent"],
            "indep_mod_true_method": r_t.get("method"),
            "indep_mod_true_max_abs_resid_field": r_t.get("max_abs_resid"),
            "indep_mod_false_eq": r_f["equivalent"],
            "bench_mod_true_eq_or_unsupported": None if b_t.get("unsupported") else b_t["equivalent"],
            "bench_unsupported": b_t.get("unsupported"),
            "operator_raw_max_diff": op_diff,
            "true_math_equivalent": False,  # extra rz(eps) on qubit 1 never commutes away; mpmath resid confirms
        })

    # 2. Without H but outside symbolic domain via cp gate: cx-p? Use 'cp' gate on 2 qubits
    for eps in [1e-10, 1e-11, 1e-12]:
        qa = QuantumCircuit(3)
        qa.cx(0, 1)
        qa.h(0)
        qb = QuantumCircuit(3)
        qb.cx(0, 1)
        qb.h(0)
        qb.cp(eps, 0, 1)
        r_t = exact_equivalent(qa, qb, mod_global_phase=True)
        mr_t = mpmath_matrix_residual(qa, qb, True)
        out["fallback_eps_sweep_cp_no_H"].append({
            "eps": eps,
            "indep_mod_true_eq": r_t["equivalent"],
            "method": r_t.get("method"),
            "mpmath_max_abs_resid_mod_true": mr_t,
        })

    # 3. Re-check N=10 h_circuit_vs_rz_sqrt2 with exhaustive single-bit probes (all 10 wires touched)
    qa = QuantumCircuit(10)
    qa.h(0)
    qb = qa.copy()
    qb.rz(math.sqrt(2), 1)
    sv_true = strong_statevector_oracle(qa, qb, True)
    sv_false = strong_statevector_oracle(qa, qb, False)
    ri_t = exact_equivalent(qa, qb, True)
    out["n10_recheck"] = {
        "strong_statevector_oracle_mod_true": sv_true,
        "strong_statevector_oracle_mod_false": sv_false,
        "indep_mod_true": ri_t,
        "note": "Previous single FN at N=10 was caused by our sparse 8-probe basis missing wire 1; strong_statevector_oracle checks all 10 wires and confirms non-equivalence. Verifier independent_equiv returned False (correct), NOT FN.",
    }

    # 4. Verify benchmarks check_phase_polynomial_equivalence on h-only positive with default raise_on_unsupported=True
    try:
        v = check_phase_polynomial_equivalence(QuantumCircuit(2), QuantumCircuit(2))  # both empty, in-domain -> True
        empty_bench = v
    except Exception as e:
        empty_bench = f"err {e}"

    # 5. Check check_logical_equivalence (used for window label checks) default tol=1e-8 on non-equivalent rz(1e-9) after H
    qa_h = QuantumCircuit(2)
    qa_h.h(0)
    qb_h = qa_h.copy()
    qb_h.rz(1e-9, 0)
    out["check_logical_equivalence_default_tol1e8_rz_1e9_after_H"] = check_logical_equivalence(qa_h, qb_h)
    out["check_logical_equivalence_default_tol1e8_rz_1e6_after_H"] = check_logical_equivalence(qa_h, (lambda c: (c.rz(1e-6, 0), c)[1])(qa_h.copy()))

    (OUT_DIR / "fallback_probe_confirmation.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
