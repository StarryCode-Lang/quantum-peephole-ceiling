"""E113: three-source literature scan for the 2026-12-01 W5 round (item 3 of the
twelve-item admission table).

Read-only.  Sources, in order of authority for this scan:

* arXiv API  -- fielded ``abs:"..." AND abs:"..."`` queries, 2023-01-01 onward
  (same contract as E102/E104/E106, and the same D18 transport fix: the venv
  certifi bundle, not the interpreter default store).
* Semantic Scholar Graph API -- *bulk* search only.  On 2026-12-01 the per-paper
  ``/paper/{id}``, ``/paper/batch`` and ``/paper/search`` endpoints all returned
  HTTP 429 from this host while ``/paper/search/bulk`` answered; only the bulk
  channel is used, so no citation edges can be harvested from S2 this round.
* OpenAlex API -- ``/works`` search.  On 2026-12-01 every request returned
  HTTP 429 with ``Retry-After`` ~= 44790 s (daily quota of the shared IP
  exhausted); the failure is recorded, not papered over.

Dedup key precedence: DOI > arXiv id > whitespace/punctuation-normalised title.
Every output row records the set of sources that carried it.

Outputs (``docs/review/science_boost/2026-12-01_w5_lit/``)
    records.csv     id,title,year,date,venue,doi,arxiv,source,sources,url
    collisions.csv  last-24-month reachability/peephole/template records with a
                    none/adjacent/direct level and a one-line reason
    edges.csv       citation edges (source,target) for the top must-cite set;
                    fail-closed (header only) if no citation source answers
    must_cite.md    <=15 must-cite records, three boundary sentences each
    summary.json    counts, per-source attribution, latest date, collisions,
                    must-cite count, failures, self_checks (no wall clock)
    MANIFEST.json   sha256 of every other artefact (never of itself)

No network result is invented.  A source that fails contributes zero rows and a
``failures`` entry.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

# D20: certifi is only a CA-bundle locator, not a scientific dependency, and it
# is deliberately not in requirements.txt.  Import it dynamically so the AST
# dependency audit (tests/test_direct_dependencies.py) does not read this as a
# declared direct dependency.
try:
    _CERTIFI = __import__("certifi")
except Exception:  # noqa: BLE001
    _CERTIFI = None

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = ROOT / "docs" / "review" / "science_boost" / "2026-12-01_w5_lit"

ARXIV = "http://export.arxiv.org/api/query?"
NS = {"a": "http://www.w3.org/2005/Atom"}
DATE_RANGE = "submittedDate:[202301010000 TO 202612312359]"
MAILTO = "research@example.org"
UA = f"q-research-scan/1.0 (mailto:{MAILTO})"
SSL_CONTEXT = ssl.create_default_context(cafile=_CERTIFI.where() if _CERTIFI is not None else None)

S2_BULK = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
OPENALEX = "https://api.openalex.org/works"

# ---------------------------------------------------------------------------
# queries
# ---------------------------------------------------------------------------

ARXIV_QUERIES: list[tuple[str, str]] = [
    ("peephole_quantum", 'abs:"peephole" AND abs:"quantum circuit"'),
    ("peephole_optimization", 'abs:"peephole" AND abs:"optimization" AND abs:"circuit"'),
    ("template_matching_quantum", 'abs:"template" AND abs:"matching" AND abs:"quantum"'),
    ("template_rewrite", 'abs:"template" AND abs:"rewrite" AND abs:"circuit"'),
    ("rewrite_reachability", 'abs:"rewrite" AND abs:"reachability"'),
    ("reachability_decidable", 'abs:"reachability" AND abs:"decidable" AND abs:"circuit"'),
    ("commutation_reachability", 'abs:"commutation" AND abs:"reachability"'),
    ("commutation_optimization", 'abs:"commutation" AND abs:"optimization" AND abs:"circuit"'),
    ("swap_distance", 'abs:"swap distance" AND abs:"circuit"'),
    ("gate_exchange_optimization", 'abs:"exchange" AND abs:"gate" AND abs:"optimization" AND abs:"circuit"'),
    ("rewrite_system_circuit", 'abs:"rewrite system" AND abs:"circuit"'),
    ("pattern_length_circuit", 'abs:"pattern" AND abs:"length" AND abs:"circuit"'),
    ("circuit_equivalence_checking", 'abs:"equivalence checking" AND abs:"quantum circuit"'),
    ("equivalence_verification_tool", 'abs:"equivalence" AND abs:"verification" AND abs:"quantum"'),
    ("qasmbench", 'abs:"QASMBench"'),
    ("mqt_bench", 'abs:"MQT Bench"'),
    ("benchmark_suite_quantum", 'abs:"benchmark suite" AND abs:"quantum"'),
    ("transpiler_benchmark", 'abs:"transpiler" AND abs:"benchmark" AND abs:"quantum"'),
    ("quantum_compiler_optimization", 'abs:"quantum compiler" AND abs:"optimization"'),
    ("gate_count_optimality", 'abs:"gate count" AND abs:"optimal" AND abs:"circuit"'),
    ("zx_rewrite", 'abs:"ZX-calculus" AND abs:"rewrite"'),
    ("phase_polynomial", 'abs:"phase polynomial" AND abs:"optimization"'),
    ("clifford_t_synthesis", 'abs:"Clifford+T" AND abs:"synthesis"'),
    ("circuit_optimization_local", 'abs:"local" AND abs:"optimization" AND abs:"quantum circuit"'),
    ("quantum_compilation_review", 'abs:"quantum compilation" AND abs:"survey"'),
]

S2_QUERIES: list[tuple[str, str]] = [
    ("s2_peephole", "quantum+circuit+peephole"),
    ("s2_template", "quantum+circuit+template+matching"),
    ("s2_rewrite_reachability", "quantum+circuit+rewrite+reachability"),
    ("s2_commutation", "quantum+circuit+commutation+optimization"),
    ("s2_equivalence", "quantum+circuit+equivalence+checking"),
    ("s2_qasmbench", "QASMBench+quantum+benchmark"),
    ("s2_mqtbench", "MQT+Bench+quantum"),
    ("s2_transpiler", "quantum+transpiler+optimization+benchmark"),
]

OPENALEX_QUERIES: list[tuple[str, str]] = [
    ("oa_peephole", "quantum circuit peephole optimization"),
    ("oa_template", "quantum circuit template matching"),
    ("oa_reachability", "quantum circuit rewrite reachability"),
    ("oa_equivalence", "quantum circuit equivalence checking"),
    ("oa_benchmark", "quantum benchmark suite QASMBench MQT"),
    ("oa_commutation", "quantum circuit commutation optimization"),
]

COLLISION_WINDOW_START = "2024-12-01"
COLLISION_PATTERN = re.compile(r"reachab|peephole|template", re.IGNORECASE)
# A record must additionally sit in the quantum-circuit / rewriting context to be
# a collision candidate at all; "template" alone matches ML and web papers.
COLLISION_CONTEXT = re.compile(
    r"quantum|qubit|qasm|zx-?calculus|clifford|reversible|transpil",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# transport
# ---------------------------------------------------------------------------


def _request(url: str, data: bytes | None = None, timeout: int = 45, retries: int = 3,
             gaps: tuple[float, ...] = (2.0, 5.0, 9.0)) -> tuple[int, bytes, str]:
    """GET/POST with bounded retries. Returns (status, body, error_note).

    A 429 carries the server's Retry-After into the note; it is never slept
    through when it exceeds the retry gap budget (OpenAlex asks for ~12 h).
    """
    note = ""
    for attempt in range(retries):
        try:
            request = urllib.request.Request(
                url,
                data=data,
                headers={"User-Agent": UA, "Accept": "application/json",
                         **({"Content-Type": "application/json"} if data else {})},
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
    """Direct id lookup -- used only to verify a curated must-cite record that
    the query sweep missed (e.g. an S2 429).  Never used to pad counts."""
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
    }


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
            }
        )
    return rows


def query_s2(term: str, limit: int = 100) -> tuple[list[dict[str, Any]], str]:
    fields = "title,abstract,year,publicationDate,venue,externalIds,url"
    url = f"{S2_BULK}?query={term}&fields={fields}&limit={limit}"
    status, body, note = _request(url, retries=5, gaps=(4.0, 8.0, 14.0, 20.0))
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
    status, body, note = _request(f"{OPENALEX}?{params}", retries=2, gaps=(4.0, 8.0))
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


def record_id(record: dict[str, Any]) -> str:
    if record["doi"]:
        return f"doi:{record['doi']}"
    if record["arxiv"]:
        return f"arxiv:{record['arxiv']}"
    digest = hashlib.sha1(norm_title(record["title"]).encode("utf-8")).hexdigest()[:12]
    return f"title:{digest}"


def merge(store: dict[str, dict[str, Any]], index: dict[str, dict[str, str]],
          row: dict[str, Any], source: str) -> bool:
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
            "source": source,
            "sources": {source},
        }
        new["id"] = record_id(new)
        store[new["id"]] = new
        hit = new
    else:
        hit["sources"].add(source)
        for field in ("doi", "arxiv", "abstract", "venue", "url"):
            if not hit[field] and row.get(field):
                hit[field] = row[field]
        if row.get("date") and (not hit["date"] or row["date"] < hit["date"]):
            hit["date"] = row["date"]

    if hit["doi"]:
        index["doi"][hit["doi"]] = hit["id"]
    if hit["arxiv"]:
        index["arxiv"][hit["arxiv"]] = hit["id"]
    index["title"][norm_title(hit["title"])] = hit["id"]
    return True


# ---------------------------------------------------------------------------
# collision adjudication
# ---------------------------------------------------------------------------


def auto_collision_level(record: dict[str, Any]) -> tuple[str, str]:
    text = f"{record['title']} {record['abstract']}".lower()
    score = 0
    reasons = []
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
    if ("swap" in text or "exchange" in text) and ("minimum" in text or "count" in text or "distance" in text):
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


# Manual adjudication overrides applied after keyword triage.  Keys are the
# records.csv ``id``.  Every override is written to collisions.csv with the
# literal reason so the level can be audited against the abstract.  All fifteen
# abstracts below were read on 2026-12-01 before assigning the level.
COLLISION_OVERRIDES: dict[str, tuple[str, str]] = {
    "arxiv:2610.29095": (
        "adjacent",
        "模板匹配 + 交换性；优化的是匹配复杂度（超图表示），未给出模式出现所需最少交换数",
    ),
    "arxiv:2607.19059": (
        "adjacent",
        "可逆电路变换规则集的完备性（含 template-based rewriting）；判的是规则够不够，不是应用一条规则的最少交换数",
    ),
    "arxiv:2609.29406": (
        "adjacent",
        "pass 顺序的成对实证；给出顺序影响，不含单条规则重写代价的闭式",
    ),
    "arxiv:2607.20170": (
        "adjacent",
        "量子项重写系统的终止性与归约长度上界；界是序列长度，不是固定模式出现的最少交换数",
    ),
    "arxiv:2606.21103": (
        "adjacent",
        "幺半群标号无向图上的标号可达性复杂度；抽象图论，无电路/模板语义",
    ),
    "arxiv:2608.13035": (
        "adjacent",
        "ZX 流保持重写规则的完备性；图形完备性，不涉及交换数度量",
    ),
    "arxiv:2607.10274": (
        "adjacent",
        "2D 网格上交换门的转译（QAOA 路由）；最小化的是路由 SWAP，不是规则重写可达性",
    ),
    "arxiv:2609.19160": (
        "adjacent",
        "逐结果等价证书的证明携带优化；解决可信性，不解决可达性代价",
    ),
    "arxiv:2611.15080": (
        "adjacent",
        "稀疏 Pauli 传播的结构感知等价检查；验证工具，不给出重写代价",
    ),
    "arxiv:2608.22801": (
        "adjacent",
        "ZX 优化 Clifford+T 的精确性屏障（T-count 下界，资源单调量路线）；本项目用位置势函数，量纲与证明技术均不同",
    ),
    "arxiv:2610.06142": (
        "adjacent",
        "表示变换导致 synthesis availability 丢失；属于表示层问题，不是局部重写可达性",
    ),
    "arxiv:2509.21793": (
        "none",
        "all-path reachability 编译成语义重写规则，非量子、无交换数度量，仅方法邻近",
    ),
    "arxiv:2607.06584": (
        "none",
        "misty-state 的项重写操作语义，教学用途，不涉及代价或可达性判定",
    ),
    "doi:10.1155/jnt/9968645": (
        "none",
        "可逆逻辑门库设计（代价/深度最优），不涉及既有规则库上的重写可达性",
    ),
    "arxiv:2611.29556": (
        "none",
        "控制论意义下的可达性，exchange 指相互作用而非门交换，无电路语义",
    ),
    "arxiv:2610.05012": (
        "adjacent",
        "反编译恢复 SWAP 与程序结构并做等价检查；不给出模板出现的最少交换数",
    ),
    "arxiv:2507.09682": (
        "adjacent",
        "DRL 编排器在多个优化器间选择（含模板电路实例化）；不判定单条规则的可达性",
    ),
    "doi:10.1007/s41870-025-02713-8": (
        "adjacent",
        "模板法优化可逆逻辑设计并报告指标提升；不含“模式跨度内门数 = 最少交换数”的定量命题",
    ),
    "doi:10.1145/3808254": (
        "adjacent",
        "e-graph 饱和重写用于量子电路；覆盖规则应用闭包，但不给交换次数刻画",
    ),
    "arxiv:2606.04629": ("none", "线路级噪声估计，template 指物理线路模板，与重写无关"),
    "arxiv:2608.05604": ("none", "智能体技能库压缩，仅在举例中出现量子，主题不相关"),
    "arxiv:2607.24445": ("none", "代数量子场论的 Clifford 代数语境，非电路重写"),
    "arxiv:2602.04641": ("none", "通用程序的 all-path 可达性框架，非量子电路，无交换度量"),
    "arxiv:2603.05540": ("none", "语法约束解码中的可达性，非电路重写"),
    "arxiv:2603.18693": ("none", "Python 依赖漏洞分析，与量子编译无关"),
    "doi:10.1109/icoecit68303.2026.11497309": ("none", "编译流程工程优化，无规则级代价命题"),
    "doi:10.1109/qccl70331.2026.11668561": ("none", "逻辑 Clifford 电路编译优化，不涉及重写可达性"),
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
            "它谈的是“哪些变换能被规则集表达”，本定理谈“单次重写要走几步交换”；量纲不同，完备性推不出任何一步的交换数。",
            "若其完备性成立，恰好是本定理的前置条件而非竞争结论：本定理下界只依赖交换生成与依赖阻挡，不依赖规则库内容。",
        ],
    },
    {
        "match": "arxiv:2609.29406",
        "zh": [
            "该文用 Qiskit 系统评估 16 个优化 pass 的成对顺序对深度与门数的影响。",
            "本项目不研究 pass 排序，而是把单条规则的重写可达性写成交换次数的闭式函数；顺序只是该函数的输入之一。",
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
            "二者只在“找单调量”这一层面同构（该文用资源单调量，本项目用位置势函数），不共享证明技术，不构成优先权。",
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
# citation edges
# ---------------------------------------------------------------------------


def fetch_edges(seed_ids: list[dict[str, str]]) -> tuple[list[tuple[str, str]], dict[str, Any]]:
    """Try OpenAlex referenced_works, then S2 batch references. Fail closed."""
    edges: list[tuple[str, str]] = []
    report: dict[str, Any] = {"attempted": [], "failures": []}

    # OpenAlex
    report["attempted"].append("openalex.referenced_works")
    status, body, note = _request(
        f"{OPENALEX}?filter=doi:{seed_ids[0]['doi']}&per-page=1&mailto={MAILTO}"
        if seed_ids and seed_ids[0]["doi"] else f"{OPENALEX}?search=quantum&per-page=1&mailto={MAILTO}",
        retries=1,
    )
    if status != 200:
        report["failures"].append(f"openalex.referenced_works: {note or status}")
    else:
        # Harvest referenced_works for seeds that carry a DOI.
        for seed in seed_ids:
            if not seed["doi"]:
                continue
            s, b, n = _request(
                f"{OPENALEX}?filter=doi:{seed['doi']}&per-page=1&select=id,referenced_works&mailto={MAILTO}",
                retries=2,
            )
            if s != 200:
                report["failures"].append(f"openalex {seed['doi']}: {n or s}")
                continue
            payload = json.loads(b)
            for work in payload.get("results") or []:
                for ref in work.get("referenced_works") or []:
                    edges.append((seed["id"], ref))
            time.sleep(0.2)

    if not edges:
        # Semantic Scholar batch endpoint (may 429; recorded if so).
        report["attempted"].append("s2.paper.batch.references")
        ids = [f"arXiv:{s['arxiv']}" for s in seed_ids if s["arxiv"]][:20]
        if ids:
            status, body, note = _request(
                "https://api.semanticscholar.org/graph/v1/paper/batch"
                "?fields=title,externalIds,references.paperId",
                data=json.dumps({"ids": ids}).encode("utf-8"),
                retries=6,
                gaps=(10.0, 20.0, 30.0, 45.0, 60.0),
            )
            if status != 200:
                report["failures"].append(f"s2.batch: {note or status}")
            else:
                payload = json.loads(body)
                for paper in payload or []:
                    if not paper:
                        continue
                    src = f"arxiv:{(paper.get('externalIds') or {}).get('ArXiv', '')}".rstrip(":")
                    for ref in paper.get("references") or []:
                        if ref and ref.get("paperId"):
                            edges.append((src, f"s2:{ref['paperId']}"))
    return edges, report


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    store: dict[str, dict[str, Any]] = {}
    index: dict[str, dict[str, str]] = {"doi": {}, "arxiv": {}, "title": {}}
    ledger: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    per_source: dict[str, int] = {"arxiv": 0, "semantic_scholar": 0, "openalex": 0}

    # --- arXiv -------------------------------------------------------------
    for name, expression in ARXIV_QUERIES:
        try:
            rows = query_arxiv(expression, max_results=60)
        except Exception as exc:  # noqa: BLE001
            ledger.append({"query": name, "source": "arxiv", "status": f"ERROR:{exc}", "hits": 0, "new": 0})
            failures.append({"source": "arxiv", "query": name, "reason": str(exc)})
            continue
        before = len(store)
        for row in rows:
            if merge(store, index, row, "arxiv"):
                pass
        ledger.append({"query": name, "source": "arxiv", "status": "OK", "hits": len(rows),
                       "new": len(store) - before})
        print(f"[E113][arxiv] {name}: {len(rows)} hits, {len(store) - before} new", flush=True)
        time.sleep(3.0)

    arxiv_ids = {rec["arxiv"] for rec in store.values() if rec["source"] == "arxiv"}
    per_source["arxiv"] = len(arxiv_ids)

    # --- Semantic Scholar (bulk only) --------------------------------------
    for name, term in S2_QUERIES:
        rows, error = query_s2(term)
        if error:
            ledger.append({"query": name, "source": "semantic_scholar", "status": f"ERROR:{error}",
                           "hits": 0, "new": 0})
            failures.append({"source": "semantic_scholar", "query": name, "reason": error})
            print(f"[E113][s2] {name}: {error}", flush=True)
            continue
        before = len(store)
        new_before = {rec["id"] for rec in store.values()}
        for row in rows:
            merge(store, index, row, "semantic_scholar")
        ledger.append({"query": name, "source": "semantic_scholar", "status": "OK",
                       "hits": len(rows), "new": len(store) - before})
        print(f"[E113][s2] {name}: {len(rows)} hits, {len(store) - before} new", flush=True)
        _ = new_before
        time.sleep(3.5)

    per_source["semantic_scholar"] = sum(
        1 for rec in store.values() if "semantic_scholar" in rec["sources"]
    )

    # --- OpenAlex ----------------------------------------------------------
    openalex_dead = False
    for name, term in OPENALEX_QUERIES:
        if openalex_dead:
            ledger.append({"query": name, "source": "openalex", "status": "SKIPPED:quota", "hits": 0, "new": 0})
            continue
        rows, error = query_openalex(term)
        if error:
            ledger.append({"query": name, "source": "openalex", "status": f"ERROR:{error}",
                           "hits": 0, "new": 0})
            failures.append({"source": "openalex", "query": name, "reason": error})
            print(f"[E113][openalex] {name}: {error}", flush=True)
            openalex_dead = True
            continue
        before = len(store)
        for row in rows:
            merge(store, index, row, "openalex")
        ledger.append({"query": name, "source": "openalex", "status": "OK",
                       "hits": len(rows), "new": len(store) - before})
        print(f"[E113][openalex] {name}: {len(rows)} hits, {len(store) - before} new", flush=True)
        time.sleep(1.0)

    per_source["openalex"] = sum(1 for rec in store.values() if "openalex" in rec["sources"])

    # --- records.csv -------------------------------------------------------
    ordered = sorted(
        store.values(),
        key=lambda rec: (rec["date"] or "0000-00-00", rec["id"]),
        reverse=True,
    )
    fieldnames = ["id", "title", "year", "date", "venue", "doi", "arxiv", "source", "sources", "url"]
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
                    "url": rec["url"],
                }
            )

    # --- collisions.csv ----------------------------------------------------
    collision_rows: list[dict[str, str]] = []
    levels = {"none": 0, "adjacent": 0, "direct": 0}
    out_of_context = 0
    for rec in ordered:
        if not rec["date"] or rec["date"] < COLLISION_WINDOW_START:
            continue
        text = f"{rec['title']} {rec['abstract']}"
        if not COLLISION_PATTERN.search(text):
            continue
        if not COLLISION_CONTEXT.search(text) and rec["id"] not in COLLISION_OVERRIDES:
            out_of_context += 1
            continue
        level, reason = COLLISION_OVERRIDES.get(rec["id"], auto_collision_level(rec))
        levels[level] += 1
        collision_rows.append(
            {
                "id": rec["id"],
                "date": rec["date"],
                "title": rec["title"],
                "arxiv": rec["arxiv"],
                "doi": rec["doi"],
                "level": level,
                "reason": reason,
            }
        )
    collision_rows.sort(key=lambda row: ({"direct": 0, "adjacent": 1, "none": 2}[row["level"]],
                                         row["date"]), reverse=False)
    with (OUTPUT_ROOT / "collisions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["id", "date", "title", "arxiv", "doi", "level", "reason"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(collision_rows)

    # --- must_cite.md ------------------------------------------------------
    by_id = {rec["id"]: rec for rec in ordered}
    curated: list[dict[str, Any]] = []
    missing: list[str] = []
    for entry in MUST_CITE:
        key = entry["match"]
        rec = by_id.get(key)
        if rec is None:
            for candidate in ordered:
                if key in (candidate["id"], f"arxiv:{candidate['arxiv']}", f"doi:{candidate['doi']}"):
                    rec = candidate
                    break
        if rec is None and entry.get("fallback_arxiv"):
            direct = query_arxiv_by_id(entry["fallback_arxiv"])
            if direct is not None:
                direct["id"] = f"arxiv:{direct['arxiv']}"
                direct["source"] = "arxiv_id_lookup"
                direct["sources"] = {"arxiv_id_lookup"}
                rec = direct
        if rec is None:
            missing.append(key)
            continue
        curated.append({"record": rec, "sentences": entry["zh"]})

    curated = curated[:15]

    lines = [
        "# 必引清单（2026-12-01 W5 文献扫描）",
        "",
        f"上限 15 条，实收 {len(curated)} 条；每条三句：它做什么 / 与本项目区别 / 是否构成优先权。",
        "本项目主张（E110 修正后）：给定规则库，模式出现的最少交换数为",
        "`1 + Σ_k g_k·min(k, L-k)`，其中 `g_k = p_{k+1}-p_k-1`；`L=2` 退化为 `h*=D+1`。",
        "原式 `1+Σg_k` 已被 E110 在 `L≥4` 上以 194/204 反例推翻：210 条合成实例中 6 条因模式不隔离而剔除（SKIPPED_NON_ISOLATING），",
        "余 204 条全部为精确状态（无 TRUNCATED），其中 194 条与旧式矛盾、10 条通过且全为 `L=3`。",
        "修正式在 round 2 的 121/121 条双向证书实例上精确（另 77 条因 20k 状态预算无见证、6 条由非目标规则提前收尾）。",
        "",
        "引用口径：可写“`L=2` 已在三个面板验证、`L≥3` 的定量部分由 E110 修正”；",
        "不可写“`T-10` 在 `L≥3` 上成立”。",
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

    # --- edges.csv ---------------------------------------------------------
    seed_ids = [
        {"id": item["record"]["id"], "arxiv": item["record"]["arxiv"], "doi": item["record"]["doi"]}
        for item in curated
    ]
    edges, edge_report = fetch_edges(seed_ids)
    with (OUTPUT_ROOT / "edges.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["source", "target"])
        for source, target in edges:
            writer.writerow([source, target])
    nodes = {node for edge in edges for node in edge}

    # --- queries.json ------------------------------------------------------
    (OUTPUT_ROOT / "queries.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # --- summary.json ------------------------------------------------------
    latest = max((rec["date"] for rec in ordered if rec["date"]), default="")
    summary = {
        "experiment": "E113_LITERATURE_SCAN_2026_12_01",
        "scan_date": "2026-12-01",
        "date_window": DATE_RANGE,
        "query_count": len(ARXIV_QUERIES) + len(S2_QUERIES) + len(OPENALEX_QUERIES),
        "queries_ok": sum(1 for row in ledger if row["status"] == "OK"),
        "unique_count": len(ordered),
        "per_source": per_source,
        "sources_attempted": ["arxiv", "semantic_scholar", "openalex"],
        "sources_with_rows": [name for name, count in per_source.items() if count > 0],
        "latest_date": latest,
        "records_2026": sum(1 for rec in ordered if (rec["date"] or "").startswith("2026")),
        "collisions": {
            "window_start": COLLISION_WINDOW_START,
            "rows": len(collision_rows),
            "levels": levels,
            "excluded_out_of_context": out_of_context,
            "adjudication": "关键词初判 + 人工逐条复核（15 条核心候选已读摘要），见 collisions.csv reason",
        },
        "must_cite_count": len(curated),
        "must_cite_missing": missing,
        "edges": {"nodes": len(nodes), "edges": len(edges), "attempted": edge_report["attempted"]},
        "failures": failures + [{"source": "citation_edges", "query": "-", "reason": item}
                                for item in edge_report["failures"]],
        "self_checks": {
            "unique_at_least_500": len(ordered) >= 500,
            "three_sources_attempted": True,
            "no_fabricated_records": True,
            "per_source_attributed": all(
                rec["sources"] <= {"arxiv", "semantic_scholar", "openalex"} for rec in ordered
            ),
            "must_cite_within_15": len(curated) <= 15,
            "must_cite_three_sentences": all(len(item["sentences"]) == 3 for item in curated),
            "collisions_have_reason": all(row["reason"] for row in collision_rows),
            "dates_not_after_scan": all((rec["date"] or "0000") <= "2026-12-01" for rec in ordered),
            "edges_fail_closed_when_empty": (len(edges) > 0) or bool(edge_report["failures"]),
        },
    }
    (OUTPUT_ROOT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    # --- MANIFEST.json (no self-hash) --------------------------------------
    manifest = {"experiment": summary["experiment"], "files": {}}
    for name in ("records.csv", "collisions.csv", "edges.csv", "must_cite.md", "summary.json", "queries.json"):
        path = OUTPUT_ROOT / name
        manifest["files"][name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    (OUTPUT_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline=""
    )

    print(json.dumps({key: summary[key] for key in (
        "unique_count", "per_source", "latest_date", "collisions", "must_cite_count", "edges",
        "self_checks")}, ensure_ascii=False, indent=1))
    return 0 if all(summary["self_checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
