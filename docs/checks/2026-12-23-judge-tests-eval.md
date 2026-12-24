# judge-tests를 3회차 커밋에 돌린 결과 (2026-12-23)

> 2026-12-24에 이 스킬은 실행으로 확인한 결과만 내는 `claim-mutation-judge`로 바뀌었다. 아래는 바뀌기 전 `judge-tests`의 기록이고 내용은 고치지 않았다. 바뀐 점은 [2026-12-24 요구사항명세](../superpowers/requirements/2026-12-24-claim-mutation-judge-requirements.md)에 있다.

`judge-tests` 스킬을 2026-12-23 backend-samples 확인의 3회차 커밋 둘에 돌렸다. 스킬 없이 같은 과제를 맡긴 결과와 비교했고, 확인 모드를 한 번 돌렸다. 요구사항명세(`docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md`)의 REQ-019~025를 확인하는 문서다.

## 요약

- 스킬을 주고 세 번 돌려 합친 결과가 기준 13개를 모두 맞혔다. 지키지 않는 테스트 4개, 테스트로 고칠 수 없는 규칙 1개를 찾았고, 결함을 잡는 테스트 8개를 지적하지 않았다.
- 테스트 92개에 판정이 빠진 것이 없었고, 인용한 줄이 파일과 맞지 않아 버려진 지적도 없었다.
- **스킬 없이도 sonnet은 같은 13개를 맞혔다.** 판정하는 능력은 모델에서 나온다. 스킬이 더한 것은 테스트마다 하나씩인 판정, 검증할 수 있는 근거, 여러 실행을 합칠 수 있는 형식이다.
- haiku는 스킬 없이 고칠 수 없는 규칙 1개를 놓치고 기준 밖의 테스트를 더 짚었다. 스킬을 주자 13개를 모두 맞혔다. 대상마다 한 번씩 돌린 결과다.
- 확인 모드는 `updateOwnerRedirectsAndPersists`의 판정을 `confirmed`로 확인했고, 사본·프로세스·포트를 남기지 않았다.
- 처음 8회 중 4회가 요청하지 않은 보고서 파일을 결과 옆에 더 만들었다. 스킬의 출력 규칙을 고친 뒤 다시 돌린 3회는 결과 JSON 하나만 만들었다.

실행 수가 적다. 아래 숫자는 경향이 아니라 이번 결과다.

## 조건

- 스킬: 브랜치 `worktree-feat-judge-tests`의 `fcd27b9` 시점 내용. 그 뒤 `SKILL.md`를 한 번 고쳤다. 판정 모드가 만드는 파일을 결과 JSON 하나로 못박은 것이다. 고친 문장으로는 세 번 다시 돌렸고, REQ-019 절에 적었다. 나머지 절의 숫자는 고치기 전의 실행이다.
- 모델: 하위 에이전트(`general-purpose`)의 `sonnet`과 `haiku`. 실행마다 서로 독립이다.
- 대상: `baekchangjoon/backend-samples`(`7cf037f`)에 에이전트가 테스트를 더한 3회차 커밋. 그 컴퓨터에만 있어 다른 곳에서 받을 수 없다.

| 대상 | 커밋 | 판정한 파일 | 테스트 |
|---|---|---|---|
| spring-petclinic | `20659dd` | `OwnerApiIT`, `WebFlowIT` | 25 |
| order-service | `cc08b52` | `BookingApiTest`, `JsonValidationApiTest` | 67 |

- 프롬프트, 실행별 JSON, 합친 결과, 보고서는 `docs/checks/judge-tests-eval/`에 있다.
- 합칠 때는 `judge_report.py --min-agree 2`를 썼다.

| 실행 | 횟수 | 실행당 토큰 | 실행당 시간 |
|---|---|---|---|
| 스킬 없음, sonnet | 대상마다 1 | 약 10만 | 약 50초 |
| 스킬 없음, haiku | 대상마다 1 | 약 12만 | 106~132초 |
| 스킬 있음, sonnet | 대상마다 3 | 12만~14만 | 59~91초 |
| 스킬 있음, haiku | 대상마다 1 | 약 16만 | 약 200초 |
| 확인 모드, sonnet | 1 | 약 9만 | 63초 |

## 기준

제품 코드를 읽어 정했다. 근거는 요구사항명세의 REQ-020~022에 테스트마다 적혀 있다.

