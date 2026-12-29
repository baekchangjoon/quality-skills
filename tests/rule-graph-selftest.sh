#!/usr/bin/env bash
# Self-test for business-rule-coverage's domain graph (Java 17+, Maven, Python 3, curl; downloads jQAssistant once).
# Compiles tests/rule-graph-sample outside the repository and checks:
# 1. The area, the values checked, the join and the verdict of every rule, and the counts per area.
# 2. The Markdown report names the test and its assertion, and the entity no rule is about.
# 3. The verdicts equal those of rule-coverage.sh alone.
# 4. A --min-ratio that is not met returns 1 and still writes the graph; missing classes return 2.
# 5. A second run into the same folder gives the same result.
# 6. Two modules with the same type names are not mixed.
# 7. A graph that lost a rule or changed a verdict is refused (3). Classes older than the source are reported.
# Usage: bash tests/rule-graph-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/rule-graph-sample"
scripts="$root/skills/business-rule-coverage/scripts"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
status=0
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1"; status=1; }

mvn -q -B -ntp -f "$sample/pom.xml" "-Dsample.target=$work/target" compile
classes="$work/target/classes"
coverage=(--root "$sample" --lines-json "$sample/coverage-lines.json" --quiet)

echo "== domain view"
bash "$scripts/rule-graph.sh" "${coverage[@]}" --classes "$classes" --out "$work/graph"
python3 - "$work/graph/rule-graph.json" > "$work/actual.txt" <<'PY'
import json, sys
graph = json.load(open(sys.argv[1]))
for area in graph["areas"]:
    print("area", area["area"], "rules", area["rules"], "satisfied", area["satisfied"], "empty", area["empty"])
for rule in sorted(graph["rules"], key=lambda r: (r["id"].split("/")[-1].split(":")[0], int(r["id"].split(":")[1]))):
    print(rule["id"].split("/")[-1], rule["area"], "(%s)" % rule["area_reason"], "checks=" + ",".join(rule["checks"]),
          "also=" + ",".join(rule["also_uses"]), rule["joined_by"], "->", rule["verdict"])
PY
expected="$root/tests/expected/rule-graph.txt"
if [ "${1:-}" = "--update" ]; then cp "$work/actual.txt" "$expected"; echo "updated $expected"
elif diff -u "$expected" "$work/actual.txt"; then ok "rule-graph ($(wc -l < "$expected") lines)"
else fail "rule-graph"; fi

echo "== report"
report="$work/graph/domain-report.md"
grep -qF 'VIP needs 500 points | BookingRequest.guestId, BookingRequest.tier, Guest.points | 422 | satisfied | StayApiTest#vipNeedsPoints: error = VIP needs 500 points' "$report" \
  && ok "telling assertion is quoted" || fail "telling assertion is quoted"
grep -qF 'nights must be 1 to 30 | BookingRequest.nights | 422 | status-only | StayApiTest#nightsOverLimit: status 422' "$report" \
  && ok "status-only rule names its test" || fail "status-only rule names its test"
grep -qF '묶인 규칙이 없는 엔티티: `Room`' "$report" && ok "entity without a rule" || fail "entity without a rule"
grep -qF '줄이 맞지 않는다' "$report" && fail "no stale-class warning" || ok "no stale-class warning"

echo "== verdicts are those of rule-coverage.sh"
bash "$scripts/rule-coverage.sh" "${coverage[@]}" --out "$work/plain"
python3 - "$work/plain/rules.json" "$work/graph/rule-graph.json" <<'PY' && ok "same rules, same verdicts" || fail "same rules, same verdicts"
import json, sys
plain, graph = (json.load(open(p))["rules"] for p in sys.argv[1:])
sys.exit(sorted((r["id"], r["verdict"]) for r in plain if r["in_scope"]) != sorted((r["id"], r["verdict"]) for r in graph))
PY

