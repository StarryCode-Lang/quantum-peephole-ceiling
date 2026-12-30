# Theorem group LNN-D — Exact CNOT gate-count diameter of `GL(n,2)` on a bidirectional line (`n ≤ 5`) and exact optimality of reversal at `n = 6`

Status: **proved** (general-n group/model lemmas and general-n upper-bound circuit cited to and independently machine-checked against KMS Theorem 5.1; finite-n exact optimality theorems proved by full-space Cayley-graph BFS with two independent implementations and an explicit local distance certificate, and by exact bounded-A* exhaustive proofs cross-checked with pure-Python circuit simulation and Z3 SMT).

Identifiers used here: `LNN-D5` (diameter and unique extremal matrix for `n=2,3,4,5`), `LNN-REV6` (exact minimum CNOT count of 6-wire reversal), `LNN-GEN-UB` (general-`n` reversal upper bound of size `n² − 1`, attribution: KMS Theorem 5.1).

---

## 0. Exact model and basic lemmas

### 0.1 Wire labels, linear operators, and CNOT action

Fix `n ≥ 2` and label wires by `V = {0, 1, …, n−1}`. Computational basis states are indexed by vectors `x = (x_0, …, x_{n−1})^T ∈ F_2^n`. A CNOT gate `CX(c, t)` with control `c`, target `t` (`c ≠ t`) acts on basis states by

`x_c ↦ x_c`, `x_t ↦ x_t ⊕ x_c`, and fixes all other coordinates.

Its permutation matrix over `F_2` is `L_{c,t} = I + e_{t,c}` (the matrix with a single extra 1 in row `t`, column `c`). Over complex numbers, its unitary matrix on `2^n` basis kets is the permutation matrix sending `|x⟩` to `|x ⊕ (x_c)e_t⟩`.

If we list a circuit chronologically as `g_1` (applied first), then `g_2`, …, then `g_m` (applied last), its action on state vectors is `x ↦ L_{g_m} ⋯ L_{g_2} L_{g_1} x`. Thus the binary matrix representing the circuit operator is

`M = L_{g_m} ⋯ L_{g_1} ∈ GL(n, 2)`.

**Row-update representation used by all verifiers.** Represent an `n × n` matrix over `F_2` by its `n` row bitmasks (`row_r` has bit `j` equal to `1` iff entry `(r, j)` is `1`). Applying `CX(c, t)` to the running operator matrix updates `row_t ← row_t ⊕ row_c` and leaves all other rows unchanged. Indeed, if the running operator is `M_cur`, then the new operator matrix is `L_{c,t} M_cur`, whose row `t` is `row_t(M_cur) ⊕ row_c(M_cur)` and whose other rows equal those of `M_cur`. Starting from `M_cur = I_n` and applying gates `g_1, …, g_m` chronologically in this way produces `L_{g_m} ⋯ L_{g_1}`. Independent Python verification in `verify_all.py` simulates basis vectors directly without using this row-bitmask update rule and checks that both give the identical matrix.

### 0.2 Topology-constrained gate sets and CNOT size

For an undirected coupling graph `G = (V, E)` with `|V| = n`, the **bidirectional CNOT gate set** is

`Γ_G = {CX(c, t) : {c, t} ∈ E(G), c ≠ t}`, of size `2|E(G)|`.

Physical justification of bidirectionality: if hardware natively executes only one direction on edge `{c,t}`, then `CX(c,t) = (H_c ⊗ H_t) CX(t,c) (H_c ⊗ H_t)`; modulo one-qubit gates (which are excluded from the CNOT-size metric), either orientation along an allowed edge is available without any two-qubit overhead. The contrast with **unidirectional** models is treated explicitly in §5.2 (Theorem U-1).

The CNOT **size** (gate count, not parallel depth) of a circuit is the number `m` of CNOT gates. For `M ∈ GL(n, 2)` define

`s_G(M) = min { m ≥ 0 : M = L_{g_m} ⋯ L_{g_1} for some g_1, …, g_m ∈ Γ_G }` (∞ if none exist),

and define the **worst-case CNOT diameter** `D_CNOT(G) = max_{M ∈ GL(n,2)} s_G(M)`. (When `Γ_G` generates `GL(n,2)`, this is finite.)

The **line (LNN) topology** is the path `P_n` with edges `{i, i+1}` for `i = 0, …, n−2`, with `|Γ_{P_n}| = 2(n−1)`. The **star topology** `K_{1,n−1}` has center `0` and leaves `1, …, n−1` with `n−1` edges.

