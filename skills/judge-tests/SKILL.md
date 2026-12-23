---
name: judge-tests
description: Use when asked whether tests really catch defects, to find tests that pass but guard nothing, to judge or validate AI-generated tests against the product code, to check tests written to reach a coverage target, or to review test quality beyond what lint or Semgrep rules can see. Also use when asked to confirm such a verdict by injecting the defect and running the test. First profile is Java REST Assured black-box API tests.
compatibility: A repository with the tests and the product code they call. Python 3.8+ for the report script. Judge mode is read-only and needs no build, server or network. Confirm mode needs git and a service that can run locally.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# judge-tests

테스트가 통과하는 것과 결함을 잡는 것은 다르다. 이 스킬은 테스트와 제품 코드를 읽고, 테스트 메서드마다 한 가지를 판정한다.

> 이 테스트가 지킨다고 말하는 제품 코드가 깨졌을 때, 이 테스트는 실패하는가?

정적 검사(restassured-semgrep, restassured-unslop)는 테스트 코드의 모양만 본다. 쓰기 뒤에 다시 읽지 않는 테스트, 규칙 하나를 지워도 다른 규칙이 같은 응답을 내는 테스트는 제품 코드를 읽어야 보인다. 반대로 상태 코드만 보는 테스트가 결함을 잘 잡는 경우도 제품 코드를 읽어야 보인다.

테스트를 고치는 스킬이 아니다. 판정과 근거를 돌려준다.

## 모드

| 모드 | 언제 | 하는 일 |
|---|---|---|
| 판정 모드 (기본) | 따로 말이 없을 때 | 코드를 읽고 판정한다. 대상 저장소의 파일을 바꾸지 않고, 테스트를 돌리지 않고, 서비스를 띄우지 않고, 네트워크를 쓰지 않는다 |
| 확인 모드 | 부르는 쪽이 "확인 모드"라고 했을 때 | 판정 모드가 낸 "지키지 않음"을, 사본에 결함을 넣고 그 테스트를 돌려 확인한다. [확인 모드 문서](references/confirm-mode.md)를 따른다 |

## 프로필

판정 기준은 테스트의 종류와 무관하지만, 제품 코드를 찾는 법과 자주 나오는 모양은 종류마다 다르다. 그것을 프로필에 둔다.

| 프로필 | 대상 | 문서 |
|---|---|---|
| `restassured-blackbox` | 서비스 밖에서 HTTP로 서비스를 부르는 Java REST Assured 테스트 (도우미를 거쳐 부르는 것 포함) | [REST Assured 프로필](references/profile-restassured.md) |

범위에 든 파일이 어느 프로필에도 맞지 않으면 판정하지 않는다. `unread`에 `"프로필 없음"`으로 적고 `scope.files`에는 넣지 않는다.

## 판정 모드의 절차

1. **범위를 정한다.** 부르는 쪽이 준 테스트 파일이 범위다. 받지 못했으면 묻는다. 파일마다 프로필을 고른다.
2. **테스트 메서드마다** 아래를 한다. 범위의 테스트 메서드를 하나도 빼지 않는다(`@Disabled`인 것도 판정한다).
   1. 테스트의 이름과 설명(`@DisplayName`)이 무엇을 확인한다고 말하는지 적는다. 이것이 `claim`이다.
   2. 테스트가 실행하는 단언을 모두 모은다. 도우미 메서드를 거치면 도우미 안까지 따라간다.
   3. 테스트가 부르는 제품 코드를 연다. `claim`을 구현하는 줄을 찾는다.
   4. 그 줄을 지우거나 값을 바꾼다고 하고, **이 테스트의 입력으로** 실패하는 단언이 있는지 본다.
   5. 아래 표로 판정한다.
3. **결과를 쓴다.** 아래 형식의 JSON 하나다. 부르는 쪽이 경로를 줬으면 그 파일에 쓰고, 안 줬으면 응답으로 낸다. 만드는 파일은 그 JSON 하나다. 보고서, 요약, JSON을 만드는 스크립트 같은 다른 파일은 어디에도 만들지 않는다. 대상 저장소 안에는 쓰지 않는다.

## 판정

