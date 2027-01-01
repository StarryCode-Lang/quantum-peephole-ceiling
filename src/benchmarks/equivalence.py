"""Label- and layout-safe equivalence verification toolbox.

Designed to eliminate the two recurring failure modes of earlier rounds:
  * E141: positional / register-list-order blindness when pytket ``tk_to_qiskit`` reorders
    quantum registers lexicographically (e.g. ``q(7), psi(1)`` becomes ``psi(1), q(7)``).
  * E142: layout blindness on transpiled circuits (ignoring ``initial_layout`` and the
    post-routing permutation ``final_layout``).

Bit / label conventions (verified empirically against Qiskit 2.4.1 ``Operator``):
  * ``qc.qubits`` is the positional order of quantum wires. Wire ``p`` corresponds to bit ``p``
    (little-endian, LSB = wire position 0) in basis integers and in ``Operator(qc)`` basis indices.
  * Each ``Qubit`` object belongs to ``qc.find_bit(q).registers`` as ``(QuantumRegister, index)``.
    Our logical label is ``(reg_name, index)`` (for anonymous/unregistered bits ``("__anon__", pos)``).
  * Different circuits are aligned by the SET of ``(reg_name, index)`` labels (sorted canonically),
    never by raw positional order. If two circuits use different register names, pass ``label_map``
    mapping labels of ``qc_a`` -> corresponding labels of ``qc_b``.
  * ``TranspileLayout`` in Qiskit 2.4 (``routed.layout``):
      - ``lay.initial_index_layout(filter_ancillas=True)`` -> list ``ip`` of length ``orig.num_qubits``
        where ``ip[i]`` is the physical qubit index (position in ``routed.qubits``) holding input
        logical qubit ``orig.qubits[i]`` at t=0.
      - ``lay.final_index_layout(filter_ancillas=True)`` -> list ``fp`` of the same length where
        ``fp[i]`` is the physical qubit index holding logical qubit ``orig.qubits[i]`` at the END
        of ``routed`` (i.e. AFTER routing swaps).
      These two arrays plus little-endian basis-bit mapping reconstruct ``U_logical`` exactly
      (verified on random routing circuits and with negative controls).
"""

from __future__ import annotations

import math
import random
from fractions import Fraction
from typing import Any, Iterable, Optional

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

Label = tuple[str, int]

CFLOW_NAMES = {"if_else", "for_loop", "while_loop", "switch_case"}
IGNORED_NAMES = {"barrier", "delay", "measure", "id"}


class EquivalenceInputError(ValueError):
    """Raised when circuits cannot be compared by the requested exact method."""


class UnsupportedGateError(ValueError):
    """Raised when a gate is outside an exact symbolic checker's supported basis."""


# ---------------------------------------------------------------------------
# Labels and alignment
# ---------------------------------------------------------------------------


def qubit_labels(qc: QuantumCircuit) -> list[Label]:
    """Return logical ``(reg_name, index)`` labels in ``qc.qubits`` positional order."""
    out: list[Label] = []
    for q in qc.qubits:
        f = qc.find_bit(q)
        if f.registers:
            reg, idx = f.registers[0]
            out.append((str(reg.name), int(idx)))
        else:
            out.append(("__anon__", int(f.index)))
    return out


def _validate_unitary_circuit(qc: QuantumCircuit) -> None:
    if qc.parameters:
        raise EquivalenceInputError(
            f"circuit has unbound parameters: {list(qc.parameters)[:5]}"
        )
    for inst in qc.data:
        nm = inst.operation.name
        if nm in CFLOW_NAMES:
            raise EquivalenceInputError(
                f"control-flow instruction not supported in unitary matrix check: {nm}"
            )
        if nm == "reset":
            raise EquivalenceInputError("reset is non-unitary")
        if nm == "measure":
            # Pure terminal measurement is allowed only if caller strips it; default matrix check rejects.
            raise EquivalenceInputError(
                "circuit contains measurement; pass unitary core without measurements"
            )


def canonical_unitary_matrix(
    qc: QuantumCircuit,
    canonical_labels: list[Label],
    inv_label_map: Optional[dict[Label, Label]] = None,
) -> np.ndarray:
    """Compute the dense unitary matrix reordered onto ``canonical_labels`` positions.

    ``inv_label_map`` maps each canonical label (entries of ``canonical_labels``) to THIS circuit's
    own ``(reg_name, index)`` label (default: identity mapping ``clab -> clab``).
    Uses pure numpy gate propagation (cross-checked against Qiskit ``Operator`` in selftests).
    """
    labels = qubit_labels(qc)
    pos_of_label = {lab: i for i, lab in enumerate(labels)}
    if len(pos_of_label) != len(labels):
        raise EquivalenceInputError("duplicate qubit labels in circuit")
    # Map each canonical label to the original wire position in qc.
    orig_pos_for_can: list[int] = []
    for clab in canonical_labels:
        own_lab = inv_label_map.get(clab, clab) if inv_label_map is not None else clab
        if own_lab not in pos_of_label:
            raise EquivalenceInputError(
                f"canonical label {clab} (own label {own_lab}) missing in circuit"
            )
        orig_pos_for_can.append(pos_of_label[own_lab])
    # Map original wire position -> canonical position
    new_pos_of_orig = [0] * len(labels)
    for can_pos, orig_pos in enumerate(orig_pos_for_can):
        new_pos_of_orig[orig_pos] = can_pos

    return _numpy_unitary(qc, len(canonical_labels), new_pos_of_orig)


