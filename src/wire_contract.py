"""Wire-label and implicit-permutation contracts for pytket <-> Qiskit boundaries.

Explicit, parameterized adapters separating four behaviors:
  * "legacy_tk_to_qiskit_default": official `tk_to_qiskit` default (does NOT materialize
    implicit permutations and lists quantum registers in pytket lexicographic order).
    Kept ONLY as an explicit legacy comparison control; never call it "sound".
  * "materialize_swaps_aligned": materializes implicit permutations as SWAP gates and
    restores input positional label order by pure relabeling (zero extra gates).
  * "no_swaps_aligned": runs a pass factory expected to forbid implicit swaps
    (e.g. `FullPeepholeOptimise(allow_swaps=False)`), still applies defensive
    `replace_implicit_wire_swaps()` and restores input label order by pure relabeling.
  * "pushdown_explicit": converts explicit commands without materializing implicit
    permutations and returns a `PushdownContract` that composes the implicit permutation
    into the physical input/output layout maps (`initial_layout` / `final_layout`)
    for pure-unitary kernels (zero additional quantum gates).

Also provides `SafeTketPass`, a drop-in Qiskit `TransformationPass` that preserves
`dag.qubits` object identity and positional order and materializes implicit permutations,
fixing both defects observed in `pytket.extensions.qiskit.tket_pass.TketPass`.

Scope: concrete (non-symbolic) pure-unitary circuits on singly-indexed registers
`(reg_name, index)`. No engine search, rule library, or `_commutes` logic is modified here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from qiskit.circuit import QuantumCircuit, QuantumRegister
from qiskit.converters import circuit_to_dag, dag_to_circuit
from qiskit.dagcircuit import DAGCircuit
from qiskit.transpiler.basepasses import TransformationPass
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

Label = tuple[str, int]


class NonUnitaryBoundaryError(ValueError):
    """Raised when layout pushdown is requested on a non-unitary circuit boundary."""


def qubit_labels(qc: QuantumCircuit) -> list[Label]:
    labels: list[Label] = []
    for qb in qc.qubits:
        f = qc.find_bit(qb)
        if f.registers:
            reg, idx = f.registers[0]
            labels.append((str(reg.name), int(idx)))
        else:
            labels.append(("__anon__", int(f.index)))
    return labels


def _map_labels_on_dag(dag: DAGCircuit) -> list[Label]:
    # dag.qubits order is the canonical positional order of the DAG
    qc = dag_to_circuit(dag)
    labels = qubit_labels(qc)
    assert list(qc.qubits) == list(dag.qubits)
    return labels


def assert_pure_unitary_circuit(qc: QuantumCircuit) -> None:
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("measure", "reset") or getattr(inst.operation, "condition", None) is not None:
            raise NonUnitaryBoundaryError(f"non-unitary instruction at pushdown boundary: {nm}")


def pure_relabel_to_ref_order(qc_out: QuantumCircuit, ref_qregs: list[Any]) -> QuantumCircuit:
    """Pure label relabeling (ZERO added gates) onto fresh registers `ref_qregs`.

    Returns a circuit whose positional qubit order `q_new.qubits[i]` carries the gates
    of `qc_out`'s wire with the same `(reg_name, index)` label.
    """
    lout = qubit_labels(qc_out)
    pos_out_of_lab = {lab: j for j, lab in enumerate(lout)}
    q = QuantumCircuit(name=qc_out.name)
    ref_labels: list[Label] = []
    for r in ref_qregs:
        q.add_register(QuantumRegister(r.size, r.name))
        for idx in range(r.size):
            ref_labels.append((r.name, idx))
    if sorted(ref_labels) != sorted(lout):
        raise ValueError("label multiset mismatch in pure relabeling")
    perm_out_for_refpos = [pos_out_of_lab[lab] for lab in ref_labels]  # ref pos i -> out pos j
    inv_ref_for_outpos = [0] * len(ref_labels)
    for i, j in enumerate(perm_out_for_refpos):
        inv_ref_for_outpos[j] = i
    q.global_phase = qc_out.global_phase
    for inst in qc_out.data:
        if inst.operation.name in ("barrier", "delay"):
            continue
        qpos = [qc_out.find_bit(qq).index for qq in inst.qubits]
        mapped = [inv_ref_for_outpos[j] for j in qpos]
        q.append(inst.operation, mapped, [])
    return q


def relabel_qc_to_qc_labels(qc_out: QuantumCircuit, qc_ref: QuantumCircuit) -> QuantumCircuit:
    """Relabel `qc_out` wires onto `qc_ref`'s exact `QuantumRegister` objects (preserves Qubit identity)."""
    lout = qubit_labels(qc_out)
    pos_out_of_lab = {lab: j for j, lab in enumerate(lout)}
    ref_labels: list[Label] = []
    for r in qc_ref.qregs:
        for idx in range(r.size):
            ref_labels.append((r.name, idx))
    if sorted(ref_labels) != sorted(lout):
        raise ValueError("label multiset mismatch relative to reference circuit")
    inv_ref_for_outpos = [0] * len(ref_labels)
    for i, lab in enumerate(ref_labels):
        inv_ref_for_outpos[pos_out_of_lab[lab]] = i
    q = QuantumCircuit(name=qc_out.name)
    for r in qc_ref.qregs:
        q.add_register(r)
    q.global_phase = qc_out.global_phase
    for inst in qc_out.data:
        if inst.operation.name in ("barrier", "delay"):
            continue
        qpos = [qc_out.find_bit(qq).index for qq in inst.qubits]
        mapped = [inv_ref_for_outpos[j] for j in qpos]
        q.append(inst.operation, mapped, [])
    return q


