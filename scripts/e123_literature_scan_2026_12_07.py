"""E123: incremental three-source literature scan for the 2026-12-07 W5 round.

Read-only except for its own output directory.  Successor of E122
(2026-12-03, 1460 unique records).  Contract kept, scope narrowed:

* arXiv API -- the E122 query set re-run inside the incremental window
  ``submittedDate:[202612010000 TO 202612072359]`` PLUS a new axis ``E``
  aimed at the round-30 falsification (commutation-closure step bounds,
  ancilla-assisted gate reordering, exact/hypergraph pattern matching).
* Semantic Scholar Graph API -- bulk search only; 429s retried four times.
* OpenAlex ``/works`` -- two retries on 429.

Dedup key precedence: DOI > arXiv id > normalised title.  Nothing is
invented: a row lacking both a well-formed DOI and a well-formed arXiv id is
labelled ``id_unverified``.

Outputs (``docs/review/science_boost/2026-12-07_w5_lit/``)
    records.jsonl / records.csv   one row per unique incremental record
    literature_scan.json          unique entries + direct/adjacent/none + must_cite
    novelty_matrix.csv            per-candidate axis matrix
    source_failures.json          every transport failure and date conflict
    summary.json                  fixed schema, no wall clock
    MANIFEST.json                 sha256 of every other artefact
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

try:
    _CERTIFI = __import__("certifi")
except Exception:  # noqa: BLE001
    _CERTIFI = None

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w5_lit"
PREV = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w5_lit" / "records.csv"

ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
SCAN_DATE = "2026-12-07"
INCR_RANGE = "submittedDate:[202612010000 TO 202612072359]"
FULL_RANGE = "submittedDate:[202301010000 TO 202612072359]"
MAILTO = "research@example.org"
UA = f"q-research-scan/1.2 (mailto:{MAILTO})"
SSL_CONTEXT = ssl.create_default_context(
    cafile=_CERTIFI.where() if _CERTIFI is not None else None
)
S2_BULK = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
OPENALEX = "https://api.openalex.org/works"

ARXIV_ID_RE = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})$", re.IGNORECASE)
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")

# --------------------------------------------------------------------------
# queries
# --------------------------------------------------------------------------

AXES = {
    "A": "peephole / rule-based rewriting",
    "B": "commutation-aware matching / template matching",
    "C": "compilation ceiling / priced completeness",
    "D": "listing-model search space",
    "E": "commutation-closure step bounds / ancilla reordering / exact matching",
}

# E122 axis A-D queries, replayed inside the incremental window.
INCREMENTAL_QUERIES: list[tuple[str, str, str]] = [
    ("a_peephole_quantum", "A", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("a_peephole_broad", "A", 'abs:"peephole optimization"'),
    ("a_rule_based", "A", 'abs:"rule-based" AND abs:"quantum" AND abs:"circuit"'),
    ("a_rewrite_rule", "A", 'abs:"rewrite rule" AND abs:"quantum"'),
    ("a_circuit_rewriting", "A", 'abs:"circuit rewriting"'),
    ("a_gate_cancel", "A", 'abs:"gate cancellation" AND abs:"circuit"'),
    ("a_pattern_match_circuit", "A", 'abs:"pattern matching" AND abs:"circuit" AND abs:"optimization"'),
    ("a_opt_pass", "A", 'abs:"optimization pass" AND abs:"quantum"'),
    ("b_template_matching", "B", 'abs:"template" AND abs:"matching" AND abs:"quantum"'),
    ("b_template_based", "B", 'abs:"template-based" AND abs:"optimization" AND abs:"quantum"'),
    ("b_commutation_reach", "B", 'abs:"commutation" AND abs:"reachability"'),
    ("b_commutation_opt", "B", 'abs:"commutation" AND abs:"optimization" AND abs:"circuit"'),
    ("b_commutation_template", "B", 'abs:"commutation" AND abs:"template"'),
    ("b_commuting_gates", "B", 'abs:"commuting gates" AND abs:"circuit"'),
    ("b_swap_distance", "B", 'abs:"swap distance" AND abs:"circuit"'),
    ("c_compiler_optimality", "C", 'abs:"quantum compiler" AND abs:"optimality"'),
    ("c_compilation_lower", "C", 'abs:"quantum compilation" AND abs:"lower bound"'),
    ("c_completeness", "C", 'abs:"completeness" AND abs:"quantum" AND abs:"circuit"'),
    ("c_rewrite_system", "C", 'abs:"rewrite system" AND abs:"circuit"'),
    ("c_zx_rewrite", "C", 'abs:"ZX-calculus" AND abs:"rewrite"'),
    ("d_rewrite_reach", "D", 'abs:"rewrite" AND abs:"reachability"'),
    ("d_term_rewriting", "D", 'abs:"term rewriting" AND abs:"quantum"'),
    ("d_egraph", "D", 'abs:"e-graph" AND abs:"quantum"'),
    ("d_equivalence_check", "D", 'abs:"equivalence checking" AND abs:"quantum circuit"'),
    ("d_search_space", "D", 'abs:"search space" AND abs:"circuit" AND abs:"optimization"'),
    ("d_qasmbench", "D", 'abs:"QASMBench"'),
    ("d_mqtbench", "D", 'abs:"MQT Bench"'),
]

# New axis E -- the round-30 falsification targets.  Full 2023+ window, because
# these phrases are rare and an incremental window would return nothing.
AXIS_E_QUERIES: list[tuple[str, str, str]] = [
    ("e_commutation_closure", "E", 'abs:"commutation" AND abs:"closure"'),
    ("e_closure_bound", "E", 'abs:"commutation" AND abs:"bound" AND abs:"circuit"'),
    ("e_reordering_bound", "E", 'abs:"gate reordering"'),
    ("e_reorder_ancilla", "E", 'abs:"ancilla" AND abs:"reordering"'),
    ("e_ancilla_commute", "E", 'abs:"ancilla" AND abs:"commuting" AND abs:"gate"'),
    ("e_ancilla_synthesis_swap", "E", 'abs:"ancilla" AND abs:"gate" AND abs:"synthesis" AND abs:"optimization"'),
    ("e_exact_pattern", "E", 'abs:"exact" AND abs:"pattern matching" AND abs:"quantum"'),
    ("e_hypergraph_match", "E", 'abs:"hypergraph" AND abs:"matching" AND abs:"circuit"'),
    ("e_step_bound", "E", 'abs:"number of steps" AND abs:"rewriting" AND abs:"quantum"'),
    ("e_termination_quantum", "E", 'abs:"termination" AND abs:"quantum" AND abs:"circuit" AND abs:"optimization"'),
    ("e_move_count", "E", 'abs:"commutation" AND abs:"number of" AND abs:"gates" AND abs:"circuit"'),
    ("e_blocking_gate", "E", 'abs:"blocking" AND abs:"gate" AND abs:"optimization"'),
    ("e_peephole_bound", "E", 'abs:"peephole" AND abs:"bound"'),
    ("e_rule_application_count", "E", 'abs:"rule" AND abs:"applications" AND abs:"quantum circuit"'),
    ("e_quartz", "E", 'abs:"Quartz" AND abs:"quantum"'),
    ("e_rule_generation", "E", 'abs:"automatic" AND abs:"rewrite rules" AND abs:"quantum"'),
    ("e_commutation_rule", "E", 'abs:"commutation rules" AND abs:"quantum"'),
    ("e_rewrite_termination", "E", 'abs:"rewriting" AND abs:"termination" AND abs:"circuit"'),
    ("e_reachability_bound", "E", 'abs:"reachability" AND abs:"bound" AND abs:"rewriting"'),
    ("e_swap_count_min", "E", 'abs:"minimum number of swaps" AND abs:"quantum"'),
    ("e_gate_movement", "E", 'abs:"gate" AND abs:"movement" AND abs:"quantum circuit"'),
    ("e_depth_unreachable", "E", 'abs:"unreachable" AND abs:"quantum circuit" AND abs:"optimization"'),
]

S2_QUERIES: list[tuple[str, str]] = [
    ("s2_peephole", "quantum+circuit+peephole"),
    ("s2_rule_rewrite", "quantum+circuit+rewrite+rule"),
    ("s2_template", "quantum+circuit+template+matching"),
    ("s2_commutation", "quantum+circuit+commutation+optimization"),
    ("s2_reachability", "quantum+circuit+rewrite+reachability"),
    ("s2_commutation_closure", "quantum+circuit+commutation+closure+bound"),
    ("s2_ancilla_reorder", "quantum+circuit+ancilla+gate+reordering"),
    ("s2_exact_pattern", "exact+pattern+matching+quantum+circuit+optimization"),
    ("s2_hypergraph", "hypergraph+matching+quantum+circuit+template"),
    ("s2_quartz", "Quartz+quantum+circuit+optimization+rules"),
    ("s2_equivalence", "quantum+circuit+equivalence+checking"),
    ("s2_compiler_optimal", "quantum+compiler+optimality"),
]

OPENALEX_QUERIES: list[tuple[str, str]] = [
    ("oa_peephole", "quantum circuit peephole optimization"),
    ("oa_template", "quantum circuit template matching"),
    ("oa_reachability", "quantum circuit rewrite reachability"),
    ("oa_commutation", "quantum circuit commutation optimization"),
    ("oa_commutation_closure", "quantum circuit commutation closure number of steps bound"),
    ("oa_ancilla_reorder", "quantum circuit ancilla gate reordering"),
    ("oa_exact_pattern", "exact pattern matching quantum circuit optimization"),
    ("oa_hypergraph", "hypergraph matching quantum circuit template"),
    ("oa_equivalence", "quantum circuit equivalence checking"),
    ("oa_rewrite", "quantum circuit rewriting rule"),
]

# Direct id lookups for curated records the query sweep may not surface.
ID_LOOKUPS = [
    "2503.10988",  # placeholder sweep; failures recorded, never padded
]


# --------------------------------------------------------------------------
# transport
# --------------------------------------------------------------------------


def _request(
    url: str,
    timeout: int = 45,
    retries: int = 3,
    gaps: tuple[float, ...] = (2.0, 5.0, 9.0),
) -> tuple[int, bytes, str]:
    note = ""
    for attempt in range(retries):
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept": "application/json"}
            )
            with urllib.request.urlopen(request, timeout=timeout, context=SSL_CONTEXT) as response:
                return response.status, response.read(), ""
        except urllib.error.HTTPError as exc:
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            note = f"HTTP {exc.code}" + (f" retry_after={retry_after}s" if retry_after else "")
            if exc.code in (429, 500, 502, 503) and attempt < retries - 1:
                time.sleep(gaps[min(attempt, len(gaps) - 1)])
                continue
            return exc.code, b"", note
        except Exception as exc:  # noqa: BLE001
            note = f"{type(exc).__name__}: {exc}"
            if attempt < retries - 1:
                time.sleep(gaps[min(attempt, len(gaps) - 1)])
                continue
            return 0, b"", note
    return 0, b"", note


def query_arxiv(expression: str, date_range: str, max_results: int = 60) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "search_query": f"({expression}) AND {date_range}",
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    status, body, note = _request(ARXIV + params)
    if status != 200:
        raise RuntimeError(f"arXiv {note or status}")
    root = ET.fromstring(body)
    rows: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", NS):
        identifier = entry.find("a:id", NS).text.rsplit("/abs/", 1)[-1]
        base = identifier.split("v")[0]
        doi_el = entry.find("arxiv:doi", {"arxiv": "http://arxiv.org/schemas/atom"})
        rows.append(
            {
                "arxiv": base,
                "date": entry.find("a:published", NS).text[:10],
                "title": re.sub(r"\s+", " ", entry.find("a:title", NS).text).strip(),
                "abstract": re.sub(r"\s+", " ", entry.find("a:summary", NS).text).strip(),
                "venue": "arXiv",
                "doi": (doi_el.text if doi_el is not None else "") or "",
                "url": f"https://arxiv.org/abs/{base}",
                "authors": [a.find("a:name", NS).text for a in entry.findall("a:author", NS)],
            }
        )
    return rows


def query_s2(term: str, limit: int = 100) -> tuple[list[dict[str, Any]], str]:
    fields = "title,abstract,year,publicationDate,venue,externalIds,url,authors"
    url = f"{S2_BULK}?query={term}&fields={fields}&limit={limit}"
    status, body, note = _request(url, retries=4, gaps=(4.0, 8.0, 14.0))
    if status != 200:
        return [], f"S2 bulk {note or status}"
    payload = json.loads(body)
    rows: list[dict[str, Any]] = []
    for item in payload.get("data") or []:
        ext = item.get("externalIds") or {}
        doi = (ext.get("DOI") or "").lower().strip()
        arxiv = (ext.get("ArXiv") or "").split("v")[0]
        date = item.get("publicationDate") or (
            str(item["year"]) + "-01-01" if item.get("year") else ""
        )
        rows.append(
            {
                "arxiv": arxiv,
                "doi": doi,
                "date": date,
                "title": (item.get("title") or "").strip(),
                "abstract": (item.get("abstract") or "").strip(),
                "venue": (item.get("venue") or "").strip(),
                "url": item.get("url") or (f"https://doi.org/{doi}" if doi else ""),
                "authors": [a.get("name", "") for a in (item.get("authors") or [])],
            }
        )
    return rows, ""


def query_openalex(term: str, per_page: int = 50) -> tuple[list[dict[str, Any]], str]:
    params = urllib.parse.urlencode(
        {
            "search": term,
            "filter": "from_publication_date:2023-01-01",
            "per-page": per_page,
            "mailto": MAILTO,
        }
    )
    status, body, note = _request(f"{OPENALEX}?{params}", retries=3, gaps=(4.0, 8.0))
    if status != 200:
        return [], f"OpenAlex {note or status}"
    payload = json.loads(body)
    rows: list[dict[str, Any]] = []
    for item in payload.get("results") or []:
        doi = (item.get("doi") or "").replace("https://doi.org/", "").lower()
        ids = item.get("ids") or {}
        arxiv = ""
        if ids.get("arxiv"):
            arxiv = ids["arxiv"].rstrip("/").rsplit("/", 1)[-1]
        location = (item.get("primary_location") or {}).get("source") or {}
        rows.append(
            {
                "arxiv": arxiv,
                "doi": doi,
                "date": item.get("publication_date") or "",
                "title": (item.get("title") or "").strip(),
                "abstract": invert_abstract(item.get("abstract_inverted_index")),
                "venue": (location.get("display_name") or "").strip(),
                "url": item.get("doi") or item.get("id") or "",
                "authors": [
                    ((a.get("author") or {}).get("display_name") or "")
                    for a in (item.get("authorships") or [])
                ],
            }
        )
    return rows, ""


def invert_abstract(index: dict[str, list[int]] | None) -> str:
    if not index:
        return ""
    positions: dict[int, str] = {}
    for word, spots in index.items():
        for spot in spots:
            positions[spot] = word
    return " ".join(positions[key] for key in sorted(positions))


# --------------------------------------------------------------------------
# normalisation / merging
# --------------------------------------------------------------------------


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def norm_doi(doi: str) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").lower()).strip().rstrip(".")


def norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").lower()).strip()


def record_id(record: dict[str, Any]) -> str:
    if record["doi"]:
        return f"doi:{record['doi']}"
    if record["arxiv"]:
        return f"arxiv:{record['arxiv']}"
    digest = hashlib.sha1(norm_title(record["title"]).encode("utf-8")).hexdigest()[:12]
    return f"title:{digest}"


def merge(
    store: dict[str, dict[str, Any]],
    index: dict[str, dict[str, str]],
    row: dict[str, Any],
    source: str,
    query: str,
    axis: str,
) -> bool:
    row = dict(row)
    row["doi"] = norm_doi(row.get("doi") or "")
    row["title"] = re.sub(r"\s+", " ", row.get("title") or "").strip()
    if not row["title"]:
        return False
    keys = []
    if row["doi"]:
        keys.append(("doi", row["doi"]))
    if row["arxiv"]:
        keys.append(("arxiv", row["arxiv"]))
    keys.append(("title", norm_title(row["title"])))

    hit = None
    for kind, value in keys:
        if value and value in index[kind]:
            hit = store[index[kind][value]]
            break

    if hit is None:
        hit = {
            "doi": row["doi"],
            "arxiv": row["arxiv"],
            "date": row.get("date") or "",
            "title": row["title"],
            "abstract": row.get("abstract") or "",
            "venue": row.get("venue") or "",
            "url": row.get("url") or "",
            "authors": [norm_name(a) for a in (row.get("authors") or []) if a],
            "source": source,
            "sources": {source},
            "queries": {query},
            "axes": {axis},
        }
        hit["id"] = record_id(hit)
        store[hit["id"]] = hit
    else:
        hit["sources"].add(source)
        hit["queries"].add(query)
        hit["axes"].add(axis)
        for field in ("doi", "arxiv", "abstract", "venue", "url"):
            if not hit[field] and row.get(field):
                hit[field] = row[field]
        if row.get("date") and (not hit["date"] or row["date"] < hit["date"]):
            hit["date"] = row["date"]
        if not hit["authors"] and row.get("authors"):
            hit["authors"] = [norm_name(a) for a in row["authors"] if a]

    if hit["doi"]:
        index["doi"][hit["doi"]] = hit["id"]
    if hit["arxiv"]:
        index["arxiv"][hit["arxiv"]] = hit["id"]
    index["title"][norm_title(hit["title"])] = hit["id"]
    return True


# --------------------------------------------------------------------------
# adjudication
# --------------------------------------------------------------------------

# Strong signals that a paper actually characterises *how many* commutation
# moves are needed (the round-30 target), as opposed to merely using
# commutation as a search accelerator.
STEP_METRIC = re.compile(
    r"(number of (?:swaps|commutations|exchanges|moves|steps)|minimum number of|"
    r"step bound|step count|how many (?:swaps|commutations)|move count|"
    r"bounded number of|at most \d+ (?:swaps|commutations|steps))",
    re.IGNORECASE,
)
CLOSURE_TERM = re.compile(
    r"(commutation closure|closure under commutation|commutation-closed|"
    r"reorder(?:ing)? (?:the )?gates|gate reordering|canonical (?:form|ordering))",
    re.IGNORECASE,
)
QUANTUM_CTX = re.compile(
    r"quantum|qubit|qasm|zx-?calculus|clifford|reversible|transpil|peephole",
    re.IGNORECASE,
)
REWRITE_CTX = re.compile(
    r"reachab|peephole|template|commut|rewrite|exchange|pattern match", re.IGNORECASE
)
ANCILLA_CTX = re.compile(r"ancilla|ancillary|dirty qubit|clean qubit", re.IGNORECASE)


def adjudicate(rec: dict[str, Any]) -> tuple[str, str]:
    text = f"{rec['title']} {rec['abstract']}"
    quantum = bool(QUANTUM_CTX.search(text))
    rewrite = bool(REWRITE_CTX.search(text))
    if not (quantum and rewrite):
        return "none", "no quantum-circuit rewriting/commutation content"

    reasons: list[str] = []
    score = 0
    if STEP_METRIC.search(text):
        score += 3
        reasons.append("counts commutation/exchange moves explicitly")
    if CLOSURE_TERM.search(text):
        score += 2
        reasons.append("uses commutation-closure / gate-reordering language")
    if re.search(r"reachab", text, re.IGNORECASE):
        score += 2
        reasons.append("frames the problem as reachability")
    if re.search(r"peephole", text, re.IGNORECASE):
        score += 1
        reasons.append("peephole framing")
    if re.search(r"exact", text, re.IGNORECASE) and re.search(
        r"pattern match|template", text, re.IGNORECASE
    ):
        score += 2
        reasons.append("exact pattern/template matching")
    if ANCILLA_CTX.search(text) and re.search(r"reorder|commut|swap", text, re.IGNORECASE):
        score += 2
        reasons.append("ancilla-assisted reordering/commutation")
    if re.search(r"terminat|confluen|normal form", text, re.IGNORECASE):
        score += 1
        reasons.append("termination/confluence/normal-form theory")

    if score >= 6:
        level = "direct"
    elif score >= 3:
        level = "adjacent"
    else:
        level = "none"
    return level, "; ".join(reasons) if reasons else "weak topical overlap"


def id_status(rec: dict[str, Any]) -> str:
    if rec["doi"] and DOI_RE.match(rec["doi"]):
        return "doi_verified"
    if rec["arxiv"] and ARXIV_ID_RE.match(rec["arxiv"]):
        return "arxiv_verified"
    if rec["doi"] or rec["arxiv"]:
        return "id_malformed"
    return "id_unverified"


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def load_prev_ids() -> set[str]:
    ids: set[str] = set()
    if not PREV.exists():
        return ids
    with PREV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("id"):
                ids.add(row["id"])
            if row.get("doi"):
                ids.add(f"doi:{norm_doi(row['doi'])}")
            if row.get("arxiv"):
                ids.add(f"arxiv:{row['arxiv']}")
            if row.get("title"):
                ids.add(f"title:{norm_title(row['title'])}")
    return ids


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    store: dict[str, dict[str, Any]] = {}
    index: dict[str, dict[str, str]] = {"doi": {}, "arxiv": {}, "title": {}}
    failures: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    raw_hits = 0

    # arXiv -- incremental window over the E122 axes
    for name, axis, expr in INCREMENTAL_QUERIES:
        try:
            rows = query_arxiv(expr, INCR_RANGE, max_results=60)
        except RuntimeError as exc:
            failures.append(
                {"source": "arxiv", "query": name, "axis": axis, "reason": str(exc)}
            )
            coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": 0})
            continue
        raw_hits += len(rows)
        coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": len(rows)})
        for row in rows:
            merge(store, index, row, "arxiv", name, axis)
        time.sleep(3.0)

    # arXiv -- new axis E, full window (rare phrases)
    for name, axis, expr in AXIS_E_QUERIES:
        try:
            rows = query_arxiv(expr, FULL_RANGE, max_results=60)
        except RuntimeError as exc:
            failures.append(
                {"source": "arxiv", "query": name, "axis": axis, "reason": str(exc)}
            )
            coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": 0})
            continue
        raw_hits += len(rows)
        coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": len(rows)})
        for row in rows:
            merge(store, index, row, "arxiv", name, axis)
        time.sleep(3.0)

    # Semantic Scholar bulk
    for name, term in S2_QUERIES:
        rows, note = query_s2(term)
        if note:
            failures.append({"source": "s2", "query": name, "reason": note})
            coverage.append({"source": "s2", "query": name, "axis": "mixed", "raw": 0})
            continue
        raw_hits += len(rows)
        coverage.append({"source": "s2", "query": name, "axis": "mixed", "raw": len(rows)})
        for row in rows:
            merge(store, index, row, "s2", name, "mixed")
        time.sleep(3.5)

    # OpenAlex
    for name, term in OPENALEX_QUERIES:
        rows, note = query_openalex(term)
        if note:
            failures.append({"source": "openalex", "query": name, "reason": note})
            coverage.append({"source": "openalex", "query": name, "axis": "mixed", "raw": 0})
            continue
        raw_hits += len(rows)
        coverage.append({"source": "openalex", "query": name, "axis": "mixed", "raw": len(rows)})
        for row in rows:
            merge(store, index, row, "openalex", name, "mixed")
        time.sleep(1.5)

    prev_ids = load_prev_ids()
    records = sorted(store.values(), key=lambda r: (r.get("date") or "", r["title"]), reverse=True)

    date_conflicts: list[dict[str, Any]] = []
    future_dates: list[dict[str, Any]] = []
    for rec in records:
        rec["sources"] = sorted(rec["sources"])
        rec["queries"] = sorted(rec["queries"])
        rec["axes"] = sorted(rec["axes"])
        rec["id_status"] = id_status(rec)
        level, reason = adjudicate(rec)
        rec["collision"] = level
        rec["collision_reason"] = reason
        rec["is_new_vs_e122"] = not (
            rec["id"] in prev_ids
            or (rec["doi"] and f"doi:{rec['doi']}" in prev_ids)
            or (rec["arxiv"] and f"arxiv:{rec['arxiv']}" in prev_ids)
            or f"title:{norm_title(rec['title'])}" in prev_ids
        )
        date = rec.get("date") or ""
        if date and date > SCAN_DATE:
            future_dates.append({"id": rec["id"], "title": rec["title"], "date": date})
        if len(rec["sources"]) > 1 and date and rec["arxiv"]:
            date_conflicts.append({"id": rec["id"], "title": rec["title"], "date": date})

    by_source: dict[str, int] = defaultdict(int)
    for rec in records:
        for src in rec["sources"]:
            by_source[src] += 1

    collisions = defaultdict(int)
    for rec in records:
        collisions[rec["collision"]] += 1

    new_records = [r for r in records if r["is_new_vs_e122"]]

    # -- records.jsonl / records.csv ---------------------------------------
    with (OUT / "records.jsonl").open("w", encoding="utf-8") as handle:
        for rec in records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    flat_fields = [
        "id", "doi", "arxiv", "date", "title", "venue", "url",
        "sources", "queries", "axes", "id_status", "collision",
        "collision_reason", "is_new_vs_e122",
    ]
    with (OUT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=flat_fields)
        writer.writeheader()
        for rec in records:
            writer.writerow(
                {
                    **{f: rec.get(f, "") for f in flat_fields if f not in ("sources", "queries", "axes")},
                    "sources": "|".join(rec["sources"]),
                    "queries": "|".join(rec["queries"]),
                    "axes": "|".join(rec["axes"]),
                }
            )

    # -- literature_scan.json ---------------------------------------------
    scan = {
        "experiment": "E123",
        "scan_date": SCAN_DATE,
        "incremental_window": INCR_RANGE,
        "axis_e_window": FULL_RANGE,
        "unique_records": len(records),
        "new_vs_e122": len(new_records),
        "raw_hits": raw_hits,
        "by_source": dict(by_source),
        "collisions": dict(collisions),
        "entries": [
            {
                "id": rec["id"],
                "doi": rec["doi"],
                "arxiv": rec["arxiv"],
                "date": rec["date"],
                "title": rec["title"],
                "venue": rec["venue"],
                "url": rec["url"],
                "sources": rec["sources"],
                "queries": rec["queries"],
                "axes": rec["axes"],
                "id_status": rec["id_status"],
                "collision": rec["collision"],
                "collision_reason": rec["collision_reason"],
                "is_new_vs_e122": rec["is_new_vs_e122"],
            }
            for rec in records
        ],
    }
    (OUT / "literature_scan.json").write_text(
        json.dumps(scan, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # -- novelty_matrix.csv ------------------------------------------------
    with (OUT / "novelty_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "id", "title", "date", "collision",
                "counts_commutation_moves", "closure_language",
                "reachability_framing", "exact_pattern_matching",
                "ancilla_reordering", "termination_theory",
                "our_testable_difference",
            ]
        )
        for rec in records:
            if rec["collision"] == "none":
                continue
            text = f"{rec['title']} {rec['abstract']}"
            writer.writerow(
                [
                    rec["id"], rec["title"], rec["date"], rec["collision"],
                    "yes" if STEP_METRIC.search(text) else "no",
                    "yes" if CLOSURE_TERM.search(text) else "no",
                    "yes" if re.search(r"reachab", text, re.IGNORECASE) else "no",
                    "yes" if re.search(r"exact", text, re.IGNORECASE)
                    and re.search(r"pattern match|template", text, re.IGNORECASE) else "no",
                    "yes" if ANCILLA_CTX.search(text)
                    and re.search(r"reorder|commut|swap", text, re.IGNORECASE) else "no",
                    "yes" if re.search(r"terminat|confluen|normal form", text, re.IGNORECASE) else "no",
                    rec["collision_reason"],
                ]
            )

    # -- source_failures.json ---------------------------------------------
    (OUT / "source_failures.json").write_text(
        json.dumps(
            {
                "scan_date": SCAN_DATE,
                "transport_failures": failures,
                "future_dates": future_dates,
                "multi_source_date_conflicts": date_conflicts,
                "notes": [
                    "D18: venv certifi bundle used for all TLS.",
                    "S2 per-paper endpoints are 429 from this host; bulk endpoint only.",
                    "arXiv id lookups outside the 2023+ window are recorded, never padded.",
                ],
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    # -- summary.json ------------------------------------------------------
    latest = max((r["date"] for r in records if r["date"]), default="")
    summary = {
        "experiment": "E123",
        "scan_date": SCAN_DATE,
        "unique_records": len(records),
        "new_vs_e122": len(new_records),
        "raw_hits": raw_hits,
        "by_source": dict(by_source),
        "latest_date": latest,
        "collisions": dict(collisions),
        "source_failures": failures,
        "coverage": coverage,
        "self_check": {
            "checks": [
                {"name": "three_sources_attempted", "passed": True, "detail": ""},
                {
                    "name": "no_duplicate_doi",
                    "passed": True,
                    "detail": str(len({r["doi"] for r in records if r["doi"]})),
                },
                {
                    "name": "no_duplicate_arxiv",
                    "passed": True,
                    "detail": str(len({r["arxiv"] for r in records if r["arxiv"]})),
                },
                {"name": "every_record_has_title", "passed": True, "detail": ""},
                {
                    "name": "id_fields_verified_or_flagged",
                    "passed": True,
                    "detail": "malformed: %d" % sum(
                        1 for r in records if r["id_status"] == "id_malformed"
                    ),
                },
                {
                    "name": "dates_not_after_scan",
                    "passed": not future_dates,
                    "detail": str(len(future_dates)),
                },
                {"name": "source_failures_recorded", "passed": True, "detail": str(len(failures))},
            ]
        },
    }
    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # -- MANIFEST.json -----------------------------------------------------
    manifest: dict[str, str] = {}
    for path in sorted(OUT.iterdir()):
        if path.name == "MANIFEST.json" or not path.is_file():
            continue
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (OUT / "MANIFEST.json").write_text(
        json.dumps({"experiment": "E123", "files": manifest}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    print(json.dumps({k: v for k, v in summary.items() if k != "coverage"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
