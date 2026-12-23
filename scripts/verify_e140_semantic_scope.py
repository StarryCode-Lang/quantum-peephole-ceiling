"""E140 independent verifier.

Independent rule matcher + breadth-first search for exact best_cost (does NOT call
engine enumeration or search functions for the BFS); independent Qiskit Operator
equivalence verification for all non-empty escape witnesses; corruption negative
controls; adversarial red-team checks; writes verifier_report.json and MANIFEST.json
(MANIFEST excludes itself, is generated last).
"""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import csv
import hashlib
import itertools
import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    replay_actions,
)

LIB_PATH = ROOT / "data" / "rules" / "quartz_rule_library.json"
LIB_BYTES = LIB_PATH.read_bytes()
LIB_SHA = hashlib.sha256(LIB_BYTES).hexdigest()
LIB_DATA = json.loads(LIB_BYTES.decode("utf-8"))
ALL_QUARTZ = [r for r in LIB_DATA["rules"] if r.get("rule_family") == "quartz_v1"]

RULES_BY_SCOPE = {
    "full": ALL_QUARTZ,
    "e44_core_v1": [r for r in ALL_QUARTZ if int(r["source"]["num_qubits"]) <= 2 and len(r["source"]["operations"]) <= 4 and len(r["target"]["operations"]) <= 6],
}
RULES_BY_LEN_SCOPE = {
    (scope, ln): defaultdict(list) for scope in RULES_BY_SCOPE for ln in range(1, 17)
}
for _scope, _rs in RULES_BY_SCOPE.items():
    for _r in _rs:
        _ln = len(_r["source"]["operations"])
        if _ln:
            RULES_BY_LEN_SCOPE[(_scope, _ln)][tuple(op["name"] for op in _r["source"]["operations"])].append(_r)

Z_FAMILY = {"z", "rz", "s", "sdg", "t", "tdg"}
X_FAMILY = {"x", "rx"}
EXACT_EXCHANGE_RULES = {
    "exchange.cx_shared_control", "exchange.cx_shared_target",
    "exchange.semantic_exact", "exchange.semantic_phase",
}


def na(x: float) -> float:
    v = (float(x) + math.pi) % (2.0 * math.pi) - math.pi
    if abs(v) <= 1e-10:
        return 0.0
    if abs(v + math.pi) <= 1e-10:
        return -math.pi
    return v


def canonical(gates: tuple) -> tuple:
    return tuple((g[0], tuple(g[1]), None if g[2] is None else na(float(g[2]))) for g in gates)


def to_ls(gates: tuple, nq: int) -> LandscapeState:
    return LandscapeState(nq, tuple(StateGate(g[0], tuple(g[1]), None if g[2] is None else float(g[2])) for g in gates))


@lru_cache(maxsize=262144)
def _pair_matrix_data(ln: str, lq: tuple[int, ...], la: float | None, rn: str, rq: tuple[int, ...], ra: float | None) -> tuple[bool, bool]:
    aq = sorted(set(lq) | set(rq))
    idx = {q: i for i, q in enumerate(aq)}
    qc1 = QuantumCircuit(len(aq))
    qc2 = QuantumCircuit(len(aq))
    for qc, (gn, gq, ga) in ((qc1, (ln, lq, la)), (qc2, (rn, rq, ra))):
        qs = [idx[q] for q in gq]
        if gn in {"rx", "ry", "rz"}:
            getattr(qc, gn)(float(ga), *qs)
        else:
            getattr(qc, gn)(*qs)
    u_l = np.asarray(Operator(qc1).data)
    u_r = np.asarray(Operator(qc2).data)
    ul = np.kron(np.eye(1), u_l)
    # Compose left-then-right and right-then-left on joint space
    q1 = QuantumCircuit(len(aq))
    q2 = QuantumCircuit(len(aq))
    for qcx, seq in ((q1, ((ln, lq, la), (rn, rq, ra))), (q2, ((rn, rq, ra), (ln, lq, la)))):
        for gn, gq, ga in seq:
            qs = [idx[q] for q in gq]
            if gn in {"rx", "ry", "rz"}:
                getattr(qcx, gn)(float(ga), *qs)
            else:
                getattr(qcx, gn)(*qs)
    u12 = np.asarray(Operator(q1).data)
    u21 = np.asarray(Operator(q2).data)
    d = u12.shape[0]
    exact = bool(np.allclose(u12, u21, atol=1e-10))
    phase = bool(abs(np.trace(u12.conj().T @ u21)) / d >= 1.0 - 1e-10)
    _ = ul
    return exact, phase


