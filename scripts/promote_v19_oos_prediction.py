"""Promote the round-29 out-of-sample prediction package into ``data/v19``.

Deterministic by construction: no wall-clock fields are written, JSON is dumped
with ``newline=""`` and sorted keys, and ``MANIFEST.json`` never hashes itself.

Usage::

    .venv/Scripts/python.exe scripts/promote_v19_oos_prediction.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "review" / "science_boost" / "2026-12-03_w2_main"
DST = ROOT / "data" / "v19" / "e117_oos_effect_prediction"

FILES = (
    "predictions.json",
    "measurements.csv",
    "comparison.json",
    "protocol_e117.json",
    "summary.json",
    "attestation.json",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: dict) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copyfile(SRC / name, DST / name)

    summary = json.loads((DST / "summary.json").read_text(encoding="utf-8"))
    gate = summary["gate"]
    manifest = {
        "experiment": "E117",
        "gate": gate,
        "files": {name: sha256(DST / name) for name in FILES},
        "note": "MANIFEST.json does not hash itself; receipt.json references this file.",
        "package": "data/v19/e117_oos_effect_prediction",
        "protocol": "protocol_e117.json",
        "source_round": 29,
        "verifier": "scripts/verify_v19_oos_prediction.py",
    }
    write_json(DST / "MANIFEST.json", manifest)

    receipt = {
        "claim": (
            "The DF-7 neutral-prefix closure predicts the horizon-search saving "
            "out of sample: on three circuit families absent from the E107 panel "
            "(cnot_dihedral / iqp / theorem7, 60 circuits, 18,676 windows, "
            "horizons 2 and 3) the prediction was frozen to predictions.json "
            "before measurement and matches the measured saving on 97.992% of "
            "37,352 rows (MAE 0.022382, zero over-predictions)."
        ),
        "gate": gate,
        "manifest_sha256": sha256(DST / "MANIFEST.json"),
        "prereg": summary["prereg"],
        "reproduction": {
            "files": list(FILES),
            "how": "scripts/verify_v19_oos_prediction.py recomputes the gate numbers from predictions.json + measurements.csv",
        },
        "limitations": [
            "The predictor is a certified lower bound: over_prediction == 0 is structural, not empirical.",
            "cnot_dihedral is the weakest family (exact 0.9645, max abs error 3); the pooled rate is carried by iqp/theorem7.",
            "Single machine; no second-machine reproduction.",
            "The three holdout families are synthetic generators, not external corpora.",
        ],
        "schema_version": "v19-oos-effect-prediction-receipt-v1",
    }
    write_json(DST / "receipt.json", receipt)
    print(f"promoted {len(FILES)} files into {DST.relative_to(ROOT)}")
    print(json.dumps({"gate": gate, "manifest_sha256": receipt["manifest_sha256"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
