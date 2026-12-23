"""E132 (round 32, W2 main): semantic commutation and the E117 out-of-sample
effect-size law.

Phases (each must be run as its own process; the measurement phase refuses to
run unless the prediction hash matches the lock written by --phase predict):

    --phase predict    semantic closure predictions on the pre-registered sample
    --phase measure    semantic ground-truth horizon search (independent BFS)
    --phase control    baseline arm reproduction check + cross-implementation check
    --phase report     panel-weighted rates, CIs, per-slice tables
    --phase all        predict -> measure -> control -> report (keeping phase order)

Only this directory is written.  Outputs are deterministic: wall-clock numbers
go to stdout / run.log only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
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

import src.optimisation.certified_landscape as CL  # noqa: E402
import controller_probe_depth as P  # noqa: E402
import e107_effect_size_law as e107  # noqa: E402
import semantic_move_probe as probe  # noqa: E402
from semantic_oracle import OracleRefusal, gate_key, semantic_commutes  # noqa: E402

from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402
from e117_oos_effect_prediction import build_states  # noqa: E402

probe.RULE_LIBRARY = RULE_LIBRARY

HORIZONS = (2, 3)
STATE_BUDGET = 20000
WORKERS = 4
FAMILY_ORDER = ("cnot_dihedral", "iqp", "theorem7")
WIDTH_ORDER = (4, 6, 8, 16)
ALLOC = {
    "cnot_dihedral": {4: 120, 6: 120, 8: 120, 16: 120},
    "iqp": {4: 80, 6: 80, 8: 80, 16: 80},
    "theorem7": {4: 40, 6: 40, 8: 40, 16: 40},
}
SEED = 20261223
BOOT_REPS = 2000

MEAS = ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv"
PREDS = ROOT / "data/v19/e117_oos_effect_prediction/predictions.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(name: str, payload) -> Path:
    path = HERE / name
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def write_csv(name: str, rows: list[dict], fieldnames=None) -> Path:
    path = HERE / name
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
    return path


# ------------------------------------------------------------------ sampling
def sample_windows() -> list[dict]:
    rows = list(csv.DictReader(MEAS.open(encoding="utf-8")))
    uniq = {}
    for r in rows:
        key = (r["cell"], int(r["width"]), int(r["start"]))
        uniq.setdefault(key, {"cell": r["cell"], "family": r["family"],
                              "width": int(r["width"]), "start": int(r["start"])})
    strata: dict[tuple, list] = defaultdict(list)
    for key in sorted(uniq):
        rec = uniq[key]
        strata[(rec["family"], rec["width"])].append(rec)
    rng = random.Random(SEED)
    chosen: list[dict] = []
    for fam in FAMILY_ORDER:
        for width in WIDTH_ORDER:
            members = sorted(strata[(fam, width)],
                             key=lambda d: (d["cell"], d["width"], d["start"]))
            n = ALLOC[fam][width]
            if n > len(members):
                raise SystemExit(f"allocation exceeds stratum size: {fam} w{width}")
            picked = rng.sample(members, n)
            for rec in picked:
                chosen.append({**rec, "stratum_population": len(members)})
    return chosen


def load_sample() -> list[dict]:
    return [{"cell": r["cell"], "family": r["family"], "width": int(r["width"]),
             "start": int(r["start"]), "stratum_population": int(r["stratum_population"])}
            for r in csv.DictReader((HERE / "sample_windows.csv").open(encoding="utf-8"))]


# ------------------------------------------------------------------- workers
_W: dict = {}


def _oracle_phase_commutes(left, right):
    """Oracle classification accepting equality up to global phase.

    The pre-registered ground-truth BFS (semantic_move_probe.semantic_only_exchanges)
    admits both exact and up-to-global-phase commutation; this wrapper gives the
    predictor the identical move set (deviation D1).
    """
    base = P._ORIGINAL_COMMUTES(left, right)
    if base is not None:
        return base
    try:
        exact, phase, _diff, _defect = semantic_commutes(gate_key(left), gate_key(right))
    except OracleRefusal:
        return None
    if exact or phase:
        return ("exchange.disjoint", "semantic_matrix_oracle_phase")
    return None


def _init(states, mode="phase"):
    _W["states"] = states
    _W["mode"] = mode


def _predict_one(job):
    cell, fam, width, start = job
    st = window_state(_W["states"][cell], start, width)
    CL._commutes = (_oracle_phase_commutes if _W.get("mode", "phase") == "phase"
                    else P._semantic_commutes_rule)
    try:
        p2, _ = e107.closure(st, 2)
        p3, _ = e107.closure(st, 3)
    finally:
        CL._commutes = P._ORIGINAL_COMMUTES
    return {"cell": cell, "family": fam, "width": width, "start": start,
            "pred_h2": int(p2), "pred_h3": int(p3)}


def _measure_one(job):
    cell, fam, width, start = job
    st = window_state(_W["states"][cell], start, width)
    out = []
    for h in HORIZONS:
        r = probe.bfs(st, h, semantic=True, state_budget=STATE_BUDGET, deadline=None)
        out.append({
            "cell": cell, "family": fam, "width": width, "start": start,
            "horizon": h,
            "sem_status": r["status"],
            "sem_baseline_cost": int(r["baseline_cost"]),
            "sem_best_cost": int(r["best_cost"]),
            "sem_measured_saving": int(r["baseline_cost"]) - int(r["best_cost"]),
            "sem_escape_depth": "" if r["escape_depth"] is None else int(r["escape_depth"]),
            "sem_expanded": int(r["expanded"]),
            "sem_states": int(r["states"]),
        })
    return out


def _semantic_edges_one(job):
    cell, fam, width, start = job
    st = window_state(_W["states"][cell], start, width)
    return probe.root_semantic_edges(st)


def _control_one(job):
    cell, fam, width, start = job
    st = window_state(_W["states"][cell], start, width)
    out = []
    for h in HORIZONS:
        r = probe.bfs(st, h, semantic=False, state_budget=STATE_BUDGET, deadline=None)
        out.append({"cell": cell, "width": width, "start": start, "horizon": h,
                    "base_status": r["status"], "base_baseline_cost": int(r["baseline_cost"]),
                    "base_best_cost": int(r["best_cost"]),
                    "base_measured_saving": int(r["baseline_cost"]) - int(r["best_cost"]),
                    "base_escape_depth": "" if r["escape_depth"] is None else int(r["escape_depth"])})
    return out


def _crosscheck_one(job):
    cell, fam, width, start = job
    st = window_state(_W["states"][cell], start, width)
    out = []
    for h in HORIZONS:
        r = probe.bfs(st, h, semantic=True, state_budget=STATE_BUDGET, deadline=None)
        CL._commutes = _oracle_phase_commutes
        try:
            eng = CL.search_landscape_horizons_compact(
                st, RULE_LIBRARY, (h,), state_budget=STATE_BUDGET,
                rule_scope="e44_core_v1", time_budget_seconds=30.0)[str(h)]
        finally:
            CL._commutes = P._ORIGINAL_COMMUTES
        out.append({"cell": cell, "width": width, "start": start, "horizon": h,
                    "bfs_status": r["status"], "bfs_best": int(r["best_cost"]),
                    "eng_status": str(eng.get("status")),
                    "eng_best": None if eng.get("best_cost") is None else int(eng["best_cost"]),
                    "eng_resource": str(eng.get("resource_status")),
                    "agree_best": int(eng.get("best_cost") is not None
                                      and int(eng["best_cost"]) == int(r["best_cost"])),
                    "agree_status": int(str(eng.get("status")) == r["status"])})
    return out


# -------------------------------------------------------------------- phases
def phase_predict(mode="phase", out_name="sem_predictions.json", write_lock=True):
    sample = sample_windows()
    if (HERE / "sample_windows.csv").exists():
        prev = load_sample()
        if [(r["cell"], r["width"], r["start"]) for r in prev] != \
           [(r["cell"], r["width"], r["start"]) for r in sample]:
            raise SystemExit("sample reproduction mismatch")
    write_csv("sample_windows.csv",
              [{k: r[k] for k in ("cell", "family", "width", "start", "stratum_population")}
               for r in sample])
    states, _ = build_states()
    jobs = [(r["cell"], r["family"], r["width"], r["start"]) for r in sample]
    t0 = time.perf_counter()
    if WORKERS > 1 and len(jobs) >= 256:
        with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                                 initargs=(states, mode)) as pool:
            results = list(pool.map(_predict_one, jobs, chunksize=8))
    else:
        _init(states, mode)
        results = [_predict_one(j) for j in jobs]
    results.sort(key=lambda r: (r["cell"], r["width"], r["start"]))
    write_json(out_name,
               {"phase": "predict", "predictor_mode": mode,
                "experiment_id": "E132_SEMANTIC_OOS_LAW_2026_12_23",
                "rows": results})
    pred_sha = sha256_file(HERE / out_name)
    proto_sha = sha256_file(HERE / "protocol.json")
    if write_lock:
        write_json("prediction_lock.json",
                   {"protocol_sha256": proto_sha, "sem_predictions_sha256": pred_sha,
                    "windows": len(results),
                    "note": "predictions frozen before any semantic measurement"})
    print(f"[predict:{mode}] {len(results)} windows, sha={pred_sha[:16]}, "
          f"{time.perf_counter() - t0:.1f}s", flush=True)
    return 0


def phase_measure():
    lock = json.loads((HERE / "prediction_lock.json").read_text(encoding="utf-8"))
    if sha256_file(HERE / "protocol.json") != lock["protocol_sha256"]:
        raise SystemExit("protocol_mismatch: refusing to measure")
    if sha256_file(HERE / "sem_predictions.json") != lock["sem_predictions_sha256"]:
        raise SystemExit("prediction_hash_mismatch: refusing to measure")
    sample = load_sample()
    states, _ = build_states()
    jobs = [(r["cell"], r["family"], r["width"], r["start"]) for r in sample]
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                             initargs=(states,)) as pool:
        parts = list(pool.map(_measure_one, jobs, chunksize=4))
    rows = [r for part in parts for r in part]
    rows.sort(key=lambda r: (r["cell"], r["width"], r["start"], r["horizon"]))
    fields = ["cell", "family", "width", "start", "horizon", "sem_status",
              "sem_baseline_cost", "sem_best_cost", "sem_measured_saving",
              "sem_escape_depth", "sem_expanded", "sem_states"]
    write_csv("measurements_sem.csv", rows, fields)
    print(f"[measure] {len(rows)} rows, {time.perf_counter() - t0:.1f}s", flush=True)
    return 0


def phase_control():
    sample = load_sample()
    states, _ = build_states()
    by_stratum: dict[tuple, list] = defaultdict(list)
    for r in sample:
        by_stratum[(r["family"], r["width"])].append(r)
    control = []
    for fam in FAMILY_ORDER:
        for width in WIDTH_ORDER:
            members = sorted(by_stratum[(fam, width)], key=lambda d: (d["cell"], d["start"]))
            control.extend(members[:2])
    cross = []
    for fam in FAMILY_ORDER:
        for width in WIDTH_ORDER:
            members = sorted(by_stratum[(fam, width)], key=lambda d: (d["cell"], d["start"]))
            cross.append(members[0])
    frozen = {}
    for r in csv.DictReader(MEAS.open(encoding="utf-8")):
        frozen[(r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))] = r
    jobs = [(r["cell"], r["family"], r["width"], r["start"]) for r in control]
    with ProcessPoolExecutor(max_workers=WORKERS, initializer=_init,
                             initargs=(states,)) as pool:
        cparts = list(pool.map(_control_one, jobs, chunksize=2))
        xparts = list(pool.map(_crosscheck_one,
                               [(r["cell"], r["family"], r["width"], r["start"]) for r in cross],
                               chunksize=1))
    crows = [r for part in cparts for r in part]
    mism = 0
    for r in crows:
        f = frozen[(r["cell"], r["width"], r["start"], r["horizon"])]
        ok = (int(f["measured_saving"]) == r["base_measured_saving"]
              and int(f["baseline_cost"]) == r["base_baseline_cost"]
              and int(f["best_cost"]) == r["base_best_cost"]
              and str(f["status"]) == r["base_status"])
        r["matches_frozen"] = int(ok)
        if not ok:
            mism += 1
    write_csv("control_frozen_reproduction.csv", crows)
    xrows = [r for part in xparts for r in part]
    write_csv("crosscheck_engine_vs_bfs.csv", xrows)
    write_json("control_summary.json", {
        "control_windows": len(control), "control_rows": len(crows),
        "frozen_mismatches": mism,
        "control_valid": mism == 0,
        "crosscheck_rows": len(xrows),
        "crosscheck_agree_best": sum(r["agree_best"] for r in xrows),
        "crosscheck_agree_status": sum(r["agree_status"] for r in xrows),
    })
    print(f"[control] rows={len(crows)} mismatches={mism} "
          f"xcheck best {sum(r['agree_best'] for r in xrows)}/{len(xrows)}", flush=True)
    return 0


# -------------------------------------------------------------------- report
def phase_report():
    sample = load_sample()
    win_pop = {}
    seen = set()
    for r in csv.DictReader(MEAS.open(encoding="utf-8")):
        key = (r["cell"], int(r["width"]), int(r["start"]))
        if key in seen:
            continue
        seen.add(key)
        fam_w = (r["family"], int(r["width"]))
        win_pop[fam_w] = win_pop.get(fam_w, 0) + 1
    frozen_pred = {}
    for item in json.loads(PREDS.read_text(encoding="utf-8"))["rows"]:
        for h in HORIZONS:
            frozen_pred[(item["cell"], int(item["width"]), int(item["start"]), h)] = \
                int(item[f"pred_h{h}"])
    sem_pred = {}
    for item in json.loads((HERE / "sem_predictions.json").read_text(encoding="utf-8"))["rows"]:
        for h in HORIZONS:
            sem_pred[(item["cell"], int(item["width"]), int(item["start"]), h)] = \
                int(item[f"pred_h{h}"])
    sem_pred_exact = {}
    exact_path = HERE / "sem_predictions_exact_only.json"
    if exact_path.exists():
        for item in json.loads(exact_path.read_text(encoding="utf-8"))["rows"]:
            for h in HORIZONS:
                sem_pred_exact[(item["cell"], int(item["width"]), int(item["start"]), h)] = \
                    int(item[f"pred_h{h}"])
    frozen_meas = {}
    for r in csv.DictReader(MEAS.open(encoding="utf-8")):
        frozen_meas[(r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))] = r
    sem_meas = {}
    for r in csv.DictReader((HERE / "measurements_sem.csv").open(encoding="utf-8")):
        sem_meas[(r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))] = r

    rows = []
    for key in sorted(sem_meas):
        sm = sem_meas[key]
        fm = frozen_meas[key]
        cell, width, start, horizon = key
        fam = sm["family"]
        pred_f = frozen_pred[key]
        pred_s = sem_pred[key]
        meas_f = int(fm["measured_saving"])
        meas_s = int(sm["sem_measured_saving"])
        rows.append({
            "cell": cell, "family": fam, "width": width, "start": start,
            "horizon": horizon,
            "pred_frozen": pred_f, "pred_semantic": pred_s,
            "pred_semantic_exactonly": sem_pred_exact.get(key, ""),
            "measured_frozen": meas_f, "measured_semantic": meas_s,
            "exact_frozen_law": int(pred_f == meas_f),
            "exact_sem_law": int(pred_s == meas_s),
            "exact_sem_law_exactonly": (int(sem_pred_exact[key] == meas_s)
                                        if key in sem_pred_exact else ""),
            "exact_frozen_pred_sem_truth": int(pred_f == meas_s),
            "measured_changed": int(meas_s != meas_f),
            "saving_increased": int(meas_s > meas_f),
            "saving_decreased": int(meas_s < meas_f),
            "over_pred_sem_law": int(pred_s > meas_s),
            "under_pred_sem_law": int(pred_s < meas_s),
            "abs_err_sem_law": abs(pred_s - meas_s),
            "abs_err_frozen_law": abs(pred_f - meas_f),
            "abs_err_frozen_pred_sem_truth": abs(pred_f - meas_s),
            "sem_status": sm["sem_status"],
            "excluded": int(not str(sm["sem_status"]).startswith("EXACT")),
            "weight": win_pop[(fam, width)] / ALLOC[fam][width],
        })
    write_csv("sample_report_rows.csv", rows)

    def weighted(sub, col):
        num = sum(r["weight"] * r[col] for r in sub)
        den = sum(r["weight"] for r in sub)
        return (num / den) if den else float("nan")

    def unweighted(sub, col):
        return (sum(r[col] for r in sub) / len(sub)) if sub else float("nan")

    def summarize(sub):
        return {
            "rows": len(sub),
            "exact_sem_law": round(weighted(sub, "exact_sem_law"), 6),
            "exact_sem_law_exactonly": (
                round(sum(r["weight"] * r["exact_sem_law_exactonly"] for r in sub)
                      / sum(r["weight"] for r in sub), 6)
                if sub and all(r["exact_sem_law_exactonly"] != "" for r in sub) else None),
            "exact_frozen_law": round(weighted(sub, "exact_frozen_law"), 6),
            "exact_frozen_pred_sem_truth": round(weighted(sub, "exact_frozen_pred_sem_truth"), 6),
            "measured_change_rate": round(weighted(sub, "measured_changed"), 6),
            "mae_sem_law": round(weighted(sub, "abs_err_sem_law"), 6),
            "mae_frozen_law": round(weighted(sub, "abs_err_frozen_law"), 6),
            "mae_frozen_pred_sem_truth": round(weighted(sub, "abs_err_frozen_pred_sem_truth"), 6),
            "over_pred_sem_law": round(weighted(sub, "over_pred_sem_law"), 6),
            "unweighted_exact_sem_law": round(unweighted(sub, "exact_sem_law"), 6),
            "unweighted_exact_frozen_truth_swap": round(unweighted(sub, "measured_changed"), 6),
        }

    scored = [r for r in rows if r["excluded"] == 0]
    excluded = [r for r in rows if r["excluded"] == 1]
    overall = summarize(scored)

    # cluster bootstrap by circuit within family
    families = {r["cell"]: r["family"] for r in rows}
    fam_circuits = defaultdict(list)
    for cell, fam in sorted(families.items()):
        fam_circuits[fam].append(cell)
    rng = random.Random(SEED)
    boot = {k: [] for k in ("exact_sem_law", "exact_frozen_pred_sem_truth",
                            "exact_frozen_law", "measured_change_rate",
                            "mae_sem_law")}
    by_cell = defaultdict(list)
    for r in scored:
        by_cell[r["cell"]].append(r)
    for _ in range(BOOT_REPS):
        mult = Counter()
        for fam in FAMILY_ORDER:
            pool_circuits = fam_circuits[fam]
            for _i in range(len(pool_circuits)):
                mult[rng.choice(pool_circuits)] += 1
        num = defaultdict(float)
        den = 0.0
        for cell, k in mult.items():
            for r in by_cell.get(cell, ()):
                w = r["weight"] * k
                den += w
                num["exact_sem_law"] += w * r["exact_sem_law"]
                num["exact_frozen_pred_sem_truth"] += w * r["exact_frozen_pred_sem_truth"]
                num["exact_frozen_law"] += w * r["exact_frozen_law"]
                num["measured_change_rate"] += w * r["measured_changed"]
                num["mae_sem_law"] += w * r["abs_err_sem_law"]
        if den == 0:
            continue
        for k in boot:
            boot[k].append(num[k] / den)

    def ci(vals):
        v = sorted(vals)
        if not v:
            return [None, None]
        lo = v[int(0.025 * (len(v) - 1))]
        hi = v[int(0.975 * (len(v) - 1))]
        return [round(lo, 6), round(hi, 6)]

    summary = {
        "experiment_id": "E132_SEMANTIC_OOS_LAW_2026_12_23",
        "windows_sampled": len(sample),
        "rows": len(rows),
        "rows_scored": len(scored),
        "rows_excluded_non_exact": len(excluded),
        "overall_weighted": overall,
        "overall_unweighted": {
            "exact_sem_law": round(unweighted(scored, "exact_sem_law"), 6),
            "exact_frozen_law": round(unweighted(scored, "exact_frozen_law"), 6),
            "exact_frozen_pred_sem_truth": round(unweighted(scored, "exact_frozen_pred_sem_truth"), 6),
            "measured_change_rate": round(unweighted(scored, "measured_changed"), 6),
            "mae_sem_law": round(unweighted(scored, "abs_err_sem_law"), 6),
            "mean_pred_sem": round(sum(r["pred_semantic"] for r in scored) / len(scored), 4),
            "mean_meas_sem": round(sum(r["measured_semantic"] for r in scored) / len(scored), 4),
            "mean_meas_frozen": round(sum(r["measured_frozen"] for r in scored) / len(scored), 4),
        },
        "cluster_bootstrap_ci95": {k: ci(v) for k, v in boot.items()},
        "bootstrap": {"replicates": BOOT_REPS, "seed": SEED,
                      "unit": "circuit within family"},
        "by_family": {fam: summarize([r for r in scored if r["family"] == fam])
                      for fam in FAMILY_ORDER},
        "by_width": {str(w): summarize([r for r in scored if r["width"] == w])
                     for w in WIDTH_ORDER},
        "by_horizon": {str(h): summarize([r for r in scored if r["horizon"] == h])
                       for h in HORIZONS},
        "by_family_width": {
            f"{fam}/w{w}": summarize([r for r in scored
                                      if r["family"] == fam and r["width"] == w])
            for fam in FAMILY_ORDER for w in WIDTH_ORDER},
    }
    worst = None
    for key, val in summary["by_family_width"].items():
        if worst is None or val["exact_sem_law"] < worst[1]:
            worst = (key, val["exact_sem_law"])
    summary["worst_family_width_exact_sem_law"] = {"slice": worst[0], "value": worst[1]}
    write_json("summary.json", summary)
    print(json.dumps(summary["overall_weighted"], indent=2, sort_keys=True))
    print("CI", json.dumps(summary["cluster_bootstrap_ci95"], indent=2))
    print("worst", worst)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="all",
                    choices=("predict", "measure", "control", "report", "all"))
    args = ap.parse_args()
    if args.phase in ("predict", "all"):
        phase_predict()
    if args.phase in ("measure", "all"):
        phase_measure()
    if args.phase in ("control", "all"):
        phase_control()
    if args.phase in ("report", "all"):
        phase_report()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
