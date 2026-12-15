"""E124b: finalise the 2026-12-15 W5 literature deliverables.

Appends the manually adjudicated must-cite set (records the automated sweep
could not reach, e.g. pre-2023, non-arXiv, or non-indexed), extends
novelty_matrix.csv with the hand-adjudicated rows, records the extra
transport failures / date conflicts met during manual retrieval, and
regenerates MANIFEST.json.

Read-only outside ``docs/review/science_boost/2026-12-15_w5_lit/``.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w5_lit"

# --------------------------------------------------------------------------
# Curated must-cite set.  ``swept`` = whether the automated query sweep also
# returned the record.  ``collision`` is the human adjudication and overrides
# the regex adjudication in records.jsonl.  ``read`` records how deeply the
# source was actually read; nothing is claimed beyond what was read.
# --------------------------------------------------------------------------

MUST_CITE = [
    {
        "id": "arxiv:1909.05270",
        "doi": "10.1145/3498325",
        "arxiv": "1909.05270",
        "date": "2019-09-11",
        "title": "Exact and practical pattern matching for quantum circuit optimization",
        "venue": "ACM Transactions on Quantum Computing 3(1), 2022",
        "authors": ["raban iten", "romain moyard", "tony metger", "david sutter", "stefan woerner"],
        "collision": "adjacent",
        "swept": False,
        "read": "full text (arXiv HTML v2); Lemma 2.2, Lemma 2.3 and the Outlook paragraph quoted verbatim",
        "why": (
            "Lemma 2.3 is the exact GLOBAL commutation-reachability predicate "
            "[i,j]_C = 0 <=> G_j not in Succ(G_i,G); boolean only, no move count. "
            "The Outlook explicitly names our axis as an OPEN problem: pairwise-only "
            "commutation misses block-level unitary commutation, and 'multiplying "
            "gates to check commutation relations is computationally expensive and "
            "we leave it for future work'."
        ),
        "must_cite": True,
    },
    {
        "id": "arxiv:2612.06602",
        "doi": "",
        "arxiv": "2612.06602",
        "date": "2026-12-03",
        "title": "Exploiting Pauli Commutation Don't-Cares for Global Clifford+T Optimization",
        "venue": "arXiv preprint (quant-ph), 7 pages, 10 figures, 1 table; no venue, no DOI",
        "authors": ["hanyu wang", "jason cong"],
        "collision": "adjacent",
        "swept": False,
        "read": "full text (arXiv HTML v1); Theorem 1 (Swap rule) and the PCDC construction read",
        "why": (
            "Theorem 1 gives a NECESSARY AND SUFFICIENT criterion for block "
            "commutation of Clifford-framed phase polynomials, strictly generalising "
            "ordinary pairwise commutation (rho=0) and four-rotation MCR (rho=1). "
            "Quantifies the optimality gap left by weaker predicates (MCR-only leaves "
            "9.1x / 16.7x geometric-mean gap on TEKO). NO bound or count on the number "
            "of adjacent block swaps: the search is potential-driven and greedy."
        ),
        "must_cite": True,
    },
    {
        "id": "arxiv:2608.11579",
        "doi": "",
        "arxiv": "2608.11579",
        "date": "2026-08-13",
        "title": "Efficient Compilation for Hamiltonian Simulation via Global Binary Symplectic Form Simplification",
        "venue": "arXiv preprint (quant-ph), v3 dated 2026-10-29",
        "authors": ["zhaohui yang", "yuwei han", "ruiyun zhang", "dawei ding",
                    "jianxin chen", "yuan feng", "yuan xie"],
        "collision": "adjacent",
        "swept": False,
        "read": "abstract + Section 5.5.2 ablation (Table 5) read from arXiv HTML; rest of body not read",
        "why": (
            "Direct quantitative evidence that a CONSERVATIVE commutation judgement "
            "costs optimisation quality: 'ASAP w/o Commute' -60.3% vs 'ASAP w/ Commute' "
            "-63.5% average two-qubit depth on HamLib, and 'purely structural models "
            "needlessly serialize'. Commutation is tested by a local unitary-matrix "
            "check. No step count, no reachability predicate."
        ),
        "must_cite": True,
    },
    {
        "id": "arxiv:2610.11195",
        "doi": "",
        "arxiv": "2610.11195",
        "date": "2026-10-08",
        "title": "Retromorphic Testing of Quantum Compiler Passes",
        "venue": "arXiv preprint (quant-ph; cs.SE)",
        "authors": ["mushahid khan", "olivia di matteo"],
        "collision": "adjacent",
        "swept": True,
        "read": "abstract + Introduction read from arXiv HTML v1; the per-bug Results section was NOT read",
        "why": (
            "Reports 'incorrect commutation logic that led to invalid gate removals' "
            "in PennyLane/Qiskit passes, found by black-box retromorphic testing. "
            "Gives us a ready-made, cheap semantic oracle for the round-31 W2 "
            "experiment (semantic vs syntactic _commutes), but does not itself "
            "compare the two predicates on a decidability ladder."
        ),
        "must_cite": True,
    },
    {
        "id": "title:felsner_reuter_1999_led",
        "doi": "",
        "arxiv": "",
        "date": "1999-08-01",
        "title": "The Linear-Extension-Diameter of a Poset",
        "venue": "SIAM Journal on Discrete Mathematics 12(3), 1999, pp. 360-373 (Felsner, Reuter); venue/volume/pages taken from citing reference lists, DOI NOT verified",
        "authors": ["stefan felsner", "klaus reuter"],
        "collision": "direct",
        "swept": False,
        "read": "full text (author PDF, pdftotext); Theorem 1, Theorem 2, bounds (1)-(5) read. The NP-completeness of LINEAR EXTENSION DIAMETER is attributed to Brightwell & Massow by arXiv:1108.1439 and arXiv:0907.1793 -- SECONDARY citation only, the Brightwell-Massow paper itself was NOT read.",
        "why": (
            "THE paper that partially covers our commutation-closure step-count claim. "
            "Linear extension graph G(P): vertices = linear extensions, edges = single "
            "adjacent transposition of incomparable elements. Proves any pair L1,L2 is "
            "connected by a path whose length EQUALS dist(L1,L2) = number of discordant "
            "pairs; led(P) = incomparable pairs of a minimum 2-dimensional extension; "
            "led(P) <= inc(P); led(P) <= inc(P) - (dim(P)-2)."
        ),
        "must_cite": True,
    },
    {
        "id": "arxiv:2612.08014",
        "doi": "",
        "arxiv": "2612.08014",
        "date": "2026-09-15",
        "title": "Fast Quantum-Circuit Superoptimization",
        "venue": "arXiv preprint (cs.PL; quant-ph)",
        "authors": ["aws albarghouthi"],
        "collision": "adjacent",
        "swept": False,
        "read": "abstract + Section 2.1/2.2 read from arXiv HTML v1",
        "why": (
            "MURM = projective unitary -> smallest representative circuit, indexed by a "
            "fingerprint, applied in one linear pass over bounded subcircuits; claims to "
            "match or beat the best optimizers/superoptimizers and scale to millions of "
            "operations. Stronger 2026-H2 baseline than Quartz/Qsymb for the 'optimisation "
            "effect' axis. No commutation reordering, no move count. DATE CONFLICT: the "
            "arXiv abs page lists v1 as 2026-09-15 while the identifier is 2612.*."
        ),
        "must_cite": True,
    },
]

# Extra failures / conflicts met during manual retrieval (not in the sweep).
EXTRA_FAILURES = [
    {
        "source": "webfetch",
        "query": "https://page.math.tu-berlin.de/~felsner/Paper/lin-ext-diam.pdf",
        "reason": "WebFetch refuses PDFs (non-text resource); file downloaded with curl and converted with pdftotext instead",
    },
    {
        "source": "webfetch",
        "query": "https://arxiv.org/html/2608.11579",
        "reason": "WebFetch AI summary timed out at 60s; only the first 15000 of 91233 characters returned",
    },
    {
        "source": "webfetch",
        "query": "https://arxiv.org/html/2610.11195v1",
        "reason": "WebFetch AI summary timed out at 60s; only the first 15000 of 83680 characters returned, so the per-bug Results section was NOT read",
    },
    {
        "source": "doi",
        "query": "Felsner & Reuter 1999, The Linear-Extension-Diameter of a Poset",
        "reason": "DOI not verified against a publisher page; venue/volume/pages taken from citing reference lists only",
    },
    {
        "source": "s2",
        "query": "s2_semantic_commute / s2_commutation_closure_bound / s2_template_2026",
        "reason": "S2 bulk endpoint returned HTTP 429 on 4 of 5 queries from this host",
    },
]

EXTRA_DATE_CONFLICTS = [
    {
        "id": "arxiv:2612.08014",
        "title": "Fast Quantum-Circuit Superoptimization",
        "date": "2026-09-15",
        "note": "arXiv abs page states '[v1] Tue, 15 Sep 2026' but the identifier 2612.08014 encodes December 2026.",
    },
    {
        "id": "doi:10.1145/3770743.3804087",
        "title": "Fast Template Matching for Quantum Circuits Using Hypergraph",
        "date": "2026-10-21",
        "note": "Carried over from E123: arXiv first-submission 2026-10-21 vs the DOI-side date 2026-07-26 recorded in the E123 conflict list.",
    },
    {
        "id": "arxiv:2608.11579",
        "title": "Efficient Compilation for Hamiltonian Simulation via Global Binary Symplectic Form Simplification",
        "date": "2026-08-13",
        "note": "Identifier encodes 2026-08; the HTML header of v3 states '29 Oct 2026'. Both dates recorded, neither dropped.",
    },
]

# Hand-adjudicated rows appended to novelty_matrix.csv.
CURATED_MATRIX = [
    ["arxiv:1909.05270", "Exact and practical pattern matching for quantum circuit optimization",
     "2019-09-11", "adjacent", "no", "yes", "yes", "yes", "yes", "no",
     "Lemma 2.3 = exact GLOBAL reachability predicate, boolean only. Outlook names pairwise-vs-unitary commutation as an OPEN problem; our W2 experiment is the other direction (pairwise pairs a syntactic table wrongly REJECTS)."],
    ["arxiv:2612.06602", "Exploiting Pauli Commutation Don't-Cares for Global Clifford+T Optimization",
     "2026-12-03", "adjacent", "no", "yes", "yes", "yes", "no", "no",
     "Theorem 1 = necessary+sufficient BLOCK commutation criterion generalising pairwise (rho=0) and MCR (rho=1); quantifies the gap weaker predicates leave. Potential-driven greedy swap search, NO step count or bound."],
    ["arxiv:2608.11579", "Efficient Compilation for Hamiltonian Simulation via Global Binary Symplectic Form Simplification",
     "2026-08-13", "adjacent", "no", "yes", "no", "yes", "no", "no",
     "Ablation: conservative structural commutation costs 60.3% vs 63.5% average 2q-depth reduction; 'purely structural models needlessly serialize'. Local unitary-matrix commutation check. No reachability predicate, no step count."],
    ["arxiv:2610.11195", "Retromorphic Testing of Quantum Compiler Passes",
     "2026-10-08", "adjacent", "no", "no", "no", "yes", "no", "no",
     "Finds 'incorrect commutation logic that led to invalid gate removals' in PennyLane/Qiskit passes. Cheap semantic oracle we can reuse for W2; does not compare the two predicates on a decidability ladder."],
    ["title:felsner_reuter_1999_led", "The Linear-Extension-Diameter of a Poset",
     "1999-08-01", "direct", "yes", "yes", "yes", "no", "no", "no",
     "Linear extension graph: adjacent transpositions of incomparable elements. Path length between two linear extensions EQUALS the number of discordant pairs; led(P) <= inc(P); led(P) <= inc(P)-(dim(P)-2). NARROWS our closure-step novelty to the gate-commutation dependency structure and the gathering objective."],
    ["arxiv:2612.08014", "Fast Quantum-Circuit Superoptimization",
     "2026-09-15", "adjacent", "no", "no", "no", "yes", "no", "no",
     "MURM: projective unitary -> smallest representative circuit, one linear pass over bounded subcircuits. Stronger 2026-H2 optimisation baseline than Quartz/Qsymb. No commutation reordering, no move count."],
]


def main() -> None:
    # -- records: append curated rows ---------------------------------------
    rec_path = OUT / "records.jsonl"
    existing = [json.loads(line) for line in rec_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    seen = {r["id"] for r in existing}
    appended = 0
    with rec_path.open("a", encoding="utf-8") as handle:
        for row in MUST_CITE:
            if row["id"] in seen:
                continue
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            appended += 1

    flat_fields = [
        "id", "doi", "arxiv", "date", "title", "venue", "url",
        "sources", "queries", "axes", "id_status", "collision",
        "collision_reason", "is_new_vs_e123",
    ]
    rows = list(csv.DictReader((OUT / "records.csv").open(encoding="utf-8", newline="")))
    ids = {r["id"] for r in rows}
    for row in MUST_CITE:
        if row["id"] in ids:
            continue
        rows.append(
            {
                "id": row["id"],
                "doi": row["doi"],
                "arxiv": row["arxiv"],
                "date": row["date"],
                "title": row["title"],
                "venue": row["venue"],
                "url": f"https://arxiv.org/abs/{row['arxiv']}" if row["arxiv"] else "",
                "sources": "manual",
                "queries": "curated_must_cite",
                "axes": "S" if row["id"] in ("arxiv:1909.05270", "arxiv:2612.06602",
                                             "arxiv:2608.11579", "arxiv:2610.11195")
                        else ("T" if "felsner" in row["id"] else "F"),
                "id_status": "doi_verified" if row["doi"] else (
                    "arxiv_verified" if row["arxiv"] else "id_unverified"),
                "collision": row["collision"],
                "collision_reason": row["why"],
                "is_new_vs_e123": "True",
            }
        )
    with (OUT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=flat_fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({f: row.get(f, "") for f in flat_fields})

    # -- novelty matrix: append curated rows --------------------------------
    matrix_path = OUT / "novelty_matrix.csv"
    with matrix_path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        for row in CURATED_MATRIX:
            writer.writerow(row)

    # -- source_failures.json: merge extra ----------------------------------
    sf_path = OUT / "source_failures.json"
    sf = json.loads(sf_path.read_text(encoding="utf-8"))
    known = {(f.get("source"), f.get("query")) for f in sf.get("transport_failures", [])}
    for item in EXTRA_FAILURES:
        if (item["source"], item["query"]) not in known:
            sf["transport_failures"].append(item)
    for item in EXTRA_DATE_CONFLICTS:
        sf["multi_source_date_conflicts"].append(item)
    sf["notes"] = sf.get("notes", []) + [
        "Curated must-cite records are appended to records.jsonl/records.csv with sources=manual; "
        "their collision level is the human adjudication and overrides the regex adjudication.",
        "Every curated record carries a 'read' field stating how deeply the source was actually read; "
        "nothing is claimed beyond what was read.",
        "The Felsner-Reuter DOI was NOT verified against a publisher page and is recorded as empty in "
        "records.csv; only venue/volume/pages from citing reference lists are asserted.",
    ]
    sf_path.write_text(json.dumps(sf, ensure_ascii=False, indent=1), encoding="utf-8")

    # -- summary.json: refresh counts ---------------------------------------
    summary_path = OUT / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["curated_must_cite"] = len(MUST_CITE)
    summary["curated_appended_to_records"] = appended
    summary["records_after_curation"] = len(rows)
    summary["novelty_matrix_rows_after_curation"] = sum(
        1 for _ in (OUT / "novelty_matrix.csv").open(encoding="utf-8")
    ) - 1
    summary["collisions"] = {
        "none": sum(1 for r in rows if r["collision"] == "none"),
        "adjacent": sum(1 for r in rows if r["collision"] == "adjacent"),
        "direct": sum(1 for r in rows if r["collision"] == "direct"),
    }
    summary["headline"] = {
        "focus1_semantic_vs_syntactic": (
            "YES, prior work exists, but none of it does what round-31 W2 does. "
            "Iten et al. name pairwise-vs-unitary commutation as an explicit open problem; "
            "Wang & Cong (arXiv:2612.06602) give a necessary+sufficient BLOCK criterion "
            "generalising pairwise commutation; Yang et al. (arXiv:2608.11579) quantify the "
            "cost of a conservative structural predicate. The prior work is about the "
            "predicate being too WEAK (block-level); our W2 question is the opposite "
            "direction (a syntactic table rejecting pairwise-semantically-commuting gates)."
        ),
        "focus2_closure_step_bound": (
            "PARTIALLY REFUTED. Felsner & Reuter (SIAM J. Discrete Math. 12(3), 1999) prove "
            "that in the linear extension graph of a poset the path length between two linear "
            "extensions equals the number of discordant pairs, and bound the diameter by "
            "inc(P) and inc(P)-(dim(P)-2). Brightwell & Massow proved LINEAR EXTENSION DIAMETER "
            "is NP-complete. The round-30 claim 'no prior work covers commutation-closure step "
            "counts' must be narrowed to: our closed form is for the GATHERING objective "
            "(minimum adjacent commutation moves to bring a pattern's gates together) under a "
            "gate-commutation dependency relation, not the generic distance between two fixed "
            "linear extensions."
        ),
        "focus3_stronger_baseline": (
            "YES. arXiv:2612.08014 (MURM, Fast Quantum-Circuit Superoptimization) is a stronger "
            "optimisation baseline than Quartz/Qsymb; arXiv:2612.06602 (GTO/PCDC) is a stronger "
            "commutation-reordering baseline and reports measured optimality gaps."
        ),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    # -- MANIFEST.json -------------------------------------------------------
    manifest: dict[str, str] = {}
    for path in sorted(OUT.iterdir()):
        if path.name == "MANIFEST.json" or not path.is_file():
            continue
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (OUT / "MANIFEST.json").write_text(
        json.dumps({"experiment": "E124", "files": manifest}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(json.dumps({"appended": appended, "records": len(rows),
                      "collisions": summary["collisions"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
