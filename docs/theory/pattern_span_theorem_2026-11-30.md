# Pattern span theorem (`T-10`) — proof and scope

**Status**: proved (commutation-only scope); empirically validated **only in its
`L = 2` degeneration** (three panels). `L ≥ 3` validation is open — stated here
so that no downstream claim can quietly assume it.
**Registered as**: `T-10` and `T-10-C1` in `docs/theory/THEOREM_REGISTRY.md`.
**Date**: 2026-11-30 (round 27).

---

## 1. Setting

A listing is a word `w = g_1 … g_m` over gates. A rule `r` has a source word
`s = s_1 … s_L` (in pattern order) and a target word `t`. An **occurrence** of
`r` is a strictly increasing tuple `p_1 < … < p_L` such that `w_{p_k}` matches
`s_k` (same operation, same qubits, consistent bindings).

The model's only reordering primitive is the **exchange** of two adjacent gates
that commute. A rule may be applied only when its source gates are consecutive
in listing order.

Define the gaps and their sum:

```
g_k = p_{k+1} - p_k - 1        (k = 1 … L-1)
G   = Σ_k g_k = (p_L - p_1 + 1) - L
```

`G` is exactly the number of gates lying strictly inside the occurrence's span.

## 2. Statement

**`T-10`.** The occurrence `(p_1, …, p_L)` can be brought to contiguity by
commutations alone **iff** for every `k` and every `q` with
`p_k < q < p_{k+1}`, the gate `g_q` commutes with both `s_k` and `s_{k+1}`.
When it can, the minimum number of exchanges is exactly `G`, so the minimum
number of actions needed to *apply* the rule is

```
depth = 1 + G = 1 + Σ_k g_k
```

**`T-10-C1`.** If `|t| = 1`, one application saves exactly `L - 1` gates.

## 3. Proof

*Invariant.* Let `I` = the number of pairs `(q, k)` with `p_k < q < p_L` and `q`
not a pattern gate, i.e. the number of gates currently inside the span. Initially
`I = G`; contiguity means `I = 0`.

*Lower bound.* An exchange of two adjacent gates changes `I` by at most 1: only
an exchange in which exactly one member sits inside the span and the other
crosses its boundary can change `I`, and it changes it by exactly 1. Hence at
least `G` exchanges are necessary.

*Sufficiency.* Each gate inside the span must leave it once, and the only gates
it must cross are pattern gates (never other inside-gates: the pattern order is
fixed and inside-gates can be pushed outward in any order). A gate `g_q` with
`p_k < q < p_{k+1}` therefore crosses exactly `s_k` and `s_{k+1}`. If both
commutations hold, bubble `g_q` outward — `G` exchanges in total, one per
inside-gate-crossing, which meets the lower bound.

*Necessity.* If `g_q` does not commute with `s_k`, no legal exchange can put
`g_q` and `s_k` in the opposite order; `g_q` can never leave the span; `I`
cannot reach 0. ∎

The proof is the `L = 2` argument of `EX-1` (`h* = D + 1`) with a sum instead of
a single gap, which is why the degeneration below is exact rather than
approximate.

## 4. Degeneration to `EX-1`

`L = 2` gives `G = p_2 - p_1 - 1 = distance`, so `depth = distance + 1`. Taking
`D = min distance` over all occurrences recovers `h* = D + 1` verbatim. `T-10`
is therefore a **conservative** extension of `EX-1` (contract §1.1): every old
result is the `L = 2` instance of the new statement, no old number changes
units, and the downstream label is `EXTEND`, not `STALE`.

## 5. What this does **not** say

1. **Not about cost-neutral rewrites.** The theorem quantifies *exchange*
   sequences. A rewriting step with `cost_delta = 0` that reorders gates is
   outside its scope — and that is precisely why the decidability ladder needs
   `L1`/`L2` on top of `L0`. Measured cost of that omission on a third panel:
   `L0` recall 0.8090, `L1` 0.9877, `L2` 0.9908 (`E105`).
2. **Not an upper bound on the saving.** `T-10-C1` is per application. The
   *window-level* saving is a horizon minimum over paths and can exceed `L - 1`
   by chaining actions; comparing the two mixes units (see `D19`).
3. **Not validated for `L ≥ 3`.** The proof is complete, but no experiment yet
   isolates an `L ≥ 3` occurrence and measures `1 + Σ g_k` against the engine's
   depth. The `L ≥ 3` instances that do exist in the frozen residual (30 windows
   closed by `quartz_v1` templates) were not instrumented for gap sums.

## 6. Complexity

For a fixed occurrence, `G` is `O(L)`. Deciding whether *some* legal occurrence
exists is `O(m · w)` with the blocking scans already implemented in
`scripts/e56_closure_criterion.py::_blocking` — the same class as `DF-5`. No new
asymptotic cost is introduced; the theorem adds coverage (any `L`), not work.

## 7. Why it matters for the T4 gate

`EX-1` covers `L = 2`, i.e. about 4% of the 1,488-rule library by the round-26
count. `T-10` is the only known route to 100% coverage. But coverage is a
*theory* property: the T4 gate also needs the theorem's quantitative content
validated on `L ≥ 3` instances, and that is not done. Treat `T-10` as
**proved, not yet armed**.
