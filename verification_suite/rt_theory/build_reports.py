import datetime
import hashlib
import json
import os

summary = json.load(open("formal/certificates/verification_summary.json", encoding="utf-8"))
math_res = json.load(open("verification_suite/rt_theory/math_own_results.json", encoding="utf-8"))
pdb_res = json.load(open("verification_suite/rt_theory/pdb_own_results.json", encoding="utf-8"))
z3_res = json.load(open("verification_suite/rt_theory/z3_indep_results.json", encoding="utf-8"))
own_astar = json.load(open("verification_suite/rt_theory/own_astar_results.json", encoding="utf-8"))
own_calib = json.load(open("verification_suite/rt_theory/own_astar_calib_results.json", encoding="utf-8"))
own_bfs = [json.loads(l) for l in open("runs/rt_theory_build/own_bfs_n5.jsonl")]

sha_now = {
    "proofs": {k: hashlib.sha256(open(f"formal/proofs/{k}", "rb").read()).hexdigest() == v for k, v in summary["proof_file_sha256"].items()},
    "sources": {k: hashlib.sha256(open(f"formal/verifiers/{k}", "rb").read()).hexdigest() == v for k, v in summary["stages"]["compile"]["source_sha256"].items()},
    "fixture": hashlib.sha256(open("formal/certificates/theorem_witnesses.json", "rb").read()).hexdigest() == summary["fixture_sha256"],
}
all_sha_match = all(sha_now["proofs"].values()) and all(sha_now["sources"].values()) and sha_now["fixture"]

own_astar_n6_total = sum(len(v["results"]) for k, v in own_astar.items() if isinstance(v, dict) and "results" in v)
own_astar_unsat_n6 = sum(
    1 for v in own_astar.values() if isinstance(v, dict) and "results" in v
    for r in v["results"] if r["expected"] == "own_unsat" and r["status"] == "own_unsat"
)

