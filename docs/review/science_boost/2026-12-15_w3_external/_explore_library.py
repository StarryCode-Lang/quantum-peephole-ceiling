"""Scratch exploration (not a deliverable): source-length structure of the frozen library."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
for _p in (ROOT, ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.optimisation.certified_landscape import (  # noqa: E402
    filter_rule_scope,
    load_rule_library,
    rule_source_length,
)

RULE_LIBRARY = ROOT / "data" / "v13" / "e43_quartz_rule_import" / "generation_a" / "rule_library.json"

quartz, aux = load_rule_library(RULE_LIBRARY)
full = filter_rule_scope(quartz, "full")
core = filter_rule_scope(quartz, "e44_core_v1")
print("total quartz", len(quartz), "aux", len(aux))
print("full", len(full), "core", len(core))
print("full L dist", sorted(Counter(rule_source_length(r) for r in full).items()))
print("core L dist", sorted(Counter(rule_source_length(r) for r in core).items()))


def pats(rules):
    out = {}
    for r in rules:
        key = r["source"]["serialized_ops"]
        entry = out.setdefault(key, {"L": rule_source_length(r), "ids": []})
        entry["ids"].append(r["rule_id"])
    return out


pf = pats(full)
pc = pats(core)
print("distinct full", len(pf), "distinct core", len(pc))
print("distinct full by L", sorted(Counter(v["L"] for v in pf.values()).items()))
print("distinct core by L", sorted(Counter(v["L"] for v in pc.values()).items()))
big = {k: v for k, v in pf.items() if v["L"] >= 5}
print("distinct L>=5 patterns", len(big))
print("num_qubits dist L>=5 rules", sorted(Counter(int(r["source"]["num_qubits"]) for r in full if rule_source_length(r) >= 5).items()))
print("target ops dist L>=5", sorted(Counter(len(r["target"]["operations"]) for r in full if rule_source_length(r) >= 5).items()))
names = Counter()
for k in big:
    for op in json.loads(k):
        names[op["name"]] += 1
print("op names in L>=5 patterns", sorted(names.items()))
shown = 0
for k in sorted(big):
    print("L>=5 sample:", k[:400])
    shown += 1
    if shown >= 4:
        break
