"""Circuit baseline methods and layout-aligned equivalence checks (used by worker subprocess).

All circuits handled here are pure-unitary and parameter-free in {cx,h,x,rz} basis
(qc_ref produced via load_suite_circuit + canonical {cx,h,x,rz} lowering).
"""
from __future__ import annotations

import base64
import os
import pickle
import time

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

import numpy as np
import pyzx
import tzap
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.transpiler import CouplingMap
from qiskit_aer import AerSimulator
from pytket.passes import FullPeepholeOptimise

from src.wire_contract import run_pytket_adapter

BASIS = ["cx", "h", "x", "rz"]
TOPO_NAMES = ("line", "grid", "ibm_heavy_hex")
SEEDS = (0, 1, 2, 3, 4)


def b64_encode_qc(qc: QuantumCircuit) -> str:
    return base64.b64encode(pickle.dumps(qc, protocol=pickle.HIGHEST_PROTOCOL)).decode("ascii")


def b64_decode_qc(s: str) -> QuantumCircuit:
    return pickle.loads(base64.b64decode(s.encode("ascii")))


def cm_from_edges(edges: list[list[int]]) -> CouplingMap:
    return CouplingMap([tuple(int(x) for x in e) for e in edges])


def _phys_index_for_logical(logical_int: int, mapping: list[int]) -> int:
    phys = 0
    for i in range(len(mapping)):
        if (logical_int >> i) & 1:
            phys |= 1 << int(mapping[i])
    return phys


def _clean_for_aer(qc: QuantumCircuit) -> QuantumCircuit:
    """Return a clean circuit on fresh wires with barriers/delays/measures stripped."""
    out = QuantumCircuit(qc.num_qubits)
    for inst in qc.data:
        if inst.operation.name in ("barrier", "delay", "measure"):
            continue
        out.append(inst.operation, list(inst.qubits), [])
    return out


def _evolve_probes_aer(sim: AerSimulator, qc_clean: QuantumCircuit, probes_phys: list[np.ndarray]) -> list[np.ndarray]:
    """Evolve each probe vector genuinely via explicit initialize() prepended to circuit.

    NOTE: qiskit_aer 0.17.2 silently ignores run(initial_statevector=...); prepending
    initialize(psi) into the circuit itself is verified to give exact fid=1.0 vs Statevector.
    """
    n = qc_clean.num_qubits
    batch = []
    for v in probes_phys:
        qc_prep = QuantumCircuit(n)
        qc_prep.initialize(v, list(range(n)))
        qc_prep.compose(qc_clean, inplace=True)
        qc_prep.save_statevector()
        batch.append(qc_prep)
    res = sim.run(batch).result()
    return [np.asarray(res.get_statevector(k), dtype=np.complex128) for k in range(len(probes_phys))]


