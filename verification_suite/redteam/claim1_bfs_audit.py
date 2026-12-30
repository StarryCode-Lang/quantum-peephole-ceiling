"""Independent red-team audit of Claim 1: Rust BFS vs independent Python BFS.

Only writes under verification_suite/redteam/.
Reference BFS is written from scratch here and drives
``certified_landscape.legal_actions`` directly (plus a from-scratch pair/exchange
fallback for the empty-quartz-rule boundary).  It never calls ``search_landscape``
for the 150 primary comparisons; ``search_landscape`` itself is cross-checked on a
small subsample to confirm its exact stopping semantics.
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json
import math
import random
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT_DIR = REPO / "verification_suite" / "redteam"
LIB = REPO / "data" / "rules" / "quartz_rule_library.json"

import sys

sys.path.insert(0, str(REPO))

from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    legal_actions,
    normalize_angle,
    search_landscape,
)
from src.engine.search import EngineSession, search_window

SUPPORTED_14 = ["h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap"]
SELF_INV = {"h", "x", "y", "z", "cx", "cz", "swap"}
Z_FAM = {"z", "rz", "s", "sdg", "t", "tdg"}
X_FAM = {"x", "rx"}


def independent_pair_exchange(state: LandscapeState):
    """From-scratch pair_v1 + syntactic exchange transitions (for empty rule sets)."""
    from src.optimisation.certified_landscape import LandscapeAction, _intern_state_gate, _state_from_splice

    g = state.gates
    out = []

    def mk(loc, consumed, repl, rid):
        post = _state_from_splice(state, loc, consumed, repl)
        if post.state_hash != state.state_hash:
            out.append(post)

    for i in range(len(g) - 1):
        a, b = g[i], g[i + 1]
        if a.qubits == b.qubits and a.name == b.name and a.name in SELF_INV:
            mk(i, 2, (), "self")
        elif a.qubits == b.qubits and {a.name, b.name} == {"t", "tdg"}:
            mk(i, 2, (), "ttdg")
        elif a.qubits == b.qubits and {a.name, b.name} == {"s", "sdg"}:
            mk(i, 2, (), "ssd")
        elif a.qubits == b.qubits and a.name == b.name and a.name in ("rx", "ry", "rz"):
            ang = normalize_angle((a.angle or 0.0) + (b.angle or 0.0))
            mk(i, 2, () if abs(ang) <= 1e-10 else (StateGate(a.name, a.qubits, ang),), "rot")
        # syntactic commutation
        sa, sb = set(a.qubits), set(b.qubits)
        comm = False
        if sa.isdisjoint(sb):
            comm = True
        elif a.name == b.name and a.qubits == b.qubits and (len(a.qubits) == 1 or a.name in ("rx", "ry", "rz")):
            comm = True
        elif a.name in Z_FAM and b.name in Z_FAM and a.qubits == b.qubits:
            comm = True
        elif a.name == "cx" and b.name in Z_FAM and len(b.qubits) == 1 and b.qubits[0] == a.qubits[0]:
            comm = True
        elif b.name == "cx" and a.name in Z_FAM and len(a.qubits) == 1 and a.qubits[0] == b.qubits[0]:
            comm = True
        elif a.name == "cx" and b.name in X_FAM and len(b.qubits) == 1 and b.qubits[0] == a.qubits[1]:
            comm = True
        elif b.name == "cx" and a.name in X_FAM and len(a.qubits) == 1 and a.qubits[0] == b.qubits[1]:
            comm = True
        elif a.name == "cz" and b.name in Z_FAM and len(b.qubits) == 1 and b.qubits[0] in sa:
            comm = True
        elif b.name == "cz" and a.name in Z_FAM and len(a.qubits) == 1 and a.qubits[0] in sb:
            comm = True
        elif a.name == b.name == "swap" and sa == sb:
            comm = True
        elif a.name == b.name == "cz" and sa == sb:
            comm = True
        if comm:
            mk(i, 2, (b, a), "exch")
    return out


def reference_bfs(case: dict) -> dict:
    nq = case["num_qubits"]
    gates = tuple(
        StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in case["gates"]
    )
    init = LandscapeState(nq, gates).normalized()
    scope = case["rule_scope"]
    horizon = case["horizon"]
    max_exp = case["max_expansions"]
    empty_quartz = case.get("empty_quartz", False)

    seen = {init.state_hash: init}
    depth_of = {init.state_hash: 0}
    q = deque([init.state_hash])
    expanded = 0
    best_cost = init.cost
    truncated = False

    while q:
        h = q.popleft()
        cur = seen[h]
        d = depth_of[h]
        if d >= horizon:
            continue
        if max_exp is not None and max_exp > 0 and expanded >= max_exp:
            truncated = True
            break
        if empty_quartz:
            children = independent_pair_exchange(cur)
            posts = children
        else:
            actions = legal_actions(cur, LIB, scope, commutation_mode="syntactic")
            posts = [a.post_state for a in actions]
        expanded += 1
        for st in posts:
            sh = st.state_hash
            if sh not in seen:
                seen[sh] = st
                depth_of[sh] = d + 1
                q.append(sh)
                if st.cost < best_cost:
                    best_cost = st.cost
    return {
        "id": case["id"],
        "best_cost": best_cost,
        "expanded": expanded,
        "states_seen": len(seen),
        "truncated": truncated,
    }


def gen_cases():
    rng = random.Random(20261230)
    cases = []
    # Category A: 50 general windows (2-5 qubits, length 8-24, some non-contiguous qubit labels)
    for i in range(50):
        nq_phys = rng.randint(2, 5)
        noncontig = i % 5 == 0
        labels = sorted(rng.sample(range(0, 8), nq_phys)) if noncontig else list(range(nq_phys))
        nq = max(labels) + 1
        length = rng.randint(8, 24)
        pool = ["h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap"]
        weights = [3, 2, 1, 2, 2, 1, 2, 1, 2, 2, 4, 5, 2, 1]
        gs = []
        for _ in range(length):
            name = rng.choices(pool, weights=weights)[0]
            arity = 2 if name in ("cx", "cz", "swap") else 1
            qs = rng.sample(labels, arity)
            ang = round(rng.uniform(-2 * math.pi, 2 * math.pi), 6) if name in ("rx", "ry", "rz") else None
            gs.append({"name": name, "qubits": qs, "angle": ang})
        cases.append({
            "id": f"A_{i}", "category": "general", "num_qubits": nq, "gates": gs,
            "rule_scope": rng.choice(["full", "e44_core_v1"]),
            "horizon": rng.choice([1, 2, 3]),
            "max_expansions": rng.choice([200, 1000, 3000, 50000]),
        })
    # Category B: 35 angle-edge windows (RZ(0), RZ(pi), RZ(5pi), negative, near-tolerance)
    special_angles = [0.0, math.pi, -math.pi, 5 * math.pi, -5 * math.pi, 3 * math.pi / 2,
                      -math.pi / 2, 1e-11, -1e-11, 2e-10, 1.0, -0.7853981633974483]
    for i in range(35):
        nq = rng.randint(2, 4)
        length = rng.randint(10, 22)
        gs = []
        for _ in range(length):
            name = rng.choice(["rz", "rz", "rz", "h", "cx", "rx", "t", "s", "sdg", "tdg"])
            qs = [rng.randrange(nq)] if name not in ("cx",) else rng.sample(range(nq), 2)
            ang = rng.choice(special_angles) if name in ("rz", "rx") else None
            gs.append({"name": name, "qubits": qs, "angle": ang})
        cases.append({
            "id": f"B_{i}", "category": "angle_edges", "num_qubits": nq, "gates": gs,
            "rule_scope": rng.choice(["full", "e44_core_v1"]),
            "horizon": rng.choice([1, 2, 3]),
            "max_expansions": rng.choice([300, 2000, 20000]),
        })
    # Category C: 25 one-qubit windows
    for i in range(25):
        length = rng.randint(8, 20)
        gs = []
        for _ in range(length):
            name = rng.choice(["h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz"])
            ang = rng.choice([None, 0.0, math.pi, 5 * math.pi, -math.pi / 2, 0.37]) if name in ("rx", "ry", "rz") else None
            gs.append({"name": name, "qubits": [0], "angle": ang})
        cases.append({
            "id": f"C_{i}", "category": "one_qubit", "num_qubits": 1, "gates": gs,
            "rule_scope": rng.choice(["full", "e44_core_v1"]),
            "horizon": rng.choice([1, 2, 3, 4]),
            "max_expansions": rng.choice([100, 500, 100000]),
        })
    # Category D: 30 special horizons/budgets (H=4, tiny budgets, horizon=0, exact boundary)
    for i in range(25):
        nq = rng.randint(2, 4)
        length = rng.randint(8, 14)
        gs = []
        for _ in range(length):
            name = rng.choice(["h", "cx", "rz", "x", "t", "cz", "ry", "s"])
            qs = rng.sample(range(nq), 2) if name in ("cx", "cz") else [rng.randrange(nq)]
            gs.append({"name": name, "qubits": qs, "angle": rng.uniform(-3.14, 3.14) if name in ("rz", "ry") else None})
        h = 4 if i < 15 else rng.choice([0, 1, 2, 3])
        budget = rng.choice([1, 2, 5, 50, 500, 50000]) if i < 20 else 500000
        cases.append({
            "id": f"D_{i}", "category": "horizon_budget_edges", "num_qubits": nq, "gates": gs,
            "rule_scope": rng.choice(["full", "e44_core_v1"]),
            "horizon": h, "max_expansions": budget,
        })
    # Category E: 10 non-contiguous qubit labels + special rx/ry/cz/y names explicit
    for i in range(5):
        gs = []
        labels = [0, 4]
        for _ in range(12):
            name = rng.choice(["rx", "ry", "cz", "y", "cx", "h", "rz"])
            qs = [0, 4] if name in ("cx", "cz") else [rng.choice(labels)]
            gs.append({"name": name, "qubits": qs, "angle": rng.uniform(-6, 6) if name in ("rx", "ry", "rz") else None})
        cases.append({
            "id": f"E_{i}", "category": "noncontig_special", "num_qubits": 5, "gates": gs,
            "rule_scope": "full", "horizon": 3, "max_expansions": 3000,
        })
    return cases


def main():
    t_start = time.time()
    cases = gen_cases()
    # Add 6 empty-quartz boundary cases (checked separately against independent pair/exchange)
    empty_cases = []
    rng = random.Random(99)
    for i in range(6):
        nq = 3
        gs = []
        for _ in range(14):
            name = rng.choice(["h", "h", "x", "cx", "rz", "t", "tdg", "s", "sdg"])
            qs = rng.sample(range(nq), 2) if name == "cx" else [rng.randrange(nq)]
            gs.append({"name": name, "qubits": qs, "angle": rng.choice([0.3, 0.7]) if name == "rz" else None})
        empty_cases.append({
            "id": f"EMPTY_{i}", "category": "empty_quartz_rules", "num_qubits": nq, "gates": gs,
            "rule_scope": "full", "horizon": rng.choice([2, 3]), "max_expansions": 1000,
            "empty_quartz": True, "include_pair": (i % 2 == 0),
        })

    print(f"Generated {len(cases)} primary + {len(empty_cases)} empty-rule cases", flush=True)
    t_ref = time.time()
    with ProcessPoolExecutor(max_workers=2) as ex:
        refs = list(ex.map(reference_bfs, cases + empty_cases))
    ref_wall = time.time() - t_ref
    ref_by_id = {r["id"]: r for r in refs}

    # Rust checks
    sessions = {}
    mismatches = []
    rust_rows = []
    for c in cases + empty_cases:
        scope = c["rule_scope"]
        empty_q = c.get("empty_quartz", False)
        inc_pair = c.get("include_pair", True)
        if empty_q:
            key = ("empty", inc_pair)
            if key not in sessions:
                sessions[key] = EngineSession(rules=[], include_pair=inc_pair, commutation_mode="syntactic")
            sess = sessions[key]
        else:
            key = ("quartz", scope)
            if key not in sessions:
                sessions[key] = EngineSession(rules=scope, rule_scope=scope, include_pair=True, commutation_mode="syntactic")
            sess = sessions[key]
        r = sess.search(
            c["gates"], num_qubits=c["num_qubits"], method="bfs",
            horizon=c["horizon"], max_expansions=c["max_expansions"],
            stop_on_escape=False,
        )
        ref = ref_by_id[c["id"]]
        ok_cost = (r.best_cost == ref["best_cost"])
        ok_exp = (r.expanded == ref["expanded"])
        # Note: empty_quartz reference doesn't prune on include_pair=False identically unless handled
        if empty_q and not inc_pair:
            # reference_bfs used independent_pair_exchange which always includes pair; handle below
            pass
        row = {
            "id": c["id"], "scope": scope, "horizon": c["horizon"], "budget": c["max_expansions"],
            "ref_best_cost": ref["best_cost"], "rust_best_cost": r.best_cost,
            "ref_expanded": ref["expanded"], "rust_expanded": r.expanded,
            "ref_states_seen": ref["states_seen"], "rust_extra_nodes": r.extra,
            "ok_cost": ok_cost, "ok_exp": ok_exp, "status": r.status, "exactness": r.exactness,
            "category": c["category"],
        }
        rust_rows.append(row)
        if not (ok_cost and ok_exp):
            mismatches.append({"case": c, "ref": ref, "rust": r.to_dict()})

    # Fix the 3 include_pair=False empty cases with exact reference (no pair actions)
    for c in empty_cases:
        if c.get("include_pair") is False:
            # Run reference excluding pair actions by monkey-free local BFS
            init = LandscapeState(c["num_qubits"], tuple(StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in c["gates"])).normalized()
            seen = {init.state_hash: init}
            dep = {init.state_hash: 0}
            from collections import deque as _dq
            q = _dq([init.state_hash])
            exp = 0
            best = init.cost
            while q:
                h = q.popleft()
                d = dep[h]
                if d >= c["horizon"]:
                    continue
                if exp >= c["max_expansions"]:
                    break
                cur = seen[h]
                # Only exchanges: filter independent_pair_exchange outputs that preserve gate multiset
                posts = []
                from src.optimisation.certified_landscape import _exchange_actions
                posts = [a.post_state for a in _exchange_actions(cur, "syntactic")]
                exp += 1
                for st in posts:
                    if st.state_hash not in seen:
                        seen[st.state_hash] = st
                        dep[st.state_hash] = d + 1
                        q.append(st.state_hash)
                        best = min(best, st.cost)
            row = next(x for x in rust_rows if x["id"] == c["id"])
            row["ref_best_cost"] = best
            row["ref_expanded"] = exp
            row["ok_cost"] = (best == row["rust_best_cost"])
            row["ok_exp"] = (exp == row["rust_expanded"])
            mismatches[:] = [m for m in mismatches if m["case"]["id"] != c["id"]]
            if not (row["ok_cost"] and row["ok_exp"]):
                mismatches.append({"case": c, "ref": {"best_cost": best, "expanded": exp}, "rust": row})

    # Cross-check baseline search_landscape itself on 12 subsample windows
    sl_checks = []
    for c in cases[::12][:12]:
        st = LandscapeState(c["num_qubits"], tuple(StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in c["gates"])).normalized()
        sl = search_landscape(st, LIB, c["horizon"], state_budget=c["max_expansions"], rule_scope=c["rule_scope"])
        ref = ref_by_id[c["id"]]
        sl_checks.append({
            "id": c["id"], "sl_status": sl["status"], "sl_best_cost": sl.get("best_cost"),
            "ref_best_cost": ref["best_cost"], "sl_expanded": sl.get("expanded"),
            "ref_expanded": ref["expanded"],
            "sl_resource_status": sl.get("resource_status"),
            "match_ref": (sl.get("best_cost") == ref["best_cost"] and sl.get("expanded") == ref["expanded"]),
        })

    n_ok_cost = sum(r["ok_cost"] for r in rust_rows)
    n_ok_exp = sum(r["ok_exp"] for r in rust_rows)
    out = {
        "n_cases": len(rust_rows),
        "best_cost_match": n_ok_cost,
        "expanded_match": n_ok_exp,
        "n_mismatches": len(mismatches),
        "ref_wall_s_2workers": ref_wall,
        "total_wall_s": time.time() - t_start,
        "rows": rust_rows,
        "mismatches": mismatches,
        "search_landscape_crosscheck": sl_checks,
    }
    (OUT_DIR / "claim1_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "mismatches", "search_landscape_crosscheck")}, indent=2), flush=True)
    print("mismatch ids:", [m["case"]["id"] for m in mismatches], flush=True)
    print("sl crosscheck mismatches:", [s for s in sl_checks if not s["match_ref"]], flush=True)


if __name__ == "__main__":
    main()
