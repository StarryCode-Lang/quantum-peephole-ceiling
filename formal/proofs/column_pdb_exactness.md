# Theorem group P — Column-projection pattern databases for exact optimal CNOT synthesis proofs

Status: **proved** (complete proofs of equivariance, abstract state space cardinality/connectedness, heuristic admissibility and consistency, and exactness of bounded A* with reopening). Used as the exact proof engine for `LNN-REV6` and the star permutation orbit optimality certificates; every witness is independently verified by pure-Python operator simulation and every abstract PDB state count is asserted at runtime.

Identifiers: `P-1` (equivariance), `P-2` (abstract space cardinality and connectedness), `P-3` (admissibility and consistency), `P-4` (exactness of bounded A* optimality proofs).

---

## 1. Background and positioning relative to literature

Pattern databases (PDBs) — precomputed tables of exact distances in an abstract state space used as lower-bound heuristics for A* — are a classical AI search technique introduced by Culberson and Schaeffer (*Pattern databases*, Computational Intelligence 14(3), 1998, pp. 318–334; bibliographic record and abstract verified). Combining multiple PDBs by taking their **maximum** is admissible for arbitrary PDBs; summing them requires disjoint subgoals or cost partitioning (cf. *Disjoint pattern databases*, Artificial Intelligence, DOI `10.1016/S0004-3702(01)00092-3` — abstract read: max-combination for general PDBs, sum-combination when operators affect disjoint subgoal subsets). We combine all our PDBs by **maximum**, never by naive summation.

In quantum CNOT synthesis, SAT-based exact synthesis (work by Shaik and van de Pol cited in Qin et al. arXiv:2611.40889 related work, and arXiv:2504.00634 — bibliographic/index summaries read) encodes circuit synthesis as SAT, and learning-guided minimization such as **AlphaCNOT** (*AlphaCNOT: Learning CNOT Minimization with Model-Based Planning*, arXiv:2604.13812 — title and abstract read via arXiv API) uses Monte Carlo tree search heuristically. Our own direct SMT `QF_BV` encoding of unrestricted gate-selector sequences (tested during this project) timed out at `120 s` on `24`-gate or `34`-gate LNN reversal instances.

**Increment of this method.** The abstract space is an **equivariant linear quotient of `GL(n,2)` under left multiplication**: projection onto a fixed subset `S` of input columns. Unlike group-coset pattern databases for puzzles, here every abstract state has explicit algebraic rank structure, closed equivariant dynamics under topology-constrained row additions (Lemma P1), explicit cardinality `∏_{i=0}^{s−1}(2^n − 2^i)` (Lemma P2), and exact abstract Cayley-graph BFS distances from identity. This turns the exact optimality proof of 6-wire LNN reversal (`34`-gate UNSAT) into a single-threaded exhaustive bounded-A* proof over `970,273` states taking on the order of 15–20 seconds wall time on reference runs (Theorem P4 and §5; wall times are machine-dependent, whereas state counts and checksums below are deterministic).

---

## 2. Definitions

Fix `n ≥ 2`, connected undirected topology `G = (V, E)` on `V = {0, …, n−1}`, bidirectional gate set `Γ_G`, and operator matrix convention `M ↦ L_{c,t} M` under `CX(c, t)` where `L_{c,t} = I + e_{t,c}` updates row `t ← row_t ⊕ row_c` and satisfies `L_{c,t}² = I`.

