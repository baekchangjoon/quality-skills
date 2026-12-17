#!/usr/bin/env bash
# Usage: find-candidates.sh [test-dir]   (default: src/test)
# Prints candidate lines for junit-unslop. Candidates only: read the code before judging.
# Always exits 0 when the directory exists. For a CI gate use scripts/unslop_gate.py.
set -u
dir="${1:-src/test}"
if [ ! -d "$dir" ]; then echo "error: directory not found: $dir" >&2; exit 2; fi
if command -v rg >/dev/null 2>&1; then
  search() { rg -n --no-heading -g '*Test*.java' -g '*IT.java' -e "$2" "$dir"; }
else
  search() { grep -rnE --include='*Test*.java' --include='*IT.java' -e "$2" "$dir"; }
fi
check() { echo "== [$1] $3"; search "$1" "$2" || echo "  (none)"; echo; }
check E2  'assertTrue\(true\)|assertNotNull\(new ' 'tautological assertion'
check E5  'catch \([^)]*\) *\{ *\}' 'empty catch'
check E6  'assertThrows\((Exception|Throwable|RuntimeException)\.class' 'broad assertThrows'
check E8  '@Disabled *$|@Disabled\(\)' '@Disabled without reason'
check W10 'verify\(.*any\(\).*any\(\)' 'verify with several any()'
check W12 'Strictness\.LENIENT|lenient\(\)' 'lenient stubbing'
check W13 'Thread\.sleep|LocalDate(Time)?\.now\(\)|new Random\(' 'time / randomness'
check W14 '@SpringBootTest' 'full context (check if a slice is enough)'
check W16 'setAccessible\(true\)|getDeclaredMethod' 'reflection on private members'
check I23 'System\.out\.print' 'console output'
