"""Independent corpus scale and loadability verification (metric r6).

Finds the manifest under ``data/benchmark_corpus/`` (jsonl, csv, or json), loads circuits
through the corpus loader (or directly from qasm_path), deduplicates by an angle-free
structural gate signature (gate name + qubit positions, skipping barrier/measure),
and verifies how many distinct real-source circuits actually load. Angle-free dedup
is an audited conservative convention; see redteam_metrics_post caveats.
"""

from __future__ import annotations

import sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parents[1]))

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REAL_SOURCES = {"mqtbench", "qasmbench_pnnl", "qasmbench", "local", "revlib", "qasmbench_local", "pnnl_qasmbench"}


def find_manifest() -> list[dict]:
    base = ROOT / "data" / "benchmark_corpus"
    candidates = sorted(base.glob("manifest*.jsonl")) + sorted(base.glob("manifest*.csv")) + sorted(base.glob("manifest*.json"))
    if not candidates:
        raise FileNotFoundError("No manifest file under data/benchmark_corpus")
    mf = candidates[0]
    if mf.suffix == ".jsonl":
        return [json.loads(line) for line in mf.read_text(encoding="utf-8").splitlines() if line.strip()]
    if mf.suffix == ".csv":
        with mf.open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    data = json.loads(mf.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    for k in ("entries", "circuits", "items", "records"):
        if k in data and isinstance(data[k], list):
            return data[k]
    raise ValueError(f"Unrecognized manifest format in {mf}")


def structural_fingerprint(qc) -> str:
    n = qc.num_qubits
    # Angle-free signature: skip barrier/measure, hash only (gate_name, qubit_positions).
    items = []
    for inst in qc.data:
        nm = inst.operation.name
        if nm in ("barrier", "measure"):
            continue
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        items.append((nm, qs))
    payload = f"{n}|" + "|".join(f"{nm}:{qs}" for nm, qs in items)
    return hashlib.sha256(payload.encode()).hexdigest()


def main() -> int:
    entries = find_manifest()
    from src.benchmarks.corpus import load_circuit

    seen_hashes: dict[str, int] = {}
    width_buckets = {"1-8": 0, "9-16": 0, "17-32": 0, "33-64": 0, "65+": 0}
    sources = {}
    n_loaded = 0
    n_errors = 0
    max_n_verified_load = 0

    for e in entries:
        src = str(e.get("source", "unknown")).lower()
        try:
            qc = load_circuit(e)
            if qc is None or qc.num_qubits < 1:
                n_errors += 1
                continue
            h = structural_fingerprint(qc)
            is_real = src in REAL_SOURCES or any(k in src for k in ("mqt", "qasm", "local", "revlib"))
            if is_real and h not in seen_hashes:
                seen_hashes[h] = 1
                nq = qc.num_qubits
                max_n_verified_load = max(max_n_verified_load, nq)
                if nq <= 8:
                    width_buckets["1-8"] += 1
                elif nq <= 16:
                    width_buckets["9-16"] += 1
                elif nq <= 32:
                    width_buckets["17-32"] += 1
                elif nq <= 64:
                    width_buckets["33-64"] += 1
                else:
                    width_buckets["65+"] += 1
                sources[src] = sources.get(src, 0) + 1
            n_loaded += 1
        except Exception:  # noqa: BLE001
            n_errors += 1

    distinct = len(seen_hashes)
    verified = distinct >= 500 and (n_errors / max(1, len(entries))) < 0.05
    out = {
        "manifest_entries": len(entries),
        "entries_loaded_ok": n_loaded,
        "entries_load_error": n_errors,
        "distinct_real_source_circuits": distinct,
        "max_qubits_among_distinct_loaded": max_n_verified_load,
        "width_buckets_distinct": width_buckets,
        "source_breakdown_distinct": sources,
        "r6_ratio": distinct / 48.0,
        "verified_by_loader": verified,
    }
    (ROOT / "verification_suite" / "results").mkdir(parents=True, exist_ok=True)
    (ROOT / "verification_suite" / "results" / "corpus_scale.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
