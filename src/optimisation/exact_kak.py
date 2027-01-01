"""Exact KAK synthesis workaround for Qiskit #16864 (`DEFAULT_FIDELITY = 1 - 1e-9`).

Primary-source evidence (Qiskit 2.4.1 local reproduction + upstream Qiskit/qiskit#16864 OPEN bug,
unmerged PR #16975):
Qiskit's Rust KAK generator (`crates/synthesis/src/two_qubit_decompose.rs`, tag 2.4.1 lines 414, 1965)
hardcodes `TwoQubitWeylDecomposition::new(unitary, Some(DEFAULT_FIDELITY), None)` where
`DEFAULT_FIDELITY = 1.0 - 1e-9`, ignoring `approximate=False` / `approximation_degree=1.0`.
Because average gate fidelity is QUADRATIC in angle error, snapping a small Weyl coordinate (`~1e-4` rad)
to 0 or a special surface costs only `< 1e-9` fidelity while producing real unitary entry errors of
`~2.5e-5..7.5e-5`. `transpile(optimization_level>=2)` via `UnitarySynthesis` inherits this behavior and
can therefore emit non-exact circuits on small-angle blocks (e.g., high-qubit QFT).

This module provides:
- `exact_twoq_cx_circuit(U)`: exact 4x4 -> `{cx, u}` circuit via `TwoQubitWeylDecomposition(U, fidelity=1.0)`,
  explicit gate-definition expansion, and exact 1q Euler recomposition (`OneQubitEulerDecomposer('U')`),
  with mandatory 4x4 `Operator` phase-aligned relative Frobenius check `< 1e-12`.
- `ExactWeilUnitarySynthesisPass`: `TransformationPass` replacing 2q `unitary` DAG nodes with exact circuits
  in target native basis obeying directed coupling edges (`coupling_map`), verified 4x4 `< 1e-11` per node.
- `exact_transpile(...)`: Qiskit preset pass manager with `UnitarySynthesis` tasks replaced by
  `ExactWeilUnitarySynthesisPass` (so internal L2/L3 consolidation never silently drops small rotations).
"""

from __future__ import annotations

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import CZGate, CXGate, ECRGate, RZGate, SXGate, UGate, XGate
from qiskit.converters import circuit_to_dag
from qiskit.dagcircuit import DAGCircuit
from qiskit.quantum_info import Operator
from qiskit.synthesis.one_qubit import OneQubitEulerDecomposer
from qiskit.synthesis.two_qubit.two_qubit_decompose import TwoQubitWeylDecomposition
from qiskit.transpiler import InstructionProperties, Target
from qiskit.transpiler.basepasses import TransformationPass
from qiskit.transpiler.passes import UnitarySynthesis
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

_LEAF_1Q = {
    "u",
    "u3",
    "rz",
    "rx",
    "ry",
    "p",
    "h",
    "x",
    "y",
    "z",
    "s",
    "sdg",
    "t",
    "tdg",
    "sx",
    "sxdg",
}
_LEAF_2Q = {"cx", "cz", "ecr"}


def _phase_aligned_rel_frob(A: np.ndarray, B: np.ndarray) -> float:
    """`min_phi ||A - e^{i phi} B||_F / sqrt(dim)` (phase-aligned relative Frobenius distance, invariant to global phase)."""
    # If B = exp(i alpha) A, then tr(B^dagger A) = exp(-i alpha) dim -> ph = exp(-i alpha) gives A - ph*B = 0.
    tr = np.trace(B.conj().T @ A)
    if abs(tr) < 1e-25:
        return float("inf")
    ph = tr / abs(tr)
    return float(np.linalg.norm(A - ph * B) / np.sqrt(A.shape[0]))


