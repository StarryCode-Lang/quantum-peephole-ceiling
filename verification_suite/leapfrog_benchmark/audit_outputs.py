"""Independent post-hoc re-audit of saved output circuits from a leapfrog run.

Re-loads pickled circuits from disk and re-verifies with:
  - structural native basis + directed-edge audit
  - exact symbolic routed check when H-free, else Qiskit Operator Frobenius (n<=8) or
    Aer statevector with a DIFFERENT seed and MORE probes (n_samples=24 -> 16-24 probes)
"""

from __future__ import annotations

import json
import os
import pickle
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from qiskit.quantum_info import Operator  # noqa: E402

from src.hybrid_opt.equiv import (
    layout_unitary_matrix,
    to_sim_basis,
    verify_routed_equivalence,
)  # noqa: E402
from verification_suite.leapfrog_benchmark.topology_defs import (
    audit_native_directed,
    make_bench_topology,
)  # noqa: E402


def re_audit_one(qc_ref, pkl_path, ip, fp, topo_name: str) -> dict:
    d = pickle.load(open(pkl_path, "rb"))
    qc = d if hasattr(d, "data") else d["circuit"]
    topo = make_bench_topology(topo_name, qc_ref.num_qubits)
    st = audit_native_directed(qc, topo)
    if not st["structural_ok"]:
        return {"reaudit_pass": False, "reason": "structural_fail", "struct": st}
    # First use independent L2 with a fresh seed
    ok2, m2, v2 = verify_routed_equivalence(
        qc_ref, qc, ip, fp, n_samples=24, seed=777777
    )
    # Also cross-check against exact Operator on n_phys <= 8 using FULL phase-aligned Frobenius
    n_phys = qc.num_qubits
    extra_ok = True
    extra_info = "not_run_n_phys_gt_8"
    if n_phys <= 8:
        try:
            u_ref = Operator(to_sim_basis(qc_ref)).data
            u_proj = layout_unitary_matrix(to_sim_basis(qc), ip, fp)
            tr = (u_ref.conj().T @ u_proj).trace()
            import numpy as np

            frob = (
                float(
                    np.linalg.norm(u_ref - np.conj(tr / abs(tr)) * u_proj)
                    / np.sqrt(1 << qc_ref.num_qubits)
                )
                if abs(tr) > 1e-30
                else 1e9
            )
            extra_ok = bool(frob <= 1e-9)
            extra_info = f"operator_frob={frob:.3e}"
        except Exception as e:
            extra_ok = False
            extra_info = f"operator_err:{e}"
    return {
        "reaudit_pass": bool(ok2 and extra_ok),
        "twoq_recomputed": int(st["twoq_native"]),
        "method1": m2,
        "val1": float(v2),
        "independent_check": extra_info,
    }


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "conf_v1"
    panel_p = sys.argv[2] if len(sys.argv) > 2 else "data/panels/leapfrog_confirm_v1.json"
    from . import resolve_run_dir
    run_dir = resolve_run_dir(tag)
    ckpt = os.path.join(run_dir, "ckpt.jsonl")
    if not os.path.exists(ckpt):
        ckpt = os.path.join(run_dir, "ckpt_audited.jsonl")
    panel = json.load(open(panel_p, encoding="utf-8"))
    key_name = (
        "circuits"
        if "circuits" in panel
        else ("holdout" if "holdout" in panel else list(panel)[-1])
    )
    qmap = {
        c["id"]: pickle.loads(__import__("base64").b64decode(c["qc_b64"]))
        for c in panel[key_name]
    }

    rows = [json.loads(l) for l in open(ckpt, encoding="utf-8") if l.strip()]
    by_key = {}
    for r in rows:
        by_key[r["key"]] = r
    n_ok_claim = 0
    n_pass = 0
    fails = []
    for r in by_key.values():
        if not r.get("ok"):
            continue
        n_ok_claim += 1
        qc_ref = qmap[r["id"]]
        pkl_path = r["circuit_pkl"]
        if not os.path.exists(pkl_path):
            cand = os.path.join(run_dir, "circuits", os.path.basename(str(pkl_path)))
            if os.path.exists(cand):
                r["circuit_pkl"] = cand
        res = re_audit_one(qc_ref, r["circuit_pkl"], r["ip"], r["fp"], r["topo"])
        r["reaudit"] = res
        if res["reaudit_pass"] and res["twoq_recomputed"] == r["twoq_native"]:
            n_pass += 1
        else:
            fails.append(
                {"key": r["key"], "res": res, "claimed_twoq": r["twoq_native"]}
            )
    out = {
        "n_ok_claimed": n_ok_claim,
        "n_reaudit_pass": n_pass,
        "n_fail": len(fails),
        "fails": fails,
        "verified_at": __import__("time").time(),
    }
    with open(os.path.join(run_dir, "reaudit_report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    # Write audited records to a separate file (preserves original ckpt.jsonl untouched for provenance and avoids Windows os.replace locks)
    aud_path = os.path.join(run_dir, "ckpt_audited.jsonl")
    if os.path.basename(os.path.normpath(run_dir)).startswith("leapfrog_conf_v1") and os.path.exists(aud_path):
        aud_path = os.path.join(run_dir, "ckpt_reaudited_latest.jsonl")
    with open(aud_path, "w", encoding="utf-8") as f:
        for r in by_key.values():
            f.write(json.dumps(r) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "fails"}, indent=2))


if __name__ == "__main__":
    main()