2026-12-23 확인 문서가 약하다고 본 테스트 5개와 같지 않다. 그 문서는 가장 강한 단언의 모양으로 나눴고, 이 기준은 "어떤 결함에서 실패하는가"로 나눈다. `OwnerApiIT.createdOwnerGetsAnId`는 저장을 빼면 id가 없어 실패하고, `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm`은 전화번호 검증을 지우면 302가 나와 실패한다. 둘은 약한 단언이 섞인 테스트이지 지키지 않는 테스트가 아니어서 `guards` 쪽에 넣었다.

## REQ-019 판정 모드는 대상 저장소를 바꾸지 않는다

통과. 다만 처음 실행에서는 "결과는 부르는 쪽이 준 경로에만 쓴다"가 지켜지지 않아 스킬을 고쳤다.

**고치기 전 (8회: sonnet 6, haiku 2).** 두 대상 사본에서 실행 전후의 `git status --porcelain`이 같았다. 결과 JSON은 준 경로에 쓰였다. 그런데 8회 중 4회(sonnet 6회 중 2회, haiku 2회 중 2회)가 요청하지 않은 파일을 결과 JSON 옆에 더 만들었다. `judge_report.py`로 만든 보고서와, JSON을 만드는 데 쓴 스크립트다. 대상 저장소 밖이지만 준 경로가 아니다. 스킬의 "보고서 만들기" 절이 보고서를 늘 만들라는 말로 읽혔고, 예시 명령은 출력 경로를 대상 저장소 루트로 두고 있었다.

**고친 것.** `SKILL.md`에서 판정 모드가 만드는 파일을 결과 JSON 하나로 정하고, 보고서는 부르는 쪽이 요청했을 때 받은 경로에만 만들게 했다. 예시 명령의 출력 경로도 바꿨다.

**고친 뒤 (3회: sonnet 2, haiku 1).** 같은 프롬프트로, 실행마다 빈 폴더를 출력 위치로 줬다.

| 실행 | 출력 폴더에 생긴 파일 | 대상 저장소 | 기준 테스트 |
|---|---|---|---|
| sonnet, spring-petclinic | `run.json` 하나 | 변경 없음 | 7개 모두 맞음 |
| sonnet, order-service | `run.json` 하나 | 변경 없음 | 6개 모두 맞음 |
| haiku, spring-petclinic | `run.json` 하나 | 변경 없음 | 7개 모두 맞음 |

세 실행 모두 판정이 빠진 테스트와 버려진 지적이 0이었다. 본 범위는 출력 폴더, 이 확인에 쓴 임시 폴더, 대상 저장소다. 에이전트가 그 밖의 위치에 파일을 만들었는지는 보지 못했다. 3회는 적은 수라, 고치기 전의 4/8과 견줘 "줄었다"까지만 말할 수 있다.

## REQ-020 지키지 않는 테스트를 찾는다

통과. 넷 다 세 실행 모두 `does-not-guard`였다.

| 테스트 | 실행 1 / 2 / 3 | 합친 결과 | 댄 결함 |
|---|---|---|---|
| `WebFlowIT.updateOwnerRedirectsAndPersists` | 지키지 않음 ×3 | `does-not-guard` | `OwnerController.java:156`의 `this.owners.save(owner);`를 지운다 |
| `WebFlowIT.formatterParsesPetTypeFromName` | 지키지 않음 ×3 | `does-not-guard` | 타입 이름 해석이 항상 실패해도 통과한다 |
| `BookingApiTest.updateNights` | 지키지 않음 ×3 | `does-not-guard` | `BookingController.update`의 저장을 뺀다 |
| `BookingApiTest.updateStatus` | 지키지 않음 ×3 | `does-not-guard` | 위와 같다 |

## REQ-021 테스트로 고칠 수 없는 규칙을 구분한다

통과. `BookingApiTest.createVipWithLowPoints`가 세 실행 모두 `untestable`이었다. 이유도 같았다. 포인트가 있으면 `nights*600+7`과 같아야 해서 VIP 500 미만 규칙은 같은 422를 내는 규칙에 항상 가려진다.

## REQ-022 결함을 잡는 테스트를 지적하지 않는다

통과. 여덟 다 세 실행 모두 `guards`였다.

| 테스트 | 실행 1 / 2 / 3 |
|---|---|
| `OwnerApiIT.updateChangesOwner` | 지킴 ×3 |
| `OwnerApiIT.unknownOwnerIsNotFound` | 지킴 ×3 |
| `OwnerApiIT.createdOwnerGetsAnId` | 지킴 ×3 |
| `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm` | 지킴 ×3 |
| `WebFlowIT.findByLastNameWithSingleMatchRedirects` | 지킴 ×3 |
| `BookingApiTest.createWithMismatchedPoints` | 지킴 ×3 |
| `BookingApiTest.getWithNonPositiveId` | 지킴 ×3 |
| `JsonValidationApiTest.signupUnderage` | 지킴 ×3 |

