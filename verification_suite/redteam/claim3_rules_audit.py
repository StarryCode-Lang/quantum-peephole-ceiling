"""Independent red-team audit of Claim 3: 4,800 discovered rules.

Parts:
A) Stratified 300-rule Qiskit Operator unitary re-verification (independent).
B) Full 4,800 load audit via load_discovered_rules, cost_delta / anti-reducing /
   duplicate statistics.
C) Independent contiguous matcher implementing native rule.rs bind_positions
   semantics; triggerable-rule fraction on 500 real benchmark windows and 500
   random windows; EngineSession beam/sa path rule_id usage.
D) Adversarial match_mode='subsequence' windows with intervening shared-qubit
   gates, verified with Qiskit Operator on best_gates and all path_states.
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.engine.rules import (
    PatternRule,
    load_discovered_rules,
    load_quartz_rules,
    pattern_rule_from_generic,
)
from src.engine.search import EngineSession
from src.optimisation.certified_landscape import angles_equal, normalize_angle

OUT_DIR = REPO / "verification_suite" / "redteam"
RULES_JSON = REPO / "data" / "discovered_rules" / "verified_rules.json"


def build_u(nq: int, ops: list) -> np.ndarray:
    qc = QuantumCircuit(nq)
    for op in ops:
        name = op["name"]
        qs = list(op["qubits"])
        ang = op.get("angle", None)
        if name in ("rz", "rx", "ry"):
            getattr(qc, name)(float(ang if ang is not None else 0.0), qs[0])
        elif name in ("h", "x", "y", "z", "s", "sdg", "t", "tdg", "cx", "cz", "swap"):
            getattr(qc, name)(*qs)
        else:
            raise ValueError(f"unsupported gate {name}")
    return Operator(qc).data


def part_a_unitary_sample(raw_rules: list) -> tuple[dict, set]:
    rng = random.Random(4800300)
    # Stratify across family x num_qubits
    buckets = defaultdict(list)
    for idx, r in enumerate(raw_rules):
        buckets[(r["family"], r["num_qubits"])].append(idx)
    chosen = []
    strata_info = {}
    for k in sorted(buckets):
        idxs = sorted(buckets[k])
        rng.shuffle(idxs)
        take = min(len(idxs), max(6, round(300 * len(idxs) / len(raw_rules))))
        chosen.extend(idxs[:take])
        strata_info[str(k)] = take
    # Top up to exactly 300 from remaining pool
    remaining = [i for i in range(len(raw_rules)) if i not in set(chosen)]
    rng.shuffle(remaining)
    for i in remaining:
        if len(chosen) >= 300:
            break
        chosen.append(i)
    chosen = chosen[:300]

    overlaps = []
    min_overlap = 1.0
    failures = []
    strict_eq = 0
    per_family = defaultdict(list)
    verified_indices = set()
    for idx in chosen:
        r = raw_rules[idx]
        u_l = build_u(r["num_qubits"], r["lhs"])
        u_r = build_u(r["num_qubits"], r["rhs"])
        ov = float(abs(np.trace(u_l.conj().T @ u_r)) / (2 ** r["num_qubits"]))
        overlaps.append(ov)
        min_overlap = min(min_overlap, ov)
        per_family[r["family"]].append(ov)
        if ov >= 1.0 - 1e-9:
            verified_indices.add(idx)
        else:
            failures.append({"index": idx, "id": r["id"], "overlap": ov, "rule": r})
        if np.allclose(u_l, u_r, atol=1e-9, rtol=0.0):
            strict_eq += 1
    res = {
        "sample_size": len(chosen),
        "strata_counts": strata_info,
        "pass_count_1_minus_1e_9": sum(o >= 1.0 - 1e-9 for o in overlaps),
        "min_overlap": min_overlap,
        "mean_overlap": float(np.mean(overlaps)),
        "strict_matrix_equal_ignoring_global_phase_up_to_1e_9_count": strict_eq,
        "per_family_min_overlap": {f: min(v) for f, v in per_family.items()},
        "failures": failures,
    }
    # Also verify extra rules for subsequence test pool
    extra_verified = set()
    for idx in range(len(raw_rules)):
        if idx in verified_indices or idx not in chosen:
            if len(extra_verified) < 80 and idx not in verified_indices and raw_rules[idx]["num_qubits"] <= 3:
                r = raw_rules[idx]
                u_l = build_u(r["num_qubits"], r["lhs"])
                u_r = build_u(r["num_qubits"], r["rhs"])
                if abs(np.trace(u_l.conj().T @ u_r)) / (2 ** r["num_qubits"]) >= 1.0 - 1e-9 and len(r["lhs"]) >= 2:
                    extra_verified.add(idx)
    verified_indices |= extra_verified
    return res, verified_indices


def part_b_load_and_metadata(raw_rules: list) -> tuple[dict, list]:
    loaded = load_discovered_rules(RULES_JSON)
    n_lhs_gt_rhs = sum(1 for r in loaded if len(r.lhs) > len(r.rhs))
    n_lhs_eq_rhs = sum(1 for r in loaded if len(r.lhs) == len(r.rhs))
    n_rhs_empty = sum(1 for r in loaded if len(r.rhs) == 0)
    cd_mismatch = sum(1 for r in raw_rules if r.get("cost_delta") != len(r["rhs"]) - len(r["lhs"]))
    # Structural uniqueness modulo exact ordered (name, qubits, angle) and unordered port relabel
    def sig_side(ops):
        return tuple((op.name, op.qubits, op.angle, op.param) for op in ops)

    exact_pattern_pairs = set()
    for r in loaded:
        exact_pattern_pairs.add((r.num_qubits, sig_side(r.lhs), sig_side(r.rhs)))
    # Modulo global port renaming: canonicalize template qubit labels in order of first appearance
    canon_pairs = set()
    for r in loaded:
        lab = {}
        def cv(ops):
            out = []
            for op in ops:
                qs = tuple(lab.setdefault(q, len(lab)) for q in op.qubits)
                out.append((op.name, qs, op.angle, op.param))
            return tuple(out)
        canon_pairs.add((r.num_qubits, cv(r.lhs), cv(r.rhs)))
    n_subseq_in_lib = sum(1 for r in loaded if r.match_mode == "subsequence")
    return ({
        "input_count": len(raw_rules),
        "loaded_count": len(loaded),
        "silently_skipped_or_failed_count": len(raw_rules) - len(loaded),
        "lhs_more_gates_than_rhs_count": n_lhs_gt_rhs,
        "lhs_equal_rhs_count": n_lhs_eq_rhs,
        "rhs_empty_count": n_rhs_empty,
        "cost_delta_field_mismatch_count": cd_mismatch,
        "unique_exact_patterns": len(exact_pattern_pairs),
        "unique_patterns_modulo_port_relabeling": len(canon_pairs),
        "subsequence_mode_rules_in_library": n_subseq_in_lib,
        "fixed_angle_lhs_rule_count": sum(1 for r in loaded if any(op.angle is not None for op in r.lhs)),
    }, loaded)


def independent_rule_matches(rule: PatternRule, gates: list, nq: int) -> bool:
    """Engine-contiguous semantics: operand pairing bijection + AK_SRC/AK_FIXED angle checks.

    Only used to test existence of at least one match on the window.
    """
    if rule.num_qubits > nq:
        return False
    lhs = rule.lhs
    m = len(lhs)
    n = len(gates)
    if m > n:
        return False
    names = [g["name"] for g in gates]
    for pos in range(n - m + 1):
        fwd = {}
        rev = {}
        src_vals = {}
        ok = True
        for op, g in zip(lhs, gates[pos:pos + m]):
            if op.name != g["name"] or len(op.qubits) != len(g["qubits"]):
                ok = False
                break
            aq = g["qubits"]
            for t, a in zip(op.qubits, aq):
                if t in fwd:
                    if fwd[t] != a:
                        ok = False
                        break
                elif a in rev:
                    ok = False
                    break
                else:
                    fwd[t] = a
                    rev[a] = t
            if not ok:
                break
            if op.param is not None:
                ga = g.get("angle")
                if ga is None:
                    ok = False
                    break
                val = normalize_angle(ga)
                if op.param in src_vals and not angles_equal(src_vals[op.param], val):
                    ok = False
                    break
                src_vals[op.param] = val
            elif op.angle is not None:
                ga = g.get("angle")
                if ga is None or not angles_equal(ga, op.angle):
                    ok = False
                    break
        if ok:
            return True
    return False


def part_c_trigger(loaded: list, raw_rules: list):
    bw = json.loads((REPO / "baselines/pre_overhaul/baseline_windows.json").read_text(encoding="utf-8"))["windows"]
    dw = json.loads((REPO / "verification_suite/results/deterministic_windows_200.json").read_text(encoding="utf-8"))
    real_windows = []
    for w in bw + dw:
        gs = [{"name": g["name"], "qubits": list(g["qubits"]), "angle": g.get("angle")} for g in w["gates"]]
        if gs:
            real_windows.append((w["num_qubits"], gs))
    # Add 100 sub-slices of real windows to reach 500 real windows
    rng = random.Random(777)
    extra_real = []
    while len(real_windows) + len(extra_real) < 500:
        nq, gs = rng.choice(real_windows)
        if len(gs) >= 12:
            L = rng.randint(12, min(len(gs), 20))
            st = rng.randint(0, len(gs) - L)
            sub = gs[st:st + L]
            extra_real.append((nq, sub))
        else:
            extra_real.append((nq, gs))
    real_500 = real_windows + extra_real

    # 500 random synthetic windows: realistic angles (multiples of pi/4 + continuous)
    syn_500 = []
    for _ in range(500):
        nq = rng.randint(2, 5)
        L = rng.randint(12, 24)
        gs = []
        for _ in range(L):
            name = rng.choice(["h", "x", "rz", "rz", "rz", "cx", "t", "tdg", "s"])
            if name == "cx" and nq >= 2:
                qs = rng.sample(range(nq), 2)
                ang = None
            else:
                qs = [rng.randrange(nq)]
                ang = rng.choice([math.pi / 4, -math.pi / 4, math.pi / 2, -math.pi / 2, math.pi, rng.uniform(-math.pi, math.pi)]) if name == "rz" else None
            gs.append({"name": name, "qubits": qs, "angle": ang})
        syn_500.append((nq, gs))

    # Fast index by gate-name signature
    sig_to_rules = defaultdict(list)
    for i, r in enumerate(loaded):
        sig_to_rules[tuple(op.name for op in r.lhs)].append(i)

    def trigger_set(windows):
        hit = set()
        hit_cost_reducing = set()
        for nq, gs in windows:
            names = tuple(g["name"] for g in gs)
            cand = set()
            for i in range(len(gs)):
                for L in {len(s) for s in sig_to_rules.keys()}:
                    if i + L <= len(gs):
                        cand.update(sig_to_rules.get(names[i:i + L], ()))
            for ri in cand:
                if ri in hit:
                    continue
                r = loaded[ri]
                if independent_rule_matches(r, gs, nq):
                    hit.add(ri)
                    if len(r.lhs) > len(r.rhs):
                        hit_cost_reducing.add(ri)
        return hit, hit_cost_reducing

    t0 = time.time()
    hit_real, hit_real_red = trigger_set(real_500)
    t1 = time.time()
    hit_syn, hit_syn_red = trigger_set(syn_500)
    t2 = time.time()

    by_fam_real = Counter(loaded[i].family for i in hit_real)
    by_fam_total = Counter(r.family for r in loaded)
    # Fixed-angle vs symbolic/angle-free match rate
    n_fixed = sum(1 for r in loaded if any(op.angle is not None for op in r.lhs))
    n_fixed_hit = sum(1 for i in hit_real if any(op.angle is not None for op in loaded[i].lhs))

    # EngineSession beam & sa with Quartz full + discovered rules on 60 windows (3-4 qubits, len 12-20)
    q_full = load_quartz_rules("full")
    both_rules = list(q_full) + loaded
    sess_both = EngineSession(rules=both_rules, include_pair=True, commutation_mode="syntactic")
    sess_disc = EngineSession(rules=loaded, include_pair=True, commutation_mode="syntactic")

    # Build 60 windows from real windows with nq in 3..4 and len 12..20
    cand_w = [(nq, gs) for nq, gs in real_500 if 3 <= nq <= 4 and 12 <= len(gs) <= 20]
    rng.shuffle(cand_w)
    sel60 = cand_w[:60]
    engine_path_ids_both = set()
    engine_path_ids_disc = set()
    disc_path_ids_in_both = 0
    t_beam = time.time()
    for nq, gs in sel60:
        rb = sess_both.search(gs, num_qubits=nq, method="beam", horizon=20, time_budget_s=0.02, max_expansions=0, beam_width=32)
        for p in rb.path:
            engine_path_ids_both.add(p["rule_id"])
        rd = sess_disc.search(gs, num_qubits=nq, method="beam", horizon=20, time_budget_s=0.02, max_expansions=0, beam_width=32)
        for p in rd.path:
            engine_path_ids_disc.add(p["rule_id"])
    t_beam_dt = time.time() - t_beam
    # SA short budget (~2-3 s total target)
    t_sa = time.time()
    for nq, gs in sel60[:40]:
        rs = sess_sa.search(gs, num_qubits=nq, method="sa", time_budget_s=0.05, seed=42) if False else None
    # Use one shared SA session
    sess_sa = EngineSession(rules=both_rules, include_pair=True, commutation_mode="syntactic")
    for nq, gs in sel60[:40]:
        rs = sess_sa.search(gs, num_qubits=nq, method="sa", time_budget_s=0.05, seed=42)
        for p in rs.path:
            engine_path_ids_both.add(p["rule_id"])
    t_sa_dt = time.time() - t_sa
    discovered_ids = {r.rule_id for r in loaded}
    sess_both.close(); sess_disc.close(); sess_sa.close()

    return {
        "matcher_wall_s": t2 - t0,
        "real_windows_500_triggerable_rules": len(hit_real),
        "real_windows_500_triggerable_fraction": len(hit_real) / len(loaded),
        "real_windows_500_cost_reducing_triggerable_rules": len(hit_real_red),
        "real_windows_500_never_matched_rules": len(loaded) - len(hit_real),
        "by_family_triggered_real": {f: {"triggered": by_fam_real[f], "total": by_fam_total[f]} for f in by_fam_total},
        "fixed_angle_rules_total": n_fixed,
        "fixed_angle_rules_triggered_real": n_fixed_hit,
        "synthetic_windows_500_triggerable_rules": len(hit_syn),
        "synthetic_windows_500_triggerable_fraction": len(hit_syn) / len(loaded),
        "synthetic_windows_500_cost_reducing_triggerable_rules": len(hit_syn_red),
        "engine_beam_sa_distinct_pattern_rule_ids_in_best_paths_quartz_plus_disc": len((engine_path_ids_both & discovered_ids)),
        "engine_beam_sa_distinct_rule_ids_in_best_paths_pure_disc": len(engine_path_ids_disc & discovered_ids),
        "engine_beam_wall_s": t_beam_dt,
        "engine_sa_wall_s": t_sa_dt,
    }


def part_d_subsequence_adversarial(raw_rules: list, verified_indices: set) -> dict:
    rng = random.Random(314159)
    # Select 30 verified unitary rules with len(lhs)>=2 and num_qubits<=3
    pool = [i for i in sorted(verified_indices) if len(raw_rules[i]["lhs"]) >= 2 and raw_rules[i]["num_qubits"] <= 3]
    rng.shuffle(pool)
    chosen = pool[:40]
    subseq_rules = []
    for k, idx in enumerate(chosen):
        d = dict(raw_rules[idx])
        d["match_mode"] = "subsequence"
        d["id"] = f"subseq_adv_{k}_{d.get('id', idx)}"
        r = pattern_rule_from_generic(d, k)
        subseq_rules.append(r)

    # Adversarial windows: embed lhs of rule with mapped ports, insert intervening gates
    # that share qubits with matched gates (must be rejected) and disjoint gates (allowed).
    windows = []
    meta = []
    for wi in range(40):
        r = subseq_rules[wi % len(subseq_rules)]
        nq = max(3, r.num_qubits + 1)  # add a spectator wire too
        if nq > 5:
            nq = r.num_qubits
        ports = list(range(r.num_qubits))
        perm_ports = ports[:]
        rng.shuffle(perm_ports)
        # Map template port t -> physical qubit perm_ports[t]
        def phys(qt):
            return perm_ports[qt]

        lhs_phys = []
        for op in r.lhs:
            ang = op.angle if op.angle is not None else None
            lhs_phys.append({"name": op.name, "qubits": [phys(q) for q in op.qubits], "angle": ang})

        matched_qs = set(q for g in lhs_phys for q in g["qubits"])
        # Intervening gates that share qubits with SOME matched gate(s)
        mode = wi % 4
        gates = []
        # Put some prefix gates
        for _ in range(2):
            p = rng.choice(["h", "rz", "x"])
            gates.append({"name": p, "qubits": [rng.choice(sorted(matched_qs))], "angle": 0.37 if p == "rz" else None})
        for li, g in enumerate(lhs_phys):
            if li > 0:
                # Insert 1-2 adversarial gates between matched gates
                for _ in range(rng.randint(1, 2)):
                    if mode == 0:
                        # share qubit with first matched gate ONLY (not last)
                        target_q = g["qubits"][0] if rng.random() < 0.5 else rng.choice(sorted(matched_qs))
                        # Force qubit belonging to an EARLIER matched gate
                        earlier_qs = sorted(set(q for gg in lhs_phys[:li] for q in gg["qubits"]))
                        target_q = rng.choice(earlier_qs)
                        sn = rng.choice(["cx", "rz", "x", "h"])
                        if sn == "cx":
                            other = rng.choice([q for q in range(nq) if q != target_q])
                            sqs = [target_q, other] if rng.random() < 0.5 else [other, target_q]
                            gates.append({"name": "cx", "qubits": sqs, "angle": None})
                        else:
                            gates.append({"name": sn, "qubits": [target_q], "angle": 0.618 if sn == "rz" else None})
                    elif mode == 1:
                        # Gates on a qubit that is in matched_qs (shared), alternating types
                        q = rng.choice(sorted(matched_qs))
                        gates.append({"name": "rz", "qubits": [q], "angle": 0.412})
                    elif mode == 2:
                        # Mix: some disjoint spectator gates and some shared-qubit gates
                        if rng.random() < 0.5 and nq - 1 not in matched_qs:
                            free_q = [q for q in range(nq) if q not in matched_qs][0]
                            gates.append({"name": "rz", "qubits": [free_q], "angle": 0.29})
                        else:
                            q = rng.choice(sorted(matched_qs))
                            gates.append({"name": "h", "qubits": [q], "angle": None})
                    else:
                        # Swap-like gates touching two matched wires (very adversarial)
                        mq = sorted(matched_qs)
                        if len(mq) >= 2:
                            gates.append({"name": "cx", "qubits": [mq[0], mq[1]], "angle": None})
                        else:
                            gates.append({"name": "rz", "qubits": [mq[0]], "angle": -0.53})
            gates.append(g)
        # Suffix gates
        for _ in range(2):
            p = rng.choice(["h", "x", "rz"])
            gates.append({"name": p, "qubits": [rng.randrange(nq)], "angle": -0.21 if p == "rz" else None})
        windows.append((nq, gates))
        meta.append((r.rule_id, mode))

    # Session with ONLY subsequence rules (so output changes are attributable)
    sess_sub = EngineSession(rules=subseq_rules, include_pair=False, commutation_mode="syntactic")
    sess_sub_pair = EngineSession(rules=subseq_rules, include_pair=True, commutation_mode="syntactic")

    non_equiv = []
    checks_done = 0
    min_ov_overall = 1.0
    for wi, (nq, gates) in enumerate(windows):
        u_in = build_u(nq, gates)
        for tag, sess in (("sub_only_nopair", sess_sub), ("sub_only_pair", sess_sub_pair)):
            for method, kw in (("bfs", {"horizon": 3, "max_expansions": 20000}), ("beam", {"horizon": 15, "max_expansions": 3000, "beam_width": 24})):
                res = sess.search(gates, num_qubits=nq, method=method, **kw)
                states_to_check = [("best_gates", res.best_gates)] + [
                    (f"path_state_{i}", ps.gates) for i, ps in enumerate(res.path_states)
                ]
                for label, st_gates in states_to_check:
                    ops = [{"name": g.name, "qubits": list(g.qubits), "angle": g.angle} for g in st_gates]
                    u_out = build_u(nq, ops)
                    ov = float(abs(np.trace(u_in.conj().T @ u_out)) / (2 ** nq))
                    min_ov_overall = min(min_ov_overall, ov)
                    checks_done += 1
                    if ov < 1.0 - 1e-9:
                        non_equiv.append({
                            "window_index": wi, "rule_id": meta[wi][0], "mode": meta[wi][1],
                            "config": tag, "method": method, "state": label,
                            "overlap": ov, "input_gates": gates, "output_gates": ops,
                        })
    sess_sub.close(); sess_sub_pair.close()
    return {
        "adversarial_windows_count": len(windows),
        "unitary_checks_performed": checks_done,
        "non_equivalent_outputs_count": len(non_equiv),
        "min_overlap_observed": min_ov_overall,
        "non_equivalent_examples": non_equiv[:5],
    }


def main():
    t0 = time.time()
    data = json.loads(RULES_JSON.read_text(encoding="utf-8"))
    raw_rules = data["rules"]
    print("Part A: unitary sample...", flush=True)
    pa, verified_indices = part_a_unitary_sample(raw_rules)
    print(f"Part A done ({time.time()-t0:.1f}s): pass {pa['pass_count_1_minus_1e_9']}/{pa['sample_size']}", flush=True)
    print("Part B: load & metadata...", flush=True)
    pb, loaded = part_b_load_and_metadata(raw_rules)
    print(f"Part B done: loaded {pb['loaded_count']}", flush=True)
    print("Part C: trigger rates...", flush=True)
    pc = part_c_trigger(loaded, raw_rules)
    print(f"Part C done ({time.time()-t0:.1f}s): real trigger {pc['real_windows_500_triggerable_rules']}", flush=True)
    print("Part D: subsequence adversarial...", flush=True)
    pd = part_d_subsequence_adversarial(raw_rules, verified_indices)
    print(f"Part D done: non-equiv {pd['non_equivalent_outputs_count']} / {pd['unitary_checks_performed']}", flush=True)

    out = {
        "part_a_unitary_sample": pa,
        "part_b_load_metadata": pb,
        "part_c_trigger_rates": pc,
        "part_d_subsequence_adversarial": pd,
        "total_wall_s": time.time() - t0,
    }
    (OUT_DIR / "claim3_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Saved claim3_results.json", flush=True)


if __name__ == "__main__":
    main()