def _gate_to_matrix(op: Any) -> np.ndarray:
    try:
        m = op.to_matrix()
        if m is not None:
            return np.asarray(m, dtype=np.complex128)
    except Exception:
        pass
    try:
        return np.asarray(Operator(op).data, dtype=np.complex128)
    except Exception as e:
        raise UnsupportedGateError(
            f"cannot obtain unitary matrix for gate {op.name}: {e}"
        ) from e


def _apply_gate_matrix(U: np.ndarray, M: np.ndarray, qpos: list[int]) -> np.ndarray:
    """Left-multiply full matrix ``U`` by ``M`` acting on wire positions ``qpos``.

    Little-endian convention: bit ``j`` of the local gate matrix index corresponds to ``qpos[j]``
    (so ``qpos[0]`` is the least significant bit of local matrix row/col index — matches
    ``CXGate().to_matrix()`` and ``Operator`` on Qiskit 2.4, verified in selftests).
    """
    k = len(qpos)
    dim = U.shape[0]
    if M.shape != (2**k, 2**k):
        raise ValueError(f"gate matrix shape {M.shape} inconsistent with {k} qubits")
    qmask = 0
    for p in qpos:
        qmask |= 1 << p
    all_idx = np.arange(dim, dtype=np.int64)
    src_by_lin: list[np.ndarray] = []
    for l_in in range(2**k):
        mask = np.ones(dim, dtype=bool)
        for j, p in enumerate(qpos):
            bit = (l_in >> j) & 1
            bit_arr = ((all_idx >> p) & 1).astype(np.int64)
            mask &= bit_arr == bit
        src_by_lin.append(all_idx[mask])
    U_next = np.zeros_like(U)
    for l_in in range(2**k):
        src = src_by_lin[l_in]
        for l_out in range(2**k):
            m = M[l_out, l_in]
            if m == 0:
                continue
            # Compute dst indices from src indices by replacing local bits with l_out
            base = src & ~qmask
            offset = 0
            for j, p in enumerate(qpos):
                if (l_out >> j) & 1:
                    offset |= 1 << p
            dst = base | offset
            U_next[dst, :] += m * U[src, :]
    return U_next


def _numpy_unitary(
    qc: QuantumCircuit, n: int, pos_map: Optional[list[int]] = None
) -> np.ndarray:
    """Build dense unitary matrix of ``qc`` via numpy propagation.

    ``pos_map`` maps ``qc`` positional wire index -> output matrix position (default identity).
    """
    dim = 1 << n
    U = np.eye(dim, dtype=np.complex128)
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        qpos = []
        for q in inst.qubits:
            orig_p = qc.find_bit(q).index
            qpos.append(pos_map[orig_p] if pos_map is not None else orig_p)
        if not qpos:
            # 0-qubit operation (rare) — ignore or apply global phase
            continue
        M = _gate_to_matrix(inst.operation)
        U = _apply_gate_matrix(U, M, qpos)
    if qc.global_phase:
        U = np.exp(1j * float(qc.global_phase)) * U
    return U


def unitary_overlap(u1: np.ndarray, u2: np.ndarray) -> float:
    """Global-phase-invariant overlap ``|Tr(U1† U2)| / 2^n``.

    For n<=10 this uses direct numpy matrix multiplication (avoid slow Operator composition).
    Returns a float in [0, 1] (clipped to [0, 1] against tiny float overshoot).
    """
    a = np.asarray(u1, dtype=np.complex128)
    b = np.asarray(u2, dtype=np.complex128)
    if a.shape != b.shape or a.ndim != 2 or a.shape[0] != a.shape[1]:
        raise ValueError(f"unitary_overlap shape mismatch: {a.shape} vs {b.shape}")
    n_dim = a.shape[0]
    if n_dim == 0:
        return 1.0
    ov = abs(np.trace(a.conj().T @ b)) / float(n_dim)
    return float(min(1.0, max(0.0, ov)))


def _active_labels(qc: QuantumCircuit) -> set[Label]:
    labs = qubit_labels(qc)
    active: set[Label] = set()
    for inst in qc.data:
        if inst.operation.name in IGNORED_NAMES:
            continue
        for q in inst.qubits:
            active.add(labs[qc.find_bit(q).index])
    return active


