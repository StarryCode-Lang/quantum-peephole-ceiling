"""Parallel backend mining orchestrator with periodic checkpoints.

Usage:
    python -m src.rules_discovery.mine --workers 2 --n-mining 3400 --n-fpo-mining 1600
"""

from __future__ import annotations

import os
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .gates import make_gate
from .windows import build_window_corpus
from .backends import optimize_all_backends, FpoRunner
from .extract import extract_candidates_from_pair

OUT_DIR = Path("runs/rule_mining")
_DATA_DIR = Path("data/discovered_rules")

_WORKER_FPO = None


def _worker_init():
    global _WORKER_FPO
    _WORKER_FPO = FpoRunner()


def _to_gates(raw_gates):
    return [make_gate(g[0], g[1], g[2]) for g in raw_gates]


def process_window_task(item: dict) -> dict:
    """Process one window across selected backends and extract verified candidates."""
    global _WORKER_FPO
    if _WORKER_FPO is None:
        _WORKER_FPO = FpoRunner()
    gates = _to_gates(item["gates"])
    n = item["n"]
    levels = ["tzap_O1", "tzap_O3", "pytket_fpo", "qiskit_O3", "pyzx"] if item.get("do_fpo", True) else ["tzap_O1", "tzap_O3", "qiskit_O3", "pyzx"]
    res = optimize_all_backends(gates, n, _WORKER_FPO, levels=levels)
    candidates = []
    b_stats = {}
    nonequiv_examples = []
    perm_aligned = Counter()
    for bname, r in res.items():
        st = b_stats.setdefault(bname, Counter())
        st["runs"] += 1
        st["time_ms_sum"] += int(r["time_s"] * 1000)
        if not r["ok"]:
            st["errors"] += 1
            err_key = r.get("error", "unknown")[:80]
            st[f"err:{err_key}"] += 1
            continue
        if r["equivalent"]:
            st["equivalent"] += 1
            perm = tuple(r["perm"]) if r["perm"] is not None else None
            if perm is not None and perm != tuple(range(n)):
                st["permutation_aligned"] += 1
            bg = _to_gates(r["gates"])
            cands, ex_stats = extract_candidates_from_pair(
                gates, bg, n, item["orig_qubits"], bname
            )
            for k, v in ex_stats.items():
                st[f"ex:{k}"] += v
            candidates.extend(cands)
            st["gate_delta_sum"] += (r["n_gates"] - len(gates))
        else:
            st["non_equivalent"] += 1
            if len(nonequiv_examples) < 3:
                nonequiv_examples.append({
                    "backend": bname,
                    "overlap": r["overlap"],
                    "window_idx": item["idx"],
                })
    return {
        "idx": item["idx"],
        "split": item.get("split", "mining"),
        "b_stats": {k: dict(v) for k, v in b_stats.items()},
        "candidates": candidates,
        "nonequiv_examples": nonequiv_examples,
        # compact reference metrics for holdout evaluation
        "ref_metrics": {
            bname: {
                "equivalent": r.get("equivalent", False),
                "n_gates": r.get("n_gates"),
                "native_n_gates": r.get("native_n_gates"),
                "cx_count": sum(1 for g in r.get("gates", []) if g[0] == "cx") if r.get("equivalent") else None,
            }
            for bname, r in res.items()
        } if item.get("split") == "holdout" else None,
    }


def _rule_key(r: dict):
    lhs_t = tuple((g[0], tuple(g[1]), g[2]) for g in r["lhs"])
    rhs_t = tuple((g[0], tuple(g[1]), g[2]) for g in r["rhs"])
    return (r["num_qubits"], lhs_t, rhs_t)


