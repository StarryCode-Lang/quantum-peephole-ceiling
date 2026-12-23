# Documentation Index

Updated: 2026-12-23 (clean snapshot, version 1.0.0).

## Start here

| Document | Role |
|---|---|
| [../README.md](../README.md) | Project overview, layout, quick start, archive tag instructions |
| [research/CURRENT_SCIENCE.md](research/CURRENT_SCIENCE.md) | **Single live scientific narrative**: valid claims and scopes, refuted routes, latest R32/E132 frontier, literature/baseline targets, and next candidate problems |
| [research/WEEKLY_PROMPT.md](research/WEEKLY_PROMPT.md) | Standing prompt for weekly / scheduled research agents |
| [research/CLEANUP_2026-12-23.md](research/CLEANUP_2026-12-23.md) | Record of the 2026-12-23 cleanup: what was removed, what was relocated, and how to recover archived files |
| [reproducibility.md](reproducibility.md) | Reproducibility guide (byte audit, tests, CSV aggregation, from-circuit replay, Docker) |
| [EXPERIMENT_HISTORY.md](EXPERIMENT_HISTORY.md) | Compact narrative evolution from E1 to the certified-landscape panels |

## Data and evidence mapping

| Document | Role |
|---|---|
| [../data/DATA_CANONICAL.md](../data/DATA_CANONICAL.md) | Authoritative `data/` layout, 35 active canonical CSVs (96,205 rows), schema guide, and frozen-provenance string caveats |
| [data_dictionary.md](data_dictionary.md) | Column-level data dictionary for canonical schemas |
| [manuscript/evidence_integration_map.md](manuscript/evidence_integration_map.md) | Maps historical `data/v*` paths and manuscript sections to retained evidence |
| [manuscript/claim_evidence_table.csv](manuscript/claim_evidence_table.csv) | Claim-by-claim evidence table (24 claims; live `data/` paths or explicit `archive:` pointers, real section numbers) |
| [../release/release_manifest.json](../release/release_manifest.json) | Machine-checked SHA-256 pins for all 285 files under `data/` |

## Manuscript and supplements

- [manuscript/manuscript.md](manuscript/manuscript.md) — main working draft (E1–E37, v12–v16 panels; formal status `NOT_READY_FOR_PAPER`, post-draft frontier cross-referenced to `CURRENT_SCIENCE.md`).
- [manuscript/appendix.md](manuscript/appendix.md) — appendices (path references updated to current snapshot or explicit archive pointers).
- [supplementary/supplementary_materials.md](supplementary/supplementary_materials.md) — supplementary notes.
- [analysis/](analysis/) and [results/](results/) — retained analysis and experiment-design notes. Historical command examples that reference `data/v...` or retired scripts describe pre-cleanup runs; their banner notes explain how to read them against tag `pre-cleanup-2026-12-23`.

## Theory and references

- [theory/README.md](theory/README.md) — status-sorted index of all 26 theory documents (active authorities vs withdrawn/superseded records kept in place for auditability).
- [theory/THEOREM_REGISTRY.md](theory/THEOREM_REGISTRY.md) — **read before citing any theorem**; namespaced IDs (`MS-*`, `FR-*`, `EX-*`, `CL-*`, `BV-*`, `DF-*`, `T-*`, `PD-*`, `LF-*`), including the `T-10′` falsification and `T-10″` conditional bound.
- [references/README.md](references/README.md) — bibliography syntheses vs dated literature-search provenance logs.

## Verification

- [verification/README.md](verification/README.md) — verification resources overview.
- [verification/cold_start_protocol.md](verification/cold_start_protocol.md) — clean-machine cold-start protocol.

## Conventions

1. **Archive pointers, never fake links.** Strings written as `` `archive:pre-cleanup-2026-12-23/<path>` ``
   denote files removed from the compact snapshot that exist in local git tag
   `pre-cleanup-2026-12-23`. They are deliberately plain inline code (not clickable Markdown links)
   so broken links never accumulate silently. To read one, run:
   `git show pre-cleanup-2026-12-23:<path>` (omitting the `archive:pre-cleanup-2026-12-23/` prefix).
2. **Historical JSON strings are frozen.** Receipts and protocols inside `data/` may
   contain strings such as `data/v13/...` in their JSON fields; those are historical
   provenance values and were intentionally not edited (byte hashes are pinned).
3. **Link hygiene is tested.** `python scripts/audit_doc_links.py` and
   `pytest tests/test_document_links.py` enforce zero dangling Markdown links across
   the entire repository.
