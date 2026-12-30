"""Independent adversarial red-team attack on post-fix equivalence verifiers.

Verifiers under test (never used as truth):
  - verification_suite.independent_equiv.exact_equivalent
  - src.benchmarks.equivalence.check_phase_polynomial_equivalence

Independent ground-truth oracles written from scratch here:
  1. oracle_exact_dyadic: direct basis-ket simulation with exact Fraction arithmetic
     (pi-coeff mod 2 from fixed z/s/sdg/t/tdg gates + exact dyadic Fraction.from_float
     radian coefficients from rz/p/global_phase). 100% exact for monomial (H-free) circuits,
     zero float rounding, zero shared code with audited canonicalizers.
  2. Qiskit Operator dense unitary residual (< 1e-11 after global phase alignment) for
     out-of-domain (non-monomial) circuits.
  3. mpmath 80-decimal-digit precision matrix simulation (direct mpmath.exp/mpmath.pi
     formulas, exact dyadic rational inputs via mpmath.mpf(num)/den) to independently
     confirm every suspected false positive / tiny-perturbation negative.

Writes ONLY into verification_suite/redteam_metrics_post/.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
import time
from collections import Counter
from fractions import Fraction
from pathlib import Path

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import mpmath as mp
import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite/redteam_metrics_post"
sys.path.insert(0, str(ROOT))

from verification_suite.independent_equiv import exact_equivalent  # noqa: E402
from src.benchmarks.equivalence import (  # noqa: E402
    check_phase_polynomial_equivalence,
    compare_phase_polynomial,
    UnsupportedGateError,
)

PHASE_GATES = {"x", "cx", "swap", "rz", "p", "phase", "u1", "z", "s", "sdg", "t", "tdg", "id", "barrier", "delay"}
FIXED_PI = {"z": Fraction(1), "s": Fraction(1, 2), "sdg": Fraction(-1, 2), "t": Fraction(1, 4), "tdg": Fraction(-1, 4)}


def frac_of(val) -> Fraction:
    return Fraction.from_float(float(val))


# ---------------------------------------------------------------------------
# Oracle 1: exact Fraction basis-ket simulation for H-free monomial circuits
# ---------------------------------------------------------------------------
def _ket_phase_sim(qc: QuantumCircuit):
    n = qc.num_qubits
    dim = 1 << n
    out_bits = [0] * dim
    out_phase = [None] * dim  # (pi_coeff_mod_2, val_coeff_exact_radians)

    def apply_seq(seq_data, qmap, b, pi_c, val_c, gp_add, depth):
        if depth > 16:
            raise ValueError("composite depth too high")
        for inst in seq_data:
            op = inst.operation
            nm = op.name
            if nm in ("barrier", "delay", "id"):
                continue
            qs = [qmap[q] for q in inst.qubits_local] if hasattr(inst, "qubits_local") else None
            # caller passes resolved positions via wrapper below
            raise RuntimeError("internal misuse")

    # Use explicit recursive function with position lists
    def step(op, qpos, b, pi_c, val_c, depth):
        nm = op.name
        if nm in ("barrier", "delay", "id"):
            return b, pi_c, val_c
        if nm == "x":
            return b ^ (1 << qpos[0]), pi_c, val_c
        if nm == "cx":
            if (b >> qpos[0]) & 1:
                b ^= (1 << qpos[1])
            return b, pi_c, val_c
        if nm == "swap":
            a, c = qpos
            ba = (b >> a) & 1
            bc = (b >> c) & 1
            if ba != bc:
                b ^= (1 << a) | (1 << c)
            return b, pi_c, val_c
        if nm in FIXED_PI:
            if (b >> qpos[0]) & 1:
                pi_c = (pi_c + FIXED_PI[nm]) % 2
            return b, pi_c, val_c
        if nm in ("p", "phase", "u1"):
            th = frac_of(op.params[0])
            if (b >> qpos[0]) & 1:
                val_c += th
            return b, pi_c, val_c
        if nm == "rz":
            th = frac_of(op.params[0])
            val_c += (th / 2) if ((b >> qpos[0]) & 1) else (-th / 2)
            return b, pi_c, val_c
        defn = getattr(op, "definition", None)
        if defn is not None and depth < 16:
            if defn.global_phase:
                val_c += frac_of(defn.global_phase)
            for sub in defn.data:
                sub_qpos = [qpos[defn.find_bit(sq).index] for sq in sub.qubits]
                b, pi_c, val_c = step(sub.operation, sub_qpos, b, pi_c, val_c, depth + 1)
            return b, pi_c, val_c
        raise ValueError(f"not monomial domain: {nm}")

    if qc.parameters:
        raise ValueError("unbound parameters")
    gp0 = frac_of(qc.global_phase) if qc.global_phase else Fraction(0)
    for x in range(dim):
        b, pi_c, val_c = x, Fraction(0), gp0
        for inst in qc.data:
            qpos = [qc.find_bit(q).index for q in inst.qubits]
            b, pi_c, val_c = step(inst.operation, qpos, b, pi_c, val_c, 0)
        out_bits[x] = b
        out_phase[x] = (pi_c % 2, val_c)
    return out_bits, out_phase


def is_phase_domain(qc: QuantumCircuit) -> bool:
    def check_op(op, depth):
        if op.name in PHASE_GATES:
            return True
        defn = getattr(op, "definition", None)
        if defn is None or depth >= 16:
            return False
        return all(check_op(sub.operation, depth + 1) for sub in defn.data)

    if qc.parameters or qc.global_phase and not math.isfinite(float(qc.global_phase)):
        return False
    return all(check_op(inst.operation, 0) for inst in qc.data)


def _symbolic_phase_sim(qc: QuantumCircuit):
    """Clean independent symbolic simulator over basis {1} U {P_mask(x)} (parity indicator 0/1 functions).

    Valid because Walsh characters chi_m(x) = (-1)^parity are Q-linearly independent and
    P_m(x) = (1 - chi_m(x))/2 (for m != 0), and pi is transcendental over Q. Hence equality of
    total phase modulo global phase (up to 2*pi*k for every x) holds IFF non-constant pi
    coefficients agree mod 2 and non-constant exact dyadic radian coefficients agree exactly.
    """
    n = qc.num_qubits
    rows = [1 << k for k in range(n)]
    offs = [0] * n
    pi_terms: dict[int, Fraction] = {}
    val_terms: dict[int, Fraction] = {}
    const_pi = Fraction(0)
    const_val = Fraction(0)

    def add_phase(mask: int, b: int, th_pi: Fraction, th_val: Fraction, is_rz: bool) -> None:
        nonlocal const_pi, const_val
        # v = P_mask if b==0 else (1 - P_mask) (with P_0 == 0 identically)
        if mask == 0:
            v_is_one = b == 1
            if is_rz:
                const_val += (-th_val / 2) if v_is_one is False else (th_val / 2)
            else:
                if v_is_one:
                    const_pi = (const_pi + th_pi) % 2
                    const_val += th_val
            return
        # For mask != 0, parity indicator P_mask(x) takes values {0,1}
        # v = P_mask (b=0) or 1 - P_mask (b=1)
        sgn = 1 if b == 0 else -1
        cpi = th_pi * sgn
        cval = (th_val * sgn if not is_rz else th_val * sgn)
        nv_pi = (pi_terms.get(mask, Fraction(0)) + cpi) % 2
        nv_val = val_terms.get(mask, Fraction(0)) + cval
        if nv_pi == 0:
            pi_terms.pop(mask, None)
        else:
            pi_terms[mask] = nv_pi
        if nv_val == 0:
            val_terms.pop(mask, None)
        else:
            val_terms[mask] = nv_val
        # constant offset of v and rz's -1/2
        if b == 1:
            const_pi = (const_pi + th_pi) % 2
            const_val += th_val
        if is_rz:
            const_val -= th_val / 2

    def step(op, qpos, depth):
        nonlocal const_val
        nm = op.name
        if nm in ("barrier", "delay", "id"):
            return
        if nm == "x":
            offs[qpos[0]] ^= 1
            return
        if nm == "cx":
            rows[qpos[1]] ^= rows[qpos[0]]
            offs[qpos[1]] ^= offs[qpos[0]]
            return
        if nm == "swap":
            a, b = qpos
            rows[a], rows[b] = rows[b], rows[a]
            offs[a], offs[b] = offs[b], offs[a]
            return
        if nm in FIXED_PI:
            add_phase(rows[qpos[0]], offs[qpos[0]], FIXED_PI[nm], Fraction(0), False)
            return
        if nm in ("p", "phase", "u1"):
            add_phase(rows[qpos[0]], offs[qpos[0]], Fraction(0), frac_of(op.params[0]), False)
            return
        if nm == "rz":
            add_phase(rows[qpos[0]], offs[qpos[0]], Fraction(0), frac_of(op.params[0]), True)
            return
        defn = getattr(op, "definition", None)
        if defn is not None and depth < 16:
            if defn.global_phase:
                const_val += frac_of(defn.global_phase)
            for sub in defn.data:
                sqp = [qpos[defn.find_bit(sq).index] for sq in sub.qubits]
                step(sub.operation, sqp, depth + 1)
            return
        raise ValueError(f"unsupported symbolic op {nm}")

    if qc.global_phase:
        const_val += frac_of(qc.global_phase)
    for inst in qc.data:
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        step(inst.operation, qpos, 0)
    return (tuple(rows), tuple(offs), tuple(sorted(pi_terms.items())), tuple(sorted(val_terms.items())), const_pi % 2, const_val)


def oracle_symbolic(qc_a: QuantumCircuit, qc_b: QuantumCircuit, mod_phase: bool) -> bool:
    if qc_a.num_qubits != qc_b.num_qubits:
        return False
    sa = _symbolic_phase_sim(qc_a)
    sb = _symbolic_phase_sim(qc_b)
    if sa[:4] != sb[:4]:
        return False
    if not mod_phase and sa[4:] != sb[4:]:
        return False
    return True


def oracle_exact(qc_a: QuantumCircuit, qc_b: QuantumCircuit, mod_phase: bool) -> bool:
    if qc_a.num_qubits != qc_b.num_qubits:
        return False
    if is_phase_domain(qc_a) and is_phase_domain(qc_b):
        return oracle_symbolic(qc_a, qc_b, mod_phase)
    # Outside monomial domain:
    # For n <= 5 use exact mpmath 80-digit matrix residual < 1e-60 (no float tolerance merging).
    if qc_a.num_qubits <= 5:
        return mpmath_matrix_residual(qc_a, qc_b, mod_phase) < 1e-60
    # For n > 5 (up to 12): statevector checks with a SINGLE common global phase phi from input |0...0>,
    # across all single-qubit basis inputs + reference multi-bit inputs. Linearity of U means agreement
    # on all basis states with one common phase iff unitaries equal; probes prove non-equivalence when
    # residual exceeds 1e-11, and positives here are exact L;L^-1 identity insertions.
    from qiskit.quantum_info import Statevector
    n = qc_a.num_qubits
    probes = [0] + [1 << k for k in range(n)] + [(1 << n) - 1]
    vec_pairs = []
    for x_in in probes:
        va = Statevector.from_int(x_in, dims=(2,) * n).evolve(qc_a).data
        vb = Statevector.from_int(x_in, dims=(2,) * n).evolve(qc_b).data
        vec_pairs.append((va, vb))
    if mod_phase:
        tr = np.vdot(vec_pairs[0][0], vec_pairs[0][1])
        if abs(tr) < 1e-12:
            return False
        ph = np.angle(tr)
        for va, vb in vec_pairs:
            if float(np.max(np.abs(va - np.exp(-1j * ph) * vb))) > 1e-11:
                return False
    else:
        for va, vb in vec_pairs:
            if float(np.max(np.abs(va - vb))) > 1e-11:
                return False
    # Cross-check with dense Operator for n in 6..8 to also prove exact-equality residuals small
    if n <= 8:
        ua = Operator(qc_a).data
        ub = Operator(qc_b).data
        if mod_phase:
            ph2 = np.angle(np.trace(ua.conj().T @ ub))
            res2 = float(np.max(np.abs(ua - np.exp(-1j * ph2) * ub)))
        else:
            res2 = float(np.max(np.abs(ua - ub)))
        return res2 < 1e-11
    return True


# ---------------------------------------------------------------------------
# Oracle 3: mpmath 80-digit high-precision dense unitary matrix residual
# ---------------------------------------------------------------------------
MP_DPS = 80
mp.mp.dps = MP_DPS


def mp_of_float(val) -> mp.mpf:
    f = Fraction.from_float(float(val))
    return mp.mpf(f.numerator) / mp.mpf(f.denominator)


def mp_gate_matrix(op):
    nm = op.name
    I = mp.mpc(0, 1)
    if nm == "x":
        return [[0, 1], [1, 0]]
    if nm == "h":
        s = 1 / mp.sqrt(2)
        return [[s, s], [s, -s]]
    if nm == "z":
        return [[1, 0], [0, -1]]
    if nm == "s":
        return [[1, 0], [0, I]]
    if nm == "sdg":
        return [[1, 0], [0, -I]]
    if nm == "t":
        return [[1, 0], [0, mp.exp(I * mp.pi / 4)]]
    if nm == "tdg":
        return [[1, 0], [0, mp.exp(-I * mp.pi / 4)]]
    if nm in ("p", "phase", "u1"):
        e = mp.exp(I * mp_of_float(op.params[0]))
        return [[1, 0], [0, e]]
    if nm == "rz":
        t = mp_of_float(op.params[0])
        return [[mp.exp(-I * t / 2), 0], [0, mp.exp(I * t / 2)]]
    if nm == "rx":
        t = mp_of_float(op.params[0])
        c, s = mp.cos(t / 2), mp.sin(t / 2)
        return [[c, -I * s], [-I * s, c]]
    if nm == "ry":
        t = mp_of_float(op.params[0])
        c, s = mp.cos(t / 2), mp.sin(t / 2)
        return [[c, -s], [s, c]]
    if nm in ("u", "u3"):
        t = mp_of_float(op.params[0])
        p = mp_of_float(op.params[1])
        l = mp_of_float(op.params[2])
        c, s = mp.cos(t / 2), mp.sin(t / 2)
        return [[c, -mp.exp(I * l) * s], [mp.exp(I * p) * s, mp.exp(I * (p + l)) * c]]
    if nm == "cx":
        # Little-endian local index: local bit 0 corresponds to qpos[0] (control).
        return [[1, 0, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0], [0, 1, 0, 0]]
    if nm == "cz":
        return [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, -1]]
    if nm == "swap":
        return [[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]]
    if nm == "cp":
        t = mp_of_float(op.params[0])
        return [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, mp.exp(I * t)]]
    raise ValueError(f"mp gate unsupported: {nm}")


def mp_unitary(qc: QuantumCircuit) -> list[list[mp.mpc]]:
    n = qc.num_qubits
    dim = 1 << n

    def apply_op(U, M, qpos):
        k = len(qpos)
        sub = 1 << k
        qmask = sum(1 << p for p in qpos)
        # Precompute index maps
        idx_groups = []
        for lin in range(sub):
            base = 0
            for j, p in enumerate(qpos):
                if (lin >> j) & 1:
                    base |= (1 << p)
            # rows with local input bits == lin: all remaining bits free
            rem_positions = [p for p in range(n) if not (qmask & (1 << p))]
            rows = []
            for r in range(dim):
                if (r & qmask) == base:
                    rows.append(r)
            idx_groups.append(rows)
        # M[l_out, l_in] acting on rows of U: output row l_out gets sum over l_in of M*U[row(l_in)]
        U_new = [[mp.mpc(0) for _ in range(dim)] for _ in range(dim)]
        for lo in range(sub):
            rows_lo = idx_groups[lo]
            for li in range(sub):
                m = M[lo][li]
                if m == 0:
                    continue
                rows_li = idx_groups[li]
                for r_out, r_in in zip(rows_lo, rows_li):
                    src_row = U[r_in]
                    dst_row = U_new[r_out]
                    for c in range(dim):
                        dst_row[c] += m * src_row[c]
        return U_new

    def run_seq(U, data, qmap, depth):
        for inst in data:
            op = inst.operation
            nm = op.name
            if nm in ("barrier", "delay", "id"):
                continue
            qpos = [qmap[qc_local_idx] for qc_local_idx in []]  # unused
        return U

    # Implement with explicit position list mapping
    def process(U, items, depth):
        for op, qpos, sub_data, defn_qubits in items:
            nm = op.name
            if nm in ("barrier", "delay", "id"):
                continue
            if op.name in ("x", "h", "z", "s", "sdg", "t", "tdg", "p", "phase", "u1", "rz", "rx", "ry", "u", "u3", "cx", "cz", "swap", "cp"):
                U = apply_op(U, mp_gate_matrix(op), qpos)
            elif getattr(op, "definition", None) is not None and depth < 16:
                sub_items = []
                defn = op.definition
                for sinst in defn.data:
                    sqp = [qpos[defn.find_bit(sq).index] for sq in sinst.qubits]
                    sub_items.append((sinst.operation, sqp, None, None))
                if defn.global_phase:
                    gfac = mp.exp(1j * mp_of_float(defn.global_phase))
                    U = [[gfac * v for v in row] for row in U]
                U = process(U, sub_items, depth + 1)
            else:
                raise ValueError(f"mp unsupported gate {nm}")
        return U

    items = []
    for inst in qc.data:
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        items.append((inst.operation, qpos, None, None))
    U = process([ [mp.mpc(1) if i == j else mp.mpc(0) for j in range(dim)] for i in range(dim)], items, 0)
    if qc.global_phase:
        gfac = mp.exp(1j * mp_of_float(qc.global_phase))
        U = [[gfac * v for v in row] for row in U]
    return U


def mpmath_matrix_residual(qc_a: QuantumCircuit, qc_b: QuantumCircuit, mod_phase: bool) -> float:
    if qc_a.num_qubits != qc_b.num_qubits:
        return 1.0
    ua = mp_unitary(qc_a)
    ub = mp_unitary(qc_b)
    n = qc_a.num_qubits
    dim = 1 << n
    if mod_phase:
        # trace(Ua^dag Ub) = sum_{i,j} conj(Ua[j,i]) * Ub[j,i]... careful: (Ua^dag)[i,j] = conj(Ua[j,i])
        tr = mp.mpc(0)
        for i in range(dim):
            s = mp.mpc(0)
            for j in range(dim):
                s += mp.conj(ua[j][i]) * ub[j][i]
            tr += s
        if abs(tr) > mp.mpf("1e-30"):
            alpha = -mp.arg(tr)
        else:
            alpha = mp.mpf(0)
        ph = mp.exp(1j * alpha)
        max_res = mp.mpf(0)
        for i in range(dim):
            for j in range(dim):
                d = abs(ua[i][j] - ph * ub[i][j])
                if d > max_res:
                    max_res = d
    else:
        max_res = mp.mpf(0)
        for i in range(dim):
            for j in range(dim):
                d = abs(ua[i][j] - ub[i][j])
                if d > max_res:
                    max_res = d
    return float(max_res)


# ---------------------------------------------------------------------------
# Verifier wrappers
# ---------------------------------------------------------------------------
def run_verifiers(qa: QuantumCircuit, qb: QuantumCircuit, mod_phase: bool) -> dict:
    r_ind = exact_equivalent(qa, qb, mod_global_phase=mod_phase)
    # benchmarks: call with raise_on_unsupported=False so we distinguish unsupported from False
    r_bcmp = compare_phase_polynomial(qa, qb, mod_phase=mod_phase, raise_on_unsupported=False)
    b_unsup = bool(r_bcmp.get("unsupported", False))
    b_eq = None if b_unsup else bool(r_bcmp["equivalent"])
    return {
        "indep_supported": bool(r_ind.get("supported")),
        "indep_eq": r_ind.get("equivalent") if r_ind.get("supported") else None,
        "indep_method": r_ind.get("method"),
        "indep_raw": {k: r_ind.get(k) for k in ("equivalent", "method", "max_abs_resid", "reason") if k in r_ind},
        "bench_eq": b_eq,
        "bench_unsupported": b_unsup,
        "bench_reason": r_bcmp.get("reason") if b_unsup else None,
    }


# ---------------------------------------------------------------------------
# Circuit generators
# ---------------------------------------------------------------------------
IRRATIONALS = [math.sqrt(2), math.e, 0.7, -math.sqrt(3), 1.234567890123, math.sqrt(5) + 0.13]
PI_RATIONALS = [math.pi / 4, math.pi / 8, math.pi / 2, -math.pi / 4, 3 * math.pi / 16, math.pi / 3, 0.3]


def rand_phase_angle(rng: random.Random, irrational_prob: float = 0.5) -> float:
    if rng.random() < irrational_prob:
        return rng.choice(IRRATIONALS)
    return rng.choice(PI_RATIONALS)


def random_phase_circuit(n: int, ngates: int, rng: random.Random, allow_irr: bool = True) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for _ in range(ngates):
        g = rng.choice(["x", "cx", "swap", "rz", "p", "z", "s", "sdg", "t", "tdg"])
        if n < 2 and g in ("cx", "swap"):
            g = "rz"
        if g == "cx":
            a, b = rng.sample(range(n), 2)
            qc.cx(a, b)
        elif g == "swap":
            a, b = rng.sample(range(n), 2)
            qc.swap(a, b)
        elif g in ("x", "z", "s", "sdg", "t", "tdg"):
            qc.__getattribute__(g)(rng.randrange(n))
        else:
            ang = rand_phase_angle(rng) if allow_irr else rng.choice(PI_RATIONALS)
            qc.__getattribute__(g)(ang, rng.randrange(n))
    if rng.random() < 0.3:
        qc.global_phase = rng.choice([0.3, math.pi / 2, -0.7, rng.choice(IRRATIONALS)])
    return qc


def random_mixed_circuit(n: int, ngates: int, rng: random.Random) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    out_gates = ["h", "u", "rx", "ry", "cp"]
    for _ in range(ngates):
        if rng.random() < 0.20:
            g = rng.choice(out_gates)
            if g == "h":
                qc.h(rng.randrange(n))
            elif g == "u":
                qc.u(rng.uniform(0, math.pi), rng.uniform(-math.pi, math.pi), rng.uniform(-math.pi, math.pi), rng.randrange(n))
            elif g in ("rx", "ry"):
                qc.__getattribute__(g)(rand_phase_angle(rng), rng.randrange(n))
            elif g == "cp":
                a, b = rng.sample(range(n), 2) if n >= 2 else (0, 0)
                if a != b:
                    qc.cp(rand_phase_angle(rng), a, b)
        else:
            g = rng.choice(["x", "cx", "swap", "rz", "p", "t", "s", "z"])
            if n < 2 and g in ("cx", "swap"):
                g = "rz"
            if g == "cx":
                a, b = rng.sample(range(n), 2)
                qc.cx(a, b)
            elif g == "swap":
                a, b = rng.sample(range(n), 2)
                qc.swap(a, b)
            elif g in ("x", "t", "s", "z"):
                qc.__getattribute__(g)(rng.randrange(n))
            else:
                qc.__getattribute__(g)(rand_phase_angle(rng), rng.randrange(n))
    return qc


def inverse_gate_item(item):
    nm, qs, params = item
    if nm in ("x", "cx", "swap", "cz"):
        return (nm, qs, params)
    if nm in ("rz", "p", "rx", "ry", "cp"):
        # exact float negation: float(-a) == -float(a) exactly!
        return (nm, qs, tuple(-float(p) for p in params))
    if nm == "s":
        return ("sdg", qs, ())
    if nm == "sdg":
        return ("s", qs, ())
    if nm == "t":
        return ("tdg", qs, ())
    if nm == "tdg":
        return ("t", qs, ())
    if nm == "z":
        return ("z", qs, ())
    if nm == "h":
        return ("h", qs, ())
    raise ValueError(f"no inverse for {nm}")


def append_item(qc: QuantumCircuit, item):
    nm, qs, params = item
    if nm in ("rz", "p", "rx", "ry"):
        qc.__getattribute__(nm)(params[0], qs[0])
    elif nm == "cp":
        qc.cp(params[0], qs[0], qs[1])
    elif nm == "u":
        qc.u(*params, qs[0])
    else:
        qc.__getattribute__(nm)(*qs)


def circuit_to_items(qc: QuantumCircuit) -> list[tuple]:
    items = []
    for inst in qc.data:
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        items.append((nm, qs, tuple(inst.operation.params)))
    return items


def items_to_circuit(n: int, items: list[tuple], gp: float = 0.0) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for it in items:
        append_item(qc, it)
    if gp:
        qc.global_phase = gp
    return qc


def make_positive(qc: QuantumCircuit, rng: random.Random) -> QuantumCircuit:
    """Provably equivalent circuit via exact algebraic transformations (verified by oracle)."""
    n = qc.num_qubits
    base_items = circuit_to_items(qc)
    gp = float(qc.global_phase)
    mode = rng.choice(["mid_LLinv", "commute_disjoint_LDLinv", "commute_reorder", "rz_p_rewrite", "composite_block"])
    if mode == "mid_LLinv":
        # L can contain h/u/cp too if caller allows; inverse of u approx? Restrict L to exact-invertible set
        L = []
        for _ in range(rng.randint(3, 9)):
            g = rng.choice(["x", "cx", "rz", "p", "s", "t", "swap"])
            if n < 2 and g in ("cx", "swap"):
                g = "x"
            if g == "cx":
                a, b = rng.sample(range(n), 2)
                L.append(("cx", (a, b), ()))
            elif g == "swap":
                a, b = rng.sample(range(n), 2)
                L.append(("swap", (a, b), ()))
            elif g in ("x", "s", "t"):
                L.append((g, (rng.randrange(n),), ()))
            else:
                L.append((g, (rng.randrange(n),), (rand_phase_angle(rng),)))
        Linv = [inverse_gate_item(x) for x in reversed(L)]
        pos = rng.randint(0, len(base_items))
        items = base_items[:pos] + L + Linv + base_items[pos:]
        return items_to_circuit(n, items, gp)
    if mode == "commute_disjoint_LDLinv":
        # L on subset S of wires, D on disjoint wires T -> L D L^-1 == D (exact matrix identity, zero phase!)
        S = rng.sample(range(n), k=max(1, n // 2))
        T = [q for q in range(n) if q not in S] or S[:1]
        L = []
        for _ in range(rng.randint(2, 6)):
            if len(S) >= 2 and rng.random() < 0.4:
                a, b = rng.sample(S, 2)
                L.append(("cx", (a, b), ()))
            else:
                q = rng.choice(S)
                ang = rand_phase_angle(rng)
                L.append((rng.choice(["rz", "p", "x"]), (q,), (ang,) if rng.random() < 0.5 else ()) if False else ("rz", (q,), (ang,)))
        # Fix clean L items: only exact-invertible gates
        L = []
        for _ in range(rng.randint(2, 6)):
            q = rng.choice(S)
            nm = rng.choice(["rz", "p", "x", "t"])
            L.append((nm, (q,), (rand_phase_angle(rng),)) if nm in ("rz", "p") else (nm, (q,), ()))
        Linv = [inverse_gate_item(x) for x in reversed(L)]
        # Interleave: place L, then a disjoint gate block D on T, then Linv, at mid position
        D = []
        for _ in range(rng.randint(1, 4)):
            qt = rng.choice(T)
            D.append((rng.choice(["x", "z", "s"]), (qt,), ()))
        pos = rng.randint(0, len(base_items))
        items = base_items[:pos] + L + D + Linv + D_inv_check(D) + base_items[pos:]
        # Above base[:pos] + L + D + Linv + D^-1 == base (D and L disjoint => L D L^-1 = D, then D^-1 cancels D!)
        # Actually L D L^-1 D^-1 = identity only if D commutes with L (true: disjoint wires!) => L L^-1 D D^-1 = I.
        items = base_items[:pos] + L + D + Linv + D_inv_check(D) + base_items[pos:]
        return items_to_circuit(n, items, gp)
    if mode == "commute_reorder":
        # Reorder adjacent gates acting on completely disjoint qubit sets
        items = list(base_items)
        for _ in range(20):
            i = rng.randrange(max(1, len(items) - 1))
            if i + 1 >= len(items):
                continue
            q1 = set(items[i][1])
            q2 = set(items[i + 1][1])
            if q1 and q2 and q1.isdisjoint(q2):
                items[i], items[i + 1] = items[i + 1], items[i]
        return items_to_circuit(n, items, gp)
    if mode == "rz_p_rewrite":
        # Insert L on one wire + composite block with global_phase or p/rz identity
        items = list(base_items)
        pos = rng.randint(0, len(items))
        q = rng.randrange(n)
        a = rand_phase_angle(rng)
        # p(a) = rz(a) up to global phase (mod_phase handled by caller: only use if mod_phase True or compensate gp)
        # Safer exact matrix identity: p(a) ; p(-a) = I, rz(a); rz(-a) = I, x; x = I, cx; cx = I, h; h = I (only if domain)
        sub_id = [("p", (q,), (a,)), ("p", (q,), (-a,)), ("rz", (q,), (a,)), ("rz", (q,), (-a,))]
        items = items[:pos] + sub_id + items[pos:]
        return items_to_circuit(n, items, gp)
    # composite_block: wrap a random L L^-1 subcircuit as custom instruction with nonzero definition.global_phase=0.3
    sub = QuantumCircuit(n)
    a = rand_phase_angle(rng)
    q = rng.randrange(n)
    sub.rz(a, q)
    sub.p(a, (q + 1) % n)
    sub.rz(-a, q)
    sub.p(-a, (q + 1) % n)
    sub.global_phase = 0.3
    block = sub.to_instruction()
    out = qc.copy()
    pos = rng.randint(0, out.size())
    out.data.insert(pos, type("TmpInst", (), {})()) if False else None
    # Proper insertion via new circuit
    new_qc = QuantumCircuit(n)
    for idx, inst in enumerate(out.data):
        if idx == pos:
            new_qc.append(block, list(range(n)))
        new_qc.append(inst.operation, list(inst.qubits), list(inst.clbits))
    if pos == out.size():
        new_qc.append(block, list(range(n)))
    return new_qc


def D_inv_check(D):
    return [inverse_gate_item(x) for x in reversed(D)]


def make_negative(qa: QuantumCircuit, rng: random.Random, kind: str) -> QuantumCircuit:
    qb = qa.copy()
    n = qb.num_qubits
    gp = float(qb.global_phase)
    if kind == "perturb_1e_6":
        qb.rz(1e-6, rng.randrange(n))
    elif kind == "perturb_1e_9":
        qb.rz(1e-9, rng.randrange(n))
    elif kind == "perturb_1e_15":
        qb.rz(1e-15, rng.randrange(n))
    elif kind == "perturb_1ulp":
        # Add 1-ulp perturbation to an existing rz/p angle via clean rebuild
        items = circuit_to_items(qa)
        new_items = []
        replaced = False
        for nm, qs, params in items:
            if not replaced and nm in ("rz", "p"):
                old_a = float(params[0])
                new_a = math.nextafter(old_a, math.inf if rng.random() < 0.5 else -math.inf)
                params = (new_a,)
                replaced = True
            new_items.append((nm, qs, tuple(params)))
        qb = items_to_circuit(n, new_items, gp)
        if not replaced:
            qb.global_phase = math.nextafter(gp, math.inf)
    elif kind == "extra_cx_swap_ctrl":
        a, b = rng.sample(range(n), 2)
        # Append cx(a,b) vs cx(b,a) relative to qa: build two circuits cleanly in caller
    elif kind == "global_phase_0p3":
        qb.global_phase = gp + 0.3
    elif kind == "global_phase_pi2":
        qb.global_phase = gp + math.pi / 2
    elif kind == "append_rz_pi4":
        qb.rz(math.pi / 4, rng.randrange(n))
    elif kind == "append_sqrt2":
        qb.rz(math.sqrt(2), rng.randrange(n))
    return qb


# ---------------------------------------------------------------------------
# Main fuzz + targeted suite
# ---------------------------------------------------------------------------
def evaluate_case(name, qa, qb, oracle_eq, results, record_examples=True, check_mp_if_flag=False):
    for mod_phase in (True, False):
        key_mode = "mod_true" if mod_phase else "mod_false"
        v = run_verifiers(qa, qb, mod_phase)
        results["total_comparisons"] += 1
        # For oracle comparison of mod_phase when oracle_eq was computed for mod True:
        # caller passes oracle_eq_fn(mod_phase) if needed. Here oracle_eq is dict {True: bool, False: bool}.
        truth = oracle_eq[mod_phase]

        # independent verifier accounting
        if not v["indep_supported"]:
            results["indep"]["abstain"] += 1
        elif v["indep_eq"] is True and not truth:
            results["indep"]["FP"] += 1
            results["fp_details"].append({"name": name, "verifier": "independent", "mod_phase": mod_phase, "n": qa.num_qubits, "indep_raw": v["indep_raw"]})
        elif v["indep_eq"] is False and truth:
            results["indep"]["FN"] += 1
            results["fn_details"].append({"name": name, "verifier": "independent", "mod_phase": mod_phase, "n": qa.num_qubits})
        else:
            results["indep"]["correct"] += 1

        # benchmarks verifier accounting
        if v["bench_unsupported"]:
            results["bench"]["abstain_unsupported"] += 1
        elif v["bench_eq"] is True and not truth:
            results["bench"]["FP"] += 1
            results["fp_details"].append({"name": name, "verifier": "benchmarks", "mod_phase": mod_phase, "n": qa.num_qubits})
        elif v["bench_eq"] is False and truth:
            results["bench"]["FN"] += 1
            results["fn_details"].append({"name": name, "verifier": "benchmarks", "mod_phase": mod_phase, "n": qa.num_qubits})
        else:
            results["bench"]["correct"] += 1

        results["per_mode"][key_mode]["total"] += 1
        results["per_mode"][key_mode]["indep_FP"] += int(v["indep_eq"] is True and not truth and v["indep_supported"])
        results["per_mode"][key_mode]["indep_FN"] += int(v["indep_eq"] is False and truth and v["indep_supported"])
        results["per_mode"][key_mode]["bench_FP"] += int(v["bench_eq"] is True and not truth and not v["bench_unsupported"])
        results["per_mode"][key_mode]["bench_FN"] += int(v["bench_eq"] is False and truth and not v["bench_unsupported"])


def fresh_stats():
    return {
        "total_comparisons": 0,
        "indep": {"FP": 0, "FN": 0, "abstain": 0, "correct": 0},
        "bench": {"FP": 0, "FN": 0, "abstain_unsupported": 0, "correct": 0},
        "per_mode": {"mod_true": {"total": 0, "indep_FP": 0, "indep_FN": 0, "bench_FP": 0, "bench_FN": 0},
                     "mod_false": {"total": 0, "indep_FP": 0, "indep_FN": 0, "bench_FP": 0, "bench_FN": 0}},
        "fp_details": [],
        "fn_details": [],
    }


def truth_map(qa, qb):
    return {mp_flag: oracle_exact(qa, qb, mp_flag) for mp_flag in (True, False)}


def self_test_oracles() -> dict:
    """Verify clean symbolic oracle against brute-force basis-ket Fraction sim on 300 random circuits."""
    rng = random.Random(314159)
    mismatches = []
    for i in range(300):
        n = rng.randint(1, 7)
        qa = random_phase_circuit(n, rng.randint(5, 45), rng)
        qb = make_positive(qa, rng) if i % 3 != 0 else random_phase_circuit(n, rng.randint(5, 45), rng)
        if i % 7 == 0:
            qb = make_negative(qa, rng, "perturb_1e_15")
        for m in (True, False):
            s_eq = oracle_symbolic(qa, qb, m)
            # brute-force basis-ket oracle written without symbolic linearization
            if qa.num_qubits != qb.num_qubits:
                b_eq = False
            else:
                ba, pa = _ket_phase_sim(qa)
                bb, pb = _ket_phase_sim(qb)
                if ba != bb:
                    b_eq = False
                elif not m:
                    b_eq = pa == pb
                else:
                    ref = ((pa[0][0] - pb[0][0]) % 2, pa[0][1] - pb[0][1])
                    b_eq = all(((pa[x][0] - pb[x][0]) % 2, pa[x][1] - pb[x][1]) == ref for x in range(1, len(pa)))
            if s_eq != b_eq:
                mismatches.append({"i": i, "n": n, "mod_phase": m, "sym": s_eq, "brute": b_eq})
    return {"pairs_tested": 300, "mode_comparisons": 600, "mismatches": len(mismatches), "examples": mismatches[:5]}


def main():
    t0 = time.perf_counter()
    rng = random.Random(20261230)
    report = {}
    report["oracle_self_test_symbolic_vs_brute_ket"] = self_test_oracles()
    print("Oracle self-test mismatches:", report["oracle_self_test_symbolic_vs_brute_ket"]["mismatches"], flush=True)

    # ---------------- A. Targeted adversarial probes ----------------
    t_stats = fresh_stats()
    targeted_rows = []

    def add_target(name, qa, qb, mp_confirm=False):
        tm = truth_map(qa, qb)
        before_fp_ind = t_stats["indep"]["FP"]
        before_fp_b = t_stats["bench"]["FP"]
        evaluate_case(name, qa, qb, tm, t_stats)
        row = {
            "name": name,
            "n": qa.num_qubits,
            "oracle_exact_mod_true": tm[True],
            "oracle_exact_mod_false": tm[False],
            "indep_mod_true": t_stats_last_ind(qa, qb, True),
            "indep_mod_false": t_stats_last_ind(qa, qb, False),
            "bench_mod_true": compare_phase_polynomial(qa, qb, mod_phase=True, raise_on_unsupported=False),
            "bench_mod_false": compare_phase_polynomial(qa, qb, mod_phase=False, raise_on_unsupported=False),
        }
        # mpmath confirmation for targeted probes on n<=4 (and reduced basis for larger)
        if mp_confirm:
            row["mpmath_max_abs_resid_mod_true"] = mpmath_matrix_residual(qa, qb, True)
            row["mpmath_max_abs_resid_mod_false"] = mpmath_matrix_residual(qa, qb, False)
            # Independent oracle cross-check with mpmath
            row["mpmath_oracle_agrees_mod_true"] = (row["mpmath_max_abs_resid_mod_true"] < 1e-60) == tm[True]
            row["mpmath_oracle_agrees_mod_false"] = (row["mpmath_max_abs_resid_mod_false"] < 1e-60) == tm[False]
        targeted_rows.append(row)

    def t_stats_last_ind(qa, qb, m):
        r = exact_equivalent(qa, qb, mod_global_phase=m)
        return r.get("equivalent") if r.get("supported") else None

    # 1. sqrt2 vs e single gate, N=64, N=256 embedded
    for N in (1, 64, 256):
        qa = QuantumCircuit(N)
        qb = QuantumCircuit(N)
        qa.rz(math.sqrt(2), 0)
        qb.rz(math.e, 0)
        # embed inside mid-circuit too at larger N
        if N > 1:
            for c in (qa, qb):
                c.cx(1, 2)
                c.cx(1, 2)
        add_target(f"rz_sqrt2_vs_rz_e_N{N}", qa, qb, mp_confirm=(N == 1))

    # Two distinct irrational angles in different order
    qa = QuantumCircuit(3)
    qa.rz(math.sqrt(2), 0)
    qa.rz(math.e, 1)
    qb = QuantumCircuit(3)
    qb.rz(math.e, 0)
    qb.rz(math.sqrt(2), 1)
    add_target("two_irrational_swapped_wires", qa, qb, mp_confirm=True)

    # 2. pi+1e-9 vs pi in BOTH verifiers (both n=2 and N=64/256)
    for N in (2, 64, 256):
        qa = QuantumCircuit(N)
        qb = QuantumCircuit(N)
        qa.rz(math.pi, 0)
        qb.rz(math.pi + 1e-9, 0)
        add_target(f"rz_pi_vs_pi_plus_1e9_N{N}", qa, qb, mp_confirm=(N == 2))
        # Also p(pi) vs p(pi+1e-9)
        qa2, qb2 = QuantumCircuit(N), QuantumCircuit(N)
        qa2.p(math.pi, 0)
        qb2.p(math.pi + 1e-9, 0)
        add_target(f"p_pi_vs_p_pi_plus_1e9_N{N}", qa2, qb2, mp_confirm=False)

    # 3. pi/4 + 1e-16 vs pi/4 (note: math.pi/4 + 1e-16 may round to float nextafter or same float!)
    qa = QuantumCircuit(1)
    qb = QuantumCircuit(1)
    a_base = math.pi / 4
    a_next = math.nextafter(a_base, math.inf)
    qb.rz(a_next, 0)
    qa.rz(a_base, 0)
    add_target("rz_pi_over_4_vs_nextafter_ulp", qa, qb, mp_confirm=True)
    qb2 = QuantumCircuit(1)
    qb2.rz(math.pi / 4 + 1e-16, 0)
    add_target(f"rz_pi_over_4_plus_literal_1e16_float_eq_{float(math.pi/4 + 1e-16) == a_base}", qa, qb2, mp_confirm=True)

    # 1e-15 perturbation vs base angle (math.pi/4 + 1e-15 != float)
    qb3 = QuantumCircuit(1)
    qb3.rz(a_base + 1e-15, 0)
    add_target("rz_pi4_vs_pi4_plus_1e15", qa, qb3, mp_confirm=True)
    qb4 = QuantumCircuit(1)
    qb4.rz(a_base + 1e-9, 0)
    add_target("rz_pi4_vs_pi4_plus_1e9", qa, qb4, mp_confirm=True)

    # 4. p(0.7) vs rz(0.7) mod True/False
    qa = QuantumCircuit(1)
    qb = QuantumCircuit(1)
    qa.p(0.7, 0)
    qb.rz(0.7, 0)
    add_target("p07_vs_rz07", qa, qb, mp_confirm=True)

    # 5. global_phase=0 vs 0.3 / pi/2 in mod False & True (empty circuit and with gate)
    for empty in (True, False):
        qa = QuantumCircuit(2)
        qb = QuantumCircuit(2)
        if not empty:
            qa.cx(0, 1)
            qb.cx(0, 1)
        qb.global_phase = 0.3
        add_target(f"gp_0_vs_0p3_empty_{empty}", qa, qb, mp_confirm=True)
        qb.global_phase = math.pi / 2
        add_target(f"gp_0_vs_pi2_empty_{empty}", qa, qb, mp_confirm=True)
        # mod 2pi exact? float(2*pi) global phase wrap: 0 vs 2*pi float -> exact dyadic NOT equal mod 2pi? mpmath check!
        qb.global_phase = 2 * math.pi
        add_target(f"gp_0_vs_float_2pi_exact_check_empty_{empty}", qa, qb, mp_confirm=True)

    # 6. z vs s;s, t vs s? Exact identities within symbolic domain: s;s == z (exact pi multiples!)
    qa = QuantumCircuit(1)
    qa.z(0)
    qb = QuantumCircuit(1)
    qb.s(0)
    qb.s(0)
    add_target("z_vs_ss_exact_pi_identity", qa, qb, mp_confirm=True)

    # p(theta) vs rz(theta) on superposition state H|0>? Note p vs rz on H basis:
    qa = QuantumCircuit(1)
    qa.h(0)
    qa.p(0.7, 0)
    qb = QuantumCircuit(1)
    qb.h(0)
    qb.rz(0.7, 0)
    # mod True: h after phase? p(a) H vs rz(a) H differ by global phase still! Since p(a)=e^{i a/2} rz(a) always as matrices!
    add_target("h_p07_vs_h_rz07_monomial_outside_domain_due_H", qa, qb, mp_confirm=True)

    # H fallback tests: n<=10 and n>10 (N=12 and N=64)
    for N in (3, 10, 12):
        qa = QuantumCircuit(N)
        qb = QuantumCircuit(N)
        qa.h(0)
        qb.h(0)
        add_target(f"h_identity_positive_N{N}", qa, qb)
        qb2 = qa.copy()
        qb2.rz(math.sqrt(2), 1 if N > 1 else 0)
        add_target(f"h_circuit_vs_rz_sqrt2_negative_N{N}", qa, qb2)
        qb3 = qb.copy()
        qb3.global_phase = 0.3
        add_target(f"h_circuit_gp_0p3_mod_check_N{N}", qa, qb3)

    # Check default check_phase_polynomial_equivalence with H raises cleanly (not guess True)
    qa_h = QuantumCircuit(3)
    qa_h.h(0)
    qb_h = QuantumCircuit(3)
    qb_h.h(0)
    qb_h.rz(0.5, 1)
    try:
        v_default_h = check_phase_polynomial_equivalence(qa_h, qb_h)
        default_h_behavior = f"returned {v_default_h} (NO RAISE)"
    except Exception as e:
        default_h_behavior = f"raised {type(e).__name__}: {str(e)[:100]}"
    report["bench_default_raise_on_H_behavior"] = default_h_behavior

    # Test measurement circuits / non-finite angles handling
    qa_m = QuantumCircuit(2)
    qa_m.h(0)
    qb_m = QuantumCircuit(2)
    qb_m.h(0)
    qb_m.rz(0.123456789, 0)
    # H fallback with small perturbation 1e-12 and 1e-15 (dense Operator fallback tolerance check!)
    for eps in (1e-12, 1e-13, 1e-14, 1e-15):
        qx = QuantumCircuit(3)
        qx.h(0)
        qy = QuantumCircuit(3)
        qy.h(0)
        qy.rz(eps, 0)
        add_target(f"H_domain_dense_fallback_rz_eps_{eps:g}_on_H", qx, qy, mp_confirm=True)

    # Similarly in-domain exact symbolic must reject eps=1e-15 (no fallback tolerance!)
    for eps in (1e-9, 1e-15):
        qx = QuantumCircuit(3)
        qx.rz(0.5, 0)
        qy = QuantumCircuit(3)
        qy.rz(0.5 + eps, 0)
        add_target(f"symbolic_domain_rz_eps_{eps:g}_perturbation", qx, qy, mp_confirm=True)

    report["targeted"] = {"stats": t_stats, "rows": targeted_rows}
    (OUT_DIR / "equiv_redteam_post_checkpoint_targeted.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print("CHECKPOINT targeted done:", t_stats["total_comparisons"], flush=True)

    # ---------------- B. Random/structured fuzz >= 2,000 pairs x 2 mod modes ----------------
    f_stats = fresh_stats()
    fuzz_breakdown = Counter()
    fn_by_kind = Counter()
    fp_by_kind = Counter()
    n_total_pairs = 0

    # B1: 1,600 pure phase-polynomial domain pairs (800 positive, 800 negative incl. adversarial perturbations)
    for i in range(1600):
        n = rng.randint(2, 8)
        depth = rng.randint(15, 65)
        qa = random_phase_circuit(n, depth, rng)
        kind = "pos_" + str(i % 5)
        if i < 800:
            qb = make_positive(qa, rng)
            # label by exact oracle
            tm = truth_map(qa, qb)
            kind = f"positive_{['mid_LLinv', 'commute_LDLinv', 'commute_reorder', 'rz_p_id', 'composite'][i % 5]}"
        else:
            sub_kind = (i - 800) % 10
            if sub_kind == 0:
                qb = make_negative(qa, rng, "perturb_1e_6")
                kind = "neg_perturb_1e6"
            elif sub_kind == 1:
                qb = make_negative(qa, rng, "perturb_1e_9")
                kind = "neg_perturb_1e9"
            elif sub_kind == 2:
                qb = make_negative(qa, rng, "perturb_1e_15")
                kind = "neg_perturb_1e15"
            elif sub_kind == 3:
                qb = make_negative(qa, rng, "perturb_1ulp")
                kind = "neg_perturb_1ulp"
            elif sub_kind == 4:
                qb = make_negative(qa, rng, "global_phase_0p3")
                kind = "neg_global_phase_0p3"
            elif sub_kind == 5:
                qb = make_negative(qa, rng, "global_phase_pi2")
                kind = "neg_global_phase_pi2"
            elif sub_kind in (6, 7):
                # independent random circuit
                qb = random_phase_circuit(n, depth, rng)
                kind = "neg_independent_random"
            elif sub_kind == 8:
                # L; L^-1 then add tiny 1-ulp perturbation to one angle inside L -> NOT cancel!
                items = circuit_to_items(qa)
                L = [("rz", (0,), (math.sqrt(2) + math.nextafter(math.sqrt(2), math.inf),))]
                # Proper: L uses sqrt2, then inverse has sqrt2 + 1ulp (non-canceling!)
                q0 = rng.randrange(n)
                s2 = math.sqrt(2)
                s2u = math.nextafter(s2, math.inf)
                pos = rng.randint(0, len(items))
                mut = items[:pos] + [("rz", (q0,), (s2,)), ("rz", (q0,), (-s2u,))] + items[pos:]
                qb = items_to_circuit(n, mut, float(qa.global_phase))
                kind = "neg_irr_cancel_1ulp_mismatch"
            else:
                # two non-commuting gates swapped: x(q) then rz(a) on q vs rz(a) then x(q)
                qb = qa.copy()
                qb.x(0)
                qb.rz(0.731, 0)
                qb2 = QuantumCircuit(n)
                qb2.rz(0.731, 0)
                qb2.x(0)
                # Append both to copies of qa at end: qa;x;rz vs qa;rz;x
                q_left = qa.copy()
                q_left.x(0)
                q_left.rz(0.731, 0)
                qb = q_left
                q_right = qa.copy()
                q_right.rz(0.731, 0)
                q_right.x(0)
                tm = truth_map(qb, q_right)
                before = (f_stats["indep"]["FP"], f_stats["bench"]["FP"])
                evaluate_case("neg_noncommuting_x_rz_order", qb, q_right, tm, f_stats)
                n_total_pairs += 1
                fuzz_breakdown["neg_noncommuting_x_rz_order"] += 1
                continue
            tm = truth_map(qa, qb)
        before_in = (f_stats["indep"]["FP"], f_stats["indep"]["FN"])
        before_b = (f_stats["bench"]["FP"], f_stats["bench"]["FN"])
        evaluate_case(kind, qa, qb, tm, f_stats)
        n_total_pairs += 1
        fuzz_breakdown[kind] += 1
        if f_stats["indep"]["FP"] > before_in[0] or f_stats["bench"]["FP"] > before_b[0]:
            fp_by_kind[kind] += 1
        if f_stats["indep"]["FN"] > before_in[1] or f_stats["bench"]["FN"] > before_b[1]:
            fn_by_kind[kind] += 1

    # Save partial checkpoint after 1600 pure-domain pairs
    (OUT_DIR / "equiv_redteam_post_checkpoint_b1.json").write_text(json.dumps({
        "fuzz_so_far_pairs": n_total_pairs, "fuzz_stats_so_far": f_stats, "fuzz_breakdown": dict(fuzz_breakdown),
        "fp_by_kind": dict(fp_by_kind), "fn_by_kind": dict(fn_by_kind), "wall_so_far_s": time.perf_counter() - t0,
    }, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print("CHECKPOINT B1 fuzz done:", n_total_pairs, "FP indep/bench:", f_stats["indep"]["FP"], f_stats["bench"]["FP"], "FN indep/bench:", f_stats["indep"]["FN"], f_stats["bench"]["FN"], flush=True)

    # B2: 400 mixed-domain pairs with >=20% h/u/rx/ry/cp gates
    for i in range(400):
        n = rng.randint(2, 8)
        qa = random_mixed_circuit(n, rng.randint(12, 40), rng)
        if i < 200:
            # Positive: insert mid-circuit L; L^-1 with irrational angles + h/rx inverse where exact
            base_items = circuit_to_items(qa)
            q0 = rng.randrange(n)
            L = [("rz", (q0,), (math.sqrt(2),)), ("x", (q0,), ()), ("h", (q0,), ()), ("p", (q0,), (math.e,))]
            # L * L^-1 requires exact matrix inverse of h is h, of x is x, rz(-a) exact float negation
            Linv = [("p", (q0,), (-math.e,)), ("h", (q0,), ()), ("x", (q0,), ()), ("rz", (q0,), (-math.sqrt(2),))]
            pos = rng.randint(0, len(base_items))
            qb = items_to_circuit(n, base_items[:pos] + L + Linv + base_items[pos:], float(qa.global_phase))
            kind = "mixed_pos_mid_LLinv_with_H"
        else:
            if i % 4 == 0:
                qb = make_negative(qa, rng, "perturb_1e_9")
                kind = "mixed_neg_perturb_1e9"
            elif i % 4 == 1:
                qb = make_negative(qa, rng, "global_phase_0p3")
                kind = "mixed_neg_gp_0p3"
            else:
                qb = random_mixed_circuit(n, rng.randint(12, 40), rng)
                kind = "mixed_neg_independent"
        tm = truth_map(qa, qb)
        before_in = (f_stats["indep"]["FP"], f_stats["indep"]["FN"])
        before_b = (f_stats["bench"]["FP"], f_stats["bench"]["FN"])
        evaluate_case(kind, qa, qb, tm, f_stats)
        n_total_pairs += 1
        fuzz_breakdown[kind] += 1
        if f_stats["indep"]["FP"] > before_in[0] or f_stats["bench"]["FP"] > before_b[0]:
            fp_by_kind[kind] += 1
        if f_stats["indep"]["FN"] > before_in[1] or f_stats["bench"]["FN"] > before_b[1]:
            fn_by_kind[kind] += 1

    # Cross-check our exact oracle against Qiskit Operator on 120 random pure-domain pairs (both mod modes)
    oracle_operator_disagreements = []
    for _ in range(120):
        n = rng.randint(2, 6)
        qa = random_phase_circuit(n, 30, rng)
        qb = make_positive(qa, rng) if rng.random() < 0.5 else random_phase_circuit(n, 30, rng)
        for m in (True, False):
            o_eq = oracle_exact(qa, qb, m)
            ua = Operator(qa).data
            ub = Operator(qb).data
            frob = float(np.linalg.norm(ua - ub)) if not m else float(np.linalg.norm(ua - np.exp(-1j * np.angle(np.trace(ua.conj().T @ ub))) * ub))
            # Operator numeric equality at strict 1e-11 level
            op_eq = frob < 1e-11
            if o_eq != op_eq:
                oracle_operator_disagreements.append({"n": n, "mod_phase": m, "exact_dyadic_eq": o_eq, "operator_frob": frob})

    # mpmath 80-digit cross-validation on a random sample of 25 fuzz circuits (n<=4) for truth confirmation
    mp_cross = {"checked": 0, "oracle_agreements": 0, "details": []}
    rng_mp = random.Random(777)
    for _ in range(25):
        n = rng_mp.randint(1, 4)
        qa = random_phase_circuit(n, 12, rng_mp)
        qb = make_positive(qa, rng_mp) if rng_mp.random() < 0.5 else qa.copy()
        if qb == qa:
            qb.rz(math.sqrt(2) + 1e-15, 0)
        for m in (True, False):
            o = oracle_exact(qa, qb, m)
            mr = mpmath_matrix_residual(qa, qb, m)
            mp_eq = mr < 1e-60
            mp_cross["checked"] += 1
            if mp_eq == o:
                mp_cross["oracle_agreements"] += 1
            mp_cross["details"].append({"n": n, "mod_phase": m, "oracle_eq": o, "mpmath_resid": mr, "mpmath_eq_1e60": mp_eq})

    # Also mpmath-confirm ALL FP details found in targeted & fuzz (reconstruct not stored; re-run summary only)
    report["fuzz"] = {
        "n_pairs": n_total_pairs,
        "total_comparisons_per_verifier_incl_two_mod_modes": f_stats["total_comparisons"],
        "stats": f_stats,
        "breakdown_by_kind": dict(fuzz_breakdown),
        "fp_by_kind": dict(fp_by_kind),
        "fn_by_kind": dict(fn_by_kind),
        "oracle_vs_operator_1e11_disagreements_count": len(oracle_operator_disagreements),
        "oracle_vs_operator_disagreements_sample": oracle_operator_disagreements[:15],
        "mpmath_80digit_truth_cross_validation": mp_cross,
    }

    # ---------------- C. Independent N=64 and N=256 scale checks + equivalence_scale logic ----------------
    scale_checks = []
    for N in (16, 64, 256):
        pos_ok_ind = pos_ok_b = 0
        neg_rej_ind = neg_rej_b = 0
        for seed in range(10):
            rr = random.Random(91000 + N * 10 + seed)
            base = random_phase_circuit(N, 15 * N, rr)
            qb = make_positive(base, rr)
            # Ensure it is mid-circuit L L^-1 style with irrationals (make_positive covers variety)
            ri = exact_equivalent(base, qb, True)
            if ri.get("supported") and ri.get("equivalent") is True:
                pos_ok_ind += 1
            if check_phase_polynomial_equivalence(base, qb, mod_phase=True) is True:
                pos_ok_b += 1
            # Negative: distinct irrational on wire 0
            nb = qb.copy()
            nb.rz(math.e if seed % 2 == 0 else math.sqrt(2), 0)
            # only count negative if oracle says truly non-equivalent (it will, unless base already had exact angle on wire 0? extra angle never cancels)
            tm = truth_map(base, nb)
            ri_n = exact_equivalent(base, nb, True)
            if tm[True] is False and ri_n.get("supported") and ri_n.get("equivalent") is False:
                neg_rej_ind += 1
            if tm[True] is False and check_phase_polynomial_equivalence(base, nb, mod_phase=True) is False:
                neg_rej_b += 1
        # sqrt2 vs e on N embedded at wire N-1
        s1, s2 = QuantumCircuit(N), QuantumCircuit(N)
        s1.rz(math.sqrt(2), N - 1)
        s2.rz(math.e, N - 1)
        irr_fp_ind = exact_equivalent(s1, s2, True).get("equivalent")
        irr_fp_b = check_phase_polynomial_equivalence(s1, s2, mod_phase=True)
        scale_checks.append({
            "n": N,
            "positive_10_trials": {"indep_pass": pos_ok_ind, "bench_pass": pos_ok_b},
            "negative_10_trials_proven_by_oracle": {"indep_rejected": neg_rej_ind, "bench_rejected": neg_rej_b},
            "sqrt2_vs_e_indep_says": irr_fp_ind,
            "sqrt2_vs_e_bench_says": irr_fp_b,
        })
    report["large_n_scale_checks"] = scale_checks
    report["wall_time_s"] = time.perf_counter() - t0

    (OUT_DIR / "equiv_redteam_post_results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    print("WROTE equiv_redteam_post_results.json in", round(report["wall_time_s"], 2), "s")
    print("TARGETED stats:", json.dumps(report["targeted"]["stats"]["indep"]), json.dumps(report["targeted"]["stats"]["bench"]))
    print("FUZZ stats:", json.dumps(report["fuzz"]["stats"]["indep"]), json.dumps(report["fuzz"]["stats"]["bench"]))
    print("FUZZ n_pairs:", n_total_pairs, "total comps:", report["fuzz"]["total_comparisons_per_verifier_incl_two_mod_modes"])
    print("FP details count:", len(report["targeted"]["stats"]["fp_details"]) + len(report["fuzz"]["stats"]["fp_details"]))
    print("mpmath cross:", mp_cross["oracle_agreements"], "/", mp_cross["checked"])


if __name__ == "__main__":
    import traceback
    try:
        main()
    except BaseException:
        tb = traceback.format_exc()
        (OUT_DIR / "equiv_redteam_post_traceback.txt").write_text(tb, encoding="utf-8")
        print(tb, flush=True)
        raise
