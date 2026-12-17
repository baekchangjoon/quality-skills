#!/usr/bin/env bash
# Usage: test-classpath.sh [project-dir] > classpath.txt
# Prints the test classpath of a Maven or Gradle build, one existing entry per line,
# for PMD's --aux-classpath file:<path>. Without it PMD cannot tell that a method is a
# test when the test imports org.junit.jupiter.api.* and silently reports nothing.
# Compiles test code (Maven test-compile / Gradle classpath resolution). Exits 3 if no build.
set -euo pipefail
cd "${1:-.}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
if [ -f pom.xml ]; then
  mvn_cmd=mvn; [ -x ./mvnw ] && mvn_cmd=./mvnw
  "$mvn_cmd" -q -B -DskipTests test-compile dependency:build-classpath \
    -Dmdep.outputFile=target/unslop-cp.txt -Dmdep.includeScope=test >&2
  find . -path '*/target/unslop-cp.txt' -print0 | while IFS= read -r -d '' file; do
    tr ':' '\n' < "$file"; echo
    module="$(dirname "$(dirname "$file")")"
    echo "$module/target/classes"; echo "$module/target/test-classes"
  done > "$tmp/raw"
elif [ -x ./gradlew ] || [ -f build.gradle ] || [ -f build.gradle.kts ]; then
  gradle_cmd=gradle; [ -x ./gradlew ] && gradle_cmd=./gradlew
  cat > "$tmp/unslop-classpath.gradle" <<'GRADLE'
allprojects {
    plugins.withId('java') {
        tasks.register('unslopTestClasspath') {
            def classpath = project.sourceSets.test.runtimeClasspath
            doLast { classpath.files.each { println "UNSLOP_CP=${it}" } }
        }
    }
}
GRADLE
  "$gradle_cmd" -q --init-script "$tmp/unslop-classpath.gradle" testClasses unslopTestClasspath \
    | sed -n 's/^UNSLOP_CP=//p' > "$tmp/raw"
else
  echo "test-classpath: no pom.xml or Gradle build in $(pwd)" >&2
  exit 3
fi
grep . "$tmp/raw" | sort -u | while IFS= read -r entry; do
  if [ -e "$entry" ]; then (cd "$(dirname "$entry")" && echo "$(pwd)/$(basename "$entry")"); fi
done | sort -u
