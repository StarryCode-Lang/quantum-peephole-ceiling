"""Benchmark corpus loading and deterministic tuning/holdout splitting.

Sources (all read-only):
  * data/benchmarks/**/instances/*.qasm (188 local instances)
  * runs/corpus_raw/qasmbench/**/*.qasm (excluding *_transpiled.qasm)
  * MQTBench via runs/vendor mqt.bench.benchmarks.create_circuit

Normalization (uniform for every baseline and pipeline):
  * bind symbolic parameters to deterministic uniform(0, 2*pi) values per instance;
  * strip terminal measurements and classical registers -> pure unitary kernel;
  * canonical positional order q[0..n-1];
  * record logical 2q counts (cx+ecr+cz and all 2q) before any optimization.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
from typing import Any

from qiskit import qasm2

from .equiv import all_twoq_count, native_twoq_count
from .logical import NonUnitaryKernelError, canonical_kernel

MQT_FAMILIES = [
    ("qaoa", [4, 6, 8, 10, 12, 14, 16, 18, 20]),
    ("qft", [4, 6, 8, 10, 12, 14, 16, 18]),
    ("grover", [4, 5, 6, 7, 8, 10, 12, 14]),
    ("qpeexact", [5, 6, 8, 10, 12, 14, 16]),
    ("qpeinexact", [5, 6, 8, 10, 12, 14, 16]),
    ("bv", [5, 6, 8, 10, 12, 14, 16]),
    ("graphstate", [5, 6, 8, 10, 12, 14, 16]),
    ("vqe_su2", [4, 6, 8, 10, 12, 14, 16]),
    ("vqe_real_amp", [4, 6, 8, 10, 12, 14, 16, 18]),
    ("vqe_two_local", [4, 6, 8, 10, 12, 14, 16]),
    ("randomcircuit", [4, 6, 8, 10, 12, 14, 16, 18]),
    ("multiplier", [4, 8, 12, 16, 20]),
    ("modular_adder", [5, 6, 8, 10, 12, 14, 16, 18]),
    ("draper_qft_adder", [4, 6, 8, 10, 12, 14, 16, 18]),
    ("wstate", [5, 6, 8, 10, 12, 14, 16, 18]),
    ("cdkm_ripple_carry_adder", [4, 6, 8, 10, 12, 14, 16, 18]),
    ("qftentangled", [4, 6, 8, 10, 12, 14]),
]


def _family_from_local_name(fname: str) -> str:
    base = os.path.basename(fname)
    # e.g. 0001_e39_adder_6_a960e9c7c2f2.qasm -> adder
    parts = base.split("_")
    if len(parts) >= 3 and parts[0].isdigit():
        # find token before trailing size/hash
        core = parts[1:-2]
        if core and core[0] == "e39":
            core = core[1:]
        return "_".join(core) if core else base
    return base.replace(".qasm", "")


def _load_qasm_safe(path: str, max_qreg: int = 20, max_bytes: int = 600_000) -> tuple[Any | None, str | None]:
    import re

    try:
        if os.path.getsize(path) > max_bytes:
            return None, "qasm_file_too_large"
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(6000)
        m = re.search(r"qreg\s+\w+\s*\[\s*(\d+)\s*\]\s*;", head)
        if m and int(m.group(1)) > max_qreg:
            return None, f"qreg_size_{m.group(1)}_gt_{max_qreg}"
    except OSError as oe:
        return None, f"oserror:{oe}"
    try:
        return qasm2.load(path), None
    except Exception as e1:  # noqa: BLE001
        # Retry with inline swap definition if only undefined swap is missing
        try:
            txt = open(path, "r", encoding="utf-8", errors="replace").read()
            if "swap" in txt and "gate swap" not in txt and "swap a,b" not in txt:
                inject = "gate swap a,b { cx a,b; cx b,a; cx a,b; }\n"
                if 'include "qelib1.inc";' in txt:
                    txt = txt.replace('include "qelib1.inc";', 'include "qelib1.inc";\n' + inject, 1)
                else:
                    txt = txt.replace("OPENQASM 2.0;", "OPENQASM 2.0;\n" + inject, 1)
                import tempfile

                with tempfile.NamedTemporaryFile("w", suffix=".qasm", delete=False, encoding="utf-8") as tf:
                    tf.write(txt)
                    tmp = tf.name
                try:
                    return qasm2.load(tmp), None
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
        except Exception:  # noqa: BLE001
            pass
        return None, f"{type(e1).__name__}:{str(e1)[:140]}"


def build_corpus_pool(
    max_n: int = 20,
    max_logical_2q: int = 800,
    min_logical_2q: int = 2,
    include_qasmbench: bool = True,
    max_qasmbench: int = 70,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (instances, load_failures).

    Each instance dict has id, source, family, n, qc (canonical pure unitary),
    logical_2q, logical_cx, all_2q, meta.
    """
    instances: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    def add_instance(qc_raw: Any, source: str, family: str, origin: str, extra_meta: dict[str, Any] | None = None) -> None:
        try:
            det_seed = int(hashlib.sha256(origin.encode("utf-8")).hexdigest()[:12], 16)
            qc_k, km = canonical_kernel(qc_raw, seed=det_seed)
            n = qc_k.num_qubits
            if n < 4 or n > max_n:
                failures.append({"origin": origin, "reason": f"n_out_of_range:{n}"})
                return
            all2q = all_twoq_count(qc_k)
            if all2q < min_logical_2q or all2q > max_logical_2q:
                failures.append({"origin": origin, "reason": f"2q_out_of_range:{all2q}"})
                return
            digest = hashlib.sha256(qc_k.__str__().encode("utf-8") + repr(sorted(km.items())).encode("utf-8")).hexdigest()[:16]
            # Also structural fingerprint from instruction names/positions to dedupe identical structure
            fp_struct = repr([(i.operation.name, tuple(qc_k.find_bit(q).index for q in i.qubits)) for i in qc_k.data])
            sd = hashlib.sha256((fp_struct + repr(km.get("param_bound"))).encode("utf-8")).hexdigest()[:16]
            if sd in seen_hashes:
                return
            seen_hashes.add(sd)
            cx_cnt = int(qc_k.count_ops().get("cx", 0))
            instances.append(
                {
                    "id": f"{source}_{len(instances):04d}_{sd[:8]}",
                    "source": source,
                    "family": family,
                    "origin": origin,
                    "n": n,
                    "qc": qc_k,
                    "logical_2q": native_twoq_count(qc_k),
                    "logical_all2q": all2q,
                    "logical_cx": cx_cnt,
                    "param_bound": km["param_bound"],
                    "measure_stripped": km["measure_stripped"],
                    "meta": extra_meta or {},
                }
            )
        except NonUnitaryKernelError as e:
            failures.append({"origin": origin, "reason": f"non_unitary:{str(e)[:100]}"})
        except Exception as e:  # noqa: BLE001
            failures.append({"origin": origin, "reason": f"normalize_error:{type(e).__name__}:{str(e)[:120]}"})

    # 1. local data/benchmarks
    local_files = sorted(glob.glob("data/benchmarks/**/instances/*.qasm", recursive=True))
    for f in local_files:
        q, err = _load_qasm_safe(f)
        if q is None:
            failures.append({"origin": f, "reason": err or "load_failed"})
            continue
        add_instance(q, "local", _family_from_local_name(f), f)

    # 2. QASMBench non-transpiled files (prefer small/medium, n<=20)
    if include_qasmbench:
        qb_files = sorted(glob.glob("runs/corpus_raw/qasmbench/**/*.qasm", recursive=True))
        qb_files = [f for f in qb_files if not f.endswith("_transpiled.qasm") and "/large/" not in f.replace("\\", "/")]
        # Prefer smaller files first to cover small/medium sizes
        qb_files = sorted(qb_files, key=lambda f: (len(f), f))
        added_before = len(instances)
        tried = 0
        for f in qb_files:
            if len(instances) - added_before >= max_qasmbench or tried >= max_qasmbench * 3:
                break
            tried += 1
            q, err = _load_qasm_safe(f)
            if q is None:
                failures.append({"origin": f, "reason": err or "load_failed"})
                continue
            fam = os.path.basename(os.path.dirname(f))
            add_instance(q, "qasmbench", fam, f)

    # 3. MQTBench
    import sys

    if os.path.isdir("runs/vendor") and os.path.abspath("runs/vendor") not in sys.path:
        sys.path.insert(0, os.path.abspath("runs/vendor"))
    from mqt.bench.benchmarks import create_circuit

    for fam, sizes in MQT_FAMILIES:
        for s in sizes:
            try:
                q = create_circuit(fam, s)
            except Exception as e:  # noqa: BLE001
                failures.append({"origin": f"mqt:{fam}:{s}", "reason": f"factory:{type(e).__name__}:{str(e)[:100]}"})
                continue
            add_instance(q, "mqt", fam, f"mqt:{fam}:{s}", {"mqt_size_arg": s})

    return instances, failures


