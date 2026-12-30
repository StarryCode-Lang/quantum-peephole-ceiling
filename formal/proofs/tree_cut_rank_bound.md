# Theorem group TR — Directional cut-rank lower bounds for CNOT synthesis on trees, general independent-set cut bounds, and exact boundary on adjacent cuts

Status: **proved** (elementary linear algebra over `F_2`, valid for all `n` and all listed topologies). Machine-verified with **zero violations** exhaustively on all matrices of `GL(n,2)` for `n ≤ 5` on both path and star topologies (`10,019,694` matrices per topology summed over `n = 2..5`, i.e. `20,039,388` matrix–topology pairs checked exhaustively by `full_bfs_rank.rs`), plus sampled checks on all `16` labeled `n = 4` trees and on random circuits over random general graphs for the independent-set cut bound.

Identifiers: `TR-1` (per-edge directional bound), `TR-2` (tree aggregate lower bound), `TR-G` (general cut-family bound under an edge-crossing disjointness premise, with `TR-GI` for independent sets).

---

## 1. Model and notation

Let `G = (V, E)` be an undirected coupling graph on vertex set `V = {0, …, n−1}`. Topology-legal gates are `CX(c, t)` for `{c, t} ∈ E(G)`, updating row bitmasks by `row_t ← row_t ⊕ row_c` (left-multiplication by `L_{c,t} = I + e_{t,c}`).

A CNOT circuit computing `M` from `I_n` is a chronological sequence `g_1, …, g_m` whose operator product is `M = L_{g_m} ⋯ L_{g_1}`. Its CNOT size is `m`. Minimum size is `s_G(M)` (see `lnn_diameter_reversal.md` Lemma 0.1). For lower bounds it is equally convenient to count gates in the **time-reversed reduction sequence** that starts at `M` and reduces to `I_n`: a sequence of row updates reducing `M` to `I_n` has exactly the same multiset of gates `(c, t)` (and hence the same per-edge, per-orientation counts) as the reverse chronological circuit building `M` from `I_n`. All counting below refers to gates `(c, t)` (control `c`, target `t`).

For a bipartition cut `C = (A, B)` of `V` (`A ⊔ B = V`, `a = |A|`, `b = |B|`, `a + b = n`), write `M` in block form (rows and columns reordered to put `A` before `B`) as

```
M = [ W   X ]      W: a × a,  X: a × b
    [ Y   Z ]      Y: b × a,  Z: b × b.
```

An oriented gate `CX(c, t)` is said to **cross cut `C` in direction `A → B`** if `c ∈ A, t ∈ B` (target `t ∈ B`, control `c ∈ A`), and in direction `B → A` if `c ∈ B, t ∈ A`. A gate whose endpoints are both in `A` or both in `B` does **not** cross the cut.

---

## 2. Linear-algebraic lemmas over `F_2`

**Lemma R1 (rank bound under a row addition).** Let `R` be an `r × s` matrix over `F_2` and let `R'` be obtained by replacing one row `row_t` by `row_t ⊕ v` for some vector `v` of length `s`. Then `|rk(R') − rk(R)| ≤ 1`.

**Proof.** Every row of `R'` is a linear combination of rows of `R` and `v`: unchanged rows are in `rowspace(R)` and the modified row is `row_t ⊕ v ∈ rowspace(R) + span{v}`. Hence `dim(rowspace(R')) ≤ dim(rowspace(R)) + 1`, i.e. `rk(R') ≤ rk(R) + 1`. Applying the same operation again restores `R` from `R'` (since `v ⊕ v = 0`), giving `rk(R) ≤ rk(R') + 1`. ∎

**Lemma R2 (intra-block row operations preserve block rank).** If a matrix block `W` is modified by replacing one of its rows by a sum of two rows **both belonging to `W`**, then `rowspace(W)` is unchanged and `rk(W)` is unchanged. Proof: the row operation is its own inverse over `F_2`. ∎

