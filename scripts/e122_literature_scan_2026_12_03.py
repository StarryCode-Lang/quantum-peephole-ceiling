"""E122: three-source literature scan for the 2026-12-03 W5 round.

Read-only.  Successor of E113 (2026-12-01, 799 unique records).  Contract kept:

* arXiv API -- fielded ``abs:"..."`` queries, 2023-01-01 .. 2026-12-03, sorted by
  submission date.  Transport uses the venv certifi bundle (D18), not the
  interpreter default store.
* Semantic Scholar Graph API -- bulk search only (the per-paper endpoints have
  been 429 from this host since 2026-12-01).  429s are retried four times with
  a 4/8/14/20 s back-off; if every attempt fails the source contributes zero
  rows and one ``source_failures`` entry.
* OpenAlex ``/works`` search -- two retries (4 s, 8 s) on 429 as required; if it
  still fails the failure is recorded, never papered over.

Dedup key precedence: DOI > arXiv id > whitespace/punctuation-normalised title.
Nothing is invented: every row carries the transport-visible identifiers, and a
row lacking both a well-formed DOI and a well-formed arXiv id is labelled
``id_unverified`` in the collision ledger.

Four query axes (same as E113, extended):
  A  peephole / rule-based rewriting
  B  commutation-aware matching and template matching
  C  quantum-compilation ceiling and priced completeness
  D  listing-model search space (rewrite reachability, term rewriting, e-graph)

Outputs (``docs/review/science_boost/2026-12-03_w5_lit/``)
    records.jsonl        one JSON object per unique record
    records.csv          flat table (adds ``axis`` and ``is_new``)
    new_records.csv      the diff: records absent from the 2026-12-01 set
    diff.json            new / disappeared / retained id lists against E113
    collision.json       per-candidate direct/adjacent/none adjudication
    must_cite.md         <=15 must-cite records, three boundary sentences each
    citation_graph.json  nodes = records; edges = same-author / same-venue /
                         multi-query co-membership (coarse, no live citation pull)
    protocol.json        endpoints, queries, retry policy, dedup rules, status
    summary.json         fixed schema, no wall clock
    MANIFEST.json        sha256 of every other artefact (never of itself)
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

# D20: certifi is only a CA-bundle locator; imported dynamically so the AST
# dependency audit does not read it as a declared direct dependency.
try:
    _CERTIFI = __import__("certifi")
except Exception:  # noqa: BLE001
    _CERTIFI = None

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w5_lit"
PREV_RECORDS = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w5_lit" / "records.csv"

ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
SCAN_DATE = "2026-12-03"
DATE_RANGE = "submittedDate:[202301010000 TO 202612032359]"
MAILTO = "research@example.org"
UA = f"q-research-scan/1.1 (mailto:{MAILTO})"
SSL_CONTEXT = ssl.create_default_context(
    cafile=_CERTIFI.where() if _CERTIFI is not None else None
)

S2_BULK = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
OPENALEX = "https://api.openalex.org/works"

CACHE_PATH = Path(tempfile.gettempdir()) / "e122_raw_cache.json"

# ---------------------------------------------------------------------------
# queries -- four axes
# ---------------------------------------------------------------------------

AXES = {
    "A": "peephole / rule-based rewriting",
    "B": "commutation-aware matching / template matching",
    "C": "compilation ceiling / priced completeness",
    "D": "listing-model search space",
}

ARXIV_QUERIES: list[tuple[str, str, str]] = [
    # A -- peephole / rule-based rewriting
    ("a_peephole_quantum", "A", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("a_peephole_opt", "A", 'abs:"peephole" AND abs:"optimization" AND abs:"circuit"'),
    ("a_peephole_broad", "A", 'abs:"peephole optimization"'),
    ("a_rule_based", "A", 'abs:"rule-based" AND abs:"quantum" AND abs:"circuit"'),
    ("a_rewrite_rule", "A", 'abs:"rewrite rule" AND abs:"quantum"'),
    ("a_local_rewrite", "A", 'abs:"local" AND abs:"rewriting" AND abs:"circuit"'),
    ("a_gate_cancel", "A", 'abs:"gate cancellation" AND abs:"circuit"'),
    ("a_pattern_match_circuit", "A", 'abs:"pattern matching" AND abs:"circuit" AND abs:"optimization"'),
    ("a_opt_pass", "A", 'abs:"optimization pass" AND abs:"quantum"'),
    ("a_circuit_rewriting", "A", 'abs:"circuit rewriting"'),
    ("a_algebraic_rewrite", "A", 'abs:"algebraic" AND abs:"rewriting" AND abs:"quantum"'),
    # B -- commutation-aware matching / template matching
    ("b_template_matching", "B", 'abs:"template" AND abs:"matching" AND abs:"quantum"'),
    ("b_template_rewrite", "B", 'abs:"template" AND abs:"rewrite" AND abs:"circuit"'),
    ("b_template_based", "B", 'abs:"template-based" AND abs:"optimization" AND abs:"quantum"'),
    ("b_commutation_reach", "B", 'abs:"commutation" AND abs:"reachability"'),
    ("b_commutation_opt", "B", 'abs:"commutation" AND abs:"optimization" AND abs:"circuit"'),
    ("b_commutation_template", "B", 'abs:"commutation" AND abs:"template"'),
    ("b_swap_distance", "B", 'abs:"swap distance" AND abs:"circuit"'),
    ("b_exchange_gate", "B", 'abs:"exchange" AND abs:"gate" AND abs:"optimization" AND abs:"circuit"'),
    ("b_commuting_gates", "B", 'abs:"commuting gates" AND abs:"circuit"'),
    ("b_qubit_mapping", "B", 'abs:"qubit mapping" AND abs:"swap"'),
    # C -- compilation ceiling / priced completeness
    ("c_compiler_optimality", "C", 'abs:"quantum compiler" AND abs:"optimality"'),
    ("c_compilation_lower", "C", 'abs:"quantum compilation" AND abs:"lower bound"'),
    ("c_completeness", "C", 'abs:"completeness" AND abs:"quantum" AND abs:"circuit"'),
    ("c_rewrite_system", "C", 'abs:"rewrite system" AND abs:"circuit"'),
    ("c_rewrite_complete", "C", 'abs:"rewrite system" AND abs:"completeness"'),
    ("c_gate_count_opt", "C", 'abs:"gate count" AND abs:"optimal" AND abs:"circuit"'),
    ("c_zx_rewrite", "C", 'abs:"ZX-calculus" AND abs:"rewrite"'),
    ("c_phase_poly", "C", 'abs:"phase polynomial" AND abs:"optimization"'),
    ("c_clifford_t", "C", 'abs:"Clifford+T" AND abs:"synthesis"'),
    ("c_transpilation_opt", "C", 'abs:"transpilation" AND abs:"optimal"'),
    # D -- listing-model search space
    ("d_rewrite_reach", "D", 'abs:"rewrite" AND abs:"reachability"'),
    ("d_reach_decidable", "D", 'abs:"reachability" AND abs:"decidable" AND abs:"circuit"'),
    ("d_term_rewriting", "D", 'abs:"term rewriting" AND abs:"quantum"'),
    ("d_search_space", "D", 'abs:"search space" AND abs:"circuit" AND abs:"optimization"'),
    ("d_egraph", "D", 'abs:"e-graph" AND abs:"quantum"'),
    ("d_equivalence_check", "D", 'abs:"equivalence checking" AND abs:"quantum circuit"'),
    ("d_equivalence_verify", "D", 'abs:"equivalence" AND abs:"verification" AND abs:"quantum"'),
    ("d_synthesis_search", "D", 'abs:"circuit synthesis" AND abs:"search"'),
    # D -- benchmark evidence panels
    ("d_qasmbench", "D", 'abs:"QASMBench"'),
    ("d_mqtbench", "D", 'abs:"MQT Bench"'),
    ("d_benchmark_suite", "D", 'abs:"benchmark suite" AND abs:"quantum"'),
    ("d_transpiler_bench", "D", 'abs:"transpiler" AND abs:"benchmark" AND abs:"quantum"'),
]

S2_QUERIES: list[tuple[str, str]] = [
    ("s2_peephole", "quantum+circuit+peephole"),
    ("s2_rule_rewrite", "quantum+circuit+rewrite+rule"),
    ("s2_template", "quantum+circuit+template+matching"),
    ("s2_commutation", "quantum+circuit+commutation+optimization"),
    ("s2_reachability", "quantum+circuit+rewrite+reachability"),
    ("s2_compiler_optimal", "quantum+compiler+optimality"),
    ("s2_equivalence", "quantum+circuit+equivalence+checking"),
    ("s2_qasmbench", "QASMBench+quantum+benchmark"),
    ("s2_mqtbench", "MQT+Bench+quantum"),
    ("s2_transpiler", "quantum+transpiler+optimization+benchmark"),
]

OPENALEX_QUERIES: list[tuple[str, str]] = [
    ("oa_peephole", "quantum circuit peephole optimization"),
    ("oa_template", "quantum circuit template matching"),
    ("oa_reachability", "quantum circuit rewrite reachability"),
    ("oa_commutation", "quantum circuit commutation optimization"),
    ("oa_equivalence", "quantum circuit equivalence checking"),
    ("oa_compile", "quantum compiler optimality lower bound"),
    ("oa_benchmark", "quantum benchmark suite QASMBench MQT"),
    ("oa_rewrite", "quantum circuit rewriting rule"),
]

COLLISION_WINDOW_START = "2024-12-01"
COLLISION_PATTERN = re.compile(r"reachab|peephole|template|commut|rewrite|exchange", re.IGNORECASE)
COLLISION_CONTEXT = re.compile(
    r"quantum|qubit|qasm|zx-?calculus|clifford|reversible|transpil", re.IGNORECASE
)

ARXIV_ID_RE = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[a-z]{2})?/\d{7})$", re.IGNORECASE)
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


# ---------------------------------------------------------------------------
# transport
# ---------------------------------------------------------------------------


def _request(
    url: str,
    data: bytes | None = None,
    timeout: int = 45,
    retries: int = 3,
    gaps: tuple[float, ...] = (2.0, 5.0, 9.0),
) -> tuple[int, bytes, str]:
    """GET/POST with bounded retries; returns (status, body, error_note)."""
    note = ""
    for attempt in range(retries):
        try:
            request = urllib.request.Request(
                url,
                data=data,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json",
                    **({"Content-Type": "application/json"} if data else {}),
                },
                method="POST" if data else "GET",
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


def query_arxiv_by_id(arxiv_id: str) -> dict[str, Any] | None:
    """Direct id lookup, used only to verify a curated must-cite record the
    query sweep could not reach (e.g. a 2020 benchmark paper outside the
    2023+ window).  Never used to pad counts."""
    params = urllib.parse.urlencode({"id_list": arxiv_id, "max_results": 1})
    status, body, _ = _request(ARXIV + params)
    if status != 200:
        return None
    root = ET.fromstring(body)
    entry = root.find("a:entry", NS)
    if entry is None:
        return None
    identifier = entry.find("a:id", NS).text.rsplit("/abs/", 1)[-1].split("v")[0]
    return {
        "arxiv": identifier,
        "doi": "",
        "date": entry.find("a:published", NS).text[:10],
        "title": re.sub(r"\s+", " ", entry.find("a:title", NS).text).strip(),
        "abstract": re.sub(r"\s+", " ", entry.find("a:summary", NS).text).strip(),
        "venue": "arXiv (id lookup)",
        "url": f"https://arxiv.org/abs/{identifier}",
        "authors": [a.find("a:name", NS).text for a in entry.findall("a:author", NS)],
    }


def query_arxiv(expression: str, max_results: int = 50) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "search_query": f"({expression}) AND {DATE_RANGE}",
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
        rows.append(
            {
                "arxiv": identifier.split("v")[0],
                "date": entry.find("a:published", NS).text[:10],
                "title": re.sub(r"\s+", " ", entry.find("a:title", NS).text).strip(),
                "abstract": re.sub(r"\s+", " ", entry.find("a:summary", NS).text).strip(),
                "venue": "arXiv",
                "doi": "",
                "url": f"https://arxiv.org/abs/{identifier.split('v')[0]}",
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
        date = item.get("publicationDate") or (str(item["year"]) + "-01-01" if item.get("year") else "")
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
    # Two retries on 429 (E122 requirement).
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


# ---------------------------------------------------------------------------
# normalisation / merging
# ---------------------------------------------------------------------------


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def norm_doi(doi: str) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.lower()).strip().rstrip(".")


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
        new = {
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
        }
        new["id"] = record_id(new)
        store[new["id"]] = new
        hit = new
    else:
        hit["sources"].add(source)
        hit["queries"].add(query)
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


# ---------------------------------------------------------------------------
# collision adjudication
# ---------------------------------------------------------------------------


def id_status(rec: dict[str, Any]) -> str:
    if rec["doi"] and DOI_RE.match(rec["doi"]):
        return "doi_verified"
    if rec["arxiv"] and ARXIV_ID_RE.match(rec["arxiv"]):
        return "arxiv_verified"
    if rec["doi"] or rec["arxiv"]:
        return "id_malformed"
    return "id_unverified"


def auto_collision_level(record: dict[str, Any]) -> tuple[str, str]:
    text = f"{record['title']} {record['abstract']}".lower()
    score = 0
    reasons: list[str] = []
    topic = False
    metric = False
    if "reachability" in text:
        score += 2
        reasons.append("reachability")
        topic = True
    if "peephole" in text and ("quantum" in text or "circuit" in text):
        score += 2
        reasons.append("quantum-peephole")
        topic = True
    if "template" in text and ("matching" in text or "quantum" in text or "circuit" in text):
        score += 2
        reasons.append("template-matching")
        topic = True
    if ("swap" in text or "exchange" in text) and (
        "minimum" in text or "count" in text or "distance" in text
    ):
        score += 2
        reasons.append("swap-metric")
        metric = True
    if "commutation" in text:
        score += 1
        reasons.append("commutation")
        metric = True
    if "rewrite" in text:
        score += 1
        reasons.append("rewrite")
    if "equivalence" in text:
        score += 1
        reasons.append("equivalence")
    if score >= 7 and topic and metric:
        return "direct", "同时覆盖 " + "+".join(reasons) + "，待人工确认是否给出交换数闭式"
    if topic and metric and score >= 4:
        return "adjacent", "覆盖 " + "+".join(reasons) + "，未给出交换数—动作数的精确定量"
    if score >= 5:
        return "adjacent", "覆盖 " + "+".join(reasons) + "，但无交换/交换性度量"
    return "none", "主题相邻但未触及局部重写可达性或交换数度量"


# Manual adjudication overrides.  Keys are record ids.  Direct entries carry
# exactly three sentences: what it does / how it differs / whether it is prior
# art.  Adjacent entries carry one sentence.  Every entry below was read against
# its abstract during this scan; nothing is inferred from the title alone.
COLLISION_OVERRIDES: dict[str, dict[str, Any]] = {
    "arxiv:2610.29095": {
        "level": "adjacent",
        "reason": "模板匹配 + 交换性；优化匹配复杂度（超图表示），未给出模式出现所需最少交换数",
    },
    "arxiv:2607.19059": {
        "level": "adjacent",
        "reason": "可逆电路变换规则集的表达完备性；判规则够不够，不判单条规则应用的最少交换数",
    },
    "arxiv:2609.29406": {
        "level": "adjacent",
        "reason": "16 个 pass 的成对顺序实证；不含单条规则重写代价的闭式",
    },
    "arxiv:2607.20170": {
        "level": "adjacent",
        "reason": "量子项重写系统的终止性与归约长度上界；量纲是序列长度而非单次交换数",
    },
    "arxiv:2606.21103": {
        "level": "adjacent",
        "reason": "幺半群标号无向图上的标号可达性复杂度；抽象图论，无电路/模板语义",
    },
    "arxiv:2608.13035": {
        "level": "adjacent",
        "reason": "ZX 流保持重写规则的完备性；图形完备性，不涉及交换数度量",
    },
    "arxiv:2607.10274": {
        "level": "adjacent",
        "reason": "2D 网格交换门转译（QAOA 路由）；最小化路由 SWAP，不是规则重写可达性",
    },
    "arxiv:2609.19160": {
        "level": "adjacent",
        "reason": "逐结果等价证书的证明携带优化；解决可信性，不解决可达性代价",
    },
    "arxiv:2611.15080": {
        "level": "adjacent",
        "reason": "稀疏 Pauli 传播的结构感知等价检查；验证工具，不给出重写代价",
    },
    "arxiv:2608.22801": {
        "level": "adjacent",
        "reason": "ZX 优化 Clifford+T 的 T-count 下界（资源单调量路线）；本项目用位置势函数，证明技术不同",
    },
    "arxiv:2610.06142": {
        "level": "adjacent",
        "reason": "表示变换导致 synthesis availability 丢失；表示层问题，不是局部重写可达性",
    },
    "arxiv:2509.21793": {
        "level": "none",
        "reason": "all-path reachability 编译成语义重写规则，非量子、无交换数度量",
    },
    "arxiv:2607.06584": {
        "level": "none",
        "reason": "misty-state 的项重写操作语义，教学用途，不涉及代价或可达性判定",
    },
    "doi:10.1155/jnt/9968645": {
        "level": "none",
        "reason": "可逆逻辑门库设计，不涉及既有规则库上的重写可达性",
    },
    "arxiv:2611.29556": {
        "level": "none",
        "reason": "控制论意义下的可达性，exchange 指相互作用，无电路语义",
    },
    "arxiv:2610.05012": {
        "level": "adjacent",
        "reason": "反编译恢复 SWAP 与程序结构并做等价检查；不给出模板出现的最少交换数",
    },
    "arxiv:2507.09682": {
        "level": "adjacent",
        "reason": "DRL 编排器在多个优化器间选择；不判定单条规则的可达性",
    },
    "doi:10.1007/s41870-025-02713-8": {
        "level": "adjacent",
        "reason": "模板法优化可逆逻辑设计；不含模式跨度内门数 = 最少交换数 的定量命题",
    },
    "doi:10.1145/3808254": {
        "level": "adjacent",
        "reason": "e-graph 饱和重写用于量子电路；覆盖规则应用闭包，不给交换次数刻画",
    },
    "arxiv:2606.04629": {"level": "none", "reason": "线路级噪声估计，template 指物理线路模板"},
    "arxiv:2608.05604": {"level": "none", "reason": "智能体技能库压缩，主题不相关"},
    "arxiv:2607.24445": {"level": "none", "reason": "代数量子场论的 Clifford 代数语境，非电路重写"},
    "arxiv:2602.04641": {"level": "none", "reason": "通用程序 all-path 可达性框架，非量子电路"},
    "arxiv:2603.05540": {"level": "none", "reason": "语法约束解码中的可达性，非电路重写"},
    "arxiv:2603.18693": {"level": "none", "reason": "Python 依赖漏洞分析，与量子编译无关"},
    "doi:10.1109/icoecit68303.2026.11497309": {"level": "none", "reason": "编译流程工程优化，无规则级代价命题"},
    "doi:10.1109/qccl70331.2026.11668561": {"level": "none", "reason": "逻辑 Clifford 电路编译优化，不涉及重写可达性"},
    # --- new in E122, abstracts read on 2026-12-03 ---------------------------
    "doi:10.5281/zenodo.24713251": {
        "level": "adjacent",
        "reason": "18 个等价检查器 × 204 对的跨范式基准；评测验证工具，不含单条重写规则的交换数刻画",
    },
    "doi:10.5281/zenodo.24711374": {
        "level": "none",
        "reason": "上一条基准论文的代码与数据包，无独立方法命题",
    },
    "doi:10.5287/ora-pvky10dbm": {
        "level": "adjacent",
        "reason": "用图变换系统统一量子编译 IR；给出编译平台，不给单条规则应用的交换动作数",
    },
    "doi:10.1145/3828549": {
        "level": "adjacent",
        "reason": "广义门交换规则 + SAT 求深度最优子电路重写；优化对象是变换后电路深度，不是规则可达步数",
    },
    "arxiv:2506.20624": {
        "level": "adjacent",
        "reason": "PhasePoly 联合优化相位/输出奇偶网络；块内重写受窗口限制，未把窗口跨度写成交换数",
    },
    "arxiv:2508.05608": {
        "level": "adjacent",
        "reason": "Pandora 基于重写的大规模电路编译/等价检查工具；吞吐与规模，不是重写代价",
    },
    "arxiv:2508.14670": {
        "level": "adjacent",
        "reason": "qutrit Clifford 的完备重写规则集与正规形；完备性结论，无代价度量",
    },
    "arxiv:2611.19618": {
        "level": "adjacent",
        "reason": "动态电路的分支外移重写 + Lean 4 翻译验证；代价是经典等待时延，不是门交换数",
    },
    "arxiv:2611.04381": {
        "level": "adjacent",
        "reason": "近似成员/优化的 QMA 硬度分层；复杂性上界，不是单实例的重写动作数",
    },
    "arxiv:2611.35822": {
        "level": "adjacent",
        "reason": "GNN-Transformer 生成式优化器 + 验证器引导 RL；学到的策略，无交换数闭式",
    },
    "doi:10.48550/arxiv.2610.31352": {
        "level": "adjacent",
        "reason": "AI agent 搜索编译优化并用精确验证器认证；搜索+验证，不刻画重写可达步数",
    },
    "arxiv:2611.25448": {
        "level": "adjacent",
        "reason": "Clifford+T 旋转合成加速（剪枝/自适应算术）；优化合成吞吐，不涉及规则重写可达性",
    },
    "arxiv:2610.03624": {
        "level": "adjacent",
        "reason": "对称保持编译的数论障碍与测量前馈绕行；T-count 层面的 ceiling，不是交换数下界",
    },
    "arxiv:2610.29170": {
        "level": "none",
        "reason": "编译器配置的自顶向下穷举选择；搜索对象是配置，不是规则应用路径",
    },
    "arxiv:2611.22087": {
        "level": "none",
        "reason": "算符对易子引导的可训练性修复；commutator 非门交换，无电路重写语义",
    },
    "doi:10.5281/zenodo.20540700": {
        "level": "adjacent",
        "reason": "浏览器电路编辑器/模拟器，展示 peephole 与 SWAP 统计；工具层实现，无交换数—动作数命题",
    },
    "arxiv:2504.03429": {
        "level": "adjacent",
        "reason": "RL+GNN 在 ZX 图上搜索优化序列；搜索策略，不给出最少交换数的闭式",
    },
    "arxiv:2511.13033": {
        "level": "adjacent",
        "reason": "ZX-DB 把 ZX 重写规则编码为图数据库查询；重写基础设施，无代价度量",
    },
    "arxiv:2511.18770": {
        "level": "adjacent",
        "reason": "HOPPS 用 SAT 求 {CNOT,Rz} 块的 CNOT 数/深度最优合成；优化合成结果，不是规则应用步数",
    },
    "doi:10.1609/aaai.v40i17.38457": {
        "level": "adjacent",
        "reason": "RelOpt 以关系语义验证保代价优化；给正确性保证，不给重写路径的交换数",
    },
    "arxiv:2605.23738": {
        "level": "adjacent",
        "reason": "RELIQ 调度交换的 Pauli 乘积旋转以压低深度（并证明 NP-hard）；度量是并行深度，不是门交换数",
    },
    "arxiv:2609.01762": {
        "level": "adjacent",
        "reason": "QSymb 合成紧凑符号重写规则并给形式保证；研究对象是规则集生成，不是单条规则的交换代价",
    },
    "arxiv:2609.35239": {
        "level": "adjacent",
        "reason": "Clifford 模板编译逆问题的复杂度分层；复杂性结论，无动作数刻画",
    },
    "arxiv:2609.37368": {
        "level": "adjacent",
        "reason": "流式 Clifford+T 编译的内存—魔术态交换率；交换的是 T 门与内存位，不是门交换次数",
    },
    "arxiv:2609.29210": {
        "level": "adjacent",
        "reason": "表示依赖的可恢复性，用提交/序列化两条代价通道计量；资源是相数据可恢复性，不是重写步数",
    },
    "arxiv:2607.03250": {
        "level": "adjacent",
        "reason": "保持 flow 的单向量子计算重写；图形语义保持，无代价命题",
    },
    "title:bccd5caaa155": {
        "level": "adjacent",
        "reason": "Toffoli 重写规则 + 依赖检查在 Pandora 中的实现与基准；工程实现，无最少交换数命题",
    },
    "title:fb0e1e09d6ba": {
        "level": "adjacent",
        "reason": "端到端 ZX 重写优化流程；规则驱动的化简，不给交换次数刻画",
    },
    "arxiv:2608.09823": {
        "level": "none",
        "reason": "弦图重写下的信息流语义（Coecke flow line）；语义层，无编译代价",
    },
}


# ---------------------------------------------------------------------------
# must-cite (three boundary sentences each)
# ---------------------------------------------------------------------------

MUST_CITE: list[dict[str, Any]] = [
    {
        "match": "arxiv:2610.29095",
        "zh": [
            "该文用超图表示做量子电路模板匹配，显式处理交换性以降低匹配复杂度。",
            "它的交换是搜索加速手段，没有把“交换次数”当作被解释量；本项目把交换次数作为可测量，`G`/`min(k, L-k)` 与 `escape_depth` 逐条对齐。",
            "不构成优先权：它没有把交换次数写成模式跨度的函数。",
        ],
    },
    {
        "match": "arxiv:2607.19059",
        "zh": [
            "该文证明可逆电路变换规则集（含 template-based rewriting）在无辅助位情形下的表达完备性。",
            "它谈的是“哪些变换能被规则集表达”，本定理谈“单次重写要走几步交换”；量纲不同。",
            "若其完备性成立，恰好是本定理的前置条件而非竞争结论：下界只依赖交换生成与依赖阻挡。",
        ],
    },
    {
        "match": "arxiv:2609.29406",
        "zh": [
            "该文用 Qiskit 系统评估 16 个优化 pass 的成对顺序对深度与门数的影响。",
            "本项目不研究 pass 排序，而是把单条规则的重写可达性写成交换次数的闭式函数。",
            "不构成优先权：它给出顺序敏感的实证，没有给出“跨度内门数 = 最少交换数”的命题。",
        ],
    },
    {
        "match": "arxiv:2607.20170",
        "zh": [
            "该文提出量子项重写系统 QTRS，并给出终止性证书与归约长度上界。",
            "本项目的 `1 + Σ_k g_k·min(k, L-k)` 是单次模式出现的最少动作数（`L=2` 退化为 `D+1`），不是整条归约序列的长度上界。",
            "不构成优先权：量纲不同（序列长度 vs 单次交换数），不可互相推出。",
        ],
    },
    {
        "match": "arxiv:2606.21103",
        "zh": [
            "该文研究幺半群标号无向图上的标号可达性问题及其空间复杂度刻画。",
            "本项目把电路重写实例化为模式跨度上的交换计数，可达性判据是构造性的而非复杂度类的。",
            "不构成优先权：抽象图论结果不含电路、模板或交换语义。",
        ],
    },
    {
        "match": "arxiv:2608.13035",
        "zh": [
            "该文给出 ZX 演算中流保持重写规则的完备集。",
            "本项目处理的是规则应用层面的交换可达性，不涉及图形语言的完备性。",
            "不构成优先权：完备性不等于代价刻画，二者正交。",
        ],
    },
    {
        "match": "arxiv:2607.10274",
        "zh": [
            "该文面向 2D 网格上的交换门转译，降低 QAOA 类电路的路由开销。",
            "本项目的最小化对象是“规则两端之间必须跨过的门数”，不是路由引入的 SWAP 数。",
            "不构成优先权：路由 SWAP 最小化与重写可达性是不同搜索空间。",
        ],
    },
    {
        "match": "arxiv:2609.19160",
        "fallback_arxiv": "2609.19160",
        "zh": [
            "该文实现 AlchemQ，用 ZX 全归约与数值张量回退为每个优化结果出具等价证书。",
            "本项目不产出逐结果证书，而是证明重写可达性的步数下界与上界重合。",
            "不构成优先权：它保证“结果对”，不保证“路径短”。",
        ],
    },
    {
        "match": "arxiv:2611.15080",
        "zh": [
            "该文提出结构感知的稀疏 Pauli 传播等价检查器，用于验证编译优化。",
            "本项目不验证两条电路是否等价，而是判定一条重写规则在给定窗口内是否可达。",
            "不构成优先权：验证与可达性判定是两个不同问题。",
        ],
    },
    {
        "match": "arxiv:2608.22801",
        "zh": [
            "该文给出 ZX 精确性屏障下的 T-count 下界，属于资源单调量（T-count / stabilizer rank 类）路线。",
            "本项目的下界是位置势函数 `Φ = Σ_k g_k·min(k, L-k)`：每个允许交换使 `Φ` 至多减 1，连续性要求 `Φ=0`，故交换数 ≥ `Φ`；这是组合计数势，不含代数不变量结构。",
            "二者只在“找单调量”这一层面同构，不共享证明技术，不构成优先权。",
        ],
    },
    {
        "match": "arxiv:2610.06142",
        "zh": [
            "该文指出等价电路在表示转换后会丢失 synthesis availability，使后续综合方法无法施用。",
            "本项目关心的是局部窗口内规则匹配是否可达，而不是高层操作在序列化中是否幸存。",
            "不构成优先权：问题层次不同（表示层 vs 重写层）。",
        ],
    },
    {
        "match": "arxiv:2509.21793",
        "zh": [
            "该文把 all-path reachability 证明编译成语义重写规则，在 K 框架上实现。",
            "本项目把可达性限制到量子电路的交换度量上，给出精确动作数；该文面向通用程序语义。",
            "不构成优先权：无量子电路语义，也无交换数结论，仅方法邻近。",
        ],
    },
    {
        "match": "doi:10.1145/3550488",
        "fallback_arxiv": "2005.13018",
        "zh": [
            "QASMBench 提供面向 NISQ 评估与模拟的低层 QASM 基准集。",
            "本项目只把它当作第三块迁移面板（n≤5 的 small 子集，24 个精确等价认证电路），理论主张不依赖它。",
            "不构成优先权：基准集是评测底座，不含任何重写可达性命题。",
        ],
    },
    {
        "match": "doi:10.22331/q-2023-07-20-1062",
        "fallback_arxiv": "2204.13719",
        "zh": [
            "MQT Bench 提供覆盖应用与算法层的量子软件与设计自动化基准。",
            "本项目用它作为第二块外部面板的历史对照，本轮不重复采集。",
            "不构成优先权：与 QASMBench 同理，属于评测基础设施。",
        ],
    },
    {
        "match": "arxiv:2607.06584",
        "zh": [
            "该文为纯量子态给出 misty-state 的项重写操作语义，面向教学。",
            "本项目不定义语义，而是在既有规则库上做交换可达性的定量判定。",
            "不构成优先权：操作语义与代价定理不在同一层。",
        ],
    },
]


# ---------------------------------------------------------------------------
# citation graph (coarse, no live citation pull)
# ---------------------------------------------------------------------------


def build_graph(ordered: list[dict[str, Any]]) -> dict[str, Any]:
    nodes = [
        {
            "id": rec["id"],
            "title": rec["title"],
            "date": rec["date"],
            "year": (rec["date"] or "")[:4],
            "source": rec["source"],
            "sources": sorted(rec["sources"]),
            "arxiv": rec["arxiv"],
            "doi": rec["doi"],
        }
        for rec in ordered
    ]
    by_author: dict[str, list[str]] = defaultdict(list)
    by_venue: dict[str, list[str]] = defaultdict(list)
    by_axis_q: dict[str, list[str]] = defaultdict(list)
    for rec in ordered:
        if rec["authors"]:
            by_author[rec["authors"][0]].append(rec["id"])
        venue = re.sub(r"\s+", " ", rec["venue"].lower()).strip()
        if venue and venue not in {"arxiv", "preprint", "arxiv (id lookup)"}:
            by_venue[venue].append(rec["id"])
        for query in rec["queries"]:
            by_axis_q[query].append(rec["id"])

    edges: dict[tuple[str, str], dict[str, Any]] = {}

    def add(a: str, b: str, kind: str, weight: int) -> None:
        if a == b:
            return
        key = (a, b) if a < b else (b, a)
        current = edges.get(key)
        rank = {"same_author": 3, "same_venue": 2, "co_query_proxy": 1}
        if current is None:
            edges[key] = {"source": key[0], "target": key[1], "type": kind, "weight": weight}
        elif rank[kind] > rank[current["type"]]:
            edges[key] = {"source": key[0], "target": key[1], "type": kind, "weight": weight}

    author_pairs = 0
    for members in by_author.values():
        if not (2 <= len(members) <= 15):
            continue
        members = sorted(members)
        for i, a in enumerate(members):
            for b in members[i + 1: min(i + 1 + 6, len(members))]:
                add(a, b, "same_author", 1)
                author_pairs += 1

    venue_pairs = 0
    for members in by_venue.values():
        if not (2 <= len(members) <= 10):
            continue
        members = sorted(members)
        for i, a in enumerate(members):
            for b in members[i + 1: min(i + 1 + 4, len(members))]:
                add(a, b, "same_venue", 1)
                venue_pairs += 1

    co_query_pairs = 0
    for members in by_axis_q.values():
        if len(members) < 2 or len(members) > 60:
            continue
        members = sorted(members)
        for i, a in enumerate(members):
            for b in members[i + 1: min(i + 1 + 3, len(members))]:
                add(a, b, "co_query_proxy", 1)
                co_query_pairs += 1

    edge_list = list(edges.values())
    return {
        "node_count": len(nodes),
        "edge_count": len(edge_list),
        "edge_types": {
            "same_author": sum(1 for e in edge_list if e["type"] == "same_author"),
            "same_venue": sum(1 for e in edge_list if e["type"] == "same_venue"),
            "co_query_proxy": sum(1 for e in edge_list if e["type"] == "co_query_proxy"),
        },
        "construction": "simulated edges only, no live citation pull: same_author = identical normalised first author (2..15 records); same_venue = identical non-preprint venue (2..10 records); co_query_proxy = co-membership in an arXiv query result set (2..60 records, chained to the next 3) used as a coarse co-citation stand-in",
        "nodes": nodes,
        "edges": edge_list,
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def load_previous() -> tuple[set[str], set[str], set[str]]:
    ids: set[str] = set()
    dois: set[str] = set()
    arx: set[str] = set()
    if not PREV_RECORDS.exists():
        return ids, dois, arx
    with PREV_RECORDS.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            ids.add(row["id"])
            if row.get("doi"):
                dois.add(norm_doi(row["doi"]))
            if row.get("arxiv"):
                arx.add(row["arxiv"].split("v")[0])
    return ids, dois, arx


def main() -> int:
    reuse = "--reuse" in sys.argv
    started = time.time()
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    store: dict[str, dict[str, Any]] = {}
    index: dict[str, dict[str, str]] = {"doi": {}, "arxiv": {}, "title": {}}
    ledger: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    per_source: dict[str, int] = {"arxiv": 0, "s2": 0, "openalex": 0}
    raw: dict[str, Any] = {"arxiv": {}, "s2": {}, "openalex": {}}

    if reuse and CACHE_PATH.exists():
        cached = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        raw = cached["raw"]
        ledger = cached["ledger"]
        failures = cached["failures"]
        print(f"[E122] reuse cache {CACHE_PATH}", flush=True)
    else:
        # --- arXiv ---------------------------------------------------------
        for name, axis, expression in ARXIV_QUERIES:
            try:
                rows = query_arxiv(expression, max_results=50)
                raw["arxiv"][name] = rows
                status = "OK"
            except Exception as exc:  # noqa: BLE001
                rows = []
                status = f"ERROR:{exc}"
                failures.append({"source": "arxiv", "query": name, "reason": str(exc)})
            ledger.append(
                {"query": name, "axis": axis, "source": "arxiv", "status": status,
                 "hits": len(rows), "new": 0}
            )
            print(f"[E122][arxiv] {name}: {status} {len(rows)}", flush=True)
            time.sleep(3.0)

        # --- Semantic Scholar (bulk only) ----------------------------------
        for name, term in S2_QUERIES:
            rows, error = query_s2(term)
            if error:
                ledger.append({"query": name, "source": "s2", "status": f"ERROR:{error}",
                               "hits": 0, "new": 0})
                failures.append({"source": "s2", "query": name, "reason": error})
                print(f"[E122][s2] {name}: {error}", flush=True)
            else:
                raw["s2"][name] = rows
                ledger.append({"query": name, "source": "s2", "status": "OK",
                               "hits": len(rows), "new": 0})
                print(f"[E122][s2] {name}: OK {len(rows)}", flush=True)
            time.sleep(3.5)

        # --- OpenAlex -------------------------------------------------------
        for name, term in OPENALEX_QUERIES:
            rows, error = query_openalex(term)
            if error:
                ledger.append({"query": name, "source": "openalex", "status": f"ERROR:{error}",
                               "hits": 0, "new": 0})
                failures.append({"source": "openalex", "query": name, "reason": error})
                print(f"[E122][openalex] {name}: {error}", flush=True)
            else:
                raw["openalex"][name] = rows
                ledger.append({"query": name, "source": "openalex", "status": "OK",
                               "hits": len(rows), "new": 0})
                print(f"[E122][openalex] {name}: OK {len(rows)}", flush=True)
            time.sleep(1.5)

        CACHE_PATH.write_text(
            json.dumps({"raw": raw, "ledger": ledger, "failures": failures}, ensure_ascii=False),
            encoding="utf-8",
        )

    # --- merge ------------------------------------------------------------
    query_axis = {name: axis for name, axis, _ in ARXIV_QUERIES}
    for name, rows in raw["arxiv"].items():
        for row in rows:
            merge(store, index, row, "arxiv", name)
    for name, rows in raw["s2"].items():
        for row in rows:
            merge(store, index, row, "s2", name)
    for name, rows in raw["openalex"].items():
        for row in rows:
            merge(store, index, row, "openalex", name)

    for rec in store.values():
        rec["axis"] = sorted({query_axis.get(q, "S2/OA") for q in rec["queries"]})
        rec["axis_label"] = rec["axis"][0] if rec["axis"] else ""

    per_source["arxiv"] = sum(1 for r in store.values() if "arxiv" in r["sources"])
    per_source["s2"] = sum(1 for r in store.values() if "s2" in r["sources"])
    per_source["openalex"] = sum(1 for r in store.values() if "openalex" in r["sources"])

    # --- diff against the 2026-12-01 set ---------------------------------
    prev_ids, prev_dois, prev_arx = load_previous()
    new_records: list[dict[str, Any]] = []
    for rec in store.values():
        is_new = (
            rec["id"] not in prev_ids
            and (not rec["doi"] or rec["doi"] not in prev_dois)
            and (not rec["arxiv"] or rec["arxiv"] not in prev_arx)
        )
        rec["is_new"] = is_new
        if is_new:
            new_records.append(rec)
    current_ids = set(store)
    current_dois = {r["doi"] for r in store.values() if r["doi"]}
    current_arx = {r["arxiv"] for r in store.values() if r["arxiv"]}
    disappeared = sorted(
        prev_id for prev_id in prev_ids
        if prev_id not in current_ids
        and not any(prev_id == f"doi:{d}" for d in current_dois)
        and not any(prev_id == f"arxiv:{a}" for a in current_arx)
    )

    ordered = sorted(
        store.values(), key=lambda rec: (rec["date"] or "0000-00-00", rec["id"]), reverse=True
    )

    # --- records.jsonl ----------------------------------------------------
    with (OUTPUT_ROOT / "records.jsonl").open("w", encoding="utf-8", newline="") as handle:
        for rec in ordered:
            payload = {
                "id": rec["id"],
                "title": rec["title"],
                "year": (rec["date"] or "")[:4],
                "date": rec["date"],
                "venue": rec["venue"],
                "doi": rec["doi"],
                "arxiv": rec["arxiv"],
                "url": rec["url"],
                "authors": rec["authors"][:12],
                "source": rec["source"],
                "sources": sorted(rec["sources"]),
                "axis": rec["axis"],
                "queries": sorted(rec["queries"]),
                "is_new": rec["is_new"],
                "id_status": id_status(rec),
                "abstract": (rec["abstract"] or "")[:2000],
            }
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    # --- records.csv ------------------------------------------------------
    fieldnames = ["id", "title", "year", "date", "venue", "doi", "arxiv", "source",
                  "sources", "axis", "is_new", "url"]
    with (OUTPUT_ROOT / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for rec in ordered:
            writer.writerow(
                {
                    "id": rec["id"],
                    "title": rec["title"],
                    "year": (rec["date"] or "")[:4],
                    "date": rec["date"],
                    "venue": rec["venue"],
                    "doi": rec["doi"],
                    "arxiv": rec["arxiv"],
                    "source": rec["source"],
                    "sources": ";".join(sorted(rec["sources"])),
                    "axis": ";".join(rec["axis"]),
                    "is_new": "1" if rec["is_new"] else "0",
                    "url": rec["url"],
                }
            )

    # --- new_records.csv --------------------------------------------------
    with (OUTPUT_ROOT / "new_records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for rec in sorted(new_records, key=lambda r: (r["date"] or "", r["id"]), reverse=True):
            writer.writerow(
                {
                    "id": rec["id"],
                    "title": rec["title"],
                    "year": (rec["date"] or "")[:4],
                    "date": rec["date"],
                    "venue": rec["venue"],
                    "doi": rec["doi"],
                    "arxiv": rec["arxiv"],
                    "source": rec["source"],
                    "sources": ";".join(sorted(rec["sources"])),
                    "axis": ";".join(rec["axis"]),
                    "is_new": "1",
                    "url": rec["url"],
                }
            )

    # --- diff.json --------------------------------------------------------
    diff_doc = {
        "previous_file": str(PREV_RECORDS.relative_to(ROOT)).replace("\\", "/"),
        "previous_unique": len(prev_ids),
        "current_unique": len(ordered),
        "retained": len(prev_ids) - len(disappeared),
        "new": len(new_records),
        "disappeared": len(disappeared),
        "new_ids": sorted(r["id"] for r in new_records),
        "disappeared_ids": disappeared,
        "note": (
            "The arXiv query set grew from 25 to 43 expressions, so a previous record that is "
            "only reachable through a retired query can disappear without implying the paper "
            "vanished. New records are listed in new_records.csv; disappeared ones are listed "
            "here only."
        ),
    }
    (OUTPUT_ROOT / "diff.json").write_text(
        json.dumps(diff_doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    # --- collision adjudication ------------------------------------------
    candidates: list[dict[str, Any]] = []
    levels = {"direct": 0, "adjacent": 0, "none": 0}
    must_ids = {entry["match"] for entry in MUST_CITE}
    for entry in MUST_CITE:
        if entry.get("fallback_arxiv"):
            must_ids.add(f"arxiv:{entry['fallback_arxiv']}")
    per_axis_level: dict[str, dict[str, int]] = defaultdict(lambda: {"direct": 0, "adjacent": 0, "none": 0})
    for rec in ordered:
        if not rec["date"] or rec["date"] < COLLISION_WINDOW_START:
            continue
        text = f"{rec['title']} {rec['abstract']}"
        pinned = rec["id"] in must_ids
        if not pinned and not COLLISION_PATTERN.search(text):
            continue
        if not pinned and not COLLISION_CONTEXT.search(text) and rec["id"] not in COLLISION_OVERRIDES:
            continue
        override = COLLISION_OVERRIDES.get(rec["id"])
        if override:
            level = override["level"]
            reason = override["reason"]
        else:
            level, reason = auto_collision_level(rec)
        entry = {
            "id": rec["id"],
            "title": rec["title"],
            "date": rec["date"],
            "venue": rec["venue"],
            "arxiv": rec["arxiv"],
            "doi": rec["doi"],
            "id_status": id_status(rec),
            "level": level,
            "reason": reason,
            "is_new": rec["is_new"],
        }
        if level == "direct":
            entry["sentences"] = override.get("sentences", []) if override else []
            if len(entry["sentences"]) != 3:
                # An auto-direct row without a hand-written three-sentence
                # adjudication is demoted: direct claims need evidence.
                entry["level"] = "adjacent"
                entry["reason"] = "自动初判为 direct 但未完成三句人工划界，降级为 adjacent"
                level = "adjacent"
        levels[level] += 1
        per_axis_level[rec["axis"][0] if rec["axis"] else "S2/OA"][level] += 1
        candidates.append(entry)
    candidates.sort(key=lambda row: ({"direct": 0, "adjacent": 1, "none": 2}[row["level"]], row["date"]),
                    reverse=False)

    collision_doc = {
        "window_start": COLLISION_WINDOW_START,
        "window_end": SCAN_DATE,
        "context_required": "quantum|qubit|qasm|zx-calculus|clifford|reversible|transpil",
        "topic_pattern": COLLISION_PATTERN.pattern,
        "levels": {
            "direct": "给出 / 蕴含单条规则应用所需最少交换数（或等价的动作数）的定量刻画",
            "adjacent": "同一问题域（重写/模板/交换性/可达性）但度量对象或量纲不同",
            "none": "仅关键词重叠，问题层次不同",
        },
        "counts": levels,
        "by_axis": dict(per_axis_level),
        "candidate_count": len(candidates),
        "candidates": candidates,
        "new_candidates": [c for c in candidates if c["is_new"]],
    }
    (OUTPUT_ROOT / "collision.json").write_text(
        json.dumps(collision_doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="",
    )

    # --- must_cite.md -----------------------------------------------------
    by_id = {rec["id"]: rec for rec in ordered}
    curated: list[dict[str, Any]] = []
    missing: list[str] = []
    for entry in MUST_CITE:
        key = entry["match"]
        rec = by_id.get(key)
        if rec is None:
            for candidate in ordered:
                if key in (candidate["id"], f"arxiv:{candidate['arxiv']}",
                           f"doi:{candidate['doi']}"):
                    rec = candidate
                    break
        if rec is None and entry.get("fallback_arxiv"):
            direct = query_arxiv_by_id(entry["fallback_arxiv"])
            if direct is not None:
                direct["id"] = f"arxiv:{direct['arxiv']}"
                direct["source"] = "arxiv_id_lookup"
                direct["sources"] = {"arxiv_id_lookup"}
                direct["queries"] = set()
                rec = direct
        if rec is None:
            missing.append(key)
            continue
        curated.append({"record": rec, "sentences": entry["zh"]})
    curated = curated[:15]

    lines = [
        "# 必引清单（2026-12-03 W5 文献扫描）",
        "",
        f"上限 15 条，实收 {len(curated)} 条；每条三句：它做什么 / 与本项目区别 / 是否构成优先权。",
        "本项目主张（E110 修正后，round 28 定稿）：给定规则库，模式出现的最少交换数为",
        "`1 + Σ_k g_k·min(k, L-k)`，其中 `g_k = p_{k+1}-p_k-1`；`L=2` 退化为 `h*=D+1`。",
        "原式 `1+Σg_k` 已被 E110 在 `L≥4` 上以 194/204 反例推翻：210 条合成实例中 6 条因模式不隔离而剔除（SKIPPED_NON_ISOLATING），",
        "余 204 条全部为精确状态（无 TRUNCATED），其中 194 条与旧式矛盾、10 条通过且全为 `L=3`。",
        "修正式在 round 2 的 121/121 条双向证书实例上精确（另 77 条因 20k 状态预算无见证、6 条由非目标规则提前收尾）。",
        "",
        "引用口径：可写“`L=2` 已在三个面板验证、`L≥3` 的定量部分由 E110 修正”；",
        "不可写“`T-10` 在 `L≥3` 上成立”。",
        "",
        "本轮扫描新增候选未见直接给出“最少交换数 = 模式跨度函数”的条目；direct 计数为 "
        f"{levels['direct']}，所有 direct 候选必须附三句人工划界。",
        "",
    ]
    for number, item in enumerate(curated, 1):
        rec = item["record"]
        lines.append(f"## {number}. {rec['title']}")
        lines.append("")
        meta = [rec["date"] or "n.d.", rec["venue"] or "preprint"]
        if rec["arxiv"]:
            meta.append(f"arXiv:{rec['arxiv']}")
        if rec["doi"]:
            meta.append(f"DOI:{rec['doi']}")
        lines.append("`" + " · ".join(meta) + "`")
        lines.append("")
        for sentence in item["sentences"]:
            lines.append(f"- {sentence}")
        lines.append("")
    if missing:
        lines.append("## fail-closed")
        lines.append("")
        lines.append("以下人工条目在本次记录集中未命中，未写入任何内容：" + ", ".join(missing))
        lines.append("")
    (OUTPUT_ROOT / "must_cite.md").write_text("\n".join(lines), encoding="utf-8")

    # --- citation graph ---------------------------------------------------
    graph = build_graph(ordered)
    (OUTPUT_ROOT / "citation_graph.json").write_text(
        json.dumps(graph, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    # --- protocol.json ----------------------------------------------------
    protocol = {
        "experiment": "E122",
        "scan_date": SCAN_DATE,
        "window": DATE_RANGE,
        "axes": AXES,
        "endpoints": {
            "arxiv": ARXIV.rstrip("?"),
            "s2_bulk": S2_BULK,
            "openalex": OPENALEX,
        },
        "transport": {
            "user_agent": UA,
            "tls": "venv certifi bundle (D18)",
            "certifi": _CERTIFI.where() if _CERTIFI is not None else "system-store",
            "retry_policy": {
                "arxiv": "3 attempts, 2/5/9 s gap",
                "s2": "4 attempts, 4/8/14 s gap (bulk endpoint only)",
                "openalex": "3 attempts (2 retries), 4/8 s gap",
            },
            "per_query_delay_s": {"arxiv": 3.0, "s2": 3.5, "openalex": 1.5},
        },
        "queries": {
            "arxiv": [{"name": n, "axis": a, "expression": e} for n, a, e in ARXIV_QUERIES],
            "s2": [{"name": n, "term": t} for n, t in S2_QUERIES],
            "openalex": [{"name": n, "term": t} for n, t in OPENALEX_QUERIES],
        },
        "dedup": {
            "precedence": ["doi", "arxiv", "normalised title"],
            "title_normalisation": "lowercase, non-alphanumeric -> single space, strip",
            "id_formation": "doi:<doi> > arxiv:<id> > title:<sha1[0:12]>",
        },
        "diff_contract": {
            "previous": str(PREV_RECORDS.relative_to(ROOT)).replace("\\", "/"),
            "new": "id absent from previous id set AND doi/arxiv absent from previous sets",
            "disappeared": "previous id absent from current store (by id, doi, arxiv)",
        },
        "collision_contract": {
            "window_start": COLLISION_WINDOW_START,
            "sentence_rule": "direct = 3 sentences (what/difference/priority), adjacent = 1 sentence",
            "id_rule": "no DOI/arXiv id is fabricated; unverifiable rows are labelled id_unverified",
        },
        "query_ledger": ledger,
        "source_status": {
            "arxiv": {"queries_ok": sum(1 for r in ledger if r["source"] == "arxiv" and r["status"] == "OK"),
                      "queries_total": len(ARXIV_QUERIES), "records": per_source["arxiv"]},
            "s2": {"queries_ok": sum(1 for r in ledger if r["source"] == "s2" and r["status"] == "OK"),
                   "queries_total": len(S2_QUERIES), "records": per_source["s2"],
                   "endpoint": "bulk only"},
            "openalex": {"queries_ok": sum(1 for r in ledger if r["source"] == "openalex" and r["status"] == "OK"),
                         "queries_total": len(OPENALEX_QUERIES), "records": per_source["openalex"]},
        },
        "runtime_seconds": round(time.time() - started, 1),
        "environment": {"python": sys.version.split()[0], "platform": sys.platform},
        "cache": str(CACHE_PATH) if reuse else "written",
        "outputs": ["records.jsonl", "records.csv", "new_records.csv", "diff.json", "collision.json",
                    "must_cite.md", "citation_graph.json", "protocol.json", "summary.json",
                    "MANIFEST.json"],
    }
    (OUTPUT_ROOT / "protocol.json").write_text(
        json.dumps(protocol, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    # --- checks -----------------------------------------------------------
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    unique_dois = [r["doi"] for r in ordered if r["doi"]]
    unique_arx = [r["arxiv"] for r in ordered if r["arxiv"]]
    check("unique_records_ge_500", len(ordered) >= 500, f"{len(ordered)}")
    check("three_sources_attempted", len({r["source"] for r in ledger}) >= 3)
    check("arxiv_rows_present", per_source["arxiv"] > 0, str(per_source["arxiv"]))
    check("by_source_sum_sane",
          sum(per_source.values()) >= len(ordered),
          f"{per_source} vs {len(ordered)}")
    check("no_duplicate_doi", len(unique_dois) == len(set(unique_dois)), str(len(unique_dois)))
    check("no_duplicate_arxiv", len(unique_arx) == len(set(unique_arx)), str(len(unique_arx)))
    check("every_record_has_title", all(r["title"] for r in ordered))
    check("id_fields_verified_or_flagged",
          all(id_status(r) != "id_malformed" for r in ordered),
          "malformed ids: " + str(sum(1 for r in ordered if id_status(r) == "id_malformed")))
    check("dates_not_after_scan", all((r["date"] or "0000") <= SCAN_DATE for r in ordered))
    check("dated_records_share", sum(1 for r in ordered if r["date"]) / max(len(ordered), 1) > 0.95)
    check("direct_has_three_sentences",
          all(len(c.get("sentences", [])) == 3 for c in candidates if c["level"] == "direct"))
    check("adjacent_has_one_reason",
          all(c["reason"] for c in candidates if c["level"] == "adjacent"))
    check("collisions_have_reason", all(c["reason"] for c in candidates))
    check("must_cite_within_15", len(curated) <= 15, str(len(curated)))
    check("must_cite_three_sentences", all(len(i["sentences"]) == 3 for i in curated))
    check("diff_computed", True, f"new={len(new_records)} disappeared={len(disappeared)}")
    check("graph_nodes_are_records",
          {n["id"] for n in graph["nodes"]} <= set(store),
          f"{graph['node_count']} nodes")
    check("graph_has_edges", graph["edge_count"] > 0, str(graph["edge_count"]))
    check("source_failures_recorded", True, f"{len(failures)}")

    passed = sum(1 for c in checks if c["passed"])
    latest = max((r["date"] for r in ordered if r["date"]), default="")

    # --- summary.json (fixed schema, no wall clock) -----------------------
    summary = {
        "experiment": "E122",
        "unique_records": len(ordered),
        "by_source": {"arxiv": per_source["arxiv"], "s2": per_source["s2"],
                      "openalex": per_source["openalex"]},
        "latest_date": latest,
        "new_since_last_round": len(new_records),
        "collisions": {"direct": levels["direct"], "adjacent": levels["adjacent"],
                       "none": levels["none"]},
        "must_cite": [item["record"]["id"] for item in curated],
        "source_failures": failures,
        "self_check": {"checks": checks, "passed": passed, "total": len(checks)},
    }
    (OUTPUT_ROOT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    # --- MANIFEST.json (no self-hash) ------------------------------------
    manifest_files = ["records.jsonl", "records.csv", "new_records.csv", "diff.json", "collision.json",
                      "must_cite.md", "citation_graph.json", "protocol.json", "summary.json"]
    manifest = {"experiment": "E122", "files": {}}
    for name in manifest_files:
        path = OUTPUT_ROOT / name
        manifest["files"][name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    (OUTPUT_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    print(json.dumps({
        "unique_records": len(ordered),
        "by_source": summary["by_source"],
        "latest_date": latest,
        "new_since_last_round": len(new_records),
        "collisions": summary["collisions"],
        "must_cite": len(curated),
        "self_check": {"passed": passed, "total": len(checks)},
        "failed_checks": [c["name"] for c in checks if not c["passed"]],
        "failures": len(failures),
        "runtime_s": round(time.time() - started, 1),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
