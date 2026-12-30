#!/usr/bin/env bash
# Self-test for business-rule-coverage --success-rules (Java 17+, Maven, Python 3).
# Uses the sample in tests/success-rules-sample (sources only, never built or run).
# 1. The rules found and their verdicts, in static mode and with the per-test lines in coverage-lines.json.
# 2. Without the option nothing changes: same report.md and rules.json, no success files.
# 3. The number never decides the exit code, not even with --min-ratio.
# 4. Very large code ends (1000 ifs, 1000 nested ifs, a 3000-part string), and a method over the limit is reported.
# Usage: bash tests/success-rules-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/success-rules-sample"
run="$root/skills/business-rule-coverage/scripts/rule-coverage.sh"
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
bash "$run" --root "$sample" --success-rules --out "$work/static" --quiet
python3 "$root/tests/success_rules_summary.py" "$work/static/success-rules.json" > "$work/static.txt"
check success-rules-javaparser-static "$work/static.txt"
bash "$run" --root "$sample" --success-rules --lines-json "$sample/coverage-lines.json" --out "$work/cov" --quiet
python3 "$root/tests/success_rules_summary.py" "$work/cov/success-rules.json" > "$work/cov.txt"
check success-rules-javaparser-coverage "$work/cov.txt"

echo "== off by default, and the rejection result is the same with it"
bash "$run" --root "$sample" --out "$work/off" --quiet
if [ ! -e "$work/off/success-rules.json" ] && [ ! -e "$work/off/success-report.md" ]; then ok "no success files without the option"; else fail "success files without the option"; fi
if cmp "$work/off/rules.json" "$work/static/rules.json" && cmp "$work/off/report.md" "$work/static/report.md"; then ok "rules.json and report.md unchanged"; else fail "rejection result changed"; fi

echo "== exit codes"
gate="$root/tests/springcov-sample"  # half of its rejection rules are satisfied
set +e
bash "$run" --root "$sample" --success-rules --out "$work/g1" --quiet; c1=$?
bash "$run" --root "$gate" --success-rules --min-ratio 0.0 --out "$work/g2" --quiet; c2=$?
bash "$run" --root "$gate" --success-rules --min-ratio 0.9 --out "$work/g3" --quiet 2> /dev/null; c3=$?
bash "$run" --root "$sample" --success-rules --success-method-limit x > /dev/null 2>&1; c4=$?
set -e
if [ "$c1 $c2 $c3 $c4" = "0 0 1 2" ]; then ok "exit codes (0, 0, 1, 2)"; else fail "exit codes: $c1 $c2 $c3 $c4"; fi

echo "== large code"
python3 "$root/tests/make_large_service.py" "$work/large"
for shape in flat nested concat; do
  if bash "$run" --root "$work/large/$shape" --success-rules --out "$work/large/$shape/out" --quiet; then
    count="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["summary"]["rules"], d["summary"]["skipped"])' "$work/large/$shape/out/success-rules.json")"
    case "$shape" in concat) want="60 0" ;; *) want="1000 0" ;; esac
    if [ "$count" = "$want" ]; then ok "$shape: rules and skipped $count"; else fail "$shape: $count, expected $want"; fi
  else fail "$shape: the tool stopped"; fi
done
bash "$run" --root "$work/large/flat" --success-rules --success-method-limit 1000 --out "$work/limited" --quiet 2> "$work/limited.err"
if grep -q 'WARNING not read to the end: src/main/java/large/BigService.java large.BigService#run: method too large' "$work/limited.err" \
    && grep -q '끝까지 읽지 못한 곳이 1군데' "$work/limited/success-report.md"; then ok "a method over the limit is reported"; else fail "a skipped method was not reported"; fi

exit $status
