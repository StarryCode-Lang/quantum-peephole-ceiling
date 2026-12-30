# Q-Reach Native Rust Rewrite Search Engine

Pure-`std` Rust rewrite-search engine compiled directly with `rustc` to a `cdylib`
and driven from Python through `ctypes` (zero external crates, zero network access,
no `pip`/`cargo` dependencies). It replaces JSON canonical strings and SHA-256 keys
with packed integer gates, a lossless angle intern table, an exact canonical
qubit-topology rule index, and an open-addressing arena state table.

## 1. Build

```bash
python native/build.py
# -> native/bin/qreach_engine.dll  (Windows; .so on Linux, .dylib on macOS)
```

`native/build.py` invokes:

```bash
rustc -O --edition=2021 --crate-type=cdylib -C opt-level=3 -C codegen-units=1 \
  native/src/lib.rs -o native/bin/qreach_engine.dll
```

Source layout (`native/src/`):
- `lib.rs` — C ABI exports, arena nodes, exact BFS, IDA*, Beam, SA, result serialization.
- `rule.rs` — binary config parser, canonical topology index, parameter-expression
  evaluator (RPN stack machine), pattern/pair/exchange successor generation.
- `table.rs` — angle normalization & lossless interner, fast hasher, single-probe
  open-addressing visited table with exact slice equality checks.

Python wrapper package (`src/engine/`):
- `encoding.py` — `GateLike` normalization, 64-bit metadata packing, angle bit conversion.
- `rules.py` — Quartz and discovered rule loaders, `parameter_binding` AST/RPN compiler,
  binary rule serializer, `materialize_wire_perm`.
- `_native.py` — ctypes prototypes and handle lifecycle (auto-builds if DLL missing).
- `search.py` — `EngineSession`, `search_window`, `SearchResult` (persistent session cache).
- `windows.py` — fast OpenQASM 2 parser, active-qubit compaction, real/random window sampling.
- `verify_crosscheck.py` — exact min-cost parity vs Python references + matrix unitary checks.
- `selftest.py` — encoding, wire-order safety, conjugation/non-adjacent rules, subsequence
  safety, discovered-rule formats, algorithms, and 3000-call memory stability tests.

## 2. Gate and angle encoding

**External FFI representation** (`2 x u64` words per gate):
```
word0 = gate_type_id | (q0 << 8) | (q1 << 16) | (q2 << 24)   # absent q1/q2 = 255
word1 = float64 bits of angle, or 0x7ff8000000000000 (NaN) for angle=None
```
Supports qubit indices `0..254` (i.e. well beyond 64 qubits) and up to 255 gate types.

**Internal Rust state** (`1 x u64` per gate):
```
bits  0..8  : gate_type_id (8 bits)
bits  8..16 : q0 (8 bits)
bits 16..24 : q1 (8 bits)
bits 24..32 : q2 (8 bits)
bits 32..64 : angle_id (u32, 0 = None)
```
`angle_id` indexes an exact Rust intern table (`normalized f64 -> u32`). Normalization
is a bit-for-bit port of baseline `normalize_angle` including CPython float `%`
semantics. Canonical IEEE-754 bits map bijectively to IDs, so parameter angles are
**exact and lossless** (no `pi/256` rounding error; round-trip error is literally 0).
State identity compares packed `u64` slices with exact equality (zero hash-collision
merges; hash values are only used to probe the table).

## 3. Rule formats and matching semantics

### 3.1 Quartz rules
`load_quartz_rules(rule_scope="full"|"e44_core_v1")` loads the 1474 Quartz rules from
`data/rules/quartz_rule_library.json` (`full` has 12 empty-source rules that baseline
never matches on either; 1462 non-empty pattern rules are loaded). Source `params`
bind source labels (`P0`, `P1`) from matched gate angles using baseline `angles_equal`
(tolerance `1e-10`, unconditional last-value overwrite). Target `params` evaluate
`parameter_binding` expressions in Rust:
- `{"P0": 1}` linear coefficient dicts — reproduced in exact baseline `sum` order;
- math strings such as `"2 * P0"`, `"P0/2 + pi"` (safe AST whitelist -> RPN);
- explicit RPN lists.

