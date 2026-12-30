"""Post-mining deduplication, diversity selection, Quartz comparisons and held-out experiments.

Usage:
    python -m src.rules_discovery.analyze --max-rules 4800
"""

from __future__ import annotations

import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import hashlib
import json
import math
import random
import statistics
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .gates import Gate, seq_str, make_gate
from .simulator import unitary_fingerprint, unitary, overlap
from .quartz_match import (
    load_quartz, QuartzMatcher, bfs_reaches_sequence, greedy_beam_search,
)

RUN_DIR = Path("runs/rule_mining")
OUT_DIR = Path("data/discovered_rules")

# Worker globals
_W = {}


def _g_parts(g):
    if isinstance(g, dict):
        return g["name"], list(g["qubits"]), g.get("angle")
    return g[0], list(g[1]), g[2]


def _g_dict(g):
    n, q, a = _g_parts(g)
    return {"name": n, "qubits": list(q), "angle": None if a is None else float(a)}


def _json_to_qrule(r: dict) -> dict:
    lhs = tuple((g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["lhs"])
    rhs = tuple((g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["rhs"])
    return {
        "num_qubits": int(r["num_qubits"]),
        "lhs": lhs,
        "rhs": rhs,
        "skey": lhs,
        "rule_id": r.get("id", ""),
    }


def _init_analysis_worker(selected_path: str):
    e44, full = load_quartz()
    sel = json.loads(Path(selected_path).read_text(encoding="utf-8"))
    disc_q = [_json_to_qrule(r) for r in sel]
    _W["m_e44"] = QuartzMatcher(e44)
    _W["m_full"] = QuartzMatcher(full)
    _W["m_disc"] = QuartzMatcher(disc_q)
    _W["m_e44_disc"] = QuartzMatcher(e44 + disc_q)
    _W["e44_count"] = len(e44)
    _W["full_count"] = len(full)


def _beyond_task(batch: list[tuple[int, dict]]) -> list[tuple[int, bool, bool]]:
    m_full = _W["m_full"]
    out = []
    for idx, r in batch:
        lhs = [(g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["lhs"]]
        rhs = [(g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["rhs"]]
        direct = m_full.is_direct_lhs(lhs)
        if direct:
            out.append((idx, True, True))
            continue
        hit2, _, _, _ = bfs_reaches_sequence(lhs, rhs, m_full, max_depth=2, max_states=4000)
        out.append((idx, direct, hit2))
    return out


def _reach_task(batch: list[tuple[int, dict]]) -> list[tuple]:
    out = []
    for idx, r in batch:
        lhs = [(g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["lhs"]]
        rhs = [(g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["rhs"]]
        h_e, d_e, ex_e, cap_e = bfs_reaches_sequence(lhs, rhs, _W["m_e44"], max_depth=6, max_states=20000)
        h_f, d_f, ex_f, cap_f = bfs_reaches_sequence(lhs, rhs, _W["m_full"], max_depth=6, max_states=20000)
        h_n, d_n, ex_n, cap_n = bfs_reaches_sequence(lhs, rhs, _W["m_disc"], max_depth=6, max_states=20000)
        out.append((idx, (h_e, d_e, ex_e, cap_e), (h_f, d_f, ex_f, cap_f), (h_n, d_n, ex_n, cap_n)))
    return out


def _holdout_search_task(batch: list[dict]) -> list[dict]:
    m_e44, m_full, m_disc, m_comb = _W["m_e44"], _W["m_full"], _W["m_disc"], _W["m_e44_disc"]
    out = []
    for w in batch:
        gs = [(g[0], tuple(g[1]), g[2]) for g in w["gates"]]
        res = {}
        for name, matchers in (
            ("A_e44_core_v1", [m_e44]),
            ("B_quartz_full", [m_full]),
            ("C_e44_plus_discovered", [m_comb]),
            ("C_pure_discovered", [m_disc]),
        ):
            fin, exp = greedy_beam_search(gs, matchers, max_states=1500, max_iter=32, beam_width=8)
            cx_init = sum(1 for g in gs if g[0] == "cx")
            cx_fin = sum(1 for g in fin if g[0] == "cx")
            u_ov = float(overlap(unitary(gs, w["n"]), unitary(fin, w["n"])))
            res[name] = {
                "final_gates": len(fin),
                "final_cx": cx_fin,
                "gate_save": len(gs) - len(fin),
                "cx_save": cx_init - cx_fin,
                "expanded": exp,
                "unitary_overlap_with_input": u_ov,
            }
        out.append({"pos": w["pos"], "res": res})
    return out


def _bfs_reaches_cost(start_seq: tuple[Gate, ...], target_cost: int, matcher: QuartzMatcher, max_depth: int = 6, max_states: int = 3000):
    if len(start_seq) <= target_cost:
        return True, 0, 1, False
    visited = {start_seq}
    frontier = [start_seq]
    explored = 1
    for depth in range(1, max_depth + 1):
        nxt_frontier = []
        for st in frontier:
            for nx in matcher.successors(st):
                if nx in visited:
                    continue
                visited.add(nx)
                explored += 1
                if len(nx) <= target_cost:
                    return True, depth, explored, False
                nxt_frontier.append(nx)
                if explored >= max_states:
                    return False, depth, explored, True
        frontier = nxt_frontier
        if not frontier:
            break
    return False, max_depth, explored, False


def _holdout_bfs_task(batch: list[dict]) -> list[dict]:
    out = []
    for w in batch:
        gs = tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"])
        target = w["target_cost"]
        a = _bfs_reaches_cost(gs, target, _W["m_e44"], max_depth=6, max_states=3000)
        c = _bfs_reaches_cost(gs, target, _W["m_e44_disc"], max_depth=6, max_states=3000)
        out.append({"pos": w["pos"], "e44": a, "combined": c, "target_cost": target, "init_cost": len(gs)})
    return out


def _chunks(items, n):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _run_parallel(fn, batches, worker_init=None, init_args=(), workers=2):
    results = []
    with ProcessPoolExecutor(max_workers=workers, initializer=worker_init, initargs=init_args) as ex:
        for r in ex.map(fn, batches):
            results.extend(r)
    return results


def _pair_id_key(r: dict):
    return (
        r["num_qubits"],
        tuple((g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["lhs"]),
        tuple((g["name"], tuple(g["qubits"]), g.get("angle")) if isinstance(g, dict) else (g[0], tuple(g[1]), g[2]) for g in r["rhs"]),
    )


def _renormalize_pool_angles(pool_rules: list[dict]) -> list[dict]:
    """Snap angles to exact standard float values, drop rz(0), re-check canonical form & unitary."""
    out = []
    for r in pool_rules:
        lhs = []
        for g in r["lhs"]:
            ng = make_gate(g[0], g[1], g[2])
            if ng[0] == "rz" and ng[2] == 0.0:
                continue
            lhs.append(ng)
        rhs = []
        for g in r["rhs"]:
            ng = make_gate(g[0], g[1], g[2])
            if ng[0] == "rz" and ng[2] == 0.0:
                continue
            rhs.append(ng)
        if not lhs or len(lhs) > 10 or len(rhs) > 10:
            continue
        from .gates import canonicalize_ports
        lhs_c, rhs_c, k, order = canonicalize_ports(lhs, rhs)
        if k != r["num_qubits"] or k < 2 or k > 4:
            continue
        cd = len(rhs_c) - len(lhs_c)
        if cd > 0:
            continue
        if cd == 0 and seq_str(lhs_c) >= seq_str(rhs_c):
            continue
        ov = float(overlap(unitary(lhs_c, k), unitary(rhs_c, k)))
        if ov < 1.0 - 1e-10:
            continue
        r2 = dict(r)
        r2["lhs"] = [[g[0], list(g[1]), g[2]] for g in lhs_c]
        r2["rhs"] = [[g[0], list(g[1]), g[2]] for g in rhs_c]
        r2["cost_delta"] = cd
        r2["cx_delta"] = sum(1 for g in rhs_c if g[0] == "cx") - sum(1 for g in lhs_c if g[0] == "cx")
        r2["proof_overlap"] = ov
        oc = r2.get("original_conjugation")
        if oc is not None:
            lh_n = [[g[0], list(g[1]), g[2]] for g in lhs_c]
            rh_n = [[g[0], list(g[1]), g[2]] for g in rhs_c]
            l_rec = [list(g) for g in (oc["L"] + oc["S_old"])]
            r_rec = [list(g) for g in (oc["S_new"] + oc["R"])]
            # canonicalize via make_gate for consistent angle floats in oc too
            def oc_gates(lst):
                return [[g[0], g[1], make_gate(g[0], g[1], g[2])[2]] for g in lst]
            if oc_gates(oc["L"] + oc["S_old"]) != lh_n or oc_gates(oc["S_new"] + oc["R"]) != rh_n:
                r2.pop("original_conjugation", None)
            else:
                r2["original_conjugation"] = {
                    "L": oc_gates(oc["L"]),
                    "S_old": oc_gates(oc["S_old"]),
                    "S_new": oc_gates(oc["S_new"]),
                    "R": oc_gates(oc["R"]),
                }
        out.append(r2)
    return out


def select_diverse_rules(merged: list[dict], max_rules: int = 4800) -> list[dict]:
    """Stratified diverse selection across num_qubits, family, cost_delta, non-adjacency."""
    # Sort key within each group: prioritize negative cost_delta (bigger savings first), conjugation/non-adj variety
    def prio(r):
        return (0 if r["cost_delta"] < 0 else 1, r["cost_delta"], r["cx_delta"], 0 if r["non_adjacent"] else 1, r["family"], seq_str([(g[0], tuple(g[1]), g[2]) for g in r["lhs"]]))

    by_k = {2: [], 3: [], 4: []}
    for r in merged:
        if r["num_qubits"] in by_k:
            by_k[r["num_qubits"]].append(r)
    for k in by_k:
        by_k[k].sort(key=prio)

    # Also maintain family quotas across k to ensure all families represented well
    targets_k = {2: int(max_rules * 0.29), 3: int(max_rules * 0.46)}
    targets_k[4] = max_rules - targets_k[2] - targets_k[3]
    chosen: list[dict] = []
    for k, tgt in targets_k.items():
        lst = by_k[k]
        if len(lst) <= tgt:
            chosen.extend(lst)
            continue
        # Pick within k by family-stratified mix
        fam_groups: dict[str, list] = defaultdict(list)
        for r in lst:
            fam_groups[r["family"]].append(r)
        k_chosen: list[dict] = []
        used_ids = set()
        # Family weights: boost conjugation and non_adjacent relative to raw frequency
        fam_weights = {
            "conjugation": 0.22,
            "block_opt": 0.30,
            "phase_identity": 0.22,
            "quartz_motif": 0.13,
            "zx_identity": 0.13,
        }
        for fam, w in fam_weights.items():
            fl = fam_groups.get(fam, [])
            n_take = min(len(fl), int(tgt * w))
            for r in fl[:n_take]:
                key = _pair_id_key(r)
                if key not in used_ids:
                    used_ids.add(key)
                    k_chosen.append(r)
        # Fill remainder by global priority
        for r in lst:
            if len(k_chosen) >= tgt:
                break
            key = _pair_id_key(r)
            if key not in used_ids:
                used_ids.add(key)
                k_chosen.append(r)
        chosen.extend(k_chosen[:tgt])

    # Assign unique deterministic ids
    out = []
    seen_ids = set()
    for r in chosen:
        lhs_t = _pair_id_key(r)[1]
        rhs_t = _pair_id_key(r)[2]
        h = hashlib.sha256(repr((r["num_qubits"], lhs_t, rhs_t)).encode()).hexdigest()[:16]
        prefix = "conj" if r["family"] == "conjugation" else "rule"
        rid = f"{prefix}_{h}"
        if rid in seen_ids:
            rid = f"{prefix}_{h[:12]}_{len(out)}"
        seen_ids.add(rid)
        r2 = dict(r)
        r2["id"] = rid
        r2["lhs"] = [_g_dict(g) for g in r["lhs"]]
        r2["rhs"] = [_g_dict(g) for g in r["rhs"]]
        if r2.get("original_conjugation"):
            r2["original_conjugation"] = {k: [_g_dict(g) for g in v] for k, v in r2["original_conjugation"].items()}
        out.append(r2)
    return out


def template_bucket_count(rules_q: list[dict]) -> dict:
    buckets = {(r["num_qubits"], len(r["lhs"]), len(r["rhs"]) - len(r["lhs"])) for r in rules_q}
    lhs_set = {r["lhs"] for r in rules_q}
    nq = Counter(r["num_qubits"] for r in rules_q)
    return {
        "num_rules": len(rules_q),
        "distinct_num_qubits_len_lhs_cost_delta_buckets": len(buckets),
        "distinct_canonical_lhs_patterns": len(lhs_set),
        "num_qubits_min": min(nq) if nq else None,
        "num_qubits_max": max(nq) if nq else None,
        "num_qubits_distribution": {str(k): nq[k] for k in sorted(nq)},
    }


def run_analysis(max_rules: int = 4800, workers: int = 2):
    t_start = time.time()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    workers = min(2, workers)

    ckpt = json.loads((RUN_DIR / "pool_checkpoint.json").read_text(encoding="utf-8"))
    pool_rules = ckpt["pool_rules"]
    corpus_meta = ckpt["corpus_meta"]
    agg_stats = ckpt["agg_stats"]
    holdout_refs = ckpt["holdout_refs"]
    mining_summary = json.loads((RUN_DIR / "mining_phase_summary.json").read_text(encoding="utf-8"))

    # 1. Re-normalize angles to exact standard floats and merge by (num_qubits, canonical lhs, rhs unitary fingerprint)
    pool_rules_norm = _renormalize_pool_angles(pool_rules)
    print(f"Angle renormalization kept {len(pool_rules_norm)}/{len(pool_rules)} pool rules", flush=True)
    merged_map: dict = {}
    for r in pool_rules_norm:
        lhs_t = _pair_id_key(r)[1]
        rhs_t = _pair_id_key(r)[2]
        fp = unitary_fingerprint(rhs_t, r["num_qubits"])
        key = (r["num_qubits"], lhs_t, fp)
        prev = merged_map.get(key)
        if prev is None:
            merged_map[key] = dict(r)
        else:
            # Keep shorter rhs / smaller cx_delta, merge source backends metadata
            prev_cx = prev["cx_delta"]
            if (r["cx_delta"], len(r["rhs"])) < (prev_cx, len(prev["rhs"])):
                sb = prev["source_backend"]
                prev = dict(r)
                if sb != r["source_backend"]:
                    prev.setdefault("source_backends_all", [sb, r["source_backend"]])
                merged_map[key] = prev
            else:
                if r["source_backend"] != prev["source_backend"]:
                    lst = prev.setdefault("source_backends_all", [prev["source_backend"]])
                    if r["source_backend"] not in lst:
                        lst.append(r["source_backend"])
    merged = list(merged_map.values())
    print(f"Merged functional pool: {len(pool_rules)} exact -> {len(merged)} (lhs, unitary_fp(rhs)) unique", flush=True)

    selected = select_diverse_rules(merged, max_rules=max_rules)
    sel_path = RUN_DIR / "selected_rules_tmp.json"
    sel_path.write_text(json.dumps(selected), encoding="utf-8")
    print(f"Selected {len(selected)} rules for analysis", flush=True)

    e44, full = load_quartz()
    m_e44 = QuartzMatcher(e44)
    m_full = QuartzMatcher(full)
    disc_q = [_json_to_qrule(r) for r in selected]

    # 2. beyond_quartz_immediate on all selected rules
    t0 = time.time()
    idx_rules = list(enumerate(selected))
    b_res = _run_parallel(_beyond_task, list(_chunks(idx_rules, 80)), _init_analysis_worker, (str(sel_path),), workers)
    b_map = {i: (direct, hit2) for i, direct, hit2 in b_res}
    beyond_count = 0
    for i, r in enumerate(selected):
        direct, hit2 = b_map[i]
        r["beyond_quartz_immediate"] = bool(not direct and not hit2)
        if r["beyond_quartz_immediate"]:
            beyond_count += 1
    print(f"beyond_quartz_immediate computed on {len(selected)} rules in {time.time()-t0:.1f}s: {beyond_count}", flush=True)

    # 3. Depth-6 BFS sequence reachability on random 400-rule sample
    rng = random.Random(20261230)
    reach_sample_idx = rng.sample(range(len(selected)), min(400, len(selected)))
    reach_batch = [(i, selected[i]) for i in reach_sample_idx]
    t0 = time.time()
    r_res = _run_parallel(_reach_task, list(_chunks(reach_batch, 10)), _init_analysis_worker, (str(sel_path),), workers)
    r_map = {t[0]: t[1:] for t in r_res}

    def reach_stats(pos: int):
        hits = sum(1 for i in reach_sample_idx if r_map[i][pos][0])
        caps = sum(1 for i in reach_sample_idx if r_map[i][pos][3])
        exs = [r_map[i][pos][2] for i in reach_sample_idx]
        depths = [r_map[i][pos][1] for i in reach_sample_idx if r_map[i][pos][0]]
        return {
            "reached_count": hits,
            "sample_size": len(reach_sample_idx),
            "reach_fraction": round(hits / max(1, len(reach_sample_idx)), 4),
            "budget_exhausted_count": caps,
            "mean_states_explored": round(statistics.mean(exs), 1),
            "max_states_cap": 20000,
            "mean_found_depth": round(statistics.mean(depths), 3) if depths else None,
        }

    depth6_reach = {
        "A_e44_core_v1_depth6": reach_stats(0),
        "B_quartz_full_depth6": reach_stats(1),
        "C_discovered_rules_depth6": reach_stats(2),
        "criterion": "Exact gate-sequence equality with rhs from lhs on fixed relative port labels (BFS over concrete sequences; never pruned by unitary equivalence since lhs and rhs share unitary).",
        "bfs_time_s": round(time.time() - t0, 2),
    }
    print("Depth-6 reachability:", json.dumps(depth6_reach, indent=1), flush=True)

    # 4. Held-out expressiveness experiment on all 240 held-out windows
    cache = json.loads((RUN_DIR / "window_corpus_cache.json").read_text(encoding="utf-8"))
    holdout_ws = cache["holdout"]
    holdout_items = []
    for pos, w in enumerate(holdout_ws):
        ref = holdout_refs.get(str(pos))
        if ref is None:
            continue
        assert ref["u_fp"] == w["u_fp"], f"Holdout fingerprint mismatch at {pos}"
        holdout_items.append({
            "pos": pos,
            "gates": w["gates"],
            "n": w["n"],
            "ref": ref,
            "u_fp": w["u_fp"],
        })
    # Verify held-out unitary fingerprints disjoint from mining set
    mining_fps = {w["u_fp"] for w in cache["mining"]}
    holdout_overlap = len(mining_fps & {h["u_fp"] for h in holdout_items})

    t0 = time.time()
    hs_res = _run_parallel(_holdout_search_task, list(_chunks(holdout_items, 5)), _init_analysis_worker, (str(sel_path),), workers)
    hs_map = {r["pos"]: r["res"] for r in hs_res}
    print(f"Held-out search completed on {len(hs_map)} windows in {time.time()-t0:.1f}s", flush=True)

    # Cross-verify searched gate sequences remain unitarily equivalent to initial window (sample all via short circuit check in analyze? lengths only returned; verify cost bounds instead)
    arm_names = ["A_e44_core_v1", "B_quartz_full", "C_e44_plus_discovered", "C_pure_discovered"]
    arm_agg = {}
    for arm in arm_names:
        init_g = []
        fin_g = []
        init_cx = []
        fin_cx = []
        saves = []
        cxsaves = []
        improved = 0
        better_than_A = 0
        reach_tzap_count = 0
        ratio_on_tzap_pos = []
        for h in holdout_items:
            pos = h["pos"]
            r = hs_map[pos][arm]
            ref_tzap = h["ref"]["backends"]["tzap_O3"]
            init_g.append(h["ref"]["n_initial_gates"])
            fin_g.append(r["final_gates"])
            init_cx.append(h["ref"]["initial_cx"])
            fin_cx.append(r["final_cx"])
            saves.append(r["gate_save"])
            cxsaves.append(r["cx_save"])
            if r["gate_save"] > 0:
                improved += 1
            if r["final_gates"] < hs_map[pos]["A_e44_core_v1"]["final_gates"]:
                better_than_A += 1
            if ref_tzap["equivalent"] and ref_tzap["n_gates"] is not None and r["final_gates"] <= ref_tzap["n_gates"]:
                reach_tzap_count += 1
            if ref_tzap["equivalent"] and ref_tzap["n_gates"] is not None:
                tzap_save = h["ref"]["n_initial_gates"] - ref_tzap["n_gates"]
                if tzap_save > 0:
                    ratio_on_tzap_pos.append(r["gate_save"] / tzap_save)
        n = len(holdout_items)
        mean_init = statistics.mean(init_g)
        mean_fin = statistics.mean(fin_g)
        mean_save = statistics.mean(saves)
        mean_tzap_save = statistics.mean([h["ref"]["n_initial_gates"] - h["ref"]["backends"]["tzap_O3"]["n_gates"] for h in holdout_items if h["ref"]["backends"]["tzap_O3"]["equivalent"]])
        arm_agg[arm] = {
            "mean_initial_gates": round(mean_init, 4),
            "mean_final_gates": round(mean_fin, 4),
            "mean_gate_saving": round(mean_save, 4),
            "relative_gate_saving_pct": round(100.0 * mean_save / mean_init, 3),
            "mean_initial_cx": round(statistics.mean(init_cx), 4),
            "mean_final_cx": round(statistics.mean(fin_cx), 4),
            "mean_cx_saving": round(statistics.mean(cxsaves), 4),
            "fraction_windows_improved": round(improved / n, 4),
            "fraction_strictly_better_than_e44_gates": round(better_than_A / n, 4),
            "fraction_reaching_or_beating_tzap_O3_gate_count": round(reach_tzap_count / n, 4),
            "mean_gate_saving_ratio_vs_tzap_positive_savings": round(statistics.mean(ratio_on_tzap_pos), 4) if ratio_on_tzap_pos else None,
            "mean_saving_over_mean_tzap_saving_pct": round(100.0 * mean_save / mean_tzap_save, 2) if mean_tzap_save else None,
            "mean_expanded_states": round(statistics.mean([hs_map[h["pos"]][arm]["expanded"] for h in holdout_items]), 1),
            "min_unitary_overlap_with_input_after_search": round(min(hs_map[h["pos"]][arm]["unitary_overlap_with_input"] for h in holdout_items), 12),
        }

    # External reference stats on same held-out windows
    ext_refs = {}
    for bname in ("tzap_O3", "tzap_O1", "qiskit_O3", "pytket_fpo", "pyzx"):
        vals_g = []
        vals_cx = []
        native_g = []
        eq_cnt = 0
        for h in holdout_items:
            b = h["ref"]["backends"].get(bname)
            if b and b.get("equivalent"):
                eq_cnt += 1
                vals_g.append(h["ref"]["n_initial_gates"] - b["n_gates"])
                vals_cx.append(h["ref"]["initial_cx"] - b["cx_count"])
                if b.get("native_n_gates") is not None:
                    native_g.append(b["native_n_gates"])
        fin_vals = [h["ref"]["backends"][bname]["n_gates"] for h in holdout_items if h["ref"]["backends"][bname].get("equivalent") and h["ref"]["backends"][bname]["n_gates"] is not None]
        ext_refs[bname] = {
            "equivalent_windows": eq_cnt,
            "mean_core_basis_final_gates": round(statistics.mean(fin_vals), 4) if fin_vals else None,
            "mean_core_basis_gate_saving": round(statistics.mean(vals_g), 4) if vals_g else None,
            "mean_cx_saving": round(statistics.mean(vals_cx), 4) if vals_cx else None,
        }
        if native_g:
            ext_refs[bname]["mean_native_pytket_command_count"] = round(statistics.mean(native_g), 4)

    # 5. Held-out depth-6 BFS target reachability (generalization on unseen windows)
    t0 = time.time()
    bfs_ws = rng.sample(holdout_items, min(50, len(holdout_items)))
    bfs_in = []
    for h in bfs_ws:
        tz_g = h["ref"]["backends"]["tzap_O3"]["n_gates"]
        tgt = tz_g if (h["ref"]["backends"]["tzap_O3"]["equivalent"] and tz_g is not None) else max(1, h["ref"]["n_initial_gates"] - 2)
        bfs_in.append({"pos": h["pos"], "gates": h["gates"], "target_cost": tgt})
    bfs_res = _run_parallel(_holdout_bfs_task, list(_chunks(bfs_in, 5)), _init_analysis_worker, (str(sel_path),), workers)
    heldout_bfs = {
        "sample_size": len(bfs_in),
        "target": "Reach gate count <= tzap_O3 optimized gate count on held-out window within BFS depth <= 6",
        "max_states_per_query": 3000,
        "A_e44_reached_count": sum(1 for r in bfs_res if r["e44"][0]),
        "A_e44_reached_fraction": round(sum(1 for r in bfs_res if r["e44"][0]) / max(1, len(bfs_in)), 4),
        "A_e44_budget_exhausted": sum(1 for r in bfs_res if r["e44"][3]),
        "C_e44_plus_discovered_reached_count": sum(1 for r in bfs_res if r["combined"][0]),
        "C_e44_plus_discovered_reached_fraction": round(sum(1 for r in bfs_res if r["combined"][0]) / max(1, len(bfs_in)), 4),
        "C_budget_exhausted": sum(1 for r in bfs_res if r["combined"][3]),
        "time_s": round(time.time() - t0, 2),
    }
    print("Held-out depth-6 BFS:", json.dumps(heldout_bfs, indent=1), flush=True)

    # Library template stats
    lib_stats_q = disc_q
    e44_tm = template_bucket_count(e44)
    full_tm = template_bucket_count(full)
    lib_tm = template_bucket_count(lib_stats_q)
    fam_dist = Counter(r["family"] for r in selected)
    backend_dist = Counter(r["source_backend"] for r in selected)
    cdist = Counter(r["cost_delta"] for r in selected)

    # Backend equivalence summary (mining + holdout combined runs; holdout-only separately below)
    backend_summary = {}
    for b, st in agg_stats.items():
        backend_summary[b] = {
            "runs_total": st.get("runs", 0),
            "equivalent": st.get("equivalent", 0),
            "non_equivalent_rejected": st.get("non_equivalent", 0),
            "errors": st.get("errors", 0),
            "permutation_aligned_equivalences": st.get("permutation_aligned", 0),
            "extracted_verified_candidate_instances": st.get("ex:extracted_candidates", 0),
        }

    # Build final verified_rules.json
    nq_dist = Counter(r["num_qubits"] for r in selected)
    non_adj_cnt = sum(1 for r in selected if r["non_adjacent"])
    cost_lt0_cnt = sum(1 for r in selected if r["cost_delta"] < 0)
    summary_block = {
        "num_rules": len(selected),
        "baseline_e44_core_v1_rules": 149,
        "expansion_factor_vs_e44_core_v1": round(len(selected) / 149.0, 2),
        "num_qubits_distribution": {str(k): nq_dist[k] for k in sorted(nq_dist)},
        "family_distribution": dict(fam_dist),
        "source_backend_distribution": dict(backend_dist),
        "cost_delta_distribution": {str(k): cdist[k] for k in sorted(cdist)},
        "cost_saving_rules_count": cost_lt0_cnt,
        "non_adjacent_rule_count": non_adj_cnt,
        "beyond_quartz_immediate_count": beyond_count,
        "beyond_quartz_immediate_fraction": round(beyond_count / len(selected), 4),
        "unitary_verification": "100% verified by custom exact simulator at >=1-1e-10; independently cross-checked by Qiskit Operator in verify_library.py",
    }

    lib_obj = {
        "schema": "qreach.rules.v1",
        "rules": selected,
        "summary": summary_block,
    }
    lib_path = OUT_DIR / "verified_rules.json"
    lib_path.write_text(json.dumps(lib_obj, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {lib_path} ({lib_path.stat().st_size/1e6:.2f} MB)", flush=True)

    report = {
        "schema": "qreach.rules.mining_report.v1",
        "elapsed_analysis_s": round(time.time() - t_start, 2),
        "corpus": corpus_meta,
        "window_sets": {
            "mining_windows": corpus_meta["n_mining"],
            "holdout_windows": len(holdout_items),
            "mining_holdout_unitarity_fingerprint_overlap": holdout_overlap,
        },
        "mining_yield": {
            "raw_candidate_instances_extracted": sum(st.get("ex:extracted_candidates", 0) for st in agg_stats.values()),
            "exact_tuple_dedup_candidates": len(pool_rules),
            "merged_lhs_and_rhs_unitary_fp_unique_pool": len(merged),
            "selected_final_library_rules": len(selected),
            "expansion_vs_149_e44_core_v1": round(len(selected) / 149.0, 2),
            "expansion_vs_1474_quartz_full": round(len(selected) / 1474.0, 2),
        },
        "backend_stats": backend_summary,
        "backend_non_equivalence_side_finding": {
            "description": "3 windows produced overlap=0.5 under Qiskit transpile(optimization_level=3, basis=['h','x','rz','cx','s','t','cz']) verified directly with Qiskit Operator; all 3 were rejected by exact unitary gating (0 non-equivalent rules admitted).",
            "witnesses_file": "runs/rule_mining/non_equivalent_witnesses.json",
        },
        "final_library_summary": summary_block,
        "quartz_comparison": {
            "quartz_full_rules_with_src_tgt": len(full),
            "e44_core_v1_rules": len(e44),
            "beyond_quartz_immediate_definition": "lhs is not direct canonical match of any Quartz source on same relative port set, AND rhs is not reachable by <=2 Quartz full rule applications (BFS over exact gate sequences on relative ports).",
            "template_buckets": {
                "A_e44_core_v1": e44_tm,
                "B_quartz_full": full_tm,
                "discovered_library": lib_tm,
            },
            "depth6_sequence_reachability": depth6_reach,
        },
        "heldout_expressiveness": {
            "num_holdout_windows": len(holdout_items),
            "holdout_window_num_qubits_dist": dict(Counter(h["n"] for h in holdout_items)),
            "search_budget": {"algorithm": "greedy_beam_search over contiguous subsequence local port matching", "max_states": 1500, "max_iter": 32, "beam_width": 8},
            "arms": arm_agg,
            "external_backend_reference_same_basis": ext_refs,
            "heldout_bfs_depth6_target_reachability": heldout_bfs,
        },
    }
    (OUT_DIR / "mining_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT_DIR / 'mining_report.json'} in total {time.time()-t_start:.1f}s", flush=True)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-rules", type=int, default=4800)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    run_analysis(max_rules=args.max_rules, workers=args.workers)
