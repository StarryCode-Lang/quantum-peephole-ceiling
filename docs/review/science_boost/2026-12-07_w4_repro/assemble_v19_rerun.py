"""Compare the second v19 run against the frozen data/v19 three-piece."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path("C:/Users/Saturn/Desktop/Q-research")
OUT = ROOT / "docs" / "review" / "science_boost" / "2026-12-07_w4_repro"
RUN = OUT / "v19_rerun"
FROZEN = ROOT / "data" / "v19" / "e117_oos_effect_prediction"
LOG = OUT / "v19_rerun.log"
THREE = ("predictions.json", "measurements.csv", "comparison.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    text = LOG.read_text(encoding="utf-8", errors="replace")
    phases = {m.group(1): int(m.group(2))
              for m in re.finditer(r"^=== phase (\w+) exit=(-?\d+)", text, re.M)}
    files = {}
    all_same = True
    for name in THREE:
        a, b = FROZEN / name, RUN / name
        if not b.exists():
            files[name] = {"present_in_rerun": False}
            all_same = False
            continue
        ha, hb = sha256_file(a), sha256_file(b)
        files[name] = {
            "present_in_rerun": True,
            "run1_path": a.relative_to(ROOT).as_posix(),
            "run2_path": b.relative_to(ROOT).as_posix(),
            "run1_sha256": ha,
            "run2_sha256": hb,
            "identical": ha == hb,
            "run1_bytes": a.stat().st_size,
            "run2_bytes": b.stat().st_size,
        }
        all_same = all_same and ha == hb

    determinism = {
        "csv_lineterminator": "\\n (csv.DictWriter lineterminator in the driver)",
        "json_newline": 'newline="" on every text write',
        "no_wall_clock_in_three_piece": (
            "predictions.json / measurements.csv / comparison.json carry no wall-clock "
            "field; wall seconds live only in protocol_e117.json, which is NOT part of "
            "the three-piece comparison"),
        "manifest_self_hash": "MANIFEST.json is excluded from its own file map",
    }
    payload = {
        "round": 30,
        "workstream": "W4",
        "task": "CO-5 (v19 second byte-level run)",
        "command": (
            'E117_OUTPUT_ROOT="docs/review/science_boost/2026-12-07_w4_repro/v19_rerun" '
            '.venv/Scripts/python.exe scripts/e117_oos_effect_prediction.py '
            '--phase {predict|measure|attest|summarise}'),
        "phase_exit_codes": phases,
        "three_piece": files,
        "all_three_identical": bool(all_same),
        "determinism_rules_applied": determinism,
        "not_compared": {
            "protocol_e117.json": "contains predict/measure wall seconds and epochs; "
                                  "expected to differ between runs",
            "attestation.json": "contains predictions.json mtime and gap seconds; "
                                "expected to differ between runs",
            "summary.json": "contains wall_min derived from protocol; expected to differ",
            "MANIFEST.json": "hashes the above, therefore expected to differ",
        },
        "log": "docs/review/science_boost/2026-12-07_w4_repro/v19_rerun.log",
    }
    with (OUT / "v19_byte_rerun.json").open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v.get("identical") for k, v in files.items()}, sort_keys=True),
          "all_identical=", all_same, "phases=", phases)
    return 0 if all_same else 1


if __name__ == "__main__":
    raise SystemExit(main())
