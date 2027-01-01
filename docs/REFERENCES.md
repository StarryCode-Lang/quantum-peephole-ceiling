# Core Verified References

This is the curated reference list for the project's current research direction (topology-aware quantum circuit optimization and beating strong baselines). Only entries whose arXiv identifiers and/or DOIs were verified against primary records (arXiv API/pages, Crossref/DataCite, or full-text reads recorded in project audits) are included. Numbers not verified here are deliberately omitted rather than guessed.

## 1. 交换与等价理论（Commutation and equivalence theory）

- **Iten, Moyard, Metger, Sutter, Woerner — "Exact and practical pattern matching for quantum circuit optimization"**, *ACM Transactions on Quantum Computing* 3(1), 2022. arXiv:`1909.05270`, DOI:`10.1145/3498325`.
  - Relation/boundary: Lemma 2.3 gives the DAG order-theoretic criterion (`G_j ∉ Succ(G_i, G)`) for adjacent interchangeability of occurrences under a symmetric commutation relation, and Lemma 2.4 proves equivalence up to global phase for strict commutation. The `PC-2` proof reuses Lemma 2.3 verbatim for projective commutation `I_phase` because its proof is pure partial-order reasoning; the global-phase soundness step is supplied by `PC-1`, not by Iten's Lemma 2.4.
- **Mazurkiewicz trace theory (classical)** — independence relation $I$ symmetric irreflexive; trace equivalence iff dependent-pair projections agree.
  - Relation/boundary: standard mathematical tool, not a project novelty. It yields the exact characterization of exchange-reachable words (`EX-1` necessity, `PC-2` linear-extension decidability); it says nothing about rewrites that change gate content.

## 2. 超优化与规则重写（Superoptimization and rule rewriting）

- **Albarghouthi — MURM / "Fast Quantum-Circuit Superoptimization"**, 2026. arXiv:`2612.08014` (project cross-reference: IACR ePrint `2026/2115`, software package `tzap`, GitHub `qqq-wisc/tzap`, verified package version `tzap==0.8.0`).
  - Relation/boundary: canonicalizes projective unitaries over cyclotomic rings (Lemma 3.2 `canon(U)=(|u|/u)U`, 8 global-phase factors in Appendix B) and replaces whole bounded subcircuits by minimal representatives. Minimizes total gate count `|C|` on an abstract connectivity-free model (no topology/routing objective), and `O1` (`PhaseFoldRand` + `PhaseFoldPauli` + `CancelGates`) is the non-MURM control for `O3` (adds `SuperOpt` to fixpoint). Because MURM replaces subcircuits rather than permuting gates, `PC-1`/`PC-2` neither bound nor compete with MURM's expressiveness; `tzap` is a mandatory real-package baseline, never a self-implemented stand-in.
- **Xu, Li, Padon, Lin, Pointing, Hirth, Ma, Palsberg, Aiken, Acar, Jia — "Quartz: Superoptimization of Quantum Circuits"**, *PACMPL* 6(PLDI), pp. 625–650, 2022. Extended version arXiv:`2204.09033`.
  - Relation/boundary: formal rule-library equivalence checking and e-graph superoptimization; our historical `quartz_v1` (1,474 rules) and `e44_core_v1` (149-rule subset) came from it. Prior rule-library results are library-relative, not global circuit optimality; beware mis-citing `2205.00125` (unrelated paper).
- **Qiang & Gu — QSymb ("Synthesis of Compact and Expressive Quantum-Circuit Optimizations")**, OOPSLA 2026. arXiv:`2609.01762`, DOI:`10.1145/3839450`.
  - Relation/boundary: synthesizes symbolic rules of the form `L; S = S; R` (conjugation/commutation through a symbolic subcircuit `S`), strictly generalizing pure adjacent permutation (`R = S`). Project read confirmed abstract and rule format only (independent completeness proof layer not audited); adjacent-swap results `PC-1`/`PC-2` cover only the `R = S` subset.
- **BQSKit (Berkeley Quantum Synthesis Toolkit)** — software package `bqskit`, GitHub `BQSKit/bqskit`, LBNL open-source compiler framework (QSearch, LEAP, QFAST, QGO synthesis passes).
  - Relation/boundary: strong numerical-instantiation synthesis baseline (QGO/LEAP class baselines in literature comparisons). Its optimality is oracle/synthesis-horizon-relative within partitioned blocks; comparison must pin software versions and identical routing/pipeline contracts.

## 3. 相位多项式与拓扑路由（Phase polynomials and topology-aware routing）

