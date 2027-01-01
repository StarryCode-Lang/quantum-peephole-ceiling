"""Driver for pre-registered leapfrog benchmark with resumable checkpoint and hard process kill.

Example:
  .venv/Scripts/python.exe -m verification_suite.leapfrog_benchmark.run --panel data/panels/leapfrog_confirm_v1.json --tag conf_v1 --budget 12 --workers 3
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import pickle
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", default="data/panels/leapfrog_confirm_v1.json")
    ap.add_argument("--split-key", default="circuits")
    ap.add_argument("--tag", default="conf_v1")
    ap.add_argument("--budget", type=float, default=12.0)
    ap.add_argument("--topologies", default="line,ibm_ecr")
    ap.add_argument(
        "--methods",
        default="L3_b5,L3_B,tzap_L3_B,FPO_L3_B,FPO_push_L3_B,L3_multilayout_B,LegacyPortfolio_B,H_leapfrog",
    )
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument(
        "--bq-cx-max",
        type=int,
        default=0,
        help="If >0 also run BQSKit_standalone_opt1 on circuits with logical_cx <= this threshold",
    )
    ap.add_argument("--limit-circuits", type=int, default=0)
    args = ap.parse_args()

    os.chdir(ROOT)
    panel = json.load(open(args.panel, encoding="utf-8"))
    circuits = panel[args.split_key]
    if args.limit_circuits > 0:
        circuits = circuits[: args.limit_circuits]
    topos = [t.strip() for t in args.topologies.split(",") if t.strip()]
    methods = [m.strip() for m in args.methods.split(",") if m.strip()]

    out_dir = os.path.join(ROOT, "runs", "leapfrog_bench", args.tag)
    save_dir = os.path.join(out_dir, "circuits")
    os.makedirs(save_dir, exist_ok=True)
    ckpt = os.path.join(out_dir, "ckpt.jsonl")

    done = {}
    if os.path.exists(ckpt):
        for line in open(ckpt, encoding="utf-8"):
            if line.strip():
                try:
                    r = json.loads(line)
                    done[r["key"]] = r
                except json.JSONDecodeError:
                    pass

    jobs = []
    for c in circuits:
        for topo in topos:
            u_methods = list(methods)
            if args.bq_cx_max > 0 and int(c["logical_cx"]) <= args.bq_cx_max:
                u_methods.append("BQSKit_standalone_opt1")
            for m in u_methods:
                key = f"{c['id']}|{topo}|{m}"
                prev = done.get(key)
                if prev and prev.get("completed"):
                    continue
                # Deterministic randomized method ordering within a unit (independent of outcome)
                rnd = int(
                    hashlib.sha256(f"order|{c['id']}|{topo}|{m}".encode()).hexdigest()[
                        :12
                    ],
                    16,
                )
                jobs.append((rnd, key, c, topo, m))

    jobs.sort(key=lambda x: x[0])  # deterministic shuffled order across jobs
    print(
        f"Pending jobs: {len(jobs)} (completed already: {len(done)}), workers={args.workers}, B={args.budget}s",
        flush=True,
    )

    # Persist prereg & panel snapshots into run dir for reproducibility
    if os.path.exists("verification_suite/prereg_leapfrog.json"):
        snap_p = os.path.join(out_dir, "prereg_leapfrog_snapshot.json")
        if not os.path.exists(snap_p):
            snap_p_out = open(snap_p, "w", encoding="utf-8")
            snap_p_out.write(
                open("verification_suite/prereg_leapfrog.json", encoding="utf-8").read()
            )
            snap_p_out.close()
    manifest_p = os.path.join(out_dir, "run_manifest.json")
    run_info = {
        "started_unix": time.time(),
        "args": vars(args),
        "panel_sha256": hashlib.sha256(open(args.panel, "rb").read()).hexdigest(),
        "code_sha256": {
            f: hashlib.sha256(open(f, "rb").read()).hexdigest()
            for f in (
                "src/hybrid_opt/pipelines.py",
                "src/hybrid_opt/equiv.py",
                "src/hybrid_opt/logical.py",
                "src/phaseopt/pass_api.py",
                "src/phaseopt/coords_engine.py",
                "src/phaseopt/synthesize.py",
                "src/hybrid_opt/bqskit_blocks.py",
                "verification_suite/independent_equiv.py",
            )
            if os.path.exists(f)
        },
    }
    with open(manifest_p, "w", encoding="utf-8") as f:
        json.dump(run_info, f, indent=2)

    t_all = time.perf_counter()
    fh = open(ckpt, "a", encoding="utf-8")
    lock = threading.Lock()

    def run_one(j):
        _, key, c, topo, m = j
        uid = hashlib.sha256(key.encode()).hexdigest()[:16]
        jin = os.path.join(out_dir, f"job_{uid}.json")
        jout = os.path.join(out_dir, f"res_{uid}.json")
        qc = pickle.loads(base64.b64decode(c["qc_b64"]))
        job_obj = {
            "id": c["id"],
            "topo": topo,
            "method": m,
            "budget_s": args.budget,
            "qc_ref_b64": base64.b64encode(pickle.dumps(qc)).decode(),
        }
        tmp_in = jin + f".{os.getpid()}.{uid}"
        with open(tmp_in, "w", encoding="utf-8") as f:
            json.dump(job_obj, f)
        os.replace(tmp_in, jin)
        env = dict(os.environ)
        env["PYTHONPATH"] = ROOT
        env["OMP_NUM_THREADS"] = env["OPENBLAS_NUM_THREADS"] = env[
            "MKL_NUM_THREADS"
        ] = "1"
        # Per-method hard external process-tree kill limits (generous outer envelope, budget overshoot separately penalized)
        if m == "BQSKit_standalone_opt1":
            hard_limit = 15.0  # pre-registered: 12s budget -> 15s hard kill envelope
        else:
            # Pre-registered hard_process_kill_timeout_s = 60.0s for all non-BQ arms; opt_wall_s (optimization
            # budget B=12s) is measured separately from post-optimization external verification wall time.
            hard_limit = 60.0

        t0 = time.perf_counter()
        rec = {
            "key": key,
            "id": c["id"],
            "topo": topo,
            "method": m,
            "budget_s": args.budget,
            "completed": True,
        }
        proc = None
        try:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "-m",
                    "verification_suite.leapfrog_benchmark.worker",
                    jin,
                    jout,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                cwd=ROOT,
            )
            so, se = proc.communicate(timeout=hard_limit)
            outer_wall = time.perf_counter() - t0
            if os.path.exists(jout):
                d = json.load(open(jout, encoding="utf-8"))
                cb = d.pop("circuit_b64", None)
                if cb:
                    pkl_path = os.path.join(save_dir, f"{uid}.pkl")
                    if not os.path.exists(pkl_path):
                        tmp_p = pkl_path + f".{os.getpid()}.tmp"
                        with open(tmp_p, "wb") as pf:
                            pf.write(base64.b64decode(cb))
                        os.replace(tmp_p, pkl_path)
                    d["circuit_pkl"] = pkl_path
                rec.update(d)
                rec["outer_wall_s"] = round(outer_wall, 4)
            else:
                rec.update(
                    ok=False,
                    status=f"no_output_rc_{proc.returncode}",
                    stderr_tail=se[-400:],
                    outer_wall_s=round(outer_wall, 4),
                )
        except subprocess.TimeoutExpired:
            if proc is not None:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=20,
                )
                try:
                    proc.communicate(timeout=10)
                except Exception:
                    pass
            rec.update(
                ok=False,
                status="hard_process_kill_timeout",
                outer_wall_s=round(time.perf_counter() - t0, 4),
            )
        finally:
            for fp in (jin, jout):
                if os.path.exists(fp):
                    try:
                        os.remove(fp)
                    except OSError:
                        pass

        with lock:
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            done[key] = rec
            if len(done) % 12 == 0:
                el = time.perf_counter() - t_all
                print(
                    f"[{el:.0f}s] completed_total={len(done)} last={key} ok={rec.get('ok')} twoq={rec.get('twoq_native')} opt_wall={rec.get('opt_wall_s')}",
                    flush=True,
                )
        return rec

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(run_one, jobs))
    fh.close()
    print(f"ALL DONE in {time.perf_counter() - t_all:.1f}s", flush=True)


if __name__ == "__main__":
    main()
