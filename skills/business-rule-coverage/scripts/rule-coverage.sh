#!/usr/bin/env bash
# Runs business-rule-coverage. Builds the jar on first use and again when the skill's sources are newer (needs Maven and
# Maven Central). scripts/rule-graph.sh adds the domain graph on top of this.
# Usage: bash rule-coverage.sh --root . --out rule-coverage [options]   (--help lists them)
# Set RULE_COVERAGE_JAR to use a jar you built or downloaded elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
jar="${RULE_COVERAGE_JAR:-$here/tool/target/rule-coverage.jar}"
stale=""
if [ -f "$jar" ] && [ -z "${RULE_COVERAGE_JAR:-}" ]; then
  stale="$(find "$here/tool/src" "$here/tool/pom.xml" -newer "$jar" -print | head -n 1)"
fi
if [ ! -f "$jar" ] || [ -n "$stale" ]; then
  if ! command -v mvn >/dev/null 2>&1; then
    echo "rule-coverage: $jar 이 없거나 소스보다 오래됐는데 mvn이 없습니다. Maven을 설치하거나 RULE_COVERAGE_JAR 를 지정하세요." >&2
    exit 2
  fi
  echo "rule-coverage: building $jar" >&2
  mvn -q -B -f "$here/tool/pom.xml" -DskipTests package >&2
fi
exec java -jar "$jar" "$@"
