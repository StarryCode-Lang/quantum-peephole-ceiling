# E131 — negative control with depth-0..2 VOID rules (round 31, W2b / NA-2)

## What changed vs round 30

Round 30 (E124) failed its gate: scored 318, clean rate **0.867925 < 0.95**. The leak
mechanism was localised there: 19 of 42 leaks closed through `pair_v1.self_inverse`
at depth >= 1, because VOID rule V1 inspected only the **root** state.

This run changes exactly one thing, pre-registered in `protocol.json`
(sha256 in `protocol.sha256.txt`):

| rule | round 30 | round 31 |
|---|---|---|
| V1 | pair rule at **root** only | `V1_pair_rule_depth`: pair rule at any state of depth **0..2** |
| V2 | `cost_delta < 0` at root only | `V2_reducing_depth`: **any** cost-reducing action (pair **or** quartz template) at depth **0..2** |
| V3 | mutated gate inside a root quartz rule span | unchanged |
| V4 | original pattern word still occurs | unchanged |

V2' is what the round-30 hard requirement *"after mutation, forcibly check whether a
pair **or other template** is formed"* asks for; V1' alone would have left the 23
non-pair round-30 leaks (`quartz_v1:6_2`, `8_2`, `508_3`, `599_4`, `518_3`, `519_3`,
`601_4`, `166_2`, `24_2`) untouched. The deep scan is a **structural** property of the
mutated listing's rewrite graph; it is deliberately not derived from the horizon escape
search (a control that voids every escaping candidate would be circular).

## Result

| family | filler | gate | attempted | scored | clean | leaks | clean rate |
|---|---|---|---|---|---|---|---|
| A_L3_commuting | all_commuting | yes | 60 | 60 | 60 | 0 | 1.000000 |
| A_L4_commuting | all_commuting | yes | 60 | 50 | 49 | 1 | 0.980000 |
| A_L5_commuting | all_commuting | yes | 60 | 60 | 60 | 0 | 1.000000 |
| B_L3_blocked | outer_blocked | no (aux) | 66 | 36 | 36 | 0 | 1.000000 |
| B_L4_blocked | outer_blocked | yes | 60 | 60 | 60 | 0 | 1.000000 |
| B_L5_blocked | outer_blocked | yes | 60 | 60 | 60 | 0 | 1.000000 |

* scored = **326** (>= 120), min gate-family scored = **50** (>= 40)
* overall clean rate = **0.996933 >= 0.95 -> the cleanliness criterion PASSES**
* by filler regime: `all_commuting` 169/170 = **0.994118**;
  `outer_blocked` 156/156 = **1.000000**
* robustness seeds 1..4 (exploratory, 10 rows/family each): 60/60 clean, 0 leaks, 0 truncated

### Gate status: FAIL, for one criterion only

`leaks_not_concentrated_in_one_family` = `n_leaks == 0 or leaks span >= 2 families`.
There is exactly **1** leak, so it necessarily sits in a single family and the
criterion as literally pre-registered is unsatisfiable at n = 1. This is a defect of
the criterion, not of the control: the criterion was written to detect red-team C7
(*the control group is drawn from the same place as the failure*). That concern is
repaired — see below. The literal criterion is reported as FAIL rather than rewritten.

## The residual leak: exact mechanism

```
family       A_L4_commuting  (all_commuting filler)
rule_id      quartz_v1:523_3:41c3b35f3d78->cb10e0116b9a:to_anchor
gaps         0;2;0     H' = 5
mutation     cx@1 -> h
status       EXACT_ESCAPE, depth = 5
closing_rule pair_v1.self_inverse
depth_closed 5      <-- the pair rule is applied from a state at depth 4
```

The deep scan covers states of depth 0..2. This pair forms at **depth 4**, i.e. one
step before the horizon `H' = 5`. **Depth 0..2 is necessary but not sufficient**: the
correct condition is "no cost-reducing action available at any state of depth
`0 .. H'-1`", which is depth-dependent. A depth-`H'-1` scan was **not** run: at
branching factors seen here it exceeds any affordable node budget (the depth-2 scan
already needed 2,543 V1' + 14,320 V2' candidate evaluations across 717 rows), and a
budget-truncated scan would void almost every candidate. This is the concrete next
step, not a result.

Note the leak is **not** one of the 8 round-29/round-30 `A_L4` leak rules
(`quartz_v1:157_2, 158_2, 159_2, 162_2, 163_2, 166_2, 167_2, 169_2`), so the C7
"same rule set as the falsified family `R_L4_121`" defect does not recur.

