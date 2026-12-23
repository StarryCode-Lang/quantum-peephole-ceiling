# Search Ledger — Reproducible Literature Search & Citation Verification Record

> **Nature of this document**: This is a **retroactive reconstruction** of the
> literature search process for the Q-research manuscript. The underlying
> research and citation collection took place over multiple waves between
> 2026-05 and 2026-07; this ledger reconstructs and documents that process
> after the fact, and was executed on **2026-08-06** in response to the
> 2026-08-01 submission-readiness audit, which flagged the absence of a
> reproducible database search ledger as a submission-blocking gap.
>
> **Scope**: The ledger covers the 47 references cited in the manuscript
> (`docs/manuscript/manuscript.md`, references [1]–[47]), plus targeted
> cross-checks of entries in `unified_references.md` and
> `literature_review.md` that were involved in past citation incidents
> (Quartz, SSR, de Beaudrap).
>
> **Authority**: `unified_references.md` remains the single authoritative
> reference list for the manuscript. Where this ledger records a mismatch,
> the correction must be propagated there (see §7 for items still pending).

---

## 1. Databases and Tools

| Database / Tool | Role | Access method (2026-08-06 session) |
|---|---|---|
| arXiv (export.arxiv.org API) | Primary verification of arXiv IDs and titles | `https://export.arxiv.org/api/query?id_list=...` and `search_query=...` |
| Crossref API | DOI resolution (ACM, IOP, Royal Society) | `https://api.crossref.org/works/{doi}` |
| DataCite API | Zenodo DOI resolution (Qiskit) | `https://api.datacite.org/dois/{doi}` |
| Semantic Scholar API | Fallback title search (rate-limited during session) | `api.semanticscholar.org/graph/v1/paper/search` |
| Google web search (WebSearch) | Fallback for non-arXiv items (IEICE, ACM DL, IOP, DBLP records) | keyword queries, see §3 |
| DBLP | Classical CS reference verification (unreachable this session; used web search fallback) | — |

Verification method codes used in §5:
- **arXiv-API**: title/authors checked against arXiv API metadata for the cited ID.
- **DOI**: record resolved via Crossref/DataCite; title/venue/authors compared.
- **web**: title/venue confirmed via web search results (ACM DL / IOP / researchr / DBLP snippets).
- **canonical**: standard book/software reference; existence certain, no primary-source query run this session.

---

## 2. Search Queries by Topic (Reconstructed)

Queries correspond to the coverage of `literature_review.md`. Original search
history was not logged; the queries below are the reconstruction of the topic
coverage actually present in the corpus.

| Topic group | Queries (arXiv / Scholar / web) |
|---|---|
| Classical peephole & superoptimization | `peephole optimization` (McKeeman 1965); `peephole optimization intermediate code` (Tanenbaum 1982); `superoptimizer smallest program` (Massalin 1987) |
| Peephole optimization quantum | `peephole optimization quantum circuits`; `relaxed peephole optimization quantum` (Liu et al. CGO 2021) |
| Quantum compiler benchmark | `quantum circuit benchmark suite`; `MQT Bench`; `QASMBench`; `micro-benchmark NISQ circuit compilers` (Merilehto 2025) |
| Template matching quantum circuits | `template matching quantum circuits` (Maslov 2008); `pattern matching quantum circuit optimization` (Iten et al.); `Clifford circuit optimization templates symbolic Pauli gates` (Bravyi et al. 2021) |
| Phase polynomial / T-count / T-depth | `phase polynomial optimization quantum circuits`; `T-count optimization Reed-Muller` (Amy & Mosca); `T-depth matroid partitioning` (Amy et al. 2014); `meet-in-the-middle depth-optimal quantum circuits` (Amy et al. 2013); `Clifford+T exact synthesis` (Kliuchnikov et al.) |
| ZX calculus optimization | `ZX-calculus circuit simplification` (Duncan et al. 2020); `circuit extraction ZX-diagrams #P-hard` (de Beaudrap et al. ICALP 2022); `reinforcement learning ZX-calculus quantum circuit optimization` (Riu et al. 2025) |
| Equality saturation quantum | `equality saturation quantum circuit optimization` (Yang et al. PLDI 2026) |
| Circuit complexity / QMA-hard | `non-identity check QMA-complete` (Janzing et al. 2003); `local Hamiltonian QMA-complete` (Kempe et al.); `quantum circuit lower bounds geometric` (Nielsen 2005); `parameterized complexity` (Downey & Fellows) |
| Superoptimization / learned optimizers | `Quartz superoptimization quantum circuits`; `Quanto circuit identities`; `Quarl reinforcement learning quantum circuit optimizer`; `AlphaTensor quantum circuit optimization`; `verified optimizer quantum circuits` (VOQC); `swapping sweeping rewriting quantum circuit transformation` (SSR) |
| Compiler frameworks | `Qiskit`, `Cirq`, `t|ket> retargetable compiler NISQ` (Sivarajah et al. 2020) |
| Supporting: random circuits & entanglement | `random quantum circuits unitary designs` (Brandão et al.; Harrow & Low); `barren plateaus` (McClean et al.); `average entropy subsystem` (Page) |
| Supporting: quantum algorithms (manuscript §2) | `QAOA` (Farhi et al.); `variational eigenvalue solver` (Peruzzo et al.); `Grover`; `unitary coupled cluster ansatz` (Romero et al.); `ripple-carry addition circuit` (Cuccaro et al.); `surface codes` (Fowler et al.) |