**Lemma R3 (exact activity table for `rk(W)` and `rk(Z)` on a single cut).** For a fixed cut `(A, B)` and an oriented topology-legal CNOT gate `g`, consider which rows of `M` are modified:

| Gate type | Submatrix rows modified | Effect on `rk(W)` | Effect on `rk(Z)` |
|---|---|---|---|
| Both `c, t ∈ A` (internal to `A`) | `row_t` of `W` (and of `X`) gets row `c` of `W` (of `X`) added | `0` change (Lemma R2 on `W`) | `0` change (rows `B` untouched) |
| Both `c, t ∈ B` (internal to `B`) | `row_t` of `Z` (and of `Y`) gets row `c` of `Z` (of `Y`) added | `0` change (rows `A` untouched) | `0` change (Lemma R2 on `Z`) |
| `c ∈ A, t ∈ B` (crosses `A → B`) | `row_t` of `Z` gets vector `row_c` restricted to columns `B` added | `0` change (`W` rows untouched) | `≤ 1` in absolute value (Lemma R1) |
| `c ∈ B, t ∈ A` (crosses `B → A`) | `row_t` of `W` gets vector `row_c` restricted to columns `A` added | `≤ 1` in absolute value (Lemma R1) | `0` change (`Z` rows untouched) |

In particular: **`rk(W)` can change ONLY on CNOT gates that cross the cut in direction `B → A`**, and **`rk(Z)` can change ONLY on CNOT gates that cross the cut in direction `A → B`**. Gates on topology edges that do **not** cross the cut fall into the first two rows of the table and change neither `rk(W)` nor `rk(Z)`.

Proof: immediate from which rows are modified and Lemmas R1–R2. ∎

---

## 3. Tree topology bounds (`TR-1`, `TR-2`)

Let `T` be a tree on `n` vertices. For each edge `e ∈ E(T)`, removing `e` from `T` disconnects `T` into two connected components. Denote them by `A_e` and `B_e` with cardinalities `a_e, b_e`. Crucially, **every other edge of `T` has both endpoints inside `A_e` or both inside `B_e`** (otherwise an edge other than `e` would connect the two components of `T \ e`, creating a cycle). Hence for tree topology `T`, gates internal to `A_e` or `B_e` are precisely the gates on edges other than `e`.

For an edge `e`, write `W_e, Z_e` for the diagonal blocks of `M` with respect to `(A_e, B_e)` and let `N_{A→B}(e)` and `N_{B→A}(e)` denote the numbers of gates on edge `e` of the two crossing orientations.

**Theorem `TR-1`.** For every tree `T`, every `M ∈ GL(n,2)`, and every edge `e` of `T`,

`N_{B→A}(e) ≥ |rk(W_e(M)) − a_e|`,  `N_{A→B}(e) ≥ |rk(Z_e(M)) − b_e|`.

**Proof.** Consider any reduction circuit from initial matrix `M` to `I_n`. Initially `rk(W) = rk(W_e(M))` and finally at `I_n` it equals `rk(W_e(I_n)) = a_e`. By Lemma R3, `rk(W)` changes **only** on `B → A` gates on edge `e` (gates not on edge `e` are internal to `A_e` or `B_e` in tree `T`, and `B → A` vs `A → B` crossing gates on edge `e` match the two crossing rows of the table), and each such gate changes `rk(W)` by at most `1`. Summing at most `N_{B→A}(e)` increments in `{−1,0,1}` gives `|a_e − rk(W_e(M))| ≤ N_{B→A}(e)`. The bound for `Z` is identical with `A` and `B` swapped. ∎

**Theorem `TR-2` (tree CNOT size lower bound).** For every tree `T` on `n` wires and every `M ∈ GL(n,2)`,

```
s_T(M) ≥ LB_tree(T, M) := Σ_{e ∈ E(T)} ( |rk(W_e(M)) − |A_e|| + |rk(Z_e(M)) − |B_e|| ).
```

