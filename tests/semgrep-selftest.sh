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

echo "== Python unit tests (semgrep_gate.py)"
python3 -m unittest discover -s "$root/tests" -p "test_*.py" -v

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

echo "== hardening regression tests (rename, non-ASCII, dash, escaping, SARIF parity, parse/rethrow policy, chunking)"
# 10. Rename PR: pure move (R100) has 0 added lines; rename + 1 added line flags only the new line
rename_repo="$work/rename-repo"
mkdir -p "$rename_repo/src/test/java/oldpkg"
cat > "$rename_repo/src/test/java/oldpkg/MoveApiIT.java" <<'EOF'
package oldpkg;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class MoveApiIT {
    @Test
    void legacy() {
        given().when().delete("/users/1").then();
    }
}
EOF
(
  cd "$rename_repo"
  git init -q -b main
  git config user.email t@e.com
  git config user.name t
  git config core.quotepath true
  git add .
  git commit -q -m base
  git checkout -q -b pr
  mkdir -p src/test/java/newpkg
  git mv src/test/java/oldpkg/MoveApiIT.java src/test/java/newpkg/MoveApiIT.java
  git commit -q -m "pure rename"
)
set +e
(cd "$rename_repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json) > "$work/rename-pure.json"
rp_code=$?
set -e
python3 - "$work/rename-pure.json" "$rp_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert int(sys.argv[2]) == 0, f"pure rename should exit 0, got {sys.argv[2]}: {data}"
assert data["findings"] == [], f"pure rename should have 0 findings, got {data['findings']}"
PY
# Now add 1 new bad line on top of the renamed file: only that new line must be reported
python3 - "$rename_repo/src/test/java/newpkg/MoveApiIT.java" <<'PY'
import sys
p = sys.argv[1]
text = open(p, encoding="utf-8").read()
head, tail = text.rsplit("}\n", 1)
text = head + "    @Test void added() { given().when().get(\"/x\").then().statusCode(lessThan(500)); }\n}\n" + tail
open(p, "w", encoding="utf-8").write(text)
PY
(cd "$rename_repo" && git add . && git commit -q -m "add one line after rename")
set +e
(cd "$rename_repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json) > "$work/rename-mod.json"
rm_code=$?
set -e
python3 - "$work/rename-mod.json" "$rm_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert int(sys.argv[2]) == 1, f"expected exit 1, got {sys.argv[2]}"
rules = [f["rule"] for f in data["findings"]]
assert "ra-loose-status-code" in rules, f"expected new line finding, got {rules}"
assert "ra-then-without-assertion" not in rules, f"legacy moved line leaked into PR diff: {data['findings']}"
PY
echo "ok   rename PR checks only newly added lines"

# 11 & 12. Non-ASCII Korean path (with core.quotepath=true) and leading-dash filename
(
  cd "$rename_repo"
  git checkout -q -b unicode-dash main
  cat > "src/test/java/oldpkg/주문ApiIT.java" <<'EOF'
package oldpkg;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class 주문ApiIT {
    @Test void bad() { given().when().delete("/orders/1").then(); }
}
EOF
  cat > "-DashApiIT.java" <<'EOF'
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class DashApiIT {
    @Test void bad() { given().when().delete("/dash/1").then(); }
}
EOF
  git add -- "src/test/java/oldpkg/주문ApiIT.java" "-DashApiIT.java"
  git commit -q -m "add non-ascii and leading-dash files"
)
set +e
(cd "$rename_repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json) > "$work/unicode-pr.json"
up_code=$?
(cd "$rename_repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --all --format json) > "$work/unicode-all.json"
ua_code=$?
set -e
python3 - "$work/unicode-pr.json" "$up_code" "$work/unicode-all.json" "$ua_code" <<'PY'
import json, sys
pr = json.load(open(sys.argv[1]))
al = json.load(open(sys.argv[3]))
assert int(sys.argv[2]) == 1 and int(sys.argv[4]) == 1
for label, data in (("pr", pr), ("all", al)):
    files = set(data["files"])
    assert "src/test/java/oldpkg/주문ApiIT.java" in files, f"{label} missed Korean path: {files}"
    assert "-DashApiIT.java" in files, f"{label} missed leading-dash path: {files}"
    flagged_files = {f["file"] for f in data["findings"] if f["rule"] == "ra-then-without-assertion"}
    assert "src/test/java/oldpkg/주문ApiIT.java" in flagged_files, f"{label} missed finding in Korean path"
    assert "-DashApiIT.java" in flagged_files, f"{label} missed finding in dash path"
PY
echo "ok   non-ASCII paths and leading-dash filenames scanned in PR and --all modes"

# 13. GitHub annotation property escaping (% , : in file path)
python3 - "$skill/scripts" <<'PY'
import io, contextlib, sys
sys.path.insert(0, sys.argv[1])
import semgrep_gate
buf = io.StringIO()
findings = [{"rule": "ra-log-all", "level": "warn", "smell": "S20",
             "file": "a,b:c%d/Test.java", "line": 10, "end_line": 10, "message": "m1\nm2"}]
with contextlib.redirect_stdout(buf):
    semgrep_gate.report(["a,b:c%d/Test.java"], findings, "github")
out = buf.getvalue().strip()
assert "file=a%2Cb%3Ac%25d/Test.java," in out, f"file property not escaped: {out}"
assert "::m1%0Am2" in out, f"message not escaped: {out}"
PY
echo "ok   github annotation file= property escapes %, :, ,"

# 14. SARIF matches --scope lines and includes ra-nosemgrep-without-reason
python3 - "$work/gate.json" "$work/out.sarif" <<'PY'
import json, sys
gate = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
gate_keys = sorted((f["rule"], f["file"], f["line"]) for f in gate["findings"])
sarif_keys = sorted(
    (r["ruleId"].rsplit(".", 1)[-1],
     r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
     r["locations"][0]["physicalLocation"]["region"]["startLine"])
    for run in sarif["runs"] for r in run["results"]
)
assert gate_keys == sarif_keys, f"SARIF != gate findings:\ngate:  {gate_keys}\nsarif: {sarif_keys}"
assert any(k[0] == "ra-nosemgrep-without-reason" for k in sarif_keys), "ra-nosemgrep-without-reason missing from SARIF"
driver_ids = {r["id"].rsplit(".", 1)[-1] for run in sarif["runs"] for r in run["tool"]["driver"]["rules"]}
assert "ra-nosemgrep-without-reason" in driver_ids, "ra-nosemgrep-without-reason missing from SARIF driver.rules"
PY
echo "ok   SARIF matches --scope lines and includes ra-nosemgrep-without-reason"

# 15. Parse warning visibility & --on-parse-error {warn,fail}
cat > "$work/parse-warn-semgrep.sh" <<'EOF'
#!/usr/bin/env bash
printf '{"results":[],"errors":[{"level":"warn","type":"Syntax error","path":"src/test/java/api/UserApiIT.java","message":"Syntax error at line 1"}],"paths":{"skipped":[]}}\n'
EOF
chmod +x "$work/parse-warn-semgrep.sh"
pw_summary="$work/pw-summary.md"
set +e
(cd "$work/repo" && GITHUB_STEP_SUMMARY="$pw_summary" python3 "$skill/scripts/semgrep_gate.py" \
  --semgrep "$work/parse-warn-semgrep.sh" --base main --exclude-rule ra-nosemgrep-without-reason \
  --format github) > "$work/pw.out" 2> "$work/pw.err"
pw_warn_code=$?
(cd "$work/repo" && python3 "$skill/scripts/semgrep_gate.py" \
  --semgrep "$work/parse-warn-semgrep.sh" --base main --exclude-rule ra-nosemgrep-without-reason \
  --on-parse-error fail) > /dev/null 2> "$work/pw-fail.err"
pw_fail_code=$?
set -e
python3 - "$pw_warn_code" "$pw_fail_code" "$pw_summary" "$work/pw.err" "$work/pw-fail.err" <<'PY'
import sys
assert int(sys.argv[1]) == 0, f"default --on-parse-error warn should exit 0, got {sys.argv[1]}"
assert int(sys.argv[2]) == 2, f"--on-parse-error fail should exit 2, got {sys.argv[2]}"
summary = open(sys.argv[3]).read()
err = open(sys.argv[4]).read()
assert "검사 못한 파일 1개" in summary and "UserApiIT.java" in summary, f"summary missing unscanned files:\n{summary}"
assert "UserApiIT.java" in err, f"stderr missing parse warning: {err}"
PY
echo "ok   parse warnings appear in job summary and respect --on-parse-error {warn,fail}"

# 16. --on-conditional-rethrow {warn,fail}
cat > "$work/ConditionalRethrowTest.java" <<'EOF'
package sample;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class ConditionalRethrowTest {
    @Test
    void cond(boolean strict) {
        try {
            given().when().get("/users").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (strict) {
                throw e;
            }
        }
    }
    @Test
    void condMultiCatch(boolean strict) {
        try {
            given().when().get("/users").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (IllegalStateException | AssertionError e) {
            if (strict) {
                throw e;
            }
        }
    }
    @Test
    void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  -- "$work/ConditionalRethrowTest.java" > "$work/cond-warn.json"
cw_code=$?
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  --error-level error --on-conditional-rethrow fail \
  -- "$work/ConditionalRethrowTest.java" > "$work/cond-fail.json"
cf_code=$?
set -e
python3 - "$work/cond-warn.json" "$cw_code" "$work/cond-fail.json" "$cf_code" <<'PY'
import json, sys
cw = json.load(open(sys.argv[1]))
cf = json.load(open(sys.argv[3]))
assert int(sys.argv[2]) == 0, f"default --on-conditional-rethrow warn should exit 0, got {sys.argv[2]}"
cw_cond = [f for f in cw["findings"] if f["rule"] == "ra-conditional-assertion-rethrow" and f["level"] == "warn"]
assert len(cw_cond) == 2, f"expected 2 conditional rethrow warnings (single + multi-catch), got {cw}"
assert int(sys.argv[4]) == 2, f"--on-conditional-rethrow fail should exit 2, got {sys.argv[4]}"
cf_cond = [f for f in cf["findings"] if f["rule"] == "ra-conditional-assertion-rethrow"]
assert len(cf_cond) == 2, f"both conditional rethrows must remain visible even with --error-level error: {cf}"
PY
echo "ok   --on-conditional-rethrow {warn,fail} works"

# 17. run_semgrep chunking merges results and SARIF cleanly across multiple invocations
python3 - "$skill/scripts" "$skill/rules/restassured.yml" "$semgrep" "$work/repo" "$work/chunked.sarif" <<'PY'
import json, os, sys
sys.path.insert(0, sys.argv[1])
import semgrep_gate
os.chdir(sys.argv[4])
files = ["src/test/java/api/UserApiIT.java", "src/test/java/api/SuppressedApiIT.java"]
results, warnings = semgrep_gate.run_semgrep(sys.argv[3], sys.argv[2], files, sys.argv[5], max_arg_bytes=1)
assert len(results) > 0, "expected findings from chunked run"
sarif = json.load(open(sys.argv[5]))
assert len(sarif["runs"][0]["results"]) == len(results), "chunked SARIF count mismatch"
PY
echo "ok   run_semgrep chunking merges JSON and SARIF across batches"

# 18. reusable-workflows template bundle stays in sync with canonical skill files
diff -u "$skill/rules/restassured.yml" "$skill/assets/reusable-workflows/actions/restassured-semgrep/rules/restassured.yml"
diff -u "$skill/scripts/semgrep_gate.py" "$skill/assets/reusable-workflows/actions/restassured-semgrep/scripts/semgrep_gate.py"
echo "ok   reusable-workflows copies match canonical rule and gate script"

# 19 & 20. Long (250-line) multi-catch, nested braces + SLF4J {}, commented throw -> all caught as block
python3 - "$work/LongMultiCatchTest.java" <<'PY'
import sys
lines = [
    "package sample;",
    "import org.junit.jupiter.api.Test;",
    "import static io.restassured.RestAssured.given;",
    "class LongMultiCatchTest {",
    "    @Test void longSwallow() {",
    "        try {",
    '            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));',
    "        } catch (RuntimeException | AssertionError e) {",
]
for i in range(250):
    lines.append(f'            System.out.println("step {i}");')
lines += [
    "        }",
    "    }",
    "    @Test void nestedSlf4j(boolean a, boolean b) {",
    "        try {",
    '            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));',
    "        } catch (RuntimeException | AssertionError e) {",
    "            if (a) { if (b) { System.out.println(\"x {}\"); } }",
    "        }",
    "    }",
    "    @Test void commentedThrow() {",
    "        try {",
    '            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));',
    "        } catch (RuntimeException | AssertionError e) {",
    "            /* old; throw e; */",
    "            System.out.println(e);",
    "        }",
    "    }",
    "    @Test void err404() {",
    '        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));',
    "    }",
    "}",
]
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(lines) + "\n")
PY
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  -- "$work/LongMultiCatchTest.java" > "$work/long-mc.json"
lmc_code=$?
set -e
python3 - "$work/long-mc.json" "$lmc_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert int(sys.argv[2]) == 1, f"expected exit 1, got {sys.argv[2]}"
swallowed = [f for f in data["findings"] if f["rule"] == "ra-swallowed-assertion-error"]
assert len(swallowed) == 3, f"expected 3 swallowed multi-catches (250-line, nested, commented), got {data['findings']}"
PY
echo "ok   250-line multi-catch, nested braces + SLF4J {}, and commented throw are blocked"

# 21. Valid multi-catch unconditional rethrows (comment before throw, {0} message, block before throw) pass cleanly
cat > "$work/ValidMultiCatchRethrowTest.java" <<'EOF'
package sample;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class ValidMultiCatchRethrowTest {
    @Test void commentBeforeThrow() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            System.out.println(e); // rethrow
            throw e;
        }
    }
    @Test void bracesInThrowMsg() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            // report then fail
            throw new AssertionError("id {0}", e);
        }
    }
    @Test void blockThenThrow(boolean v) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            if (v) { System.out.println("x {}"); }
            throw e;
        }
    }
    @Test void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  --sarif "$work/valid-mc.sarif" -- "$work/ValidMultiCatchRethrowTest.java" > "$work/valid-mc.json"