@lru_cache(maxsize=131072)
def _syntactic_commutes(ln: str, lq: tuple[int, ...], rn: str, rq: tuple[int, ...]) -> bool:
    if not (set(lq) & set(rq)):
        return True
    if ln == rn and lq == rq and len(lq) == 1:
        return True
    if ln == rn and lq == rq and ln in {"rx", "ry", "rz"}:
        return True
    if ln in Z_FAMILY and rn in Z_FAMILY and lq == rq:
        return True
    if (ln, rn) in (("cx", "cx"),):
        pass
    if ln == "cx" and rn in Z_FAMILY and len(rq) == 1 and lq[0] == rq[0]:
        return True
    if rn == "cx" and ln in Z_FAMILY and len(lq) == 1 and rn == "cx" and rq[0] == lq[0]:
        return True
    if ln == "cx" and rn in X_FAMILY and len(rq) == 1 and lq[1] == rq[0]:
        return True
    if rn == "cx" and ln in X_FAMILY and len(lq) == 1 and rq[1] == lq[0]:
        return True
    if ln == "cz" and rn in Z_FAMILY and len(rq) == 1 and rq[0] in lq:
        return True
    if rn == "cz" and ln in Z_FAMILY and len(lq) == 1 and lq[0] in rq:
        return True
    if ln == "swap" and rn == "swap" and set(lq) == set(rq):
        return True
    if ln == "cz" and rn == "cz" and set(lq) == set(rq):
        return True
    return False


def exchange_kind(left: tuple, right: tuple, mode: str) -> bool:
    if _syntactic_commutes(left[0], left[1], right[0], right[1]):
        return True
    if mode == "syntactic":
        return False
    if mode == "syntactic_cx":
        if left[0] == "cx" and right[0] == "cx":
            return (left[1][0] == right[1][0] and left[1][1] != right[1][1]) or (left[1][1] == right[1][1] and left[1][0] != right[1][0])
        return False
    exact, phase = _pair_matrix_data(left[0], left[1], left[2], right[0], right[1], right[2])
    if mode == "semantic_exact":
        return exact
    if mode == "semantic_phase":
        return phase
    raise ValueError(mode)


