"""E123c: append the curated must-cite rows to novelty_matrix.csv and rebuild MANIFEST."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w5_lit"

ROWS = [
    ("arxiv:1909.05270", "Exact and practical pattern matching for quantum circuit optimization",
     "2019-09-11", "adjacent", "no", "yes", "yes", "yes", "no", "no",
     "Lemma 2.3 gives the exact GLOBAL commutation-reachability predicate; boolean only, no move count. Tightens our hypothesis."),
    ("arxiv:2610.29095", "Fast Template Matching for Quantum Circuits Using Hypergraph",
     "2026-10-21", "adjacent", "no", "yes", "no", "yes", "no", "no",
     "Supernode = full commutational equivalence class, canonicity proved. Speed only. Strongest new baseline for DF-7 cross-check."),
    ("arxiv:2609.01762", "Synthesis of Compact and Expressive Quantum-Circuit Optimizations",
     "2026-09-01", "adjacent", "no", "no", "no", "no", "no", "yes",
     "L;S=S;R is an algebraic identity, not a commutation condition; never reorders gates. Rule-library axis only."),
    ("arxiv:2401.02091", "Termination of Rewriting on Reversible Boolean Circuits as a Free 3-Category Problem",
     "2024-01-04", "adjacent", "no", "no", "no", "no", "no", "yes",
     "Termination via 3-functor into Move; algebraic Toffoli rules, no commutation moves, no usable step bound."),
    ("arxiv:2503.03227", "SSR: A Swapping-Sweeping-and-Rewriting Optimizer for Quantum Circuit Transformation",
     "2025-03-05", "adjacent", "no", "yes", "no", "no", "no", "no",
     "Four fixed local SWAP/CNOT rules applied by genetic algorithm; no theorems, no step bound."),
    ("arxiv:2204.09033", "Quartz: Superoptimization of Quantum Circuits (Extended Version)",
     "2022-04-19", "adjacent", "no", "no", "no", "no", "no", "no",
     "(n,q)-complete ECC sets; subcircuit matching purely topological, no commutation moves."),
    ("arxiv:2501.14447", "Quantum Circuit Optimization by Graph Coloring",
     "2025-01-24", "adjacent", "no", "yes", "no", "no", "no", "no",
     "Reordering-only depth minimisation reduced to vertex colouring; objective is depth, not move count."),
    ("doi:AD1132217", "Commuting Compositions for Quantum Circuit Reduction",
     "2021-03-01", "adjacent", "no", "yes", "no", "no", "no", "no",
     "Enumerates 3-layer commuting compositions on 3-5 qubits; a census, not a move-count law."),
    ("arxiv:2607.20170", "Quantum Term Rewrite Systems: Applications to Complexity Analysis",
     "2026-07-22", "adjacent", "no", "no", "yes", "no", "no", "yes",
     "Termination certificates + reduction-length upper bounds; sequence length != single-match move count."),
    ("arxiv:2607.19059", "On the completeness of transformation rules in reversible logic synthesis",
     "2026-07-21", "adjacent", "no", "no", "no", "no", "no", "no",
     "Expressiveness completeness without ancilla; prerequisite for our claim, not a competitor."),
]


def main() -> None:
    path = OUT / "novelty_matrix.csv"
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        for row in ROWS:
            writer.writerow(row)

    manifest: dict[str, str] = {}
    for item in sorted(OUT.iterdir()):
        if item.name == "MANIFEST.json" or not item.is_file():
            continue
        manifest[item.name] = hashlib.sha256(item.read_bytes()).hexdigest()
    (OUT / "MANIFEST.json").write_text(
        json.dumps({"experiment": "E123", "files": manifest}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print("novelty_matrix data rows:", sum(1 for _ in path.open(encoding="utf-8")) - 1)
    print("manifest files:", len(manifest))


if __name__ == "__main__":
    main()
