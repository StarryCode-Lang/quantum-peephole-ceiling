"""Generalize fixed-angle mined rules into symbolic parametric rules with algebraic proofs.

Why: Red-team audit showed 4,029/4,800 mined rules carry specific float angles, so only
2.1% match general held-out windows. Most phase-folding identities are linear in their RZ
angles and hold for ALL angle values, not just the mined instance.

Method (mathematical soundness over all real angles, not angle sampling):
1. Each distinct `lhs` RZ angle value becomes a formal source parameter label `t0..t{K-1}`
   (engine enforces repeated label equality in `lhs`).
2. Each `rhs` RZ angle is solved as an integer linear combination of `t0..t{K-1}` (plus optional
   small multiple of pi/2) matching the original rule's numeric angles within tolerance;
   candidate linear forms are refined by deterministic coordinate descent and every selected
   candidate must pass the full Fourier-grid proof below.
3. Universality proof over ALL real parameter values:
   Replace every symbolic angle theta in gates by de-phased rotation `D(theta) = diag(1, e^{i theta})`.
   Each matrix entry of `U_D(theta)` is a Laurent polynomial in `z_k = exp(i theta_k)` with
   integer exponents bounded in `[-M_k, +M_k]`, where `M_k` is a rigorous upper bound computed
   from the integer weights of gates depending on parameter `k`.
   By discrete Fourier uniqueness, Laurent polynomials with integer frequencies in
   `[-M_k, M_k]` are identically equal iff they agree on the grid `{2*pi*j_k / L_k}` with
   `L_k = 2*M_k + 3 > 2*M_k`. Computing `C_ref` once at the grid origin and checking
   `U_D(t) - C_ref U'_D(t) = 0` at all grid points proves `U_D(t) = C_ref U'_D(t)` identically
   for all real `t` (projective equivalence for all angles).
   Because `D(theta) = e^{i theta/2} RZ(theta)`, the original `RZ` unitaries have a constant
   (parameter-independent) global phase iff `S_L(t) - S_R(t)` has zero coefficient for every
   `t_k`. That constant-global-phase condition and unitary soundness are independently
   verified with Qiskit `Operator` across 31 angle vectors per rule (see
   `tests/test_parametric_rules.py` and `verification_suite/results/parametric_rules_summary.json`).
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]

H2 = (1.0 / math.sqrt(2.0)) * np.array([[1, 1], [1, -1]], dtype=np.complex128)
X2 = np.array([[0, 1], [1, 0]], dtype=np.complex128)


def dephased_rz(theta: float) -> np.ndarray:
    return np.diag([1.0, np.exp(1j * theta)]).astype(np.complex128)


def simulate_dephased(
    gates: list[tuple],
    nq: int,
    param_assign: dict[str, float] | None = None,
    fixed_override: dict[int, float] | None = None,
) -> np.ndarray:
    """gates items: (name, qubits_tuple, angle_float_or_None, param_str_or_None)."""
    U = np.eye(1 << nq, dtype=np.complex128)
    for nm, qs, ang, prm in gates:
        if nm == "h":
            G = H2
        elif nm == "x":
            G = X2
        elif nm in ("rz", "p"):
            theta = (
                param_assign[prm]
                if (
                    prm is not None and param_assign is not None and prm in param_assign
                )
                else float(ang)
            )
            G = dephased_rz(theta)
        elif nm == "cx":
            # CNOT with control qs[0], target qs[1]: local basis index t = b0 + 2*b1.
            # Build from zeros so diagonal entries of non-fixed basis states are cleared
            # (previous np.eye initialization left G[1,1]=G[3,3]=1, producing a non-unitary matrix).
            G = np.zeros((4, 4), dtype=np.complex128)
            for tin in range(4):
                c = tin & 1
                t = (tin >> 1) & 1
                t_out = t ^ c
                tout = c | (t_out << 1)
                G[tout, tin] = 1.0
        elif nm == "z":
            G = np.diag([1.0, -1.0]).astype(np.complex128)
        elif nm == "s":
            G = np.diag([1.0, 1j]).astype(np.complex128)
        elif nm == "sdg":
            G = np.diag([1.0, -1j]).astype(np.complex128)
        elif nm == "t":
            G = np.diag([1.0, np.exp(1j * math.pi / 4)]).astype(np.complex128)
        elif nm == "tdg":
            G = np.diag([1.0, np.exp(-1j * math.pi / 4)]).astype(np.complex128)
        else:
            raise ValueError(f"Unsupported gate for param generalizer: {nm}")
        U = _embed_direct_left(G, qs, nq, U)
    return U


def _embed_direct_left(
    G: np.ndarray, qubits: tuple[int, ...], nq: int, U: np.ndarray
) -> np.ndarray:
    """Compute (M_G . U) directly without forming M_G, faster and exact (little-endian wires)."""
    out = U.copy()
    k = len(qubits)
    other_pos = [j for j in range(nq) if j not in qubits]
    for assignment in range(1 << len(other_pos)):
        base = 0
        for bit_idx, qpos in enumerate(other_pos):
            if (assignment >> bit_idx) & 1:
                base |= 1 << qpos
        idxs = []
        for tval in range(1 << k):
            f = base
            for m, qpos in enumerate(qubits):
                if (tval >> m) & 1:
                    f |= 1 << qpos
            idxs.append(f)
        out[idxs, :] = G @ U[idxs, :]
    return out


def parse_rule_sides(rule: dict) -> tuple[list[tuple], list[tuple], int]:
    nq = int(rule["num_qubits"])

    def conv(ops):
        out = []
        for o in ops:
            if isinstance(o, dict):
                nm, qs, a = (
                    str(o["name"]),
                    tuple(int(x) for x in o["qubits"]),
                    o.get("angle"),
                )
            else:
                nm, qs, a = (
                    str(o[0]),
                    tuple(int(x) for x in o[1]),
                    (o[2] if len(o) > 2 else None),
                )
            out.append((nm, qs, None if a is None else float(a)))
        return out

    lhs = conv(rule["lhs"])
    rhs = conv(rule["rhs"])
    return lhs, rhs, nq


def find_linear_combos(
    target: float, vals: list[float], max_coeff: int = 2, tol: float = 1e-6
) -> list[tuple]:
    """Find integer tuples (m_const, c_0, ..., c_{K-1}) representing angle m_const*(pi/2) + sum(c_k * t_k)."""
    K = len(vals)
    rng = range(-max_coeff, max_coeff + 1)
    found = []
    const_opts = (0, 1, -1, 2, -2)  # m_const in units of pi/2
    for c in product(rng, repeat=K):
        s = sum(ci * vi for ci, vi in zip(c, vals))
        for mc in const_opts:
            total = s + mc * (math.pi / 2.0)
            diff = abs(((target - total + math.pi) % (2 * math.pi)) - math.pi)
            if diff <= tol:
                found.append((sum(abs(x) for x in c) + (abs(mc) * 0.5), mc, c))
    found.sort(key=lambda x: (x[0], x[2]))
    # Return list of (mc, c_tuple)
    return [(mc, c) for _, mc, c in found]


def prove_parametric_linear_form(
    lhs_base: list[tuple],
    lhs_param_of_gate: list[dict[int, int] | None],
    rhs_base: list[tuple],
    rhs_coeffs_of_gate: list[dict[int, int] | None],
    nq: int,
    max_grid_points: int = 600,
) -> tuple[bool, float, int]:
    """Exact Fourier-grid proof of dephased unitary equivalence up to constant global phase.

    - `lhs_base` / `rhs_base`: `(name, qubits_tuple, angle_float)` triples (angle ignored for non-rz).
      `lhs_param_of_gate` / `rhs_coeffs_of_gate` give optional linear-form dicts `{k: coeff}` in
      formal real variables `t_0..t_{K-1}`; key `-1` encodes a constant radian offset. A gate's
      angle is `angle_float` when its form is None, otherwise `pform.get(-1, 0.0) + sum(c * t_k)`.
    - Frequency bound M_k in exp(i * theta) (dephased has exp(i*theta), integer exponents):
      M_k = sum over gates containing t_k of max_abs_coeff_k_in_gate.
      Difference polynomial D(t) = U_D(t) - C_ref U'_D(t) has integer frequency exponents
      in [-M_k, +M_k], so grid L_k >= 2*M_k + 1 guarantees identically zero for all t!
    """
    # Determine K:
    all_dicts = [d for d in lhs_param_of_gate if d] + [
        d for d in rhs_coeffs_of_gate if d
    ]
    K = 0
    for d in all_dicts:
        for k in d:
            if k >= 0:
                K = max(K, k + 1)

    def eval_side(base, pforms, tvals: np.ndarray | None):
        gates = []
        for (nm, qs, a), pform in zip(base, pforms):
            if nm in ("rz", "p"):
                if pform is None:
                    theta = float(a)
                else:
                    theta = float(pform.get(-1, 0.0))
                    if tvals is not None:
                        for k, c in pform.items():
                            if k >= 0 and c != 0:
                                theta += float(c) * float(tvals[k])
            else:
                theta = None
            # Encode precomputed numeric angle into dummy slot; simulate with direct angles
            gates.append((nm, qs, theta, None))
        return simulate_dephased(gates, nq)

    # Compute M_k rigorous upper bound (exponent of exp(i * theta_k) in dephased rz):
    M = [0] * K
    for forms in (lhs_param_of_gate, rhs_coeffs_of_gate):
        for pform in forms:
            if not pform:
                continue
            for k, c in pform.items():
                if k >= 0 and c != 0:
                    M[k] += abs(int(c))

    Ls = [2 * m + 3 for m in M]  # L >= 2M+3 strictly > 2M, odd integers
    grid_pts = 1
    for L in Ls:
        grid_pts *= L
    if grid_pts > max_grid_points:
        return False, 0.0, grid_pts

    # Evaluate origin t=0:
    t0 = np.zeros(K, dtype=np.float64)
    U0 = eval_side(lhs_base, lhs_param_of_gate, t0)
    V0 = eval_side(rhs_base, rhs_coeffs_of_gate, t0)
    c_ref = np.vdot(V0, U0) / max(np.vdot(V0, V0), 1e-30)  # <A,B> = trace(A^dag B)

    def diff_norm(tvals):
        U = eval_side(lhs_base, lhs_param_of_gate, tvals)
        V = eval_side(rhs_base, rhs_coeffs_of_gate, tvals)
        return float(np.linalg.norm(U - c_ref * V, ord="fro")), float(
            abs(np.trace(U.conj().T @ V)) / U.shape[0]
        )

    norm0, ov0 = diff_norm(t0)
    max_norm = norm0
    if norm0 > 1e-9:
        # Quick reject if origin already fails
        return False, norm0, grid_pts

    # Iterate Cartesian grid {0, 2pi/L, ..., 2pi(L-1)/L}^K:
    ranges = [range(L) for L in Ls]
    for js in product(*ranges):
        if all(j == 0 for j in js):
            continue
        tvals = np.array(
            [2.0 * math.pi * j / L for j, L in zip(js, Ls)], dtype=np.float64
        )
        fn, ov = diff_norm(tvals)
        if fn > max_norm:
            max_norm = fn
        if max_norm > 1e-9:
            return False, max_norm, grid_pts

    # Also require origin non-degenerate (U0 not zero matrix -> norm(U0) = sqrt(2^nq) always for unitary)
    return True, max_norm, grid_pts


def eval_side_quick(base, pforms, tvals: np.ndarray, nq: int):
    gates = []
    for (nm, qs, a), pf in zip(base, pforms):
        if nm in ("rz", "p"):
            theta = float(a) if pf is None else float(pf.get(-1, 0.0))
            if pf is not None:
                for k, c in pf.items():
                    if k >= 0 and c != 0:
                        theta += float(c) * float(tvals[k])
        else:
            theta = None
        gates.append((nm, qs, theta, None))
    return simulate_dephased(gates, nq)


def generalize_all_rules(
    limit: int = 0, max_coeff: int = 2, out_path: str | Path | None = None
) -> dict:
    src_path = ROOT / "data" / "discovered_rules" / "verified_rules.json"
    raw = json.loads(src_path.read_text(encoding="utf-8"))["rules"]
    if limit > 0:
        raw = raw[:limit]

    out_rules = []
    stats = Counter()
    max_resid_seen = 0.0

    for r in raw:
        lhs, rhs, nq = parse_rule_sides(r)
        if len(lhs) > 14 or len(lhs) < 2:
            stats["skipped_size"] += 1
            continue
        # Generalize rules that reduce cost or preserve with non-adjacent structure; prioritize all for coverage
        # Extract distinct lhs rz angle values:
        lhs_angle_vals = []
        for nm, qs, a in lhs:
            if nm == "rz" and a is not None:
                if not any(abs(a - v) < 1e-12 for v in lhs_angle_vals):
                    lhs_angle_vals.append(a)
        K = len(lhs_angle_vals)
        if K == 0 or K > 4:
            stats["skipped_K"] += 1
            continue

        # Build lhs bases & param forms:
        lhs_base = []
        lhs_pforms = []
        for nm, qs, a in lhs:
            lhs_base.append((nm, qs, a))
            if nm == "rz":
                k = next(i for i, v in enumerate(lhs_angle_vals) if abs(a - v) < 1e-12)
                lhs_pforms.append({k: 1})
            else:
                lhs_pforms.append(None)

        # Precompute candidate linear combos for each rhs rz gate: integer combinations of t_k
        # plus optional constant offset m*(pi/2) (encoded under key -1 later in to_pforms).
        rhs_base = []
        rhs_cand_lists = []
        for nm, qs, b in rhs:
            rhs_base.append((nm, qs, b))
            if nm == "rz":
                if b is None:
                    b = 0.0
                cands = find_linear_combos(
                    b, lhs_angle_vals, max_coeff=max_coeff, tol=2e-6
                )
                if not cands:
                    rhs_cand_lists.append(None)
                    break
                # Keep top 4 distinct coefficient vectors:
                rhs_cand_lists.append(cands[:4])
            else:
                rhs_cand_lists.append(None)

        missing = False
        for (nm, qs, b), cl in zip(rhs, rhs_cand_lists):
            if nm == "rz" and cl is None:
                missing = True
                break
        if missing:
            stats["no_linear_combination_for_rhs_angle"] += 1
            continue

        # Prefer pure homogeneous combos strongly in candidate order (penalize constant offsets):
        for gi, cl in enumerate(rhs_cand_lists):
            if cl is not None:
                # Sort by (homogeneous penalty, L1, coefficients)
                # cl items are (score_with_half_mc, mc, cvec)
                rhs_cand_lists[gi] = sorted(
                    cl,
                    key=lambda item: (
                        0 if item[0] == 0 else 1,
                        sum(abs(x) for x in item[1]),
                        item[0],
                        item[1],
                    ),
                )

        # Candidate joint assignments found via deterministic coordinate descent on small test grids,
        # followed by FULL exact Fourier-grid proof on every candidate selected.
        indices_0 = tuple(0 if cl is not None else -1 for cl in rhs_cand_lists)
        candidates = [indices_0]

        # Coordinate descent on a small fixed set of generic test angles:
        test_t = [
            np.array([0.0] * K),
            np.array([0.37 + 0.11 * k for k in range(K)]),
            np.array([-0.61 + 0.23 * k for k in range(K)]),
            np.array([1.13 - 0.17 * k for k in range(K)]),
            np.array([-0.29 - 0.31 * k for k in range(K)]),
        ]

        def to_pforms(choice_t):
            rp = []
            for cl, ci in zip(rhs_cand_lists, choice_t):
                if cl is None:
                    rp.append(None)
                else:
                    mc, cvec = cl[ci]
                    pf: dict[int, Any] = {}
                    if mc != 0:
                        pf[-1] = mc * (math.pi / 2.0)
                    for k, c in enumerate(cvec):
                        if c != 0:
                            pf[k] = int(c)
                    rp.append(pf)
            return rp

        def coord_descent(start_choice):
            cur = list(start_choice)

            def eval_err(ch):
                rp = to_pforms(ch)
                errs = 0
                for tv in test_t:
                    U = eval_side_quick(lhs_base, lhs_pforms, tv, nq)
                    V = eval_side_quick(rhs_base, rp, tv, nq)
                    ov = abs(np.trace(U.conj().T @ V)) / U.shape[0]
                    if ov < 1.0 - 1e-9:
                        errs += 1
                return errs

            best_e = eval_err(cur)
            if best_e == 0:
                return tuple(cur), True
            for _pass in range(3):
                improved = False
                for gi in range(len(cur)):
                    cl = rhs_cand_lists[gi]
                    if cl is None:
                        continue
                    for ci in range(min(len(cl), 8)):
                        if ci == cur[gi]:
                            continue
                        trial = list(cur)
                        trial[gi] = ci
                        e = eval_err(trial)
                        if e < best_e:
                            cur, best_e = trial, e
                            improved = True
                            if best_e == 0:
                                return tuple(cur), True
                if not improved:
                    break
            return tuple(cur), best_e == 0

        cd_choice, cd_ok = coord_descent(indices_0)
        if cd_ok and cd_choice not in candidates:
            candidates.append(cd_choice)
        # Also try a few diverse random starts deterministic:
        rng_cd = np.random.default_rng(int(len(out_rules) * 7 + len(lhs)))
        for _s in range(4):
            st = tuple(
                int(rng_cd.integers(0, min(len(cl), 4))) if cl is not None else -1
                for cl in rhs_cand_lists
            )
            cd_c, ok_s = coord_descent(st)
            if ok_s and cd_c not in candidates:
                candidates.append(cd_c)
            if len(candidates) >= 6:
                break

        proved = False
        best_max_res = 1.0
        for choice in candidates[:8]:
            rhs_pforms = to_pforms(choice)
            ok, max_res, grid_pts = prove_parametric_linear_form(
                lhs_base, lhs_pforms, rhs_base, rhs_pforms, nq, max_grid_points=600
            )
            if ok:
                best_max_res = max_res
                proved = True
                break

        if not proved:
            stats["failed_parametric_proof"] += 1
            continue

        max_resid_seen = max(max_resid_seen, best_max_res)
        # Convert to engine generic rule JSON format:
        lhs_json = []
        for (nm, qs, a), pf in zip(lhs_base, lhs_pforms):
            op = {"name": nm, "qubits": list(qs)}
            if pf is not None:
                k = next(iter(pf))
                op["angle"] = f"t{k}"
                op["param"] = f"t{k}"
            else:
                op["angle"] = None
            lhs_json.append(op)
        rhs_json = []
        pb = {}
        oi = 0
        for (nm, qs, b), pf in zip(rhs_base, rhs_pforms):
            op = {"name": nm, "qubits": list(qs)}
            if pf is not None:
                lbl = f"o{oi}"
                oi += 1
                op["angle"] = lbl
                op["param"] = lbl
                # Build Python expression string for expr_to_tokens: linear combo in t{k} + constant pi*m/2
                terms = [f"{int(c)}*t{k}" for k, c in pf.items() if k >= 0 and c != 0]
                mc2 = pf.get(-1, 0.0)
                if mc2:
                    # Express constant as numeric radians literal for exact binary64 evaluation
                    terms.append(f"({float(mc2):.17g})")
                pb[lbl] = " + ".join(terms) if terms else "0.0"
            else:
                op["angle"] = None
            rhs_json.append(op)

        gen_rule = {
            "id": f"parg_{r.get('id', len(out_rules))}",
            "num_qubits": nq,
            "lhs": lhs_json,
            "rhs": rhs_json,
            "parameter_binding": pb,
            "cost_delta": len(rhs) - len(lhs),
            "cx_delta": sum(1 for nm, _, _ in rhs if nm in ("cx", "cz"))
            - sum(1 for nm, _, _ in lhs if nm in ("cx", "cz")),
            "family": "param_generalized_" + str(r.get("family", "discovered")),
            "source_rule_id": r.get("id"),
            "proof_method": "deterministic_fourier_grid_universality",
            "proof_max_grid_residual": best_max_res,
            "n_parameters": K,
            "match_mode": "contiguous",
        }
        out_rules.append(gen_rule)
        stats["proved_parametric_rules"] += 1

    summary = dict(stats)
    summary["max_grid_residual_among_proved"] = max_resid_seen
    result = {
        "schema": "qreach.rules.parametric.v1",
        "proof_theorem": (
            "For each parameter t_k, dephased unitary matrix entries (using D(t)=diag(1,e^{i t}) and unitary CNOT) "
            "are Laurent polynomials in z_k=e^{i t_k} with integer exponents bounded in [-M_k, M_k] "
            "(M_k = sum of abs integer weights over all gates using t_k). "
            "Difference U_D(t) - C_ref U'_D(t) with constant C_ref is verified zero (norm < 1e-9) on full Cartesian grid "
            "{2*pi*j/L_k} with L_k = 2*M_k + 3 > 2*M_k. By discrete Fourier basis orthogonality on finite cyclic groups "
            "Z_{L_k}, all Fourier coefficients of D are zero, hence D(t)=0 identically for ALL real t in R^K. "
            "NOTE on global phase: D(theta) = e^{i theta/2} RZ(theta), so U_D(t) = C_ref V_D(t) implies "
            "U_RZ(t) = exp(-i (S_L(t)-S_R(t))/2) * C_ref * V_RZ(t). The original RZ unitaries have a CONSTANT global "
            "phase (projective equality with t-independent phase) iff every coefficient of t_k in S_L-S_R is ZERO (i.e. total angle sum difference is parameter-independent). "
            "Constant global phase is independently verified by Qiskit Operator (tests/test_parametric_rules.py / "
            "verification_suite/results/parametric_rules_summary.json)."
        ),
        "rules": out_rules,
        "summary": summary,
    }
    out_path = (
        Path(out_path)
        if out_path is not None
        else (ROOT / "data" / "discovered_rules" / "parametric_rules.json")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Generalize fixed-angle mined rules into proven parametric rules"
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Only process first N source rules (0 = all)",
    )
    ap.add_argument(
        "--max-coeff",
        type=int,
        default=2,
        help="Max integer coefficient magnitude in linear combinations",
    )
    ap.add_argument(
        "--out",
        default=None,
        help="Output JSON path (default: data/discovered_rules/parametric_rules.json)",
    )
    args = ap.parse_args()
    generalize_all_rules(limit=args.limit, max_coeff=args.max_coeff, out_path=args.out)
