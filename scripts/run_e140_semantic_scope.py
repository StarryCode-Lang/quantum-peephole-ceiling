"""E140 semantic commutation / rule-scope causal decomposition driver.

Refuses to run unless the pre-measurement lock file and its anchor match byte SHA-256
and the locked git commit.  Deterministic outputs never contain wall-clock fields;
all wall-clock measurements go exclusively to ``logs/``.
"""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import argparse
import csv
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.quantum_info import Operator
import tzap
import pytket.passes as tpasses
from pytket.extensions.qiskit import qiskit_to_tk, tk_to_qiskit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.circuits.generator_v2 import CircuitFamily, generate_circuit
from src.circuits.hardness_families import make_theorem7_hardness_family
from src.circuits.real_benchmarks import make_iqp
from src.optimisation.certified_landscape import (
    LandscapeState,
    StateGate,
    iter_legal_actions,
    replay_actions,
    search_landscape_horizons_compact,
)

LIB = ROOT / "data" / "rules" / "quartz_rule_library.json"
NAM_BASIS = ("h", "x", "rz", "cx")
PILOT_EXCLUDED = {
    "basis_trotter_n4", "error_correctiond3_n5", "fredkin_n3", "adder_n4", "variational_n4",
    "grover_n4", "qaoa_n8", "qft_n8", "randomcircuit_n8", "qwalk_n4", "qnn_n8",
}
ARMS = {
    "A0_e44_syntactic": ("syntactic", "e44_core_v1"),
    "A1_full_syntactic": ("syntactic", "full"),
    "A2_e44_semphase": ("semantic_phase", "e44_core_v1"),
    "A3_full_semphase": ("semantic_phase", "full"),
    "A4_e44_cx": ("syntactic_cx", "e44_core_v1"),
    "A5_full_semexact": ("semantic_exact", "full"),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")


def write_csv_lf(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in fields})


def to_state(n_qubits: int, gates_data: Any) -> LandscapeState:
    return LandscapeState(n_qubits, tuple(StateGate(g[0], tuple(g[1]), None if g[2] is None else float(g[2])) for g in gates_data))


def state_from_gates_tuples(n_qubits: int, gates: tuple) -> LandscapeState:
    return LandscapeState(n_qubits, gates)


def state_to_qiskit(st: LandscapeState, active_only: bool = True) -> tuple[QuantumCircuit, list[int]]:
    if active_only:
        aq = sorted({q for g in st.gates for q in g.qubits})
    else:
        aq = list(range(st.num_qubits))
    remap = {q: i for i, q in enumerate(aq)}
    qc = QuantumCircuit(len(aq))
    for g in st.gates:
        qs = [remap[q] for q in g.qubits]
        if g.name in {"rx", "ry", "rz"}:
            getattr(qc, g.name)(float(g.angle), *qs)
        else:
            getattr(qc, g.name)(*qs)
    return qc, aq


def make_circuit_exact(family: str, n: int, seed: int) -> QuantumCircuit:
    if family == "cnot_dihedral":
        return generate_circuit(n, 12, seed=seed, family=CircuitFamily.CNOT_DIHEDRAL)
    if family == "iqp":
        return make_iqp(n, 3, seed=seed)
    if family == "theorem7":
        return make_theorem7_hardness_family(n if n % 2 == 0 else n + 1)
    raise ValueError(family)


def state_from_qiskit_ops(qc: QuantumCircuit) -> LandscapeState:
    gates = tuple(
        StateGate(inst.operation.name, tuple(qc.find_bit(q).index for q in inst.qubits), float(inst.operation.params[0]) if inst.operation.params else None)
        for inst in qc.data
    )
    return LandscapeState(qc.num_qubits, gates)


def load_oos_states() -> dict[str, LandscapeState]:
    cells: dict[str, tuple[str, int, int]] = {}
    with (ROOT / "data" / "effect_size" / "oos" / "measurements.csv").open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            cells[row["cell"]] = (row["family"], int(row["cell"].split("::n")[1].split("_")[0]), int(row["cell"].rsplit("_s", 1)[1]))
    assert len(cells) == 60, len(cells)
    out: dict[str, LandscapeState] = {}
    for cell, (family, n, seed) in sorted(cells.items()):
        qc = make_circuit_exact(family, n, seed)
        qc0 = transpile(qc, basis_gates=list(NAM_BASIS), optimization_level=0, seed_transpiler=0)
        out[cell] = state_from_qiskit_ops(qc0)
    return out