def compare_logical(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    label_map: Optional[dict[Label, Label]] = None,
    tol: float = 1e-8,
    ignore_global_phase: bool = True,
    max_qubits: int = 10,
) -> dict[str, Any]:
    """Detailed label-aligned unitary comparison.

    ``label_map``: optional mapping from labels in ``qc_a`` to corresponding labels in ``qc_b``.
    Only labels touched by non-idle unitary gates need be present in ``qc_b`` if both circuits
    leave all other wires completely untouched (idle wires factor out as identity).
    ``max_qubits`` bounds the number of ACTIVE (non-idle) qubits (must be <= 10 for dense check).
    Returns dict with ``equivalent`` (bool), ``overlap``, ``phase_aligned_frobenius``, ``overlap_naive_positional`` etc.
    """
    _validate_unitary_circuit(qc_a)
    _validate_unitary_circuit(qc_b)

    labs_a = qubit_labels(qc_a)
    labs_b = qubit_labels(qc_b)
    lmap: dict[Label, Label] = label_map or {}

    active_a = _active_labels(qc_a)
    active_b = _active_labels(qc_b)
    # Canonical labels are active labels of qc_a. Require active label support to correspond under label_map;
    # mismatched support means circuits are provably NOT equivalent (return False, do not raise).
    can_labels = sorted(active_a)
    mapped_targets = {lmap.get(l, l) for l in can_labels}
    if lmap:
        missing_in_b = mapped_targets - set(labs_b)
        if missing_in_b or active_b != mapped_targets:
            return {
                "equivalent": False,
                "overlap": 0.0,
                "phase_aligned_frobenius": None,
                "n_compared_qubits": len(can_labels),
                "canonical_labels": can_labels,
                "overlap_naive_positional": None,
                "reason": "active_label_or_label_map_mismatch",
            }
    else:
        if (can_labels and (set(can_labels) - set(labs_b))) or active_b != set(
            can_labels
        ):
            return {
                "equivalent": False,
                "overlap": 0.0,
                "phase_aligned_frobenius": None,
                "n_compared_qubits": len(can_labels),
                "canonical_labels": can_labels,
                "overlap_naive_positional": None,
                "reason": "active_label_support_mismatch",
            }

    n = len(can_labels)
    if n == 0:
        # Both circuits are identity up to global phase on all wires; check global phase consistency only if requested.
        gp_a, gp_b = float(qc_a.global_phase), float(qc_b.global_phase)
        gp_diff = (
            abs((gp_a - gp_b + math.pi) % (2 * math.pi) - math.pi)
            if ignore_global_phase is False
            else 0.0
        )
        return {
            "equivalent": True if ignore_global_phase else gp_diff <= tol,
            "overlap": 1.0,
            "phase_aligned_frobenius": 0.0,
            "n_compared_qubits": 0,
            "canonical_labels": [],
            "overlap_naive_positional": 1.0,
        }
    if n > max_qubits:
        raise EquivalenceInputError(
            f"active qubit count {n} exceeds max_qubits={max_qubits}"
        )

    # Map from canonical label (label in qc_a) to qc_b's own label: that is lmap itself.
    U_a = canonical_unitary_matrix(qc_a, can_labels)
    U_b = canonical_unitary_matrix(
        qc_b, can_labels, inv_label_map=lmap if lmap else None
    )

    # Naive position-blind overlap on positional order (only defined when same num_qubits).
    ov_posblind = None
    if qc_a.num_qubits == qc_b.num_qubits and qc_a.num_qubits <= max_qubits:
        try:
            U_a_raw = _numpy_unitary(qc_a, qc_a.num_qubits)
            U_b_raw = _numpy_unitary(qc_b, qc_b.num_qubits)
            ov_posblind = unitary_overlap(U_a_raw, U_b_raw)
        except Exception:
            ov_posblind = None

    if ignore_global_phase:
        # Align global phase of B to A using trace of U_a^dag U_b.
        phase_angle = np.angle(np.trace(U_a.conj().T @ U_b))
        U_b_al = np.exp(-1j * phase_angle) * U_b
    else:
        U_b_al = U_b
    frob = float(np.linalg.norm(U_a - U_b_al))
    # Exact overlap = 1 - ||U_a - U_b_al||_F^2 / (2N) (for unitaries, when global phase aligned)
    ov = (
        unitary_overlap(U_a, U_b)
        if ignore_global_phase
        else float(abs(np.trace(U_a.conj().T @ U_b)) / (2**n))
    )
    equiv = (frob <= max(tol, 1e-12)) and (ov >= 1.0 - max(tol, 1e-12))
    return {
        "equivalent": bool(equiv),
        "overlap": float(ov),
        "phase_aligned_frobenius": frob,
        "n_compared_qubits": n,
        "canonical_labels": can_labels,
        "overlap_naive_positional": ov_posblind,
    }


def check_logical_equivalence(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    label_map: Optional[dict[Label, Label]] = None,
    tol: float = 1e-8,
    ignore_global_phase: bool = True,
    max_qubits: int = 10,
) -> bool:
    """True iff ``qc_a`` and ``qc_b`` are unitarily equivalent under ``(reg_name, index)`` labels.

    Uses ``label_map`` mapping labels of ``qc_a`` -> labels of ``qc_b`` when register names differ.
    Only active (gate-touched) qubits are included in the dense check, so circuits on 50+ wires
    with <=10 active qubits are still verifiable. Default tolerance ``tol=1e-8``.
    """
    return bool(
        compare_logical(
            qc_a,
            qc_b,
            label_map=label_map,
            tol=tol,
            ignore_global_phase=ignore_global_phase,
            max_qubits=max_qubits,
        )["equivalent"]
    )


# ---------------------------------------------------------------------------
# Routed equivalence
# ---------------------------------------------------------------------------


def extract_layout_indices(routed: QuantumCircuit) -> tuple[list[int], list[int]]:
    """Extract ``(initial_index_layout, final_index_layout)`` from ``routed.layout``.

    Qiskit 2.4: ``routed.layout`` is a ``TranspileLayout`` (can be ``None`` if routing/layout
    passes were disabled). Raises ``EquivalenceInputError`` if unavailable.
    """
    lay = getattr(routed, "layout", None)
    if lay is None:
        raise EquivalenceInputError(
            "routed circuit has no .layout TranspileLayout; pass layout_info explicitly"
        )
    ip = list(lay.initial_index_layout(filter_ancillas=True))
    fp = list(lay.final_index_layout(filter_ancillas=True))
    return [int(x) for x in ip], [int(x) for x in fp]