The auxiliary `pair_v1` rules and `structural_exchange_v1` syntactic commutation
rules from the 1488-entry JSON are implemented natively and toggled via
`include_pair=True` and `commutation_mode="syntactic"` (options for commutation:
`"none"`, `"syntactic"`, `"syntactic_cx"`), matching
`certified_landscape.legal_actions` exactly.

### 3.2 Discovered / miner rules
`load_discovered_rules(path_or_dict)` accepts:
```json
{"schema": "qreach.rules.v1", "rules": [
  {"id": "r1", "num_qubits": 3,
   "lhs": [{"name": "cx", "qubits": [0, 1], "angle": null}],
   "rhs": [{"name": "h", "qubits": [0], "angle": null}],
   "angle_key": null, "proof_overlap": 0.99, "family": "mined"}
]}
```
Also accepts Quartz `source`/`target` dicts, `param`/`params` symbolic labels,
`parameter_binding` expressions, and `match_mode: "subsequence"`. Extra metadata keys
(`cost_delta`, `non_adjacent`, `span`, `angle_key`, `proof_overlap`, etc.) are ignored.

### 3.3 Physical adjacency vs listing contiguity; conjugation rules
- `match_mode="contiguous"` (default): `lhs` matches consecutive positions in the
  gate listing, mapped by an **injective qubit bijection** onto **arbitrary physical
  qubit indices** (non-adjacent physical qubits fully supported). Qubit labels
  canonicalized by first-appearance order form an exact index key (`canon_map`):
  a candidate rule is only visited if its qubit topology is provably isomorphic to
  the matched circuit slice. Template qubits used only in `rhs` are permuted over
  unused actual circuit qubits (identical output set to baseline).
- `match_mode="subsequence"`: `lhs` matches an ordered non-contiguous subsequence.
  For unitary soundness, a candidate is emitted **only if every intervening
  unselected gate acts on qubits disjoint from all matched gates**. This guarantees
  the matched gates can be commuted together before applying `lhs == rhs`.
- **Conjugation / context rules** `L ; S -> S' ; R`: represent natively as
  `lhs = L + S`, `rhs = S' + R` with `match_mode="contiguous"`.
- **`wire_perm` contract**: the engine never silently permutes external line order.
  Non-identity `wire_perm` raises `ValueError`. Materialize output permutations into
  explicit trailing `swap` gates with `materialize_wire_perm(rhs_ops, wire_perm)` (or
  manually append SWAPs) and re-verify unitarity before searching.

## 4. Cost models

- Default `weights=None`: weight `1` per gate -> `cost == len(gates)`, identical to baseline.
- `weights={"cx": 10, "cz": 10, ...}` or `weights="2q"` (`cx,cz,swap,ecr` weight 10, others 1)
  or custom sequence of weights by gate type.

## 5. Search algorithms and honest statuses

All search methods share one C ABI call; Rust spawns **zero** threads and runs on the
calling Python thread. Internal `EngineSession` locks serialize concurrent Python
callers sharing an angle table.

### BFS (`method="bfs"`)
Exact frontier BFS with visited deduplication on state key (matches baseline state
set). With `stop_on_escape=False` (default) explores the complete depth `< horizon`
frontier and returns the exact minimum cost among all states at depth `<= horizon`.
Statuses:
- `EXACT_ESCAPE` — improved and search complete (or shortest-depth escape when `stop_on_escape=True`).
- `NO_ESCAPE_WITHIN_EXACT_FRONTIER` — complete frontier explored and no state beat `initial_cost`.
- `EXACT_BEST_AT_BUDGET` — truncated by `max_expansions`, arena memory cap, or time budget (never claims local optimality).
`SearchResult.exactness` distinguishes `EXACT_FINITE_HORIZON`, `EXACT_SHORTEST_ESCAPE`, and `TRUNCATED`.

### IDA* (`method="ida"`)
Depth-limited IDA* targeting `cost < initial_cost`, with an admissible per-step maximum
weighted-cost reduction bound (computed from rule weights) and an exact transposition
table of exhausted `(state, remaining_budget)` entries. Statuses:
- `EXACT_ESCAPE` — improving path found and all smaller depth limits proven impossible (`exactness="EXACT_MIN_ESCAPE_DEPTH"`).
- `NO_ESCAPE_WITHIN_EXACT_FRONTIER` — horizon exhausted completely with no improvement.
- `EXACT_BEST_AT_BUDGET` — resource-truncated (improvement witness still valid, depth optimality not claimed).

