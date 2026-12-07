# E124 — stratified negative control (round 30, W2b / CO-2)

## What this fixes

Red-team C7 (accepted by the controller): the round-29 E116 negative control scored
112/120 = 0.933 clean, and **all 8 leaks sat on L=4 rules** — exactly the rule set of the
falsified family `R_L4_121`. The control group was therefore drawn from the same place as
the failure it is meant to control for.

This run rebuilds the control with three changes, all pre-registered in
`protocol_e124.json` (sha256 in `protocol_e124.sha256.txt`, written before the first search):

1. **Stratification by rule-length class** (L=3 / L=4 / L=5) instead of a pooled rate, so a
   single-class leak concentration is visible.
2. **Two filler regimes**, reported separately:
   * `all_commuting` — fresh-ancilla `h`, identical to the round-29 regime (regression);
   * `outer_blocked` — a single-qubit filler on a *rule* qubit that commutes with `s_k` and
     `s_{k+1}` (so the T-10' hypothesis holds) but fails to commute with an outer pattern
     gate. This is the regime the controller's E123/E123b showed produces `depth = infinity`
     in positives; the round-29 control never touched it.
3. **Stricter VOID rules** V1–V4 (round 29 only had V1+V2).

## Result: gate FAIL (honest), but the C7 defect is repaired

| family | filler | gate | attempted | scored | clean | leaks | clean rate |
|---|---|---|---|---|---|---|---|
| A_L3_commuting | all_commuting | yes | 56 | 56 | 56 | 0 | 1.000 |
| A_L4_commuting | all_commuting | yes | 56 | 56 | 48 | 8 | 0.857 |
| A_L5_commuting | all_commuting | yes | 56 | 56 | 49 | 7 | 0.875 |
| B_L3_blocked | outer_blocked | no (aux) | 48 | 45 | 40 | 5 | 0.889 |
| B_L4_blocked | outer_blocked | yes | 56 | 54 | 45 | 9 | 0.833 |
| B_L5_blocked | outer_blocked | yes | 56 | 51 | 38 | 13 | 0.745 |

* scored = 318 (>= 120), min gate-family scored = 51 (>= 40)
* overall clean rate = **0.867925 < 0.95 -> FAIL**
* by filler regime: `all_commuting` 153/168 = **0.910714**; `outer_blocked` 123/150 = **0.820000**
* leaks span **5 of 6 families** -> the "not concentrated in a single family" criterion PASSES

## Regression check against round 29

The 8 leak rules of `A_L4_commuting` are **exactly** the 8 leak rules of the round-29
control (`quartz_v1:157_2, 158_2, 159_2, 162_2, 163_2, 166_2, 167_2, 169_2`), rule-set
identity verified programmatically. The round-29 pooled 0.933 was an artefact of a sample
dominated by L=3 (52 of 120 rows, 0 leaks).

## Discriminating evidence (the new (b) regime)

Positives with an outer-blocked filler are certified `depth = infinity > H'`
(`.workbuddy/state/r30/e123b_certification.json`, 31/32 L=4 instances). If outer blocking
alone were what produces "no escape", the mutated patterns in the `B_*` families should also
be escape-free. **They are not**: the outer-blocked regime has the *lowest* clean rate of the
two regimes (0.820 vs 0.911), and it is lowest at L=5 (0.745).

So "no escape" in the negative control is **not** produced by outer blocking alone. Mechanism,
read off the `closing_rule` column: 19 of the 42 leaks close through `pair_v1.self_inverse`,
which V1 only rejects at the **root**; after one or two licensed exchanges the filler sitting
on a rule qubit forms a self-inverse pair with a neighbouring pattern gate. A filler on a
fresh ancilla can never do this, which is exactly why the `all_commuting` regime is cleaner.
The remaining leaks close through other quartz rules (`quartz_v1:6_2` x6, `8_2` x6,
`508_3` x3, `599_4` x2, `518_3` x2, `519_3`, `601_4`, `166_2`, `24_2`).

Consequence for the pre-registered criterion: a mutation control that is clean only when the
filler is inert is **not** evidence that the theorem's mechanism is what blocks the escape.
Any future negative control must void pair-rule formation at depth >= 1, not only at the root.

## VOID / redraw accounting

Void candidates rejected (V1 pair rule / V2 root-reducing / V3 new library template /
V4 pattern still occurs), summed over all attempts:

| family | attempts | V1 | V2 | V3 | V4 | NO_VALID_MUTATION rows |
|---|---|---|---|---|---|---|
| A_L3_commuting | 56 | 0 | 0 | 0 | 0 | 0 |
| A_L4_commuting | 56 | 0 | 0 | 0 | 0 | 0 |
| A_L5_commuting | 86 | 7 | 0 | 23 | 0 | 0 |
| B_L3_blocked | 215 | 120 | 8 | 0 | 42 | 3 |
| B_L4_blocked | 184 | 96 | 2 | 14 | 18 | 2 |
| B_L5_blocked | 389 | 253 | 24 | 57 | 4 | 5 |

Total void candidates 638; 10 rows exhausted every candidate and are `NO_VALID_MUTATION`
(excluded from scoring, reported). 0 rows truncated — every scored row is EXACT.

## Auxiliary family

`B_L3_blocked` is excluded from the per-family minimum: the frozen library contains only
6 outer-blocked filler placements at L=3 (6 of the 13 L=3 rules), so 40 distinct listings
cannot be built without reuse. It is reported in full and counted in the totals.

## Reproduce

```
.venv/Scripts/python.exe docs/review/science_boost/2026-12-07_w2b_negcontrol/e124_stratified_negative_control.py
```

Deterministic: 328 jobs, 6 workers, `state_budget=60000`, `time_budget=20s`,
wall 1.672 min, 20,780 expanded states. Read-only on `data/`, `release/`,
`docs/manuscript/`.
