---
name: claim-mutation-judge
description: Use when asked to prove by running whether tests catch defects - to find tests that pass but guard nothing, to validate AI-generated tests or tests written for a coverage target, or to check that a named test fails when the code it claims to guard is broken. For each test it injects one defect into a throwaway copy of the product code, rebuilds and restarts the service, runs that one test, and reports guards, does-not-guard or unverified. It gives no verdict from reading alone. First profile is Java REST Assured black-box API tests.
compatibility: Needs the tests and the product code they call in one repository, git, the project's build tools, and a service that can be built and started locally (rebuilt and restarted once per defect). Not usable in a read-only or build-less environment. Python 3.8+ for the report script.
metadata:
  author: baekchangjoon
  version: "2.0.0"
  language: ko
---

# claim-mutation-judge

테스트가 통과하는 것과 결함을 잡는 것은 다르다. 이 스킬은 테스트마다 결함 하나를 제품 코드에 실제로 넣고 그 테스트를 돌려, 한 가지를 확인한다.

> 이 테스트가 지킨다고 말하는 제품 코드가 깨졌을 때, 이 테스트는 실패하는가?

- **claim**: 테스트가 이름과 설명으로 지킨다고 말하는 것. "수정하면 저장된다" 같은 한 문장이다.
- **mutation**: 그 claim을 구현하는 제품 코드 한 곳을 깨뜨리는 변경. "`save` 호출을 지운다" 같은 결함 하나다. 사본에만 넣는다.
- **judge**: mutation을 넣고 돌린 결과로만 내린 판정. 코드를 읽고 짐작한 것은 판정이 아니다.

PIT 같은 mutation testing 도구와 묻는 것은 같고 방법이 다르다.

| | PIT류 도구 | 이 스킬 |
|---|---|---|
| 결함을 고르는 법 | 정해진 연산자로 코드 전체에 기계적으로 많이 만든다 | 테스트의 claim을 읽고, 그것을 구현하는 줄에 하나를 고른다 |
| 돌리는 곳 | 테스트와 같은 JVM의 코드 | 따로 띄운 서비스. 결함마다 다시 빌드하고 띄운다 |
| 결과 | 코드의 점수(죽은 변이의 비율) | 테스트마다 하나의 판정. 점수가 아니다 |

테스트를 고치는 스킬이 아니다. 판정과 실행 기록을 돌려준다.

## 쓸 수 있는 조건

- 서비스를 로컬이나 테스트 전용 환경에서 빌드하고 띄울 수 있어야 한다. 테스트가 운영·공유 환경을 부르면 하지 않는다. 대상 환경이 불분명하면 실행하지 않고 묻는다.
- 결함마다 빌드와 기동을 다시 한다. 테스트가 많으면 시작하기 전에 결함 수와 걸릴 빌드 횟수를 알리고, 부르는 쪽이 범위를 줄일 수 있게 한다.
- 조건이 안 되면 코드만 읽고 판정하지 않는다. 모든 테스트를 `unverified`로 낸다.

## 프로필

제품 코드를 찾는 법과 자주 나오는 모양은 테스트의 종류마다 다르다. 그것을 프로필에 둔다.

| 프로필 | 대상 | 문서 |
|---|---|---|
| `restassured-blackbox` | 서비스 밖에서 HTTP로 서비스를 부르는 Java REST Assured 테스트 (도우미를 거쳐 부르는 것 포함) | [REST Assured 프로필](references/profile-restassured.md) |

범위에 든 파일이 어느 프로필에도 맞지 않으면 다루지 않는다. `unread`에 `"프로필 없음"`으로 적고 `scope.files`에는 넣지 않는다.

## 절차

1. **범위를 정한다.** 부르는 쪽이 준 테스트 파일이나 테스트 메서드가 범위다. 받지 못했으면 묻는다. 파일마다 프로필을 고른다.
2. **넣을 결함을 고른다.** 테스트 메서드마다 아래를 한다. 실행을 준비하는 단계이고, 여기서 든 생각은 결과에 판정으로 적지 않는다.
   1. 테스트의 이름과 설명(`@DisplayName`)이 무엇을 확인한다고 말하는지 적는다. 이것이 `claim`이다.
   2. 테스트가 실행하는 단언을 모두 모은다. 도우미 메서드를 거치면 도우미 안까지 따라간다.
   3. `@Disabled`처럼 돌지 않을 것이 보이는 테스트는 여기서 멈추고 `unverified`(`test-not-executed`)로 낸다.
   4. 테스트가 부르는 제품 코드를 열고 `claim`을 구현하는 줄을 찾는다. 찾지 못하면 `unverified`(`no-product-code`)다.
   5. 그 줄을 깨뜨리는 변경 하나를 고른다. claim이 거짓이 되고, 빌드는 되고, 그 밖의 동작은 되도록 그대로인 변경이다. 테스트가 잡을 만한 것이나 놓칠 만한 것을 골라 맞추지 않는다.
   6. 결함이 밖에서 보이는지 확인할 요청 하나를 정한다. 테스트의 입력과 달라도 된다.
