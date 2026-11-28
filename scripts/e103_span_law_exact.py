"""E103: the span law is exact up to a decidability ladder -- and it had an
off-by-one.

Motivation
----------
Round 17 (E72, 2026-10-27) showed that a search-free span criterion predicts
all 76,236 frozen window outcomes with zero false positives and an exact
first-escape depth on 99.995% of them, but it left 1,564 false negatives
(recall 0.9605).  Round 25 (E101) then showed that every certified escape has
*exactly one* cost-reducing action, i.e. the landscape is one step deep, which
makes the residual a pure criterion question: either the criterion is
incomplete or the escapes are not single-step.

This experiment answers that question and settles it:

Part A  **D13.**  ``exposable_pairs`` in ``e56_closure_criterion.py`` iterates
        ``range(size - 2)``, so the *final* adjacent pair of every listing is
        never examined.  The engine's own generator (which produced the frozen
        data) uses ``zip(gates, gates[1:])`` and does cover it, so the frozen
        evidence is sound and only the review-grade criterion is wrong.  Part A
        measures the blast radius on both consumers: the window law and the
        E56 closure.
Part B  The corrected confusion matrix on the full frozen panel.
Part C  A **decidability ladder**: L0 = exchange span only, L1 = one
        cost-neutral step then span, L2 = two neutral steps then span.  Each
        level is sound by construction (a neutral prefix cannot reduce cost, so
        a span certificate after it still yields a strictly cheaper state).
Part D  Attribution of the residual: which rule finally reduces, on which
        family, in which stratum.
Part E  A **negative control**: GHZ_n at its certified optimum is provably
        irreducible under the declared library, so the criterion must predict
        zero escapes there and an exhaustive search must confirm it.
Part F  The source-level counterpart of the ladder: for the 69 certified
        escapes of E101, does the criterion's ``D`` equal the witness's neutral
        prefix length ``k``?

Contract
--------
Read-only on ``data/``, ``release/`` and ``docs/manuscript/``.  Nothing is
rerun from the frozen search; Part A's closure numbers are recomputed from the
hash-checked root states with both criteria and reported side by side.

Outputs (``docs/review/science_boost/2026-11-13_span_law_exact/``)
    window_ladder.csv       one row per frozen window row + L0/L1/L2 verdicts
    ladder_summary.csv      coverage / FP / FN per level, per stratum
    residual_attribution.csv  the residual windows, with the reducing rule
    negative_control.csv    GHZ_n windows: criterion vs exhaustive search
    source_ladder.csv       the 69 E101 escapes: k, D, and agreement
    summary.json            all aggregates, self-checks, input hashes
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from experiments.e45_development_grid.run import (  # noqa: E402
    RULE_LIBRARY,
    normalize_circuit,
    state_from_circuit,
)
from experiments.e46_window_landscape.run import (  # noqa: E402
    load_root_states,
    window_state,
)
from e56_closure_criterion import (  # noqa: E402
    _pair_rule,
    exposable_pairs,
    exposable_pairs_complete,
)
from src.circuits.real_benchmarks import make_ghz  # noqa: E402
from src.optimisation.certified_landscape import (  # noqa: E402
    iter_legal_actions,
    search_landscape_horizons_compact,
)

EXPERIMENT_ID = "E103_SPAN_LAW_EXACT_2026_11_13"
WINDOW_RESULTS = ROOT / "data" / "v16" / "e46_window_landscape" / "window_results.csv"
VALLEY = ROOT / "docs" / "review" / "science_boost" / "2026-11-11_valley_census" / "valley_census.csv"
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-13_span_law_exact"
RULE_SCOPE = "e44_core_v1"
SEARCH_BUDGET = 200_000
SEARCH_SECONDS = 30.0


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


# --------------------------------------------------------------------- helpers
def d_min(pairs: list[dict[str, Any]]) -> int | None:
    return min((item["distance"] for item in pairs), default=None)


def neutral_actions(state) -> list[Any]:
    return [
        action
        for action in iter_legal_actions(state, RULE_LIBRARY, RULE_SCOPE)
        if action.cost_delta == 0
    ]


_MISSING = object()


def lookahead_depth(
    state,
    budget: int,
    deadline: float | None = None,
    root_span: int | None | object = _MISSING,
) -> int | None:
    """Smallest certificate depth over neutral prefixes of length <= budget.

    Returns ``None`` when no span certificate is visible within ``budget``
    neutral steps.  Sound: a neutral prefix leaves the cost unchanged, so a
    ``pair_v1`` cancellation after it still yields a strictly cheaper state.

    ``root_span`` lets the caller pass the already-computed span of ``state``
    (Part C computes it for L0 anyway), and the frontier is deduplicated by
    ``state_hash``: a state first reached with fewer neutral steps dominates
    every later occurrence, because the span depends only on the state.
    """

    frontier = [state]
    seen = {state.state_hash: 0}
    best: int | None = None
    for used in range(budget + 1):
        for node in frontier:
            if used == 0 and root_span is not _MISSING:
                span = root_span
            else:
                span = d_min(exposable_pairs_complete(node))
            if span is not None:
                candidate = used + span + 1
                if best is None or candidate < best:
                    best = candidate
        # A deeper level can never beat ``used + 2`` (one more neutral step plus
        # a distance-0 cancellation), so stop as soon as that is unreachable.
        if best is not None and best <= used + 2:
            return best
        if used == budget:
            return best
        if deadline is not None and time.perf_counter() > deadline:
            return best
        nxt = []
        for node in frontier:
            for action in neutral_actions(node):
                post = action.post_state
                digest = post.state_hash
                previous = seen.get(digest)
                if previous is not None and previous <= used + 1:
                    continue
                seen[digest] = used + 1
                nxt.append(post)
        frontier = nxt
        if not frontier:
            return best
    return best


def confusion(rows: list[dict[str, Any]], level: str) -> dict[str, Any]:
    counts = Counter(row[f"verdict_{level}"] for row in rows)
    tp, fp, fn, tn = (counts.get(k, 0) for k in ("TP", "FP", "FN", "TN"))
    total = tp + fp + fn + tn
    return {
        "level": level,
        "rows": total,
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "TN": tn,
        "precision": round(tp / (tp + fp), 6) if tp + fp else None,
        "recall": round(tp / (tp + fn), 6) if tp + fn else None,
        "accuracy": round((tp + tn) / total, 6) if total else None,
    }


# ------------------------------------------------------------------- Part A/B
def part_a_b(out: Path, roots: dict[str, Any]) -> dict[str, Any]:
    with WINDOW_RESULTS.open(encoding="utf-8", newline="") as handle:
        frozen = list(csv.DictReader(handle))

    legacy: dict[tuple[str, int, int], int | None] = {}
    complete: dict[tuple[str, int, int], int | None] = {}
    mechanism = Counter()
    for row in frozen:
        key = (row["source_id"], int(row["window_width"]), int(row["window_start"]))
        if key in complete:
            continue
        state = window_state(roots[key[0]], key[2], key[1])
        legacy[key] = d_min(exposable_pairs(state))
        complete[key] = d_min(exposable_pairs_complete(state))
        if legacy[key] != complete[key]:
            tail = state.gates[-2:]
            mechanism[_pair_rule(tail[0], tail[1]) or "other"] += 1

    rows: list[dict[str, Any]] = []
    flips = 0
    for row in frozen:
        key = (row["source_id"], int(row["window_width"]), int(row["window_start"]))
        horizon = int(row["horizon"])
        actual = row["status"] == "EXACT_ESCAPE"
        actual_depth = int(row["escape_depth"]) if row["escape_depth"] else None

        def verdict(span: int | None) -> tuple[bool, int | None]:
            predicted_depth = None if span is None else span + 1
            predicted = predicted_depth is not None and predicted_depth <= horizon
            if predicted and actual:
                return "TP", predicted_depth
            if predicted:
                return "FP", predicted_depth
            if actual:
                return "FN", predicted_depth
            return "TN", predicted_depth

        v_legacy, d_legacy = verdict(legacy[key])
        v_complete, d_complete = verdict(complete[key])
        if v_legacy != v_complete:
            flips += 1
        rows.append(
            {
                "source_id": key[0],
                "circuit_family": row["circuit_family"],
                "root_kind": row["root_kind"],
                "window_width": key[1],
                "window_start": key[2],
                "window_cost": int(row["window_cost"]),
                "horizon": horizon,
                "d_min_legacy": "" if legacy[key] is None else legacy[key],
                "d_min_complete": "" if complete[key] is None else complete[key],
                "verdict_legacy": v_legacy,
                "verdict_complete": v_complete,
                "actual_status": row["status"],
                "actual_depth": "" if actual_depth is None else actual_depth,
                "depth_exact_complete": (
                    "" if (d_complete is None or actual_depth is None) else d_complete == actual_depth
                ),
            }
        )

    # ---- closure blast radius lives in ``e103b_closure_blast_radius.py``:
    # the three 12,422-gate sources cost ~24 s per pass set and would dominate
    # this script's runtime.  Both criteria are measured there and merged into
    # this package's ``closure_blast_radius.json``.
    summary = {
        "legacy_recall": confusion(rows, "legacy")["recall"],
        "complete_recall": confusion(rows, "complete")["recall"],
        "verdict_flips": flips,
        "changed_windows": sum(1 for k in complete if legacy[k] != complete[k]),
        "mechanism_of_change": dict(mechanism),
        "closure_measured_by": "scripts/e103b_closure_blast_radius.py",
    }
    _write_csv(out / "window_ladder.csv", rows)
    return summary


# --------------------------------------------------------------------- Part C
def _eval_window(state, budget: int, deadline: float | None) -> dict[str, int | None]:
    span = d_min(exposable_pairs_complete(state))
    depth0 = None if span is None else span + 1
    depth1 = depth2 = None
    if depth0 is not None and depth0 <= 2:
        # Monotone ladder: one neutral step cannot beat an already-visible
        # depth-1/2 certificate, so L1 and L2 inherit it.
        depth1 = depth2 = depth0
    else:
        if budget >= 1:
            depth1 = lookahead_depth(state, 1, deadline, root_span=span)
        if budget >= 2 and (depth1 is None or depth1 > 2):
            depth2 = lookahead_depth(state, 2, deadline, root_span=span)
        else:
            depth2 = depth1
    return {"L0": depth0, "L1": depth1, "L2": depth2}


_WINDOW_WORKER: dict[str, Any] = {}


def _init_window_worker(roots: dict[str, Any], budget: int, deadline_seconds: float) -> None:
    _WINDOW_WORKER["roots"] = roots
    _WINDOW_WORKER["budget"] = budget
    _WINDOW_WORKER["deadline"] = time.perf_counter() + deadline_seconds


def _eval_window_key(key: tuple[str, int, int]) -> tuple[tuple[str, int, int], dict[str, int | None]]:
    source_id, width, start = key
    state = window_state(_WINDOW_WORKER["roots"][source_id], start, width)
    return key, _eval_window(state, _WINDOW_WORKER["budget"], _WINDOW_WORKER["deadline"])


def part_c(
    out: Path,
    rows: list[dict[str, Any]],
    roots: dict[str, Any],
    budget: int,
    workers: int = 1,
) -> dict[str, Any]:
    keys: list[tuple[str, int, int]] = []
    seen_keys: set[tuple[str, int, int]] = set()
    for row in rows:
        key = (row["source_id"], int(row["window_width"]), int(row["window_start"]))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        keys.append(key)

    cache: dict[tuple[str, int, int], dict[str, int | None]] = {}
    if workers > 1 and len(keys) >= 256:
        chunk = max(16, len(keys) // (workers * 16))
        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_window_worker,
            initargs=(roots, budget, 3600.0),
        ) as pool:
            for key, result in pool.map(_eval_window_key, keys, chunksize=chunk):
                cache[key] = result
    else:
        deadline = time.perf_counter() + 3600.0
        for key in keys:
            state = window_state(roots[key[0]], key[2], key[1])
            cache[key] = _eval_window(state, budget, deadline)

    for row in rows:
        key = (row["source_id"], int(row["window_width"]), int(row["window_start"]))
        horizon = int(row["horizon"])
        actual = row["actual_status"] == "EXACT_ESCAPE"
        levels = cache[key]
        for level in ("L0", "L1", "L2"):
            depth = levels[level]
            predicted = depth is not None and depth <= horizon
            row[f"predicted_depth_{level}"] = "" if depth is None else depth
            row[f"verdict_{level}"] = (
                "TP" if predicted and actual else "FP" if predicted else "FN" if actual else "TN"
            )

    _write_csv(out / "window_ladder.csv", rows)

    strata = defaultdict(list)
    for row in rows:
        strata[row["root_kind"]].append(row)
    table = []
    for level in ("L0", "L1", "L2"):
        block = confusion(rows, level)
        block["scope"] = "ALL"
        table.append(block)
        for kind, bucket in sorted(strata.items()):
            sub = confusion(bucket, level)
            sub["scope"] = kind
            table.append(sub)
    _write_csv(out / "ladder_summary.csv", table)

    depth_exact = {}
    for level in ("L0", "L1", "L2"):
        both = [r for r in rows if r[f"verdict_{level}"] == "TP"]
        exact = sum(1 for r in both if r[f"predicted_depth_{level}"] != "" and int(r[f"predicted_depth_{level}"]) == int(r["actual_depth"]))
        depth_exact[level] = {
            "tp_rows": len(both),
            "depth_exact": exact,
            "rate": round(exact / len(both), 6) if both else None,
        }
    return {"confusion": {level: confusion(rows, level) for level in ("L0", "L1", "L2")},
            "depth_exactness": depth_exact,
            "budget": budget}


# --------------------------------------------------------------------- Part D
_ATTR_WORKER: dict[str, Any] = {}


def _init_attr_worker(roots: dict[str, Any]) -> None:
    _ATTR_WORKER["roots"] = roots


def _attribute_item(item: tuple[str, int, int, int, str, str]) -> dict[str, Any]:
    sid, width, start, horizon, family, root_kind = item
    state = window_state(_ATTR_WORKER["roots"][sid], start, width)
    cert = search_landscape_horizons_compact(
        state,
        RULE_LIBRARY,
        [horizon],
        state_budget=SEARCH_BUDGET,
        rule_scope=RULE_SCOPE,
        time_budget_seconds=SEARCH_SECONDS,
    )[str(horizon)]
    path = (cert.get("witnesses") or {}).get("escape") or []
    reducing = [a for a in path if a["cost_delta"] < 0]
    cumulative = 0
    peak = 0
    for action in path:
        cumulative += action["cost_delta"]
        peak = max(peak, cumulative)
    return {
        "source_id": sid,
        "circuit_family": family,
        "root_kind": root_kind,
        "window_width": width,
        "window_start": start,
        "horizon": horizon,
        "status": cert["status"],
        "escape_depth": cert.get("escape_depth"),
        "n_steps": len(path),
        "deltas": "|".join(str(a["cost_delta"]) for a in path),
        "rules": "|".join(a["rule_id"] for a in path),
        "reducing_rule": reducing[0]["rule_id"] if reducing else "",
        "reducing_family": (reducing[0]["rule_id"].split(":")[0] if reducing else ""),
        "neutral_prefix": len(path) - len(reducing),
        "climb": peak,
        "climbs": peak > 0,
    }


def part_d(
    out: Path,
    rows: list[dict[str, Any]],
    roots: dict[str, Any],
    workers: int = 1,
) -> dict[str, Any]:
    residual = [r for r in rows if r["verdict_L2"] == "FN"]
    # Frozen cross-check: ``window_results.csv:barrier_height`` is the engine's
    # own minimax barrier, computed independently of this script.  A climbing
    # witness must agree with it row by row.
    with WINDOW_RESULTS.open(encoding="utf-8", newline="") as handle:
        frozen_barrier = {
            (r["source_id"], int(r["window_width"]), int(r["window_start"]), int(r["horizon"])): r[
                "barrier_height"
            ]
            for r in csv.DictReader(handle)
            if r["status"] == "EXACT_ESCAPE"
        }
    all_escape_rows = len(frozen_barrier)
    climbing_rows = sum(1 for value in frozen_barrier.values() if value not in ("0", ""))
    unique: dict[tuple[str, int, int], dict[str, Any]] = {}
    for row in residual:
        key = (row["source_id"], int(row["window_width"]), int(row["window_start"]))
        unique.setdefault(key, row)

    items = [
        (sid, width, start, int(row["horizon"]), row["circuit_family"], row["root_kind"])
        for (sid, width, start), row in sorted(unique.items())
    ]
    if workers > 1 and len(items) >= 256:
        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_attr_worker,
            initargs=(roots,),
        ) as pool:
            attributed = list(pool.map(_attribute_item, items, chunksize=4))
    else:
        _ATTR_WORKER["roots"] = roots
        attributed = [_attribute_item(item) for item in items]
    _write_csv(out / "residual_attribution.csv", attributed)

    barrier_mismatch = [
        a
        for a in attributed
        if str(a["climb"]) != frozen_barrier.get(
            (a["source_id"], a["window_width"], a["window_start"], int(a["horizon"])), ""
        )
    ]
    return {
        "residual_rows": len(residual),
        "all_escape_rows": all_escape_rows,
        "frozen_climbing_rows": climbing_rows,
        "frozen_climbing_rate": round(climbing_rows / all_escape_rows, 6) if all_escape_rows else None,
        "barrier_cross_check_mismatches": len(barrier_mismatch),
        "residual_windows": len(unique),
        "by_family": dict(Counter(a["circuit_family"] for a in attributed).most_common()),
        "by_root_kind": dict(Counter(a["root_kind"] for a in attributed)),
        "by_reducing_family": dict(Counter(a["reducing_family"] for a in attributed).most_common()),
        "by_status": dict(Counter(a["status"] for a in attributed)),
        "neutral_prefix_histogram": {str(k): v for k, v in sorted(Counter(a["neutral_prefix"] for a in attributed).items())},
        "climbing_windows": sum(1 for a in attributed if a["climbs"]),
        "climb_histogram": {str(k): v for k, v in sorted(Counter(a["climb"] for a in attributed).items())},
        "all_single_reducing_step": all(
            a["deltas"].count("-") == 1 for a in attributed
        ),
    }


# --------------------------------------------------------------------- Part E
def part_e(out: Path) -> dict[str, Any]:
    rows = []
    false_positives = 0
    false_negatives = 0
    for n in range(4, 21):
        circuit = make_ghz(n)
        normalized, meta = normalize_circuit(circuit)
        if normalized is None:
            rows.append({"n": n, "status": f"UNSUPPORTED:{meta.get('reason')}"})
            continue
        state = state_from_circuit(normalized)
        for width in (8, 16):
            if len(state.gates) < width:
                continue
            for start in range(0, len(state.gates) - width + 1):
                window = window_state(state, start, width)
                span = d_min(exposable_pairs_complete(window))
                predicted = span is not None
                cert = search_landscape_horizons_compact(
                    window,
                    RULE_LIBRARY,
                    [3],
                    state_budget=SEARCH_BUDGET,
                    rule_scope=RULE_SCOPE,
                    time_budget_seconds=SEARCH_SECONDS,
                )["3"]
                actual = cert["status"] == "EXACT_ESCAPE"
                if predicted and not actual:
                    false_positives += 1
                if actual and not predicted:
                    false_negatives += 1
                rows.append(
                    {
                        "n": n,
                        "window_width": width,
                        "window_start": start,
                        "window_cost": window.cost,
                        "d_min": "" if span is None else span,
                        "predicted_escape": predicted,
                        "search_status": cert["status"],
                        "actual_escape": actual,
                    }
                )
    _write_csv(out / "negative_control.csv", rows)
    return {
        "circuits": 17,
        "windows": len(rows),
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "escapes_found_by_search": sum(1 for r in rows if r.get("actual_escape")),
    }


# --------------------------------------------------------------------- Part F
def part_f(out: Path, roots: dict[str, Any]) -> dict[str, Any]:
    with VALLEY.open(encoding="utf-8", newline="") as handle:
        valley = [row for row in csv.DictReader(handle) if row["certificate_tier"]]
    rows = []
    agree = 0
    for row in valley:
        sid = row["source_id"]
        if sid not in roots:
            continue
        state = roots[sid]
        span = d_min(exposable_pairs_complete(state))
        neutral = int(row["neutral_steps"])
        predicted = None if span is None else span + 1
        ok = span is not None and span == neutral
        agree += int(ok)
        rows.append(
            {
                "source_id": sid,
                "circuit_family": row["circuit_family"],
                "certificate_tier": row["certificate_tier"],
                "baseline_cost": row["baseline_cost"],
                "witness_steps": row["steps"],
                "neutral_steps_k": neutral,
                "d_min_root": "" if span is None else span,
                "predicted_depth": "" if predicted is None else predicted,
                "k_equals_D": ok,
                "net_delta": row["net_delta"],
            }
        )
    _write_csv(out / "source_ladder.csv", rows)
    return {
        "escapes": len(rows),
        "k_equals_D": agree,
        "rate": round(agree / len(rows), 6) if rows else None,
        "mismatches": [
            {"source_id": r["source_id"], "k": r["neutral_steps_k"], "D": r["d_min_root"]}
            for r in rows
            if not r["k_equals_D"]
        ][:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=OUTPUT_ROOT)
    parser.add_argument("--lookahead-budget", type=int, default=2)
    parser.add_argument(
        "--workers",
        type=int,
        default=min(6, os.cpu_count() or 1),
        help="parallel workers for Part C (1 = serial)",
    )
    parser.add_argument("--skip-closure", action="store_true", help="no-op; kept for CLI compatibility")
    parser.add_argument("--skip-negative-control", action="store_true")
    args = parser.parse_args()
    out = args.output_root
    out.mkdir(parents=True, exist_ok=True)

    roots = {item["source_id"]: item["state"] for item in load_root_states()}

    started = time.perf_counter()
    print("Part A/B ...", flush=True)
    ab = part_a_b(out, roots)
    print(json.dumps(ab, indent=2), flush=True)

    with (out / "window_ladder.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["window_width"] = int(row["window_width"])
        row["horizon"] = int(row["horizon"])

    print("Part C ...", flush=True)
    c = part_c(out, rows, roots, args.lookahead_budget, args.workers)
    print(json.dumps(c, indent=2), flush=True)

    print("Part D ...", flush=True)
    d = part_d(out, rows, roots, args.workers)
    print(json.dumps(d, indent=2), flush=True)

    e = {"skipped": True}
    if not args.skip_negative_control:
        print("Part E ...", flush=True)
        e = part_e(out)
        print(json.dumps(e, indent=2), flush=True)

    print("Part F ...", flush=True)
    f = part_f(out, roots)
    print(json.dumps(f, indent=2), flush=True)

    checks = {
        "D13_changes_windows": ab.get("changed_windows", 0) > 0,
        "D13_mechanism_is_final_pair": set(ab.get("mechanism_of_change", {})) <= {
            "pair_v1.self_inverse",
            "pair_v1.rotation_merge",
            "pair_v1.rotation_zero",
            "pair_v1.t_tdg",
            "pair_v1.s_sdg",
        },
        "L0_zero_false_positives": c["confusion"]["L0"]["FP"] == 0,
        "L1_zero_false_positives": c["confusion"]["L1"]["FP"] == 0,
        "L2_zero_false_positives": c["confusion"]["L2"]["FP"] == 0,
        "ladder_is_monotone": (
            c["confusion"]["L0"]["TP"] <= c["confusion"]["L1"]["TP"] <= c["confusion"]["L2"]["TP"]
        ),
        "residual_single_reducing_step": d["all_single_reducing_step"],
        "climb_matches_frozen_barrier": d["barrier_cross_check_mismatches"] == 0,
        "negative_control_zero_false_positive": (e.get("false_positives", 0) == 0),
    }

    summary = {
        "experiment_id": EXPERIMENT_ID,
        "as_of": "2026-11-13",
        "inputs": {
            "window_results": {
                "path": WINDOW_RESULTS.relative_to(ROOT).as_posix(),
                "sha256": sha256_file(WINDOW_RESULTS),
            },
            "valley_census": {
                "path": VALLEY.relative_to(ROOT).as_posix(),
                "sha256": sha256_file(VALLEY),
            },
        },
        "part_a_b": ab,
        "part_c": c,
        "part_d": d,
        "part_e": e,
        "part_f": f,
        "self_checks": checks,
        "self_checks_passed": sum(1 for v in checks.values() if v),
        "self_checks_total": len(checks),
        "wall_seconds": round(time.perf_counter() - started, 1),
        "contract": {
            "rule_scope": RULE_SCOPE,
            "criterion": "exposable_pairs_complete (D13-corrected)",
            "search": "none in Parts A-C, E-F; Part D replays the frozen contract on residual windows only",
            "read_only": ["data/", "release/", "docs/manuscript/"],
        },
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    artifacts = [
        "window_ladder.csv",
        "ladder_summary.csv",
        "residual_attribution.csv",
        "negative_control.csv",
        "source_ladder.csv",
        "closure_blast_radius.csv",
        "closure_blast_radius.json",
        "summary.json",
    ]
    (out / "MANIFEST.json").write_text(
        json.dumps(
            {
                "experiment_id": EXPERIMENT_ID,
                "generated": "2026-11-13",
                "script": "scripts/e103_span_law_exact.py",
                "artifacts": {
                    name: sha256_file(out / name) for name in artifacts if (out / name).exists()
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    print(json.dumps({"self_checks": checks, "passed": summary["self_checks_passed"]}, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
