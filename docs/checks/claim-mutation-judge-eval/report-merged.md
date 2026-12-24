# claim-mutation-judge 보고서

- 범위: 파일 1개, 프로필 `restassured-blackbox`, 실행 결과 2개
- 지킴 5 · 지키지 않음 2 · 확인 못 함 2 · 실행마다 다름 0 · 기록 없음 0 · 버린 항목 0

"지킴"과 "지키지 않음"은 결함을 실제로 넣고 그 테스트를 돌렸다는 기록이 있는 것만이다. 넣어 본 결함 하나에 대한 결과이고, 다른 결함도 잡는다는 뜻은 아니다. "확인 못 함"과 "기록 없음"은 지킨다는 뜻도, 지키지 않는다는 뜻도 아니다.

실행 기록은 에이전트가 적은 것이다. 스크립트는 기록이 빠짐없고 서로 맞는지, 인용한 줄이 있는지만 확인했다.

## 지키지 않음

### OrderApiIT.changeNoteIsSaved

- 위치: `src/test/java/api/OrderApiIT.java:55`
- 종류: `write-not-read-back` · 확인한 실행: 2/2
- 테스트가 말하는 것: 메모를 바꾸면 저장된다
- 넣은 결함: `src/main/java/demo/OrderService.java:39` `store.save(changed);` — changeNote의 save 호출을 지운다
- 결함이 보인 요청: `PUT /api/orders/{id} {note: leave at the door} 뒤 GET /api/orders/{id}` — 결함 전 `note=leave at the door`, 결함 후 `note=빈 문자열`
- 결함을 넣고 돌린 결과: 통과 (1건 실행) — `mvn -B -o -Dmaven.repo.local=<work>/m2 test '-Dtest=OrderApiIT#changeNoteIsSaved' -Dorder.base-url=http://localhost:18080`
- 통과해 버린 단언: `src/test/java/api/OrderApiIT.java:61` `api().get("/api/orders/{id}", id).then().statusCode(200);`
- 이유: PUT 응답의 note는 저장하지 않아도 요청 값이 그대로 나오고, 뒤의 GET은 200만 확인한다
- 고치는 방법: 뒤의 GET 응답에서 note가 leave at the door인지 확인한다

### OrderApiIT.vipWithFewPointsIsRejected

- 위치: `src/test/java/api/OrderApiIT.java:89`
- 종류: `same-response-other-rule` · 확인한 실행: 1/2
- 테스트가 말하는 것: 포인트가 500 미만인 VIP 주문은 거절한다
- 넣은 결함: `src/main/java/demo/OrderService.java:22` `if (grade.equals("VIP") && points < 500) {` — VIP 포인트를 검사하는 if 블록(22-24줄)을 지운다
- 결함이 보인 요청: `POST /api/orders {pen,10,VIP,499}` — 결함 전 `422`, 결함 후 `201, points=499`
- 결함을 넣고 돌린 결과: 통과 (1건 실행) — `mvn -B -o -Dmaven.repo.local=<work>/m2 test '-Dtest=OrderApiIT#vipWithFewPointsIsRejected' -Dorder.base-url=http://localhost:18080`
- 통과해 버린 단언: `src/test/java/api/OrderApiIT.java:90` `.then().statusCode(422);`
- 이유: 테스트의 수량 101이 수량 상한 100도 어겨서, 포인트 규칙이 없어도 같은 422가 나온다
- 고치는 방법: 수량을 100 이하(예: 10)로 바꿔 포인트 규칙만 어기게 한다

## 확인 못 함

| 테스트 | 위치 | 이유 | 설명 | 비고 |
|---|---|---|---|---|
| OrderApiIT.vipOverFiveHundredItemsIsRejected | `src/test/java/api/OrderApiIT.java:95` | 결함이 밖에서 보이지 않음 | VIP 수량 규칙(OrderService.java 25-27줄)을 지워도 응답이 같았다. VIP로 수량 501, 502, 1000, 2147483647을 포인트 500과 100000으로 보내면 결함이 있든 없든 모두 422, 수량 101과 500도 모두 422, 수량 100은 모두 201이었다 | 추정: 앞의 수량 상한 규칙(OrderService.java 19줄, quantity > 100)이 먼저 422를 내서 가린다. 결함을 넣은 채 테스트를 돌렸을 때도 통과했다(1건) |
| OrderApiIT.cancelledOrderCannotBeChanged | `src/test/java/api/OrderApiIT.java:102` | 테스트가 실행되지 않음 | @Disabled("waiting for the refund API")가 붙어 있어 결함 없이 돌렸을 때 건너뛰었다(실행 0건, 건너뜀 1건) | changeNote에서 취소 상태를 검사하는 줄도 찾지 못했다 |

## 지킴

| 테스트 | 위치 | 넣은 결함 | 실패한 단언 | 실패 내용 | 확인한 실행 | 비고 |
|---|---|---|---|---|---|---|
| OrderApiIT.createdOrderCanBeRead | `src/test/java/api/OrderApiIT.java:35` | `src/main/java/demo/OrderService.java:29` create의 save 호출을 지운다 | `src/test/java/api/OrderApiIT.java:39` `.statusCode(200)` | 1 expectation failed. Expected status code <200> but was <404>. | 1/2 |  |
| OrderApiIT.createdOrderGetsAnId | `src/test/java/api/OrderApiIT.java:46` | `src/main/java/demo/Order.java:17` 응답 JSON의 id 자리에 id 대신 null을 넣는다 | `src/test/java/api/OrderApiIT.java:50` `.body("id", notNullValue());` | 1 expectation failed. JSON path id doesn't match. Expected: not null Actual: null | 2/2 | id가 int라서 id를 만드는 줄(OrderService의 store.nextId())을 지워도 id가 없어지지 않고 0이 된다. 그것으로는 claim이 거짓이 됐다고 말하기 어려워 응답에서 id가 비는 변경을 골랐다. toJson은 다른 응답도 함께 쓴다 |
| OrderApiIT.cancelMarksCancelled | `src/test/java/api/OrderApiIT.java:66` | `src/main/java/demo/OrderService.java:45` cancel의 save 호출을 지운다 | `src/test/java/api/OrderApiIT.java:69` `api().get("/api/orders/{id}", id).then().body("status", equalTo("CANCELLED"));` | 1 expectation failed. JSON path status doesn't match. Expected: CANCELLED Actual: OPEN | 1/2 |  |
| OrderApiIT.deletedOrderIsGone | `src/test/java/api/OrderApiIT.java:74` | `src/main/java/demo/OrderService.java:51` delete의 삭제 호출을 지운다 | `src/test/java/api/OrderApiIT.java:77` `api().get("/api/orders/{id}", id).then().statusCode(404);` | 1 expectation failed. Expected status code <404> but was <200>. | 2/2 |  |
| OrderApiIT.quantityBelowOneIsRejected | `src/test/java/api/OrderApiIT.java:83` | `src/main/java/demo/OrderService.java:16` 수량 하한을 검사하는 if 블록(16-18줄)을 지운다 | `src/test/java/api/OrderApiIT.java:84` `.then().statusCode(422);` | 1 expectation failed. Expected status code <422> but was <201>. | 1/2 | 매개변수 0과 -1 두 건이 모두 같은 줄에서 실패했다 |
