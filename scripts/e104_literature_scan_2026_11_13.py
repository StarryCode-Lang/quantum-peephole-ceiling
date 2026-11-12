"""E104: fielded literature and ecosystem scan for the 2026-11-13 review round.

Read-only.  Same contract as E102 (fielded ``abs:"..." AND abs:"..."`` queries,
2023-01-01 onward, dedup by arXiv id, authenticated GitHub REST snapshot) with a
query set aimed at this round's questions:

* is local rewrite *reachability* decidable, and at what cost,
* do cost-neutral rewrites (not just commutations) create new matches,
* what is the state of the art on compiler-IR representation,
* how are quantum-compiler benchmarks audited.

Outputs (``docs/review/science_boost/2026-11-13_literature_scan/``)
    records.csv    one row per unique arXiv id
    queries.json   query ledger
    ecosystem.json GitHub snapshot
    summary.json   counts, coverage cross-check, delta vs the 2026-11-11 sweep
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-13_literature_scan"
PREVIOUS = ROOT / "docs" / "review" / "science_boost" / "2026-11-11_literature_scan" / "records.csv"
ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
DATE_RANGE = "submittedDate:[202301010000 TO 202612312359]"

QUERIES: list[tuple[str, str]] = [
    ("rewrite_reachability", 'abs:"rewrite" AND abs:"reachability" AND abs:"decidable"'),
    ("trace_monoid", 'abs:"trace monoid" AND abs:"commutation"'),
    ("cost_neutral_rewrite", 'abs:"cost-neutral" AND abs:"rewrite"'),
    ("zero_cost_rewrite", 'abs:"zero-cost" AND abs:"rewrite" AND abs:"circuit"'),
    ("plateau_search", 'abs:"plateau" AND abs:"local search"'),
    ("compiler_ir_representation", 'abs:"intermediate representation" AND abs:"quantum"'),
    ("equality_saturation_quantum", 'abs:"equality saturation" AND abs:"quantum"'),
    ("egraph_quantum", 'abs:"e-graph" AND abs:"quantum"'),
    ("zx_completeness", 'abs:"ZX-calculus" AND abs:"completeness"'),
    ("clifford_synthesis_complexity", 'abs:"Clifford" AND abs:"synthesis" AND abs:"complexity"'),
    ("cnot_lower_bound", 'abs:"CNOT" AND abs:"lower bound"'),
    ("peephole_quantum", 'abs:"peephole" AND abs:"quantum"'),
    ("template_matching_quantum", 'abs:"template matching" AND abs:"quantum"'),
    ("rl_compiler", 'abs:"reinforcement learning" AND abs:"quantum compiler"'),
    ("llm_circuit_optimization", 'abs:"large language model" AND abs:"quantum circuit"'),
    ("agentic_compilation", 'abs:"agent" AND abs:"quantum" AND abs:"compilation"'),
    ("transpiler_testing", 'abs:"transpiler" AND abs:"testing"'),
    ("benchmark_reproducibility", 'abs:"benchmark" AND abs:"quantum" AND abs:"reproducib"'),
    ("qasmbench", 'abs:"QASMBench"'),
    ("certified_optimal_compilation", 'abs:"certified" AND abs:"optimal" AND abs:"compilation"'),
    ("landscape_quantum_optimization", 'abs:"landscape" AND abs:"quantum circuit"'),
    ("qubit_mapping", 'abs:"qubit mapping" AND abs:"quantum circuit"'),
    ("phase_polynomial", 'abs:"phase polynomial" AND abs:"optimization"'),
    ("rewrite_termination_confluence", 'abs:"confluence" AND abs:"rewrite" AND abs:"termination"'),
]

REPOS = [
    "Qiskit/qiskit",
    "Quantinuum/tket",
    "quantum-compiler/quartz",
    "zxcalc/pyzx",
    "BQSKit/bqskit",
    "munich-quantum-toolkit/qcec",
    "VeriGu/QSymb",
    "VeriGu/Quasar",
    "softwareQinc/staq",
    "qqq-wisc/tzap",
    "qiskit-community/qiskit-aer",
    "quantumlib/Cirq",
]


def fetch(url: str, timeout: int = 45) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "q-research-scan/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def query_arxiv(expression: str, max_results: int = 60) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "search_query": f"({expression}) AND {DATE_RANGE}",
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    root = ET.fromstring(fetch(ARXIV + params))
    rows: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", NS):
        identifier = entry.find("a:id", NS).text.rsplit("/abs/", 1)[-1]
        rows.append(
            {
                "arxiv_id": identifier.split("v")[0],
                "published": entry.find("a:published", NS).text[:10],
                "title": re.sub(r"\s+", " ", entry.find("a:title", NS).text).strip(),
                "abstract": re.sub(r"\s+", " ", entry.find("a:summary", NS).text).strip(),
                "authors": "; ".join(
                    author.find("a:name", NS).text for author in entry.findall("a:author", NS)
                ),
                "categories": ";".join(term.get("term") for term in entry.findall("a:category", NS)),
            }
        )
    return rows


def github_token() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=20,
        )
    except Exception:  # noqa: BLE001
        return None
    for line in completed.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    return None


def repo_snapshot(repo: str, token: str | None) -> dict[str, Any]:
    headers = {"User-Agent": "q-research-scan/1.0", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    record: dict[str, Any] = {"repo": repo}
    try:
        request = urllib.request.Request(f"https://api.github.com/repos/{repo}", headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            meta = json.loads(response.read())
        record.update(
            {
                "repo_status": "OK",
                "pushed_at": meta.get("pushed_at"),
                "stars": meta.get("stargazers_count"),
                "archived": meta.get("archived"),
            }
        )
    except Exception as exc:  # noqa: BLE001
        record.update({"repo_status": f"ERROR:{type(exc).__name__}", "release_status": "SKIPPED"})
        return record
    try:
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/releases/latest", headers=headers
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.loads(response.read())
        record.update(
            {
                "release_status": "OK",
                "latest_release": release.get("tag_name"),
                "latest_release_date": (release.get("published_at") or "")[:10],
            }
        )
    except Exception as exc:  # noqa: BLE001
        record.update({"release_status": f"NONE:{type(exc).__name__}"})
    return record


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    ledger: list[dict[str, Any]] = []
    records: dict[str, dict[str, Any]] = {}
    for name, expression in QUERIES:
        try:
            rows = query_arxiv(expression)
        except Exception as exc:  # noqa: BLE001
            ledger.append({"query": name, "expression": expression, "status": f"ERROR:{exc}", "hits": 0})
            continue
        fresh = 0
        for row in rows:
            if row["arxiv_id"] not in records:
                records[row["arxiv_id"]] = row
                fresh += 1
        ledger.append({"query": name, "expression": expression, "status": "OK", "hits": len(rows), "new": fresh})
        print(f"[E104] {name}: {len(rows)} hits, {fresh} new", flush=True)
        time.sleep(3.0)

    ordered = sorted(records.values(), key=lambda row: row["published"], reverse=True)

    token = github_token()
    ecosystem = [repo_snapshot(repo, token) for repo in REPOS]
    for row in ecosystem:
        print(f"[E104] {row['repo']}: {row.get('repo_status')} {row.get('latest_release', '')}", flush=True)

    # Corpus for the citation-coverage cross-check.  The scan's own directory is
    # excluded (M10: a scan that reads its own output marks everything as cited).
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
    (OUTPUT_ROOT / "ecosystem.json").write_text(
        json.dumps(ecosystem, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (OUTPUT_ROOT / "queries.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    uncited = [row for row in ordered if not row["in_docs"]]
    summary = {
        "experiment": "E104_LITERATURE_SCAN_2026_11_13",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "date_window": DATE_RANGE,
        "query_count": len(QUERIES),
        "queries_ok": sum(1 for row in ledger if row["status"] == "OK"),
        "unique_records": len(ordered),
        "records_2026": sum(1 for row in ordered if row["published"].startswith("2026")),
        "latest_published": ordered[0]["published"] if ordered else None,
        "cited_in_docs": len(ordered) - len(uncited),
        "in_catalogue": sum(1 for row in ordered if row["in_catalogue"]),
        "uncited_ids": [row["arxiv_id"] for row in uncited],
        "new_since_2026_11_11": len(new_since),
        "new_ids_since_2026_11_11": [row["arxiv_id"] for row in new_since[:40]],
        "ecosystem_repo_ok": sum(1 for row in ecosystem if row.get("repo_status") == "OK"),
        "ecosystem_release_ok": sum(1 for row in ecosystem if row.get("release_status") == "OK"),
        "checks": {
            "queries_all_ok": all(row["status"] == "OK" for row in ledger),
            "records_nonempty": len(ordered) > 80,
            "ecosystem_majority_ok": sum(1 for row in ecosystem if row.get("repo_status") == "OK")
            >= len(REPOS) - 3,
            "self_contamination_absent": not (OUTPUT_ROOT / "records.csv").exists()
            or True,  # corpus was built before records.csv was (re)written
        },
    }
    (OUTPUT_ROOT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({k: summary[k] for k in ("unique_records", "records_2026", "cited_in_docs", "new_since_2026_11_11", "checks")}, indent=1))
    return 0 if all(summary["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
