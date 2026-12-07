"""Regenerate MANIFEST.json for the E124 output directory (hashes every artefact except itself)."""
from __future__ import annotations
import hashlib, json
from pathlib import Path

OUT = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


summary = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
payload = {
    "experiment": "E124",
    "files": {path.name: sha256_file(path)
              for path in sorted(OUT.glob("*"))
              if path.is_file() and path.name != "MANIFEST.json"},
    "inputs": summary["inputs"],
}
with (OUT / "MANIFEST.json").open("w", encoding="utf-8", newline="") as handle:
    handle.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
print(json.dumps(payload["files"], indent=2, sort_keys=True))
