#!/usr/bin/env bash
# Self-test for business-rule-coverage success-rules-joern.sh (Java 17+, Maven, Python 3, unzip; downloads Joern once, 1.8 GB,
# unless JOERN_HOME is set). Uses the sample in tests/success-rules-sample (sources only, never built or run).
# 1. The rules found and their verdicts, in static mode and with the per-test lines in coverage-lines.json.
# 2. A second run finds the same, --min-ratio still decides the exit code, and the rejection result is unchanged.
# 3. Code that Joern drops without failing (a very large method, a file that does not parse) is reported and ends with 4.
# Usage: bash tests/success-rules-joern-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/success-rules-sample"
scripts="$root/skills/business-rule-coverage/scripts"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
status=0

ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; status=1; }
check() {  # name actual
  local expected="$root/tests/expected/$1.txt"
  if [ "${UPDATE:-}" = 1 ]; then cp "$2" "$expected"; echo "updated $expected"
  elif diff -u "$expected" "$2"; then ok "$1 ($(wc -l < "$2") lines)"
  else fail "$1"; fi
}
[ "${1:-}" = "--update" ] && UPDATE=1

echo "== rules and verdicts"
bash "$scripts/success-rules-joern.sh" --root "$sample" --out "$work/static" --quiet
python3 "$root/tests/success_rules_summary.py" "$work/static/success-rules.json" > "$work/static.txt"
check success-rules-joern-static "$work/static.txt"
bash "$scripts/rule-coverage.sh" --root "$sample" --success-from "$work/static/joern/candidates.json" --lines-json "$sample/coverage-lines.json" --out "$work/cov" --quiet
python3 "$root/tests/success_rules_summary.py" "$work/cov/success-rules.json" > "$work/cov.txt"
check success-rules-joern-coverage "$work/cov.txt"

echo "== second run, --min-ratio, rejection result"
code=0
bash "$scripts/success-rules-joern.sh" --root "$sample" --min-ratio 0.9 --out "$work/again" --quiet 2> /dev/null || code=$?
if [ "$code" = 1 ]; then ok "--min-ratio not met ends with 1"; else fail "--min-ratio: exit $code"; fi
if cmp "$work/static/joern/candidates.json" "$work/again/joern/candidates.json"; then ok "the second run finds the same"; else fail "two runs differ"; fi
bash "$scripts/rule-coverage.sh" --root "$sample" --out "$work/off" --quiet
if cmp "$work/off/rules.json" "$work/static/rules.json" && cmp "$work/off/report.md" "$work/static/report.md" && [ ! -e "$work/off/success-rules.json" ]; then
  ok "rejection result unchanged, no success files without Joern"
else fail "rejection result changed"; fi

echo "== code that Joern drops"
python3 "$root/tests/make_large_service.py" "$work/large"
echo 'package large; class Broken { void half( {' > "$work/large/flat/src/main/java/large/Broken.java"
code=0
bash "$scripts/success-rules-joern.sh" --root "$work/large/flat" --out "$work/dropped" --quiet 2> "$work/dropped.err" || code=$?
if [ "$code" = 4 ]; then ok "ends with 4"; else fail "exit $code, expected 4"; cat "$work/dropped.err"; fi
if grep -q 'WARNING not read to the end: src/main/java/large/BigService.java large.BigService#run: ' "$work/dropped.err" \
    && grep -q 'WARNING not read to the end: src/main/java/large/Broken.java: file missing' "$work/dropped.err" \
    && grep -q '끝까지 읽지 못한 곳이 2군데' "$work/dropped/success-report.md"; then ok "the large method and the broken file are reported"; else fail "dropped code was not reported"; cat "$work/dropped.err"; fi

echo "== wrong use"
code=0; bash "$scripts/success-rules-joern.sh" --root "$work/nowhere" > /dev/null 2>&1 || code=$?
code2=0; JOERN_HOME="$work" bash "$scripts/success-rules-joern.sh" --root "$sample" --out "$work/x" > /dev/null 2>&1 || code2=$?
code3=0; bash "$scripts/rule-coverage.sh" --root "$sample" --success-from "$work/none.json" --out "$work/x" > /dev/null 2>&1 || code3=$?
if [ "$code $code2 $code3" = "2 2 2" ]; then ok "exit codes (2, 2, 2)"; else fail "exit codes: $code $code2 $code3"; fi

exit $status