echo "== exit codes"
code() { set +e; "$@" > "$work/code.log" 2>&1; echo $?; }
c="$(code bash "$scripts/rule-graph.sh" "${coverage[@]}" --classes "$classes" --out "$work/gate" --min-ratio 0.9)"
[ "$c" = 1 ] && [ -f "$work/gate/domain-report.md" ] && ok "--min-ratio not met: 1, report written" || fail "--min-ratio not met: $c"
c="$(code bash "$scripts/rule-graph.sh" "${coverage[@]}" --out "$work/none")"
[ "$c" = 2 ] && grep -q "compiled main classes" "$work/code.log" && ok "no classes: 2" || fail "no classes: $c"

echo "== a graph that differs from the rules is refused"
jar="$root/skills/business-rule-coverage/tool/target/rule-coverage.jar"
jqa="$work/graph/graph/jqassistant/report/jqassistant-report.xml"
refused() {  # name edit(python expression on text)
  python3 -c "import re,sys; t=open(sys.argv[1], encoding='utf-8').read(); u=$2; assert u != t; open(sys.argv[2], 'w', encoding='utf-8').write(u)" "$jqa" "$work/edited.xml"
  c="$(code java -jar "$jar" graph-report --facts "$work/graph/graph/facts.json" --jqa-report "$work/edited.xml" --out "$work/refused")"
  [ "$c" = 3 ] && [ ! -e "$work/refused/domain-report.md" ] && ok "$1: 3" || fail "$1: $c"
}
refused "lost rule" "re.sub(r'<row [^>]*>(?:(?!</row>).)*VIP(?:(?!</row>).)*</row>|<row [^>]*>(?:(?!</row>).)*BookingService\.java:22(?:(?!</row>).)*</row>', '', t, count=1, flags=re.S)"
refused "changed verdict" "t.replace('status-only', 'satisfied', 1)"

echo "== a second run into the same folder"
cp "$work/graph/rule-graph.json" "$work/first.json"
bash "$scripts/rule-graph.sh" "${coverage[@]}" --classes "$classes" --out "$work/graph"
cmp -s "$work/first.json" "$work/graph/rule-graph.json" && ok "same result" || fail "same result"

echo "== two modules with the same type names stay apart"
for module in one two; do
  mkdir -p "$work/modules/$module/target"
  cp -r "$sample/src" "$work/modules/$module/"
  cp -r "$classes" "$work/modules/$module/target/"
done
mkdir -p "$work/modules/.claude/skills/tool/target"          # an installed skill with a built tool must not be scanned
cp -r "$classes" "$work/modules/.claude/skills/tool/target/"
bash "$scripts/rule-graph.sh" --root "$work/modules" --out "$work/two" --quiet
grep -q '\.claude' "$work/two/graph/.jqassistant.yml" && fail "hidden folders are not scanned" || ok "hidden folders are not scanned"
python3 - "$work/two/rule-graph.json" <<'PY' && ok "each module keeps its own areas" || fail "each module keeps its own areas"
import json, sys
areas = [(a["area"], a["rules"]) for a in json.load(open(sys.argv[1]))["areas"] if a["rules"]]
print(sorted(areas))
# The extractor takes the constraint both Guest classes inherit for one rule, so Guest shows up in one module only.
sys.exit(sorted(areas) != [("Booking", 7), ("Booking", 7), ("Guest", 1), ("access", 1), ("access", 1)])
PY

echo "== classes older than the source"
cp -r "$sample/src" "$work/src"
sed -i.bak '1a\
// a new line moves every rule by one' "$work/src/main/java/sample/stay/booking/BookingService.java"
bash "$scripts/rule-graph.sh" --root "$work" --main "$work/src/main/java" --tests "$work/src/test/java" --classes "$classes" --out "$work/old" --quiet
grep -qF '줄이 맞지 않는다' "$work/old/domain-report.md" && ok "reported" || fail "reported"

exit $status
