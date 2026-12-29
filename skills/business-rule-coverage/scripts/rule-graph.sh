#!/usr/bin/env bash
# Business-rule coverage by domain area: runs rule-coverage.sh, lays its rules, tests and assertions over the jQAssistant
# graph of the compiled classes, and writes domain-report.md and rule-graph.json next to report.md and rules.json.
# Usage: bash rule-graph.sh --root . --out rule-coverage [any rule-coverage.sh option]
# Needs compiled main classes (mvn compile, ./gradlew classes), Java 17+, and curl for the first download of jQAssistant.
# Set JQASSISTANT_HOME to use an unpacked jQAssistant 2.9 command line distribution (neo4jv5) you already have.
# Exit codes: 0 ok, 1 --min-ratio not met, 2 usage or missing input, 3 the graph step failed.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
jqa_version=2.9.1
jqa_sha256=f51fc0b6ffe7ecf0492cec20e71a17fce8b5be64eeed875ae878c28f69bea9be
jqa_name="jqassistant-commandline-neo4jv5-$jqa_version"

out=rule-coverage
quiet=()
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  case "${args[$i]}" in
    --out) out="${args[$((i + 1))]:-$out}" ;;
    --quiet) quiet=(--quiet) ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# //'; exec bash "$here/scripts/rule-coverage.sh" --help ;;
  esac
done

# 1. rules, tests, assertions and verdicts. Exit 1 can be --min-ratio: the graph is still made, and 1 is returned at the end.
graph="$out/graph"
rm -f "$graph/facts.json" "$out/domain-report.md" "$out/rule-graph.json"   # a failed run must not leave the last run's report
gate=0
bash "$here/scripts/rule-coverage.sh" "$@" --graph-facts "$graph/facts.json" || gate=$?
if [ ! -f "$graph/facts.json" ] || [ "$gate" -gt 1 ]; then exit $((gate == 0 ? 3 : gate)); fi
graph="$(cd "$graph" && pwd)"

# 2. jQAssistant, pinned by checksum. Its plugins come from Maven Central (or the mirror in ~/.m2/settings.xml) on first run.
home="${JQASSISTANT_HOME:-}"
if [ -z "$home" ]; then
  cache="${XDG_CACHE_HOME:-$HOME/.cache}/quality-skills"
  home="$cache/$jqa_name"
  if [ ! -x "$home/bin/jqassistant" ]; then
    echo "rule-graph: downloading jQAssistant $jqa_version (140 MB, once)" >&2
    mkdir -p "$cache"
    tmp="$(mktemp -d "$cache/download.XXXXXX")"
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/jqa.zip" \
      "https://repo1.maven.org/maven2/com/buschmais/jqassistant/cli/jqassistant-commandline-neo4jv5/$jqa_version/$jqa_name-distribution.zip" \
      || { echo "rule-graph: repo1.maven.org에서 내려받기 실패. 배포판을 따로 받아 풀고 JQASSISTANT_HOME 으로 지정하세요 (references/limits.md)." >&2; exit 3; }
    actual="$( (sha256sum "$tmp/jqa.zip" 2>/dev/null || shasum -a 256 "$tmp/jqa.zip") | cut -d' ' -f1)"
    if [ "$actual" != "$jqa_sha256" ]; then
      echo "rule-graph: jQAssistant 체크섬이 다릅니다 (기대 $jqa_sha256, 실제 $actual)" >&2; exit 3
    fi
    (cd "$tmp" && { unzip -q jqa.zip || jar xf jqa.zip; } && chmod +x "$jqa_name/bin/jqassistant")
    [ -d "$home" ] || mv "$tmp/$jqa_name" "$home"
  fi
fi

# 3. one jQAssistant run: scan the classes and facts.json, then apply the concepts in jqa/rules. The store is made
# anew: jQAssistant keeps the nodes of the last run and would skip concepts it already applied.
log="$graph/jqassistant.log"
rm -rf "${graph:?}/jqassistant"
if ! (cd "$graph" && "$home/bin/jqassistant" scan analyze \
        -D "jqassistant.analyze.rule.directory=$here/jqa/rules" \
        -D jqassistant.analyze.groups=business-rule:Default > "$log" 2>&1); then
  grep -A 3 ' ERROR ' "$log" >&2 || tail -n 20 "$log" >&2
  echo "rule-graph: jQAssistant 실행 실패. 전체 로그: $log" >&2
  exit 3
fi

# 4. the report. It fails (3) when the graph lost or changed a rule compared with facts.json.
jar="${RULE_COVERAGE_JAR:-$here/tool/target/rule-coverage.jar}"
java -jar "$jar" graph-report --facts "$graph/facts.json" --jqa-report "$graph/jqassistant/report/jqassistant-report.xml" \
  --out "$out" ${quiet[@]+"${quiet[@]}"} || exit 3
exit "$gate"
