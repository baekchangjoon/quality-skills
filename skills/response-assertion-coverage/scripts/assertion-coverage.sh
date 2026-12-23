#!/usr/bin/env bash
# Runs response-assertion-coverage. Builds the jar on first use (needs Maven and Maven Central once).
# Usage: bash assertion-coverage.sh --root . --out assertion-coverage [options]   (--help lists them)
# Set ASSERTION_COVERAGE_JAR to use a jar you built or downloaded elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
jar="${ASSERTION_COVERAGE_JAR:-$here/tool/target/assertion-coverage.jar}"
if [ ! -f "$jar" ]; then
  if ! command -v mvn >/dev/null 2>&1; then
    echo "assertion-coverage: $jar 이 없고 mvn도 없습니다. Maven을 설치하거나 ASSERTION_COVERAGE_JAR 를 지정하세요." >&2
    exit 2
  fi
  echo "assertion-coverage: building $jar (once)" >&2
  mvn -q -B -f "$here/tool/pom.xml" -DskipTests package >&2
fi
exec java -jar "$jar" "$@"