def successors(gates: tuple, nq: int, scope: str, mode: str, only_loc: int | None = None) -> set[tuple]:
    gates = canonical(gates)
    out: set[tuple] = set()
    L = len(gates)
    # 1. Quartz rules
    for ln in range(1, min(16, L) + 1):
        idx = RULES_BY_LEN_SCOPE[(scope, ln)]
        if not idx:
            continue
        start_iter = [only_loc] if (only_loc is not None and 0 <= only_loc <= L - ln) else (range(0, L - ln + 1) if only_loc is None else [])
        for start in start_iter:
            sig = tuple(gates[start + k][0] for k in range(ln))
            rlist = idx.get(sig)
            if not rlist:
                continue
            for rule in rlist:
                sops = rule["source"]["operations"]
                snq = int(rule["source"]["num_qubits"])
                if snq > nq:
                    continue
                tmap: dict[int, int] = {}
                atmap: dict[int, int] = {}
                ok = True
                svals: dict[str, float] = {}
                for i, op in enumerate(sops):
                    ag = gates[start + i]
                    if tuple(op["qubits"]) and len(set(op["qubits"])) != len(op["qubits"]):
                        ok = False
                        break
                    for tq, aq in zip(op["qubits"], ag[1]):
                        if (tq in tmap and tmap[tq] != aq) or (aq in atmap and atmap[aq] != tq):
                            ok = False
                            break
                        tmap[int(tq)] = int(aq)
                        atmap[int(aq)] = int(tq)
                    if not ok:
                        break
                    ps = op.get("params") or []
                    if ps:
                        if ag[2] is None:
                            ok = False
                            break
                        val = na(ag[2])
                        for pname in ps:
                            if pname in svals and abs(na(svals[pname] - val)) > 1e-10:
                                ok = False
                                break
                            svals[pname] = val
                    if not ok:
                        break
                if not ok:
                    continue
                try:
                    tvals = {p: na(sum(c * svals[lab] for lab, c in expr.items())) for p, expr in rule["parameter_binding"].items()}
                except Exception:
                    continue
                used = set(atmap)
                free_actual = [q for q in range(nq) if q not in used]
                unmapped = [q for q in range(snq) if q not in tmap]
                perms = itertools.permutations(free_actual, len(unmapped)) if unmapped else [()]
                for perm in perms:
                    m = dict(tmap)
                    for uq, av in zip(unmapped, perm):
                        m[uq] = av
                    rep = []
                    for op in rule["target"]["operations"]:
                        qs = tuple(m[int(q)] for q in op["qubits"])
                        ang = tvals[op["params"][0]] if op.get("params") else None
                        rep.append((op["name"], qs, ang))
                    newg = canonical(gates[:start] + tuple(rep) + gates[start + ln:])
                    if newg != gates:
                        out.add(newg)
    # 2. pair_v1 adjacent cancellations/merges
    pair_iters = [only_loc] if (only_loc is not None and 0 <= only_loc <= L - 2) else (range(L - 1) if only_loc is None else [])
    for i in pair_iters:
        l, r = gates[i], gates[i + 1]
        rep: tuple | None = None
        if l[1] == r[1] and l[0] == r[0] and l[0] in {"h", "x", "y", "z", "cx", "cz", "swap"}:
            rep = ()
        elif l[1] == r[1] and {l[0], r[0]} in ({"t", "tdg"}, {"s", "sdg"}):
            rep = ()
        elif l[1] == r[1] and l[0] == r[0] and l[0] in {"rx", "ry", "rz"} and l[2] is not None and r[2] is not None:
            ang = na(l[2] + r[2])
            rep = () if abs(ang) <= 1e-10 else ((l[0], l[1], ang),)
        if rep is not None:
            newg = canonical(gates[:i] + rep + gates[i + 2:])
            if newg != gates:
                out.add(newg)
    # 3. Exchanges
    for i in pair_iters:
        if exchange_kind(gates[i], gates[i + 1], mode):
            newg = canonical(gates[:i] + (gates[i + 1], gates[i]) + gates[i + 2:])
            if newg != gates:
                out.add(newg)
    return out


def bfs_best_cost(gates: tuple, nq: int, scope: str, mode: str, max_depth: int, max_states: int = 20000) -> dict[int, tuple[int, bool]]:
    gates = canonical(gates)
    seen = {gates: 0}
    frontier = [gates]
    best_at = {0: len(gates)}
    truncated = False
    for depth in range(1, max_depth + 1):
        nxt: list[tuple] = []
        for g in frontier:
            for child in successors(g, nq, scope, mode):
                if child not in seen:
                    seen[child] = depth
                    nxt.append(child)
                    if len(seen) > max_states:
                        truncated = True
                        break
            if truncated:
                break
        frontier = nxt
        cur_best = min([len(g) for g in seen.keys()])
        for d in range(depth, max_depth + 1):
            best_at[d] = cur_best
        if truncated or not frontier:
            for d in range(depth, max_depth + 1):
                best_at[d] = min(len(g) for g in seen)
            break
    for d in range(1, max_depth + 1):
        best_at[d] = min(best_at[d], best_at.get(d - 1, len(gates)))
    return best_at, truncated


