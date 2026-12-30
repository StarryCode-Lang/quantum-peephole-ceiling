"""Large-scale real-source circuit corpus builder and unified loader.

Sources (all read-only upstream):
  * MQTBench (42 families) from pure-Qiskit generator source under ``runs/vendor/mqt/bench/benchmarks``.
  * QASMBench PNNL (252 OpenQASM 2 files) under ``runs/corpus_raw/qasmbench``.
  * Local repository benchmarks (188 QASM) under ``data/benchmarks/instances`` (``data/benchmarks/**/instances``).

Manifest categories and flags
-----------------------------
* ``has_control_flow``: True if circuit contains ``if_else`` / ``for_loop`` / ``while_loop`` /
  ``switch_case`` or classical-condition instructions.
* ``pure_unitary``: True iff ``not has_control_flow``, there is no ``reset``, and all measurements
  (if any) are **terminal** (no subsequent quantum gate acts on a measured wire). For such circuits
  ``unitary_core`` (removing ``measure``/``barrier``/``delay``) is a genuine unitary on all ``n`` qubits.
  - ``category == 'unitary'``: pure unitary with no measurements in original circuit.
  - ``category == 'terminal_measured'``: pure_unitary True and has terminal measurements (original
    circuit kept in ``qpy_path``/``qasm_path``; unitary core in ``unitary_core_path`` with
    measurement mapping recorded in ``params_json['measurement_map']``).
  - ``category == 'control_flow'``: ``has_control_flow=True`` (``pure_unitary=False``).
  - ``category == 'non_unitary_reset'``: has ``reset`` without control flow (e.g. ``mlqae``).
* ``loadable``: True iff ``load_circuit(entry)`` is verified to load the circuit. All 252 QASMBench
  files are indexed: files > ``QASMBENCH_LOAD_MAX_BYTES`` (3 MB) or otherwise failing are indexed
  with ``loadable=False`` and explicit ``load_error`` (never silently dropped).

Large QPY caches live in gitignored ``runs/corpus/``; lightweight manifest/metadata JSON(L)/CSV and
``summary.json`` live in ``data/benchmark_corpus/``. MQTBench circuits can also be regenerated from
``params_json`` via the factory if caches are absent (deterministic seeds).
"""

from __future__ import annotations

import csv
import hashlib
import importlib
import inspect
import json
import math
import multiprocessing as mp
import os
import pkgutil
import queue as queue_mod
import random
import re
import time
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any, Iterable, Optional

from qiskit import QuantumCircuit, qasm2, qpy
from qiskit.circuit.library.standard_gates import get_standard_gate_name_mapping
from qiskit.qasm2.parse import CustomInstruction

REPO_ROOT = Path(__file__).resolve().parents[2]
MQT_VENDOR_DIR = REPO_ROOT / "runs" / "vendor"
QASMBENCH_DIR = REPO_ROOT / "runs" / "corpus_raw" / "qasmbench"
LOCAL_BENCH_DIR = REPO_ROOT / "data" / "benchmarks"
CACHE_ROOT = REPO_ROOT / "runs" / "corpus"
MANIFEST_DIR = REPO_ROOT / "data" / "benchmark_corpus"

QASMBENCH_LOAD_MAX_BYTES = 3_000_000  # 3 MB cap per QASMBench file for full Qiskit parsing

CFLOW_NAMES = {"if_else", "for_loop", "while_loop", "switch_case"}
WIDTH_BINS = ("3-8", "9-16", "17-32", "33-64", "65+", "<3")


def width_bin(n: int) -> str:
    if n < 3:
        return "<3"
    if n <= 8:
        return "3-8"
    if n <= 16:
        return "9-16"
    if n <= 32:
        return "17-32"
    if n <= 64:
        return "33-64"
    return "65+"


# ---------------------------------------------------------------------------
# MQTBench registry loading
# ---------------------------------------------------------------------------

_MQT_REG_CACHE: Optional[dict[str, Any]] = None


def get_mqt_registry() -> dict[str, Any]:
    """Return MQTBench ``registered_benchmarks()`` dict using clean absolute-path import."""
    global _MQT_REG_CACHE
    if _MQT_REG_CACHE is not None:
        return _MQT_REG_CACHE
    vdir = str(MQT_VENDOR_DIR.resolve())
    if vdir not in os.sys.path:
        os.sys.path.insert(0, vdir)
    import mqt.bench.benchmarks as pkg  # type: ignore

    for m in pkgutil.iter_modules(pkg.__path__):
        if not m.name.startswith("_"):
            try:
                importlib.import_module(f"{pkg.__name__}.{m.name}")
            except Exception:
                pass
    from mqt.bench.benchmarks._registry import registered_benchmarks

    _MQT_REG_CACHE = registered_benchmarks()
    return _MQT_REG_CACHE


# ---------------------------------------------------------------------------
# QASMBench QASM2 robust loader
# ---------------------------------------------------------------------------

_QASM2_CI: Optional[list[CustomInstruction]] = None


def _qasm2_custom_instructions() -> list[CustomInstruction]:
    global _QASM2_CI
    if _QASM2_CI is not None:
        return _QASM2_CI
    m = get_standard_gate_name_mapping()
    names = [
        "u1", "u2", "u3", "u", "p", "cx", "cy", "cz", "cp", "cu1", "cu3", "cu", "id", "u0",
        "x", "y", "z", "h", "s", "sdg", "t", "tdg", "rx", "ry", "rz", "sx", "sxdg", "swap",
        "iswap", "dcx", "ecr", "cswap", "csx", "ccx", "ccz", "crx", "cry", "crz", "ch",
        "rxx", "ryy", "rzz", "rzx", "c3x", "c4x", "rccx", "rc3x", "xx_plus_yy", "xx_minus_yy",
    ]
    ci: list[CustomInstruction] = []
    for k in names:
        if k in m:
            g = m[k]
            ci.append(CustomInstruction(k, len(g.params), g.num_qubits, type(g), builtin=True))
    _QASM2_CI = ci
    return _QASM2_CI


def preprocess_openqasm2(txt: str) -> str:
    """Fix known QASMBench OpenQASM 2 export quirks without altering circuit semantics.

    1. Ensure ``qelib1.inc`` is included when gates are used without ``include``.
    2. Some Cirq-exported files declare ``qreg reg[N]`` but emit ``measure q[i] -> c[i]``:
       rewrite undeclared single-register measure source to the declared register name.
    3. Ensure ``creg`` exists for any classical register referenced by ``measure``.
    """
    clean = re.sub(r"//[^\n]*", "", txt)
    if "qelib1.inc" not in clean and "include" not in clean:
        txt = 'include "qelib1.inc";\n' + txt
        clean = 'include "qelib1.inc";\n' + clean
    qregs = {nm: int(sz) for nm, sz in re.findall(r"qreg\s+([A-Za-z_]\w*)\s*\[\s*(\d+)\s*\]", clean)}
    cregs = {nm: int(sz) for nm, sz in re.findall(r"creg\s+([A-Za-z_]\w*)\s*\[\s*(\d+)\s*\]", clean)}

    m_pairs = re.findall(r"measure\s+([A-Za-z_]\w*)\s*\[(\d+)\]\s*->\s*([A-Za-z_]\w*)\s*\[(\d+)\]", clean)
    src_names = {p[0] for p in m_pairs}
    for mreg in src_names:
        if mreg not in qregs and len(qregs) == 1:
            only_q = next(iter(qregs))
            txt = re.sub(rf"measure\s+{mreg}\s*\[", f"measure {only_q}[", txt)
            clean = re.sub(rf"measure\s+{mreg}\s*\[", f"measure {only_q}[", clean)
    for _, _, mc, idx in m_pairs:
        if mc not in cregs:
            idxs = [int(x) for x in re.findall(rf"measure\s+\w+\s*\[\d+\]\s*->\s*{mc}\s*\[(\d+)\]", clean)]
            sz = max(idxs) + 1 if idxs else 1
            decl = f"creg {mc}[{sz}];"
            if "OPENQASM 2.0;" in txt:
                txt = txt.replace("OPENQASM 2.0;", f"OPENQASM 2.0;\n{decl}", 1)
            else:
                txt = f"OPENQASM 2.0;\n{decl}\n" + txt
            clean = clean.replace("OPENQASM 2.0;", f"OPENQASM 2.0;\n{decl}", 1)
            cregs[mc] = sz
    return txt


