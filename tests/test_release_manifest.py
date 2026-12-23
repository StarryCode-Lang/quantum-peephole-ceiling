"""Tests for release/release_manifest.json structure, digests, and determinism."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_has_35_canonical_datasets_and_expected_rows() -> None:
    from scripts.generate_release_manifest import build_manifest

    manifest = json.loads((ROOT / "release" / "release_manifest.json").read_text(encoding="utf-8"))
    assert manifest == build_manifest(ROOT), "manifest on disk is stale; run scripts/generate_release_manifest.py"
    assert manifest["canonical_dataset_count"] == 35
    assert manifest["canonical_row_count"] == 96_205
    assert len(manifest["datasets"]) == 35
    assert not any("superseded" in d and d["superseded"] for d in manifest["datasets"])


def test_manifest_pinned_files_exist_and_unique() -> None:
    manifest = json.loads((ROOT / "release" / "release_manifest.json").read_text(encoding="utf-8"))
    paths = [d["file"] for d in manifest["datasets"]] + [f["file"] for f in manifest["files"]]
    assert len(paths) == len(set(paths)), "duplicate pinned path in manifest"
    assert len(paths) == manifest["pinned_file_count"]
    for rel in paths:
        assert rel.startswith("data/"), f"unexpected non-data pinned path {rel}"
        assert (ROOT / rel).is_file(), f"missing pinned file {rel}"


def test_claim_evidence_table_points_to_existing_files_or_archive() -> None:
    import csv

    cet = ROOT / "docs/manuscript/claim_evidence_table.csv"
    with cet.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows, "claim_evidence_table.csv must not be empty"
    for row in rows:
        assert "Future manuscript" not in row["Manuscript_Location"]
        assert row["Manuscript_Location"].strip()
        for tok in row["Data_File"].split(";"):
            tok = tok.strip()
            if not tok or tok.startswith("archive:"):
                continue
            assert (ROOT / tok).is_file(), f"missing Data_File for {row['ID']}: {tok}"


def test_data_canonical_guide_documents_active_totals() -> None:
    guide = ROOT / "data/DATA_CANONICAL.md"
    assert guide.is_file()
    text = guide.read_text(encoding="utf-8")
    assert "96,205" in text



def test_r32_c30_pinned_endpoints_recompute_offline() -> None:
    """C30 (R32 E132) primary point estimates recompute from SHA-256-pinned local files.

    Uses:
      - data/supporting/r32_e132/ (1,920 semantic ground-truth rows + locked predictions)
      - data/effect_size/oos/ (E117 frozen ground truth M_frozen + frozen predictor P_frozen)

    Weighting is the pre-registered Hájek ratio estimator over the 12 (family, width)
    strata with design weights N_h / n_h (protocol.json sampling.design_weights).
    """
    import csv
    import hashlib
    from collections import defaultdict

    r32 = ROOT / "data/supporting/r32_e132"
    oos = ROOT / "data/effect_size/oos"
    lock = json.loads((r32 / "prediction_lock.json").read_text(encoding="utf-8"))

    # Lock file records exact SHA-256 of all three primary semantic files and
    # transparently documents the post-measurement timing of D1.
    for fname in ("measurements_sem.csv", "sem_predictions.json", "sem_predictions_exact_only.json"):
        actual = hashlib.sha256((r32 / fname).read_bytes()).hexdigest()
        recorded = None
        for val in lock.values():
            if isinstance(val, dict) and val.get("file") == fname and "sha256" in val:
                recorded = val["sha256"]
        assert actual == recorded, f"lock hash mismatch for {fname}"

    note = str(lock["audit_note"])
    assert "09:19:36" in note and "FALSE" in note
    assert lock["pre_measurement_prediction"]["file"] == "sem_predictions_exact_only.json"
    assert lock["post_measurement_phase_prediction"]["file"] == "sem_predictions.json"
    assert str(lock["post_measurement_phase_prediction"]["computed_after"]).startswith("measurements_sem.csv")

    # Ground-truth M_frozen and frozen predictor P_frozen on the full E117 OOS population.
    m_frozen: dict[tuple[str, int, int, int], int] = {}
    stratum_windows: dict[tuple[str, int], set[tuple[str, int]]] = defaultdict(set)
    with (oos / "measurements.csv").open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            cell, fam = row["cell"], row["family"]
            w, st, h = int(row["width"]), int(row["start"]), int(row["horizon"])
            m_frozen[(cell, w, st, h)] = int(row["measured_saving"])
            stratum_windows[(fam, w)].add((cell, st))

    n_pop = {s: len(ws) for s, ws in stratum_windows.items()}
    assert sum(n_pop.values()) == 18676

    p_frozen: dict[tuple[str, int, int, int], int] = {}
    p_oos_obj = json.loads((oos / "predictions.json").read_text(encoding="utf-8"))
    p_oos = p_oos_obj.get("predictions", p_oos_obj.get("rows", []))
    for r in p_oos:
        for h in (2, 3):
            p_frozen[(r["cell"], int(r["width"]), int(r["start"]), h)] = int(r[f"pred_h{h}"])

    def load_sem_pred(fname: str) -> dict[tuple[str, int, int, int], int]:
        out: dict[tuple[str, int, int, int], int] = {}
        obj = json.loads((r32 / fname).read_text(encoding="utf-8"))
        for r in obj["rows"]:
            for h in (2, 3):
                out[(r["cell"], int(r["width"]), int(r["start"]), h)] = int(r[f"pred_h{h}"])
        return out

    p_exactonly = load_sem_pred("sem_predictions_exact_only.json")
    p_phase = load_sem_pred("sem_predictions.json")

    with (r32 / "measurements_sem.csv").open(encoding="utf-8", newline="") as fh:
        sem_rows = list(csv.DictReader(fh))
    assert len(sem_rows) == 1920
    assert all(r["sem_status"] in {"EXACT_ESCAPE", "EXACT_H_LOCAL_OPTIMUM"} for r in sem_rows)
    assert abs(sum(int(r["sem_measured_saving"]) for r in sem_rows) / len(sem_rows) - 1.6484) < 5e-5

    sample_windows: dict[tuple[str, int], set[tuple[str, int]]] = defaultdict(set)
    for r in sem_rows:
        sample_windows[(r["family"], int(r["width"]))].add((r["cell"], int(r["start"])))
    weights = {s: n_pop[s] / len(sample_windows[s]) for s in n_pop}

    w_sum = 0.0
    acc_ex = acc_ph = acc_frz = chg = 0.0
    unweighted_ex_hits = 0
    for r in sem_rows:
        s = (r["family"], int(r["width"]))
        k = (r["cell"], int(r["width"]), int(r["start"]), int(r["horizon"]))
        m_sem = int(r["sem_measured_saving"])
        w = weights[s]
        w_sum += w
        ex_hit = int(p_exactonly[k] == m_sem)
        unweighted_ex_hits += ex_hit
        acc_ex += w * ex_hit
        acc_ph += w * int(p_phase[k] == m_sem)
        acc_frz += w * int(p_frozen[k] == m_sem)
        chg += w * int(m_sem != m_frozen[k])

    summary = json.loads((r32 / "summary.json").read_text(encoding="utf-8"))
    ow = summary["overall_weighted"]
    assert round(acc_ex / w_sum, 6) == 0.940437 == round(ow["exact_sem_law_exactonly"], 6)
    assert round(acc_ph / w_sum, 6) == 0.979792 == round(ow["exact_sem_law"], 6)
    assert round(acc_frz / w_sum, 6) == 0.893720 == round(ow["exact_frozen_pred_sem_truth"], 6)
    assert round(chg / w_sum, 6) == 0.0879 == round(ow["measured_change_rate"], 6)
    assert unweighted_ex_hits == 1818  # 1818 / 1920 = 0.946875 unweighted sample agreement
