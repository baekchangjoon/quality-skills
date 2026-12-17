#!/usr/bin/env bash
# Self-test for restassured-index-source and restassured-index-jdeps (Java 17+, Maven, Python 3,
# semgrep on PATH or SEMGREP_BIN). Uses the sample project in tests/index-sample.
# 1. restassured-index-source on the sources (no build).
# 2. mvn test-compile on the sample, then restassured-index-jdeps on the classes.
# 3. restassured-semgrep gate (--all) three ways: import filter only, with each tool's
#    targets.txt and helpers.txt.
# Results are compared with tests/expected/restassured-index-*.txt.
# Usage: bash tests/index-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/index-sample"
gate="$root/skills/restassured-semgrep/scripts/semgrep_gate.py"
semgrep="${SEMGREP_BIN:-semgrep}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
status=0

summarize() {  # index.json -> stable text
  python3 - "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for t in d["targets"]:
    print("target", t["file"], t["reason"])
for t in d["indirect"]:
    print("indirect", t["file"], t["reason"])
for h in d["helpers"]:
    print("helper", h["name"], h["reason"])
for f in d.get("sources_without_classes", []):
    print("no-class", f)
PY
}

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
[ "${1:-}" = "--update" ] && UPDATE=1

echo "== restassured-index-source"
(cd "$sample" && bash "$root/skills/restassured-index-source/scripts/ra-source-index.sh" --root . --out "$work/source")
summarize "$work/source/index.json" > "$work/source.txt"
check restassured-index-source "$work/source.txt"

echo "== restassured-index-jdeps (no classes yet: must fail with exit 2)"
rm -rf "$sample/target"
set +e
python3 "$root/skills/restassured-index-jdeps/scripts/ra_jdeps_index.py" --root "$sample" --out "$work/none" 2> "$work/none.err"
code=$?
set -e
if [ "$code" != 2 ] || ! grep -q "test-compile" "$work/none.err"; then
  echo "FAIL restassured-index-jdeps without classes: exit $code"; cat "$work/none.err"; status=1
else
  echo "ok   restassured-index-jdeps without classes (exit 2)"
fi

echo "== restassured-index-jdeps"
bash "$root/skills/restassured-index-jdeps/scripts/ra-jdeps-index.sh" --build --root "$sample" --out "$work/jdeps"
summarize "$work/jdeps/index.json" > "$work/jdeps.txt"
check restassured-index-jdeps "$work/jdeps.txt"

echo "== restassured-semgrep gate with each index"
run_gate() {  # label extra-args...
  local label="$1"; shift
  set +e
  (cd "$sample" && SEMGREP_BIN="$semgrep" python3 "$gate" --all --format json "$@") > "$work/gate.json"
  local code=$?
  set -e
  python3 - "$work/gate.json" "$code" "$label" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(f"[{sys.argv[3]}] exit {sys.argv[2]}, {len(d['files'])} files")
for f in d["findings"]:
    print(f"[{sys.argv[3]}]", f["level"], f["rule"], f"{f['file']}:{f['line']}")
PY
}
{
  run_gate import
  run_gate source --targets "$work/source/targets.txt" --assert-helpers "$work/source/helpers.txt"
  run_gate jdeps --targets "$work/jdeps/targets.txt" --assert-helpers "$work/jdeps/helpers.txt"
} > "$work/gate.txt"
check restassured-index-gate "$work/gate.txt"
exit $status