## Mechanism evidence: the round-30 ordering is REFUTED as a point estimate

Round 30 found `outer_blocked` **dirtier** (0.820000) than `all_commuting` (0.910714),
lowest at L=5 (0.745), and concluded "no escape is not produced by outer blocking alone".

After the deep VOID fix the ordering **reverses**: `outer_blocked` 1.000000 vs
`all_commuting` 0.994118. Stratified bootstrap (2,000 resamples, resampled within
family) on the difference `all_commuting - outer_blocked` gives a 95 % interval of
**[-0.017647, 0.0]**, which **contains 0**.

So the honest statement is: **the round-30 ordering does not survive the fix, and the
reversal is not statistically distinguishable from zero either.** With exactly one
surviving leak the contrast has essentially no power. The round-30 conclusion
("outer blocking alone does not produce no-escape") is therefore **not** confirmed by
this run; it is also not refuted — it is simply no longer testable at this leak count,
because the deep VOID fix removed the very leaks it was built on. Re-testing it needs
a panel that is *not* pre-cleaned of depth-<=2 templates, which is a different
experiment (and would no longer be a valid negative control).

## Panel amendment (declared)

Run A used the round-30 panel (`A_L5_commuting` limited to the first 28 L=5 rules x 2
gap vectors = 56 jobs). After the deep VOID fix 32 of those 56 candidates were
`NO_VALID_MUTATION`, so the family scored only 24 < 40 and failed the per-family
criterion for a reason unrelated to cleanliness. The panel was widened to **all 169**
frozen L=5 rules, same gap vectors, same VOID rules, same horizon. Run A is preserved
verbatim in `runA_first_n28/` (scored 290, clean 0.996552, leaks 1, A_L5 scored 24).
The amendment only adds rules to an existing family; it adds no family, threshold or
favourable slice. It is labelled exploratory in `protocol.json`.

## VOID accounting (summed over all 717 attempted rows)

| code | count |
|---|---|
| `V4_pattern_still_occurs` | 356 |
| `V3_new_library_template` | 9,280 |
| `V1_pair_rule_depth` (depth 0..2) | 2,543 |
| `V2_reducing_depth` (depth 0..2) | 14,320 |
| `V5_scan_budget_exceeded` | **0** |

`V5 = 0` matters: the deep scan never hit its 400-node budget, so every depth-0..2
verdict is complete, not budget-truncated. 391 rows exhausted all 24 attempts x 3
replacements and are `NO_VALID_MUTATION` (excluded from scoring, reported).
**0 rows TRUNCATED** — every scored row is EXACT.

## Denominators

* attempted rows **717**, scored **326**, censored **391** (all `NO_VALID_MUTATION`),
  truncated **0**
* unique listings = 717 (checked programmatically), unique circuits = 124 rule_ids

## Auxiliary family

`B_L3_blocked` is excluded from the per-family minimum, as in round 30: the frozen
library yields only 66 outer-blocked L=3 listings and 30 of them were
`NO_VALID_MUTATION`, so 40 distinct scored listings are unreachable. Reported in full
and counted in the totals.

## Declared scope

The panel is finite. "0 leaks" supports **only**: the frozen rule library
`data/v13/e43_quartz_rule_import/generation_a/rule_library.json` at
`rule_scope='full'`, lengths L in {3,4,5}, exactly the gap vectors listed per family,
and exactly the outer-blocked placements enumerated by `blocked_placements()`. It says
nothing about other gap vectors, other lengths, other libraries, or the semantic
(matrix) layer. Per the known trap, the engine's `_commutes` is a syntactic classifier
and is over-conservative, so every "no action available" statement here is a
reachability **lower bound** on the syntactic layer, not a semantic claim.

## Not covered

* a depth-`H'-1` VOID scan (would close the residual leak) — not run, see above
* the semantic matrix oracle — this run is syntactic only
* seeds 1..4 ran only on a 10-row/family panel (`robustness_seeds.jsonl`), exploratory
* no claim about L = 2 or L >= 6

## Reproduce

```
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w2b_negcontrol/e131_deep_void_negative_control.py
.venv/Scripts/python.exe docs/review/science_boost/2026-12-15_w2b_negcontrol/e131_deep_void_negative_control.py --seed 1 --rows-per-family 10 --no-write
```

Deterministic; 1 worker process; wall 1.473 min for the confirmatory run. Read-only on
`data/`, `release/`, `docs/manuscript/`, `src/`.
