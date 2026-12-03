# E121 -- three engines x 31 circuits x 2 configs

## What ran
- Roster: 24 E105-PASS instances + 7 new QASMBench small (n<=10) circuits = 31 usable.
- Engines: qiskit, pytket, pyzx. Configs: effort_1 (low) / effort_3 (high).
- Rows: 186 (186 engine-config runs + invalid placeholders), certified scatter rows: 168.
- Wall: 14.16 min.

## Headline numbers
- Pooled MAE = 60.892857 gates, pooled Pearson r = 0.696785, sign agreement = 0.607143.
- Per engine: qiskit: MAE=45.896552, r=0.522228, pytket: MAE=64.648148, r=0.704084, pyzx: MAE=72.803571, r=0.840619.

## Honest boundary (do not soften)
Round 28 red-team A3 already showed the criterion's saving prediction is nearly uncorrelated with the
whole transpiler's saving (r=0.319).  This run widens the roster and adds an effort dimension; the
correlation is reported as measured.  The defensible claim is: **the criterion is a peephole
boundary check; it does not substitute for an engine and does not predict an engine's total saving.**
If pooled r is low here, that confirms A3; it is not a bug to be tuned away.

## Fail-closed
11 candidates/instances refused, each with a reason in protocol.json `roster.fail_closed`.
No circuit and no engine was silently dropped or substituted.
