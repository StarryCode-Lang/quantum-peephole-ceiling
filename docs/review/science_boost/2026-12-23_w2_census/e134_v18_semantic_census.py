"""NB-1 / E134 (round 32, W2): census of the semantic move-set effect on the
v18 in-sample panel (E107 window set).

Stage 1 count: for each of the 17,893 unique frozen E107 windows, find the
adjacent pairs the engine refuses but the matrix oracle accepts (exact or up
to global phase, deviation D1) and which change the state hash.  Windows with
at least one such pair form the affected population.

Stage 2 census: for every affected window and both horizons (2, 3),
 - semantic measurement: independent BFS (semantic_move_probe.bfs, oracle
   exchange set), state_budget 20000;
 - syntactic baseline: frozen E107 row (same engine, same budget); validated
   on a control subset with the baseline BFS arm (semantic=False).
Reports exact counts of depth_sem < depth_syn / best_sem < best_syn and the
reverse direction, per circuit and per width, cluster bootstrap 2000 by
circuit (seed 20261223).
"""
from __future__ import annotations

import csv
import json
import random
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts", ROOT / ".workbuddy/state/r31",
           ROOT / "docs/review/science_boost/2026-12-15_w6_redteam"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import controller_probe_depth as P  # noqa: E402
import e107_effect_size_law as e107  # noqa: E402
import semantic_move_probe as probe  # noqa: E402
from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402

probe.RULE_LIBRARY = RULE_LIBRARY
STATE_BUDGET = 20000
HORIZONS = (2, 3)
WORKERS = 4
SEED = 20261223
BOOT = 2000
CSV = ROOT / "data/v18/e107_effect_size_law/window_effect.csv"

_W: dict = {}


def _init(states):
    _W["states"] = states


def _affected_one(item):
    """Return root-level semantic-only exchange count and exact-only count."""
    cell, width, start = item
    st = window_state(_W["states"][cell], start, width)
    gates = st.gates
    n_phase = 0
    n_exact = 0
    for i in range(len(gates) - 1):
        a, b = gates[i], gates[i + 1]
        if P._ORIGINAL_COMMUTES(a, b) is not None:
            continue
        from semantic_oracle import gate_key, semantic_commutes
        exact, phase, _d, _p = semantic_commutes(gate_key(a), gate_key(b))
        if not (exact or phase):
            continue
        swapped = gates[:i] + (b, a) + gates[i + 2:]
        from src.optimisation.certified_landscape import LandscapeState
        post = LandscapeState(st.num_qubits, swapped)
        if post.state_hash == st.state_hash:
            continue
        n_phase += 1
        if exact:
            n_exact += 1
    return {"cell": cell, "width": width, "start": start,
            "n_edges_phase": n_phase, "n_edges_exact": n_exact}


def _measure_one(item):
    cell, width, start = item
    st = window_state(_W["states"][cell], start, width)
    out = []
    for h in HORIZONS:
        r = probe.bfs(st, h, semantic=True, state_budget=STATE_BUDGET, deadline=None)
        out.append({"cell": cell, "width": width, "start": start, "horizon": h,
                    "sem_status": r["status"], "sem_best": int(r["best_cost"]),
                    "sem_baseline": int(r["baseline_cost"]),
                    "sem_saving": int(r["baseline_cost"]) - int(r["best_cost"]),
                    "sem_depth": "" if r["escape_depth"] is None else int(r["escape_depth"]),
                    "sem_expanded": int(r["expanded"])})
    return out


def _control_one(item):
    cell, width, start = item
    st = window_state(_W["states"][cell], start, width)
    out = []
    for h in HORIZONS:
        r = probe.bfs(st, h, semantic=False, state_budget=STATE_BUDGET, deadline=None)
        out.append({"cell": cell, "width": width, "start": start, "horizon": h,
                    "base_status": r["status"], "base_best": int(r["best_cost"]),
                    "base_baseline": int(r["baseline_cost"]),
                    "base_saving": int(r["baseline_cost"]) - int(r["best_cost"]),
                    "base_depth": "" if r["escape_depth"] is None else int(r["escape_depth"])})
    return out