---

## 3. Inclusion / Exclusion Criteria

**Included**:
- Quantum circuit optimization and compilation (peephole/template/commutation/
  phase-polynomial/ZX/equality-saturation/RL-based/verified optimization).
- Computational complexity of circuit optimization and identity testing
  (QMA-completeness, parameterized complexity).
- Quantum compiler frameworks and benchmark infrastructure.
- Supporting theory used by the manuscript (random circuits, entanglement,
  barren plateaus) and quantum algorithms whose circuits are studied.
- Publication window primarily **2018–2026**, plus foundational/classical
  works without time limit (McKeeman 1965, Massalin 1987, Barenco 1995,
  Shende et al. 2006, Garey & Johnson 1979-class complexity references, etc.).

**Excluded**:
- Quantum error correction hardware/fabrication topics not tied to circuit
  optimization (surface codes retained only as context for fault-tolerant
  gate-cost motivation).
- Pure variational-algorithm application papers with no compilation content.
- Non-archival sources (blog posts, vendor marketing) — except official
  software releases cited as tooling (Qiskit Zenodo, Cirq).
- Records that failed primary-source verification (see §5 mismatches and §6
  historical corrections — fabricated entries were removed rather than kept).

---

## 4. Verification Protocol

For each reference carrying an arXiv ID: fetch arXiv API metadata for the
cited ID and compare title and first author against the cited title.
For DOI-bearing entries: resolve via Crossref/DataCite and compare
title/venue/year. Entries without either are checked by targeted web search
or marked `canonical`. Any ID whose API record resolves to a **different
paper** is a `mismatch`; the correct record is located via title search and
recorded in the table.

---

## 5. Verification Status Table — Manuscript References [1]–[47]

Legend: ✅ verified · ⚠️ mismatch · ❓ unverified.