@dataclass(frozen=True)
class PushdownContract:
    """Explicit zero-gate permutation pushdown metadata for a pure-unitary pytket circuit.

    `ref_labels`: logical reference label order (corresponds to reference circuit positions i).
    `pre_labels`: labels of explicit adapter circuit `q_pre` in its positional order j.
    `pd_map`: pytket `implicit_qubit_permutation` on labels: maps input unit label l to
    the output unit label traced from l (`pd_map[l] = m`). Under this convention the full
    pytket unitary equals `S_p U_exp` (`WC-1`), so logical output label L sits on explicit
    wire `l` satisfying `pd_map[l] == L` (i.e. `l = inv_pd[L]`).
    """

    ref_labels: tuple[Label, ...]
    pre_labels: tuple[Label, ...]
    pd_map: tuple[tuple[Label, Label], ...]

    def __post_init__(self) -> None:
        pd_dict = dict(self.pd_map)
        if set(pd_dict.keys()) != set(self.ref_labels) or set(pd_dict.values()) != set(self.ref_labels):
            raise ValueError("pd_map is not a bijection on reference labels")
        if set(self.pre_labels) != set(self.ref_labels):
            raise ValueError("pre_labels label set differs from reference labels")

    def composed_layout_pos(
        self, ip_pre: list[int], fp_pre: list[int], n_phys: Optional[int] = None
    ) -> tuple[list[int], list[int]]:
        """Compose implicit permutation and pre-circuit label order into logical `(ip, fp)` maps.

        `ip_pre[j]` / `fp_pre[j]` are physical initial/final indices for `q_pre.qubits[j]`
        (e.g. from Qiskit `TranspileLayout.initial_index_layout(filter_ancillas=True)`).
        Returns `(ip_comp, fp_comp)` indexed by reference logical position i (`ref_labels[i]`).
        """
        n = len(self.ref_labels)
        if len(ip_pre) < n or len(fp_pre) < n:
            raise ValueError("layout arrays shorter than number of logical qubits")
        pos_pre_of_lab = {lab: j for j, lab in enumerate(self.pre_labels)}
        inv_pd = {v: k for k, v in self.pd_map}
        ip_comp = [int(ip_pre[pos_pre_of_lab[L]]) for L in self.ref_labels]
        fp_comp = [int(fp_pre[pos_pre_of_lab[inv_pd[L]]]) for L in self.ref_labels]
        if n_phys is not None:
            if len(set(ip_comp)) != n or len(set(fp_comp)) != n:
                raise ValueError("composed layout maps are not injective")
            if any(p < 0 or p >= n_phys for p in ip_comp + fp_comp):
                raise ValueError("composed layout physical index out of range")
        return ip_comp, fp_comp

    def check_kernel_boundary(self, qc: QuantumCircuit) -> None:
        assert_pure_unitary_circuit(qc)


