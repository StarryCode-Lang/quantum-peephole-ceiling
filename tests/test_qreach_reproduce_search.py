"""End-to-end tests for ``qreach reproduce --from-circuits`` and raw-QASM replay."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from src.cli import reproduce
from src.window_search import replay_window_rows

ROOT = Path(__file__).resolve().parents[1]
E107 = ROOT / "data" / "effect_size"


@pytest.mark.timeout(180)
def test_from_circuits_replay_matches_frozen_certificates(tmp_path: Path) -> None:
    out = tmp_path / "replay"
    code = reproduce(ROOT, out, from_circuits=True, sample=4, seed=0)
    assert code == 0
    manifest = json.loads((out / "repro_manifest.json").read_text(encoding="utf-8"))
    assert manifest["all_match"] is True
    assert manifest["search_rerun"] is True
    assert manifest["search_replay"]["all_match"] is True
    assert manifest["search_replay"]["rows_checked"] >= 2
    replay = json.loads((out / "search_replay.json").read_text(encoding="utf-8"))
    assert replay["all_match"] is True
    assert len(replay["records"]) == manifest["search_replay"]["rows_checked"]


@pytest.mark.timeout(120)
def test_raw_qasm_replay_detects_tampered_measurement() -> None:
    with (E107 / "window_effect.csv").open("r", encoding="utf-8", newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if r.get("exact") == "1" and int(r["measured_saving"]) >= 1]
    assert rows, "expected exact positive-saving rows in window_effect.csv"
    clean_row = dict(rows[0])
    tampered = dict(clean_row)
    tampered["measured_saving"] = str(int(float(clean_row["measured_saving"])) + 3)

    clean = replay_window_rows(ROOT, [clean_row])
    bad = replay_window_rows(ROOT, [tampered])
    assert len(clean) == len(bad) == 1
    assert clean[0]["loaded"] and clean[0]["all_match"] is True
    assert bad[0]["loaded"] is True and bad[0]["all_match"] is False
    assert bad[0]["search_match"] is False
