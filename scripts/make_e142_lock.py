"""Generate pre-registered lock JSON and frozen input QASM files for E142 (run once before lock commit).

Does NOT run pytket passes or routing on confirmatory circuits. Reads static candidate metadata
built pre-lock from pure QASM NAM preprocessing + projective-unitary fingerprints, selects 48
circuits deterministically by fixed-salt SHA-256 order, writes frozen input QASMs into
docs/research/e142_locked_inputs/ (LF bytes) and docs/research/prereg_e142_lock.json.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np
from qiskit import QuantumCircuit, QuantumRegister, qasm2
from qiskit.quantum_info import Operator
from scipy.stats import binom

ROOT = pathlib.Path(__file__).resolve().parents[1]

NAME_PAIRS = [("za", "ab"), ("data", "anc"), ("pa", "qb"), ("tar", "anc"), ("ra", "sa")]
ALPHA = 0.05
M_FAMILY = 4
ALPHA_J = ALPHA / M_FAMILY  # 0.0125


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: pathlib.Path) -> str:
    return sha256_bytes(p.read_bytes())


def critical_k(n: int, p0: float, alpha: float) -> int:
    for k in range(0, n + 1):
        if binom.sf(k - 1, n, p0) < alpha:
            return k
    return n + 1


def main() -> None:
    if "--help" in sys.argv or "-h" in sys.argv:
        print("Usage: make_e142_lock.py [--help] [--write-lock]\nGenerate E142 lock JSON once before lock commit. Refuses to write without explicit --write-lock flag.")
        return
    if "--write-lock" not in sys.argv:
        raise SystemExit("Refusing to write/modify lock without explicit --write-lock flag (lock is immutable once committed).")
    prereg_path = ROOT / "docs/research/prereg_e142_wire_contract.md"
    assert prereg_path.exists(), "prereg md must exist before lock generation"
    commit_c1 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()

    cand_doc = json.loads((ROOT / "runs/probe_label_contract/untouched_fps_exact.json").read_text(encoding="utf-8"))
    cands = [c for c in cand_doc["cands"] if 5 <= c["cx_nam"] <= 180 and 3 <= c["n"] <= 10]
    # deduplicate defensively by fp and sort by fixed-salt hash
    by_fp = {}
    for c in cands:
        by_fp[c["fp"]] = c
    cands = sorted(by_fp.values(), key=lambda c: hashlib.sha256(("e142_confirm_order_v1:" + c["fp"]).encode()).hexdigest())
    assert len(cands) >= 48, f"insufficient untouched candidates: {len(cands)}"
    chosen = cands[:48]

    in_dir = ROOT / "docs/research/e142_locked_inputs"
    in_dir.mkdir(parents=True, exist_ok=True)

    circuits = []
    for idx, c in enumerate(chosen):
        # build deterministic normalized NAM input kernel from origin QASM (pure static preprocessing only)
        raw = qasm2.load(str(ROOT / c["path"]), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        last_u = -1
        for j, inst in enumerate(raw.data):
            nm = inst.operation.name
            if nm not in ("measure", "barrier"):
                last_u = j
        k = QuantumCircuit(name=raw.name)
        for r in raw.qregs:
            k.add_register(QuantumRegister(r.size, r.name))
        for j, inst in enumerate(raw.data):
            if j <= last_u and inst.operation.name != "barrier":
                k.append(inst.operation, [raw.find_bit(q).index for q in inst.qubits], [])
        k.global_phase = raw.global_phase
        from qiskit import transpile
        qc0 = transpile(k, basis_gates=["h", "x", "rz", "cx"], optimization_level=0, seed_transpiler=0)

        if idx % 2 == 0:
            representation = "single"
            q_rep = qc0.copy()
            reg_names = None
            cut = None
        else:
            representation = "multi_split"
            pair = NAME_PAIRS[(idx // 2) % len(NAME_PAIRS)]
            reg_names = list(pair)
            n = qc0.num_qubits
            cut = (n + 1) // 2
            r0 = QuantumRegister(cut, pair[0])
            r1 = QuantumRegister(n - cut, pair[1])
            q_rep = QuantumCircuit(r0, r1, name=f"e142_c{idx:02d}")
            # positional mapping i -> i preserves unitary exactly
            for inst in qc0.data:
                qpos = [qc0.find_bit(q).index for q in inst.qubits]
                q_rep.append(inst.operation, qpos, [])
            q_rep.global_phase = qc0.global_phase
            u0 = np.asarray(Operator(qc0).data)
            u1 = np.asarray(Operator(q_rep).data)
            assert abs(np.trace(u0.conj().T @ u1)) / u0.shape[0] >= 1.0 - 1e-10

        qasm_text = qasm2.dumps(q_rep).replace("\r\n", "\n")
        qasm_rel = f"docs/research/e142_locked_inputs/circ_{idx:02d}.qasm"
        qasm_bytes = qasm_text.encode("utf-8")
        (ROOT / qasm_rel).write_bytes(qasm_bytes)

        reloaded = qasm2.loads(qasm_text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        u_rep = np.asarray(Operator(q_rep).data)
        u_re = np.asarray(Operator(reloaded).data)
        assert abs(np.trace(u_rep.conj().T @ u_re)) / u_rep.shape[0] >= 1.0 - 1e-10
        assert len(reloaded.qregs) == (1 if representation == "single" else 2)

        circuits.append({
            "circuit_id": f"c{idx:02d}",
            "qasm_path": qasm_rel,
            "origin_path": c["path"],
            "origin_tag": c["tag"],
            "fingerprint": c["fp"],
            "n": int(q_rep.num_qubits),
            "n_qregs": int(len(q_rep.qregs)),
            "representation": representation,
            "reg_names": reg_names,
            "cut": cut,
            "cx_nam": int(q_rep.count_ops().get("cx", 0)),
        })

    # verify pairwise distinct fingerprints
    fps = [c["fingerprint"] for c in circuits]
    assert len(set(fps)) == 48, "fingerprints not pairwise distinct"
    n_single = sum(1 for c in circuits if c["n_qregs"] == 1)
    assert n_single == 24

    code_files = [
        "docs/research/prereg_e142_wire_contract.md",
        "docs/theory/wire_contract_pushdown.md",
        "docs/theory/THEOREM_REGISTRY.md",
        "src/wire_contract.py",
        "tests/test_wire_contract.py",
        "scripts/make_e142_lock.py",
        "scripts/run_e142_wire_contract.py",
        "scripts/verify_e142_wire_contract.py",
        "scripts/finalize_e142_manifest.py",
    ]
    file_sha = {}
    for rel in code_files:
        file_sha[rel] = sha256_file(ROOT / rel)
    for c in circuits:
        file_sha[c["qasm_path"]] = sha256_file(ROOT / c["qasm_path"])

    k1_crit = critical_k(48, 0.05, ALPHA_J)
    k2_crit = critical_k(24, 0.02, ALPHA_J)
    k3_crit = critical_k(48, 0.02, ALPHA_J)
    assert (k1_crit, k2_crit, k3_crit) == (7, 3, 5)

    protocol = {
        "basis": ["h", "x", "rz", "cx"],
        "prep": {"optimization_level": 0, "seed_transpiler": 0},
        "routing": {"optimization_level": 3, "seeds": [0, 1, 2, 3, 4], "backend_seed": 2026},
        "topologies": {"primary": "line", "secondary_descriptive": "hh", "size_rule": "exact num_qubits = circuit n"},
        "equiv_contract": {
            "description": "projective unitary equivalence |Tr(U_out^dag U_ref)|/d >= 1 - 1e-8 and unitarity error <= 1e-8 (and leakage <= 1e-8 where N_phys > n), on explicit port maps (position for O_pos, (reg_name,index) labels for O_lbl, composed ip_comp/fp_comp for layout pushdown)",
            "ov_threshold": 1.0 - 1e-8,
            "err_threshold": 1e-8,
        },
        "primary_hypothesis": "H1_wire_contract",
        "alpha_family": ALPHA,
        "m_family": M_FAMILY,
        "alpha_per_test": ALPHA_J,
        "multiplicity_correction": "Bonferroni m=4 across T1..T4; Hb tested separately as backup family m_b=1 at alpha=0.05",
        "T1": {
            "target": "prevalence of official TketPass(FullPeepholeOptimise()) label-aligned non-equivalence (ov_label < 1-1e-8)",
            "p0": 0.05,
            "n_itt": 48,
            "critical_k_pass_min": k1_crit,
            "denominator_rule": "ITT conservative denominator = all 48 locked circuits; TIMEOUT/ERROR circuits counted in denominator and NEVER counted as observed failures (bias is against H1)",
            "pass_rule": f"one-sided exact binomial sf(k1-1, 48, 0.05) < {ALPHA_J} (equivalent to k1 >= {k1_crit})",
        },
        "T2": {
            "target": "single-register representation stratum (n_qregs==1, static locked property) label-aligned non-equivalence prevalence",
            "p0": 0.02,
            "n_itt": 24,
            "critical_k_pass_min": k2_crit,
            "denominator_rule": "ITT conservative denominator = all 24 locked single-register circuits; TIMEOUT/ERROR counted in denominator, never in numerator",
            "pass_rule": f"one-sided exact binomial sf(k2-1, 24, 0.02) < {ALPHA_J} (equivalent to k2 >= {k2_crit})",
        },
        "T3": {
            "target": "silent positional non-equivalence of official TketPass: ov_pos < 1-1e-8 AND zero warnings emitted at call site even under warnings.simplefilter('always')",
            "p0": 0.02,
            "n_itt": 48,
            "critical_k_pass_min": k3_crit,
            "denominator_rule": "ITT conservative denominator = all 48 locked circuits; TIMEOUT/ERROR counted in denominator, never in numerator",
            "pass_rule": f"one-sided exact binomial sf(k3-1, 48, 0.02) < {ALPHA_J} (equivalent to k3 >= {k3_crit})",
        },
        "T4": {
            "target": "sound repair + zero-gate pushdown non-inferiority on primary topology line",
            "soundness_gate": "over verifier-completed runs: SafeTketPass positional ov_pos>=1-1e-8 and qubit order preserved on 100% (and >=40 circuits checked); logical matSWAP/noSwaps/pushdown contract ov>=1-1e-8 on 100% (>=40 checked); routed cells of Qiskit_L3/matSWAP/noSwaps/pushdown equiv_ok==1 on 100% of completed routed runs; pushdown extra_explicit_swaps == 0",
            "primary_metric": "d_c = mean_{s in {0..4}} twoq_cx(pushdown) - mean_s twoq_cx(matSWAP) on topology line",
            "delta_NI_CX": 1.0,
            "n_cc_min": 40,
            "bootstrap_B": 10000,
            "bootstrap_seed": 20261230,
            "pass_rule": f"G_sound True AND n_cc_line >= 40 AND bootstrap one-sided upper quantile (1-{ALPHA_J}) of mean(d_c) < 1.0 AND max LOCO mean(d_{{-c}}) < 1.0",
            "aggregation": "average 5 seeds per circuit per arm first, then circuit-cluster bootstrap (each circuit is a cluster of size 1 after seed averaging; bootstrap resamples circuits with replacement)",
        },
        "Hb": {
            "target": "backup hypothesis: pushdown strictly reduces routed 2q vs noSwaps (allow_swaps=False) on primary topology line",
            "alpha": 0.05,
            "m_family": 1,
            "primary_metric": "d2_c = mean_s twoq_cx(noSwaps) - mean_s twoq_cx(pushdown) on topology line (positive means pushdown saves 2q)",
            "n_cc_min": 30,
            "signflip_draws": 200000,
            "signflip_seed": 20261231,
            "pass_rule": "n_cc >= 30 AND bootstrap one-sided 95% lower quantile (0.05) of mean(d2_c) > 0 AND one-sided Monte-Carlo sign-flip p_mc < 0.05 AND min LOCO mean(d2_{-c}) > 0",
        },
        "ci_convention": "Report point estimate, exact Clopper-Pearson interval at level (1 - alpha_per_test) for T1-T3 and (0.95) for Hb, plus bootstrap percentile interval at quantiles matching per-test one/two-sided alpha explicitly stated per metric; also report complete-case rates separately labeled",
        "state_counts": "OK_EQUIV / FAIL_EQUIV / TIMEOUT / ERROR reported separately; EXACT_* window-search states are not used in E142 (no window search engine involved); no finite-horizon non-escape claim",
        "budgets": {
            "circuit_timeout_s_driver": 90,
            "circuit_timeout_s_verifier": 180,
            "workers_driver": 2,
            "workers_verifier": 3,
            "blas_threads_per_worker": 1,
            "aer_max_parallel_threads": 1,
            "total_round_minutes_cap": 120,
        },
        "verifier_authority": "Final authoritative verdicts are written ONLY by scripts/verify_e142_wire_contract.py into summary.json and verifier_report.json after G_integrity, G_sound and tamper checks; driver writes raw_rows.csv, circuit_status.csv and stage_metrics.json explicitly labeled DRIVER_STAGE_METRICS_NOT_VERDICT",
        "verifier_exit_codes": "exit 0 iff integrity_pass AND tamper_all_passed AND soundness_pass (hypothesis falsification yields exit 0 with final_H1_verdict FALSIFIED or INCONCLUSIVE — exit 0 is NOT a hypothesis PASS certificate); exit 2 otherwise",
        "reproduction_target": "Level 3 (independent fresh-process rerun from git-committed locked input QASM files by standalone verifier with independent layout computation and dual unitary oracles) + independent CSV re-aggregation; Level 4 (different machine / external human team) NOT claimed",
    }

    lock = {
        "experiment_id": "E142_CROSS_TOOL_WIRE_CONTRACT",
        "round": 35,
        "created_before_measurement_utc": datetime.now(timezone.utc).isoformat(),
        "commit_C1": commit_c1,
        "prereg_path": "docs/research/prereg_e142_wire_contract.md",
        "topic_note_path": "docs/research/e142_topic_note.md",
        "known_counterexamples_and_exclusions": [
            "E141 qpeexact_n8 label-listing case (and grover_n8) excluded from confirm pool; pure round-trip register listing permutation is known pytket behavior (issue #534) and is NOT claimed as a new bug",
            "pytket issues #411/#421 document tk_to_qiskit default ignoring implicit swaps when flag unset; novelty claimed ONLY for official TketPass Qiskit PassManager boundary behavior + silent-warning statistics + layout pushdown theorem/adapter + layout-conjugated verification",
            "pd == id circuits (no implicit permutation) are INCLUDED in T1/T3 denominators (not cherry-picked out); in T2 single-register stratum pd==id circuits cannot fail ov_label",
            "alphabetical name pairs ('q','psi') and ('r','s') are included in multi_split so TketPass is not stacked with non-alpha names only",
            "pushdown forbidden and raises NonUnitaryBoundaryError on mid-circuit measurement / classical feed-forward; pure unitary kernels only in E142",
        ],
        "protocol": protocol,
        "circuit_count": 48,
        "circuits": circuits,
        "file_sha256": file_sha,
    }
    lock_path = ROOT / "docs/research/prereg_e142_lock.json"
    data = json.dumps(lock, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    lock_path.write_bytes(data)
    prov = {
        "normalization": "strip strictly terminal measure/barrier, then qiskit.transpile(basis_gates=['h','x','rz','cx'], optimization_level=0, seed_transpiler=0); multi_split relabels positions i->i into two named QuantumRegisters without altering gates or unitary",
        "candidate_filter": "static pure unitary kernel 3<=n<=10, 5<=cx_nam<=180, projective unitary SHA-256 fingerprint not in pre-lock pilot/probe touched fingerprints",
        "order_salt": "e142_confirm_order_v1:",
        "name_pairs_cycle": NAME_PAIRS,
        "origins": [
            {"circuit_id": c["circuit_id"], "origin_path": c["origin_path"], "origin_tag": c["origin_tag"], "fingerprint": c["fingerprint"]}
            for c in circuits
        ],
    }
    (in_dir / "PROVENANCE.json").write_bytes(json.dumps(prov, sort_keys=True, indent=2).encode("utf-8") + b"\n")
    print("LOCK_WRITTEN", sha256_bytes(data), "n_circuits", len(circuits), "n_single", n_single, "crit_k", (k1_crit, k2_crit, k3_crit))


if __name__ == "__main__":
    main()
