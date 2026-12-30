# Theory Red Team Independent Audit Report (`formal/`)

- **Auditor**: `rt-theory` — independent clean-context adversarial theory red team
- **Date**: 2026-12-30
- **Overall verdict**: **`passed: true`**, **`overall_rating: "sound_with_caveats"`** (`fatal_findings: []`, `major_caveats: 2`, `minor_notes` recorded in `verification_suite/results/theory_gate.json`)
- **Machine-readable full evidence**: `verification_suite/rt_theory/rt_theory_audit_report.json`
- **Pre-registered gate scorecard**: `verification_suite/results/theory_gate.json`

---

## 0. Executive summary

We attempted to falsify every theorem family in `formal/` by (i) line-by-line adversarial source and proof audit, (ii) writing our own independent full-space BFS, bounded-A*, matrix rank, and Z3 `QF_BV` verifiers from scratch (without importing or executing repository Python verifier functions), and (iii) independently fetching and reading every cited bibliographic source.

**We found zero fatal counterexamples, zero false `unsat_bound` certificates, zero tree cut-rank violations, and zero fabricated arXiv references.** The pre-registered `hard_theory_gate` is met by at least four non-trivial exact finite theorems (`LNN-D5`, `LNN-REV6`, `S-DIAM5`, `S-PERM`), which are backed by rigorous proofs, machine-verified certificates, and strong independent cross-checks by this red team.

To respect the strict file boundary forbidding modification of any file in `formal/`, we **did not** run `formal/verifiers/verify_all.py` directly, because that script unconditionally writes `formal/certificates/verification_summary.json`. Instead we verified the recorded green log and all recorded SHA-256 hashes against disk, and independently re-derived every mathematical family with our own code.

---

## 1. Certificate integrity and reproducibility (Section 1 of task)

- Recomputed SHA-256 on disk for all 4 proof markdowns, 3 Rust verifiers, and `formal/certificates/theorem_witnesses.json` (twice: at audit start and end). **All match `verification_summary.json` 100%.**
- `all_passed: true` in `verification_summary.json`; `runs/theory_finish/verify_all_green.log` records all 6 stages passing in `235.9s` with 40,078,776 state visits across both Rust BFS implementations and 46 Z3 queries.
- Minor scope observation: `README.md` and `verify_all.py` itself are not SHA-256 hashed inside `verification_summary.json` (`verify_all.py` mtime `1798617768` predates certificate creation). During our audit `formal/` files did not change (all hashes still identical at end).

---

## 2. PDB bounded-A* soundness attack (`P-1..P-4`, `LNN-REV6`, `S-PERM` `n=6`)

### 2.1 Source audit of `formal/verifiers/pdb_exact_prover.rs`

| Attack vector | Finding |
|---|---|
| State dedup / hash collision | `Table` stores full `u64` packed keys and `find()` compares `self.keys[i] == k` by **exact equality** (lines 115–120); `splitmix64` only picks bucket. `EMPTY = u64::MAX` is unreachable for `n ≤ 6` (`key < 2^{36}`). Safe. |
| PDB combination (`sum` vs `max`) | `Solver::h` (line 146) uses **`.max()` only**, never `sum`. So overlapping column subsets cannot double-count CNOT costs. `P-1`–`P-3` proofs in `column_pdb_exactness.md` are self-contained and mathematically correct (column projection commutes with left row additions; `Ω_{n,s}` connected and of size `∏_{i=0}^{s−1}(2^n−2^i)` because `Γ_G` generates `GL(n,2)`; `h_max` admissible and consistent). |
| Stale pops / reopening | `seen.gs[si] != it.g` discards stale items (line 165); strictly smaller `g` updates `seen` and pushes new item (lines 180–188). `P-4` proof only assumes admissibility and `h(I)=0`, and its induction handles reopenings correctly. |
| Budget exhaustion falsely returning `unsat` | **Never happens in formal prover** (unlike the exploratory bug later found in `runs/lit_theory/` R7 scripts, which are not part of `formal/`). Every budget/time/load-cap check returns `("budget_exceeded", ...)` directly (lines 172–175, 183–186). Crucially, the 70% table load cap is checked **before every new-key insertion** (lines 183–186), so no state can ever be silently dropped before an `unsat_bound` return. `unsat_bound` is returned only when a non-stale popped min-heap item has `f > bound` (line 166) or the heap is genuinely empty (line 193). |
| Witness reconstruction | `find_sat_bounded` tries both gate orders and verifies the witness by internal matrix simulation before returning (lines 229–233); all exported witnesses were also verified by our own independent basis-ket scalar simulator. |
| Checksums / `expanded_pops` | `verify_all.py` requires `expanded_pops == unique_states` on all `n=6` unsat certificates; our own runs confirmed this equality everywhere. |

