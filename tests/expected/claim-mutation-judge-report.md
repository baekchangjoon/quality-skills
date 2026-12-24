# claim-mutation-judge 보고서

- 범위: 파일 3개, 프로필 `restassured-blackbox`, 실행 결과 2개
- 지킴 1 · 지키지 않음 2 · 확인 못 함 3 · 실행마다 다름 1 · 기록 없음 1 · 버린 항목 4

"지킴"과 "지키지 않음"은 결함을 실제로 넣고 그 테스트를 돌렸다는 기록이 있는 것만이다. 넣어 본 결함 하나에 대한 결과이고, 다른 결함도 잡는다는 뜻은 아니다. "확인 못 함"과 "기록 없음"은 지킨다는 뜻도, 지키지 않는다는 뜻도 아니다.

실행 기록은 에이전트가 적은 것이다. 스크립트는 기록이 빠짐없고 서로 맞는지, 인용한 줄이 있는지만 확인했다.

## 지키지 않음

### FormsIT.qualified

- 위치: `src/test/java/api/FormsIT.java:17`
- 종류: `claim-not-asserted` · 확인한 실행: 2/2
- 테스트가 말하는 것: a 화면이 뜬다
- 넣은 결함: `src/main/java/demo/OwnerController.java:19` `owners.save(owner);` — save 호출을 지운다
- 결함이 보인 요청: `GET /owners/1` — 결함 전 `city=Elsewhere`, 결함 후 `city=Seoul`
- 결함을 넣고 돌린 결과: 통과 (1건 실행) — `./mvnw -Dtest=OwnerApiIT#updatePersists test`
- 통과해 버린 단언: `src/test/java/api/FormsIT.java:18` `get("/a")`
- 이유: 수정 뒤 GET이 상태 코드만 본다
- 고치는 방법: 수정 뒤 GET에서 바꾼 값을 확인한다

### OwnerApiIT.updatePersists

- 위치: `src/test/java/api/OwnerApiIT.java:14`
- 종류: `write-not-read-back` · 확인한 실행: 2/2
- 테스트가 말하는 것: 수정하면 저장된다
- 넣은 결함: `src/main/java/demo/OwnerController.java:19` `owners.save(owner);` — save 호출을 지운다
- 결함이 보인 요청: `GET /owners/1` — 결함 전 `city=Elsewhere`, 결함 후 `city=Seoul`
- 결함을 넣고 돌린 결과: 통과 (1건 실행) — `./mvnw -Dtest=OwnerApiIT#updatePersists test`
- 통과해 버린 단언: `src/test/java/api/OwnerApiIT.java:19` `.statusCode(302);`
- 이유: 상태 코드만 본다 | 본문은 보지 않는다
- 고치는 방법: 수정 뒤 GET에서 바꾼 값을 확인한다

## 실행마다 결과가 다른 것

| 테스트 | 위치 | 실행 | 결과 | 넣은 결함 |
|---|---|---|---|---|
| FormsIT.generic | `src/test/java/api/FormsIT.java:26` | 1 | guards | src/main/java/demo/OwnerController.java:19 save 호출을 지운다 |
| FormsIT.generic | `src/test/java/api/FormsIT.java:26` | 2 | does-not-guard | src/main/java/demo/OwnerController.java:19 save 호출을 지운다 |

## 확인 못 함

| 테스트 | 위치 | 이유 | 설명 | 비고 |
|---|---|---|---|---|
| FormsIT.nested | `src/test/java/api/FormsIT.java:35` | 실행 기록이나 근거가 맞지 않음 | run.control이 없다 |  |
| OwnerApiIT.invalidAmount | `src/test/java/api/OwnerApiIT.java:32` | 결함이 밖에서 보이지 않음 | amount=0 과 amount=-1 을 보냈지만 둘 다 결함 전후 400 이다 | 추정: 다른 검증이 같은 400 을 낸다 |
| OwnerApiIT.skipped | `src/test/java/api/OwnerApiIT.java:38` | 테스트가 실행되지 않음 | @Disabled 가 붙어 있다 |  |

## 기록이 없는 테스트

| 테스트 메서드 | 위치 |
|---|---|
| FormsIT.sameLine | `src/test/java/api/FormsIT.java:21` |

## 버린 항목

| 실행 | 테스트 | 이유 |
|---|---|---|
| 1 | FormsIT.nested | 판정을 받아들이지 않음: run.control이 없다 |
| 1 | OwnerApiIT.ghost | 테스트 메서드를 찾지 못함: ghost |
| 2 | FormsIT.nested | 판정을 받아들이지 않음: run.control이 없다 |
| 2 | OwnerApiIT.ghost | 테스트 메서드를 찾지 못함: ghost |

## 읽지 않은 파일

| 파일 | 이유 |
|---|---|
| `src/test/java/demo/PriceCalculatorTest.java` | 프로필 없음 |

## 지킴

| 테스트 | 위치 | 넣은 결함 | 실패한 단언 | 실패 내용 | 확인한 실행 | 비고 |
|---|---|---|---|---|---|---|
| OwnerApiIT.createReturnsId | `src/test/java/api/OwnerApiIT.java:25` | `src/main/java/demo/OwnerController.java:19` save 호출을 지운다 | `src/test/java/api/OwnerApiIT.java:19` `.statusCode(302);` | Expected: Elsewhere, Actual: Seoul | 2/2 | notNullValue 는 값이 맞는지는 보지 않는다 |