def _expand_to_cx_and_1q(wc: QuantumCircuit) -> tuple[QuantumCircuit, float]:
    """Recursively expand composite/1q gates in `wc` into `{cx, rz, u}` + explicit `global_phase`."""
    out = QuantumCircuit(2)
    gp = float(wc.global_phase or 0.0)

    def rec_append(qc_dest: QuantumCircuit, op, qpos: list[int], depth: int) -> float:
        nonlocal gp
        nm = op.name
        if nm in ("cx",) or (nm in ("u",) and len(qpos) == 1):
            qc_dest.append(op, qpos, [])
            return 0.0
        if nm == "rz" and len(qpos) == 1:
            qc_dest.rz(float(op.params[0]), qpos[0])
            return 0.0
        if nm in _LEAF_1Q and len(qpos) == 1 and depth > 0:
            # Convert via Operator matrix directly into a single u() at leaf level (exact 2x2 -> u Euler)
            M = Operator(op).data
            c1 = _oneq_u_of_matrix(M)
            for sub in c1.data:
                qc_dest.append(sub.operation, qpos, [])
            return float(c1.global_phase)
        defn = op.definition
        if defn is None or depth > 12:
            # Fallback via exact Operator of small op (arity <= 2)
            M = Operator(op).data
            if len(qpos) == 1:
                c1 = _oneq_u_of_matrix(M)
                for sub in c1.data:
                    qc_dest.append(sub.operation, qpos, [])
                return float(c1.global_phase)
            raise RuntimeError(f"Cannot expand gate {nm} without definition")
        d_gp = float(defn.global_phase or 0.0)
        for sub in defn.data:
            sub_local = [defn.find_bit(sb).index for sb in sub.qubits]
            mapped = [qpos[k] for k in sub_local]
            rec_append(qc_dest, sub.operation, mapped, depth + 1)
        return d_gp

    for inst in wc.data:
        qpos = [wc.find_bit(b).index for b in inst.qubits]
        gp += rec_append(out, inst.operation, qpos, depth=0)
    out.global_phase = float(gp)
    return out, gp


def _oneq_u_of_matrix(M: np.ndarray) -> QuantumCircuit:
    """Exact single-qubit `u` decomposition of a 2x2 unitary using OneQubitEulerDecomposer('U')."""
    od = OneQubitEulerDecomposer(basis="U")
    qc = od(np.asarray(M, dtype=np.complex128))
    # Normalize global_phase into explicit `u` params via exact check; keep its global_phase separate
    return qc


def exact_twoq_cx_circuit(U: np.ndarray) -> QuantumCircuit:
    """Exact minimal-CNOT `{cx, u}` circuit for 4x4 unitary `U` (Weyl decomposition at exact fidelity 1.0)."""
    U = np.asarray(U, dtype=np.complex128)
    w = TwoQubitWeylDecomposition(U, fidelity=1.0)
    wc = w.circuit()
    flat, _ = _expand_to_cx_and_1q(wc)

    # Merge consecutive 1q gates per wire separated by CX gates using exact Operator composition + 1q Euler
    od = OneQubitEulerDecomposer(basis="U")
    merged = QuantumCircuit(2)
    acc = [np.eye(2, dtype=np.complex128), np.eye(2, dtype=np.complex128)]
    gp = float(flat.global_phase or 0.0)

    def flush(q: int):
        nonlocal gp
        M = acc[q]
        if np.max(np.abs(M - np.eye(2))) < 1e-15:
            acc[q] = np.eye(2, dtype=np.complex128)
            return
        qc1 = od(M)
        Um = Operator(qc1).data
        tr = np.trace(M.conj().T @ Um)
        ph = float(np.angle(tr)) if abs(tr) > 1e-30 else 0.0
        # U_m = e^{i ph} M -> append qc1 gates and add ph to gp so total adds ph
        for sub in qc1.data:
            merged.append(sub.operation, [q], [])
        gp += ph
        acc[q] = np.eye(2, dtype=np.complex128)

    for inst in flat.data:
        nm = inst.operation.name
        qpos = [flat.find_bit(b).index for b in inst.qubits]
        if nm == "cx":
            flush(0)
            flush(1)
            if merged.data and merged.data[-1].operation.name == "cx":
                prev = merged.data[-1]
                pq = [merged.find_bit(b).index for b in prev.qubits]
                if pq == qpos:
                    merged.data.pop(len(merged.data) - 1)
                    continue
            merged.cx(qpos[0], qpos[1])
        else:
            q = qpos[0]
            acc[q] = Operator(inst.operation).data @ acc[q]
    flush(0)
    flush(1)
    # Merge trailing 1q gates once more (flush order sequential check fine since disjoint wires commute; they already flushed independently)
    merged.global_phase = float(gp)

    # Cancel adjacent identical CX pairs again after trailing flush (safe because flushes commute across disjoint wires)
    clean = QuantumCircuit(2)
    clean.global_phase = merged.global_phase
    for inst in merged.data:
        qpos = [merged.find_bit(b).index for b in inst.qubits]
        if (
            inst.operation.name == "cx"
            and clean.data
            and clean.data[-1].operation.name == "cx"
        ):
            prev = clean.data[-1]
            if [clean.find_bit(b).index for b in prev.qubits] == qpos:
                clean.data.pop(len(clean.data) - 1)
                continue
        clean.append(inst.operation, qpos, [])

    V = Operator(clean).data
    rel = _phase_aligned_rel_frob(U, V)
    if not np.isfinite(rel) or rel > 1e-12:
        raise RuntimeError(
            f"Exact KAK CX circuit failed 4x4 verification (rel_frob={rel:.3e})"
        )
    # Exact phase phi such that V = exp(i*phi) * U:
    tr = np.trace(U.conj().T @ V)
    phi = float(np.angle(tr))
    clean.global_phase = (
        float(clean.global_phase) - phi
    )  # absorb so Operator(clean_with_gp) ~ exact U
    V2 = Operator(clean).data
    rel2 = _phase_aligned_rel_frob(U, V2)
    # Verify global-phase-exact too:
    exact_diff = float(np.max(np.abs(U - V2)))
    if exact_diff > 1e-12:
        raise RuntimeError(
            f"Global phase of exact KAK circuit off by {exact_diff:.3e} (rel={rel2:.3e})"
        )
    return clean