**Proof.** Every CNOT gate on `T` lies on a unique edge `e` and is either an `A_e → B_e` or a `B_e → A_e` gate on `e`, so total gate count is `Σ_e (N_{A→B}(e) + N_{B→A}(e))`. Applying Theorem `TR-1` edge by edge and summing proves `s_T(M) ≥ LB_tree(T, M)`. ∎

**Corollary `TR-2b` (evaluation on a path and exact reversal value).** On the line `P_n` with edges `{k−1, k}` for `k = 1, …, n−1` (`k` vertices `0, …, k−1` on the left side), `A_e = {0, …, k−1}` (`a_e = k`) and `B_e = {k, …, n−1}` (`b_e = n−k`), so `W_e` is the `k × k` leading principal submatrix and `Z_e` the `(n−k) × (n−k)` trailing principal submatrix. For the reversal matrix `R_n`, `W_e` has rank `0` for `k ≤ ⌊n/2⌋` and `Z_e` has rank `max(0, n − 2k)`, and by left–right symmetry

`|rk(W_e(R_n)) − k| + |rk(Z_e(R_n)) − (n−k)| = 2 min(k, n − k)` for every `k = 1, …, n−1`.

Summing over `k` gives

`LB_tree(P_n, R_n) = Σ_{k=1}^{n−1} 2 min(k, n − k) = 2 ⌊n²/4⌋`  (since `Σ_{k=1}^{n−1} min(k, n−k) = ⌊n²/4⌋`).

Proof of `2 min(k, n−k)` term: for `1 ≤ k ≤ n/2`, `W` is zero matrix (`row r` for `r < k` has its 1 at column `n−1−r ≥ n−k ≥ k`, outside `A`), and `Z` has entry 1 at `(r, c)` (`r, c ≥ k`) iff `r + c = n − 1` iff `r ∈ [k, n−1−k]`, giving exactly `max(0, n−1−k − k + 1) = max(0, n − 2k)` nonzeros in distinct rows/columns, so `rk(Z) = max(0, n − 2k)`. Hence `LB` term is `k + |(n − 2k) − (n−k)| = k + k = 2k = 2 min(k, n−k)`. For `k > n/2` the term is `2(n−k)` by symmetry (`min(k, n−k) = n−k`). Identity `Σ min = ⌊n²/4⌋` follows by splitting `k ≤ ⌊n/2⌋` and `k ≥ ⌈n/2⌉` and summing arithmetic progressions (checked directly for `n = 2..60` in Python as well). ∎

### Honest strength assessment of `TR-2` on reversal

`LB_tree(P_n, R_n) = 2⌊n²/4⌋ ≈ n²/2` is **weaker** than KMS's reversal size lower bound `≈ n²/2 + n` (KMS Theorem 5.3 adds a first-gate parity refinement per cut). Pure rank-cut potentials cannot exceed `~n²/2` on LNN reversal because each cut potential can drop by at most `2 min(k, n−k)` from identity to `R_n`, and each gate charges only one cut. The value of `TR-1`/`TR-2` is an exact, closed-form linear-algebraic bound valid **simultaneously for every tree topology and every matrix `M`**, with an elementary 1-page proof and exhaustive group-wide machine verification.

---

## 4. General graphs: cut-family disjointness condition (`TR-G`) and independent-set cuts (`TR-GI`)

The tree proof uses two facts about `(A_e, B_e)`: (i) Lemma R3 holds for **any** cut of **any** graph, and (ii) gates on edges other than `e` never cross cut `e`. Fact (ii) is what fails on graphs with cycles. We can state the exact graph-theoretic premise that makes a sum of cut bounds valid on **any** graph:

**Theorem `TR-G` (valid cut-family lower bound for arbitrary topology graphs).** Let `G = (V, E)` be **any** undirected graph and let `C_1, …, C_k` be a family of vertex bipartitions `C_j = (A_j, B_j)` (arbitrary subsets `A_j ⊆ V`, `B_j = V \ A_j`) satisfying the **non-overlap premise**:

> **(D)** Every edge `e ∈ E(G)` has endpoints crossing `(A_j, B_j)` for **at most one** index `j` (i.e. no topology edge `e` straddles two different cuts in the family).

