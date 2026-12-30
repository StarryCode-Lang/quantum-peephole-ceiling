# Theorem group S — Exact CNOT complexity of permutations on star topologies: conjugacy classification, complete optimal spectra for `n ≤ 6`, full-group diameters, and boundary separations

Status: general-n conjugacy symmetry, orbit counting, center-transposition cost, and monotonicity theorems **proved analytically**; exact finite-n optimal costs for all permutations on star `K_{1,n−1}` for `n ≤ 6` **proved and machine-certified** (full-space `GL(n,2)` BFS for `n ≤ 5`, exact PDB bounded-A* `unsat_bound` proofs plus independently verified witnesses for `n = 6`, cross-checked by Z3 SMT on small cases and leaf transpositions).

Identifiers: `S-1` (star conjugacy symmetry), `S-2` (orbit parametrization and orbit-count formula), `S-PERM` (exact star permutation cost tables for `n ≤ 6`), `S-DIAM5` (full `GL(n,2)` star diameter for `n ≤ 5`), `S-CENTER` (center-leaf transposition cost `3` and center-cycle upper bound `3(r−1)` for all `n`), `S-ISO` (permutation-set CNOT-step isolation).

---

## 0. Model and permutation matrix convention

On star graph `K_{1, N}` with `n = N + 1` wires (`n ≥ 2`), wire `0` is the **center** and wires `1, …, n−1` are **leaves**. Edges are `{0, i}` for `i = 1, …, n−1` and topology-legal CNOTs are `CX(0, i)` and `CX(i, 0)` for `i = 1, …, n−1` (`2(n−1)` generators). There are **no leaf–leaf CNOTs**.

For a permutation `π` of `{0, …, n−1}`, its permutation matrix `P_π` is defined by linear action on unit vectors `P_π e_j = e_{π(j)}` (`j`-th input basis vector mapped to output coordinate `π(j)`). Thus `(P_π)_{r, j} = 1` iff `r = π(j)`; row bitmasks satisfy `row_{π(j)}` having bit `j` set. This matches the chronological CNOT simulation convention (`verify_all.py` checks `P_π` directly against basis-vector simulation of witness circuits).

**Monotonicity in spare leaves (general `n`, trivial proof).** If `N' ≥ N`, then any legal circuit on star `K_{1, N}` (with spokes labeled by a subset of the spokes of `K_{1, N'}`) is also a legal circuit on star `K_{1, N'}` that leaves all extra leaf wires untouched (`row_l = e_l` for every extra leaf `l` and no gate touches spoke `(0,l)`). Hence for a fixed permutation supported on a subset of leaves (fixing extra leaves and fixing or moving center consistently), minimum CNOT cost is **monotone non-increasing** as spare leaf wires are added. Therefore exact costs for `K_{1, n−1}` are the costs with *zero* completely unused extra leaves (except leaves fixed within the specified permutation).

---

## 1. General-n conjugacy symmetry and orbit counting (`S-1`, `S-2`)

### Theorem `S-1` (star leaf-relabeling conjugacy symmetry, all `n` and all matrices)

Let `Q` be a permutation matrix representing a permutation `q` of wire labels that **fixes the center** (`q(0) = 0`). For every `M ∈ GL(n,2)`:

`s_{star}(Q M Q^{−1}) = s_{star}(M)` (where `Q^{−1} = Q^T` since `Q` is a permutation matrix).

In particular, for permutation matrices `P_π`, `Q P_π Q^{−1} = P_{q π q^{−1}}` (permutation conjugation, checkable on unit basis vectors: `Q P_π Q^{−1} e_{q(j)} = Q P_π e_j = Q e_{π(j)} = e_{q(π(j))}`). Hence `s_{star}(P_π)` depends only on the conjugacy class of `π` under the leaf permutation group `S_{n−1}` (the subgroup fixing center `0`).

**Proof.** Conjugation by an invertible matrix `Q` is a group automorphism of `GL(n,2)`. For a permutation matrix `Q` implementing `q` (`Q e_j = e_{q(j)}`), matrix entry formula `(Q A Q^{−1})_{i, j} = A_{q^{−1}(i), q^{−1}(j)}` moves the unique off-diagonal 1 of `e_{t,c}` from position `(t, c)` to position `(q(t), q(c))`. Hence `Q L_{c,t} Q^{−1} = I + e_{q(t), q(c)} = L_{q(c), q(t)}`, so conjugation maps generator `CX(c, t)` to generator `CX(q(c), q(t))`. Because `q(0) = 0`, if `{c, t}` is a spoke `{0, i}` then `{q(c), q(t)} = {0, q(i)}` is also a spoke and both directions remain allowed. So conjugation by `Q` permutes the generator set `Γ_star` bijectively, and maps any circuit `g_1, …, g_m` to a star-legal circuit of the same length `m` with operator `Q M Q^{−1}`. Applying the same with `Q^{−1}` gives equality of minimum lengths. ∎