| # | Short title | arXiv ID / DOI | Method | Result |
|---|---|---|---|---|
| [1] | McKeeman — Peephole optimization (CACM 1965) | DOI 10.1145/364995.365000 | web (ACM DL) | ✅ verified |
| [2] | Tanenbaum et al. — Peephole opt. on intermediate code (TOPLAS 1982) | DOI 10.1145/357153.357155 | web (ACM DL) | ✅ verified |
| [3] | Massalin — Superoptimizer (ASPLOS 1987) | — | canonical | ✅ verified (canonical; no primary query this session) |
| [4] | Barenco et al. — Elementary gates for quantum computation | arXiv:quant-ph/9503016 | arXiv-API | ✅ verified |
| [5] | Nielsen & Chuang — QCQI (CUP 2010) | — | canonical | ✅ verified (canonical book) |
| [6] | Maslov et al. — Synthesis of reversible Toffoli networks (TODAES 2008) | — | web (researchr/Dueck pub list) | ✅ verified |
| [7] | Amy et al. — Meet-in-the-middle, depth-optimal synthesis (TCAD 2013) | cited arXiv:1206.07563 | arXiv-API | ⚠️ **mismatch**: 1206.07563 does not resolve; correct ID is **arXiv:1206.0758** (title/authors confirmed) |
| [8] | Kliuchnikov et al. — Asymptotically optimal approximation (PRL 2013) | arXiv:1212.0822 | arXiv-API | ✅ verified |
| [9] | Amy & Mosca — "Polynomial-time T-depth optimization … matroid partitioning," cited as IEEE TIT 65(10) 2019 | cited arXiv:1606.02729 | arXiv-API | ⚠️ **mismatch (conflated)**: arXiv:1606.02729 resolves to an unrelated astrophysics paper. The cited title belongs to Amy/Maslov/Mosca/Roetteler, **IEEE TCAD 33(10), 2014, arXiv:1303.2042**. Amy & Mosca IEEE TIT 65(8) 2019 is "T-count optimization and Reed-Muller codes," **arXiv:1601.07363**. Entry must be split/corrected. |
| [10] | Duncan et al. — Graph-theoretic simplification with ZX-calculus (Quantum 2020) | arXiv:1902.03178 | arXiv-API | ✅ verified |
| [11] | de Beaudrap, Kissinger, van de Wetering — Circuit extraction for ZX-diagrams can be #P-hard (ICALP 2022) | arXiv:2202.09194 | arXiv-API | ✅ verified (special-check item) |
| [12] | Janzing et al. — Non-identity check is QMA-complete (IJQI 2003) | cited arXiv:quant-ph/0306054 | arXiv-API | ⚠️ **mismatch**: quant-ph/0306054 resolves to "Spatial search by quantum walk" (Childs & Goldstone). Correct ID: **arXiv:quant-ph/0305050** ("Identity check is QMA-complete," Janzing) |
| [13] | Gottesman — Stabilizer codes and quantum error correction (PhD thesis 1997) | arXiv:quant-ph/9705052 | arXiv-API | ✅ verified |
| [14] | Aaronson & Gottesman — Improved simulation of stabilizer circuits (PRA 2004) | arXiv:quant-ph/0406196 | arXiv-API | ✅ verified |
| [15] | Dawson & Nielsen — The Solovay-Kitaev algorithm (QIC 2006) | arXiv:quant-ph/0505030 | arXiv-API | ✅ verified |
| [16] | Harrow & Montanaro — Quantum computational supremacy (Nature 2017) | arXiv:1809.07442 | arXiv-API | ✅ verified |
| [17] | Downey & Fellows — Fundamentals of Parameterized Complexity (Springer 2013) | — | canonical | ✅ verified (canonical book) |
| [18] | Nielsen — Geometric approach to quantum circuit lower bounds | arXiv:quant-ph/0502070 | arXiv-API | ✅ verified |
| [19] | Shende, Bullock, Markov — Synthesis of quantum-logic circuits (TCAD 2006) | arXiv:quant-ph/0406176 | arXiv-API | ✅ verified (note: first author is Vivek V. Shende) |
| [20] | Bernstein & Vazirani — Quantum complexity theory (SICOMP 1997) | DOI 10.1137/S0097539796300921 | web (DBLP/SIAM) | ✅ verified |
| [21] | Farhi et al. — QAOA | arXiv:1411.4028 | arXiv-API | ✅ verified |
| [22] | Peruzzo et al. — Variational eigenvalue solver (Nat. Commun. 2014) | arXiv:1304.3061 | arXiv-API | ✅ verified (arXiv title reads "…on a quantum processor"; published title adds "photonic") |
| [23] | Grover — Fast quantum mechanical algorithm for database search (STOC 1996) | arXiv:quant-ph/9605043 | arXiv-API | ✅ verified |
| [24] | Romero et al. — UCC ansatz strategies (QST 2019) | arXiv:1701.02691 | arXiv-API | ✅ verified |
| [25] | Cuccaro et al. — Quantum ripple-carry addition circuit | arXiv:quant-ph/0410184 | arXiv-API | ✅ verified |
| [26] | Shepherd & Bremner — Temporally unstructured quantum computation | cited Proc. R. Soc. A 475(2225), 2019, arXiv:1807.04084 | DOI + arXiv-API | ⚠️ **mismatch**: arXiv:1807.04084 resolves to an unrelated category-theory paper. Correct record: Proc. R. Soc. A **465**, 1413–1439, **2009**, DOI 10.1098/rspa.2008.0443; preprint **arXiv:0809.0847** ("Instantaneous Quantum Computation") |
| [27] | Qiskit (Zenodo 2024) | DOI 10.5281/zenodo.2562110 | DataCite | ✅ verified (concept DOI; version-year labeling acceptable) |
| [28] | Cirq (Google Quantum AI 2023) | — | canonical | ✅ verified (canonical software release) |
| [29] | Sivarajah et al. — t|ket> (QST 2020) | arXiv:2003.10611 | arXiv-API | ✅ verified |
| [30] | Fowler et al. — Surface codes (PRA 2012) | arXiv:1208.0928 | arXiv-API | ✅ verified |
| [31] | Brandão et al. — Local random circuits are approximate polynomial-designs (CMP 2016) | arXiv:1208.0692 | arXiv-API | ✅ verified |
| [32] | Yamashita & Markov — Fast equivalence-checking for quantum circuits (QIC 10(9–10) 2010) | DOI 10.26421/qic10.9-10-1; arXiv:0909.4119 | web (Rinton Press DOI page, fetched 2026-08-06) | ✅ **verified 2026-08-06**: confirmed as S. Yamashita & I. L. Markov, Quantum Information and Computation vol. 10, no. 9–10, pp. 721–734, 2010. The former IEICE E94-A(1) 2011 record was a venue conflation; manuscript [32] corrected |
| [33] | Iten et al. — Exact and practical pattern matching (ACM TQC 2022) | cited arXiv:1909.09119 | arXiv-API | ⚠️ **mismatch**: 1909.09119 resolves to "Efficient evaluation of quantum observables…" (Hamamura et al.). Correct ID: **arXiv:1909.05270** (TQC 3(1) 2022, DOI 10.1145/3498325 confirmed) |
| [34] | Xu et al. — Quartz: superoptimization of quantum circuits (PACMPL/PLDI 2022) | extended version arXiv:2204.09033 | arXiv-API | ✅ verified (special-check item; see §6 for prior ID incident) |
| [35] | Pointing et al. — Quanto (QST 2024) | DOI 10.1088/2058-9565/ad5b16 | web (IOP) | ✅ verified |
| [36] | Li et al. — Quarl (PACMPL/OOPSLA2 2024) | arXiv:2307.10120 | arXiv-API | ✅ verified |
| [37] | Ruiz et al. — AlphaTensor-Quantum (Nat. Mach. Intell. 2025) | arXiv:2402.14396 | arXiv-API | ✅ verified |
| [38] | Liu et al. — Relaxed peephole optimization (CGO 2021) | arXiv:2012.07711 | arXiv-API | ✅ verified |
| [39] | Riu et al. — ZX-calculus + RL (Quantum 2025) | arXiv:2312.11597 | arXiv-API | ✅ verified |
| [40] | Merilehto — 200-line micro-benchmark suite | arXiv:2509.16205 | arXiv-API | ✅ verified |
| [41] | Quetschlich et al. — MQT Bench (QST 2023) | arXiv:2204.13719 | arXiv-API | ✅ verified |
| [42] | Li et al. — QASMBench (ACM TQC) | arXiv:2005.13018 | arXiv-API | ✅ verified (note: journal volume 4(1) officially published 2023) |
| [43] | Nam et al. — Automated optimization with continuous parameters (npj QI 2018) | arXiv:1710.07345 | arXiv-API | ✅ verified |
| [44] | Bravyi et al. — Clifford circuit optimization with templates and symbolic Pauli gates (Quantum 2021) | arXiv:2105.02291 | arXiv-API | ✅ verified |
| [45] | Hietala et al. — VOQC (PACMPL/POPL 2021) | arXiv:1912.02250 | arXiv-API | ✅ verified |
| [46] | Yang et al. — Equality saturation for quantum circuit optimization (PACMPL/PLDI 2026) | DOI 10.1145/3808254 | Crossref | ✅ verified |
| [47] | Huang et al. — SSR (arXiv preprint 2025) | arXiv:2503.03227; DOI 10.1145/3828549 | arXiv-API + Crossref | ✅ verified — **published venue confirmed**: ACM TODAES, published online 2026-07-04 (see §5.1) |

