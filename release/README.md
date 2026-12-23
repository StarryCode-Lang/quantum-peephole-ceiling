# Release manifest

`release_manifest.json` (`schema_version = "q-research-release-v1"`,
`release_id = "q-research-clean-snapshot-2026-12-23"`) is the single machine-checked
manifest for this clean snapshot. It pins all **35 active canonical result CSVs**
(`data/canonical/`, **96,205** data rows) and all **250** other retained files under
`data/` (**285 pinned files** total). Only `data/DATA_CANONICAL.md` (this layout's
prose guide) is intentionally not pinned.

- Check pinned bytes: `.venv/Scripts/python.exe -m src.cli verify --root .` (or `qreach verify`).
- Check manifest currency: `.venv/Scripts/python.exe scripts/generate_release_manifest.py --check`.
- Schema, provenance and scope guide: `../data/DATA_CANONICAL.md`.
- Historical release manifests and readiness verdicts (including the formal v16 `NOT_READY_FOR_PAPER` verdict and the retired 35,043-entry chain) are archived under local tag `pre-cleanup-2026-12-23` (`git ls-tree -r --name-only pre-cleanup-2026-12-23 release/` to list exact archived filenames, then `git show pre-cleanup-2026-12-23:<path>` to read them).