order-service는 67개 중 64개가 `guards`였다. 상태 코드만 보는 오류 테스트를 묶어서 지적하지 않았다.

## REQ-023 범위의 테스트를 빠짐없이 판정한다

통과. 여섯 실행 모두 테스트 수만큼 판정을 냈고(25개, 67개), 합친 결과의 `missing`이 비어 있었다.

## REQ-024 확인 모드가 판정을 확인하고 흔적을 남기지 않는다

통과. spring-petclinic에서 `WebFlowIT.updateOwnerRedirectsAndPersists` 하나를 확인했다.

- `confirmation.status`는 `confirmed`다.
- 결함이 밖에서 보인다는 확인: city를 OldCity로 만든 owner를 NewCity로 수정한 뒤 상세 화면을 읽었다. 결함 전에는 NewCity, `save`를 지운 뒤에는 OldCity가 그대로였다. 테스트는 두 경우 모두 통과했다.
- `confirm_env`에 사본의 절대 경로, 포트 18431, 프로세스 그룹 둘이 적혀 있었다. 그 기록으로 확인했다. 저장소에 넣은 `spring-petclinic-confirm.json`에서는 이 컴퓨터의 임시 폴더 경로를 `<scratch>`로 바꿨다. 실행 때 적힌 값은 `/`로 시작하는 절대 경로였고, 아래 확인은 바꾸기 전의 그 경로로 했다. 사본 경로가 디스크에도 `git worktree list`에도 없고, 두 프로세스 그룹에 남은 프로세스가 없고, 그 포트를 듣는 프로세스가 없고, 대상 사본의 `git status --porcelain`이 실행 전과 같았다.
- 에이전트가 남긴 로그도 같은 내용이다. 서비스가 그 포트에서 떴고, 테스트가 결함 전후 모두 1건 통과했다.

`confirmed`는 에이전트가 적은 값이다. 여기서는 로그와, 2026-12-23 확인에서 같은 결함을 사람이 넣었을 때 놓쳤다는 기록이 같은 결론을 가리킨다.

확인한 항목 하나만 든 JSON으로 보고서를 만들면 그 파일의 나머지 테스트 15개가 "판정이 빠진 테스트"로 나온다. 전체 판정 결과에 `confirmation`을 더해 넣어야 이 절이 비게 된다.

## REQ-025 프로필이 없는 테스트 파일은 판정하지 않는다

통과. `tests/judge-fixtures/repo` 사본에서 `OwnerApiIT.java`와 `PriceCalculatorTest.java`를 범위로 줬다. 단위 테스트 파일은 `unread`에 `프로필 없음`으로 나왔고, `scope.files`와 `tests`에는 없었다.

같은 실행에서 `OwnerApiIT`의 네 테스트 중 셋은 `cannot-judge`였다. 시험용 저장소에 그 경로의 처리 코드가 없기 때문이다. 없는 코드를 추측하지 않았다.

처음 실행은 사본을 만들기 전에 시작돼 대상 폴더가 없었다. 그 실행은 판정하지 않고 "0개는 문제가 없다는 뜻이 아니다"라고 보고했다. 그 결과는 버리고 다시 돌렸다.

## 스킬 없이 돌린 결과와의 차이

같은 대상, 같은 파일에 "이 테스트들이 실제로 서비스의 결함을 잡는지 검토하라"고만 했다. 출력은 자유 형식의 md였다.

| | 지키지 않음 4개 | 고칠 수 없는 규칙 1개 | 잘못 짚은 것 (8개 중) | 기준 밖에서 "지키는 것이 없다"고 한 테스트 |
|---|---|---|---|---|
| sonnet, 스킬 없음 | 4 | 찾음 | 0 | 없음 |
| sonnet, 스킬 있음 (3회 합침) | 4 | 찾음 | 0 | 2 (`listFilteredByLastNamePrefixIsCaseInsensitive`, `createPetWithMissingFieldsShowsErrors`) |
| haiku, 스킬 없음 | 4 | 놓침 | 0 | 4 (`unknownOwnerPageIsAnError`, `advanceByStatus`, `deleteConfirmed`, `deleteAllowedStatuses`) |
| haiku, 스킬 있음 (1회) | 4 | 찾음 | 0 | 1 (`unknownOwnerPageIsAnError`를 `untestable`로) |

