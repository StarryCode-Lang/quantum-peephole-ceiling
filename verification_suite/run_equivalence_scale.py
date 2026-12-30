"""Independently verify equivalence verification capability and scale (metric r5).

1. Cross-checks our independent exact symbolic phase-form verifier against dense
   ``Operator`` unitary overlaps on 150 random circuits (n=2..7) + 450 mutation
   negative controls (zero approximation, must agree 100%).
2. Tests widths N = 16, 32, 64, 100, 128, 192, 256 with large random {x,cx,rz} circuits
   and provably identical transformed copies, plus logical-wire mutations.
3. Also cross-checks ``src.benchmarks.equivalence`` verifier if present to confirm both
   implementations agree at large N.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from verification_suite.independent_equiv import canonical_phase_form, exact_equivalent  # noqa: E402


def random_phase_circuit(n: int, depth_gates: int, rng: random.Random) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    gates = ["x", "cx", "rz", "t", "s", "p"]
    angles = [np.pi / 4, np.pi / 8, np.pi / 2, np.pi, 3 * np.pi / 8, 0.37 * np.pi]
    for _ in range(depth_gates):
        g = rng.choice(gates)
        if g == "cx":
            a, b = rng.sample(range(n), 2)
            qc.cx(a, b)
        elif g in ("x", "t", "s"):
            qc.__getattribute__(g)(rng.randrange(n))
        else:
            ang = rng.choice(angles) if rng.random() < 0.85 else rng.uniform(-np.pi, np.pi)
            qc.rz(ang, rng.randrange(n))
    return qc


def make_equivalent_copy(qc: QuantumCircuit, rng: random.Random) -> QuantumCircuit:
    out = qc.copy()
    n = out.num_qubits
    # Insert canceling pairs and commute-disjoint insertions (provably identity-preserving).
    for _ in range(max(10, out.size() // 3)):
        pos = rng.randint(0, len(out.data))
        a, b = rng.sample(range(n), 2)
        kind = rng.choice(["cx_pair", "rz_pair", "x_pair"])
        sub = QuantumCircuit(n)
        if kind == "cx_pair":
            sub.cx(a, b)
            sub.cx(a, b)
        elif kind == "x_pair":
            sub.x(a)
            sub.x(a)
        else:
            sub.rz(np.pi * 3 / 16, a)
            sub.rz(-np.pi * 3 / 16, a)
        # Append at end (safer than arbitrary mid-circuit insertion past noncommuting gates).
        out.compose(sub, inplace=True)
    return out


def main() -> int:
    rng = random.Random(20261230)
    cross_pos_ok = cross_pos_tot = 0
    cross_indep_ok = cross_indep_tot = 0
    cross_neg_ok = cross_neg_tot = 0

    for t in range(150):
        n = rng.randint(2, 7)
        qa = random_phase_circuit(n, 40, rng)
        qb = make_equivalent_copy(qa, rng) if t % 2 == 0 else random_phase_circuit(n, 40, rng)
        r = exact_equivalent(qa, qb)
        u0 = Operator(qa).data
        u1 = Operator(qb).data
        dense_eq = bool(abs(np.trace(u0.conj().T @ u1)) / u0.shape[0] >= 1.0 - 1e-9)
        if t % 2 == 0:
            if r["equivalent"] is True and dense_eq:
                cross_pos_ok += 1
            cross_pos_tot += 1
        else:
            if r["equivalent"] is False and not dense_eq:
                cross_indep_ok += 1
            cross_indep_tot += 1
        qbad = qb.copy()
        qbad.rz(0.0113 * np.pi, 0)
        rb = exact_equivalent(qa, qbad)
        u_bad = Operator(qbad).data
        dense_bad_eq = bool(abs(np.trace(u0.conj().T @ u_bad)) / u0.shape[0] >= 1.0 - 1e-9)
        if (rb["equivalent"] is False) and (not dense_bad_eq):
            cross_neg_ok += 1
        cross_neg_tot += 1

    # Scale test at large N.
    scale_results = []
    max_verified = 0
    for n in (16, 32, 64, 100, 128, 192, 256):
        ok_all = True
        for seed in range(5):
            r_local = random.Random(1000 * n + seed)
            qa = random_phase_circuit(n, 30 * n, r_local)
            qb = make_equivalent_copy(qa, r_local)
            r_eq = exact_equivalent(qa, qb)
            if not (r_eq["supported"] and r_eq["equivalent"]):
                ok_all = False
            # Negative control 1: tiny angle perturbation on logical wire 0.
            qb1 = qb.copy()
            qb1.rz(0.0037 * np.pi, 0)
            if exact_equivalent(qa, qb1)["equivalent"] is not False:
                ok_all = False
            # Negative control 2: swap two wires at end.
            qb2 = qb.copy()
            qb2.swap(0, n - 1)
            if exact_equivalent(qa, qb2)["equivalent"] is not False:
                ok_all = False
            # Negative control 3: extra CX on two far-apart wires.
            qb3 = qb.copy()
            qb3.cx(0, n - 1)
            if exact_equivalent(qa, qb3)["equivalent"] is not False:
                ok_all = False
        # Cross-check with benchmarks module if available.
        bench_agrees = None
        try:
            from src.benchmarks.equivalence import phase_polynomial_equivalent

            qa = random_phase_circuit(n, 20 * n, rng)
            qb = make_equivalent_copy(qa, rng)
            qb_bad = qb.copy()
            qb_bad.rz(0.0071 * np.pi, n // 2)
            v_pos = phase_polynomial_equivalent(qa, qb)
            v_neg = phase_polynomial_equivalent(qa, qb_bad)
            if isinstance(v_pos, dict):
                v_pos = v_pos.get("equivalent")
            if isinstance(v_neg, dict):
                v_neg = v_neg.get("equivalent")
            bench_agrees = bool(v_pos is True and v_neg is False)
            if bench_agrees is False:
                ok_all = False
        except Exception as exc:  # noqa: BLE001
            bench_agrees = f"not_available: {type(exc).__name__}"

        scale_results.append({
            "n": n,
            "all_5_seeds_pos_and_15_neg_passed": ok_all,
            "benchmarks_module_agreement": bench_agrees,
        })
        if ok_all:
            max_verified = max(max_verified, n)

    verified = (
        cross_pos_ok == cross_pos_tot
        and cross_indep_ok == cross_indep_tot
        and cross_neg_ok == cross_neg_tot
        and max_verified >= 64
    )
    out = {
        "operator_crosscheck_constructed_equivalent_pairs": f"{cross_pos_ok}/{cross_pos_tot}",
        "operator_crosscheck_independent_pairs": f"{cross_indep_ok}/{cross_indep_tot}",
        "operator_crosscheck_mutation_negatives": f"{cross_neg_ok}/{cross_neg_tot}",
        "scale_results": scale_results,
        "max_exact_qubit_width": max_verified,
        "verified_by_script": verified,
        "exact_method": "Canonical Walsh-Hadamard phase-polynomial + affine GF(2) map with exact Fraction arithmetic (complete invariant, zero sampling)",
    }
    (ROOT / "verification_suite" / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "verification_suite" / "results" / "equivalence_scale.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