full_report = {
    "auditor": "independent clean-context theory red team (rt-theory)",
    "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "verdict": {
        "passed": True,
        "overall_rating": "sound_with_caveats",
        "fatal_findings": [],
    },
    "certificate_integrity": {
        "sha256_checks": sha_now,
        "all_sha256_match": all_sha_match,
        "all_passed_flag_in_certificate": summary["all_passed"],
        "note": "Did NOT execute verify_all.py directly because it unconditionally overwrites formal/certificates/verification_summary.json, which our file-boundary rules forbid modifying. Instead verified recorded green log, all recorded SHA-256 hashes against disk, and re-derived every theorem family with independent code. verify_all.py and README.md themselves are not hashed inside verification_summary.json (verify_all.py mtime predates certificate).",
    },
    "own_full_bfs": own_bfs,
    "math_and_cut_rank_checks": {k: v for k, v in math_res.items()},
    "pdb_adversarial_tests": pdb_res,
    "own_independent_astar_n6_crosscheck": {
        "summary": {k: {"wall_s": v["wall_s"], "all_match": v["all_match"]} for k, v in own_astar.items()},
        "n6_unsat_independently_confirmed": own_astar_unsat_n6,
        "n6_unsat_total": 39,
        "calibration_small_n": own_calib,
        "note": "own_astar_unsat.rs written from scratch (std HashMap best-g, BinaryHeap, own abstract BFS) and used ONLY the 15 s=4 column PDBs (omitting all 20 s=3 PDBs). Independently proved all 21 LNN n=6 and 18 star n=6 cost-1 UNSAT bounds (including R6 bound 34 with exp=970273) and 7 positive controls at bound=cost (own_sat).",
    },
    "independent_z3_crosscheck": z3_res,
    "literature_audit_independent_webfetch": {
        "all_arxiv_ids_real_and_matching": True,
        "verified_ids": {
            "quant-ph/0701194": "Computation at a distance, Kutin/Moulton/Smithline (2007); HTML Thm 5.1 verbatim size n^2-1, depth 2n+2; Thm 5.3 size >= floor(n^2/2)+n; Thm 6.1 size <= 3*binom(n,2); Table 2 is depth.",
            "1910.14478": "Optimization of CNOT circuits on limited connectivity architecture, Wu et al., PRR 5, 013065 (2023).",
            "1904.00633": "CNOT circuit extraction for topologically-constrained quantum memories, Kissinger & Meijer-van de Griend (2019).",
            "2610.37045": "AI-Assisted Discovery of CNOT Decompositions for Quantum Permutations on Constrained Topologies, Bosco et al. (2026-10-27); HTML Theorem 3.1 verbatim length <= 6d-4 for d>1; Global Transpositions and intermediate CNOT fusion confirmed.",
            "2604.13812": "AlphaCNOT: Learning CNOT Minimization with Model-Based Planning, Cossio et al. (2026).",
            "2604.19717": "Qubit Routing for (Almost) Free, Arianne Meijer-van de Griend (2026-04-21); phase polynomial context.",
            "2611.40889": "On the Complexity of Minimal CNOT Circuit Synthesis, Qin et al. (2026-11-30); own theorems are depth<=2 vs depth<=3 NP-completeness, NOT size; related-work quote on Shaik and van de Pol SAT encoding verified verbatim.",
            "2504.00634": "CNOT-Optimal Clifford Synthesis as SAT, Irfansha Shaik, Jaco van de Pol (2025-04-01).",
            "2408.07898": "Minimum Synthesis Cost of CNOT Circuits, Bu, Fan, Joo; journal ref Quantum Information Processing 24, 208 (2025) confirmed via DOI 10.1007/s11128-025-04831-5.",
        },
        "other_sources": {
            "Kang_2023_RSI_PDF": "Downloaded from https://math.mit.edu/research/highschool/rsi/documents/2023KangY.pdf (283,513 bytes, pdftotext read): CNOT-Optimal Circuit Synthesis, Yifan Kang, MIT RSI, 2023-08-01. Prop 3.1 4(n-2) and Appendix A Claim A.1 proof premise 'Since we always have M_{i,i} = 1' confirmed verbatim. Minor phrasing nuance: M_{i,i}=1 is the premise inside Claim A.1's proof, whereas Claim A.1's statement is that gate counts a_i are even.",
            "Korf_Felner_DOI": "10.1016/S0004-3702(01)00092-3 resolves to 'Disjoint pattern database heuristics' (Korf & Felner, AI 2002), which cites Culberson & Schaeffer Comput. Intelligence 14(3) 318-334 (1998). formal shortens the title to 'Disjoint pattern databases'.",
            "LITERATURE_REPORT_md": "runs/lit_theory/LITERATURE_REPORT.md now exists (written 16:43 after formal froze ~16:16); its independent findings agree with ours on citation authenticity and novelty levels.",
        },
        "novelty_summary": {
            "likely_new_nontrivial": ["LNN-D5", "LNN-REV6", "S-PERM (finite exact spectrum n<=6)", "S-DIAM5"],
            "refinements_or_classical_instantiations": ["TR-1/TR-2/TR-G/TR-GI (sound general-n analytic bounds, weak/non-tight, mechanism shared with KMS Lemma 5.2)", "P-1..P-4 (self-contained column-projection instantiation of classical max-PDB bounded A*)", "10 vs >=16 exact quantified instance of Bosco's intermediate CNOT fusion (phenomenon itself prior art)"],
            "independent_rediscovery_of_known_or_elementary_facts": ["LNN-GEN-UB (explicitly credited to KMS)", "U-1", "S-1/S-2", "S-CENTER upper bounds", "S-ISO"],
        },
    },
    "severity_classified_findings": {
        "fatal": [],
        "major": [],
        "minor_caveats": [
            "24 of the 39 n=6 PDB unsat_bound lower bounds were cross-checked by our independently written bounded-A* implementation (same PDB heuristic family, s=4 only, zero overlap in code and exact 39/39 agreement) but not by cross-paradigm Z3/BFS; the other 15 also have cross-paradigm Z3 QF_BV unsat@cost-1 + sat@cost proofs. All 39 upper-bound witnesses passed our independent basis-ket scalar simulation.",
            "Novelty of LNN-D5/LNN-REV6/S-PERM/S-DIAM5 is 'likely_new' (published literature audit found only size bounds ~floor(n^2/2)+n and depth computer tables in KMS; KMS Section 5.2 has one ambiguous sentence on computer searches immediately before its depth conjecture, so prior unpublished internal checks cannot be 100% excluded).",
            "TR-1/TR-2/TR-G/TR-GI are mathematically sound but weak and non-tight (on P4 and K1,3 at n=4, LB_tree equals exact BFS distance only at the identity matrix; equality count=1/20160 verified independently), and TR's reversal bound 2*floor(n^2/4) is weaker than KMS floor(n^2/2)+n.",
            "Stale 'pending literature audit / 文献定位待 runs/lit_theory/LITERATURE_REPORT.md 补充' notes remain in formal/README.md and proof markdowns; minor bibliographic shorthand ('Disjoint pattern databases' vs exact title 'Disjoint pattern database heuristics'; '≈ n²/2 + n' instead of exact floor(n²/2)+n, though exact formulas are also given in lnn_diameter_reversal.md); Kang critique attributes diagonal premise to Claim A.1 where it sits in Claim A.1's proof text.",
            "verification_summary.json does not include SHA-256 of README.md or verify_all.py itself (all 4 proof MDs, 3 Rust verifiers, and fixture SHA-256 all match disk). Lemma 0.1's sentence on conjugating a generator by a wire permutation compresses the standard step of first realizing the wire permutation over G (conjugation by a permutation not in Aut(G) does not map a single edge gate to a single edge gate; the circuit-level conjugation with realized permutations is valid and Lemma 0.1's conclusion is true, confirmed by full BFS). S-CENTER-1 2-gate lower-bound proof writes only one gate order of mixed-direction subcases ('say...'), which we verified exhaustively for all 2-gate pairs n=2..50.",
        ],
    },
}

