"""The manuscript cites the evidence map, so it must never drift from the manifests.

``docs/manuscript/evidence_integration_map.md`` is generated; this test re-runs the
generator's pure builder and compares it with the checked-in file.  It fails when a
manifest is re-pinned, a receipt changes, or the map is hand-edited.
"""

from __future__ import annotations

from scripts.generate_evidence_integration_map import OUT, build


def test_checked_in_evidence_map_matches_the_frozen_artefacts():
    expected = build()
    assert OUT.exists(), f"missing {OUT}"
    assert OUT.read_text(encoding="utf-8") == expected, (
        "docs/manuscript/evidence_integration_map.md is stale; "
        "run `python scripts/generate_evidence_integration_map.py`"
    )