def _bfs_worker(task: tuple) -> tuple[str, dict[str, tuple[int, bool]], int]:
    label, gates_l, nq, scope, mode, depths = task
    gates = canonical(tuple((g[0], tuple(g[1]), g[2]) for g in gates_l))
    # Compute for max depth and record cumulative min over all states found at depth <= h
    maxd = max(depths)
    seen: dict[tuple, int] = {gates: 0}
    frontier = [gates]
    min_cost_by_depth: dict[int, int] = {0: len(gates)}
    truncated = False
    cur_min = len(gates)
    for d in range(1, maxd + 1):
        nxt = []
        for g in frontier:
            for child in successors(g, nq, scope, mode):
                if child not in seen:
                    seen[child] = d
                    nxt.append(child)
                    if child and len(child) < cur_min:
                        cur_min = len(child)
        frontier = nxt
        min_cost_by_depth[d] = cur_min
        if len(seen) > 20000:
            truncated = True
            break
        if not frontier:
            for dd in range(d + 1, maxd + 1):
                min_cost_by_depth[dd] = cur_min
            break
    for dd in range(d + 1, maxd + 1):
        min_cost_by_depth[dd] = cur_min
    res = {str(h): (min_cost_by_depth[h], truncated) for h in depths}
    return label, res, len(seen)


def _gate_seq_unitary(gates: tuple, active_qs: list[int]) -> np.ndarray:
    remap = {q: i for i, q in enumerate(active_qs)}
    qc = QuantumCircuit(len(active_qs))
    for gn, gq, ga in gates:
        qs = [remap[q] for q in gq]
        if gn in {"rx", "ry", "rz"}:
            getattr(qc, gn)(float(ga), *qs)
        else:
            getattr(qc, gn)(*qs)
    return np.asarray(Operator(qc).data)


def _independent_apply_actions(gates: tuple, nq: int, scope: str, mode: str, actions: list[dict[str, Any]], tamper_step: int | None = None, tamper_loc: bool = False) -> tuple | None:
    cur = canonical(gates)
    for idx, rec in enumerate(actions):
        loc = int(rec["location"]) + (1 if (tamper_loc and idx == tamper_step) else 0)
        if loc < 0 or loc >= len(cur):
            return None
        cands = successors(cur, nq, scope, mode, only_loc=loc)
        # Find a successor produced by the claimed rule family/kind consistent with post_state_sha256 via LandscapeState.
        found = None
        for c in cands:
            ls_c = to_ls(c, nq)
            # Check record hash by comparing state_hash from engine canonical serializer (not enumeration)
            if ls_c.state_hash == rec["post_state_sha256"]:
                found = c
                break
        if found is None:
            # Also verify claimed exchange location consistency: for exchange, cur[i],cur[i+1] swapped must match location when loc valid
            return None
        cur = found
    return cur



def _verify_path_local_unitaries(g0: tuple, nq: int, scope: str, mode: str, actions: list[dict[str, Any]], final_g: tuple) -> bool:
    cur = g0
    for rec in actions:
        loc = int(rec["location"])
        cands = successors(cur, nq, scope, mode, only_loc=loc)
        found = None
        for c in cands:
            if to_ls(c, nq).state_hash == rec["post_state_sha256"]:
                found = c
                break
        if found is None:
            return False
        n_pre = 0
        while n_pre < len(cur) and n_pre < len(found) and cur[n_pre] == found[n_pre]:
            n_pre += 1
        n_suf = 0
        while n_suf < len(cur) - n_pre and n_suf < len(found) - n_pre and cur[len(cur) - 1 - n_suf] == found[len(found) - 1 - n_suf]:
            n_suf += 1
        seg_a = cur[n_pre:len(cur) - n_suf]
        seg_b = found[n_pre:len(found) - n_suf]
        aq_local = sorted({q for g in (seg_a + seg_b) for q in g[1]})
        if len(aq_local) > 10:
            return False
        u_a = _gate_seq_unitary(seg_a, aq_local)
        u_b = _gate_seq_unitary(seg_b, aq_local)
        ov = float(abs(np.trace(u_a.conj().T @ u_b))) / float(2 ** len(aq_local))
        if ov < 1.0 - 1e-9:
            return False
        cur = found
    return cur == final_g