def _parse_layout_info(
    routed: QuantumCircuit, layout_info: Any
) -> tuple[list[int], list[int]]:
    if layout_info is None:
        return extract_layout_indices(routed)
    if isinstance(layout_info, dict):
        if "ip" in layout_info and "fp" in layout_info:
            return [int(x) for x in layout_info["ip"]], [
                int(x) for x in layout_info["fp"]
            ]
        if "initial_index_layout" in layout_info:
            ip = layout_info["initial_index_layout"]
            fp = layout_info.get("final_index_layout", ip)
            return [int(x) for x in ip], [int(x) for x in fp]
        if "initial_layout" in layout_info and isinstance(
            layout_info["initial_layout"], (list, tuple)
        ):
            ip = layout_info["initial_layout"]
            fp = layout_info.get("final_layout", ip)
            if isinstance(fp, (list, tuple)):
                return [int(x) for x in ip], [int(x) for x in fp]
    # TranspileLayout object
    if hasattr(layout_info, "initial_index_layout"):
        ip = layout_info.initial_index_layout(filter_ancillas=True)
        fp = layout_info.final_index_layout(filter_ancillas=True)
        return [int(x) for x in ip], [int(x) for x in fp]
    raise EquivalenceInputError(f"unsupported layout_info type: {type(layout_info)}")


def check_routed_equivalence(
    orig: QuantumCircuit,
    routed: QuantumCircuit,
    layout_info: Any = None,
    coupling_map: Optional[Any] = None,
    tol: float = 1e-8,
    max_qubits: int = 10,
    return_details: bool = False,
) -> Any:
    """Check equivalence of a transpiled/routed circuit ``routed`` against logical ``orig``.

    ``layout_info`` may be ``None`` (read ``routed.layout``), a ``TranspileLayout`` object, or a
    dict with ``ip``/``fp`` (or ``initial_index_layout``/``final_index_layout``) physical indices.
    Requires ``orig`` pure unitary and ``n_phys`` of ``routed`` <= ``max_qubits`` (default 10).

    Also verifies coupling constraints if ``coupling_map`` (Qiskit ``CouplingMap`` or edge list)
    is supplied: every 2-qubit gate's qubit tuple (or its reverse) must be an allowed coupling edge
    (note: for native directed gates like ``ecr``, ``transpile(target=...)`` enforces direction;
    we check directed edges for non-symmetric native 2q gates and undirected for cx/swap).
    """
    _validate_unitary_circuit(orig)
    for inst in routed.data:
        if inst.operation.name in CFLOW_NAMES or inst.operation.name in (
            "measure",
            "reset",
        ):
            raise EquivalenceInputError(
                f"routed circuit contains non-unitary instruction {inst.operation.name}"
            )

    ip, fp = _parse_layout_info(routed, layout_info)
    n_log = orig.num_qubits
    n_phys = routed.num_qubits
    if len(ip) != n_log or len(fp) != n_log:
        raise EquivalenceInputError(
            f"layout index lengths ip={len(ip)}, fp={len(fp)} != orig.num_qubits={n_log}"
        )
    if n_phys > max_qubits:
        raise EquivalenceInputError(
            f"routed physical qubit count {n_phys} exceeds max_qubits={max_qubits}"
        )
    if len(set(ip)) != n_log or len(set(fp)) != n_log:
        raise EquivalenceInputError("initial or final layout is not injective")
    if any(p < 0 or p >= n_phys for p in ip + fp):
        raise EquivalenceInputError(
            f"layout indices out of range for n_phys={n_phys}: ip={ip}, fp={fp}"
        )

    U_r = _numpy_unitary(routed, n_phys)
    # Map logical basis states back to logical wires using ip (input) and fp (final output).
    p_out_list = []
    for b_log in range(1 << n_log):
        p_out = 0
        for i in range(n_log):
            if (b_log >> i) & 1:
                p_out |= 1 << fp[i]
        p_out_list.append(p_out)
    p_in_list = []
    for b_in in range(1 << n_log):
        p_in = 0
        for i in range(n_log):
            if (b_in >> i) & 1:
                p_in |= 1 << ip[i]
        p_in_list.append(p_in)

    rows_idx = np.array(p_out_list, dtype=np.int64)
    cols_idx = np.array(p_in_list, dtype=np.int64)
    U_back = U_r[rows_idx[:, None], cols_idx[None, :]]

    U_o = _numpy_unitary(orig, n_log)
    ov = unitary_overlap(U_o, U_back)
    phase_angle = np.angle(np.trace(U_o.conj().T @ U_back))
    U_back_al = np.exp(-1j * phase_angle) * U_back
    frob = float(np.linalg.norm(U_o - U_back_al))

    # Diagnostic: what if final routing permutation were ignored (use ip on output too)?
    rows_ip = []
    for b_log in range(1 << n_log):
        r_ip = 0
        for i in range(n_log):
            if (b_log >> i) & 1:
                r_ip |= 1 << ip[i]
        rows_ip.append(r_ip)
    U_ignore_fp = U_r[np.array(rows_ip, dtype=np.int64)[:, None], cols_idx[None, :]]
    ov_ignore_fp = unitary_overlap(U_o, U_ignore_fp)

    map_ok = None
    if coupling_map is not None:
        edges = set()
        if hasattr(coupling_map, "get_edges"):
            edges = {tuple(e) for e in coupling_map.get_edges()}
        else:
            edges = {tuple(e) for e in coupling_map}
        und_edges = {(min(u, v), max(u, v)) for u, v in edges}
        map_ok = True
        for inst in routed.data:
            if len(inst.qubits) == 2 and inst.operation.name != "barrier":
                a, b = (
                    routed.find_bit(inst.qubits[0]).index,
                    routed.find_bit(inst.qubits[1]).index,
                )
                if inst.operation.name in ("cx", "ecr"):
                    # Directed native gate must lie on the exact directed coupling edge (never accept reversed edge)
                    if (a, b) not in edges:
                        map_ok = False
                else:
                    if (min(a, b), max(a, b)) not in und_edges:
                        map_ok = False

    unitary_ok = (frob <= max(tol, 1e-12)) and (ov >= 1.0 - max(tol, 1e-12))
    ok = unitary_ok and (bool(map_ok) if map_ok is not None else True)
    details = {
        "equivalent": bool(ok),
        "unitary_ok": bool(unitary_ok),
        "map_ok": map_ok,
        "overlap": float(ov),
        "phase_aligned_frobenius": frob,
        "overlap_if_final_layout_ignored": float(ov_ignore_fp),
        "ip": ip,
        "fp": fp,
        "n_log": n_log,
        "n_phys": n_phys,
    }
    return details if return_details else ok


