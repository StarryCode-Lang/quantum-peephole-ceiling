"""Independent verification of verified_rules.json using Qiskit Operator.

Checks:
1. Every rule's U(lhs) and U(rhs) agree up to global phase via Qiskit Operator
   (independent of the fast custom simulator used during mining).
2. 200 randomly sampled rules embedded into real benchmark circuit contexts with
   random port-to-wire bijections preserve full-circuit Operator unitary (n<=10).
3. All rules load cleanly through src.engine.rules.load_discovered_rules.

Usage:
    python -m src.rules_discovery.verify_library
Exit code 0 iff all checks pass.
"""

from __future__ import annotations

import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import glob
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from .qasm_io import parse_qasm_gates


def build_qiskit_circuit(gates_json: list[dict], n: int) -> QuantumCircuit:
    qc = QuantumCircuit(n)
    for g in gates_json:
        name = g["name"]
        qs = g["qubits"]
        ang = g.get("angle", None)
        if name == "h":
            qc.h(qs[0])
        elif name == "x":
            qc.x(qs[0])
        elif name == "cx":
            qc.cx(qs[0], qs[1])
        elif name == "rz":
            qc.rz(float(ang), qs[0])
        elif name == "s":
            qc.s(qs[0])
        elif name == "t":
            qc.t(qs[0])
        elif name == "sdg":
            qc.sdg(qs[0])
        elif name == "tdg":
            qc.tdg(qs[0])
        elif name == "cz":
            qc.cz(qs[0], qs[1])
        elif name == "swap":
            qc.swap(qs[0], qs[1])
        else:
            raise ValueError(f"Unsupported gate in verify_library: {name}")
    return qc


