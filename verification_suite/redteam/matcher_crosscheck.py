"""Cross-check our independent Python matcher against Rust 1-step BFS ground truth."""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_v] = "1"

import json, random, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "verification_suite" / "redteam"))

from claim3_rules_audit import independent_rule_matches
from src.engine.rules import load_discovered_rules
from src.engine.search import EngineSession

bw = json.loads((REPO / "baselines/pre_overhaul/baseline_windows.json").read_text(encoding="utf-8"))["windows"]
dw = json.loads((REPO / "verification_suite/results/deterministic_windows_200.json").read_text(encoding="utf-8"))
real = [(w["num_qubits"], [{"name": g["name"], "qubits": list(g["qubits"]), "angle": g.get("angle")} for g in w["gates"]]) for w in bw + dw if w["gates"]]

loaded = load_discovered_rules(REPO / "data/discovered_rules/verified_rules.json")
red_idx = [i for i, r in enumerate(loaded) if len(r.lhs) > len(r.rhs)]

rng = random.Random(4242)
pos_cases, neg_cases = [], []
for i in red_idx:
    if len(pos_cases) >= 60:
        break
    for wi in range(0, 400):
        nq, gs = real[wi]
        m = independent_rule_matches(loaded[i], gs, nq)
        if m:
            pos_cases.append((i, wi))
            break
for i in red_idx[:300]:
    for wi in range(0, 120, 3):
        if len(neg_cases) >= 60:
            break
        nq, gs = real[wi]
        m = independent_rule_matches(loaded[i], gs, nq)
        if not m and (i, wi) not in [(x[0], x[1]) for x in pos_cases]:
            neg_cases.append((i, wi))
            break

false_pos = 0  # our matcher said match but engine 1-step did not reduce cost
for i, wi in pos_cases:
    nq, gs = real[wi]
    sess = EngineSession(rules=[loaded[i]], include_pair=False, commutation_mode="none")
    res = sess.search(gs, num_qubits=nq, method="bfs", horizon=1, max_expansions=5000)
    sess.close()
    if not (res.best_cost < res.initial_cost and res.best_cost < len(gs) + 0 and res.initial_cost == len(gs)):
        false_pos += 1

false_neg = 0  # our matcher said NO match, but engine found an improvement at depth 1
for i, wi in neg_cases:
    nq, gs = real[wi]
    sess = EngineSession(rules=[loaded[i]], include_pair=False, commutation_mode="none")
    res = sess.search(gs, num_qubits=nq, method="bfs", horizon=1, max_expansions=5000)
    sess.close()
    if res.best_cost < res.initial_cost:
        false_neg += 1

out = {
    "positive_predictions_checked": len(pos_cases),
    "false_positives": false_pos,
    "negative_predictions_checked": len(neg_cases),
    "false_negatives": false_neg,
}
Path("verification_suite/redteam/matcher_crosscheck_results.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
