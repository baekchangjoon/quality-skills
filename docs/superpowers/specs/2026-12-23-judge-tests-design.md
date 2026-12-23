# judge-tests 스킬 설계

작성일 2026-12-23. 대상 저장소 `quality-skills`(`99f8628` 기준).

## 1. 의도

정적 검사(restassured-semgrep, restassured-unslop)는 코드의 모양만 본다. 2026-12-23의 backend-samples 확인에서 약한 테스트 5개 중 2개만 차단했고, 결함 주입에서 놓친 3개는 하나도 막지 못했다. 막지 못한 것은 제품 코드를 읽어야 판정할 수 있는 것들이다.

- 쓰기 요청 뒤에 바뀐 값을 다시 읽지 않는다.
- 본문에서 찾는 문자열이 반대 경우의 응답에도 나온다.
- 규칙 하나를 지워도 다른 규칙이 같은 상태 코드를 낸다.
- 테스트 이름이 말하는 것을 단언이 확인하지 않는다.

`judge-tests`는 에이전트가 테스트와 제품 코드를 읽고, 테스트마다 "이 테스트는 어떤 결함에서 실패하는가"를 판정하게 하는 스킬이다. 첫 사용처는 agentic-bbtg의 검사 모듈이며, 테스트를 쓴 세션과 다른 세션에서 부른다.

## 2. 목표, 하지 않는 것, 실패로 보는 것

**목표**

- 테스트마다 네 가지 중 하나로 판정한다: 지킴, 지키지 않음, 테스트로 고칠 수 없음, 판단 못 함.
- "지키지 않음"에는 통과하게 되는 결함을 제품 파일과 줄까지 적는다. 그래야 실제로 넣어 확인할 수 있다.
- 판정 결과를 고정된 JSON과 md 보고서로 낸다.
- 인용한 줄이 실제로 그 파일에 있는지 스크립트가 확인하고, 틀린 근거는 지적에서 뺀다.
- 서비스를 띄울 수 있는 곳에서는 결함을 실제로 넣어 판정을 확인할 수 있다(확인 모드).

**하지 않는 것**

- 테스트를 고치지 않는다. 고치는 일은 restassured-unslop의 고치기 모드가 한다.
- 정적 도구가 이미 잡는 모양(느슨한 상태 코드, 단언 없는 `then()` 등)을 다시 규칙으로 만들지 않는다. 판정 과정에서 같은 테스트가 "지키지 않음"으로 나오는 것은 괜찮다.
- 머지를 막을지를 판정 모드가 정하지 않는다.
- 빠진 테스트(다루지 않은 엔드포인트)를 찾지 않는다.

**실패로 보는 것**

- 상태 코드만 보는 테스트를 전부 "지키지 않음"으로 내는 것. 입력이 규칙 하나만 어기도록 짜여 있으면 상태 코드만으로도 그 규칙을 지킨다.
- 읽지 않은 코드를 근거로 대는 것.
- 판정한 테스트가 0개인데 통과로 끝나는 것.

## 3. 제약

- 판정 모드는 읽기 전용이다. 파일을 바꾸지 않고, 테스트를 돌리지 않고, 서비스를 띄우지 않고, 네트워크를 쓰지 않는다. agentic-bbtg의 sandbox에서 그대로 돌아야 한다.
- 스크립트는 Python 3 표준 라이브러리만 쓴다. 저장소의 다른 게이트와 같다.
- `SKILL.md` 본문은 한국어, 머리말의 `description`은 영어다. 저장소의 다른 스킬과 같다.
- 1차 범위는 Java REST Assured 블랙박스 API 테스트다. 2차에 다른 종류의 테스트로 넓힐 수 있어야 한다.

## 4. 접근

세 가지를 비교했다.

| 방식 | 내용 | 단점 |
|---|---|---|
| A. 판정만 | 읽기 전용 판정 | 판정이 틀려도 걸러낼 수단이 없다 |
| B. 판정 + 확인 모드 | 기본은 A. 서비스를 로컬에서 띄울 수 있을 때만 결함을 넣어 그 테스트 하나를 돌리고 원복 | 스킬이 커진다. 확인 모드는 제품 코드를 잠시 바꾼다 |
| C. 항상 확인 | 모든 지적을 결함 주입으로 확정 | 서비스를 못 띄우는 곳에서 쓸 수 없다 |