def verify_library(
    path: str = "data/discovered_rules/verified_rules.json",
    report_path: str = "runs/rule_mining/verification_report.json",
    n_embed: int = 200,
) -> dict:
    t0 = time.time()
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rules = data["rules"]
    ids = set()
    n_qubits_dist: dict[str, int] = {}
    overlaps = []
    failures = []
    conj_checked = 0
    conj_fail = 0

    for idx, r in enumerate(rules):
        rid = r.get("id", f"idx_{idx}")
        if rid in ids:
            failures.append({"id": rid, "reason": "duplicate_id"})
        ids.add(rid)
        n = int(r["num_qubits"])
        n_qubits_dist[str(n)] = n_qubits_dist.get(str(n), 0) + 1
        try:
            qc_l = build_qiskit_circuit(r["lhs"], n)
            qc_r = build_qiskit_circuit(r["rhs"], n)
        except Exception as e:
            failures.append({"id": rid, "reason": f"circuit_build_error:{e}"})
            continue
        U_l = Operator(qc_l).data
        U_r = Operator(qc_r).data
        ov = float(abs(np.trace(U_l.conj().T @ U_r)) / (2 ** n))
        overlaps.append(ov)
        if ov < 1.0 - 1e-9:
            failures.append({"id": rid, "reason": "unitary_overlap_below_threshold", "overlap": ov})

        oc = r.get("original_conjugation")
        if oc is not None:
            conj_checked += 1
            l_recon = list(oc["L"]) + list(oc["S_old"])
            r_recon = list(oc["S_new"]) + list(oc["R"])
            l_norm = [[g["name"], g["qubits"], g.get("angle")] for g in l_recon]
            r_norm = [[g["name"], g["qubits"], g.get("angle")] for g in r_recon]
            lh_norm = [[g["name"], g["qubits"], g.get("angle")] for g in r["lhs"]]
            rh_norm = [[g["name"], g["qubits"], g.get("angle")] for g in r["rhs"]]
            if l_norm != lh_norm or r_norm != rh_norm:
                conj_fail += 1

    # Context embedding test on random sample of 200 rules with non-identity port bijections
    rng = random.Random(20261231)
    # Load real benchmark circuits on manageable wire counts for context gates
    context_pools = []
    for f in sorted(glob.glob("data/benchmarks/**/*.qasm", recursive=True))[:120]:
        try:
            gates, nq = parse_qasm_gates(Path(f).read_text(encoding="utf-8", errors="ignore"), decompose=True, max_gates=1500)
            if 4 <= nq <= 10 and len(gates) >= 10:
                context_pools.append((f, gates, nq))
        except Exception:
            continue
    sample_rules = rng.sample(rules, min(n_embed, len(rules)))
    embed_failures = []
    embed_overlaps = []
    embed_ntot_dist: dict[str, int] = {}
    non_identity_perm_count = 0
    for r in sample_rules:
        k = int(r["num_qubits"])
        fpath, cgates, nq = rng.choice(context_pools)
        lo_n = max(4, k)
        hi_n = max(lo_n, min(8, max(4, nq)))
        n_total = rng.randint(lo_n, hi_n)
        wires = sorted(rng.sample(range(nq), n_total)) if nq >= n_total else list(range(n_total))
        wire_set = set(wires)
        ctx = [g for g in cgates if all(q in wire_set for q in g[1])]
        # Build context sequences using actual wires (fallback random structured context on n_total wires)
        pre: list[tuple] = []
        post: list[tuple] = []
        for _ in range(rng.randint(3, 7)):
            if ctx and rng.random() < 0.75:
                g = rng.choice(ctx)
                # remap context gate into n_total wires deterministically
                qs = tuple(wires[q % len(wires)] for q in g[1])
                if len(set(qs)) != len(qs):
                    continue
                g2 = (g[0], qs, g[2])
            else:
                if rng.random() < 0.45:
                    a, b = rng.sample(wires, 2)
                    g2 = ("cx", (a, b), None)
                else:
                    q = rng.choice(wires)
                    g2 = ("rz", (q,), float(rng.choice([0.7853981634, -0.5235987756, math.pi / 2])))
            if g2[0] == "cx" or g2[0] == "h" or g2[0] == "rz":
                (pre if rng.random() < 0.5 else post).append(g2)
        # Choose port-to-wire bijection: random permutation of k wires chosen among n_total
        target_wires = sorted(rng.sample(wires, k))
        port_map = dict(zip(range(k), rng.sample(target_wires, k)))  # port p -> wire port_map[p]
        if any(port_map[p] != p for p in range(k)):
            non_identity_perm_count += 1

        lhs_emb = []
        for g in r["lhs"]:
            qs = [port_map[q] for q in g["qubits"]]
            lhs_emb.append((g["name"], tuple(qs), g.get("angle")))
        rhs_emb = []
        for g in r["rhs"]:
            qs = [port_map[q] for q in g["qubits"]]
            rhs_emb.append((g["name"], tuple(qs), g.get("angle")))

        before = list(pre) + lhs_emb + list(post)
        after = list(pre) + rhs_emb + list(post)
        n_circ = max(wires) + 1
        assert n_circ <= 10
        embed_ntot_dist[str(n_circ)] = embed_ntot_dist.get(str(n_circ), 0) + 1

        def to_qc(gs):
            qc = QuantumCircuit(n_circ)
            for nm, qs, ang in gs:
                if nm == "h":
                    qc.h(qs[0])
                elif nm == "x":
                    qc.x(qs[0])
                elif nm == "cx":
                    qc.cx(qs[0], qs[1])
                elif nm == "rz":
                    qc.rz(float(ang), qs[0])
            return qc

        Ub = Operator(to_qc(before)).data
        Ua = Operator(to_qc(after)).data
        ov = float(abs(np.trace(Ub.conj().T @ Ua)) / (2 ** n_circ))
        embed_overlaps.append(ov)
        if ov < 1.0 - 1e-9:
            embed_failures.append({"id": r["id"], "overlap": ov, "port_map": port_map})

    # Engine loader integration check (read-only import)
    engine_load_count = None
    engine_load_error = None
    try:
        from src.engine.rules import load_discovered_rules
        loaded = load_discovered_rules(path)
        engine_load_count = len(loaded)
    except Exception as e:
        engine_load_error = f"{type(e).__name__}: {e}"

    passed = (
        not failures
        and conj_fail == 0
        and not embed_failures
        and engine_load_count == len(rules)
        and len(rules) > 0
    )
    report = {
        "passed": bool(passed),
        "rules_file": path,
        "rules_checked": len(rules),
        "qiskit_operator_min_overlap": min(overlaps) if overlaps else None,
        "qiskit_operator_mean_overlap": float(np.mean(overlaps)) if overlaps else None,
        "num_qubits_distribution": n_qubits_dist,
        "rule_unitary_failures": len(failures),
        "rule_unitary_failure_examples": failures[:10],
        "original_conjugation_checked": conj_checked,
        "original_conjugation_mismatches": conj_fail,
        "context_embedding": {
            "tested": len(sample_rules),
            "passed": len(sample_rules) - len(embed_failures),
            "failed": len(embed_failures),
            "min_overlap": min(embed_overlaps) if embed_overlaps else None,
            "n_total_distribution": embed_ntot_dist,
            "non_identity_port_maps": non_identity_perm_count,
            "failure_examples": embed_failures[:5],
            "context_sources": len(context_pools),
        },
        "engine_load_discovered_rules_count": engine_load_count,
        "engine_load_error": engine_load_error,
        "elapsed_s": round(time.time() - t0, 2),
    }
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    import math
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", default="data/discovered_rules/verified_rules.json")
    ap.add_argument("--report", default="runs/rule_mining/verification_report.json")
    ap.add_argument("--n-embed", type=int, default=200)
    args = ap.parse_args()
    rep = verify_library(args.path, args.report, args.n_embed)
    print(json.dumps(rep, indent=2))
    sys.exit(0 if rep["passed"] else 1)
