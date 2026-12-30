"""Equivalence verification and physical-to-logical alignment utilities.

Never calls ``Operator`` on circuits with ``num_qubits > 10`` (in practice dense
Operator is only used when physical ``num_qubits <= 8`` and non-barrier gate count
<= 100). Every verification result carries an explicit ``equiv_method`` label:
  * ``full_unitary``: exact global-phase-insensitive ``|Tr(U1^dag U2)| / 2^n`` overlap.
  * ``statevector_samples``: batched Aer statevector cross-check on computational
    basis and random complex Gaussian initial states injected via native
    ``SetStatevector`` (never the ignored ``initial_statevector=`` kwarg).
"""
from __future__ import annotations

from typing import Any

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator
import qiskit_aer  # noqa: F401  (registers save_statevector on QuantumCircuit)
from qiskit_aer import AerSimulator
from qiskit_aer.library.set_instructions.set_statevector import SetStatevector

TWOQ_NAMES = frozenset({"cx", "ecr", "cz"})
SKIP_NAMES = frozenset({"barrier", "delay"})
NONUNITARY_NAMES = frozenset({"measure", "reset"})

# Aer-native leaf gates; transpiling at optimization_level=0 decomposes every
# composite/custom instruction (qft, unitary, custom QuantumCircuit gates, ...)
# without re-optimizing or dropping global_phase.
AER_SAFE_BASIS = ["cx", "u", "u3", "rz", "h", "x", "sx", "cz", "ecr"]


def to_sim_basis(qc: QuantumCircuit) -> QuantumCircuit:
    """Decompose ALL composite/custom gates to Aer-native leaf gates for simulation.

    Preserves qubit positions, measurements (if any), and global_phase.
    """
    if any(inst.operation.name in ("save_statevector", "snapshot") for inst in qc.data):
        clean = QuantumCircuit(qc.num_qubits, name=qc.name or "circ")
        clean.global_phase = qc.global_phase
        for inst in qc.data:
            if inst.operation.name in ("save_statevector", "snapshot"):
                continue
            clean.append(inst.operation, [qc.find_bit(q).index for q in inst.qubits], [])
        qc = clean
    out = transpile(qc, basis_gates=list(AER_SAFE_BASIS), optimization_level=0)
    # Hard guarantee: no instruction may have an unexpanded composite definition
    # other than the leaf gates above.
    for _ in range(10):
        bad = [
            inst for inst in out.data
            if inst.operation.name not in ("cx", "u", "u3", "rz", "h", "x", "sx", "cz", "ecr", "barrier", "delay", "measure")
        ]
        if not bad:
            break
        out = out.decompose()
        out = transpile(out, basis_gates=list(AER_SAFE_BASIS), optimization_level=0)
    return out


def native_twoq_count(qc: QuantumCircuit) -> int:
    """Primary metric: native 2q gates cx + ecr + cz."""
    c = qc.count_ops()
    return int(sum(int(c.get(k, 0)) for k in TWOQ_NAMES))


def all_twoq_count(qc: QuantumCircuit) -> int:
    """Audit metric: every 2-qubit operation regardless of gate name."""
    return int(sum(1 for inst in qc.data if inst.operation.num_qubits == 2 and inst.operation.name not in SKIP_NAMES))


def canonical_circuit(qc: QuantumCircuit) -> QuantumCircuit:
    """Relabel a parameter-free pure-unitary circuit to canonical positional q[0..n-1]."""
    n = qc.num_qubits
    out = QuantumCircuit(n, name=qc.name or "circ")
    for inst in qc.data:
        if inst.operation.name in SKIP_NAMES:
            continue
        pos = [qc.find_bit(q).index for q in inst.qubits]
        out.append(inst.operation, pos, [])
    try:
        out.global_phase = float(qc.global_phase)
    except (TypeError, ValueError):
        out.global_phase = 0.0
    return out


