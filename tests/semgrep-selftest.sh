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

echo "== --exclude-rule and --error-level options"
# 1. --exclude-rule (short, comma-separated, full dotted id, and python-side nosemgrep rule) + SARIF sync
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --exclude-rule "ra-no-error-case-in-class,skills.restassured-semgrep.rules.ra-log-all" \
  --exclude-rule ra-nosemgrep-without-reason \
  --sarif "$work/excluded.sarif") > "$work/excluded.json"
ex_code=$?
set -e
python3 - "$work/excluded.json" "$work/excluded.sarif" "$ex_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
code = int(sys.argv[3])
assert code == 1, f"expected exit 1, got {code}"
rules = {f["rule"] for f in data["findings"]}
excluded = {"ra-no-error-case-in-class", "ra-log-all", "ra-nosemgrep-without-reason"}
assert not (rules & excluded), f"excluded rules leaked into findings: {rules & excluded}"
assert len(data["findings"]) == 10, f"expected 10 findings, got {len(data['findings'])}"
sarif_rules = {r["ruleId"].rsplit(".", 1)[-1] for run in sarif["runs"] for r in run["results"]}
assert not (sarif_rules & excluded), f"excluded rules leaked into SARIF: {sarif_rules & excluded}"
PY
echo "ok   --exclude-rule filters findings and SARIF"

# 2. --exclude-rule "" (empty string, as passed by workflow defaults) matches baseline
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --exclude-rule "" --error-level warn) > "$work/empty-exclude.json"
empty_code=$?
set -e
python3 - "$work/gate.json" "$work/empty-exclude.json" "$code" "$empty_code" <<'PY'
import json, sys
assert sys.argv[3] == sys.argv[4], f"exit mismatch: {sys.argv[3]} vs {sys.argv[4]}"
assert json.load(open(sys.argv[1])) == json.load(open(sys.argv[2])), "empty --exclude-rule changed output"
PY
echo "ok   empty --exclude-rule and --error-level warn match baseline"

# 3. --exclude-rule ra-status-only works together with --assert-helpers
printf "assertOrder\n" > "$work/helpers.txt"
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --assert-helpers "$work/helpers.txt" --exclude-rule ra-status-only) > "$work/status-excluded.json"
st_code=$?
set -e
python3 - "$work/status-excluded.json" "$st_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert int(sys.argv[2]) == 1
assert all(f["rule"] != "ra-status-only" for f in data["findings"]), "ra-status-only should be excluded"
PY
echo "ok   --exclude-rule ra-status-only works with --assert-helpers"

# 4. --error-level error keeps only block/error findings in JSON and SARIF
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --error-level error --sarif "$work/error-only.sarif") > "$work/error-only.json"
err_code=$?
set -e
python3 - "$work/error-only.json" "$work/error-only.sarif" "$err_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 1
assert data["findings"], "expected blocking findings"
assert all(f["level"] == "block" for f in data["findings"]), f"non-block findings leaked: {data['findings']}"
assert len(data["findings"]) == 6, f"expected 6 blocking findings, got {len(data['findings'])}"
for run in sarif["runs"]:
    rule_levels = {r["id"]: r.get("defaultConfiguration", {}).get("level") for r in run["tool"]["driver"]["rules"]}
    for res in run["results"]:
        lvl = res.get("level") or rule_levels.get(res["ruleId"])
        assert lvl == "error", f"non-error SARIF result leaked: {res['ruleId']} ({lvl})"
PY
echo "ok   --error-level error filters out warnings in JSON and SARIF"

# 5. Excluding all blocking rules yields exit 0 (and 0 findings with --error-level error)
ALL_BLOCK="ra-nosemgrep-without-reason,ra-loose-status-code,ra-then-without-assertion,ra-swallowed-assertion-error,ra-hardcoded-bearer-token"
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --exclude-rule "$ALL_BLOCK" --error-level error --sarif "$work/zero.sarif") > "$work/zero.json"
zero_code=$?
set -e
python3 - "$work/zero.json" "$work/zero.sarif" "$zero_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 0, f"expected exit 0, got {sys.argv[3]}"
assert data["findings"] == [] and data["blocking"] == 0
assert all(len(run["results"]) == 0 for run in sarif["runs"])
PY
echo "ok   excluding all blocking rules exits 0"

# 6. Invalid rule id exits 2
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main \
  --exclude-rule "bad rule!") >/dev/null 2>"$work/bad.err"
bad_code=$?
set -e
if [ "$bad_code" != "2" ]; then
  echo "FAIL expected exit 2 for invalid --exclude-rule, got $bad_code"; cat "$work/bad.err"; exit 1
fi
echo "ok   invalid --exclude-rule exits 2"