3. **돌린다.** [실행 절차](references/run-procedure.md)를 처음부터 끝까지 따른다. 사본을 만들고, 결함 없이 돌리고, 결함마다 넣고 돌리고, 결함을 뺀 뒤 다시 돌리고, 정리한다.
4. **판정한다.** 아래 표로 정한다.
5. **결과를 쓴다.** 아래 형식의 JSON 하나다. 부르는 쪽이 경로를 줬으면 그 파일에 쓰고, 안 줬으면 응답으로 낸다. 범위의 테스트 메서드를 하나도 빼지 않는다. 대상 저장소 안에는 쓰지 않는다.
6. **결과를 점검한다.** `python3 scripts/judge_report.py <결과 JSON> --root <대상 저장소>`를 돌려 `dropped`와 `missing`이 비었는지 본다(출력 옵션이 없으면 파일을 만들지 않는다). 줄 번호나 필드 이름처럼 옮겨 적다 틀린 것만 고친다. 하지 않은 실행을 채워 넣지 않는다. 모든 테스트가 `unverified`면 종료 코드가 2인데, 그것은 고칠 것이 아니다.

## 판정

| `verdict` | 실행에서 본 것 |
|---|---|
| `guards` | 결함 없이 통과했다. 결함을 넣자 밖에서 응답이 달라졌고, 테스트가 `claim`을 확인하는 단언에서 실패했다. 결함을 빼자 다시 통과했다 |
| `does-not-guard` | 결함 없이 통과했다. 결함을 넣자 밖에서 응답이 달라졌는데도 테스트가 통과했다 |
| `unverified` | 위 둘 중 어느 것도 보지 못했다. 지킨다는 뜻도, 지키지 않는다는 뜻도 아니다 |

- 세 값 말고는 없다. 돌리지 못한 테스트를 "아마 지킨다"처럼 적지 않는다.
- `guards`는 넣어 본 그 결함을 잡았다는 뜻이다. 다른 결함도 잡는지는 말하지 않는다.
- 판정의 기준은 테스트가 말하는 것(`claim`)이다. 테스트가 말하지 않은 것을 확인하지 않았다는 이유로 `does-not-guard`로 내지 않는다. 빠진 테스트를 찾는 것은 이 스킬의 일이 아니다.
- 다른 테스트가 같은 것을 확인하고 있어도 이 테스트의 판정은 바뀌지 않는다.

`unverified`의 `reason`(둘 이상이면 절차에서 먼저 걸린 것 하나를 쓰고 나머지는 `note`에 적는다):

| `reason` | 언제 |
|---|---|
| `no-product-code` | 제품 코드를 찾지 못해 넣을 결함을 고르지 못했다 |
| `service-not-run` | 사본을 만들지 못했거나, 서비스를 로컬에서 띄울 수 없거나, 띄워도 되는 환경인지 알 수 없다 |
| `baseline-failed` | 결함이 없는데도 테스트가 실패한다. 결함을 뺀 뒤의 재실행에서 실패한 것도 여기다 |
| `test-not-executed` | `@Disabled`, 조건부 실행, 잘못된 필터 등으로 그 테스트가 실제로 돌지 않았다 |
| `mutated-build-failed` | 결함을 넣으면 빌드나 기동이 안 된다 |
| `defect-not-visible` | 결함을 넣어도 밖에서 응답이 달라지는 요청을 찾지 못했다 |
| `failed-elsewhere` | 결함을 넣자 테스트가 실패했지만 `claim`을 확인하는 단언이 아니라 다른 곳(사전 준비, 연결 오류)에서 실패했다 |
| `timeout` | 시간 제한을 넘었다 |
| `other` | 그 밖의 이유. `why`에 적는다 |

**`defect-not-visible`에 대해.** 규칙 하나를 지워도 다른 규칙이 늘 같은 응답을 내면 어떤 테스트도 그 규칙을 지킬 수 없다. 그러나 요청 몇 개로는 "어떤 입력으로도 보이지 않는다"를 증명하지 못한다. 그래서 따로 판정을 두지 않고 `unverified`로 낸다. `why`에는 보내 본 요청과 응답을 적는다. 어느 규칙이 가리는지는 `note`에 "추정:"을 앞에 붙여 적을 수 있다. 테스트를 고치라고 하지 않는다. 죽은 규칙이거나 요구사항이 서로 어긋난 것일 수 있다.