class EquivVerifier:
    """Layout-aligned equivalence via Aer C++ statevector on 4 real probes (2 basis + 2 Gaussian).

    Same index convention as src/hybrid_opt/equiv.py (bit i = qubit i for basis mapping),
    scatter-based virtual->physical and physical expected mapping so bit-index order cancels.
    Never constructs dense 2^N x 2^N Operator matrices. Only enabled for N <= 12.
    """

    MAX_SV_N = 12

    def __init__(self, qc_ref: QuantumCircuit, seed: int = 12345):
        self.n = qc_ref.num_qubits
        self.qc_ref = _clean_for_aer(qc_ref)
        self.v_refs = None
        self.probes = None
        self.sim = None
        self._layout_cache: dict[tuple, tuple] = {}
        if self.n > self.MAX_SV_N:
            return
        self.sim = AerSimulator(method="statevector")
        dim = 1 << self.n
        rng = np.random.default_rng(seed + self.n)
        probes: list[np.ndarray] = []
        # Two distinct computational basis patterns (sensitive to layout permutation) + 2 Gaussian vectors
        for idxs in (range(0, self.n, 2), range(1, self.n, 3)):
            b = np.zeros(dim, dtype=np.complex128)
            b[sum(1 << i for i in idxs)] = 1.0
            probes.append(b)
        for _ in range(2):
            psi = rng.normal(size=dim) + 1j * rng.normal(size=dim)
            psi /= np.linalg.norm(psi)
            probes.append(psi)
        self.v_refs = _evolve_probes_aer(self.sim, self.qc_ref, probes)
        self.probes = probes

    def check(self, qc_cand: QuantumCircuit, topo: str) -> tuple[bool | None, str, float | None]:
        if topo == "logical":
            key = ("logical",)
        else:
            lay = getattr(qc_cand, "layout", None)
            if lay is None:
                return False, "missing_layout_for_routed_check", 0.0
            ip = list(lay.initial_index_layout(filter_ancillas=True))
            fp = list(lay.final_index_layout(filter_ancillas=True))
            key = (tuple(ip), tuple(fp))
        n_phys = qc_cand.num_qubits
        if n_phys != self.n:
            return False, f"phys_qubit_count_mismatch:{n_phys}!={self.n}", 0.0
        if self.n > self.MAX_SV_N:
            return None, "unverified_large_n", None
        if key not in self._layout_cache:
            if key == ("logical",):
                col_map = np.arange(1 << self.n, dtype=np.int64)
                row_map = np.arange(1 << self.n, dtype=np.int64)
            else:
                ip, fp = key[0], key[1]
                if len(ip) != self.n or len(fp) != self.n or len(set(ip)) != self.n or len(set(fp)) != self.n:
                    return False, "layout_invalid", 0.0
                dim = 1 << self.n
                col_map = np.array([_phys_index_for_logical(i, ip) for i in range(dim)], dtype=np.int64)
                row_map = np.array([_phys_index_for_logical(i, fp) for i in range(dim)], dtype=np.int64)
            self._layout_cache[key] = (col_map, row_map)
        col_map, row_map = self._layout_cache[key]
        dim_phys = 1 << n_phys
        cand_clean = _clean_for_aer(qc_cand)
        v_in_list = []
        v_exp_list = []
        for v_log, v_ref in zip(self.probes, self.v_refs):
            v_in_phys = np.zeros(dim_phys, dtype=np.complex128)
            v_in_phys[col_map] = v_log
            v_in_list.append(v_in_phys)
            v_exp_phys = np.zeros(dim_phys, dtype=np.complex128)
            v_exp_phys[row_map] = v_ref
            v_exp_list.append(v_exp_phys)
        v_ps = _evolve_probes_aer(self.sim, cand_clean, v_in_list)
        min_ov = 1.0
        for v_p, v_exp_phys in zip(v_ps, v_exp_list):
            ov = float(abs(np.vdot(v_exp_phys, v_p)))
            if ov < min_ov:
                min_ov = ov
        method = "aer_sv_real_probes_4probes_layout_aligned" if topo != "logical" else "aer_sv_real_probes_4probes_logical"
        return bool(min_ov >= 1.0 - 1e-9), method, min_ov


def metrics_row(
    method: str, topo: str, seed: int | None, status: str, wall_ms: float,
    qc_out: QuantumCircuit | None = None, equiv_info=None, error: str = "", flags: dict | None = None,
) -> dict:
    row = {
        "method": method,
        "topo": topo,
        "seed": "" if seed is None else seed,
        "status": status,
        "cx_count": "",
        "depth": "",
        "num_gates_total": "",
        "wall_ms": round(float(wall_ms), 4),
        "equiv_ok": "",
        "equiv_method": "",
        "equiv_overlap": "",
        "error": error[:200],
    }
    if flags:
        row.update(flags)
    if qc_out is not None and status == "ok":
        ops = qc_out.count_ops()
        row["cx_count"] = int(ops.get("cx", 0))
        row["depth"] = int(qc_out.depth())
        row["num_gates_total"] = int(sum(ops.values()))
    if equiv_info is not None and status == "ok":
        eq_ok, eq_m, eq_ov = equiv_info
        row["equiv_ok"] = "" if eq_ok is None else int(eq_ok)
        row["equiv_method"] = eq_m
        row["equiv_overlap"] = "" if eq_ov is None else f"{eq_ov:.15f}"
    return row


