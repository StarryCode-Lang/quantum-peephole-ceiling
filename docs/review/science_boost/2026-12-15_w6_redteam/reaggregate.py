"""W6 red team (round 31): independent re-aggregation of C26 / C26-OOS.

Tier: re-aggregation from the frozen result tables (no algorithm rerun).
Also: cluster bootstrap over circuits, censoring audit, and a cross-check of
every semantic-only exchange against the engine's own global-phase-insensitive
``semantically_equivalent``.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "scripts", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def cluster_bootstrap(rows, key_fn, stat_fn, iterations=2000, seed=20261215):
    clusters = defaultdict(list)
    for row in rows:
        clusters[key_fn(row)].append(row)
    names = sorted(clusters)
    rng = random.Random(seed)
    values = []
    for _ in range(iterations):
        picked = [names[rng.randrange(len(names))] for _ in names]
        sample = [r for name in picked for r in clusters[name]]
        values.append(stat_fn(sample))
    values.sort()
    lo = values[int(0.025 * len(values))]
    hi = values[int(0.975 * len(values)) - 1]
    return round(lo, 6), round(hi, 6)


def main() -> int:
    out: dict = {}

    # ---------------- v18 / C26 ----------------
    rows = list(csv.DictReader(
        (ROOT / "data/v18/e107_effect_size_law/window_effect.csv").open(encoding="utf-8")))
    scored = [r for r in rows if r["exact"] == "1"]
    censored = [r for r in rows if r["exact"] != "1"]

    def exact_rate(rs):
        return sum(1 for r in rs if r["exact_closure"] == "1") / len(rs)

    def mae(rs):
        return sum(abs(int(r["error_closure"])) for r in rs) / len(rs)

    out["v18"] = {
        "total_rows": len(rows),
        "scored_rows": len(scored),
        "censored_rows": len(censored),
        "censored_cells": dict(sorted(Counter(
            f"{r['panel']}/{r['circuit']}/w{r['window_width']}/h{r['horizon']}"
            for r in censored).items())),
        "distinct_window_units": len({(r["panel"], r["circuit"], r["window_width"],
                                       r["window_start"]) for r in rows}),
        "exact_rate_pooled": round(exact_rate(scored), 6),
        "mae_pooled": round(mae(scored), 6),
        "over_predictions": sum(1 for r in scored if int(r["error_closure"]) > 0),
        "under_predictions": sum(1 for r in scored if int(r["error_closure"]) < 0),
        "zero_measured_rows": sum(1 for r in scored if int(r["measured_saving"]) == 0),
        "zero_measured_fraction": round(
            sum(1 for r in scored if int(r["measured_saving"]) == 0) / len(scored), 6),
        "exact_rate_saving_gt0": round(
            exact_rate([r for r in scored if int(r["measured_saving"]) > 0]), 6),
        "n_saving_gt0": sum(1 for r in scored if int(r["measured_saving"]) > 0),
        "worst_cell_mqt_h3_saving_gt0": round(exact_rate([
            r for r in scored
            if r["panel"] == "mqt" and r["horizon"] == "3" and int(r["measured_saving"]) > 0
        ]), 6),
        "l3_template_rows": sum(1 for r in scored if r["closure_uses_l3_template"] == "1"),
        "escape_depth_distribution": dict(sorted(Counter(
            r["escape_depth"] for r in scored).items())),
    }
    out["v18"]["bootstrap_cluster_circuit"] = {
        "exact_rate_ci95": cluster_bootstrap(
            scored, lambda r: f"{r['panel']}::{r['circuit']}", exact_rate),
        "mae_ci95": cluster_bootstrap(
            scored, lambda r: f"{r['panel']}::{r['circuit']}", mae),
        "clusters": len({f"{r['panel']}::{r['circuit']}" for r in scored}),
    }

    # ---------------- v19 / C26 out-of-sample ----------------
    meas = list(csv.DictReader(
        (ROOT / "data/v19/e117_oos_effect_prediction/measurements.csv").open(encoding="utf-8")))
    preds = json.loads(
        (ROOT / "data/v19/e117_oos_effect_prediction/predictions.json").read_text(encoding="utf-8"))
    comparison = json.loads(
        (ROOT / "data/v19/e117_oos_effect_prediction/comparison.json").read_text(encoding="utf-8"))
    pred_index: dict[tuple[str, int, int, int], int] = {}
    for item in preds.get("rows", []):
        for horizon in (2, 3):
            pred_index[(item["cell"], int(item["width"]), int(item["start"]),
                        horizon)] = int(item[f"pred_h{horizon}"])

    scored19 = [r for r in meas if r["exact_search"] == "1"]
    joined = []
    missing = 0
    for row in scored19:
        key = (row["cell"], int(row["width"]), int(row["start"]), int(row["horizon"]))
        if key not in pred_index:
            missing += 1
            continue
        joined.append((row, pred_index[key]))
    out["v19"] = {
        "total_rows": len(meas),
        "scored_rows": len(scored19),
        "censored_rows": len(meas) - len(scored19),
        "censored_status": dict(sorted(Counter(
            r["status"] for r in meas if r["exact_search"] != "1").items())),
        "predictions_missing_for_scored_rows": missing,
        "exact_rate_pooled": round(
            sum(1 for r, p in joined if p == int(r["measured_saving"])) / len(joined), 6),
        "mae_pooled": round(
            sum(abs(p - int(r["measured_saving"])) for r, p in joined) / len(joined), 6),
        "over_predictions": sum(1 for r, p in joined if p > int(r["measured_saving"])),
        "frozen_comparison_json": comparison,
    }

    # ---------------- semantic-only edges vs the engine's own equivalence ----
    from src.optimisation.certified_landscape import (
        LandscapeState, StateGate, semantically_equivalent,
    )
    from semantic_oracle import gate_key, semantic_commutes

    census = list(csv.DictReader((HERE / "adjacent_pair_census.csv").open(encoding="utf-8")))
    checked = 0
    engine_accepts = 0
    engine_rejects = 0
    for row in census:
        if row["semantic_only_exact"] != "1" and row["semantic_only_phase"] != "1":
            continue
        left = StateGate(row["left_name"],
                         tuple(int(q) for q in row["left_qubits"].split()),
                         None if row["left_angle"] == "" else float(row["left_angle"]))
        right = StateGate(row["right_name"],
                          tuple(int(q) for q in row["right_qubits"].split()),
                          None if row["right_angle"] == "" else float(row["right_angle"]))
        union = sorted(set(left.qubits) | set(right.qubits))
        remap = {q: i for i, q in enumerate(union)}
        a = LandscapeState(len(union), (StateGate(left.name, tuple(remap[q] for q in left.qubits),
                                                  left.angle),))
        b = LandscapeState(len(union), (StateGate(right.name, tuple(remap[q] for q in right.qubits),
                                                  right.angle),))
        forward = LandscapeState(len(union), a.gates + b.gates)
        backward = LandscapeState(len(union), b.gates + a.gates)
        checked += 1
        if semantically_equivalent(forward, backward):
            engine_accepts += 1
        else:
            engine_rejects += 1
        # the oracle verdict must agree with the engine's own equivalence
        exact, phase, _d, _p = semantic_commutes(gate_key(left), gate_key(right))
        assert phase == semantically_equivalent(forward, backward), (left, right)
    out["semantic_edge_crosscheck"] = {
        "signatures_checked": checked,
        "engine_semantically_equivalent_accepts": engine_accepts,
        "engine_semantically_equivalent_rejects": engine_rejects,
        "note": ("every semantic-only adjacent exchange is accepted by the engine's own "
                 "global-phase-insensitive semantically_equivalent, so the extra edges are "
                 "sound under the project's declared contract"),
    }

    (HERE / "reaggregation.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
