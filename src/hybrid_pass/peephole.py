"""Circuit-level sliding-window superoptimization pass with per-window Operator proof.

Ablation baseline only (NOT the primary recommended optimizer):
empirically on general circuits routed to hardware topologies this pass underperforms
the `tzap` O3 front end (`runs/peephole_pass_eval/summary.json`: win rate vs `tzap_o3`
is 10/32 on `line` and 9/32 on `ibm_heavy_hex`, with negative mean relative 2q change).
It is retained as a unitary-verified ablation control for comparison with strong baselines.

Every proposed window replacement is verified BEFORE substitution using Qiskit's dense
``Operator`` on the active local wires (k <= max_local_qubits, default 5 -> <=32x32 matrices):
overlap ``|Tr(U_orig^dag U_new)| / 2^k >= 1 - tol`` must hold in canonical local wire order
``0..k-1`` (so no implicit output wire permutation can slip through). By compositionality
of unitary circuits, replacing verified local blocks preserves global unitary equivalence.

Objective modes:
- ``"2q"``: primary = number of 2-qubit entangling gates (cx/cz), secondary = total gates.
- ``"total"``: primary = total gate count, secondary = 2-qubit gate count.
- ``"weighted"``: weighted sum w_2q * twoq + 1q (default w_2q=4).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

from src.engine import EngineSession, load_discovered_rules, load_quartz_rules, search_window

BASE_BASIS = ["cx", "h", "x", "rz", "s", "t", "sdg", "cz", "z", "y"]
TWOQ_NAMES = {"cx", "cz"}


def gate_cost(gates: Sequence[tuple], mode: str, w_2q: int = 4) -> tuple[int, int]:
    twoq = sum(1 for nm, _, _ in gates if nm in TWOQ_NAMES)
    tot = len(gates)
    if mode == "2q":
        return (twoq, tot)
    if mode == "total":
        return (tot, twoq)
    return (w_2q * twoq + (tot - twoq), tot)


def build_small_qc(gates: Sequence[tuple], nq: int) -> QuantumCircuit:
    qc = QuantumCircuit(nq)
    for nm, qs, a in gates:
        if nm == "rz" and a is not None:
            qc.rz(float(a), qs[0])
        elif nm in ("h", "x", "z", "s", "t"):
            qc.__getattribute__(nm)(qs[0])
        elif nm == "sdg":
            qc.sdg(qs[0])
        elif nm in ("cx", "cz"):
            qc.__getattribute__(nm)(*qs)
        else:
            raise ValueError(f"Unsupported gate in pass: {nm}")
    return qc


@dataclass
class PeepholeResult:
    circuit: QuantumCircuit
    sweeps: int
    windows_examined: int
    replacements_accepted: int
    unitary_rejections: int
    cost_before: tuple[int, int]
    cost_after: tuple[int, int]
    wall_s: float
    meta: dict[str, Any] = field(default_factory=dict)


class SelfVerifiedPeepholePass:
    """Reusable pass object keeping persistent warm Rust sessions and verified rules."""

    def __init__(
        self,
        include_discovered: bool = True,
        discovered_limit: int = 0,
        cost_mode: str = "2q",
        w_2q: int = 4,
        window_gates: int = 12,
        stride_gates: int = 4,
        max_local_qubits: int = 5,
        beam_width: int = 32,
        window_time_budget_s: float = 0.04,
        unitary_tol: float = 1e-9,
    ) -> None:
        rules = load_quartz_rules("full")
        n_disc = 0
        if include_discovered:
            disc = load_discovered_rules("data/discovered_rules/verified_rules.json")
            if discovered_limit and discovered_limit > 0:
                disc = disc[:discovered_limit]
            n_disc = len(disc)
            rules = rules + disc
        self.cost_mode = cost_mode
        self.w_2q = w_2q
        self.window_gates = int(window_gates)
        self.stride_gates = int(stride_gates)
        self.max_local_qubits = int(max_local_qubits)
        self.beam_width = int(beam_width)
        self.window_time_budget_s = float(window_time_budget_s)
        self.unitary_tol = float(unitary_tol)
        # Persistent session for speed; we extract explicit best_gates and verify by Operator.
        self.session = EngineSession(rules=rules, include_pair=True, commutation_mode="syntactic", weights="2q" if cost_mode in ("2q", "weighted") else "gate_count")
        self.meta = {"rules_loaded": len(rules), "discovered_loaded": n_disc, "quartz_loaded": len(rules) - n_disc}

    def optimize(
        self,
        qc: QuantumCircuit,
        max_sweeps: int = 3,
        method_mix: str = "beam_sa",
        seed: int = 0,
        budget_s: float | None = None,
    ) -> PeepholeResult:
        from qiskit import transpile

        t_start = time.perf_counter()
        # Basis-translate with optimization_level=0 (pure basis lowering, no heuristic opt passes)
        # so gate counts reflect our pass's own optimization.
        base_qc = transpile(qc, basis_gates=BASE_BASIS, optimization_level=0)
        nq = base_qc.num_qubits
        cur: list[tuple] = []
        for inst in base_qc.data:
            nm = inst.operation.name
            if nm in ("barrier", "id"):
                continue
            qs = tuple(base_qc.find_bit(q).index for q in inst.qubits)
            ps = list(inst.operation.params or [])
            a = float(ps[0]) if ps and nm in ("rz",) else None
            cur.append((nm, qs, a))

        initial_cost = gate_cost(cur, self.cost_mode, self.w_2q)
        cost_before_tuple = (sum(1 for nm, _, _ in cur if nm in TWOQ_NAMES), len(cur))

        windows_examined = 0
        accepted = 0
        unitary_rejections = 0
        sweeps_done = 0

        for sweep in range(max_sweeps):
            if budget_s is not None and (time.perf_counter() - t_start) > budget_s:
                break
            changed_in_sweep = 0
            pos = 0
            while pos < len(cur):
                if budget_s is not None and (time.perf_counter() - t_start) > budget_s:
                    break
                sl = cur[pos : pos + self.window_gates]
                if len(sl) < 4:
                    break
                wires = sorted({q for _, qs, _ in sl for q in qs})
                k = len(wires)
                if k > self.max_local_qubits or k < 1:
                    pos += max(1, self.stride_gates)
                    continue
                windows_examined += 1
                qmap = {w: j for j, w in enumerate(wires)}
                local_in = [(nm, tuple(qmap[q] for q in qs), a) for nm, qs, a in sl]
                c_before = gate_cost(local_in, self.cost_mode, self.w_2q)

                candidates: list[list[tuple]] = []
                try:
                    if "beam" in method_mix:
                        rb = search_window(
                            local_in, session=self.session, method="beam",
                            time_budget_s=self.window_time_budget_s,
                            beam_width=self.beam_width, seed=seed + windows_examined,
                        )
                        candidates.append(norm_bg(rb.best_gates))
                    if "sa" in method_mix:
                        rs = search_window(
                            local_in, session=self.session, method="sa",
                            time_budget_s=max(0.01, self.window_time_budget_s * 0.6),
                            seed=seed * 1000 + windows_examined,
                        )
                        candidates.append(norm_bg(rs.best_gates))
                except Exception:
                    pos += max(1, self.stride_gates)
                    continue

                # Filter strictly better candidates by cost BEFORE matrix verification.
                better = [c for c in candidates if gate_cost(c, self.cost_mode, self.w_2q) < c_before]
                if not better:
                    pos += max(1, self.stride_gates)
                    continue
                better.sort(key=lambda c: gate_cost(c, self.cost_mode, self.w_2q))
                best_cand = better[0]

                # Independent exact Operator check on k<=5 local wires.
                try:
                    u0 = Operator(build_small_qc(local_in, k)).data
                    u1 = Operator(build_small_qc(best_cand, k)).data
                    if u1.shape != u0.shape:
                        unitary_rejections += 1
                        pos += max(1, self.stride_gates)
                        continue
                    ov = float(abs(np.trace(u0.conj().T @ u1)) / u0.shape[0])
                except Exception:
                    unitary_rejections += 1
                    pos += max(1, self.stride_gates)
                    continue
                if ov < 1.0 - self.unitary_tol:
                    unitary_rejections += 1
                    pos += max(1, self.stride_gates)
                    continue

                # Verified -> map back to global wire labels and splice.
                mapped_back = [(nm, tuple(wires[q] for q in qs), a) for nm, qs, a in best_cand]
                cur = cur[:pos] + mapped_back + cur[pos + len(sl) :]
                accepted += 1
                changed_in_sweep += 1
                # Advance by half window to overlap with new neighborhood
                pos += max(1, self.stride_gates)

            sweeps_done = sweep + 1
            if changed_in_sweep == 0:
                break

        out = QuantumCircuit(nq, name=qc.name or "optimized")
        for nm, qs, a in cur:
            if nm == "rz":
                out.rz(float(a), qs[0])
            elif nm in ("h", "x", "z", "s", "t"):
                out.__getattribute__(nm)(qs[0])
            elif nm == "sdg":
                out.sdg(qs[0])
            elif nm in ("cx", "cz"):
                out.__getattribute__(nm)(*qs)
        final_cx2 = sum(1 for nm, _, _ in cur if nm in TWOQ_NAMES)
        return PeepholeResult(
            circuit=out,
            sweeps=sweeps_done,
            windows_examined=windows_examined,
            replacements_accepted=accepted,
            unitary_rejections=unitary_rejections,
            cost_before=cost_before_tuple,
            cost_after=(final_cx2, len(cur)),
            wall_s=time.perf_counter() - t_start,
            meta=dict(self.meta, unitary_tol=self.unitary_tol),
        )


def norm_bg(bg) -> list[tuple]:
    out = []
    for g in bg:
        if isinstance(g, dict):
            out.append((str(g["name"]), tuple(int(x) for x in g["qubits"]), None if g.get("angle") is None else float(g["angle"])))
        elif hasattr(g, "name"):
            out.append((str(g.name), tuple(int(x) for x in g.qubits), None if g.angle is None else float(g.angle)))
        else:
            out.append((str(g[0]), tuple(int(x) for x in g[1]), None if len(g) <= 2 or g[2] is None else float(g[2])))
    return out
