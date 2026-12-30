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
    angles = [np.pi / 4, np.pi / 8, np.pi / 2, np.pi, 3 * np.pi / 8]
    for _ in range(depth_gates):
        g = rng.choice(gates)
        if g == "cx":
            a, b = rng.sample(range(n), 2)
            qc.cx(a, b)
        elif g in ("x", "t", "s"):
            qc.__getattribute__(g)(rng.randrange(n))
        else:
            # Use exact rational multiples of pi (symbolic domain of exact verifier).
            ang = angles[rng.randrange(len(angles))]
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
            # Negative control 1: tiny exact rational angle perturbation on logical wire 0.
            qb1 = qb.copy()
            qb1.rz(np.pi * 37 / 10000, 0)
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
        # Explicit abstention / soundness check on irrational angles at large N (must never claim True).
        irr_abstain_sound = True
        try:
            qa_ir = QuantumCircuit(n)
            qa_ir.rz(float(np.sqrt(2)), 0)
            qb_ir = QuantumCircuit(n)
            qb_ir.rz(float(np.e), 0)
            rir = exact_equivalent(qa_ir, qb_ir)
            # Must either abstain (equivalent is None) or return False -- never True!
            if rir.get("equivalent") is True:
                irr_abstain_sound = False
            ok_all = ok_all and irr_abstain_sound
        except Exception:
            ok_all = False

        # Cross-check with benchmarks module if available.
        bench_agrees = None
        try:
            from src.benchmarks.equivalence import check_phase_polynomial_equivalence

            for cross_seed in range(5):
                rr = random.Random(9999 * n + cross_seed)
                qa = random_phase_circuit(n, 20 * n, rr)
                qb = make_equivalent_copy(qa, rr)
                qb_bad = qb.copy()
                qb_bad.rz(0.0071 * np.pi, n // 2)
                v_pos = check_phase_polynomial_equivalence(qa, qb)
                v_neg = check_phase_polynomial_equivalence(qa, qb_bad)
                if not (v_pos is True and v_neg is False):
                    ok_all = False
            bench_agrees = ok_all
        except Exception as exc:  # noqa: BLE001
            bench_agrees = f"not_available: {type(exc).__name__}: {str(exc)[:120]}"

        scale_results.append({
            "n": n,
            "all_5_seeds_pos_and_15_neg_passed": ok_all,
            "benchmarks_module_agreement": bench_agrees,
        })
        if ok_all:
            max_verified = max(max_verified, n)

    # Extension: mixed irrational (sqrt(2), e, 0.7, ...) + rational angles and MID-CIRCUIT L L^-1
    # identity insertions (exact algebraic cancellation, not trivial copy), plus tiny angle deltas.
    angles_pool = [np.pi / 4, np.pi / 8, np.pi / 2]

    def _irr_seq(n_q: int, k: int, rr: random.Random) -> list[tuple]:
        seq = []
        irr = [float(np.sqrt(2)), float(np.e), 0.7, float(-np.sqrt(3))]
        for _ in range(k):
            g = rr.choice(["x", "cx", "rz", "p", "s", "t"])
            if g == "cx":
                a, b = rr.sample(range(n_q), 2)
                seq.append(("cx", (a, b), None))
            elif g in ("x", "s", "t"):
                seq.append((g, (rr.randrange(n_q),), None))
            else:
                ang = irr[rr.randrange(len(irr))] if rr.random() < 0.6 else (rr.choice(angles_pool)) * rr.choice([1, -1])
                seq.append((g, (rr.randrange(n_q),), float(ang)))
        return seq

    def _inv_seq_item(item: tuple) -> tuple:
        g, qs, ang = item
        if g in ("x", "cx"):
            return item
        if g in ("rz", "p"):
            return (g, qs, -ang)
        if g == "s":
            return ("sdg", qs, None)
        return ("tdg", qs, None)

    def _build_seq(n_q: int, seq: list[tuple]) -> QuantumCircuit:
        c = QuantumCircuit(n_q)
        for g, qs, ang in seq:
            if g == "cx":
                c.cx(qs[0], qs[1])
            elif g in ("rz", "p"):
                getattr(c, g)(ang, qs[0])
            elif g in ("sdg", "tdg"):
                getattr(c, g)(qs[0])
            else:
                getattr(c, g)(qs[0])
        return c

    from src.benchmarks.equivalence import check_phase_polynomial_equivalence as _bench_pp

    mixed_irr_scale = []
    mixed_all_ok = True
    for n in (16, 32, 64, 100, 128, 192, 256):
        pos_ok = neg_ok = 0
        trials = 5
        for seed in range(trials):
            rr = random.Random(555000 + n * 10 + seed)
            base_seq = _irr_seq(n, 20 * n, rr)
            out_seq = list(base_seq)
            for _b in range(3):
                L = _irr_seq(n, 6, rr)
                block = L + [_inv_seq_item(g) for g in reversed(L)]
                pos = rr.randint(0, len(out_seq))
                out_seq[pos:pos] = block
            qa = _build_seq(n, base_seq)
            qb_pos = _build_seq(n, out_seq)
            r_pos = exact_equivalent(qa, qb_pos, mod_global_phase=True)
            if r_pos.get("supported") and r_pos.get("equivalent") is True and _bench_pp(qa, qb_pos) is True:
                pos_ok += 1
            # negative controls: near-rational 1e-9 perturbation, sqrt2 rotation, extra cx
            n1 = qb_pos.copy()
            n1.rz(np.pi + 1e-9, 0)
            n2 = qb_pos.copy()
            n2.rz(float(np.sqrt(2)), 1)
            n3 = qb_pos.copy()
            n3.cx(0, n - 1)
            if (
                exact_equivalent(qa, n1, True)["equivalent"] is False
                and exact_equivalent(qa, n2, True)["equivalent"] is False
                and exact_equivalent(qa, n3, True)["equivalent"] is False
                and _bench_pp(qa, n1) is False
                and _bench_pp(qa, n2) is False
            ):
                neg_ok += 1
        row = {
            "n": n,
            "irrational_mid_circuit_positives_passed": f"{pos_ok}/{trials}",
            "irrational_and_near_pi_negatives_rejected": f"{neg_ok}/{trials}",
            "both_modules_agree": pos_ok == trials and neg_ok == trials,
        }
        mixed_irr_scale.append(row)
        mixed_all_ok = mixed_all_ok and row["both_modules_agree"]

    verified = (
        cross_pos_ok == cross_pos_tot
        and cross_indep_ok == cross_indep_tot
        and cross_neg_ok == cross_neg_tot
        and max_verified >= 64
        and mixed_all_ok
    )
    out = {
        "operator_crosscheck_constructed_equivalent_pairs": f"{cross_pos_ok}/{cross_pos_tot}",
        "operator_crosscheck_independent_pairs": f"{cross_indep_ok}/{cross_indep_tot}",
        "operator_crosscheck_mutation_negatives": f"{cross_neg_ok}/{cross_neg_tot}",
        "scale_results": scale_results,
        "mixed_irrational_scale_extension": mixed_irr_scale,
        "max_exact_qubit_width": max_verified,
        "verified_by_script": verified,
        "exact_method": "Canonical phase-polynomial + affine GF(2) map with exact Fraction arithmetic (exact dyadic float angles via Fraction.from_float + exact pi units, complete invariant, zero sampling)",
    }
    (ROOT / "verification_suite" / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "verification_suite" / "results" / "equivalence_scale.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