vmc_code=$?
set -e
python3 - "$work/valid-mc.json" "$work/valid-mc.sarif" "$vmc_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 0, f"valid rethrows should exit 0, got {sys.argv[3]}: {data}"
assert data["findings"] == [], f"expected 0 findings, got {data['findings']}"
assert all(len(r["results"]) == 0 for r in sarif["runs"]), f"expected 0 SARIF results, got {sarif['runs'][0]['results']}"
PY
echo "ok   valid multi-catch unconditional rethrows (comments, {0}, nested blocks) pass in JSON and SARIF"

# 22. Early return, continue, and multi-catch else-throw classified as conditional rethrow (and error level in fail mode)
cat > "$work/EarlyExitRethrowTest.java" <<'EOF'
package sample;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class EarlyExitRethrowTest {
    @Test void earlyReturn(boolean a) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (a) return;
            throw e;
        }
    }
    @Test void earlyContinue() {
        for (int n = 0; n < 3; n++) {
            try {
                given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
            } catch (AssertionError e) {
                if (n < 2) continue;
                throw e;
            }
        }
    }
    @Test void multiCatchElseThrow(boolean a) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            if (a) System.out.println(e); else throw e;
        }
    }
    @Test void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format github \
  --error-level error --on-conditional-rethrow fail --sarif "$work/early-exit.sarif" \
  -- "$work/EarlyExitRethrowTest.java" > "$work/early-exit.gh"