def load_qasm_text(txt: str) -> QuantumCircuit:
    """Parse OpenQASM 2 text with standard gate custom instructions; fall back to qiskit.qasm3."""
    ci = _qasm2_custom_instructions()
    txt2 = preprocess_openqasm2(txt)
    try:
        return qasm2.loads(txt2, custom_instructions=ci)
    except Exception as e1:
        # Fallback: OpenQASM 3 parser (some files may use qasm3 syntax or opaque definitions)
        try:
            from qiskit import qasm3

            return qasm3.loads(txt2)
        except Exception:
            raise e1


def load_qasm_file(path: str | Path) -> QuantumCircuit:
    p = Path(path)
    txt = p.read_text(encoding="utf-8", errors="replace")
    return load_qasm_text(txt)


# ---------------------------------------------------------------------------
# Circuit analysis, fingerprints, and unitary core
# ---------------------------------------------------------------------------


def _as_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v).strip().lower() in ("true", "1", "yes")


def analyze_flags(qc: QuantumCircuit) -> dict[str, Any]:
    """Compute control-flow, reset, terminal-measurement flags and measurement map."""
    n = qc.num_qubits
    has_cf = False
    has_reset = False
    last_unitary_pos_on_q = [-1] * n  # instruction index of last non-measure/barrier/delay op touching q
    measure_entries: list[tuple[int, int, int, str, int]] = []  # (inst_idx, qpos, cpos, creg_name, creg_idx)
    n_measures = 0

    for idx, inst in enumerate(qc.data):
        nm = inst.operation.name
        if nm in CFLOW_NAMES or getattr(inst.operation, "condition", None) is not None:
            has_cf = True
        if nm == "reset":
            has_reset = True
        if nm == "measure":
            qpos = qc.find_bit(inst.qubits[0]).index
            if inst.clbits:
                cpos = qc.find_bit(inst.clbits[0]).index
                cf = qc.find_bit(inst.clbits[0])
                creg_name = cf.registers[0][0].name if cf.registers else "__c__"
                creg_idx = cf.registers[0][1] if cf.registers else cpos
            else:
                cpos, creg_name, creg_idx = -1, "__c__", -1
            measure_entries.append((idx, qpos, cpos, creg_name, creg_idx))
            n_measures += 1
        elif nm not in ("barrier", "delay"):
            for q in inst.qubits:
                last_unitary_pos_on_q[qc.find_bit(q).index] = idx

    # Measurement is terminal iff no later unitary touches that qubit.
    all_terminal = True
    for inst_idx, qpos, _, _, _ in measure_entries:
        if last_unitary_pos_on_q[qpos] > inst_idx:
            all_terminal = False
            break

    pure_unitary = (not has_cf) and (not has_reset) and all_terminal
    if has_cf:
        cat = "control_flow"
    elif has_reset or not all_terminal:
        cat = "non_unitary_reset" if not has_cf else "control_flow"
    elif n_measures > 0:
        cat = "terminal_measured"
    else:
        cat = "unitary"

    # Measurement map metadata: qubit pos, qubit label, clbit pos, classical label
    qlabels = []
    for q in qc.qubits:
        f = qc.find_bit(q)
        qlabels.append(f"{f.registers[0][0].name}[{f.registers[0][1]}]" if f.registers else f"q_{f.index}")
    meas_map = [
        {
            "qpos": qp,
            "qlabel": qlabels[qp],
            "cpos": cp,
            "creg": crn,
            "creg_index": cri,
        }
        for (_, qp, cp, crn, cri) in measure_entries
    ]
    return {
        "has_control_flow": bool(has_cf),
        "has_reset": bool(has_reset),
        "terminal_measurements": bool(all_terminal and n_measures > 0),
        "pure_unitary": bool(pure_unitary),
        "category": cat,
        "num_measures": n_measures,
        "measurement_map": meas_map,
    }


def extract_unitary_core(qc: QuantumCircuit) -> QuantumCircuit:
    """Return circuit with ``measure``, ``barrier``, ``delay`` removed, preserving qregs, global_phase, labels."""
    core = QuantumCircuit(*qc.qregs, name=f"{qc.name}_core")
    core.global_phase = qc.global_phase
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("measure", "barrier", "delay"):
            continue
        cpos = [qc.find_bit(c).index for c in inst.clbits]
        core.append(inst.operation, list(inst.qubits), inst.clbits)
    return core


def _param_repr(p: Any) -> str:
    try:
        v = float(p)
        if math.isfinite(v):
            # round to 1e-12 to avoid trivial float repr noise, still catches 1e-3 perturbations
            return f"{v:.12f}"
    except Exception:
        pass
    return repr(p)


def structural_fingerprint(qc: QuantumCircuit) -> str:
    """SHA-256 over canonical structure in ``qc.qubits`` positional order (register names ignored)."""
    h = hashlib.sha256()
    h.update(f"n={qc.num_qubits};nc={qc.num_clbits};gp={float(qc.global_phase):.12f};".encode("utf-8"))
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        qpos = tuple(qc.find_bit(q).index for q in inst.qubits)
        cpos = tuple(qc.find_bit(c).index for c in inst.clbits)
        params = tuple(_param_repr(p) for p in inst.operation.params)
        cond = getattr(inst.operation, "condition", None)
        cond_s = repr(cond) if cond is not None else ""
        h.update(f"{nm}|{qpos}|{cpos}|{params}|{cond_s};".encode("utf-8"))
    return h.hexdigest()


def _count_gates(qc: QuantumCircuit) -> tuple[int, int]:
    ng = 0
    n2 = 0
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "delay"):
            continue
        ng += 1
        if len(inst.qubits) == 2:
            n2 += 1
    return ng, n2


# ---------------------------------------------------------------------------
# QPY IO helpers
# ---------------------------------------------------------------------------


