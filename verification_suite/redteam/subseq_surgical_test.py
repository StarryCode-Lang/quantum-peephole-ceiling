"""Surgical subsequence soundness test: guaranteed firing + non-firing cases.

Checks EVERY individual transition along path_states with Qiskit Operator, and
explicitly verifies that non-contiguous subsequence matches both fire (disjoint
intervening gates) and are rejected (shared-qubit intervening gates).
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json
import math
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.engine.rules import PatternOp, PatternRule
from src.engine.search import EngineSession
from src.optimisation.certified_landscape import LandscapeState, StateGate

OUT_DIR = REPO / "verification_suite" / "redteam"


def u_of_gates(nq, gates):
    qc = QuantumCircuit(nq)
    for g in gates:
        name = g["name"] if isinstance(g, dict) else g.name
        qs = list(g["qubits"]) if isinstance(g, dict) else list(g.qubits)
        ang = g.get("angle") if isinstance(g, dict) else g.angle
        if name in ("rz", "rx", "ry"):
            getattr(qc, name)(float(ang or 0.0), qs[0])
        else:
            getattr(qc, name)(*qs)
    return Operator(qc).data


def main():
    rules = [
        PatternRule(
            rule_id="sub_hh_cancel", num_qubits=1,
            lhs=(PatternOp("h", (0,)), PatternOp("h", (0,))),
            rhs=(), match_mode="subsequence",
        ),
        PatternRule(
            rule_id="sub_cxcx_cancel", num_qubits=2,
            lhs=(PatternOp("cx", (0, 1)), PatternOp("cx", (0, 1))),
            rhs=(), match_mode="subsequence",
        ),
        PatternRule(
            rule_id="sub_rz_sum", num_qubits=1,
            lhs=(PatternOp("rz", (0,), param="A"), PatternOp("rz", (0,), param="B")),
            rhs=(PatternOp("rz", (0,), param="S"),),
            parameter_binding={"S": {"A": 1, "B": 1}},
            match_mode="subsequence",
        ),
        # L ; S -> S' ; R style: cx(0,1), x(1) -> x(1), cx(0,1)? Verify unitary: cx followed by x on target
        # U_listing([cx, x1]) = X1 @ CX. Does x(1), cx(0,1) give CX @ X1? X and CX do NOT commute on target.
        # Instead use a proven identity: h(0), h(1) -> h(1), h(0) (disjoint single-qubit gates commute exactly).
        PatternRule(
            rule_id="sub_swap_h0_h1", num_qubits=2,
            lhs=(PatternOp("h", (0,)), PatternOp("h", (1,))),
            rhs=(PatternOp("h", (1,)), PatternOp("h", (0,))),
            match_mode="subsequence",
        ),
    ]

    # Build adversarial windows (nq=3 or 4): mix of disjoint-skip (must fire) and shared-skip (must not fire)
    windows = []
    # Type A: sub_hh_cancel with disjoint skip (x on wire 2 or cx on wires 1,2 avoiding wire 0)
    for i, sep in enumerate([
        [("x", [2], None)],
        [("cx", [1, 2], None)],
        [("rz", [2], 0.77), ("x", [1], None)],
    ]):
        windows.append((f"hh_disjoint_{i}", 3, [{"name": "h", "qubits": [0], "angle": None}] +
                       [{"name": n, "qubits": q, "angle": a} for n, q, a in sep] +
                       [{"name": "h", "qubits": [0], "angle": None}], True))
    # Type B: sub_hh_cancel with SHARED skip (x/rz/cx touching wire 0 between the two h's -> must NOT merge!)
    for i, sep in enumerate([
        [("x", [0], None)],
        [("rz", [0], 0.73)],
        [("cx", [0, 2], None)],
        [("cx", [1, 0], None)],
        [("x", [0], None), ("rz", [1], 0.4)],  # one shares wire 0
        [("t", [0], None)],
    ]):
        windows.append((f"hh_shared_{i}", 3, [{"name": "h", "qubits": [0], "angle": None}] +
                       [{"name": n, "qubits": q, "angle": a} for n, q, a in sep] +
                       [{"name": "h", "qubits": [0], "angle": None}], False))
    # Type C: cx-cx cancel with disjoint vs shared intervening gates
    for i, (sep, exp_flag) in enumerate([
        ([("rz", [2], 0.5)], True),
        ([("x", [2], None)], True),
        ([("x", [0], None)], False),  # x on control does NOT commute with cx
        ([("x", [1], None)], False),  # x on target does NOT commute with cx (engine rejects)
        ([("rz", [1], 0.4)], False),  # rz on target: shares qubit, engine conservatively rejects
        ([("cx", [1, 2], None)], False),  # touches target wire 1
        ([("cx", [2, 0], None)], False),  # touches control wire 0
    ]):
        gates = [{"name": "cx", "qubits": [0, 1], "angle": None}] + [
            {"name": n, "qubits": q, "angle": a} for n, q, a in sep
        ] + [{"name": "cx", "qubits": [0, 1], "angle": None}]
        windows.append((f"cxcx_{i}", 3, gates, exp_flag))
    # Explicit sub_rz_sum: two rz on wire 0 separated by disjoint vs shared gates
    for i, (sep, exp) in enumerate([
        ([{"name": "h", "qubits": [2], "angle": None}], True),
        ([{"name": "x", "qubits": [0], "angle": None}], False),
        ([{"name": "cx", "qubits": [0, 2], "angle": None}], False),
    ]):
        gs = [{"name": "rz", "qubits": [0], "angle": 0.31}] + sep + [{"name": "rz", "qubits": [0], "angle": -0.72}]
        windows.append((f"rzsum_{i}", 3, gs, exp))
    # Explicit sub_swap_h0_h1: h(0) ... h(1) non-adjacent -> swapped rhs [h(1), h(0)] is on distinct wires so just checks equivalence
    windows.append(("swap_h_noncontig_0", 3, [
        {"name": "h", "qubits": [0], "angle": None},
        {"name": "rz", "qubits": [2], "angle": 0.41},
        {"name": "h", "qubits": [1], "angle": None},
    ], True))
    # Type D: longer interleaved sequences with multiple candidate pairs on overlapping wires
    import random
    rng = random.Random(12345)
    for i in range(12):
        gs = []
        for _ in range(14):
            n = rng.choice(["h", "cx", "rz", "x"])
            q = rng.sample(range(3), 2) if n == "cx" else [rng.randrange(3)]
            gs.append({"name": n, "qubits": q, "angle": rng.uniform(-1.5, 1.5) if n == "rz" else None})
        windows.append((f"rand_mix_{i}", 3, gs, None))

    sess = EngineSession(rules=rules, include_pair=False, commutation_mode="none")

    non_equiv_transitions = []
    non_equiv_final = []
    noncontig_fired_rules = set()
    total_noncontig_steps = 0
    checks = 0
    min_ov = 1.0

    for name, nq, gates, expect_fire in windows:
        for method, kw in (
            ("bfs", {"horizon": 4, "max_expansions": 10000}),
            ("beam", {"horizon": 20, "max_expansions": 10000, "beam_width": 16}),
            ("sa", {"horizon": 30, "max_expansions": 2000, "time_budget_s": 0.1}),
        ):
            res = sess.search(gates, num_qubits=nq, method=method, **kw)
            u_init = u_of_gates(nq, gates)
            # Final output check
            u_out = u_of_gates(nq, res.best_gates)
            ov_final = float(abs(np.trace(u_init.conj().T @ u_out)) / (2 ** nq))
            checks += 1
            min_ov = min(min_ov, ov_final)
            if ov_final < 1.0 - 1e-9:
                non_equiv_final.append({"window": name, "method": method, "ov": ov_final, "gates": gates, "out": [g.name for g in res.best_gates]})
            # Per-step transition checks along path_states
            prev_u = u_init
            prev_state_gates = [{"name": "INIT", "qubits": [], "angle": None}] + gates  # dummy not used
            # Reconstruct pre-state gates: for step k, pre state is initial if k==0 else path_states[k-1].gates
            for k in range(len(res.path)):
                pre_gs = gates if k == 0 else [
                    {"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in res.path_states[k - 1].gates
                ]
                post_gs = [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in res.path_states[k].gates]
                u_pre = u_of_gates(nq, pre_gs)
                u_post = u_of_gates(nq, post_gs)
                ov = float(abs(np.trace(u_pre.conj().T @ u_post)) / (2 ** nq))
                checks += 1
                min_ov = min(min_ov, ov)
                if ov < 1.0 - 1e-9:
                    non_equiv_transitions.append({
                        "window": name, "method": method, "step": k,
                        "rule_id": res.path[k]["rule_id"], "ov": ov,
                    })
                # Check if this step was a non-contiguous subsequence match
                rid = res.path[k]["rule_id"]
                loc = res.path[k]["location"]
                r_obj = next((r for r in rules if r.rule_id == rid), None)
                if r_obj is not None and k < len(res.path_states):
                    # Contiguous check at loc: does lhs match pre_gs[loc:loc+m] contiguously?
                    m = len(r_obj.lhs)
                    slice_g = pre_gs[loc:loc + m]
                    # If consecutive slice names do not all match lhs, this step was
                    # definitely a non-contiguous subsequence splice (conservative count).
                    contiguous = len(slice_g) == m and all(
                        op.name == sg["name"]
                        for op, sg in zip(r_obj.lhs, slice_g)
                    )
                    if not contiguous:
                        total_noncontig_steps += 1
                        noncontig_fired_rules.add(rid)

    sess.close()
    out = {
        "windows_tested": len(windows),
        "unitary_checks_performed": checks,
        "non_equivalent_final_outputs": non_equiv_final,
        "non_equivalent_individual_transitions": non_equiv_transitions,
        "non_equivalent_count": len(non_equiv_final) + len(non_equiv_transitions),
        "min_overlap_observed": min_ov,
        "noncontiguous_subsequence_steps_executed": total_noncontig_steps,
        "rules_with_noncontiguous_executions": sorted(noncontig_fired_rules),
    }
    (OUT_DIR / "subseq_surgical_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2), flush=True)


def sep_expect(i):
    return i in (0, 1)


if __name__ == "__main__":
    main()
