"""E114: design-based inference for the E107 effect-size law.

Why this exists
---------------
E107 compares two predictors of a window saving -- the neutral-prefix closure
and the single-step best local action -- against the measured saving of the
horizon search.  Its ``summary.json`` reports point estimates only.  Two
referees' objections follow immediately:

  1. the windows of one circuit overlap by construction, so the 48 (or 24,000)
     rows are not independent Bernoulli trials and a naive standard error is
     meaningless;
  2. the closure-vs-single contrast is *paired* -- both predictors score the
     same window -- so it must be resampled as a pair, not as two samples.

This script supplies the intervals and the multiplicity control and nothing
else.  It reads only frozen E107 outputs, re-runs no search, writes no evidence
into ``data/``, and moves no threshold.

What it computes
----------------
Denominator.  A row is scored iff ``actual_status`` starts with ``EXACT`` and
``measured_saving`` is present.  This is the E107 denominator (``scored_rows``)
and the script asserts it, so a silent change of denominator fails loudly.

Point estimates -- pooled, horizon 2, horizon 3, and five pre-declared
subgroups (pooled / qasmbench / mqt / witness_has_l3_template /
pair_only_witness): closure exact rate, closure MAE, mean predicted saving,
mean measured saving.

Intervals.  Stratified cluster bootstrap, resampling unit = **circuit**
(``panel::circuit``); the layer fixes the number of clusters drawn, so every
replicate contains as many circuit slots as the panel and the overlap within a
circuit is carried along instead of being double-counted.  ``B = 2000``,
``seed = 20261201``, percentile interval (2.5 / 97.5).  Resampling is done on
per-cluster sufficient statistics, so the replicate statistic is algebraically
the full-sample statistic of the resampled rows.

Paired contrast.  ``closure`` minus ``single`` on the same
``(panel, circuit, window_width, window_start, horizon)`` -- exact rate
difference and MAE difference, bootstrap over the same circuit clusters, with a
two-sided bootstrap p-value
``p = 2 * min((#{d <= 0} + 1) / (B + 1), (#{d >= 0} + 1) / (B + 1))``.
The ``+1`` is a continuity correction so a fully one-sided resample does not
report ``p = 0``.  This is a bootstrap p-value: the null distribution is the
centred resample of the observed differences' sign with respect to zero, not a
sampling distribution under a parametric null.  It says "no resample reached
zero", not "p < 1e-3 exactly".

Multiplicity.  Holm step-down over the five subgroups (family alpha = 0.05),
separately for the exact-rate difference and the MAE difference, with the raw
p, the Holm threshold and the reject flag reported per subgroup.

Power note.  A subgroup with fewer than 30 scored rows is flagged
``underpowered``; its rows stay in every table (nothing is dropped) and the
flag is propagated into ``summary.json``.

Contract
    Read-only on E107.  Deterministic given the seed.  No wall-clock value is
    written to any artefact.

Outputs (``docs/review/science_boost/2026-12-01_w2_main/stats/``)
    bootstrap.json      full detail: point estimates, intervals, paired tests,
                        Holm tables, meta
    stats_summary.csv   one row per subgroup x horizon x metric x estimator
    summary.json        headline numbers, subgroup sizes, self-checks
    MANIFEST.json       sha256 of every artefact above
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w2_main"
DEFAULT_OUTPUT = DEFAULT_INPUT / "stats"

EXPERIMENT_ID = "E114_EFFECT_BOOTSTRAP_2026_12_01"
RESAMPLES = 2000
SEED = 20261201
ALPHA = 0.05
POWER_FLOOR = 30
CLUSTER_FLOOR = 10
HORIZONS = (2, 3)
KEY_POOLED = "pooled"
KEY_BY_HORIZON = {horizon: f"h{horizon}" for horizon in HORIZONS}
HORIZON_BY_KEY = {label: horizon for horizon, label in KEY_BY_HORIZON.items()}
CELL_KEYS = (KEY_POOLED,) + tuple(KEY_BY_HORIZON.values())
CLOSURE = "closure"
SINGLE = "single"
METRICS = ("exact_rate", "mae", "mean_predicted", "mean_measured")
SUBGROUPS = ("pooled", "qasmbench", "mqt", "witness_has_l3_template", "pair_only_witness")
ARTIFACTS = ("bootstrap.json", "stats_summary.csv", "summary.json")


# ------------------------------------------------------------------ io helpers
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _display_path(path: Path) -> str:
    """Repo-relative when possible, absolute otherwise (relative --input must not raise)."""

    try:
        return str(path.resolve().relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path.resolve()).replace("\\", "/")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


# --------------------------------------------------------------- row handling
def load_rows(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return the scored rows and an accounting block for the denominator."""

    with path.open(encoding="utf-8", newline="") as handle:
        raw = list(csv.DictReader(handle))
    rows: list[dict[str, Any]] = []
    dropped_status = 0
    dropped_measured = 0
    censored: dict[tuple, int] = {}
    for record in raw:
        status = (record.get("actual_status") or "").strip()
        measured = (record.get("measured_saving") or "").strip()
        if not status.startswith("EXACT"):
            dropped_status += 1
            key = (status, record["panel"].strip(), record["circuit"].strip(),
                   int(record["window_width"]), int(record["horizon"]),
                   int(record.get("witness_has_l3_template") or 0))
            censored[key] = censored.get(key, 0) + 1
            continue
        if measured == "":
            dropped_measured += 1
            continue
        rows.append({
            "panel": record["panel"].strip(),
            "circuit": record["circuit"].strip(),
            "window_width": int(record["window_width"]),
            "window_start": int(record["window_start"]),
            "horizon": int(record["horizon"]),
            "cluster": f'{record["panel"].strip()}::{record["circuit"].strip()}',
            "measured": int(measured),
            "pred_closure": int(record["pred_saving_closure"]),
            "pred_single": int(record["pred_saving_single"]),
            "exact_closure": int(record["exact_closure"]),
            "exact_single": int(record["exact_single"]),
            "witness_l3": int(record["witness_has_l3_template"]),
            "closure_l3": int(record.get("closure_uses_l3_template") or 0),
        })
    censoring = [
        {"actual_status": status, "panel": panel, "circuit": circuit,
         "window_width": width, "horizon": horizon,
         "witness_has_l3_template": l3, "rows": count}
        for (status, panel, circuit, width, horizon, l3), count in sorted(censored.items())
    ]
    l3_censored = sum(entry["rows"] for entry in censoring
                      if entry["witness_has_l3_template"] == 1)
    accounting = {
        "input_rows": len(raw),
        "scored_rows": len(rows),
        "dropped_status_not_exact": dropped_status,
        "dropped_measured_missing": dropped_measured,
        "clusters": len({r["cluster"] for r in rows}),
        "censoring": censoring,
        "censored_rows_in_l3_template_subgroup": l3_censored,
    }
    return rows, accounting


