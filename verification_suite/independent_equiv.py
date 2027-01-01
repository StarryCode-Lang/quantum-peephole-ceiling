"""Sound exact equivalence verifier for {x, cx, swap, rz, p, phase, u1, z, s, sdg, t, tdg} circuits.

Mathematical soundness proof (zero sampling, zero floating-point tolerance merging, zero symbol collisions):

1. Every gate in the domain is diagonal up to an affine GF(2) permutation of computational basis states.
   Wire q holds an exact affine function L_q(x) = parity(mask_q, x) XOR b_q over x in F_2^n.
   - p(theta) = diag(1, e^{i theta}) adds phase theta * L_q(x).
   - rz(theta) = e^{-i theta/2} diag(1, e^{i theta}) adds phase theta * L_q(x) - theta/2
     (global phase -theta/2 tracked in const_val, counted iff mod_global_phase=False).
   - z, s, sdg, t, tdg have exact algebraic phases pi, pi/2, -pi/2, pi/4, -pi/4 on |1> (in units of pi).

2. All phase coefficients are split into two exact rational components:
   (a) pi-part: exact Fraction coefficient of mathematical pi, reduced mod 2
       (since e^{i*pi*(r + 2k)} = e^{i*pi*r} exactly for integer-valued parity P_m(x) in {0,1}).
   (b) value-part: exact binary rational Fraction.from_float(theta) (the EXACT real number equal to the
       IEEE-754 binary64 angle passed to the gate, NOT an approximation to pi/4 etc.) in radians,
       never rounded and never reduced modulo a floating-point 2pi.

3. Phase polynomial canonical form & completeness:
   Because {1} union {P_m(x) : m != 0} (parity indicator functions P_m(x) in {0,1}) are linearly
   independent over Q (affine image of the distinct group characters chi_m(x)=(-1)^parity), and
   pi is irrational, for any rational a and b:
       pi*a + b = 2*pi*k (for integer k)  <=>  b == 0 and a is an even integer.
   Hence two circuits are exactly unitarily equal (mod global phase iff mod_global_phase=True) IFF:
     - their final GF(2) affine wire maps (rows, offsets) are identical;
     - their nonzero-mask pi-part coefficients agree mod 2 and value-part coefficients agree EXACTLY;
     - if mod_global_phase=False, also const_pi agrees mod 2 and const_val agrees exactly.
   Equality in this canonical form therefore proves exp(i*Phi_A(x)) == exp(i*Phi_B(x)) pointwise for
   all basis states (no two distinct float angles can ever collide: each exact dyadic rational value
   Fraction.from_float(a) is represented verbatim).

4. Outside this H-free phase-polynomial domain (zero numerical tolerance used to assert True):
   - Pure parameterless Clifford circuits with mod_global_phase=True: exact signed-Pauli
     conjugation on all 2n generators X_j, Z_j using pure integer/+-1 Pauli basis arithmetic.
     U_A P U_A^† = U_B P U_B^† for all Pauli P iff U_A^† U_B is scalar, iff U_A = lambda U_B
     (projective equivalence), by irreducibility of the n-qubit Pauli representation. Exact, zero tolerance.
   - Every other case (including mixed non-Clifford rotations with H/cp at n<=10, or any n>10
     outside symbolic domain, or non-unitary measure/reset): explicit abstention ->
     {"supported": False, "equivalent": None} (NEVER returns True from numerical tolerance,
     NEVER returns False from numerical tolerance either).
"""

from __future__ import annotations

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import math
from fractions import Fraction
from typing import Any

EXACT_PI_MULTIPLES = {
    "z": Fraction(1, 1),  # in units of pi (exact phase on |1>)
    "s": Fraction(1, 2),
    "sdg": Fraction(-1, 2),
    "t": Fraction(1, 4),
    "tdg": Fraction(-1, 4),
}

PHASE_PARAM_NAMES = {"rz", "p", "phase", "u1"}


class UnsupportedForSymbolic(Exception):
    pass


_ANGLE_INT_CACHE: dict[float, int] = {}
_FIXED_SHIFT = (
    1076  # internal integer unit = 2**-1076 radian (>= 2x finer than any binary64 ulp)
)