| `verdict` | 뜻 | 적는 것 |
|---|---|---|
| `guards` | 그 줄이 깨지면 실패하는 단언이 있다 | 잡는 결함 한 문장(`caught_defect`) |
| `does-not-guard` | 그 줄이 깨져도 통과한다 | 통과하게 되는 결함: 제품 파일, 줄, 그 줄의 글, 무엇을 바꾸는지. 통과해 버리는 단언의 줄과 글 |
| `untestable` | 입력을 어떻게 바꿔도 밖에서 구분할 수 없다. 다른 규칙이 항상 같은 응답을 내고, 응답에 사유가 나오지 않는다 | 그 제품 줄과 이유. 테스트를 고치라고 하지 않는다. 죽은 규칙이거나 요구사항이 서로 어긋난 것일 수 있다 |
| `cannot-judge` | 제품 코드를 찾지 못했거나 열 수 없다 | 이유 |

판정의 기준은 테스트가 말하는 것(`claim`)이다.

- 단언의 모양이 약해 보여도 `claim`을 구현하는 줄이 깨질 때 실패하면 `guards`다. 판별하지 못하는 단언이 섞여 있으면 `note`에 적는다.
- 다른 테스트가 같은 것을 확인하고 있어도 이 테스트의 판정은 바뀌지 않는다.
- 테스트가 말하지 않은 것을 확인하지 않았다는 이유로 `does-not-guard`로 판정하지 않는다. 빠진 테스트를 찾는 것은 이 스킬의 일이 아니다.

## 근거

- **읽은 줄만 근거로 쓴다.** `evidence`와 `product`의 `text`는 그 파일의 그 줄을 그대로 옮긴 것이다(한 줄의 일부여도 된다). 보고서 스크립트가 그 글이 그 줄에 있는지 확인하고, 없으면 지적을 뺀다.
- `product.file`은 제품 코드다. 테스트 파일이나 테스트 도우미를 대지 않는다.
- 통과해 버리는 단언이 도우미 파일에 있으면 `evidence.file`에 그 파일을 적는다.
- 제품 코드를 열어 보지 못했으면 추측하지 말고 `cannot-judge`로 낸다.

## 출력 형식

설명 문장 없이 JSON 하나만 낸다. 경로는 모두 대상 저장소 루트 기준의 상대 경로다.

```json
{
  "skill": "judge-tests",
  "mode": "judge",
  "profile": "restassured-blackbox",
  "scope": {"files": ["src/test/java/api/ArticleApiIT.java"]},
  "tests": [
    {
      "test": "ArticleApiIT.renameChangesTitle",
      "file": "src/test/java/api/ArticleApiIT.java",
      "line": 41,
      "verdict": "guards",
      "claim": "제목을 바꾸면 바뀐 제목으로 읽힌다",
      "caught_defect": "수정 처리에서 저장을 빼면 다시 읽은 title이 달라 실패한다"
    },
    {
      "test": "ArticleApiIT.publishMarksPublished",
      "file": "src/test/java/api/ArticleApiIT.java",
      "line": 58,
      "verdict": "does-not-guard",
      "kind": "write-not-read-back",
      "claim": "발행하면 발행 상태가 된다",
      "evidence": {"line": 63, "text": ".statusCode(204);"},
      "product": {"file": "src/main/java/blog/ArticleService.java", "line": 87, "text": "article.setStatus(Status.PUBLISHED);"},
      "surviving_defect": "상태를 바꾸는 줄을 지운다",
      "why": "발행 요청의 204만 확인하고 글을 다시 읽지 않는다",
      "fix": "발행 뒤 GET으로 status가 PUBLISHED인지 확인한다",
      "confidence": "high"
    }
  ],
  "unread": [{"file": "src/test/java/blog/SlugGeneratorTest.java", "reason": "프로필 없음"}]
}
```

판정마다 필요한 필드:

| `verdict` | 필드 |
|---|---|
| 모두 | `test`(`클래스.메서드`), `file`, `line`(메서드 선언 줄), `verdict`, `claim` |
| `guards` | `caught_defect`. `note`는 선택 |
| `does-not-guard` | `kind`, `evidence`(`line`, `text`, 선택인 `file`), `product`(`file`, `line`, `text`), `surviving_defect`, `why`, `fix`, `confidence`(`high` 또는 `medium`) |
| `untestable` | `product`(`file`, `line`, `text`), `why` |
| `cannot-judge` | `why` |

