#!/usr/bin/env bash
# Self-test for business-rule-coverage and response-assertion-coverage (Java 17+, Maven, Python 3).
# Uses the sample in tests/springcov-sample (sources only, never built or run).
# 1. The shared core (qualityskills.springcov.core) is identical in both skills.
# 2. business-rule-coverage in static mode and with the per-test line coverage in coverage-lines.json.
# 3. response-assertion-coverage.
# 4. Exit codes: --min-ratio not met -> 1, bad option -> 2.
# Results are compared with tests/expected/springcov-*.txt.
# Usage: bash tests/springcov-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/springcov-sample"
rules="$root/skills/business-rule-coverage"
asserts="$root/skills/response-assertion-coverage"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
status=0
[ "${1:-}" = "--update" ] && UPDATE=1

check() {  # name actual
  local expected="$root/tests/expected/$1.txt"
  if [ "${UPDATE:-}" = 1 ]; then
    cp "$2" "$expected"; echo "updated $expected"
  elif diff -u "$expected" "$2"; then
    echo "ok   $1 ($(wc -l < "$2") lines)"
  else
    echo "FAIL $1"; status=1
  fi
}

echo "== shared core is the same in both skills"
if diff -r "$rules/tool/src/main/java/qualityskills/springcov/core" "$asserts/tool/src/main/java/qualityskills/springcov/core"; then
  echo "ok   core identical"
else
  echo "FAIL core differs: copy skills/business-rule-coverage/tool/src/main/java/qualityskills/springcov/core to the other skill"; status=1
fi

summarize_rules() {
  python3 - "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
print("mode", d["mode"], "rules", s["rules"], "in_scope", s["in_scope"], "satisfied", s["satisfied"])
for r in d["rules"]:
    print(r["file"].split("/")[-1] + ":" + str(r["line"]), r["kind"], r["exception"], r["status"], r["distinguishable"],
          "visible=" + "|".join(r["visible_tokens"]), "->", r["verdict"],
          "fired=" + ",".join(x.split("#")[-1] for x in r["fired_by"]),
          "by=" + ",".join(x.split("#")[-1] for x in r["distinguished_by"] or r["status_asserted_by"]))
PY
}

echo "== business-rule-coverage, static mode"
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --out "$work/static" --quiet
summarize_rules "$work/static/rules.json" > "$work/static.txt"
check springcov-rules-static "$work/static.txt"

echo "== business-rule-coverage, coverage mode (lines json)"
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --lines-json "$sample/coverage-lines.json" --out "$work/cov" --quiet
summarize_rules "$work/cov/rules.json" > "$work/cov.txt"
check springcov-rules-coverage "$work/cov.txt"

echo "== response-assertion-coverage"
bash "$asserts/scripts/assertion-coverage.sh" --root "$sample" --out "$work/assert" --quiet
python3 - "$work/assert/assertion-coverage.json" > "$work/assert.txt" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
print("response", s["response_fields_value"], "/", s["response_fields"], "db", s["write_endpoints_read_back"], "/", s["write_endpoints"],
      "changed", s["changed_fields_verified"], "/", s["changed_fields"])
for e in d["endpoints"]:
    print(e["endpoint"], e["body_type"], " ".join(f"{k}={v}" for k, v in e["fields"].items()))
    if "db" in e:
        print("  db changes", json.dumps(e["db"]["changes"], sort_keys=True), "verified", json.dumps(e["db"]["verified"], sort_keys=True))
PY
check springcov-assertions "$work/assert.txt"

echo "== exit codes"
set +e
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --out "$work/gate" --quiet --min-ratio 0.9; c1=$?
bash "$asserts/scripts/assertion-coverage.sh" --root "$sample" --out "$work/gate2" --quiet --min-db-ratio 0.9; c2=$?
bash "$rules/scripts/rule-coverage.sh" --no-such-option > /dev/null 2>&1; c3=$?
set -e
if [ "$c1" = 1 ] && [ "$c2" = 1 ] && [ "$c3" = 2 ]; then echo "ok   exit codes (1, 1, 2)"; else echo "FAIL exit codes: $c1 $c2 $c3"; status=1; fi

exit $status
