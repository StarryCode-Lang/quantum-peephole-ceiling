"""Clean window-local certified search driver.

Searches contiguous windows of QASM benchmark circuits at fixed horizons and writes
protocol, per-window rows, and a deterministic summary to ``--out``.

Example:
    python experiments/run_window_landscape.py \
        --qasm-dir data/benchmarks/qasmbench_panel/instances \
        --widths 4,8 --horizons 2,3 --max-windows 12 --out runs/window_landscape_demo
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimisation.certified_landscape import search_landscape_horizons_compact  # noqa: E402
from src.window_search import (  # noqa: E402
    DEFAULT_RULE_SCOPE,
    load_qasm_state,
    neutral_prefix_closure,
    window_starts,
    window_state,
)


def _ensure_safe_out(root: Path, out: Path) -> Path:
    out = out.resolve()
    if out.is_relative_to(root / "data") or out.is_relative_to(root / "release"):
        raise SystemExit(f"refusing --out inside pinned data/release directories: {out}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qasm-dir", type=Path, default=ROOT / "data/benchmarks/qasmbench_panel/instances")
    parser.add_argument("--widths", default="4,8")
    parser.add_argument("--horizons", default="2,3")
    parser.add_argument("--max-windows", type=int, default=12, help="maximum windows per (circuit, width)")
    parser.add_argument("--rule-scope", default=DEFAULT_RULE_SCOPE)
    parser.add_argument("--rule-library", type=Path, default=None)
    parser.add_argument("--state-budget", type=int, default=20_000)
    parser.add_argument("--time-budget", type=float, default=10.0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    root = ROOT.resolve()
    out = _ensure_safe_out(root, args.out)
    qasm_dir = args.qasm_dir if args.qasm_dir.is_absolute() else (root / args.qasm_dir)
    qasm_files = sorted(qasm_dir.glob("*.qasm"))
    if not qasm_files:
        print(f"no .qasm files found in {qasm_dir}")
        return 2

    rules_path = (args.rule_library if args.rule_library else root / "data/rules/quartz_rule_library.json").resolve()
    widths = [int(w) for w in args.widths.split(",") if w.strip()]
    horizons = tuple(sorted({int(h) for h in args.horizons.split(",") if h.strip()}))
    max_h = max(horizons)

    protocol = {
        "experiment": "clean_window_landscape",
        "qasm_dir": str(qasm_dir),
        "circuit_count": len(qasm_files),
        "widths": widths,
        "horizons": list(horizons),
        "max_windows": args.max_windows,
        "rule_scope": args.rule_scope,
        "state_budget": args.state_budget,
        "time_budget_seconds_per_window": args.time_budget,
        "note": "Horizon search on syntactic commutation engine; exact local-optimum claims require EXACT_* status.",
    }

    rows: list[dict] = []
    out.mkdir(parents=True, exist_ok=True)
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8", newline="\n")

    for qasm_path in qasm_files:
        full_state, load_error = load_qasm_state(qasm_path)
        if full_state is None:
            continue
        size = len(full_state.gates)
        for width in widths:
            for start in window_starts(size, width, max_windows=max(1, args.max_windows)):
                wstate = window_state(full_state, start, width)
                found = search_landscape_horizons_compact(
                    wstate,
                    rules_path,
                    horizons,
                    state_budget=args.state_budget,
                    rule_scope=args.rule_scope,
                    time_budget_seconds=args.time_budget,
                )[str(max_h)]
                pred, _path = neutral_prefix_closure(wstate, max_h, rules_path, args.rule_scope)
                baseline = found.get("baseline_cost")
                best = found.get("best_cost")
                measured = (int(baseline) - int(best)) if baseline is not None and best is not None else ""
                rows.append(
                    {
                        "circuit": qasm_path.stem,
                        "size": size,
                        "width": width,
                        "start": start,
                        "horizon": max_h,
                        "status": str(found.get("status", "")),
                        "measured_saving": measured,
                        "closure_pred_saving": pred,
                    }
                )

    csv_path = out / "window_landscape_results.csv"
    fields = ["circuit", "size", "width", "start", "horizon", "status", "measured_saving", "closure_pred_saving"]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    numeric = [r for r in rows if r["measured_saving"] != ""]
    escapes = sum(1 for r in numeric if int(r["measured_saving"]) > 0)
    summary = {
        "row_count": len(rows),
        "evaluated_numeric_rows": len(numeric),
        "circuits_with_rows": len({r["circuit"] for r in rows}),
        "escape_rows": escapes,
        "escape_rate_among_numeric": (escapes / len(numeric)) if numeric else 0.0,
        "predictor_overprediction_rows": sum(
            1 for r in numeric if int(r["closure_pred_saving"]) > int(r["measured_saving"])
        ),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
