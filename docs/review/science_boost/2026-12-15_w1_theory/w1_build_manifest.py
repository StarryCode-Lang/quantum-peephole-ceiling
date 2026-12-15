"""Round 31 / W1-theory: rebuild MANIFEST.json last (skips directories and itself)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


def main() -> None:
    artefacts = sorted(p for p in OUT.iterdir()
                        if p.is_file() and p.name != "MANIFEST.json")
    payload = {
        "experiment_id": "W1_THEORY_THREEWAY_CROSSVALIDATION_2026_12_15",
        "files": {p.name: sha256_file(p) for p in artefacts},
    }
    with (OUT / "MANIFEST.json").open("w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"{len(artefacts)} artefacts hashed")


if __name__ == "__main__":
    main()