### Theorem `S-2` (exact orbit parameterization and orbit count formula)

Under conjugation by `S_{n−1}` (permutations fixing `0`), two permutations `π, σ ∈ S_n` are conjugate if and only if they have the same pair

`( c_0(π), λ(π) )`,

where `c_0(π)` is the length of the cycle of `π` containing center `0` (`1 ≤ c_0 ≤ n`; `c_0 = 1` iff `π(0) = 0`, i.e. center fixed), and `λ(π)` is the **nonincreasing tuple of cycle lengths of the remaining leaf cycles** (a partition of `n − c_0`).

Consequently, the number of distinct optimal-cost classes among permutation matrices on star `K_{1, n−1}` is exactly

`O(n) = Σ_{r=1}^{n} p(n − r) = Σ_{k=0}^{n−1} p(k)`,

where `p(k)` is the integer partition number (`p(0) = 1`, and for `k ≥ 1` the number of unordered ways to write `k` as a sum of positive integers).

**Proof.** In any permutation group action by conjugation on `S_n` restricted to relabelings of leaf labels `1, …, n−1` (fixing label `0`):
- Forward necessity: if `σ = q π q^{−1}` with `q(0) = 0`, then cycle lengths of `σ` are a permutation of cycle lengths of `π`, and the cycle containing `q(0) = 0` in `σ` corresponds under relabeling `q` to the cycle containing `0` in `π`, so it has the same length `c_0`. The remaining cycles (all contained in leaves) are permuted by `q`, preserving their multiset of lengths `λ`.
- Reverse sufficiency: given two permutations with the same `c_0` and same sorted tuple `λ`, write cycle decompositions. Map the cycle containing `0` of `π` bijectively in cyclic order to the cycle containing `0` of `σ` (both contain `0`, map `0 ↦ 0`, then map the `c_0 − 1` leaves of that cycle in cyclic order to those of `σ`). This partial map on leaves is a bijection between subsets of equal size `c_0 − 1`. Since `λ` is equal, we can pair up cycles of equal lengths among the remaining leaf cycles arbitrarily and extend the leaf bijection cycle-by-cycle in cyclic order. The resulting leaf relabeling `q` (fixing `0`) satisfies `q π q^{−1} = σ`.
Number of pairs `(c_0, λ)` with `1 ≤ c_0 ≤ n` and `λ` a partition of `n − c_0` is `Σ_{r=1}^{n} p(n − r)` by summing over `r = c_0`. ∎

Evaluating `p(0..5) = 1, 1, 2, 3, 5, 7`:

| `n` (wires) | `O(n)` = `Σ_{k=0}^{n−1} p(k)` |
|---|---:|
| 2 | `p(0)+p(1) = 1+1 = 2` |
| 3 | `1+1+2 = 4` |
| 4 | `1+1+2+3 = 7` |
| 5 | `1+1+2+3+5 = 12` |
| 6 | `1+1+2+3+5+7 = 19` |

`verify_all.py` (Stage 5) independently enumerates all `n!` permutations for `n = 2..6` in Python, groups them by `(c_0, λ)`, and computes for each group the **explicit `S_{n−1}` conjugacy orbit** of its representative by applying `q π q^{−1}` for every one of the `(n−1)!` leaf permutations `q` (`(n−1)! ≤ 120`). It asserts that (a) this explicit group-action orbit equals the entire `(c_0, λ)` group as a set, (b) the orbits are pairwise disjoint with union equal to all of `S_n` and sum of sizes `2, 6, 24, 120, 720`, and (c) the orbit count is `2, 4, 7, 12, 19 = Σ_{k=0}^{n−1} p(k)`. (The standard closed orbit-size formula `|orbit| = binom(n−1, c_0−1)(c_0−1)! · (n−c_0)! / (∏_i λ_i · ∏_m m_λ!)`, with `m_λ` the multiplicities of repeated lengths in `λ`, agrees with these enumerated sizes.) For `n ≤ 5` it additionally verifies directly from full-`GL(n,2)` BFS distances that **every permutation in the orbit has the exact same CNOT cost**; for `n = 6` class-cost equality over each orbit follows from Theorem `S-1` (proved analytically above).

---

## 2. Theorem `S-PERM` (complete exact star permutation cost tables for `n ≤ 6`)

By Theorem `S-1`, exact CNOT cost on star is constant on each of the `O(n)` classes, so the tables below give the exact minimum CNOT count for **every permutation matrix in `S_n`** on `K_{1, n−1}`:

