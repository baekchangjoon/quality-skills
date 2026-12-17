#!/usr/bin/env bash
# Self-test for the deterministic unslop gates (no PMD, no network).
# Builds a throwaway git repo from tests/fixtures (tests/make-fixture-repo.sh),
# runs each skill's gate against the base, and compares the findings with tests/expected/.
# Usage: bash tests/selftest.sh [--update]   (--update rewrites the expected files)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

bash "$root/tests/make-fixture-repo.sh" "$work/repo"

failed=0
for skill in junit-unslop restassured-unslop; do
  scripts="$root/skills/$skill/scripts"
  set +e
  (cd "$work/repo" && python3 "$scripts/unslop_gate.py" --rules "$scripts/rules.tsv" --base main --format json) > "$work/$skill.json"
  code=$?
  set -e
  actual="$work/$skill.actual"
  python3 -c '
import json, sys
data = json.load(open(sys.argv[1]))
print("exit", sys.argv[2])
for item in data["findings"]:
    print(item["level"], item["id"], item["file"] + ":" + str(item["line"]))
' "$work/$skill.json" "$code" > "$actual"
  expected="$root/tests/expected/$skill.txt"
  if [ "${1:-}" = "--update" ]; then
    mkdir -p "$root/tests/expected" && cp "$actual" "$expected"
    echo "updated $expected"
  elif diff -u "$expected" "$actual"; then
    echo "ok   $skill ($(($(wc -l < "$actual") - 1)) findings, exit $code)"
  else
    echo "FAIL $skill"; failed=1
  fi
done
exit "$failed"