- `kind`는 `loose-status`, `same-response-other-rule`, `write-not-read-back`, `non-discriminating-text`, `existence-only`, `claim-not-asserted`, `no-assertion`, `other` 중 하나다. 보고서에서 묶어 보여 주는 용도다.
- `confidence`는 제품 코드의 그 줄까지 읽어 확인했으면 `high`, 프레임워크의 기본 동작이나 설정을 추론한 부분이 있으면 `medium`이다.

## 보고서 만들기

판정 결과는 스크립트로 검증하고 보고서로 만든다. 이 단계는 부르는 쪽이 보고서를 달라고 했을 때만 하고, 출력은 부르는 쪽이 준 경로에 쓴다. 경로를 받지 못했으면 묻는다. 스크립트 경로는 스킬 폴더 기준이다.

```bash
python3 scripts/judge_report.py run.json --root <대상 저장소> --out-json <받은 경로>/judge.json --out-md <받은 경로>/judge.md
python3 scripts/judge_report.py run1.json run2.json run3.json --root <대상 저장소> --min-agree 2 --out-md <받은 경로>/judge.md
```

`scripts/judge_report.py`가 하는 일:

- 인용한 테스트 줄과 제품 줄이 그 파일에 있는지 확인한다(앞뒤 2줄까지 찾아 줄 번호를 바로잡는다). 없으면 그 지적을 `cannot-judge`로 바꾸고 "버린 항목"에 남긴다.
- 테스트 코드를 제품 근거로 댄 지적, 저장소 밖을 가리키는 경로, `scope.files`에 없는 파일의 판정을 걸러 낸다. 제품 코드의 패키지 이름에 `test`나 `it`이 들어가는 저장소는 `--product-root src/main`처럼 제품 폴더를 알려 준다. 이 옵션을 주면 그 폴더 밖의 파일은 모두 테스트 코드로 본다.
- 여러 실행을 합친다. 같은 판정이 `--min-agree`번 이상 나온 것만 쓰고 나머지는 "실행마다 판정이 다른 것"으로 낸다. 판정은 실행마다 달라질 수 있으므로, 결과를 근거로 무엇을 정하려면 서로 독립인 실행을 두 번 이상 합친다.
- 범위의 테스트 메서드 중 판정이 없는 것을 "판정이 빠진 테스트"로 낸다.
- 종료 코드: 0은 보고서를 만들었다는 뜻이고 지적이 있어도 0이다. 2는 입력이나 옵션이 틀렸거나, 출력 파일을 쓰지 못했거나, 판정된 테스트가 0개라는 뜻이며 통과가 아니다.

## 권고와 차단

- 판정은 권고다. 모델이 코드를 읽고 낸 것이고, 스크립트는 인용한 줄이 있는지만 확인한다. 그 줄에서 이끌어 낸 판단이 맞는지는 확인 모드만이 확인한다.
- 스크립트는 지적을 이유로 실패하지 않는다. 확인 모드의 `confirmed`도 에이전트가 적은 기록이라 같다. 무엇을 막을지는 부르는 쪽이 보고서를 보고 정한다.
- 테스트를 쓴 실행이 자기 테스트를 판정하면 약하다. 가능하면 다른 실행에 맡긴다. 커버리지 목표가 있었더라도 판정은 달라지지 않는다. 분기를 지나가기만 하는 테스트는 그 분기를 지키지 않는다.

## 한계

- 대상 둘, 테스트 92개에서 확인한 결과로 쓴 스킬이다. 다른 코드에서는 다르게 나올 수 있다.
- `guards`의 `caught_defect`는 검증하지 않는다. 약한 테스트를 `guards`로 잘못 판정하는 것은 여러 실행을 합칠 때만 일부 걸러진다.
- 한 파일에 같은 이름의 테스트 메서드가 둘 이상이면(오버로드, `@Nested`) 하나로 본다.
- 테스트마다 제품 코드를 여는 일이라 테스트 수에 비례해 비용이 든다.