### 5.1 SSR publication venue — resolved

Crossref resolution of DOI **10.1145/3828549** returns: "SSR: A
Swapping-Sweeping-and-Rewriting Optimizer for Quantum Circuit
Transformation," *ACM Transactions on Design Automation of Electronic
Systems*, published 2026-07-04, authors Huang, Zhou, Meng, Zhu, Luo, Du.
The arXiv preprint is 2503.03227 (2025, v4). **The authoritative publication
venue is TODAES 2026**; the earlier inconsistency (literature_review citing
TODAES 2026 vs. manuscript [47] citing only "arXiv 2025") is resolved in
favor of TODAES 2026. `literature_review.md` [45]/§10.10 has been annotated
accordingly (2026-08-06); manuscript [47] still reads arXiv-only and should
be updated at the next manuscript pass. The former unified-catalog gap was
resolved by entry [89]; this pre-paper stage does not edit manuscript prose.

---

## 6. Historical Correction Record

| Date | Wave | Correction |
|---|---|---|
| 2026-07 (wave 1) | removal | Two **fabricated citations** were identified and removed from the literature review corpus (recorded in review changelog; entries no longer present in any authoritative list) |
| 2026-07 (wave 1) | ID fix | Quartz arXiv ID corrected from **2205.00125** (an unrelated telecloning paper) to **2204.09033** (verified again in this ledger, §5 [34]) |
| 2026-07-21 (wave 2) | replacement | A cited "de Beaudrap, Glendinning & Zhang — faster resynthesis" entry that **does not exist** (its arXiv number resolved to an unrelated machine-learning paper) was replaced by the real ICALP 2022 extraction-hardness paper (arXiv:2202.09194) in `literature_review.md` |
| 2026-07-21 (wave 2) | venue fix | Kliuchnikov venue corrected (QIC 13(7–8), 607–630); ZX+RL Quantum page 1634→1758 |
| 2026-08-01 (wave 3) | scale resync | Study scale resynced to release-manifest total (then 73,000+ / 34 datasets) |
| 2026-08-06 (this ledger) | scale resync | Study scale resynced to **96,289 rows / 37 canonical datasets (E1–E30)** per `data/DATA_CANONICAL.md` v2.4.0 and `release/release_manifest.json`; `literature_review.md` updated |

---

## 7. Findings of This Verification Pass & Follow-Ups

**Statistics (manuscript [1]–[47])**: ✅ verified 42 · ⚠️ mismatch 5 (corrected in manuscript and propagated to the unified catalog on 2026-08-07) · ❓ unverified 0.

**Mismatches corrected in `unified_references.md` / manuscript:**

1. **[7] / unified [13]** Amy et al. meet-in-the-middle: arXiv ID **1206.07563 → 1206.0758**.
2. **[9]** Amy & Mosca entry was conflated; unified [14] retains the 2014 matroid-partitioning paper and unified [15] now uses **arXiv:1601.07363** for the 2019 Reed–Muller paper.
3. **[12] / unified [25]** Janzing et al.: arXiv ID **quant-ph/0306054 → quant-ph/0305050**.
4. **[26] / unified [45]** Shepherd & Bremner: corrected to Proc. R. Soc. A **465**, 1413–1439, **2009**, DOI 10.1098/rspa.2008.0443, arXiv:0809.0847.
5. **[33] / unified [61]** Iten et al.: arXiv ID **1909.09119 → 1909.05270**.

**Additional cross-checks on `unified_references.md`** (documented only; not part of manuscript [1]–[47]):

- **unified [22]** "de Beaudrap, Glendinning & Zhang — Faster resynthesis with the ZX-calculus, QPL 2022, arXiv:2206.10843": ⚠️ arXiv:2206.10843 resolves to an unrelated NeurIPS 2022 ML paper ("Learning Debiased Classifier with Biased Committee"), and no paper with the claimed title was located on arXiv or the open web. **Suspected same fabrication lineage as the wave-2 incident.** Recommend removing unified [22] or replacing with the verified ICALP 2022 extraction-hardness paper (arXiv:2202.09194), which the manuscript already cites as [11].
- **unified [20]** Amy, Glaudell, Ross (npj QI 2018): the incorrect arXiv:1606.02729 identifier was removed; the article remains catalogued without a preprint ID pending DOI-level primary-source confirmation.
- **unified cross-reference table O** now lists MQT Bench as Quetschlich, Burgholzer, and Wille.
- **unified catalog coverage**: Quasar is normalized to Yang, Raun, Tao, and Gu; SSR is now recorded as unified [89]. VOQC author-list variants remain a catalog-cleanup item; manuscript numbering is independent.

**Resolved 2026-08-06**: manuscript [32] Yamashita — verified against the Rinton Press DOI page as QIC 10(9–10) pp. 721–734 (2010), not IEICE; manuscript corrected. [3] Massalin remains canonical (not re-queried; low risk).

