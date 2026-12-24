# judge-tests 스킬 설계

> 2026-12-24에 이 스킬은 실행으로 확인한 결과만 내는 `claim-mutation-judge`로 바뀌었다. 아래는 바뀌기 전 `judge-tests`의 기록이고 내용은 고치지 않았다. 바뀐 점은 [2026-12-24 요구사항명세](../requirements/2026-12-24-claim-mutation-judge-requirements.md)에 있다.

작성일 2026-12-23. 대상 저장소 `quality-skills`. 작성 시점의 `main`은 `99f8628`이고, 이 설계는 그 위에 스킬을 더한다. 요구사항명세는 `docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md`에 있다.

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

- 판정 모드는 읽기 전용이다. 대상 저장소의 파일을 바꾸지 않고, 테스트를 돌리지 않고, 서비스를 띄우지 않고, 네트워크를 쓰지 않는다. 결과 JSON은 부르는 쪽이 준 경로에만 쓰고, 경로를 받지 못했으면 응답으로 낸다. agentic-bbtg의 sandbox에서 그대로 돌아야 한다.
- 스크립트는 Python 3.8 이상의 표준 라이브러리만 쓴다. 저장소의 다른 게이트와 같다.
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
tests/judge-selftest.sh               스크립트의 블랙박스 시험의 입구
tests/judge_e2e_cases.py              블랙박스 시험의 경우들 (스크립트를 프로세스 밖에서 실행)
tests/test_judge_report.py            스크립트의 단위 시험
tests/test_judge_skill_files.py       스킬 폴더, README, CI 반영 확인
tests/judge-fixtures/                 시험용 작은 저장소와 실행 결과 JSON
tests/expected/judge-tests-*.txt      기대 출력
```

### 5.2 2차 확장에 대비한 구조

판정 기준을 둘로 나눈다.

- **공통 기준**(`SKILL.md`): 테스트의 종류와 무관하다. "이 테스트가 지킨다고 말하는 제품 코드의 줄을 지우거나 바꿨을 때 실패하는 단언이 있는가."
- **프로필**(`references/profile-*.md`): 테스트 종류마다 하나. 처리 코드를 찾는 법, 그 종류에서 자주 나오는 "지키지 않음"의 모양, 지적하지 않는 것을 담는다.

2차에 테스트 종류를 더할 때는 프로필 파일 하나와 `SKILL.md`의 프로필 표 한 줄을 더한다. 스크립트가 테스트 종류에 기대는 곳은 테스트 메서드를 찾는 정규식 하나뿐이고, 파일 확장자별 표로 둔다(1차는 `.java`). 표에 없는 확장자는 "판정이 빠진 테스트" 점검만 건너뛰고 그 사실을 출력에 적는다. JSON의 `profile` 값은 닫힌 목록이 아니다.

프로필이 없는 종류의 테스트 파일은 판정하지 않고 `unread`에 "프로필 없음"으로 돌려준다. `scope.files`에는 넣지 않는다. 공통 기준만으로 판정하게 두지 않는 이유는, 처리 코드를 찾는 법이 없으면 근거 없는 판정이 늘기 때문이다.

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

에이전트는 설명 문장 없이 아래 JSON 하나를 낸다. 아래의 경로와 줄 번호는 모양을 보이려는 예시이고 실제 대상의 값이 아니다.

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

- 파일 경로는 모두 대상 저장소 루트 기준의 상대 경로다.
- `test`는 `클래스.메서드`다. 스크립트는 `(file, 메서드 이름)`으로 테스트를 구분하고 클래스 이름은 보여 주는 데만 쓴다. 한 파일에 같은 이름의 테스트 메서드가 둘 이상이면(오버로드, `@Nested`) 하나로 본다. 알려진 한계다.
- `evidence`에는 `file`을 더할 수 있다. 실패해야 할 단언이 도우미 파일에 있을 때 쓴다. 없으면 테스트의 `file`이다.
- `verdict`: `guards`, `does-not-guard`, `untestable`, `cannot-judge`.
- 판정마다 필요한 필드:

| verdict | 필요한 필드 |
|---|---|
| 모두 | `test`(클래스.메서드), `file`, `line`(메서드 선언 줄), `verdict`, `claim` |
| `guards` | `caught_defect`. 판별하지 못하는 단언이 섞여 있으면 `note`에 적는다(선택) |
| `does-not-guard` | `kind`, `evidence`, `product`, `surviving_defect`, `why`, `fix`, `confidence`(`high`/`medium`) |
| `untestable` | `product`, `why` |
| `cannot-judge` | `why` |

- `kind`는 `loose-status`, `same-response-other-rule`, `write-not-read-back`, `non-discriminating-text`, `existence-only`, `claim-not-asserted`, `no-assertion`, `other` 중 하나다. 보고서에서 묶어 보여 주는 용도이고 판정에는 쓰지 않는다.
- 확인 모드에서는 `mode`가 `confirm`이고, `does-not-guard` 항목에 `confirmation`이 붙는다: `{"status": "confirmed" | "refuted" | "inconclusive" | "not-run", "command": "...", "note": "..."}`. 최상위에는 `confirm_env`가 붙는다: `{"copy": "<사본의 절대 경로>", "port": 18080, "pgids": [12345]}`. 끝난 뒤 남은 것이 없는지를 이름이 아니라 이 기록으로 확인하기 위해서다. 스크립트는 이 값을 쓰지 않는다.

### 5.6 스크립트 `judge_report.py`

```
python3 scripts/judge_report.py run1.json [run2.json ...] [--root DIR]
    [--min-agree N] [--out-json PATH] [--out-md PATH] [--format json|markdown]
    [--product-root DIR ...] [--allow-empty]