def _angle_fixed_int(angle_rad: Any) -> int:
    """Exact binary64 angle represented as integer count of 2**-1076 radians.

    Since every finite binary64 float is an integer multiple of 2**-1074, multiplying by
    2**1076 yields an exact integer via pure left shift (no division, no rounding, no gcd).
    Integer equality <=> exact dyadic real equality (one-to-one, zero collisions).
    """
    a = float(angle_rad)
    if not math.isfinite(a):
        raise UnsupportedForSymbolic(f"Non-finite angle {angle_rad}")
    if a == 0.0:
        return 0
    v = _ANGLE_INT_CACHE.get(a)
    if v is not None:
        return v
    num, den = a.as_integer_ratio()
    k = den.bit_length() - 1  # den == 2**k exactly
    shift = _FIXED_SHIFT - k  # always >= 2 for finite binary64
    v = num << shift if shift >= 0 else num >> (-shift)
    _ANGLE_INT_CACHE[a] = v
    return v


def _exact_rad_fraction(angle_rad: Any) -> Fraction:
    """Exact real binary64 value of angle_rad as a rational (dyadic) number of radians."""
    return Fraction(_angle_fixed_int(angle_rad), 1 << _FIXED_SHIFT)


def canonical_phase_form(
    qc, include_global_phase: bool = False, _depth: int = 0
) -> dict:
    """Compute exact canonical phase-polynomial form in radians + exact pi multiples.

    When include_global_phase=True, returned canonical form includes full matrix global phase
    (so equality is exact matrix equality); otherwise global-phase differences are quotiented out.
    Supports arbitrary qubit width N without building 2^N matrices.
    """
    if _depth > 16:
        raise UnsupportedForSymbolic("composite gate nesting depth > 16")
    if qc.parameters:
        raise UnsupportedForSymbolic(
            f"unbound circuit parameters: {list(qc.parameters)[:3]}"
        )
    n = qc.num_qubits
    rows = [1 << k for k in range(n)]
    offsets = [0] * n
    pi_coeffs: dict[int, Fraction] = {}  # coeff of pi * parity(mask, x), kept mod 2
    val_coeffs: dict[
        int, int
    ] = {}  # coeff of (int * 2**-1076 radian) * parity(mask, x)
    const_pi = Fraction(0, 1)  # in units of pi (mod 2)
    const_val = 0  # integer in units of 2**-1076 radian
    track_const = bool(include_global_phase)

    def add_phase_radians(theta_int: int, is_rz: bool, q: int) -> None:
        nonlocal const_val
        mask = rows[q]
        b = offsets[q]
        # v = L_q(x) = parity(mask, x) if b==0 else 1 - parity(mask, x)
        # p(theta): phase = theta * v;  rz(theta): phase = theta * (v - 1/2)
        coeff = theta_int if b == 0 else -theta_int
        if track_const:
            if is_rz:
                const_val += (theta_int // 2) * (2 * b - 1)
            else:
                const_val += theta_int * b
        if mask != 0:
            nv = val_coeffs.get(mask, 0) + coeff
            if nv == 0:
                val_coeffs.pop(mask, None)
            else:
                val_coeffs[mask] = nv

    def add_phase_pi_units(r_pi: Fraction, q: int) -> None:
        nonlocal const_pi
        mask = rows[q]
        b = offsets[q]
        if track_const:
            const_pi = (const_pi + (r_pi * b)) % 2
        if mask != 0:
            nv = (pi_coeffs.get(mask, Fraction(0)) + (r_pi if b == 0 else -r_pi)) % 2
            if nv == 0:
                pi_coeffs.pop(mask, None)
            else:
                pi_coeffs[mask] = nv

    if include_global_phase:
        gp = getattr(qc, "global_phase", 0.0)
        if gp:
            const_val += _angle_fixed_int(gp)

    def process_op(op: Any, qpos: list[int], depth: int) -> None:
        nonlocal const_val, const_pi
        name = op.name
        if name in ("barrier", "delay", "id"):
            return
        if name in ("measure", "reset"):
            raise UnsupportedForSymbolic(
                f"non-unitary instruction {name} in symbolic phase simulator"
            )
        if name == "x" and len(qpos) == 1:
            offsets[qpos[0]] ^= 1
            return
        if name == "cx" and len(qpos) == 2:
            c, t = qpos[0], qpos[1]
            rows[t] ^= rows[c]
            offsets[t] ^= offsets[c]
            return
        if name == "swap" and len(qpos) == 2:
            a, b = qpos
            rows[a], rows[b] = rows[b], rows[a]
            offsets[a], offsets[b] = offsets[b], offsets[a]
            return
        if name in EXACT_PI_MULTIPLES and len(qpos) == 1:
            add_phase_pi_units(EXACT_PI_MULTIPLES[name], qpos[0])
            return
        if name in PHASE_PARAM_NAMES and len(qpos) == 1:
            theta_int = _angle_fixed_int(op.params[0])
            add_phase_radians(theta_int, is_rz=(name == "rz"), q=qpos[0])
            return
        if name == "cz" and len(qpos) == 2:
            # Exact Boolean identity for indicator values u, v in {0,1}:
            #   u * v = (u + v - (u XOR v)) / 2.
            # Phase of CZ is pi * u * v; u = parity(ma, x) XOR oa has
            # u = oa + (1-2*oa)*parity(ma, x) as a real-valued Boolean identity.
            half = Fraction(1, 2)
            ma, oa = rows[qpos[0]], offsets[qpos[0]]
            mb, ob = rows[qpos[1]], offsets[qpos[1]]
            for m_lm, o_lm, r_pi in (
                (ma, oa, half),
                (mb, ob, half),
                (ma ^ mb, oa ^ ob, -half),
            ):
                if m_lm == 0:
                    if track_const and o_lm:
                        const_pi = (const_pi + r_pi) % 2
                    continue
                if track_const and o_lm:
                    const_pi = (const_pi + r_pi) % 2
                c_pi = r_pi if o_lm == 0 else -r_pi
                nv = (pi_coeffs.get(m_lm, Fraction(0)) + c_pi) % 2
                if nv == 0:
                    pi_coeffs.pop(m_lm, None)
                else:
                    pi_coeffs[m_lm] = nv
            return
        if name == "cp" and len(qpos) == 2:
            # cp(theta) adds phase theta * u * v (radians). Because every binary64 angle
            # integer in units of 2**-1076 is a multiple of 4 (shift >= 2), theta_int // 2
            # is exact with zero rounding.
            theta_int = _angle_fixed_int(op.params[0])
            half_int = theta_int // 2
            mc, oc = rows[qpos[0]], offsets[qpos[0]]
            mt, ot = rows[qpos[1]], offsets[qpos[1]]
            for m_lm, o_lm, c_int in (
                (mc, oc, half_int),
                (mt, ot, half_int),
                (mc ^ mt, oc ^ ot, -half_int),
            ):
                if m_lm == 0:
                    if track_const and o_lm:
                        const_val += c_int
                    continue
                if track_const and o_lm:
                    const_val += c_int
                v_int = c_int if o_lm == 0 else -c_int
                nv = val_coeffs.get(m_lm, 0) + v_int
                if nv == 0:
                    val_coeffs.pop(m_lm, None)
                else:
                    val_coeffs[m_lm] = nv
            return
        # Recursively inline composite gates (e.g. custom blocks built from supported phase gates)
        definition = getattr(op, "definition", None)
        if definition is not None and depth < 16:
            if op.params and any(not isinstance(p, (int, float)) for p in op.params):
                raise UnsupportedForSymbolic(
                    f"composite gate {name} has non-float parameters"
                )
            if len(definition.qubits) != len(qpos):
                raise UnsupportedForSymbolic(
                    f"composite gate {name} qubit arity mismatch"
                )
            if definition.global_phase and track_const:
                const_val += _angle_fixed_int(definition.global_phase)
            for sub_inst in definition.data:
                sub_local = [definition.find_bit(q).index for q in sub_inst.qubits]
                sub_qpos = [qpos[idx] for idx in sub_local]
                process_op(sub_inst.operation, sub_qpos, depth + 1)
            return
        raise UnsupportedForSymbolic(f"Gate {name} outside phase-polynomial domain")

    for inst in qc.data:
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        process_op(inst.operation, qpos, _depth)

    out = {
        "n": n,
        "output_codes": tuple((rows[k] << 1) | offsets[k] for k in range(n)),
        "coeffs": dict(sorted(pi_coeffs.items())),
        "val_coeffs": dict(sorted(val_coeffs.items())),
        "const_pi": const_pi % 2,
        "const_val": const_val,
    }
    if not include_global_phase:
        # Strip global-phase components so equality ignores them (keep keys consistent for callers).
        out["const_pi"] = Fraction(0)
        out["const_val"] = 0
    return out


def exact_equivalent(qc_a, qc_b, mod_global_phase: bool = True) -> dict:
    """Return sound equivalence verdict dict with keys supported/equivalent/method/..."""
    n_a = qc_a.num_qubits
    n_b = qc_b.num_qubits
    if n_a != n_b:
        return {
            "supported": True,
            "equivalent": False,
            "method": "qubit_count_mismatch",
            "mod_global_phase": mod_global_phase,
            "n_a": n_a,
            "n_b": n_b,
        }
    inc = not mod_global_phase
    try:
        fa = canonical_phase_form(qc_a, include_global_phase=inc)
    except UnsupportedForSymbolic as exc:
        return _fallback_outside_symbolic(
            qc_a, qc_b, mod_global_phase, f"domain_a: {exc}"
        )
    except Exception as exc:  # noqa: BLE001
        return _fallback_outside_symbolic(
            qc_a, qc_b, mod_global_phase, f"error_a: {type(exc).__name__}: {exc}"
        )
    try:
        fb = canonical_phase_form(qc_b, include_global_phase=inc)
    except UnsupportedForSymbolic as exc:
        return _fallback_outside_symbolic(
            qc_a, qc_b, mod_global_phase, f"domain_b: {exc}"
        )
    except Exception as exc:  # noqa: BLE001
        return _fallback_outside_symbolic(
            qc_a, qc_b, mod_global_phase, f"error_b: {type(exc).__name__}: {exc}"
        )

    same_n = fa["n"] == fb["n"]
    same_out = fa["output_codes"] == fb["output_codes"]
    same_pi = fa["coeffs"] == fb["coeffs"]
    same_val = fa["val_coeffs"] == fb["val_coeffs"]
    same_const = (
        (fa["const_pi"] == fb["const_pi"] and fa["const_val"] == fb["const_val"])
        if not mod_global_phase
        else True
    )
    eq = bool(same_n and same_out and same_pi and same_val and same_const)
    return {
        "supported": True,
        "equivalent": eq,
        "method": "exact_symbolic_phase_polynomial_rational_and_dyadic_angles",
        "mod_global_phase": mod_global_phase,
        "same_output_linear_map": same_out,
        "same_phase_coefficients": bool(same_pi and same_val),
        "same_global_phase": same_const,
        "num_phase_terms": max(len(fa["coeffs"]), len(fa["val_coeffs"])),
        "n": fa["n"],
    }


_PURE_CLIFFORD_GATES_1Q = {
    "x": ("X",),
    "y": ("Y",),
    "z": ("Z",),
    "h": ("H",),
    "s": ("S",),
    "sdg": ("Sdg",),
}
_PURE_CLIFFORD_GATES_2Q = {
    "cx": ("CX",),
    "cy": ("CY",),
    "cz": ("CZ",),
    "swap": ("SWAP",),
}
_PAULI_LETTERS = ("I", "X", "Y", "Z")
_CLIFFORD_RULES_CACHE: dict | None = None


def _pauli_matrix_letter(letter: str):
    import numpy as np

    mats = {
        "I": np.array([[1, 0], [0, 1]], dtype=np.complex128),
        "X": np.array([[0, 1], [1, 0]], dtype=np.complex128),
        "Y": np.array([[0, -1j], [1j, 0]], dtype=np.complex128),
        "Z": np.array([[1, 0], [0, -1]], dtype=np.complex128),
    }
    return mats[letter]


def _tensor_kron(mats):
    import numpy as np

    out = np.array([[1.0 + 0.0j]])
    for m in mats:
        out = np.kron(out, m)
    return out


def _clifford_conjugation_rules() -> dict:
    """Build exact conjugation lookup tables from 2x2/4x4 gate unitaries, verified exactly.

    Each entry maps input Hermitian Pauli factor tuple -> (sign in {+1,-1}, output factor tuple),
    with a hard numerical assertion that U (P_in) U^dag == sign * P_out to < 1e-12 on the full
    2x2 or 4x4 matrix before it is used for exact integer propagation on n qubits.
    """
    global _CLIFFORD_RULES_CACHE
    if _CLIFFORD_RULES_CACHE is not None:
        return _CLIFFORD_RULES_CACHE

    import itertools
    import numpy as np
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator

    def basis_k(k):
        # Qiskit Operator uses little-endian basis: qubit 0 is LSB (rightmost tensor factor).
        # Tuple index idx corresponds to local qubit position idx, so kron order must reverse(letters).
        items = []
        mats = []
        for letters in itertools.product(_PAULI_LETTERS, repeat=k):
            items.append(letters)
            mats.append(
                _tensor_kron([_pauli_matrix_letter(ch) for ch in reversed(letters)])
            )
        return items, mats

    def gate_unitary_1q(name):
        qc = QuantumCircuit(1)
        getattr(qc, name)(0)
        return Operator(qc).data

    def gate_unitary_2q(name):
        qc = QuantumCircuit(2)
        if name == "cx":
            qc.cx(0, 1)
        elif name == "cy":
            qc.cy(0, 1)
        elif name == "cz":
            qc.cz(0, 1)
        elif name == "swap":
            qc.swap(0, 1)
        return Operator(qc).data

    rules = {}
    for name, (label,) in {
        **_PURE_CLIFFORD_GATES_1Q,
        **_PURE_CLIFFORD_GATES_2Q,
    }.items():
        k = 1 if label in ("X", "Y", "Z", "H", "S", "Sdg") else 2
        u = gate_unitary_1q(name) if k == 1 else gate_unitary_2q(name)
        items, mats = basis_k(k)
        dim = 1 << k
        sub = {}
        for inp_letters, p_in in zip(items, mats):
            m = u @ p_in @ u.conj().T
            found = None
            for out_letters, p_out in zip(items, mats):
                for sgn in (1, -1):
                    if np.max(np.abs(m - sgn * p_out)) < 1e-12:
                        found = (sgn, out_letters)
                        break
                if found is not None:
                    break
            if found is None:
                raise RuntimeError(
                    f"Non-Clifford or table construction failure for gate {name}, input {inp_letters}"
                )
            sub[inp_letters] = found
        rules[name] = sub
    _CLIFFORD_RULES_CACHE = rules
    return rules


def _clifford_conjugation_images(qc) -> tuple | None:
    """Return exact conjugated images of all 2n generators X_j, Z_j, or None if outside pure Clifford."""
    rules = _clifford_conjugation_rules()
    n = qc.num_qubits
    cur = []
    # First n entries: X_j for j=0..n-1; next n entries: Z_j for j=0..n-1
    for j in range(n):
        cur.append([1, tuple("X" if i == j else "I" for i in range(n))])
    for j in range(n):
        cur.append([1, tuple("Z" if i == j else "I" for i in range(n))])

    for inst in qc.data:
        name = inst.operation.name
        if name in ("barrier", "delay", "id"):
            continue
        if name in ("measure", "reset"):
            return None
        if name not in rules:
            return None
        if inst.operation.params:
            return None
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        k = len(qpos)
        if (k == 1 and name not in _PURE_CLIFFORD_GATES_1Q) or (
            k == 2 and name not in _PURE_CLIFFORD_GATES_2Q
        ):
            return None
        sub_rules = rules[name]
        for item in cur:
            sign, letters = item
            in_sub = tuple(letters[q] for q in qpos)
            s_d, out_sub = sub_rules[in_sub]
            l_new = list(letters)
            for idx, pos in enumerate(qpos):
                l_new[pos] = out_sub[idx]
            item[0] = sign * s_d
            item[1] = tuple(l_new)
    return tuple((s, l) for s, l in cur)


def _fallback_outside_symbolic(qc_a, qc_b, mod_global_phase: bool, reason: str) -> dict:
    """Zero-tolerance fallback: exact Pauli conjugation for pure Clifford mod phase, else abstain.

    NEVER returns True (or False) from a numerical matrix-norm tolerance: mixed non-Clifford
    rotations with H/cp and non-unitary circuits explicitly abstain with equivalent=None.
    """
    if qc_a.num_qubits != qc_b.num_qubits:
        return {
            "supported": True,
            "equivalent": False,
            "method": "qubit_count_mismatch",
            "overlap": 0.0,
        }
    has_nonunitary = any(
        inst.operation.name in ("measure", "reset") for inst in qc_a.data
    ) or any(inst.operation.name in ("measure", "reset") for inst in qc_b.data)
    if not has_nonunitary:
        try:
            ca = _clifford_conjugation_images(qc_a)
            cb = _clifford_conjugation_images(qc_b)
            if ca is not None and cb is not None:
                # Projective equivalence decided exactly by Pauli conjugation (no floats at all).
                if ca != cb:
                    # Not even projectively equal -> certainly not equal in either global-phase mode.
                    return {
                        "supported": True,
                        "equivalent": False,
                        "method": "exact_clifford_pauli_conjugation",
                        "mod_global_phase": mod_global_phase,
                        "symbolic_reason": reason,
                    }
                if mod_global_phase:
                    return {
                        "supported": True,
                        "equivalent": True,
                        "method": "exact_clifford_pauli_conjugation",
                        "mod_global_phase": mod_global_phase,
                        "symbolic_reason": reason,
                    }
                # mod_global_phase=False and projectively equal: abstain rather than approximate global phase.
                return {
                    "supported": False,
                    "equivalent": None,
                    "method": "abstained_clifford_global_phase_exact_check_not_applicable",
                    "reason": f"{reason}; Clifford images match up to global phase, abstaining in strict global-phase mode",
                }
        except Exception as exc:  # noqa: BLE001
            return {
                "supported": False,
                "equivalent": None,
                "method": "abstained_clifford_table_error",
                "reason": f"{reason}: {exc}",
            }
    return {
        "supported": False,
        "equivalent": None,
        "method": "abstained_outside_symbolic_domain_zero_tolerance_policy",
        "reason": reason,
    }


def exact_routed_equivalent(
    qc_ref, qc_phys, ip, fp, mod_global_phase: bool = True
) -> dict:
    """Exact zero-tolerance symbolic equivalence for layout-routed H-free circuits.

    Domain: ``qc_ref`` on n logical qubits and ``qc_phys`` on n_phys >= n physical qubits
    composed of ``{x, cx, swap, cz, cp, rz, p, phase, u1, z, s, sdg, t, tdg, id, barrier, delay}``
    (and composite gates built from them). Contract: logical input i enters on physical wire
    ``ip[i]``, and logical output i leaves on physical wire ``fp[i]`` (all other physical input
    wires start in ``|0>`` and all physical output wires outside ``set(fp)`` must return to
    logical ``0`` on the logical input subspace — no ancilla leakage and no final-permutation leak).

    Method (exact, zero floating-point tolerance, polynomial time in n_phys and gate count):
      1. Substitute ``z_{ip[i]} = x_i`` and ``z_j = 0`` for physical wires ``j`` outside ``ip``
         into the exact affine GF(2) + phase-polynomial normal form of ``qc_phys``.
      2. Require every physical output wire outside ``fp`` to have constant logical value 0;
         otherwise return ``equivalent=False`` with exact certificate ``ancilla_or_output_leak``.
      3. Recombine projected phase coefficients modulo 2 (pi-part) and exactly (dyadic radian
         part); compare with the exact canonical form of ``qc_ref``.
    """
    n_log = qc_ref.num_qubits
    n_phys = qc_phys.num_qubits
    if len(ip) != n_log or len(fp) != n_log:
        return {
            "supported": True,
            "equivalent": False,
            "method": "exact_symbolic_routed_shape_mismatch",
            "equivalent_reason": "layout length mismatch",
        }
    if len(set(ip)) != n_log or len(set(fp)) != n_log:
        return {
            "supported": True,
            "equivalent": False,
            "method": "exact_symbolic_routed_layout_not_injective",
            "equivalent_reason": "layout not injective",
        }
    if any(int(p) < 0 or int(p) >= n_phys for p in list(ip) + list(fp)):
        return {
            "supported": True,
            "equivalent": False,
            "method": "exact_symbolic_routed_layout_out_of_range",
            "equivalent_reason": "layout out of range",
        }
    for qc in (qc_ref, qc_phys):
        for inst in qc.data:
            if (
                inst.operation.name in ("measure", "reset")
                or getattr(inst.operation, "condition", None) is not None
            ):
                return {
                    "supported": False,
                    "equivalent": None,
                    "method": "abstained_nonunitary",
                    "reason": "measure/reset/conditional outside unitary domain",
                }

    inc = not mod_global_phase
    try:
        fa = canonical_phase_form(qc_ref, include_global_phase=inc)
        fb = canonical_phase_form(qc_phys, include_global_phase=inc)
    except Exception as exc:  # noqa: BLE001
        return {
            "supported": False,
            "equivalent": None,
            "method": "abstained_outside_symbolic_domain_zero_tolerance_policy",
            "reason": f"{type(exc).__name__}: {exc}",
        }

    ip = [int(p) for p in ip]
    fp = [int(p) for p in fp]

    def proj_mask(m: int) -> int:
        out = 0
        for i_local in range(n_log):
            if (m >> ip[i_local]) & 1:
                out |= 1 << i_local
        return out

    fp_set = set(fp)
    leaks = []
    for p in range(n_phys):
        if p in fp_set:
            continue
        # Find physical wire whose final value sits on wire p? In canonical_phase_form, rows[k]
        # is the affine function of the physical wire position k at the END of the circuit.
        code = fb["output_codes"][p]
        m_log = proj_mask(code >> 1)
        off = code & 1
        if m_log != 0 or off != 0:
            leaks.append({"phys_wire": p, "proj_mask": m_log, "offset": off})
    if leaks:
        return {
            "supported": True,
            "equivalent": False,
            "method": "exact_symbolic_routed_ancilla_or_output_leak",
            "leak_wires": leaks[:10],
            "n_leak_wires": len(leaks),
            "mod_global_phase": mod_global_phase,
        }

    proj_pi: dict[int, Fraction] = {}
    for m, c in fb["coeffs"].items():
        ml = proj_mask(m)
        nv = (proj_pi.get(ml, Fraction(0)) + c) % 2
        if nv == 0:
            proj_pi.pop(ml, None)
        else:
            proj_pi[ml] = nv
    proj_val: dict[int, int] = {}
    for m, c in fb["val_coeffs"].items():
        ml = proj_mask(m)
        nv = proj_val.get(ml, 0) + c
        if nv == 0:
            proj_val.pop(ml, None)
        else:
            proj_val[ml] = nv

    const_pi = fb["const_pi"]
    const_val = fb["const_val"]
    if inc:
        for ml in [k for k in proj_pi if k == 0]:
            const_pi = (const_pi + proj_pi.pop(ml)) % 2
        for ml in [k for k in proj_val if k == 0]:
            const_val += proj_val.pop(ml)

    out_codes = []
    for i_local in range(n_log):
        code = fb["output_codes"][fp[i_local]]
        m_log = proj_mask(code >> 1)
        out_codes.append((m_log << 1) | (code & 1))

    same_out = fa["output_codes"] == tuple(out_codes)
    same_pi = fa["coeffs"] == proj_pi
    same_val = fa["val_coeffs"] == proj_val
    same_const = (
        (fa["const_pi"] == const_pi and fa["const_val"] == const_val) if inc else True
    )
    eq = bool(same_out and same_pi and same_val and same_const)
    return {
        "supported": True,
        "equivalent": eq,
        "method": "exact_symbolic_routed_projected_phase_polynomial",
        "mod_global_phase": mod_global_phase,
        "same_output_linear_map": same_out,
        "same_phase_coefficients": bool(same_pi and same_val),
        "same_global_phase": same_const,
        "n_logical": n_log,
        "n_phys": n_phys,
    }