- For `n = 2, 3, 4, 5`, values are taken from **full `GL(n,2)` exhaustive BFS** (no orbit reduction needed to cover all permutations — every permutation matrix was directly enumerated in `GL(n,2)`), with all orbit members verified equal in cost.
- For `n = 6`, values are for one representative per `(c_0, λ)` class, with the class equality over all `720` permutations proved by Theorem `S-1` (and verified directly by explicit conjugation in Python). Each representative's cost `cost` is certified by (i) an explicit optimal CNOT circuit of length `cost` independently simulated in Python to produce the exact permutation matrix and use only spoke gates, and (ii) a fresh exhaustive bounded-A* `unsat_bound` certificate proving **no circuit of length `≤ cost − 1`** exists (using the PDB admissibility and bounded-A* theorems of `column_pdb_exactness.md`). The identity orbit (`c0=1, λ=(1,1,1,1,1)`) has cost `0` trivially.

### Table `S-PERM` — exact optimal CNOT costs on star `K_{1, n−1}`

Notation: `λ` written as list of leaf cycle lengths (omitting `1`-cycles is not done here — full partition of `n − c_0` listed).

#### `n = 4` (`K_{1,3}`, 7 classes, all from full `GL(4,2)` BFS; sum of orbit sizes = 24)

| `c0` (cycle length containing center) | `λ` (leaf cycle lengths) | exact CNOT cost | orbit size (number of permutations in `S_4` with this cost) |
|---|---|---|---:|
| 1 | `(1,1,1)` | 0 | 1 |
| 1 | `(2,1)` | 8 | 3 |
| 1 | `(3,)` | 10 | 2 |
| 2 | `(1,1)` | 3 | 3 |
| 2 | `(2,)` | 11 | 3 |
| 3 | `(1,)` | 6 | 6 |
| 4 | `()` | 9 | 6 |

Max over permutations: **`11`** attained by 3 permutations (class `c0=2, λ=(2,)`).

#### `n = 5` (`K_{1,4}`, 12 classes, all from full `GL(5,2)` BFS; sum of orbit sizes = 120)

| `c0` | `λ` | exact CNOT cost | orbit size |
|---|---|---|---:|
| 1 | `(1,1,1,1)` | 0 | 1 |
| 1 | `(2,1,1)` | 8 | 6 |
| 1 | `(2,2)` | 16 | 3 |
| 1 | `(3,1)` | 10 | 8 |
| 1 | `(4,)` | 15 | 6 |
| 2 | `(1,1,1)` | 3 | 4 |
| 2 | `(2,1)` | 11 | 12 |
| 2 | `(3,)` | 13 | 8 |
| 3 | `(1,1)` | 6 | 12 |
| 3 | `(2,)` | 14 | 12 |
| 4 | `(1,)` | 9 | 24 |
| 5 | `()` | 12 | 24 |

Max over permutations: **`16`** attained by 3 permutations (the 3 fixed-point-free involutions on the 4 leaves, class `c0=1, λ=(2,2)`).

#### `n = 6` (`K_{1,5}`, 19 classes; class costs proven optimal by witnesses + fresh `unsat_bound` certificates)

| `c0` | `λ` | exact CNOT cost | orbit size (computed by explicit conjugation action in verifier) |
|---|---|---|---:|
| 1 | `(1,1,1,1,1)` | 0 | 1 |
| 1 | `(2,1,1,1)` | 8 | 10 |
| 1 | `(2,2,1)` | 16 | 15 |
| 1 | `(3,1,1)` | 10 | 20 |
| 1 | `(3,2)` | 18 | 20 |
| 1 | `(4,1)` | 15 | 30 |
| 1 | `(5,)` | 18 | 24 |
| 2 | `(1,1,1,1)` | 3 | 5 |
| 2 | `(2,1,1)` | 11 | 30 |
| 2 | `(2,2)` | 19 | 15 |
| 2 | `(3,1)` | 13 | 40 |
| 2 | `(4,)` | 18 | 30 |
| 3 | `(1,1,1)` | 6 | 20 |
| 3 | `(2,1)` | 14 | 60 |
| 3 | `(3,)` | 16 | 40 |
| 4 | `(1,1)` | 9 | 60 |
| 4 | `(2,)` | 17 | 60 |
| 5 | `(1,)` | 12 | 120 |
| 6 | `()` | 15 | 120 |

