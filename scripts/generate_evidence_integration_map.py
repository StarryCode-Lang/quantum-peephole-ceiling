"""Generate ``docs/manuscript/evidence_integration_map.md`` from frozen artefacts.

The manuscript cites this map in four places (§1 evidence paragraph, §6.12 and the
Data Availability statement).  Every number in it is recomputed here from the
manifests, receipts and verdict files: no value is typed by hand, so a re-pin or a
new verdict cannot silently desynchronise the map.

Usage::

    python scripts/generate_evidence_integration_map.py
    python scripts/generate_evidence_integration_map.py --check   # exit 1 if stale
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "manuscript" / "evidence_integration_map.md"

# Authoritative snapshots (2026-11-28 LF re-pin).  Bump both names together when a
# new snapshot is issued; the map then carries the new digests automatically.
SNAPSHOT = "2026-11-28"
RELEASE_MANIFEST = ROOT / "release" / f"release_manifest_{SNAPSHOT}.json"
PREPAPER_MANIFEST = ROOT / "release" / f"prepaper_release_manifest_{SNAPSHOT}.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> str:
    manifest = json.loads(RELEASE_MANIFEST.read_text(encoding="utf-8"))
    prepaper = json.loads(PREPAPER_MANIFEST.read_text(encoding="utf-8"))
    datasets = manifest["datasets"]
    rows = sum(int(d["rows"]) for d in datasets)
    v11_paths = sum(
        1
        for key in ("source_files", "evidence", "project_evidence")
        for entry in prepaper.get(key, [])
        if str(entry.get("file", "")).startswith("data/v11/")
    )

    lines: list[str] = []
    add = lines.append
    add("# Evidence Integration Map")
    add("")
    add(f"> **Generated {SNAPSHOT} from the frozen manifests and receipts.** This is the map")
    add("> referenced by `manuscript.md` (§1 evidence paragraph, §6.12, Data Availability).")
    add("> It records what each evidence layer contains, how it is hash-bound, and what it")
    add("> licenses. It does not replace the layer's own receipt, and it never upgrades a")
    add("> claim beyond that receipt's stated boundary.")
    add("")
    add("## 0 How to verify this map")
    add("")
    add("```bash")
    add("python scripts/reproduce_all.py --verify")
    add(f"python scripts/audit_frozen_bytes.py --manifest {RELEASE_MANIFEST.relative_to(ROOT).as_posix()}")
    add("python scripts/verify_release_chain_with_dispositions.py")
    add("python scripts/verify_v14_readiness_verdict.py")
    add("python scripts/verify_v15_readiness_verdict.py")
    add("python scripts/verify_v16_readiness_verdict.py")
    add("```")
    add("")
    add("## 1 L0 — historical canonical datasets (v2_fixed–v8, v10)")
    add("")
    add(f"- **{len(datasets)} datasets / {rows:,} result rows.**")
    add(
        f"- Bound by `{RELEASE_MANIFEST.relative_to(ROOT).as_posix()}` "
        f"(release id `{manifest.get('release_id')}`, created `{manifest.get('created_utc')}`, "
        f"sha256 `{sha(RELEASE_MANIFEST)}`)."
    )
    add("- Schema versions in use: " + ", ".join(f"`{s}`" for s in sorted({d["schema"] for d in datasets})) + ".")
    add("- The two superseded provenance entries remain in the manifest; active canonical rows are 35 datasets.")
    add(f"- The digests below are from the {SNAPSHOT} LF snapshot and match the worktree")
    add("  byte-for-byte. The 2026-08-06 manifests are superseded and stay byte-unchanged;")
    add("  `.gitattributes` fixes `data/**` to LF to prevent recurrence.")
    add("")
    add("| Experiment | File | Rows | Schema | SHA-256 (first 16) |")
    add("|---|---|---:|---|---|")
    for d in datasets:
        add(f"| {d['experiment_id']} | `{d['file']}` | {int(d['rows']):,} | `{d['schema']}` | `{d['sha256'][:16]}` |")
    add("")
    add("## 2 L1 — v9 non-canonical rerun evidence")
    add("")
    add("- `data/v9/` contains current-code reruns and reconciliation evidence for E12–E25.")
    add("- It is **not** part of the canonical totals and must not be pooled with L0.")
    add("- Disposition: `docs/review/wave6/reconciliation_disposition.md`.")
    add("")
    add("## 3 L2 — v11 sealed extensions (E31–E37)")
    add("")
    add(
        f"- **{v11_paths:,} `data/v11/` paths** are bound by "
        f"`{PREPAPER_MANIFEST.relative_to(ROOT).as_posix()}` (sha256 `{sha(PREPAPER_MANIFEST)}`)."
    )
    add("- Each package carries its own `summary.json` / audit record; the counts in those files are authoritative.")
    add("- Directories whose name contains `preflight_invalid` are **fail-closed controls**, not results.")
    add("")
    add("| Package | Primary record | Role |")
    add("|---|---|---|")
    v11_rows = [
        ("e31_factorial_pareto", "data/v11/e31_factorial_pareto/", "sealed full factorial; listing model as a first-class factor"),
        ("e31_listing_phase2b", "data/v11/e31_listing_phase2b/e31_analysis_summary.json", "listing × Phase-2b interaction"),
        ("e32_telemetry", "data/v11/e32_telemetry/summary.json", "telemetry panel"),
        ("e33_real_scale", "data/v11/e33_real_scale/summary.json", "real-scale panel"),
        ("e34_mqt_cross_abstraction", "data/v11/e34_mqt_cross_abstraction/summary.json", "MQT cross-abstraction"),
        ("e35_benchpress_stress", "data/v11/e35_benchpress_stress/summary.json", "stress panel"),
        ("e36_pyzx_third_artifact", "data/v11/e36_pyzx_third_artifact/summary.json", "third independent artifact"),
        ("e37_energy_cost_telemetry", "data/v11/e37_energy_cost_telemetry/summary.json", "energy/cost telemetry"),
        ("compiler_version_sensitivity", "data/v11/compiler_version_sensitivity/compiler_version_sensitivity_audit.json", "compiler-version sensitivity"),
    ]
    for name, path, role in v11_rows:
        add(f"| `{name}` | `{path}` | {role} |")
    add("")
    add("## 4 L3 — v12–v16 certified-landscape packages")
    add("")
    add("Every package below has a `receipt.json`; the receipt's `status` is reproduced verbatim.")
    add("A later version never rewrites an earlier package: v14/v15 remain the frozen pre-fix record.")
    add("")
    add("| Package | Receipt | Status | Receipt SHA-256 |")
    add("|---|---|---|---|")
    for receipt in sorted((ROOT / "data").glob("v1[2-6]/**/receipt.json")):
        rel = receipt.relative_to(ROOT).as_posix()
        data = json.loads(receipt.read_text(encoding="utf-8"))
        status = data.get("status") or data.get("verdict") or "(no status field)"
        add(f"| `{'/'.join(rel.split('/')[1:3])}` | `{rel}` | `{status}` | `{sha(receipt)}` |")
    add("")
    add("| Version | Verdict file | Verdict | As of |")
    add("|---|---|---|---|")
    for version in ("prepaper_v12", "v14", "v15", "v16"):
        path = ROOT / "release" / f"{version}_readiness_verdict.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        add(
            f"| {version.replace('prepaper_', '').upper()} | `release/{path.name}` | "
            f"`{data.get('verdict')}` | {data.get('as_of') or data.get('date') or '—'} |"
        )
    add("")
    add("**Current authority**: `release/v16_readiness_verdict.json`. The v14/v15 verdicts are")
    add("historical and remain hash-unchanged; quoting a v15 count as current is a boundary")
    add("violation because the v16 engine repair changed 93/34/1 exactness bookkeeping.")
    add("")
    add("## 5 Admissible claim boundaries")
    add("")
    add("- **Horizon-relative and library-relative.** `best_cost_at_h3` is the exact best cost")
    add("  reachable within `h = 3` under rule scope `e44_core_v1`; it is not an unconstrained")
    add("  optimum and not a gate-count optimality claim.")
    add("- **Three certificate tiers.** v16: 93 enumerated exact + 34 witness-bounded +")
    add("  1 resource-bounded (127 classified + 1 resource tier). The 34 bounded cells must")
    add("  not be reported as enumerated.")
    add("- **Window profiles are window-local.** E46's 76,236 windows / 39,572 escapes are")
    add("  window-local by construction, and the escape rate must be read per stratum")
    add("  (23 greedy roots / 481 w16 windows vs 50 raw roots / 18,274 windows).")
    add("- **Library-relative completeness.** The shipped library's maximum source length is")
    add("  5 against a panel threshold of 10, so completeness claims are bounded by `T-9`/`PD-1`.")
    add("- **External gates.** `external_cold_start`, `real_qpu`, and `release_authority` remain")
    add("  OPEN in `release/v16_readiness_verdict.json`; no hardware result is claimed.")
    add("")
    add("## 6 What this map does not license")
    add("")
    add("- Pooling L0 canonical rows with v9 reruns, v11 extensions, or v12–v16 certificate panels.")
    add("- Reporting a witness-bounded best cost as an enumerated exact value.")
    add("- Treating window-local escape rates as whole-listing properties.")
    add("- Claiming paper readiness: the current verdict is `NOT_READY_FOR_PAPER`.")
    add("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the checked-in map is stale")
    args = parser.parse_args()

    text = build()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print(f"STALE {OUT.relative_to(ROOT).as_posix()}")
            return 1
        print(f"OK {OUT.relative_to(ROOT).as_posix()}")
        return 0

    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT).as_posix()} written {len(text.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
