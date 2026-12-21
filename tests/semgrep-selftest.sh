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
  --sarif "$work/excluded.sarif") > "$work/excluded.json" 2> "$work/excluded.err"
ex_code=$?
set -e
python3 - "$work/gate.json" "$work/excluded.json" "$work/excluded.sarif" "$work/excluded.err" "$ex_code" <<'PY'
import json, sys
base = json.load(open(sys.argv[1]))
data = json.load(open(sys.argv[2]))
sarif = json.load(open(sys.argv[3]))
err = open(sys.argv[4]).read()
code = int(sys.argv[5])
excluded = {"ra-no-error-case-in-class", "ra-log-all", "ra-nosemgrep-without-reason"}
expected = [f for f in base["findings"] if f["rule"] not in excluded]
assert code == (1 if any(f["level"] == "block" for f in expected) else 0), f"unexpected exit {code}"
assert data["findings"] == expected, f"findings mismatch: got {len(data['findings'])}, expected {len(expected)}"
sarif_rules = {r["ruleId"].rsplit(".", 1)[-1] for run in sarif["runs"] for r in run["results"]}
assert not (sarif_rules & excluded), f"excluded rules leaked into SARIF: {sarif_rules & excluded}"
assert "excluded:" in err and "ra-no-error-case-in-class" in err, f"stderr missing excluded summary: {err}"
PY
echo "ok   --exclude-rule filters findings, SARIF, and logs excluded rules"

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

# 3. --exclude-rule ra-status-only works together with --assert-helpers (and actually removes a present finding)
printf "assertOrder\n" > "$work/helpers.txt"
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json \
  --assert-helpers "$work/helpers.txt" --exclude-rule ra-status-only) > "$work/status-excluded.json"
st_code=$?
set -e
python3 - "$work/gate.json" "$work/status-excluded.json" "$st_code" <<'PY'
import json, sys
base = json.load(open(sys.argv[1]))
data = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 1
assert any(f["rule"] == "ra-status-only" for f in base["findings"]), "baseline fixture must contain ra-status-only"
assert all(f["rule"] != "ra-status-only" for f in data["findings"]), "ra-status-only should be excluded"
assert len(data["findings"]) == len([f for f in base["findings"] if f["rule"] != "ra-status-only"])
PY
echo "ok   --exclude-rule ra-status-only works with --assert-helpers"

# 4. --error-level error keeps only block/error findings in JSON, github output, step summary, and SARIF
summary_file="$work/step-summary.md"
set +e
(cd "$work/repo" && GITHUB_STEP_SUMMARY="$summary_file" SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" \
  --base main --format github --error-level error --exclude-rule ra-no-error-case-in-class \
  --sarif "$work/error-only.sarif") > "$work/error-only.gh" 2> "$work/error-only.err"
err_code=$?
set -e
python3 - "$work/gate.json" "$work/error-only.gh" "$work/error-only.err" "$summary_file" "$work/error-only.sarif" "$err_code" <<'PY'
import json, sys
base = json.load(open(sys.argv[1]))
gh = open(sys.argv[2]).read().splitlines()
err = open(sys.argv[3]).read()
summary = open(sys.argv[4]).read()
sarif = json.load(open(sys.argv[5]))
assert int(sys.argv[6]) == 1
expected_blocks = [f for f in base["findings"] if f["level"] == "block"]
expected_hidden = len([f for f in base["findings"] if f["level"] != "block" and f["rule"] != "ra-no-error-case-in-class"])
assert len(gh) == len(expected_blocks), f"expected {len(expected_blocks)} ::error lines, got {len(gh)}"
assert all(line.startswith("::error ") for line in gh), f"non-error github annotation leaked: {gh}"
assert f"{expected_hidden} warnings hidden" in err, f"stderr missing hidden warning count ({expected_hidden}): {err}"
assert f"숨긴 경고 {expected_hidden}건" in summary, f"summary missing exact hidden warning phrase:\n{summary}"
assert "제외한 규칙: `ra-no-error-case-in-class`" in summary, f"summary missing excluded rule line:\n{summary}"
block_rule_ids = {f["rule"] for f in expected_blocks}
for run in sarif["runs"]:
    for res in run["results"]:
        short_id = res["ruleId"].rsplit(".", 1)[-1]
        assert short_id in block_rule_ids, f"non-block SARIF result leaked: {short_id}"
PY
echo "ok   --error-level error filters github output, step summary, stderr, and SARIF"

# 5. Excluding all blocking rules yields exit 0 (derived dynamically from baseline)
ALL_BLOCK="$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(",".join(sorted({f["rule"] for f in d["findings"] if f["level"]=="block"})))' "$work/gate.json")"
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

# 6. --scope files and --all work with --exclude-rule and --error-level error
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --scope files --format json \
  --exclude-rule ra-no-error-case-in-class --error-level error) > "$work/scope-files.json"
