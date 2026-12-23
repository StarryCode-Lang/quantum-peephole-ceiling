# Theory Documents — Status Index

> Updated 2026-12-23 (clean snapshot). All theorem claims must be cited by their
> **namespaced ID** in [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) — never as a bare
> "Theorem N", because manuscript, closure, and decidability texts historically used
> overlapping numbers for different propositions.

## 1. Active authorities and live results

| Document | Status and scope |
|---|---|
| [THEOREM_REGISTRY.md](THEOREM_REGISTRY.md) | Authoritative index of IDs (`MS-`, `FR-`, `EX-`, `CL-`, `BV-`, `DF-`, `T-`, `PD-`, `LF-`) with current status and claim boundaries. Read before citing any theorem. |
| [framework.md](framework.md) | Definitions D1–D12, Phase-1/Phase-2 architecture, complexity context. Conceptual framework — claim admissibility follows the registry and `formal_results.md`. |
| [formal_results.md](formal_results.md) | Authoritative statement text for manuscript/foundational results (`FR-*` / `MS-*`). Note embedded manuscript numbers must be cross-checked against the registry. |
| [exposability_criterion_2026-10-23.md](exposability_criterion_2026-10-23.md) | `EX-1`: commutation reachability of a cancellable pair iff every intervening gate commutes with both endpoints; horizon `D + 1`. **Engine scope:** uses syntactic `_commutes`. |
| [closure_termination_and_optimality_2026-10-24.md](closure_termination_and_optimality_2026-10-24.md) | `CL-L1/L2`, `CL-2`, `CL-C1` (negative result on distance-order key), `CL-3`, `CL-4` fixpoint certificate for single-pair closure. |
| [rotation_gap_2026-10-25.md](rotation_gap_2026-10-25.md) | `RG-L1` (literature bound `R >= |supp(f)|`), `RG-P1` gap decomposition, `RG-P2` content mechanisms, Hadamard-annihilation wall (segment-sum is not a unitary invariant). |
| [bv_lower_bound_2026-10-25.md](bv_lower_bound_2026-10-25.md) | `BV-A/B/C` lower-bound lemmas for BV oracles (`n <= 3` exhaustive for Case B). Does **not** claim global gate-count optimality of `k+2` for all `n`. |
| [decidability_frontier_2026-10-28.md](decidability_frontier_2026-10-28.md) | `DF-5` order/content decidability frontier and `DF-6` local-rigidity lower bound, **with mandatory §6 erratum** (`DF-6e`, `DF-6f`): threshold is `L* = m` on full Clifford; 1-qubit fragment is order-8 `⟨h,x⟩`, not 24-element Clifford. |
| [diameter_bound_2026-10-30.md](diameter_bound_2026-10-30.md) | `T-9` diameter bound `L*(m) <= min(m, D+1)` and `T-9-C2` (`m >= D+2` refutation of the universal length ladder). |
| [panel_diameter_and_length_floor_2026-10-31.md](panel_diameter_and_length_floor_2026-10-31.md) | `PD-1`–`PD-3`, `LF-1`, `LF-C1`: panel basis `{h,x,rz,cx}` 2-qubit Clifford diameter is **9** (earlier `7` was a 1,152-element index-10 subgroup); price decomposes by length vs coverage. |
| [pattern_span_premise_correction_2026-12-07.md](pattern_span_premise_correction_2026-12-07.md) | **Controls citation of pattern-span results**: refutes `T-10'` upper bound under its own hypotheses (outer pattern-gate blockers); states and proves the side-wise **conditional upper bound `T-10''` (`C28`)**. Equality is not recovered; scope is frozen rule library + frozen syntactic engine. |
| [v12_rewrite_exposure_theory.md](v12_rewrite_exposure_theory.md) | Bounded v12/v13 rewrite-exposure formalization and claim boundary for E38–E41 (`conjecture_or_draft_until_e38` scope discipline). |

## 2. Superseded, withdrawn, or historical — do not cite as results

These files are retained **in place** so historical theorem IDs and audit trails
remain readable, but their headline propositions were withdrawn, refuted, or
replaced by the active documents above.

| Document | Why it must not be cited as a live result | Authoritative replacement / record |
|---|---|---|
| [QMA_hardness_draft.md](QMA_hardness_draft.md) | Withdrawn as a proof (three fatal defects documented in its header). | Open problem; no QMA-hardness claim. |
| [phase2_lower_bound_strengthening.md](phase2_lower_bound_strengthening.md) | Superseded: conflated pattern-matching runtime with gate count via "gate-slots". | `FR-9` / `MS-9` in `formal_results.md`. |
| [universal_law_assessment.md](universal_law_assessment.md) | Historical assessment; its negative conclusion ("representation-conditioned, not universal") is already absorbed into `framework.md`. | `framework.md` and manuscript §7. |
| [nontrivial_upgrades.md](nontrivial_upgrades.md) | Brainstorming notes, explicitly not a theorem-status source. | Re-derive and register in `THEOREM_REGISTRY.md`. |
| [prepaper_theory_gate_2026-08-10.md](prepaper_theory_gate_2026-08-10.md) | Dated 2026-08 theory gate checklist (governance artifact); reflects pre-certification state. | Registry + `CURRENT_SCIENCE.md`. |
| [proof_audit_2026-08-06.md](proof_audit_2026-08-06.md) | Historical proof audit log (records Thm 1a constants fix, etc.). | `formal_results.md` + registry. |
| [thm5_concentration_repair_2026-10-17.md](thm5_concentration_repair_2026-10-17.md) | Concentration repair for a high-probability theorem route that closure results no longer need. | `CL-*` results. |
| [thm10_horizon_vs_closure_2026-10-22.md](thm10_horizon_vs_closure_2026-10-22.md) | Early horizon-vs-closure note; proposition later replaced by `EX-1`. | `exposability_criterion_2026-10-23.md` (`EX-1`). |
| [length_ladder_2026-10-29.md](length_ladder_2026-10-29.md) | Candidate `T-7` (`L*(m) = m` for all `m`) is false for `m >= D+2`. | `diameter_bound_2026-10-30.md` (`T-9`). |
| [pattern_span_theorem_2026-11-30.md](pattern_span_theorem_2026-11-30.md) | Original `T-10` (`1 + Σ g_k` for `L >= 3`) refuted by E110; `T-10'` upper bound also falsified under its own premise. | `pattern_span_premise_correction_2026-12-07.md` (`T-10''` / `C28`); `L = 2` remains `EX-1`. |

## 3. Citation rules

1. Always write a namespaced ID (`DF-5`, `EX-1`, `T-10''`); bare "Theorem 5" is forbidden in external text.
2. `MS-*` IDs refer to theorem numbers in `docs/manuscript/manuscript.md` only and must not be interchanged with `FR-*`, `CL-*`, or `DF-*`.
3. Distinguish **engine-exact** (`EXACT_*` under frozen syntactic `_commutes`) from **semantic unitary equivalence** — they are not identical for CNOT-dihedral windows (see `../research/CURRENT_SCIENCE.md`).