def op_fast_logical_and_qiskit_routed(entry: dict, qc_ref: QuantumCircuit, topo_edges: dict) -> list[dict]:
    n = qc_ref.num_qubits
    ver = EquivVerifier(qc_ref)
    rows = []
    # orig
    t0 = time.perf_counter()
    rows.append(metrics_row("orig", "logical", None, "ok", (time.perf_counter() - t0) * 1000.0, qc_out=qc_ref, equiv_info=(True, "self_identity", 1.0)))
    # Qiskit L3 logical
    t0 = time.perf_counter()
    try:
        q_l3 = transpile(qc_ref, basis_gates=BASIS, optimization_level=3)
        dt = (time.perf_counter() - t0) * 1000.0
        eq = ver.check(q_l3, "logical")
        rows.append(metrics_row("Qiskit_L3_logical", "logical", None, "ok", dt, q_l3, eq))
    except Exception as e:
        rows.append(metrics_row("Qiskit_L3_logical", "logical", None, "error", (time.perf_counter() - t0) * 1000.0, error=f"{type(e).__name__}:{e}"))
    # Qiskit L3 routed on 3 topologies x 5 seeds
    for tn in TOPO_NAMES:
        cm = cm_from_edges(topo_edges[tn][str(n)])
        for s in SEEDS:
            t0 = time.perf_counter()
            try:
                q_out = transpile(qc_ref, coupling_map=cm, basis_gates=BASIS, optimization_level=3, seed_transpiler=s)
                dt = (time.perf_counter() - t0) * 1000.0
                eq = ver.check(q_out, tn)
                rows.append(metrics_row("Qiskit_L3_routed", tn, s, "ok", dt, q_out, eq))
            except Exception as e:
                rows.append(metrics_row("Qiskit_L3_routed", tn, s, "error", (time.perf_counter() - t0) * 1000.0, error=f"{type(e).__name__}:{e}"))
    return rows


def op_tzap_logical(entry: dict, qc_ref: QuantumCircuit) -> tuple[list[dict], str | None]:
    ver = EquivVerifier(qc_ref)
    try:
        qasm_in = qasm2.dumps(qc_ref)
        t0 = time.perf_counter()
        res = tzap.optimize_qasm(qasm_in, level="O3", parallel=False)
        dt_tz = (time.perf_counter() - t0) * 1000.0
        txt = res.qasm if hasattr(res, "qasm") else str(res)
        cand = qasm2.loads(txt)
        qc_z = transpile(cand, basis_gates=BASIS, optimization_level=0)
        # drop barriers if any
        qc_z_clean = QuantumCircuit(qc_z.num_qubits)
        for inst in qc_z.data:
            if inst.operation.name != "barrier":
                qc_z_clean.append(inst.operation, list(inst.qubits), [])
        eq = ver.check(qc_z_clean, "logical")
        row = metrics_row("tzap_O3_logical", "logical", None, "ok", dt_tz, qc_z_clean, eq)
        return [row], b64_encode_qc(qc_z_clean)
    except Exception as e:
        row = metrics_row("tzap_O3_logical", "logical", None, "error", 0.0, error=f"{type(e).__name__}:{e}")
        return [row], None


def op_pytket_logical(entry: dict, qc_ref: QuantumCircuit) -> tuple[list[dict], str | None]:
    ver = EquivVerifier(qc_ref)
    try:
        t0 = time.perf_counter()
        q_out, _, _ = run_pytket_adapter(qc_ref, lambda: FullPeepholeOptimise(), "materialize_swaps_aligned")
        qc_tk = transpile(q_out, basis_gates=BASIS, optimization_level=0)
        qc_tk_clean = QuantumCircuit(qc_tk.num_qubits)
        for inst in qc_tk.data:
            if inst.operation.name != "barrier":
                qc_tk_clean.append(inst.operation, list(inst.qubits), [])
        dt = (time.perf_counter() - t0) * 1000.0
        eq = ver.check(qc_tk_clean, "logical")
        row = metrics_row("pytket_FPO_logical", "logical", None, "ok", dt, qc_tk_clean, eq)
        return [row], b64_encode_qc(qc_tk_clean)
    except Exception as e:
        row = metrics_row("pytket_FPO_logical", "logical", None, "error", 0.0, error=f"{type(e).__name__}:{e}")
        return [row], None