The **reversal matrix** `R_n` is the permutation matrix reversing coordinates: `(R_n)_{i, n−1−i} = 1` and all other entries `0` (row bitmasks `row_i(R_n) = 2^{n−1−i}`).

### Lemma 0.1 (Cayley graph equivalence and group generation)

1. For connected undirected `G`, `Γ_G` generates all of `GL(n, 2)` by left multiplication. Consequently `s_G(M) < ∞` for every `M ∈ GL(n,2)`.
2. `s_G(M)` equals the shortest-path distance from `I_n` to `M` in the Cayley graph `Cay(GL(n,2), Γ_G)` with generators `Γ_G`. Because each `L_{c,t}` satisfies `L_{c,t}² = I`, every generator is an involution and this Cayley graph is undirected.

**Proof.** (1) For an edge `{u,v} ∈ E`, the three gates in chronological order `CX(u,v), CX(v,u), CX(u,v)` update the rows by:
- after gate 1: `row_v ← row_v + row_u`;
- after gate 2: `row_u ← row_u + row_v' = row_u + (row_v + row_u) = row_v`;
- after gate 3: `row_v ← row_v' + row_u' = (row_v + row_u) + row_v = row_u`.
Hence they realize the wire permutation transposing wires `u` and `v` (a `3`-CNOT adjacent SWAP). Since `G` is connected, edge transpositions generate all permutations `S_n` of rows. Conjugating a spoke row addition `CX(c, t)` by a wire permutation permutes control and target labels, so every unrestricted row addition `row_t += row_c` is realizable using only `Γ_G`. Elementary row additions together with row permutations synthesize every matrix in `GL(n,2)` by Gaussian elimination (no row scaling is needed over `F_2`).
(2) A circuit of length `m` from `I` to `M` is a walk of length `m` in the Cayley graph from `I` to `M` (vertices are matrices and applying gate `g` on the current operator multiplies on the left by `L_g`); conversely any walk of length `m` from `I` gives a circuit of `m` gates. Involutions give symmetric adjacency. ∎

### Lemma 0.2 (Projective equality collapses to exact equality on pure CNOT circuits)

Let `C_1, C_2` be CNOT-only circuits on `n` qubits with unitary matrices `U_1, U_2`. If `U_1 = e^{iθ} U_2` for some `θ ∈ R`, then `U_1 = U_2` and their binary permutation matrices are equal. In particular, on pure CNOT circuits global-phase-sound adjacent exchange (`PC-1` with `λ ≠ 0`) and strict commutation exchange coincide for gate-permutation soundness (i.e. there are no anticommuting CNOT pairs `UV = −VU`; every pair of CNOTs satisfying `UV = λVU` satisfies `λ = 1` and `UV = VU`).

**Proof.** Every pure CNOT unitary `U` is a permutation matrix `P_σ` of computational basis kets with all nonzero entries equal to `+1`. If `P_σ = e^{iθ} P_τ`, the supports (sets of nonzero positions per column) must coincide, so the permutations `σ = τ`; then comparing any entry gives `1 = e^{iθ}`, hence `U_1 = U_2` and the binary `F_2` matrices are equal. Similarly, for two CNOT matrices `A = P_α` and `B = P_β`, `AB = P_{α∘β}` and `BA = P_{β∘α}` are permutation matrices. If `AB = λ BA`, comparing column `j` gives `e_{α(β(j))} = λ e_{β(α(j))}` for every basis index `j`; two unit basis vectors are proportional iff they are equal with proportionality `λ = 1`. Thus `AB = λ BA` implies `AB = BA` (`λ = 1` and `α∘β = β∘α`), and if `α, β` do not commute as permutations there is no scalar `λ` with `AB = λ BA`. ∎

This lemma explains why pure CNOT minimization is not a `PC-2` projective-trace problem: in `PC-2`, swapping adjacent gates with anticommuting or projectively commuting non-CNOT gates (such as Pauli `X` and `Z`, which satisfy `XZ = −ZX`) enlarges equivalence classes beyond strict commutation classes, whereas for CNOT gates global-phase exchange is identical to strict commutation exchange and cannot alter a CNOT gate count at all. Our work here measures minimum **CNOT count** under topology constraints, not adjacent-exchange diameter of a fixed gate listing.

---