### Beam search (`method="beam"`)
Layered beam of width `beam_width` ordered by `(cost, depth, seeded hash tie-break)` with
per-layer state deduplication, tracking the global best candidate seen. Statuses:
`BEAM_COMPLETE` or `BEAM_BEST_AT_BUDGET`, `exactness="HEURISTIC"`.

### Simulated annealing / plateau escape (`method="sa"`)
Reservoir-sampled uniform successor proposals, Metropolis acceptance with geometric
cooling, short tabu memory to suppress immediate back-and-forth oscillation, and
random/elite restarts on stagnation. Statuses: `SA_COMPLETE` (step budget reached) or
`SA_BEST_AT_BUDGET` (time budget reached), `exactness="HEURISTIC"`. Path witness includes
every intermediate state along the recorded best chain.

## 6. C ABI and Python API

C exports (`native/src/lib.rs`):
| Symbol | Purpose |
|---|---|
| `qreach_engine_new(ptr, len) -> *mut Engine` | Parse binary rule/weight config once, return handle |
| `qreach_engine_free(handle)` | Free engine (angle table, rules, index) |
| `qreach_search(handle, input_ptr, n_gates, num_qubits, method, horizon, max_expansions, time_budget_ms, beam_width, stop_on_escape, max_gates, seed, sa_temp, sa_cooling, sa_restart) -> *mut Vec<u64>` | Run one search; returns opaque result vector pointer |
| `qreach_result_data(res)`, `qreach_result_len(res)` | Borrow pointer/length of result `u64` buffer |
| `qreach_result_free(res)` | Free result vector (called from Python `finally`) |
| `qreach_last_error_ptr()` | NUL-terminated error string when handle/result is null |

Result buffer contains a 16-word header (status, flags, initial/best cost, expanded,
generated, pruned, states seen, path steps, best gate count, extra, reason code),
best gates in external 2-word format, per-step `(rule_tag, location)` pairs, and every
intermediate path state with length prefix. `catch_unwind` wraps all extern entry points
so Rust panics never cross the FFI boundary undefined.

Python usage:
```python
from src.engine import EngineSession, search_window, load_discovered_rules

# Convenience single-shot (uses an internal persistent session cache for default rules)
res = search_window(gates, num_qubits=3, method="bfs", horizon=4)

# Recommended for repeated windows / benchmarks: reuse compiled rules once
with EngineSession(rule_scope="full", include_pair=True, commutation_mode="syntactic") as sess:
    res = sess.search(gates, num_qubits=3, method="bfs", horizon=4, max_expansions=200_000)
    beam = sess.search(res.best_gates, num_qubits=3, method="beam", beam_width=64, horizon=30)
    print(res.best_cost, res.initial_cost, res.status, res.wall_time_s, res.gate_savings)

# Combining discovered rules with Quartz
extra = load_discovered_rules("data/discovered_rules/verified_rules.json")
sess = EngineSession(load_quartz_rules("full") + extra, weights="2q")
```
`SearchResult` fields: `best_gates`, `initial_cost`, `best_cost`, `cost_metric`,
`expanded`, `generated`, `pruned`, `status`, `horizon_steps`, `wall_time_s`, `path`
(rule id, tag, location), plus `path_states`, `states_seen`, `num_qubits`,
`resource_reason`, `exactness`, `extra`, and convenience properties `improved`,
`gate_savings`, `cost_savings`, `landscape_state`, `to_dict()`.

## 7. Resource and verification discipline

- Automatic BFS `max_gates` uses the rigorous bound `initial_len + horizon * max_step_len_inc`
  so horizon-reachable states are **never** pruned by the gate-length limit.
- Arena safety caps (1,000,000 nodes / 24,000,000 arena words for BFS) prevent memory
  runaway; hitting them is reported as budget truncation (`EXACT_BEST_AT_BUDGET`),
  never as exact optimality.
- Self-tests verify working-set growth is negligible (<1 MB over 3000 searches).
- All equivalence checks use only local-rule unitary preservation (no dense unitary
  matrices constructed inside the search engine).

## 8. Verification and benchmark results (measured on this host)

