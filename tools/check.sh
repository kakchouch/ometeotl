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
RUFF_MAX_FINDINGS=155 # 2026-11-14: 87 E501, 34 F401, 31 I001, 3 F841
BLACK_MAX_FILES=6     # 2026-11-14: files Black would still reformat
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

# --- 3. Pylint (same scope and threshold as CI) ------------------------------
step "pylint"
# shellcheck disable=SC2046 # word splitting of the file list is intended
pylint_out=$("$PY" -m pylint $(git ls-files '*.py' | grep -v '^examples/') \
  --recursive=y --fail-under="$PYLINT_FAIL_UNDER" --score=y 2>&1)
pylint_rc=$?
pylint_score=$(printf '%s\n' "$pylint_out" | grep -E 'rated at')
echo "${pylint_score:-no score line produced}"
if [ -z "$pylint_score" ]; then
  failed+=("pylint: no score produced (crash?) — rerun pylint to see output")
elif [ "$pylint_rc" -ne 0 ]; then
  failed+=("pylint: score below $PYLINT_FAIL_UNDER")
fi

# --- 4. Pytest --------------------------------------------------------------
step "pytest"
pytest_out=$("$PY" -m pytest -o addopts="-ra --import-mode=importlib" 2>&1)
pytest_rc=$?
printf '%s\n' "$pytest_out" | tail -n 1
if [ "$pytest_rc" -ne 0 ]; then
  printf '%s\n' "$pytest_out" | grep -E '^(FAILED|ERROR)' | head -n 20
  failed+=("pytest")
fi

# --- 5. Layer boundaries (see CLAUDE.md "Boundary checks") -------------------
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
chk "yaml outside io/validation.syntactic" \
  'grep -rlE "^\s*(import|from) yaml" src | grep -vE "ometeotl_core[/\\\\](io[/\\\\](exporters|importers)|validation[/\\\\]syntactic)\.py"'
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