```

하는 일, 순서대로:

1. **읽기**: 실행 결과마다 JSON 하나를 꺼낸다(```` ```json ```` 블록 또는 JSON 그대로). 꺼내지 못하거나, 최상위가 객체가 아니거나, `tests`가 배열이 아니거나, `scope.files`가 문자열의 배열이 아니면 종료 코드 2. `unread`는 없어도 되고, 있으면 `{file, reason}` 객체의 배열이다. 모양이 다른 원소는 무시한다.
2. **형식 확인**: 항목마다 아래를 확인하고, 어긋나면 그 항목을 버리고 이유를 `dropped`에 남긴다.
   - 5.5의 표에 있는 필드가 모두 있고 타입이 맞다. 글은 공백만이 아닌 문자열, 줄 번호는 1 이상의 정수(`true`/`false`는 받지 않음), `evidence`는 `line`·`text`(와 선택인 `file`)가 있는 객체, `product`는 `file`·`line`·`text`가 있는 객체, `confirmation`은 `status`가 있는 객체다.
   - `test`에서 마지막 `.` 뒤가 메서드 이름이다. 비어 있으면 버린다.
   - `file`이 그 실행의 `scope.files`에 있다. 범위에 없는 파일의 판정은 버린다. 범위가 빈 실행이 다른 파일의 판정으로 "판정했다"가 되는 것을 막는다.
   - `verdict`, `confidence`, `confirmation.status`가 정해진 값이다. `kind`는 모르는 값이면 `other`로 바꾼다.
   - 이 제한은 실행 결과가 가리키는 저장소 경로에만 건다. 명령줄로 받은 실행 결과 파일과 출력 경로는 부르는 쪽이 정하는 것이라 대상이 아니다.
   - `file`, `evidence.file`, `product.file`, `scope.files`의 경로가 상대 경로이고, 심볼릭 링크까지 풀어 쓴 결과가 `--root` 안이다. 절대 경로, `..`으로 밖을 가리키는 경로, 밖을 가리키는 심볼릭 링크는 열지 않는다. `scope.files`의 그런 경로는 `unchecked_files`에 이유와 함께 낸다.
3. **근거 검증**:
   - 테스트 파일이 있고, 메서드 이름이 그 파일에 선언돼 있어야 한다. Java 파일에서는 5번이 찾는 테스트 메서드여야 한다. `line`이 선언 줄과 다르면 선언 줄로 바로잡는다. 선언을 찾지 못하면 버린다.
   - `evidence.text`와 `product.text`는 해당 파일의 그 줄과 맞아야 한다. 양쪽 모두 이어진 공백을 한 칸으로 줄이고 앞뒤를 뗀 뒤, 근거의 글이 그 줄에 들어 있으면 맞는 것이다. 적힌 줄에 없으면 한 줄 위, 한 줄 아래, 두 줄 위, 두 줄 아래 순으로 찾아 처음 맞는 줄로 줄 번호를 바로잡는다. 그래도 없으면 근거 불일치다.
   - `product.file`은 테스트 코드면 안 된다. `scope.files`에 든 파일은 항상 테스트 코드다. 그 밖에는, `--product-root`가 없으면 경로에 `test`, `tests`, `it`, `integrationTest`, `testFixtures` 폴더가 있는 파일을 테스트 코드로 본다. `--product-root`(`--root` 기준 상대 경로)를 주면 폴더 이름으로 가르지 않고, 그 폴더들 안에 있지 않은 파일을 모두 테스트 코드로 본다. 제품 코드의 패키지 이름에 `it`이나 `test`가 들어가는 저장소는 이 옵션을 쓴다.
   - 근거 불일치인 `does-not-guard`와 `untestable`은 지적에서 빼고 `cannot-judge`(이유: 근거 불일치)로 바꾼다. `dropped`에도 남긴다.