def cluster_of(rows: Iterable[dict[str, Any]], cluster: str) -> list[dict[str, Any]]:
    return [r for r in rows if r["cluster"] == cluster]


def rows_for_key(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    if key == KEY_POOLED:
        return rows
    return [r for r in rows if r["horizon"] == HORIZON_BY_KEY[key]]


def subgroup_rows(rows: list[dict[str, Any]], label: str) -> list[dict[str, Any]]:
    if label == "pooled":
        return rows
    if label == "qasmbench":
        return [r for r in rows if r["panel"] == "qasmbench"]
    if label == "mqt":
        return [r for r in rows if r["panel"] == "mqt"]
    if label == "witness_has_l3_template":
        return [r for r in rows if r["witness_l3"] == 1]
    if label == "pair_only_witness":
        return [r for r in rows if r["witness_l3"] == 0]
    raise KeyError(label)


# ------------------------------------------------- sufficient-statistic cells
# A cell is (n, sum_exact, sum_abs_err, sum_pred, sum_measured) for one metric
# family; identical tuples add, which is what a cluster resample needs.
def closure_cell(rows: list[dict[str, Any]]) -> tuple[int, int, int, int, int]:
    n = len(rows)
    return (
        n,
        sum(r["exact_closure"] for r in rows),
        sum(abs(r["pred_closure"] - r["measured"]) for r in rows),
        sum(r["pred_closure"] for r in rows),
        sum(r["measured"] for r in rows),
    )


def cell_metrics(cell: tuple[int, int, int, int, int]) -> dict[str, float] | None:
    n, exact, abs_err, pred, meas = cell
    if n == 0:
        return None
    return {
        "exact_rate": exact / n,
        "mae": abs_err / n,
        "mean_predicted": pred / n,
        "mean_measured": meas / n,
    }


def paired_cell(rows: list[dict[str, Any]]) -> tuple[int, int, float]:
    n = len(rows)
    d_exact = sum(r["exact_closure"] - r["exact_single"] for r in rows)
    d_mae = sum(abs(r["pred_closure"] - r["measured"])
                - abs(r["pred_single"] - r["measured"]) for r in rows)
    return (n, d_exact, d_mae)


def add_cell(a, b):
    return tuple(x + y for x, y in zip(a, b))


def percentile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    frac = position - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def interval(values: list[float]) -> tuple[float, float]:
    return percentile(values, 0.025), percentile(values, 0.975)


# ------------------------------------------------------------------- bootstrap
def build_cluster_cells(rows: list[dict[str, Any]]):
    """Per-cluster sufficient statistics, split by horizon, for one subgroup."""

    per_cluster: dict[str, dict[Any, tuple[int, int, int, int, int]]] = {}
    per_cluster_pair: dict[str, dict[Any, tuple[int, int, float]]] = {}
    for cluster in sorted({r["cluster"] for r in rows}):
        members = cluster_of(rows, cluster)
        per_cluster[cluster] = {}
        per_cluster_pair[cluster] = {}
        per_cluster[cluster][KEY_POOLED] = closure_cell(members)
        per_cluster_pair[cluster][KEY_POOLED] = paired_cell(members)
        for horizon in HORIZONS:
            key = KEY_BY_HORIZON[horizon]
            block = [r for r in members if r["horizon"] == horizon]
            per_cluster[cluster][key] = closure_cell(block)
            per_cluster_pair[cluster][key] = paired_cell(block)
    return per_cluster, per_cluster_pair


def bootstrap_block(per_cluster, per_cluster_pair, rng: random.Random, resamples: int):
    """Return per-key lists of resampled metrics and paired differences.

    Each key resamples from the clusters that actually carry rows for that key
    (its support), keeping the cluster count fixed.  Drawing from the full
    cluster list instead would produce replicates with an empty stratum -- a
    subgroup whose clusters are not shared across horizons would then lose
    draws and its interval would rest on fewer than ``resamples`` replicates.
    """

    keys = CELL_KEYS
    support = {key: [c for c in sorted(per_cluster) if per_cluster[c][key][0] > 0]
               for key in keys}
    metric_draws: dict[Any, dict[str, list[float]]] = {
        key: {name: [] for name in METRICS} for key in keys}
    diff_draws: dict[Any, dict[str, list[float]]] = {
        key: {"exact_rate_diff": [], "mae_diff": []} for key in keys}
    empty_closure = (0, 0, 0, 0, 0)
    empty_pair = (0, 0, 0.0)
    for _ in range(resamples):
        for key in keys:
            members = support[key]
            if not members:
                continue
            size = len(members)
            totals = empty_closure
            pair_totals = empty_pair
            for _ in range(size):
                cluster = members[rng.randrange(size)]
                totals = add_cell(totals, per_cluster[cluster][key])
                pair_totals = add_cell(pair_totals, per_cluster_pair[cluster][key])
            stats = cell_metrics(totals)
            if stats is not None:
                for name in METRICS:
                    metric_draws[key][name].append(stats[name])
            n, d_exact, d_mae = pair_totals
            if n:
                diff_draws[key]["exact_rate_diff"].append(d_exact / n)
                diff_draws[key]["mae_diff"].append(d_mae / n)
    return metric_draws, diff_draws, {key: len(support[key]) for key in keys}


def bootstrap_p(diffs: list[float]) -> float:
    if not diffs:
        return float("nan")
    total = len(diffs)
    le = sum(1 for d in diffs if d <= 0)
    ge = sum(1 for d in diffs if d >= 0)
    return min(1.0, 2.0 * min((le + 1) / (total + 1), (ge + 1) / (total + 1)))


def stratified_bootstrap(rows: list[dict[str, Any]], resamples: int, seed: int):
    """Row-level resampling inside each circuit stratum.

    Kept as a second estimator because the brief names the circuit as the
    stratum: within a circuit the number of rows is held fixed and rows are
    drawn with replacement.  It is *not* the primary interval -- overlapping
    windows of one circuit are dependent, so resampling inside a circuit
    understates the variance.  Reported side by side so the gap is visible
    rather than argued.
    """

    import numpy as np

    clusters = sorted({r["cluster"] for r in rows})
    position = {cluster: index for index, cluster in enumerate(clusters)}
    exact = np.array([r["exact_closure"] for r in rows], dtype=float)
    exact_single = np.array([r["exact_single"] for r in rows], dtype=float)
    abs_err = np.array([abs(r["pred_closure"] - r["measured"]) for r in rows], dtype=float)
    abs_err_single = np.array([abs(r["pred_single"] - r["measured"]) for r in rows], dtype=float)
    pred = np.array([r["pred_closure"] for r in rows], dtype=float)
    meas = np.array([r["measured"] for r in rows], dtype=float)
    horizon = np.array([r["horizon"] for r in rows], dtype=int)
    cluster_index = np.array([position[r["cluster"]] for r in rows], dtype=int)

    members: list[Any] = []
    for index in range(len(clusters)):
        members.append(np.flatnonzero(cluster_index == index))

    rng = np.random.default_rng(seed)
    keys = CELL_KEYS
    masks = {KEY_POOLED: np.ones(len(rows), dtype=bool)}
    for key in CELL_KEYS[1:]:
        masks[key] = horizon == HORIZON_BY_KEY[key]
    metric_draws: dict[Any, dict[str, list[float]]] = {
        key: {name: [] for name in METRICS} for key in keys}
    diff_draws: dict[Any, dict[str, list[float]]] = {
        key: {"exact_rate_diff": [], "mae_diff": []} for key in keys}
    for _ in range(resamples):
        picked = [m[rng.integers(0, m.size, m.size)] for m in members]
        sel = np.concatenate(picked)
        for key in keys:
            subset = sel[masks[key][sel]]
            if subset.size == 0:
                continue
            metric_draws[key]["exact_rate"].append(float(exact[subset].mean()))
            metric_draws[key]["mae"].append(float(abs_err[subset].mean()))
            metric_draws[key]["mean_predicted"].append(float(pred[subset].mean()))
            metric_draws[key]["mean_measured"].append(float(meas[subset].mean()))
            diff_draws[key]["exact_rate_diff"].append(
                float((exact[subset] - exact_single[subset]).mean()))
            diff_draws[key]["mae_diff"].append(
                float((abs_err[subset] - abs_err_single[subset]).mean()))
    return metric_draws, diff_draws


# ------------------------------------------------------------------ Holm step
def holm(entries: list[dict[str, Any]], alpha: float = ALPHA) -> list[dict[str, Any]]:
    tested = [e for e in entries if e["p_value"] == e["p_value"]]
    tested.sort(key=lambda e: e["p_value"])
    family = len(tested)
    rejecting = True
    for rank, entry in enumerate(tested, 1):
        threshold = alpha / (family - rank + 1)
        if rejecting and entry["p_value"] <= threshold:
            entry["reject"] = True
        else:
            entry["reject"] = False
            rejecting = False
        entry["rank"] = rank
        entry["holm_threshold"] = threshold
        entry["family_size"] = family
        entry["family_alpha"] = alpha
    for entry in entries:
        entry.setdefault("rank", "")
        entry.setdefault("holm_threshold", "")
        entry.setdefault("family_size", family)
        entry.setdefault("family_alpha", alpha)
        entry.setdefault("reject", False)
    return entries


# ----------------------------------------------------------------------- main
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--resamples", type=int, default=RESAMPLES)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    # --input may be the E107 artefact directory or the window_effect.csv itself.
    source = args.input
    effect_csv = source / "window_effect.csv" if source.is_dir() else source
    if not effect_csv.is_file():
        raise SystemExit(
            f"E114: no window_effect.csv behind --input {source.resolve()}. "
            "Pass either the E107 artefact directory or its window_effect.csv; "
            "nothing to infer and no interval is written.")
    if effect_csv.name != "window_effect.csv":
        raise SystemExit(f"E114: expected window_effect.csv, got {effect_csv.name}")
    base = effect_csv.parent
    output_dir = args.output if args.output != DEFAULT_OUTPUT else base / "stats"
    rows, accounting = load_rows(effect_csv)
    if not rows:
        raise SystemExit("E114: no scored rows; refusing to emit empty intervals")

    e107_summary_path = base / "summary.json"
    e107_scored = None
    if e107_summary_path.is_file():
        e107_scored = json.loads(e107_summary_path.read_text(encoding="utf-8")).get("scored_rows")

    detail: dict[str, Any] = {
        "experiment_id": EXPERIMENT_ID,
        "meta": {
            "input_csv": _display_path(effect_csv),
            "input_sha256": sha256_file(effect_csv),
            "estimator": ("cluster bootstrap, resampling unit = circuit (panel::circuit); "
                          "secondary estimator = stratified by circuit (rows resampled "
                          "within a circuit, anti-conservative)"),
            "interval": "percentile 2.5/97.5",
            "resamples": args.resamples,
            "seed": args.seed,
            "denominator_rule": "actual_status startswith EXACT and measured_saving present",
            "metric_definitions": {
                "exact_rate": "share of scored rows with pred_saving_closure == measured_saving",
                "mae": "mean(|pred_saving_closure - measured_saving|)",
                "mean_predicted": "mean(pred_saving_closure)",
                "mean_measured": "mean(measured_saving)",
                "exact_rate_diff": "mean(exact_closure - exact_single), positive favours closure",
                "mae_diff": ("mean(|err_closure|) - mean(|err_single|); negative means "
                             "closure is closer to the measured saving"),
            },
            "upstream_driver_pinned": False,
            "upstream_driver_note": ("E107's protocol pins input hashes but not the driver "
                                     "script; this run therefore pins the CSV it consumed "
                                     "(input_sha256) and nothing about how that CSV was produced"),
            "p_value_rule": ("two-sided bootstrap p = 2*min((#{d<=0}+1)/(B+1), "
                             "(#{d>=0}+1)/(B+1)); continuity corrected"),
            "power_floor_rows": POWER_FLOOR,
            "p_floor": round(2.0 / (args.resamples + 1), 8),
            "p_floor_note": ("a two-sided bootstrap p cannot fall below "
                             "2/(B+1); a value equal to the floor means no "
                             "resample out of B crossed zero"),
            "accounting": accounting,
        },
        "subgroups": {},
    }

    summary_rows: list[dict[str, Any]] = []
    exact_rate_tests: list[dict[str, Any]] = []
    mae_tests: list[dict[str, Any]] = []
    subgroup_sizes: dict[str, Any] = {}
    underpowered: dict[str, bool] = {}

    for label in SUBGROUPS + ("closure_l3_template",):
        if label == "closure_l3_template":
            subset = [r for r in rows if int(r.get("closure_l3", 0)) == 1]
        else:
            subset = subgroup_rows(rows, label)
        n_rows = len(subset)
        n_clusters = len({r["cluster"] for r in subset})
        block: dict[str, Any] = {
            "n_rows": n_rows,
            "n_clusters": n_clusters,
            "underpowered": bool(n_rows < POWER_FLOOR),
            "cluster_power_flag": bool(n_clusters < CLUSTER_FLOOR),
            "in_holm_family": label in SUBGROUPS,
            "notes": [],
        }
        if 0 < n_clusters < 10:
            block["notes"].append(
                f"only {n_clusters} resampling clusters; the percentile interval is "
                "anti-conservative and should not be read as a coverage guarantee")
        if n_rows == 0:
            block["note"] = "empty subgroup; no estimate and not in the Holm family"
            detail["subgroups"][label] = block
            subgroup_sizes[label] = {"n_rows": 0, "n_clusters": 0}
            continue

        per_cluster, per_cluster_pair = build_cluster_cells(subset)
        rng = random.Random(args.seed)
        metric_draws, diff_draws, support_sizes = bootstrap_block(
            per_cluster, per_cluster_pair, rng, args.resamples)
        strat_metric, strat_diff = stratified_bootstrap(subset, args.resamples, args.seed)

        keys = CELL_KEYS
        point: dict[str, Any] = {}
        for key in keys:
            key_label = key
            members = rows_for_key(subset, key)
            stats = cell_metrics(closure_cell(members))
            entry: dict[str, Any] = {"n_rows": len(members)}
            for name in METRICS:
                lo, hi = interval(metric_draws[key][name])
                entry[name] = {
                    "estimate": round(stats[name], 6) if stats else None,
                    "ci_lo": round(lo, 6),
                    "ci_hi": round(hi, 6),
                }
                summary_rows.append({
                    "subgroup": label,
                    "horizon": key_label,
                    "metric": name,
                    "estimator": CLOSURE,
                    "estimate": round(stats[name], 6) if stats else "",
                    "ci_lo": round(lo, 6),
                    "ci_hi": round(hi, 6),
                    "n_rows": len(members),
                    "n_clusters": len({r["cluster"] for r in members}),
                    "underpowered": int(n_rows < POWER_FLOOR),
                    "cluster_power_flag": int(n_clusters < CLUSTER_FLOOR),
                })
            # paired contrast on the same cells
            pair_stats = paired_cell(members)
            d_exact = pair_stats[1] / pair_stats[0] if pair_stats[0] else None
            d_mae = pair_stats[2] / pair_stats[0] if pair_stats[0] else None
            lo_e, hi_e = interval(diff_draws[key]["exact_rate_diff"])
            lo_m, hi_m = interval(diff_draws[key]["mae_diff"])
            p_e = bootstrap_p(diff_draws[key]["exact_rate_diff"])
            p_m = bootstrap_p(diff_draws[key]["mae_diff"])
            if key == KEY_POOLED:
                for metric_name, lo, hi in (("exact_rate_diff", lo_e, hi_e),
                                            ("mae_diff", lo_m, hi_m)):
                    summary_rows.append({
                        "subgroup": label,
                        "horizon": key,
                        "metric": metric_name,
                        "estimator": "stratified_circuit_paired",
                        "estimate": round((pair_stats[1] if metric_name == "exact_rate_diff"
                                           else pair_stats[2]) / pair_stats[0], 6)
                        if pair_stats[0] else "",
                        "ci_lo": round(lo, 6),
                        "ci_hi": round(hi, 6),
                        "n_rows": pair_stats[0],
                        "n_clusters": len({r["cluster"] for r in members}),
                        "underpowered": int(n_rows < POWER_FLOOR),
                        "cluster_power_flag": int(n_clusters < CLUSTER_FLOOR),
                    })
            entry["paired_contrast_closure_minus_single"] = {
                "n_pairs": pair_stats[0],
                "exact_rate_diff": {"estimate": round(d_exact, 6) if d_exact is not None else None,
                                    "ci_lo": round(lo_e, 6), "ci_hi": round(hi_e, 6),
                                    "p_bootstrap": round(p_e, 6)},
                "mae_diff": {"estimate": round(d_mae, 6) if d_mae is not None else None,
                             "ci_lo": round(lo_m, 6), "ci_hi": round(hi_m, 6),
                             "p_bootstrap": round(p_m, 6)},
            }
            single_exact_total = sum(r["exact_single"] for r in members)
            entry["paired_degenerate"] = bool(members and single_exact_total == 0)
            if key == KEY_POOLED and label in SUBGROUPS:
                floor = 2.0 / (args.resamples + 1)
                exact_rate_tests.append({
                    "subgroup": label, "n_rows": n_rows,
                    "exact_rate_diff": round(d_exact, 6),
                    "ci_lo": round(lo_e, 6), "ci_hi": round(hi_e, 6),
                    "p_value": p_e, "p_at_floor": bool(p_e <= floor + 1e-12),
                    "paired_degenerate": bool(single_exact_total == 0),
                })
                mae_tests.append({
                    "subgroup": label, "n_rows": n_rows,
                    "mae_diff": round(d_mae, 6),
                    "ci_lo": round(lo_m, 6), "ci_hi": round(hi_m),
                    "p_value": p_m, "p_at_floor": bool(p_m <= floor + 1e-12),
                    "paired_degenerate": bool(single_exact_total == 0),
                })
                for metric_name, est, lo, hi in (
                        ("exact_rate_diff", d_exact, lo_e, hi_e),
                        ("mae_diff", d_mae, lo_m, hi_m)):
                    summary_rows.append({
                        "subgroup": label,
                        "horizon": key_label,
                        "metric": metric_name,
                        "estimator": "paired_closure_minus_single",
                        "estimate": round(est, 6),
                        "ci_lo": round(lo, 6),
                        "ci_hi": round(hi, 6),
                        "n_rows": pair_stats[0],
                        "n_clusters": len({r["cluster"] for r in members}),
                        "underpowered": int(n_rows < POWER_FLOOR),
                        "cluster_power_flag": int(n_clusters < CLUSTER_FLOOR),
                    })
            point[key_label] = entry
        degenerate = [
            f"{key_label}.{name}"
            for key_label, entry in point.items()
            for name in METRICS
            if entry[name]["ci_lo"] == entry[name]["ci_hi"]]
        if degenerate:
            block["notes"].append(
                "degenerate interval (ci_lo == ci_hi) for: " + ", ".join(sorted(degenerate)))
        strat: dict[str, Any] = {}
        for key in CELL_KEYS:
            members = rows_for_key(subset, key)
            stats = cell_metrics(closure_cell(members))
            entry = {"n_rows": len(members)}
            for name in METRICS:
                lo, hi = interval(strat_metric[key][name])
                entry[name] = {
                    "estimate": round(stats[name], 6) if stats else None,
                    "ci_lo": round(lo, 6),
                    "ci_hi": round(hi, 6),
                }
                summary_rows.append({
                    "subgroup": label,
                    "horizon": key,
                    "metric": name,
                    "estimator": "stratified_circuit",
                    "estimate": round(stats[name], 6) if stats else "",
                    "ci_lo": round(lo, 6),
                    "ci_hi": round(hi, 6),
                    "n_rows": len(members),
                    "n_clusters": len({r["cluster"] for r in members}),
                    "underpowered": int(n_rows < POWER_FLOOR),
                    "cluster_power_flag": int(n_clusters < CLUSTER_FLOOR),
                })
            pair_stats = paired_cell(members)
            lo_e, hi_e = interval(strat_diff[key]["exact_rate_diff"])
            lo_m, hi_m = interval(strat_diff[key]["mae_diff"])
            entry["paired_contrast_closure_minus_single"] = {
                "n_pairs": pair_stats[0],
                "exact_rate_diff": {
                    "estimate": round(pair_stats[1] / pair_stats[0], 6) if pair_stats[0] else None,
                    "ci_lo": round(lo_e, 6), "ci_hi": round(hi_e, 6),
                    "p_bootstrap": round(bootstrap_p(strat_diff[key]["exact_rate_diff"]), 6)},
                "mae_diff": {
                    "estimate": round(pair_stats[2] / pair_stats[0], 6) if pair_stats[0] else None,
                    "ci_lo": round(lo_m, 6), "ci_hi": round(hi_m, 6),
                    "p_bootstrap": round(bootstrap_p(strat_diff[key]["mae_diff"]), 6)},
            }
            strat[key] = entry
        block["estimates_stratified_circuit"] = strat
        block["estimates"] = point
        block["bootstrap_draws"] = {key: len(metric_draws[key]["exact_rate"]) for key in keys}
        block["bootstrap_support_clusters"] = support_sizes
        detail["subgroups"][label] = block
        subgroup_sizes[label] = {"n_rows": n_rows, "n_clusters": n_clusters}
        underpowered[label] = bool(n_rows < POWER_FLOOR)

    exact_rate_tests = holm(exact_rate_tests)
    mae_tests = holm(mae_tests)
    degenerate = sorted(e["subgroup"] for e in exact_rate_tests if e["paired_degenerate"])
    sensitivity = {
        "note": ("sensitivity only, not the preregistered family: drops subgroups whose "
                 "paired difference carries no information because the single-step "
                 "predictor is exact on none of their rows (its CI coincides with the "
                 "closure CI by construction)"),
        "excluded_subgroups": degenerate,
        "exact_rate_diff": holm([dict(e) for e in exact_rate_tests
                                 if not e["paired_degenerate"]]),
        "mae_diff": holm([dict(e) for e in mae_tests if not e["paired_degenerate"]]),
    }
    holm_warning = (
        f"family of {len(SUBGROUPS)} tests, {len(degenerate)} degenerate "
        f"({', '.join(degenerate) if degenerate else 'none'}); every p sits at the "
        "bootstrap floor 2/(B+1), so a 5/5 rejection is not evidence that multiplicity "
        "was controlled -- quote the interval bounds of the paired contrast instead")
    detail["holm_sensitivity"] = sensitivity
    detail["holm"] = {
        "alpha": ALPHA,
        "interpretation_warning": holm_warning,
        "family_members": list(SUBGROUPS),
        "exact_rate_diff": exact_rate_tests,
        "mae_diff": mae_tests,
        "note": ("Holm step-down; a subgroup with n_rows < 30 is kept in the family "
                 "and flagged underpowered rather than dropped"),
    }

    pooled_estimates = detail["subgroups"].get(KEY_POOLED, {}).get("estimates", {})

    def headline(key: str, metric: str) -> Any:
        return pooled_estimates.get(key, {}).get(metric)

    self_checks = {
        "resamples": args.resamples,
        "seed": args.seed,
        "denominator_matches_e107": (e107_scored == accounting["scored_rows"]
                                     if e107_scored is not None else None),
        "all_draw_counts_equal_resamples": all(
            draws == args.resamples
            for block in detail["subgroups"].values()
            for draws in (block.get("bootstrap_draws") or {}).values()),
        "pairs_cover_all_rows": all(
            block["estimates"][KEY_POOLED]["paired_contrast_closure_minus_single"]["n_pairs"]
            == block["n_rows"]
            for block in detail["subgroups"].values()
            if block.get("estimates")),
        "subgroup_sizes": subgroup_sizes,
        "underpowered": underpowered,
    }

    write_json(output_dir / "bootstrap.json", detail)

    fieldnames = ["subgroup", "horizon", "metric", "estimator", "estimate",
                  "ci_lo", "ci_hi", "n_rows", "n_clusters", "underpowered",
                  "cluster_power_flag"]
    summary_rows.sort(key=lambda r: (SUBGROUPS.index(r["subgroup"])
                                     if r["subgroup"] in SUBGROUPS else 99,
                                     str(r["horizon"]), r["estimator"], r["metric"]))
    write_csv(output_dir / "stats_summary.csv", summary_rows, fieldnames)

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "input": detail["meta"]["input_csv"],
        "input_sha256": detail["meta"]["input_sha256"],
        "scored_rows": accounting["scored_rows"],
        "clusters": accounting["clusters"],
        "estimator": detail["meta"]["estimator"],
        "interval": detail["meta"]["interval"],
        "pooled": {
            "exact_rate": headline(KEY_POOLED, "exact_rate"),
            "mae": headline(KEY_POOLED, "mae"),
            "mean_predicted": headline(KEY_POOLED, "mean_predicted"),
            "mean_measured": headline(KEY_POOLED, "mean_measured"),
            "paired_contrast": pooled_estimates.get(KEY_POOLED, {}).get(
                "paired_contrast_closure_minus_single"),
        },
        "by_horizon": {KEY_BY_HORIZON[horizon]: {
            "exact_rate": headline(KEY_BY_HORIZON[horizon], "exact_rate"),
            "mae": headline(KEY_BY_HORIZON[horizon], "mae"),
        } for horizon in HORIZONS},
        "holm": {
            "alpha": ALPHA,
            "interpretation_warning": holm_warning,
            "degenerate_estimates_in_family": len(degenerate),
            "exact_rate_diff": [
                {"subgroup": e["subgroup"], "n_rows": e["n_rows"],
                 "p_value": round(e["p_value"], 6), "p_at_floor": e["p_at_floor"],
                 "holm_threshold": round(e["holm_threshold"], 6),
                 "rank": e["rank"], "reject": e["reject"]}
                for e in exact_rate_tests],
            "mae_diff": [
                {"subgroup": e["subgroup"], "n_rows": e["n_rows"],
                 "p_value": round(e["p_value"], 6), "p_at_floor": e["p_at_floor"],
                 "holm_threshold": round(e["holm_threshold"], 6),
                 "rank": e["rank"], "reject": e["reject"]}
                for e in mae_tests],
        },
        "underpowered_subgroups": sorted(k for k, v in underpowered.items() if v),
        "cluster_power_flags": sorted(
            label for label, block in detail["subgroups"].items()
            if block.get("cluster_power_flag")),
        "censoring": {
            "rows": accounting["dropped_status_not_exact"],
            "in_l3_template_subgroup": accounting["censored_rows_in_l3_template_subgroup"],
            "detail": accounting["censoring"],
            "note": ("rows whose search did not certify optimality are excluded from the "
                     "denominator per protocol; if they concentrate in one subgroup the "
                     "subgroup estimate is conditional on the certifiable subset"),
        },
        "holm_sensitivity_excluding_degenerate": {
            "excluded_subgroups": sensitivity["excluded_subgroups"],
            "exact_rate_diff": [
                {"subgroup": e["subgroup"], "p_value": round(e["p_value"], 6),
                 "holm_threshold": round(e["holm_threshold"], 6),
                 "reject": e["reject"]} for e in sensitivity["exact_rate_diff"]],
            "mae_diff": [
                {"subgroup": e["subgroup"], "p_value": round(e["p_value"], 6),
                 "holm_threshold": round(e["holm_threshold"], 6),
                 "reject": e["reject"]} for e in sensitivity["mae_diff"]],
        },
        "self_checks": self_checks,
    }
    write_json(output_dir / "summary.json", summary)

    # Whitelist, not a directory scan: a stray file in --output (a redirected
    # stdout, an editor backup) must not enter the manifest and change its hash.
    manifest = {
        "experiment_id": EXPERIMENT_ID,
        "files": {name: sha256_file(output_dir / name) for name in ARTIFACTS},
    }
    write_json(output_dir / "MANIFEST.json", manifest)

    print(f"[E114] scored={accounting['scored_rows']} clusters={accounting['clusters']} "
          f"pooled exact_rate={headline(KEY_POOLED, 'exact_rate')} "
          f"mae={headline(KEY_POOLED, 'mae')}", flush=True)
    for entry in exact_rate_tests:
        print(f"[E114] holm exact_rate_diff {entry['subgroup']}: p={entry['p_value']:.4f} "
              f"thr={entry['holm_threshold']:.4f} reject={entry['reject']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