def run_pytket_adapter(
    qc_in: QuantumCircuit,
    pass_factory: Callable[[], Any],
    mode: str,
) -> tuple[QuantumCircuit, Optional[PushdownContract], dict[str, Any]]:
    """Explicit parameterized pytket pass adapter. Never mutates `qc_in`."""
    qc_copy = qc_in.copy()
    assert_pure_unitary_circuit(qc_copy)
    if len(set(p.name for p in qc_copy.parameters)) > 0 or qc_copy.parameters:
        raise ValueError("wire_contract supports concrete (parameter-free) circuits only")
    tk = qiskit_to_tk(qc_copy)
    pass_obj = pass_factory()
    pass_obj.apply(tk)
    has_imp = bool(tk.has_implicit_wireswaps)
    info: dict[str, Any] = {
        "mode": mode,
        "has_implicit_after_pass": has_imp,
        "extra_explicit_swaps_inserted": 0,
    }

    if mode == "legacy_tk_to_qiskit_default":
        q_out = tk_to_qiskit(tk)  # exact official default flags (replace_implicit_swaps=False)
        info["explicit_order"] = "pytket_lexicographic"
        return q_out, None, info

    if mode == "materialize_swaps_aligned":
        sw_before = sum(1 for c in tk if c.op.type.name == "SWAP")
        tk_sw = tk.copy()
        tk_sw.replace_implicit_wire_swaps()
        sw_after = sum(1 for c in tk_sw if c.op.type.name == "SWAP")
        info["extra_explicit_swaps_inserted"] = int(sw_after - sw_before)
        q_tmp = tk_to_qiskit(tk_sw, replace_implicit_swaps=False, perm_warning=False)
        q_out = pure_relabel_to_ref_order(q_tmp, qc_in.qregs)
        assert qubit_labels(q_out) == qubit_labels(qc_in)
        return q_out, None, info

    if mode == "no_swaps_aligned":
        sw_before = sum(1 for c in tk if c.op.type.name == "SWAP")
        tk_sw = tk.copy()
        tk_sw.replace_implicit_wire_swaps()
        sw_after = sum(1 for c in tk_sw if c.op.type.name == "SWAP")
        info["extra_explicit_swaps_inserted"] = int(sw_after - sw_before)
        q_tmp = tk_to_qiskit(tk_sw, replace_implicit_swaps=False, perm_warning=False)
        q_out = pure_relabel_to_ref_order(q_tmp, qc_in.qregs)
        assert qubit_labels(q_out) == qubit_labels(qc_in)
        return q_out, None, info

    if mode == "pushdown_explicit":
        q_out = tk_to_qiskit(tk, replace_implicit_swaps=False, perm_warning=False)
        pd = tk.implicit_qubit_permutation()
        pd_map = tuple(
            sorted(
                ((str(k.reg_name), int(k.index[0])), (str(v.reg_name), int(v.index[0])))
                for k, v in pd.items()
            )
        )
        contract = PushdownContract(
            ref_labels=tuple(qubit_labels(qc_in)),
            pre_labels=tuple(qubit_labels(q_out)),
            pd_map=pd_map,
        )
        info["extra_explicit_swaps_inserted"] = 0
        return q_out, contract, info

    raise ValueError(f"unknown adapter mode: {mode}")


class SafeTketPass(TransformationPass):
    """Drop-in Qiskit `TransformationPass` that preserves `dag.qubits` order and unitary semantics.

    Unlike `pytket.extensions.qiskit.tket_pass.TketPass`:
      1. implicit permutations are materialized via `replace_implicit_wire_swaps()` before
         conversion (never silently dropped);
      2. output gates are relabeled by `(reg_name, index)` back onto the input circuit's
         exact registers and positional qubit order (never reorders `dag.qubits`).
    Legacy `TketPass` behavior is intentionally NOT changed in site-packages; callers opt in
    explicitly by choosing `SafeTketPass` vs `TketPass`.
    """

    def __init__(self, pass_factory: Callable[[], Any]):
        super().__init__()
        self._pass_factory = pass_factory

    def run(self, dag: DAGCircuit) -> DAGCircuit:
        qc_in = dag_to_circuit(dag)
        assert_pure_unitary_circuit(qc_in)
        if qc_in.parameters:
            raise ValueError("SafeTketPass supports parameter-free circuits only")
        tk = qiskit_to_tk(qc_in)
        self._pass_factory().apply(tk)
        tk.replace_implicit_wire_swaps()
        q_tmp = tk_to_qiskit(tk, replace_implicit_swaps=False, perm_warning=False)
        qc_out = relabel_qc_to_qc_labels(q_tmp, qc_in)
        assert list(qc_out.qubits) == list(qc_in.qubits)
        newdag = circuit_to_dag(qc_out)
        newdag.name = dag.name
        return newdag