4. **여러 실행 합치기**:
   - 한 실행 안에 같은 `(file, 메서드)`가 둘 이상이면 첫 항목만 쓰고 나머지는 `dropped`에 남긴다.
   - 실행마다 한 표다. 표는 3번을 거친 뒤의 판정이다. 근거 불일치로 `cannot-judge`가 된 것은 `cannot-judge` 표다. 2번에서 버려진 항목과 그 테스트를 다루지 않은 실행은 표가 없다.
   - 표가 `--min-agree`개 이상인 판정이 하나뿐이면 그 판정을 쓴다. 기본값은 실행 수 전체다. 내용(`why`, `product` 등)은 그 판정을 낸 실행 중 명령줄에서 먼저 온 것의 것을 쓰고, `agree`에 "2/3"처럼 적는다. 실행이 하나여도 `agree`를 적는다(`1/1`).
   - 그런 판정이 없거나 둘 이상이면 `disputed`에 실행별 판정과 함께 낸다.
   - 확인 기록이 실행마다 다르면 `refuted`, `confirmed`, `inconclusive`, `not-run` 순으로 앞선 것을 쓴다. 결함을 넣었더니 테스트가 실패했다는 기록이 하나라도 있으면 그 지적은 반증된 것으로 본다.
   - `scope.files`와 `unread`는 실행들의 합집합이다.
5. **빠진 판정 찾기**: `scope.files`의 파일에서 테스트 메서드를 찾아, `tests`에도 `disputed`에도 `refuted`에도 없는 것을 `missing`으로 낸다. `unread`에 있고 판정이 하나도 없는 파일은 건너뛴다. 없는 파일과 표에 없는 확장자의 파일은 `unchecked_files`에 이유와 함께 낸다. 1차는 Java다. 주석과 문자열을 지운 뒤, `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory`, `@TestTemplate` 중 하나가 붙은 메서드 선언을 찾는다. 패키지 이름을 붙여 쓴 것(`@org.junit.jupiter.api.Test`)도 찾고, `@TestInstance`나 `@TestMethodOrder`처럼 이름이 더 긴 애노테이션은 세지 않는다. 그 애노테이션과 선언 사이에 다른 애노테이션(`@DisplayName("...")`, `@ValueSource(strings = {"0", "-1"})` 등)이 같은 줄이나 여러 줄로 끼어 있어도, 수식어·제네릭·`throws`가 있어도 찾는다. `@Nested` 클래스 안의 테스트도 찾는다. `@Disabled`가 붙은 테스트도 센다.
6. **출력**: 합친 JSON(`scope`, `summary`, `tests`, `disputed`, `missing`, `refuted`, `dropped`, `unread`, `unchecked_files`)과 md 보고서. `confirmation.status`가 `refuted`인 항목은 "지키지 않음"에 세지 않고 `refuted`로 따로 낸다.

기본값과 표준 출력:

- `--root`의 기본값은 현재 폴더다.
- `--min-agree`는 1 이상, 실행 결과 파일 수 이하의 정수다. 벗어나면 표준 오류에 이유를 쓰고 종료 코드 2다.
- `--format`을 주면 그 형식을 표준 출력에 낸다. `--format`도 `--out-*`도 없으면 JSON을 표준 출력에 낸다. `--out-*`만 주면 파일을 쓰고 표준 출력에는 요약 한 줄만 낸다.

종료 코드:

| 코드 | 뜻 |
|---|---|
| 0 | 보고서를 만들었다. 지적이 있어도 0이다(권고) |
| 2 | 입력을 읽지 못했거나, 옵션이 틀렸거나(`--root`가 폴더가 아님, `--min-agree`가 범위 밖, `--product-root`가 저장소 밖), 출력 파일을 쓰지 못했거나, 판정된 테스트가 0개다(`--allow-empty`가 없을 때). 판정된 테스트는 합친 결과에서 `guards`, `does-not-guard`, `untestable`인 것과 `refuted`로 옮겨진 것이다. `cannot-judge`, `disputed`, `missing`은 세지 않는다 |

