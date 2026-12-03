# Round 29 / W2 — E117 (out-of-sample effect size) and E118 (n = 11..13 exceptions)

Two experiments, one gate item each. Everything here was produced by
`scripts/e117_oos_effect_prediction.py` (`--phase predict|measure|summarise`)
and `scripts/e118_exception_search_n11.py`. No pre-existing file under `data/`,
`release/`, `docs/manuscript/` was touched.

## E117 — G-T4-3-OOS: does the effect-size law survive off its own panel?

E107 measured exact 0.99267 / MAE 0.007721 on 35,745 rows, but its criterion
(neutral-prefix closure, neutral cap 64, greedy tie-break, horizons 2 and 3)
was read off windows of the same 54 circuits. The 0.99 is in-sample by
construction. E117 freezes the prediction first and only then measures.

**Holdout.** Three families that appear nowhere in the E107 panel
(QASMBench 24 passed + MQT 30):

| family | generator | why it is not the panel |
| --- | --- | --- |
| `cnot_dihedral` | `generator_v2` `CNOT_DIHEDRAL` | only {X, S, CNOT}; no rotation gate at all |
| `iqp` | `real_benchmarks.make_iqp` | H^n / diagonal RZ+CZ / H^n; every 2q gate diagonal |
| `theorem7` | `hardness_families.make_theorem7_hardness_family` | identity-with-separators, R1 = 0; the adversarial case for a greedy closure |

Sizes {6, 8, 10, 12} × seeds {0..4} × widths {4, 6, 8, 16}, at most 200 windows
per (circuit, width): 60 circuits, 18,676 windows, 37,352 window×horizon rows.

