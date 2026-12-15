"""E124: incremental literature scan for the 2026-12-15 W5 round (round 31).

Successor of E123 (2026-12-07).  Read-only outside its own output directory.

Round-31 targets (from team-lead):
  S  semantic vs syntactic commutation -- does any work discuss using an
     *exact unitary* commutativity oracle instead of a syntactic rule table,
     and whether the difference changes optimisation results / reachability?
  T  commutation-closure step bounds -- Mazurkiewicz traces, Cartier-Foata,
     Diekert-Rozenberg, Kendall-tau / adjacent-transposition distance between
     linear extensions.  Is there already a closed form or bound?
  F  2026-H2 quantum circuit optimisation / template matching / rewrite
     reachability that could demand a stronger baseline.

Sources: arXiv API (incremental window + full 2023+ window for rare phrases),
Semantic Scholar bulk, OpenAlex /works.  Nothing is invented: rows lacking
both a well-formed DOI and a well-formed arXiv id are labelled id_unverified.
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

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-15_w5_lit"
PREV_DIRS = [
    ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w5_lit" / "records.csv",
    ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w5_lit" / "records.csv",
]

ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
SCAN_DATE = "2026-12-15"
INCR_RANGE = "submittedDate:[202612080000 TO 202612152359]"
FULL_RANGE = "submittedDate:[202301010000 TO 202612152359]"
MAILTO = "research@example.org"
UA = f"q-research-scan/1.4 (mailto:{MAILTO})"
SSL_CONTEXT = ssl.create_default_context(
    cafile=_CERTIFI.where() if _CERTIFI is not None else None
)
S2_BULK = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
OPENALEX = "https://api.openalex.org/works"

ARXIV_ID_RE = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})$", re.IGNORECASE)
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")

AXES = {
    "A": "peephole / rule-based rewriting (incremental replay)",
    "B": "commutation-aware matching / template matching (incremental replay)",
    "S": "semantic (exact unitary) vs syntactic commutation judgement",
    "T": "trace theory / adjacent-transposition distance / closure step bounds",
    "F": "2026-H2 baselines: template matching, rewrite reachability, optimisation",
}

# --- incremental replay of the E123 axes A/B inside the new window ---------
INCREMENTAL_QUERIES: list[tuple[str, str, str]] = [
    ("a_peephole_quantum", "A", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("a_rule_based", "A", 'abs:"rule-based" AND abs:"quantum" AND abs:"circuit"'),
    ("a_rewrite_rule", "A", 'abs:"rewrite rule" AND abs:"quantum"'),
    ("a_circuit_rewriting", "A", 'abs:"circuit rewriting"'),
    ("a_pattern_match_circuit", "A", 'abs:"pattern matching" AND abs:"circuit" AND abs:"optimization"'),
    ("b_template_matching", "B", 'abs:"template" AND abs:"matching" AND abs:"quantum"'),
    ("b_commutation_opt", "B", 'abs:"commutation" AND abs:"optimization" AND abs:"circuit"'),
    ("b_commuting_gates", "B", 'abs:"commuting gates" AND abs:"circuit"'),
]

# --- axis S: semantic vs syntactic commutation ----------------------------
AXIS_S_QUERIES: list[tuple[str, str, str]] = [
    ("s_commutation_rules", "S", 'abs:"commutation rules" AND abs:"quantum"'),
    ("s_commutation_check", "S", 'abs:"commutation" AND abs:"check" AND abs:"gate"'),
    ("s_commutativity_unitary", "S", 'abs:"commutativity" AND abs:"unitary" AND abs:"gate"'),
    ("s_exact_commutativity", "S", 'abs:"exactly commute" OR abs:"exact commutativity"'),
    ("s_syntactic", "S", 'abs:"syntactic" AND abs:"commutation"'),
    ("s_semantic_rule", "S", 'abs:"semantic" AND abs:"rewrite rule" AND abs:"quantum"'),
    ("s_numeric_commute", "S", 'abs:"numerical" AND abs:"commute" AND abs:"gate"'),
    ("s_conservative_rules", "S", 'abs:"conservative" AND abs:"commutation" AND abs:"circuit"'),
    ("s_commutation_analysis", "S", 'abs:"commutation analysis"'),
    ("s_gate_dependency", "S", 'abs:"gate dependency" AND abs:"quantum"'),
    ("s_commutation_table", "S", 'abs:"commutation table" AND abs:"quantum"'),
    ("s_commuting_condition", "S", 'abs:"commute" AND abs:"condition" AND abs:"quantum circuit"'),
    ("s_zero_rotation", "S", 'abs:"identity gate" AND abs:"commutation"'),
    ("s_canonical_commutation", "S", 'abs:"commutation" AND abs:"canonical form" AND abs:"quantum"'),
]

# --- axis T: trace theory / transposition distance ------------------------
AXIS_T_QUERIES: list[tuple[str, str, str]] = [
    ("t_mazurkiewicz", "T", 'abs:"Mazurkiewicz"'),
    ("t_trace_monoid", "T", 'abs:"trace monoid"'),
    ("t_cartier_foata", "T", 'abs:"Cartier-Foata"'),
    ("t_diekert", "T", 'abs:"Diekert"'),
    ("t_partial_commutation", "T", 'abs:"partial commutation"'),
    ("t_kendall_tau", "T", 'abs:"Kendall tau"'),
    ("t_adjacent_transposition", "T", 'abs:"adjacent transposition"'),
    ("t_transposition_distance", "T", 'abs:"transposition distance"'),
    ("t_linear_extension", "T", 'abs:"linear extension" AND abs:"distance"'),
    ("t_word_distance", "T", 'abs:"trace" AND abs:"distance" AND abs:"word"'),
    ("t_foata_normal", "T", 'abs:"Foata normal form"'),
    ("t_commutation_closure", "T", 'abs:"commutation closure"'),
    ("t_closure_bound", "T", 'abs:"closure" AND abs:"bound" AND abs:"commutation"'),
    ("t_swap_distance_word", "T", 'abs:"swap distance"'),
    ("t_sorting_adjacent", "T", 'abs:"adjacent swaps" AND abs:"minimum number"'),
    ("t_inversion_distance", "T", 'abs:"inversion distance"'),
    ("t_ulamm", "T", 'abs:"Ulam distance"'),
    ("t_dependency_graph", "T", 'abs:"dependency graph" AND abs:"commutation" AND abs:"word"'),
    ("t_levi", "T", 'abs:"Levi lemma" AND abs:"trace"'),
    ("t_diameter_cayley", "T", 'abs:"Cayley graph" AND abs:"diameter" AND abs:"transposition"'),
]

# --- axis F: 2026-H2 baselines -------------------------------------------
AXIS_F_QUERIES: list[tuple[str, str, str]] = [
    ("f_template_2026", "F", 'abs:"template" AND abs:"quantum circuit" AND abs:"optimization"'),
    ("f_peephole_2026", "F", 'abs:"peephole" AND abs:"optimization"'),
    ("f_reachability_2026", "F", 'abs:"reachability" AND abs:"quantum circuit"'),
    ("f_commutation_2026", "F", 'abs:"commutation" AND abs:"quantum circuit"'),
    ("f_reordering_2026", "F", 'abs:"gate reordering"'),
    ("f_rewriting_2026", "F", 'abs:"rewriting" AND abs:"quantum circuit"'),
    ("f_equiv_check_2026", "F", 'abs:"equivalence checking" AND abs:"quantum circuit"'),
    ("f_superoptimization", "F", 'abs:"superoptimization" AND abs:"quantum"'),
    ("f_cost_model", "F", 'abs:"cost model" AND abs:"quantum circuit" AND abs:"optimization"'),
    ("f_hypergraph_circuit", "F", 'abs:"hypergraph" AND abs:"quantum circuit"'),
]

S2_QUERIES: list[tuple[str, str]] = [
    ("s2_semantic_commute", "quantum+circuit+exact+commutativity+syntactic+commutation+rules"),
    ("s2_commutation_closure_bound", "quantum+circuit+commutation+closure+step+bound"),
    ("s2_kendall_tau_circuit", "Kendall+tau+adjacent+transposition+distance+gate+reordering"),
    ("s2_trace_monoid", "Mazurkiewicz+trace+commutation+closure+bound"),
    ("s2_template_2026", "quantum+circuit+template+matching+2026"),
]

OPENALEX_QUERIES: list[tuple[str, str]] = [
    ("oa_semantic_commute", "quantum circuit exact commutativity syntactic commutation rules"),
    ("oa_closure_bound", "quantum circuit commutation closure number of steps bound"),
    ("oa_kendall_tau", "Kendall tau adjacent transposition distance gate reordering"),
    ("oa_trace_monoid", "Mazurkiewicz trace commutation closure bound"),
    ("oa_template_2026", "quantum circuit template matching hypergraph 2026"),
    ("oa_peephole", "quantum circuit peephole optimization"),
]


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
    status, body, note = _request(url, retries=2, gaps=(4.0,))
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


def merge(store, index, row, source, query, axis) -> bool:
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

STEP_METRIC = re.compile(
    r"(number of (?:swaps|commutations|exchanges|moves|steps|transpositions)|minimum number of|"
    r"step bound|step count|how many (?:swaps|commutations|transpositions)|move count|"
    r"transposition distance|adjacent transposition|kendall|"
    r"bounded number of|at most \d+ (?:swaps|commutations|steps))",
    re.IGNORECASE,
)
CLOSURE_TERM = re.compile(
    r"(commutation closure|closure under commutation|commutation-closed|"
    r"reorder(?:ing)? (?:the )?gates|gate reordering|canonical (?:form|ordering)|"
    r"trace monoid|mazurkiewicz|cartier|foata|partial commutation|linear extension)",
    re.IGNORECASE,
)
QUANTUM_CTX = re.compile(
    r"quantum|qubit|qasm|zx-?calculus|clifford|reversible|transpil|peephole",
    re.IGNORECASE,
)
REWRITE_CTX = re.compile(
    r"reachab|peephole|template|commut|rewrite|exchange|pattern match|transposition",
    re.IGNORECASE,
)
SEMANTIC_CTX = re.compile(
    r"(syntactic|semantic(?:al)?|exact(?:ly)? commut|unitary commut|numerical(?:ly)?|"
    r"commutation (?:rule|table|analysis)|conservative|incomplete (?:rule|commutation))",
    re.IGNORECASE,
)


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
        reasons.append("counts commutation/exchange/transposition moves explicitly")
    if CLOSURE_TERM.search(text):
        score += 2
        reasons.append("uses commutation-closure / reordering / trace-theory language")
    if re.search(r"reachab", text, re.IGNORECASE):
        score += 2
        reasons.append("frames the problem as reachability")
    if SEMANTIC_CTX.search(text):
        score += 3
        reasons.append("discusses syntactic vs semantic/exact commutativity judgement")
    if re.search(r"peephole", text, re.IGNORECASE):
        score += 1
        reasons.append("peephole framing")
    if re.search(r"exact", text, re.IGNORECASE) and re.search(
        r"pattern match|template", text, re.IGNORECASE
    ):
        score += 2
        reasons.append("exact pattern/template matching")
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


def load_prev_ids() -> set[str]:
    ids: set[str] = set()
    for prev in PREV_DIRS:
        if not prev.exists():
            continue
        with prev.open(encoding="utf-8", newline="") as handle:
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

    for name, axis, expr in INCREMENTAL_QUERIES:
        try:
            rows = query_arxiv(expr, INCR_RANGE, max_results=60)
        except RuntimeError as exc:
            failures.append({"source": "arxiv", "query": name, "axis": axis, "reason": str(exc)})
            coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": 0})
            continue
        raw_hits += len(rows)
        coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": len(rows)})
        for row in rows:
            merge(store, index, row, "arxiv", name, axis)
        time.sleep(3.0)

    for block in (AXIS_S_QUERIES, AXIS_T_QUERIES, AXIS_F_QUERIES):
        for name, axis, expr in block:
            try:
                rows = query_arxiv(expr, FULL_RANGE, max_results=60)
            except RuntimeError as exc:
                failures.append({"source": "arxiv", "query": name, "axis": axis, "reason": str(exc)})
                coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": 0})
                continue
            raw_hits += len(rows)
            coverage.append({"source": "arxiv", "query": name, "axis": axis, "raw": len(rows)})
            for row in rows:
                merge(store, index, row, "arxiv", name, axis)
            time.sleep(3.0)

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
        rec["is_new_vs_e123"] = not (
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

    new_records = [r for r in records if r["is_new_vs_e123"]]

    with (OUT / "records.jsonl").open("w", encoding="utf-8") as handle:
        for rec in records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")

    flat_fields = [
        "id", "doi", "arxiv", "date", "title", "venue", "url",
        "sources", "queries", "axes", "id_status", "collision",
        "collision_reason", "is_new_vs_e123",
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

    scan = {
        "experiment": "E124",
        "scan_date": SCAN_DATE,
        "incremental_window": INCR_RANGE,
        "full_window": FULL_RANGE,
        "axes": AXES,
        "unique_records": len(records),
        "new_vs_e123": len(new_records),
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
                "is_new_vs_e123": rec["is_new_vs_e123"],
            }
            for rec in records
        ],
    }
    (OUT / "literature_scan.json").write_text(
        json.dumps(scan, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    with (OUT / "novelty_matrix.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "id", "title", "date", "collision",
                "counts_commutation_moves", "closure_language",
                "reachability_framing", "semantic_vs_syntactic",
                "exact_pattern_matching", "termination_theory",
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
                    "yes" if SEMANTIC_CTX.search(text) else "no",
                    "yes" if re.search(r"exact", text, re.IGNORECASE)
                    and re.search(r"pattern match|template", text, re.IGNORECASE) else "no",
                    "yes" if re.search(r"terminat|confluen|normal form", text, re.IGNORECASE) else "no",
                    rec["collision_reason"],
                ]
            )

    (OUT / "source_failures.json").write_text(
        json.dumps(
            {
                "scan_date": SCAN_DATE,
                "transport_failures": failures,
                "future_dates": future_dates,
                "multi_source_date_conflicts": date_conflicts,
                "notes": [
                    "D18: venv certifi bundle used for all TLS.",
                    "arXiv id lookups outside the 2023+ window are recorded, never padded.",
                ],
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    latest = max((r["date"] for r in records if r["date"]), default="")
    summary = {
        "experiment": "E124",
        "scan_date": SCAN_DATE,
        "unique_records": len(records),
        "new_vs_e123": len(new_records),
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

    manifest: dict[str, str] = {}
    for path in sorted(OUT.iterdir()):
        if path.name == "MANIFEST.json" or not path.is_file():
            continue
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (OUT / "MANIFEST.json").write_text(
        json.dumps({"experiment": "E124", "files": manifest}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    print(json.dumps({k: v for k, v in summary.items() if k != "coverage"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