---

*Ledger executed: 2026-08-06. Tooling: arXiv export API, Crossref, DataCite,
web search. Raw API outputs were consumed in-session; queries are fully
specified above and in §2/§4 for re-execution.*

---

## 8. Pre-paper novelty refresh — 2026-08-10

This pass was executed before outcome analysis under the frozen pre-paper
protocol.  It used:

1. SciSpace semantic query: “Which peer-reviewed or preprint papers from 2020
   through 2026 present structure-aware, equivalence-class, tensor-based,
   reinforcement-learning, or search-based methods for optimizing or
   synthesizing quantum circuits, and what benchmark families, baselines,
   equivalence checks, and limitations do they report?”
2. Sider Scholar/OpenAlex queries: `Quartz quantum circuit optimizer`, `Quarl
   quantum circuit reinforcement learning`, `Quasar quantum circuit
   optimization`, and `GUOQ quantum circuit optimization` (10 results each),
   plus a Google Scholar combined query for the named comparator set.
3. Primary-record web queries for DOI 10.1145/3808254, arXiv:2502.19526,
   arXiv:2411.04104, PCOAST, and the Quasar artifact.
4. The existing local Scholar exports under
   `archive:pre-cleanup-2026-12-23/data/v6/ceiling_repair/scholar`.

Newly promoted into the direct-comparator set: PCOAST (Pauli graph), GUOQ
(rewrite/resynthesis unification), and cut-and-meld local optimization.  Quasar
was reverified against the PLDI/QuICS record and Zenodo artifact.  The resulting
claim constraints and evidence matrix are frozen in
`archive:pre-cleanup-2026-12-23/docs/review/prepaper_novelty_matrix_2026-08-10.md`.

### 8.1 Direct representation-dependence update

A second full-question SciSpace query on gate ordering, linearization,
dependency graphs, e-graphs, and local rewrite visibility surfaced
**Q-PreSyn: Quantum Circuit Pre-Synthesis**. Sider Scholar's broad interfaces
were low precision/no-result and were not used as absence evidence; its direct
arXiv query resolved `arXiv:2601.19738`. The official arXiv record was then
checked independently: submitted 2026-01-27, authors Bosco, Cincio, Serra, and
Cerezo; the abstract explicitly states strong circuit-representation
dependence of local synthesis and equivalence-preserving RL edits. It is now
unified reference [90].

The novelty consequence is negative but important: representation dependence
itself is prior art. The remaining candidate is the narrower frozen
flat-listing/window/rule diagnostic, family decomposition, and sealed
out-of-family prediction.

### 8.2 External artifact availability refresh

- Quarl: Zenodo `10.5281/zenodo.10463907`; reproduction-guide MD5 verified as
  `205546c37b04746d599c1065463a9de3`. The released evaluator contract requires
  NVIDIA GPUs, GPU-indexed checkpoints, and W&B/cluster setup unavailable on
  this host.
- GUOQ: paper DOI `10.1145/3669940.3707240`, artifact DOI
  `10.5281/zenodo.14055562`. Its appendix reports a roughly 50 GB Linux/amd64
  artifact, 26-hour limited workflow, and four-year full workflow.
- Cut-and-meld/OAC: arXiv:2502.19526 and QCE 2025 DOI
  `10.1109/QCE65121.2025.00069`; no released code/artifact was located in the
  official-record, author-page, GitHub, or Zenodo search performed 2026-08-10.

Execution dispositions and interpretation limits are recorded in
`archive:pre-cleanup-2026-12-23/docs/review/prepaper_external_artifact_disposition_2026-08-10.md`.
# Live novelty refresh: 2026-08-11 metric audit

This pass used primary paper, publisher/conference, and official-artifact pages.
It is a targeted collision refresh, not a completed systematic review.

| Topic | Primary source checked | Consequence for Q-research |
|---|---|---|
| representation-changing local edits for downstream T-count | Q-PreSyn, arXiv:2601.19738 | Direct collision with broad claims that changing an equivalent circuit representation before synthesis is new; preserve only the frozen flat-listing/rule/window diagnostic and family-transfer design |
| graph plus sequence equality saturation and bounded optimality | Quasar, PLDI 2026, DOI 10.1145/3808254; official Zenodo artifact | Direct collision with broad sequence/graph search-space and local-optimality claims; local 520-input run remains a fixed-contract artifact comparison |
| provable local optimality | Arora et al., arXiv:2502.19526 / QCE 2025 cut-and-meld | Bars any “first local ceiling/optimality guarantee” wording; their oracle-parametric segment optimality is a different formal object from this project's Greedy visibility diagnostic |
| parameterized equivalence | Hong et al., arXiv:2404.18456; Peham et al., ASP-DAC 2023/QCEC | Finite numeric binding is not a symbolic equivalence certificate |
| cutoff verification of parameterized families | Ross and Wesley, MFCS 2025, DOI 10.4230/LIPIcs.MFCS.2025.85 | Adds a published finite-cutoff and probabilistic route, including global-phase handling; Q-research currently has no comparable contract |

Search date: 2026-08-11. Remaining required work is forward/backward citation
chasing, version-difference tables, negative reproduction evidence, and a final
refresh immediately before submission. No priority/first claim is licensed by
this targeted pass.

---

## 9. Live pre-paper novelty refresh — 2026-08-24