**Order of operations (verifiable).** `protocol_e117.json` was written before
any criterion ran, with thresholds fixed. `predictions.json` (2,320,061 bytes,
18,676 rows) was then written by a standalone `--phase predict` process, which
exited after 326.5 s; its sha256 `118990d01f2f6bf5…` was stored in the protocol.
A separate `--phase measure` process started 9.11 s later, re-hashed the file,
`json.load`ed it from disk, refused to run on mismatch or on a shape violation,
and never imports the predictor — `criterion_recomputed: false` in
`comparison.json`. `attestation.json` records the two UTC timestamps, the byte
count, and a *replay* of the predictor on 400 frozen windows (0 mismatches);
the replay is verification only and is never used to score the gate. The
measurement used only `search_landscape_horizons_compact` (state_budget
20,000, 30 s cap, E107's constants).

**Denominators (censoring trio).** n_total = 37,352, n_censored = 0,
n_scored = 37,352 — no row was truncated, so the censoring rule never binds
here; `censoring.censored_by_{family,n,horizon,width}` are all empty. The
count is taken from `measurements.csv` rows, not from the plan.

**Result (pooled, scored rows; every row was EXACT, none truncated):**

| subset | n_scored (n_censored) | exact | MAE | over | max abs err |
| --- | --- | --- | --- | --- | --- |
| pooled | 37,352 (0) | 0.979921 | 0.022382 | 0 | 3 |
| h = 2 | 18,676 (0) | 0.982063 | 0.019115 | 0 | 2 |
| h = 3 | 18,676 (0) | 0.977779 | 0.025648 | 0 | 3 |
| cnot_dihedral | 21,016 (0) | 0.964503 | 0.039589 | 0 | 3 |
| iqp | 10,976 (0) | 0.999636 | 0.000364 | 0 | 1 |
| theorem7 | 5,360 (0) | 1.000000 | 0.000000 | 0 | 0 |

All four gate conditions hold: exact ≥ 0.90, MAE ≤ 0.20, over-prediction = 0,
window×config = 37,352 ≥ 30,000 → **PASS**.

**Panel check for the claim.** `data/v18/e107_effect_size_law/window_effect.csv`
carries only the panel values `['mqt', 'qasmbench']` over 54 circuits, and no
circuit name contains `dihedral`, `iqp` or `theorem`. That check is recomputed
by the summariser and stored as `holdout.oos_panel_check`.

**What the out-of-sample number means.** Exactness drops 1.27 percentage points
and MAE grows 2.9× relative to E107's in-sample fit — the law survives, but it
is not as tight as the in-sample number suggests, and nearly all of the decay
sits in one family (`cnot_dihedral`, 0.9645 / 0.0396; its h = 3 slice is
0.9609). `iqp` and `theorem7` come in at 0.9996 and 1.0000. The correct
citation is therefore "0.98 on unseen families", not "0.99".

**Zero over-prediction is structural, not evidence.** A closure path is a legal
path of at most h actions from the window root, so its saving cannot exceed the
optimum the search finds; over-prediction can only appear through a status or
cost-accounting bug. Read the 0 as a consistency check, not as a fitted result.

**Deviation, disclosed.** The pre-registered compute floors were window×config
≥ 30,000 and wall ≥ 20 min. Combos landed at 37,352 (+25%), but wall was
16.5 min (predict 326 s + measure 664 s) — 3.5 min short. Windows were not
thinned and no threshold moved; the run simply executes faster than budgeted.
`summary.json.compute` carries `wall_floor_min` and `wall_shortfall_min`.

## E118 — G-T4-2(n=11..13): do the two invariants hold one size up?

E111 closed n = 6..10 with FP = 0, TP > 0 at every size, depth exact on every
TP. E118 repeats the same criterion (E105 L2 ladder, unchanged) at n = 11, 12,
13 with `generate_circuit(n, depth=12, seed)`, seeds {0..7}, widths {8, 16, 32},
state_budget 20,000, and a matched n = 10 reference on the same stride rule
(first 40 starts per cell), because E111 did not record expansions.

| n | windows | TP | FP | FN | TN | depth exact on TP | expansions |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 (ref) | 960 | 1,539 | 0 | 4 | 377 | 1.000 | 65,985 |
| 11 | 5,180 | 7,847 | 0 | 8 | 2,505 | 1.000 | 262,624 |
| 12 | 5,612 | 8,324 | 0 | 6 | 2,894 | 1.000 | 278,368 |
| 13 | 5,909 | 8,943 | 0 | 0 | 2,875 | 1.000 | 314,407 |

FP = 0 and TP ≥ 1 at every test size, depth exact on every TP row →
**PASS** (G-T4-2 extends to n = 13). 17,661 windows, 35,322 rows, zero rows
truncated: the 20,000-state budget was never reached, so nothing here is a
censored measurement.

**State growth: the expected explosion does not happen.** On the matched
windows the per-window expansion count is 0.80× (n = 11), 1.04× (n = 12) and
0.84× (n = 13) of n = 10. At fixed window width the local action space does not
grow with the register; what grows is the number of windows per circuit, because
`available = gates - width + 1` grows with circuit length. Projected per
circuit that is 4.3× / 6.1× / 5.1× the n = 10 work. So "state explosion" at
n = 11..13 is a *quantity of windows* effect, not a branching-factor effect —
which is also why the 20,000 budget is never touched.

**New observation (not a gate item).** E111 had FN = 0 everywhere; here the
reference and n = 11, 12 carry 4, 8 and 6 FN rows — windows where L2 predicts
depth > h but the search escapes within h. These are completeness misses of the
depth certificate, not false positives, and they do not move G-T4-2. They are
worth a targeted look next round (the L2 ladder is depth-bounded at 2 neutral
prefixes).

**Deviation, disclosed.** Compute floor was ≥ 1e6 expansions and ≥ 12 min wall.
Wall came in at 28.6 min (floor met), expansions at 921,384 — 78,616 short
(92.1% of the floor). The plan (17,661 windows) finished before its 1800 s
deadline, so the shortfall is a planning shortfall, not a truncation: at the
measured ~540 expansions/s single-core, the floor needs ~31 min of the plan
plus the reference row, i.e. roughly 19,000 windows. Windows were not thinned
after the fact and the deadline did not cut the sample (deadline_hit: false).

## Files

`protocol_e117.json`, `predictions.json`, `measurements.csv`,
`comparison.json`, `summary.json`, `protocol_e118.json`,
`window_rows_e118.csv`, `by_size_e118.csv`, `summary_e118.json`,
`attestation.json` (freeze proof, jointly hashed with the protocol),
`MANIFEST.json` (hashes every file above and this note; it does not hash
itself). CSVs use `lineterminator="\n"`, JSON is written with `newline=""`,
`summary.json` carries no timestamp.

`data/v19/e117_oos_effect_prediction/` holds an earlier snapshot of the E117
files taken by the round commit; it predates `summary_e118.json` and is not
regenerated here because `data/` is out of scope for this worker.