## 출력 형식

설명 문장 없이 JSON 하나만 낸다. 경로는 모두 대상 저장소 루트 기준의 상대 경로다.

```json
{
  "skill": "claim-mutation-judge",
  "profile": "restassured-blackbox",
  "scope": {"files": ["src/test/java/api/ArticleApiIT.java"]},
  "run_env": {"copy": "/tmp/tmp.Ab12Cd/claim-mutation", "port": 18080, "pgids": [48211, 48377, 48590]},
  "tests": [
    {
      "test": "ArticleApiIT.renameChangesTitle",
      "file": "src/test/java/api/ArticleApiIT.java",
      "line": 41,
      "verdict": "guards",
      "claim": "제목을 바꾸면 바뀐 제목으로 읽힌다",
      "evidence": {"line": 52, "text": ".body(\"title\", equalTo(\"after\"));"},
      "mutation": {"file": "src/main/java/blog/ArticleService.java", "line": 64, "text": "articles.save(article);", "change": "save 호출을 지운다"},
      "run": {
        "command": "./gradlew test --rerun-tasks --tests 'api.ArticleApiIT.renameChangesTitle'",
        "baseline": {"result": "pass", "tests_run": 1},
        "probe": {"request": "PATCH /api/articles/7 {title: after} 뒤 GET /api/articles/7", "before": "title=after", "after": "title=before"},
        "mutated": {"result": "fail", "tests_run": 1, "failure": "JSON path title doesn't match. Expected: after, Actual: before"},
        "control": {"result": "pass", "tests_run": 1}
      }
    },
    {
      "test": "ArticleApiIT.publishMarksPublished",
      "file": "src/test/java/api/ArticleApiIT.java",
      "line": 58,
      "verdict": "does-not-guard",
      "kind": "write-not-read-back",
      "claim": "발행하면 발행 상태가 된다",
      "evidence": {"line": 63, "text": ".statusCode(204);"},
      "mutation": {"file": "src/main/java/blog/ArticleService.java", "line": 87, "text": "article.setStatus(Status.PUBLISHED);", "change": "상태를 바꾸는 줄을 지운다"},
      "why": "발행 요청의 204만 확인하고 글을 다시 읽지 않는다",
      "fix": "발행 뒤 GET으로 status가 PUBLISHED인지 확인한다",
      "run": {
        "command": "./gradlew test --rerun-tasks --tests 'api.ArticleApiIT.publishMarksPublished'",
        "baseline": {"result": "pass", "tests_run": 1},
        "probe": {"request": "POST /api/articles/7/publish 뒤 GET /api/articles/7", "before": "status=PUBLISHED", "after": "status=DRAFT"},
        "mutated": {"result": "pass", "tests_run": 1}
      }
    },
    {
      "test": "ArticleApiIT.rejectsLockedArticle",
      "file": "src/test/java/api/ArticleApiIT.java",
      "line": 77,
      "verdict": "unverified",
      "reason": "test-not-executed",
      "claim": "잠긴 글은 고칠 수 없다",
      "why": "@Disabled가 붙어 있어 돌지 않는다"
    }
  ],
  "unread": [{"file": "src/test/java/blog/SlugGeneratorTest.java", "reason": "프로필 없음"}]
}
```

| `verdict` | 필드 |
|---|---|
| 모두 | `test`(`클래스.메서드`), `file`, `line`(메서드 선언 줄), `verdict`, `claim`. `note`는 선택 |
| `guards` | `evidence`(실패한 단언: `line`, `text`, 선택인 `file`), `mutation`(`file`, `line`, `text`, `change`), `run`(`command`, `baseline`, `probe`, `mutated`와 그 안의 `failure`, `control`) |
| `does-not-guard` | `kind`, `evidence`(통과해 버린 단언), `mutation`, `why`, `fix`, `run`(`command`, `baseline`, `probe`, `mutated`) |
| `unverified` | `reason`, `why` |

