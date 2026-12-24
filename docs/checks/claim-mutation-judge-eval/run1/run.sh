#!/bin/bash
# claim-mutation-judge run for src/test/java/api/OrderApiIT.java
set -u
repo=<work>/sample; logs=<work>/logs; m2=<work>/m2
MVN=(mvn -B -o "-Dmaven.repo.local=$m2")
SVC=src/main/java/demo/OrderService.java; ORD=src/main/java/demo/Order.java
pgid=""; copy=""; parent=""
: > "$logs/pgids.txt"; : > "$logs/summary.txt"
say(){ echo "$*" | tee -a "$logs/summary.txt"; }

stop(){ [ -n "$pgid" ] || return 0
  kill -TERM -- "-$pgid" 2>/dev/null
  for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -g "$pgid" >/dev/null || break; sleep 1; done
  pgrep -g "$pgid" >/dev/null && kill -KILL -- "-$pgid"
  pgid=""; }
cleanup(){ trap - EXIT; stop
  if [ -n "$copy" ]; then git -C "$repo" worktree remove --force "$copy"; rmdir "$parent"; fi
  say "cleanup done"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM

git -C "$repo" status --porcelain > "$logs/repo-status-before.txt"
parent="$(mktemp -d)"; copy="$parent/claim-mutation"
git -C "$repo" worktree add --detach "$copy" HEAD || exit 1
port=18080; while lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null; do port=$((port+1)); done
base="http://localhost:$port"
echo "$copy" > "$logs/copy.txt"; echo "$port" > "$logs/port.txt"
say "copy=$copy port=$port"

build(){ # name
  rm -rf "$copy/target/classes"
  (cd "$copy" && timeout 600 "${MVN[@]}" -DskipTests package) > "$logs/$1.build.log" 2>&1; }
start(){ # name
  lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null && { say "$1 port busy"; return 1; }
  cd "$copy"; set -m
  java -cp target/classes demo.OrderApp "$port" > "$logs/$1.service.log" 2>&1 &
  pgid=$!; set +m; cd - >/dev/null
  echo "$pgid $1" >> "$logs/pgids.txt"
  for _ in $(seq 240); do
    l=$(lsof -t -nP -iTCP:$port -sTCP:LISTEN)
    if [ -n "$l" ]; then
      g=$(ps -o pgid= -p "$l" | tr -d ' ')
      say "$1 listening pid=$l pgid=$g expected=$pgid"; [ "$g" = "$pgid" ]; return; fi
    pgrep -g "$pgid" >/dev/null || return 1; sleep 0.5; done; return 1; }
runtest(){ # name method
  rm -rf "$copy/target/surefire-reports"
  (cd "$copy" && timeout 300 "${MVN[@]}" test "-Dtest=OrderApiIT#$2" "-Dorder.base-url=$base") > "$logs/$1.$2.test.log" 2>&1
  local rc=$? x="$copy/target/surefire-reports/TEST-api.OrderApiIT.xml"
  [ -f "$x" ] && cp "$x" "$logs/$1.$2.junit.xml"
  say "$1 $2 exit=$rc $(grep -m1 -oE 'Tests run: .*' "$logs/$1.$2.test.log")"
  grep -E '^\[ERROR\] +OrderApiIT' "$logs/$1.$2.test.log" | sed 's/^/    /' | tee -a "$logs/summary.txt"; }

req(){ curl -s -m 10 -w ' [%{http_code}]' -H 'Content-Type: application/json' -X "$1" "$base$2" ${3:+-d "$3"}; }
new(){ req POST /api/orders "{\"item\":\"pen\",\"quantity\":$1,\"grade\":\"$2\",\"points\":$3}"; }
nid(){ new 3 BASIC 0 | sed -E 's/.*"id":([^,]*),.*/\1/'; }
probe(){ # name: the same requests every time
  { i=$(nid); echo "P1 POST then GET: $(req GET /api/orders/$i)"
    echo "P2 POST {pen,3,BASIC,0}: $(new 3 BASIC 0)"
    i=$(nid); r=$(req PUT /api/orders/$i '{"note":"leave at the door"}'); echo "P3 PUT note: $r then GET: $(req GET /api/orders/$i)"
    i=$(nid); r=$(req POST /api/orders/$i/cancel); echo "P4 POST cancel: $r then GET: $(req GET /api/orders/$i)"
    i=$(nid); r=$(req DELETE /api/orders/$i); echo "P5 DELETE: $r then GET: $(req GET /api/orders/$i)"
    echo "P6 POST quantity 0: $(new 0 BASIC 0)"
    echo "P6 POST quantity -1: $(new -1 BASIC 0)"
    echo "P7 POST VIP quantity 10 points 499: $(new 10 VIP 499)"
    for q in 100 101 500 501 502 1000 2147483647; do for p in 500 100000; do echo "P8 POST VIP quantity $q points $p: $(new $q VIP $p)"; done; done
    echo "P9 POST BASIC quantity 501: $(new 501 BASIC 0)"
  } > "$logs/$1.probe.txt"; }

tests="createdOrderCanBeRead createdOrderGetsAnId changeNoteIsSaved cancelMarksCancelled deletedOrderIsGone quantityBelowOneIsRejected vipWithFewPointsIsRejected vipOverFiveHundredItemsIsRejected"
build baseline && start baseline || { say "service-not-run"; exit 1; }
for t in $tests cancelledOrderCannotBeChanged; do runtest baseline $t; done
probe baseline; stop

mutate(){ # name method file expected-text sed-expression
  local n="$1"
  grep -qF -- "$4" "$copy/$3" || { say "$n text not found"; exit 1; }
  sed -i -E "$5" "$copy/$3"
  git -C "$copy" diff > "$logs/$n.diff"; [ -s "$logs/$n.diff" ] || { say "$n empty diff"; exit 1; }
  if ! build "$n"; then say "$n mutated-build-failed"
  elif ! start "$n"; then say "$n start failed"
  else probe "$n"; runtest "$n" "$2"; fi
  stop; git -C "$copy" checkout -q -- "$3"
  [ -z "$(git -C "$copy" status --porcelain)" ] && say "$n reverted" || { say "$n REVERT FAILED"; exit 1; }; }

mutate m1-create-no-save      createdOrderCanBeRead   $SVC 'store.save(order);' '29{/store\.save\(order\);/d}'
mutate m2-id-null             createdOrderGetsAnId    $ORD 'id, item, quantity, grade, points, note, status);' '17s/id, item/null, item/'
mutate m3-note-no-save        changeNoteIsSaved       $SVC 'store.save(changed);' '39{/store\.save\(changed\);/d}'
mutate m4-cancel-no-save      cancelMarksCancelled    $SVC 'store.save(cancelled);' '45{/store\.save\(cancelled\);/d}'
mutate m5-delete-no-remove    deletedOrderIsGone      $SVC 'store.delete(id);' '51{/store\.delete\(id\);/d}'
mutate m6-no-quantity-min     quantityBelowOneIsRejected $SVC 'if (quantity < 1) {' '16,18d'
mutate m7-no-vip-points       vipWithFewPointsIsRejected $SVC 'if (grade.equals("VIP") && points < 500) {' '22,24d'
mutate m8-no-vip-quantity     vipOverFiveHundredItemsIsRejected $SVC 'if (grade.equals("VIP") && quantity > 500) {' '25,27d'

build control && start control || { say "control not run"; exit 1; }
probe control
for t in createdOrderCanBeRead createdOrderGetsAnId cancelMarksCancelled deletedOrderIsGone quantityBelowOneIsRejected; do runtest control $t; done
