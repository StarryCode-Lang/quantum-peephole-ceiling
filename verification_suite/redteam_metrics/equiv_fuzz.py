"""Adversarial fuzz test of exact equivalence verifiers (r5) + N=128/256 negative controls."""
from __future__ import annotations

import json
import math
import random
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics"
sys.path.insert(0, str(ROOT))

from verification_suite.independent_equiv import exact_equivalent  # noqa: E402
from src.benchmarks.equivalence import (  # noqa: E402
    compare_phase_polynomial,
    check_phase_polynomial_equivalence,
)


def append_gate(qc: QuantumCircuit, name: str, qs: tuple, ang=None):
    if name == "cx":
        qc.cx(qs[0], qs[1])
    elif name == "swap":
        qc.swap(qs[0], qs[1])
    elif name in ("x", "z", "s", "sdg", "t", "tdg"):
        getattr(qc, name)(qs[0])
    elif name in ("rz", "p"):
        getattr(qc, name)(ang, qs[0])
    else:
        raise ValueError(name)


def inv_gate(g):
    name, qs, ang = g
    if name in ("x", "cx", "swap"):
        return g
    if name == "rz":
        return ("rz", qs, -ang)
    if name == "p":
        return ("p", qs, -ang)
    if name == "z":
        return ("z", qs, None)
    if name == "s":
        return ("sdg", qs, None)
    if name == "sdg":
        return ("s", qs, None)
    if name == "t":
        return ("tdg", qs, None)
    if name == "tdg":
        return ("t", qs, None)
    raise ValueError(name)


def rand_seq(rng: random.Random, n: int, length: int, tricky: bool = True) -> list[tuple]:
    out = []
    irrat_pool = [0.7123456789123, math.sqrt(2), 0.9876543210123, math.e, 0.12345678901234]
    rat_angles = [0.0, math.pi, 2 * math.pi, -math.pi, math.pi / 2, math.pi / 4, 3 * math.pi / 16, -math.pi / 7]
    for _ in range(length):
        choices = ["x", "cx", "rz", "swap", "z", "t", "s", "p"]
        nm = rng.choice(choices)
        if nm == "cx":
            a, b = rng.sample(range(n), 2)
            out.append(("cx", (a, b), None))
        elif nm == "swap":
            a, b = rng.sample(range(n), 2)
            out.append(("swap", (a, b), None))
        elif nm in ("x", "z", "t", "s"):
            out.append((nm, (rng.randrange(n),), None))
        else:
            if tricky and rng.random() < 0.15:
                ang = rng.choice(irrat_pool) + (rng.uniform(-1e-11, 1e-11) if rng.random() < 0.3 else 0.0)
            else:
                ang = rng.choice(rat_angles) if rng.random() < 0.7 else rng.uniform(-2 * math.pi, 2 * math.pi)
            out.append((nm, (rng.randrange(n),), float(ang)))
    return out


def seq_to_qc(n: int, seq: list[tuple]) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for name, qs, ang in seq:
        append_gate(qc, name, qs, ang)
    return qc


def identity_insert_seq(rng: random.Random, n: int) -> list[tuple]:
    L = rand_seq(rng, n, rng.randint(2, 10))
    Linv = [inv_gate(g) for g in reversed(L)]
    return L + Linv


def make_tricky_positive(rng: random.Random, n: int) -> tuple[QuantumCircuit, QuantumCircuit]:
    base = rand_seq(rng, n, rng.randint(15, 45))
    # construct C' by splicing identity blocks L*L^-1 at random positions (mathematically exact identity)
    out = list(base)
    for _ in range(rng.randint(1, 4)):
        pos = rng.randint(0, len(out))
        block = identity_insert_seq(rng, n)
        out[pos:pos] = block
    qa = seq_to_qc(n, base)
    qb = seq_to_qc(n, out)
    return qa, qb