# ---------------------------------------------------------------------------
# Exact Phase Polynomial + GF(2) affine equivalence (Amy–Maslov–Mosca)
# ---------------------------------------------------------------------------

# Supported exact phase-polynomial gates: diagonal phase gates act only on current parity y_q.
# For phase gate adding r (in units of pi) to angle when y_q == 1:
#   v = P.x XOR b_q, angle_in_pi(v) = r * v = r * (b_q + (1-2*b_q)*(P.x)) in Z_2 sense:
#   since x in {0,1}, v = b_q when P.x=0 and v = 1-b_q when P.x=1 -> linear interpolation:
#   angle_pi(x) = r*b_q + r*(1 - 2*b_q) * (P.x mod 2) = r*b_q + (-1)^{b_q} * r * parity(mask, x).
# Exact and valid for all P (including P==0 if handled directly as constant r*b_q + r*(1-2b_q)*0? Careful:
# when P==0, parity(mask,x)=0 always, and v = b_q always, so angle = r*b_q, which matches formula with P==0 term dropped!).
_ANGLE_PI_MAP = {
    "s": Fraction(1, 2),
    "sdg": Fraction(-1, 2),
    "t": Fraction(1, 4),
    "tdg": Fraction(-1, 4),
    "z": Fraction(1, 1),
}
RZ_NAMES = {"rz", "p", "phase", "u1"}


def _to_pi_fraction(angle_rad: Any, max_den: int = 2**24) -> Fraction:
    """Strict bit-exact rational multiple of pi (in units of pi).

    Never approximates with ``limit_denominator`` without residual check: returns ``p/q`` ONLY
    when the float angle is bit-identical to a standard reconstruction ``(p*pi)/q`` etc. with
    denominator <= max_den. Otherwise raises ``UnsupportedGateError`` (no silent merging of
    angles such as pi + 1e-9 with pi). General float angles are handled exactly in radians via
    ``Fraction.from_float`` by :class:`PhasePolyResult`.
    """
    a = float(angle_rad)
    if not math.isfinite(a):
        raise UnsupportedGateError(f"non-finite angle {angle_rad}")
    if a == 0.0:
        return Fraction(0)
    bound = min(int(max_den), 100000)
    val = a / math.pi
    cand = Fraction(val).limit_denominator(bound)
    for num, den in ((cand.numerator, cand.denominator), (round(val), 1)):
        if den == 0 or den > bound:
            continue
        f = Fraction(num, den)
        recon = ((num * math.pi) / den, math.pi * (num / den), (math.pi / den) * num)
        if any(a == r for r in recon):
            return f
    raise UnsupportedGateError(
        f"angle {angle_rad} is not bit-exactly a rational multiple of pi (use exact radian phase tracking)"
    )


def _exact_angle_rad(angle_rad: Any) -> Fraction:
    """Exact binary64 angle value as a dyadic Fraction of radians (zero rounding/merging)."""
    a = float(angle_rad)
    if not math.isfinite(a):
        raise UnsupportedGateError(f"non-finite angle {angle_rad}")
    return Fraction.from_float(a)