ee_code=$?
set -e
python3 - "$work/early-exit.gh" "$work/early-exit.sarif" "$ee_code" <<'PY'
import json, sys
gh = open(sys.argv[1]).read().splitlines()
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 2, f"expected exit 2, got {sys.argv[3]}"
assert len(gh) == 3 and all(line.startswith("::error ") for line in gh), f"expected 3 ::error annotations, got {gh}"
res = sarif["runs"][0]["results"]
assert len(res) == 3, f"expected 3 SARIF results, got {len(res)}: {res}"
assert all(r["ruleId"].rsplit(".", 1)[-1] == "ra-conditional-assertion-rethrow" and r.get("level") == "error" for r in res), res
PY
echo "ok   early return, continue, and multi-catch else-throw emit ::error and SARIF error in fail mode"

# 23. %0A filename injection prevention + real Semgrep syntax error parse warning
inj_file="$work/x%0A::warning::INJECTED.java"
cat > "$inj_file" <<'EOF'
import static io.restassured.RestAssured.given;
class Broken {
    void outer() {
        @Test void inner() { given().when().get("/a").then(); }
    }
}
EOF
inj_summary="$work/inj-summary.md"
set +e
GITHUB_STEP_SUMMARY="$inj_summary" SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" \
  --format github --on-parse-error fail -- "$inj_file" > "$work/inj.out" 2> "$work/inj.err"
