#!/usr/bin/env bash
# Self-test for openapi-contract-filter (needs Java 21+ and Maven; downloads Maven deps).
# Copies the skill's extension into tests/openapi-sample, starts the stub server, and checks:
#   good stub -> tests pass, calls validated, report exit 0
#   bad stub  -> the status+name test still passes its own assertions, but the filter
#                fails it, and the report counts one contract violation (exit 1)
#   no spec   -> report fails because nothing was validated
# Usage: bash tests/openapi-selftest.sh [extra maven args, e.g. -Pra7]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
skill="$root/skills/openapi-contract-filter"
work="$(mktemp -d)"
port="${STUB_PORT:-18081}"
stub_pid=""
cleanup() { [ -n "$stub_pid" ] && kill "$stub_pid" 2>/dev/null || true; rm -rf "$work"; }
trap cleanup EXIT

cp -r "$root/tests/openapi-sample/." "$work/"
mkdir -p "$work/src/test/java/contract" "$work/src/test/resources"
cp "$skill/assets/java/contract/"*.java "$work/src/test/java/contract/"
cp -r "$skill/assets/resources/." "$work/src/test/resources/"
cd "$work"
mvn -B -ntp -q "$@" test-compile

run_case() {  # name, stub mode (or "none"), expected report exit, extra mvn args...
  local name="$1" mode="$2" want="$3"; shift 3
  rm -rf target/contract-validation target/surefire-reports
  if [ "$mode" != none ]; then
    python3 stub_server.py "$port" "$mode" & stub_pid=$!
    bash "$skill/scripts/wait-for-url.sh" "http://127.0.0.1:$port/health" 30 > /dev/null
  fi
  set +e
  mvn -B -ntp -q verify -Dapi.baseUrl="http://127.0.0.1:$port" "$@" > "$work/$name.log" 2>&1
  local test_exit=$?
  python3 "$skill/scripts/contract_report.py" --test-exit "$test_exit" > "$work/$name.report" 2>&1
  local got=$?
  set -e
  if [ -n "$stub_pid" ]; then kill "$stub_pid"; wait "$stub_pid" 2>/dev/null || true; stub_pid=""; fi
  sed 's/^/  /' "$work/$name.report"
  if [ "$got" != "$want" ]; then
    echo "FAIL $name: report exit $got, want $want"; tail -40 "$work/$name.log"; exit 1
  fi
  echo "ok   $name (test exit $test_exit, report exit $got)"
}

run_case good good 0 -Dcontract.spec=openapi.yaml "$@"
grep -q "^OK	GET	/users/1	200" target/contract-validation/interactions.tsv
grep -q "^SKIPPED	GET	/debug/info" target/contract-validation/interactions.tsv

run_case bad bad 1 -Dcontract.spec=openapi.yaml "$@"
grep -q "^VIOLATION	GET	/users/1	-	UserApiTest#getUser()	.*validation.response.body.schema" \
  target/contract-validation/interactions.tsv
grep -q "계약 위반 1건" "$work/bad.report"

run_case nospec good 1 "$@"
grep -q "검증된 호출이 0건" "$work/nospec.report"
echo "openapi-contract-filter self-test passed"
