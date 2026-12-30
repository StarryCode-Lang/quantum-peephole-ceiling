# Wire-label and implicit-permutation contracts at cross-compiler boundaries (`WC-1`–`WC-3`)

Date: 2026-12-30. Namespace `WC-*` (Wire Contract), registered in `THEOREM_REGISTRY.md`.
Scope: concrete (parameter-free) pure-unitary circuits on singly-indexed wire labels
`Λ = {(reg_name, index)}` with `|Λ| = n`; unitary equivalence under the global-phase contract
`U ≃ U'` iff `U' = e^{iθ} U` for some real `θ` (equivalently `|Tr(U† U')| = d = 2^n` by
Cauchy–Schwarz equality on unitaries, as in `PC-1`).

**Honesty / prior-art boundary.** The linear algebra below (Cauchy–Schwarz trace equality,
permutation matrices, composition of bijections) and the facts that pytket uses lexicographic
`Qubit` ordering (pytket-qiskit issue #534), that `tk_to_qiskit` defaults to
`replace_implicit_swaps=False` (pytket-qiskit issues #411/#421, official docstring), and that
output permutations can be absorbed into compilation layout (SABRE; Peham–Burgholzer–Wille
§III; Shaik & van de Pol weak equivalence) are **prior art**. What `WC-1`–`WC-3` formalize and
prove for this cross-tool boundary is the **exact factorization convention between pytket's
`implicit_qubit_permutation()` map and explicit-command conversion**, the **exact layout
composition formulas and necessary/sufficient conditions**, and the **separation of concrete
verification oracles with explicit minimal counterexamples**. We do not claim to re-invent
permutation groups, trace equivalence, or layout permutation freedom.

## Notation

- `S_π` for a permutation `π` of labels `Λ`: permutation operator on `(C²)^{⊗Λ}` that **moves the
  qubit state on wire `l` to wire `π(l)`** (on basis states `S_π |b>` has value `x_l` at wire
  `π(l)`). `S_π` is unitary and `S_π ≠ I` iff `π ≠ id`.
- For a pytket circuit `C_tk`, let `pd: Λ → Λ` be `C_tk.implicit_qubit_permutation()` (a bijection
  on finite `Λ`: dict maps input unit `u` to traced output unit `v`; for circuits with implicit
  permutations `pd` is a permutation `p` of `Λ`, and identity when `has_implicit_wireswaps=False`).
- `U_exp`: unitary of the **explicit command DAG only** in Qiskit conversion
  `q_def = tk_to_qiskit(C_tk, replace_implicit_swaps=False, perm_warning=False)`, expressed on
  positional order of `q_def.qubits` (whose labels are `pre_labels[j]`). Let `pos_pre(l)` be the
  position in `q_def.qubits` of label `l`, and `pos_ref(l)` the position in reference circuit
  `qc_in.qubits` of label `l`.

## `WC-1` (Factorization of implicit permutation vs. explicit commands, and iff non-benignity)

**Statement.**
1. (Factorization) For every pytket pure-unitary circuit `C_tk` on labels `Λ`, the full pytket
   unitary `U_tk` (the unitary realized after `replace_implicit_wire_swaps()`, which equals the
   pytket backend statevector semantics on labeled ports) satisfies, up to a single global phase:
   `U_tk ≃ S_p ∘ U_exp_on_ref_labels`, where `S_p` moves output content of explicit wire label `l`
   to label `p(l) := pd[l]`, i.e., for each reference position `i` (label `L = l_0[i]`):
   `ip_comp[i] = i` and `fp_comp[i] = pos_ref(pd^{-1}(L))` identifies the explicit circuit wire
   carrying logical output `L` (`U_full` row `m` = `U_exp` row `m'` with `m'` bit at
   `pos_ref(pd^{-1}(L))` equal to `m` bit at `pos_ref(L)`).
   Equivalently, expressed on `q_def`'s own positions `j`:
   `U_full_al = P_dir @ U_exp_pos` where `pi_on_pre[j]` = position in `q_def.qubits` of label
   `pd[pre_labels[j]]`? — **exact explicit formula used in code and verified below**:
   for reference logical label list `l_0` (`l_0[i]` = `qc_in` label at position `i`) and
   `inv_pd` (`pd[inv_pd[L]] = L`), define
   `ip_ref[i]` from explicit input wire with label `l_0[i]` and `fp_ref[i]` from explicit output
   wire with label `inv_pd[l_0[i]]`. Then the submatrix of `U_exp` with columns selected by
   input label `l_0[i]` and rows by output wire label `inv_pd[l_0[i]]` equals `λ U_tk` (`|λ|=1`).
2. (`iff` condition for default conversion soundness) `tk_to_qiskit(C_tk)` with default
   `replace_implicit_swaps=False` is globally-phase equivalent on labeled ports to `C_tk`'s
   full semantics **iff `p = id`** (equivalently `has_implicit_wireswaps == False`, since a
   non-identity bijection `pd` moves at least one wire's traced output port away from itself;
   concretely `p = id` is the exact computable criterion on `pd`). In particular, dropping a
   non-identity implicit permutation **never** preserves `≃` of the full unitary matrix, regardless
   of how symmetric `U_exp` is.

**Proof.**
1. In pytket's DAG IR, a circuit is a set of quantum operations connected by directed quantum
   wires; boundary `UnitID`s label external ports. `implicit_qubit_permutation()` traces from
   each boundary unit `u` along its quantum edge through the DAG to the terminal boundary unit
   `v = pd[u]`. The explicit command sequence `D` alone (without permuting ports) maps an input
   value placed at port `u` to the internal output edge incident to terminal unit `v = pd[u]`,
   whereas `replace_implicit_wire_swaps()` inserts explicit SWAP gates so that value ends at
   external port `u` (this is pytket's documented definition and code path: adding SWAPs between
   output `UnitID`s until path endpoints coincide). Hence when reading outputs by external port
   label `L` on `U_full`, that value came from terminal internal wire `u` with `pd[u] = L`, i.e.
   `u = pd^{-1}(L)`. Inputs enter explicit command `D` at input port label `L` (no implicit
   permutation is applied on the input side of `D`'s DAG). Selecting columns by input wire label
   `L` and rows by explicit wire label `pd^{-1}(L)` therefore recovers exactly `U_full` up to the
   global phase convention of matrix extraction (unitary trace overlap `= 1`, zero leakage,
   unitary error `= 0` checked directly by independent simulator). This is precisely the index
   formula implemented in `PushdownContract.composed_layout_pos`.
2. With default conversion, the produced circuit implements `U_exp` (`S_p` omitted). By part 1,
   `U_full ≃ S_p ∘ U_exp` up to global phase on the port-label identification. If `U_exp ≃ U_full`,
   then `U_exp = λ S_p U_exp` for `|λ|=1`; multiplying on the right by unitary `U_exp^{-1}` gives
   `I = λ S_p`, so `S_p = λ^{-1} I` is a scalar matrix. A permutation matrix `S_p` is scalar iff
   `p = id` (and then `λ = 1`). Contrapositive: whenever `p ≠ id`, default `tk_to_qiskit` is
   strictly non-equivalent (`≄`) to full pytket semantics. ∎

*Empirical machine check*: `max_abs_diff(U_full_from_replace_SWAPS - aligned(P_dir U_exp)) = 0.0`
on non-self-inverse and self-inverse benchmark instances, and unit tests
`tests/test_wire_contract.py` check rejection of identity-`pd` omission and all row permutations.

## `WC-2` (Zero-gate layout pushdown theorem and its exact scope boundary)

**Statement.**
Let `q_pre` be the explicit circuit from `WC-1` (explicit commands only, `has_implicit` held in
`contract`), and let `cr` be **any** routed unitary circuit on `N_phys ≥ n` physical qubits produced
by Qiskit `transpile(q_pre, ...)` with `initial_index_layout` `ip_pre[j]` and
`final_index_layout` `fp_pre[j]` (physical initial/final wire for `q_pre.qubits[j]`).
Assume `cr` faithfully executes `q_pre` under `(ip_pre, fp_pre)`, i.e. submatrix
`U_cr[fp_rows, ip_rows] = e^{iθ} U(q_pre)` with zero leakage outside `fp_rows` (`≃` with zero
ancilla leakage). Define the composed logical maps in reference label order `l_0`:
```
ip_comp[i] = ip_pre[ pos_pre( l_0[i] ) ]
fp_comp[i] = fp_pre[ pos_pre( pd^{-1}(l_0[i]) ) ]
```
Then:
1. `cr` with layout maps `(ip_comp, fp_comp)` is **exactly globally-phase equivalent to full
   pytket circuit `C_tk`** (`|Tr(sub† U_ref)|/d = 1`, leakage `0`, unitarity error `0`).
2. Pushdown adds **zero quantum gates and zero SWAPs**: `(ip_comp, fp_comp)` are integer index
   arrays (layout/readout metadata). Total routed 2q gate count of `cr` equals that obtained by
   running `q_pre` alone with no permutation-handling gates.
3. **Scope boundary (necessity of consumer contract)**: This zero-gate equivalence holds for a
   downstream consumer **iff** the consumer uses `ip_comp` to identify logical input wires and
   `fp_comp` to identify logical output wires — specifically: (a) a pure-unitary downstream
   block consuming logical outputs via these maps, or (b) terminal measurement where classical
   result bit `c[k]` (`k` = logical position of label `L` in `ref_labels`) is recorded from
   physical wire `fp_comp[k]` (equivalently permuting classical bit indices in postprocessing by
   the exact permutation `pd` on labels; **zero** additional quantum gates).
   Conversely, if the consumer reads **fixed** physical output positions without composing
   `fp_comp` (e.g. performs `measure physical_qubit fp_pre[pos_pre(L)] -> c[k]` expecting `L`,
   or applies subsequent gates to `q_pre` wire labels assuming `L` sits on `L`), pushdown is
   **generally unsound**: it computes `U_tk` only up to output permutation `pd^{-1}` on those
   wires and produces wrong unitary / wrong outcome distribution whenever `p ≠ id`.

**Proof.**
1. Substituting `(ip_comp, fp_comp)` into submatrix extraction selects row `pos_pre(pd^{-1}(L))`
   of `U_cr`'s logical-image submatrix and column `pos_pre(L)`. By faithfulness assumption on
   `cr`, this equals the corresponding row/column of `U(q_pre)` on labels (`U_exp`), and by
   `WC-1` those entries are precisely `U_tk`'s entries (`λ` cancels inside trace inner product,
   giving `|Tr|/d = 1`). Zero leakage holds because `fp_comp` is an `n`-element subset of
   `0..N_phys-1` and by injectivity of `fp_pre` on physical wires no leakage row can carry an
   amplitude of a logical basis output. ∎ (2. immediate since only index lists are constructed.)
3. For `p ≠ id`, by `WC-1(2)` replacing `fp_comp` by uncomposed output positions removes `S_p`
   (up to inverse convention), yielding `U_exp` instead of `S_p U_exp`, which `WC-1(2)` proves is
   not `≃` to `U_tk` for unitary matrices. For terminal measurement on basis state `|x>` (or any
   eigenstate of a permutation-noninvariant observable), outcome marginal of bit `c[k]` under
   wrong physical wire equals that of a permuted logical qubit, so product-state inputs chosen to
   distinguish wire `pd^{-1}(L)` from `L` give strictly different classical outcome distributions
   (explicitly exhibited in negative controls). When `p = id`, pushdown reduces to ordinary label
   layout mapping and is sound even without permutation relabeling. ∎

## `WC-3` (Oracle separation and warning insufficiency at cross-tool boundaries)

**Statement.** Consider three binary verification procedures for checking whether an adapter
output circuit `q_out` on `n` wires equals input `C_in`:
- `O_pos`: positional check `|Tr(U(q_out)† U(q_in))|/d >= 1 - ε` using `q_out.qubits` positional
  order (no labels, no implicit permutation, no layout).
- `O_lbl`: label-aligned check `|Tr(U(q_al)† U(q_in))|/d >= 1 - ε` after permuting operands purely
  by `(reg_name, index)` labels onto `q_in` positional order (handles register listing order,
  does **not** track implicit permutation or Qiskit transpile layout).
- `O_lay`: layout-composed check using explicit maps `(ip_comp, fp_comp)` for logical ports:
  `|Tr(U_cr[fin, in]† U_in)|/d >= 1 - ε` and unitarity/leakage `≤ ε`.

Then (all counterexamples concrete, not asymptotic):
1. `O_pos` and `O_lbl` are **incomparable** (`O_pos` false-rejects benign register-order changes:
   for `C_in` with `qregs=[('z',2),('a',2)]` and non-symmetric unitary, pure round-trip
   `tk_to_qiskit(qiskit_to_tk(C_in))` has `O_lbl = True` (`ov=1`) and `O_pos = False`
   (`ov < 1` generically); conversely if labels are renamed by an external serializer `O_lbl`
   raises label-set mismatch while `O_pos` passes).
2. **Neither `O_pos` nor `O_lbl` is sound for routed compilation outputs when non-trivial
   initial/final layouts occur**, because routing deliberately uses non-identity input/output
   permutations (`P_{ip}` / `P_{fp}`). Conversely, **blind output-permutation acceptance**
   `O_∃π`: accept iff `∃ π ∈ S_n: |Tr(P_π U_out† U_in)|/d = 1` (without exporting the winning `π`
   into the execution/layout contract) is **unsound as a compiler pass certificate**: on an
   output-permuted circuit `q_def` (explicit commands of a circuit with `p ≠ id`) `O_∃π` accepts
   (`π = p` or `p^{-1}` achieves overlap `1`) while `q_def` on fixed labeled wires computes
   `U_exp ≠ λ U_tk` by `WC-1(2)`. Even worse, if symmetries make the maximizing `π` non-unique,
   any tie-breaking argmax is not a semantic contract unless the exported `π` is actually applied
   to outputs.
3. **Single-state / statevector simulation checks (`O_sv`) are blind to wire permutations on
   permutation-symmetric states**: for an `n`-qubit GHZ state-preparation circuit
   `H(0); CX(0,1); ...; CX(0,n-1)`, preparing GHZ on wires permuted by **any** `π ∈ S_n` (e.g.
   `tk` implicit permutation permuting output wires, or `TketPass` dropping a non-trivial wire
   permutation of symmetric wires) yields the identical state `|GHZ_n> = (|0...0> + |1...1>)/√2`
   and identical measurement distribution in the computational basis, although the circuit
   unitary differs on input basis states (`n ≥ 3`, e.g. CNOT `CX(0,1)` vs `CX(1,0)` acting
   differently on input `|10>` after H on one line). More generally any symmetric superposition
   state makes single-input `|0...0>` simulation blind to arbitrary output permutations; only
   full-unitary or basis-complete verification with explicit layout contract is sound on all
   inputs.
4. **Python default warning filter is asymptotically (and for all `K ≥ 2` in practice) insufficient
   to alert on repeated corruption**: `tk_to_qiskit` calls `warnings.warn(<constant message>, UserWarning)`
   at a single source line (`qiskit_convert.py`). Under Python's default `warnings` filter action
   `"default"` (the interpreter default when `-W`/`PYTHONWARNINGS` are unset), duplicate warnings
   are suppressed by `(message_text, category, module, lineno)`. Since the message string is a
   fixed constant independent of circuit size or permutation, **for any `K` circuits run through
   `PassManager([TketPass(...)])` in one process, at most one warning block is emitted at that line
   number regardless of `K`** (verified in a clean subprocess: `5/5` label-non-equivalent circuits,
   exit code 0, **1** `UserWarning` block in stderr). Under `simplefilter("always")`, warning
   emission still cannot distinguish Mode A (`imp = id`, register reorder only, `0` warnings, yet
   `O_pos` fails and downstream position-based routing changes) from sound circuits.

**Proof of 1–4.** Items 1–3 are constructive: exhibit the stated small circuits and verify by
exact unitary matrices (computer-verified in `tests/test_wire_contract.py` and E142 verifier
`negative_controls` section); trace/Cauchy–Schwarz (`PC-1`) gives soundness of each full-unitary
trace criterion **once the correct port bijection is fixed**, and impossibility claims follow
because the two circuits exhibited have overlap `< 1 - ε` under the wrong port bijection. Item 4
is Python's documented `warnings` filtering algorithm (`_showwarnmsg_impl` / `__warningregistry__`
keyed by text/category/module/lineno under action `"default"`): with fixed `text`, after the first
emission `registry[key] = 1` suppresses all subsequent emissions at that line. ∎
