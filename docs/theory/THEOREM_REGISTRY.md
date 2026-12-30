# Theorem Registry (Clean Snapshot, 2026-12-23)

**Purpose:** Single authoritative index resolving historical numbering collisions.
Always cite namespaced IDs (`MS-*`, `FR-*`, `EX-*`, `CL-*`, `BV-*`, `DF-*`, `T-*`,
`PD-*`, `LF-*`, `RG-*`, `PC-*`, `WC-*`), never bare `"Theorem N"`. New theorems must be added here
(with statement, document path, status, and evidence) before appearing in prose.

**Global scope warning (R31/R32):** unless explicitly stated otherwise, engine-backed
claims use the **frozen Quartz-derived rule library** and the **syntactic
`_commutes` predicate** in `src/`. Semantic commutation (`semantically_equivalent`
up to global phase) is strictly broader on `cnot_dihedral` windows, so
`EXACT_H_LOCAL_OPTIMUM` / `depth = ∞` inside the engine must **not** be reported as
semantic unreachability without a separate unitary/matrix oracle argument.

## 1. Foundational and manuscript theorems (`FR-*` authoritative, `MS-*` manuscript-only)

| ID | Statement (summary) | Status (2026-12-23) | Source / evidence |
|---|---|---|---|
| `MS-1(a)` / `FR-1a` | Adjacent inverse-pair density under WCL (`E|A_adj| = n(d-1) p_cancel`, corrected `k_1` / 2q factor) | **Holds** (formula corrected 2026-08-06) | [formal_results.md](formal_results.md); E30 (13,500 trials, 27 cells, median rel. err. 1.4%); manuscript §3.2 |
| `MS-1(b)` | LBL makes Phase-1 action space empty for `n >= 2` (`R_1 = 0`) | **Holds under stated generator/listing contract** (not a property of DAG IRs or arbitrary layered encodings) | [formal_results.md](formal_results.md); E1 (25,000 trials), E19 (10,000 rows); manuscript §3.2 |
| `MS-2` / `FR-2` | Phase-1 ceiling equivalence across Greedy/SA/GA/RLS | **Partial**: Greedy predicate holds (`FR-2` narrow); general optimizer-independent ceiling **refuted** by 3-gate SWAP+REMOVAL counterexample; random-optimizer fitness counterexamples exist | [formal_results.md](formal_results.md), [framework.md](framework.md); E29; manuscript §4.1 |
| `MS-2c` / `FR-2c` | INSERTION cascade lemma: inserting `k` pairs removes at most `2k` gates | **Holds** | [formal_results.md](formal_results.md) |
| `MS-2d` / `FR-2d` | Net gain of INSERTION+SWAP+COMMUTATION bounded by pre-existing exposable pairs (restricted premises) | **Holds under stated premises** (earlier per-wire factorisation variant withdrawn) | [formal_results.md](formal_results.md) |
| `MS-6` | Phase-1 action space empty on Aaronson–Gottesman canonical-form generators | **Holds** | E23 (160 circuits, 0.000%); manuscript §6.1. Note: an earlier *nonempty* AG generator generality claim was refuted before sampling fix (n=2, seed=35) and withdrawn. |
| `MS-7` / `FR-7` | Explicit circuit family with Ω(1) Phase-2a advantage | **Holds** (constructive, artificially structured family) | [formal_results.md](formal_results.md); E10/E14 |
| `MS-9` / `FR-9` | Constructive Phase-2b advantage on BV oracles reaching `k+2` gates (ratio `2n/(3n+2)`) | **Construction holds; global `k+2` optimality NOT proved for all `n`** (measured 80/80 for `n <= 10` only) | [formal_results.md](formal_results.md), [bv_lower_bound_2026-10-25.md](bv_lower_bound_2026-10-25.md); E26 |
| — (withdrawn) | Thm 5 proof, general Thm 6, Thm 8, Conj. C1, CODP QMA-hardness | **Withdrawn or incomplete — do not cite** | See [README.md](README.md) §2 and archived proof audit (`git show pre-cleanup-2026-12-23:docs/theory/proof_audit_2026-08-06.md`) |

## 2. Exposability, closure, and completeness-price results