def op_route_logical_variant(entry: dict, qc_ref: QuantumCircuit, qc_in: QuantumCircuit, variant: str, topo_edges: dict) -> list[dict]:
    ver = EquivVerifier(qc_ref)
    n = qc_ref.num_qubits
    method = "tzap_O3_routed" if variant == "tzap" else "pytket_FPO_routed"
    rows = []
    for tn in TOPO_NAMES:
        cm = cm_from_edges(topo_edges[tn][str(n)])
        for s in SEEDS:
            t0 = time.perf_counter()
            try:
                q_out = transpile(qc_in, coupling_map=cm, basis_gates=BASIS, optimization_level=3, seed_transpiler=s)
                dt = (time.perf_counter() - t0) * 1000.0
                eq = ver.check(q_out, tn)
                rows.append(metrics_row(method, tn, s, "ok", dt, q_out, eq))
            except Exception as e:
                rows.append(metrics_row(method, tn, s, "error", (time.perf_counter() - t0) * 1000.0, error=f"{type(e).__name__}:{e}"))
    return rows


def op_pyzx_logical(entry: dict, qc_ref: QuantumCircuit) -> list[dict]:
    ver = EquivVerifier(qc_ref)
    try:
        t0 = time.perf_counter()
        qasm_in = qasm2.dumps(qc_ref)
        circ = pyzx.Circuit.from_qasm(qasm_in)
        g = circ.to_graph()
        pyzx.full_reduce(g)
        ec = pyzx.extract_circuit(g)
        import math as _math
        n_w = qc_ref.num_qubits
        qout = QuantumCircuit(n_w)
        for gt in ec.gates:
            cls = type(gt).__name__
            if cls == "HAD":
                qout.h(gt.target)
            elif cls in ("CNOT", "CX"):
                qout.cx(gt.control, gt.target)
            elif cls == "CZ":
                qout.cz(gt.control, gt.target)
            elif cls == "SWAP":
                qout.swap(gt.target, gt.control)
            elif cls == "ZPhase":
                qout.rz(float(gt.phase) * _math.pi, gt.target)
            elif cls == "XPhase":
                qout.rx(float(gt.phase) * _math.pi, gt.target)
            elif cls == "X":
                qout.x(gt.target)
            elif cls == "Z":
                qout.z(gt.target)
            elif cls == "S":
                qout.s(gt.target)
            elif cls == "T":
                qout.t(gt.target)
            else:
                raise ValueError(f"unhandled_pyzx_gate:{cls}")
        qc_pz_clean = transpile(qout, basis_gates=BASIS, optimization_level=0)
        final_qc = QuantumCircuit(n_w)
        for inst in qc_pz_clean.data:
            if inst.operation.name != "barrier":
                final_qc.append(inst.operation, list(inst.qubits), [])
        dt = (time.perf_counter() - t0) * 1000.0
        eq = ver.check(final_qc, "logical")
        row = metrics_row("PyZX_full_reduce", "logical", None, "ok", dt, final_qc, eq)
        return [row]
    except Exception as e:
        return [metrics_row("PyZX_full_reduce", "logical", None, "error", (time.perf_counter() - t0) * 1000.0, error=f"{type(e).__name__}:{e}")]


def dispatch_op(op: str, payload: dict) -> dict:
    qc_ref = b64_decode_qc(payload["qc_ref_b64"]) if payload.get("qc_ref_b64") else None
    entry = payload.get("entry", {})
    if op == "fast_logical_and_qiskit_routed":
        rows = op_fast_logical_and_qiskit_routed(entry, qc_ref, payload["topo_edges"])
        return {"rows": rows}
    if op == "tzap_logical":
        rows, b64 = op_tzap_logical(entry, qc_ref)
        return {"rows": rows, "qc_b64": b64}
    if op == "pytket_logical":
        rows, b64 = op_pytket_logical(entry, qc_ref)
        return {"rows": rows, "qc_b64": b64}
    if op == "route_logical_variant":
        qc_in = b64_decode_qc(payload["qc_in_b64"])
        rows = op_route_logical_variant(entry, qc_ref, qc_in, payload["variant"], payload["topo_edges"])
        return {"rows": rows}
    if op == "pyzx_logical":
        rows = op_pyzx_logical(entry, qc_ref)
        return {"rows": rows}
    raise ValueError(f"unknown op {op}")