All timed single-core runs used `OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=MKL_NUM_THREADS=1`
and sequential execution (no Python process pools in timed sections, Rust spawns 0 threads).

### 8.1 Exactness and unitary verification (`runs/rust_engine/crosscheck_report.json`)

140 diverse windows (90 real QASM windows from `data/benchmarks/**` + 50 random
`{h,x,rz,cx,s,t,cz}` windows, active qubits 2–5, length 6–20), **all at exact horizon H=3
and unbounded state budget (`state_budget=None`)**:

| Rule scope | Exact min-cost match vs `search_landscape` + tuple-key Python BFS | Per-window `expanded` count match | Final + every path-state unitary pass (global phase tol 1e-9) | Extra beam/SA/IDA unitary pass |
|---|---:|---:|---:|---:|
| Quartz `full` + pair + syntactic exchange | **140/140 = 100%** | **140/140 = 100%** | **140/140 = 100%** | **420/420 = 100%** |
| `e44_core_v1` + pair + syntactic exchange | **140/140 = 100%** | **140/140 = 100%** | **140/140 = 100%** | — |

- Baseline `search_landscape` H=3 wall sum (`full`): **67.22 s** vs Rust **0.588 s**.
- Self-tests (`python -m src.engine.selftest`): **7/7 groups pass**, including 3000 searches
  with **0.00 MB** working-set growth (no FFI memory leak), non-identity `wire_perm`
  rejection, SWAP materialization correctness on basis states, and subsequence soundness.
- Extra independent symbolic verifier check (`native/symbolic_check.py` ->
  `runs/rust_engine/symbolic_equiv_report.json`): on the 6/140 windows inside
  `independent_equiv.py`'s H-free domain, 5 pass symbolically directly and the 1 remaining
  case (`rz(0.272+0.286+0.3)` merged to `rz(0.8579999999999997)`) is a 1-ulp symbolic-token
  key mismatch confirmed exactly equivalent by Qiskit `Operator` trace overlap
  (`1.0000000000000002`). **True unitary failures: 0.**

### 8.2 Single-core states expanded/sec (`runs/rust_engine/benchmark_report.json`)

120 harder real windows (length 12–40, active qubits 3–6), full-horizon BFS (`stop_on_escape=False`),
comparing Python clean BFS loop over baseline `legal_actions` (same transition semantics)
with persistent-session Rust BFS:

| Rule scope & budget | Python expanded/s | Rust BFS expanded/s | Aggregate speedup | Per-window speedup (median / min) | Windows ≥100x |
|---|---:|---:|---:|---:|---:|
| Quartz `full`, state budget 120 (same budget) | 181.1 | 58,266 (min-wall) / 51,287 (median-wall) | **321.7x** (min) / **283.2x** (median) | 291.3x / **119.6x** | **120/120 (100%)** |
| Quartz `full`, Rust budget 2000 (deeper budget) | 181.1 | 35,555 | **196.3x** | 188.0x / 62.2x | 114/120 (95%) |
| `e44_core_v1`, state budget 120 (same budget) | 687.7 | 89,149 (min-wall) / 83,868 (median-wall) | **129.6x** / **122.0x** | 127.5x / 71.5x | 101/120 (84%) |

Independent measurements by team-lead (60 random Clifford+T 16-gate windows, `e44_core_v1`, H=3):
60/60 exact `expanded` and `best_cost` parity; 101.5x end-to-end / 147.5x inner-wall speedup.

### 8.3 Pinned baseline crosswalk (`runs/rust_engine/crosswalk_report.json`)

200 standard windows from `baselines/pre_overhaul/baseline_windows.json` (`e44_core_v1`,
`include_pair=True`, `commutation_mode="syntactic"`), aligned to pinned
`engine_baseline.json` (`search_landscape(h=3, state_budget=20000)` = **609.94 states/s**):

- Exact agreement on all **200/200** windows: `expanded` totals both **3,624**, `best_cost`
  200/200 identical, mean saving **0.89** both, escape count **78** both.
- Rust BFS (`horizon=3, max_expansions=20000, stop_on_escape=False`):
  - Inner FFI wall: **145,075 states/s** -> **237.9x** vs pinned 609.94 states/s
    (**349.1x** vs in-process `search_landscape` rate under parallel-host load, **174.4x**
    vs Python clean BFS loop rate 831.8/s).
  - End-to-end Python session wall (packing + FFI + decode): **53,782 states/s** -> **88.2x**
    vs pinned 609.94 (host loaded by parallel agents during crosswalk; inner 237.9x).