class PhasePolyResult:
    """Symbolic phase-polynomial + GF(2) affine representation of a Hadamard-free circuit.

    Phase in radians for basis integer ``x`` is
      ``pi * (const_pi + sum terms[m] * parity(m, x)) + (const_val + sum val_terms[m] * parity(m, x))``,
    where ``terms``/``const_pi`` hold exact Fraction coefficients of mathematical pi (mod 2)
    from fixed gates z/s/sdg/t/tdg, and ``val_terms``/``const_val`` hold exact dyadic rational
    radian coefficients (``Fraction.from_float(angle)``) from rz/p/phase/u1 and global_phase.
    Zero floating-point rounding or rational approximation is used in comparisons.
    """

    def __init__(self, n: int):
        self.n = int(n)
        self.rows: list[int] = [1 << i for i in range(self.n)]
        self.offsets: list[int] = [0] * self.n
        self.terms: dict[int, Fraction] = {}
        self.const_pi: Fraction = Fraction(0)
        self.val_terms: dict[int, Fraction] = {}
        self.const_val: Fraction = Fraction(0)

    def _add_phase(self, mask: int, r: Fraction) -> None:
        # Add phase r * pi * P(mask, x) (pi-units coefficient, mod 2).
        if mask == 0:
            return
        val = (self.terms.get(mask, Fraction(0)) + r) % 2
        if val == 0:
            self.terms.pop(mask, None)
        else:
            self.terms[mask] = val

    def _add_val_phase(self, mask: int, coeff: Fraction) -> None:
        if mask == 0:
            return
        val = self.val_terms.get(mask, Fraction(0)) + coeff
        if val == 0:
            self.val_terms.pop(mask, None)
        else:
            self.val_terms[mask] = val

    def simulate_gate(
        self, name: str, qpos: list[int], params: Iterable[Any], max_den: int
    ) -> None:
        nm = name
        if nm in ("barrier", "delay", "id"):
            return
        if nm in CFLOW_NAMES or nm in ("measure", "reset"):
            raise UnsupportedGateError(
                f"non-unitary or control-flow gate {nm} in phase polynomial simulator"
            )
        if nm == "x":
            q = qpos[0]
            self.offsets[q] ^= 1
            return
        if nm == "cx":
            c, t = qpos[0], qpos[1]
            self.rows[t] ^= self.rows[c]
            self.offsets[t] ^= self.offsets[c]
            return
        if nm == "swap":
            a, b = qpos[0], qpos[1]
            self.rows[a], self.rows[b] = self.rows[b], self.rows[a]
            self.offsets[a], self.offsets[b] = self.offsets[b], self.offsets[a]
            return
        if nm in _ANGLE_PI_MAP:
            r = _ANGLE_PI_MAP[nm]
            mask, b = self.rows[qpos[0]], self.offsets[qpos[0]]
            self.const_pi = (self.const_pi + r * b) % 2
            self._add_phase(mask, r if b == 0 else -r)
            return
        if nm in RZ_NAMES:
            plist = list(params)
            if not plist:
                raise UnsupportedGateError(f"{nm} missing angle parameter")
            theta = _exact_angle_rad(plist[0])
            mask, b = self.rows[qpos[0]], self.offsets[qpos[0]]
            if nm in ("p", "phase", "u1"):
                # P(theta) = diag(1, exp(i theta)): phase = theta * v, v = L_q(x)
                self.const_val += theta * b
                self._add_val_phase(mask, theta if b == 0 else -theta)
            else:
                # rz(theta) = diag(e^{-i theta/2}, e^{+i theta/2}) -> phase = theta*(v - 1/2)
                self.const_val += theta * (b - Fraction(1, 2))
                self._add_val_phase(mask, theta if b == 0 else -theta)
            return
        raise UnsupportedGateError(
            f"unsupported gate for exact phase polynomial simulation: {nm}"
        )


_SUPPORTED_PHASE_GATES = {
    "x",
    "cx",
    "swap",
    "rz",
    "p",
    "phase",
    "u1",
    "s",
    "sdg",
    "t",
    "tdg",
    "z",
    "id",
    "barrier",
    "delay",
}


def _simulate_instruction_recursive(
    res: PhasePolyResult, op: Any, qpos: list[int], max_den: int, depth: int
) -> None:
    nm = op.name
    if nm in _SUPPORTED_PHASE_GATES:
        res.simulate_gate(nm, qpos, op.params, max_den)
        return
    if nm in CFLOW_NAMES or nm in ("measure", "reset"):
        raise UnsupportedGateError(
            f"non-unitary or control-flow instruction {nm} in phase polynomial simulator"
        )
    # Recursively inline composite gates / instructions (e.g. custom subcircuit blocks)
    definition = getattr(op, "definition", None)
    if definition is not None and depth < 16:
        if definition.global_phase:
            res.const_val += _exact_angle_rad(definition.global_phase)
        def_qubits = list(definition.qubits)
        for sub_inst in definition.data:
            sub_local = [definition.find_bit(q).index for q in sub_inst.qubits]
            sub_qpos = [qpos[lp] for lp in sub_local]
            _simulate_instruction_recursive(
                res, sub_inst.operation, sub_qpos, max_den, depth + 1
            )
        return
    raise UnsupportedGateError(
        f"unsupported gate for exact phase polynomial simulation: {nm}"
    )


def simulate_phase_polynomial(
    qc: QuantumCircuit, max_den: int = 2**24
) -> PhasePolyResult:
    """Simulate ``qc`` exactly into ``PhasePolyResult`` (supports N in the hundreds/thousands).

    Supported gates: ``x, cx, swap, rz, s, sdg, z, t, tdg, p/phase`` plus ``id/barrier/delay``;
    composite blocks whose definitions contain only supported gates are recursively inlined.
    """
    if qc.parameters:
        raise EquivalenceInputError(
            f"circuit has unbound parameters: {list(qc.parameters)[:5]}"
        )
    res = PhasePolyResult(qc.num_qubits)
    # Position order: qc.qubits positional index p corresponds to logical wire p (little-endian).
    if qc.global_phase:
        res.const_val += _exact_angle_rad(qc.global_phase)
    for inst in qc.data:
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        _simulate_instruction_recursive(res, inst.operation, qpos, max_den, depth=0)
    return res


def phase_polynomial_unitary(res: PhasePolyResult) -> np.ndarray:
    """Materialize dense unitary of a ``PhasePolyResult`` (for small N cross-checks only)."""
    n = res.n
    if n > 10:
        raise ValueError("dense phase polynomial unitary restricted to n<=10")
    dim = 1 << n
    U = np.zeros((dim, dim), dtype=np.complex128)
    for x in range(dim):
        y = 0
        for i in range(n):
            v = ((res.rows[i] & x).bit_count() % 2) ^ res.offsets[i]
            if v:
                y |= 1 << i
        phi_frac = res.const_pi
        for m, c_frac in res.terms.items():
            if (m & x).bit_count() & 1:
                phi_frac += c_frac
        phi_frac = phi_frac % 2
        phi_val = res.const_val
        for m, c_val in res.val_terms.items():
            if (m & x).bit_count() & 1:
                phi_val += c_val
        U[y, x] = np.exp(1j * (math.pi * float(phi_frac) + float(phi_val)))
    return U


