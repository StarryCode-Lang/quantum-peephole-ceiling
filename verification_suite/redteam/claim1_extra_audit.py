"""Claim 1 extra coverage:
1) 200 official pre-overhaul windows, H=3, budget=20000, e44_core_v1 & full, compared
   against our independent legal_actions BFS (not search_landscape).
2) 160 additional fresh unseen windows (total fresh across claim1 scripts = 300+),
   including unbounded H=4 on tractable instances, deep horizons, qubit relabeling.
3) Explicit API semantics probe: max_expansions=0 (Rust unlimited vs Python state_budget=0).
"""
import os

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ[_v] = "1"

import json
import math
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "verification_suite" / "redteam"))

from claim1_bfs_audit import reference_bfs
from src.engine.search import EngineSession
from src.optimisation.certified_landscape import LandscapeState, StateGate, search_landscape

OUT_DIR = REPO / "verification_suite" / "redteam"
LIB = REPO / "data" / "rules" / "quartz_rule_library.json"


def main():
    t0 = time.time()
    bw = json.loads((REPO / "baselines/pre_overhaul/baseline_windows.json").read_text(encoding="utf-8"))["windows"]
    cases = []
    for i, w in enumerate(bw):
        for scope in ("e44_core_v1", "full"):
            cases.append({
                "id": f"OFF_{i}_{scope}", "category": "official_200", "num_qubits": w["num_qubits"],
                "gates": w["gates"], "rule_scope": scope, "horizon": 3,
                "max_expansions": 20000, "win_index": i,
            })

    rng = random.Random(20261231)  # fresh seed, disjoint from claim1_bfs_audit (20261230)
    for i in range(160):
        cat = i % 4
        if cat == 0:
            nq = rng.randint(2, 4)
            length = rng.randint(8, 16)
            labels = list(range(nq))
            budget = 100000  # effectively unbounded on these sizes; verified by truncated flag
        elif cat == 1:
            nq = 4
            length = rng.randint(14, 24)
            labels = [0, 2, 3, 5]
            budget = rng.choice([5000, 20000])
        elif cat == 2:
            nq = rng.randint(3, 5)
            length = rng.randint(12, 22)
            labels = list(range(nq))
            budget = 20000
        else:
            nq = rng.choice([1, 2])
            length = rng.randint(8, 18)
            labels = list(range(nq))
            budget = 100000
        gs = []
        for _ in range(length):
            name = rng.choice(["h", "x", "y", "z", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "cx", "cz", "swap"])
            if name in ("cx", "cz", "swap"):
                if len(labels) < 2:
                    name = "h"
                    qs = [labels[0]]
                else:
                    qs = rng.sample(labels, 2)
            else:
                qs = [rng.choice(labels)]
            ang = None
            if name in ("rx", "ry", "rz"):
                ang = rng.choice([0.0, math.pi, 5 * math.pi, -math.pi / 2, math.pi / 4, rng.uniform(-8, 8)])
            gs.append({"name": name, "qubits": qs, "angle": ang})
        cases.append({
            "id": f"FR_{i}", "category": f"fresh_extra_{cat}", "num_qubits": max(labels) + 1,
            "gates": gs, "rule_scope": rng.choice(["full", "e44_core_v1"]),
            "horizon": rng.choice([2, 3, 4]) if cat != 2 else 3, "max_expansions": budget,
        })

    print(f"Running {len(cases)} reference BFS cases...", flush=True)
    with ProcessPoolExecutor(max_workers=2) as ex:
        refs = list(ex.map(reference_bfs, cases))
    ref_map = {r["id"]: r for r in refs}

    sessions = {}
    rows = []
    mismatches = []
    for c in cases:
        scope = c["rule_scope"]
        if scope not in sessions:
            sessions[scope] = EngineSession(rule_scope=scope, rule_scope_unused=None) if False else EngineSession(rules=scope)
        r = sessions[scope].search(
            c["gates"], num_qubits=c["num_qubits"], method="bfs",
            horizon=c["horizon"], max_expansions=c["max_expansions"], stop_on_escape=False,
        )
        ref = ref_map[c["id"]]
        ok_c = r.best_cost == ref["best_cost"]
        ok_e = r.expanded == ref["expanded"]
        rows.append({
            "id": c["id"], "category": c["category"], "scope": scope, "H": c["horizon"],
            "budget": c["max_expansions"], "ref_best_cost": ref["best_cost"], "rust_best_cost": r.best_cost,
            "ref_expanded": ref["expanded"], "rust_expanded": r.expanded,
            "ref_truncated": ref["truncated"], "rust_exactness": r.exactness,
            "ok_cost": ok_c, "ok_exp": ok_e,
        })
        if not (ok_c and ok_e):
            mismatches.append({"case": c, "ref": ref, "rust": r.to_dict(include_gates=False)})

    # Summarize official 200 subsets
    def summarize(cat_prefix):
        sub = [r for r in rows if r["category"].startswith(cat_prefix)]
        return {
            "n": len(sub), "cost_match": sum(r["ok_cost"] for r in sub),
            "exp_match": sum(r["ok_exp"] for r in sub),
            "budget_truncated_rust": sum(r["rust_exactness"] == "TRUNCATED" for r in sub),
            "sum_expanded": sum(r["rust_expanded"] for r in sub),
        }

    summary = {
        "official_200_e44": summarize("official_200") if False else None,
        "official_e44_core_v1": {
            "n": sum(1 for r in rows if r["category"] == "official_200" and r["scope"] == "e44_core_v1"),
            "cost_match": sum(r["ok_cost"] for r in rows if r["category"] == "official_200" and r["scope"] == "e44_core_v1"),
            "exp_match": sum(r["ok_exp"] for r in rows if r["category"] == "official_200" and r["scope"] == "e44_core_v1"),
            "total_expanded": sum(r["rust_expanded"] for r in rows if r["category"] == "official_200" and r["scope"] == "e44_core_v1"),
            "truncated_count": sum(r["rust_exactness"] == "TRUNCATED" for r in rows if r["category"] == "official_200" and r["scope"] == "e44_core_v1"),
        },
        "official_full": {
            "n": sum(1 for r in rows if r["category"] == "official_200" and r["scope"] == "full"),
            "cost_match": sum(r["ok_cost"] for r in rows if r["category"] == "official_200" and r["scope"] == "full"),
            "exp_match": sum(r["ok_exp"] for r in rows if r["category"] == "official_200" and r["scope"] == "full"),
            "total_expanded": sum(r["rust_expanded"] for r in rows if r["category"] == "official_200" and r["scope"] == "full"),
            "truncated_count": sum(r["rust_exactness"] == "TRUNCATED" for r in rows if r["category"] == "official_200" and r["scope"] == "full"),
        },
        "fresh_extra_160": {
            "n": sum(1 for r in rows if r["category"].startswith("fresh_extra")),
            "cost_match": sum(r["ok_cost"] for r in rows if r["category"].startswith("fresh_extra")),
            "exp_match": sum(r["ok_exp"] for r in rows if r["category"].startswith("fresh_extra")),
        },
        "fresh_extra_unbounded": {
            "n": sum(1 for r in rows if r["budget"] == 100000),
            "cost_match": sum(r["ok_cost"] for r in rows if r["budget"] == 100000 and r["ref_truncated"] is False and r["ok_cost"] is not None),
            "truly_unbounded_count": sum(1 for r in rows if r["budget"] == 100000 and not r["ref_truncated"]),
            "truly_unbounded_both_match": sum(1 for r in rows if r["budget"] == 100000 and not r["ref_truncated"] and r["ok_cost"] and r["ok_exp"]),
        },
        "n_mismatches": len(mismatches),
        "mismatches": mismatches,
        "wall_s": time.time() - t0,
    }
    summary.pop("official_200_e44", None)

    # max_expansions=0 semantics probe
    probe_g = [{"name": "h", "qubits": [0], "angle": None}, {"name": "x", "qubits": [1], "angle": None},
               {"name": "h", "qubits": [0], "angle": None}, {"name": "cx", "qubits": [0, 1], "angle": None}] * 3
    st = LandscapeState(2, tuple(StateGate(g["name"], tuple(g["qubits"]), g.get("angle")) for g in probe_g)).normalized()
    sl0 = search_landscape(st, LIB, horizon=3, state_budget=0, rule_scope="e44_core_v1")
    rust0 = EngineSession(rule_scope="e44_core_v1").search(probe_g, num_qubits=2, method="bfs", horizon=3, max_expansions=0)
    zero_budget_probe = {
        "python_search_landscape_state_budget_0": {"expanded": sl0["expanded"], "best_cost": sl0["best_cost"], "resource_status": sl0["resource_status"]},
        "rust_max_expansions_0": {"expanded": rust0.expanded, "best_cost": rust0.best_cost, "exactness": rust0.exactness},
        "interpretation": "Rust ClockBudget treats max_exp==0 as unlimited (if self.max_exp > 0); Python state_budget==0 stops after 0 expansions. Convention difference, not a math error for budget>0.",
    }

    out = {"summary": summary, "zero_budget_probe": zero_budget_probe, "rows": rows}
    (OUT_DIR / "claim1_extra_results.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"summary": summary, "zero_budget_probe": zero_budget_probe}, indent=2), flush=True)


if __name__ == "__main__":
    main()