inj_code=$?
set -e
python3 - "$inj_code" "$work/inj.err" "$inj_summary" <<'PY'
import sys
assert int(sys.argv[1]) == 2, f"real parse error with --on-parse-error fail should exit 2, got {sys.argv[1]}"
err = open(sys.argv[2]).read()
summary = open(sys.argv[3]).read()
assert not any(line.startswith("::warning::INJECTED") for line in err.splitlines()), f"workflow command injected into stderr:\n{err}"
assert "검사 못한 파일 1개" in summary, f"summary missing unscanned file count:\n{summary}"
PY
echo "ok   %0A filename cannot inject workflow commands and real Semgrep parse errors trigger exit 2"

# 24. Non-UTF-8 (EUC-KR) file in PR diff does not crash with UnicodeDecodeError
euc_repo="$work/euc-repo"
mkdir -p "$euc_repo/src/test/java/api"
(
  cd "$euc_repo"
  git init -q -b main
  git config user.email t@e.com
  git config user.name t
  echo "init" > README.md
  git add .
  git commit -q -m base
  git checkout -q -b pr
)
python3 - "$euc_repo/src/test/java/api/EucKrApiIT.java" <<'PY'
import sys
src = (
    "package api;\n"
    "// 한글 주석 EUC-KR 인코딩\n"
    "import org.junit.jupiter.api.Test;\n"
    "import static io.restassured.RestAssured.given;\n"
    "class EucKrApiIT {\n"
    '    @Test void bad() { given().when().delete("/euc/1").then(); }\n'
    "}\n"
)
open(sys.argv[1], "wb").write(src.encode("euc-kr"))
PY
(cd "$euc_repo" && git add . && git commit -q -m "add euc-kr file")
set +e
(cd "$euc_repo" && SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --base main --format json) > "$work/euc.json" 2> "$work/euc.err"
euc_code=$?
set -e
python3 - "$work/euc.json" "$work/euc.err" "$euc_code" <<'PY'
import json, sys
err = open(sys.argv[2]).read()
assert "UnicodeDecodeError" not in err and "Traceback" not in err, f"EUC-KR crashed:\n{err}"
data = json.load(open(sys.argv[1]))
assert int(sys.argv[3]) == 1, f"expected exit 1 (blocking finding), got {sys.argv[3]}"
assert any(f["rule"] == "ra-then-without-assertion" for f in data["findings"]), data
PY
echo "ok   EUC-KR non-UTF-8 file in PR diff scans cleanly without UnicodeDecodeError"