- 파일의 테스트 메서드 가운데 몇 개만 범위로 받았으면 `scope.tests`에 `클래스.메서드`로 적는다(`"scope": {"files": [...], "tests": ["ArticleApiIT.renameChangesTitle"]}`). 그러면 나머지 메서드를 "기록이 없는 테스트"로 내지 않는다. 파일 전체가 범위면 적지 않는다. 돌리지 못한 테스트를 빼려고 범위를 줄이지 않는다.
- `evidence`와 `mutation`의 `text`는 그 파일의 그 줄을 그대로 옮긴 것이다(한 줄의 일부여도 된다). `mutation`의 줄은 결함을 넣기 전의 줄이다. `if` 블록처럼 여러 줄을 바꾸면 첫 줄을 적고 범위를 `change`에 적는다. 단언이 도우미 파일에 있으면 `evidence.file`에 그 파일을 적는다.
- `mutation.file`은 제품 코드다. 테스트 파일이나 테스트 도우미를 대지 않는다.
- `run`에는 실제로 본 것만 적는다. `tests_run`은 테스트 도구가 보고한, 건너뛴 것을 뺀 실행 건수다. `failure`는 테스트 도구가 낸 실패 메시지를 옮긴다.
- `kind`는 `loose-status`, `same-response-other-rule`, `write-not-read-back`, `non-discriminating-text`, `existence-only`, `claim-not-asserted`, `no-assertion`, `other` 중 하나다. 왜 통과해 버렸는지를 묶어 보여 주는 용도다.

## 보고서 만들기

점검에 쓴 스크립트가 보고서도 만든다. 부르는 쪽이 보고서를 달라고 했을 때만 하고, 출력은 부르는 쪽이 준 경로에 쓴다. 경로를 받지 못했으면 묻는다. 스크립트 경로는 스킬 폴더 기준이다.

```bash
python3 scripts/judge_report.py run.json --root <대상 저장소> --out-json <받은 경로>/judge.json --out-md <받은 경로>/judge.md
```

`scripts/judge_report.py`가 하는 일:

- `guards`와 `does-not-guard`마다 `run`이 빠짐없고 판정과 맞는지 확인한다. `probe`의 전후가 같거나, 실행 건수가 0이거나, 결과가 판정과 어긋나면 그 판정을 `unverified`로 바꾸고 "버린 항목"에 남긴다.
- 인용한 단언과 제품 줄이 그 파일에 있는지 확인한다(앞뒤 2줄까지 찾아 줄 번호를 바로잡는다). 없으면 같게 처리한다.
- 테스트 코드를 `mutation.file`로 댄 판정, 저장소 밖을 가리키는 경로, `scope.files`에 없는 파일의 항목을 걸러 낸다. 제품 코드의 패키지 이름에 `test`나 `it`이 들어가는 저장소는 `--product-root src/main`처럼 제품 폴더를 알려 준다. 이 옵션을 주면 그 폴더 밖의 파일은 모두 테스트 코드로 본다.
- 결과 파일을 여럿 주면 합친다. 테스트를 나눠 돌렸거나 되풀이해 돌렸을 때 쓴다. 확인하지 못한 실행은 확인한 실행의 결과를 바꾸지 않는다. 한 실행은 `guards`, 다른 실행은 `does-not-guard`면 다수결로 정하지 않고 넣은 결함과 함께 "실행마다 결과가 다른 것"으로 낸다. 결함이 서로 달랐다면 둘 다 맞는 관찰이고, 같은 결함이었다면 테스트나 환경이 흔들리는 것이다.
- 범위(`scope.files`, 있으면 `scope.tests`)의 테스트 메서드 중 항목이 없는 것을 "기록이 없는 테스트"로 낸다.
- 종료 코드: 0은 보고서를 만들었다는 뜻이고 `does-not-guard`가 있어도 0이다. 2는 입력이나 옵션이 틀렸거나, 출력 파일을 쓰지 못했거나, 실행으로 확인한 테스트가 0개라는 뜻이며 통과가 아니다.

## 권고와 차단

- 스크립트는 `run`이 사실인지 확인하지 못한다. 에이전트가 적은 기록이다. 그래서 `does-not-guard`를 이유로 실패하지 않는다. 무엇을 막을지는 부르는 쪽이 보고서와 로그를 보고 정한다.
- 테스트를 쓴 실행이 자기 테스트를 판정하면 약하다. 가능하면 다른 실행에 맡긴다.

## 한계

- 서비스를 로컬에서 띄울 수 없는 저장소, 읽기만 되는 환경에서는 쓸 수 없다.
- 결함마다 빌드와 기동을 다시 하므로 결함 수에 비례해 시간이 든다.
- 테스트마다 결함 하나만 넣는다. claim을 깨뜨리는 다른 결함은 통과할 수 있다. 어떤 결함을 고를지는 에이전트가 정하므로 실행마다 다를 수 있다.
- 한 파일에 같은 이름의 테스트 메서드가 둘 이상이면(오버로드, `@Nested`) 하나로 본다.