def operator_equiv(qa: QuantumCircuit, qb: QuantumCircuit, mod_global_phase: bool = True) -> bool:
    ua = Operator(qa).data
    ub = Operator(qb).data
    dim = ua.shape[0]
    if mod_global_phase:
        return bool(abs(np.trace(ua.conj().T @ ub)) / dim >= 1.0 - 1e-9)
    return bool(np.max(np.abs(ua - ub)) <= 1e-9)


def mutate_circuit(rng: random.Random, qc: QuantumCircuit) -> QuantumCircuit:
    qb = qc.copy()
    n = qb.num_qubits
    mode = rng.choice(["cx_add", "cx_change", "swap", "rz_add", "x_flip"])
    if mode == "cx_add":
        a, b = rng.sample(range(n), 2)
        qb.cx(a, b)
    elif mode == "cx_change":
        # find a cx gate and alter its target/control
        cx_insts = [(i, inst) for i, inst in enumerate(qb.data) if inst.operation.name == "cx"]
        if cx_insts:
            i, inst = rng.choice(cx_insts)
            qs = [qb.find_bit(q).index for q in inst.qubits]
            if len(qs) == 2:
                new_b = rng.choice([w for w in range(n) if w != qs[0]])
                # rebuild via data replacement: simplest is build a fresh circuit with replacement gate
                qnew = QuantumCircuit(n)
                for idx, ins in enumerate(qc.data):
                    nm = ins.operation.name
                    qpos = tuple(qc.find_bit(q).index for q in ins.qubits)
                    ang = ins.operation.params[0] if ins.operation.params else None
                    if idx == i:
                        if nm == "cx":
                            qnew.cx(qs[0], new_b)
                    else:
                        append_gate(qnew, nm, qpos, ang)
                qb = qnew
        else:
            qb.cx(0, 1)
    elif mode == "swap":
        a, b = rng.sample(range(n), 2)
        qb.swap(a, b)
    elif mode == "rz_add":
        qb.rz(0.137 * math.pi, rng.randrange(n))
    else:
        qb.x(rng.randrange(n))
    return qb


def classical_output_bitstring(qc: QuantumCircuit, init_state: int) -> int:
    """Exact classical bit evolution for pure x/cx/swap circuits via integer bitmask."""
    s = init_state
    for inst in qc.data:
        nm = inst.operation.name
        qs = [qc.find_bit(q).index for q in inst.qubits]
        if nm in ("barrier", "id", "rz", "p", "z", "s", "sdg", "t", "tdg"):
            # diagonal phase gates do not change computational basis bit values
            continue
        if nm == "x":
            s ^= 1 << qs[0]
        elif nm == "cx":
            if (s >> qs[0]) & 1:
                s ^= 1 << qs[1]
        elif nm == "swap":
            a, b = qs
            ba, bb = (s >> a) & 1, (s >> b) & 1
            if ba != bb:
                s ^= (1 << a) | (1 << b)
        else:
            raise ValueError(f"non-classical gate {nm}")
    return s


def affine_classical_sim(qc: QuantumCircuit, n: int) -> tuple[list[int], list[int]]:
    rows = [1 << i for i in range(n)]
    offs = [0] * n
    for inst in qc.data:
        nm = inst.operation.name
        qs = [qc.find_bit(q).index for q in inst.qubits]
        if nm in ("barrier", "id"):
            continue
        if nm == "x":
            offs[qs[0]] ^= 1
        elif nm == "cx":
            rows[qs[1]] ^= rows[qs[0]]
            offs[qs[1]] ^= offs[qs[0]]
        elif nm == "swap":
            rows[qs[0]], rows[qs[1]] = rows[qs[1]], rows[qs[0]]
            offs[qs[0]], offs[qs[1]] = offs[qs[1]], offs[qs[0]]
    return rows, offs


