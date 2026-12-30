#!/usr/bin/env bash
# Success rules with Joern: parses the main sources into a code property graph, asks joern/success-rules.sc for the rules,
# and hands them to rule-coverage.sh, which checks them against the tests. Writes success-rules.json and success-report.md
# next to report.md and rules.json.
# Usage: bash success-rules-joern.sh --root . --out rule-coverage [any rule-coverage.sh option]
# Needs Java 17+ (tried on 21), curl and unzip for the first download of Joern 4.0.722 (1.8 GB; 200 MB stay on disk), and
# what rule-coverage.sh needs. No build of the service.
# JOERN_HOME: an unpacked joern-cli folder you already have. JOERN_XMX: memory for Joern, for example 8g (default: a quarter).
# Exit codes: 0 ok, 1 --min-ratio not met, 2 usage or missing input, 3 Joern failed, 4 done, but some code was not read (listed in the report).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
joern_version=4.0.722

root=.
out=rule-coverage
mains=()
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
  value="${args[$((i + 1))]:-}"
  case "${args[$i]}" in
    --root) root="$value" ;;
    --out) out="$value" ;;
    --main) mains+=("$value") ;;
    -h|--help) sed -n '2,10p' "$0" | sed 's/^# //'; exec bash "$here/scripts/rule-coverage.sh" --help ;;
  esac
done
say() { echo "success-rules-joern: $*" >&2; }
[ -d "$root" ] || { say "폴더가 없습니다: $root"; exit 2; }
root="$(cd "$root" && pwd -P)"

major="$(java -version 2>&1 | sed -n 's/.*version "\(1\.\)\{0,1\}\([0-9]*\).*/\2/p' | head -n 1)"
if [ -z "$major" ] || [ "$major" -lt 17 ]; then say "Java 17 이상이 필요합니다 (지금: ${major:-없음})"; exit 2; fi

# 1. Joern, pinned by version and checksum. Only the parts for Java are unpacked.
home="${JOERN_HOME:-}"
if [ -z "$home" ]; then
  cache="${XDG_CACHE_HOME:-$HOME/.cache}/quality-skills"
  home="$cache/joern-cli-$joern_version"
  if [ ! -x "$home/bin/repl-bridge" ]; then
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64) asset=linux-x86_64 sha=7fa1b477fa3b51fbf884be56b6fc3b822c3d2c529c701e07107b7177c8add22f4356da12bdd8ec38949daea228ac01db5b76542933a37ab318e88f4cd15a590a ;;
      Linux-aarch64|Linux-arm64) asset=linux-arm64 sha=a2df7d19a455f0153eb3ea9eb03ec6d3a6d1c3c462d2b5301073d2d63217344abed2643fee856fa17200e9e64370a09c063bf0d82db184aeb40338d92fe577a7 ;;
      Darwin-arm64) asset=macos-arm64 sha=b89e6897f4374107bee6e991cd170920066800c42920df492bdaee1ceddb23dac54440f5ea4a5d926ce84625658977af07062c4e494fbc39cc6cec567ae95f7c ;;
      Darwin-x86_64) asset=macos-x86_64 sha=9ca3ed3196cab8e076e9c62c202649921e5b25a2e6ff136d1674da436927a40f84f59ee459ca11e8069b3b03cbeb52260d813c7050c8cd5e8a644568310aa8f8 ;;
      *) say "이 운영체제용 Joern 배포판이 없습니다. 직접 풀어 JOERN_HOME 으로 지정하세요."; exit 2 ;;
    esac
    command -v unzip >/dev/null 2>&1 || { say "unzip이 필요합니다."; exit 2; }
    say "downloading Joern $joern_version (1.8 GB, once)"
    mkdir -p "$cache"
    tmp="$(mktemp -d "$cache/download.XXXXXX")"
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/joern.zip" "https://github.com/joernio/joern/releases/download/v$joern_version/joern-cli-$asset.zip" \
      || { say "github.com에서 내려받기 실패. 배포판을 따로 받아 풀고 JOERN_HOME 으로 지정하세요 (references/success-rules-joern.md)."; exit 3; }
    actual="$( (sha512sum "$tmp/joern.zip" 2>/dev/null || shasum -a 512 "$tmp/joern.zip") | cut -d' ' -f1)"
    if [ "$actual" != "$sha" ]; then say "Joern 체크섬이 다릅니다 (기대 $sha, 실제 $actual)"; exit 3; fi
    unzip -q "$tmp/joern.zip" 'joern-cli/.installation_root' 'joern-cli/bin/*' 'joern-cli/conf/*' 'joern-cli/lib/*' 'joern-cli/frontends/javasrc2cpg/*' -d "$tmp"
    [ -d "$home" ] || mv "$tmp/joern-cli" "$home"
    rm -rf "$tmp"
    trap - EXIT
  fi