- **Wang & Cong — GTO / PCDC**, 2026. arXiv:`2612.06602`.
  - Relation/boundary: Theorem 1 (swap rule) uses **Pauli commutation don't-cares** and **exact block equality** `UV = VU` on Pauli-rotation blocks ("block commutation `UV=VU` denotes exact equality"). It is neither global-phase adjacent-gate exchange (`PC-1`) nor a proof about single-gate permutations; distinguish carefully from block-level synthesis.
- **Xu, Molavi, Tannu, Albarghouthi — "GUOQ: Optimizing Quantum Circuits, Fast and Slow"**, ASPLOS 2025. arXiv:`2411.04104`, DOI:`10.1145/3669940.3707240`.
  - Relation/boundary: unified rewrite + resynthesis optimization; §7 explicitly states it does **not** invoke mapping and routing and allows changing input connectivity, evaluating unmapped 2q reduction and calibration-weighted fidelity. Theorem 4.2 was read at statement level only (appendix proof not audited). Its results do not establish topology-constrained (post-routing) gains.
- **Weiden et al. — TopAS**, 2022. arXiv:`2206.13645`.
  - Relation/boundary: topology-aware subtopology partitioning + QSearch/LEAP synthesis (`{U3, CNOT}` basis, `k = 4`) over SABRE-mapped circuits. Relative to post-routing QGo, reported CNOT reduction was 11.5% on 2D mesh but only 0.8% on Falcon and negative on `hubbard_18`, with SABRE disrupting synthesized subtopologies — a direct caution against naive "pre-routing subgraph-only rewriting" claims.
- **Xu et al. — quspect**, 2026. arXiv:`2611.22315`.
  - Relation/boundary: post-routing CNOT-phase parity A* proves minimum CX for a fixed phase polynomial and coupling graph within budget; pre-routing restricted rewriting alone worsened 168 cases unless best-of-two retention is used. Its §III.8 flags trace-overlap second-order insensitivity causing false non-equivalence reports — relevant to oracle verification design.
- **Albarghouthi — "Linear-Time T-Gate Optimization via Random Abstraction" (phase folding)**, 2026. arXiv:`2605.13929`.
  - Relation/boundary: linear-time phase-folding abstraction targeting T-count on `{CX, H, X, Rz(θ)}`; §2.4 states non-mergeability conditions and linear hash algorithm. It is a T-count reduction pass, not a topology-aware NISQ post-routing 2-qubit optimizer.
- **Amy, Azimzadeh, Mosca — "On the controlled-NOT complexity of controlled-NOT–phase circuits"**, *Quantum Science and Technology* 4(1), 2018, DOI `10.1088/2058-9565/aad8ca`, arXiv:`1712.01859` (submitted 2017-12-05; v2 2018-08-13). Companion normal-form presentation: Amy, Chen, Ross — "A Finite Presentation of CNOT-Dihedral Operators", *EPTCS* 266, 84–97, 2018, DOI `10.4204/EPTCS.266.5`, arXiv:`1701.00140`. *(2027-01-01 原始来源核验更正：此前误写为 `1709.05547`、QIC 18(3–4) 217–238 与“controlled-NOT–quantum circuits”，其中 `1709.05547` 实为一篇经验模态分解信号处理论文，系错误引用。)*
  - Relation/boundary: phase-polynomial normal form `(A, f)` for CNOT-dihedral circuits underpins the unitary invariance of support size `s(c)` (`R(c) ≥ s(c)` in H-free `{x, rz, cx}` segments, recorded in [theory/THEOREM_REGISTRY.md](theory/THEOREM_REGISTRY.md) §2.2); it does not provide a unitary-invariant support bound across Hadamard boundaries. Exact phase-polynomial equivalence checking used by the project is implemented in `verification_suite/independent_equiv.py`.
- **Li, Ding, Xie — "Tackling the Qubit Mapping Problem for NISQ-Era Quantum Devices" (SABRE)**, ASPLOS 2019. arXiv:`1809.02573`.
  - Relation/boundary: standard bidirectional SWAP-insertion heuristic routing baseline used by Qiskit; absorbs final layout permutations into routing metadata. Routing baselines must specify identical initial/final layout conventions and seeds (e.g., averaged over fixed routing seeds).

## 4. 等价验证与布局契约（Equivalence checking and layout contracts）

