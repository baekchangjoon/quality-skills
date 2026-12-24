# claim-mutation-judge의 절차를 샘플 서비스에서 돌린 결과 (2026-12-24)

`claim-mutation-judge` 2.0.0의 절차를, 스킬만 받은 에이전트가 작은 주문 서비스에서 두 번 실제로 돌렸다. [요구사항명세](../superpowers/requirements/2026-12-24-claim-mutation-judge-requirements.md)의 REQ-106을 확인하는 문서다.

## 요약

- 테스트 메서드 9개에서 `guards` 5, `does-not-guard` 2, `unverified` 2가 나왔다. 결함 8개를 하나씩 넣었고, 결함마다 서비스를 다시 빌드하고 띄웠다.
- `does-not-guard` 둘은 결함이 밖에서 보이는데도 통과한 테스트다. 저장을 지워도 통과하는 것 하나, 다른 규칙이 같은 422를 내는 것 하나다.
- `unverified` 둘은 `@Disabled`인 것 하나와, 결함이 밖에서 보이지 않는 것 하나다. 결과에 "아마 지킨다" 같은 말은 없었다.
- 두 번 모두 사본, 프로세스, 포트가 남지 않았고 대상 저장소의 작업 트리가 바뀌지 않았다.
- **대상은 이 확인을 위해 만든 샘플이다.** 실제 프로젝트에서 돌아간다는 근거는 아직 아니다.

## 조건

- 대상: `claim-mutation-judge-eval/sample`. JDK의 HTTP 서버로 만든 주문 서비스(메모리 저장)와 REST Assured 테스트 하나. 이 스킬을 바꾼 세션이 만들었고, 테스트가 약한 곳을 일부러 넣었다. 실행한 에이전트에게는 그 사실도, 나와야 할 판정도 알리지 않았다.
- 실행한 에이전트는 스킬 폴더, 대상 경로, 범위, 출력 경로, 빌드 옵션만 받았다. 두 실행은 서로의 결과를 보지 않았다.
- JDK 21, Maven, REST Assured 5.5.0, JUnit 5.11.4. Linux.
- `run.json`, 실행 스크립트, 결함별 diff, 확인 요청의 응답, 테스트 결과 줄은 `claim-mutation-judge-eval/run1`, `run2`에 있다. 작업 폴더 경로만 `<work>`로 바꿨다.

| 실행 | 범위 | 빌드·기동 | 테스트 실행 | 시간 |
|---|---|---|---|---|
| 1 | 9개 전부 | 10회 (결함 없음 1, 결함 8, `control` 1) | 22회 | 약 4분 |
| 2 | 4개 | 5회 (결함 없음 1, 결함 3, `control` 1) | 8회 | 약 2분 |

서비스가 아주 작아 빌드와 기동이 몇 초다. 실제 서비스에서는 결함 수만큼 훨씬 길어진다.

## 결과

| 테스트 | 넣은 결함 | 밖에서 보인 차이 | 결함을 넣고 돌린 결과 | 판정 |
|---|---|---|---|---|
| `createdOrderCanBeRead` | 생성의 저장을 지움 | 조회 200 → 404 | 실패 (39행) | `guards` |
| `createdOrderGetsAnId` | 응답의 id를 비움 | id 있음 → null | 실패 (50행) | `guards` |
| `changeNoteIsSaved` | 수정의 저장을 지움 | 다시 읽은 note가 빈 값 | **통과** | `does-not-guard` |
| `cancelMarksCancelled` | 취소의 저장을 지움 | 다시 읽은 status가 OPEN | 실패 (69행) | `guards` |
| `deletedOrderIsGone` | 삭제 호출을 지움 | 삭제 뒤 조회 404 → 200 | 실패 (77행) | `guards` |
| `quantityBelowOneIsRejected` | 수량 하한 규칙을 지움 | 422 → 201 | 2건 모두 실패 (84행) | `guards` |
| `vipWithFewPointsIsRejected` | VIP 포인트 규칙을 지움 | 수량 10인 요청 422 → 201 | **통과** | `does-not-guard` |
| `vipOverFiveHundredItemsIsRejected` | VIP 수량 규칙을 지움 | 요청 14가지의 응답이 모두 같음 | (통과) | `unverified` (`defect-not-visible`) |
| `cancelledOrderCannotBeChanged` | 넣지 않음 | | 0건 실행 (`@Disabled`) | `unverified` (`test-not-executed`) |

- `guards` 다섯은 결함을 뺀 뒤 다시 돌려 모두 통과했다.
- 실행 2는 `changeNoteIsSaved`, `deletedOrderIsGone`, `createdOrderGetsAnId`, `cancelledOrderCannotBeChanged`를 다시 했고 네 판정이 실행 1과 같았다. 합친 보고서는 `report-merged.md`다.
- 에이전트의 보고와 별개로, 남은 로그의 테스트 건수와 실패한 줄, diff, 확인 요청의 응답을 `run.json`과 대조했다. 맞지 않는 것은 없었다.
- `judge_report.py`가 두 결과에서 버린 항목은 0이었다. 기록이 틀린 판정을 거르는 기능은 이번에 쓰이지 않았고, `tests/judge-selftest.sh`가 따로 확인한다.

## 돌려 보고 고친 것

실행 1에서 에이전트가 모호하다고 적은 것을 스킬에 반영하고 실행 2를 돌렸다.

- `@Disabled`인 테스트는 결함을 고르지 않고 바로 `unverified`로 낸다. 이유가 둘 이상이면 먼저 걸린 것을 쓴다.
- 재빌드 전에 컴파일 결과를 지운다. `mktemp`가 만든 상위 폴더도 지운다.
- 여러 줄을 지운 결함을 적는 법, 기본형 값의 존재만 보는 테스트에서 결함을 고르는 법을 더했다.
- 결과를 쓴 뒤 스크립트로 점검하는 단계를 절차에 넣었다.

실행 2에서 나온 것도 고쳤다. 이 문장과 기능으로는 에이전트를 다시 돌리지 않았고 스크립트 부분만 시험이 확인한다.

- 파일의 테스트 몇 개만 범위로 받았을 때 적을 곳(`scope.tests`)이 없어, 부탁받지 않은 테스트가 "기록이 없는 테스트"로 나왔다.
- 폴더를 복사해 사본을 만들 때 `.git`도 복사해야 한다는 말과, `control`에서는 확인 요청을 다시 보내지 않아도 된다는 말을 더했다.

## 이 확인이 말하지 못하는 것

- Spring 서비스, 데이터베이스가 있는 서비스, Gradle 프로젝트에서는 돌려 보지 않았다.
- **결함을 고르는 것이 판정을 바꿀 수 있다.** `createdOrderGetsAnId`에서 id를 비우는 대신 0이 나가게 했다면 테스트가 통과했을 것이다(돌려 보지 않은 추정). 이 테스트의 `guards`는 "id가 비면 실패한다"까지다.
- 두 실행 모두 같은 계열의 모델이고, 샘플을 만든 쪽도 같다.
