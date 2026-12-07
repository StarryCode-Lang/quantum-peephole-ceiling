#!/usr/bin/env bash
# W4 / CO-5: offline dependency resolution for the project wheel.
# No --no-deps acceptance.  Hash-verified wheelhouse + temporary lock + uv pip sync.
set -u
ROOT="C:/Users/Saturn/Desktop/Q-research"
ST="$ROOT/.workbuddy/state/r30"
WH="$ST/wheelhouse"
OUT="$ROOT/docs/review/science_boost/2026-12-07_w4_repro"
UV="C:/Users/Saturn/AppData/Local/Microsoft/WinGet/Packages/astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe/uv.exe"
PY="$ROOT/.venv/Scripts/python.exe"
VENV="$ST/venv_offline"
LOG="$OUT/wheel_offline.log"
TMPLOCK="$ST/requirements-offline.lock.txt"

: > "$LOG"
echo "=== uv version ===" >> "$LOG"
"$UV" --version >> "$LOG" 2>&1

echo "=== step 1: verify every wheelhouse file against requirements-lock.txt hashes ===" >> "$LOG"
"$PY" "$OUT/verify_wheelhouse.py" >> "$LOG" 2>&1
echo "verify_exit=$?" >> "$LOG"

echo "=== step 2: build temporary lock (locked closure + this project's wheel) ===" >> "$LOG"
cp "$ROOT/requirements-lock.txt" "$TMPLOCK"
{
  echo ""
  echo "# this project, installed from the hash-pinned wheel (no --no-deps)"
  echo "q_research==10.1.0 \\"
  echo "    --hash=sha256:e68c62e9ab4d474f952281f1d79ed2d716f29423c04f0fa16f8f578eee0d314c"
} >> "$TMPLOCK"
echo "lock_lines=$(wc -l < "$TMPLOCK")" >> "$LOG"

echo "=== step 3: fresh venv ===" >> "$LOG"
rm -rf "$VENV"
"$UV" venv --python "$PY" "$VENV" >> "$LOG" 2>&1
echo "venv_exit=$?" >> "$LOG"

echo "=== step 4: uv pip sync (offline, hash-required) ===" >> "$LOG"
VIRTUAL_ENV="$VENV" "$UV" pip sync "$TMPLOCK" \
  --offline --no-index --find-links "$WH" \
  --no-cache --require-hashes --no-build >> "$LOG" 2>&1
echo "sync_exit=$?" >> "$LOG"

echo "=== step 5: installed distribution count ===" >> "$LOG"
VIRTUAL_ENV="$VENV" "$UV" pip list --format=json > "$ST/installed.json" 2>> "$LOG"
echo "list_exit=$?" >> "$LOG"

echo "=== step 6: representative numerical path ===" >> "$LOG"
"$VENV/Scripts/python.exe" -c "
import numpy, scipy, pandas, qiskit, sympy
import numpy.linalg as la
a = numpy.array([[2.0,1.0],[1.0,3.0]])
print('numpy', numpy.__version__, 'eig', la.eigvalsh(a).round(6).tolist())
print('scipy', scipy.__version__)
print('pandas', pandas.__version__, pandas.DataFrame({'a':[1,2]}).sum().to_dict())
print('qiskit', qiskit.__version__)
print('sympy', sympy.__version__)
" >> "$LOG" 2>&1
echo "numeric_exit=$?" >> "$LOG"

echo "=== step 7: console script from a non-repository cwd ===" >> "$LOG"
mkdir -p "$ST/ext_cwd"
( cd "$ST/ext_cwd" && "$VENV/Scripts/qreach.exe" reproduce --help ) >> "$LOG" 2>&1
echo "qreach_help_exit=$?" >> "$LOG"
( cd "$ST/ext_cwd" && "$VENV/Scripts/qreach.exe" verify --root "$ROOT" ) >> "$LOG" 2>&1
echo "qreach_verify_exit=$?" >> "$LOG"

echo "ALLDONE" >> "$LOG"
