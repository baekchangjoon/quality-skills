#!/usr/bin/env bash
# Runs restassured-index-jdeps after an optional build of the test classes.
# Usage: bash ra-jdeps-index.sh [--build] --root . --out ra-index [--include-indirect] ...
#   --build   run "mvn -q -DskipTests test-compile" or "./gradlew testClasses" in --root first
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
build=false
args=()
root="."
while [ $# -gt 0 ]; do
  case "$1" in
    --build) build=true ;;
    --root) root="$2"; args+=("$1" "$2"); shift ;;
    *) args+=("$1") ;;
  esac
  shift
done
if $build; then
  if [ -f "$root/pom.xml" ]; then
    (cd "$root" && mvn -q -B -DskipTests test-compile)
  elif [ -x "$root/gradlew" ]; then
    (cd "$root" && ./gradlew -q testClasses)
  elif [ -f "$root/build.gradle" ] || [ -f "$root/build.gradle.kts" ]; then
    (cd "$root" && gradle -q testClasses)
  else
    echo "ra-jdeps-index: --build: pom.xml도 build.gradle도 없습니다 ($root)" >&2
    exit 2
  fi
fi
exec python3 "$here/ra_jdeps_index.py" "${args[@]}"
