"""Thin script wrapper around :mod:`src.audit` (``qreach verify`` uses the same core).

Usage:
    python scripts/audit_frozen_bytes.py --manifest release/release_manifest.json
    python scripts/audit_frozen_bytes.py --root . --report audit.json
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.audit import (  # noqa: E402, F401
    DIGEST_KEYS,
    PATH_KEYS,
    eol_variant_sha256,
    git_blob_sha,
    iter_entries,
    main,
    run_audit,
    sha256_bytes,
    sha256_file,
)

__all__ = [
    "DIGEST_KEYS",
    "PATH_KEYS",
    "eol_variant_sha256",
    "git_blob_sha",
    "iter_entries",
    "run_audit",
    "sha256_bytes",
    "sha256_file",
    "main",
]

if __name__ == "__main__":
    raise SystemExit(main())
