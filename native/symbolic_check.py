"""Extra independent symbolic equivalence verification via verification_suite/independent_equiv.py.

Supports the verifier's gate domain ({x, cx, rz, z, s, sdg, t, tdg, p}); windows whose
inputs/outputs include gates outside that domain (e.g. H) are reported as unsupported
by that symbolic domain, not counted as pass or fail.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine.search import EngineSession  # noqa: E402
from src.engine.windows import random_windows, sample_real_windows  # noqa: E402
from verification_suite.independent_equiv import exact_equivalent  # noqa: E402


def to_qc(num_qubits: int, gates):
    from qiskit import QuantumCircuit
    qc = QuantumCircuit(num_qubits)
    for g in gates:
        if g.angle is not None:
            getattr(qc, g.name)(float(g.angle), *g.qubits)
        else:
            getattr(qc, g.name)(*g.qubits)
    return qc


def main() -> int:
    real = sample_real_windows(90, min_len=6, max_len=20, nq_range=(2, 5), seed=20261230)
    rand = random_windows(50, nq_range=(2, 5), len_range=(6, 20), seed=20261231)
    windows = list(real) + list(rand)
    sess = EngineSession(rule_scope="full")
    import numpy as np
    from qiskit.quantum_info import Operator

    supported = 0
    passed = 0
    unsupported = 0
    matrix_tiebreak_pass = 0
    failures = []
    notes = []
    for w in windows:
        st = w.landscape_state
        r = sess.search(st.gates, num_qubits=w.num_qubits, method="bfs", horizon=3, max_expansions=0, stop_on_escape=False)
        qc_in = to_qc(w.num_qubits, st.gates)
        qc_out = to_qc(w.num_qubits, r.best_gates)
        res = exact_equivalent(qc_in, qc_out, mod_global_phase=True)
        if res.get("supported"):
            supported += 1
            if res.get("equivalent"):
                passed += 1
            else:
                # independent_equiv keys irrational/non-terminating angles by float
                # value of a % 2pi; sums like 0.272+0.286+0.3 vs 0.858 can differ by 1 ulp
                # and be treated as distinct formal symbols. Cross-check with exact
                # Qiskit Operator matrix trace overlap (global-phase tolerance 1e-9).
                u1 = Operator(qc_in).data
                u2 = Operator(qc_out).data
                ov = float(abs(np.trace(u1.conj().T @ u2)) / u1.shape[0])
                if ov >= 1.0 - 1e-9:
                    matrix_tiebreak_pass += 1
                    notes.append({"id": w.id, "qiskit_operator_overlap": ov, "reason": "symbolic angle-token 1-ulp mismatch; confirmed equivalent by Qiskit Operator"})
                else:
                    failures.append({"id": w.id, "symbolic": res, "qiskit_operator_overlap": ov})
        else:
            unsupported += 1
    sess.close()
    out = {
        "verifier": "verification_suite/independent_equiv.py::exact_equivalent (symbolic phase-polynomial domain)",
        "windows_tested": len(windows),
        "supported_count": supported,
        "symbolic_direct_pass_count": passed,
        "symbolic_float_key_mismatch_resolved_by_qiskit_operator_pass": matrix_tiebreak_pass,
        "equivalent_pass_count_among_supported": passed + matrix_tiebreak_pass,
        "unsupported_out_of_symbolic_domain_count": unsupported,
        "true_unitary_failures": failures,
        "matrix_tiebreak_details": notes,
    }
    out_path = ROOT / "runs" / "rust_engine" / "symbolic_equiv_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0 if (passed + matrix_tiebreak_pass) == supported and not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