sf_code=$?
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --all --format json \
  --exclude-rule ra-no-error-case-in-class --error-level error) > "$work/all-mode.json"
all_code=$?
set -e
python3 - "$work/scope-files.json" "$sf_code" "$work/all-mode.json" "$all_code" <<'PY'
import json, sys
for path, code in ((sys.argv[1], int(sys.argv[2])), (sys.argv[3], int(sys.argv[4]))):
    data = json.load(open(path))
    assert code == 1 and data["findings"], f"expected blocking findings in {path}"
    assert all(f["level"] == "block" and f["rule"] != "ra-no-error-case-in-class" for f in data["findings"])
PY
echo "ok   --scope files and --all respect --exclude-rule and --error-level"

# 7. Invalid syntax and unknown (typo) rule id both exit 2
set +e
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main \
  --exclude-rule "bad rule!") >/dev/null 2>"$work/bad.err"
bad_code=$?
(cd "$work/repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main \
  --exclude-rule "ra-no-errr-case-in-class") >/dev/null 2>"$work/typo.err"
typo_code=$?
set -e
if [ "$bad_code" != "2" ]; then
  echo "FAIL expected exit 2 for invalid --exclude-rule, got $bad_code"; cat "$work/bad.err"; exit 1
fi
if [ "$typo_code" != "2" ] || ! grep -q "ra-no-errr-case-in-class" "$work/typo.err"; then
  echo "FAIL expected exit 2 for unknown --exclude-rule, got $typo_code"; cat "$work/typo.err"; exit 1
fi
echo "ok   invalid and unknown --exclude-rule exit 2"

# 8. Corrupted SARIF exits 2 through the full CLI path (tool error, not exit 1 / unhandled traceback)
cat > "$work/fake-semgrep.sh" <<'EOF'
#!/usr/bin/env bash
for arg in "$@"; do
  case "$arg" in
    --sarif-output=*)
      printf "{not-json" > "${arg#--sarif-output=}"
      ;;
  esac
done
printf '{"results":[{"check_id":"rules.ra-log-all","path":"src/test/java/api/UserApiIT.java","start":{"line":29},"end":{"line":29},"extra":{"message":"m","metadata":{"gate":"warn"}}}],"errors":[]}\n'
EOF
chmod +x "$work/fake-semgrep.sh"
set +e
(cd "$work/repo" && python3 "$skill/scripts/semgrep_gate.py" --semgrep "$work/fake-semgrep.sh" \
  --base main --exclude-rule ra-log-all --sarif "$work/broken.sarif") >/dev/null 2>"$work/broken.err"
broken_code=$?
set -e
if [ "$broken_code" != "2" ] || ! grep -q "failed to filter SARIF" "$work/broken.err"; then
  echo "FAIL expected exit 2 on broken SARIF via CLI, got $broken_code"; cat "$work/broken.err"; exit 1
fi
echo "ok   broken SARIF exits 2 via full CLI path"

# 9. Non-local --config (e.g. registry p/java) warns on stderr when skipping unknown-rule validation
set +e
(cd "$work/repo" && python3 "$skill/scripts/semgrep_gate.py" --semgrep "$work/fake-semgrep.sh" \
  --config p/java --base main --exclude-rule ra-log-all,ra-nosemgrep-without-reason) >/dev/null 2>"$work/registry.err"
reg_code=$?
set -e
if [ "$reg_code" != "0" ] || ! grep -q "skipping unknown --exclude-rule check" "$work/registry.err"; then
  echo "FAIL expected stderr warning for non-local --config, got exit $reg_code"; cat "$work/registry.err"; exit 1
fi
echo "ok   non-local --config emits stderr warning when skipping rule id check"