Then for every `M ∈ GL(n,2)` and every CNOT circuit on `G` computing `M`,

`s_G(M) ≥ Σ_{j=1}^{k} ( |rk(W_j(M)) − |A_j|| + |rk(Z_j(M)) − |B_j|| )`.

**Proof.** Lemma R3 applies to each cut `C_j` of `G` independently: `rk(W_j)` can change only on CNOT gates **whose topology edge straddles cut `C_j`** with direction `B_j → A_j` (each changing `rk(W_j)` by at most 1), and `rk(Z_j)` can change only on CNOT gates whose topology edge straddles `C_j` in direction `A_j → B_j`. By premise (D), each physical topology edge `e` of `G` straddles at most one cut `C_j`. Therefore no physical CNOT gate in the circuit is counted as a crossing gate for **two different indices `j`** in the sum: for each cut `j` the required number of `A_j → B_j` (resp. `B_j → A_j`) gates is a lower bound on the number of circuit gates lying on edges that straddle `C_j` in that direction, and these gate sets are pairwise disjoint across `j = 1, …, k` by (D). Summing over `j` yields a lower bound on total circuit length. ∎

For tree topology `T`, the `n−1` fundamental tree cuts satisfy (D) because each tree edge `e` straddles exactly its own fundamental cut `e` and no other (deleting a different tree edge `e'` leaves `e` inside one component). So Theorem `TR-2` is a direct corollary of Theorem `TR-G`.

**Corollary `TR-GI` (independent-set isolating cuts on any graph).** Let `S ⊆ V(G)` be an **independent set** of vertices in an arbitrary graph `G` (no two vertices of `S` are adjacent in `G`). For each `u ∈ S`, let `C_u = ({u}, V \ {u})` be the cut isolating vertex `u`, with `1 × 1` block `W_u = [M_{u,u}]` and `(n−1) × (n−1)` block `Z_u` obtained from `M` by deleting row `u` and column `u`. Since `rk(W_u) = M_{u,u} ∈ {0, 1}`, we have `|rk(W_u) − 1| = 1 − M_{u,u}` (as ordinary integers), so the lower bound is:

```
s_G(M) ≥ Σ_{u ∈ S} ( (1 − M_{u,u}) + |rk(Z_u(M)) − (n−1)| ).
```

**Proof.** Premise (D) holds for `{C_u : u ∈ S}`: an edge `{a,b}` of `G` straddles cut `C_u = ({u}, V\{u})` iff exactly one of `a, b` equals `u` (i.e. `u ∈ {a, b}`). If an edge `{a,b}` straddled both `C_u` and `C_w` for distinct `u, w ∈ S`, then `{u, w} ⊆ {a, b}` forcing `{a,b} = {u,w}`, so `u` and `w` would be adjacent in `G` — contradicting independence of `S`. Apply Theorem `TR-G` and note `W_u` is the `1×1` entry `M_{u,u}`. ∎

This gives a genuine non-tree lower bound: on a ring `C_n` or a general hardware coupling graph, taking `S` to be a maximum independent set yields a valid linear-algebraic CNOT lower bound.

---

## 5. Boundary counterexample: independence / non-overlap premise (D) cannot be dropped

**Counterexample C-TR.** On the 4-cycle `C_4` with edges `{0,1}, {1,2}, {2,3}, {3,0}`, choose `S = {1, 2}` — **two adjacent vertices, not an independent set**. The three-CNOT circuit

`CX(1,2), CX(2,1), CX(1,2)` (chronological)

implements the SWAP of wires `1` and `2`, whose exact operator matrix has row bitmasks `[1, 4, 2, 8]` and CNOT size **3**. Evaluating Corollary `TR-GI`'s formula at `S = {1, 2}` gives:

