"""Re-run run_equivalence_scale.py checks strictly in memory (NO file writes to results/).

Imports pure helper functions from run_equivalence_scale and replicates its exact main()
logic without calling main() (which would overwrite equivalence_scale.json).
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np
from qiskit.quantum_info import Operator

import verification_suite.run_equivalence_scale as res
from verification_suite.independent_equiv import exact_equivalent
from src.benchmarks.equivalence import check_phase_polynomial_equivalence

OUT_DIR = ROOT / "verification_suite" / "redteam_metrics_post"
EQ_JSON = ROOT / "verification_suite" / "results" / "equivalence_scale.json"


def main() -> None:
    sha_before = hashlib.sha256(EQ_JSON.read_bytes()).hexdigest()
    rng = random.Random(20261230)
    cross_pos_ok = cross_pos_tot = cross_indep_ok = cross_indep_tot = cross_neg_ok = cross_neg_tot = 0

    for t in range(150):
        n = rng.randint(2, 7)
        qa = res.random_phase_circuit(n, 40, rng)
        qb = res.make_equivalent_copy(qa, rng) if t % 2 == 0 else res.random_phase_circuit(n, 40, rng)
        r = exact_equivalent(qa, qb)
        u0, u1 = Operator(qa).data, Operator(qb).data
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

    scale_results = []
    max_verified = 0
    for n in (16, 32, 64, 100, 128, 192, 256):
        ok_all = True
        for seed in range(5):
            r_local = random.Random(1000 * n + seed)
            qa = res.random_phase_circuit(n, 30 * n, r_local)
            qb = res.make_equivalent_copy(qa, r_local)
            r_eq = exact_equivalent(qa, qb)
            if not (r_eq["supported"] and r_eq["equivalent"]):
                ok_all = False
            qb1 = qb.copy()
            qb1.rz(np.pi * 37 / 10000, 0)
            if exact_equivalent(qa, qb1)["equivalent"] is not False:
                ok_all = False
            qb2 = qb.copy()
            qb2.swap(0, n - 1)
            if exact_equivalent(qa, qb2)["equivalent"] is not False:
                ok_all = False
            qb3 = qb.copy()
            qb3.cx(0, n - 1)
            if exact_equivalent(qa, qb3)["equivalent"] is not False:
                ok_all = False
        irr_ok = True
        qa_ir, qb_ir = res.QuantumCircuit(n), res.QuantumCircuit(n)
        qa_ir.rz(float(np.sqrt(2)), 0)
        qb_ir.rz(float(np.e), 0)
        if exact_equivalent(qa_ir, qb_ir).get("equivalent") is True:
            irr_ok = False
        ok_all = ok_all and irr_ok

        bench_agrees = True
        for cross_seed in range(5):
            rr = random.Random(9999 * n + cross_seed)
            qa = res.random_phase_circuit(n, 20 * n, rr)
            qb = res.make_equivalent_copy(qa, rr)
            qb_bad = qb.copy()
            qb_bad.rz(0.0071 * np.pi, n // 2)
            if not (check_phase_polynomial_equivalence(qa, qb) is True and check_phase_polynomial_equivalence(qa, qb_bad) is False):
                bench_agrees = False
        ok_all = ok_all and bool(bench_agrees)
        scale_results.append({"n": n, "ok_all": ok_all})
        if ok_all:
            max_verified = max(max_verified, n)

    # Also replicate mixed_irrational_scale_extension section
    angles_pool = [np.pi / 4, np.pi / 8, np.pi / 2]

    def _irr_seq(n_q, k, rr):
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

    def _inv_seq_item(item):
        g, qs, ang = item
        if g in ("x", "cx"):
            return item
        if g in ("rz", "p"):
            return (g, qs, -ang)
        if g == "s":
            return ("sdg", qs, None)
        return ("tdg", qs, None)

    def _build_seq(n_q, seq):
        c = res.QuantumCircuit(n_q)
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

    mixed_rows = []
    mixed_all_ok = True
    for n in (16, 32, 64, 100, 128, 192, 256):
        pos_ok = neg_ok = 0
        for seed in range(5):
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
            if r_pos.get("supported") and r_pos.get("equivalent") is True and check_phase_polynomial_equivalence(qa, qb_pos) is True:
                pos_ok += 1
            n1 = qb_pos.copy(); n1.rz(np.pi + 1e-9, 0)
            n2 = qb_pos.copy(); n2.rz(float(np.sqrt(2)), 1)
            n3 = qb_pos.copy(); n3.cx(0, n - 1)
            if (exact_equivalent(qa, n1, True)["equivalent"] is False
                and exact_equivalent(qa, n2, True)["equivalent"] is False
                and exact_equivalent(qa, n3, True)["equivalent"] is False
                and check_phase_polynomial_equivalence(qa, n1) is False
                and check_phase_polynomial_equivalence(qa, n2) is False):
                neg_ok += 1
        row_ok = pos_ok == 5 and neg_ok == 5
        mixed_all_ok = mixed_all_ok and row_ok
        mixed_rows.append({"n": n, "pos_ok": pos_ok, "neg_ok": neg_ok, "ok": row_ok})

    verified = (
        cross_pos_ok == cross_pos_tot
        and cross_indep_ok == cross_indep_tot
        and cross_neg_ok == cross_neg_tot
        and max_verified >= 64
        and mixed_all_ok
    )
    sha_after = hashlib.sha256(EQ_JSON.read_bytes()).hexdigest()
    out = {
        "operator_crosscheck_constructed_equivalent_pairs": f"{cross_pos_ok}/{cross_pos_tot}",
        "operator_crosscheck_independent_pairs": f"{cross_indep_ok}/{cross_indep_tot}",
        "operator_crosscheck_mutation_negatives": f"{cross_neg_ok}/{cross_neg_tot}",
        "scale_results": scale_results,
        "max_verified_in_memory": max_verified,
        "mixed_irrational_in_memory": mixed_rows,
        "verified_in_memory": verified,
        "equivalence_scale_json_sha256_unchanged_by_our_run": sha_before == sha_after,
    }
    (OUT_DIR / "scale_repro_in_memory.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