### 2.2 Independent empirical attacks and cross-solver checks

1. **Own small-space BFS ground truth vs our own compiled PDB binary** (compiled from `formal/verifiers/pdb_exact_prover.rs` into `runs/rt_theory_build/pdb_exact_prover.exe`, queried and judged by our own `test_pdb_own.py`):
   - Tested `n=3` line & star and `n=4` line & star across all distance shells (**563 queries total, 0 failures**):
     - `257` queries `unsat` mode at `bound = d − 1`: **257/257 returned `unsat_bound`**.
     - **182 adversarial negative controls**: `unsat` mode at `bound = d` (where a circuit of length `d` provably exists!): **182/182 returned `sat`, 0 false `unsat_bound`**.
     - `124` `sat` mode queries at `bound = d`: all returned `sat` with exact length `d` and witnesses passing our independent scalar basis simulation.
2. **Full reproduction of all 39 `n=6` `unsat_bound` certificates from our own query files** (`runs/rt_theory_build/`):
   - All 21 LNN `n=6` and all 18 star `n=6` non-identity orbits returned `unsat_bound` with `expanded_pops == unique_states`.
   - `R_6` bound 34 certificate matched reference deterministically: `unique_states = expanded_pops = 970,273`, `checksum_xor = f9b17b0ec91edf55`, `checksum_sum = afd18272a86131bf`.
   - Additional `n=6` negative controls (`unsat` mode at `bound = cost` for 8 targets): **all returned `sat`**; `sat` mode witnesses checked independently.
