#!/usr/bin/env bash
# Runs business-rule-coverage. Builds the jar on first use (needs Maven and Maven Central once).
# Usage: bash rule-coverage.sh --root . --out rule-coverage [options]   (--help lists them)
# Set RULE_COVERAGE_JAR to use a jar you built or downloaded elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
jar="${RULE_COVERAGE_JAR:-$here/tool/target/rule-coverage.jar}"
if [ ! -f "$jar" ]; then
  if ! command -v mvn >/dev/null 2>&1; then
    echo "rule-coverage: $jar 이 없고 mvn도 없습니다. Maven을 설치하거나 RULE_COVERAGE_JAR 를 지정하세요." >&2
    exit 2
  fi
  echo "rule-coverage: building $jar (once)" >&2
  mvn -q -B -f "$here/tool/pom.xml" -DskipTests package >&2
fi
exec java -jar "$jar" "$@"
