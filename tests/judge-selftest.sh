#!/usr/bin/env bash
# Self-test for skills/claim-mutation-judge/scripts/judge_report.py (no model, no network).
# Runs the script out of process against a copy of tests/judge-fixtures/repo and checks
# its exit code and output (tests/judge_e2e_cases.py, one case per acceptance test).
# Usage: bash tests/judge-selftest.sh [--update]   (--update rewrites tests/expected/claim-mutation-judge-report.md)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
JUDGE_UPDATE_EXPECTED="${1:-}" python3 tests/judge_e2e_cases.py -v
