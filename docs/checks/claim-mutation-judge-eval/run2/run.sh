#!/bin/bash
# claim-mutation-judge run: baseline -> one defect at a time -> control -> cleanup
src=<work>/sample
logs=<work>/logs2
port=18473
mvnc=(mvn -B -o -Dmaven.repo.local=<work>/m2)
export GIT_OPTIONAL_LOCKS=0
cls=OrderApiIT
base=http://localhost:$port
tmp="$(mktemp -d)"; copy="$tmp/claim-mutation"; pgid=""
: > "$logs/pgids.txt"; echo "$copy" > "$logs/copy.txt"; echo "$port" > "$logs/port.txt"
exec > >(tee "$logs/run.log") 2>&1

stop() {
  [ -n "$pgid" ] || return 0
  kill -TERM -- "-$pgid" 2>/dev/null
  for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -g "$pgid" >/dev/null || break; sleep 1; done
  pgrep -g "$pgid" >/dev/null && kill -KILL -- "-$pgid"
  wait "$pgid" 2>/dev/null
  pgid=""
}
cleanup() { stop; rm -rf "$copy"; rmdir "$tmp"; echo "cleaned $copy"; }
trap cleanup EXIT
trap 'exit 130' INT TERM

start() { # name
  rm -rf "$copy/target"
  (cd "$copy" && timeout 600 "${mvnc[@]}" -DskipTests package) > "$logs/build-$1.log" 2>&1 || { echo "[$1] BUILD FAILED"; return 1; }
  if lsof -nP -iTCP:$port -sTCP:LISTEN; then echo "[$1] PORT BUSY"; return 1; fi
  set -m
  java -cp "$copy/target/classes" demo.OrderApp $port > "$logs/service-$1.log" 2>&1 &
  pgid=$!
  set +m
  echo "$pgid" >> "$logs/pgids.txt"
  for _ in $(seq 120); do
    lp=$(lsof -nP -t -iTCP:$port -sTCP:LISTEN)
    [ -n "$lp" ] && break
    kill -0 $pgid 2>/dev/null || break
    sleep 1
  done
  [ -n "$lp" ] && [ "$(ps -o pgid= -p "$lp" | tr -d ' ')" = "$pgid" ] || { echo "[$1] SERVICE NOT UP (listener=$lp pgid=$pgid)"; return 1; }
  echo "[$1] service up, listener pid $lp in group $pgid"
}
req() { curl -sS --noproxy '*' -m 20 -H 'Content-Type: application/json' -w ' [%{http_code}]' "$@"; echo; }
mk() { req -X POST -d '{"item":"pen","quantity":3,"grade":"BASIC","points":0}' $base/api/orders; }
probe() { # stage test
  { case $2 in
    changeNoteIsSaved)   r=$(mk); echo "POST $r"; id=$(sed -n 's/.*"id":\([0-9]*\).*/\1/p' <<<"$r")
      echo "PUT $id $(req -X PUT -d '{"note":"leave at the door"}' $base/api/orders/$id)"; echo "GET $id $(req $base/api/orders/$id)";;
    deletedOrderIsGone)  r=$(mk); echo "POST $r"; id=$(sed -n 's/.*"id":\([0-9]*\).*/\1/p' <<<"$r")
      echo "GET $id $(req $base/api/orders/$id)"; echo "DELETE $id $(req -X DELETE $base/api/orders/$id)"; echo "GET $id $(req $base/api/orders/$id)";;
    createdOrderGetsAnId) echo "POST $(mk)";;
  esac; } 2>&1 | tee "$logs/probe-$1-$2.txt" | sed "s/^/[$1] probe $2: /"
}
run_test() { # stage test ; sets rc
  rm -rf "$copy/target/surefire-reports"
  (cd "$copy" && timeout 300 "${mvnc[@]}" test -Dorder.base-url=$base "-Dtest=$cls#$2") > "$logs/test-$1-$2.log" 2>&1; rc=$?
  cp "$copy/target/surefire-reports/TEST-api.$cls.xml" "$logs/test-$1-$2.xml" 2>/dev/null
  echo "[$1] test $2 rc=$rc $(grep -m1 'Tests run:' "$logs/test-$1-$2.log")"
}
tests=(changeNoteIsSaved deletedOrderIsGone createdOrderGetsAnId)
mutate() {
  case $1 in
    changeNoteIsSaved)    mfile=src/main/java/demo/OrderService.java; sed -i '39{/store\.save(changed);/d}' "$copy/$mfile";;
    deletedOrderIsGone)   mfile=src/main/java/demo/OrderService.java; sed -i '51{/store\.delete(id);/d}' "$copy/$mfile";;
    createdOrderGetsAnId) mfile=src/main/java/demo/Order.java; sed -i -e '16s/\\"id\\":%d,//' -e '17s/id, item/item/' "$copy/$mfile";;
  esac
}

git -C "$src" status --porcelain > "$logs/status-before.txt"
cp -a "$src" "$copy" || exit 1

start baseline || exit 1
ok=()
for t in "${tests[@]}"; do run_test baseline $t; [ $rc = 0 ] && ok+=($t); done
for t in "${ok[@]}"; do probe baseline $t; done
stop

failed=()
for t in "${ok[@]}"; do
  mutate $t
  git -C "$copy" diff > "$logs/mutation-$t.diff"; cat "$logs/mutation-$t.diff"
  if start "mutated-$t"; then probe mutated $t; run_test mutated $t; [ $rc = 0 ] || failed+=($t); fi
  stop
  cp "$src/$mfile" "$copy/$mfile"
  git -C "$copy" diff --quiet && echo "[reverted] $t" || { echo "REVERT FAILED"; exit 1; }
done

if [ ${#failed[@]} -gt 0 ]; then
  start control && for t in "${failed[@]}"; do run_test control $t; done
  stop
fi
