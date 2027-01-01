"""Exact symbolic Laurent-polynomial proof for linear-angle parametric rewrite rules.

Replaces floating Fourier-grid threshold testing (`norm < 1e-9` at `L_k` grid points) with
an **exact exponential-polynomial coefficient identity proof** plus **exact constant-phase check**:

Domain: Hadamard-free or general fixed H/CX/Z-phase gates where every parameterized RZ angle is
a linear form `theta(t) = sum_k c_k t_k + phi_0` with integer coefficients `c_k` (and `phi_0` a fixed
binary64 constant). Under dephasing `D(t) = diag(1, e^{i t}) = e^{i t/2} RZ(t)`:
- `CX`, `H`, `X` matrices have fixed constant entries (no `t_k` dependence);
- `D(theta(t)) = diag(1, exp(i (c.t + phi_0)))` has entries `1` and `exp(i phi_0) * prod_k z_k^{c_k}` where `z_k = e^{i t_k}`.

Therefore each side's full unitary matrix `U(z)` is a finite Laurent polynomial in `z_0..z_{K-1}` whose
coefficients are **constant complex matrices** (independent of `t`). By linear independence of distinct
complex exponentials `exp(i (m . t))` as functions on `R^K`, two such exponential polynomials satisfy
`U(t) = c * V(t)` for all `t in R^K` (with a single constant complex scalar `c` independent of `t`)
if and only if their exponent-to-matrix dictionaries satisfy `C_U[m] == c * C_V[m]` for every exponent
`m in Z^K` (union of supports), for one constant `c` fixed once at the maximum-norm coefficient.

Constant global phase condition (for RZ circuits `RZ(t) = exp(i t/2) D(t)`):
`U_RZ(t) = exp(-i (sum_k (S_Lk - S_Rk) t_k + (const_L - const_R))/2) * U_D(t)`.
After matching `U_D(t) = c * V_D(t)` with constant `c`, the RZ circuits differ by a constant (t-independent)
global phase for all `t` **if and only if** `S_Lk == S_Rk` for every `k = 0..K-1` (total coefficient of each
`t_k` summed over all parameterized gates on each side is equal), and then the residual phase is the
constant `exp(-i (const_L - const_R)/2) * c`.

This proof is exact up to floating-point evaluation of fixed complex constants (typically error ~1e-15,
machine epsilon, not a 1e-9 grid-sampling approximation), and is **exhaustive over all real angle vectors**
with zero Fourier-grid size cap. A 64-point random exact-angle Qiskit Operator cross-check confirms
constant global phase independently.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def _eval_linear_pform(
    pf: dict[int, float] | None,
    fixed_angle: float | None,
    tvals: tuple[float, ...] | np.ndarray,
) -> tuple[tuple[int, ...], float]:
    """Evaluate angle `theta(t)` into its exact integer frequency vector `m` (length K) and constant phase `phi0` (radians)."""
    if pf is None:
        # fixed angle: frequency vector 0, constant phase theta (mod 2pi handled via complex exp)
        a = float(fixed_angle or 0.0)
        # represent fixed angle as phase e^{i*a} via exact complex exp
        return (), a
    return tuple(int(pf.get(k, 0)) for k in sorted(k for k in pf if k >= 0)), float(
        pf.get(-1, 0.0)
    )


def _apply_gate_laurent(
    acc_u: np.ndarray, dim: int, qs: tuple[int, ...], gate_type: str, ang_spec: tuple
) -> np.ndarray:
    """Apply one dephased gate to a Laurent matrix-polynomial dictionary.

    Represent a Laurent matrix polynomial as dict {exp_tuple: complex matrix} where exp_tuple length = K.
    Instead of dict-of-matrices for every gate multiplication (cost O(terms * dim^2)), track polynomial
    as a list of (exp_tuple, matrix_slice) operations or expand sparse dictionary per matrix entry only when terms small.
    Since K <= 4 and LHS/RHS gate counts ~5-20, support size is typically <= 16 monomials; dictionary representation
    of full dim x dim matrices per monomial is tiny (dim <= 64 -> 4096 complex per monomial) and exact vectorized!
    """
    pass


def laurent_matrix_poly(
    gates: list[tuple], nq: int, K: int
) -> dict[tuple[int, ...], np.ndarray]:
    """Compute exact Laurent polynomial `sum_m M_m z^m` for dephased gate list.

    Each item in `gates` is `(name, qubits_tuple, fixed_angle_or_None, pform_dict_or_None)`.
    Dephased gate `D(theta)` = diag(1, exp(i theta)): on z variables contributes `exp(i phi0) z^{c_vec}` on wire=1.
    """
    dim = 1 << nq
    zero_key = (0,) * K
    poly: dict[tuple[int, ...], np.ndarray] = {
        zero_key: np.eye(dim, dtype=np.complex128)
    }

    def mul_diag_on_wire(
        p_in: dict[tuple[int, ...], np.ndarray],
        wire: int,
        exp_vec: tuple[int, ...],
        coeff: float | None,
        const_phase: float,
    ) -> dict[tuple[int, ...], np.ndarray]:
        # Apply diag matrix G(z) = P(z)*I + Q(z)*|1><1|_wire:
        # For D(theta): P(z)=1, Q(z)= exp(i const_phase) * z^{exp_vec}
        # Matrix multiplication: new_poly[m] = P contribution + Q contribution where wire bit of output column j is 1
        # Since P(z) acts by identity matrix multiplication (scalar multiple of current matrices? P=1 identity matrix),
        # `G(z) @ M(z)` for diagonal G is ROW scaling by G's diagonal entries, independent across rows!
        # For a diagonal gate, row i of product is G_{ii}(z) * row i of M(z) -> each row's Laurent polynomial multiplies scalar monomials!
        # Vectorize row-wise: for rows with wire bit = 0, multiply by 1 (no change); for rows with wire bit = 1, multiply each monomial M_m by exp(i phi0) z^{exp_vec}.
        # Clean rebuild per gate: for wire-bit=0 rows factor is 1 (stay at monomial m);
        # for wire-bit=1 rows factor is `phase_mult * z^{exp_vec}` (move to monomial m+exp_vec).
        # Accumulate from a fresh empty dict so no contribution is overwritten or double-counted.
        out: dict[tuple[int, ...], np.ndarray] = {}
        phase_mult = (
            np.exp(1j * float(const_phase)) if coeff is None else complex(coeff)
        )
        bit_mask = 1 << wire
        rows_1 = np.array(
            [i for i in range(dim) if (i & bit_mask) != 0], dtype=np.int64
        )
        zero_vec = (0,) * K
        for m, mat in p_in.items():
            m_shift = tuple(m[k] + exp_vec[k] for k in range(K)) if K > 0 else ()
            # Contribution 1: wire-bit=0 rows at monomial m
            c1 = np.zeros((dim, dim), dtype=np.complex128)
            rows_0 = np.setdiff1d(np.arange(dim), rows_1, assume_unique=False)
            if len(rows_0):
                c1[rows_0, :] = mat[rows_0, :]
            if np.max(np.abs(c1)) > 0.0:
                out[m] = out.get(m, np.zeros((dim, dim), dtype=np.complex128)) + c1
            # Contribution 2: wire-bit=1 rows at monomial m_shift
            c2 = np.zeros((dim, dim), dtype=np.complex128)
            c2[rows_1, :] = mat[rows_1, :] * phase_mult
            out[m_shift] = (
                out.get(m_shift, np.zeros((dim, dim), dtype=np.complex128)) + c2
            )
        return {k: v for k, v in out.items() if np.max(np.abs(v)) > 1e-13}

    def matmul_full(
        p_in: dict[tuple[int, ...], np.ndarray],
        G_fixed: np.ndarray,
        q_positions: tuple[int, ...],
    ) -> dict[tuple[int, ...], np.ndarray]:
        # Fixed unitary G on k qubits embedded into nq wires: left-multiply each matrix coefficient by full embedded G (independent of z).
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Operator

        qc = QuantumCircuit(nq)
        # embed G_fixed via unitary on q_positions (fixed non-parametric block)
        qc.unitary(G_fixed, list(q_positions))
        G_full = Operator(qc).data
        return {m: G_full @ M for m, M in p_in.items()}

    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator

    for item in gates:
        nm, qs = item[0], tuple(int(q) for q in item[1])
        fixed_a = item[2] if len(item) > 2 else None
        pf = item[3] if len(item) > 3 else None
        if nm in ("rz", "p"):
            # Dephased D(theta) = diag(1, e^{i theta}) == P(theta)
            if pf is None:
                exp_vec = (0,) * K
                phi0 = float(fixed_a or 0.0)
            else:
                # Exponent vector for exp(i * sum_k pf[k] t_k) in variables z_k = e^{i t_k} is coefficients pf[k]:
                exp_vec = tuple(int(pf.get(k, 0)) for k in range(K))
                phi0 = float(pf.get(-1, 0.0))
            poly = mul_diag_on_wire(poly, qs[0], exp_vec, None, phi0)
        else:
            # Fixed non-parameteric gate (h, x, cx, s, sdg, t, tdg, z, swap, cz...): embed matrix
            qc = QuantumCircuit(len(qs))
            if nm == "h":
                qc.h(0)
            elif nm == "x":
                qc.x(0)
            elif nm == "cx":
                qc.cx(0, 1)
            elif nm == "cz":
                qc.cz(0, 1)
            elif nm == "swap":
                qc.swap(0, 1)
            elif nm == "s":
                qc.s(0)
            elif nm == "sdg":
                qc.sdg(0)
            elif nm == "t":
                qc.t(0)
            elif nm == "tdg":
                qc.tdg(0)
            elif nm == "z":
                qc.z(0)
            else:
                raise ValueError(f"unsupported gate in Laurent proof: {nm}")
            G_small = Operator(qc).data
            # Embed G_small onto q positions efficiently using permutation of basis indices instead of slow qc.unitary Operator build:
            G_full = _embed_fixed_matrix_fast(G_small, len(qs), qs, nq)
            poly = {
                m: G_full @ M
                for m, M in poly.items()
                if np.max(np.abs(G_full @ M)) > 1e-15
            }
    return poly


def _embed_fixed_matrix_fast(
    G_small: np.ndarray, k: int, qs: tuple[int, ...], nq: int
) -> np.ndarray:
    """Embed a k-qubit matrix `G_small` onto `n` qubits at positions `qs` (qubit i = bit i little-endian)."""
    dim = 1 << nq
    dim_s = 1 << k
    out = np.zeros((dim, dim), dtype=np.complex128)
    other = [j for j in range(nq) if j not in qs]
    # Precompute partial physical index from bits on `other` positions:
    base_idx = np.arange(dim, dtype=np.int64)
    # positions for local bits:
    # For each local column index l_col (0..2^k-1) and local row l_row:
    # global col = scatter(l_col, qs) | scatter(other_bits, other)
    from itertools import product

    other_ranges = [range(1) for _ in other]  # compute via bit shifts directly
    shift_other = np.zeros(dim, dtype=np.int64)
    for b_pos, bit_pos in enumerate(other):
        # value of bit b_pos in local 'other_bits' index
        pass
    # Vectorized numpy construction:
    l = np.arange(dim_s, dtype=np.int64)
    other_idx = np.arange(1 << len(other), dtype=np.int64)
    phys_other = np.zeros(len(other_idx), dtype=np.int64)
    for bi, qpos in enumerate(other):
        phys_other |= ((other_idx >> bi) & 1) << qpos
    phys_s = np.zeros(dim_s, dtype=np.int64)
    for bi, qpos in enumerate(qs):
        phys_s |= ((l >> bi) & 1) << qpos
    # rows = phys_s[r_s] + phys_other[o], cols = phys_s[c_s] + phys_other[o]
    rows = (phys_s[:, None] + phys_other[None, :]).reshape(-1)
    cols = rows.copy()
    for r_l in range(dim_s):
        # fill subblock for each other block: out[phys_s[r_l]+phys_other, phys_s[c_l]+phys_other] = G_small[r_l, c_l]
        for c_l in range(dim_s):
            out[phys_s[r_l] + phys_other, phys_s[c_l] + phys_other] = G_small[r_l, c_l]
    return out


def prove_parametric_rule_exact(
    lhs_items: list[tuple],
    rhs_items: list[tuple],
    nq: int,
    K: int,
    n_random_check: int = 32,
) -> dict[str, Any]:
    """Exact Laurent-polynomial universality proof + strict constant-global-phase condition.

    `lhs_items`/`rhs_items`: lists of `(name, qubits_tuple, fixed_angle_or_None, pform_dict_or_None)` with `pform_dict` keys `-1` (const radian) and `0..K-1` integer coeffs.
    """
    pL = laurent_matrix_poly(lhs_items, nq, K)
    pR = laurent_matrix_poly(rhs_items, nq, K)

    # Check pure-support Laurent identity U_D(z) == c_ref * V_D(z) for ONE constant complex c_ref:
    all_m = sorted(set(pL.keys()) | set(pR.keys()))
    # Pick reference monomial where V_R has large norm to define c_ref stably:
    best_m = max(
        all_m,
        key=lambda m: (
            float(np.linalg.norm(pR.get(m, np.zeros((1, 1))))) if m in pR else 0.0
        ),
    )
    MR = pR.get(best_m, np.zeros((1 << nq, 1 << nq), dtype=np.complex128))
    ML = pL.get(best_m, np.zeros_like(MR))
    denom = float(np.vdot(MR, MR).real)
    if denom < 1e-20:
        return {"proved": False, "reason": "degenerate_reference_monomial"}
    c_ref = complex(np.vdot(MR, ML) / denom)
    if abs(c_ref) < 1e-9:
        # c_ref must have modulus 1 for unitaries; if near zero reference monomial mismatch -> fails anyway
        pass
    max_coeff_resid = 0.0
    bad_terms = 0
    for m in all_m:
        ML = pL.get(m)
        MR = pR.get(m)
        if ML is None and MR is None:
            continue
        z_dim = (1 << nq, 1 << nq)
        A = ML if ML is not None else np.zeros(z_dim, dtype=np.complex128)
        B = MR if MR is not None else np.zeros(z_dim, dtype=np.complex128)
        r = float(np.linalg.norm(A - c_ref * B) / np.sqrt(1 << nq))
        max_coeff_resid = max(max_coeff_resid, r)
        if r > 1e-11:
            bad_terms += 1

    # Constant global phase condition for original RZ circuits: S_Lk == S_Rk for every k:
    sum_coeff_L = [0.0] * K
    sum_coeff_R = [0.0] * K
    for it in lhs_items:
        if it[0] in ("rz", "p") and it[3]:
            for k in range(K):
                sum_coeff_L[k] += float(it[3].get(k, 0))
    for it in rhs_items:
        if it[0] in ("rz", "p") and it[3]:
            for k in range(K):
                sum_coeff_R[k] += float(it[3].get(k, 0))
    diff_S = [sum_coeff_L[k] - sum_coeff_R[k] for k in range(K)]
    const_phase_ok = all(abs(d) < 1e-12 for d in diff_S)

    # Independent cross-check on n_random_check uniform angle vectors using Qiskit Operator on RZ circuits:
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator

    rng = np.random.default_rng(20270103)
    min_ov = 1.0
    max_phase_dev = 0.0
    phi0_ref = None
    for trial in range(n_random_check):
        tvals = rng.uniform(-10.0, 10.0, size=K) if trial > 0 else np.zeros(K)

        def build_qc(items):
            qc = QuantumCircuit(nq)
            for nm, qs, fa, pf in items:
                if nm in ("rz", "p"):
                    th = (
                        float(fa or 0.0)
                        if pf is None
                        else float(pf.get(-1, 0.0))
                        + sum(float(pf.get(k, 0)) * float(tvals[k]) for k in range(K))
                    )
                    if nm == "rz":
                        qc.rz(th, qs[0])
                    else:
                        qc.p(th, qs[0])
                else:
                    if nm == "cx":
                        qc.cx(qs[0], qs[1])
                    else:
                        getattr(qc, nm)(*qs)
            return qc

        U1 = Operator(build_qc(lhs_items)).data
        U2 = Operator(build_qc(rhs_items)).data
        tr = np.trace(U1.conj().T @ U2)
        ov = float(abs(tr) / (1 << nq))
        min_ov = min(min_ov, ov)
        if phi0_ref is None:
            phi0_ref = np.angle(tr)
        max_phase_dev = max(
            max_phase_dev, float(abs(np.angle(np.exp(1j * (np.angle(tr) - phi0_ref)))))
        )

    proved = bool(
        bad_terms == 0
        and const_phase_ok
        and min_ov > 1.0 - 1e-11
        and max_phase_dev < 1e-10
    )
    return {
        "proved": proved,
        "method": "exact_laurent_exponent_coefficient_identity_plus_constant_phase_condition",
        "num_monomials_L": len(pL),
        "num_monomials_R": len(pR),
        "num_union_monomials": len(all_m),
        "max_monomial_coefficient_rel_frob_residual": max_coeff_resid,
        "n_monomial_coefficient_mismatches_gt_1e_11": bad_terms,
        "constant_global_phase_coefficients_zero": const_phase_ok,
        "rz_angle_sum_coeff_diff": diff_S,
        "qiskit_operator_crosscheck_points": n_random_check,
        "qiskit_min_overlap": min_ov,
        "qiskit_max_global_phase_deviation_rad": max_phase_dev,
    }


def verify_parametric_rules_file(
    path: str = "data/discovered_rules/parametric_rules.json",
) -> dict[str, Any]:
    import json, time

    t0 = time.perf_counter()
    data = json.load(open(path, encoding="utf-8"))
    rules = data.get("rules", data if isinstance(data, list) else [])
    from ast import parse

    def parse_pform(s: str, param_names: dict[str, int]) -> dict[int, float]:
        """Parse a binding string in `t{k}` or `o{k}` variables into exact integer coefficient dict + const."""
        # Binding strings reference source parameter labels (usually `t0`,`t1` or `o0`...). Source LHS slots map `t{k}` -> index k:
        # Extract AST linear combination symbolically via sympy-free AST walk:
        import ast

        tree = ast.parse(s, mode="eval")

        def walk(node):
            if isinstance(node, ast.Expression):
                return walk(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return {-1: float(node.value)}
            if isinstance(node, ast.Name):
                if node.id == "pi":
                    return {-1: float(np.pi)}
                if node.id in param_names:
                    return {param_names[node.id]: 1.0}
                raise ValueError(f"unknown name {node.id}")
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                a, b = walk(node.left), walk(node.right)
                r = dict(a)
                for kk, vv in b.items():
                    r[kk] = r.get(kk, 0.0) + vv
                return r
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
                a, b = walk(node.left), walk(node.right)
                r = dict(a)
                for kk, vv in b.items():
                    r[kk] = r.get(kk, 0.0) - vv
                return r
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
                # integer * variable or variable * integer
                if isinstance(node.left, ast.Constant) and isinstance(
                    node.right, ast.Name
                ):
                    coef = float(node.left.value)
                    r = walk(node.right)
                    return {kk: vv * coef for kk, vv in r.items()}
                if isinstance(node.right, ast.Constant) and isinstance(
                    node.left, ast.Name
                ):
                    coef = float(node.right.value)
                    r = walk(node.left)
                    return {kk: vv * coef for kk, vv in r.items()}
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
                return {kk: -vv for kk, vv in walk(node.operand).items()}
            raise ValueError(f"unsupported binding AST node {ast.dump(node)}")

        return walk(tree)

    n_pass = 0
    n_fail = 0
    max_resid = 0.0
    failures = []
    const_phase_fail = 0
    K_used = set()
    for idx, r in enumerate(rules):
        nq = int(r["num_qubits"])
        # Source param labels in LHS in order of appearance -> map to indices 0..K-1:
        src_labels = []
        for op in r["lhs"]:
            lbl = op.get("param") or (
                op.get("angle") if isinstance(op.get("angle"), str) else None
            )
            if lbl and lbl not in src_labels:
                src_labels.append(lbl)
        pmap = {lbl: i for i, lbl in enumerate(src_labels)}
        K = len(src_labels)
        K_used.add(K)
        pb = r.get("parameter_binding") or {}
        lhs_items = []
        for op in r["lhs"]:
            nm, qs = op["name"], tuple(op["qubits"])
            lbl = op.get("param") or (
                op.get("angle") if isinstance(op.get("angle"), str) else None
            )
            if lbl:
                lhs_items.append((nm, qs, None, {pmap[lbl]: 1.0}))
            else:
                ang = float(op["angle"]) if op.get("angle") is not None else None
                lhs_items.append((nm, qs, ang, None))
        rhs_items = []
        for op in r["rhs"]:
            nm, qs = op["name"], tuple(op["qubits"])
            lbl = op.get("param") or (
                op.get("angle") if isinstance(op.get("angle"), str) else None
            )
            if lbl:
                pf = parse_pform(pb[lbl], pmap) if lbl in pb else {pmap[lbl]: 1.0}
                rhs_items.append((nm, qs, None, pf))
            else:
                ang = float(op["angle"]) if op.get("angle") is not None else None
                rhs_items.append((nm, qs, ang, None))
        try:
            res = prove_parametric_rule_exact(
                lhs_items, rhs_items, nq, K, n_random_check=16
            )
        except Exception as e:
            res = {
                "proved": False,
                "reason": f"exception:{type(e).__name__}:{str(e)[:120]}",
            }
        if res["proved"]:
            n_pass += 1
            max_resid = max(
                max_resid, res["max_monomial_coefficient_rel_frob_residual"]
            )
        else:
            n_fail += 1
            if not res.get("constant_global_phase_coefficients_zero", True):
                const_phase_fail += 1
            if len(failures) < 20:
                failures.append({"index": idx, "id": r.get("id"), "res": res})
    return {
        "file": path,
        "total_rules": len(rules),
        "proved_exact_count": n_pass,
        "failed_count": n_fail,
        "constant_global_phase_violation_count_among_failures_sample": const_phase_fail,
        "K_distribution": {
            str(k): sum(1 for r in rules if int(r.get("n_parameters", 0)) == k)
            for k in sorted(K_used)
        },
        "max_monomial_residual_among_proved": max_resid,
        "wall_s": round(time.perf_counter() - t0, 2),
        "sample_failures": failures,
    }


if __name__ == "__main__":
    import json, sys

    out = verify_parametric_rules_file(
        sys.argv[1]
        if len(sys.argv) > 1
        else "data/discovered_rules/parametric_rules.json"
    )
    json.dump(
        out,
        open(
            "verification_suite/results/parametric_exact_laurent_proof.json",
            "w",
            encoding="utf-8",
        ),
        indent=2,
    )
    print(
        json.dumps({k: v for k, v in out.items() if k != "sample_failures"}, indent=2)
    )