def compare_phase_polynomial(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    mod_phase: bool = True,
    max_den: int = 2**24,
    raise_on_unsupported: bool = True,
) -> dict[str, Any]:
    """Exact symbolic equivalence report via phase polynomial + GF(2) affine map.

    Necessary and sufficient condition for exact operator equality on the supported domain:
      1. Final affine maps identical: ``rows[i]`` and ``offsets[i]`` equal for every wire ``i``.
      2. Fixed algebraic pi-part coefficients on every ``mask != 0`` equal mod 2, and exact
         dyadic radian coefficients (``Fraction.from_float(angle)``) equal EXACTLY (no mod, no
         rounding — since for rational a, b, ``pi*a + b = 2*pi*k`` iff ``b=0`` and ``a`` even).
      3. If ``mod_phase=False``, also constant terms ``const_pi`` (mod 2) and ``const_val``
         (exact) equal; if ``mod_phase=True``, global phase difference is ignored.
    """
    try:
        sa = simulate_phase_polynomial(qc_a, max_den=max_den)
        sb = simulate_phase_polynomial(qc_b, max_den=max_den)
    except UnsupportedGateError as e:
        if raise_on_unsupported:
            raise
        return {"equivalent": False, "unsupported": True, "reason": str(e)}

    if sa.n != sb.n:
        return {
            "equivalent": False,
            "unsupported": False,
            "reason": f"width mismatch {sa.n} vs {sb.n}",
        }

    linear_diff_wires = [
        i
        for i in range(sa.n)
        if sa.rows[i] != sb.rows[i] or sa.offsets[i] != sb.offsets[i]
    ]
    all_masks = set(sa.terms.keys()) | set(sb.terms.keys())
    bad_parity_terms = []
    for m in sorted(all_masks):
        diff = (sa.terms.get(m, Fraction(0)) - sb.terms.get(m, Fraction(0))) % 2
        if diff != 0:
            bad_parity_terms.append(m)
    all_val_masks = set(sa.val_terms.keys()) | set(sb.val_terms.keys())
    bad_val_terms = [
        m
        for m in sorted(all_val_masks)
        if sa.val_terms.get(m, Fraction(0)) != sb.val_terms.get(m, Fraction(0))
    ]
    const_pi_diff = (sa.const_pi - sb.const_pi) % 2
    const_val_diff = sa.const_val - sb.const_val
    global_phase_mismatch = (const_pi_diff != 0 or const_val_diff != 0) and (
        not mod_phase
    )
    equiv = (
        (not linear_diff_wires)
        and (not bad_parity_terms)
        and (not bad_val_terms)
        and (not global_phase_mismatch)
    )
    return {
        "equivalent": bool(equiv),
        "unsupported": False,
        "num_qubits": sa.n,
        "linear_map_equal": len(linear_diff_wires) == 0,
        "num_linear_diff_wires": len(linear_diff_wires),
        "num_parity_term_mismatches": len(bad_parity_terms) + len(bad_val_terms),
        "sample_mismatch_masks": (bad_parity_terms + bad_val_terms)[:10],
        "global_phase_equal_mod_2pi": (const_pi_diff == 0 and const_val_diff == 0),
        "mod_phase": mod_phase,
        "terms_a": len(sa.terms) + len(sa.val_terms),
        "terms_b": len(sb.terms) + len(sb.val_terms),
    }


def check_phase_polynomial_equivalence(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    mod_phase: bool = True,
    max_den: int = 2**24,
    raise_on_unsupported: bool = True,
) -> bool:
    """Boolean wrapper of :func:`compare_phase_polynomial`.

    Supports gates ``x, cx, swap, rz(theta), s, sdg, z, t, tdg, p/phase`` with arbitrary finite float
    angles (tracked exactly as dyadic rationals via ``Fraction.from_float``). Complexity ``O(gates)``
    big-rational ops: milliseconds for N=100 and 10,000 gates. ``mod_phase=True`` ignores global phase only.
    """
    return bool(
        compare_phase_polynomial(
            qc_a,
            qc_b,
            mod_phase=mod_phase,
            max_den=max_den,
            raise_on_unsupported=raise_on_unsupported,
        )["equivalent"]
    )


# ---------------------------------------------------------------------------
# Large-N classical reversible equivalence (x, cx, ccx, swap)
# ---------------------------------------------------------------------------

REVERSIBLE_GATES = {"x", "cx", "ccx", "swap", "id", "barrier"}


def _wire_truth_table(n: int, i: int) -> int:
    """Python big int of ``2^n`` bits: bit ``x`` = bit ``i`` of integer ``x`` (LSB = input 0)."""
    period = 1 << (i + 1)
    half = 1 << i
    # Build one period with bits [half, period) set, then binary-double to fill 2^n bits.
    cur = ((1 << half) - 1) << half
    cur_len = period
    total = 1 << n
    while cur_len < total:
        cur |= cur << cur_len
        cur_len *= 2
    return cur