## 1. General-`n` reversal upper bound (`LNN-GEN-UB`, KMS Theorem 5.1)

**Theorem (upper bound).** For every `n ≥ 2` there is an LNN CNOT circuit of size `n² − 1` computing `R_n` on the bidirectional path `P_n`. In particular `s_{P_n}(R_n) ≤ n² − 1` and `D_CNOT(P_n) ≥ s_{P_n}(R_n)`.

**Explicit circuit formula (0-indexed wires, chronological order).** Define blocks

- `R0(n)` = `[(2i−1, 2i−2) for i = 1..⌊n/2⌋]` followed by `[(2i−1, 2i) for i = 1..⌊(n−1)/2⌋]` (each pair `(c, t)` is `CX(c, t)`);
- `R1(n)` = `[(2i−2, 2i−1) for i = 1..⌊n/2⌋]` followed by `[(2i, 2i−1) for i = 1..⌊(n−1)/2⌋]`.

Concatenate blocks `B_T` for `T = 0, 1, …, n` (that is `n+1` blocks), taking `B_T = R0(n)` when `T` is even and `B_T = R1(n)` when `T` is odd. Both `R0(n)` and `R1(n)` contain `⌊n/2⌋ + ⌊(n−1)/2⌋ = n−1` gates for `n ≥ 1`, and every gate acts on adjacent wires `|c − t| = 1`. The total gate count is `(n+1)(n−1) = n² − 1`.

**Proof / provenance.** This is precisely the reversal construction of Kutin, Moulton, and Smithline (KMS, Theorem 5.1, Figure 8; we cite the theorem statement and the explicit circuit). We do **not** claim originality of this upper bound. Our formal verifier independently checks the formula directly on binary matrices for **every `n = 2, …, 300`** (`verify_all.py`), confirming exact matrix equality to `R_n` and length `n² − 1`, and for `n ≤ 5` our full-space BFS independently produces shorter or equal optimal circuits of length `n² − 1`.

---

## 2. Theorem `LNN-D5` (exact diameter and unique extremal matrix for `n ≤ 5`)

**Statement.** Let `G = P_n` be the bidirectional line on `n` wires. Then:

| `n` | `|GL(n,2)|` | `D_CNOT(P_n)` | `n² − 1` | number of matrices attaining diameter | unique diameter matrix | `s_{P_n}(R_n)` | max over all `S_n` permutation matrices |
|---|---:|---:|---:|---:|---|---:|---:|
| 2 | 6 | 3 | 3 | 1 | `R_2` (`rows=[2,1]`) | 3 | 3 |
| 3 | 168 | 8 | 8 | 1 | `R_3` (`rows=[4,2,1]`) | 8 | 8 |
| 4 | 20 160 | 15 | 15 | 1 | `R_4` (`rows=[8,4,2,1]`) | 15 | 15 |
| 5 | 9 999 360 | 24 | 24 | 1 | `R_5` (`rows=[16,8,4,2,1]`) | 24 | 24 |

Hence for each `n ∈ {2,3,4,5}`, **reversal is the unique worst-case permutation matrix and the unique worst-case matrix in the whole group `GL(n,2)`** under topology-constrained CNOT gate count on `P_n`.

The **exact full distance distributions** (`hist[d]` = number of matrices in `GL(n,2)` whose exact minimum LNN CNOT count equals `d`, for `d = 0, …, D`) are:

- `n = 2`: `[1, 2, 2, 1]` (sum `6`).
- `n = 3`: `[1, 4, 10, 22, 44, 44, 36, 6, 1]` (sum `168`).
- `n = 4`: `[1, 6, 22, 69, 202, 492, 1039, 1944, 3089, 4113, 4276, 3174, 1485, 234, 13, 1]` (sum `20 160`).
- `n = 5`: `[1, 8, 38, 148, 526, 1668, 4801, 12782, 31395, 70886, 148288, 286654, 510098, 823464, 1197022, 1540264, 1722606, 1617314, 1194802, 622562, 194966, 18246, 796, 24, 1]` (sum `9 999 360`).

Total states covered for LNN `n = 2..5`: `6 + 168 + 20 160 + 9 999 360 = 10 019 694`.

### Proof method and mathematical soundness

By Lemma 0.1, `s_{P_n}(M)` is the exact shortest-path distance from `I_n` to `M` in the finite undirected graph `Cay(GL(n,2), Γ_{P_n})` of known size `|GL(n,2)| = ∏_{i=0}^{n−1}(2^n − 2^i)`. Breadth-first search (BFS) starting at `I_n` computes exact shortest-path distances. To eliminate any dependence on a single implementation or on queue/visited bookkeeping details, we use **four mutually independent checks**:

1. **Implementation H (`formal/verifiers/full_bfs_hash.rs`).** Represents a matrix as one packed `u64` of row bitmasks; visited set is a custom open-addressing hash table (`u64` exact keys, no hash-bucket comparison only). Asserts `visited_count == |GL(n,2)|`, `sum(hist) == |GL(n,2)|`, reconstructs shortest witness circuits for reversal and diameter matrices by stepping to neighbors at `d−1`, and internally simulates each witness from `I` to confirm exact equality and length `d`.
2. **Implementation R (`formal/verifiers/full_bfs_rank.rs`).** Completely different matrix and state representation: row array `[u64; 16]`, and a **perfect mixed-radix bijection** `rank: GL(n,2) → {0, …, |GL(n,2)|−1}` built from RREF basis coordinates. Distances and predecessors are stored in flat arrays `Vec<u8>` and `Vec<u32>` indexed by rank — no hash table exists in this program.
   - **Lemma R (explicit chain certificate).** Let `G` be a graph with source `s`, and let `d: V → ℕ` and a parent pointer `p(v)` for `v ≠ s` satisfy: (i) `d(s) = 0`; (ii) for every `v ≠ s`, `p(v)` is adjacent to `v` and `d(p(v)) = d(v) − 1` (so following `p` from any `v` reaches `s` in exactly `d(v)` steps and visits only vertices of strictly decreasing `d`, hence acyclic); and (iii) for every edge `{u,w}` with `d(w) = d(u) + 1` — equivalently BFS layer monotonicity — no edge joins layers differing by more than `1` (proved directly by BFS discovery rule). Then `d(v)` is the exact shortest-path distance from `s` to `v` for all `v`.
   - **Proof of Lemma R.** Condition (ii) constructs a walk from `v` to `s` of length `d(v)`, so the true shortest-path distance `δ(v) ≤ d(v)`. Conversely, along any shortest path `s = v_0, v_1, …, v_L = v` of length `L = δ(v)`, condition (iii) applied to each edge gives `d(v_{j+1}) ≤ d(v_j) + 1`; summing from `j = 0` to `L−1` with `d(v_0) = d(s) = 0` gives `d(v) ≤ L = δ(v)`. Thus `d(v) = δ(v)`. ∎
   - Implementation R checks (i) and (ii) **exhaustively for all `|GL(n,2)|` states** via exact rank lookups on `p(r)` edges (`local_cert_violations = 0`). Condition (iii) holds by the standard BFS layer discovery rule (every edge between a vertex at BFS distance `d` and an already-visited vertex can only connect it to a vertex discovered at step `≥ d−1`, because vertices are visited in nondecreasing discovery depth and discovery at `d` sets `d(r2) = d+1` while all previously assigned distances at earlier queue positions are `≤ d`). Both implementations produce byte-identical `hist`, `max_d`, and `num_extremes` and identical sets `extremes_rows`, which `verify_all.py` asserts by parsing both JSON outputs and comparing all fields.
3. **Pure Python BFS (third implementation, independent language/runtime).** For `n = 2, 3, 4` (`6`, `168`, `20 160` matrices) `verify_all.py` runs a pure Python BFS over row-tuple states and asserts the exact histograms above.
4. **Z3 `QF_BV` SMT cross-checks.** Using a pure bit-vector gate-selector encoding (`z3.SolverFor('QF_BV')`, no-op slots for selectors beyond gate count so no modular-overflow bounds occur), for `n = 4` matrices from every distance shell `d = 3, 4, 5, 6, 7, 8` on both topologies, Z3 finds a circuit of length `≤ d` (`sat`) and proves unsatisfiability of any circuit of length `≤ d−1` (`unsat`). Every `sat` witness returned by Z3 is simulated independently in pure Python and verified to equal the target matrix using only topology-legal gates.

With the upper bound `n² − 1` from §1 and BFS diameter `n² − 1` attained uniquely by `R_n` for `n = 2, 3, 4, 5`, the theorem is proved.

---

## 3. Theorem `LNN-REV6` (exact minimum CNOT count of 6-wire reversal)