class ExactWeilUnitarySynthesisPass(TransformationPass):
    """Exact replacement for `UnitarySynthesis` on 2q `unitary` DAG nodes (workaround for Qiskit #16864).

    Emits only native 2q gates on allowed directed coupling edges and native 1q basis gates, and verifies
    each replacement node against `node.op`'s exact 4x4 unitary matrix (`Operator(node.op)`) to `< 1e-11`
    (including global phase up to DAG global_phase adjustment).
    """

    def __init__(self, basis_gates=None, coupling_map=None, target=None):
        super().__init__()
        self.basis_gates = list(basis_gates) if basis_gates is not None else ["cx", "u"]
        self.coupling_map = coupling_map
        self.target = target
        self.twoq_name = next(
            (g for g in self.basis_gates if g in ("cx", "ecr", "cz")), "cx"
        )

    def _local_target(self, dir_allowed: tuple[int, int]) -> Target:
        """2-node local target with directed twoq edge `dir_allowed` and this pass's 1q basis."""
        lt = Target(num_qubits=2)
        cls2 = {"cx": CXGate, "ecr": ECRGate, "cz": CZGate}[self.twoq_name]
        lt.add_instruction(cls2(), {dir_allowed: InstructionProperties()})
        oneq_props = {(0,): InstructionProperties(), (1,): InstructionProperties()}
        if self.twoq_name == "cx" and (
            "u" in self.basis_gates or "u3" in self.basis_gates
        ):
            # Include u AND u3? Prefer basis native 'u' for ['cx','u'] so BasisTranslator emits 'u' directly:
            lt.add_instruction(UGate(0.1, 0.2, 0.3), oneq_props)
        else:
            lt.add_instruction(RZGate(0.1), oneq_props)
            lt.add_instruction(SXGate(), oneq_props)
            lt.add_instruction(XGate(), oneq_props)
        return lt

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        cm = self.coupling_map
        cm_edges = set(cm.get_edges()) if cm is not None else None

        for node in list(dag.op_nodes()):
            if node.op.name != "unitary" or len(node.qargs) != 2:
                continue
            qpos = [dag.find_bit(q).index for q in node.qargs]
            # Determine allowed directed edge in local coordinates (node.qargs[0] = local 0, node.qargs[1] = local 1)
            if cm_edges is not None:
                if (qpos[0], qpos[1]) in cm_edges:
                    dir_local = (0, 1)
                elif (qpos[1], qpos[0]) in cm_edges:
                    dir_local = (1, 0)
                else:
                    # Non-adjacent unitary block on physical wires: skip so routing handles it (should not occur after routing)
                    continue
            else:
                dir_local = (0, 1)

            try:
                cx_qc = exact_twoq_cx_circuit(
                    np.asarray(node.op.params[0], dtype=np.complex128)
                )
                lt = self._local_target(dir_local)
                # Translate cx_qc (already pure cx + u/rz, NO `unitary` gates) to local target basis at opt0
                # BasisTranslator on pure cx/u/rz gates uses exact deterministic gate rules (no 2q matrix synthesis).
                native_qc = transpile(cx_qc, target=lt, optimization_level=0)
                # Verify 4x4 exact matrix equality up to global phase against node.op matrix:
                U_ref = Operator(node.op).data
                U_nat = Operator(native_qc).data
                rel = _phase_aligned_rel_frob(U_ref, U_nat)
                if not np.isfinite(rel) or rel > 1e-11:
                    continue
                # Align global phase exactly: <U_nat, U_ref> = trace(U_nat^dag U_ref) gives exp(i phi) factor to multiply U_nat by.
                tr = np.trace(U_nat.conj().T @ U_ref)
                if abs(tr) > 1e-25:
                    native_qc.global_phase = float(native_qc.global_phase) + float(
                        np.angle(tr)
                    )
                if float(np.max(np.abs(U_ref - Operator(native_qc).data))) > 1e-11:
                    continue
                sub_dag = circuit_to_dag(native_qc)
                # Map local virtual qubit indices [0, 1] in sub_dag to physical DAG qubits in exact local order:
                dag_qubits = list(dag.qubits)
                wire_map = {
                    sub_dag.qubits[0]: dag_qubits[qpos[0]],
                    sub_dag.qubits[1]: dag_qubits[qpos[1]],
                }
                dag.substitute_node_with_dag(node, sub_dag, wires=wire_map)
            except Exception:
                continue
        return dag