def _simulate_reversible_packed(
    qc: QuantumCircuit, init_tables: list[int], width_bits: int, full_mask: int
) -> list[int]:
    T = list(init_tables)
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "id"):
            continue
        if nm not in REVERSIBLE_GATES:
            raise UnsupportedGateError(f"unsupported classical reversible gate: {nm}")
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        if nm == "x":
            T[qpos[0]] ^= full_mask
        elif nm == "cx":
            T[qpos[1]] ^= T[qpos[0]]
        elif nm == "ccx":
            T[qpos[2]] ^= T[qpos[0]] & T[qpos[1]]
        elif nm == "swap":
            a, b = qpos
            T[a], T[b] = T[b], T[a]
    return T


def _simulate_linear_affine(qc: QuantumCircuit, n: int) -> tuple[list[int], list[int]]:
    rows = [1 << i for i in range(n)]
    offs = [0] * n
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "id"):
            continue
        qpos = [qc.find_bit(q).index for q in inst.qubits]
        if nm == "x":
            offs[qpos[0]] ^= 1
        elif nm == "cx":
            rows[qpos[1]] ^= rows[qpos[0]]
            offs[qpos[1]] ^= offs[qpos[0]]
        elif nm == "swap":
            a, b = qpos
            rows[a], rows[b] = rows[b], rows[a]
            offs[a], offs[b] = offs[b], offs[a]
        else:
            raise UnsupportedGateError(f"non-affine gate {nm} in linear path")
    return rows, offs


def _only_affine_gates(qc: QuantumCircuit) -> bool:
    for inst in qc.data:
        if inst.operation.name not in ("x", "cx", "swap", "id", "barrier"):
            return False
    return True


def compare_reversible(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    max_exact_qubits: int = 20,
    n_samples: int = 8192,
    seed: int = 12345,
) -> dict[str, Any]:
    """Exact (or sampled for N>20 non-affine) classical reversible permutation equivalence.

    * For ``{x, cx, swap}`` (affine GF(2)): exact linear map + offset comparison at ANY N (no sampling).
    * For ``{x, cx, ccx, swap}`` with ``N <= max_exact_qubits`` (default 20): bit-packed truth tables
      over ALL ``2^N`` basis states using Python arbitrary-precision integer bitwise ops — exact
      exhaustive proof with zero floating-point or sampling error.
    * For larger ``N`` with ``ccx``: deterministic bit-packed random basis-state testing of
      ``n_samples`` inputs (reported honestly as ``exact=False``; never passed off as proof).
    """
    for qc in (qc_a, qc_b):
        if qc.parameters:
            raise EquivalenceInputError("unbound parameters in reversible circuit")
        for inst in qc.data:
            nm = inst.operation.name
            if nm not in REVERSIBLE_GATES:
                raise UnsupportedGateError(
                    f"gate {nm} outside reversible set {sorted(REVERSIBLE_GATES)}"
                )
            if nm == "x" and len(inst.qubits) != 1:
                raise UnsupportedGateError("x with unexpected arity")

    n_a, n_b = qc_a.num_qubits, qc_b.num_qubits
    if n_a != n_b:
        return {
            "equivalent": False,
            "exact": True,
            "reason": "width mismatch",
            "num_qubits": n_a,
        }
    n = n_a

    if _only_affine_gates(qc_a) and _only_affine_gates(qc_b):
        ra, oa = _simulate_linear_affine(qc_a, n)
        rb, ob = _simulate_linear_affine(qc_b, n)
        eq = ra == rb and oa == ob
        return {
            "equivalent": bool(eq),
            "exact": True,
            "method": "gf2_affine",
            "num_qubits": n,
        }

    if n <= max_exact_qubits:
        width_bits = 1 << n
        full_mask = (1 << width_bits) - 1
        init = [_wire_truth_table(n, i) for i in range(n)]
        Ta = _simulate_reversible_packed(qc_a, init, width_bits, full_mask)
        Tb = _simulate_reversible_packed(qc_b, init, width_bits, full_mask)
        diff_or = 0
        for i in range(n):
            diff_or |= Ta[i] ^ Tb[i]
        n_mismatch = diff_or.bit_count()
        return {
            "equivalent": n_mismatch == 0,
            "exact": True,
            "method": "bitpacked_full_truth_table",
            "num_qubits": n,
            "num_inputs_checked": 1 << n,
            "num_mismatching_inputs": n_mismatch,
        }

    rng = random.Random(seed)
    # Each wire gets random bit across n_samples random input states (equivalent to random inputs).
    init = [rng.getrandbits(n_samples) for _ in range(n)]
    full_mask = (1 << n_samples) - 1
    Ta = _simulate_reversible_packed(qc_a, init, n_samples, full_mask)
    Tb = _simulate_reversible_packed(qc_b, init, n_samples, full_mask)
    diff_or = 0
    for i in range(n):
        diff_or |= Ta[i] ^ Tb[i]
    return {
        "equivalent": diff_or == 0,
        "exact": False,
        "method": "bitpacked_random_samples",
        "num_qubits": n,
        "num_inputs_checked": n_samples,
        "num_mismatching_samples": diff_or.bit_count(),
    }


def check_reversible_equivalence(
    qc_a: QuantumCircuit,
    qc_b: QuantumCircuit,
    max_exact_qubits: int = 20,
    n_samples: int = 8192,
    seed: int = 12345,
) -> bool:
    """Boolean wrapper for :func:`compare_reversible`."""
    return bool(
        compare_reversible(qc_a, qc_b, max_exact_qubits, n_samples, seed)["equivalent"]
    )