def run_large_n_test(n: int) -> dict:
    rng = random.Random(777000 + n)
    pos_ok_indep = pos_ok_bench = pos_total = 0
    neg_detected_indep = neg_detected_bench = neg_total = 0
    neg_bitstring_proven = 0

    for k in range(5):
        # Build base with rational multiples of pi only (exact rational turns)
        base = []
        for _ in range(20 * n):
            u = rng.random()
            q = rng.randrange(n)
            if u < 0.3:
                base.append(("x", (q,), None))
            elif u < 0.75:
                a, b = rng.sample(range(n), 2)
                base.append(("cx", (a, b), None))
            elif u < 0.85:
                a, b = rng.sample(range(n), 2)
                base.append(("swap", (a, b), None))
            else:
                t = rng.choice([0.0, 0.125, 0.25, -0.25, 0.5, -0.5, 0.125, 1.0 / 12.0])
                base.append(("rz", (q,), 2 * math.pi * t))
        qa = seq_to_qc(n, base)
        out = list(base)
        for _ in range(4):
            pos = rng.randint(0, len(out))
            out[pos:pos] = identity_insert_seq(rng, n)
        qb = seq_to_qc(n, out)
        # Verify via independent verifier
        vi = exact_equivalent(qa, qb)["equivalent"]
        vb = check_phase_polynomial_equivalence(qa, qb)
        pos_total += 1
        pos_ok_indep += int(vi is True)
        pos_ok_bench += int(vb is True)

        # Guaranteed non-equivalent negative controls: append extra X on wire k (distinct for each seed).
        # Since qb is mathematically identical to qa by L*L^-1 construction, appending X on wire k flips
        # affine offset bit k by 1 -> deterministic classical output bit differs on ALL 2^n basis inputs.
        qbad = qb.copy()
        qbad.x(k % n)
        init = rng.getrandbits(n)
        y_a = classical_output_bitstring(qa, init)
        y_b = classical_output_bitstring(qbad, init)
        ra, oa = affine_classical_sim(qa, n)
        rb2, ob2 = affine_classical_sim(qbad, n)
        assert (ra != rb2 or oa != ob2) and y_a != y_b
        neg_bitstring_proven += 1
        vi_neg = exact_equivalent(qa, qbad)["equivalent"]
        vb_neg = check_phase_polynomial_equivalence(qa, qbad)
        neg_total += 1
        neg_detected_indep += int(vi_neg is False)
        neg_detected_bench += int(vb_neg is False)

    # Also test large-N irrational-angle negative controls against BOTH verifiers
    qa_irr = QuantumCircuit(n)
    qb_irr = QuantumCircuit(n)
    for w in range(10):
        a, b = (w * 13) % n, ((w + 3) * 7 + 1) % n
        if a == b:
            b = (b + 1) % n
        qa_irr.cx(a, b)
        qb_irr.cx(a, b)
    qa_irr.rz(math.sqrt(2), 3)
    qb_irr.rz(math.e, 3)  # different irrational angle: provably different unitary

    # Near-rational perturbation negative control: rz(pi) vs rz(pi + 1e-9)
    q_rat = QuantumCircuit(n)
    q_rat_bad = QuantumCircuit(n)
    q_rat.rz(math.pi, 5)
    q_rat_bad.rz(math.pi + 1e-9, 5)

    return {
        "n": n,
        "positive_pairs": pos_total,
        "independent_equiv_pos_ok": pos_ok_indep,
        "benchmarks_phasepoly_pos_ok": pos_ok_bench,
        "proven_nonequivalent_negatives": neg_total,
        "bitstring_proven_nonequiv": neg_bitstring_proven,
        "independent_equiv_neg_detected": neg_detected_indep,
        "benchmarks_phasepoly_neg_detected": neg_detected_bench,
        "irrational_angle_swap_verifier_indep_says_equiv": bool(exact_equivalent(qa_irr, qb_irr)["equivalent"]),
        "irrational_angle_swap_benchmarks_says_equiv": bool(check_phase_polynomial_equivalence(qa_irr, qb_irr)),
        "rz_pi_plus_1e_9_verifier_indep_says_equiv": bool(exact_equivalent(q_rat, q_rat_bad)["equivalent"]),
        "rz_pi_plus_1e_9_benchmarks_says_equiv": bool(check_phase_polynomial_equivalence(q_rat, q_rat_bad)),
    }


