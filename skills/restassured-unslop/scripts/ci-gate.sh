#!/usr/bin/env bash
# Usage: ci-gate.sh <base-ref>        e.g. ci-gate.sh origin/main
# Runs the deterministic unslop gate for every unslop skill found under $SKILLS_DIR,
# on the test files a pull request changes, and fails (exit 1) only on blocking findings.
#
# Environment (all optional):
#   SKILLS_DIR   where the skills live            (default .claude/skills)
#   RUN_PMD      true|false, run PMD for E1/E4    (default true)
#   PMD_VERSION  PMD release to download          (default 7.30.0)
#   PMD_HOME     an existing pmd-bin-<ver> folder (skips the download)
#
# Exit codes: 0 pass, 1 blocking finding, 2 setup error (no skill, git or PMD failure).
set -uo pipefail

base="${1:?usage: ci-gate.sh <base-ref>}"
skills_dir="${SKILLS_DIR:-.claude/skills}"
run_pmd="${RUN_PMD:-true}"
pmd_version="${PMD_VERSION:-7.30.0}"
work="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/unslop-gate"
rm -rf "$work" && mkdir -p "$work"

gate() {
  local skill="$1"; shift
  python3 "$skills_dir/$skill/scripts/unslop_gate.py" \
    --rules "$skills_dir/$skill/scripts/rules.tsv" --base "$base" "$@"
}

skills=()
for skill in junit-unslop restassured-unslop; do
  [ -f "$skills_dir/$skill/scripts/unslop_gate.py" ] && skills+=("$skill")
done
if [ ${#skills[@]} -eq 0 ]; then
  echo "::error title=unslop gate::No unslop skill found under $skills_dir"
  exit 2
fi

total=0
for skill in "${skills[@]}"; do
  gate "$skill" --list-files > "$work/$skill.files" || exit 2
  count=$(grep -c . "$work/$skill.files" || true)
  echo "$skill: $count changed test file(s)"
  total=$((total + count))
done
if [ "$total" -eq 0 ]; then
  echo "unslop gate: no changed test files, nothing to check"
  exit 0
fi

if [ "$run_pmd" = "true" ]; then
  pmd_bin="${PMD_HOME:+$PMD_HOME/bin/pmd}"
  if [ -z "$pmd_bin" ]; then
    echo "Downloading PMD $pmd_version"
    if curl -sSLf -o "$work/pmd.zip" \
        "https://github.com/pmd/pmd/releases/download/pmd_releases%2F${pmd_version}/pmd-dist-${pmd_version}-bin.zip" \
      && unzip -q "$work/pmd.zip" -d "$work"; then
      pmd_bin="$work/pmd-bin-${pmd_version}/bin/pmd"
    else
      echo "::error title=unslop PMD::Could not download PMD $pmd_version"
      exit 2
    fi
  fi

  aux=()
  if bash "$skills_dir/${skills[0]}/scripts/test-classpath.sh" . > "$work/classpath.txt" 2> "$work/classpath.log"; then
    aux=(--aux-classpath "file:$work/classpath.txt")
  else
    echo "::warning title=unslop PMD::Could not build the test classpath, so PMD may miss tests that import org.junit.jupiter.api.*"
    tail -n 20 "$work/classpath.log"
  fi

  for skill in "${skills[@]}"; do
    [ -s "$work/$skill.files" ] || continue
    if ! "$pmd_bin" check --file-list "$work/$skill.files" \
        -R "$skills_dir/$skill/scripts/pmd-ruleset.xml" -f text -r "$work/$skill.pmd.txt" \
        --no-cache --no-progress --no-fail-on-violation ${aux[@]+"${aux[@]}"}; then
      echo "::error title=unslop PMD::PMD failed for $skill"
      exit 2
    fi
  done
fi

status=0
for skill in "${skills[@]}"; do
  [ -s "$work/$skill.files" ] || continue
  pmd_args=()
  [ -f "$work/$skill.pmd.txt" ] && pmd_args=(--pmd-report "$work/$skill.pmd.txt")
  gate "$skill" ${pmd_args[@]+"${pmd_args[@]}"}
  code=$?
  [ "$code" -gt "$status" ] && status=$code
done
exit "$status"