The sum of the orbit sizes in the table is `720` (computed directly by conjugating representatives by all `120` leaf permutations in Python; `verify_all.py` recomputes these orbit sizes by explicit group action and asserts both the sizes and the sum `720`, and that all `720` permutations of `S_6` are partitioned by them into these `19` classes with identical verified cost). Max over permutations on star `K_{1,5}` is **`19`**, attained on class `c0 = 2, λ = (2,2)` of orbit size `15` (`5` choices for center's partner × `3` pairings of the remaining 4 leaves).

Hence the maximum optimal CNOT cost over permutation matrices `S_n` on star `K_{1,n−1}` is:

| `n` | 2 | 3 | 4 | 5 | 6 |
|---|---:|---:|---:|---:|---:|
| max permutation CNOT size on star | 3 | 8 | 11 | 16 | 19 |
| number of permutations attaining this maximum | 1 | 1 | 3 | 3 | 15 |

All numbers in the tables above (class costs, orbit sizes, sums `24, 120, 720`, `max_cost`, and `num_max` computed both by summing permutation costs directly and by summing orbit sizes of maximizer classes) are recomputed mechanically by `verify_all.py` Stage 5 from BFS `perm_dists` (`n ≤ 5`) and explicit group action + PDB `unsat_bound` certificates + verified witnesses (`n = 6`), and stored in `verification_summary.json` under `stages.star_orbits_and_perm_tables`.

---

## 3. Theorem `S-DIAM5` (full `GL(n,2)` star diameter for `n ≤ 5`)

From full `GL(n,2)` exhaustive BFS (two independent implementations agreeing 100% on histograms and extreme sets; `local_cert` verified):

| `n` | star graph | `|GL(n,2)|` | full star diameter `D_CNOT(K_{1,n−1})` | number of all-`GL(n,2)` diameter matrices | max over permutation matrices | permutation max equals full diameter? |
|---|---|---:|---:|---:|---:|---|
| 2 | `K_{1,1}` (`= P_2`) | 6 | 3 | 1 | 3 | yes |
| 3 | `K_{1,2}` (`= P_3` isomorphic) | 168 | 8 | 1 | 8 | yes |
| 4 | `K_{1,3}` | 20 160 | 11 | 7 | 11 | yes |
| 5 | `K_{1,4}` | 9 999 360 | 16 | 3 | 16 | yes (and the 3 diameter matrices in all of `GL(5,2)` ARE exactly the 3 leaf double transpositions) |

Exact full star distance histograms (`d = 0..D`):

- `n = 2`: `[1, 2, 2, 1]` (sum `6`).
- `n = 3`: `[1, 4, 10, 22, 44, 44, 36, 6, 1]` (sum `168`) — same as `P_3` because star `K_{1,2}` is isomorphic to path `P_3` (relabeling `0`↔center, `1,2` endpoints — good sanity check; note the unique diameter matrix under `star` labels is leaf transposition `swap(1,2)` with row bitmasks `[1,4,2]`, which corresponds to reversal after identifying endpoint order — consistent).
- `n = 4`: `[1, 6, 24, 89, 306, 876, 2102, 4044, 5918, 5660, 1127, 7]` (sum `20 160`).
- `n = 5`: `[1, 8, 44, 228, 1110, 4912, 19776, 71404, 230138, 642276, 1509528, 2747172, 3355240, 1349940, 66928, 652, 3]` (sum `9 999 360`).

The 3 diameter matrices of `GL(5,2)` on star have row bitmasks `[1, 4, 2, 16, 8]`, `[1, 8, 16, 2, 4]`, `[1, 16, 8, 4, 2]`, and the 7 diameter matrices on `n = 4` are listed explicitly in `verification_summary.json` (`extremes_rows`).

**Boundary for `n = 6` on star:** we prove `D_CNOT(K_{1,5}) ≥ 19` (witnessed by permutation matrices of class `c0 = 2, λ = (2,2)` of exact cost 19), and that maximum permutation cost on `K_{1,5}` is exactly `19`. We do **not** claim `D_CNOT(K_{1,5}) = 19` for all of `GL(6,2)` (we did not exhaust all `|GL(6,2)| = 20 158 709 760 ≈ 2.016 × 10¹⁰` matrices; heuristic exploration on 40 random matrices found exact costs all `≤ 16`, which is context only, not a proof).

---

## 4. General-n center-transposition and center-cycle bounds (`S-CENTER`)

**Theorem `S-CENTER-1`.** On star `K_{1,n−1}` for every `n ≥ 2` and every leaf `i`, the wire transposition `SWAP(0, i)` (permutation matrix swapping `0` and `i` and fixing all other wires) has exact CNOT size **`3`** (and for any edge `{u,v}` of an undirected connected graph `G`, swapping the contents of wires `u` and `v` via CNOTs along that edge has exact cost `3` — standard `SWAP = 3` CNOT identity).

**Proof.** Upper bound: chronological gates `CX(0,i), CX(i,0), CX(0,i)` compute row swap, as proved in Lemma 0.1 of `lnn_diameter_reversal.md`. Lower bound (`≥ 3`):
- `0` gates give identity (`≠` swap).
- `1` gate gives a matrix with a row of Hamming weight 2 (`row_t = e_t + e_c`), whereas a transposition permutation matrix has every row of weight `1`. Not reachable in 1 gate.
- `2` gates with distinct gates `(g_1` first, `g_2` second): let `M` be operator after applying them to `I_n`. We show every row of `M` has weight 1 fails (at least one row has weight 2), unless the 2 gates are equal (which gives identity `I`, not a transposition). On star all gates touch center `0`; take the two distinct spoke gates. Subcases up to relabeling of leaves:
  (a) Same leaf `i` (opposite directions `(0,i)` then `(i,0)`): compute rows: after `CX(0,i)`: `row_0 = e_0`, `row_i = e_i + e_0`; after `CX(i,0)` (control `i`, target `0`): `row_0 ← row_0 ⊕ row_i = e_i` and `row_i` stays `e_i + e_0` (weight 2!). Not a permutation matrix.
  (b) Different leaves `i, j`: gates share only center `0`. If both are `CX(0, ·)` (control `0`, targets `i` and `j`): after `CX(0,i)` row `i` = `e_i + e_0`; second gate `CX(0,j)` updates `row_j` only (`row_0` unchanged because `j ≠ 0`), so row `i` remains `e_i + e_0` (weight 2). If both are `CX(·, 0)` (control leaf, target `0`): after `CX(i,0)` `row_0 = e_0 + e_i` (weight 2), and second gate `CX(j,0)` updates `row_0 ← row_0 ⊕ row_j` = `e_0 + e_i + e_j` (still weight 3 ≠ 1) — and row `0` had weight 2 after gate 1 and weight 3 after gate 2, never weight 1. If mixed directions on different leaves, say `CX(0,i)` then `CX(j,0)` (`j ≠ i`): after gate 1 `row_i = e_i + e_0` (weight 2), gate 2 modifies only `row_0` (`row_0` gets `row_j = e_j` added), leaving `row_i` unchanged with weight 2. So in all 2-gate cases some row has weight ≥ 2. Therefore `s ≥ 3`. ∎