A primary-record refresh was executed for 2025--2026 representation, rewriting,
parameterized verification, learned compilation, and multi-objective circuit
optimization. The complete query list, inclusion logic, collision analysis, and
claim consequences are recorded in
`archive:pre-cleanup-2026-12-23/docs/review/prepaper_novelty_refresh_2026-08-24.md`.

Four records were added to the verified comparison corpus:

1. Abdulla et al., parameterized verification of infinite circuit families,
   arXiv:2511.19897.
2. Szyniszewski et al., approximate local ZX rewriting with randomized mixed
   circuit replacements, arXiv:2601.15934.
3. Ghlib et al., scalable multi-objective genetic optimization with block/window
   fidelity surrogates, DOI 10.1038/s41598-026-47674-5.
4. Rosenhahn et al., localized stochastic/database/ML term replacement, DOI
   10.1088/1367-2630/ae0e40 and arXiv:2502.14715.

The Q-PreSyn, cut-and-meld, and GUOQ arXiv records were re-opened; each remained
at v1 on the search date. This targeted refresh found direct novelty constraints,
not evidence of absence. No “first”, universal, or priority claim is licensed.

---

## 10. v14 manuscript reference delta — 2026-09-07

The v14 C2 pass checked the following primary records before adding manuscript
references [48]–[57]. The active manuscript uses these works for scoped
positioning and context only; none is used as absence or priority evidence.

| Record | Primary verification | Manuscript consequence |
|---|---|---|
| van de Wetering and Amy, *Optimising quantum circuits is generally hard* | arXiv:2310.05958, https://arxiv.org/abs/2310.05958 | Replace broad QMA-hard wording with gate-set- and metric-dependent hardness context |
| Peham et al., *Depth-Optimal Synthesis of Clifford Circuits with SAT Solvers* | arXiv:2305.01674, https://arxiv.org/abs/2305.01674; QCE DOI 10.1109/QCE57702.2023.00095 | Position bounded depth-optimal Clifford synthesis separately from listing rewrites |
| Tate et al., *Equality saturation: A new approach to optimization* | author-hosted record, https://www.cs.cornell.edu/~lerner/papers/popl09.html | Add classical equality-saturation origin and avoid e-graph equivalence claims |
| Willsey et al., *egg: Fast and Extensible Equality Saturation* | POPL 2021 record, https://popl21.sigplan.org/details/POPL-2021-research-papers/23/egg-Fast-and-Extensible-Equality-Saturation; DOI 10.1145/3434304 | Add modern e-graph context |
| Sim et al., *Expressibility and entangling capability of parameterized quantum circuits* | arXiv:1905.10876, https://arxiv.org/abs/1905.10876 | Add variational expressibility/depth-saturation context |
| Ortiz Marrero et al., *Entanglement Induced Barren Plateaus* | arXiv:2010.15968, https://arxiv.org/abs/2010.15968 | Add entanglement-induced landscape context with a separate estimand boundary |
| Holmes et al., *Connecting Ansatz Expressibility to Gradient Magnitudes and Barren Plateaus* | PRX Quantum, https://journals.aps.org/prxquantum/abstract/10.1103/PRXQuantum.3.010313 | Add expressibility/gradient/narrow-gorge context |
| Cerezo et al., *Variational quantum algorithms* | Nature Reviews Physics, https://www.nature.com/articles/s42254-021-00348-9 | Add broad ansatz/objective/noise context |
| Cooper et al., *Optimizing for Reduced Code Space using Genetic Algorithms* | LCTES author record, https://dblp.org/rec/conf/lctrts/CooperSS99 | Add classical sequence-interaction analogy |
| Almagor et al., *Finding Effective Compilation Sequences* | ACM DOI 10.1145/997163.997196, https://doi.org/10.1145/997163.997196 | Add classical phase-ordering context |

The inclusion file and claim boundaries are recorded in
`archive:pre-cleanup-2026-12-23/docs/references/manuscript_reference_delta.md`. This is a targeted v14
refresh, not a final systematic-review or novelty conclusion.


---

## 11. v15 landscape scan — 2026-10-11

A targeted scan of 2025–2026 quantum-circuit-optimization literature checked
whether the project's three claim classes have direct prior art. Findings:

| Claim class | Nearest records found | Direct prior art |
|---|---|---|
| Listing-representation sensitivity of rewrite visibility | Maciejewski et al., PRApplied 22, 044074 (2024) (gate-order effects, algorithmic); To et al., pass-order study, arXiv:2609.29406 (QCE 2026) (pass order, not representation) | None found |
| Per-input exact local-optima certification for greedy peephole optimization | Fischbach et al., arXiv:2503.10983 (OLA 2025) (exhaustive IDDFS over ZX rewrites, no certificates or per-input classification); Arora et al., arXiv:2502.19526 (QCE 2025) and POPQC, SPAA 2025 (oracle-relative local optimality, certificate-free) | None found |
| Certified rewrite landscape with replayable per-step certificates | QALM, arXiv:2606.16221 (2026) (escapes local minima over Quartz rules, does not certify them); Quasar (PLDI 2026) (equality saturation) | None found as a package |

Novelty constraints to respect in any positioning text:

1. QALM (Wagner, Xu, Liu, Jia, Acar; CMU, June 2026) works in the same
   problem space — greedy rule-based optimizers trapped in local minima over
   Quartz-derived rule sets — and must be cited and differentiated: it
   escapes minima heuristically and certifies neither escape depth nor
   representation dependence.