- Exact horizon completion limits (wall budget `b`, `state_budget=20000`):

| Wall budget | Old engine 100% exact horizon / 90% horizon | Rust BFS 100% exact horizon / 90% horizon |
|---|---|---|
| 0.5 s | H=4 / H=5 (baseline-census pinned) | **H=6 / H=8** |
| 2.0 s | H=4 / H=6 (baseline-census pinned) | **H=6 / H=8** |

- Fixed wall-budget quality on these width-8 pinned windows: Rust portfolio (Beam+SA)
  reaches mean saving **0.94** at 0.5s, 1.0s, and 2.0s (100% unitary pass), matching the
  old engine's `0.94` escalation plateau and beating its H=3 default **0.89** saving, while
  exact search certifies two horizon levels deeper. On these already-tight 8-gate windows
  `tzap O3` mean raw saving is ~1.045 (its `NAM` metric saving is 0.315; see `engine_baseline.json`).

### 8.4 Same wall-budget quality on 120 harder windows (`benchmark_report.json`)

120 real windows (length 12–40, active qubits 3–6), `Quartz full` + pair + syntactic exchange,
unit gate cost (`len(gates)`), old baseline = clean Python BFS over `legal_actions` with the
same exact wall budget:

| Wall budget / window | Old Python BFS mean saving (max, improved %) | Rust BFS mean saving | Rust Beam+SA portfolio mean saving (max, improved %) | Rust portfolio mean expanded / window | Unit pass (portfolio) |
|---|---|---|---|---|---|
| 0.1 s (120 windows) | 1.91 (8, 65.0%) | 3.09 (71.7%) | **6.23** (26, **76.7%**) | ~2,931 (90x Python's 32.4) | **100%** |
| 1.0 s (120 windows) | 2.38 (8, 70.0%) | 3.47 (73.3%) | **6.46** (27, **78.3%**) | ~23,492 (**82x** Python's 286.5) | **100%** |
| 5.0 s (20-window subset) | 1.95 (8, 50.0%) | — | **2.70** (10, **60.0%**) | 21,275 (vs Python 701) | **100%** |

- Portfolio mean gate savings are **3.26x** and **2.72x** the old Python BFS at 0.1s and 1.0s.
  Portfolio mean wall is close to budget (0.15s vs 0.1s from beam inner budget-check granularity
  plus the two-stage call overhead, vs Python's 0.106s; 1.015s vs 1.0s).
  The earlier 5.0s subset run's SA completed its then-default 200k-step cap at ~2.18s mean wall; the step-cap behavior for
  `max_expansions=0` was subsequently fixed so `max_expansions=0` is now fully time-governed).
- External `tzap.optimize_qasm(level="O3")` on the same 120 windows: mean saving **5.575**
  (max 20, improved 82.5%, mean wall ~1.5–5 ms). Rust Beam+SA achieves **higher mean local
  gate savings** (6.23 at 0.1s, 6.46 at 1.0s vs 5.575) than `tzap O3` on this window set,
  while `tzap` improves a higher fraction of windows and is faster per call (different global
  compiler domain).

### 8.5 Discovered rules integration (`data/discovered_rules/verified_rules.json`)

All **4,800** rules from `rule-miner` load via `load_discovered_rules` and run in Rust. On
50 hard windows at 0.4s/arm Beam+SA budget (pair + syntactic exchange on all arms):
- B (Quartz full only): mean saving **4.70**, improved 74%, unitary 100%.
- C (`e44_core_v1` + 4,800 discovered): mean saving **4.84**, unitary 100%.
- C-pure (discovered only): mean saving **4.04**, unitary 100%.
- D (Quartz full + 4,800 discovered): mean saving **4.94** (max 21), unitary 100%.

Reproduce with:
```bash
python -m src.engine.selftest
python -m src.engine.verify_crosscheck
python native/benchmark.py --n-windows 120 --budgets 0.1,1.0 --extra-budgets 5.0 --skip-crosswalk
python native/crosswalk.py
python native/symbolic_check.py
```
