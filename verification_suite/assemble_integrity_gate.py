"""Mechanically assemble integrity_gate.json from two independent clean-context red team verdicts.

Strict AND of component pass flags; never overrides a False from either red team.
Records SHA-256 of source red team reports for tamper evidence.
"""
import hashlib
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCES = {
    "data_metrics_and_verifier_redteam": ROOT / "verification_suite/redteam_metrics_post/data_metrics_redteam_post.json",
    "optimizer_integrity_redteam": ROOT / "verification_suite/redteam_optimizer_post/opt_integrity_redteam.json",
}


def main():
    components = {}
    passes = []
    for name, p in SOURCES.items():
        raw = p.read_bytes()
        d = json.loads(raw.decode("utf-8"))
        ok = bool(d.get("integrity_gate_component_pass") is True and d.get("overall_rating") in ("sound", "sound_with_caveats"))
        passes.append(ok)
        components[name] = {
            "report_path": str(p.relative_to(ROOT)),
            "report_sha256": hashlib.sha256(raw).hexdigest(),
            "overall_rating": d.get("overall_rating"),
            "integrity_gate_component_pass": d.get("integrity_gate_component_pass"),
            "fatal_findings_count": len(d.get("fatal_findings") or []),
            "summary_for_pi": d.get("summary_for_pi"),
            "major_caveats": d.get("major_caveats", d.get("caveats", [])),
        }
    passed = bool(all(passes) and len(passes) == 2)
    out = {
        "passed": passed,
        "gate_id": "hard_integrity_gate",
        "aggregation_rule": "Strict logical AND over independent component red teams (data/metrics/verifier red team AND optimizer integrity red team). Main agent never overrides a component False.",
        "checked_at_unix": time.time(),
        "components": components,
    }
    (ROOT / "verification_suite/results/integrity_gate.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"passed": passed, "components": {k: v["overall_rating"] for k, v in components.items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
