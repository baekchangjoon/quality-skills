# claim-mutation-judge 보고서

- 범위: 파일 3개, 테스트 메서드 9개 중 7개 판정, 프로필 `restassured-blackbox`
- 판정 2회, 2회 이상 일치한 판정만 씀 · 확인(결함을 넣어 실행): 확인됨 1, 반증됨 1
- 지킴 1 (비고 있음 1) · 지키지 않음 2 · 테스트로 고칠 수 없음 1 · 판단 못 함 1 · 반증됨 1 · 실행마다 다름 1 · 판정 빠짐 1 · 버린 항목 2

이 보고서는 권고다. 모델이 코드를 읽고 낸 판정이며, 인용한 줄이 실제로 있는지만 확인했다. "지킴"은 모델이 그렇게 판단했다는 뜻이고, 테스트가 충분하다는 보증이 아니다. "확인"은 에이전트가 결함을 넣어 돌려 봤다고 적은 것이다.

## 지키지 않음

### FormsIT.qualified

- 위치: `src/test/java/api/FormsIT.java:17`
- 종류: `claim-not-asserted` · 확신: `medium` · 일치: 2/2 · 확인: 하지 않음
- 테스트가 말하는 것: a 화면이 뜬다
- 단언: `src/test/java/api/FormsIT.java:18` `get("/a")`
- 통과하게 되는 결함: `src/main/java/demo/OwnerController.java:19` `owners.save(owner);` — save 호출을 지운다
- 이유: 상태 코드만 본다 | 본문은 보지 않는다
- 고치는 방법: 수정 뒤 GET에서 바꾼 값을 확인한다

### OwnerApiIT.updatePersists

- 위치: `src/test/java/api/OwnerApiIT.java:14`
- 종류: `write-not-read-back` · 확신: `high` · 일치: 2/2 · 확인: 확인됨
- 테스트가 말하는 것: 수정하면 저장된다
- 단언: `src/test/java/api/OwnerApiIT.java:19` `.statusCode(302);`
- 통과하게 되는 결함: `src/main/java/demo/OwnerController.java:19` `owners.save(owner);` — save 호출을 지운다
- 이유: 수정 뒤 GET이 상태 코드만 본다
- 고치는 방법: 수정 뒤 GET에서 바꾼 값을 확인한다
- 확인 기록: `./mvnw -Dtest=OwnerApiIT#updatePersists test` — GET /owners/1 의 city 가 결함 전 Elsewhere, 결함 후 Seoul

## 테스트로 고칠 수 없는 것

### OwnerApiIT.invalidAmount

- 위치: `src/test/java/api/OwnerApiIT.java:32` · 일치: 2/2
- 테스트가 말하는 것: 잘못된 금액은 거절된다
- 제품 코드: `src/main/java/demo/OwnerController.java:15` `matches(`
- 이유: 다른 규칙에 가려 밖에서 구분할 수 없다

## 판단 못 함

| 테스트 | 위치 | 이유 |
|---|---|---|
| OwnerApiIT.skipped | `src/test/java/api/OwnerApiIT.java:38` | 처리 코드를 찾지 못했다 |

## 실행마다 판정이 다른 것

| 테스트 | 위치 | 실행별 판정 |
|---|---|---|
| FormsIT.generic | `src/test/java/api/FormsIT.java:26` | 1: guards, 2: does-not-guard |

## 판정이 빠진 테스트

| 테스트 메서드 | 위치 |
|---|---|
| FormsIT.nested | `src/test/java/api/FormsIT.java:35` |

## 반증된 지적

| 테스트 | 위치 | 넣은 결함 | 기록 |
|---|---|---|---|
| FormsIT.sameLine | `src/test/java/api/FormsIT.java:21` | save 호출을 지운다 | 결함을 넣자 테스트가 실패했다 |

## 버린 항목

| 실행 | 테스트 | 이유 |
|---|---|---|
| 1 | OwnerApiIT.ghost | 테스트 메서드를 찾지 못함: ghost |
| 2 | OwnerApiIT.ghost | 테스트 메서드를 찾지 못함: ghost |

## 읽지 않은 파일

| 파일 | 이유 |
|---|---|
| `src/test/java/demo/PriceCalculatorTest.java` | 프로필 없음 |

## 지킴

| 테스트 | 위치 | 잡는 결함 | 실행 확인 | 비고 |
|---|---|---|---|---|
| OwnerApiIT.createReturnsId | `src/test/java/api/OwnerApiIT.java:25` | 저장을 빼면 다시 읽은 값이 달라 실패한다 | 하지 않음 | notNullValue 는 값이 맞는지는 보지 않는다 |