# 25. Nested try/catch (inner rethrows, outer swallows) and same-line try/catch are still blocked
cat > "$work/NestedTrySwallowTest.java" <<'EOF'
package sample;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class NestedTrySwallowTest {
    @Test void outerSwallowInnerRethrow() {
        try {
            try {
                given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
            } catch (AssertionError e) {
                throw e;
            }
            given().when().get("/b").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(2));
        } catch (AssertionError e) {
            System.out.println(e);
        }
    }
    @Test void sameLineTwoTries() {
        /* 한글 */ try { given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1)); } catch (AssertionError e) { throw e; } try { given().when().get("/b").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(2)); } catch (AssertionError e) { System.out.println(e); }
    }
    @Test void tryWithResourcesSwallow() throws Exception {
        try (AutoCloseable c = () -> {}) {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            System.out.println(e);
        }
    }
    @Test void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  --sarif "$work/nested-try.sarif" -- "$work/NestedTrySwallowTest.java" > "$work/nested-try.json"
nt_code=$?
set -e
python3 - "$work/nested-try.json" "$work/nested-try.sarif" "$nt_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 1, f"expected exit 1, got {sys.argv[3]}: {data}"
swallowed = [f for f in data["findings"] if f["rule"] == "ra-swallowed-assertion-error"]
assert len(swallowed) == 3, f"expected 3 swallowed findings (nested, same-line, try-with-resources), got {data['findings']}"
sarif_rules = [r["ruleId"].rsplit(".", 1)[-1] for r in sarif["runs"][0]["results"]]
assert sarif_rules.count("ra-swallowed-assertion-error") == 3, f"SARIF mismatch: {sarif_rules}"
PY
echo "ok   nested try/catch, same-line try/catch, and try-with-resources swallows are blocked"

