"""NB-5 / E133 (round 32, W3 external): end-to-end depth validation on the 9
blocked L>=5 windows found by the round-31 census.

For each (circuit, width, start) in blocked_occurrences_l5.csv run the frozen
engine's horizon search under

  syntactic arm:   shipped _commutes (frozen baseline)
  semantic arm:    oracle commutation, exact or up to global phase (D1)

at the frozen budget (state_budget 20000, 30 s, rule_scope e44_core_v1),
horizons (2, 3).  Reports status / escape_depth / best_cost / measured_saving
on both arms, and whether the frozen E107 row matches the syntactic arm.
"""
from __future__ import annotations

import csv
import json
import sys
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
from semantic_oracle import OracleRefusal, gate_key, semantic_commutes  # noqa: E402
from experiments.e45_development_grid.run import RULE_LIBRARY  # noqa: E402
from experiments.e46_window_landscape.run import window_state  # noqa: E402

SOURCE = ROOT / "docs/review/science_boost/2026-12-15_w3_external/blocked_occurrences_l5.csv"
STATE_BUDGET = 20000
TIME_BUDGET = 30.0
HORIZONS = (2, 3)
RULE_SCOPE = "e44_core_v1"


def oracle_phase_commutes(left, right):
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


def main() -> int:
    rows = list(csv.DictReader(SOURCE.open(encoding="utf-8")))
    states, _ = e107.load_panel()
    by_name = {k.split("::", 1)[1]: v for k, v in states.items()}
    frozen = {}
    for r in csv.DictReader(
            (ROOT / "data/v18/e107_effect_size_law/window_effect.csv").open(encoding="utf-8")):
        frozen[(f"{r['panel']}::{r['circuit']}", int(r["window_width"]),
                int(r["window_start"]), int(r["horizon"]))] = r

    out = []
    for rec in rows:
        key = f"{rec['panel']}::{rec['circuit']}"
        state = by_name[rec["circuit"]]
        width, start = int(rec["window_width"]), int(rec["window_start"])
        win = window_state(state, start, width)
        arms = {}
        for arm, fn in (("syn", P._ORIGINAL_COMMUTES), ("sem", oracle_phase_commutes)):
            CL._commutes = fn
            try:
                res = CL.search_landscape_horizons_compact(
                    win, RULE_LIBRARY, HORIZONS, state_budget=STATE_BUDGET,
                    rule_scope=RULE_SCOPE, time_budget_seconds=TIME_BUDGET)
            finally:
                CL._commutes = P._ORIGINAL_COMMUTES
            arms[arm] = res
        for h in HORIZONS:
            s, m = arms["syn"][str(h)], arms["sem"][str(h)]
            f = frozen.get((key, width, start, h), {})
            sb, mb = s.get("best_cost"), m.get("best_cost")
            sbase, mbase = s.get("baseline_cost"), m.get("baseline_cost")
            out.append({
                "panel": rec["panel"], "circuit": rec["circuit"], "width": width,
                "start": start, "horizon": h, "rule_id": rec["rule_id"],
                "L": rec["L"], "positions": rec["positions"], "gaps": rec["gaps"],
                "H_prime": rec["H_prime"], "taxonomy_engine": rec["taxonomy_engine"],
                "syn_status": s.get("status"), "sem_status": m.get("status"),
                "syn_resource": s.get("resource_status"),
                "sem_resource": m.get("resource_status"),
                "syn_baseline": sbase, "sem_baseline": mbase,
                "syn_best": sb, "sem_best": mb,
                "syn_saving": None if None in (sbase, sb) else int(sbase) - int(sb),
                "sem_saving": None if None in (mbase, mb) else int(mbase) - int(mb),
                "syn_depth": s.get("escape_depth"), "sem_depth": m.get("escape_depth"),
                "frozen_status": f.get("actual_status"),
                "frozen_best": f.get("best_cost"),
                "frozen_depth": f.get("escape_depth"),
                "frozen_matches_syn": int(
                    f.get("actual_status") == s.get("status")
                    and str(f.get("best_cost")) == str(sb)),
                "best_differs": int(str(sb) != str(mb)),
                "depth_differs": int(str(s.get("escape_depth")) != str(m.get("escape_depth"))),
            })

    fields = list(out[0].keys())
    path = HERE / "e133_blocked_l5_depth.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in out:
            w.writerow({k: ("" if v is None else v) for k, v in r.items()})
    summary = {
        "windows": len(rows), "rows": len(out),
        "frozen_matches_syn": sum(r["frozen_matches_syn"] for r in out),
        "best_differs_rows": sum(r["best_differs"] for r in out),
        "depth_differs_rows": sum(r["depth_differs"] for r in out),
        "syn_exact_rows": sum(str(r["syn_status"]).startswith("EXACT") for r in out),
        "sem_exact_rows": sum(str(r["sem_status"]).startswith("EXACT") for r in out),
        "syn_truncated_rows": sum(not str(r["syn_status"]).startswith("EXACT") for r in out),
        "sem_truncated_rows": sum(not str(r["sem_status"]).startswith("EXACT") for r in out),
        "max_syn_depth": max((r["syn_depth"] for r in out if r["syn_depth"] not in ("", None)),
                             default=None),
        "max_sem_depth": max((r["sem_depth"] for r in out if r["sem_depth"] not in ("", None)),
                             default=None),
        "rows_syn_depth_gt_Hprime": sum(
            1 for r in out if r["syn_depth"] not in ("", None) and int(r["syn_depth"]) > int(r["H_prime"])),
        "note": "single circuit qasmbench::basis_trotter_n4, single rule; search runs no T-10 double-prime bound; engine states reported verbatim",
    }
    (HERE / "e133_blocked_l5_depth_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    for r in out:
        print(r["width"], r["start"], "h", r["horizon"], "| syn", r["syn_status"],
              r["syn_saving"], r["syn_depth"], "| sem", r["sem_status"],
              r["sem_saving"], r["sem_depth"], "| H'", r["H_prime"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
