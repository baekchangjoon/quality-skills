#!/usr/bin/env bash
# Builds a throwaway git repo from tests/fixtures: branch main = fixtures/base,
# branch pr (checked out) = base + fixtures/pr, laid out like a Java project.
# Usage: bash tests/make-fixture-repo.sh <empty-dir>
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
repo="$1"

place() {  # copy fixtures into the layout a Java project would have
  local from="$1"
  for file in "$from"/*.java; do
    case "$(basename "$file")" in
      Main.java) dest=src/main/java/demo ;;
      *IT.java)  dest=src/test/java/api ;;
      *)         dest=src/test/java/demo ;;
    esac
    mkdir -p "$repo/$dest"
    cp "$file" "$repo/$dest/"
  done
}

commit() { git -C "$repo" -c user.email=selftest@example.com -c user.name=selftest "$@"; }

mkdir -p "$repo"
place "$root/tests/fixtures/base"
git -C "$repo" init -q -b main
commit add -A
commit commit -qm base
git -C "$repo" checkout -qb pr
place "$root/tests/fixtures/pr"
commit add -A
commit commit -qm pr