Choose a column subset `S = {s_1 < ⋯ < s_s} ⊆ V` of size `s` (`1 ≤ s ≤ n−1`). For `M ∈ M_{n×n}(F_2)`, write `π_S(M) ∈ F_2^{n×s}` for the submatrix of columns `s_1, …, s_s` in that fixed order, packed injectively as an integer of `n·s` bits (row `r`'s `s`-bit pattern at bit offset `s·r`). Define

`Ω_{n,s} = { U ∈ F_2^{n×s} : rank(U) = s }`,  `U_0 = π_S(I_n)`.

Since `U_0` has columns `e_{s_1}, …, e_{s_s}`, `U_0 ∈ Ω_{n,s}`.

Define the **abstract transition graph** `A_{G,S}`: vertices `Ω_{n,s}`, undirected edges `{U, L_{c,t} U}` for each topology gate `(c,t) ∈ Γ_G` (edges are undirected because `L_{c,t}² = I`). Let `d_{G,S}(U)` be the shortest-path distance in `A_{G,S}` from `U_0` to `U`, computed once by exact BFS and stored in array `dist_S`. For full operator matrix `X ∈ GL(n,2)` define heuristic `h_S(X) = d_{G,S}(π_S(X))`.

---

## 3. Lemmas and theorems

### Lemma P1 (`P-1`, column-projection equivariance)

For every matrix `M` over `F_2` and every topology gate `(c, t)`, `π_S(L_{c,t} M) = L_{c,t} π_S(M)`.

**Proof.** `L_{c,t} M` modifies only row `t` to `row_t(M) ⊕ row_c(M)`. Restricting to columns `S` commutes with vector addition (`(row_t ⊕ row_c)[S] = row_t[S] ⊕ row_c[S]`), so row `t` of `π_S(L_{c,t} M)` is `row_t(π_S(M)) ⊕ row_c(π_S(M))` — which is also row `t` of `L_{c,t} π_S(M)`. All other rows agree. ∎

### Lemma P2 (`P-2`, cardinality and connectedness of `Ω_{n,s}`)

1. `|Ω_{n,s}| = ∏_{i=0}^{s−1} (2^n − 2^i)`.
2. The abstract transition graph `A_{G,S}` is connected, and BFS from `U_0` visits **all** `|Ω_{n,s}|` abstract states with no unvisited state left.

**Proof.** (1) For `U` to have rank `s`, its `j`-th column (`j = 1, …, s`) must lie outside the `(j−1)`-dimensional span of the first `j−1` columns, which contains `2^{j−1}` vectors; hence `2^n − 2^{j−1}` choices for that column and the product formula.
(2) Given any `U ∈ Ω_{n,s}` with columns `u_1, …, u_s` linearly independent, extend to a basis of `F_2^n` and define linear automorphism `A ∈ GL(n,2)` mapping `e_{s_j} ↦ u_j` for `j = 1, …, s` and mapping the other `n−s` standard basis vectors to the remaining basis completion vectors. Then `A π_S(I_n) = U`. By Lemma 0.1 of `lnn_diameter_reversal.md` (connected undirected topology CNOTs generate `GL(n,2)`), `A = L_{g_k} ⋯ L_{g_1}` for some topology gates. Hence applying abstract transitions `g_1, …, g_k` transforms `U_0` into `U` (or in undirected graph terms exhibits a `k`-edge path between `U_0` and `U`), so `U` is reachable from `U_0`. ∎

*Runtime assertion:* `pdb_exact_prover.rs` asserts `queue.len() == ∏_{i=0}^{s−1}(2^n − 2^i)` for every PDB. For `n = 6` all 20 `s=3` PDBs have `234 360` states and all 15 `s=4` PDBs have `13 124 160` states, matching the closed formula.

### Theorem P3 (`P-3`, admissibility and consistency of `h_S` and `h_max`)

Let `m*(X)` be the minimum number of topology gates reducing operator `X` to `I_n`. Then:

1. **Admissibility:** `h_S(X) ≤ m*(X)` for all `X ∈ GL(n,2)`.
2. **Consistency and goal value:** `h_S(X) − h_S(E_g X) ≤ 1` for every gate `g` (`E_g` denoting `L_g` acting by left-multiplication), and `h_S(I_n) = 0`.
3. For any nonempty finite collection of PDBs, `h_max(X) = max_S h_S(X)` is admissible, consistent (`h_max(X) − h_max(E_g X) ≤ 1`), integer-valued, nonnegative, and `h_max(I_n) = 0`.

**Proof.** (1) Take a shortest reduction sequence of gates `g_1` (applied first) through `g_m` (applied last, `m = m*(X)`) with intermediate operators `X_0 = X`, `X_j = L_{g_j} X_{j−1}` so `X_m = I_n`. By Lemma P1 and induction on `j`, `π_S(X_j) = L_{g_j} π_S(X_{j−1})`. Therefore `π_S(X_0), π_S(X_1), …, π_S(X_m)` is a walk of `m` edges in `A_{G,S}` between `π_S(X)` and `π_S(I_n) = U_0`. Since `A_{G,S}` is undirected, the shortest-path distance between these two vertices is at most the walk length `m`: `h_S(X) = d_{G,S}(π_S(X)) ≤ m = m*(X)`.
(2) `π_S(I_n) = U_0` gives `h_S(I_n) = 0`. For any gate `g`, `π_S(E_g X) = L_g π_S(X)` is adjacent to `π_S(X)` in `A_{G,S}` by one undirected edge (as `L_g` is an involution generator). By triangle inequality on shortest-path distance, `d_{G,S}(π_S(X)) ≤ 1 + d_{G,S}(L_g π_S(X))`, i.e. `h_S(X) ≤ 1 + h_S(E_g X)`.
(3) The maximum of admissible lower bounds is an admissible lower bound, and `h_max(I_n) = max_S 0 = 0`. For consistency, let `k` be an index attaining `h_max(X) = h_k(X)` at state `X`. Then `h_max(X) − h_max(E_g X) = h_k(X) − h_max(E_g X) ≤ h_k(X) − h_k(E_g X) ≤ 1` (using `h_max(E_g X) ≥ h_k(E_g X)` and part (2)). ∎

---

## 4. Exactness of bounded A* (Theorem P4)

`pdb_exact_prover.rs` implements bounded A* on full operator matrices with:
- exact `u64` matrix keys compared by exact equality on lookup (`splitmix64` only maps keys to table buckets, so hash collisions never cause a false match or a missed vertex);
- open-addressing table `seen` storing `g_seen` (`u8`) and `count` of unique inserted keys;
- min-heap of items `(f = g + h_max(X), g, key)` ordered by `f` ascending;
- stale-pop check: discard popped item if `seen.g(key) ≠ item.g`;
- termination as `unsat_bound` when popped item has `f > bound` (by min-heap ordering all remaining heap items also have `f > bound`) or when heap becomes empty;
- neighbor expansion from non-stale popped item `(key, g)`: compute `X' = E_g X`, `ng = g + 1`; skip if `seen.get_g(X') ≤ ng`; skip (prune) if `ng + h_max(X') > bound`; otherwise if `seen.put(X', ng)` inserts or strictly improves `g_seen`, push `(ng + h_max(X'), ng, X')` into heap. Reopening on strictly smaller `g` is therefore supported;
- hard budgets returning `budget_exceeded` (never `unsat_bound`): table open-addressing capacity `2^{23} = 8 388 608` slots with load cap `70%` (`(count + 1)*10 > capacity*7`) — and if an insertion of a *new* key would exceed that load cap, the code explicitly aborts with `budget_exceeded` rather than dropping the state (so full-table pressure can never cause a false `unsat_bound`); `seen.count ≥ 5 000 000` (hence `count` budget triggers well before the 70% load cap, which equals `5 872 025` slots); `heap.len ≥ 8 000 000`; or elapsed wall time `> 240 s` (budget conditions checked every `8192` non-stale pops, so abort can occur slightly after a threshold — always with status `budget_exceeded`).
- If `h_0 = h(T) > bound` at initialization, the prover returns `unsat_bound` immediately with `unique_states = 0` — sound by admissibility (`h(T) ≤ m*(T)`), though for `LNN-REV6` at bound `34` this did not happen (the search expanded `970 273` states).
- `verify_all.py` accepts a proof **only** if JSON `status == "unsat_bound"` and also cross-checks `expanded_pops == unique_states` on all `n = 6` UNSAT certificates (empirically confirming consistency-induced single-pop behavior predicted by P3). The SAT mode used for small cross-checks (`find_sat_bounded`) uses separate `HashMap` parent maps, a `120 s` time cap, and `5 000 000` node budget, and returns a circuit that Rust verifies before export and Python re-verifies.

**Theorem P4 (`P-4`, exactness of bounded exhaustive A*).** Suppose `h` is admissible (`h(X) ≤ m*(X)` for all `X`) and `h(I_n) = 0`. If `exact_bounded(target = T, bound = B)` returns `unsat_bound`, then no sequence of at most `B` topology CNOT gates reduces `T` to `I_n` (`m*(T) > B`).

**Proof.** Suppose `m*(T) = m ≤ B` and the algorithm returns `unsat_bound`. Then `T ≠ I_n` and termination occurred via heap emptying or popping an item with `f > B`. First note `h(T) ≤ m*(T) = m ≤ B` by admissibility, so `T` is inserted with `g = 0` and an initial heap item with `f ≤ B` is pushed (if `h(T) > B` early return occurred it would contradict admissibility).

Choose a shortest reduction path `T = X_0, X_1, …, X_m = I_n` of `m` gates (`m*(X_j) = m − j` because this path is shortest). We prove by induction on `j` that for each `j ∈ {0, …, m}`, either `X_j` was popped non-stale with `g ≤ j`, or a non-stale heap item for `X_j` with `g ≤ j` and `f ≤ j + h(X_j)` remains in the heap forever after a finite time.

- **Base `j = 0`:** `T` is inserted with `g = 0`. If its initial item (or any later inserted item for `T` with `g ≤ 0`, hence `g = 0`) is never popped non-stale with `g ≤ 0`, it cannot have become stale without a new item with strictly smaller `g` — impossible since `g ≥ 0`. Hence a non-stale item for `T` with `g = 0` remains in heap unless popped non-stale with `g = 0`.
- **Inductive step `j → j+1` (for `j < m`):** Assume either (case A) `X_j` was never popped non-stale with `g ≤ j` so a non-stale heap item for `X_j` with `g ≤ j` persists at termination, or (case B) `X_j` was popped non-stale with `g_pop ≤ j`. In case A, that item has `f = g + h(X_j) ≤ j + m*(X_j) = j + (m − j) = m ≤ B` (admissibility), so it cannot be left unpopped if heap empties and cannot be in heap if termination pops an item with `f > B` (since min heap `f` would then be `> B`, exceeding its `f ≤ B`). Contradiction with case A at termination. Hence case B holds at termination: `X_j` was popped non-stale at some time with `g_pop ≤ j`. Since `j < m`, `X_j ≠ I_n`. At that pop, the algorithm expanded all neighbors (budget was not exceeded because the run later returned `unsat_bound`, not `budget_exceeded`), including neighbor `X_{j+1}` with `ng = g_pop + 1 ≤ j + 1`. By admissibility `h(X_{j+1}) ≤ m*(X_{j+1}) = m − (j+1)`, so `ng + h(X_{j+1}) ≤ (j+1) + (m − j − 1) = m ≤ B` — pruning did not reject `X_{j+1}`. Then `seen.put` either inserted `X_{j+1}` or found `g_seen ≤ ng`, guaranteeing `g_seen(X_{j+1}) ≤ j+1` after that pop (and never increasing thereafter). A corresponding non-stale heap item with `g ≤ j+1` was pushed (or `X_{j+1}` was already in table with even smaller `g`, in which case if not already popped non-stale with `g ≤ j+1` it also has a non-stale item with `g ≤ j+1` — applying the same persistence argument). This completes the induction for `j+1 ≤ m` with `f(item) ≤ j+1 + h(X_{j+1}) ≤ m ≤ B`.

Apply the conclusion at `j = m` (`X_m = I_n`, `h(I_n) = 0`): at termination either `I_n` was popped non-stale (which returns `sat` in code — contradiction to returning `unsat_bound`), or a non-stale heap item for `I_n` with `g ≤ m ≤ B` and `f = g + h(I_n) = g ≤ m ≤ B` remains in heap (contradicting heap empty or min heap `f > B`). Both cases contradict termination as `unsat_bound`. Hence `m*(T) > B`. ∎

We only used **admissibility** (not consistency) in Theorem P4, plus the verified code property that any memory/table-load/time budget abort returns `budget_exceeded` (never `unsat_bound`), so an `unsat_bound` return proves search was exhaustive within the bound. Consistency (Theorem P3) explains the observed `expanded_pops == unique_states` on certificates (each state popped at most once at its optimal `g`), which `verify_all.py` checks explicitly for all 39 `n = 6` UNSAT certificates.

### Coverage boundary: what this prover does and does not prove at `n = 6`

- **LNN `P_6`:** proves exact optimal cost of **21 specific matrices** out of `|GL(6,2)| = 20 158 709 760` (`≈ 2.016 × 10^{10}`): reversal `R_6` (cost 35) plus 20 additional matrices (15 permutation matrices and 5 general non-permutation matrices, labels `perm_*` and `rand_*` in `theorem_witnesses.json`, costs between 6 and 20). It does **not** bound the full diameter `D_CNOT(P_6)` above.
- **Star `K_{1,5}` permutations:** proves `cost − 1` is `unsat_bound` for **all 18 non-identity `(c_0, λ)` classes** of permutations (the 19th class is the identity with cost 0). Combined with witnesses of length `cost` and Theorem `S-1` conjugacy symmetry, this proves `S-PERM` for **all 720 permutations in `S_6`** — there is no unproved permutation class left at `n = 6` on star. It does **not** bound non-permutation matrices in `GL(6,2)` at `n = 6`, so full star diameter `D_CNOT(K_{1,5})` is only bounded below by 19.

---

## 5. Exact finite certificates proved by this method

All certificates below are re-executed from scratch by `python formal/verifiers/verify_all.py` (rebuilding PDBs via BFS in Rust, asserting exact abstract state counts, running fresh bounded A* UNSAT searches, and verifying every witness in pure Python). Wall times vary across runs/hardware; the state counts, expansion counts, and checksums are deterministic. Reference deterministic values:

1. **`LNN-REV6` (`n = 6`, line `P_6`, target `R_6`, packed key `1108378656`):**
   - Bound `B = 34` `unsat` query: status `unsat_bound`, `unique_states = 970 273`, `expanded_pops = 970 273`, `checksum_xor = f9b17b0ec91edf55`, `checksum_sum = afd18272a86131bf` (typical reference wall time ~15–20 s; measured process times for each stage are recorded in `verification_summary.json`).
   - Together with the verified 35-gate witness circuit (listed in `lnn_diameter_reversal.md` and `theorem_witnesses.json`), proves `s_{P_6}(R_6) = 35`.
2. **Star `K_{1,5}` (`n = 6`) all 19 permutation star-conjugacy orbits:**
   - Identity orbit (`c0 = 1, rest = (1,1,1,1,1)`): cost `0` (verified directly as identity matrix with empty witness).
   - All **18 non-identity orbit representatives** (targets and optimal witnesses in `formal/certificates/theorem_witnesses.json`): bounded A* `unsat` at `bound = cost − 1` returns `status = unsat_bound` for all 18 (`n6_star_orbit_unsat_count = 18`), with deterministic maximum `unique_states = 42 912` across those 18 searches. Every witness of length `cost` is verified in Python to compute the target matrix and use only topology-legal spoke gates.
   - By Theorem S-1 of `star_permutation_cnot.md` (and Stage 5's explicit conjugation-orbit verification tying each fixture target matrix to its exact class of size `orbit_size`), these 19 costs give the exact optimal CNOT count of **every permutation matrix in `S_6`** on star `K_{1,5}` (all `720` permutations partitioned into `19` cost classes).
3. **20 additional exact LNN `n = 6` matrices:** 20 specific matrices on `P_6` (15 permutation matrices and 5 general matrices; targets and witnesses in `theorem_witnesses.json`) have their `cost − 1` bounds freshly proven `unsat_bound` (so `n6_lnn_unsat_count = 21` including reversal). Stage 4 runs **42 PDB queries in total**: 39 `n = 6` UNSAT proofs (`21` LNN + `18` star) plus **3 `n = 4` cross-check queries** (`2` UNSAT and `1` SAT), giving `pdb_unsat_proofs_total = 41` `unsat_bound` certificates and `pdb_total_queries = 42`.

### End-to-end cross-checks of the prover on brute-force-verifiable small cases

`verify_all.py` cross-checks three paradigms on small spaces where brute-force BFS gives exact ground truth:
- **Full-space BFS (`n = 3` and `n = 4`):** two independent Rust implementations (`hash_u64` and `rank_flat`) plus pure-Python BFS agree on all `168` (`n = 3`) and `20 160` (`n = 4`) states for both line and star, including exact distance histograms.
- **Z3 `QF_BV` SMT vs BFS (on `n = 4` shells, not `n = 3`):** for `12` matrices sampled from distance shells `d = 3, …, 8` on line and star at `n = 4`, Z3 returns `sat` at budget `d` (witness verified in Python and has length `d`) and `unsat` at budget `d − 1` — **24 shell Z3 queries** (Stage 3 has `46` Z3 queries total: 24 shell + 10 leaf-transposition + 12 remote-CX). Z3 leaf-transposition queries at `n = 4..8` and remote-CX queries add independent SMT checks on larger wires.
- **PDB bounded A* vs Python BFS (on `n = 4`):** Stage 4 runs `pdb_exact_prover` at `n = 4` on `P_4` reversal (`unsat` at bound `14`, matching exact BFS distance `15`), star `K_{1,3}` diameter extremal matrix (`unsat` at bound `10`, matching exact BFS distance `11`), and a line-`4` distance-6 matrix in SAT mode (`sat` at bound `6` with a 6-gate witness verified in Python and equal to exact BFS distance `6`). This ensures operator orientation and conventions are consistent across BFS, bounded A*, and SMT.

---

## 6. Literature anchors and checked layers

> *Literature audit boundary:* items below are inherited from predecessor reading notes; independent bibliographic re-audit is pending (文献定位待 `runs/lit_theory/LITERATURE_REPORT.md` 补充, see `formal/README.md` §5). The proofs of P-1 through P-4 in §§3–4 are self-contained and depend on none of these external references.

1. J. Culberson, J. Schaeffer, *Pattern databases*, Computational Intelligence 14(3):318–334 (1998) — bibliographic record and abstract read.
2. *Disjoint pattern databases*, Artificial Intelligence, DOI `10.1016/S0004-3702(01)00092-3` — abstract read (max- vs sum-combination rule).
3. AlphaCNOT, arXiv:2604.13812 — title and abstract read via arXiv API (MCTS heuristic learning method).
4. SAT-based CNOT optimal synthesis (arXiv:2504.00634 index summary; related-work statement in Qin et al., *On the Complexity of Minimal CNOT Circuit Synthesis*, arXiv:2611.40889 — HTML text read on related work mentioning Shaik and van de Pol SAT encoding for exact CNOT gate count and depth). Distinction: we provide custom equivariant-PDB A* exhaustive certificates and cross-check with Z3 SMT on small cases.