def _save_qpy(qc: QuantumCircuit, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    with open(tmp, "wb") as f:
        qpy.dump(qc, f)
    os.replace(tmp, path)


def _load_qpy(path: Path) -> QuantumCircuit:
    with open(path, "rb") as f:
        return qpy.load(f)[0]


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(p.resolve())


def _abs(rel_path: str | Path) -> Path:
    p = Path(rel_path)
    return p if p.is_absolute() else (REPO_ROOT / p)


# ---------------------------------------------------------------------------
# MQTBench instance plan (42 families, curated widths + seeds + params)
# ---------------------------------------------------------------------------

BASE_WIDTHS = [4, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96]
DENSE_WIDTHS = [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 24, 28, 32, 40, 48, 56, 64, 80, 96]


def plan_mqt_specs() -> dict[str, list[dict[str, Any]]]:
    """Curated parameter specs per MQTBench family (~25-60 per family; shor adjusted by availability).

    Every spec's first argument is ``num_qubits`` except ``shor`` which takes ``circuit_size``
    (stored in spec under ``circuit_size`` and passed as positional arg by worker).
    """
    plan: dict[str, list[dict[str, Any]]] = {}

    def widths_ok(n: int, fam: str) -> bool:
        if fam == "half_adder":
            return n >= 3 and n % 2 == 1
        if fam == "hrs_cumulative_multiplier":
            return n >= 5 and (n - 1) % 4 == 0
        if fam in ("multiplier", "rg_qft_multiplier"):
            return n >= 4 and n % 4 == 0
        if fam == "simon":
            return n >= 4 and n % 2 == 0
        if fam == "teleportation":
            return n >= 3 and n % 3 == 0
        if fam == "seven_qubit_steane_code":
            return n >= 13 and n % 13 == 0
        if fam == "shors_nine_qubit_code":
            return n >= 17 and n % 17 == 0
        if fam == "quantum_metropolis":
            return n >= 5
        return n >= 3

    general_dense = [
        "ae", "bell", "bv", "full_adder", "ghz", "hhl", "modular_adder", "qft",
        "qftentangled", "qnn", "wstate", "dj", "superdense_coding",
    ]
    extra_int_widths = [17, 18, 19, 21, 22, 23, 26, 30, 36, 44, 52, 72]
    for fam in general_dense:
        ws = sorted(set(DENSE_WIDTHS + extra_int_widths))
        plan[fam] = [{"num_qubits": n} for n in ws]
    # ae with probability parameter (different Ry angles -> distinct circuits)
    plan["ae"] += [{"num_qubits": n, "probability": pr} for pr in (0.1, 0.3, 0.4) for n in [4, 8, 12, 16, 24, 32, 48, 64]]

    # Extra high-width coverage on cheap families (65+ bucket)
    for fam in ("bell", "ghz", "qft", "ae", "bv", "graphstate", "vqe_su2"):
        ws = list({s["num_qubits"] for s in plan.get(fam, [])}) if fam in plan else []
        extra = [w for w in [112, 128] if w not in ws]
        plan.setdefault(fam, []).extend({"num_qubits": w} for w in extra)

    # graphstate with seeds and degrees
    plan["graphstate"] = []
    for n in DENSE_WIDTHS + [112]:
        for s in (1, 2, 3, 5):
            for deg in (2,):
                if n - 1 >= deg:
                    plan["graphstate"].append({"num_qubits": n, "seed": s, "degree": deg})

    # Seed-bearing families
    plan["qaoa"] = []
    for n in DENSE_WIDTHS:
        for s, rep in ((1, 2), (2, 2), (3, 3)):
            plan["qaoa"].append({"num_qubits": n, "seed": s, "repetitions": rep})

    plan["randomcircuit"] = []
    for n in DENSE_WIDTHS:
        for s in (1, 2, 3):
            plan["randomcircuit"].append({"num_qubits": n, "seed": s})

    for fam in ("qpeexact", "qpeinexact"):
        plan[fam] = [{"num_qubits": n, "seed": s} for n in BASE_WIDTHS for s in (1, 2, 3)]

    # Adders with kind parameter (3 kinds expand width diversity and add real variants)
    plan["cdkm_ripple_carry_adder"] = []
    plan["vbe_ripple_carry_adder"] = []
    for kind, pred in [
        ("full", lambda n: n >= 4 and (n - 1) % 3 == 0),
        ("half", lambda n: n >= 3 and n % 3 == 0),
        ("fixed", lambda n: n >= 3 and (n + 1) % 3 == 0),
    ]:
        # Step by 1 (not 3) so all residue classes modulo 3 are tested by the factory.
        grid = [n for n in range(3, 160) if pred(n)][:20]
        for n in grid:
            plan["cdkm_ripple_carry_adder"].append({"num_qubits": n, "kind": kind})
            plan["vbe_ripple_carry_adder"].append({"num_qubits": n, "kind": kind})

    plan["draper_qft_adder"] = [
        {"num_qubits": n, "kind": k} for k in ("half", "fixed") for n in BASE_WIDTHS + [18, 36, 72]
    ]

    plan["multiplier"] = [{"num_qubits": n} for n in [4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 48, 64, 80, 96]]
    plan["rg_qft_multiplier"] = [{"num_qubits": n} for n in [4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80]]

    # half_adder (odd >= 3), hrs (4k+1)
    plan["half_adder"] = [{"num_qubits": n} for n in range(3, 128, 2)][:26]
    plan["hrs_cumulative_multiplier"] = [{"num_qubits": n} for n in (5 + 4 * k for k in range(24))]

    # VQE ansatz families with reps / entanglement variation
    plan["vqe_real_amp"] = [
        {"num_qubits": n, "reps": r, "entanglement": e}
        for (r, e) in [(1, "linear"), (2, "reverse_linear"), (3, "full"), (2, "circular")]
        for n in BASE_WIDTHS[:7]
    ]
    plan["vqe_su2"] = [
        {"num_qubits": n, "reps": r, "entanglement": e}
        for (r, e) in [(1, "linear"), (2, "reverse_linear"), (3, "full"), (2, "circular")]
        for n in DENSE_WIDTHS[:9]
    ]
    plan["vqe_two_local"] = [
        {"num_qubits": n, "reps": r, "entanglement": e, "rotation_blocks": rb}
        for (r, e, rb) in [
            (1, "full", "ry"),
            (2, "linear", "ry"),
            (2, "circular", "rz"),
            (3, "reverse_linear", "ry"),
        ]
        for n in DENSE_WIDTHS[:9]
    ]

    # Simon: even widths + multiple hidden strings
    plan["simon"] = []
    rng = random.Random(20261230)
    for n in range(4, 100, 2):
        plan["simon"].append({"num_qubits": n})
        L = n // 2
        hs = "".join(rng.choice("01") for _ in range(L - 1)) + "1"  # nonzero guaranteed by last char? ensure '1' anywhere
        if "1" not in hs:
            hs = "1" + "0" * (L - 1)
        plan["simon"].append({"num_qubits": n, "hidden_string": hs})

    # bmw and qwalk with depth variation
    plan["bmw_quark_cardinality"] = [
        {"num_qubits": n, "depth": d} for d in (1, 2, 3) for n in DENSE_WIDTHS[:9]
    ]
    plan["bmw_quark_copula"] = [
        {"num_qubits": n, "depth": d} for d in (1, 2, 3) for n in DENSE_WIDTHS[:9]
    ]
    plan["qwalk"] = [{"num_qubits": n, "depth": d} for d in (1, 2, 3) for n in BASE_WIDTHS[:10]]

    # Grover: cap search exponentiation to safe widths (pure when for_loop=False)
    plan["grover"] = [{"num_qubits": n, "for_loop": False} for n in [4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 18]]
    plan["grover"] += [{"num_qubits": n, "for_loop": True} for n in [4, 6, 8, 10]]

    # Shor: only circuit_size=18 generates quickly (sizes 42/58/74 exceed budget)
    plan["shor"] = [{"circuit_size": 18}]

    # Control-flow families (indexed separately, has_control_flow=True)
    plan["dynamic_qft"] = [{"num_qubits": n} for n in BASE_WIDTHS + [20]]
    plan["ghz_dynamic"] = [{"num_qubits": n} for n in DENSE_WIDTHS]
    plan["teleportation"] = [{"num_qubits": n} for n in range(3, 115, 3)][:30]
    plan["seven_qubit_steane_code"] = [{"num_qubits": n} for n in [13, 26, 39, 52, 65, 78, 91, 104, 117, 130, 143, 156]]
    plan["shors_nine_qubit_code"] = [{"num_qubits": n} for n in [17, 34, 51, 68, 85, 102, 119, 136, 153, 170]]
    plan["iqpe"] = [
        {"num_qubits": n, "seed": s, "exact": ex}
        for (n, s, ex) in [
            (3, 1, True), (4, 1, True), (6, 2, True), (8, 3, True), (10, 5, True),
            (12, 1, False), (14, 2, False), (16, 3, False), (20, 5, True), (4, 2, False),
            (5, 3, True), (6, 5, False), (7, 1, True), (8, 2, False), (10, 5, False),
        ]
    ]
    plan["mlqae"] = [
        {"num_qubits": n, "num_rounds": r}
        for r in (1, 2, 3) for n in [5, 6, 8, 10, 12, 16, 24, 32]
    ]
    plan["quantum_metropolis"] = [
        {"num_qubits": n, "num_evaluation_qubits": ev, "num_steps": st}
        for (n, ev, st) in [
            (5, 1, 1), (7, 1, 1), (9, 1, 2), (11, 2, 1), (13, 1, 1), (15, 2, 2),
            (9, 2, 1), (11, 1, 2), (13, 3, 1), (19, 3, 2), (23, 4, 1), (17, 3, 1),
        ]
    ]
    return plan


def _mqt_worker_family(family: str, specs: list[dict[str, Any]], out_q: Any) -> None:
    """Child process worker: generate all specs of one family, cache QPY, push summary rows."""
    for k, v in (("OMP_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1")):
        os.environ[k] = "1"
    t_fam = time.perf_counter()
    reg = get_mqt_registry()
    factory = reg[family].factory
    sig = inspect.signature(factory)
    param_names = list(sig.parameters.keys())
    first_param = param_names[0] if param_names else "num_qubits"

    for idx, params in enumerate(specs):
        t0 = time.perf_counter()
        try:
            # Call positional first argument + remaining keyword args (handles keyword-only like for_loop)
            p_clean = dict(params)
            if "num_qubits" in p_clean:
                first_val = p_clean.pop("num_qubits")
            elif "circuit_size" in p_clean:
                first_val = p_clean.pop("circuit_size")
            else:
                first_val = None
            qc = factory(first_val, **p_clean) if first_val is not None else factory(**p_clean)
            dt = time.perf_counter() - t0
            flags = analyze_flags(qc)
            nq = qc.num_qubits
            cid = f"mqt_{family}_p{params.get('num_qubits', params.get('circuit_size', 0))}_{hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:8]}"
            orig_qpy = CACHE_ROOT / "mqtbench" / family / f"{cid}.qpy"
            orig_qpy_rel = ""
            try:
                _save_qpy(qc, orig_qpy)
                orig_qpy_rel = _rel(orig_qpy)
            except Exception:
                orig_qpy_rel = ""
            core_path_rel = ""
            ng_core, n2_core = _count_gates(qc)
            core_fp = structural_fingerprint(qc)
            if flags["pure_unitary"]:
                core = extract_unitary_core(qc)
                core_qpy = CACHE_ROOT / "mqtbench" / family / f"{cid}_core.qpy"
                try:
                    _save_qpy(core, core_qpy)
                    core_path_rel = _rel(core_qpy)
                except Exception:
                    core_path_rel = ""
                ng_core, n2_core = _count_gates(core)
                core_fp = structural_fingerprint(core)
            rec = {
                "ok": True,
                "family": family,
                "corpus_id": cid,
                "num_qubits": nq,
                "num_gates": ng_core if flags["pure_unitary"] else _count_gates(qc)[0],
                "num_two_qubit": n2_core if flags["pure_unitary"] else _count_gates(qc)[1],
                "num_clbits": qc.num_clbits,
                "has_control_flow": flags["has_control_flow"],
                "pure_unitary": flags["pure_unitary"],
                "category": flags["category"],
                "params_json": json.dumps(
                    {
                        **params,
                        "first_param_name": first_param,
                        "measurement_map": flags["measurement_map"],
                        "has_reset": flags["has_reset"],
                        "gen_time_s": round(dt, 4),
                    },
                    sort_keys=True,
                ),
                "qasm_path": "",
                "qpy_path": orig_qpy_rel,
                "unitary_core_path": core_path_rel,
                "circuit_fingerprint": core_fp,
                "fingerprint_basis": "unitary_core_positional" if flags["pure_unitary"] else "original_positional",
                "source": "mqtbench",
                "loadable": True,
                "load_error": "",
            }
            rec["spec_idx"] = idx
            out_q.put(rec)
        except Exception as e:
            out_q.put(
                {
                    "ok": False,
                    "family": family,
                    "spec_idx": idx,
                    "params": params,
                    "error": f"{type(e).__name__}: {str(e)[:160]}",
                }
            )


def generate_mqt_corpus(
    max_workers: int = 2,
    family_timeout: float = 120.0,
    plan: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate all MQTBench families with process-per-family isolation and timeouts.

    Returns ``(records, failures)``. Skipped/failed generator attempts are returned in
    ``failures`` (never silently dropped).
    """
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")
    auto_fill_missing = plan is None  # explicit sub-plans are respected verbatim
    plan = dict(plan) if plan is not None else plan_mqt_specs()
    reg = get_mqt_registry()
    # Guarantee every registered MQTBench family has a spec list on full builds.
    if auto_fill_missing:
        for fam in sorted(reg.keys()):
            if fam not in plan or not plan[fam]:
                if fam == "shor":
                    plan[fam] = [{"circuit_size": 18}]
                else:
                    plan[fam] = [{"num_qubits": n} for n in BASE_WIDTHS]

    ctx = mp.get_context("spawn")
    out_q = ctx.Queue()
    families = sorted(plan.keys())
    pending = list(families)
    # state per running family: proc, start, n_exp, received_idx set, dead_since
    running: dict[str, dict[str, Any]] = {}
    records: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    max_workers = max(1, min(int(max_workers), 2))

    def _account_missing(fam: str, reason: str) -> None:
        st = running[fam]
        got = st["received_idx"]
        for sidx, s in enumerate(plan[fam]):
            if sidx not in got:
                failures.append({"family": fam, "spec_idx": sidx, "params": s, "error": reason})
                got.add(sidx)

    while pending or running:
        while pending and len(running) < max_workers:
            fam = pending.pop(0)
            specs = plan[fam]
            p = ctx.Process(target=_mqt_worker_family, args=(fam, specs, out_q), daemon=True)
            p.start()
            running[fam] = {
                "proc": p, "start": time.perf_counter(), "n_exp": len(specs),
                "received_idx": set(), "dead_since": None,
            }

        # Drain all immediately available queue items (fast batching instead of 1 item per sleep)
        got_any = False
        try:
            while True:
                item = out_q.get(timeout=0.05 if not got_any else 0.001)
                got_any = True
                fam = item["family"]
                sidx = item.get("spec_idx")
                if fam in running:
                    if sidx is not None and sidx in running[fam]["received_idx"]:
                        continue  # duplicate protection
                    running[fam]["received_idx"].add(sidx)
                if item.get("ok"):
                    item.pop("spec_idx", None)
                    records.append(item)
                else:
                    failures.append(item)
                if len(running.get(fam, {}).get("received_idx", ())) == running.get(fam, {}).get("n_exp", -1):
                    pass
        except queue_mod.Empty:
            pass

        now = time.perf_counter()
        for fam in list(running.keys()):
            st = running[fam]
            proc = st["proc"]
            n_exp = st["n_exp"]
            n_got = len(st["received_idx"])
            if n_got >= n_exp:
                # All expected messages received — safe to reap process and mark family complete.
                proc.join(timeout=1.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=3)
                print(f"[mqt] {fam}: received {n_got}/{n_exp} in {now - st['start']:.1f}s", flush=True)
                del running[fam]
            elif not proc.is_alive():
                if st["dead_since"] is None:
                    st["dead_since"] = now
                elif now - st["dead_since"] > 2.0:
                    # Process exited and pipe had 2s grace to drain; account remaining specs as failed.
                    _account_missing(fam, f"worker_exited_exitcode={proc.exitcode}_unreported_specs")
                    print(f"[mqt] {fam}: worker exited early, accounted {n_got}/{n_exp}", flush=True)
                    del running[fam]
            elif now - st["start"] > family_timeout:
                proc.kill()
                proc.join(timeout=5)
                _account_missing(fam, f"family_timeout>{family_timeout}s")
                print(f"[mqt] {fam}: TIMEOUT, accounted {len(st['received_idx'])}/{n_exp}", flush=True)
                del running[fam]

        if not got_any:
            time.sleep(0.01)

    # Deduplicate by corpus_id deterministically (first occurrence) and sort
    seen_cid = set()
    dedup_records = []
    for r in records:
        if r["corpus_id"] not in seen_cid:
            seen_cid.add(r["corpus_id"])
            dedup_records.append(r)
    dedup_records.sort(key=lambda r: r["corpus_id"])
    return dedup_records, failures


# ---------------------------------------------------------------------------
# QASMBench and local indexing / loading
# ---------------------------------------------------------------------------

_ENTRY_COLUMNS = [
    "corpus_id",
    "family",
    "source",
    "num_qubits",
    "num_gates",
    "num_two_qubit",
    "num_clbits",
    "has_control_flow",
    "pure_unitary",
    "loadable",
    "load_error",
    "category",
    "qasm_path",
    "qpy_path",
    "unitary_core_path",
    "params_json",
    "circuit_fingerprint",
    "fingerprint_basis",
]


def _fast_qasm_header_and_gate_estimate(path: Path) -> tuple[int, int, int, int]:
    """Stream an oversize QASM2 file to estimate qreg width, creg count, top-level statement count.

    Counts semicolons outside ``gate ... { ... }`` bodies and ignores comments; avoids reading
    90 MB files into Qiskit memory. Returns ``(num_qubits, num_clbits, num_stmts, size_bytes)``.
    """
    size = path.stat().st_size
    max_q = 0
    c_total = 0
    stmts = 0
    depth = 0
    in_comment = False
    in_gate_decl = False
    line_buf: list[str] = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.split("//", 1)[0]
            s = line.strip()
            if not s:
                continue
            line_buf.append(s)
            joined = " ".join(line_buf[-4:])
            mq = re.search(r"\bqreg\s+\w+\s*\[\s*(\d+)\s*\]", s)
            if mq:
                max_q += int(mq.group(1))
            mc = re.search(r"\bcreg\s+\w+\s*\[\s*(\d+)\s*\]", s)
            if mc:
                c_total += int(mc.group(1))
            if re.match(r"^(gate|opaque)\b", s):
                in_gate_decl = "{" in s or "opaque" in s
            if in_gate_decl:
                depth += line.count("{") - line.count("}")
                if "opaque" in s and ";" in s:
                    in_gate_decl = False
                    stmts += 0
                elif "{" in s and depth <= 0:
                    in_gate_decl = False
            else:
                stmts += line.count(";")
            if len(line_buf) > 8:
                line_buf = line_buf[-4:]
    return max_q, c_total, stmts, size


def _qasm_entry_from_circuit(
    cid: str,
    family: str,
    source: str,
    qasm_rel: str,
    qc: QuantumCircuit,
    size_bytes: int,
    core_cache: Path,
) -> dict[str, Any]:
    flags = analyze_flags(qc)
    ng_orig, n2_orig = _count_gates(qc)
    core_path_rel = ""
    if flags["pure_unitary"]:
        core = extract_unitary_core(qc)
        try:
            _save_qpy(core, core_cache)
            core_path_rel = _rel(core_cache)
        except Exception:
            core_path_rel = ""
        ng, n2 = _count_gates(core)
        fp = structural_fingerprint(core)
        fp_basis = "unitary_core_positional"
    else:
        ng, n2 = ng_orig, n2_orig
        fp = structural_fingerprint(qc)
        fp_basis = "original_positional"
    # Save original QPY cache for fast repeated load_circuit(); some QASM2 big-int classical
    # conditions exceed i64 and cannot be serialized by QPY — fall back to qasm_path transparently.
    orig_qpy_rel = ""
    orig_qpy = core_cache.parent / f"{core_cache.stem.removesuffix('_core')}_orig.qpy"
    try:
        _save_qpy(qc, orig_qpy)
        orig_qpy_rel = _rel(orig_qpy)
    except Exception:
        orig_qpy_rel = ""
    return {
        "corpus_id": cid,
        "family": family,
        "source": source,
        "num_qubits": qc.num_qubits,
        "num_gates": ng,
        "num_two_qubit": n2,
        "num_clbits": qc.num_clbits,
        "has_control_flow": flags["has_control_flow"],
        "pure_unitary": flags["pure_unitary"],
        "loadable": True,
        "load_error": "",
        "category": flags["category"],
        "qasm_path": qasm_rel,
        "qpy_path": orig_qpy_rel,
        "unitary_core_path": core_path_rel,
        "params_json": json.dumps(
            {
                "file_size_bytes": size_bytes,
                "measurement_map": flags["measurement_map"],
                "has_reset": flags["has_reset"],
                "num_gates_original_top": ng_orig,
            },
            sort_keys=True,
        ),
        "circuit_fingerprint": fp,
        "fingerprint_basis": fp_basis,
    }


def _load_qasm_isolated_worker(rel_paths: list[tuple[str, str, str, Path]], out_q: Any) -> None:
    """Child worker loading a batch of QASM files (for parallel QASMBench + local indexing)."""
    for k, v in (("OMP_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1")):
        os.environ[k] = "1"
    for cid, fam, source, p in rel_paths:
        t0 = time.perf_counter()
        qasm_rel = _rel(p)
        core_cache = CACHE_ROOT / source / f"{cid}_core.qpy"
        try:
            qc = load_qasm_file(p)
            rec = _qasm_entry_from_circuit(cid, fam, source, qasm_rel, qc, p.stat().st_size, core_cache)
            out_q.put({"kind": "ok", "rec": rec})
        except Exception as e:
            # Oversize fallback if failure was due to resource/parse: still index header
            try:
                nq, ncl, nst, sz = _fast_qasm_header_and_gate_estimate(p)
            except Exception:
                nq, ncl, nst, sz = -1, -1, -1, p.stat().st_size
            fp = hashlib.sha256(p.read_bytes() if sz < 10_000_000 else b"").hexdigest() if sz < 10_000_000 else hashlib.sha256(str(p).encode()).hexdigest()
            out_q.put(
                {
                    "kind": "fail",
                    "rec": {
                        "corpus_id": cid,
                        "family": fam,
                        "source": source,
                        "num_qubits": nq if nq > 0 else 0,
                        "num_gates": nst,
                        "num_two_qubit": -1,
                        "num_clbits": ncl,
                        "has_control_flow": False,
                        "pure_unitary": False,
                        "loadable": False,
                        "load_error": f"{type(e).__name__}: {str(e)[:160]}",
                        "category": "indexed_unloaded",
                        "qasm_path": qasm_rel,
                        "qpy_path": "",
                        "unitary_core_path": "",
                        "params_json": json.dumps({"file_size_bytes": sz, "num_gates_stream_estimate": nst}, sort_keys=True),
                        "circuit_fingerprint": fp,
                        "fingerprint_basis": "raw_or_path_fallback",
                    },
                }
            )


def qasmbench_algorithm_family(p: Path, root: Path) -> str:
    """Extract algorithm-level family name from a QASMBench path (e.g. qasmbench_adder, qasmbench_qv)."""
    rel = p.relative_to(root)
    parent = p.parent.name
    name = parent if parent.lower() not in ("small", "medium", "large") and rel.parts[0].lower() in ("small", "medium", "large") else p.stem
    name = re.sub(r"_transpiled$", "", name, flags=re.I)
    upper = name.upper()
    if "QV" == upper or upper.startswith("QV_") or name.lower().startswith("qv"):
        algo = "qv"
    elif "QAOA" in upper:
        # Extract QAOA variant prefix (e.g. qaoa_3sat or qaoa)
        m_q = re.search(r"(QAOA(?:_[A-Za-z0-9]+?)?)(?:_N\d+|_n\d+|_angles|$)", name, flags=re.I)
        algo = m_q.group(1).lower() if m_q else "qaoa"
    else:
        # Strip size suffixes like _n118, _N100, _k3_N..., trailing _transpiled
        name2 = re.sub(r"_transpiled$", "", name, flags=re.I)
        m_cut = re.search(r"_(?:n|N)\d+", name2)
        if m_cut:
            name2 = name2[: m_cut.start()]
        else:
            m_cut2 = re.search(r"_\d+.*$", name2)
            if m_cut2 and not name2.startswith("factor"):
                name2 = name2[: m_cut2.start()]
        algo = re.sub(r"[^a-zA-Z0-9]+", "_", name2).strip("_").lower() or "unknown"
    return f"qasmbench_{algo}"


def _qasm_family_from_path(p: Path, root: Path, source: str) -> str:
    rel = p.relative_to(root)
    if source == "qasmbench_pnnl":
        return qasmbench_algorithm_family(p, root)
    stem = p.stem
    m = re.match(r"^\d+_e\d+_([a-zA-Z_]+)_\d+_", stem)
    if m:
        return f"local_{m.group(1)}"
    return f"local_{stem.split('_')[0]}"


def index_qasm_sources(
    qasmbench_dir: Path = QASMBENCH_DIR,
    local_dir: Path = LOCAL_BENCH_DIR,
    max_workers: int = 2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Index all 252 QASMBench files + all local QASMs.

    Returns ``(manifest_rows_all, loadable_verified_rows)``. Oversize QASMBench files (>3MB)
    are indexed with ``loadable=False`` and header/stream metadata without attempting full parse.
    """
    entries: list[tuple[str, str, str, Path, bool]] = []
    # tuple: (cid, fam, source, path, try_load)

    qfiles = sorted(qasmbench_dir.rglob("*.qasm")) if qasmbench_dir.exists() else []
    for i, p in enumerate(qfiles):
        rel_parts = p.relative_to(qasmbench_dir).parts
        tier = rel_parts[0] if len(rel_parts) > 1 else "unknown"
        parent_dir = p.parent.name
        cid = f"qasm_{tier}_{parent_dir}_{p.stem}_{i:03d}".replace(" ", "_")
        cid = re.sub(r"[^A-Za-z0-9_]", "_", cid)
        fam = _qasm_family_from_path(p, qasmbench_dir, "qasmbench_pnnl")
        try_load = p.stat().st_size <= QASMBENCH_LOAD_MAX_BYTES
        entries.append((cid, fam, "qasmbench_pnnl", p, try_load))

    lfiles = sorted(local_dir.rglob("*.qasm")) if local_dir.exists() else []
    for i, p in enumerate(lfiles):
        cid = f"local_{i:04d}_" + hashlib.sha1(str(p).encode()).hexdigest()[:8]
        fam = _qasm_family_from_path(p, local_dir, "local")
        entries.append((cid, fam, "local", p, True))

    results: dict[str, dict[str, Any]] = {}
    to_parse = [(cid, fam, src, p) for (cid, fam, src, p, tl) in entries if tl]

    ctx = mp.get_context("spawn")
    out_q = ctx.Queue()
    # Chunk files into balanced batches (round-robin so large files spread across workers)
    max_workers = max(1, min(int(max_workers), 2))
    batches: list[list[tuple[str, str, str, Path]]] = [[] for _ in range(max_workers)]
    # Sort by file size descending for balanced assignment
    to_parse_sorted = sorted(to_parse, key=lambda x: -x[3].stat().st_size)
    for j, item in enumerate(to_parse_sorted):
        batches[j % max_workers].append(item)

    procs = []
    for b in batches:
        if not b:
            continue
        pr = ctx.Process(target=_qasm_worker_counted, args=(b, out_q), daemon=True)
        pr.start()
        procs.append(pr)

    total_expected = len(to_parse)
    received = 0
    deadline = time.perf_counter() + 600.0
    while received < total_expected and time.perf_counter() < deadline:
        try:
            msg = out_q.get(timeout=0.5)
            results[msg["rec"]["corpus_id"]] = msg["rec"]
            received += 1
        except queue_mod.Empty:
            if all(not pr.is_alive() for pr in procs):
                # Drain remaining queue items before break
                try:
                    while True:
                        msg = out_q.get_nowait()
                        results[msg["rec"]["corpus_id"]] = msg["rec"]
                        received += 1
                except queue_mod.Empty:
                    break
    for pr in procs:
        if pr.is_alive():
            pr.kill()
            pr.join(timeout=3)

    # Any parse batch items not returned (e.g. worker crashed on one file) are retried one-by-one in main
    missing = [x for x in to_parse if x[0] not in results]
    for (cid, fam, src, p) in missing:
        try:
            qc = load_qasm_file(p)
            results[cid] = _qasm_entry_from_circuit(
                cid, fam, src, _rel(p), qc, p.stat().st_size, CACHE_ROOT / src / f"{cid}_core.qpy"
            )
        except Exception as e:
            results[cid] = _oversize_unloaded_row(cid, fam, src, p, f"{type(e).__name__}: {str(e)[:160]}")

    all_rows: list[dict[str, Any]] = []
    for (cid, fam, src, p, try_load) in entries:
        if not try_load:
            all_rows.append(_oversize_unloaded_row(cid, fam, src, p, f"oversize_file_bytes={p.stat().st_size}>{QASMBENCH_LOAD_MAX_BYTES}"))
        else:
            all_rows.append(results[cid])
    loadable = [r for r in all_rows if r["loadable"]]
    return all_rows, loadable


def _oversize_unloaded_row(cid: str, fam: str, src: str, p: Path, reason: str) -> dict[str, Any]:
    nq, ncl, nst, sz = _fast_qasm_header_and_gate_estimate(p)
    # Fast raw sha256 in chunks (no 90MB RAM spike)
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return {
        "corpus_id": cid,
        "family": fam,
        "source": src,
        "num_qubits": max(nq, 0),
        "num_gates": max(nst, 0),
        "num_two_qubit": -1,  # unknown without full parse (explicit sentinel, documented)
        "num_clbits": ncl,
        "has_control_flow": False,
        "pure_unitary": False,
        "loadable": False,
        "load_error": reason,
        "category": "indexed_unloaded",
        "qasm_path": _rel(p),
        "qpy_path": "",
        "unitary_core_path": "",
        "params_json": json.dumps(
            {"file_size_bytes": sz, "num_gates_stream_estimate": nst, "num_two_qubit_unknown_sentinel": -1},
            sort_keys=True,
        ),
        "circuit_fingerprint": h.hexdigest(),
        "fingerprint_basis": "raw_qasm_sha256",
    }


def _qasm_worker_counted(batch: list[tuple[str, str, str, Path]], out_q: Any) -> None:
    _load_qasm_isolated_worker(batch, out_q)


# ---------------------------------------------------------------------------
# Unified loader with bounded-memory LRU cache
# ---------------------------------------------------------------------------


class _BoundedCircuitCache:
    def __init__(self, max_items: int = 16, max_total_gates: int = 250_000):
        self.max_items = max_items
        self.max_total_gates = max_total_gates
        self._data: OrderedDict[str, tuple[QuantumCircuit, int]] = OrderedDict()
        self._total_gates = 0

    def get(self, key: str) -> Optional[QuantumCircuit]:
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key][0].copy()
        return None

    def put(self, key: str, qc: QuantumCircuit) -> None:
        g = len(qc.data)
        if g > self.max_total_gates:
            return  # do not cache very large circuits
        if key in self._data:
            self._total_gates -= self._data.pop(key)[1]
        while self._data and (len(self._data) >= self.max_items or self._total_gates + g > self.max_total_gates):
            _, (_, old_g) = self._data.popitem(last=False)
            self._total_gates -= old_g
        self._data[key] = (qc, g)
        self._total_gates += g

    def clear(self) -> None:
        self._data.clear()
        self._total_gates = 0


_CACHE = _BoundedCircuitCache()


def clear_circuit_cache() -> None:
    _CACHE.clear()


def load_circuit(entry: dict[str, Any] | str, core: bool = False) -> QuantumCircuit:
    """Load a circuit from a manifest entry (dict or JSON string).

    * ``core=False`` (default): returns the original circuit (for ``terminal_measured`` MQTBench /
      QASMBench / local circuits this includes their terminal measurements). For MQTBench
      pure-unitary originals and all cached QPYs this is an exact QPY load.
    * ``core=True``: returns the pure ``unitary_core`` (measure/barrier/delay stripped). For all
      ``pure_unitary=True`` entries a precomputed QPY ``unitary_core_path`` is cached on disk;
      otherwise computed by stripping ``measure``/``barrier``/``delay``.
    Caching: bounded LRU (<=16 circuits and <=250k instructions total) returns ``.copy()`` so
    callers mutating the circuit never corrupt cached entries.
    """
    if isinstance(entry, str):
        entry = json.loads(entry)
    key = f"{entry.get('corpus_id')}|core={core}"
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    qc: Optional[QuantumCircuit] = None
    core_rel = str(entry.get("unitary_core_path") or "")
    qpy_rel = str(entry.get("qpy_path") or "")
    qasm_rel = str(entry.get("qasm_path") or "")

    if core and core_rel:
        cp = _abs(core_rel)
        if cp.exists():
            try:
                qc = _load_qpy(cp)
            except Exception:
                qc = None
    if qc is None and qpy_rel:
        qp = _abs(qpy_rel)
        if qp.exists():
            try:
                qc = _load_qpy(qp)
            except Exception:
                qc = None
    if qc is None and qasm_rel:
        ap = _abs(qasm_rel)
        if not ap.exists():
            raise FileNotFoundError(f"qasm_path not found: {ap}")
        if _as_bool(entry.get("loadable", True)) is False and not core:
            raise ValueError(f"entry {entry.get('corpus_id')} marked loadable=False: {entry.get('load_error')}")
        qc = load_qasm_file(ap)
    if qc is None and entry.get("source") == "mqtbench":
        # Deterministic regeneration fallback from params_json
        pj = json.loads(entry.get("params_json") or "{}")
        fam = entry["family"]
        reg = get_mqt_registry()
        first_name = pj.pop("first_param_name", None)
        pj.pop("measurement_map", None)
        pj.pop("has_reset", None)
        pj.pop("gen_time_s", None)
        first_val = pj.pop("num_qubits", pj.pop("circuit_size", None))
        qc = reg[fam].factory(first_val, **pj)

    if qc is None:
        raise ValueError(f"cannot load entry {entry.get('corpus_id')}: no valid qpy_path or qasm_path")
    if core:
        qc = extract_unitary_core(qc)
    _CACHE.put(key, qc)
    return qc.copy()


def load_unitary_core(entry: dict[str, Any] | str) -> QuantumCircuit:
    """Convenience wrapper: ``load_circuit(entry, core=True)`` for pure-unitary kernels."""
    return load_circuit(entry, core=True)


# ---------------------------------------------------------------------------
# Manifest writing / reading and full corpus build
# ---------------------------------------------------------------------------


def write_manifest(
    rows: list[dict[str, Any]],
    out_dir: Path = MANIFEST_DIR,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "manifest.jsonl"
    csv_path = out_dir / "manifest.csv"
    clean_rows = []
    for r in rows:
        cr = {k: r.get(k, "" if k not in ("num_qubits", "num_gates", "num_two_qubit", "num_clbits") else 0) for k in _ENTRY_COLUMNS}
        clean_rows.append(cr)
    clean_rows.sort(key=lambda r: (r["source"], r["corpus_id"]))
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for r in clean_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_ENTRY_COLUMNS)
        writer.writeheader()
        for r in clean_rows:
            writer.writerow(r)
    return jsonl_path, csv_path


def load_manifest(path: Optional[str | Path] = None) -> list[dict[str, Any]]:
    p = Path(path) if path else (MANIFEST_DIR / "manifest.jsonl")
    rows = []
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _verify_entry_worker(row: dict[str, Any]) -> tuple[str, bool, str, float]:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[k] = "1"
    t0 = time.perf_counter()
    try:
        qc = load_circuit(row, core=False)
        assert qc.num_qubits == int(row["num_qubits"]), f"num_qubits mismatch {qc.num_qubits} != {row['num_qubits']}"
        if _as_bool(row["pure_unitary"]):
            qc_core = load_circuit(row, core=True)
            assert qc_core is not None and qc_core.num_qubits == qc.num_qubits
            for inst in qc_core.data:
                assert inst.operation.name not in ("measure", "barrier", "delay"), f"non-unitary op {inst.operation.name} in core"
        return (row["corpus_id"], True, "", round(time.perf_counter() - t0, 4))
    except Exception as e:
        return (row["corpus_id"], False, f"{type(e).__name__}: {str(e)[:200]}", round(time.perf_counter() - t0, 4))


def build_corpus(
    max_workers: int = 2,
    out_dir: Path = MANIFEST_DIR,
    verify_load_all: bool = True,
    verify_sample_size: Optional[int] = None,
) -> dict[str, Any]:
    """Build full corpus manifest and verify loading; write ``manifest.jsonl``, ``manifest.csv``, ``summary.json``.

    All QASMBench 252 files are included in the manifest (oversize ones with ``loadable=False``).
    Verified loadable entries are verified by actually calling ``load_circuit`` (all by default).
    """
    t0 = time.perf_counter()
    print("[build_corpus] Stage 1: generating MQTBench circuits...", flush=True)
    mqt_rows, mqt_failures = generate_mqt_corpus(max_workers=max_workers)
    print(f"[build_corpus] MQTBench done: {len(mqt_rows)} generated, {len(mqt_failures)} failed attempts ({time.perf_counter()-t0:.1f}s)", flush=True)
    print("[build_corpus] Stage 2: indexing QASMBench and local QASM...", flush=True)
    qasm_all_rows, qasm_loadable = index_qasm_sources(max_workers=max_workers)
    print(f"[build_corpus] QASM indexing done: {len(qasm_loadable)} loadable ({time.perf_counter()-t0:.1f}s)", flush=True)

    rows = mqt_rows + qasm_all_rows
    # Sort deterministically
    rows.sort(key=lambda r: (r["source"], r["corpus_id"]))
    write_manifest(rows, out_dir)

    loadable_rows = [r for r in rows if r["loadable"]]
    # Verify actual loading of loadable entries
    verify_errors: list[dict[str, Any]] = []
    to_verify = loadable_rows
    if verify_sample_size is not None and len(loadable_rows) > verify_sample_size:
        rng = random.Random(12345)
        to_verify = rng.sample(loadable_rows, verify_sample_size)
    verified_ok = 0
    slowest: list[tuple[float, str]] = []
    print(f"[build_corpus] Stage 3: verifying load_circuit on {len(to_verify)} entries with 2 worker processes...", flush=True)
    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=2) as pool:
        for i, (cid, ok, err, dt) in enumerate(pool.imap_unordered(_verify_entry_worker, to_verify, chunksize=8), start=1):
            slowest.append((dt, cid))
            if ok:
                verified_ok += 1
            else:
                verify_errors.append({"corpus_id": cid, "error": err})
                # mark row not loadable
                for r in to_verify:
                    if r["corpus_id"] == cid:
                        r["loadable"] = False
                        r["load_error"] = f"verification_failed: {err}"
                        break
            if i % 250 == 0 or i == len(to_verify):
                print(f"[build_corpus] verified {i}/{len(to_verify)} (ok={verified_ok}, {time.perf_counter()-t0:.1f}s)", flush=True)
    slowest.sort(reverse=True)
    top_slowest = slowest[:10]

    # Rewrite manifest if any verification failures changed loadable flags
    write_manifest(rows, out_dir)

    # Recompute summary statistics over final manifest
    loadable_rows = [r for r in rows if r["loadable"]]
    fps_loadable = [r["circuit_fingerprint"] for r in loadable_rows]
    pure_rows = [r for r in rows if r["pure_unitary"] and r["loadable"]]
    pure_fps = [r["circuit_fingerprint"] for r in pure_rows]
    main_rows = [r for r in rows if r["pure_unitary"] and not r["has_control_flow"] and r["loadable"]]

    def bin_counts(sub: list[dict[str, Any]]) -> dict[str, int]:
        c = Counter(width_bin(int(r["num_qubits"])) for r in sub)
        return {b: c.get(b, 0) for b in WIDTH_BINS}

    qasmbench_total = sum(1 for r in rows if r["source"] == "qasmbench_pnnl")
    qasmbench_loadable = sum(1 for r in loadable_rows if r["source"] == "qasmbench_pnnl")
    qasmbench_unloaded = [r for r in rows if r["source"] == "qasmbench_pnnl" and not r["loadable"]]

    fam_counts = Counter(r["family"] for r in pure_rows)
    fam_counts_all = Counter(r["family"] for r in loadable_rows)

    summary = {
        "generated_at_unix": time.time(),
        "build_elapsed_s": round(time.perf_counter() - t0, 2),
        "total_manifest_entries": len(rows),
        "total_loadable_entries": len(loadable_rows),
        "loadable_unique_fingerprints": len(set(fps_loadable)),
        "loadable_pure_unitary_entries": len(pure_rows),
        "loadable_pure_unitary_unique_fingerprints": len(set(pure_fps)),
        "main_pure_unitary_no_cf_entries": len(main_rows),
        "main_pure_unitary_no_cf_unique_fingerprints": len({r["circuit_fingerprint"] for r in main_rows}),
        "pure_unitary_unique_fingerprints": len(set(pure_fps)),
        "by_source_all": dict(Counter(r["source"] for r in rows)),
        "by_source_loadable": dict(Counter(r["source"] for r in loadable_rows)),
        "by_category_all": dict(Counter(r["category"] for r in rows)),
        "by_category_loadable": dict(Counter(r["category"] for r in loadable_rows)),
        "width_bins_all_loadable": bin_counts(loadable_rows),
        "width_bins_pure_unitary_loadable": bin_counts(pure_rows),
        "width_bins_all_indexed_including_unloaded": bin_counts(rows),
        "min_max_num_qubits_loadable": (
            min(int(r["num_qubits"]) for r in loadable_rows),
            max(int(r["num_qubits"]) for r in loadable_rows),
        ),
        "qasmbench_total_indexed": qasmbench_total,
        "qasmbench_loadable": qasmbench_loadable,
        "qasmbench_unloaded_reasons": [
            {"corpus_id": r["corpus_id"], "num_qubits": r["num_qubits"], "load_error": r["load_error"]}
            for r in qasmbench_unloaded
        ],
        "mqtbench_families_covered_loadable": len({r["family"] for r in loadable_rows if r["source"] == "mqtbench"}),
        "mqtbench_family_counts_pure_unitary_loadable": dict(sorted(fam_counts.items())),
        "mqtbench_family_counts_all_loadable": dict(sorted(fam_counts_all.items())),
        "mqtbench_skipped_or_failed_attempts": len(mqt_failures),
        "mqtbench_skipped_sample": mqt_failures[:20],
        "verification_checked_entries": len(to_verify),
        "verification_success_count": verified_ok,
        "slowest_verified_loads": [{"seconds": dt, "corpus_id": cid} for dt, cid in top_slowest],
        "verification_errors": verify_errors,
        "has_control_flow_loadable_count": sum(1 for r in loadable_rows if _as_bool(r["has_control_flow"])),
        "notes": {
            "num_two_qubit_sentinel": "-1 for loadable=False oversize QASMBench rows (full parse skipped by 3MB budget).",
            "num_gates_basis": "For pure_unitary rows, num_gates/num_two_qubit are counted on unitary_core (measure/barrier/delay removed); for others on original circuit excluding barrier/delay.",
            "pure_unitary_semantics": "no reset, no control flow, and all measurements terminal (unitary core is unitary on all n qubits).",
            "fingerprint_basis": "unitary_core_positional for pure_unitary rows (structural, register names ignored), original_positional otherwise, raw_qasm_sha256 for unloaded files.",
        },
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Build benchmark atlas corpus")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--verify-sample", type=int, default=None)
    args = ap.parse_args()
    s = build_corpus(max_workers=args.workers, verify_sample_size=args.verify_sample)
    print(json.dumps({k: s[k] for k in (
        "total_manifest_entries", "total_loadable_entries", "loadable_unique_fingerprints",
        "loadable_pure_unitary_entries", "loadable_pure_unitary_unique_fingerprints",
        "width_bins_pure_unitary_loadable", "mqtbench_families_covered_loadable",
        "verification_success_count", "build_elapsed_s"
    )}, indent=2))