| ID | Statement (summary) | Status | Source / evidence |
|---|---|---|---|
| `EX-1` | A cancellable pair becomes adjacent via commutation iff every intervening gate commutes with **both** endpoints; horizon `h* = D + 1` | **Proved and verified** (syntactic `_commutes` scope) | [exposability_criterion_2026-10-23.md](exposability_criterion_2026-10-23.md); E56/E57/E72 |
| `CL-L1`, `CL-L2` | Span locality; disjoint spans do not interfere | **Proved** | [closure_termination_and_optimality_2026-10-24.md](closure_termination_and_optimality_2026-10-24.md) |
| `CL-2` | Single closure pass = interval scheduling; greedy by right endpoint optimal | **Proved** (optimal w.r.t. non-overlapping closures in one pass, not global landscape) | Same doc; E60 |
| `CL-C1` | Shipped distance-order key has no optimality guarantee | **Proved (negative result, 3-interval counterexample)** | Same doc |
| `CL-3`, `CL-4` | Termination in `<= m0/2` passes, `O(m0^2 w)`; **fixpoint certificate** for single-pair closure | **Proved** (single-pair closure only — does **not** imply multi-gate template saturation) | Same doc; E59 |
| `DF-5` | Order-class exposability decidable in `O(m·w)`; beyond order class, remaining gains depend on rule library | **Proved** (`L0` level; see `DF-7` for `L1/L2` empirical extension below) | [decidability_frontier_2026-10-28.md](decidability_frontier_2026-10-28.md); E72 |
| `DF-6` | Local-rigidity lower bound on completeness price for libraries with source length `<= L0` | **Lower bound holds**; original "`L* = 4`" empirical reading **superseded by `DF-6e`** | Same doc (§6 erratum) |
| `DF-6e`, `DF-6f` | On full Clifford generating set `L* = m`; width-1 fragment `⟨h,x⟩` has order **8**, not 24 | **Proved / verified** | Same doc §6, E75/E78 |
| `BV-A`, `BV-B`, `BV-C` | BV non-monomiality (all `n`), Schmidt bound (all `n`), Case-B exclusion (`n <= 3` exhaustive) | **Proved** | [bv_lower_bound_2026-10-25.md](bv_lower_bound_2026-10-25.md) |
| `RG-L1`, `RG-P1`, `RG-P2` | Phase-polynomial support lower bound (`RG-L1` literature fact from `2610.01024`); reorder/content gap decomposition; two content mechanisms + counterexample to "same monomial ⇒ exposable" | **`RG-L1` literature fact; `RG-P1/P2` proved/measured**; Hadamard-annihilation wall (segment-sum not unitary invariant, 54/128 counterexamples) | [rotation_gap_2026-10-25.md](rotation_gap_2026-10-25.md); E62/E63 |

## 3. Length ladder, diameter, and pattern-span arc (`T-*`, `PD-*`, `LF-*`)

This arc had three successive corrections — **cite only the final status in column 3**:

| ID | Statement (summary) | Final status (2026-12-23) | Source / evidence |
|---|---|---|---|
| `T-7` | Universal length ladder `L*(m) = m` for all `m` | **Refuted for `m >= D+2`** (holds only for `m <= D+1`) | Refuted by `T-9-C2`; original note [length_ladder_2026-10-29.md](length_ladder_2026-10-29.md) is superseded |
| `T-8` | Pair-rule naming-level self-inverse predicate misses parameterised rotation pairs (`rotation_zero`/`rotation_merge`) | **Implementation-level finding (holds)** — does not alter `EX-1` | E80 (954/1,564 FN rows). *Note:* the current `src/window_search.py::_pair_rule` labels rotation merge/zero rules explicitly; syntactic `_commutes` still governs span commuting. |
| `T-9`, `T-9-C2` | Diameter bound `L*(m) <= min(m, D+1)`, hence completeness price = 0 for `L >= D+1` | **Proved and tight for the measured fragments** | [diameter_bound_2026-10-30.md](diameter_bound_2026-10-30.md); E82 (`W2` `D=7`, `Q1` `D=4`) |
| `PD-1`, `PD-2` | 2-qubit Clifford diameter on `{h,x,rz,cx}` is **9** (not 7 — 7 was an index-10 subgroup of 1,152 elements); `D` depends on `(group, generator set)` | **Proved (exact BFS + Qiskit cross-check)** — supersedes `T-9`'s numerical `D` on 2q, not `T-9`'s formula | [panel_diameter_and_length_floor_2026-10-31.md](panel_diameter_and_length_floor_2026-10-31.md); E84 |
| `LF-1`, `LF-C1`, `PD-3` | Length `D+1` locally rigid witness forces strictly positive price for `L <= D`; `L_min(n) = Ω(n²/log n)` (asymptotic itself in literature `2607.22248`, project contribution = length-budget connection); redundant generators can leave `(group, D)` unchanged while changing rigidity price | **Proved (counting / exact enumeration)**; asymptotic formula credited to literature | Same doc + §8 errata; E86/E88/E89 |
| `PR-1`, `AX-1` | Price decomposition `P = P_len + P_cov` and first-step axis split (`cost_delta < 0` vs `= 0`) | **Accounting identity / definitional partition — NOT theorems** (`P_cov` is `P_total - P_len` by definition) | Archived innovation-scan notes (`pre-cleanup-2026-12-23:docs/review/science_boost/2026-11-02_innovation_scan.md`, `2026-11-04_innovation_scan.md`); E87/E90 |
| `RF-1` | Rigidity-count law `ρ(m, L) = (V(m,L) - G_m)/(A^m - G_m)` | **Exact combinatorial count**; geometric decay rate `λ ≈ 0.58` is **empirical, unproved**; rigidity density and price are not monotonically linked (`RF-1-C1` counterexample) | Archived note `pre-cleanup-2026-12-23:docs/review/science_boost/2026-11-04_innovation_scan.md`; E91 |
| `DF-7` | `L0` span / `L1` (one neutral move) / `L2` (two neutral moves) decidability ladder | **Empirically verified on frozen panel with 0 false positives and exact depths; `L1/L2` soundness is constructive** (neutral prefix cannot increase cost); recall 0.9846 / 0.9945 / 0.9970 — **not 100% recall** | Archived note `pre-cleanup-2026-12-23:docs/review/science_boost/2026-11-13_innovation_scan.md`; E103 |
| `T-10` | Pattern-span theorem: `1 + Σ g_k` moves suffice for `L >= 2` under adjacent-gap commutation | **Refuted for `L >= 3` by E110** (only 10/204, all `L = 3`, satisfied `1 + Σ g_k`). `L = 2` part survives and equals `EX-1`. | [pattern_span_theorem_2026-11-30.md](pattern_span_theorem_2026-11-30.md) (superseded text); E110 |
| `T-10'` | Weighted bound `depth = 1 + Σ g_k·min(k, L-k)` (and later `depth <= H'`) under adjacent-pattern-gate commutation | **Falsified as stated — withdrawn.** Proof pushed fillers across *outer* pattern gates `s_1..s_{k-1}` that the hypothesis never constrained to commute. Earlier "0/543 violations" used fresh-ancilla `h` fillers commuting with **all** `L` gates (non-discriminating control). Live-frozen-rule falsification confirmed in R32 on 717 archived `data/v21` instances: **173 bound violations (L≤4: 18, L=5: 155), 0 truncated, negative controls 717/717** (local P1 reproduction, two runs byte-identical; earlier W1 report of 160 violations + 19 L=5 truncations is superseded by the untruncated count; exact archived run summary in tag `pre-cleanup-2026-12-23` under `data/v21`). | [pattern_span_premise_correction_2026-12-07.md](pattern_span_premise_correction_2026-12-07.md); R32 archive tag `data/v21` and `docs/research/reviews/r32_round_report.md`. **External-validity boundary (W3 census, still valid):** on MQT + QASMBench 16,085 windows / 43,486 premise-satisfying occurrences, **0** outer-blocker occurrences were observed — this is a **theorem-premise defect**, not a demonstrated real-corpus compiler regression. |
| `T-10''` (`C28`) | **Conditional upper bound**: for `λ_k = k` if every filler in gap `k` commutes with all left pattern gates `s_1..s_k` (`∞` otherwise), `ρ_k = L-k` if commutes with all right pattern gates `s_{k+1}..s_L` (`∞` otherwise), `c_k = min(λ_k, ρ_k)`, then `depth <= 1 + Σ_k g_k·c_k` (in trace-reachable move count / adjacent swaps) | **Proved under these strengthened side-wise hypotheses** (W1 proof complete; bubble-sort construction verified 543/543 exact match to exhaustive BFS minimum on C27 listings). Conditions decidable pre-search; **equality does NOT hold** (6 full-commute instances have `depth = H'-1`, and `depth` is not a function of `(L, gaps)`); scope is frozen library + frozen syntactic engine. | [pattern_span_premise_correction_2026-12-07.md](pattern_span_premise_correction_2026-12-07.md) §4; R32 `C28` wording note: earlier "`depth = ∞`" phrasing was retracted in E135 (`H'+1 = 4`: 1/13 finite depth 4, 12/13 no escape within depth `<= 4` — violation count 13/13 unchanged; "no escape within horizon" ≠ infinite depth). |

## 4. Claim-admissibility quick rules

1. Never write bare `"Theorem 5"` or `"Theorem 6"` without namespace.
2. `MS-9`/`FR-9` gives a **constructive upper bound construction** on BV oracles; do not write "provably optimal for all `n`".
3. `CL-4` is a fixpoint certificate for **single-pair closure**, not a certificate that no template library or commutation sequence of any kind can ever improve the circuit.
4. `T-10'` (in both equality and upper-bound forms under adjacent-only commutation) and `C27` are **withdrawn/refuted**. Cite `T-10''` (`C28`) with its explicit side-wise commutation hypotheses and no equality claim.
5. Finite-horizon non-escape (`TRUNCATED` or bounded-depth search) must never be written as `depth = ∞` (see `C28` wording correction above).
6. `WC-2` zero-gate permutation pushdown is sound only under its explicit consumer contract (pure-unitary downstream layout composition or terminal measurement with classical bit mapping); never apply it across mid-circuit feed-forward or to consumers reading uncomposed wires.

