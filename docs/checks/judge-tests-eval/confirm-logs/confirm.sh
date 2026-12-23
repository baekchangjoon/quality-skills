#!/usr/bin/env bash
set -u
export JAVA_HOME=$(/usr/libexec/java_home -v 21); export PATH="$JAVA_HOME/bin:$PATH"
S=/private/tmp/claude-501/s/861377274125/scratchpad
repo=$S/targets/spring-petclinic
W=$S/eval/work
copy="$(mktemp -d "$S/eval/work/c.XXXXXX")/judge-confirm"
pgid=""
stop() {
  [ -n "$pgid" ] || return 0
  kill -TERM -- "-$pgid" 2>/dev/null
  for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -g "$pgid" >/dev/null || break; sleep 1; done
  pgrep -g "$pgid" >/dev/null && kill -KILL -- "-$pgid"
  pgid=""
}
cleanup() { stop; git -C "$repo" worktree remove --force "$copy" 2>/dev/null; rmdir "$(dirname "$copy")" 2>/dev/null; }
trap cleanup EXIT
trap 'exit 130' INT TERM
echo "BEFORE_STATUS: $(git -C "$repo" status --porcelain | tr '\n' ';')"
port=""; for p in $(seq 18431 18499); do [ -z "$(lsof -nP -iTCP:$p -sTCP:LISTEN)" ] && { port=$p; break; }; done
git -C "$repo" worktree add --detach "$copy" HEAD >/dev/null || exit 1
echo "COPY=$copy PORT=$port"
cd "$copy"
base=http://localhost:$port
start() {
  mvn -o -q -B -DskipTests -Dcheckstyle.skip -Dspring-javaformat.skip=true package > $W/build-$1.log 2>&1 || { echo "BUILD FAIL $1"; tail -30 $W/build-$1.log; return 1; }
  jar=$(ls target/spring-petclinic-*.jar | grep -v original | head -1)
  set -m
  java -jar "$jar" --server.port="$port" > $W/service-$1.log 2>&1 &
  pgid=$!
  set +m
  echo "PGID_$1=$pgid"
  for _ in $(seq 1 120); do curl -fs $base/actuator/health >/dev/null 2>&1 && break; sleep 1; done
  curl -fs $base/actuator/health >/dev/null || return 1
  lp=$(lsof -nP -t -iTCP:$port -sTCP:LISTEN)
  echo "LISTEN=$lp GROUP=$(ps -o pgid= -p $lp | tr -d ' ')"
}
probe() {
  loc=$(curl -s -D - -o /dev/null $base/owners/new -d firstName=Probe -d lastName=Probe$1 -d address=a -d city=OldCity -d telephone=0987654321 | tr -d '\r' | awk '/^Location:/{print $2}')
  id=${loc##*/}
  code=$(curl -s -o /dev/null -w '%{http_code}' $base/owners/$id/edit -d firstName=Probe -d lastName=Probe$1 -d address=a -d city=NewCity -d telephone=0987654321)
  echo "PROBE_$1 id=$id edit=$code OldCity=$(curl -s $base/owners/$id | grep -c OldCity) NewCity=$(curl -s $base/owners/$id | grep -c NewCity)"
}
runtest() {
  mvn -o -B -Pblackbox -Dpetclinic.base-url="$base" -Dcheckstyle.skip -Dspring-javaformat.skip=true -Dtest='WebFlowIT#updateOwnerRedirectsAndPersists' -Dsurefire.failIfNoSpecifiedTests=false test > $W/test-$1.log 2>&1
  echo "TEST_$1 exit=$?"; grep -E "Tests run:|BUILD|FAIL|ERROR" $W/test-$1.log | head -15
}
start base || { echo "START FAIL"; exit 1; }
probe base; runtest base; stop
f=src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java
echo "LINE156: $(sed -n 156p $f)"
sed -i '' '156{/this\.owners\.save(owner);/d;}' $f
git diff --stat; git diff
start mut || { echo "START FAIL mut"; exit 1; }
probe mut; runtest mut; stop
git checkout -- $f; echo "RESTORED: [$(git status --porcelain --untracked-files=no)]"
echo "PORT_AFTER: [$(lsof -nP -t -iTCP:$port -sTCP:LISTEN)]"