**Proposition `S-CENTER-2` (general-n upper bound for cycles containing center).** On star `K_{1,n−1}`, any permutation `π` whose cycle structure consists of a single cycle of length `r` (`2 ≤ r ≤ n`) containing center `0` and all other cycles being fixed points (leaf cycles of length 1) has CNOT size at most **`3(r − 1)`**.

**Proof.** Let `π = (0 v_1 v_2 ⋯ v_{r−1})` denote the permutation mapping `0 ↦ v_1`, `v_j ↦ v_{j+1}` for `1 ≤ j ≤ r−2`, `v_{r−1} ↦ 0`, and fixing all other wires (so `P_π e_j = e_{π(j)}`). For each `k ∈ {1, …, r−1}` let `S_{v_k} = CX(0, v_k), CX(v_k, 0), CX(0, v_k)` be the 3-CNOT spoke circuit. By the row trace of Lemma 0.1 its operator `M_k` is the transposition matrix of coordinates `0` and `v_k` on basis vectors: `M_k e_0 = e_{v_k}`, `M_k e_{v_k} = e_0`, and `M_k e_x = e_x` for all other `x`.

Concatenate these blocks **chronologically** in the order `k = 1, 2, …, r−1`, giving `3(r−1)` topology-legal spoke CNOTs. The total operator is `M = M_{r−1} ⋯ M_1` (basis vectors experience `M_1` first and `M_{r−1}` last). Track each basis vector:
- `e_0`: mapped by `M_1` to `e_{v_1}`, and fixed by every later `M_2, …, M_{r−1}` (none of them swaps `v_1` since the `v_k` are distinct and nonzero). So `M e_0 = e_{v_1}`.
- `e_{v_j}` for `1 ≤ j ≤ r−2`: fixed by `M_1, …, M_{j−1}`, mapped to `e_0` by `M_j`, then mapped to `e_{v_{j+1}}` by `M_{j+1}` (for `j ≤ r−2` there is a next block), and fixed by all remaining `M_{j+2}, …, M_{r−1}`. So `M e_{v_j} = e_{v_{j+1}}`.
- `e_{v_{r−1}}`: fixed by `M_1, …, M_{r−2}` and mapped to `e_0` by `M_{r−1}`. So `M e_{v_{r−1}} = e_0`.
- Every other basis vector `e_x` (`x ≠ 0, v_1, …, v_{r−1}`) is fixed by all blocks.