## 5. Projective commutation and global-phase exchange arc (`PC-*`)

| ID | Statement (summary) | Status | Source / evidence |
|---|---|---|---|
| `PC-1` | Under the global-phase contract `≃`, an adjacent exchange is sound in all unitary contexts iff `U_AB = λ U_BA` (`|Tr(U_AB† U_BA)| = d`, iff commutator `ABA^{-1}B^{-1} = λ^{-1}I`); `λ` is a `d`-th root of unity (`d=2` ⇒ `λ ∈ {±1}`). Strict commutation `[A,B]=0` is sufficient, not necessary (`X` and `Z` anticommute, `λ = -1`). | **Proved** (elementary linear algebra; classical ingredients, explicit iff boundary and phase formula stated for contract) | [projective_commutation_global_phase.md](projective_commutation_global_phase.md) §PC-1; `tests/test_projective_theory.py` (Qiskit `Operator` independent check); engine `commutation_mode` in E140 (`prereg_e140_semantic_scope.md`) |
| `PC-2` | Projective trace equivalence `≡_{I_phase}` is sound with explicit telescoping phase cocycle, decidable in `O(m²)` as preservation of dependent relative orders (linear extensions of dependence DAG; Iten Lemma 2.3 applies verbatim since its proof only needs symmetric `C`); **strictly incomplete** for `≃`, tight equal-multiset counterexample `HXHX = iY` vs `XHXH = -iY` (`U(w) = -U(w')`, no projective-swap path). | **Proved** (Mazurkiewicz trace theory + explicit phase cocycle + constructive counterexample) | [projective_commutation_global_phase.md](projective_commutation_global_phase.md) §PC-2; `tests/test_projective_theory.py` |

## 6. Cross-compiler wire-contract and permutation pushdown arc (`WC-*`)

| ID | Statement (summary) | Status | Source / evidence |
|---|---|---|---|
| `WC-1` | Pytket full unitary on port labels factorizes as `U_tk ≃ S_p ∘ U_exp` from explicit commands `q_def` (`pd` maps unit label to traced output label; output `L` sits on explicit wire `pd^{-1}(L)`); default `tk_to_qiskit` (`replace_implicit_swaps=False`) is `≃` to full pytket semantics on labeled ports **iff** `pd = id` (`p = id`). | **Proved** (path-tracing factorization + permutation-matrix non-scalarity iff `p=id`); elementary linear algebra, convention pinned against `replace_implicit_wire_swaps()` to `0.0` matrix error and independent C++/numpy oracles | [wire_contract_pushdown.md](wire_contract_pushdown.md) §WC-1; `src/wire_contract.py` (`PushdownContract`); `tests/test_wire_contract.py`; E142 |
| `WC-2` | Zero-gate layout pushdown: if `cr` faithfully executes explicit circuit `q_pre` under Qiskit `(ip_pre, fp_pre)`, then `ip_comp[i] = ip_pre[pos_pre(l_0[i])]` and `fp_comp[i] = fp_pre[pos_pre(pd^{-1}(l_0[i]))]` makes `cr` exactly `≃` to full pytket circuit `C_tk` with **zero added quantum gates**; **sound iff consumer honors composed maps** (pure-unitary downstream layout composition or terminal measurement with classical bit mapping), unsound if consumer reads uncomposed physical wires when `p ≠ id`. | **Proved under explicit consumer contract** (pure unitary interface or terminal measurement with classical bit relabeling; NOT for mid-circuit feed-forward without materialization, NOT for consumers ignoring `fp_comp`) | [wire_contract_pushdown.md](wire_contract_pushdown.md) §WC-2; `src/wire_contract.py`; `tests/test_wire_contract.py` (tamper/negative controls); E142 |
| `WC-3` | Oracle separation: `O_pos` (position-only) and `O_lbl` (label-only) are incomparable and each has explicit false-reject/false-reliance counterexamples; blind permutation existence `∃π` without exporting `π` to layout is an unsound compiler certificate; single-state (`\|0...0>`) statevector check is blind to output permutations on symmetric states (e.g. GHZ); Python default warning filter emits **at most 1** warning block for arbitrarily many implicit-permutation-dropping circuits at a fixed call site. | **Proved / constructively verified** (finite counterexamples + documented Python `warnings` registry keying; novelty is formal boundary separation, not trace algebra or warning API) | [wire_contract_pushdown.md](wire_contract_pushdown.md) §WC-3; `tests/test_wire_contract.py`; clean-subprocess default-filter check in E142 |
