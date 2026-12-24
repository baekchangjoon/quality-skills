# claim-mutation-judge 보고서

- 범위: 파일 1개, 테스트 메서드 4개 중 4개 대상, 프로필 `restassured-blackbox`
- 결함 후보 3개 중 3개를 실행함 (읽기 세션 2회): 통과함 1, 실패함 2
- 지킴 1 · 지키지 않음 1 · 확인 못 함 2 · 판정 빠짐 0 · 버린 항목 0

이 보고서는 권고다. "지킴"과 "지키지 않음"은 결함을 넣어 테스트를 돌린 기록에서만 나온다. 기록은 에이전트가 적은 것이고, 스크립트는 인용한 줄이 있는지와 기록끼리 맞는지만 확인했다. "지킴"은 시도한 결함에 한해서이며 테스트가 충분하다는 보증이 아니다.

## 지키지 않음

### OwnerApiIT.updatePersists

- 위치: `src/test/java/api/OwnerApiIT.java:14`
- 테스트가 말하는 것: 수정하면 저장된다
- 통과한 결함: `src/main/java/demo/OwnerController.java:15` `matches(` — 전화번호 검사를 지운다
  - 실행: 통과함 (3번 중 3번 통과) · 결함을 넣어 돌림
  - 바꾼 뒤: `(변경) 전화번호 검사를 지운다`
  - 단언: `src/test/java/api/OwnerApiIT.java:26` `.statusCode(201)`
  - 종류: `existence-only`
  - 이유: 수정 뒤 GET이 상태 코드만 본다
  - 고치는 방법: 본문의 값을 확인한다
- 함께 시도한 결함: `src/main/java/demo/OwnerController.java:19` `owners.save(owner);` — save 호출을 지운다 (실패함 (3번 중 0번 통과))

## 지킴

| 테스트 | 위치 | 시도한 결함 | 실패한 단언 | 실행 | 비고 |
|---|---|---|---|---|---|
| OwnerApiIT.createReturnsId | `src/test/java/api/OwnerApiIT.java:25` | 전화번호 검사를 지운다 | `.statusCode(201)` | 실패함 (3번 중 0번 통과) |  |

## 확인 못 함

| 테스트 | 위치 | 이유 |
|---|---|---|
| OwnerApiIT.invalidAmount | `src/test/java/api/OwnerApiIT.java:32` | 외부 라이브러리 동작: 저장소에 대응하는 줄이 없다 |
| OwnerApiIT.skipped | `src/test/java/api/OwnerApiIT.java:38` | 기준 실행에서 이미 실패했다 |
