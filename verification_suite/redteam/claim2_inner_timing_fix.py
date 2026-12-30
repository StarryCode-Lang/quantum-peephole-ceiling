import os
for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[v] = "1"
import json, sys, random, math
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from src.engine.search import EngineSession

rng = random.Random(777777)
windows = []
for i in range(30):
    nq = rng.randint(3, 5)
    gs = []
    for _ in range(20):
        name = rng.choice(["h", "x", "rz", "rx", "ry", "cx", "cx", "cz", "s", "t", "tdg"])
        qs = rng.sample(range(nq), 2) if name in ("cx", "cz") else [rng.randrange(nq)]
        ang = rng.uniform(-math.pi, math.pi) if name in ("rz", "rx", "ry") else None
        gs.append({"name": name, "qubits": qs, "angle": ang})
    windows.append((nq, gs))

out = {}
for scope in ("full", "e44_core_v1"):
    sess = EngineSession(rules=scope)
    out[scope] = {}
    for cname, H, B in [("h3_b20000", 3, 20000), ("h6_b1000", 6, 1000), ("h20_b120", 20, 120)]:
        for nq, gs in windows[:5]:
            sess.search(gs, num_qubits=nq, method="bfs", horizon=H, max_expansions=B, stop_on_escape=False)
        best_inners, min_outers, exps = [], [], []
        for nq, gs in windows:
            inners, outers = [], []
            for _ in range(20):
                r = sess.search(gs, num_qubits=nq, method="bfs", horizon=H, max_expansions=B, stop_on_escape=False)
                inners.append(r.wall_time_s)
                outers.append(r.end_to_end_wall_s)
            best_inners.append(min(inners))
            min_outers.append(min(outers))
            exps.append(r.expanded)
        out[scope][cname] = {
            "rust_inner_minwall_states_per_s": sum(exps) / sum(best_inners),
            "rust_outer_end_to_end_prop_minwall_states_per_s": sum(exps) / sum(min_outers),
            "sum_inner_minwall_s": sum(best_inners),
            "sum_outer_minwall_s": sum(min_outers),
        }
    sess.close()

Path("verification_suite/redteam/claim2_inner_timing_results.json").write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))
