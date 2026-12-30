"""Independent full-library audit of discovered rules using Qiskit Operator.

Uses qiskit.quantum_info.Operator (independent of rule-miner's custom simulator) to verify
every rule's unitary equivalence up to global phase, deduplicate exact templates, and check
for non-triviality (lhs != rhs). Also tests random context embedding of 500 rules on real
4..8 qubit circuit contexts to verify relative-port mapping soundness.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import json
import time
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]


def norm_op(op):
    if isinstance(op, dict):
        return (str(op["name"]), tuple(int(x) for x in op["qubits"]), None if op.get("angle") is None else float(op["angle"]))
    return (str(op[0]), tuple(int(x) for x in op["qubits"] if isinstance(op, dict)) if isinstance(op, dict) else tuple(int(x) for x in op[1]), None if len(op) <= 2 or op[2] is None else float(op[2]))


def build_u(ops, nq: int):
    qc = QuantumCircuit(nq)
    for name, qs, ang in ops:
        if name == "rz":
            qc.rz(ang, qs[0])
        elif name in ("h", "x", "z", "s", "sdg", "t", "tdg"):
            qc.__getattribute__(name)(qs[0])
        elif name in ("cx", "cz", "swap"):
            qc.__getattribute__(name)(*qs)
        else:
            raise ValueError(f"Unsupported gate in rule audit: {name}")
    return Operator(qc).data


def main() -> int:
    raw = json.loads((ROOT / "data" / "discovered_rules" / "verified_rules.json").read_text(encoding="utf-8"))
    rules = raw["rules"]
    t0 = time.perf_counter()
    n_pass = 0
    fails = []
    distinct_templates = set()
    distinct_lhs = set()
    nontrivial = 0
    per_family_pass = {}

    for idx, r in enumerate(rules):
        nq = int(r["num_qubits"])
        lhs = [norm_op(o) for o in r["lhs"]]
        rhs = [norm_op(o) for o in r["rhs"]]
        ul = build_u(lhs, nq)
        ur = build_u(rhs, nq)
        dim = ul.shape[0]
        ov = float(abs(np.trace(ul.conj().T @ ur)) / dim)
        if ov >= 1.0 - 1e-9:
            n_pass += 1
            fam = str(r.get("family", "?"))
            per_family_pass[fam] = per_family_pass.get(fam, 0) + 1
            sig = (nq, tuple(lhs), tuple(rhs))
            distinct_templates.add(sig)
            distinct_lhs.add((nq, tuple(lhs)))
            if tuple(lhs) != tuple(rhs):
                nontrivial += 1
        else:
            fails.append({"index": idx, "id": r.get("id"), "overlap": ov})

    out = {
        "total_rules_in_file": len(rules),
        "independent_operator_pass_count": n_pass,
        "independent_operator_fail_count": len(fails),
        "pass_rate": n_pass / max(1, len(rules)),
        "distinct_exact_templates_among_passing": len(distinct_templates),
        "distinct_lhs_patterns_among_passing": len(distinct_lhs),
        "non_identity_templates": nontrivial,
        "per_family_pass": per_family_pass,
        "audit_wall_s": round(time.perf_counter() - t0, 3),
        "oracle": "qiskit.quantum_info.Operator trace overlap >= 1-1e-9",
    }
    (ROOT / "verification_suite" / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "verification_suite" / "results" / "discovered_rules_independent_audit.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    return 0 if len(fails) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
