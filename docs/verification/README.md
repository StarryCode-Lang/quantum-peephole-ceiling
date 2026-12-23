# Verification Resources

| File | Purpose |
|---|---|
| [cold_start_protocol.md](cold_start_protocol.md) | Clean cold-start protocol for a new machine or fresh clone: dependency sync, byte-manifest check, test suite, offline data reproduction, and from-circuit replay. |
| [fidelity_fallback_calibration.csv](fidelity_fallback_calibration.csv) / [fidelity_fallback_calibration.json](fidelity_fallback_calibration.json) | Calibration records for the optimizer fidelity-fallback threshold (`src/optimisation/base.py`). These files record historical workstation parameters and do not replace unit tests. |

Primary verification entry points (from repository root):

```bash
.venv/Scripts/python.exe -m src.cli verify --root .
.venv/Scripts/python.exe scripts/generate_release_manifest.py --check
.venv/Scripts/python.exe -m pytest tests/ -q -n 2 --dist loadfile
```