def load_selected_windows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    e117: dict[tuple[str, int, int, int], dict[str, str]] = {}
    with (ROOT / "data" / "effect_size" / "oos" / "measurements.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            key = (r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))
            assert key not in e117
            e117[key] = r
    e132: dict[tuple[str, int, int, int], dict[str, str]] = {}
    with (ROOT / "data" / "supporting" / "r32_e132" / "measurements_sem.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            key = (r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))
            assert key not in e132
            e132[key] = r
    assert len(e132) == 1920
    win_keys = sorted({(k[0], k[1], k[2]) for k in e132}, key=lambda t: (t[0].split("::")[0], t[0], t[1], t[2]))
    assert len(win_keys) == 960
    chosen = win_keys[::2]
    assert len(chosen) == 480

    oos_states = load_oos_states()
    windows: list[dict[str, Any]] = []
    baseline_mismatches = 0
    for cell, width, start in chosen:
        full = oos_states[cell]
        ws = LandscapeState(full.num_qubits, tuple(full.gates[start:start + width]))
        assert len(ws.gates) == width
        fam = cell.split("::")[0]
        pinned_base = int(e117[(cell, width, start, 2)]["baseline_cost"])
        assert int(e117[(cell, width, start, 3)]["baseline_cost"]) == pinned_base
        if pinned_base != ws.cost:
            baseline_mismatches += 1
        gates_data = [[g.name, list(g.qubits), g.angle] for g in ws.gates]
        pinned = {}
        for h in (2, 3):
            r = e117[(cell, width, start, h)]
            rs = e132[(cell, width, start, h)]
            pinned[str(h)] = {
                "measured_saving": int(r["measured_saving"]),
                "pinned_best_cost": int(r["best_cost"]),
                "frozen_status": r["status"],
                "r32_sem_best_cost": int(rs["sem_best_cost"]),
            }
        windows.append({
            "cell": cell, "family": fam, "width": width, "start": start,
            "num_qubits": full.num_qubits, "baseline_cost": ws.cost,
            "gates": gates_data, "pinned": pinned,
        })
    meta = {"n_pinned_windows": 960, "n_selected_windows": 480, "baseline_cost_mismatches": baseline_mismatches}
    assert baseline_mismatches == 0, f"reconstructed baseline_cost mismatch: {baseline_mismatches}"
    return windows, meta


def _part1_worker(task: tuple) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float]:
    w, arm_id = task
    mode, scope = ARMS[arm_id]
    ws = to_state(w["num_qubits"], w["gates"])
    t0 = time.perf_counter()
    certs = search_landscape_horizons_compact(
        ws, LIB, horizons=(2, 3), state_budget=20000, rule_scope=scope,
        time_budget_seconds=30.0, commutation_mode=mode,
    )
    dt = time.perf_counter() - t0
    rows, wit = [], []
    for h in (2, 3):
        c = certs[str(h)]
        saving = int(ws.cost - c["best_cost"])
        rows.append({
            "cell": w["cell"], "family": w["family"], "width": w["width"], "start": w["start"],
            "horizon": h, "arm": arm_id, "commutation_mode": mode, "rule_scope": scope,
            "baseline_cost": ws.cost, "best_cost": int(c["best_cost"]), "saving": saving,
            "status": c["status"], "exact_search": int(str(c["status"]).startswith("EXACT")),
            "expanded": int(c["expanded"]), "state_count": int(c["states_seen"]),
            "escape_depth": c["escape_depth"] if c["escape_depth"] is not None else "",
            "witness_len": len(c["witnesses"]["escape"]),
            "pinned_measured_saving": w["pinned"][str(h)]["measured_saving"],
            "pinned_best_cost": w["pinned"][str(h)]["pinned_best_cost"],
            "pinned_r32_sem_best_cost": w["pinned"][str(h)]["r32_sem_best_cost"],
        })
        wit.append({
            "key": [arm_id, w["cell"], w["width"], w["start"], h],
            "commutation_mode": mode, "rule_scope": scope,
            "actions": c["witnesses"]["escape"], "certificate_best_cost": int(c["best_cost"]),
            "status": c["status"],
        })
    return rows, wit, dt


def run_external_on_window(qc: QuantumCircuit, u_in: np.ndarray) -> list[dict[str, Any]]:
    m = qc.num_qubits
    base_cx = sum(1 for i in qc.data if len(i.qubits) == 2)
    base_total = qc.size()
    results = []

    def record(name: str, out_qc: QuantumCircuit, dt: float, native_2q: int | None = None, skip_qiskit_l3_transpile: bool = False) -> None:
        if name == "pytket_FPO" and not skip_qiskit_l3_transpile:
            out_qc = transpile(out_qc, basis_gates=list(NAM_BASIS), optimization_level=0, seed_transpiler=0)
        if out_qc.num_qubits != m:
            pad = QuantumCircuit(m)
            pad.compose(out_qc, list(range(out_qc.num_qubits)), inplace=True)
            out_qc = pad
        u_out = np.asarray(Operator(out_qc).data)
        ov = float(abs(np.trace(u_in.conj().T @ u_out))) / float(2 ** m)
        cx = sum(1 for i in out_qc.data if len(i.qubits) == 2)
        results.append({
            "baseline": name, "total_gates": int(out_qc.size()), "cx": int(cx),
            "native_2q": native_2q if native_2q is not None else int(cx),
            "depth": int(out_qc.depth()), "saving_total": int(base_total - out_qc.size()),
            "saving_cx": int(base_cx - cx), "overlap": round(ov, 12),
            "equiv_ok": int(ov >= 1.0 - 1e-9), "_wall_s": dt,
        })

    t0 = time.perf_counter()
    r = tzap.optimize_qasm(qasm2.dumps(qc), level="O3", parallel=False)
    dt = time.perf_counter() - t0
    record("tzap_O3", qasm2.loads(r.qasm, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), dt)

    t0 = time.perf_counter()
    r = tzap.optimize_qasm(qasm2.dumps(qc), level="Osuper", superopt_qubits=3, superopt_window_gates=10, superopt_murm_entries=20000, parallel=False)
    dt = time.perf_counter() - t0
    record("tzap_Osuper", qasm2.loads(r.qasm, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS), dt)

    t0 = time.perf_counter()
    q3 = transpile(qc, basis_gates=list(NAM_BASIS), optimization_level=3, seed_transpiler=0)
    dt = time.perf_counter() - t0
    record("Qiskit_L3", q3, dt, skip_qiskit_l3_transpile=True)

    t0 = time.perf_counter()
    tkc = qiskit_to_tk(qc)
    tpasses.FullPeepholeOptimise().apply(tkc)
    tkc.replace_implicit_wire_swaps()
    native_2q = sum(1 for cmd in tkc if len(cmd.qubits) == 2)
    q_out = tk_to_qiskit(tkc)
    dt = time.perf_counter() - t0
    record("pytket_FPO", q_out, dt, native_2q=native_2q)
    return results


def _apply_witness_states(ws: LandscapeState, actions: list[dict[str, Any]], scope: str, mode: str) -> LandscapeState | None:
    cur = ws
    for rec in actions:
        candidates = iter_legal_actions(cur, LIB, scope, commutation_mode=mode)
        found = None
        for a in candidates:
            if (a.rule_id == rec["rule_id"] and a.location == rec["location"]
                    and a.binding == rec["binding"] and a.post_state_sha256 == rec["post_state_sha256"]):
                found = a
                break
        if found is None:
            return None
        cur = found.post_state
    return cur


def _part3_pass_worker(task: tuple) -> tuple[dict[str, Any], float]:
    name, n_qubits, c0_gates, arm_label = task
    t0 = time.perf_counter()
    if arm_label is None:
        return {"name": name, "arm": "input_C0", "gates": c0_gates, "pass_fuse_tripped": 0, "replacements": 0}, 0.0
    mode, scope = {"P_A0": ("syntactic", "e44_core_v1"), "P_A2": ("semantic_phase", "e44_core_v1"), "P_A4": ("syntactic_cx", "e44_core_v1")}[arm_label]
    gates = [StateGate(g[0], tuple(g[1]), None if g[2] is None else float(g[2])) for g in c0_gates]
    fuse = False
    replacements = 0
    width, stride, max_sweeps = 8, 4, 2
    for _ in range(max_sweeps):
        improved = False
        starts = list(range(0, max(1, len(gates) - width + 1), stride))
        for s in starts:
            if time.perf_counter() - t0 > 60.0:
                fuse = True
                break
            if s + 2 > len(gates):
                break
            ws = LandscapeState(n_qubits, tuple(gates[s:s + width]))
            certs = search_landscape_horizons_compact(
                ws, LIB, horizons=(2,), state_budget=3000, rule_scope=scope,
                time_budget_seconds=10.0, commutation_mode=mode,
            )
            esc = certs["2"]["witnesses"]["escape"]
            if not esc:
                continue
            rep = replay_actions(ws, esc, LIB, scope, commutation_mode=mode)
            if not rep["accepted"]:
                continue
            end_state = _apply_witness_states(ws, esc, scope, mode)
            if end_state is not None and end_state.cost < ws.cost:
                gates[s:s + width] = list(end_state.gates)
                replacements += 1
                improved = True
        if fuse or not improved:
            break
    out_st = LandscapeState(n_qubits, tuple(gates))
    out_gates = [[g.name, list(g.qubits), g.angle] for g in out_st.gates]
    dt = time.perf_counter() - t0
    return {"name": name, "arm": arm_label, "gates": out_gates, "pass_fuse_tripped": int(fuse), "replacements": replacements}, dt


def part3_circuits() -> list[Path]:
    elig: list[Path] = []
    for panel in ("qasmbench_panel", "mqt_panel"):
        for f in sorted((ROOT / "data" / "benchmarks" / panel / "instances").glob("*.qasm")):
            if f.stem in PILOT_EXCLUDED:
                continue
            try:
                qc = qasm2.load(str(f), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
            except Exception:
                continue
            if qc.num_qubits <= 10 and 12 <= qc.size() <= 500:
                elig.append(f)
    assert len(elig) == 37, len(elig)
    idxs = [round(k * (len(elig) - 1) / 23) for k in range(24)]
    sel = [elig[i] for i in idxs]
    assert len(set(sel)) == 24
    return sel


def _circ_metrics(qc: QuantumCircuit, u_ref: np.ndarray, m: int) -> dict[str, Any]:
    if qc.num_qubits != m:
        pad = QuantumCircuit(m)
        pad.compose(qc, list(range(qc.num_qubits)), inplace=True)
        qc = pad
    u_out = np.asarray(Operator(qc).data)
    ov = float(abs(np.trace(u_ref.conj().T @ u_out))) / float(2 ** m)
    return {
        "total_gates": int(qc.size()),
        "cx": int(sum(1 for i in qc.data if len(i.qubits) == 2)),
        "depth": int(qc.depth()),
        "overlap": round(ov, 12),
        "equiv_ok": int(ov >= 1.0 - 1e-9),
    }


def cluster_boot_ratio(cells_list: list[str], num_mat: np.ndarray, den_mat: np.ndarray, draws: int = 2000, seed: int = 20261223) -> dict[str, Any]:
    """Ratio-of-sums cluster bootstrap. num_mat/den_mat shape (n_cells,)."""
    rng = np.random.default_rng(seed)
    n_cells = len(cells_list)
    draws_mat = num_mat / 1.0
    idx = rng.integers(0, n_cells, size=(draws, n_cells))
    n_draws = num_mat[idx].sum(axis=1)
    d_draws = den_mat[idx].sum(axis=1)
    valid = d_draws != 0
    vals = n_draws[valid] / d_draws[valid]
    point = float(np.sum(num_mat) / np.sum(den_mat)) if np.sum(den_mat) != 0 else None
    q_low, q_high, q_025, q_975 = [float(x) for x in np.quantile(vals, [0.05 / 3, 1 - 0.05 / 3, 0.025, 0.975])] if len(vals) else (None, None, None, None)
    return {
        "point": point, "q_low_bonf": q_low, "q_high_bonf": q_high,
        "ci95_low": q_025, "ci95_high": q_975,
        "n_bootstrap_valid": int(len(vals)), "n_bootstrap_total": draws,
    }


def cluster_boot_mean(cells_list: list[str], vals_per_cell: list[np.ndarray], draws: int = 2000, seed: int = 20261223) -> dict[str, Any]:
    """Mean of pooled values under cluster bootstrap (unequal cluster sizes handled by weighting clusters equally in sums)."""
    # Resample clusters with replacement and pool all their rows, matching ratio-of-sums with den = count.
    all_vals = []
    # Build concatenated arrays per cell for exact pooled resampling.
    rng = np.random.default_rng(seed)
    n_cells = len(cells_list)
    # Use precomputed sums and counts per cell via closure arrays
    raise RuntimeError("use cluster_boot_ratio with count denominator")


def compute_part1_summary(windows: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_key: dict[tuple, dict[str, dict[str, Any]]] = {}
    for r in rows:
        k = (r["cell"], r["width"], r["start"], r["horizon"])
        by_key.setdefault(k, {})[r["arm"]] = r
    keys = sorted(by_key)
    assert len(keys) == 960, len(keys)
    assert all(len(by_key[k]) == 6 for k in keys)
    cell_names = sorted({k[0] for k in keys})
    cell_to_idx = {c: i for i, c in enumerate(cell_names)}
    n_cells = len(cell_names)

    sav = {a: np.array([by_key[k][a]["saving"] for k in keys], dtype=float) for a in ARMS}
    ex = {a: np.array([by_key[k][a]["exact_search"] for k in keys], dtype=int) for a in ARMS}
    exp = {a: np.array([by_key[k][a]["expanded"] for k in keys], dtype=float) for a in ARMS}
    cidx = np.array([cell_to_idx[k[0]] for k in keys], dtype=int)

    def per_cell(arr: np.ndarray) -> np.ndarray:
        out = np.zeros(n_cells, dtype=float)
        np.add.at(out, cidx, arr)
        return out

    s2_mask = (sav["A2_e44_semphase"] > sav["A0_e44_syntactic"])
    recap_mask = s2_mask & (sav["A1_full_syntactic"] >= sav["A2_e44_semphase"])

    f_recap = cluster_boot_ratio(cell_names, per_cell(recap_mask.astype(float)), per_cell(s2_mask.astype(float)))
    r_phase_full = cluster_boot_ratio(
        cell_names,
        per_cell(sav["A3_full_semphase"] - sav["A1_full_syntactic"]),
        per_cell(sav["A2_e44_semphase"] - sav["A0_e44_syntactic"]),
    )
    r_cx = cluster_boot_ratio(
        cell_names,
        per_cell(sav["A4_e44_cx"] - sav["A0_e44_syntactic"]),
        per_cell(sav["A2_e44_semphase"] - sav["A0_e44_syntactic"]),
    )

    # EXACT-only sensitivity for H1-a and H1-b.
    ex_h1a = (ex["A0_e44_syntactic"] == 1) & (ex["A1_full_syntactic"] == 1) & (ex["A2_e44_semphase"] == 1)
    s2_ex = s2_mask & ex_h1a
    recap_ex = recap_mask & ex_h1a
    f_recap_ex = cluster_boot_ratio(cell_names, per_cell(recap_ex.astype(float)), per_cell(s2_ex.astype(float)))
    ex_h1b = ex_h1a & (ex["A3_full_semphase"] == 1)
    r_phase_full_ex = cluster_boot_ratio(
        cell_names,
        per_cell(((sav["A3_full_semphase"] - sav["A1_full_syntactic"]) * ex_h1b)),
        per_cell(((sav["A2_e44_semphase"] - sav["A0_e44_syntactic"]) * ex_h1b)),
    )

    h1a_pass = (f_recap["q_low_bonf"] is not None and f_recap["q_low_bonf"] >= 0.80)
    h1b_pass = (r_phase_full["q_high_bonf"] is not None and np.sum(sav["A2_e44_semphase"] - sav["A0_e44_syntactic"]) > 0 and r_phase_full["q_high_bonf"] < 0.20)
    h1_falsified = (
        (f_recap["ci95_high"] is not None and f_recap["q_high_bonf"] < 0.50)
        or (r_phase_full["q_low_bonf"] is not None and r_phase_full["q_low_bonf"] >= 0.50)
    )
    h1_verdict = "SUPPORTED" if (h1a_pass and h1b_pass) else ("FALSIFIED" if h1_falsified else "INCONCLUSIVE_PARTIAL_OR_NO_LEAP")
    h2_pass = bool(r_cx["q_low_bonf"] is not None and r_cx["q_low_bonf"] >= 0.60 and np.sum(sav["A2_e44_semphase"] - sav["A0_e44_syntactic"]) > 0)

    arm_stats = {}
    for a in ARMS:
        arm_rows = [by_key[k][a] for k in keys]
        arm_stats[a] = {
            "mean_saving": float(np.mean(sav[a])),
            "saving_sum": int(np.sum(sav[a])),
            "n_rows": len(keys),
            "n_exact": int(np.sum(ex[a])),
            "status_counts": dict(sorted(Counter(r["status"] for r in arm_rows).items())),
            "median_expanded": float(np.median(exp[a])),
            "sum_expanded": int(np.sum(exp[a])),
            "a0_pinned_saving_match_rate": float(np.mean([int(r["saving"] == r["pinned_measured_saving"]) for r in arm_rows])) if a == "A0_e44_syntactic" else None,
            "r32_sem_bestcost_match_rate": float(np.mean([int(r["best_cost"] == r["pinned_r32_sem_best_cost"]) for r in arm_rows])) if a == "A2_e44_semphase" else None,
        }

    # Family-specific summary (cnot_dihedral etc.)
    fam_stats = {}
    for fam in ("cnot_dihedral", "iqp", "theorem7"):
        idx = [i for i, k in enumerate(keys) if k[0].startswith(fam + "::")]
        s2f = int(np.sum(s2_mask[idx]))
        fam_stats[fam] = {
            "n_rows": len(idx),
            "n_a2_improved_rows": s2f,
            "a2_improved_fraction": float(s2f / len(idx)),
            "a1_ge_a2_on_a2_improved": float(np.sum(recap_mask[idx]) / s2f) if s2f else None,
            "mean_gain_a1_over_a0": float(np.mean(sav["A1_full_syntactic"][idx] - sav["A0_e44_syntactic"][idx])),
            "mean_gain_a2_over_a0": float(np.mean(sav["A2_e44_semphase"][idx] - sav["A0_e44_syntactic"][idx])),
            "mean_gain_a3_over_a1": float(np.mean(sav["A3_full_semphase"][idx] - sav["A1_full_syntactic"][idx])),
            "mean_gain_a4_over_a0": float(np.mean(sav["A4_e44_cx"][idx] - sav["A0_e44_syntactic"][idx])),
            "mean_gain_a5_over_a1": float(np.mean(sav["A5_full_semexact"][idx] - sav["A1_full_syntactic"][idx])),
        }

    return {
        "control_gate_a0_matches_pinned_100pct": bool(arm_stats["A0_e44_syntactic"]["a0_pinned_saving_match_rate"] == 1.0),
        "n_cells": n_cells, "n_unique_windows": 480, "n_paired_rows": len(keys),
        "n_cells_over_n_unique_structures_note": "theorem7 circuits are seed-independent: 20 cells collapse to 4 distinct circuits; circuit-cluster bootstrap by cell reported as locked, effective distinct circuits smaller",
        "arm_stats": arm_stats,
        "h1": {
            "verdict": h1_verdict, "h1a_pass": h1a_pass, "h1b_pass": h1b_pass,
            "F_recapture": f_recap, "R_phase_full": r_phase_full,
            "n_S2_improved_rows": int(np.sum(s2_mask)), "n_S2_exact_rows": int(np.sum(s2_ex)),
            "exact_only_sensitivity": {"F_recapture": f_recap_ex, "R_phase_full": r_phase_full_ex},
        },
        "h2_min_cx_rule_patch": {"pass": h2_pass, "R_cx": r_cx},
        "hb_exact_vs_phase_decomposition": {
            "sum_gain_A3_over_A1": float(np.sum(sav["A3_full_semphase"] - sav["A1_full_syntactic"])),
            "sum_gain_A5_over_A1_exact": float(np.sum(sav["A5_full_semexact"] - sav["A1_full_syntactic"])),
            "sum_gain_A3_over_A5_phase_only": float(np.sum(sav["A3_full_semphase"] - sav["A5_full_semexact"])),
        },
        "family_breakdown": fam_stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--anchor", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "e140_semantic_scope")
    args = parser.parse_args()
    out = args.out
    (out / "logs").mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []
    t_start = time.perf_counter()

    def log(msg: str) -> None:
        line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] (+{time.perf_counter() - t_start:.2f}s) {msg}"
        log_lines.append(line)
        with (out / "logs" / "run.log").open("a", encoding="utf-8", newline="") as fh:
            fh.write(line + "\n")
        print(line, flush=True)

    lock_bytes = args.lock.read_bytes()
    lock_sha = hashlib.sha256(lock_bytes).hexdigest()
    lock = json.loads(lock_bytes.decode("utf-8"))
    anchor = json.loads(args.anchor.read_text(encoding="utf-8"))
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    assert lock_sha == anchor["lock_sha256"], "lock sha mismatch"
    assert lock["locked_commit"] == anchor["locked_commit"], "anchor commit mismatch"
    assert subprocess.run(["git", "merge-base", "--is-ancestor", lock["locked_commit"], head], cwd=ROOT).returncode == 0, "locked commit is not ancestor of HEAD"
    deviations_path = out / "DEVIATIONS.md"
    dev_text = deviations_path.read_text(encoding="utf-8") if deviations_path.exists() else ""
    self_sha = sha256_file(Path(__file__).resolve())
    deviated_files = []
    for rel, digest in sorted(lock["file_sha256"].items()):
        cur_sha = sha256_file(ROOT / rel)
        if cur_sha != digest:
            assert rel == "scripts/run_e140_semantic_scope.py", f"non-driver locked file changed: {rel}"
            assert "D1" in dev_text and self_sha in dev_text, "driver deviation not registered in DEVIATIONS.md D1 with exact driver SHA-256"
            deviated_files.append({"path": rel, "locked_sha256": digest, "run_sha256": cur_sha, "deviation_id": "D1"})
    dev_sha = hashlib.sha256(deviations_path.read_bytes()).hexdigest() if deviations_path.exists() else None
    log(f"LOCK VERIFIED sha256={lock_sha} commit={head}")

    write_json(out / "protocol.json", {
        "experiment_id": "E140_SEMANTIC_SCOPE_CAUSAL_DECOMPOSITION",
        "locked_commit": head, "lock_sha256": lock_sha,
        "lock_path_relative": args.lock.resolve().relative_to(ROOT.resolve()).as_posix(),
        "run_commit": head,
        "deviation_log": {"path": "runs/e140_semantic_scope/DEVIATIONS.md", "sha256": dev_sha, "deviated_files": deviated_files},
        "arms": {k: {"commutation_mode": v[0], "rule_scope": v[1]} for k, v in ARMS.items()},
        "part1_budget": {"state_budget": 20000, "time_budget_seconds": 30.0, "horizons": [2, 3], "workers": 4},
        "prereg_document": lock["prereg_document"],
    })
    write_json(out / "code_provenance.json", {
        "commit": head,
        "file_sha256": {rel: sha256_file(ROOT / rel) for rel in sorted(lock["file_sha256"])},
        "data_pinned_sha256": lock["data_sha256"],
        "tool_versions": {
            "qiskit": __import__("qiskit").__version__,
            "pytket": __import__("pytket").__version__,
            "tzap": __import__("importlib.metadata", fromlist=["version"]).version("tzap"),
        },
    })

    # Part 1
    windows, win_meta = load_selected_windows()
    write_json(out / "windows_480.json", windows)
    log(f"Part1 input reconstruction OK: {win_meta}")
    tasks = [(w, arm) for w in windows for arm in ARMS]
    p1_rows: list[dict[str, Any]] = []
    p1_wit: list[dict[str, Any]] = []
    p1_timing: list[dict[str, Any]] = []
    t_p1 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for idx, (r, w_, dt) in enumerate(pool.map(_part1_worker, tasks, chunksize=8)):
            p1_rows.extend(r)
            p1_wit.extend(w_)
            p1_timing.append({"arm": r[0]["arm"], "elapsed_s": dt})
            if (idx + 1) % 360 == 0:
                log(f"Part1 progress {idx + 1}/{len(tasks)} tasks (+{time.perf_counter() - t_p1:.1f}s)")
    p1_rows.sort(key=lambda r: (r["arm"], r["cell"], r["width"], r["start"], r["horizon"]))
    p1_wit.sort(key=lambda w: (w["key"][0], w["key"][1], w["key"][2], w["key"][3], w["key"][4]))
    write_csv_lf(out / "raw_part1_rows.csv", p1_rows, list(p1_rows[0].keys()))
    with (out / "raw_part1_witnesses.jsonl").open("w", encoding="utf-8", newline="") as fh:
        for rec in p1_wit:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    log(f"Part1 done in {time.perf_counter() - t_p1:.1f}s")

    # Part 3 (parallel pool, closed immediately)
    t_p3 = time.perf_counter()
    selected_circuits = part3_circuits()
    c0_data: dict[str, tuple[int, list[list[Any]]]] = {}
    pass_tasks = []
    for p in selected_circuits:
        raw = qasm2.load(str(p), custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
        c0 = transpile(raw, basis_gates=list(NAM_BASIS), optimization_level=0, seed_transpiler=0)
        st = state_from_qiskit_ops(c0)
        gdata = [[g.name, list(g.qubits), g.angle] for g in st.gates]
        rel_name = f"{p.parent.parent.name}/{p.name}"
        c0_data[rel_name] = (st.num_qubits, gdata)
        for arm_label in (None, "P_A0", "P_A2", "P_A4"):
            pass_tasks.append((rel_name, st.num_qubits, gdata, arm_label))
    pass_results: dict[tuple[str, str], dict[str, Any]] = {}
    p3_timing: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for rec, dt in pool.map(_part3_pass_worker, pass_tasks):
            pass_results[(rec["name"], rec["arm"])] = rec
            p3_timing.append({"name": rec["name"], "arm": rec["arm"], "elapsed_s": dt})
    log(f"Part3 search passes done in {time.perf_counter() - t_p3:.1f}s; all search pools closed")

    # Part 3 external baselines & metric aggregation in main process (no search pools active)
    p3_rows: list[dict[str, Any]] = []
    p3_wall_log: list[dict[str, Any]] = []
    for name, (n_qubits, c0_gates) in sorted(c0_data.items()):
        st0 = to_state(n_qubits, c0_gates)
        qc0, _ = state_to_qiskit(st0, active_only=False)
        u_ref = np.asarray(Operator(qc0).data)
        m = qc0.num_qubits
        # input_C0 and pass outputs
        for arm_label in ("input_C0", "P_A0", "P_A2", "P_A4"):
            rec = pass_results[(name, arm_label)]
            qc = state_to_qiskit(to_state(n_qubits, rec["gates"]), active_only=False)[0]
            met = _circ_metrics(qc, u_ref, m)
            p3_rows.append({"circuit": name, "method": arm_label, "kind": "pass" if arm_label != "input_C0" else "input",
                            "replacements": rec["replacements"], "pass_fuse_tripped": rec["pass_fuse_tripped"], **met})
        # external baselines
        base_cx = sum(1 for i in qc0.data if len(i.qubits) == 2)
        for er in run_external_on_window(qc0, u_ref):
            wall_s = er.pop("_wall_s")
            # run_external_on_window computes window `saving_total` vs base_total; recompute saving fields already consistent for full circuit.
            p3_rows.append({"circuit": name, "method": er["baseline"], "kind": "external",
                            "replacements": "", "pass_fuse_tripped": "", "total_gates": er["total_gates"],
                            "cx": er["cx"], "depth": er["depth"], "overlap": er["overlap"], "equiv_ok": er["equiv_ok"]})
            p3_wall_log.append({"circuit": name, "method": er["baseline"], "elapsed_s": wall_s})
    p3_rows.sort(key=lambda r: (r["circuit"], r["method"]))
    write_csv_lf(out / "raw_part3_circuits.csv", p3_rows, ["circuit", "method", "kind", "total_gates", "cx", "depth", "overlap", "equiv_ok", "replacements", "pass_fuse_tripped"])
    log(f"Part3 external metrics done (+{time.perf_counter() - t_start:.1f}s)")

    # Part 1b: clean single-process timing & external baselines on 48 windows (every 10th of 480)
    t_p1b = time.perf_counter()
    sub48 = windows[::10]
    assert len(sub48) == 48
    p1b_rows: list[dict[str, Any]] = []
    p1b_wall: list[dict[str, Any]] = []
    for w in sub48:
        ws = to_state(w["num_qubits"], w["gates"])
        qc, _ = state_to_qiskit(ws, active_only=True)
        u_in = np.asarray(Operator(qc).data)
        for arm in ARMS:
            mode, scope = ARMS[arm]
            t0 = time.perf_counter()
            certs = search_landscape_horizons_compact(
                ws, LIB, horizons=(2, 3), state_budget=20000, rule_scope=scope,
                time_budget_seconds=30.0, commutation_mode=mode,
            )
            dt = time.perf_counter() - t0
            for h in (2, 3):
                c = certs[str(h)]
                p1b_rows.append({
                    "method": arm, "kind": "engine", "cell": w["cell"], "width": w["width"], "start": w["start"],
                    "horizon": h, "saving_total": ws.cost - int(c["best_cost"]), "best_cost": int(c["best_cost"]),
                    "baseline_cost": ws.cost, "status": c["status"], "equiv_ok": 1,
                    "overlap": "", "cx": "", "saving_cx": "",
                })
            p1b_wall.append({"method": arm, "cell": w["cell"], "width": w["width"], "start": w["start"], "call_wall_s_both_horizons": dt})
        for er in run_external_on_window(qc, u_in):
            wall_s = er.pop("_wall_s")
            # External baselines optimize the window circuit as a whole (not per-horizon); record on horizon=0 row and repeat summary pairing on horizon=2/3 via same baseline quality.
            for h in (2, 3):
                p1b_rows.append({
                    "method": er["baseline"], "kind": "external", "cell": w["cell"], "width": w["width"], "start": w["start"],
                    "horizon": h, "saving_total": er["saving_total"], "best_cost": w["baseline_cost"] - er["saving_total"],
                    "baseline_cost": w["baseline_cost"], "status": "EXTERNAL_BASELINE", "equiv_ok": er["equiv_ok"],
                    "overlap": er["overlap"], "cx": er["cx"], "saving_cx": er["saving_cx"],
                })
            p1b_wall.append({"method": er["baseline"], "cell": w["cell"], "width": w["width"], "start": w["start"], "call_wall_s_both_horizons": wall_s})
    p1b_rows.sort(key=lambda r: (r["method"], r["cell"], r["width"], r["start"], r["horizon"]))
    write_csv_lf(out / "raw_part1b_baselines.csv", p1b_rows, list(p1b_rows[0].keys()))
    log(f"Part1b single-process clean timing done in {time.perf_counter() - t_p1b:.1f}s")

    # Deterministic summary (NO wall-clock)
    p1_summary = compute_part1_summary(windows, p1_rows)
    # Part 1b summary
    b_map = {}
    for r in p1b_rows:
        b_map.setdefault((r["cell"], r["width"], r["start"], r["horizon"]), {})[r["method"]] = r
    ext_methods = ["tzap_O3", "tzap_Osuper", "Qiskit_L3", "pytket_FPO"]
    best_ext = {}
    win_counts = {a: {"win_vs_best_ext": 0, "tie_vs_best_ext": 0, "lose_vs_best_ext": 0, "win_vs_tzapO3": 0, "lose_vs_tzapO3": 0} for a in ARMS}
    p1b_diffs = {a: [] for a in ARMS}
    for k, mdict in b_map.items():
        bext = max([int(mdict[e]["saving_total"]) for e in ext_methods if int(mdict[e]["equiv_ok"]) == 1] + [0])
        best_ext[k] = bext
        for a in ARMS:
            s = int(mdict[a]["saving_total"])
            if s > bext:
                win_counts[a]["win_vs_best_ext"] += 1
            elif s == bext:
                win_counts[a]["tie_vs_best_ext"] += 1
            else:
                win_counts[a]["lose_vs_best_ext"] += 1
            se = int(mdict["tzap_O3"]["saving_total"]) if int(mdict["tzap_O3"]["equiv_ok"]) == 1 else -999999 if int(mdict["tzap_O3"]["equiv_ok"]) == 1 else -999999 if int(mdict["tzap_O3"]["equiv_ok"]) == 1 else -999999 if int(mdict["tzap_O3"]["equiv_ok"]) == 1 else -999999
            if s > se:
                win_counts[a]["win_vs_tzapO3"] += 1
            if s < se:
                win_counts[a]["lose_vs_tzapO3"] += 1
            p1b_diffs[a].append(s - bext)
    p1b_summary = {
        "n_windows": 48, "n_engine_rows": 48 * 2,
        "external_equiv_failures": sum(1 for r in p1b_rows if r["kind"] == "external" and r["equiv_ok"] != 1),
        "mean_saving_total": {a: float(np.mean([r["saving_total"] for r in p1b_rows if r["method"] == a])) for a in list(ARMS) + ext_methods},
        "win_tie_lose": win_counts,
        "mean_diff_vs_best_external": {a: float(np.mean(p1b_diffs[a])) for a in ARMS},
        "wallclock_stats_reference_note": "wall-clock values stored exclusively in logs/wallclock_summary.json",
    }

    # Part 3 summary with bootstrap CIs on CX paired differences (2,000 circuit bootstrap)
    by_c: dict[str, dict[str, dict[str, Any]]] = {}
    for r in p3_rows:
        by_c.setdefault(r["circuit"], {})[r["method"]] = r
    ckeys = sorted(by_c)
    rng = np.random.default_rng(20261223)
    ext_m = ["tzap_O3", "tzap_Osuper", "Qiskit_L3", "pytket_FPO"]
    min_ext_cx = np.array([min(int(by_c[c][e]["cx"]) for e in ext_m) for c in ckeys], dtype=float)
    q3_cx = np.array([int(by_c[c]["tzap_O3"]["cx"]) for c in ckeys], dtype=float)
    tk_cx = np.array([int(by_c[c]["pytket_FPO"]["cx"]) for c in ckeys], dtype=float)
    p3_summary: dict[str, Any] = {
        "n_circuits": len(ckeys),
        "equiv_failures": sum(1 for r in p3_rows if r["equiv_ok"] != 1 and r["method"] != "input_C0"),
        "pass_fuse_trips": sum(int(r["pass_fuse_tripped"]) for r in p3_rows if r["kind"] == "pass"),
        "min_external_equiv_ok_per_circuit": int(min(all(int(by_c[c][e]["equiv_ok"]) for e in ext_m) for c in ckeys)),
        "mean_metrics": {
            m: {
                "cx": float(np.mean([by_c[c][m]["cx"] for c in ckeys])),
                "total_gates": float(np.mean([by_c[c][m]["total_gates"] for c in ckeys])),
                "depth": float(np.mean([by_c[c][m]["depth"] for c in ckeys])),
                "cx_sum": int(sum(int(by_c[c][m]["cx"]) for c in ckeys)),
            }
            for m in ("input_C0",) + tuple(ARMS_P3_NAMES) + tuple(ext_m)
        },
    }
    for pass_name in ("P_A0", "P_A2", "P_A4"):
        pcx = np.array([int(by_c[c][pass_name]["cx"]) for c in ckeys], dtype=float)
        d_best = min_ext_cx - pcx  # positive means pass beats all external baselines
        d_tk = tk_cx - pcx
        idx = rng.integers(0, len(ckeys), size=(2000, len(ckeys)))
        q_lo, q_hi = [float(x) for x in np.quantile(d_best[idx].mean(axis=1), [0.025, 0.975])]
        q_lo2, q_hi2 = [float(x) for x in np.quantile(d_tk[idx].mean(axis=1), [0.025, 0.975])]
        p3_summary[pass_name] = {
            "mean_cx_advantage_vs_min_external": float(np.mean(d_best)),
            "ci95_advantage_vs_min_external": [q_lo, q_hi],
            "n_circuits_beating_all_external_cx": int(np.sum(d_best > 0)),
            "mean_cx_advantage_vs_pytket_FPO": float(np.mean(d_tk)),
            "ci95_advantage_vs_pytket_FPO": [q_lo2, q_hi2],
        }

    summary = {
        "experiment_id": "E140_SEMANTIC_SCOPE_CAUSAL_DECOMPOSITION",
        "locked_commit": head,
        "lock_sha256": lock_sha,
        "run_commit": head,
        "deviation_log_sha256": dev_sha,
        "input_reconstruction": win_meta,
        "part1_causal_decomposition": p1_summary,
        "part1b_external_baselines": p1b_summary,
        "part3_end_to_end": p3_summary,
    }
    write_json(out / "summary.json", summary)

    # Wall-clock exclusively in logs/
    wall_summary = {
        "part1_parallel_wall_s_total": time.perf_counter() - t_p1,
        "part1_task_wall_s_by_arm": {
            a: {"sum": float(sum(x["elapsed_s"] for x in p1_timing if x["arm"] == a)),
                "mean": float(np.mean([x["elapsed_s"] for x in p1_timing if x["arm"] == a])),
                "median": float(np.median([x["elapsed_s"] for x in p1_timing if x["arm"] == a]))}
            for a in ARMS
        },
        "part3_pass_wall_s_by_arm": {
            a: {"mean": float(np.mean([x["elapsed_s"] for x in p3_timing if x["arm"] == a])),
                "median": float(np.median([x["elapsed_s"] for x in p3_timing if x["arm"] == a]))}
            for a in ("P_A0", "P_A2", "P_A4")
        },
        "part1b_single_process_call_wall_s": {
            m: {"mean_per_window_call": float(np.mean([x["call_wall_s_both_horizons"] for x in p1b_wall if x["method"] == m])),
                "median_per_window_call": float(np.median([x["call_wall_s_both_horizons"] for x in p1b_wall if x["method"] == m])),
                "total_s": float(sum(x["call_wall_s_both_horizons"] for x in p1b_wall if x["method"] == m))}
            for m in list(ARMS) + ext_methods
        },
        "part3_external_wall_s_total": float(sum(x["elapsed_s"] for x in p3_wall_log)),
        "driver_total_wall_s": float(time.perf_counter() - t_start),
        "workers_cap": 4,
        "blas_threads_per_worker": 1,
    }
    write_json(out / "logs" / "wallclock_summary.json", wall_summary)
    log(f"DONE. Driver total wall {wall_summary['driver_total_wall_s']:.1f}s; H1 verdict={p1_summary['h1']['verdict']}")
    return 0 if p1_summary["control_gate_a0_matches_pinned_100pct"] else 2


ARMS_P3_NAMES = ("P_A0", "P_A2", "P_A4")

if __name__ == "__main__":
    raise SystemExit(main())