- **Peham, Burgholzer, Wille — "Equivalence Checking of Quantum Circuits with the ZX-Calculus" (QCEC / ZX permutations)**, *IEEE JETCAS* 12(3), pp. 662–675, 2022. arXiv:`2208.12820`, DOI:`10.1109/JETCAS.2022.3202204`. *(2027-01-01 更正：原 DOI `10.1109/JETCAS.2022.3216025` 在 doi.org 解析返回 HTTP 404，系不存在的编号；原卷期 12(4) 亦误，经 arXiv 元数据与 IEEE Xplore 文档号 9868772 核实更正。)*
  - Relation/boundary: §III formalizes exact equality up to global phase `U = e^{iθ}U'` (`|Tr| ≈ d`) and input/output layout permutations, auxiliary qubits, and emphasizes explicitly tracking which gate acts on which qubit. Confirms that naive positional matrix comparison without port-permutation composition is unsound (supports `WC-1`/`WC-3`).
- **Shaik & van de Pol — "Optimal Layout-Aware CNOT Circuit Synthesis with Qubit Permutation"**, 2024. arXiv:`2408.04349`.
  - Relation/boundary: defines Strong (`S`) vs Weak (`W`, output order free but final physical position tracked) equivalence for CNOT synthesis via parity matrices; self-reported up to 56% CNOT savings under weak equivalence (abstract-level figure, not independently reproduced here). Prior art showing that absorbing output permutations into layout is an established idea — `WC-2` only formalizes cross-tool pushdown boundary contracts.
- **Laabs — "AlchemQ: Proof-Carrying Quantum Circuit Optimization with Per-Result Equivalence Certificates"**, 2026. arXiv:`2609.19160`.
  - Relation/boundary: untrusted search + machine-checkable equivalence certificates for output circuits. Certifies equivalence of results, not local optimality of a fixed point — a boundary distinction when discussing certificates.

## 5. 基准与工具（Benchmarks and tools）

- **Qiskit** — software framework (Qiskit Contributors, Zenodo concept DOI:`10.5281/zenodo.2562110`); **Javadi-Abhari et al. — "Quantum computing with Qiskit"**, arXiv:`2405.08810`.
  - Relation/boundary: provides DAG-based transpilation (`CommutationChecker`, native NAM/SABRE pipeline at `optimization_level=3`, `Operator` / `Operator.equiv` for independent matrix checks). Production passes operate on DAGs, not flat primitive listings.