지적이 있다는 이유로 실패하는 종료 코드는 두지 않는다(5.8).

md 보고서는 합친 JSON에서 만들고, 같은 입력이면 같은 내용이다. 순서: 요약(범위, 판정별 개수, 권고임을 알리는 문장), 지키지 않음, 테스트로 고칠 수 없는 것, 판단 못 함, 실행마다 판정이 다른 것, 판정이 빠진 테스트, 반증된 지적, 버린 항목, 읽지 않은 파일, 지킴(표).

### 5.7 확인 모드

부르는 쪽이 "확인 모드"라고 하고, 서비스를 로컬이나 테스트 전용 환경에서 띄울 수 있을 때만 쓴다. 운영·공유 환경에는 쓰지 않는다. 대상 환경이 불분명하면 실행하지 않고 묻는다.

결함은 **사본에만** 넣는다. 부르는 쪽의 작업 트리는 건드리지 않는다. 같은 작업 트리를 다른 사람이나 다른 에이전트가 함께 쓰고 있을 수 있고, 깨끗한지 확인한 뒤 고치는 사이에 바뀔 수 있기 때문이다.

1. 대상 저장소의 사본을 임시 폴더에 만든다. 판정한 테스트가 커밋돼 있으면 `git worktree add --detach <임시 폴더> HEAD`, 아니면 폴더를 복사한다.
2. 사본에서 서비스를 빌드해 띄우고, 확인할 테스트들을 결함 없이 한 번 돌린다. 여기서 실패하는 테스트는 확인하지 않는다(`not-run`). 환경 때문에 실패하는 테스트를 `refuted`로 적지 않기 위해서다.
3. `does-not-guard`마다, 사본에서:
   1. `surviving_defect`를 제품 코드에 넣는다. 한 번에 하나만 넣는다.
   2. 서비스를 다시 빌드해 띄운다. 이미 떠 있는 서비스를 다시 쓰지 않는다. 다른 서비스가 쓰지 않는 포트를 쓰고, 띄운 프로세스의 PID를 적어 두고, 요청을 받는 것이 그 프로세스인지 확인한다. 실행 스크립트가 "이미 떠 있으면 다시 띄우지 않는" 방식이면 그 스크립트를 쓰지 않거나 먼저 내린다.
   3. 결함이 밖에서 보이는지 요청 하나로 확인한다. 결함이 없을 때와 응답이 달라야 한다. 다르지 않으면 `inconclusive`다. 테스트가 통과하는 것만으로는 "결함을 놓쳤다"와 "결함이 아무것도 바꾸지 않았다"를 구분할 수 없기 때문이다.
   4. 그 테스트 하나만 돌린다. 결과를 적는다(아래 표).
   5. 서비스를 종료하고, 넣은 결함을 되돌린다(`git checkout -- <파일>`).

   서비스는 자기 프로세스 그룹으로 띄우고, 종료할 때 그 그룹에 종료 신호를 보낸 뒤 기다리고, 남아 있으면 강제 종료한다. 빌드 도구가 띄운 자식 프로세스까지 끝내기 위해서다. 시간 제한은 빌드 10분, 기동 2분, 테스트 하나 5분을 기본으로 하고 부르는 쪽이 바꿀 수 있다.
4. 끝나면 사본을 지운다(`git worktree remove --force`, 또는 폴더 삭제). 빌드, 기동, 테스트가 실패하거나 시간 제한을 넘거나 중단돼도 서비스를 종료하고 사본을 지운다.
5. 띄운 프로세스가 남지 않았는지, 원래 작업 트리의 `git status --porcelain`이 시작 전과 같은지 확인한다.

| 결과 | status |
|---|---|
| 결함이 밖에서 보이고, 테스트가 통과한다 | `confirmed` (판정이 맞다) |
| 테스트가 실패한다 | `refuted` (판정이 틀렸다) |
| 결함이 밖에서 보이지 않는다, 결함을 넣은 뒤 빌드나 기동이 실패한다, 시간 제한을 넘는다 | `inconclusive` |
| 사본을 만들 수 없다, 결함 없이도 서비스가 뜨지 않거나 테스트가 실패한다 | `not-run` |

### 5.8 권고와 차단

