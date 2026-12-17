#!/usr/bin/env bash
# Self-test for the deterministic unslop gates (no PMD, no network).
# Builds a throwaway git repo from tests/fixtures (base commit, then the PR commit),
# runs each skill's gate against the base, and compares the findings with tests/expected/.
# Usage: bash tests/selftest.sh [--update]   (--update rewrites the expected files)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

place() {  # copy fixtures into the layout a Java project would have
  local from="$1"
  for file in "$from"/*.java; do
    case "$(basename "$file")" in
      Main.java) dest=src/main/java/demo ;;
      *IT.java)  dest=src/test/java/api ;;
      *)         dest=src/test/java/demo ;;
    esac
    mkdir -p "$work/repo/$dest"
    cp "$file" "$work/repo/$dest/"
  done
}

mkdir -p "$work/repo"
place "$root/tests/fixtures/base"
git -C "$work/repo" init -q -b main
git -C "$work/repo" -c user.email=selftest@example.com -c user.name=selftest add -A
git -C "$work/repo" -c user.email=selftest@example.com -c user.name=selftest commit -qm base
git -C "$work/repo" checkout -qb pr
place "$root/tests/fixtures/pr"
git -C "$work/repo" -c user.email=selftest@example.com -c user.name=selftest add -A
git -C "$work/repo" -c user.email=selftest@example.com -c user.name=selftest commit -qm pr

failed=0
for skill in junit-unslop restassured-unslop; do
  scripts="$root/skills/$skill/scripts"
  set +e
  (cd "$work/repo" && python3 "$scripts/unslop_gate.py" --rules "$scripts/rules.tsv" --base main --format json) > "$work/$skill.json"
  code=$?
  set -e
  actual="$work/$skill.actual"
  python3 -c '
import json, sys
data = json.load(open(sys.argv[1]))
print("exit", sys.argv[2])
for item in data["findings"]:
    print(item["level"], item["id"], item["file"] + ":" + str(item["line"]))
' "$work/$skill.json" "$code" > "$actual"
  expected="$root/tests/expected/$skill.txt"
  if [ "${1:-}" = "--update" ]; then
    mkdir -p "$root/tests/expected" && cp "$actual" "$expected"
    echo "updated $expected"
  elif diff -u "$expected" "$actual"; then
    echo "ok   $skill ($(($(wc -l < "$actual") - 1)) findings, exit $code)"
  else
    echo "FAIL $skill"; failed=1
  fi
done
exit "$failed"