- **Sivarajah et al.** — "t|ket⟩: A retargetable compiler for NISQ devices", *Quantum Science and Technology* 6(1):014003, 2020. arXiv:`2003.10611`, DOI:`10.1088/2058-9565/ab8e92`.
  - Relation/boundary: compiler transform passes with Hoare-triple pre/postconditions; `FullPeepholeOptimise` is a strong 2q baseline. Documented software facts (`tk_to_qiskit` default `replace_implicit_swaps=False`, issues #411/#421/#534, `TketPass` official docstring for insertion into Qiskit `PassManager`) ground `WC-1`–`WC-3`; implicit permutations are handled by pytket backends on measurement or dropped on export.
- **Kissinger & van de Wetering — "PyZX: Large scale automated diagrammatic reasoning"**, *EPTCS* 318, pp. 229–241, 2020. arXiv:`1904.04735`.
  - Relation/boundary: ZX-calculus rewriting baseline; strong external optimizer on structured circuits (Clifford+T/ZX simplification), distinct from rule-library peephole exchange closures. Note QCEC's pyzx wrapper limitations vs QCEC C++ on layout permutations (Peham et al. §VII).
- **Nation et al. — "Benchmarking the performance of quantum computing software" (Benchpress)**, *Nature Computational Science*, 2025. arXiv:`2409.08844`, DOI:`10.1038/s43588-025-00792-y`.
  - Relation/boundary: benchmarks predefined native pipelines of each SDK (tket default level 2) and uses structural/topological verification rather than unitary equivalence checks. Therefore Benchpress numbers do not certify unitary equivalence and do not evaluate mixed-SDK pass plugins such as `TketPass`.
- **Li et al. — QASMBench**, *ACM Transactions on Quantum Computing* 4(1), 2023 (preprint 2020). arXiv:`2005.13018`.
  - Relation/boundary: low-layer QASM benchmark suite. **Citation correction:** QASMBench is `arXiv:2005.13018` (verified via arXiv API in project audit); `arXiv:2108.10472` in the old unified catalog was a misattributed entry and must not be cited for QASMBench.
- **Quetschlich, Burgholzer, Wille — "MQT Bench: Benchmarking software and design automation tools for quantum computing"**, *Quantum* 7:1062, 2023. arXiv:`2204.13719`.
  - Relation/boundary: standard multi-family benchmark suite (Quantum computing algorithms / oracle families). Useful for topology-aware evaluation panels, with fixed basis translation and topology so baselines compete on equal footing.

## 6. 拓扑受限纯 CNOT 综合、直径与下界（Topology-constrained CNOT synthesis — 已逐条 WebFetch/PDF 核实）

- **Kutin, Moulton, Smithline (KMS) — "Computation at a Distance"**, *Chicago Journal of Theoretical Computer Science* 2007, Art. 1. arXiv:`quant-ph/0701194`.
  - Relation/boundary: Theorem 5.1 gives linear-nearest-neighbor (LNN) reversal **depth `2n + 2`** and **CNOT size `n² − 1`** (`n+1` alternating blocks). Theorem 5.3 gives reversal size lower bound `⌊n²/2⌋ + n` and Lemma 5.2 uses off-diagonal cut-block rank changes per crossing CNOT. Table 2 tabulates maximum **depth** (`3, 8, 10, 13, 14` for `n ≤ 6`), **not size**. `LNN-GEN-UB` is credited to KMS Thm 5.1; `LNN-D5` (`n ≤ 5` exact size diameters `3, 8, 15, 24`) and `LNN-REV6` (`s(R_6) = 35`) are distinct from KMS's depth table.
- **Bosco et al. — "AI-Assisted Discovery of CNOT Decompositions for Quantum Permutations on Constrained Topologies"**, 2026. arXiv:`2610.37045`.
  - Relation/boundary: Theorem 3.1 gives topology-legal transposition **upper bound `6d − 4`** at graph distance `d` (`8` at `d = 2`); explicitly states `6d − 4` is not necessarily optimal and names "intermediate CNOT fusion". Our star leaf-transposition `≤ 8` upper bound and fusion phenomenon are prior art; our increment is exact lower-bound certificates (`= 8` for `3 ≤ n ≤ 8` inside `verify_all.py`, Z3-extended to `n ≤ 24` in `docs/theory/supplementary/`) and the quantified `10` vs `≥ 16` separation for `4 ≤ n ≤ 6`.
- **Qin, Tang, Shan, Sun — "On the Complexity of Minimal CNOT Circuit Synthesis"**, 2026. arXiv:`2611.40889`.
  - Relation/boundary: **Caution — its own new complexity theorems concern CNOT depth (`depth ≤ 2` polynomial vs `depth ≤ 3` NP-complete) on all-to-all connectivity, NOT gate-count size.** Verified CNOT **size** NP-completeness references under all-to-all fixed-label ancilla-free models are Li & Guan arXiv:`2609.04160` and Acuaviva et al. arXiv:`2608.03825`.
- **Shaik & van de Pol — "CNOT-Optimal Clifford Synthesis as SAT"**, 2025. arXiv:`2504.00634` (see also `2408.04349` layout-aware variant).
  - Relation/boundary: SAT encodings for optimal CNOT Clifford synthesis already support connectivity restrictions and qubit relabeling. SAT optimality encoding is prior art; `formal/` uses column-projection PDB bounded-A* and Z3 `QF_BV` instead and proves its own heuristic admissibility/UNSAT exactness (`P-1`–`P-4`).
- **Bataille — "Quantum circuits of CNOT gates"**, 2020/2022. arXiv:`2009.13247` (*Quantum Inf. Process.* 21(7):269, 2022); **Christensen, Fuglede Jørgensen, Pavlogiannis, van de Pol — "On Exact Sizes of Minimal CNOT Circuits"**, Reversible Computing 2025. arXiv:`2503.01467`.
  - Relation/boundary: study `GL(n,2)` under **all `n(n−1)` transvections** (all-to-all connectivity), whose diameter scale is `Θ(n²/log n)` (`3(n−1)` threshold question narrowed to `8 ≤ n_0 ≤ 20` in Christensen et al.). Different generating set from LNN adjacent CNOTs; contrast only.
- **Wu et al.** arXiv:`1910.14478` (*Phys. Rev. Research* 5, 013065, 2023) and **Kissinger & Meijer-van de Griend** arXiv:`1904.00633` (2019).
  - Relation/boundary: asymptotic CNOT upper/lower bounds and Steiner-tree heuristic CNOT extraction on coupling graphs. Background only; `formal/` claims exact finite-`n` Cayley distances, not asymptotic improvements.
- **Culberson & Schaeffer — "Pattern Databases"**, *Computational Intelligence* 14(3):318–334, 1998. DOI:`10.1111/0824-7935.00065`; **Korf & Felner — "Disjoint pattern database heuristics"**, *Artificial Intelligence* 2002. DOI:`10.1016/S0004-3702(01)00092-3`.
  - Relation/boundary: classical pattern-database heuristics (`max` of admissible PDBs is admissible; sums require disjointness/cost partitioning). `formal/` `h_max` uses max-only.