fi
parser="$home/frontends/javasrc2cpg/bin/javasrc2cpg"
if [ ! -x "$home/bin/repl-bridge" ] || [ ! -x "$parser" ]; then say "JOERN_HOME 에 joern-cli가 없습니다: $home"; exit 2; fi
home="$(cd "$home" && pwd -P)"
parser="$home/frontends/javasrc2cpg/bin/javasrc2cpg"

# 2. main sources only, under the paths they have in the repository. The same folders as rule-coverage: no build output, no hidden folders.
mkdir -p "$out/joern"
logs="$(cd "$out/joern" && pwd -P)"
rm -f "$logs/candidates.json" "$logs/parse.log" "$logs/query.log" "$out/success-rules.json" "$out/success-report.md"   # a failed run must not leave the last run's report
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/src"
if [ "${#mains[@]}" -eq 0 ]; then
  find "$root" -mindepth 1 -type d \( -name build -o -name target -o -name node_modules -o -name out -o -name bin -o -name '.*' \) -prune \
    -o -type d -path '*/src/main/java' -print -prune > "$work/mains"
else
  for m in "${mains[@]}"; do [ -d "$m" ] || { say "폴더가 없습니다: $m"; exit 2; }; (cd "$m" && pwd -P); done > "$work/mains"
fi
while IFS= read -r m; do
  case "$m/" in "$root"/*) ;; *) say "--main 은 --root 안의 폴더여야 합니다: $m"; exit 2 ;; esac
  (cd "$root" && find -L ".${m#"$root"}" -name '*.java' -type f)
done < "$work/mains" | sort > "$work/files"
[ -s "$work/files" ] || { say "소스가 없습니다 (src/main/java): $root"; exit 2; }
tar -C "$root" -chf - -T "$work/files" | tar -C "$work/src" -xf -

# 3. graph and query. Joern keeps a workspace in the current folder, so it runs in the temporary one. The large stack is for
# long "a" + "b" chains and deep nesting.
memory=()
[ -n "${JOERN_XMX:-}" ] && memory=("-J-Xmx$JOERN_XMX")
failed() { say "$1 실패. 로그: $2"; grep -v '^[[:space:]]*at ' "$2" | tail -n 8 >&2 || true; exit 3; }
say "parsing $(wc -l < "$work/files" | tr -d ' ') files"
(cd "$work" && "$parser" ${memory[@]+"${memory[@]}"} -J-Xss512m src -o graph.bin) > "$logs/parse.log" 2>&1 || failed "Joern 그래프 만들기" "$logs/parse.log"
[ -s "$work/graph.bin" ] || failed "Joern 그래프 만들기" "$logs/parse.log"
say "looking for rules"
(cd "$work" && "$home/bin/repl-bridge" ${memory[@]+"${memory[@]}"} -J-Xss512m -J-XX:+UseG1GC --nocolors --script "$here/joern/success-rules.sc" \
    --param cpgFile=graph.bin --param out=candidates.json) > "$logs/query.log" 2>&1 || failed "Joern 질의" "$logs/query.log"
[ -s "$work/candidates.json" ] || failed "Joern 질의" "$logs/query.log"
mv "$work/candidates.json" "$logs/candidates.json"

# 4. endpoints, tests, verdicts and the report
gate=0
bash "$here/scripts/rule-coverage.sh" "$@" --success-from "$logs/candidates.json" || gate=$?
if [ "$gate" -eq 0 ] && ! head -n 1 "$logs/candidates.json" | grep -q '^{"skipped":\[\],$'; then
  say "읽지 못한 코드가 있어 4로 끝납니다. $out/success-report.md 맨 위의 표를 보세요."
  gate=4
fi
exit "$gate"