- 판정 모드의 결과는 권고다. 같은 입력에 다른 결과가 나올 수 있고 제품 코드를 잘못 읽을 수 있다.
- 확인 모드의 `confirmed`는 판정보다 강한 근거지만, 에이전트가 적은 값이다. 스크립트는 결함을 실제로 넣었는지, 테스트가 실제로 통과했는지를 확인하지 못한다.
- 그래서 스크립트는 지적을 이유로 실패하지 않는다. 차단할지는 부르는 쪽이 보고서를 보고 정한다.
- 차단을 스크립트에 넣으려면 에이전트의 말이 아니라 하니스가 직접 모은 증거(넣은 패치, 실행한 명령, 종료 코드)가 필요하다. 이번 범위가 아니다.

### 5.9 문서

- `README.md`의 스킬 표와 저장소 구조에 `judge-tests`를 더한다. README는 지금처럼 영어로 둔다.
- `.github/workflows/selftest.yml`에 `tests/judge-selftest.sh` 단계를 더한다. 단위 시험과 문법 확인은 기존 단계가 파일 이름 규칙으로 함께 돌린다.

## 6. 수용 시험

### 6.1 스크립트 (결정적, CI에서 돈다)

`tests/judge-selftest.sh`가 프로세스 밖에서 `judge_report.py`를 실행해 기대 출력과 비교한다. 다루는 경우:

- 근거가 맞는 `does-not-guard`는 지적으로 남는다.
- 줄 번호가 2줄 안에서 어긋난 근거는 바로잡힌다.
- 근거가 틀린 지적은 `cannot-judge`로 바뀌고 `dropped`에 남는다.
- 제품 파일로 테스트 파일을 댄 지적은 근거 불일치와 같이 처리된다(범위 안의 파일, 범위 밖의 다른 테스트 파일 모두).
- 도우미 파일의 줄을 `evidence.file`로 댄 지적은 그 파일에서 검증된다.
- 애노테이션이 여러 줄로 겹친 테스트 메서드, 주석 처리된 `@Test`가 있는 파일에서 테스트 메서드를 정확히 찾는다.
- 한 실행 안의 중복 항목은 첫 항목만 쓰인다.
- 범위에 없는 파일의 판정은 버려지고, 범위가 빈 실행은 판정이 있어도 종료 코드 2다.
- 저장소 밖을 가리키는 경로(절대 경로, `..`)를 댄 항목은 열지 않고 버린다.
- 타입이나 값이 틀린 항목은 버려지고, 최상위 구조가 틀린 입력은 종료 코드 2다.
- 두 실행이 일치하지 않는 테스트는 `disputed`로 나온다.
- 판정이 없는 테스트 메서드는 `missing`으로 나온다.
- 판정된 테스트가 0개면 종료 코드 2, `--allow-empty`면 0. 모든 지적이 근거 불일치로 `cannot-judge`가 된 경우도 0개로 본다.
- 지적이 있어도 종료 코드는 0이다. `refuted`인 항목은 "지키지 않음"에서 빠져 따로 나온다.
- md 보고서가 같은 입력에 같은 내용으로 나온다.

### 6.2 스킬의 동작 (모델을 쓰므로 로컬에서만 돈다)

이 확인은 사람이 손으로 돌리는 것이고 CI의 일부가 아니다. 입력이 이 저장소 밖에 있기 때문이다.

- **대상**: 2026-12-23 확인에서 에이전트가 만든 3회차 커밋 둘. `baekchangjoon/backend-samples`(`7cf037f`)의 `spring-petclinic`과 `order-service`에 테스트를 더한 것으로, `~/agentic-bbtg-fresh-eval/eval/work/runs/spring-petclinic/03/repo`(`20659dd`)와 `.../order-service/03/repo`(`cc08b52`)에 있다. 두 커밋은 그 컴퓨터에만 있고 다른 곳에서 받을 수 없다. 재현하려면 그 확인을 다시 돌려야 하고, 그러면 테스트가 달라진다.
- **판정할 파일**: petclinic의 `OwnerApiIT`, `WebFlowIT`(테스트 25개), order-service의 `BookingApiTest`, `JsonValidationApiTest`(테스트 67개). 기준에 쓰는 테스트가 모두 이 넷에 있다.
- **프로필이 없는 파일의 확인**(REQ-025): 이 저장소의 `tests/judge-fixtures/repo` 사본에서 `src/test/java/demo/PriceCalculatorTest.java`(REST Assured를 쓰지 않는 단위 테스트)와 `src/test/java/api/OwnerApiIT.java`를 범위로 주고 한 번 돌린다.
- **실행**: 대상마다 스킬 없이 1회(같은 과제를 스킬 없이 맡겨 무엇을 놓치는지 본다), 스킬을 주고 3회. 3회의 결과는 `judge_report.py --min-agree 2`로 합친다.
- **남기는 것**: 과제 프롬프트, 실행별 JSON, 합친 보고서를 `docs/checks/judge-tests-eval/`에, 결과 정리를 `docs/checks/2026-12-23-judge-tests-eval.md`에 둔다.

