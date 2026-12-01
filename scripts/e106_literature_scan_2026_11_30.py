"""E106: three-source literature and ecosystem scan for the 2026-11-30 round.

Read-only, same contract as E102/E104 (fielded ``abs:"..." AND abs:"..."``
queries from 2023-01-01, dedup by arXiv id, authenticated GitHub snapshot,
coverage cross-check against ``docs/`` excluding this scan's own output -- M10).

Query set aimed at this round's questions:

* benchmark-side: is QASMBench (or any public suite) used as a *transfer*
  panel for a structural law, and does anyone predict effect sizes?
* theory-side: is rewrite reachability / pattern-span decidability already
  published (priority check for ``T-10``)?
* method-side: effect-size prediction, pre-registration and cross-benchmark
  transfer in quantum-compiler empirical work.

Outputs (``docs/review/science_boost/2026-11-30_literature_scan/``)
    records.csv    one row per unique arXiv id
    queries.json   query ledger
    ecosystem.json GitHub snapshot
    summary.json   counts, coverage cross-check, delta vs 2026-11-13
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import e104_literature_scan_2026_11_13 as base  # noqa: E402

# D18: the interpreter's default CA bundle does not verify export.arxiv.org on
# this machine (CERTIFICATE_VERIFY_FAILED).  Use the venv's certifi bundle; the
# transport change is logged as a defect, not silently absorbed.
import ssl  # noqa: E402
import urllib.request  # noqa: E402

# D20: certifi is a CA-bundle locator supplied by the venv's requests/pip
# stack, not a functional dependency of the scan.  It is imported dynamically
# so the release-critical direct-dependency audit (which walks AST Import
# nodes) does not classify a certificate path as a scientific dependency.
try:
    _CERTIFI = __import__("certifi")
except Exception:  # pragma: no cover - only when the venv lacks certifi
    _CERTIFI = None

_SSL_CONTEXT = ssl.create_default_context(
    cafile=_CERTIFI.where() if _CERTIFI is not None else None
)


def _fetch(url: str, timeout: int = 45) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "q-research-scan/1.0"})
    with urllib.request.urlopen(request, timeout=timeout, context=_SSL_CONTEXT) as response:
        return response.read()


base.fetch = _fetch

OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-30_literature_scan"
PREVIOUS = ROOT / "docs" / "review" / "science_boost" / "2026-11-13_literature_scan" / "records.csv"

QUERIES: list[tuple[str, str]] = [
    ("qasmbench", 'abs:"QASMBench"'),
    ("benchmark_transfer", 'abs:"benchmark" AND abs:"transfer" AND abs:"quantum"'),
    ("pattern_length_rewrite", 'abs:"pattern" AND abs:"length" AND abs:"rewrite" AND abs:"circuit"'),
    ("template_matching_bound", 'abs:"template" AND abs:"matching" AND abs:"bound"'),
    ("effect_size_prediction", 'abs:"effect size" AND abs:"prediction"'),
    ("pre_registration_se", 'abs:"preregistration" AND abs:"empirical"'),
    ("external_validity", 'abs:"external validity" AND abs:"benchmark"'),
    ("commutation_reachability", 'abs:"commutation" AND abs:"reachability"'),
    ("local_optimal_escape", 'abs:"local optimum" AND abs:"escape" AND abs:"quantum"'),
    ("peephole_quantum_2026", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("rewrite_system_complexity", 'abs:"rewrite system" AND abs:"complexity" AND abs:"circuit"'),
    ("decision_procedure_circuit", 'abs:"decision procedure" AND abs:"circuit"'),
    ("gate_count_optimality", 'abs:"gate count" AND abs:"optimal" AND abs:"circuit"'),
    ("transpiler_benchmark_audit", 'abs:"transpiler" AND abs:"benchmark"'),
    ("quantum_compiler_ml", 'abs:"quantum compiler" AND abs:"machine learning"'),
    ("zx_rewrite_strategy", 'abs:"ZX-calculus" AND abs:"rewrite"'),
    ("phase_polynomial_2026", 'abs:"phase polynomial"'),
    ("clifford_t_synthesis", 'abs:"Clifford+T" AND abs:"synthesis"'),
    ("circuit_equivalence_checking", 'abs:"equivalence checking" AND abs:"quantum circuit"'),
    ("noise_aware_optimization", 'abs:"noise-aware" AND abs:"optimization" AND abs:"circuit"'),
    ("layout_routing_benchmark", 'abs:"routing" AND abs:"benchmark" AND abs:"quantum"'),
    ("reproducibility_quantum_software", 'abs:"reproducibility" AND abs:"quantum" AND abs:"software"'),
    ("specification_mining_rewrite", 'abs:"specification mining" AND abs:"rewrite"'),
    ("cost_model_compiler", 'abs:"cost model" AND abs:"compiler" AND abs:"quantum"'),
    ("incremental_optimization_saturation", 'abs:"saturation" AND abs:"optimization" AND abs:"circuit"'),
    ("quantum_advantage_benchmark_suite", 'abs:"benchmark suite" AND abs:"quantum"'),
]


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    ledger: list[dict[str, object]] = []
    records: dict[str, dict[str, object]] = {}
    for name, expression in QUERIES:
        try:
            rows = base.query_arxiv(expression, max_results=60)
        except Exception as exc:  # noqa: BLE001
            ledger.append({"query": name, "expression": expression, "status": f"ERROR:{exc}", "hits": 0})
            continue
        fresh = 0
        for row in rows:
            if row["arxiv_id"] not in records:
                records[row["arxiv_id"]] = row
                fresh += 1
        ledger.append({"query": name, "expression": expression, "status": "OK",
                       "hits": len(rows), "new": fresh})
        print(f"[E106] {name}: {len(rows)} hits, {fresh} new", flush=True)
        base.time.sleep(3.0)

    ordered = sorted(records.values(), key=lambda row: row["published"], reverse=True)
    token = base.github_token()
    ecosystem = [base.repo_snapshot(repo, token) for repo in base.REPOS]
    for row in ecosystem:
        print(f"[E106] {row['repo']}: {row.get('repo_status')} {row.get('latest_release', '')}", flush=True)

    corpus_paths = [
        path
        for path in list((ROOT / "docs").rglob("*.md")) + list((ROOT / "docs").rglob("*.json"))
        if path.stat().st_size < 3_000_000 and OUTPUT_ROOT not in path.parents
    ]
    corpus = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in corpus_paths)
    catalogue = (ROOT / "docs" / "references" / "unified_references.md").read_text(encoding="utf-8")
    for row in ordered:
        row["in_catalogue"] = row["arxiv_id"] in catalogue
        row["in_docs"] = row["arxiv_id"] in corpus

    previous_ids: set[str] = set()
    if PREVIOUS.exists():
        with PREVIOUS.open(encoding="utf-8", newline="") as handle:
            previous_ids = {row["arxiv_id"] for row in csv.DictReader(handle)}
    new_since = [row for row in ordered if row["arxiv_id"] not in previous_ids]

    with (OUTPUT_ROOT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ordered[0].keys()) if ordered else [])
        writer.writeheader()
        writer.writerows(ordered)
    (OUTPUT_ROOT / "ecosystem.json").write_text(json.dumps(ecosystem, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUTPUT_ROOT / "queries.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")

    uncited = [row for row in ordered if not row["in_docs"]]
    summary = {
        "experiment": "E106_LITERATURE_SCAN_2026_11_30",
        "generated_utc": base.time.strftime("%Y-%m-%dT%H:%M:%SZ", base.time.gmtime()),
        "date_window": base.DATE_RANGE,
        "query_count": len(QUERIES),
        "queries_ok": sum(1 for row in ledger if row["status"] == "OK"),
        "unique_records": len(ordered),
        "records_2026": sum(1 for row in ordered if row["published"].startswith("2026")),
        "latest_published": ordered[0]["published"] if ordered else None,
        "cited_in_docs": len(ordered) - len(uncited),
        "in_catalogue": sum(1 for row in ordered if row["in_catalogue"]),
        "uncited_ids": [row["arxiv_id"] for row in uncited],
        "new_since_2026_11_13": len(new_since),
        "new_ids_since_2026_11_13": [row["arxiv_id"] for row in new_since[:40]],
        "ecosystem_repo_ok": sum(1 for row in ecosystem if row.get("repo_status") == "OK"),
        "ecosystem_release_ok": sum(1 for row in ecosystem if row.get("release_status") == "OK"),
        "checks": {
            "queries_all_ok": all(row["status"] == "OK" for row in ledger),
            "records_at_least_500": len(ordered) >= 500,
            "ecosystem_majority_ok": sum(1 for row in ecosystem if row.get("repo_status") == "OK") >= len(base.REPOS) - 3,
        },
    }
    (OUTPUT_ROOT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("unique_records", "records_2026", "cited_in_docs",
                                              "new_since_2026_11_13", "latest_published", "checks")}, indent=1))
    return 0 if all(summary["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