Thus `M e_j = e_{π(j)}` for every `j`, i.e. `M = P_π` exactly. This is an analytic construction valid for all `n` and all `2 ≤ r ≤ n`; `verify_all.py` independently verifies `2 604` such circuits via scalar basis-ket simulation (`sim_basis_scalar`) for all `n = 3..30` and `2 ≤ r ≤ n` (several vertex orders per cycle length). ∎

In our exact tables for `n ≤ 6`, every center-containing cycle with no non-trivial leaf cycles (`λ` all `1`s) achieved equality `s = 3(r−1)` (`3, 6, 9, 12, 15` for `r = 2, 3, 4, 5, 6`), and our BFS/PDB proofs show optimality for those finite `n`. We do **not** claim a proven general-`n` lower bound `3(r−1)` for all `n` here.

### Leaf transposition exact cost 8 (certified finite range and evidence)

For leaf transposition `SWAP(i, j)` (`i, j` distinct leaves, center `0` fixed):
- Exact cost **`8`** on star for `n = 3` (full BFS: unique diameter matrix of `K_{1,2}` is `swap(1,2)` with row bitmasks `[1, 4, 2]`, cost 8), and via **Z3 `QF_BV`** SAT at `k = 8` (with witness verified in Python) and **UNSAT at `k = 7`** for all star sizes `n = 4, 5, 6, 7, 8` (`verify_all.py` Stage 3, 10 Z3 queries total for leaf transpositions; wall times recorded in `verification_summary.json`).
- Constructive 8-gate circuit for `SWAP(i, j)` using only spokes `(0,i)` and `(0,j)` (hence giving exact upper bound `s_star(SWAP(i, j)) ≤ 8` for **all `n ≥ 3`** via spoke relabeling — independent of how many other leaves exist):
  Chronological sequence on `{0, i, j}` (center `0`, distinct leaves `i, j`):
  `[(0,i), (i,0), (j,0), (0,i), (0,j), (i,0), (j,0), (0,i)]`.

  Explicit step-by-step row trace on row bitmasks of the three wires `(0, i, j)` (bit `0` = `x_0`, bit `1` = `x_i`, bit `2` = `x_j`), starting from `[1, 2, 4]`:

  | step | gate `(c,t)` | resulting rows `[row_0, row_i, row_j]` (decimal bitmasks) |
  |---|---|---|
  | 0 | start | `[1, 2, 4]` |
  | 1 | `(0,i)` | `[1, 3, 4]` |
  | 2 | `(i,0)` | `[2, 3, 4]` |
  | 3 | `(j,0)` | `[6, 3, 4]` |
  | 4 | `(0,i)` | `[6, 5, 4]` |
  | 5 | `(0,j)` | `[6, 5, 2]` |
  | 6 | `(i,0)` | `[3, 5, 2]` |
  | 7 | `(j,0)` | `[1, 5, 2]` |
  | 8 | `(0,i)` | `[1, 4, 2]` |

  Final rows `[1, 4, 2]` mean `row_0 = e_0` (center unchanged), `row_i = e_j`, `row_j = e_i` — exact transposition of rows `i` and `j` with no other row touched. Since this block uses only spokes `(0,i)` and `(0,j)`, it is legal on **every** star containing leaves `i, j`, proving `s_star(SWAP(i,j)) ≤ 8` for all `n ≥ 3` analytically (and checked by `verify_all.py` for all leaf pairs up to `n = 30`).
- Lower bound `≥ 8` is machine-certified for `3 ≤ n ≤ 8` (`n = 3` full BFS, `4 ≤ n ≤ 8` Z3 UNSAT at 7 with SAT at 8 witnesses verified); for `n > 8` lower bound `8` is not claimed as a proven general theorem here. Hence exact cost is `8` for all certified `3 ≤ n ≤ 8`, and for general `n ≥ 3` it is `≤ 8` (with lower bound `≥ 8` proved only for `3 ≤ n ≤ 8` here).

### Explicitly labeled open conjecture (NOT a proved theorem — kept separate to avoid overclaim)

Empirically across all exact classes for `n ≤ 6`, star permutation cost obeyed an **additive decomposition over disjoint cycles**: center-containing cycle of length `c0` contributed `3(c0−1)` (for `c0 ≥ 2`, and `0` for `c0 = 1`), and each leaf cycle of length `l` contributed a function `f(l)` independent of the other cycles, with observed exact `f(2) = 8`, `f(3) = 10`, `f(4) = 15`, `f(5) = 18`. `verify_all.py` Stage 5 checks this identity on every exact class for `n = 2..6` (`additive_pattern_holds_on_exact_classes = True` in `verification_summary.json`). We state this **only as a conjecture for general `n`** (and even for `n ≥ 7` we have no lower bound `≥ 10` for pure leaf 3-cycles): pure-leaf cycle costs `f(l)` for `l ≥ 6` (or general `n`) and additivity across disjoint cycles sharing center bus `0` remain unproven general-`n` questions. We do **not** include additivity as a proved theorem.

