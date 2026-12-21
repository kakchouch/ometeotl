#!/usr/bin/env bash
# ============================================================
# tools/check.sh — single control command for ometeotl.
#
# Runs: Black (format), ruff (lint), pylint (CI parity), pytest,
# and the layer-boundary checks described in CLAUDE.md.
# Every step runs even if a previous one fails; the script exits
# non-zero if any step fails.
#
# Usage (from anywhere):  bash tools/check.sh
# ============================================================

set -u

cd "$(dirname "$0")/.." || exit 2

# --- Ratchet ceilings -------------------------------------------------------
# Findings may only go DOWN. After a cleanup, lower these numbers in the same
# change. Raising them requires an explicit decision from the developer.
RUFF_MAX_FINDINGS=73 # 2026-11-14: all of them E501 (line too long); 79 -> 78 -> 77 on 2026-12-06 -> 76 on 2026-12-13 -> 75 on 2026-12-21 -> 73 on 2026-12-21 (MinimalModelRegistry removed)
RUFF_MAX_OTHER=0     # 2026-11-14: every enabled rule except E501 is at zero
BLACK_MAX_FILES=0    # 2026-11-14: src and tests are fully Black-formatted
PYLINT_FAIL_UNDER=8.5 # must match .github/workflows/pylint.yml

# --- Interpreter ------------------------------------------------------------
if [ -x venv/Scripts/python.exe ]; then
  PY=venv/Scripts/python.exe
elif [ -x venv/bin/python ]; then
  PY=venv/bin/python
else
  PY=python
fi

# Without this, pylint crashes silently on Windows consoles (exit 1, no score).
export PYTHONIOENCODING=utf-8

failed=()

step() {
  printf '\n=== %s ===\n' "$1"
}

# --- 1. Black ---------------------------------------------------------------
step "black"
black_files=$("$PY" -m black --check src tests 2>&1 | grep -c '^would reformat')
echo "files to reformat: $black_files (ceiling $BLACK_MAX_FILES)"
if [ "$black_files" -gt "$BLACK_MAX_FILES" ]; then
  failed+=("black: $black_files > $BLACK_MAX_FILES — run: $PY -m black src tests")
fi

# --- 2. Ruff ----------------------------------------------------------------
step "ruff"
ruff_findings=$("$PY" -m ruff check src tests --output-format=concise --quiet |
  grep -c .)
"$PY" -m ruff check src tests --statistics --quiet
echo "findings: $ruff_findings (ceiling $RUFF_MAX_FINDINGS)"
if [ "$ruff_findings" -gt "$RUFF_MAX_FINDINGS" ]; then
  failed+=("ruff: $ruff_findings > $RUFF_MAX_FINDINGS")
fi
# A separate ceiling for everything but E501: a new unused variable or import
# must not hide behind a long line that happened to be fixed in the same change.
ruff_other=$("$PY" -m ruff check src tests --ignore E501 --output-format=concise \
  --quiet | grep -c .)
echo "findings other than E501: $ruff_other (ceiling $RUFF_MAX_OTHER)"
if [ "$ruff_other" -gt "$RUFF_MAX_OTHER" ]; then
  failed+=("ruff: $ruff_other finding(s) other than E501 > $RUFF_MAX_OTHER")
fi

# --- 3. Pylint (same scope and threshold as CI) ------------------------------
step "pylint"
# CI lints the committed tree. Locally that means the files as they will be
# once the work is committed: new files not yet added are included, and files
# deleted but not yet staged are skipped (pylint scores 0.00 on a missing one).
pylint_files=$(git ls-files --cached --others --exclude-standard '*.py' |
  grep -v '^examples/' | while IFS= read -r file; do
  [ -f "$file" ] && printf '%s\n' "$file"
done)
# shellcheck disable=SC2086 # word splitting of the file list is intended
pylint_out=$("$PY" -m pylint $pylint_files \
  --recursive=y --fail-under="$PYLINT_FAIL_UNDER" --score=y 2>&1)
pylint_rc=$?
pylint_score=$(printf '%s\n' "$pylint_out" | grep -E 'rated at')
echo "${pylint_score:-no score line produced}"
if [ -z "$pylint_score" ]; then
  failed+=("pylint: no score produced (crash?) — rerun pylint to see output")
elif printf '%s\n' "$pylint_out" | grep -qE ': F[0-9]{4}: '; then
  failed+=("pylint: fatal error — $(printf '%s\n' "$pylint_out" | grep -E ': F[0-9]{4}: ' | head -n 1)")
elif [ "$pylint_rc" -ne 0 ]; then
  failed+=("pylint: score below $PYLINT_FAIL_UNDER")
fi

