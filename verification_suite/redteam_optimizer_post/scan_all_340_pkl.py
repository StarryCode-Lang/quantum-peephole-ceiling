"""Independent scan of ALL runs/hybrid_opt/saved_circuits/*.pkl for unitary blocks,
unexpanded/non-basis 2q residuals, and twoq_native vs actual 2q instruction count mismatch.
Cross-references checkpoint rows to see if any affected circuit was counted in holdout scores.
"""
import os, json, pickle, glob, collections

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "runs", "hybrid_opt", "saved_circuits", "*.pkl")))
    rd = os.path.join(ROOT, "runs", "hybrid_opt")
    ck_rows = []
    for fn in ("arm_a_holdout_pipe_ckpt.jsonl", "arm_a_holdout_bq_ckpt.jsonl"):
        for l in open(os.path.join(rd, fn), encoding="utf-8"):
            if not l.strip():
                continue
            rec = json.loads(l)
            if rec.get("status") == "OK" and isinstance(rec.get("result"), dict):
                ck_rows.append(rec["result"])
    # map normalized path -> checkpoint row(s)
    by_path = collections.defaultdict(list)
    for r in ck_rows:
        p = r.get("circuit_pkl_path")
        if p:
            by_path[os.path.normcase(os.path.normpath(p if os.path.isabs(p) else os.path.join(ROOT, p)))].append(r)

    summary = collections.Counter()
    anomalies = []
    counted_anomalies = []
    topo_gate_dist = collections.defaultdict(collections.Counter)
    for f in files:
        d = pickle.load(open(f, "rb"))
        qc = d["circuit"]
        topo = d.get("topo", "")
        ops = qc.count_ops()
        twoq_names = ("cx", "ecr", "cz")
        twoq_native = sum(int(ops.get(k, 0)) for k in twoq_names)
        # every 2-qubit instruction regardless of name
        twoq_inst = sum(1 for inst in qc.data if inst.operation.num_qubits == 2 and inst.operation.name not in ("barrier", "delay"))
        n_unitary = int(ops.get("unitary", 0))
        # non-basis 2q residual: 2q instruction not in cx/ecr/cz
        non_native_2q = twoq_inst - twoq_native
        # also check any gate not in expected basis (ignoring barrier/delay)
        expected_basis = {"ecr", "rz", "sx", "x"} if "ibm20" in topo else {"cx", "u"}
        other_names = sorted({k for k in ops if k not in expected_basis and k not in ("barrier", "delay")})
        for nm in ops:
            topo_gate_dist[topo][nm] += int(ops[nm])
        nf = os.path.normcase(os.path.normpath(f))
        linked = by_path.get(nf, [])
        # also try matching by basename because ckpt paths use backslashes
        if not linked:
            for k, v in by_path.items():
                if os.path.basename(k) == os.path.basename(nf):
                    linked = v
                    break
        summary["total_files"] += 1
        if n_unitary:
            summary["files_with_unitary"] += 1
        if non_native_2q:
            summary["files_with_non_native_2q"] += 1
        if other_names:
            summary["files_with_non_basis_gate_names"] += 1
        counted = any(r.get("ok") and r.get("equiv_ok_independent_recheck") and r.get("twoq_native") is not None for r in linked)
        rec = {
            "file": os.path.basename(f), "topo": topo,
            "twoq_native_cx_ecr_cz": twoq_native, "twoq_all_2q_instructions": twoq_inst,
            "unitary_blocks": n_unitary, "non_native_2q_count": non_native_2q,
            "non_basis_gate_names": other_names,
            "linked_ckpt_rows": len(linked),
            "counted_as_ok_in_ckpt": counted,
            "ckpt_twoq_values": sorted({r.get("twoq_native") for r in linked}),
        }
        if n_unitary or non_native_2q or twoq_native != twoq_inst:
            anomalies.append(rec)
            if counted:
                counted_anomalies.append(rec)

    out = {
        "summary": dict(summary),
        "all_anomaly_files_count": len(anomalies),
        "counted_anomaly_files_count": len(counted_anomalies),
        "counted_anomalies": counted_anomalies,
        "all_anomalies_sample": anomalies[:20],
        "gate_name_totals_by_topo": {k: dict(v) for k, v in topo_gate_dist.items()},
        "n_ckpt_pipeline_rows_linked": len({r.get("circuit_pkl_path") for r in ck_rows if r.get("circuit_pkl_path")}),
    }
    with open(os.path.join(OUT_DIR, "scan_all_340_pkl.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k not in ("all_anomalies_sample",)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