def run_mining(n_mining=3400, n_fpo_mining=1600, n_holdout=240, workers=2, chunk_size=10, resume=True):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = OUT_DIR / "window_corpus_cache.json"
    loaded = False
    if cache_path.exists() and resume:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        mining_ws, holdout_ws, corpus_meta = cached["mining"], cached["holdout"], cached["meta"]
        if len(mining_ws) >= n_mining and len(holdout_ws) >= n_holdout:
            loaded = True
    if not loaded:
        t0 = time.time()
        mining_ws, holdout_ws, corpus_meta = build_window_corpus(n_mining_target=n_mining, n_holdout=n_holdout)
        corpus_meta["build_time_s"] = round(time.time() - t0, 2)
        cache_path.write_text(json.dumps({"mining": mining_ws[:n_mining], "holdout": holdout_ws, "meta": corpus_meta}), encoding="utf-8")
    mining_ws = mining_ws[:n_mining]
    holdout_ws = holdout_ws[:n_holdout]

    tasks = []
    for i, w in enumerate(mining_ws):
        item = dict(w)
        item["split"] = "mining"
        # Spread FPO runs evenly across shuffled window list
        item["do_fpo"] = False
        tasks.append(item)
    # Assign do_fpo deterministically to exactly n_fpo_mining windows (stride sampling)
    import random
    rng = random.Random(777)
    fpo_indices = set(rng.sample(range(len(tasks)), min(n_fpo_mining, len(tasks))))
    for i, t in enumerate(tasks):
        t["do_fpo"] = i in fpo_indices
    base_h_idx = len(tasks)
    for i, w in enumerate(holdout_ws):
        item = dict(w)
        item["idx"] = base_h_idx + i
        item["split"] = "holdout"
        item["do_fpo"] = True
        tasks.append(item)

    # Resume support from checkpoint of processed window ids
    ckpt_path = OUT_DIR / "processed_windows.json"
    done_ids = set()
    pool_map: dict = {}
    agg_stats: dict = {}
    nonequiv_examples = []
    holdout_refs: dict = {}
    if resume and ckpt_path.exists() and (OUT_DIR / "pool_checkpoint.json").exists():
        done_ids = set(json.loads(ckpt_path.read_text()))
        pdat = json.loads((OUT_DIR / "pool_checkpoint.json").read_text())
        for r in pdat["pool_rules"]:
            pool_map[_rule_key(r)] = r
        agg_stats = pdat.get("agg_stats", {})
        nonequiv_examples = pdat.get("nonequiv_examples", [])
        holdout_refs = pdat.get("holdout_refs", {})
        print(f"Resumed {len(done_ids)} processed windows, pool size {len(pool_map)}", flush=True)

    pending_tasks = [t for t in tasks if t["idx"] not in done_ids]
    t_start = time.time()
    processed_new = 0
    agg_counter: dict[str, Counter] = {}
    for b, d in agg_stats.items():
        agg_counter[b] = Counter(d)

    def save_checkpoint():
        (OUT_DIR / "pool_checkpoint.json").write_text(json.dumps({
            "pool_rules": list(pool_map.values()),
            "agg_stats": {b: dict(c) for b, c in agg_counter.items()},
            "nonequiv_examples": nonequiv_examples[:60],
            "holdout_refs": holdout_refs,
            "corpus_meta": corpus_meta,
        }), encoding="utf-8")
        (OUT_DIR / "processed_windows.json").write_text(json.dumps(sorted(done_ids)), encoding="utf-8")

    with ProcessPoolExecutor(max_workers=workers, initializer=_worker_init) as ex:
        futures = {ex.submit(process_window_task, t): t for t in pending_tasks}
        for fut in as_completed(futures):
            try:
                r = fut.result()
            except Exception as e:
                print("Worker task failed:", e, flush=True)
                continue
            done_ids.add(r["idx"])
            processed_new += 1
            for b, st in r["b_stats"].items():
                agg_counter.setdefault(b, Counter()).update(st)
            nonequiv_examples.extend(r["nonequiv_examples"])
            for cand in r["candidates"]:
                k = _rule_key(cand)
                prev = pool_map.get(k)
                if prev is None:
                    pool_map[k] = cand
            if r["ref_metrics"] is not None:
                # original window list index in holdout_ws
                h_pos = r["idx"] - len(mining_ws)
                holdout_refs[str(h_pos)] = {
                    "window_idx": h_pos,
                    "u_fp": holdout_ws[h_pos]["u_fp"],
                    "n": holdout_ws[h_pos]["n"],
                    "n_initial_gates": len(holdout_ws[h_pos]["gates"]),
                    "initial_cx": sum(1 for g in holdout_ws[h_pos]["gates"] if g[0] == "cx"),
                    "backends": r["ref_metrics"],
                }

            if processed_new % 200 == 0:
                save_checkpoint()
                print(f"[{round(time.time() - t_start, 1)}s] processed_new={processed_new}/{len(pending_tasks)} unique_rules_exact={len(pool_map)}", flush=True)

    save_checkpoint()
    summary = {
        "elapsed_s": round(time.time() - t_start, 2),
        "total_processed_windows": len(done_ids),
        "unique_rules_exact_dedup": len(pool_map),
        "backend_stats": {b: dict(c) for b, c in agg_counter.items()},
        "corpus_meta": corpus_meta,
    }
    (OUT_DIR / "mining_phase_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "backend_stats"}, indent=2), flush=True)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--n-mining", type=int, default=3400)
    ap.add_argument("--n-fpo-mining", type=int, default=1600)
    ap.add_argument("--n-holdout", type=int, default=240)
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args()
    run_mining(
        n_mining=args.n_mining,
        n_fpo_mining=args.n_fpo_mining,
        n_holdout=args.n_holdout,
        workers=min(2, args.workers),
        resume=not args.no_resume,
    )
