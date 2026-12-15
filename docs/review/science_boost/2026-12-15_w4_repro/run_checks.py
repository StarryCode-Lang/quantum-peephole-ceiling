"""Round-31 W4 check harness: byte-identity, independent verifier, corrupted-input test.

Writes only into ``docs/review/science_boost/2026-12-15_w4_repro/``.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
A = ROOT / "data" / "v20" / "e123_t10prime_premise_audit"
B = ROOT / "data" / "v20" / "e123_t10prime_premise_audit_repro_b"
HERE = Path(__file__).resolve().parent
VERIFIER = A / "verifier_v20.py"

TRIPLE = ("protocol.json", "premise_audit.csv", "summary.json")
EXTRA = ("premise_enumeration.csv", "negative_probe.csv", "applicability_domain.csv",
         "construction_check.csv", "certify_selection.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_verifier(directory: Path, log: Path) -> int:
    proc = subprocess.run([str(PY), "-u", str(VERIFIER), "--dir", str(directory)],
                          capture_output=True, text=True)
    log.write_text(f"command: {PY} -u {VERIFIER} --dir {directory}\n"
                   f"exit_code: {proc.returncode}\n--- stdout ---\n{proc.stdout}"
                   f"--- stderr ---\n{proc.stderr}\n", encoding="utf-8", newline="\n")
    return proc.returncode


def main() -> int:
    report: dict[str, object] = {}

    # ---- criterion 1: two runs, byte-identical artefacts
    table = {}
    identical = True
    for name in TRIPLE + EXTRA:
        ha, hb = sha256_file(A / name), sha256_file(B / name)
        table[name] = {"run_a_sha256": ha, "run_b_sha256": hb, "identical": ha == hb}
        identical &= (ha == hb)
    report["byte_identity"] = {"files": table, "all_identical": identical,
                               "triple_identical": all(table[n]["identical"] for n in TRIPLE)}

    # ---- criterion 2: independent verifier on the sealed set
    code_a = run_verifier(A, HERE / "verifier_run_a.log")
    report["verifier_run_a"] = {"exit_code": code_a}
    code_b = run_verifier(B, HERE / "verifier_run_b.log")
    report["verifier_run_b"] = {"exit_code": code_b}

    # ---- criterion 3: corrupted input must fail
    corrupt = HERE / "_corrupt_input"
    if corrupt.exists():
        shutil.rmtree(corrupt)
    corrupt.mkdir(parents=True)
    for path in A.iterdir():
        if path.is_file():
            shutil.copy2(path, corrupt / path.name)
    # corrupt one matrix-oracle cell AND re-hash the manifest, so that only the
    # independent re-derivation (not the hash check) can catch the damage
    audit = corrupt / "premise_audit.csv"
    lines = audit.read_text(encoding="utf-8").split("\n")
    header = lines[0].split(",")
    idx = header.index("oracle_matrix_contiguous")
    cells = lines[1].split(",")
    cells[idx] = str(int(cells[idx]) + 1)
    lines[1] = ",".join(cells)
    audit.write_text("\n".join(lines), encoding="utf-8", newline="")
    manifest_path = corrupt / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["premise_audit.csv"] = sha256_file(audit)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8", newline="")
    code_c = run_verifier(corrupt, HERE / "verifier_corrupt.log")
    report["corrupted_input"] = {
        "mutation": "premise_audit.csv row 0 oracle_matrix_contiguous += 1, MANIFEST re-hashed",
        "exit_code": code_c, "triggered_failure": code_c != 0}

    (HERE / "checks.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                      encoding="utf-8", newline="")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
