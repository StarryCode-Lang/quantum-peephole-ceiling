"""Verify the v19 E117 out-of-sample prediction package.

Checks, in order:
1. every file listed in MANIFEST.json hashes to the recorded sha256;
2. the gate numbers (n / exact / MAE / over-prediction) recompute from
   predictions.json x measurements.csv and match summary.json;
3. the pre-registration is intact: the sha256 of predictions.json equals the
   value recorded in protocol_e117.json, and the protocol asserts that
   measurement started after the prediction was frozen;
4. the gate criterion holds: exact >= 0.90, MAE <= 0.20, zero over-predictions;
5. summary.json carries no wall-clock timestamp field (determinism rule).

Read-only. Exit 0 iff every check passes.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "data" / "v19" / "e117_oos_effect_prediction"
TOL = 1e-6
WALL_CLOCK_KEYS = {"created_at", "finished_at", "started_at", "timestamp", "generated_at", "date_utc"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fail(message: str) -> int:
    print(f"FAIL: {message}")
    return 1


def walk_keys(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield f"{path}.{key}" if path else key
            yield from walk_keys(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for item in node:
            yield from walk_keys(item, path)


def main() -> int:
    manifest = json.loads((PKG / "MANIFEST.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        actual = sha256(PKG / name)
        if actual != expected:
            return fail(f"{name} sha256 mismatch: {actual} != {expected}")
    print(f"[1/5] MANIFEST: {len(manifest['files'])}/{len(manifest['files'])} hashes match")

    protocol = json.loads((PKG / "protocol_e117.json").read_text(encoding="utf-8"))
    predictions_sha = sha256(PKG / "predictions.json")
    if predictions_sha != protocol.get("predictions_sha256"):
        return fail("predictions.json does not match the sha256 frozen in protocol_e117.json")
    if protocol.get("measure_started_after_predictions") is not True:
        return fail("protocol does not assert measure_started_after_predictions == true")
    print(f"[2/5] pre-registration: predictions sha256 {predictions_sha[:16]}... matches protocol")

    predictions = json.loads((PKG / "predictions.json").read_text(encoding="utf-8"))
    index = {}
    for row in predictions["rows"]:
        index[(row["cell"], int(row["width"]), int(row["start"]))] = (row["pred_h2"], row["pred_h3"])

    import csv

    n = exact = over = 0
    abs_error = 0
    with (PKG / "measurements.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["cell"], int(row["width"]), int(row["start"]))
            if key not in index:
                return fail(f"measurement row without prediction: {key}")
            pred = index[key][0] if row["horizon"] == "2" else index[key][1]
            measured = int(row["measured_saving"])
            delta = measured - pred
            n += 1
            if delta == 0:
                exact += 1
            if delta < 0:
                over += 1
            abs_error += abs(delta)
    exact_rate = exact / n
    mae = abs_error / n
    summary = json.loads((PKG / "summary.json").read_text(encoding="utf-8"))
    gate = summary["gate"]
    for label, recomputed, recorded in (
        ("n", n, gate["n"]),
        ("exact", exact_rate, gate["exact"]),
        ("mae", mae, gate["mae"]),
        ("over_prediction", over, gate["over_prediction"]),
    ):
        if abs(recomputed - recorded) > (TOL if isinstance(recomputed, float) else 0):
            return fail(f"{label}: recomputed {recomputed} != recorded {recorded}")
    print(f"[3/5] recomputation: n={n} exact={exact_rate:.6f} mae={mae:.6f} over={over}")

    if not (exact_rate >= 0.90 and mae <= 0.20 and over == 0):
        return fail("gate criterion violated")
    print("[4/5] gate criterion: exact>=0.90, MAE<=0.20, over_predictions==0 -- PASS")

    bad = [key for key in walk_keys(summary) if key.split(".")[-1] in WALL_CLOCK_KEYS]
    if bad:
        return fail(f"summary.json carries wall-clock fields: {bad}")
    print("[5/5] determinism: no wall-clock field in summary.json")
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
