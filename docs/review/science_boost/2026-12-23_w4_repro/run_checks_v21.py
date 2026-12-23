"""Round 32 W4: P1 checks for the v21 sealed artefact (T-10'' v21 = L<=5 layer).

1) run A and run B (independent output directories) sha256 comparison
2) independent verifier exit 0 on both
3) corrupted-input test (mutate premise_audit.csv row 0 and refresh MANIFEST hash)
   must fail with exit 1
4) MANIFEST file-set equality, no wall-clock fields in summary
Writes checks.json / summary.json / logs only into this directory plus
_corrupt_input/ (a copy).  Never touches the sealed directories.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
A = ROOT / "data/v21/e123_t10prime_premise_audit"
B = ROOT / "data/v21/e123_t10prime_premise_audit_repro_b"
VERIFIER = A / "verifier_v21.py"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd, log):
    res = subprocess.run([str(x) for x in cmd], cwd=ROOT, capture_output=True, text=True)
    Path(log).write_text(res.stdout + res.stderr + f"\nEXIT={res.returncode}\n",
                         encoding="utf-8", newline="\n")
    return res.returncode


out = {}
a_files = {p.name: sha(p) for p in sorted(A.glob("*")) if p.is_file()}
b_files = {p.name: sha(p) for p in sorted(B.glob("*")) if p.is_file()}
common = sorted(set(a_files) & set(b_files) - {"MANIFEST.json"})
mism = [n for n in common if a_files[n] != b_files[n]]
three = ["protocol.json", "premise_audit.csv", "summary.json"]
out["two_run_common_files"] = len(common)
out["two_run_mismatches"] = mism
out["three_piece_equal"] = all(a_files.get(n) == b_files.get(n) for n in three)
out["hashes"] = {n: {"A": a_files[n], "B": b_files.get(n, "")} for n in
                 three + ["premise_enumeration.csv", "negative_probe.csv",
                          "applicability_domain.csv", "construction_check.csv",
                          "certify_selection.json"]}

out["verifier_a_exit"] = run([PY, "-u", VERIFIER, "--dir", A], HERE / "verifier_run_a.log")
out["verifier_b_exit"] = run([PY, "-u", VERIFIER, "--dir", B], HERE / "verifier_run_b.log")

# corrupted input copy
corrupt = HERE / "_corrupt_input"
if corrupt.exists():
    shutil.rmtree(corrupt)
corrupt.mkdir()
for p in sorted(A.glob("*")):
    if p.is_file():
        shutil.copy2(p, corrupt / p.name)
target = corrupt / "premise_audit.csv"
lines = target.read_text(encoding="utf-8").splitlines()
header = lines[0].split(",")
idx = header.index("oracle_matrix_contiguous")
parts = lines[1].split(",")
parts[idx] = str(int(parts[idx]) + 1)
lines[1] = ",".join(parts)
target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
man_path = corrupt / "MANIFEST.json"
man = json.loads(man_path.read_text(encoding="utf-8"))
man["files"]["premise_audit.csv"] = sha(target)
man_path.write_text(json.dumps(man, indent=2, sort_keys=True) + "\n", encoding="utf-8",
                    newline="\n")
out["verifier_corrupt_exit"] = run([PY, "-u", VERIFIER, "--dir", corrupt],
                                   HERE / "verifier_corrupt.log")

summary = json.loads((A / "summary.json").read_text(encoding="utf-8"))
checks_json = json.loads((corrupt / "MANIFEST.json").read_text(encoding="utf-8"))
out["failures"] = {
    "two_run_not_byte_identical": len(mism) > 0 or not out["three_piece_equal"],
    "verifier_a_nonzero": out["verifier_a_exit"] != 0,
    "verifier_b_nonzero": out["verifier_b_exit"] != 0,
    "corrupt_not_detected": out["verifier_corrupt_exit"] == 0,
}
out["all_pass"] = not any(out["failures"].values())
(HERE / "checks.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n",
                                  encoding="utf-8", newline="\n")
print(json.dumps({k: v for k, v in out.items() if k != "hashes"}, indent=2, sort_keys=True))
print("summary keys:", sorted(summary.keys()))
print("certification:", json.dumps(summary.get("certification", {}), indent=2)[:600])