---

## 5. Structural boundary results and counterexamples

### 5.1 Center position matters: ordinary cycle type is NOT an invariant (`C-S1`)

On star `K_{1, n−1}` for `n ≥ 3`, permutation `π_a = (0 1)` (transposition involving center) and `π_b = (1 2)` (transposition of two leaves, `π_b` = identity on center and on leaves `3..n−1`) have the **same ordinary cycle type** on `{0, …, n−1}` (one 2-cycle and `n−2` fixed points), yet their exact CNOT costs are strictly different:

- `s_star((0 1)) = 3` for **all `n ≥ 2`** (Theorem `S-CENTER-1`).
- `s_star((1 2)) = 8` for `3 ≤ n ≤ 8` (full BFS for `n = 3`, Z3 UNSAT/SAT certificates for `n = 4..8`, and explicit upper bound `8` for all `n`).

In particular for all `n` where both are certified, `3 ≠ 8` (`s_star((1 2)) > s_star((0 1))` for `n ≥ 3`). Conjugating `(1 2)` by the transposition `(0 1)` (a permutation of wires that **moves center 0**) maps `(1 2)` to `(0 2)` (a center-leaf swap of cost 3), proving `s_star` is **not** invariant under full `S_n` conjugation — only under the leaf subgroup `S_{n−1}` fixing center. This is the exact reason Theorem `S-1` assumes `q(0) = 0`.

### 5.2 CNOT-step isolation of permutation matrices (`S-ISO`, all `n`)

**Lemma S-ISO.** For any permutation matrix `P` and any non-identity CNOT matrix `L_{c,t}` (`c ≠ t`), the product `L_{c,t} P` is **not** a permutation matrix. Consequently, in the CNOT Cayley graph of `GL(n,2)`, **no two distinct permutation matrices are adjacent** (every edge incident to a permutation matrix leads outside the permutation subgroup).

**Proof.** Rows of `P` are distinct unit vectors `e_{p(r)}` with `p(r) ≠ p(c)` for `r ≠ c` (in particular rows `t` and `c` of `P` are distinct unit vectors since `t ≠ c`). Applying gate `CX(c, t)` sets `row_t ← row_t(P) ⊕ row_c(P)`, which is the sum of two **distinct** unit basis vectors and therefore has Hamming weight exactly `2`. A permutation matrix has every row of Hamming weight `1`. ∎

**Consequence (structural separation between raw CNOT optima and transposition-concatenation models).** Because permutation matrices form an independent (in fact edge-free) set in the raw CNOT Cayley graph, every CNOT circuit transforming one permutation matrix into another must pass through non-permutation linear operators. Concatenating independently optimized transposition circuits never shares such intermediate linear-mixing structure. Quantitatively on star (with exact proof scope separated by range):

- **Exact minimum cost `10` for a leaf 3-cycle (certified range `4 ≤ n ≤ 6`):** the 3-cycle permutation `π` with `π(1) = 2, π(2) = 3, π(3) = 1` fixing all other wires has exact optimal CNOT cost `10` on star for `n = 4` (class `(c0=1, λ=(3,))`, full `GL(4,2)` BFS), `n = 5` (class `(c0=1, λ=(3,1))`, full `GL(5,2)` BFS, orbit size 8 — which includes `(1 2 3)` itself since leaf 4 is fixed), and `n = 6` (class `(c0=1, λ=(3,1,1))`, 10-gate witness verified in Python + fresh PDB `unsat_bound` at bound `9` + `S-1` conjugacy).
- **Explicit 10-gate general-`n` 3-cycle block:** for every `n ≥ 4`, the 10-gate circuit on spokes `(0,1), (0,2), (0,3)` alone,
  `B3 = [(0,2), (3,0), (0,1), (2,0), (0,3), (1,0), (0,2), (3,0), (0,1), (2,0)]`,
  realizes the permutation `π(1)=2, π(2)=3, π(3)=1` with center `0` and all leaves `4..n−1` fixed. Since it touches only 4 wires on star spokes, embedding it proves `s_star((1 2 3)) ≤ 10` for **all `n ≥ 4`** analytically; `verify_all.py` verifies `B3` by scalar basis-ket simulation for every `n = 4..30`. (We do **not** claim here that `10` is the exact minimum for `n ≥ 7`; extra leaves could conceivably shorten the circuit, and only the `≤ 10` upper bound is proved for `n ≥ 7`.)
