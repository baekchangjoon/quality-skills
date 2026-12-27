#!/usr/bin/env bash
# Self-test for the three load-test generators (k6-load-test, locust-load-test, jmeter-load-test).
# Runs each generator out of process with its assets/example-config.json and with a minimal
# config, then checks the script and ZIP it wrote (tests/loadtest_cases.py).
# Needs Python 3.9+ with Jinja2. Does not need k6, Locust, JMeter or Taurus, and sends no request:
# the generators run with --no-validate (or with a stand-in bzt that only records its arguments),
# and the checks are syntax and content checks on the generated files.
# Usage: bash tests/loadtest-selftest.sh        (PYTHON=/path/to/python to pick the interpreter)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
py="${PYTHON:-python3}"
if ! "$py" -c 'import jinja2' 2>/dev/null; then
  echo "loadtest-selftest: $py 에 jinja2 가 없습니다. pip install 'jinja2>=3.1.0' 후 다시 실행하세요." >&2
  exit 2
fi
if [ -n "${JUNIT_XML:-}" ]; then
  "$py" tests/unittest_junit.py "$JUNIT_XML" tests/loadtest_cases.py -v
else
  "$py" tests/loadtest_cases.py -v
fi