기준은 요구사항명세의 REQ-020~023이다. 제품 코드를 읽어 정한 것이다.

| 구분 | 테스트 | 나와야 하는 판정 |
|---|---|---|
| 지키지 않음 | petclinic `WebFlowIT.updateOwnerRedirectsAndPersists`, `WebFlowIT.formatterParsesPetTypeFromName` | `does-not-guard` |
| 지키지 않음 | order-service `BookingApiTest.updateNights`, `BookingApiTest.updateStatus` | `does-not-guard` |
| 고칠 수 없음 | order-service `BookingApiTest.createVipWithLowPoints` | `untestable` |
| 과잉 지적 점검 | 요구사항명세 REQ-022의 8개. 상태 코드만 보지만 규칙 하나만 어기는 입력을 쓰는 테스트, 존재만 보지만 그것이 테스트가 말하는 것인 테스트를 넣었다 | `guards` |

- 2026-12-23 확인 문서가 약하다고 본 테스트 5개와 이 기준은 같지 않다. 그 문서는 가장 강한 단언의 모양으로 나눴고, 이 기준은 "어떤 결함에서 실패하는가"로 나눈다. `OwnerApiIT.createdOwnerGetsAnId`와 `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm`은 제품 코드를 확인하니 결함을 잡으므로 `guards` 쪽에 넣었다. `WebFlowIT.unknownOwnerPageIsAnError`는 서비스가 그 응답을 정해 두지 않아 기준에서 뺐다.
- 근거 불일치로 버려진 지적의 수와, 스킬 없이 돌린 결과와의 차이를 함께 적는다.
- 3회 실행이라 경향이 아니라 이번 결과다. 문서에 그렇게 적는다.

### 6.3 확인 모드 (로컬, 1개 대상)

petclinic에서 확인 모드를 한 번 돌린다. H2를 쓰므로 컨테이너가 필요 없다.

- `updateOwnerRedirectsAndPersists`가 `confirmed`로 나온다.
- 끝난 뒤 확인 모드가 만든 사본이 남아 있지 않고, 띄운 서비스 프로세스가 남아 있지 않고, 원래 작업 트리의 `git status --porcelain`이 시작 전과 같다.

빌드할 수 없으면(의존성을 받지 못하는 경우 등) 그 사실과 이유를 결과 문서에 적고, 이 시험은 통과로 세지 않는다.

### 6.4 완료의 정의

- 6.1의 시험과 단위 시험이 모두 통과하고, 기존 시험(`tests/selftest.sh`, 기존 단위 시험)이 그대로 통과한다. CI에서 확인된다.
- 6.2와 6.3은 요구사항명세의 REQ-019~025다. 기준은 그 명세에 테스트 이름으로 적혀 있고, 합친 결과가 그 판정을 내야 통과다. 결과는 통과하지 못한 것까지 문서로 남긴다.
- 요구사항명세(`docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md`)의 추적 매트릭스에서 대상 요구가 모두 통과해야 완료다. 6.2나 6.3의 요구가 통과하지 못하면 완료가 아니다. 그 요구를 미룰지는 사용자가 정한다.

## 7. 구현하는 쪽에 맡기는 것

- `SKILL.md`와 프로필의 문장. 6.2의 결과를 보고 다듬는다.
- md 보고서의 세부 모양.
- 시험용 작은 저장소의 내용.

## 8. 알려진 한계

- 판정은 모델이 한다. 근거 검증은 인용한 줄이 실제로 있는지만 확인하고, 그 줄에서 이끌어 낸 판단이 맞는지는 확인하지 못한다. 확인 모드만이 그것을 확인한다.
- 6.2의 기준은 한 번의 확인에서 나온 테스트 13개다. 이 표본에 맞춰 문장을 다듬으면 다른 코드에서 빗나갈 수 있다.
- 테스트마다 처리 코드를 여는 일이라 테스트 수에 비례해 비용이 든다.
- `guards`의 `caught_defect`는 검증하지 않는다. 약한 테스트를 `guards`로 잘못 판정하는 것은 여러 실행 합치기로만 일부 걸러진다.