**Statement.** On the bidirectional 6-wire line `0—1—2—3—4—5`, the minimum number of CNOT gates needed to compute the reversal matrix `R_6` (`rows = [32, 16, 8, 4, 2, 1]`) is **exactly `35` (`= 6² − 1`)**. Consequently `D_CNOT(P_6) ≥ 35`. Furthermore, for `n = 6` on `P_6` we proved exact minimum CNOT counts (via optimal witnesses plus exhaustive bounded-A* `unsat_bound` at `bound = cost − 1`) for 20 additional specific matrices (see `formal/certificates/verification_summary.json` for their keys and optimal values).

**Upper bound (35 gates).** One explicit 35-gate optimal circuit (chronological `(control, target)` pairs, independently verified by pure-Python operator multiplication) is:

```
[(1,0),(2,1),(3,2),(4,3),(5,4),(0,1),(1,2),(2,3),(3,4),(4,5),
 (1,0),(0,1),(2,1),(1,2),(3,2),(2,3),(4,3),(3,4),(5,4),(1,0),
 (0,1),(2,1),(1,2),(1,0),(3,2),(2,3),(4,3),(0,1),(2,1),(1,2),
 (3,2),(1,0),(0,1),(2,1),(1,0)]
```

Every pair satisfies `|c − t| = 1`. Simulating from `I_6` by `row_t ← row_t ⊕ row_c` yields rows `[32, 16, 8, 4, 2, 1]`.