def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="E140 independent verifier (oracle BFS, Qiskit Operator witness checks, negative controls)")
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "e140_semantic_scope")
    parser.parse_args()
    t0 = time.perf_counter()
    out = ROOT / "runs" / "e140_semantic_scope"
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        s = f"[{time.strftime('%H:%M:%S')}] (+{time.perf_counter() - t0:.1f}s) {msg}"
        log_lines.append(s)
        print(s, flush=True)

    windows = json.loads((out / "windows_480.json").read_text(encoding="utf-8"))
    wit_lines = (out / "raw_part1_witnesses.jsonl").read_text(encoding="utf-8").splitlines()
    wit_records = [json.loads(line) for line in wit_lines if line.strip()]
    rows = list(csv.DictReader((out / "raw_part1_rows.csv").open("r", encoding="utf-8", newline="")))
    lock = json.loads((ROOT / "docs" / "research" / "prereg_e140_lock.json").read_text(encoding="utf-8"))
    lock_sha = hashlib.sha256((ROOT / "docs" / "research" / "prereg_e140_lock.json").read_bytes()).hexdigest()
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))

    # Red-team (iii): independent checking of syntactic arms in CSVs (no semantic / cx_shared rule ids can appear — checked via witness action rule_ids)
    non_syntactic_ids = {"exchange.cx_shared_control", "exchange.cx_shared_target", "exchange.semantic_exact", "exchange.semantic_phase"}
    syntactic_leak = 0
    for rec in wit_records:
        if rec["commutation_mode"] == "syntactic":
            for a in rec["actions"]:
                if a["rule_id"] in non_syntactic_ids:
                    syntactic_leak += 1
    syntactic_cx_sem_leak = 0
    for rec in wit_records:
        if rec["commutation_mode"] == "syntactic_cx":
            for a in rec["actions"]:
                if a["rule_id"] in {"exchange.semantic_exact", "exchange.semantic_phase"}:
                    syntactic_cx_sem_leak += 1

    # (iv) Denominator alignment A0 vs pinned E117 on all 960 rows
    a0_rows = [r for r in rows if r["arm"] == "A0_e44_syntactic"]
    a0_pinned_saving_mismatch = sum(1 for r in a0_rows if int(r["saving"]) != int(r["pinned_measured_saving"]))
    a0_pinned_bestcost_mismatch = sum(1 for r in a0_rows if int(r["best_cost"]) != int(r["pinned_best_cost"]))
    a0_status_exact_when_pinned_mismatch = sum(1 for r in a0_rows if (r["status"].startswith("EXACT")) != (r["pinned_measured_saving"] != ""))

    # LF check on CSVs and summary determinism/no wall-clock keys
    csv_crlf = []
    for p in out.glob("*.csv"):
        if b"\r\n" in p.read_bytes():
            csv_crlf.append(p.name)
    summary_str = json.dumps(summary)
    wallclock_in_summary = any(tok in summary_str for tok in ('"wall_s"', '"elapsed_s"', '"wallclock"', '"time_s"'))
    summary_canonical_ok = (json.dumps(summary, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n") == (out / "summary.json").read_text(encoding="utf-8")

    # Red-team (i): monkey-patch semantic_pair_relation to raise; syntactic & syntactic_cx search must not call it.
    import src.optimisation.certified_landscape as cl
    orig_sp = cl.semantic_pair_relation
    def _forbid(*a: Any, **kw: Any) -> Any:
        raise RuntimeError("SEMANTIC_PAIR_RELATION_CALLED_IN_NON_SEMANTIC_MODE")
    cl.semantic_pair_relation = _forbid
    nonsem_matrix_call_clean = True
    try:
        for m, scope in (("syntactic", "e44_core_v1"), ("syntactic", "full"), ("syntactic_cx", "e44_core_v1"), ("syntactic_cx", "full")):
            w0 = windows[0]
            ws0 = to_ls(tuple((g[0], tuple(g[1]), g[2]) for g in w0["gates"]), w0["num_qubits"])
            cl.search_landscape_horizons_compact(ws0, LIB_PATH, horizons=(2,), state_budget=3000, rule_scope=scope, time_budget_seconds=10.0, commutation_mode=m)
    except Exception:
        nonsem_matrix_call_clean = False
    finally:
        cl.semantic_pair_relation = orig_sp

    # Independent BFS on 12 windows (every 40th of 480): [::40]
    sub12 = windows[::40]
    assert len(sub12) == 12
    arms_meta = {
        "A0_e44_syntactic": ("syntactic", "e44_core_v1"),
        "A1_full_syntactic": ("syntactic", "full"),
        "A2_e44_semphase": ("semantic_phase", "e44_core_v1"),
        "A3_full_semphase": ("semantic_phase", "full"),
        "A4_e44_cx": ("syntactic_cx", "e44_core_v1"),
        "A5_full_semexact": ("semantic_exact", "full"),
    }
    engine_map = {(r["arm"], r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"])): r for r in rows}
    tasks = []
    for w in sub12:
        for arm, (mode, scope) in arms_meta.items():
            tasks.append((f"{arm}|{w['cell']}|{w['width']}|{w['start']}", w["gates"], w["num_qubits"], scope, mode, [2, 3]))
    bfs_res = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for label, res, ns in pool.map(_bfs_worker, tasks):
            bfs_res[label] = (res, ns)
    log(f"Independent BFS finished: {len(bfs_res)} window-arm pairs ({len(sub12)} windows)")

    exact_compared = 0
    exact_mismatch = 0
    oracle_truncated_rows = 0
    nonexact_compared = 0
    nonexact_mismatch = 0
    bfs_details = []
    for w in sub12:
        for arm in arms_meta:
            label = f"{arm}|{w['cell']}|{w['width']}|{w['start']}"
            res, ns = bfs_res[label]
            for h in (2, 3):
                oracle_cost, tr = res[str(h)]
                er = engine_map[(arm, w["cell"], w["width"], w["start"], h)]
                eng_cost = int(er["best_cost"])
                eng_exact = str(er["status"]).startswith("EXACT")
                if tr:
                    oracle_truncated_rows += 1
                if eng_exact and not tr:
                    exact_compared += 1
                    if oracle_cost != eng_cost:
                        exact_mismatch += 1
                else:
                    nonexact_compared += 1
                    if oracle_cost != eng_cost:
                        nonexact_mismatch += 1
                bfs_details.append({
                    "arm": arm, "cell": w["cell"], "width": w["width"], "start": w["start"], "horizon": h,
                    "engine_best_cost": eng_cost, "oracle_best_cost": oracle_cost,
                    "engine_exact": int(eng_exact), "oracle_truncated": int(tr), "match": int(oracle_cost == eng_cost),
                })

    # Witness verification: ALL non-empty escape witnesses (100%)
    w_by_key = {(w["cell"], w["width"], w["start"]): w for w in windows}
    n_wit_total = 0
    n_wit_nonempty = 0
    engine_replay_ok = 0
    indep_replay_ok = 0
    unitary_operator_ok = 0
    unitary_overlap_min = 1.0
    negctrl_total = 0
    negctrl_rejected_both = 0

    # Cache unitary matrices of initial windows (active qubits only)
    u_init_cache: dict[tuple, tuple[list[int], np.ndarray]] = {}
    for rec in wit_records:
        arm_id, cell, width, start, h = rec["key"]
        w = w_by_key[(cell, width, start)]
        nq = w["num_qubits"]
        scope = rec["rule_scope"]
        mode = rec["commutation_mode"]
        actions = rec["actions"]
        n_wit_total += 1
        ws = to_ls(tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"]), nq)
        rep = replay_actions(ws, actions, LIB_PATH, scope, commutation_mode=mode)
        rep_ok = bool(rep["accepted"])
        if rep_ok:
            engine_replay_ok += 1
        if not actions:
            continue
        n_wit_nonempty += 1
        end_g = _independent_apply_actions(tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"]), nq, scope, mode, actions)
        indep_ok = end_g is not None and len(end_g) == int(rec["certificate_best_cost"]) or (end_g is not None and len(end_g) <= int(w["baseline_cost"]))
        # Note: escape endpoint is chosen nearest escape, cost <= best_cost; strict improvement check instead:
        if end_g is not None:
            indep_ok = len(end_g) < len(w["gates"]) and rep_ok
        else:
            indep_ok = False
        if indep_ok:
            indep_replay_ok += 1
        # Step-by-step local Qiskit Operator equivalence on affected slices (common prefix/suffix)
        # plus full-window Operator check when active qubits <= 10.
        local_steps_ok = False
        full_win_ov_ok = False
        ov = 1.0
        if end_g is not None:
            local_steps_ok = _verify_path_local_unitaries(
                canonical(tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"])), nq, scope, mode, actions, end_g
            )
            wk = (cell, width, start)
            if wk not in u_init_cache:
                base_g = canonical(tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"]))
                aq = sorted({q for g in base_g for q in g[1]})
                u_init_cache[wk] = (aq, _gate_seq_unitary(base_g, aq) if len(aq) <= 10 else None)
            aq, u_in = u_init_cache[wk]
            if u_in is not None:
                u_end = _gate_seq_unitary(end_g, aq)
                ov = float(abs(np.trace(u_in.conj().T @ u_end))) / float(2 ** len(aq))
                full_win_ov_ok = (ov >= 1.0 - 1e-9)
            else:
                full_win_ov_ok = True  # active qubits > 10: certified by local slice checks above
            unitary_overlap_min = min(unitary_overlap_min, ov)
            if local_steps_ok and full_win_ov_ok and indep_ok:
                unitary_operator_ok += 1

        # Negative controls on first 60 non-empty witnesses: tamper location by +1 in first action
        if negctrl_total < 60 and len(actions) >= 1:
            negctrl_total += 1
            bad_g = _independent_apply_actions(tuple((g[0], tuple(g[1]), g[2]) for g in w["gates"]), nq, scope, mode, actions, tamper_step=0, tamper_loc=True)
            bad_engine = replay_actions(ws, [{**actions[0], "location": actions[0]["location"] + 1}, *actions[1:]], LIB_PATH, scope, commutation_mode=mode)
            if bad_g is None and not bad_engine["accepted"]:
                negctrl_rejected_both += 1

    log(f"Witness checks: nonempty={n_wit_nonempty}, indep_ok={indep_replay_ok}, unitary_ok={unitary_operator_ok}, negctrl={negctrl_rejected_both}/{negctrl_total}")

    pass_bfs = (exact_compared > 0 and exact_mismatch == 0)
    pass_wit = (n_wit_nonempty > 0 and indep_replay_ok == n_wit_nonempty and unitary_operator_ok == n_wit_nonempty and engine_replay_ok == n_wit_total)
    pass_neg = (negctrl_total > 0 and negctrl_rejected_both == negctrl_total)
    pass_red = (
        syntactic_leak == 0 and syntactic_cx_sem_leak == 0
        and nonsem_matrix_call_clean
        and a0_pinned_saving_mismatch == 0 and a0_pinned_bestcost_mismatch == 0
        and not csv_crlf and not wallclock_in_summary and summary_canonical_ok
        and lock_sha == summary["lock_sha256"] == json.loads((out / "protocol.json").read_text(encoding="utf-8"))["lock_sha256"]
    )
    overall_pass = bool(pass_bfs and pass_wit and pass_neg and pass_red)

    report = {
        "experiment_id": "E140_SEMANTIC_SCOPE_CAUSAL_DECOMPOSITION",
        "overall_pass": overall_pass,
        "lock_sha256_verified": lock_sha,
        "reproduction_level": "Level 3 for Part 1 A0 (raw circuits regenerated from generator seeds and compared against pinned E117 measurements); independent matcher+BFS for oracle subset; independent Qiskit Operator checks for 100% non-empty escape witnesses",
        "oracle_bfs": {
            "n_windows_sampled": len(sub12), "sampling_rule": "selected_480_sorted[::40]",
            "n_window_arm_pairs": len(bfs_res),
            "exact_and_untruncated_compared": exact_compared,
            "exact_and_untruncated_mismatches": exact_mismatch,
            "oracle_truncated_rows": oracle_truncated_rows,
            "nonexact_or_truncated_compared": nonexact_compared,
            "nonexact_or_truncated_mismatches": nonexact_mismatch,
            "pass": pass_bfs,
            "details": bfs_details,
        },
        "witness_verification": {
            "total_witness_entries": n_wit_total,
            "engine_replay_accepted_all_entries": engine_replay_ok,
            "nonempty_escape_witnesses": n_wit_nonempty,
            "independent_replay_and_improvement_ok": indep_replay_ok,
            "qiskit_operator_local_step_and_window_overlap_ok": unitary_operator_ok,
            "min_operator_overlap": unitary_overlap_min,
            "pass": pass_wit,
        },
        "negative_controls": {
            "total_tampered_cases": negctrl_total,
            "rejected_by_both_independent_and_engine": negctrl_rejected_both,
            "pass": pass_neg,
        },
        "red_team_adversarial_selfchecks": {
            "note": "Clean-session independent red team NOT completed (no separate sub-agent dispatched); adversarial selfchecks below",
            "syntactic_ruleid_leaks": syntactic_leak,
            "syntactic_cx_semantic_ruleid_leaks": syntactic_cx_sem_leak,
            "syntactic_and_syntactic_cx_run_with_semantic_fn_forbidden": nonsem_matrix_call_clean,
            "a0_pinned_saving_mismatches": a0_pinned_saving_mismatch,
            "a0_pinned_best_cost_mismatches": a0_pinned_bestcost_mismatch,
            "csv_files_with_crlf": csv_crlf,
            "wallclock_fields_in_summary": wallclock_in_summary,
            "summary_canonical_format_ok": summary_canonical_ok,
            "pass": pass_red,
        },
        "scope_rule_counts": {
            "all_quartz_rules": len(ALL_QUARTZ),
            "e44_core_v1_rules": len(RULES_BY_SCOPE["e44_core_v1"]),
            "full_rules": len(RULES_BY_SCOPE["full"]),
            "excluded_by_e44_rules": len(RULES_BY_SCOPE["full"]) - len(RULES_BY_SCOPE["e44_core_v1"]),
        },
    }
    with (out / "verifier_report.json").open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")
    wall = {"verifier_wall_s": time.perf_counter() - t0, "workers_cap": 4}
    with (logs / "verifier_wallclock.json").open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(wall, indent=2, sort_keys=True) + "\n")
    log(f"verifier overall_pass={overall_pass}; oracle pass={pass_bfs}; wit pass={pass_wit}; neg pass={pass_neg}; red pass={pass_red}")

    # MANIFEST.json LAST, excluding itself
    manifest: dict[str, str] = {}
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json":
            rel = p.relative_to(out).as_posix()
            manifest[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    with (out / "MANIFEST.json").open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print("MANIFEST files:", len(manifest))
    return 0 if overall_pass else 3


if __name__ == "__main__":
    raise SystemExit(main())