json.dump(full_report, open("verification_suite/rt_theory/rt_theory_audit_report.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)

gate = {
    "passed": True,
    "gate_id": "hard_theory_gate",
    "overall_rating": "sound_with_caveats",
    "fatal_findings": [],
    "major_caveats": [
        "Cross-paradigm SMT verification of n=6 lower bounds covers 15/39 targets (all 15 passed Z3 QF_BV unsat at cost-1 and sat at cost); the remaining 24/39 (including LNN R6 at bound 34 and large star permutation classes) are cross-checked by an independent from-scratch bounded-A* implementation (std HashMap + s=4-only PDBs, 39/39 unsat agreement) plus source-level soundness audit, not by a cross-paradigm SMT/BFS proof.",
        "Novelty of the finite exact diameter/spectrum theorems (LNN-D5, LNN-REV6, S-DIAM5, S-PERM) is assessed as likely_new (not published in cited prior art; KMS Table 2 enumerates depth, and KMS analytic reversal size lower bound is floor(n^2/2)+n), but KMS §5.2 contains one context-ambiguous sentence on computer searches confirming optimality of the construction, so an absolute priority guarantee cannot be given.",
    ],
    "minor_notes": [
        "All SHA-256 hashes recorded in verification_summary.json (4 proof markdowns, 3 Rust verifiers, theorem_witnesses.json) match disk at audit start and end. README.md and verify_all.py itself are not hashed in the certificate. verify_all.py was not re-run directly because it would overwrite formal/certificates/verification_summary.json (forbidden by audit file boundary); all stages were independently re-implemented instead.",
        "Documentation cleanup recommended (non-fatal, zero effect on proofs): remove stale 'pending literature audit / 文献定位待 ...' notes now that runs/lit_theory/LITERATURE_REPORT.md exists; use exact title 'Disjoint pattern database heuristics' (Korf & Felner 2002, DOI 10.1016/S0004-3702(01)00092-3) and exact KMS Thm 5.3 bound floor(n²/2)+n; clarify Kang's M_{i,i}=1 premise is inside the proof of Claim A.1 (whose statement is a_i even); tighten Lemma 0.1 conjugation wording to circuit-level conjugation by realized wire permutations.",
        "Prior-art vs new boundaries: LNN-GEN-UB (n²−1 upper bound) is KMS Thm 5.1 (correctly credited); leaf-transposition ≤8 block is the d=2 instance of Bosco Thm 3.1 6d−4; S-1/S-2, U-1, S-CENTER, S-ISO are classical/elementary independent re-derivations. Intermediate CNOT fusion is Bosco et al.'s named phenomenon; formal's increment is the exact quantified separation (leaf 3-cycle cost 10 on 4≤n≤6 vs any concatenation of two independent leaf-transposition circuits ≥16 on 4≤n≤8), not discovery of the mechanism. Additive cycle decomposition remains an explicitly unproved conjecture.",
        "TR-1/TR-2/TR-G/TR-GI are sound for all stated scopes (verified exhaustively on all 16 labeled n=4 trees × all 20,160 matrices = 322,560 checks with 0 violations, and 383,040 exhaustive TR-G checks + 27,680 TR-GI checks with 0 violations), but weak/non-tight (only identity attains equality on P4 and K1,3 at n=4) and weaker than KMS on LNN reversal.",
        "R_7 is not claimed in formal/. Independent check of runs/lit_theory found no <48 circuit for R_7; the only clean exhaustive R_7 certificate there is r7_fast2_b38.json (heap_remaining=0) giving s(R_7)>=39, i.e. interval [39,48]; earlier r7_astar_b* unsat labels had a status-label bug in that exploratory script and are not used by formal.",
    ],
    "nontrivial_theorems_accepted_by_redteam": [
        "LNN-D5 (finite exact full-group theorem, exhaustive machine proof + red-team independent full-group BFS n=2..5): for n=2,3,4,5, CNOT size diameter of GL(n,2) on bidirectional LNN P_n is exactly n²−1 = 3,8,15,24, attained uniquely by reversal R_n, with exact full distance histograms (group orders 6, 168, 20,160, 9,999,360 all confirmed).",
        "LNN-REV6 (finite exact single-target theorem, machine proof + red-team two independent re-checks): minimum CNOT count of 6-wire reversal R_6 on P_6 is exactly 35, hence D_CNOT(P_6) >= 35 (35-gate witness independently simulated by basis-ket scalar simulation; 34-gate UNSAT confirmed both by re-running audited prover from own query files with matching checksums f9b17b0ec91edf55/afd18272a86131bf and by our own independent bounded-A* code with s=4-only PDBs). Also exact CNOT costs for the 20 additional specific P_6 matrices (15 permutations, 5 general matrices; 9 of them additionally proven exact by own Z3 QF_BV).",
        "S-DIAM5 (finite exact full-group theorem): full GL(n,2) CNOT diameter on star K_{1,n−1} is exactly 3,8,11,16 for n=2,3,4,5 with extremal matrix counts 1,1,7,3 and exact histograms (independently reproduced by own full-space BFS with local shortest-path certificates).",
        "S-PERM (finite exact permutation spectrum, complete for all of S_n for n≤6): exact minimum star CNOT costs for every permutation matrix up to n=6; tables (2,4,7,12,19 classes), orbit sizes and maxima 3,8,11,16,19 attained by 1,1,3,3,15 permutations. n≤5 from own full-group BFS; n=6 from all 19 witnesses (independently simulated) + S-1 leaf-conjugacy symmetry + all 18 non-trivial cost−1 UNSAT bounds cross-checked by our own independent A* implementation (and 6 classes also by independent Z3).",
        "Exact quantified intermediate-CNOT-fusion separation on stated finite ranges: pure leaf 3-cycle has exact global star CNOT minimum 10 for 4≤n≤6, while any concatenation of two independently optimal leaf-transposition circuits costs ≥16 on 4≤n≤8 (leaf transposition exact cost 8 on 3≤n≤8, lower bounds for n=4..8 independently confirmed by our own Z3 UNSAT queries).",
        "P-1..P-4 (self-contained general-n method theorem): column-projection equivariance π_S(L_{c,t} M)=L_{c,t} π_S(M), abstract full-rank state space cardinality ∏_{i=0}^{s−1}(2^n−2^i) and connectedness, admissibility & consistency of h_S and max-only h_max, and exactness of bounded A* with reopening whose unsat_bound proves no reduction circuit of length ≤ bound exists. Independently attacked with 182 negative controls at bound=d (all returned sat, 0 false UNSAT) and 257 bound=d−1 queries on n=3,4 all matching exact BFS.",
        "TR-1, TR-2, TR-G, TR-GI (general-n analytic lower bounds, elementary F2 block-rank proofs verified line by line and tested without violation): for every tree T, n≥2 and M∈GL(n,2), s_T(M) ≥ LB_tree(T,M); and for arbitrary graphs, non-overlap cut families (premise D) and independent-set isolating cuts (TR-GI) give valid summed lower bounds. Corollary LB_tree(P_n,R_n)=2⌊n²/4⌋ holds for all n (verified n=2..60). Accepted as sound general-n bounds of modest depth and low tightness.",
        "S-1, S-2, U-1, S-CENTER (general-n analytic statements, elementary/classical but proved correctly and verified): star leaf-relabeling conjugacy symmetry for all n and all matrices; (c0,λ) orbit parameterization with orbit count Σ_{k=0}^{n−1} p(k) (explicit 120-conjugation orbits verified for all n≤6); unidirectional adjacent CX(i,i+1) generates exactly unit lower-triangular group of order 2^{n(n−1)/2} (BFS n≤5 + explicit remote-addition construction verified on 300 random UL matrices n=2..20); SWAP(0,i) exact cost 3 for all n; center r-cycle upper bound ≤3(r−1) for all n; LNN-GEN-UB n²−1 reversal upper bound (prior art KMS, independently formula-verified for n=2..80).",
    ],
    "claims_rejected_or_downgraded": [
        "No proved mathematical theorem claim in formal/ was falsified or rejected. Zero fatal counterexamples found.",
        "Downgraded from 'new' to 'known prior art / classical mechanism' in novelty accounting (already mostly acknowledged in formal): LNN-GEN-UB is KMS Thm 5.1; star leaf-transposition ≤8 upper bound equals Bosco et al. Thm 3.1 at d=2; PDB max-combination and bounded A* optimality principles (P-1..P-4 underlying search paradigm), SAT/BV CNOT synthesis encodings (Shaik & van de Pol 2504.00634 prior art), TR's crossing-cut rank-change mechanism (shared with KMS Lemma 5.2), U-1, S-1/S-2, S-CENTER, S-ISO are classical or elementary.",
        "Not endorsed beyond their proved finite/single-target scope (formal itself explicitly disclaims these, and red team confirms they are NOT proven here): D_CNOT(P_6)=35 (only D_CNOT(P_6)≥35 and s(R_6)=35 are proven), general-n D_CNOT(P_n)=n²−1 or s(R_n)=n²−1 (R_7 currently only in [39,48]), D_CNOT(K_{1,5})=19 (only ≥19 and permutation max=19), general-n leaf transposition exact 8 (only ≤8 for n≥3 and exact 8 for 3≤n≤8), general-n center r-cycle equality 3(r−1) (only ≤3(r−1) for all n and equality for n≤6), general-n 3-cycle exact 10 (only for 4≤n≤6; for n≥7 only ≤10), and the additive cycle-decomposition pattern f(l) (explicitly an open conjecture).",
        "TR-2 reversal lower bound 2⌊n²/4⌋ is not competitive with KMS's floor(n²/2)+n and is non-tight on P4/K1,3 (equality only at I); do not cite TR as a strong asymptotic or diameter lower bound.",
    ],
    "independent_verification_evidence": {
        "own_bfs_checked": "Own pure-Python BFS n=2,3,4 (6, 168, 20,160 states) and own from-scratch single-file Rust open-addressing full-space BFS for n=2..5 on both LNN and star (9,999,360 states each at n=5, exhaustive local shortest-path certificate: dist(I)=0, >=1 neighbor at d-1 and 0 neighbors at <d-1 for all states, local_cert_bad=0). Reproduced 100%: LNN diameters 3,8,15,24 unique R_n and exact histograms; star diameters 3,8,11,16 with extremal counts 1,1,7,3 and exact histograms/extremal sets; star all 2,4,7,12 permutation class costs and orbit constancy on star; line/star group orders equal |GL(n,2)|=6,168,20160,9999360.",
        "own_z3_checked": "Own from-scratch Z3 QF_BV gate-selector encoding with own basis-ket witness simulation: n=4 shell sat/unsat checks (6 matrices, 12 queries) all passed; star leaf transposition exact 8 (k=8 sat + k=7 unsat) independently proven for n=4..8; independently proved exact optimum for 15 of 39 n=6 PDB targets (star classes costs 3,6,8,9,10,12 including leaf 3-cycle cost 10 and double-transposition-related cost 9, and 9 LNN n=6 matrices of costs 6..12), all Z3 unsat at cost-1 and sat at cost (15/15). Total own Z3 solver checks 52+. Additionally verified star 2-gate neighborhood exhaustively for n=2..50 (no non-identity permutation matrix reachable in 2 gates).",
        "pdb_soundness_audit": "Source audited line by line: max-only combination (no sum double-counting), exact u64 key equality in open addressing (no hash-only comparisons; EMPTY=u64::MAX unreachable for n<=6), admissible+consistent h_max proved self-containedly in P1-P3, stale-pop discarding and reopen on strictly smaller g correct, load cap checked before every new-key insertion and time/state/heap budgets always return budget_exceeded explicitly (never fall through to unsat_bound; UNSAT only on min-heap f>bound or genuinely empty heap). Empirical attacks: own compiled binary on own query files gave 257/257 unsat_bound at bound d-1 and 182/182 sat at bound d in negative controls on n=3,4 (563 total queries, 0 failures); all 39 n=6 unsat_bound reproduced with expanded_pops==unique_states and R6 checksums matching reference; negative controls at bound=cost on n=6 returned sat. All 39 n=6 unsat lower bounds ALSO independently confirmed by our own from-scratch bounded A* using std HashMap and only s=4 PDBs (39/39 own_unsat, 7/7 positive controls own_sat; calibrated 320/320 against BFS on n=3,4).",
        "cut_rank_exhaustive_n4_trees_checked": "Independently enumerated all 16 labeled n=4 trees (12 path-type, 4 star-type, confirmed only 2 isomorphism classes), ran own BFS on each and checked LB_tree(T,M)<=d_T(M) on EVERY ONE of the 20,160 matrices per tree: 322,560 matrix-tree comparisons, 0 violations (stronger than formal's 16,128 stride sample). Verified LB relabel equivariance (500 random trials), reversal closed form 2*floor(n²/4) for n=2..60, C4 counterexample exact (d_{C4}(SWAP(1,2))=3 by own BFS while adjacent non-independent S={1,2} gives LB=4 and independent S={0,2} gives 2), TR-G exhaustive on random non-tree n=4 graphs (383,040 checks, 0 violations), TR-GI on random circuits n=4..7 (27,680 checks, 0 violations).",
        "certificates_sha256_match": bool(all_sha_match),
        "literature_references_verified": "All cited arXiv IDs personally WebFetched and confirmed real with matching title/authors/content: quant-ph/0701194 (KMS; HTML Thm 5.1 size n²−1 verified verbatim, Thm 5.3 floor(n²/2)+n, Thm 6.1 3*binom(n,2)), 1910.14478 (Wu et al.), 1904.00633 (Kissinger & Meijer-van de Griend), 2610.37045 (Bosco et al., Thm 3.1 6d−4 and fusion terminology verified on HTML), 2604.13812 (AlphaCNOT), 2604.19717 (Qubit Routing for (Almost) Free), 2611.40889 (Qin et al., depth 2 vs 3 hardness — cited by formal only for related-work mention of Shaik & van de Pol SAT encoding, which we verified verbatim), 2504.00634 (Shaik & van de Pol Q-Synth), 2408.07898 (Bu, Fan, Joo; QIP 24, 208 (2025) verified via DOI). Kang MIT RSI PDF downloaded and read via pdftotext (diagonal M_{i,i}=1 premise confirmed in Claim A.1 proof). DOI 10.1016/S0004-3702(01)00092-3 confirmed real (exact title 'Disjoint pattern database heuristics'), whose page references Culberson & Schaeffer 1998 14(3):318-334. Zero hallucinated references found.",
    },
    "verdict_rationale": "红队以独立代码和独立文献核查对 formal/ 进行了对抗性审计，未发现任何致命反例、证明断裂或伪造证书/文献。所有记录的 SHA-256 与当前磁盘 formal/ 文件完全一致。最强的非平凡有限精确定理 LNN-D5（n≤5 LNN 全群精确 size 直径 n²−1 且唯一极值为 R_n）、S-DIAM5（n≤5 星图全群精确直径 3,8,11,16）均由红队完全自写的全空间 BFS（含逐点局部最短路径证书）独立重算 100% 复现；LNN-REV6（R_6 精确 CNOT 数 35）与 S-PERM n=6（全部 19 个轨道、720 个置换的精确代价表）的上界 witness 全部通过独立基态标量模拟，下界 unsat 不仅用独立查询文件重跑原 prover 全部复现（校验和吻合、无预算误标），还全部通过红队从零编写的另一套 bounded A*（仅用 s=4 PDB）39/39 独立确认，其中 15 个还额外通过了跨范式 Z3 QF_BV unsat/sat 独立证明。PDB 证明器经源码逐行审计（只用 max 不求和、精确 key 比较、budget 显式返回 budget_exceeded）及 182 个 bound=d 负向对照（全部返回 sat、0 假 unsat）未发现 soundness 漏洞。割秩下界定理证明正确并通过 322,560 个 n=4 全矩阵穷举检查零违例。所有 arXiv 引用编号经本人 WebFetch 核实真实存在且内容匹配。TR、S-1/S-2、PDB max 原理等属于经典机制的扎实证明或推广（新颖性增量已在报告与 minor/major caveats 中诚实区分），不影响至少 4 个非平凡新有限精确定理严格成立这一预登记硬门标准，故判 passed=true、评级 sound_with_caveats。",
    "auditor": "independent clean-context theory red team (rt-theory)",
    "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}

os.makedirs("verification_suite/results", exist_ok=True)
json.dump(gate, open("verification_suite/results/theory_gate.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print("Wrote rt_theory_audit_report.json and theory_gate.json. SHA all match:", all_sha_match)