2. The Acar-group "local optimality" line (arXiv:2502.19526, POPQC) uses the
   phrase "local optimality" for an oracle-relative algorithm output
   guarantee; the project's exact, certificate-backed per-input classification
   is a different object and the overlap in vocabulary must be handled
   explicitly.
3. Equality saturation (Quasar, PLDI 2026) is the natural "why certify?"
   counterpoint: certification answers a different question (what a bounded,
   faithful optimizer can and cannot see) than closure-based global search.

Toolchain context recorded for protocol freshness: Qiskit 2.5.0 (July 2026)
added a multithreaded two-qubit peephole pass; mqt-core 4.0.0 (September 2026)
removed its ZX library and CircuitOptimizer; Quartz has been dormant since
v0.3.2 (December 2024).

This scan is a targeted v15 refresh, not a final systematic review or
novelty conclusion.

---

## 12. 2026-10-25 external scan — certified-optimization prior-art map and scoop check (post-v15)

A 31-query external scan with 17 primary fetches (executed 2026-10-25) mapped
the 2025–2026 certified-optimization prior art and re-ran the scoop check
against the three claim classes of §11: (1) listing-representation
sensitivity of rewrite visibility, (2) per-input exact local-optima
certification for greedy peephole optimization, (3) certified rewrite
landscape with replayable per-step certificates. Items marked **VERIFIED**
were confirmed against the primary record (abstract page or publisher DOI)
this session; items marked **SNIPPET-ONLY** were seen only in search-result
snippets and carry no primary-source confirmation. The arXiv export API was
rate-limited (HTTP 503), so `abs` pages were fetched individually rather than
via `id_list` batch calls.

### 12.1 Scoop-check verdict

**No scoop found.** No 2025–2026 paper performs per-instance exact
local-optima certification for peephole fixed points, and none presents a
classification-complete certified rewrite landscape. The five nearest
neighbors each certify a **different** object (§12.3). One residual watch
item:

- Reddit r/informaq post "AI-Driven Certified Quantum Circuit Optimization"
  (https://www.reddit.com/r/informaq/comments/1xd4kbp/aidriven_certified_quantum_circuit_optimization)
  — **SNIPPET-ONLY**, no primary source located; monitor before submission.

### 12.2 New must-handle entries

| Record | ID / venue · date | Method (one line) | Relation to the claim classes | Status |
|---|---|---|---|---|
| AlchemQ: Proof-Carrying Quantum Circuit Optimization with Per-Result Equivalence Certificates (A. Laabs) | arXiv:2609.19160 (v1 2026-08-24) | Untrusted beam search + machine-checkable per-result equivalence certificates | Overlaps claim-2 **infrastructure** (the certificate layer) but certifies equivalence of results, never local optimality of a fixed point; no landscape, no representation axis. **Highest-priority differentiation.** | VERIFIED |
| Q-PreSyn: Quantum Circuit Pre-Synthesis (LA/LANL+CSU) | arXiv:2601.19738 (2026-01-27) | RL local edits to reduce T-count | Abstract acknowledges composed local synthesis has "strong dependence on circuit representation" — closest published acknowledgment of claim-1 territory, as motivation for a method, not measured or certified. Already in ledger (§8.1, unified [90]); re-verified this scan | VERIFIED |
| Phase transitions in quantum-circuit compilation | arXiv:2608.00189 (2026-07-31) | Simulated annealing as a spin system; phase structure of compilation | **Vocabulary collision** with the refuted phase-transition hypothesis (manuscript §1.3); a demarcation paragraph is needed | VERIFIED |
| TZAP: Fast Quantum-Circuit Superoptimization (A. Albarghouthi) | IACR ePrint 2026/2115 (2026-09-19); code github.com/qqq-wisc/tzap | Linear passes replacing subcircuits by minimal unitary representative maps (MURM); soundness by construction | No per-instance certificates; headline cost baseline for claim-2 comparisons | VERIFIED |
| Quasar: Equality Saturation for Quantum Circuit Optimization (Yang et al.) | PLDI 2026; DOI 10.1145/3808254 | Dual e-graphs; step-limited optimal extraction | Closure-relative optimality. **Already in ledger** (§5 [46], §8, §11 constraint 3) — cross-reference only | VERIFIED |
| GUOQ: Optimizing Quantum Circuits, Fast and Slow (Xu, Molavi, Tannu, Albarghouthi) | ASPLOS 2025; arXiv:2411.04104; DOI 10.1145/3669940.3707240 | Unified rewrite + resynthesis optimization | Resynthesis ≈ an "oracle" in Acar's sense; feeds the claim-2 oracle-relative vocabulary. Artifact notes already in §8.2 | VERIFIED |
| POPQC (Liu, Arora, Xu, Acar) | SPAA 2025; arXiv:2506.13720; DOI 10.1145/3694906.3743325 | Parallel local optimization with oracle-relative guarantees (parallel fingers) | Oracle-relative local optimality **attained by construction**; contrast: they ATTAIN oracle-relative local optimality, we CLASSIFY arbitrary greedy fixed points against absolute semantics (claim-2). Cross-ref §8.2, §11 | VERIFIED |
| Local Optimization of Quantum Circuits (Arora et al.) | arXiv:2502.19526 (2025-02-26) | Cut-and-meld local optimization | Same contrast as POPQC (claim-2); cross-ref §8.2, §11 | VERIFIED |
| Equivalence Checking via Path-Sum and Weighted Model Counting | TACAS 2026; arXiv:2604.24504; DOI 10.1007/978-3-032-22749-2_21 | Equivalence checking reduced to weighted model counting over path sums | Candidate **independent semantic validator** for witness certificates (claims 2–3 infrastructure) | VERIFIED |
| Reducing Quantum Circuit Synthesis to #SAT | CP 2025; arXiv:2508.00416 | Exact synthesis via model counting | Methodologically adjacent to the certificate/validator layer | VERIFIED |
| Quantum Circuit Unoptimization (Mori et al.) | PRR 7, 023139 (2025); arXiv:2311.03805; code `qcunopt`; 2026 follow-up "…as a Benchmark Task for Quantum Compilers" | Inverse-map benchmark generation; NP∩BQP remark | Benchmark-generation primitive (feeds D1/D11); both records snippet-only | SNIPPET-ONLY |
| Scalable QAS via Landscape Analysis | arXiv:2505.05380 | Landscape analysis of variational-parameter search | "Landscape" **vocabulary collision** (variational-parameter landscapes, not rewrite landscapes); cite to fence the term (claim-3) | VERIFIED |
| Discovering SOTA quantum circuits with LLMs | arXiv:2610.22367 (2026-10-15) | LLM-propose / verify-and-evaluate loop | Correctness-only evaluation; no certification, no landscape; claims 1–3 unaffected | VERIFIED |
| To et al., Order of Optimization Passes | QCE 2026; arXiv:2609.29406 | Pass-ordering study | Pass ORDER ≠ input REPRESENTATION; claim-1 space still unoccupied (already in §11) | VERIFIED |
| QuCLEAR | HPCA 2025; arXiv:2408.13316 | Clifford restructuring | Clifford-preprocessing context only | SNIPPET-ONLY |

Baseline/toolchain notes (protocol freshness): Qiskit 2.5.0 ships the
multithreaded two-qubit peephole pass; mqt-core 4.0.0 removed its ZX library;
Quartz remains dormant since v0.3.2 (December 2024); the Fischbach ZX rewrite
search is now integrated in PyZX/Qiskit. QED-C volumetric benchmarks and
Nation et al., Nature Computational Science 2025 software benchmarking
(PMC12116379) are **SNIPPET-ONLY**; MQT Bench remains the standard suite and
no successor to SupermarQ was found.

### 12.3 Nearest-neighbor map — certified object vs our object

| Nearest neighbor | Object it certifies | What we certify instead |
|---|---|---|
| AlchemQ (arXiv:2609.19160) | Equivalence of results | Per-instance local optimality of a greedy peephole fixed point |
| POPQC / arXiv:2502.19526 | Oracle-relative local optimality, attained by construction | Classification of arbitrary greedy fixed points against absolute semantics |
| TZAP (IACR ePrint 2026/2115) | Minimality within a precomputed MURM | Per-input certificates that a fixed point is (or is not) a local optimum |
| Fischbach et al. (arXiv:2503.10983) | Exhaustive search over ZX rewrites, without certificates | Per-step replayable certificates attached to the classification |
| Quasar (PLDI 2026) | Step-limited optimum within the e-graph closure | Behavior of a bounded faithful optimizer, not closure-relative optima |

### 12.4 Innovation-directions register

Ranked by novelty × feasibility × impact. D2, D3 and D6 are (partially)
derivable from the frozen data; the remainder require new compute.

1. **D1 — Complexity of recognizing local optima**: ΣₖP/PSPACE-flavored
   decision problem; anchors van de Wetering–Amy (arXiv:2310.05958) and
   Mori's NP∩BQP remark.
2. **D2 — Cross-representation certificate transfer**: extends claims 1+2
   into one artifact. *(frozen data, partial)*
3. **D3 — Statistical laws of the certified landscape**: escape-probability
   scaling; threshold-law test of the >80-gate signal. *(frozen data,
   partial)*
4. **D4 — Certificate protocol as infrastructure**: machine-checkable witness
   format; TACAS 2026 WMC as validator; answers AlchemQ's agenda for
   optimality.
5. **D5 — Souper/STOKE superoptimization demarcation**.
6. **D6 — Cheap predictive features for depth ≥ 2 escapes** ("certainty
   budget"). *(frozen data, partial)*
7. **D7 — Noise-aware landscape re-scoring** (foil: arXiv:2507.01195).
8. **D8 — QEC/FT extension discussion**.
9. **D9 — Confluence theory** (Newman's lemma; capped by confluence
   undecidability, arXiv:2608.18859).
10. **D10 — Phase-transition demarcation paragraph** (arXiv:2608.00189; IEEE
    bifurcation item).
11. **D11 — Local-escape benchmark release** (complements `qcunopt` + MQT
    Bench).
12. **D12 — Oracle-sensitivity study**: rule-oracle vs resynthesis-oracle vs
    #SAT-fragment verdicts; engages Acar-group vocabulary.

### 12.5 Provenance and validity statement

31 distinct queries and 17 primary fetches, executed 2026-10-25; the arXiv
export API returned 503 for batch calls, so records were fetched individually
from `abs` pages. **§11's 2026-10-11 statement — no direct prior art for the
three claim classes — REMAINS VALID after this scan**, now with the refined
nearest-neighbor map of §12.3.

This scan is a targeted post-v15 refresh, not a final systematic review or
novelty conclusion.
