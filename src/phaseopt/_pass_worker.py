"""Subprocess worker for external pre-passes (isolated so timeouts cleanly kill process)."""

from __future__ import annotations

import json
import math
import sys


def _apply_op(qc, name, params, qargs):
    name = name.lower()
    if name in ("cx", "cnot"):
        qc.cx(qargs[0], qargs[1])
    elif name == "cz":
        qc.cz(qargs[0], qargs[1])
    elif name in ("swap",):
        qc.swap(qargs[0], qargs[1])
    elif name in ("rz",):
        qc.rz(params[0], qargs[0])
    elif name in ("rx",):
        qc.rx(params[0], qargs[0])
    elif name in ("ry",):
        qc.ry(params[0], qargs[0])
    elif name in ("p", "u1", "phase"):
        qc.p(params[0], qargs[0])
    elif name in ("u", "u3"):
        qc.u(params[0], params[1], params[2], qargs[0])
    elif name in ("h", "hadamard"):
        qc.h(qargs[0])
    elif name == "x":
        qc.x(qargs[0])
    elif name == "y":
        qc.y(qargs[0])
    elif name == "z":
        qc.z(qargs[0])
    elif name == "s":
        qc.s(qargs[0])
    elif name == "sdg":
        qc.sdg(qargs[0])
    elif name == "t":
        qc.t(qargs[0])
    elif name == "tdg":
        qc.tdg(qargs[0])
    elif name == "cp":
        qc.cp(params[0], qargs[0], qargs[1])
    elif name == "crz":
        qc.crz(params[0], qargs[0], qargs[1])
    elif name == "ccx":
        qc.ccx(qargs[0], qargs[1], qargs[2])
    else:
        raise ValueError(f"Unsupported gate in worker JSON: {name} params={params} qargs={qargs}")


def main():
    in_json, out_json, method, level = sys.argv[1:5]
    from qiskit import QuantumCircuit

    data = json.load(open(in_json, "r", encoding="utf-8"))
    n = data["n"]
    qc = QuantumCircuit(n)
    for name, params, qargs in data["ops"]:
        _apply_op(qc, name, params, qargs)

    if method == "tzap":
        import tzap
        from qiskit import qasm2, transpile

        flat = transpile(qc, basis_gates=["cx", "rz", "h", "x", "s", "t", "cz"], optimization_level=1)
        qs = qasm2.dumps(flat)
        res = tzap.optimize_qasm(qs, level=level, decompose_cz=True)
        out = qasm2.loads(res.qasm)
    elif method in ("pytket_fpo", "pytket_optpg", "pytket_paulisimp"):
        from pytket.passes import FullPeepholeOptimise, OptimisePhaseGadgets, PauliSimp
        from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

        tkc = qiskit_to_tk(qc)
        if method == "pytket_fpo":
            FullPeepholeOptimise().apply(tkc)
        elif method == "pytket_optpg":
            OptimisePhaseGadgets().apply(tkc)
        else:
            PauliSimp().apply(tkc)
        out = tk_to_qiskit(tkc, replace_implicit_swaps=True)
    elif method == "pyzx_fr":
        import pyzx
        from qiskit import qasm2, transpile
        from .pass_api import pyzx_push_simplify

        out = pyzx_push_simplify(qc, full_reduce=True)
    else:
        raise ValueError(method)

    out.remove_final_measurements(inplace=True)
    ops = []
    for inst in out.data:
        params = [float(p) for p in inst.operation.params] if inst.operation.params else []
        # convert ParameterExpression to float already done above; qargs as physical positions
        qargs = [out.find_bit(q).index for q in inst.qubits]
        ops.append([inst.operation.name, params, qargs])
    json.dump({"n": out.num_qubits, "ops": ops, "global_phase": float(out.global_phase)}, open(out_json, "w", encoding="utf-8"))


if __name__ == "__main__":
    main()
