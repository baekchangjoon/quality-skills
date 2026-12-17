#!/usr/bin/env bash
# Usage: find-candidates.sh [test-dir]   (default: src/test)
# Prints candidate lines for restassured-unslop. Candidates only: read the code before judging.
# Always exits 0 when the directory exists. For a CI gate use scripts/unslop_gate.py.
set -u
dir="${1:-src/test}"
if [ ! -d "$dir" ]; then echo "error: directory not found: $dir" >&2; exit 2; fi
if command -v rg >/dev/null 2>&1; then
  search() { rg -n --no-heading -g '*.java' -e "$2" "$dir"; }
else
  search() { grep -rnE --include='*.java' -e "$2" "$dir"; }
fi
check() { echo "== [$1] $3"; search "$1" "$2" || echo "  (none)"; echo; }
check E2  'notNullValue\(\)|greaterThan\(0\)' 'existence-only body check'
check E3  'statusCode\((lessThan|anyOf|not)' 'loose status code'
check E5  'asString\(\)\.contains|containsString\(' 'string contains check'
check E7  'catch \(AssertionError|@RetryingTest' 'swallowed failure / retry'
check W10 '@Order\(|static [A-Za-z<>]+ [a-zA-Z]*[Ii]d *;' 'order dependence / shared id'
check W13 'Thread\.sleep' 'fixed sleep'
check W14 'time\(lessThan' 'response time assertion'
check S19 '(Bearer |password|apiKey|secret)[^;]*"' 'possible hardcoded secret'
check S20 'log\(\)\.all\(\)' 'always-on logging'
check S21 'https?://[a-zA-Z0-9.-]+(:[0-9]+)?' 'hardcoded URL'
check S22 'relaxedHTTPSValidation' 'relaxed HTTPS'