def split_pool_tuning_holdout(
    pool: list[dict[str, Any]],
    n_tuning: int = 40,
    n_holdout: int = 160,
    seed: int = 20261230,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Stratified deterministic split into disjoint tuning and holdout sets.

    Tuning: 40 circuits dominated by n in [4, 12] plus ~8 circuits with n in [13, 20].
    Holdout: >= n_holdout circuits drawn disjointly from tuning, stratified by source/family.
    """
    import random

    rng = random.Random(seed)
    small = [x for x in pool if 4 <= x["n"] <= 12]
    large = [x for x in pool if 13 <= x["n"] <= 20]

    def stratified_sample(items: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
        by_src: dict[str, list[dict[str, Any]]] = {}
        for it in items:
            by_src.setdefault(it["source"] + ":" + (it["family"][:6]), []).append(it)
        for v in by_src.values():
            rng.shuffle(v)
        keys = sorted(by_src.keys())
        out = []
        # Round-robin across family buckets for diversity
        while len(out) < k and keys:
            nxt = []
            for key in keys:
                if by_src[key]:
                    out.append(by_src[key].pop())
                    if len(out) >= k:
                        break
                if by_src[key]:
                    nxt.append(key)
            keys = nxt
        return out

    tun_small = stratified_sample(small, min(n_tuning - 8, len(small)))
    used_ids = {x["id"] for x in tun_small}
    tun_large = stratified_sample([x for x in large if x["id"] not in used_ids], min(8, max(0, n_tuning - len(tun_small))))
    tuning = tun_small + tun_large
    used_ids = {x["id"] for x in tuning}

    remaining = [x for x in pool if x["id"] not in used_ids]
    holdout = stratified_sample(remaining, min(n_holdout, len(remaining)))
    assert not ({x["id"] for x in tuning} & {x["id"] for x in holdout}), "overlap in tuning and holdout"
    return tuning, holdout


def save_selected_corpus(path: str, tuning: list[dict[str, Any]], holdout: list[dict[str, Any]], failures: list[dict[str, Any]] | None = None) -> None:
    import base64
    import pickle

    def rec_full(it: dict[str, Any]) -> dict[str, Any]:
        m = manifest_records([it])[0]
        m["qpy_b64"] = base64.b64encode(pickle.dumps(it["qc"])).decode("ascii")
        return m

    data = {
        "tuning": [rec_full(it) for it in tuning],
        "holdout": [rec_full(it) for it in holdout],
        "load_failures": (failures or [])[:300],
        "normalization": "parameters bound uniform(0,2pi) deterministic sha256(origin); terminal measure stripped; canonical q[0..n-1]",
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def load_selected_corpus(path: str, which: str = "holdout") -> list[dict[str, Any]]:
    import base64
    import pickle
    from qiskit import qasm2 as _q2

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for rec in data[which]:
        if "qpy_b64" in rec:
            qc = pickle.loads(base64.b64decode(rec["qpy_b64"]))
        else:
            qc = _q2.loads(rec["qasm"])
        out.append(dict(rec, qc=qc))
    return out


def manifest_records(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": it["id"], "source": it["source"], "family": it["family"], "origin": it["origin"],
            "n": it["n"], "logical_2q": it["logical_2q"], "logical_cx": it["logical_cx"],
            "param_bound": it["param_bound"], "measure_stripped": it["measure_stripped"],
        }
        for it in items
    ]