**Lower bound (no circuit of length `≤ 34`).** This uses the **column-projection pattern database (PDB) heuristic** whose admissibility and the exactness of bounded A* are proved in full in `formal/proofs/column_pdb_exactness.md` (Theorems P3 and P4). For `n = 6` and `P_6` we build 20 size-`s=3` and 15 size-`s=4` PDBs from identity by exact abstract BFS (every abstract PDB's reachable state count is asserted in the prover binary to equal `∏_{i=0}^{s−1}(2^6 − 2^i)` — `234 360` for `s=3` and `13 124 160` for `s=4` — proving connectedness of each abstract space). Bounded A* reduces `R_6` toward `I_6`, pruning any state with `g + h(X) > 34` and allowing reopening on strictly smaller `g`. The search terminates with minimum heap `f > 34` and **never pops identity**, after examining exactly:

- `unique_states = 970 273`, `expanded_pops = 970 273` (every state expanded once — no re-expansions occurred, as expected from a consistent heuristic);
- deterministic order-independent checksums over visited `(key, g)` pairs: `checksum_xor = f9b17b0ec91edf55`, `checksum_sum = afd18272a86131bf`.

Because the heuristic is admissible, Theorem P4 guarantees that exhausting this pruned state space proves there is **no** topology-legal CNOT circuit of length `≤ 34` computing `R_6`. Combined with the 35-gate witness above, `s_{P_6}(R_6) = 35`.

### Non-claims and scope boundary

- We do **not** claim `D_CNOT(P_6) = 35` or `D_CNOT(P_n) = n² − 1` for all `n`. Computing `D_CNOT(P_6) = 35` would additionally require proving that *every* matrix in `GL(6,2)` (`|GL(6,2)| = 20 158 709 760 ≈ 2.016 × 10¹⁰` matrices) has an LNN CNOT circuit of length `≤ 35`; we only establish `D_CNOT(P_6) ≥ 35` rigorously (though in heuristic exploration, 80 sampled permutations all had exact optimal costs `≤ 32` and 40 random matrices all had exact optimal costs `≤ 28`, none exceeding 35 — reported only as context, not as a proof of `D_CNOT(P_6)`).
- We do **not** claim that LNN reversal needs `n² − 1` gates for general `n` (KMS's size lower bound for reversal remains `≈ n²/2 + n`; see §5).

---

## 4. Boundary counterexamples: premises that cannot be removed

### 4.1 Disconnected coupling graph breaks `GL(n,2)` synthesis

**Counterexample C-B1.** Take `G` on `{0,1,2,3}` with edges `{(0,1), (2,3)}` (disconnected, components `A_1 = {0,1}` and `A_2 = {2,3}`). **Invariant:** for every reachable operator matrix `M` and every row index `r ∈ A_k`, the support `{j : M[r, j] = 1}` is a subset of `A_k` (`k ∈ {1,2}`). Indeed this holds initially (`row_r = e_r` has support `{r} ⊆ A_k`), and a gate on an edge inside `A_k` updates some `row_t` (`t ∈ A_k`) by adding `row_c` (`c ∈ A_k`), preserving the property; rows outside `A_k` are not modified. Hence row 0 can never contain input variable `x_2`, so the wire-swap `SWAP(0,2)` (target matrix rows `[4,2,1,8]`) is unreachable. Exhaustive BFS on this disconnected graph reaches exactly `|GL(2,2)|² = 36` matrices out of `|GL(4,2)| = 20160`, and `SWAP(0,2)` is not among them (verified in `verify_all.py`). Connectivity of `G` is therefore a necessary premise for `D_CNOT(G)` and full-group generation.

### 4.2 Unidirectional path topology does not generate `GL(n,2)`

**Theorem U-1 and counterexample C-B2.** On a line with only the unidirectional gates `CX(i, i+1)` (`c = i, t = i+1` for `i = 0, …, n−2`), only **unit lower-triangular matrices over `F_2`** (diagonal entries `1`, entries above diagonal `0`) are reachable, and the reachable set has cardinality **exactly `2^{n(n−1)/2}`** (the order of the unit lower-triangular group). Hence the matrix with row 0 having bits `{0,1}` (row bitmask `3`, upper-triangular entry `(0,1) = 1`) is unreachable for all `n ≥ 2`.

**Proof.** Every generator `CX(i, i+1)` adds row `i` to row `i+1` with `i < i+1` (target index strictly greater than control index). We prove two invariants by simultaneous induction on gate count for every row `r`: (a) support of `row_r` is contained in `{0, …, r}`; and (b) the diagonal entry `M[r, r]` equals `1`. Initially `row_r = e_r` satisfies both. A gate `CX(c, c+1)` modifies only `row_{c+1}` by adding `row_c`: by induction `row_c` has support inside `{0, …, c}` and hence entry `0` at column `c+1`, so diagonal entry `M[c+1, c+1]` stays `1` and the new support of `row_{c+1}` stays inside `{0, …, c} ∪ {c+1} = {0, …, c+1}`; all other rows are unchanged. Thus every reachable matrix is unit lower triangular. Conversely, unidirectional adjacent transvections `U_k = CX(k, k+1)` generate the entire unit lower-triangular group. We prove this explicitly in two steps using only unidirectional gates:
1. **Unidirectional remote row addition along `d` edges.** For `d ≥ 2` define gate block `W_d` of length `2(d−1)` by `U_0, …, U_{d−1}` followed by `U_{d−2}, …, U_1`. Computing its operator matrix `A_{W_d}` by direct row updates on the interval `0..d` gives: `row_0 = e_0`, `row_1 = e_0 ⊕ e_1`, `row_r = e_r` for `2 ≤ r ≤ d−1`, and `row_d = ⊕_{k=0}^{d} e_k` (all-ones bitmask `2^{d+1}−1`). Squaring this matrix (`A_{W_d}²` over `F_2`, computed by XORing the rows indicated by each row's 1s) gives `I` on rows `0..d−1` and `row_d = e_0 ⊕ e_d`: applying `W_d` twice (`4(d−1)` unidirectional gates) performs exact remote row addition `row_d ← row_d ⊕ row_0` and fixes all other rows. Relabeling wires along any interval `[i, t]` gives `row_t ← row_t ⊕ row_i` for any `i < t`.
2. **Induction on `n` for unit lower-triangular group.** Any unit lower-triangular `n × n` matrix has block form `[[1, 0], [v, B]]` with `B` unit lower triangular of size `(n−1) × (n−1)` on wires `1..n−1`. By induction `B` can be reduced to `I_{n−1}` using gates on wires `1..n−1` (leaving row `0` untouched). The matrix is then a shear `[[1,0],[w, I_{n−1}]]` where row `0` is exactly `e_0`; applying remote row additions `row_t ← row_t ⊕ row_0` for those `t` with `w_t = 1` clears `w` to `0` without touching `B = I`. Hence every unit lower-triangular matrix is generated, and the group order `2^{n(n−1)/2}` equals the number of such matrices.

`verify_all.py` (Stage 6) verifies exact BFS reachable counts `{2: 2, 3: 8, 4: 64, 5: 1024}` and confirms every reached matrix is unit lower triangular and the upper-entry matrix (bitmask `3` in row `0`, i.e. `(3, 2, 4, 8)[:n]` for `n = 2..5`) is unreachable. In addition, Stage 6 machine-verifies the explicit general construction above: for `d = 2..29` it simulates the `W_d` block twice (`4(d−1)` unidirectional gates) by scalar basis-ket simulation and checks exact equality to the remote row-addition matrix with only `row_d ^= row_0` (and for `d = 1` the single gate `CX(i, i+1)`); and for every `n = 2..20` it generates 10 random unit lower-triangular target matrices (190 total), reduces each to `I_n` by bottom-up Gaussian elimination using only remote additions `row_t ← row_t ⊕ row_c` (`c < t`) implemented by those unidirectional `W_d²` circuits, reverses the gate list, and confirms `sim_basis_scalar` equals the target matrix from `I_n`. So the general-`n` theorem `U-1` has a complete analytic proof plus explicit constructive machine checks. Bidirectional edge directions (or a strongly connected directed topology) are therefore a genuine premise.

### 4.3 Fixed wire labels / no free output permutation

If output permutations were allowed for free (i.e. `M` identified with `P M` for arbitrary permutation matrices `P`), reversal `R_n` would have cost `0` (it differs from identity only by a relabeling of output wires), so the exact diameter/extremal results above would be vacuous. Our model fixes wire labels and charges all permutation routing to CNOTs.

---

## 5. Closest literature and exact increment over it

*Literature audit boundary:* the PDF reading notes below are inherited from the predecessor agent's run (extracted texts retained under `runs/theory_prover/*.txt`); independent bibliographic re-audit is pending (`文献定位待 runs/lit_theory/LITERATURE_REPORT.md 补充`, see `formal/README.md` §5). Predecessor notes state PDFs were read at theorem/proof layer with `pdftotext`; this is recorded here as provenance context, not re-certified by `verify_all.py`. Our only external mathematical input is the explicit `LNN-GEN-UB` circuit construction credited to KMS Theorem 5.1 (whose matrix identity and length `n² − 1` are machine-verified for `n = 2..300`, and which is independent of all `n ≤ 5` BFS and `n = 6` PDB lower-bound proofs).

1. **Kutin, Moulton, Smithline, "Computation at a Distance", Chicago J. Theor. Comput. Sci. 2007; arXiv:quant-ph/0701194.**
   - *What we read:* PDF Theorems 1.4, 5.1 (reversal size `n² − 1`, depth `2n + 2`), Lemma 5.2 and Theorem 5.3 (reversal depth `≥ 2n+1` and size lower bound whose displayed sum is `(n²+2n)/2` for even `n` and `(n²+2n−1)/2` for odd `n`), Theorem 6.1 (permutation size `≤ 3 binom(n,2)`), Section 7 Theorem 7.1 and Propositions 7.3–7.4 (general matrix depth `≤ 5n`, size `≈ 2.5 n²`), Theorem 7.8 (`(1−ε)n²` size lower bound for almost all matrices), Section 8 open problems and Table 2 (exhaustive computer search of maximum **depth** for `n ≤ 6`, Table 2 values `3, 8, 10, 13, 14`, and open question on general size lower `n²/2` vs upper `2n²` attributed to Bob Beals). KMS Section 5.2 explicitly says computer searches for `2 ≤ n ≤ 6` confirmed **depth** optimality and states a conjecture about **depth** `2n+2`; their size lower bound for reversal is `≈ n²/2`, not `n² − 1`.
   - *Exact increment here:* (a) Exact full-group CNOT **size** (gate count) distributions and diameter for `n ≤ 5` over **all** `|GL(n,2)|` matrices (up to `9,999,360` states), showing `D = n² − 1` and that reversal is the **unique** diameter matrix for `n ≤ 5` — a finite exact fact not stated by KMS (KMS's exhaustive search table was for parallel depth, and did not give size diameter or size-extremal uniqueness). (b) Exact minimum CNOT **gate count** `s_{P_6}(R_6) = 35` with an exhaustive bounded-A* proof that no 34-gate circuit exists — a gate-count optimality statement distinct from KMS's depth computer checks and far beyond their `n²/2` size lower bound. (c) We explicitly credit the `n² − 1` upper bound to KMS Theorem 5.1 and do not claim `n² − 1` optimality for general `n`.
2. **Bujiao Wu et al., "Optimization of CNOT circuits on limited connectivity architecture", Phys. Rev. Research 5, 013065 (2023); arXiv:1910.14478.**
   - *What we read:* PDF Theorems 1–4 and Lemmas 1–4: size `O(n²/log δ)` on graphs of minimum degree `δ` (Theorem 1), size `< 2n²` on any connected graph (Theorem 4, ROWCOL), and size lower bound `Ω(n² / log Δ)` on any connected graph of maximum degree `Δ` (Theorem 3, canonical-circuit counting).
   - *Exact increment here:* On path and star topologies (`Δ = 2` and `Δ = n−1` respectively) Wu et al. give asymptotic size bounds (`O(n²)` uppers, `Ω(n²)` for path and `Ω(n²/log n)` counting lower for star), whereas we give **exact finite Cayley-graph diameter values, full distributions, unique extremal matrices, and certified individual optimal costs** for `GL(n,2)` for small `n`, plus a new exact PDB-based A* proof method. Our results are exact finite-n values, not asymptotic constant improvements over their `2n²` general-graph upper bound.
3. **A. Kissinger and A. Meijer-van de Griend, "CNOT circuit extraction for topologically-constrained quantum memories", arXiv:1904.00633 (2019).**
   - *What we read:* PDF §2–§4 algorithmic text: `steiner-gauss`, `steiner-down`, `steiner-up`, descending Steiner trees, Hamiltonian-path special case and general-DFT tree extension (web HTML and extracted PDF text truncated around §2.2–§3; the empirical CNOT-count comparison tables were noted in text search, not used for any theorem). No closed-form optimal size theorem for star graphs is stated in the material read.
   - *Exact increment here:* Exact optimal size distributions for star graphs on `n ≤ 5` (full `GL(n,2)` BFS) and exact minimum costs of **every permutation on star up to `n = 6`** (see `star_permutation_cnot.md`), rather than a heuristic extraction algorithm with empirical CNOT counts.
4. **D. L. Bosco et al., "AI-Assisted Discovery of CNOT Decompositions for Quantum Permutations on Constrained Topologies", arXiv:2610.37045 (Oct 2026).**
   - *What we read:* PDF abstract and Theorem 3.1: for two qubits at graph distance `d > 1`, a transposition has a topology-legal CNOT implementation of length at most `6d − 4` (vs `6d − 3` for SWAP-based construction), and Global Transpositions searches minimum-cost decompositions of a permutation into logical transpositions; the paper also reports "intermediate CNOT fusion" where optimal circuits cannot be expressed as concatenations of independently synthesized transpositions.
   - *Exact increment here:* Our results are not `6d − 4` (which we cite as prior art) and we explicitly confirm the intermediate-fusion phenomenon with **exact optimality certificates**: e.g., on star a pure leaf 3-cycle costs **10** CNOTs exactly while any concatenation of two leaf-transposition circuits costs at least `16` (for star sizes `n ≤ 8` where we machine-prove each leaf transposition costs `8`), and on star we give **exact** optimal costs for all permutations up to `n = 6` and exact `GL(n,2)` diameters up to `n = 5`.
5. **Yifan Kang, "CNOT-Optimal Circuit Synthesis", MIT RSI report (2023), URL `https://math.mit.edu/research/highschool/rsi/documents/2023KangY.pdf`.**
   - *What we read:* PDF Definitions 2.8–2.10 and Proposition 3.1 with Appendix A (Claims A.1–A.2) stating `4(n−2)` optimal CNOT count for long-range `CX(1,n)` on an `n`-wire line. (Note: her Claim A.1 asserts intermediate diagonal entries `M_{i,i}` are always 1; in an unrestricted CNOT sequence this need not hold — e.g. chronological `CX(0,1)` then `CX(1,0)` gives row 0 equal to `e_1` so `M_{0,0} = 0` — so we did not rely on her proof step and instead used Z3 UNSAT proofs for our independent remote-CNOT checks `4(d−1)` for `d = 2,3,4`.)
   - *Exact increment here:* Remote single-CNOT optimality (`4(d−1)`) is prior art/folklore and is **not** claimed as our new general theorem. Our novel scope is full-group CNOT-size diameter, star permutation exact spectra, and the exact general-n tree cut-rank and PDB lower-bound theorems.
6. **A. Bu, E. Fan, R. S. Joo, "Minimum synthesis cost of CNOT circuits", Quantum Inf. Process. 24, 208 (2025); arXiv:2408.07898.** *(Context only.)* Read PDF §3–§5 (link/middle/cut gates and LMC bound Theorem 5.3, unconstrained `3(n−1)` for the `n`-cycle). Their lower bounds are for unconstrained connectivity; ours are topology-constrained exact distances and bounds.
