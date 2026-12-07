# CO-3 / E125 - per-family and per-cell preregistered retest of E117

Protocol `protocol_e125.json` sha256 `1cde5c1abc31965f901e42a2dfb9541f6a74175072fa51c2f1df898ec03f9cc7` was written and
hashed before any confirmatory measurement was run. Frozen prediction
`predictions_new.json` sha256 `e6ed6c7120b9b415b08c0b0d475c8583e769b1bb607e72fa49712ee98a2cda31` was sealed before
the measurement process started.

## What was done

1. **regression arm** - re-aggregation of the 37,352 already-seen v19 E117 rows,
   per family and per circuit cell, under both denominators, plus a 2,000
   replicate cluster bootstrap resampling **circuits** within family.
   This arm is *not* confirmatory evidence.
2. **confirmatory arm** - 26 new circuits that never participated in the design
   (cnot_dihedral and iqp seeds 5/6/7 at n = 6/8/10/12; theorem7 at n = 14/16
   because the constructor takes no seed). QASM sha256 of every new circuit was
   checked against the 60 E117 circuits: 0 collisions.

## Two denominators

| arm | unique windows (D1) | window x horizon rows (D2) |
|---|---|---|
| regression | 18,676 | 37,352 |
| confirmatory | 3499 | 6998 |

E117's 30,000 floor is met only under D2. Under D1 the regression arm has
18,676 windows, below the floor.

## Result

Both preregistered thresholds are met on the confirmatory arm; the extra
slice-level check `T2b` is **not** met on the regression arm
(cnot_dihedral n6 width 16 = 0.845874 < 0.85).

`over_prediction` is 0 in both arms, but it is a structural property of a
one-sided bound and is satisfiable by the trivial constant-0 predictor, so it is
reported as a diagnostic only (W6b E117-06).

## Baselines

| baseline | exact rate (all) | gates missed (all) |
|---|---|---|
| B0 zero gain | 0.328808 | 11,143 |
| B1 pair only | 0.743927 | 3,249 |
| B2 existing closure | 0.984996 | 125 |
| B3 exact search | 1.0 by definition | 0 |

Misprediction cost of the closure on the confirmatory arm: 125 gates missed over
6,998 rows (0.0179 gates per row), 108 of them in cnot_dihedral.

## Limitations

See `summary.json` -> `known_limitations`. The most important one: the B3
equal-budget cost comparison is **not** resolved, because the predictor's
`closure_action_calls` and the search's `expanded` count different things.

## Not done

- no new *family* was introduced; the confirmatory arm is new circuits only
- no width 32 extrapolation (W6b E117-05 explicitly warns against it)
