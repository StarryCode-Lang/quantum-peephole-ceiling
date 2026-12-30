"""Independent exact symbolic equivalence verifier for {x, cx, rz, z, s, sdg, t, tdg, p} circuits.

Mathematical basis (Walsh-Hadamard linear independence):
For computational basis input bits y in {0,1}^n, each wire k holds an affine linear form
L_k(y) = (m_k . y) XOR c_k over GF(2), represented exactly by integer code = (m_k << 1) | c_k.
An rz(theta) gate on wire q applies diag(e^{-i*theta/2}, e^{+i*theta/2}) to L_q(y), giving
phase factor exp(i * theta * L_q(y)). Writing t = theta/(2*pi) mod 1 as an exact Fraction:
- L_q(y) = m_q(y) when c_q = 0: contributes t to coefficient of parity mask m_q.
- L_q(y) = 1 - m_q(y) when c_q = 1: contributes -t to coefficient of mask m_q and +t to constant.
Because {(-1)^{m . y} : m != 0} union {1} is a basis of real-valued functions on {0,1}^n,
two circuits over {x, cx, rz} have the exact same unitary matrix iff:
  (1) their final output affine code vectors (output_codes) are identical, and
  (2) their parity coefficient maps {mask: coeff mod 1} for nonzero masks are identical, and
  (3) their constant phase coefficient (in turns mod 1) is identical.
Ignoring (3) (or measuring difference mod 1 against global phase) gives global-phase
projective equivalence. This is a polynomial-time EXACT proof for any qubit count N.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import math
from fractions import Fraction
from typing import Any

SUPPORTED_RZ_MULTIPLES = {
    "z": Fraction(1, 2),
    "s": Fraction(1, 4),
    "sdg": Fraction(-1, 4),
    "t": Fraction(1, 8),
    "tdg": Fraction(-1, 8),
}


def _linear_comb_to_tuple(d: dict[int, Fraction]) -> tuple:
    return tuple(sorted((k, v) for k, v in d.items() if v != 0))


def _turns_linear(angle: Any, sym_map: dict[float, int]) -> dict[int, Fraction]:
    """Return exact linear combination {0: rational_turn} or {sym_id: 1} for angle/(2*pi)."""
    a = float(angle)
    turns = a / (2.0 * math.pi)
    cand = Fraction(turns).limit_denominator(10**7)
    if abs(float(cand) - turns) <= 1e-15:
        val = cand % 1
        return {0: val} if val != 0 else {}
    # Irrational (or non-commensurate) angle: treat as formal indeterminate (sound, never equates
    # distinct indeterminates; equality of symbolic forms implies exact equality of unitaries).
    key = float(a % (2.0 * math.pi))
    if key not in sym_map:
        sym_map[key] = len(sym_map) + 1
    return {sym_map[key]: Fraction(1)}


def canonical_phase_form(qc) -> dict:
    """Compute exact canonical form. Raises ValueError on unsupported gates (e.g. H, measure).

    Coefficients are formal Z-linear combinations of {1 turn} union formal angle symbols:
    equality implies exact unitary equality (mod global phase if requested); for angles
    in Q*pi the form is also a complete invariant (iff condition).
    """
    n = qc.num_qubits
    codes = [(1 << k) << 1 for k in range(n)]
    coeffs: dict[int, dict[int, Fraction]] = {}
    const_turns: dict[int, Fraction] = {}
    sym_map: dict[float, int] = {}

    def _sub_into(target: dict[int, Fraction], src: dict[int, Fraction], sign: int) -> None:
        for k, v in src.items():
            nv = target.get(k, Fraction(0)) + sign * v
            # Reduce rational turn coefficient mod 1 (for key 0).
            if k == 0:
                nv %= 1
            if nv == 0:
                target.pop(k, None)
            else:
                target[k] = nv

    def add_rz(code: int, lin: dict[int, Fraction]):
        nonlocal const_turns
        mask = code >> 1
        c = code & 1
        if c == 0:
            tgt = coeffs.setdefault(mask, {})
            _sub_into(tgt, lin, +1)
            if not tgt:
                coeffs.pop(mask, None)
        else:
            _sub_into(const_turns, lin, +1)
            tgt = coeffs.setdefault(mask, {})
            _sub_into(tgt, lin, -1)
            if not tgt:
                coeffs.pop(mask, None)

    for inst in qc.data:
        name = inst.operation.name
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        if name == "barrier" or name == "id":
            continue
        if name == "x":
            codes[qpos[0]] ^= 1
        elif name == "cx":
            codes[qpos[1]] ^= codes[qpos[0]]
        elif name == "swap":
            codes[qpos[0]], codes[qpos[1]] = codes[qpos[1]], codes[qpos[0]]
        elif name == "rz":
            angle = inst.operation.params[0]
            lin = _turns_linear(angle, sym_map)
            add_rz(codes[qpos[0]], lin)
        elif name in SUPPORTED_RZ_MULTIPLES:
            add_rz(codes[qpos[0]], {0: SUPPORTED_RZ_MULTIPLES[name]})
        elif name == "p":
            add_rz(codes[qpos[0]], _turns_linear(inst.operation.params[0], sym_map))
        else:
            raise ValueError(f"Unsupported gate for phase-form verifier: {name}")

    # Note on mod-1 normalization for symbolic terms: two symbolic angle symbols a and b could in
    # principle satisfy a-b = 1 (rational) numerically; therefore symbolic equality is always
    # sufficient for exact equality (sound direction guaranteed).
    return {
        "n": n,
        "output_codes": tuple(codes),
        "coeffs": {m: _linear_comb_to_tuple(d) for m, d in sorted(coeffs.items()) if d},
        "const_turns": _linear_comb_to_tuple(const_turns),
    }


def exact_equivalent(qc_a, qc_b, mod_global_phase: bool = True) -> dict:
    """Return dict with exact equality verdict and canonical form diagnostics."""
    try:
        fa = canonical_phase_form(qc_a)
    except Exception as exc:  # noqa: BLE001
        return {"supported": False, "equivalent": None, "reason_a": str(exc)}
    try:
        fb = canonical_phase_form(qc_b)
    except Exception as exc:  # noqa: BLE001
        return {"supported": False, "equivalent": None, "reason_b": str(exc)}
    same_n = fa["n"] == fb["n"]
    same_out = fa["output_codes"] == fb["output_codes"]
    same_coeff = fa["coeffs"] == fb["coeffs"]
    same_const = fa["const_turns"] == fb["const_turns"]
    eq = bool(same_n and same_out and same_coeff and (same_const or mod_global_phase))
    return {
        "supported": True,
        "equivalent": eq,
        "mod_global_phase": mod_global_phase,
        "same_output_linear_map": same_out,
        "same_phase_coefficients": same_coeff,
        "same_global_phase": same_const,
        "num_phase_terms": len(fa["coeffs"]),
        "n": fa["n"],
    }