- For `u = 1`: `M_{1,1} = 0`, so `1 − M_{1,1} = 1`; deleting row 1 and column 1 leaves `Z_1` on rows/columns `{0,2,3}` with row bitmasks (restricted to those 3 columns) `[1, 0, 4]` (`row 0` has `M_{0,0}=1`; `row 2` of `M` is `e_1` which is supported on column 1 removed from `Z_1`, so it contributes the zero row; `row 3` has `e_3` -> local bit at column index 2, i.e. bitmask `4`), whose rank is **2**. Term = `1 + |2 − 3| = 2`.
- For `u = 2`: symmetrically `M_{2,2} = 0` and `rk(Z_2) = 2`, giving term `2`.

Summing gives **`4 > 3`**, violating the target's minimum CNOT size `s_{C_4}(M) ≤ 3` (hence the formula is false at `S = {1,2}`). By contrast, for the **independent set** `S' = {0, 2}` on the same matrix `M`, `verify_all.py` computes the sum and verifies it is `≤ 3`. The mathematical cause of failure is explicit: topology edge `{1,2}` crosses **both** cut `C_1 = ({1}, {0,2,3})` and cut `C_2 = ({2}, {0,1,3})`, so the three gates on edge `{1,2}` are counted as crossing gates for **both** cuts in the sum (double counting). Premise (D) is sharp.

---

## 6. Machine verification summary and reproducible checks

- `full_bfs_rank.rs` checks `LB_tree(T, M) ≤ d_BFS(M)` for **every matrix in `GL(n,2)`** for `n = 2, 3, 4, 5` on both `P_n` and star `K_{1,n−1}`: `10,019,694` states summed over `n = 2..5` per topology × 2 topologies = `20,039,388` matrix–topology pairs checked exhaustively. Observed `cut_rank_lb_violations = 0` on all 8 full-group runs. (Separately, across both Rust BFS implementations, total state visits including both topologies are `40,078,776`, recorded as `total_states_checked_across_both_implementations` in `verification_summary.json`.)
- `verify_all.py` independently implements `rank` over `F_2` and `LB_tree` and `LB_indep(S)` in pure Python (no Rust code shared), checks:
  - exact closed form `LB_tree(P_n, R_n) == 2*floor(n*n/4)` for all `n = 2..60`;
  - `TR-2` soundness on **all `16` labeled trees on `n = 4` vertices**: for each labeled tree `T`, `verify_all.py` runs pure-Python BFS over all `20 160` matrices of `GL(4,2)` to obtain exact distances `d_T(M)` and checks `LB_tree(T, M) ≤ d_T(M)` on the deterministic stride-20 sample `sorted_states[::20]` of size **`1 008`** matrices per tree (**`16 128`** exact comparisons total across all 16 labeled tree topologies; recorded as `lb_tree_sample_size_per_tree` and `lb_tree_vs_exact_bfs_comparisons` in JSON), while path and star canonical labelings are additionally verified **exhaustively** over all `20 160` matrices in Rust (`full_bfs_rank.rs`). By relabeling equivariance of `LB_tree` (`LB_tree(q T q^{−1}, Q M Q^{−1}) = LB_tree(T, M)` because simultaneous row-and-column permutation preserves ranks of corresponding principal subblocks and maps cuts bijectively, and relabeling edges maps topology-legal gates to topology-legal gates so `s_{qTq^{−1}}(Q M Q^{−1}) = s_T(M)`), exhaustive checks on one representative per isomorphism class of trees on 4 wires (path `P_4` and star `K_{1,3}` — all `16` labeled trees fall into these two isomorphism classes, since any tree on 4 labeled vertices is either a path on 4 vertices or a star with 3 leaves) imply the bound for all labeled trees of each class; the 16-tree Python checks verify all labeled embeddings directly on sampled targets;
  - `TR-GI` soundness on random graphs of sizes `n = 4, 5, 6` (`5` random graphs per `n`, `150` random CNOT circuits of lengths `1..40` per graph, all independent sets of each graph: `indep_set_cut_bound_random_checks` recorded in JSON) plus non-independent vs independent boundary comparison on `C_4`. Note these random-circuit checks test `LB(M) ≤ length(circuit producing M)`, which is necessary for soundness (a violation would falsify the theorem) though not a substitute for the analytic proof.
