"""Unified baseline census entrypoint.

Usage:
    python baselines/run_census.py --part suite
    python baselines/run_census.py --part engine
    python baselines/run_census.py --part circuits
    python baselines/run_census.py --part summarize
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", required=True, choices=["suite", "engine", "circuits", "summarize"])
    ap.add_argument("--workers", type=int, default=3, help="isolated subprocess workers for circuits part (default 3)")
    ap.add_argument("--budget", type=float, default=360.0, help="per-circuit total wall budget seconds for circuits part")
    args = ap.parse_args()

    if args.part == "suite":
        import sys
        sys.path.insert(0, str(ROOT))
        from baselines.build_suite import build_all
        entries = build_all()
        print(f"suite entries: {len(entries)}")
    elif args.part == "engine":
        import sys
        sys.path.insert(0, str(ROOT))
        from baselines.engine_baseline import run_engine_baselines
        out = run_engine_baselines()
        print(json.dumps({
            "states_expanded_per_sec": out["states_expanded_per_sec"],
            "win_loss_comparisons": {k: (v["W"], v["T"], v["L"]) for k, v in out["win_loss"]["comparisons"].items()},
        }, indent=2))
    elif args.part == "circuits":
        import sys
        sys.path.insert(0, str(ROOT))
        from baselines.run_circuits import run_circuits_census
        run_circuits_census(workers=args.workers, circuit_budget_s=args.budget)
    elif args.part == "summarize":
        import sys
        sys.path.insert(0, str(ROOT))
        from baselines.run_circuits import summarize_circuits
        s = summarize_circuits()
        print("summary written; logical common set:", s["logical_common4opt_ok_set_size"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