def _replace_unitary_synth_tasks(seq, cm_fallback, bg_fallback):
    # Delegate to the object-graph replacement that handles FlowController.tasks tuples via setattr:
    _replace_us_graph(seq, cm_fallback, bg_fallback)


def _replace_us_graph(obj, cm_fallback, bg_fallback, seen=None) -> int:
    """Recursively replace `UnitarySynthesis` instances in the PassManager object graph (handles FlowController.tasks tuples)."""
    if seen is None:
        seen = set()
    if id(obj) in seen:
        return 0
    seen.add(id(obj))
    nrep = 0
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, UnitarySynthesis):
                bt = list(getattr(v, "_basis_gates", None) or bg_fallback)
                ct = getattr(v, "_coupling_map", None) or cm_fallback
                obj[k] = ExactWeilUnitarySynthesisPass(
                    basis_gates=bt, coupling_map=ct, target=getattr(v, "_target", None)
                )
                nrep += 1
            elif isinstance(v, (list, tuple, dict)) or hasattr(v, "__dict__"):
                nrep += _replace_us_graph(v, cm_fallback, bg_fallback, seen)
        return nrep
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, UnitarySynthesis):
                bt = list(getattr(v, "_basis_gates", None) or bg_fallback)
                ct = getattr(v, "_coupling_map", None) or cm_fallback
                obj[i] = ExactWeilUnitarySynthesisPass(
                    basis_gates=bt, coupling_map=ct, target=getattr(v, "_target", None)
                )
                nrep += 1
            elif isinstance(v, (list, tuple, dict)) or hasattr(v, "__dict__"):
                nrep += _replace_us_graph(v, cm_fallback, bg_fallback, seen)
        return nrep
    if isinstance(obj, tuple):
        for x in obj:
            nrep += _replace_us_graph(x, cm_fallback, bg_fallback, seen)
        return nrep
    if hasattr(obj, "__dict__"):
        for k, v in list(vars(obj).items()):
            if k in ("target", "model", "coupling_map", "gate", "basis_gates"):
                continue
            if isinstance(v, tuple):
                newv = tuple(
                    ExactWeilUnitarySynthesisPass(
                        basis_gates=list(
                            getattr(x, "_basis_gates", None) or bg_fallback
                        ),
                        coupling_map=getattr(x, "_coupling_map", None) or cm_fallback,
                        target=getattr(x, "_target", None),
                    )
                    if isinstance(x, UnitarySynthesis)
                    else x
                    for x in v
                )
                try:
                    setattr(obj, k, newv)
                    nrep += sum(1 for x in v if isinstance(x, UnitarySynthesis))
                except Exception:
                    pass
                for x in newv:
                    nrep += _replace_us_graph(x, cm_fallback, bg_fallback, seen)
            elif isinstance(v, (list, dict)) or hasattr(v, "__dict__"):
                nrep += _replace_us_graph(v, cm_fallback, bg_fallback, seen)
    return nrep


def make_exact_preset_pass_manager(
    optimization_level: int = 3,
    coupling_map=None,
    basis_gates=None,
    seed_transpiler: int | None = 0,
    **kw,
):
    """Qiskit preset pass manager with ALL `UnitarySynthesis` tasks (including DoWhile loop bodies) replaced by exact Weyl synthesis."""
    pm = generate_preset_pass_manager(
        optimization_level=optimization_level,
        coupling_map=coupling_map,
        basis_gates=basis_gates,
        seed_transpiler=seed_transpiler,
        **kw,
    )
    bg = list(basis_gates) if basis_gates is not None else ["cx", "u"]
    _replace_us_graph(pm, coupling_map, bg)
    return pm


def exact_transpile(
    qc: QuantumCircuit,
    coupling_map=None,
    basis_gates=None,
    optimization_level: int = 3,
    seed_transpiler: int = 0,
    **kw,
) -> QuantumCircuit:
    """Preset transpile whose internal 2q matrix synthesis never drops small angles (exact Weyl at fidelity 1.0)."""
    pm = make_exact_preset_pass_manager(
        optimization_level=optimization_level,
        coupling_map=coupling_map,
        basis_gates=basis_gates,
        seed_transpiler=seed_transpiler,
        **kw,
    )
    out = pm.run(qc)
    return out

