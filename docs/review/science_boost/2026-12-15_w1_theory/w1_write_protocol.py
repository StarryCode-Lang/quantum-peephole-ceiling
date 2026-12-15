"""Round 31 / W1-theory: write protocol.json BEFORE any confirmatory computation.

Run this first; its sha256 is recorded in protocol.json.sha256.txt and is cited by
summary.json.  No search, no oracle, no engine call happens in this file.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w1_theory"

PROTOCOL = {
    "experiment_id": "W1_THEORY_THREEWAY_CROSSVALIDATION_2026_12_15",
    "round": 31,
    "agent": "w1-theory",
    "task_a_three_way_cross_validation": {
        "question": (
            "On a common instance set, does the exchange-only contiguity decision agree "
            "across three independently implemented reachability criteria?"
        ),
        "instance_definition": (
            "A listing of concrete gates over a fixed qubit count plus the index set of "
            "the marked pattern gates.  The decision is: does there exist an ordering of "
            "the same gates, reachable from the initial ordering by repeatedly swapping "
            "two ADJACENT gates that commute, in which the marked pattern occupies "
            "contiguous positions?"
        ),
        "criteria": {
            "DF-7": {
                "source": "this project; matrix oracle",
                "implementation": (
                    "BFS over orderings; an adjacent transposition is legal iff the two "
                    "exact unitaries (qiskit.quantum_info.Operator) commute to atol 1e-12. "
                    "No engine action enumeration is used."
                ),
                "outputs": ["reachable_strict", "reachable_weak", "min_swaps", "orderings_explored"],
            },
            "ITEN-2.3": {
                "source": (
                    "Iten, Moyard, Mista, Colbeck, Renner, 'Introduction to quantum circuit "
                    "optimization', arXiv:1909.05270 / ACM TQC 3(1) 2022, DOI:10.1145/3498325, "
                    "Lemma 2.3: [i,j]_C = 0  <=>  G_j not in Succ(G_i, G)."
                ),
                "implementation": (
                    "INDEPENDENT RE-IMPLEMENTATION.  Normalise the listing into a DAG in which "
                    "an edge i->j (i<j) is added ONLY for pairs whose exact unitaries do NOT "
                    "commute (semantic, matrix-decided; the engine's syntactic _commutes is "
                    "NOT used).  Succ is the transitive closure (DFS per source).  The Lemma "
                    "predicate is then evaluated pairwise and the contiguity decision is made "
                    "by enumerating the linear extensions of the closure."
                ),
                "outputs": ["reachable_strict", "reachable_weak", "linear_extensions_tested",
                            "n_dag_edges", "n_closure_pairs"],
            },
            "HG-HONG": {
                "source": (
                    "Hong et al., arXiv:2610.29095 / DAC'26, DOI:10.1145/3770743.3804087: "
                    "collapse commuting gates into hypernodes and match templates on the "
                    "resulting hypergraph."
                ),
                "implementation": (
                    "SELF-IMPLEMENTED MINIMAL STAND-IN -- the public reference implementation "
                    "was NOT obtained within this round's budget.  This is NOT the Hong et al. "
                    "code and must not be cited as such.  Hypernodes are the maximal cliques "
                    "of the semantic commutation graph (brute force, n <= 8).  The dependency "
                    "relation is computed by Floyd-Warshall (a different closure algorithm from "
                    "ITEN-2.3's DFS).  The template match is the order-convexity / trapped-gate "
                    "test: the pattern is matchable iff no non-pattern gate z has a pattern gate "
                    "forced before it AND a pattern gate forced after it."
                ),
                "outputs": ["reachable", "n_hypernodes", "trapped_gates"],
            },
        },
        "instance_families": {
            "MIN": (
                "synthetic minimal counterexample family, 3-4 qubits, pattern "
                "H(0) X(1) X(2) H(0) (L=4, gaps=(0,1,0), H'=3) with fillers Z(0), X(0), "
                "rz(0,0.37), h(1), h(2), h(3) ancilla, rz(1,0.0), x(1), cx(0,1), cz(0,1); "
                "plus L=5 and L=3 variants."
            ),
            "REAL": (
                "real frozen-library listings reconstructed from "
                "data/v13/e43_quartz_rule_import/generation_a/rule_library.json using the "
                "round-30 conventions (source_ops + build_listing), selected deterministically "
                "from docs/review/science_boost/2026-12-07_w6b_redteam/independent_recompute.csv "
                "(first N BOTH_BLOCKED, first N SHORTER_SIDE_BLOCKED by file order) plus the "
                "round-30 certified named instance quartz_v1:155_2:47d8994e9695->32801e2d5768:to_anchor."
            ),
        },
        "pre_registered_decision_rules": {
            "R1_minimal_counterexample": (
                "On the minimal counterexample family (listing H0 X1 Z0 X2 H0, marked pattern "
                "H0 X1 X2 H0) the ITEN-2.3 criterion MUST also report NOT reachable.  If ITEN-2.3 "
                "reports reachable there, the DF-7 claim 'false positives are identically 0' is "
                "REFUTED and must be reported as such."
            ),
            "R2_agreement": (
                "Report the per-instance agreement rate of the three criteria and EVERY "
                "disagreeing instance with its cause.  No instance may be dropped silently."
            ),
            "R3_semantics": (
                "Non-commutation is decided by exact unitaries in all three criteria.  The "
                "engine's syntactic _commutes is over-conservative and is NOT used for any "
                "criterion; it is only used, separately, in task B."
            ),
        },
    },
    "task_b_engine_certification": {
        "targets": {
            "SHORTER_SIDE_BLOCKED": (
                "the 59 placements of class SHORTER_SIDE_BLOCKED in "
                "docs/review/science_boost/2026-12-07_w6b_redteam/independent_recompute.csv"
            ),
            "TRUNCATED": (
                "the 19 rows classified TRUNCATED in "
                "docs/review/science_boost/2026-12-07_w1_theory/premise_audit.csv"
            ),
        },
        "driver": "src.optimisation.certified_landscape.search_landscape_horizons_compact",
        "determinism_fix": (
            "time_budget_seconds=None (round 30 registered the 60.0 s wall-clock budget as a "
            "defect because it destroys determinism).  Only state_budget bounds the search."
        ),
        "criterion": (
            "bound violated iff escape_depth is empty at horizon H' AND resource_status == COMPLETE"
        ),
    },
    "determinism": {
        "csv": "lineterminator='\\n', utf-8, newline=''",
        "json": "newline='', sort_keys=True, indent=2, no wall-clock timestamp in summary.json",
        "manifest": "sha256 of every artefact except MANIFEST.json itself; directories skipped",
    },
    "written_before_first_computation": True,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "protocol.json"
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(PROTOCOL, indent=2, sort_keys=True) + "\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with (OUT / "protocol.json.sha256.txt").open("w", encoding="utf-8", newline="") as fh:
        fh.write(f"{digest}  protocol.json\n")
    print("protocol.json sha256 =", digest)


if __name__ == "__main__":
    main()