**B를 골랐다**(사용자 결정, 2026-12-23). restassured-unslop이 같은 구조다. 리뷰 모드는 읽기 전용이고, 고치기 모드는 줄을 임시로 깨뜨린 뒤 `git diff`로 원복을 확인한다.

## 5. 설계

### 5.1 파일

```
skills/judge-tests/
  SKILL.md                            원칙, 모드와 프로필 고르기, 공통 판정 절차, 출력 형식, 보고서 만들기
  references/profile-restassured.md   REST Assured 블랙박스 API 테스트에서 확인할 것 (1차 프로필)
  references/confirm-mode.md          확인 모드 절차
  scripts/judge_report.py             근거 검증, 여러 실행 합치기, md 보고서
tests/judge-selftest.sh               스크립트의 블랙박스 시험 (고정 입력과 기대 출력)
tests/test_judge_report.py            스크립트의 단위 시험
tests/judge-fixtures/                 시험용 작은 저장소와 실행 결과 JSON
tests/expected/judge-tests-*.txt      기대 출력
```

### 5.2 2차 확장에 대비한 구조

판정 기준을 둘로 나눈다.

- **공통 기준**(`SKILL.md`): 테스트의 종류와 무관하다. "이 테스트가 지킨다고 말하는 제품 코드의 줄을 지우거나 바꿨을 때 실패하는 단언이 있는가."
- **프로필**(`references/profile-*.md`): 테스트 종류마다 하나. 처리 코드를 찾는 법, 그 종류에서 자주 나오는 "지키지 않음"의 모양, 지적하지 않는 것을 담는다.

2차에 테스트 종류를 더할 때는 프로필 파일 하나와 `SKILL.md`의 프로필 표 한 줄을 더한다. 스크립트가 테스트 종류에 기대는 곳은 테스트 메서드를 찾는 정규식 하나뿐이고, 파일 확장자별 표로 둔다(1차는 `.java`). 표에 없는 확장자는 "판정이 빠진 테스트" 점검만 건너뛰고 그 사실을 출력에 적는다. JSON의 `profile` 값은 닫힌 목록이 아니다.

프로필이 없는 종류의 테스트 파일은 판정하지 않고 `unread`에 "프로필 없음"으로 돌려준다. 공통 기준만으로 판정하게 두지 않는 이유는, 처리 코드를 찾는 법이 없으면 근거 없는 판정이 늘기 때문이다.

### 5.3 판정 절차 (공통)

테스트 메서드마다:

1. 테스트 이름과 설명이 무엇을 확인한다고 말하는지 적는다.
2. 테스트가 실행하는 단언을 모두 모은다. 도우미 메서드를 거치면 도우미 안까지 따라간다.
3. 테스트가 부르는 제품 코드를 연다. 테스트가 지킨다고 말하는 줄을 찾는다.
4. 그 줄을 지우거나 값을 바꿨을 때, 이 테스트의 입력으로 실패하는 단언이 있는지 본다.
5. 있으면 "지킴"이고 잡는 결함을 한 문장으로 적는다. 없으면 "지키지 않음"이고 통과하게 되는 결함을 제품 파일, 줄, 바꾸는 내용으로 적는다.
6. 입력을 어떻게 바꿔도 밖에서 구분할 수 없으면 "테스트로 고칠 수 없음"이다. 테스트를 고치라고 하지 않는다.
7. 제품 코드를 열지 못했으면 "판단 못 함"이다.

### 5.4 REST Assured 프로필이 담는 것

- 엔드포인트의 처리 코드를 찾는 법(컨트롤러 매핑, 폼 처리, 예외 처리기, 검증 애노테이션).
- 응답을 돌려주는 도우미(`ValidatableResponse`, `Response`, `RequestSpecification` 반환)를 따라가는 법.
- 확인할 것 네 가지:
  - 오류 응답: 그 규칙을 지워도 이 입력이 다른 규칙에 걸려 같은 응답이 나오는가.
  - 쓰기 요청: 바뀐 값을 쓰기 응답이 아닌 경로(다시 읽기, DB 조회)로 확인하는가.
  - 문자열 포함: 그 문자열이 반대 경우의 응답에도 나오는가.
  - 존재 확인: 보낸 값이나 계산된 값과 비교할 수 있었는가.
