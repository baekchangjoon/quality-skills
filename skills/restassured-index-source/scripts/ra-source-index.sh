#!/usr/bin/env bash
# Runs restassured-index-source. Builds the jar on first use (needs Maven and Maven Central once).
# Usage: bash ra-source-index.sh --root . --out ra-index [--include-indirect] [--ra-method NAME] ...
# Set RA_SOURCE_INDEX_JAR to use a jar you built or downloaded elsewhere.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
jar="${RA_SOURCE_INDEX_JAR:-$here/tool/target/ra-source-index.jar}"
if [ ! -f "$jar" ]; then
  if ! command -v mvn >/dev/null 2>&1; then
    echo "ra-source-index: $jar 이 없고 mvn도 없습니다. Maven을 설치하거나 RA_SOURCE_INDEX_JAR를 지정하세요." >&2
    exit 2
  fi
  echo "ra-source-index: building $jar (once)" >&2
  mvn -q -B -f "$here/tool/pom.xml" -DskipTests package >&2
fi
exec java -jar "$jar" "$@"