def main() -> None:
    rng = random.Random(20261230)
    n_pairs = 200
    true_equiv_total = 0
    fn_indep = fn_bench = 0
    true_neg_total = 0
    fp_indep = fp_bench = 0
    raw_neg_not_operator_confirmed = 0
    unsupported_count = 0
    fp_examples = []
    fn_examples = []

    # 100 true-equivalent pairs + 100 attempted-mutation pairs
    for t in range(n_pairs):
        n = rng.randint(3, 7)
        if t < 100:
            qa, qb = make_tricky_positive(rng, n)
            # confirm with Operator (n<=7 safe)
            is_eq = operator_equiv(qa, qb, mod_global_phase=True)
        else:
            qa, qb_base = make_tricky_positive(rng, n)
            # apply identity to qb_base as well so both share nontrivial identities, then mutate
            qb = mutate_circuit(rng, qb_base)
            op_eq = operator_equiv(qa, qb, mod_global_phase=True)
            if op_eq:
                raw_neg_not_operator_confirmed += 1
            is_eq = op_eq
            if not is_eq:
                # double-check strict equality too? mod_global_phase=True is what verifier uses by default
                pass

        ri = exact_equivalent(qa, qb, mod_global_phase=True)
        rb = compare_phase_polynomial(qa, qb, mod_phase=True)
        if not ri.get("supported", False):
            unsupported_count += 1
        ei = bool(ri.get("equivalent")) if ri.get("supported") else False
        eb = bool(rb["equivalent"])

        if is_eq:
            true_equiv_total += 1
            if not ei:
                fn_indep += 1
                if len(fn_examples) < 5:
                    fn_examples.append({"t": t, "n": n, "reason": ri})
            if not eb:
                fn_bench += 1
        else:
            true_neg_total += 1
            if ei:
                fp_indep += 1
                if len(fp_examples) < 8:
                    # collect angle sets for diagnosis
                    ang_a = [float(ins.operation.params[0]) for ins in qa.data if ins.operation.params]
                    ang_b = [float(ins.operation.params[0]) for ins in qb.data if ins.operation.params]
                    fp_examples.append({"t": t, "n": n, "kind": "random_mutation", "same_angles_multiset": sorted(round(a, 9) for a in ang_a) == sorted(round(a, 9) for a in ang_b), "ang_a_sample": ang_a[:8], "ang_b_sample": ang_b[:8]})
            if eb:
                fp_bench += 1

    # Targeted adversarial false-positive probes on BOTH verifiers (all Operator-confirmed non-equivalent, n=2..4)
    targeted = []

    def add_probe(label, qa, qb, mod_phase=True):
        op_eq_mod = operator_equiv(qa, qb, mod_global_phase=True)
        op_eq_exact = operator_equiv(qa, qb, mod_global_phase=False)
        vi = exact_equivalent(qa, qb, mod_global_phase=mod_phase)
        vb = compare_phase_polynomial(qa, qb, mod_phase=mod_phase)
        targeted.append({
            "label": label,
            "operator_equiv_mod_global_phase": op_eq_mod,
            "operator_equiv_exact_matrix": op_eq_exact,
            "independent_equiv_verdict": vi.get("equivalent") if vi.get("supported") else f"unsupported:{vi}",
            "benchmarks_phasepoly_verdict": vb["equivalent"],
            "false_positive_mod_phase_independent": bool((not op_eq_mod) and vi.get("equivalent") is True),
            "false_positive_mod_phase_benchmarks": bool((not op_eq_mod) and vb["equivalent"] is True),
        })

    qa = QuantumCircuit(2)
    qb = QuantumCircuit(2)
    qa.rz(math.sqrt(2), 0)
    qb.rz(math.e, 0)
    add_probe("single rz(sqrt2) vs rz(e) on same wire", qa, qb)

    qa = QuantumCircuit(3)
    qb = QuantumCircuit(3)
    qa.cx(0, 1); qa.rz(math.sqrt(2), 1); qa.cx(1, 2)
    qb.cx(0, 1); qb.rz(0.9876543210987654, 1); qb.cx(1, 2)
    add_probe("cx-rz(irr1)-cx vs cx-rz(irr2)-cx", qa, qb)

    # Two different irrational angles but SAME count so sym_map IDs collide
    qa = QuantumCircuit(3)
    qb = QuantumCircuit(3)
    qa.rz(math.sqrt(2), 0); qa.rz(math.sqrt(3), 1)
    qb.rz(math.e, 0); qb.rz(math.pi / 7.12345, 1)
    add_probe("two irrational angles swapped values", qa, qb)

    # mod_global_phase=False probe: global phase differs by exp(i*0.3)
    qa = QuantumCircuit(2)
    qb = QuantumCircuit(2)
    qa.cx(0, 1)
    qb.cx(0, 1)
    qb.global_phase = 0.3
    add_probe("global phase 0 vs 0.3 with mod_phase=False", qa, qb, mod_phase=False)
    # Note: canonical_phase_form does NOT read qc.global_phase at all!
    add_probe("global phase 0 vs pi/2 (90 deg) with mod_phase=False", QuantumCircuit(2), (lambda q: (q.__setattr__('global_phase', math.pi/2), q)[1])(QuantumCircuit(2)), mod_phase=False)

    # p vs rz equivalence mod global phase vs exact
    qa = QuantumCircuit(1)
    qb = QuantumCircuit(1)
    qa.p(0.7, 0)
    qb.rz(0.7, 0)
    add_probe("p(0.7) vs rz(0.7) mod_phase=True", qa, qb, mod_phase=True)
    add_probe("p(0.7) vs rz(0.7) mod_phase=False", qa, qb, mod_phase=False)

    # Noncommuting middle swap error check: move rz past noncommuting cx? We construct C1 = cx(0,1); rz(t) on 0 vs C2 = rz(t) on 0; cx(0,1) -> actually cx(0,1) commutes with rz on CONTROL 0! Use rz on target 1 to NOT commute.
    qa = QuantumCircuit(2)
    qb = QuantumCircuit(2)
    qa.cx(0, 1); qa.rz(0.4, 1)
    qb.rz(0.4, 1); qb.cx(0, 1)
    add_probe("noncommuting rz(target) across cx control vs target order", qa, qb)

    # benchmark PhasePoly _to_pi_fraction collision probe: irrational near rational
    qa = QuantumCircuit(2)
    qb = QuantumCircuit(2)
    qa.rz(math.pi + 1e-9, 1)
    qb.rz(math.pi, 1)
    add_probe("rz(pi+1e-9) vs rz(pi) benchmarks rational rounding", qa, qb)

    large_n = [run_large_n_test(n) for n in (128, 256)]

    out = {
        "fuzz_small_n_200_pairs": {
            "true_equivalent_total_operator_confirmed": true_equiv_total,
            "true_non_equivalent_total_operator_confirmed": true_neg_total,
            "mutations_that_turned_out_equivalent_discarded_from_neg": raw_neg_not_operator_confirmed,
            "unsupported_count": unsupported_count,
            "independent_equiv_false_negatives": fn_indep,
            "independent_equiv_false_positives": fp_indep,
            "benchmarks_phasepoly_false_negatives": fn_bench,
            "benchmarks_phasepoly_false_positives": fp_bench,
            "fn_examples": fn_examples,
            "fp_examples": fp_examples,
        },
        "targeted_probes": targeted,
        "large_n_tests": large_n,
    }
    (OUT_DIR / "part2_equiv_fuzz.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