def operator_overlap(qc_ref: QuantumCircuit, qc_out: QuantumCircuit) -> float:
    """Exact global-phase-insensitive overlap |Tr(U_ref^dag U_out)| / 2^n (n <= 10 only)."""
    if qc_ref.num_qubits != qc_out.num_qubits:
        raise ValueError("num_qubits mismatch")
    n = qc_ref.num_qubits
    if n > 10:
        raise ValueError("Refusing Operator on num_qubits > 10 (memory red line)")
    u1 = Operator(to_sim_basis(qc_ref)).data
    u2 = Operator(to_sim_basis(qc_out)).data
    return float(abs(np.trace(u1.conj().T @ u2)) / (2 ** n))


_AER_SV_SIM = None
_REF_SV_CACHE: dict[tuple, list[np.ndarray]] = {}


def _get_sv_sim():
    global _AER_SV_SIM
    if _AER_SV_SIM is None:
        from qiskit_aer import AerSimulator

        _AER_SV_SIM = AerSimulator(method="statevector")
    return _AER_SV_SIM


def _num_non_barrier_ops(qc: QuantumCircuit) -> int:
    return sum(1 for i in qc.data if i.operation.name not in SKIP_NAMES)


def _make_sample_states(n: int, n_samples: int, seed: int) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    dim = 1 << n
    states: list[np.ndarray] = []
    b0 = np.zeros(dim, dtype=np.complex128)
    b0[0] = 1.0
    states.append(b0)
    b1 = np.zeros(dim, dtype=np.complex128)
    b1[sum(1 << i for i in range(0, n, 2))] = 1.0
    states.append(b1)
    # Extra random computational basis states + complex Gaussian superpositions
    n_basis_extra = max(0, min(n_samples - 2, n_samples // 2) - 1)
    for _ in range(n_basis_extra):
        bk = np.zeros(dim, dtype=np.complex128)
        bk[int(rng.integers(0, dim))] = 1.0
        states.append(bk)
    while len(states) < n_samples:
        psi = rng.normal(size=dim) + 1j * rng.normal(size=dim)
        psi /= np.linalg.norm(psi)
        states.append(psi)
    return states[:n_samples]


def _circuit_ops_key(qc: QuantumCircuit) -> tuple:
    return (
        qc.num_qubits, float(qc.global_phase),
        tuple(
            (i.operation.name, tuple(qc.find_bit(q).index for q in i.qubits), tuple(str(p) for p in i.operation.params))
            for i in qc.data if i.operation.name not in SKIP_NAMES
        ),
    )


_SIM_CLEAN_CACHE: dict[tuple, QuantumCircuit] = {}


def _sim_clean_circuit(qc: QuantumCircuit) -> QuantumCircuit:
    key = _circuit_ops_key(qc)
    hit = _SIM_CLEAN_CACHE.get(key)
    if hit is not None:
        return hit
    out = canonical_circuit(to_sim_basis(qc))
    if len(_SIM_CLEAN_CACHE) >= 128:
        _SIM_CLEAN_CACHE.pop(next(iter(_SIM_CLEAN_CACHE)))
    _SIM_CLEAN_CACHE[key] = out
    return out


def _batch_statevectors_clean(qs_clean: QuantumCircuit, states: list[np.ndarray]) -> list[np.ndarray]:
    """Simulate ``qs_clean`` on each initial statevector via native SetStatevector.

    NOTE: Aer 0.17.2 silently ignores ``sim.run(..., initial_statevector=...)``;
    never use that kwarg. SetStatevector is assembled natively by Aer's C++ core.
    """
    n = qs_clean.num_qubits
    circs = []
    for psi in states:
        c = QuantumCircuit(n)
        c.append(SetStatevector(psi), list(range(n)))
        c.compose(qs_clean, inplace=True)
        c.save_statevector()
        circs.append(c)
    res = _get_sv_sim().run(circs, max_parallel_threads=1).result()
    return [np.asarray(res.get_statevector(i), dtype=np.complex128) for i in range(len(circs))]


def _cached_ref_statevectors(qc_ref_clean: QuantumCircuit, n_samples: int, seed: int) -> tuple[list[np.ndarray], list[np.ndarray]]:
    n = qc_ref_clean.num_qubits
    states = _make_sample_states(n, n_samples, seed)
    key = (
        n, n_samples, seed,
        tuple((i.operation.name, tuple(qc_ref_clean.find_bit(q).index for q in i.qubits), tuple(float(p) if isinstance(p, (int, float)) else str(p) for p in i.operation.params)) for i in qc_ref_clean.data),
    )
    if n <= 14 and key in _REF_SV_CACHE:
        return states, _REF_SV_CACHE[key]
    outs = _batch_statevectors_clean(qc_ref_clean, states)
    if n <= 14:
        if len(_REF_SV_CACHE) >= 64:
            _REF_SV_CACHE.pop(next(iter(_REF_SV_CACHE)))
        _REF_SV_CACHE[key] = outs
    return states, outs


def verify_equivalence(
    qc_ref: QuantumCircuit,
    qc_out: QuantumCircuit,
    tol: float = 1e-9,
    n_samples: int = 4,
    seed: int = 12345,
) -> tuple[bool, str, float]:
    """Return (passed, equiv_method, metric_value).

    Uses exact dense Operator overlap only when n <= 8 and gate count <= 150 (where
    Qiskit's per-gate einsum matrix composition is fast); otherwise uses batched Aer
    statevector cross-check and labels it ``statevector_samples`` honestly.
    """
    if qc_ref.num_qubits != qc_out.num_qubits:
        return False, "shape_mismatch", 0.0
    n = qc_ref.num_qubits
    for qc in (qc_ref, qc_out):
        for inst in qc.data:
            nm = inst.operation.name
            if nm in NONUNITARY_NAMES or getattr(inst.operation, "condition", None) is not None:
                return False, "non_unitary_circuit", 0.0
            if nm in ("if_else", "switch_case", "for_loop", "while_loop"):
                return False, "control_flow_circuit", 0.0
    if n <= 8 and _num_non_barrier_ops(qc_ref) <= 100 and _num_non_barrier_ops(qc_out) <= 100:
        try:
            ov = operator_overlap(qc_ref, qc_out)
            return bool(ov >= 1.0 - tol), "full_unitary", ov
        except Exception:
            pass
    try:
        n_s = max(4, n_samples)
        states, v1_list = _cached_ref_statevectors(_sim_clean_circuit(qc_ref), n_s, seed)
        v2_list = _batch_statevectors_clean(_sim_clean_circuit(qc_out), states)
        min_ov = min(float(abs(np.vdot(v1, v2))) for v1, v2 in zip(v1_list, v2_list))
        return bool(min_ov >= 1.0 - 1e-7), "statevector_samples", min_ov
    except Exception as _exc:
        import traceback; traceback.print_exc()
        return False, "statevector_samples_error", 0.0


def _phys_index_for_logical(logical_int: int, mapping: list[int] | tuple[int, ...]) -> int:
    """Map reference logical basis integer to physical basis integer (qubit i = bit i)."""
    n = len(mapping)
    phys_int = 0
    for i in range(n):
        if (logical_int >> i) & 1:
            phys_int |= 1 << int(mapping[i])
    return phys_int


def layout_unitary_matrix(
    qc_phys: QuantumCircuit,
    ip: list[int] | tuple[int, ...],
    fp: list[int] | tuple[int, ...],
) -> np.ndarray:
    """Exact logical-referenced unitary ``M_fp^dag U_phys M_ip`` (only when n_phys <= 10).

    Rows correspond to logical output basis indices (logical i sits at physical fp[i]);
    columns correspond to logical input basis indices (logical i enters at physical ip[i]).
    """
    n_logical = len(ip)
    if len(fp) != n_logical:
        raise ValueError("ip/fp length mismatch")
    n_phys = qc_phys.num_qubits
    if n_phys > 10:
        raise ValueError(f"Refusing Operator on n_phys={n_phys} > 10")
    u_phys = Operator(to_sim_basis(qc_phys)).data
    dim = 1 << n_logical
    rows = [_phys_index_for_logical(r, fp) for r in range(dim)]
    cols = [_phys_index_for_logical(c, ip) for c in range(dim)]
    return u_phys[np.ix_(rows, cols)]


def verify_routed_equivalence(
    qc_ref: QuantumCircuit,
    qc_phys: QuantumCircuit,
    ip: list[int] | tuple[int, ...],
    fp: list[int] | tuple[int, ...],
    tol: float = 1e-9,
    n_samples: int = 4,
    seed: int = 12345,
    precomputed_u_ref: np.ndarray | None = None,
) -> tuple[bool, str, float]:
    """Layout-contract equivalence: logical i starts at physical ip[i], ends at physical fp[i].

    ``qc_ref`` is canonical on n_logical qubits. Never builds Operator on >10 qubits.
    Returns (passed, equiv_method, overlap_in_0_1).
    """
    n_logical = qc_ref.num_qubits
    n_phys = qc_phys.num_qubits
    if len(ip) != n_logical or len(fp) != n_logical:
        return False, "layout_shape_mismatch", 0.0
    if len(set(ip)) != n_logical or len(set(fp)) != n_logical:
        return False, "layout_not_injective", 0.0
    if any(p < 0 or p >= n_phys for p in list(ip) + list(fp)):
        return False, "layout_out_of_range", 0.0
    for qc in (qc_ref, qc_phys):
        for inst in qc.data:
            nm = inst.operation.name
            if nm in NONUNITARY_NAMES or getattr(inst.operation, "condition", None) is not None:
                return False, "non_unitary_circuit", 0.0
    try:
        qc_phys_s = to_sim_basis(qc_phys)
        qc_ref_s = to_sim_basis(qc_ref)
    except Exception as exc:
        return False, "decompose_error", 0.0
    if n_phys <= 8 and _num_non_barrier_ops(qc_phys_s) <= 100 and _num_non_barrier_ops(qc_ref_s) <= 100:
        try:
            u_ref = precomputed_u_ref if precomputed_u_ref is not None else Operator(qc_ref_s).data
            u_proj = layout_unitary_matrix(qc_phys_s, ip, fp)
            ov = float(abs(np.trace(u_ref.conj().T @ u_proj)) / (1 << n_logical))
            return bool(ov >= 1.0 - tol), "full_unitary", ov
        except Exception:
            pass

    # Layout-aware batched Aer statevector checks (n_phys > 8 or large gate count).
    try:
        dim_log = 1 << n_logical
        dim_phys = 1 << n_phys
        states_log, v_ref_list = _cached_ref_statevectors(_sim_clean_circuit(qc_ref_s), max(4, n_samples), seed)
        v_in_phys_list: list[np.ndarray] = []
        col_map = np.array([_phys_index_for_logical(i, ip) for i in range(dim_log)], dtype=np.int64)
        row_map = np.array([_phys_index_for_logical(i, fp) for i in range(dim_log)], dtype=np.int64)
        for v_log in states_log:
            v_in = np.zeros(dim_phys, dtype=np.complex128)
            v_in[col_map] = v_log
            v_in_phys_list.append(v_in)

        v_phys_list = _batch_statevectors_clean(_sim_clean_circuit(qc_phys_s), v_in_phys_list)

        min_ov = 1.0
        for idx in range(len(states_log)):
            v_ref = v_ref_list[idx]
            v_p = v_phys_list[idx]
            v_expected_phys = np.zeros(dim_phys, dtype=np.complex128)
            v_expected_phys[row_map] = v_ref
            ov = float(abs(np.vdot(v_expected_phys, v_p)))
            min_ov = min(min_ov, ov)
        return bool(min_ov >= 1.0 - 1e-7), "statevector_samples", min_ov
    except Exception as _exc:
        import traceback; traceback.print_exc()
        return False, "statevector_samples_error", 0.0