- **Separation from two-leaf-transposition concatenation (`4 ≤ n ≤ 8`):** any concatenation of an independently synthesized leaf transposition circuit on `{1,2}` and one on `{2,3}` (or any two leaf transpositions whose product is a 3-cycle on leaves `1,2,3`) requires at least `8 + 8 = 16` CNOTs on stars with `4 ≤ n ≤ 8` wires, because each individual leaf transposition has machine-certified minimum CNOT size `8` on that entire range (`n=3` BFS; `4 ≤ n ≤ 8` Z3 UNSAT at 7).
  - For **`4 ≤ n ≤ 8`** wires, the explicit 10-gate circuit `B3` beats **every** such two-leaf-transposition concatenation by at least `16 − 10 = 6` CNOT gates (at least 37.5% fewer gates than `16`). This statement needs only the `≤ 10` upper bound (proved for all `n ≥ 4`) and the `≥ 8` transposition lower bounds (proved for `n ≤ 8`), both machine-certified in `verify_all.py`.
  - For **`4 ≤ n ≤ 6`** wires, the cost `10` is moreover the **proven exact global minimum** over all CNOT circuits on the star. This gives a machine-certified instance of the "intermediate CNOT fusion" phenomenon (Bosco et al., arXiv:2610.37045 — citation from predecessor's PDF read; see `formal/README.md` §5 literature boundary note).

### 5.3 Global phase vs exact equality on CNOT circuits

By Lemma 0.2 of `lnn_diameter_reversal.md`, for pure CNOT circuits `U_1 ≃ U_2` (equal up to global phase) is equivalent to exact unitary equality `U_1 = U_2`, and any two CNOT gates satisfying `UV = λ VU` satisfy `λ = 1`. Therefore `PC-1`/`PC-2` projective adjacent swaps on pure CNOT listings coincide with strict commutation swaps, and global-phase phases do not enlarge the reachable class of CNOT permutations in cost-neutral trace rewriting — reinforcing that our topology-constrained CNOT size diameter is a genuinely different mathematical problem from projective trace-monoid equivalence.

---

## 6. Literature comparison for star results

> *Literature audit boundary:* bibliographic identifiers and page/theorem read claims below are inherited from the predecessor agent's reading notes and were not independently re-audited by `verify_all.py` (which is a mathematical verifier, not a bibliographic checker). 文献定位待 `runs/lit_theory/LITERATURE_REPORT.md` 补充 (see `formal/README.md` §5 for exact pending-audit scope, especially for 2026 preprint identifiers). None of the proofs in this file depend on external literature.

1. **D. L. Bosco, J. Cossio, S. Faro, F. P. Marino, G. Messina, C. Piazza, G. Serra, arXiv:2610.37045 (2026).** Read PDF abstract and Theorem 3.1 (distance-`d` transposition length `≤ 6d − 4` for `d > 1`, Global Transpositions weighted transposition path model, and qualitative "intermediate CNOT fusion" examples). *Difference:* Theorem 3.1 gives a general **upper bound** for transpositions (`6d − 4`); for `d = 2` on a shortest path (which covers leaf–leaf distance 2 via star center) it gives `8`, matching our certified exact optimum 8 for star leaf transpositions on `3 ≤ n ≤ 8`. Our new results are **exact optimality** values for all cycle types of permutations on star up to `n = 6` (including 3-cycles of cost 10 which are strictly subadditive w.r.t. `6d−4` transposition concatenations), exact `GL(n,2)` star diameters up to `n = 5`, and the exact conjugacy symmetry and orbit count theorems.
2. **Kutin, Moulton, Smithline, arXiv:quant-ph/0701194 (2007).** Theorem 6.1 gives general permutations on LNN in size `≤ 3 binom(n,2)` via adjacent 3-CNOT swaps. Their work does not treat star topology CNOT size or exact permutation cost spectra; ours supplies exact star permutation costs for all `S_n` (`n ≤ 6`).
3. **Kissinger & Meijer-van de Griend, arXiv:1904.00633 (2019).** Steiner-tree heuristic synthesis on general graphs (read §2–§4). No exact optimal star cost classification for permutations; ours is exact and complete for small `n`.
4. **Wu et al., arXiv:1910.14478 / Phys. Rev. Research 5, 013065 (2023).** General connected-graph asymptotic size upper `<2n²` and lower `Ω(n²/log Δ)` (Theorems 3, 4 read). For star graphs their counting lower bound degrades with `log Δ = log(n−1)`; our exact small-n results and linear-algebraic conjugacy/cut-rank theorems complement those asymptotic bounds without claiming to improve their asymptotic `2n²` construction.