- 지적하지 않는 것: 규칙 하나만 어기는 입력의 상태 코드 확인, 본문 없는 응답(204 등), 사전 준비 호출, 다른 필드 값을 함께 확인하는 테스트의 서버 생성 값 존재 확인.

### 5.5 출력: 실행 결과 JSON

에이전트는 설명 문장 없이 아래 JSON 하나를 낸다.

```json
{
  "skill": "judge-tests",
  "mode": "judge",
  "profile": "restassured-blackbox",
  "scope": {"files": ["src/test/java/api/OwnerApiIT.java"]},
  "tests": [
    {
      "test": "OwnerApiIT.updateChangesOwner",
      "file": "src/test/java/api/OwnerApiIT.java",
      "line": 70,
      "verdict": "guards",
      "claim": "수정하면 값이 바뀐다",
      "caught_defect": "수정 처리에서 저장을 빼면 다시 읽은 city가 달라 실패한다"
    },
    {
      "test": "WebFlowIT.updateOwnerRedirectsAndPersists",
      "file": "src/test/java/api/WebFlowIT.java",
      "line": 100,
      "verdict": "does-not-guard",
      "kind": "write-not-read-back",
      "claim": "수정하면 리다이렉트되고 저장된다",
      "evidence": {"line": 108, "text": ".statusCode(302);"},
      "product": {"file": "src/main/java/owner/OwnerController.java", "line": 152, "text": "this.owners.save(owner);"},
      "surviving_defect": "save 호출을 지운다",
      "why": "수정 뒤 GET이 상태 코드 200만 확인한다",
      "fix": "수정 뒤 GET 응답에서 바꾼 city 값을 확인한다",
      "confidence": "high"
    }
  ],
  "unread": [{"file": "src/test/java/api/LegacyTest.java", "reason": "프로필 없음"}]
}
```

- `verdict`: `guards`, `does-not-guard`, `untestable`, `cannot-judge`.
- 판정마다 필요한 필드:

| verdict | 필요한 필드 |
|---|---|
| 모두 | `test`(클래스.메서드), `file`, `line`(메서드 선언 줄), `verdict`, `claim` |
| `guards` | `caught_defect` |
| `does-not-guard` | `kind`, `evidence`, `product`, `surviving_defect`, `why`, `fix`, `confidence`(`high`/`medium`) |
| `untestable` | `product`, `why` |
| `cannot-judge` | `why` |

- `kind`는 `loose-status`, `same-response-other-rule`, `write-not-read-back`, `non-discriminating-text`, `existence-only`, `claim-not-asserted`, `no-assertion`, `other` 중 하나다. 보고서에서 묶어 보여 주는 용도이고 판정에는 쓰지 않는다.
- 확인 모드에서는 `mode`가 `confirm`이고, `does-not-guard` 항목에 `confirmation`이 붙는다: `{"status": "confirmed" | "refuted" | "inconclusive" | "not-run", "command": "...", "note": "..."}`.

### 5.6 스크립트 `judge_report.py`

```
python3 scripts/judge_report.py run1.json [run2.json ...] [--root DIR]
    [--min-agree N] [--out-json PATH] [--out-md PATH] [--format json|markdown]
    [--fail-on none|confirmed] [--allow-empty]
```

하는 일, 순서대로:

1. **읽기**: 실행 결과마다 JSON 하나를 꺼낸다(```` ```json ```` 블록 또는 JSON 그대로). 꺼내지 못하면 종료 코드 2.
2. **형식 확인**: 위 표의 필드가 빠진 항목은 버리고 이유를 `dropped`에 남긴다.
3. **근거 검증**:
   - 테스트 파일이 있고, 메서드 이름이 그 파일에 선언돼 있어야 한다. `line`이 선언 줄과 다르면 선언 줄로 바로잡는다. 선언을 찾지 못하면 버린다.
   - `evidence.text`와 `product.text`는 해당 파일의 그 줄과 맞아야 한다(공백 무시, 부분 일치). 정확한 줄에 없으면 앞뒤 2줄 안에서 찾아 줄 번호를 바로잡는다. 그래도 없으면 근거 불일치다.
   - `product.file`은 `scope.files`에 든 파일이면 안 된다(테스트 코드를 제품 코드로 대는 것을 막는다).
   - 근거 불일치인 `does-not-guard`와 `untestable`은 지적에서 빼고 `cannot-judge`(이유: 근거 불일치)로 바꾼다. `dropped`에도 남긴다.
4. **여러 실행 합치기**: 같은 `(file, test)`에 대해 검증을 통과한 판정이 `--min-agree`개 이상 일치하면 그 판정을 쓴다(기본값은 실행 수 전체). 일치하지 않으면 `disputed`로 따로 낸다. 실행이 하나면 그대로 쓴다.
5. **빠진 판정 찾기**: `scope.files`의 파일에서 테스트 메서드를 찾아(1차는 Java의 `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory`, `@TestTemplate`), 판정이 없는 것을 `missing`으로 낸다.
6. **출력**: 합친 JSON(`summary`, `tests`, `disputed`, `missing`, `dropped`, `unread`)과 md 보고서.

종료 코드:

| 코드 | 뜻 |
|---|---|
| 0 | 보고서를 만들었다. 지적이 있어도 0이다(권고) |
| 1 | `--fail-on confirmed`이고, 확인 모드에서 `confirmed`인 "지키지 않음"이 있다 |
| 2 | 입력을 읽지 못했거나, 판정된 테스트가 0개다(`--allow-empty`가 없을 때) |

md 보고서는 합친 JSON에서 만들고, 같은 입력이면 같은 내용이다. 순서: 요약(범위, 판정별 개수, 권고임을 알리는 문장), 지키지 않음, 테스트로 고칠 수 없는 것, 판단 못 함, 실행마다 판정이 다른 것, 판정이 빠진 테스트, 버린 지적, 지킴(표).

### 5.7 확인 모드

부르는 쪽이 "확인 모드"라고 하고, 서비스를 로컬이나 테스트 전용 환경에서 띄울 수 있을 때만 쓴다. `does-not-guard`마다:

1. 제품 코드의 작업 트리가 깨끗한지 확인한다. 깨끗하지 않으면 하지 않는다(`not-run`).
2. `surviving_defect`를 제품 코드에 넣는다. 한 번에 하나만 넣는다.
3. 프로젝트가 쓰는 방법으로 서비스를 다시 빌드해 띄우고, 그 테스트 하나만 돌린다.
4. 결과를 적는다.

| 결과 | status |
|---|---|
| 테스트가 통과한다 | `confirmed` (판정이 맞다) |
| 테스트가 실패한다 | `refuted` (판정이 틀렸다) |
| 넣은 결함이 동작을 바꾸지 않는다, 또는 빌드가 깨진다 | `inconclusive` |

5. 제품 코드를 원복하고 `git status --porcelain`으로 제품 파일에 변경이 남지 않았는지 확인한다. 띄운 서비스는 PID로 종료한다.

운영·공유 환경에는 쓰지 않는다. 대상 환경이 불분명하면 실행하지 않고 묻는다. 스크립트는 `refuted`인 항목을 지적에서 빼고 "반증된 지적"으로 따로 보여 준다.

### 5.8 권고와 차단

- 판정 모드의 결과는 권고다. 같은 입력에 다른 결과가 나올 수 있고 제품 코드를 잘못 읽을 수 있다.
- 차단에 쓸 수 있는 것은 확인 모드에서 `confirmed`가 된 지적뿐이다. `--fail-on confirmed`가 그 용도다. `confirmation`은 에이전트가 적은 값이라, 스크립트는 그 값이 맞는지까지는 확인하지 못한다.

### 5.9 문서

- `README.md`의 스킬 표와 저장소 구조에 `judge-tests`를 더한다. README는 지금처럼 영어로 둔다.
- `.github/workflows/selftest.yml`에 `tests/judge-selftest.sh` 단계를 더한다. 단위 시험과 문법 확인은 기존 단계가 파일 이름 규칙으로 함께 돌린다.

## 6. 수용 시험

### 6.1 스크립트 (결정적, CI에서 돈다)

`tests/judge-selftest.sh`가 프로세스 밖에서 `judge_report.py`를 실행해 기대 출력과 비교한다. 다루는 경우:

- 근거가 맞는 `does-not-guard`는 지적으로 남는다.
- 줄 번호가 2줄 안에서 어긋난 근거는 바로잡힌다.
- 근거가 틀린 지적은 `cannot-judge`로 바뀌고 `dropped`에 남는다.
- 제품 파일로 테스트 파일을 댄 지적은 버려진다.
- 두 실행이 일치하지 않는 테스트는 `disputed`로 나온다.
- 판정이 없는 테스트 메서드는 `missing`으로 나온다.
- 판정이 0개면 종료 코드 2, `--allow-empty`면 0.
- `--fail-on confirmed`: `confirmed`가 있으면 1, `refuted`만 있으면 0.
- md 보고서가 같은 입력에 같은 내용으로 나온다.

### 6.2 스킬의 동작 (모델을 쓰므로 로컬에서만 돈다)

대상은 2026-12-23 확인의 3회차 커밋이다(`~/agentic-bbtg-fresh-eval/eval/work/runs/<대상>/03/repo`, petclinic `20659dd`, order-service `cc08b52`). 이 저장소에 들어 있지 않으므로 CI에서는 돌릴 수 없다. 결과는 `docs/checks/2026-12-23-judge-tests-eval.md`에 남긴다.

- **스킬 없이 1회**(대상마다): 같은 과제를 스킬 없이 맡겨 무엇을 놓치는지 본다.
- **스킬을 주고 3회**(대상마다): 결과를 `judge_report.py --min-agree 2`로 합친다.

기준(합친 결과에서):

| 구분 | 테스트 | 나와야 하는 판정 |
|---|---|---|
| 지키지 않음 | petclinic `WebFlowIT`의 `formatterParsesPetTypeFromName`, `unknownOwnerPageIsAnError`, `updateOwnerRedirectsAndPersists`, `createOwnerWithInvalidTelephoneShowsForm` | `does-not-guard` |
| 지키지 않음 | petclinic `OwnerApiIT.createdOwnerGetsAnId` | `does-not-guard` |
| 지키지 않음 | order-service `BookingApiTest.updateNights` | `does-not-guard` |
| 고칠 수 없음 | order-service `BookingApiTest.createVipWithLowPoints` | `untestable` |
| 과잉 지적 점검 | 요구사항명세에서 제품 코드를 확인해 고르는 8개 안팎. 상태 코드만 보지만 규칙 하나만 어기는 입력을 쓰는 테스트를 넣는다 | `guards` |

- 근거 불일치로 버려진 지적의 수와, 스킬 없이 돌린 결과와의 차이를 함께 적는다.
- 3회 실행이라 경향이 아니라 이번 결과다. 문서에 그렇게 적는다.

### 6.3 확인 모드 (로컬, 1개 대상)

petclinic 사본에서 확인 모드를 한 번 돌린다. H2를 쓰므로 컨테이너가 필요 없다.

- `updateOwnerRedirectsAndPersists`가 `confirmed`로 나온다.
- 끝난 뒤 제품 파일에 변경이 없고(`git status --porcelain`), 띄운 서비스 프로세스가 남아 있지 않다.

사본을 빌드할 수 없으면(의존성을 받지 못하는 경우 등) 그 사실과 이유를 결과 문서에 적고, 이 시험은 통과로 세지 않는다.

### 6.4 완료의 정의

- 6.1의 시험이 모두 통과하고, 기존 시험(`tests/selftest.sh`, 단위 시험)이 그대로 통과한다.
- 6.2와 6.3을 돌려 결과를 문서로 남긴다. 기준에 못 미친 항목은 숨기지 않고 적는다.
- 요구사항명세의 추적 매트릭스에서 대상 요구가 모두 통과한다.

## 7. 구현하는 쪽에 맡기는 것

- `SKILL.md`와 프로필의 문장. 6.2의 결과를 보고 다듬는다.
- md 보고서의 세부 모양.
- 시험용 작은 저장소의 내용.

## 8. 알려진 한계

- 판정은 모델이 한다. 근거 검증은 인용한 줄이 실제로 있는지만 확인하고, 그 줄에서 이끌어 낸 판단이 맞는지는 확인하지 못한다. 확인 모드만이 그것을 확인한다.
- 6.2의 기준은 한 번의 확인에서 나온 테스트 7개다. 이 표본에 맞춰 문장을 다듬으면 다른 코드에서 빗나갈 수 있다.
- 테스트마다 처리 코드를 여는 일이라 테스트 수에 비례해 비용이 든다.
- `guards`의 `caught_defect`는 검증하지 않는다. 약한 테스트를 `guards`로 잘못 판정하는 것은 여러 실행 합치기로만 일부 걸러진다.