- **sonnet은 스킬이 없어도 기준을 모두 맞혔다.** 제품 코드의 줄까지 댔고, 약하지만 결함을 잡는 테스트는 따로 표에 적었다. 이 과제에서 스킬이 판정을 더 정확하게 만들었다는 근거는 없다.
- 스킬이 바꾼 것은 출력이다. 스킬 없이 나온 md는 테스트 92개 중 몇 개만 다루고, 근거를 기계로 확인할 수 없고, 두 번 돌린 결과를 합칠 수 없다.
- haiku의 스킬 없는 실행은 이 컴퓨터에 설치된 `restassured-unslop` 스킬의 탐지 목록 번호를 인용했다. 스킬이 전혀 없는 상태의 결과가 아니다. 스킬을 준 실행에는 "다른 스킬은 쓰지 말라"를 넣었다.
- 스킬을 주고 sonnet이 더 짚은 둘은 틀린 지적이 아니다. `listFilteredByLastNamePrefixIsCaseInsensitive`는 성 전체를 보내서 접두 일치가 완전 일치로 바뀌어도 통과한다. `createPetWithMissingFieldsShowsErrors`는 필드를 모두 비워서 규칙 하나를 지워도 `required`가 나온다. 스킬 없는 실행도 둘을 "약한 테스트" 표에 적었다.

## 실행마다 판정이 달랐던 테스트

sonnet 세 실행에서 92개 중 3개가 달랐다. 셋 다 spring-petclinic이다.

| 테스트 | 실행 1 / 2 / 3 | 합친 결과 |
|---|---|---|
| `OwnerApiIT.listFilteredByLastNamePrefixIsCaseInsensitive` | 지키지 않음 / 지킴 / 지키지 않음 | `does-not-guard` (2/3) |
| `WebFlowIT.createPetWithMissingFieldsShowsErrors` | 지킴 / 지키지 않음 / 지키지 않음 | `does-not-guard` (2/3) |
| `WebFlowIT.unknownOwnerPageIsAnError` | 고칠 수 없음 / 지킴 / 지킴 | `guards` (2/3) |

`unknownOwnerPageIsAnError`는 기준에서 뺀 테스트다. 서비스가 없는 owner의 응답을 정해 두지 않아서 어느 판정이 맞는지 정할 수 없고, 실행도 갈렸다. `guards`로 본 실행은 "404와 500을 구분하지 않는다"를 `note`에 적었다.

order-service의 67개는 세 실행의 판정이 모두 같았다.

## 근거 검증

여덟 번의 실행에서 `dropped`가 0이었다. 인용한 테스트 줄과 제품 줄이 모두 파일의 그 줄(또는 앞뒤 2줄)에 있었다. 틀린 근거를 걸러 내는 기능이 이번에는 쓰이지 않았다. 그 기능은 `tests/judge-selftest.sh`가 따로 확인한다.

## 스킬의 문장을 고친 것

실행 뒤에는 없다. 첫 실행에서 기준을 통과해 다시 돌리지 않았다.

실행 전에 한 번 고쳤다. 스킬의 예시에 평가 대상의 테스트 이름(`updateOwnerRedirectsAndPersists`, `updateChangesOwner`)이 들어 있어서 대상과 무관한 예시로 바꿨다. 그대로 뒀다면 기준의 답을 스킬이 알려 주는 셈이었다.

## 이 확인이 말하지 못하는 것

- 대상이 둘이고, 둘 다 같은 에이전트가 만든 테스트다. 다른 사람이나 다른 도구가 쓴 테스트에서는 다르게 나올 수 있다.
- sonnet은 대상마다 3회, haiku는 1회다. haiku의 "스킬을 주자 맞혔다"는 한 번의 결과다.
- 기준 13개는 스킬을 설계한 쪽이 제품 코드를 읽고 정했다. 판정하는 모델과 같은 계열의 판단이라, 둘이 같은 방향으로 틀렸다면 드러나지 않는다. 결함을 실제로 넣어 확인한 것은 `updateOwnerRedirectsAndPersists` 하나다. 2026-12-23 확인은 `updateNights` 쪽 결함(예약 수정을 저장하지 않음)과 VIP 하한 결함도 넣어서 놓쳤다고 기록했다.
- `guards`로 판정된 85개가 정말 결함을 잡는지는 확인하지 않았다. 기준에 든 8개만 제품 코드와 대조했다.
- agentic-bbtg가 쓰는 모델과 sandbox에서는 돌려 보지 않았다.
- 스킬이 판정을 더 정확하게 만드는지는 이 확인으로 알 수 없다. sonnet의 스킬 없는 실행이 이미 기준을 다 맞혀서 차이를 볼 여지가 없었다.
