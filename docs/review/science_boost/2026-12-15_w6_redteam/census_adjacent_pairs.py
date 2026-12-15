"""W6 red team (round 31): census of semantic-only commutation edges.

For every *adjacent* gate pair of every root listing in the two frozen panels
(v18 = QASMBench 24 + MQT 30, v19 = E117 holdout families) we compare

  * the engine's syntactic classifier ``_commutes`` (read-only import, used
    only as the object under test), and
  * the independent matrix oracle in ``semantic_oracle.py``.

Outputs (this directory):
  adjacent_pair_census.csv   one row per distinct adjacent-pair signature
  census_summary.json        deterministic aggregates
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "scripts", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from semantic_oracle import OracleRefusal, gate_key, semantic_commutes  # noqa: E402
from src.optimisation.certified_landscape import _commutes  # noqa: E402


def load_v18():
    from e107_effect_size_law import load_panel

    states, _rows = load_panel()
    return {f"v18::{k}": v for k, v in states.items()}


def load_v19():
    from e117_oos_effect_prediction import build_states

    states, _census = build_states()
    return {f"v19::{k}": v for k, v in states.items()}


def main() -> int:
    panels = {}
    panels.update(load_v18())
    panels.update(load_v19())

    signatures: dict[tuple, dict] = {}
    occurrences = Counter()
    panel_of = {}
    for key in sorted(panels):
        state = panels[key]
        gates = state.gates
        for i in range(len(gates) - 1):
            left, right = gates[i], gates[i + 1]
            sig = (gate_key(left), gate_key(right))
            occurrences[sig] += 1
            panel_of.setdefault(sig, set()).add(key.split("::")[0])
            if sig in signatures:
                continue
            engine = _commutes(left, right)
            try:
                exact, phase, diff, defect = semantic_commutes(sig[0], sig[1])
                refusal = ""
            except OracleRefusal as exc:
                exact = phase = False
                diff = defect = float("nan")
                refusal = str(exc)
            signatures[sig] = {
                "left_name": left.name,
                "left_qubits": " ".join(str(q) for q in left.qubits),
                "left_angle": "" if left.angle is None else repr(left.angle),
                "right_name": right.name,
                "right_qubits": " ".join(str(q) for q in right.qubits),
                "right_angle": "" if right.angle is None else repr(right.angle),
                "engine_rule": "" if engine is None else engine[0],
                "oracle_exact": int(exact),
                "oracle_phase": int(phase),
                "max_abs_diff": diff,
                "phase_defect": defect,
                "oracle_refusal": refusal,
            }

    rows = []
    for sig in sorted(signatures, key=lambda s: (s[0][0], s[0][1], str(s[0][2]), s[1][0], s[1][1], str(s[1][2]))):
        record = dict(signatures[sig])
        record["occurrences"] = occurrences[sig]
        record["panels"] = ";".join(sorted(panel_of[sig]))
        engine_ok = record["engine_rule"] != ""
        record["semantic_only_exact"] = int(record["oracle_exact"] == 1 and not engine_ok)
        record["semantic_only_phase"] = int(record["oracle_phase"] == 1 and not engine_ok)
        record["engine_only"] = int(engine_ok and record["oracle_exact"] == 0 and record["oracle_phase"] == 0)
        rows.append(record)

    fieldnames = [
        "left_name", "left_qubits", "left_angle", "right_name", "right_qubits", "right_angle",
        "engine_rule", "oracle_exact", "oracle_phase", "max_abs_diff", "phase_defect",
        "oracle_refusal", "occurrences", "panels",
        "semantic_only_exact", "semantic_only_phase", "engine_only",
    ]
    with (HERE / "adjacent_pair_census.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

    total_occ = sum(occurrences.values())
    sem_exact_occ = sum(r["occurrences"] for r in rows if r["semantic_only_exact"])
    sem_phase_occ = sum(r["occurrences"] for r in rows if r["semantic_only_phase"])
    engine_only_occ = sum(r["occurrences"] for r in rows if r["engine_only"])
    rz0 = sum(1 for k in panels for g in panels[k].gates if g.name == "rz" and g.angle == 0.0)
    summary = {
        "panels": {"v18_circuits": sum(1 for k in panels if k.startswith("v18::")),
                   "v19_circuits": sum(1 for k in panels if k.startswith("v19::"))},
        "distinct_adjacent_signatures": len(rows),
        "adjacent_pair_occurrences": total_occ,
        "semantic_only_exact_signatures": sum(r["semantic_only_exact"] for r in rows),
        "semantic_only_exact_occurrences": sem_exact_occ,
        "semantic_only_phase_signatures": sum(r["semantic_only_phase"] for r in rows),
        "semantic_only_phase_occurrences": sem_phase_occ,
        "engine_only_signatures": sum(r["engine_only"] for r in rows),
        "engine_only_occurrences": engine_only_occ,
        "oracle_refusals": sum(1 for r in rows if r["oracle_refusal"]),
        "rz_angle_zero_gates_in_panels": rz0,
    }
    (HERE / "census_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
