"""Red-team pre-registration git audit and independent r4 recomputation."""
from __future__ import annotations

import json
import math
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "verification_suite" / "redteam_metrics"
sys.path.insert(0, str(ROOT))


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip()


def git_log(path: str) -> list[dict]:
    out = git("log", "--format=%H%x1f%ci%x1f%s", "--", path)
    rows = []
    for line in out.splitlines():
        if line.strip():
            h, ci, s = line.split("\x1f", 2)
            rows.append({"hash": h, "date": ci, "subject": s})
    return rows


def git_log_added(path: str) -> list[dict]:
    out = git("log", "--diff-filter=A", "--format=%H%x1f%ci%x1f%s", "--", path)
    rows = []
    for line in out.splitlines():
        if line.strip():
            h, ci, s = line.split("\x1f", 2)
            rows.append({"hash": h, "date": ci, "subject": s})
    return rows


def main() -> None:
    tracked = [
        "verification_suite/metrics_spec.json",
        "verification_suite/verify_claims.py",
        "verification_suite/independent_equiv.py",
        "verification_suite/run_window_verification.py",
        "verification_suite/run_equivalence_scale.py",
        "verification_suite/run_corpus_scale.py",
        "src/benchmarks/equivalence.py",
        "verification_suite/results/engine_speedup.json",
        "verification_suite/results/window_budget_compare.json",
        "verification_suite/results/window_hard_w20.json",
        "verification_suite/results/equivalence_scale.json",
        "verification_suite/results/corpus_scale.json",
        "verification_suite/results/discovered_rules_independent_audit.json",
        "data/discovered_rules/verified_rules.json",
        "data/rules/quartz_rule_library.json",
        "data/benchmark_corpus/manifest.jsonl",
        "baselines/pre_overhaul/engine_baseline.json",
        "baselines/pre_overhaul/baseline_windows.json",
        "runs/rust_engine/crosswalk_report.json",
    ]
    timeline = {}
    for p in tracked:
        full = git_log(p)
        added = git_log_added(p)
        status = git("status", "--short", "--", p)
        timeline[p] = {
            "first_commit": added[-1] if added else None,
            "latest_commit": full[0] if full else None,
            "n_commits": len(full),
            "git_status_short": status,
            "tracked_in_git": bool(full),
        }

    spec_log = git_log("verification_suite/metrics_spec.json")
    first_spec_hash = spec_log[-1]["hash"] if spec_log else None
    spec_first_bytes = subprocess.run(
        ["git", "show", f"{first_spec_hash}:verification_suite/metrics_spec.json"],
        cwd=ROOT, capture_output=True, check=True,
    ).stdout
    cur_spec_bytes = (ROOT / "verification_suite" / "metrics_spec.json").read_bytes()
    spec_byte_identical = spec_first_bytes == cur_spec_bytes
    spec_latest_commit = spec_log[0]["hash"] if spec_log else None

    # verify_claims.py denominator/formula diff from first commit to current HEAD/worktree
    vc_first = git("show", f"{git_log('verification_suite/verify_claims.py')[-1]['hash']}:verification_suite/verify_claims.py")

    # ---------------- r4 independent recomputation ----------------
    disc_raw = json.loads((ROOT / "data/discovered_rules/verified_rules.json").read_text(encoding="utf-8"))
    disc_rules = disc_raw["rules"] if isinstance(disc_raw, dict) else disc_raw
    q_lib = json.loads((ROOT / "data/rules/quartz_rule_library.json").read_text(encoding="utf-8"))
    q_all = q_lib["rules"]
    q_quartz = [r for r in q_all if r.get("rule_family") == "quartz_v1" or ("source" in r and "target" in r and r.get("rule_family") not in ("pair_v1", "structural_exchange_v1"))]

    def norm_ops(ops):
        out = []
        for g in ops:
            qs = tuple(int(x) for x in g["qubits"])
            # canonical qubit tuple as given (wire order matters for cx); angle rounded exactly as float
            a = g.get("angle", None)
            p = g.get("param", None)
            params = g.get("params", None)
            akey = ("angle", round(float(a), 12)) if a is not None else None
            if p is not None:
                akey = ("param", str(p))
            elif params:
                p0 = params[0]
                akey = ("param", str(p0)) if isinstance(p0, str) else ("angle", round(float(p0), 12))
            out.append((str(g["name"]), qs, akey))
        return tuple(out)

    def disc_sig(r):
        return (int(r["num_qubits"]), norm_ops(r["lhs"]), norm_ops(r["rhs"]))

    def q_sig(r):
        src = r["source"]["operations"]
        tgt = r["target"]["operations"]
        # convert param strings in quartz to param tags (note parameter binding affects target!)
        pb = json.dumps(r.get("parameter_binding", {}), sort_keys=True)
        return (int(r["source"]["num_qubits"]), norm_ops(src), norm_ops(tgt), pb)

    disc_sigs = [disc_sig(r) for r in disc_rules]
    distinct_disc_sigs = len(set(disc_sigs))
    q_nonempty = [r for r in q_quartz if r["source"].get("operations")]
    q_sigs = {q_sig(r) for r in q_nonempty}

    # overlap check by (num_qubits, lhs_ops) ignoring parameter binding nuances, and exact full sig
    disc_lhs = {(s[0], s[1]) for s in disc_sigs}
    q_lhs = {(int(r["source"]["num_qubits"]), norm_ops(r["source"]["operations"])) for r in q_nonempty}
    lhs_overlap_with_quartz = len(disc_lhs & q_lhs)
    # exact (nq, lhs, rhs) ignoring pb string:
    q_full_npb = {(int(r["source"]["num_qubits"]), norm_ops(r["source"]["operations"]), norm_ops(r["target"]["operations"])) for r in q_nonempty}
    disc_full_npb = {(s[0], s[1], s[2]) for s in disc_sigs}
    exact_overlap_with_quartz = len(disc_full_npb & q_full_npb)

    from src.engine import load_quartz_rules, load_discovered_rules
    q_loaded_full, st_full = load_quartz_rules("full", return_stats=True)
    q_loaded_e44, st_e44 = load_quartz_rules("e44_core_v1", return_stats=True)
    disc_loaded = load_discovered_rules(str(ROOT / "data/discovered_rules/verified_rules.json"))
    # Also check how many distinct PatternRule templates load_discovered_rules produces (some may collapse on compile)
    disc_pattern_sigs = {(r.num_qubits, tuple((o.name, o.qubits, o.angle, o.param) for o in r.lhs), tuple((o.name, o.qubits, o.angle, o.param) for o in r.rhs)) for r in disc_loaded}

    active_usable = len(q_loaded_full) + distinct_disc_sigs
    r4_149 = active_usable / 149.0
    r4_1474 = active_usable / 1474.0
    # stricter: exclude discovered rules that duplicate an existing Quartz template exactly
    novel_disc = len(disc_full_npb - q_full_npb)
    active_novel_vs_quartz = len(q_loaded_full) + novel_disc

    # Independent Qiskit Operator check on random 100 discovered rules
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator
    import numpy as np

    def rule_to_qc(ops, nq, angle_map=None):
        qc = QuantumCircuit(nq)
        for name, qs, akey in norm_ops(ops):
            ang = None
            if akey and akey[0] == "angle":
                ang = akey[1]
            elif akey and akey[0] == "param":
                if angle_map is not None and akey[1] in angle_map:
                    ang = angle_map[akey[1]]
                else:
                    ang = 0.7137  # generic fixed value for param if no binding supplied
            if name == "cx":
                qc.cx(*qs)
            elif name in ("rz", "rx", "ry", "p"):
                getattr(qc, name)(ang if ang is not None else 0.7137, qs[0])
            elif name in ("h", "x", "y", "z", "s", "sdg", "t", "tdg"):
                getattr(qc, name)(*qs)
            elif name == "swap":
                qc.swap(*qs)
            elif name == "cz":
                qc.cz(*qs)
            elif name == "ccx":
                qc.ccx(*qs)
            else:
                raise ValueError(f"unhandled gate {name}")
        return qc

    rng = random.Random(20261230)
    sample_idx = rng.sample(range(len(disc_rules)), 100)
    op_pass = 0
    op_fail = 0
    op_skipped = 0
    fail_examples = []
    for idx in sample_idx:
        r = disc_rules[idx]
        nq = int(r["num_qubits"])
        try:
            qa = rule_to_qc(r["lhs"], nq)
            qb = rule_to_qc(r["rhs"], nq)
        except Exception as e:
            op_skipped += 1
            continue
        ua, ub = Operator(qa).data, Operator(qb).data
        ov = abs(np.trace(ua.conj().T @ ub)) / (2 ** nq)
        if ov >= 1 - 1e-9:
            op_pass += 1
        else:
            op_fail += 1
            fail_examples.append({"index": idx, "overlap": ov, "lhs": r["lhs"][:3]})

    # Also check raw disc file summary
    summary_in_file = disc_raw.get("summary") if isinstance(disc_raw, dict) else None

    out = {
        "timeline": timeline,
        "spec_first_commit_hash": first_spec_hash,
        "spec_first_commit_date": spec_log[-1]["date"] if spec_log else None,
        "spec_latest_commit_hash": spec_latest_commit,
        "spec_byte_identical_first_to_current": spec_byte_identical,
        "spec_all_commit_hashes": [c["hash"] for c in spec_log],
        "verify_claims_first_version_had_1474_denominator": "quartz_count + distinct_disc" in vc_first and "quartz_count" in vc_first,
        "r4": {
            "discovered_file_rule_count": len(disc_rules),
            "discovered_distinct_canonical_template_count": distinct_disc_sigs,
            "discovered_patternrule_distinct_after_loader": len(disc_pattern_sigs),
            "quartz_library_total_entries": len(q_all),
            "quartz_v1_rule_family_count": len(q_quartz),
            "quartz_v1_nonempty_source_count": len(q_nonempty),
            "quartz_loader_full_loaded": len(q_loaded_full),
            "quartz_loader_full_stats": st_full,
            "quartz_loader_e44_loaded": len(q_loaded_e44),
            "quartz_loader_e44_stats": st_e44,
            "discovered_loader_loaded": len(disc_loaded),
            "discovered_lhs_overlap_count_with_quartz_lhs": lhs_overlap_with_quartz,
            "discovered_exact_template_overlap_with_quartz": exact_overlap_with_quartz,
            "active_usable_numerator": active_usable,
            "r4_vs_149": r4_149,
            "r4_vs_1474": r4_1474,
            "r4_vs_1474_quartz_only_baseline_also_vs_loaded_1462": active_usable / len(q_loaded_full),
            "discovered_novel_vs_quartz_exact": novel_disc,
            "active_usable_excluding_quartz_duplicates": active_novel_vs_quartz,
            "r4_novel_vs_149": active_novel_vs_quartz / 149.0,
            "r4_novel_vs_1474": active_novel_vs_quartz / 1474.0,
            "operator_spotcheck_n": 100,
            "operator_spotcheck_pass": op_pass,
            "operator_spotcheck_fail": op_fail,
            "operator_spotcheck_skipped": op_skipped,
            "operator_fail_examples": fail_examples,
            "disc_file_summary": summary_in_file,
        },
    }
    (OUT_DIR / "part1_prereg_r4.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "timeline"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
