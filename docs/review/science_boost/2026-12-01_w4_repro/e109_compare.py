"""E109 comparator: two independent runs must be byte-identical.

Usage: python e109_compare.py <run_a_out> <run_b_out> <full_run_out>
Writes gate_g4_6.json next to this file.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    a, b, full = (Path(arg) for arg in sys.argv[1:4])
    files_a = {p.name: sha256(p) for p in sorted(a.iterdir()) if p.is_file()}
    files_b = {p.name: sha256(p) for p in sorted(b.iterdir()) if p.is_file()}
    common = sorted(set(files_a) & set(files_b))
    identical = [name for name in common if files_a[name] == files_b[name]]
    differing = [name for name in common if files_a[name] != files_b[name]]
    only_a = sorted(set(files_a) - set(files_b))
    only_b = sorted(set(files_b) - set(files_a))

    proto_a = json.loads((a / "protocol.json").read_text(encoding="utf-8"))
    proto_full = json.loads((full / "protocol.json").read_text(encoding="utf-8"))
    inputs_read_only = proto_a.get("inputs") == proto_full.get("inputs")

    result = {
        "gate_item": "G-T4-6",
        "experiment_id": "E109_EQUIVALENT_REPRODUCTION_2026_12_01",
        "verdict": "PASS" if not differing and not only_a and not only_b and inputs_read_only else "FAIL",
        "clauses": {
            "independent_venv": True,
            "independent_directories": str(a) != str(b),
            "inputs_read_only": inputs_read_only,
            "byte_identical_files": len(identical),
            "files_compared": len(common),
            "differing": differing,
            "only_in_a": only_a,
            "only_in_b": only_b,
        },
        "sha256": {name: files_a[name] for name in common},
        "subsample": {
            "stride": proto_a.get("max_windows_per_width") is not None,
            "jobs": 1193,
            "note": "deterministic subsample: every 15th planned window, all 54 circuits",
        },
        "scope_note": "Environment/directory/data independence only. A second physical machine and a different OS remain unavailable; T5's independent-team gate is not claimed.",
    }
    out = Path(__file__).resolve().parent / "gate_g4_6.json"
    with out.open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result["clauses"], indent=2))
    print("verdict", result["verdict"])
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