def main() -> int:
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"
    frozen = {}
    for r in csv.DictReader(CSV.open(encoding="utf-8")):
        key = (f"{r['panel']}::{r['circuit']}", int(r["window_width"]),
               int(r["window_start"]), int(r["horizon"]))
        frozen[key] = r
    windows = sorted({(k[0], k[1], k[2]) for k in frozen})
    print(f"[nb1] unique windows {len(windows)}", flush=True)
    states, _ = e107.load_panel()

    if stage in ("count", "all"):
        t0 = time.perf_counter()
        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                                 initargs=(states,)) as pool:
            aff = list(pool.map(_affected_one, windows, chunksize=32))
        affected = [a for a in aff if a["n_edges_phase"] > 0]
        exact_only = [a for a in aff if a["n_edges_exact"] > 0]
        with (HERE / "affected_windows_phase.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["cell", "width", "start",
                                               "n_edges_phase", "n_edges_exact"],
                               lineterminator="\n")
            w.writeheader()
            for a in affected:
                w.writerow(a)
        summary = {"windows": len(windows), "affected_phase": len(affected),
                   "affected_exact_only": len(exact_only),
                   "edges_phase_total": sum(a["n_edges_phase"] for a in aff),
                   "edges_exact_total": sum(a["n_edges_exact"] for a in aff),
                   "affected_circuits": len({a["cell"] for a in affected}),
                   "count_seconds": round(time.perf_counter() - t0, 1)}
        (HERE / "count_summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        print("[count]", json.dumps(summary), flush=True)
        if stage == "count":
            return 0

    affected = [{"cell": r["cell"], "width": int(r["width"]), "start": int(r["start"])}
                for r in csv.DictReader((HERE / "affected_windows_phase.csv").open(encoding="utf-8"))]

    if stage in ("measure", "all"):
        t0 = time.perf_counter()
        jobs = [(a["cell"], a["width"], a["start"]) for a in affected]
        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                                 initargs=(states,)) as pool:
            parts = list(pool.map(_measure_one, jobs, chunksize=8))
        rows = [r for part in parts for r in part]
        rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
        fields = ["cell", "width", "start", "horizon", "sem_status", "sem_best",
                  "sem_baseline", "sem_saving", "sem_depth", "sem_expanded"]
        with (HERE / "census_semantic.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({k: r[k] for k in fields})
        # control: first 2 affected windows of each (circuit) sorted -> 2 per circuit
        by_c = defaultdict(list)
        for a in affected:
            by_c[a["cell"]].append((a["cell"], a["width"], a["start"]))
        ctrl = []
        for c in sorted(by_c):
            ctrl.extend(sorted(by_c[c])[:2])
        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                                 initargs=(states,)) as pool:
            cparts = list(pool.map(_control_one, ctrl, chunksize=4))
        crows = [r for part in cparts for r in part]
        mism = 0
        for r in crows:
            f = frozen[(r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))]
            ok = (str(f["actual_status"]) == r["base_status"]
                  and str(f["best_cost"]) == str(r["base_best"])
                  and str(f["baseline_cost"]) == str(r["base_baseline"]))
            r["matches_frozen"] = int(ok)
            mism += 0 if ok else 1
        with (HERE / "control_v18.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(crows[0].keys()), lineterminator="\n")
            w.writeheader()
            w.writerows(crows)
        (HERE / "control_summary.json").write_text(
            json.dumps({"control_windows": len(ctrl), "control_rows": len(crows),
                        "mismatches": mism, "valid": mism == 0}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8", newline="\n")
        print(f"[measure] {len(rows)} rows in {time.perf_counter() - t0:.1f}s; "
              f"control mismatches {mism}", flush=True)

    if stage in ("report", "all"):
        rows = []
        for r in csv.DictReader((HERE / "census_semantic.csv").open(encoding="utf-8")):
            key = (r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))
            f = frozen[key]
            sem_best, sem_base = int(r["sem_best"]), int(r["sem_baseline"])
            syn_best, syn_base = int(f["best_cost"]), int(f["baseline_cost"]) if f["baseline_cost"] != "" else None
            sem_depth = None if r["sem_depth"] == "" else int(r["sem_depth"])
            syn_depth = None if f["escape_depth"] == "" else int(f["escape_depth"])
            rows.append({
                "cell": r["cell"], "family": r["cell"].split("::")[0],
                "width": int(r["width"]), "start": int(r["start"]),
                "horizon": int(r["horizon"]),
                "syn_status": f["actual_status"], "sem_status": r["sem_status"],
                "syn_exact": int(str(f["actual_status"]).startswith("EXACT")),
                "sem_exact": int(str(r["sem_status"]).startswith("EXACT")),
                "syn_best": None if f["best_cost"] == "" else int(f["best_cost"]),
                "sem_best": sem_best,
                "syn_saving": int(f["measured_saving"]) if f["measured_saving"] != "" else None,
                "sem_saving": int(r["sem_saving"]),
                "syn_depth": syn_depth, "sem_depth": sem_depth,
                "best_lower_sem": int(sem_best < (syn_best if syn_best is not None else sem_best)),
                "best_higher_sem": int(syn_best is not None and sem_best > syn_best),
                "depth_changed": int(sem_depth != syn_depth),
                "depth_lower_sem": int(sem_depth is not None and (syn_depth is None or sem_depth < syn_depth)),
            })
        both_exact = [r for r in rows if r["syn_exact"] and r["sem_exact"]]
        depth_lower = [r for r in both_exact if r["depth_lower_sem"]]
        best_lower = [r for r in both_exact if r["best_lower_sem"]]
        reverse_best = [r for r in rows if r["best_higher_sem"]]
        windows = sorted({(r["cell"], r["width"], r["start"]) for r in rows})
        cells = sorted({r["cell"] for r in rows})
        # cluster bootstrap by circuit for best_lower rate among both-exact rows
        rng = random.Random(SEED)
        by_cell = defaultdict(list)
        for r in both_exact:
            by_cell[r["cell"]].append(r["best_lower_sem"])
        boot = []
        for _ in range(BOOT):
            picked = [rng.choice(cells) for _ in cells]
            num = sum(sum(by_cell.get(c, [])) for c in picked)
            den = sum(len(by_cell.get(c, [])) for c in picked)
            boot.append(num / den if den else 0.0)
        boot.sort()
        summary = {
            "affected_windows": len(windows), "rows": len(rows), "circuits": len(cells),
            "both_exact_rows": len(both_exact),
            "syn_nonexact_rows": sum(1 - r["syn_exact"] for r in rows),
            "sem_nonexact_rows": sum(1 - r["sem_exact"] for r in rows),
            "depth_lower_sem_rows": len(depth_lower),
            "depth_changed_rows": sum(r["depth_changed"] for r in rows),
            "best_lower_sem_rows": len(best_lower),
            "best_higher_sem_rows": len(reverse_best),
            "best_lower_rate": round(len(best_lower) / len(both_exact), 6) if both_exact else None,
            "best_lower_rate_ci95": [round(boot[int(0.025 * (BOOT - 1))], 6),
                                     round(boot[int(0.975 * (BOOT - 1))], 6)],
            "best_lower_rows": len(best_lower),
            "saving_gain_total": sum(
                (int(r["syn_best"]) - int(r["sem_best"])) for r in both_exact
                if r["syn_best"] is not None and int(r["sem_best"]) < int(r["syn_best"])),
            "saving_gain_rows_n2": sum(
                1 for r in both_exact if r["syn_best"] is not None
                and int(r["syn_best"]) - int(r["sem_best"]) == 2),
            "saving_gain_rows_n1": sum(
                1 for r in both_exact if r["syn_best"] is not None
                and int(r["syn_best"]) - int(r["sem_best"]) == 1),
            "by_width": {str(w): {
                "rows": sum(1 for r in both_exact if r["width"] == w),
                "best_lower_sem": sum(r["best_lower_sem"] for r in both_exact if r["width"] == w),
                "depth_lower_sem": sum(r["depth_lower_sem"] for r in both_exact if r["width"] == w),
            } for w in sorted({r["width"] for r in rows})},
            "by_circuit": {c: {
                "rows": sum(1 for r in both_exact if r["cell"] == c),
                "best_lower_sem": sum(r["best_lower_sem"] for r in both_exact if r["cell"] == c),
                "depth_lower_sem": sum(r["depth_lower_sem"] for r in both_exact if r["cell"] == c),
            } for c in cells},
            "examples_best_lower": [
                {k: r[k] for k in ("cell", "width", "start", "horizon", "syn_best",
                                   "sem_best", "syn_depth", "sem_depth")}
                for r in best_lower[:12]],
            "note": "affected population = root-level oracle-only adjacent exchange (exact or up to phase); dynamic affected windows beyond root are not covered; frozen syntactic arm same engine/budget",
        }
        fields = list(rows[0].keys())
        with (HERE / "census_rows.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({k: ("" if v is None else v) for k, v in r.items()})
        (HERE / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps({k: v for k, v in summary.items()
                          if k not in ("by_circuit", "examples_best_lower")},
                         indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
