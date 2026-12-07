#!/usr/bin/env bash
set -u
ROOT="C:/Users/Saturn/Desktop/Q-research"
OUT="$ROOT/docs/review/science_boost/2026-12-07_w4_repro/v19_rerun"
LOG="$ROOT/docs/review/science_boost/2026-12-07_w4_repro/v19_rerun.log"
export E117_OUTPUT_ROOT="$OUT"
PY="$ROOT/.venv/Scripts/python.exe"
: > "$LOG"
for ph in predict measure attest summarise; do
  echo "=== phase $ph ===" >> "$LOG"
  "$PY" "$ROOT/scripts/e117_oos_effect_prediction.py" --phase "$ph" >> "$LOG" 2>&1
  echo "=== phase $ph exit=$? ===" >> "$LOG"
done
echo "ALLDONE" >> "$LOG"