3. **Second independent A* implementation of our own (`own_astar_unsat.rs`)** — written from scratch using `std::collections::HashMap` for best-`g`, `BinaryHeap<Reverse<...>>`, our own abstract BFS tables, and **only the 15 size-`4` PDBs** (omitting all 20 size-`3` PDBs used by formal's prover):
   - Calibrated against our Python BFS on `n=3,4` line & star: **320/320 queries matched exact ground truth** (`own_unsat` at `d−1`, `own_sat` at `d`).
   - Proved **`own_unsat` on all 39/39 `n=6` lower bounds** (including `R_6` at bound 34, which expanded exactly `970,273` states — matching the reference prover's state count) and `own_sat` on 7/7 positive controls at `bound = cost`. Results in `own_astar_results.json`.
4. **Cross-paradigm independent Z3 SMT verification (`z3_indep_check.py`)** — our own `QF_BV` gate-selector encoding (`z3.SolverFor("QF_BV")`) with our own scalar basis-ket witness simulator:
   - Independently proved **15 of the 39 `n=6` exact optimality claims** by Z3 **`unsat` at `cost − 1`** and **`sat` at `cost`** (all 15 `sat` witnesses verified by scalar simulation):
     - 6 star `K_{1,5}` permutation classes: costs `3` (`c0=2,λ=(1,1,1,1)`), `6` (`c0=3,λ=(1,1,1)`), `8` (leaf transposition), `9` (`c0=4,λ=(1,1)`), `10` (leaf 3-cycle `c0=1,λ=(3,1,1)`), `12` (`c0=5,λ=(1)`).
     - 9 LNN `P_6` targets of costs `6`–`12` (`perm_14, perm_16, perm_6` at cost 6; `perm_1, perm_30, perm_46, perm_3` at cost 9; `perm_4` at cost 11; `perm_32` at cost 12).
   - Also independently proved star leaf-transposition exact cost `8` (`sat@8` + `unsat@7`) for `n = 4..8` and `n=4` shell checks (all 11 small-group Z3 certificate sets passed; `z3_indep_results.json`).

**Conclusion on PDB evidence strength:** all 39 `n=6` lower bounds have an independent second solver implementation cross-check; 15/39 additionally have cross-paradigm Z3 SMT proofs; for the remaining 24/39 the cross-paradigm check beyond bounded A* is not completed (recorded as a `major_caveat` for transparency, not a soundness doubt — PDB prover logic is sound and all independent implementations agree 100%).

---

## 3. Full-group BFS diameter and permutation spectra (`LNN-D5`, `S-DIAM5`, `S-PERM`)

We wrote our own single-file Rust full-space BFS (`own_bfs_n5.rs`, open-addressing table of `2^{25}` slots, `<400 MB` peak RAM, compiled with `rustc -O`), plus an **exhaustive local shortest-path certificate** checked on every visited state:
- `dist(I) = 0` and `|visited| == |GL(n,2)| = ∏_{i=0}^{n−1}(2^n−2^i)`;
- for every non-identity state at distance `d`, all generator neighbors have distance `≥ d−1` and at least one has distance `d−1` (`local_cert_bad = 0` everywhere).

Results (`runs/rt_theory_build/own_bfs_n5.jsonl`):
- **Group orders**: `6, 168, 20160, 9999360` for `n = 2, 3, 4, 5` — exact `|GL(n,2)|`, not an approximation or wrong group.
- **LNN `P_n`**: diameters `3, 8, 15, 24` (`= n²−1`), unique diameter matrix `R_n` in every case, exact histograms and permutation maxima (`3,8,15,24`) matching `verification_summary.json` 100%.
- **Star `K_{1,n−1}`**: diameters `3, 8, 11, 16`, extremal matrix counts `1, 1, 7, 3`, exact histograms and extremal matrix **sets** matching 100% (the 3 star `n=5` diameter matrices are exactly the 3 leaf double-transpositions of class `c0=1, λ=(2,2)`).
- **Permutation costs `n ≤ 5`**: for star, all `2, 4, 7, 12` `(c0, λ)` classes had constant cost equal to the table values; all orbit sizes, disjointness, and partitions of `S_2..S_6` (`2, 6, 24, 120, 720` elements; class counts `O(n) = Σ_{k=0}^{n−1} p(k)`) verified independently by explicit conjugation by all `(n−1)!` leaf permutations.
- **Star `n=6` (`S-PERM` full table)**: all 19 fixture target matrices independently checked to have the stated `(c0, leaf_cycles)` cycle structure; explicit 120-conjugation orbit sizes match table and sum to 720; all 19 witnesses simulated from `I` by both basis-ket scalar mapping and row XOR to equal the target using only star spokes. Exact lower bounds cross-checked as in §2 (all 18 non-trivial classes by our own A*, and 6 classes by Z3 SMT). Max permutation cost `19` with `15` maximizers verified.
- Pure Python BFS for `n = 2, 3, 4` also independently matched group orders `6, 168, 20,160` and all histograms/extremes.

---

## 4. Tree cut-rank bounds (`TR-1`, `TR-2`, `TR-G`, `TR-GI`)

- **Formula & direction audit**: for a cut `(A,B)` on a tree edge `e`, `rk(W_e)` (top-left `|A|×|A|` principal block of `M`) changes by at most `1` only on `B → A` gates (control in `B`, target in `A`, updating a row of `W`), and `rk(Z_e)` only on `A → B` gates. At `I_n` the diagonal blocks have full ranks `|A|, |B|`. Reduction sequence from `M` to `I` uses the exact same multiset of gates as the reversed chronological circuit from `I` to `M`. Summing edge bounds is valid on trees because every non-`e` tree edge lies inside one side of cut `e`. Proof is correct for all `n`, all trees.
- **Stronger exhaustive check than formal's stride sample**: we enumerated all **16 labeled `n=4` trees** (12 path-isomorphic, 4 star-isomorphic — confirming the only two isomorphism classes are `P_4` and `K_{1,3}`), computed exact BFS distances on each, and checked `LB_tree(T,M) ≤ d_T(M)` on **every one of the 20,160 matrices per tree**:
  - **322,560 matrix–tree comparisons, 0 violations** (formal itself only sampled 16,128 in Python plus full BFS on canonical `P_4`/`K_{1,3}` in Rust).
- Verified `LB_tree` relabel equivariance on 500 random trees/matrices/permutations; closed form `LB_tree(P_n, R_n) = 2⌊n²/4⌋` for all `n = 2..60`.
- **`C_4` boundary counterexample**: own BFS on `C_4` gives exact `d_{C_4}(SWAP(1,2)) = 3` (matrix rows `[1,4,2,8]`), while the non-independent adjacent `S={1,2}` formula gives `4` and independent `S={0,2}` gives `2`. Counterexample is genuine — non-overlap/independence premise is sharp.
- **`TR-G` / `TR-GI` tests**: premise (D) (each physical edge straddles at most one family cut) and its proof via disjoint gate sets are correct. Tested `383,040` exhaustive checks on cut families satisfying (D) over random non-tree `n=4` graphs (exact BFS over all 20,160 matrices) with **0 violations**, plus `27,680` `TR-GI` checks on random circuits (`n = 4..7`, all independent sets) with **0 violations**.
- **Strength caveat (not an error)**: `TR` bounds are weak and non-tight. We independently confirmed that on both `P_4` and `K_{1,3}` over all `20,160` matrices, `LB_tree = d` holds **only at the identity matrix** (equality count `1` each). `LB_tree(P_n,R_n) = 2⌊n²/4⌋` is weaker than KMS's exact `⌊n²/2⌋+n` (Thm 5.3, verified on arXiv HTML), as formal itself acknowledges.

---

## 5. General-`n` analytic statements and constructions

- **`U-1` (unidirectional line)**:
  - Invariant proof correct: every gate `CX(i,i+1)` adds row `i` into row `i+1`, keeping diagonal `1` and support inside `{0..i+1}`.
  - Remote-addition block `W_d` squared performs `row_d ^= row_0` on interval `0..d` for `d ≥ 2` (verified by independent scalar simulation for `d = 2..29`; for `d = 1` a single gate is used — verified all 300 random unit lower-triangular targets for `n = 2..20` are synthesized by reversing the reduction gates and pass both scalar and row-XOR simulation). BFS reachable counts `2, 8, 64, 1024` and unit lower-triangular structure all confirmed.
- **`LNN-GEN-UB` (`n²−1` reversal circuit)**:
  - Independently implemented the `R0/R1` `(n+1)`-block formula and verified length `n²−1`, adjacency legality, and exact matrix equality to `R_n` by scalar basis simulation and row XOR for **all `n = 2..80`** (formal's log records `2..300`).
  - WebFetch of `https://arxiv.org/html/quant-ph/0701194v1` confirmed verbatim KMS **Theorem 5.1**: "We can reverse `n` wires in depth `2n+2`. The circuit has size `n²−1`." Formal correctly credits KMS and **explicitly does not claim** general-`n` optimality of `n²−1` or `D_CNOT(P_6)=35`.
- **`S-1`, `S-2`, `S-CENTER`, `S-ISO`**:
  - `S-1` conjugation `Q L_{c,t} Q^{-1} = L_{q(c),q(t)}` maps spoke gates bijectively when `q(0)=0` — proof correct for all matrices and all `n`. `S-2` orbit parameterization `(c0, λ)` and count `Σ_{k=0}^{n−1} p(k)` verified analytically and by explicit group action.
  - `S-CENTER-1` lower bound (`≥3`): we exhaustively checked all ordered pairs of 2 spoke gates for `n = 2..50` — no 2 distinct gates produce any permutation matrix (`S-ISO` proof also checked exhaustively for all permutations `n ≤ 5`).
  - `S-CENTER-2` center `r`-cycle upper bound `≤ 3(r−1)`: analytic basis-vector tracking correct; verified 870 random cycles for `n = 3..30` by scalar simulation. Equality `3(r−1)` is claimed only for `n ≤ 6` (supported by exact tables), not general `n`.
  - Leaf transposition 8-gate block verified on all leaf pairs for `n = 3..30` (4,060 cumulative pairs), giving general-`n` upper bound `≤ 8` (which is also Bosco's `6d−4` at `d=2`, prior art). Exact `8` lower bound claimed only for `3 ≤ n ≤ 8` (our own Z3 confirmed `n=4..8`).
  - `B3` 10-gate leaf 3-cycle block verified by scalar simulation for `n = 4..30`; exact global minimum `10` claimed only for `4 ≤ n ≤ 6` (all 3 sizes verified here). Separation `10` vs `≥16` concatenation of independent transposition circuits is valid on its exact stated range `4 ≤ n ≤ 8` and correctly attributed to Bosco's "intermediate CNOT fusion" phenomenon. Additive cycle decomposition `f(l)` is explicitly and correctly labeled an unproven conjecture.
- **`Lemma 0.1` minor wording nuance**: line 52 of `lnn_diameter_reversal.md` says "Conjugating a spoke row addition `CX(c,t)` by a wire permutation permutes control and target labels, so every unrestricted row addition is realizable". Taken literally, conjugation by an arbitrary permutation `q` maps a single gate `CX(u,v)` to `CX(q(u),q(v))`, which is not on an edge unless `{q(u),q(v)} ∈ E(G)` (i.e. `q ∈ Aut(G)`). The standard intended argument is circuit-level conjugation `C_q CX(u,v) C_q^{-1}` where `q` is a wire permutation *realized* by an edge-transposition circuit over `Γ_G` (using path adjacency), which is valid and proves the stated theorem (and full BFS empirically confirms `Γ_G` generates all of `GL(n,2)`). Worth a 1-line wording polish, not a mathematical error in the lemma's truth.

---

## 6. Independent literature verification (own WebFetch / PDF checks)

We personally opened each URL rather than trusting prior agent notes:

| Reference | Our independent check result |
|---|---|
| KMS — Kutin, Moulton, Smithline, `quant-ph/0701194` | **Real, matches.** HTML abs page (2007-01-26) and HTML full text: Thm 5.1 size `n²−1`, depth `2n+2`; Thm 5.3 size lower bound **`⌊n²/2⌋+n`** and depth `≥2n+1`; Thm 6.1 size `≤3 binom(n,2)`. Table 2 (`3,8,10,13,14`) is for **depth**, not size. KMS §5.2 has one sentence on computer searches confirming optimality immediately before a depth conjecture (context points to depth, minor ambiguity noted for novelty). |
| Wu et al., `1910.14478` | **Real, matches.** *Optimization of CNOT circuits on limited connectivity architecture*, PRR 5, 013065 (2023). |
| Kissinger & Meijer-van de Griend, `1904.00633` | **Real, matches.** Steiner-tree CNOT extraction. |
| Bosco et al., `2610.37045` (Oct 27, 2026) | **Real, matches.** HTML Theorem 3.1 verbatim gives transposition length `≤ 6d−4` for `d > 1` (upper bound only, optimality open); "Global Transpositions" and "intermediate CNOT fusion" both present. |
| AlphaCNOT, `2604.13812` | **Real, matches.** *AlphaCNOT: Learning CNOT Minimization with Model-Based Planning*, Cossio et al., MCTS/RL heuristic. |
| Meijer-van de Griend, `2604.19717` | **Real, matches.** *Qubit Routing for (Almost) Free* (phase polynomials, context only). |
| Qin et al., `2611.40889` (Nov 30, 2026) | **Real, title/authors match.** Important scope nuance: its own main theorems are **depth** `≤2` polynomial vs **depth** `≤3` NP-complete, **not size**. `formal/` cites it only for its related-work mention of Shaik & van de Pol SAT encoding — we fetched HTML and confirmed that related-work sentence exists verbatim. Formal does **not** cite it for size hardness. |
| Shaik & van de Pol, `2504.00634` | **Real, matches.** *CNOT-Optimal Clifford Synthesis as SAT* (Q-Synth). |
| Bu, Fan, Joo, `2408.07898` | **Real, matches.** Journal reference `Quantum Information Processing 24, 208 (2025)` verified via DOI `10.1007/s11128-025-04831-5`. |
| Yifan Kang MIT RSI 2023 PDF | Downloaded (283,513 bytes) and ran `pdftotext`. Real: *CNOT-Optimal Circuit Synthesis*, Aug 1, 2023. Prop 3.1 `4(n−2)` and Appendix A Claim A.1 proof premise "Since we always have `M_{i,i} = 1`..." confirmed verbatim. Tiny phrasing nuance: `M_{i,i}=1` is in the **proof** of Claim A.1, while Claim A.1's statement is `a_i` even. Formal's decision not to rely on that proof and use Z3 instead is sound. |
| Culberson & Schaeffer 1998; Korf & Felner DOI `10.1016/S0004-3702(01)00092-3` | DOI verified via ScienceDirect: exact title is ***Disjoint pattern database heuristics*** (Artificial Intelligence, Jan 2002), whose page references Culberson & Schaeffer, *Computational Intelligence* 14(3), 1998, 318–334. Abstract confirms max-combination for general PDBs and sum only when operators affect disjoint subgoals. Formal writes shorthand title *Disjoint pattern databases* (minor bibliographic polish). |

**Conclusion on citations:** zero hallucinated arXiv IDs or non-existent sources. Only cosmetic/stale documentation issues:
1. `README.md` and the 4 proof markdowns still carry "文献定位待 `runs/lit_theory/LITERATURE_REPORT.md` 补充 / pending literature audit" placeholders; that report has now been written (`runs/lit_theory/LITERATURE_REPORT.md`, timestamp 16:43, after `formal/` froze ~16:10–16:16). Its conclusions are consistent with our own independent WebFetch audit.
2. Shorthand title / `≈ n²/2+n` notation / Kang claim-vs-proof attribution phrasing noted above. None of the self-contained analytic proofs or finite machine certificates depend on these.

**R_7 boundary check**: formal does not claim any `R_7` result. We checked `runs/lit_theory/`: `rev_witnesses_n7_7.jsonl` contains a 48-gate witness (matching `n²−1 = 48`); no `<48` witness exists. The only clean exhaustive R_7 lower-bound certificate there is `r7_fast2_b38.json` (`heap_remaining: 0`, `expanded_pops == unique_states == 8,658,289`) giving `s_{P_7}(R_7) ≥ 39`, so `R_7 ∈ [39, 48]`. Earlier `r7_astar_b*.json` files with `unsat_bound` labels suffered an exploratory script status-label bug and were quarantined by their author; formal never relied on them. Formal's `pdb_exact_prover.rs` does **not** have that bug.

---

## 7. Non-triviality and verdict rationale

Against the pre-registered gate (`at least one non-trivial new theorem proved rigorously in formal/proofs/ with machine-verified certificates AND surviving an independent adversarial red-team check without fatal counterexample`):

1. **Clearly non-trivial and likely-new finite exact theorems (accepted as gate-satisfying)**:
   - `LNN-D5`: exact full-group CNOT size diameter `n²−1` and unique extremal `R_n` for `n=2,3,4,5` over all `6,168,20,160,9,999,360` matrices — distinct from KMS's depth table and far stronger than KMS's analytic size lower bound (`⌊n²/2⌋+n` = 7, 12, 17 at n=3,4,5). Independently reproduced by our own exhaustive BFS.
   - `LNN-REV6`: exact minimum CNOT count `s_{P_6}(R_6) = 35` (and `D_CNOT(P_6) ≥ 35`), plus 20 other exact `P_6` optima. Verified by independent witness simulation, independent PDB prover runs, our own independent A* implementation, and partial Z3 cross-checks. Novelty caveat: KMS §5.2's ambiguous depth-context sentence prevents a 100% metaphysical guarantee nobody internally computed size, but no published exact size value/certificate exists.
   - `S-DIAM5` and `S-PERM`: exact full-group star diameters for `n ≤ 5` (`3,8,11,16`) and complete exact optimal CNOT spectrum over all `S_n` permutations for `n ≤ 6` (including the exact `10` vs `≥16` quantified separation). Not in Kissinger–Meijer-van de Griend or Bosco et al.
2. **Sound general-`n` theorems with classical mechanisms (also accepted, with honest novelty labels)**:
   - `P-1..P-4`: clean self-contained column-projection equivariant quotient and exactness proofs, instantiation of classical max-PDB bounded A*; underpins the machine optimality proofs.
   - `TR-1`/`TR-2`/`TR-G`/`TR-GI`: valid elementary general-`n` linear-algebra lower bounds and non-overlap criterion (sharp `C_4` boundary), weaker than KMS on LNN reversal and non-tight in practice; classical rank-change mechanism shared with KMS Lemma 5.2.
   - `S-1`/`S-2`, `U-1`, `S-CENTER`, `S-ISO`: elementary/classical results independently re-derived and proved correctly.

Since the pre-registered gate requires **at least one** non-trivial new theorem rigorously proved with machine-verified certificates and surviving adversarial red-team review without fatal counterexample — and here multiple such theorems are independently cross-verified with zero counterexamples and matching certificates — we rule **`passed: true`** with rating **`sound_with_caveats`**.

---

## 8. Files produced (all inside permitted boundaries)

- Independent verifiers and drivers: `verification_suite/rt_theory/own_bfs_n5.rs`, `own_astar_unsat.rs`, `verify_math_own.py`, `z3_indep_check.py`, `test_pdb_own.py`, `run_own_astar.py`, `calib_own_astar.py`, `build_reports.py`
- Raw results: `math_own_results.json`, `z3_indep_results.json`, `pdb_own_results.json`, `own_astar_results.json`, `own_astar_calib_results.json`, `rt_theory_audit_report.json`
- Compiled binaries and intermediate query/result logs: `runs/rt_theory_build/` only
- Gate scorecard: `verification_suite/results/theory_gate.json`
- No files in `formal/` or elsewhere outside permitted paths were modified; no git commands or package installs were used.
