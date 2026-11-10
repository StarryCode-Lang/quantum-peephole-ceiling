"""E102: fielded literature and ecosystem scan for the 2026-11-11 review round.

Read-only.  Queries the arXiv API with *fielded* expressions (``abs:"..." AND
abs:"..."``), filters to 2023-01-01 onward, deduplicates by arXiv id, and writes
the raw record set plus a per-query ledger.  Then snapshots the open-source
ecosystem through the authenticated GitHub REST API (token read from the local
git credential helper; never written to disk).

Why fielded queries: round 17 documented that a bare ``all:`` wrapper degrades
into a bag-of-words AND and drowns the relevant hits (``scripts/README.md``).
Every query below therefore names its fields.

Outputs (``docs/review/science_boost/2026-11-11_literature_scan/``)
    records.csv        one row per unique arXiv id
    queries.json       query ledger (expression, hits, kept)
    ecosystem.json     GitHub snapshot (release, pushed_at, stars)
    summary.json       counts, coverage cross-check, self-checks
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
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-11-11_literature_scan"
ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
DATE_RANGE = "submittedDate:[202301010000 TO 202612312359]"

QUERIES: list[tuple[str, str]] = [
    ("peephole_local_rewrite", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("peephole_optimizer", 'abs:"peephole optimization" AND abs:"quantum"'),
    ("equality_saturation", 'abs:"equality saturation" AND abs:"quantum"'),
    ("egraph_quantum", 'abs:"e-graph" AND abs:"quantum"'),
    ("zx_calculus_opt", 'abs:"ZX-calculus" AND abs:"optimization"'),
    ("zx_completeness", 'abs:"ZX" AND abs:"completeness" AND abs:"circuit"'),
    ("rule_synthesis", 'abs:"rewrite rules" AND abs:"quantum" AND abs:"synthesis"'),
    ("template_matching", 'abs:"template matching" AND abs:"quantum"'),
    ("clifford_template", 'abs:"Clifford" AND abs:"template" AND abs:"compilation"'),
    ("rl_compiler", 'abs:"reinforcement learning" AND abs:"quantum compiler"'),
    ("llm_compiler", 'abs:"large language model" AND abs:"quantum" AND abs:"compil"'),
    ("agentic_compiler", 'abs:"agent" AND abs:"quantum circuit" AND abs:"optimization"'),
    ("representation_dependence", 'abs:"representation" AND abs:"quantum circuit" AND abs:"optimization"'),
    ("pass_ordering", 'abs:"pass order" AND abs:"quantum"'),
    ("transpiler_testing", 'abs:"transpiler" AND abs:"testing" AND abs:"quantum"'),
    ("certified_compilation", 'abs:"certified" AND abs:"quantum" AND abs:"compilation" AND abs:"optimal"'),
    ("landscape_analysis", 'abs:"landscape" AND abs:"quantum circuit" AND abs:"optimization"'),
    ("average_case", 'abs:"average-case" AND abs:"quantum" AND abs:"circuit"'),
    ("hardware_co_design", 'abs:"co-design" AND abs:"quantum" AND abs:"compiler"'),
    ("benchmark_accounting", 'abs:"benchmark" AND abs:"quantum" AND abs:"reproducib"'),
    ("clifford_diameter", 'abs:"Clifford group" AND abs:"diameter"'),
    ("cnot_complexity", 'abs:"CNOT" AND abs:"complexity" AND abs:"lower bound"'),
    ("phase_polynomial", 'abs:"phase polynomial" AND abs:"optimization"'),
    ("qubit_mapping", 'abs:"qubit mapping" AND abs:"quantum circuit"'),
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
    "psg-mit/quanto",
    "softwareQinc/staq",
    "qqq-wisc/tzap",
    "ionq/qiskit-ionq",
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
    payload = fetch(ARXIV + params)
    root = ET.fromstring(payload)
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
                "categories": ";".join(
                    term.get("term") for term in entry.findall("a:category", NS)
                ),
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
    except Exception:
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
                "default_branch": meta.get("default_branch"),
            }
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not raised
        record.update({"repo_status": f"ERROR:{type(exc).__name__}:{exc}", "release_status": "SKIPPED"})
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
    except Exception as exc:  # noqa: BLE001 - a repo may simply have no releases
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
            ledger.append(
                {"query": name, "expression": expression, "status": f"ERROR:{exc}", "hits": 0}
            )
            continue
        fresh = 0
        for row in rows:
            if row["arxiv_id"] not in records:
                records[row["arxiv_id"]] = row
                fresh += 1
        ledger.append(
            {
                "query": name,
                "expression": expression,
                "status": "OK",
                "hits": len(rows),
                "new": fresh,
            }
        )
        print(f"[E102] {name}: {len(rows)} hits, {fresh} new", flush=True)
        time.sleep(3.0)

    ordered = sorted(records.values(), key=lambda row: row["published"], reverse=True)
    with (OUTPUT_ROOT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["arxiv_id", "published", "title", "authors", "categories", "abstract"],
        )
        writer.writeheader()
        writer.writerows(ordered)

    token = github_token()
    ecosystem = [repo_snapshot(repo, token) for repo in REPOS]
    for row in ecosystem:
        print(
            f"[E102] {row['repo']}: {row.get('repo_status')} "
            f"{row.get('latest_release', '')} {row.get('release_status')}",
            flush=True,
        )
    (OUTPUT_ROOT / "ecosystem.json").write_text(
        json.dumps(ecosystem, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # The scan's own output directory is excluded: it contains the previous run's
    # ``uncited_ids`` list, which would mark every record as cited
    # (self-contamination, first observed 2026-11-11).
    corpus_paths = [
        path
        for path in list((ROOT / "docs").rglob("*.md")) + list((ROOT / "docs").rglob("*.json"))
        if path.stat().st_size < 3_000_000 and OUTPUT_ROOT not in path.parents
    ]
    corpus = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore") for path in corpus_paths
    )
    catalogue = (ROOT / "docs" / "references" / "unified_references.md").read_text(
        encoding="utf-8"
    )
    for row in ordered:
        row["in_catalogue"] = row["arxiv_id"] in catalogue
        row["in_docs"] = row["arxiv_id"] in corpus
    uncited = [row for row in ordered if not row["in_docs"]]

    with (OUTPUT_ROOT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ordered[0]) if ordered else [])
        writer.writeheader()
        writer.writerows(ordered)

    summary = {
        "experiment": "E102_LITERATURE_SCAN_2026_11_11",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "date_window": DATE_RANGE,
        "query_count": len(QUERIES),
        "queries_ok": sum(1 for row in ledger if row["status"] == "OK"),
        "unique_records": len(ordered),
        "records_2026": sum(1 for row in ordered if row["published"].startswith("2026")),
        "latest_published": ordered[0]["published"] if ordered else None,
        "cited_in_docs": len(ordered) - len(uncited),
        "uncited_ids": [row["arxiv_id"] for row in uncited],
        "in_catalogue": sum(1 for row in ordered if row["in_catalogue"]),
        "ecosystem_repo_ok": sum(1 for row in ecosystem if row.get("repo_status") == "OK"),
        "ecosystem_release_ok": sum(1 for row in ecosystem if row.get("release_status") == "OK"),
        "checks": {
            "queries_all_ok": all(row["status"] == "OK" for row in ledger),
            "records_nonempty": len(ordered) > 100,
            "ecosystem_majority_ok": sum(
                1 for row in ecosystem if row.get("repo_status") == "OK"
            )
            >= len(REPOS) - 3,
        },
    }
    (OUTPUT_ROOT / "queries.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (OUTPUT_ROOT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if all(summary["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
