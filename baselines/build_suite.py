"""Deterministic builder for qreach_suite_v1 (240 pure-unitary circuits).

Output:
  - baselines/benchmark_suite_v1.json : JSON list of 240 manifest dicts
  - baselines/suite_qasms/*.qasm       : copied/generated QASM for non-MQT entries
  - baselines/pre_overhaul/suite_build_report.json
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, qasm2
from qiskit.quantum_info import Operator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from baselines.load_suite import (  # noqa: E402
    BENCH_PRIMITIVE_BASIS,
    bind_parameters,
    extract_pure_core,
    load_suite_circuit,
)

SUITE_VERSION = "qreach_suite_v1"
SX_INLINE_BLOCK = "gate sx a { h a; s a; h a; }"


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


from functools import lru_cache


@lru_cache(maxsize=512)
def _gate_perm(n: int, qs: tuple[int, ...]) -> np.ndarray:
    """1D permutation of row indices: row 'loc*R + r' in permuted matrix comes from basis state loc,qubits fixed."""
    dim = 1 << n
    k = len(qs)
    perm = np.empty(dim, dtype=np.int64)
    base_states = []
    for b in range(dim):
        if any((b >> q) & 1 for q in qs):
            continue
        base_states.append(b)
    # base_states excludes gate qubit bits ==0? careful: 'b' loop above skipped bits set -> b has all gate bits 0 (since b iterates all ints without those bits)
    pos = 0
    for loc in range(1 << k):
        for b in base_states:
            full = b
            for j, q in enumerate(qs):
                if (loc >> j) & 1:
                    full |= (1 << q)
            perm[pos] = full
            pos += 1
    return perm


def fast_unitary(qc: QuantumCircuit) -> np.ndarray:
    n = qc.num_qubits
    dim = 1 << n
    u = np.eye(dim, dtype=complex)
    qmap = {q: i for i, q in enumerate(qc.qubits)}
    for inst in qc.data:
        qs = tuple(qmap[q] for q in inst.qubits)
        ug = np.asarray(inst.operation.to_matrix(), dtype=complex)
        perm = _gate_perm(n, qs)
        k = len(qs)
        # permuted matrix shape (2^k, R*dim): row index = loc*R + r -> original row = perm[loc*R + r]
        sub = u[perm].reshape(1 << k, -1)
        out = (ug @ sub).reshape(dim, dim)
        u[perm] = out
    return u


def fingerprint(qc: QuantumCircuit) -> str:
    """Canonical fingerprint after basis lowering and 1q gate merging (opt_level=1, no coupling map).

    Uses Qiskit transpile to {cx,h,x,rz} at optimization_level=1 (merges consecutive
    single-qubit gates, cancels adjacent inverse pairs, removes identities/barriers)
    then hashes (name, qubit indices, rounded angle) sequence. Fast and deterministic
    for all widths; avoids O(4^N) dense matrix construction.
    """
    from qiskit import transpile
    qc_can = transpile(qc, basis_gates=["cx", "h", "x", "rz"], optimization_level=1)
    sig = []
    qidx_map = {q: i for i, q in enumerate(qc_can.qubits)}
    for inst in qc_can.data:
        if inst.operation.name in ("measure", "barrier"):
            continue
        pars = []
        for p in inst.operation.params:
            try:
                v = round(float(p), 7)
                if v == 0.0:
                    v = 0.0
                pars.append(v)
            except (TypeError, ValueError):
                pars.append(str(p))
        sig.append((inst.operation.name, tuple(qidx_map[q] for q in inst.qubits), tuple(pars)))
    return "canon:" + sha(repr(sig))


def circuit_metrics(qc: QuantumCircuit) -> dict:
    ops = qc.count_ops()
    return {
        "num_qubits": qc.num_qubits,
        "num_gates_initial": int(sum(ops.values())),
        "cx_count_initial": int(ops.get("cx", 0)),
        "t_count": int(ops.get("t", 0) + ops.get("tdg", 0)),
        "depth_initial": int(qc.depth()),
    }


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def make_entry_common(qc_pure: QuantumCircuit, raw_qc: QuantumCircuit, bench_seed_info: dict) -> dict:
    m = circuit_metrics(qc_pure)
    m["fingerprint"] = fingerprint(qc_pure)
    m["orig_num_clbits"] = int(raw_qc.num_clbits)
    m["orig_num_qubits"] = int(raw_qc.num_qubits)
    m["orig_measure_count"] = int(sum(1 for i in raw_qc.data if i.operation.name == "measure"))
    m["orig_num_ops_raw"] = int(len(raw_qc.data))
    m.update(bench_seed_info)
    m["suite_version"] = SUITE_VERSION
    return m


def build_mqt(used_fp: set[str], report: dict) -> list[tuple[dict, None]]:
    vendor = str(ROOT / "runs" / "vendor")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    import mqt.bench.benchmarks as mb  # type: ignore

    target_quota = {4: 7, 6: 6, 8: 7, 10: 7, 12: 7, 16: 7, 20: 6, 24: 6, 32: 7}
    widths = sorted(target_quota)
    # (family, kwargs) variants
    variants_by_family: dict[str, list[dict]] = {
        "qaoa": [{"repetitions": r, "seed": s} for r in (2, 1, 3) for s in (10, 21, 42)],
        "qft": [{}],
        "qpeexact": [{"seed": s} for s in (10, 11, 12)],
        "qpeinexact": [{"seed": s} for s in (10, 11, 12)],
        "bv": [{"dynamic": False, "hidden_string": None}, {"dynamic": False, "hidden_string": "10"}],
        "graphstate": [{"degree": d, "seed": s} for d in (2, 3) for s in (10, 20)],
        "vqe_su2": [{"entanglement": e, "reps": r} for e in ("reverse_linear", "full", "linear") for r in (2, 3)],
        "vqe_real_amp": [{"entanglement": e, "reps": r} for e in ("reverse_linear", "full") for r in (2, 3)],
        "vqe_two_local": [{"entanglement": "full", "reps": 2}, {"entanglement": "linear", "reps": 3}],
        "randomcircuit": [{"seed": s} for s in (10, 11, 12, 13)],
        "qwalk": [{"depth": d, "for_loop": False} for d in (2, 3, 4)],
        "wstate": [{}],
        "multiplier": [{}],
        "draper_qft_adder": [{"kind": k} for k in ("fixed", "half")],
        "rg_qft_multiplier": [{}],
        "cdkm_ripple_carry_adder": [{"kind": "full"}],
    }
    # filter kwargs that fail signature (e.g. draper kind quarter) dynamically during trial
    selected: list[dict] = []
    fam_used = Counter()
    fails = []

    # Round-robin across families for each width to maximize diversity
    width_families = {w: list(variants_by_family.keys()) for w in widths}
    # deterministic rotation of family order per width
    for i, w in enumerate(widths):
        k = (i * 5) % len(width_families[w])
        width_families[w] = width_families[w][k:] + width_families[w][:k]

    trial_memo: dict = {}

    for w in widths:
        quota = target_quota[w]
        # non-repeating pool of (family, variant_idx) pairs for this width
        pairs = [(fam, vi) for fam, vlist in variants_by_family.items() for vi in range(len(vlist))]
        rng_w = np.random.default_rng(12300 + w)
        perm = rng_w.permutation(len(pairs))
        pairs = [pairs[i] for i in perm]
        got = 0
        for fam, vi in pairs:
            if got >= quota:
                break
            kwargs = dict(variants_by_family[fam][vi])
            if fam in ("multiplier", "rg_qft_multiplier") and w % 4 != 0:
                continue
            cs_kwargs = {k: v for k, v in kwargs.items() if v is not None}
            entry_base = {
                "source_class": "mqtbench",
                "family": fam,
                "params": {"circuit_size": w, "kwargs": cs_kwargs},
                "param_seed": 20261230,
            }
            memo_key = (fam, w, tuple(sorted(cs_kwargs.items())))
            if memo_key in trial_memo and trial_memo[memo_key] is None:
                continue
            try:
                if memo_key in trial_memo:
                    raw, qc_pure = trial_memo[memo_key]
                else:
                    raw = mb.create_circuit(fam, w, **cs_kwargs)
                    qc_pure = load_suite_circuit(entry_base, ROOT)
                    trial_memo[memo_key] = (raw, qc_pure)
            except Exception as e:
                trial_memo[memo_key] = None
                fails.append((fam, w, kwargs, f"{type(e).__name__}:{str(e)[:80]}"))
                continue
            nq = qc_pure.num_qubits
            ng = len(qc_pure.data)
            if nq != w or ng < 8 or ng > 3000:
                fails.append((fam, w, kwargs, f"gate_or_width_filter:N={nq},g={ng}"))
                continue
            fp = fingerprint(qc_pure)
            if fp in used_fp:
                continue
            used_fp.add(fp)
            # orig measurement info from factory raw
            orig_meas = sum(1 for i in raw.data if i.operation.name == "measure")
            entry = make_entry_common(
                qc_pure, raw,
                {
                    "source_class": "mqtbench",
                    "family": fam,
                    "params": {"circuit_size": w, "kwargs": cs_kwargs},
                    "param_seed": 20261230,
                    "orig_measure_count": orig_meas,
                    "orig_num_clbits": int(raw.num_clbits),
                    "orig_num_qubits": int(raw.num_qubits),
                    "orig_num_ops_raw": int(len(raw.data)),
                    "orig_num_gates_decomp_unbound": None,
                },
            )
            entry.pop("orig_num_gates_decomp_unbound", None)
            selected.append((entry, None))
            got += 1
        print(f"[suite] MQT width {w}: got {got}/{quota}", flush=True)
    # overall family balance check
    report["mqt_trials_failed_or_filtered"] = fails[:50]
    report["mqt_trial_fail_count"] = len(fails)
    return selected


def _qasm_basename(path: str) -> str:
    return os.path.basename(path)


def _family_prefix_from_name(name: str) -> str:
    stem = name[:-5] if name.endswith(".qasm") else name
    for tok in ("_transpiled",):
        if stem.endswith(tok):
            stem = stem[: -len(tok)]
    # strip trailing _n<digits> or digits
    parts = stem.split("_")
    out = []
    for p in parts:
        if p.startswith("n") and p[1:].isdigit():
            break
        if p.isdigit():
            break
        out.append(p)
    return "_".join(out) if out else stem


def _raw_unitary_ops_count(qc: QuantumCircuit) -> tuple[int, bool]:
    cnt = 0
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("measure", "barrier"):
            continue
        if nm == "reset" or type(inst.operation).__name__ in ("IfElseOp", "ForLoopOp", "WhileLoopOp", "SwitchCaseOp"):
            return cnt, False
        cnt += 1
    return cnt, True


def _clean_qasmbench_original(path: Path, max_n=64, max_ops=8000):
    sz = path.stat().st_size
    if sz > 2_500_000:
        return None, "file_gt2_5MB"
    try:
        qc = qasm2.load(str(path))
    except Exception as e:
        return None, f"parse_fail:{type(e).__name__}"
    raw_ucnt, is_pure_shape = _raw_unitary_ops_count(qc)
    if not is_pure_shape:
        return None, "nonunit_shape"
    if not (4 <= qc.num_qubits <= max_n):
        return None, "width_out_of_range"
    if raw_ucnt < 4 or raw_ucnt > max_ops:
        return None, "raw_ops_out_of_range"
    try:
        qc_pure = extract_pure_core(qc, lower_basis=True)
    except ValueError as e:
        return None, f"nonpure:{e}"
    if not (4 <= qc_pure.num_qubits <= max_n):
        return None, "width_out_of_range"
    if len(qc_pure.data) < 4 or len(qc_pure.data) > max_ops:
        return None, "ops_out_of_range"
    return (qc, qc_pure, path.read_text(encoding="utf-8"), "none"), None


def _clean_qasmbench_sx_aug(path: Path, max_n=64, max_ops=8000):
    sz = path.stat().st_size
    if sz > 1_500_000:
        return None, "file_gt1_5MB"
    raw_txt = path.read_text(encoding="utf-8")
    lines = raw_txt.splitlines()
    body = []
    skipped_inc = False
    has_sx_only = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("OPENQASM"):
            continue
        if not skipped_inc and s.startswith("include") and "qelib1.inc" in s:
            skipped_inc = True
            continue
        body.append(ln)
    prefix = f"OPENQASM 2.0;\ninclude \"qelib1.inc\";\n{SX_INLINE_BLOCK}\n"
    full_txt = prefix + "\n".join(body) + "\n"
    try:
        qc = qasm2.loads(full_txt)
    except Exception as e:
        return None, f"aug_parse_fail:{type(e).__name__}"
    raw_ucnt, is_pure_shape = _raw_unitary_ops_count(qc)
    if not is_pure_shape:
        return None, "aug_nonunit_shape"
    if not (4 <= qc.num_qubits <= max_n):
        return None, "aug_width_out_of_range"
    if raw_ucnt < 4 or raw_ucnt > max_ops:
        return None, "aug_raw_ops_out_of_range"
    try:
        qc_pure = extract_pure_core(qc, lower_basis=True)
    except ValueError as e:
        return None, f"aug_nonpure:{e}"
    if not (4 <= qc_pure.num_qubits <= max_n):
        return None, "width_out_of_range"
    if len(qc_pure.data) < 4 or len(qc_pure.data) > max_ops:
        return None, "ops_out_of_range"
    return (qc, qc_pure, full_txt, "inline_sx_gate_hsh_s_h"), None


def build_qasmbench(used_fp: set[str], report: dict, target: int = 60) -> list[tuple[dict, str]]:
    import glob

    reject_reasons = Counter()
    pool = []
    all_files = sorted(glob.glob(str(ROOT / "runs" / "corpus_raw" / "qasmbench" / "**" / "*.qasm"), recursive=True))
    for pstr in all_files:
        p = Path(pstr)
        is_tr = p.name.endswith("_transpiled.qasm")
        if not is_tr:
            res, err = _clean_qasmbench_original(p)
        else:
            # skip huge transpiled monster files early by size inside helper
            res, err = _clean_qasmbench_sx_aug(p)
        if err:
            reject_reasons[err.split(":")[0]] += 1
            continue
        raw, qc_pure, txt_to_write, aug = res
        # check qasm2.load directly on written text later; verify now via loads for non-aug, load after write
        fp = fingerprint(qc_pure)
        if fp in used_fp:
            reject_reasons["duplicate_fingerprint_vs_earlier_qasmbench"] += 1
            continue
        rel_src = p.relative_to(ROOT).as_posix()
        # prioritize originals, then smaller circuits, and spread families
        fam_prefix = _family_prefix_from_name(p.name)
        entry = make_entry_common(
            qc_pure, raw,
            {
                "source_class": "qasmbench",
                "family": fam_prefix,
                "qasm_source_relpath": rel_src,
                "qasm_augmentation": aug,
            },
        )
        pool.append((0 if aug == "none" else 1, fp, rel_src, txt_to_write, entry))

    # Global dedup against previously used MQT fingerprints as well
    report["qasmbench_pool_before_cross_dedup"] = len(pool)
    report["qasmbench_reject_reasons"] = dict(reject_reasons)

    strata = [
        ("4-6", 4, 6, 12),
        ("7-10", 7, 10, 12),
        ("11-16", 11, 16, 10),
        ("17-24", 17, 24, 10),
        ("25-40", 25, 40, 10),
        ("41-64", 41, 64, 6),
    ]
    selected: list[tuple[dict, str]] = []
    used_src = set()
    used_prefix_count = Counter()

    def try_pick(cand_list, quota):
        got = 0
        # round-robin across family prefixes for diversity
        by_pref: dict[str, list] = {}
        for item in cand_list:
            by_pref.setdefault(item[4]["family"], []).append(item)
        prefs = sorted(by_pref.keys())
        idx = 0
        while got < quota and idx < len(cand_list) * 4 + 20:
            pref = prefs[idx % len(prefs)]
            lst = by_pref[pref]
            # pop first available not used
            while lst and (lst[0][2] in used_src or lst[0][1] in used_fp):
                lst.pop(0)
            if lst:
                item = lst.pop(0)
                selected.append((item[4], item[3]))
                used_src.add(item[2])
                used_fp.add(item[1])
                got += 1
            idx += 1
        return got

    for label, lo, hi, quota in strata:
        cand = [it for it in pool if lo <= it[4]["num_qubits"] <= hi and it[2] not in used_src and it[1] not in used_fp]
        # originals first within family lists, then augmented, deterministic order
        cand.sort(key=lambda it: (it[0], len(it[3]), it[2]))
        got = try_pick(cand, quota)
        report.setdefault("qasmbench_strata_got_initial", {})[label] = got

    if len(selected) < target:
        # fill deficit from remaining pool sorted by originals then width spread
        rem = [it for it in pool if it[2] not in used_src and it[1] not in used_fp]
        rem.sort(key=lambda it: (it[0], abs(it[4]["num_qubits"] - 16), it[2]))
        try_pick(rem, target - len(selected))

    # finalize filenames & qasm_file
    final = []
    n_aug = 0
    for entry, txt in selected:
        src_name = Path(entry["qasm_source_relpath"]).name
        dest_name = f"qasmbench_{entry['qasm_source_relpath'].split('/')[3]}__{src_name}"
        dest_rel = f"baselines/suite_qasms/{dest_name}"
        write_text_lf(ROOT / dest_rel, txt if txt.endswith("\n") else txt + "\n")
        # critical: verify plain qasm2.load on the saved file
        qasm2.load(str(ROOT / dest_rel))
        entry["qasm_file"] = dest_rel
        if entry["qasm_augmentation"] != "none":
            n_aug += 1
        final.append((entry, None))
    report["qasmbench_selected"] = len(final)
    report["qasmbench_selected_with_inline_sx_header"] = n_aug
    report["qasmbench_width_counts"] = dict(sorted(Counter(e["num_qubits"] for e, _ in final).items()))
    return final


def build_local(used_fp: set[str], report: dict, target: int = 60) -> list[tuple[dict, None]]:
    import glob

    pool = []
    rejects = Counter()
    files = sorted(glob.glob(str(ROOT / "data" / "benchmarks" / "*" / "instances" / "*.qasm")))
    for pstr in files:
        p = Path(pstr)
        try:
            raw = qasm2.load(str(p))
            raw_ucnt, pure_shape = _raw_unitary_ops_count(raw)
            if not pure_shape or raw_ucnt > 3500 or raw.num_qubits < 4 or raw.num_qubits > 10:
                rejects["raw_prefilter"] += 1
                continue
            qc_pure = extract_pure_core(raw, lower_basis=True)
        except Exception as e:
            rejects[f"{type(e).__name__}"] += 1
            continue
        n = qc_pure.num_qubits
        if n < 4 or n > 10 or len(qc_pure.data) < 4:
            rejects["width_or_ops_filter"] += 1
            continue
        fp = fingerprint(qc_pure)
        if fp in used_fp:
            rejects["duplicate_vs_prior_selected"] += 1
            continue
        if len(qc_pure.data) > 3000:
            rejects["ops_gt3000_large_local"] += 1
            continue
        panel = p.relative_to(ROOT / "data" / "benchmarks").parts[0]
        src_rel = p.relative_to(ROOT).as_posix()
        dest_name = f"{panel}__{p.name}"
        dest_rel = f"baselines/suite_qasms/local/{dest_name}"
        write_text_lf(ROOT / dest_rel, p.read_text(encoding="utf-8"))
        qasm2.load(str(ROOT / dest_rel))  # verify plain load
        entry = make_entry_common(
            qc_pure, raw,
            {
                "source_class": "repo_local",
                "family": _family_prefix_from_name(p.name),
                "qasm_source_relpath": src_rel,
                "qasm_augmentation": "none",
                "qasm_file": dest_rel,
            },
        )
        pool.append((fp, dest_rel, entry))

    # dedup within pool itself (entries created before used_fp update above)
    dedup_pool = []
    local_fps = set()
    for item in pool:
        if item[0] in local_fps:
            continue
        local_fps.add(item[0])
        dedup_pool.append(item)

    quotas = {4: 12, 5: 8, 6: 12, 7: 8, 8: 12, 9: 5, 10: 3}
    chosen = []
    chosen_fps = set()
    # round-robin by family within width bucket
    for w, q in quotas.items():
        cand = [it for it in dedup_pool if it[2]["num_qubits"] == w and it[0] not in used_fp and it[0] not in chosen_fps]
        by_fam: dict[str, list] = {}
        for it in cand:
            by_fam.setdefault(it[2]["family"], []).append(it)
        fams = sorted(by_fam.keys())
        got = 0
        idx = 0
        while got < q and fams and idx < len(cand) * 3 + 30:
            lst = by_fam[fams[idx % len(fams)]]
            while lst and (lst[0][0] in used_fp or lst[0][0] in chosen_fps):
                lst.pop(0)
            if lst:
                it = lst.pop(0)
                chosen.append(it)
                chosen_fps.add(it[0])
                got += 1
            idx += 1
    if len(chosen) < target:
        rem = [it for it in dedup_pool if it[0] not in chosen_fps]
        # spread over widths round-robin
        by_w: dict[int, list] = {}
        for it in sorted(rem, key=lambda x: x[0]):
            by_w.setdefault(it[2]["num_qubits"], []).append(it)
        ws = sorted(by_w)
        i = 0
        while len(chosen) < target and i < len(rem) * 3 + 30 and any(by_w.values()):
            lst = by_w[ws[i % len(ws)]]
            if lst:
                chosen.append(lst.pop(0))
            i += 1
    for fp in chosen_fps:
        used_fp.add(fp)
    report["local_pool_unique_candidates"] = len(dedup_pool)
    report["local_selected"] = len(chosen)
    report["local_width_counts"] = dict(sorted(Counter(it[2]["num_qubits"] for it in chosen).items()))
    return [(it[2], None) for it in chosen]


def _append_trotter_term(qc: QuantumCircuit, z_qubits: tuple[int, ...], theta: float) -> None:
    target = z_qubits[-1]
    for q in z_qubits[:-1]:
        qc.cx(q, target)
    qc.rz(theta, target)
    for q in reversed(z_qubits[:-1]):
        qc.cx(q, target)


def build_synthetic(used_fp: set[str], report: dict, target: int = 60) -> list[dict]:
    rng = np.random.default_rng(20261230)
    entries = []
    n_aug = 0

    def add_synth(qc: QuantumCircuit, fam: str, extra: dict):
        nonlocal n_aug
        # dump QASM (all gates in QELIB1 subset) and save
        qasm_txt = qasm2.dumps(qc)
        dest_name = f"synth_{fam}_{len(entries):03d}.qasm"
        dest_rel = f"baselines/suite_qasms/{dest_name}"
        write_text_lf(ROOT / dest_rel, qasm_txt)
        raw = qasm2.load(str(ROOT / dest_rel))  # verify plain load works
        qc_pure = extract_pure_core(raw, lower_basis=True)
        fp = fingerprint(qc_pure)
        if fp in used_fp:
            return False
        used_fp.add(fp)
        entry = make_entry_common(
            qc_pure, raw,
            {
                "source_class": "synthetic",
                "family": fam,
                "qasm_file": dest_rel,
                "qasm_source_relpath": None,
                "qasm_augmentation": "none",
                **extra,
            },
        )
        entries.append(entry)
        return True

    # 1) 15 Random Clifford+T
    made = 0
    trial = 0
    ns = [4, 5, 6, 7, 8, 10, 12, 16]
    while made < 15 and trial < 500:
        n = ns[trial % len(ns)]
        r = np.random.default_rng(1000 + trial)
        n_gates = int(r.integers(80, 260))
        qc = QuantumCircuit(n)
        for g in range(n_gates):
            u = r.random()
            if u < 0.28:
                qc.h(int(r.integers(n)))
            elif u < 0.44:
                qc.s(int(r.integers(n)))
            elif u < 0.62:
                # T with non-trivial density
                qc.t(int(r.integers(n)))
            else:
                a, b = r.choice(n, size=2, replace=False)
                qc.cx(int(a), int(b))
        if add_synth(qc, "random_clifford_t", {"synth_params": {"n": n, "target_gates": n_gates, "seed": 1000 + trial}}):
            made += 1
        trial += 1

    # 2) 15 CNOT-dihedral ({cx,x,z,s,rz})
    made = 0
    trial = 0
    while made < 15 and trial < 500:
        n = ns[(trial * 3) % len(ns)]
        r = np.random.default_rng(2000 + trial)
        n_gates = int(r.integers(80, 240))
        angles = [k * math.pi / 4.0 for k in range(1, 8)] + [math.pi / 8.0, 3 * math.pi / 8.0]
        qc = QuantumCircuit(n)
        for g in range(n_gates):
            u = r.random()
            if u < 0.52:
                a, b = r.choice(n, size=2, replace=False)
                qc.cx(int(a), int(b))
            elif u < 0.68:
                qc.x(int(r.integers(n)))
            elif u < 0.80:
                qc.z(int(r.integers(n)))
            elif u < 0.90:
                qc.s(int(r.integers(n)))
            else:
                qc.rz(float(angles[int(r.integers(len(angles)))]), int(r.integers(n)))
        if add_synth(qc, "cnot_dihedral", {"synth_params": {"n": n, "seed": 2000 + trial}}):
            made += 1
        trial += 1

    # 3) 15 Pauli ZZ/ZZZ Trotter blocks
    made = 0
    trial = 0
    thetas = [0.3, -0.7, math.pi / 4.0, 0.2, 1.1, math.pi / 2.0, -0.4, 0.85]
    while made < 15 and trial < 500:
        n = [4, 6, 8, 10, 12, 16][trial % 6]
        r = np.random.default_rng(3000 + trial)
        steps = int(r.integers(2, 5))
        n_terms = int(r.integers(4, 10))
        terms = []
        for _ in range(n_terms):
            w = 2 if r.random() < 0.65 else 3
            qs = tuple(int(x) for x in sorted(r.choice(n, size=w, replace=False).tolist()))
            th = float(thetas[int(r.integers(len(thetas)))] * (1.0 if r.random() < 0.8 else 0.73))
            terms.append((qs, round(th, 8)))
        qc = QuantumCircuit(n)
        for _s in range(steps):
            for qs, th in terms:
                _append_trotter_term(qc, qs, th)
        if add_synth(qc, "pauli_zz_zzz_trotter", {"synth_params": {"n": n, "steps": steps, "terms": terms, "seed": 3000 + trial}}):
            made += 1
        trial += 1

    # 4) 15 CNOT entanglement blocks with varying overlap density
    densities = [0.0, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.0]
    made = 0
    trial = 0
    while made < 15 and trial < 500:
        dens = densities[trial % len(densities)]
        n = [4, 6, 8, 10, 12, 16][trial % 6]
        r = np.random.default_rng(4000 + trial)
        n_gates = int(r.integers(80, 200))
        qc = QuantumCircuit(n)
        prev_pair = None
        for g in range(n_gates):
            if prev_pair is not None and r.random() < dens:
                # reuse one qubit of previous pair, pick other among neighbors/all
                reuse = int(prev_pair[int(r.integers(2))])
                choices = [q for q in range(n) if q != reuse]
                other = int(r.choice(choices))
                pair = (reuse, other) if r.random() < 0.5 else (other, reuse)
            else:
                a, b = r.choice(n, size=2, replace=False)
                pair = (int(a), int(b))
            qc.cx(pair[0], pair[1])
            prev_pair = pair
        if add_synth(qc, "cnot_overlap_block", {"synth_params": {"n": n, "overlap_density": dens, "seed": 4000 + trial}}):
            made += 1
        trial += 1

    report["synthetic_selected"] = len(entries)
    report["synthetic_families"] = dict(Counter(e["family"] for e in entries))
    return entries


def build_all() -> list[dict]:
    used_fp: set[str] = set()
    report: dict = {}

    print("[suite] building MQT...", flush=True)
    mqt_items = build_mqt(used_fp, report)
    print(f"[suite] MQT done: {len(mqt_items)}", flush=True)
    assert len(mqt_items) == 60, f"MQT selected {len(mqt_items)} != 60"

    qasm_items = build_qasmbench(used_fp, report)
    print(f"[suite] QASMBench done: {len(qasm_items)}", flush=True)
    assert len(qasm_items) == 60, f"QASMBench selected {len(qasm_items)} != 60"

    local_items = build_local(used_fp, report)
    print(f"[suite] local done: {len(local_items)}", flush=True)
    assert len(local_items) == 60, f"Local selected {len(local_items)} != 60"

    synth_entries = build_synthetic(used_fp, report)
    print(f"[suite] synth done: {len(synth_entries)}", flush=True)
    assert len(synth_entries) == 60, f"Synthetic selected {len(synth_entries)} != 60"

    all_entries = (
        [e for e, _ in mqt_items]
        + [e for e, _ in qasm_items]
        + [e for e, _ in local_items]
        + synth_entries
    )
    for i, e in enumerate(all_entries):
        e["bench_id"] = f"B{i:03d}"
    fps = [e["fingerprint"] for e in all_entries]
    assert len(set(fps)) == 240, f"Global fingerprint duplicates: {240 - len(set(fps))}"

    # Full load verification via load_suite_circuit
    checks_ok = 0
    bad_loads = []
    for e in all_entries:
        try:
            qc = load_suite_circuit(e, ROOT)
            if qc.num_qubits != e["num_qubits"]:
                bad_loads.append((e["bench_id"], "num_qubits_mismatch", qc.num_qubits, e["num_qubits"]))
                continue
            if qc.num_clbits != 0 or qc.parameters:
                bad_loads.append((e["bench_id"], "clbits_or_params", qc.num_clbits, len(qc.parameters)))
                continue
            if len(qc.data) != e["num_gates_initial"]:
                bad_loads.append((e["bench_id"], "gate_count_mismatch", len(qc.data), e["num_gates_initial"]))
                continue
            if fingerprint(qc) != e["fingerprint"]:
                bad_loads.append((e["bench_id"], "fingerprint_mismatch_after_reload", "", ""))
                continue
            checks_ok += 1
        except Exception as ex:
            bad_loads.append((e["bench_id"], f"exception:{type(ex).__name__}:{str(ex)[:120]}", "", ""))
    report["load_verification_ok"] = checks_ok
    report["load_verification_failures"] = bad_loads
    report["width_distribution"] = dict(sorted(Counter(e["num_qubits"] for e in all_entries).items()))
    report["source_class_counts"] = dict(Counter(e["source_class"] for e in all_entries))
    report["n_ge_8_count"] = sum(1 for e in all_entries if e["num_qubits"] >= 8)

    # Remove unreferenced pool-only QASM copies so suite_qasms contains exactly the selected files.
    referenced = {str((ROOT / e["qasm_file"]).resolve()) for e in all_entries if e.get("qasm_file")}
    sq_dir = ROOT / "baselines" / "suite_qasms"
    for sub in (sq_dir, sq_dir / "local"):
        if sub.is_dir():
            for f in sub.glob("*.qasm"):
                if str(f.resolve()) not in referenced:
                    f.unlink()

    out_json = ROOT / "baselines" / "benchmark_suite_v1.json"
    write_text_lf(out_json, json.dumps(all_entries, indent=2, ensure_ascii=False) + "\n")
    write_text_lf(
        ROOT / "baselines" / "pre_overhaul" / "suite_build_report.json",
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
    )
    print(f"Suite built: {len(all_entries)} entries, load_ok={checks_ok}, widths={report['width_distribution']}")
    if bad_loads:
        print("BAD LOADS:", bad_loads[:10])
        raise RuntimeError(f"{len(bad_loads)} entries failed reload verification")
    return all_entries


if __name__ == "__main__":
    build_all()