# 26. Classifier handles record variable, .class literal, new in if, expr lambda in if, switch arrow return, and conditional throw after new
cat > "$work/ClassifierConditionEdgeTest.java" <<'EOF'
package sample;
import java.util.List;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class ClassifierConditionEdgeTest {
    @Test void recordVar(Object record) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (record != null) { return; }
            throw e;
        }
    }
    @Test void classLiteral() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (e.getClass() == AssertionError.class) { return; }
            throw e;
        }
    }
    @Test void newInIfEarlyReturn() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (e.getMessage().equals(new String())) { return; }
            throw e;
        }
    }
    @Test void exprLambdaInIf(List<Integer> xs) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (xs.stream().anyMatch(v -> (v > 0))) { return; }
            throw e;
        }
    }
    @Test void switchArrowReturn(int n) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            switch (n) {
                case 1 -> { return; }
                default -> {}
            }
            throw e;
        }
    }
    @Test void newInIfConditionalThrow() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (AssertionError e) {
            if (e.getMessage().contains(new String())) { throw e; }
        }
    }
    @Test void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  --on-conditional-rethrow fail --sarif "$work/edge-cond.sarif" \
  -- "$work/ClassifierConditionEdgeTest.java" > "$work/edge-cond.json"
ec_code=$?
set -e
python3 - "$work/edge-cond.json" "$work/edge-cond.sarif" "$ec_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
sarif = json.load(open(sys.argv[2]))
assert int(sys.argv[3]) == 2, f"expected exit 2, got {sys.argv[3]}: {data}"
cond = [f for f in data["findings"] if f["rule"] == "ra-conditional-assertion-rethrow"]
assert len(cond) == 6, f"expected 6 conditional rethrow findings, got {data['findings']}"
assert data["blocking"] == 0, f"none should be misclassified as swallowed block: {data['findings']}"
res = sarif["runs"][0]["results"]
assert len(res) == 6 and all(r["ruleId"].rsplit(".", 1)[-1] == "ra-conditional-assertion-rethrow" and r.get("level") == "error" for r in res), res
PY
echo "ok   record var, .class, new in if, expr lambda in if, switch arrow, and conditional throw after new classified accurately"

# 27. True nested scopes (block lambda, anonymous class, local class) are still ignored properly
cat > "$work/NestedScopeClassifyTest.java" <<'EOF'
package sample;
import java.util.List;
import org.junit.jupiter.api.Test;
import static io.restassured.RestAssured.given;
class NestedScopeClassifyTest {
    @Test void throwInsideLambdaStillSwallowed() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            Runnable r = () -> { throw e; };
        }
    }
    @Test void throwInsideAnonClassStillSwallowed() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            Object r = new java.util.ArrayList<List<String>>() { void run() { throw e; } };
        }
    }
    @Test void throwInsideLocalClassStillSwallowed() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            class Local { void run() { throw e; } }
        }
    }
    @Test void throwInsideLocalRecordStillSwallowed() {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            record LocalRec(int x) { void run() { throw e; } }
        }
    }
    @Test void returnInsideBlockLambdaThenRethrowPasses(List<Integer> xs) {
        try {
            given().when().get("/a").then().statusCode(200).body("id", org.hamcrest.Matchers.equalTo(1));
        } catch (RuntimeException | AssertionError e) {
            xs.forEach(v -> { if (v == null) return; System.out.println(v); });
            throw e;
        }
    }
    @Test void err404() {
        given().when().get("/missing").then().statusCode(404).body("code", org.hamcrest.Matchers.equalTo("NF"));
    }
}
EOF
set +e
SEMGREP_BIN="$semgrep" python3 "$skill/scripts/semgrep_gate.py" --format json \
  --exclude-rule ra-no-error-case-in-class \
  -- "$work/NestedScopeClassifyTest.java" > "$work/nested-scope.json"
ns_code=$?
set -e
python3 - "$work/nested-scope.json" "$ns_code" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert int(sys.argv[2]) == 1, f"expected exit 1, got {sys.argv[2]}: {data}"
swallowed = [f for f in data["findings"] if f["rule"] == "ra-swallowed-assertion-error"]
assert len(swallowed) == 4, f"expected exactly 4 swallowed (lambda, anon, local class, local record) and 0 for valid rethrow, got {data['findings']}"
assert len(data["findings"]) == 4, f"unexpected extra findings: {data['findings']}"
PY
echo "ok   throws inside block lambdas/anonymous/local classes/records are still blocked while lambda return before rethrow passes"
