"""Listing-model sensitivity comparison (LBL vs WCL) on a clean flat greedy engine.

Scope reminder: listing-order sensitivity is a property of flat prototype greedy
scanners such as ``GreedyGateCancellation``. Production compiler pass stacks were
measured separately and showed 0/126 reordering sensitivity in the audited panels
(see ``docs/analysis/compiler_listing_audit.md``).

Example:
    python experiments/run_listing_sensitivity.py --limit 12 --out runs/listing_demo
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from qiskit import qasm2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.circuits import real_benchmarks as rb  # noqa: E402
from src.optimisation.phase1.greedy import GreedyGateCancellation  # noqa: E402


def _count_2q(circuit) -> int:
    return sum(1 for g in circuit.data if len(g.qubits) == 2)


def _safe_out(root: Path, out: Path) -> Path:
    out = out.resolve()
    if out.is_relative_to(root / "data") or out.is_relative_to(root / "release"):
        raise SystemExit(f"refusing --out inside pinned data/release directories: {out}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qasm-dir", type=Path, default=ROOT / "data/benchmarks/qasmbench_panel/instances")
    parser.add_argument("--limit", type=int, default=12, help="max circuits per source (makers and QASM panel)")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    root = ROOT.resolve()
    out = _safe_out(root, args.out)
    out.mkdir(parents=True, exist_ok=True)

    circuits: list[tuple[str, str, object]] = []
    makers = [
        ("qft_4", rb.make_qft(4)),
        ("bernstein_vazirani_5", rb.make_bernstein_vazirani(5, seed=7)),
        ("hardware_efficient_5", rb.make_hardware_efficient(5, layers=3, seed=7)),
        ("qaoa_line_5", rb.make_qaoa_line(5, reps=2, seed=7)),
        ("grover_3", rb.make_grover(3, seed=7)),
        ("iqp_5", rb.make_iqp(5, depth=3, seed=7)),
        ("quantum_walk_5", rb.make_quantum_walk(5, steps=3, seed=7)),
        ("parameterized_ansatz_5", rb.make_parameterized_ansatz(5, reps=2, seed=7)),
    ]
    for name, circ in makers[: max(0, args.limit)]:
        circuits.append(("maker_suite", name, circ))

    qasm_dir = args.qasm_dir if args.qasm_dir.is_absolute() else (root / args.qasm_dir)
    for path in sorted(qasm_dir.glob("*.qasm"))[: max(0, args.limit)]:
        try:
            circ = qasm2.loads(path.read_text(encoding="utf-8"))
            circuits.append(("qasm_panel", path.stem, circ))
        except Exception:
            continue

    protocol = {
        "experiment": "clean_listing_sensitivity",
        "arms": ["lbl", "wcl"],
        "optimizer": "GreedyGateCancellation (wire_traversal=False vs True)",
        "circuit_count": len(circuits),
        "scope": "Flat prototype greedy scanner; not a claim about production compiler pass stacks.",
    }
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8", newline="\n")

    optimizers = {
        "lbl": GreedyGateCancellation(wire_traversal=False, enable_numeric_commutation=True),
        "wcl": GreedyGateCancellation(wire_traversal=True, enable_numeric_commutation=True),
    }
    rows: list[dict] = []
    for source, name, circuit in circuits:
        orig_2q = _count_2q(circuit)
        for arm, opt in optimizers.items():
            result = opt.optimize(circuit, target=circuit)
            rows.append(
                {
                    "source": source,
                    "circuit": name,
                    "arm": arm,
                    "qubits": circuit.num_qubits,
                    "original_gates": circuit.size(),
                    "optimized_gates": result.optimized_size,
                    "gate_reduction": result.reduction,
                    "original_2q_gates": orig_2q,
                    "optimized_2q_gates": _count_2q(result.optimized_circuit),
                    "fidelity": round(float(result.fidelity), 10),
                    "success": bool(result.success),
                }
            )

    fields = list(rows[0].keys()) if rows else [
        "source", "circuit", "arm", "qubits", "original_gates", "optimized_gates",
        "gate_reduction", "original_2q_gates", "optimized_2q_gates", "fidelity", "success",
    ]
    with (out / "listing_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    lbl_map = {(r["source"], r["circuit"]): r for r in rows if r["arm"] == "lbl"}
    wcl_map = {(r["source"], r["circuit"]): r for r in rows if r["arm"] == "wcl"}
    diffs = [k for k in lbl_map if lbl_map[k]["optimized_gates"] != wcl_map[k]["optimized_gates"]]
    summary = {
        "circuits_compared": len(lbl_map),
        "circuits_with_gate_count_difference": len(diffs),
        "mean_gate_reduction_lbl": sum(r["gate_reduction"] for r in lbl_map.values()) / len(lbl_map) if lbl_map else 0.0,
        "mean_gate_reduction_wcl": sum(r["gate_reduction"] for r in wcl_map.values()) / len(wcl_map) if wcl_map else 0.0,
        "scope": protocol["scope"],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