# --- 4. Optional extras -------------------------------------------------------
# tests/ometeotl_adapters/*/conftest.py leaves an adapter's tests uncollected
# when its library is missing, so a plain pytest run reports OK without having
# run them. The control command must not: it fails here instead, loudly.
step "optional extras"
if "$PY" -c "import shapely" >/dev/null 2>&1; then
  echo "shapely importable: the spatial_shapely adapter tests run"
else
  echo "Shapely is not importable: the spatial_shapely adapter tests would be skipped."
  failed+=("shapely missing, adapter tests not run — install: $PY -m pip install -e \".[dev,spatial,networks]\"")
fi
if "$PY" -c "import networkx" >/dev/null 2>&1; then
  echo "networkx importable: the networks_networkx adapter tests run"
else
  echo "NetworkX is not importable: the networks_networkx adapter tests would be skipped."
  failed+=("networkx missing, adapter tests not run — install: $PY -m pip install -e \".[dev,spatial,networks]\"")
fi
if "$PY" -c "import pytest_timeout" >/dev/null 2>&1; then
  echo "pytest-timeout importable: a test caught in an infinite loop fails"
else
  echo "pytest-timeout is not importable: the timeout option would be ignored and a looping test would hang."
  failed+=("pytest-timeout missing, tests run without a time limit — install: $PY -m pip install -e \".[dev,spatial,networks]\"")
fi

# --- 5. Pytest --------------------------------------------------------------
step "pytest"
pytest_out=$("$PY" -m pytest -o addopts="-ra --import-mode=importlib" 2>&1)
pytest_rc=$?
printf '%s\n' "$pytest_out" | tail -n 1
if [ "$pytest_rc" -ne 0 ]; then
  printf '%s\n' "$pytest_out" | grep -E '^(FAILED|ERROR)' | head -n 20
  failed+=("pytest")
fi

# --- 6. Layer boundaries (see CLAUDE.md "Boundary checks") -------------------
step "boundaries"
boundary_failed=0
chk() {
  local out
  out=$(eval "$2")
  if [ -n "$out" ]; then
    echo "BOUNDARY VIOLATION: $1"
    echo "$out"
    boundary_failed=1
  fi
}
chk "core imports foundations/adapters" \
  'grep -rnE "^\s*(from|import) ometeotl_(foundations|adapters)" src/ometeotl_core'
chk "foundations imports adapters" \
  'grep -rnE "^\s*(from|import) ometeotl_adapters" src/ometeotl_foundations'
chk "src imports examples/local_lab/tests" \
  'grep -rnE "^\s*(from|import) (examples|local_lab|tests)\b" src'
chk "third-party lib outside adapters" \
  'grep -rnE "^\s*(from|import) (shapely|networkx|numpy|pydantic|simpy)\b" src/ometeotl_core src/ometeotl_foundations'
chk "third-party lib outside its own adapter subpackage" \
  'for pair in shapely:spatial_shapely networkx:networks_networkx \
      numpy:stochastic_numpy pydantic:io_pydantic simpy:temporal_simpy; do
     grep -rnE "^\s*(from|import) ${pair%%:*}\b" src/ometeotl_adapters |
       grep -vE "src/ometeotl_adapters[/\\\\]${pair#*:}[/\\\\]"
   done'
chk "yaml outside io.exporters/validation.syntactic" \
  'grep -rlE "^\s*(import|from) yaml" src | grep -vE "ometeotl_core[/\\\\](io[/\\\\]exporters|validation[/\\\\]syntactic)\.py"'
chk "third-party text parsed outside the safe parser" \
  'grep -rnE "yaml\.(safe_load|load|load_all|unsafe_load|full_load)\(|json\.loads?\(" src | grep -vE "ometeotl_core[/\\\\]validation[/\\\\]syntactic\.py"'
chk "module-level outward import in model" \
  'grep -rnE "^(from|import) ometeotl_core\.(generation|io|validation|game|generic)|^from \.\.(generation|io|validation|game|generic)" src/ometeotl_core/model'
chk "LLM provider named in src" \
  'grep -rniE "openai|anthropic|gemini|mistral|ollama" src'
chk "filesystem access outside core/io" \
  'grep -rnE "\bopen\(|\bPath\(" src | grep -vE "src[/\\\\]ometeotl_core[/\\\\]io[/\\\\]"'
if [ "$boundary_failed" -eq 0 ]; then
  echo "all boundary checks passed"
else
  failed+=("boundaries")
fi

# --- Summary ----------------------------------------------------------------
printf '\n=== summary ===\n'
if [ "${#failed[@]}" -eq 0 ]; then
  echo "OK — all checks passed"
  exit 0
fi
for f in "${failed[@]}"; do
  echo "FAILED: $f"
done
exit 1
