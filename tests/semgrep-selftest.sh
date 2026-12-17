#!/usr/bin/env bash
# Self-test for restassured-semgrep (needs semgrep on PATH or SEMGREP_BIN; no network).
# 1. semgrep --test: every rule against its annotated cases in rules/restassured.java.
# 2. The PR gate on the fixture repo (tests/make-fixture-repo.sh), compared with
#    tests/expected/restassured-semgrep.txt.
# Usage: bash tests/semgrep-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
skill="$root/skills/restassured-semgrep"
semgrep="${SEMGREP_BIN:-semgrep}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "== rule unit tests"
"$semgrep" --test --metrics=off --disable-version-check "$skill/rules/"

echo "== PR gate on fixtures"
bash "$root/tests/make-fixture-repo.sh" "$work/repo"
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --sarif "$work/out.sarif") > "$work/gate.json"
code=$?
set -e
actual="$work/actual.txt"
python3 -c '
import json, sys
data = json.load(open(sys.argv[1]))
print("exit", sys.argv[2])
for item in data["findings"]:
    print(item["level"], item["rule"], item["file"] + ":" + str(item["line"]))
' "$work/gate.json" "$code" > "$actual"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["runs"][0]["tool"]["driver"]["name"].lower().startswith("semgrep"), "bad SARIF"' "$work/out.sarif"
expected="$root/tests/expected/restassured-semgrep.txt"
if [ "${1:-}" = "--update" ]; then
  cp "$actual" "$expected"; echo "updated $expected"
elif diff -u "$expected" "$actual"; then
  echo "ok   restassured-semgrep ($(($(wc -l < "$actual") - 1)) findings, exit $code)"
else
  echo "FAIL restassured-semgrep"; exit 1
fi
