"""Contract checks for the imported Quartz rule library."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "data" / "rules" / "quartz_rule_library.json"


def test_rule_library_contains_per_rule_proof_hashes_and_no_content_duplicates():
    library = json.loads(LIBRARY.read_text(encoding="utf-8"))
    quartz = [rule for rule in library["rules"] if rule["rule_family"] == "quartz_v1"]
    assert len(quartz) == 1474
    assert all(len(rule["symbolic_proof_hash"]) == 64 for rule in quartz)
    assert len({rule["content_hash"] for rule in library["rules"]}) == len(library["rules"])
    assert library["summary"]["content_hash_duplicate_count"] == 0
