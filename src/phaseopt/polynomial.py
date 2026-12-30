"""Exact affine-linear + phase-polynomial representation for Hadamard-free blocks.

For a block over {x, cx, swap, rz, p, z, s, sdg, t, tdg, u1, cz, cp} on n wires,
every wire q holds an affine Boolean function of the input bits x:

    y_q(x) = (L_q . x) XOR b_q,      L_q in GF(2)^n, b_q in {0, 1}.

Every diagonal rotation contributes a phase polynomial in Boolean indicators
[t_m(x)] where t_m(x) = (m . x mod 2) in {0, 1}:

    Phi(x) = global_phase + sum_m theta_m * t_m(x)   (mod 2*pi, radians).

Exact gate rules (matching Qiskit's unitary matrices including global phase):
  * x(q):                b_q ^= 1
  * cx(c, t):            L_t ^= L_c, b_t ^= b_c
  * swap(a, b):          swap (L_a, b_a) and (L_b, b_b)
  * p(theta) on q:       y_q=1 gives angle theta. Since y = t_L + b - 2*b*t_L
                         (with t_L in {0,1}), for b=0: theta on mask L_q, const 0;
                         for b=1: -theta on mask L_q, const +theta.
  * rz(theta) on q:      Qiskit RZ(theta) = diag(e^{-i theta/2}, e^{i theta/2})
                         = exp(-i theta/2) * P(theta), so use p(theta) rule and
                         subtract theta/2 from global_phase.
  * z, s, sdg, t, tdg, u1: P(pi), P(pi/2), P(-pi/2), P(pi/4), P(-pi/4), P(theta).
  * cz(a, b):            phase pi*y_a*y_b. Using exact Boolean identity
                         2*y_a*y_b = y_a + y_b - (y_a XOR y_b),
                         apply P(pi/2) on L_a, P(pi/2) on L_b, P(-pi/2) on L_a^L_b.
  * cp(theta)(c, t):     same identity with theta/2 and -theta/2.

Consequently two blocks have identical unitary matrices iff for every input x
their output basis labels (masks, flips) agree and their total phase Phi(x) agrees
mod 2*pi. Comparing cleaned dictionaries + global_phase is an O(terms) exact check
for any n (no 2^n matrices needed).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

TWO_PI = 2.0 * math.pi
PI = math.pi

SUPPORTED_BLOCK_GATES = frozenset({
    "x", "cx", "swap",
    "rz", "p", "u1", "z", "s", "sdg", "t", "tdg",
    "cz", "cp",
})

P_ANGLE_MAP = {
    "z": PI,
    "s": PI / 2.0,
    "sdg": -PI / 2.0,
    "t": PI / 4.0,
    "tdg": -PI / 4.0,
}


def wrap_angle(a: float) -> float:
    """Wrap radians into (-pi, pi] with tiny numerical noise snapped to zero."""
    r = math.fmod(a, TWO_PI)
    if r > PI:
        r -= TWO_PI
    elif r <= -PI:
        r += TWO_PI
    if abs(r) < 1e-12:
        return 0.0
    return r


def angle_diff(a: float, b: float) -> float:
    return wrap_angle(a - b)


@dataclass
class PhasePolyBlock:
    n: int
    masks: list[int] = field(default_factory=list)
    flips: list[int] = field(default_factory=list)
    phase: dict[int, float] = field(default_factory=dict)
    global_phase: float = 0.0

    @classmethod
    def identity(cls, n: int) -> "PhasePolyBlock":
        return cls(n=n, masks=[1 << i for i in range(n)], flips=[0] * n)

    def _add_p(self, mask: int, flip: int, angle: float) -> None:
        """Apply P(angle) (phase 0 at wire=0, angle at wire=1) on wire value mask*x ^ flip."""
        if abs(angle) < 1e-15:
            return
        if mask == 0:
            # wire value is constant equal to flip
            if flip:
                self.global_phase += angle
            return
        if flip == 0:
            self.phase[mask] = self.phase.get(mask, 0.0) + angle
        else:
            self.phase[mask] = self.phase.get(mask, 0.0) - angle
            self.global_phase += angle

    def apply(self, name: str, params: tuple | list, qargs: tuple[int, ...] | list[int]) -> None:
        if name == "x":
            self.flips[qargs[0]] ^= 1
        elif name == "cx":
            c, t = qargs[0], qargs[1]
            self.masks[t] ^= self.masks[c]
            self.flips[t] ^= self.flips[c]
        elif name == "swap":
            a, b = qargs[0], qargs[1]
            self.masks[a], self.masks[b] = self.masks[b], self.masks[a]
            self.flips[a], self.flips[b] = self.flips[b], self.flips[a]
        elif name == "rz":
            th = float(params[0])
            q = qargs[0]
            self._add_p(self.masks[q], self.flips[q], th)
            self.global_phase -= th / 2.0
        elif name in ("p", "u1"):
            th = float(params[0])
            q = qargs[0]
            self._add_p(self.masks[q], self.flips[q], th)
        elif name in P_ANGLE_MAP:
            q = qargs[0]
            self._add_p(self.masks[q], self.flips[q], P_ANGLE_MAP[name])
        elif name == "cz":
            a, b = qargs[0], qargs[1]
            ma, mb = self.masks[a], self.masks[b]
            fa, fb = self.flips[a], self.flips[b]
            self._add_p(ma, fa, PI / 2.0)
            self._add_p(mb, fb, PI / 2.0)
            self._add_p(ma ^ mb, fa ^ fb, -PI / 2.0)
        elif name == "cp":
            c, t = qargs[0], qargs[1]
            th = float(params[0])
            mc, mt = self.masks[c], self.masks[t]
            fc, ft = self.flips[c], self.flips[t]
            self._add_p(mc, fc, th / 2.0)
            self._add_p(mt, ft, th / 2.0)
            self._add_p(mc ^ mt, fc ^ ft, -th / 2.0)
        else:
            raise ValueError(f"Unsupported phase-block gate: {name}")

    def cleaned_phase(self, tol: float = 1e-9) -> dict[int, float]:
        out: dict[int, float] = {}
        for m, a in self.phase.items():
            if m == 0:
                continue
            w = wrap_angle(a)
            if abs(w) > tol:
                out[m] = w
        return out

    def cleaned_global_phase(self, tol: float = 1e-9) -> float:
        # accumulate constant contribution of mask==0 coefficients
        gp = self.global_phase + self.phase.get(0, 0.0)
        r = math.fmod(gp, TWO_PI)
        if r < 0:
            r += TWO_PI
        if abs(r) < tol or abs(r - TWO_PI) < tol:
            return 0.0
        return r

    def phase_dict_for_synthesis(self, tol: float = 1e-9) -> dict[int, float]:
        """Nonzero parity masks and their target angle coefficients (radians in (-pi, pi])."""
        return self.cleaned_phase(tol)

    def equivalent_to(self, other: "PhasePolyBlock", tol: float = 1e-8) -> tuple[bool, str]:
        if self.n != other.n:
            return False, f"n mismatch {self.n} != {other.n}"
        if self.masks != other.masks:
            return False, "output linear masks differ"
        if self.flips != other.flips:
            return False, f"output affine flips differ: {self.flips} vs {other.flips}"
        p1 = self.cleaned_phase(tol=tol * 0.1)
        p2 = other.cleaned_phase(tol=tol * 0.1)
        keys = set(p1) | set(p2)
        for m in keys:
            a1 = p1.get(m, 0.0)
            a2 = p2.get(m, 0.0)
            if abs(angle_diff(a1, a2)) > tol:
                return False, f"phase coeff mismatch on mask {m:#x}: {a1} vs {a2}"
        gp_diff = math.fmod(self.cleaned_global_phase(tol=tol * 0.1) - other.cleaned_global_phase(tol=tol * 0.1), TWO_PI)
        gp_diff = angle_diff(gp_diff, 0.0)
        if abs(gp_diff) > tol:
            return False, f"global phase mismatch: {gp_diff}"
        return True, "ok"


def simulate_gates(gates, n: int) -> PhasePolyBlock:
    """Simulate an iterable of (name, params, qargs_local) into a PhasePolyBlock."""
    blk = PhasePolyBlock.identity(n)
    for name, params, qargs in gates:
        blk.apply(name, params, qargs)
    return blk
