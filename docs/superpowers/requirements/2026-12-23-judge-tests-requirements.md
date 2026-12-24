# judge-tests 요구사항명세

> 2026-12-24에 이 스킬은 실행으로 확인한 결과만 내는 `claim-mutation-judge`로 바뀌었다. 아래는 바뀌기 전 `judge-tests`의 기록이고 내용은 고치지 않았다. 바뀐 점은 [2026-12-24 요구사항명세](2026-12-24-claim-mutation-judge-requirements.md)에 있다.

> 출처(design spec): docs/superpowers/specs/2026-12-23-judge-tests-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐 (대상 매트릭스 전부 green)

검증 레벨은 셋이다.

- **E2E black-box**: `tests/judge-selftest.sh`가 `judge_report.py`를 프로세스 밖에서 실행해 기대 출력과 비교한다. CI에서 돈다. 경우마다 이름에 REQ-ID를 넣는다.
- **unit**: `tests/test_judge_report.py`, `tests/test_judge_skill_files.py`. CI에서 돈다.
- **local eval**: 모델을 쓰는 확인이고 사람이 손으로 돌린다. 대상(`~/agentic-bbtg-fresh-eval/eval/work/runs/spring-petclinic/03/repo`의 `20659dd`, `.../order-service/03/repo`의 `cc08b52`)이 이 저장소에 없어 CI에서 돌릴 수 없다. 과제 프롬프트, 실행별 JSON, 합친 보고서를 `docs/checks/judge-tests-eval/`에, 결과 정리를 `docs/checks/2026-12-23-judge-tests-eval.md`에 남긴다. 3회 실행을 합친 한 번의 결과이며 경향이 아니다. 이 레벨의 요구가 통과하지 못하면 완료가 아니고, 미룰지는 사용자가 정한다.

## 요구사항 목록

### 스크립트 `judge_report.py`

### REQ-001 — 실행 결과에서 JSON을 꺼낸다
- 유형: Functional
- 우선순위: Must
- 설명: 실행 결과 파일마다 JSON 객체 하나를 읽는다. ```` ```json ```` 블록 안에 있어도 되고 JSON 그대로여도 된다.
- 수용기준:
  - Given 앞뒤에 설명 문장이 있고 ```` ```json ```` 블록에 결과가 든 파일, When 스크립트를 실행하면, Then 그 블록의 판정을 읽어 보고서를 만든다.
  - Given JSON이 아닌 파일, When 스크립트를 실행하면, Then 종료 코드가 2이고 stderr에 파일 이름과 이유가 나온다.
  - Given 최상위가 배열이거나, `tests`가 배열이 아니거나, `scope.files`가 문자열의 배열이 아닌 JSON, When 스크립트를 실행하면, Then 종료 코드가 2다.
- 검증 레벨: E2E black-box

### REQ-002 — 형식이 틀린 항목을 버린다
- 유형: Functional
- 우선순위: Must
- 설명: 판정마다 필요한 필드(설계 5.5의 표)가 빠졌거나, 타입이 틀렸거나, `verdict`·`confidence`·`confirmation.status`가 정해진 값이 아니면 그 항목을 버리고 이유를 `dropped`에 남긴다. 모르는 `kind`는 `other`로 바꾼다.
  - 글은 공백만이 아닌 문자열이다. 줄 번호는 1 이상의 정수다(`true`/`false`는 정수로 받지 않는다).
  - `evidence`는 `line`, `text`가 있는 객체다. `file`은 있어도 되고 없어도 된다.
  - `product`는 `file`, `line`, `text`가 있는 객체다.
  - `confirmation`은 있으면 `status`가 있는 객체다. `command`, `note`는 있으면 문자열이다.
  - `test`는 마지막 `.` 뒤가 메서드 이름이다. `.`이 없으면 전체가 메서드 이름이다. 메서드 이름이 비면 버린다.
- 수용기준:
  - Given `surviving_defect`가 없는 `does-not-guard` 항목, When 스크립트를 실행하면, Then 그 항목은 `tests`에 없고 `dropped`에 빠진 필드 이름과 함께 있다.
  - Given `verdict`가 `weak`인 항목, `line`이 문자열인 항목, `line`이 `true`인 항목, `product`가 문자열인 항목, `product.text`가 공백뿐인 항목, `test`가 `OwnerApiIT.`인 항목, When 스크립트를 실행하면, Then 여섯 다 `dropped`에 이유와 함께 있다.
  - Given `kind`가 정해진 값이 아닌 `does-not-guard` 항목(다른 필드는 맞음), When 스크립트를 실행하면, Then 지적이 남고 출력의 `kind`가 `other`다.
- 검증 레벨: E2E black-box

### REQ-003 — 테스트 메서드 선언을 확인하고 줄 번호를 바로잡는다
- 유형: Functional
- 우선순위: Must
- 설명: 항목의 테스트 메서드가 `file`에 선언돼 있어야 한다. Java 파일에서는 REQ-009가 찾는 테스트 메서드(테스트 애노테이션이 붙은 것)여야 한다. `line`이 선언 줄과 다르면 선언 줄로 바꾼다.
- 수용기준:
  - Given 메서드는 있지만 `line`이 틀린 항목, When 스크립트를 실행하면, Then 출력의 `line`이 선언 줄이다.
  - Given 파일에 없는 메서드 이름을 댄 항목, When 스크립트를 실행하면, Then 그 항목은 `dropped`에 있다.
  - Given 없는 파일을 댄 항목, When 스크립트를 실행하면, Then 그 항목은 `dropped`에 있다.
  - Given 파일에 있지만 테스트 애노테이션이 없는 메서드(`notATest`)를 댄 항목, When 스크립트를 실행하면, Then 그 항목은 `dropped`에 있다.
- 검증 레벨: E2E black-box

### REQ-004 — 근거가 맞는 지적을 남긴다
- 유형: Functional
- 우선순위: Must
- 설명: `evidence.text`와 `product.text`가 해당 파일의 그 줄과 맞으면 지적을 그대로 둔다. 양쪽 모두 이어진 공백을 한 칸으로 줄이고 앞뒤 공백을 뗀 뒤, 근거의 글이 그 줄에 들어 있으면 맞는 것이다.
- 수용기준:
  - Given 두 근거가 모두 정확한 `does-not-guard` 항목, When 스크립트를 실행하면, Then 출력에서 그 테스트의 `verdict`가 `does-not-guard`다.
- 검증 레벨: E2E black-box

### REQ-005 — 2줄 안에서 어긋난 줄 번호를 바로잡는다
- 유형: Functional
- 우선순위: Must
- 설명: 근거의 글이 적힌 줄에 없고 앞뒤 2줄 안에 있으면 줄 번호를 그 줄로 바꾸고 지적을 남긴다. 찾는 순서는 적힌 줄, 한 줄 위, 한 줄 아래, 두 줄 위, 두 줄 아래이고 처음 맞는 줄을 쓴다.
- 수용기준:
  - Given `product.line`이 실제보다 2 큰 항목, When 스크립트를 실행하면, Then 지적이 남고 출력의 `product.line`이 실제 줄이다.
  - Given `product.line`이 실제보다 3 큰 항목, When 스크립트를 실행하면, Then 근거 불일치로 처리된다(REQ-006).
- 검증 레벨: E2E black-box

### REQ-006 — 근거가 틀린 지적을 지적에서 뺀다
- 유형: Functional
- 우선순위: Must
- 설명: 근거 불일치인 `does-not-guard`와 `untestable`은 `cannot-judge`(이유: 근거 불일치)로 바꾸고 `dropped`에도 남긴다.
- 수용기준:
  - Given `product.text`가 그 파일 어디에도 없는 `does-not-guard` 항목, When 스크립트를 실행하면, Then 그 테스트의 `verdict`는 `cannot-judge`이고, `dropped`에 어느 근거가 틀렸는지 있다.
- 검증 레벨: E2E black-box

### REQ-007 — 제품 근거로 테스트 코드를 댄 지적을 뺀다
- 유형: Functional
- 우선순위: Must
- 설명: `product.file`이 테스트 코드면 근거 불일치로 처리한다. `scope.files`에 든 파일은 항상 테스트 코드다. 그 밖에는, `--product-root`가 없으면 경로에 `test`, `tests`, `it`, `integrationTest`, `testFixtures` 폴더가 있는 파일을 테스트 코드로 본다. `--product-root DIR`(여러 번 줄 수 있음, `--root` 기준 상대 경로)을 주면 폴더 이름으로 가르지 않고, 그 폴더들 안에 있지 않은 파일을 모두 테스트 코드로 본다.
- 수용기준:
  - Given `product.file`이 판정 대상 테스트 파일인 항목, When 스크립트를 실행하면, Then REQ-006과 같이 처리되고 이유에 그 사실이 적힌다.
  - Given `product.file`이 범위 밖의 `src/test/java/.../Support.java`인 항목, When 스크립트를 실행하면, Then 같게 처리된다.
  - Given `product.file`이 `scripts/Tool.java`인 항목, When `--product-root src/main`으로 실행하면, Then 같게 처리된다. `--product-root` 없이 실행하면 지적이 남는다.
  - Given `product.file`이 `src/main/java/demo/it/Service.java`인 항목, When 옵션 없이 실행하면, Then 근거 불일치로 처리되고, `--product-root src/main`으로 실행하면 지적이 남는다.
- 검증 레벨: E2E black-box

### REQ-008 — 여러 실행의 판정을 합친다
- 유형: Functional
- 우선순위: Must
- 설명: 같은 `(file, 메서드)`에 대해 실행마다 한 표다. 표는 근거 검증을 거친 뒤의 판정이다. 표가 `--min-agree`개 이상인 판정이 하나뿐이면 그 판정을 쓴다. 그런 판정이 없거나 둘 이상이면 `disputed`로 낸다. 기본값은 실행 수 전체다. `tests`의 항목에는 항상 `agree`가 있다(실행이 하나면 `1/1`). 확인 기록이 실행마다 다르면 `refuted`, `confirmed`, `inconclusive`, `not-run` 순으로 앞선 것을 쓴다.
- 수용기준:
  - Given 두 실행이 한 테스트를 둘 다 `does-not-guard`로 판정, When 두 파일로 스크립트를 실행하면, Then 그 테스트는 `does-not-guard`다.
  - Given 두 실행이 한 테스트를 `guards`와 `does-not-guard`로 다르게 판정, When 두 파일로 실행하면, Then 그 테스트는 `tests`에 없고 `disputed`에 실행별 판정과 함께 있다.
  - Given 세 실행 중 둘이 `does-not-guard`, When `--min-agree 2`로 실행하면, Then 그 테스트는 `does-not-guard`이고, 내용은 그 판정을 낸 실행 중 명령줄에서 먼저 온 것의 것이며, `agree`가 `2/3`이다.
  - Given 두 실행이 한 테스트를 둘 다 `does-not-guard`로 냈지만 둘 다 근거가 틀림, When 두 파일로 실행하면, Then 그 테스트는 `cannot-judge`다.
  - Given 한 실행 안에 같은 `(file, 메서드)` 항목이 둘, When 스크립트를 실행하면, Then 첫 항목이 쓰이고 둘째는 `dropped`에 있다.
  - Given 실행마다 `scope.files`가 다름, When 함께 실행하면, Then 출력의 `scope.files`는 합집합이다.
  - Given 실행 결과 둘, When `--min-agree 0`, `--min-agree 3`, `--min-agree x`로 실행하면, Then 셋 다 종료 코드가 2이고 stderr에 이유가 나온다.
  - Given 네 실행 중 둘이 `guards`, 둘이 `does-not-guard`, When `--min-agree 2`로 실행하면, Then 그 테스트는 `disputed`에 있다.
  - Given 두 실행이 같은 `does-not-guard`를 냈고 확인 기록이 하나는 `confirmed`, 하나는 `refuted`, When 어느 순서로 실행해도, Then 그 테스트는 `refuted`에 있다.
- 검증 레벨: E2E black-box

### REQ-009 — 판정이 빠진 테스트를 찾는다
- 유형: Functional
- 우선순위: Must
- 설명: `scope.files`의 Java 파일에서 `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory`, `@TestTemplate`이 붙은 메서드를 찾아, `tests`에도 `disputed`에도 `refuted`에도 없는 것을 `missing`으로 낸다. `unread`에 있고 판정이 하나도 없는 파일은 건너뛴다.
- 수용기준:
  - Given 테스트 메서드가 셋인 파일과 그중 둘만 판정한 실행 결과, When 스크립트를 실행하면, Then `missing`에 나머지 하나가 파일, 메서드 이름, 줄과 함께 있다.
  - Given `@ParameterizedTest(name = "a={0}")`, `@ValueSource(strings = {"0", "-1"})`, `@DisplayName("...")`이 여러 줄로 겹친 테스트 메서드, When 판정 없이 실행하면, Then 그 메서드가 `missing`에 있다.
  - Given 주석 처리된 `// @Test`와 블록 주석 안의 테스트 메서드, When 실행하면, Then 그것들은 테스트 메서드로 세지 않는다.
  - Given `@Disabled`가 붙은 테스트 메서드, When 판정 없이 실행하면, Then `missing`에 있다.
  - Given `@org.junit.jupiter.api.Test`로 쓴 메서드, `@Test @Order(1)`처럼 한 줄에 애노테이션이 둘인 메서드, `public <T> List<T> name() throws Exception` 모양의 메서드, `@Nested` 클래스 안의 메서드, When 판정 없이 실행하면, Then 넷 다 `missing`에 있다.
  - Given `@TestInstance(...)`가 붙은 클래스와 `@TestMethodOrder(...)`, When 실행하면, Then 그 애노테이션 때문에 생긴 항목이 `missing`에 없다.
  - Given `scope.files`에도 `unread`에도 있고 판정이 없는 Java 테스트 파일, When 실행하면, Then 그 파일의 테스트 메서드는 `missing`에 없다.
  - Given `refuted`로 옮겨진 테스트, When 실행하면, Then 그 테스트는 `missing`에 없다.
- 검증 레벨: E2E black-box

### REQ-010 — 모르는 확장자는 빠진 판정 점검만 건너뛴다
- 유형: Functional
- 우선순위: Must
- 설명: 테스트 메서드를 찾는 방법은 확장자별 표로 둔다. 표에 없는 확장자의 파일은 `missing` 점검을 건너뛰고 그 사실을 출력에 적는다. 그 파일의 판정에 대한 근거 검증은 그대로 한다(메서드 선언 확인은 이름이 파일에 있는지로 대신한다).
- 수용기준:
  - Given `scope.files`에 `.py` 파일이 있고 그 파일의 판정이 있는 실행 결과, When 스크립트를 실행하면, Then 종료 코드는 0이고, 출력의 `unchecked_files`에 그 파일이 이유(`모르는 확장자`)와 함께 있고, 판정은 남는다.
  - Given `scope.files`에 없는 파일의 경로가 든 실행 결과, When 스크립트를 실행하면, Then 그 경로가 `unchecked_files`에 이유(`파일 없음`)와 함께 있다.
- 검증 레벨: E2E black-box

### REQ-011 — 판정이 0개면 통과로 끝나지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: 합친 결과에 판정된 테스트가 하나도 없으면 종료 코드 2다. `--allow-empty`를 주면 0이다. 판정된 테스트는 `guards`, `does-not-guard`, `untestable`인 것과 `refuted`로 옮겨진 것이다. `cannot-judge`, `disputed`, `missing`은 세지 않는다.
- 수용기준:
  - Given `tests`가 빈 실행 결과, When 스크립트를 실행하면, Then 종료 코드가 2다.
  - Given 같은 입력, When `--allow-empty`로 실행하면, Then 종료 코드가 0이다.
  - Given 지적이 모두 근거 불일치여서 `cannot-judge`만 남는 실행 결과, When 스크립트를 실행하면, Then 종료 코드가 2다.
  - Given 하나뿐인 `does-not-guard`가 확인 모드에서 `refuted`인 실행 결과, When 스크립트를 실행하면, Then 종료 코드가 0이다.
- 검증 레벨: E2E black-box

### REQ-012 — 지적이 있어도 실패로 끝나지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: 판정은 권고다. `does-not-guard`가 있어도, 그것이 확인 모드에서 `confirmed`여도 종료 코드는 0이다. 지적을 이유로 실패하게 하는 옵션은 없다.
- 수용기준:
  - Given `does-not-guard`가 있는 결과, When 스크립트를 실행하면, Then 종료 코드가 0이다.
  - Given `confirmation.status`가 `confirmed`인 `does-not-guard`가 있는 결과, When 스크립트를 실행하면, Then 종료 코드가 0이다.
- 검증 레벨: E2E black-box

### REQ-013 — 반증된 지적을 지적에서 뺀다
- 유형: Functional
- 우선순위: Must
- 설명: `confirmation.status`가 `refuted`인 항목은 "지키지 않음"에 세지 않고 `refuted`로 따로 낸다.
- 수용기준:
  - Given `refuted`인 `does-not-guard`가 하나, `guards`가 하나 있는 결과, When 스크립트를 실행하면, Then `summary`의 `does-not-guard`는 0이고, `refuted`에 그 항목이 있다.
- 검증 레벨: E2E black-box

### REQ-014 — md 보고서를 파일로 쓴다
- 유형: Functional
- 우선순위: Must
- 설명: `--out-md PATH`를 주면 합친 결과로 md 보고서를 쓴다. 순서는 요약(범위, 판정별 개수, 권고임을 알리는 문장), 지키지 않음, 테스트로 고칠 수 없는 것, 판단 못 함, 실행마다 판정이 다른 것, 판정이 빠진 테스트, 반증된 지적, 버린 항목, 읽지 않은 파일, 지킴이다. 항목이 없는 절은 뺀다. 같은 입력이면 같은 내용이다.
- 수용기준:
  - Given 판정 종류가 모두 든 실행 결과, When `--out-md`로 실행하면, Then 파일이 기대 출력과 글자 단위로 같다.
  - Given 같은 입력, When 두 번 실행하면, Then 두 파일이 같다.
- 검증 레벨: E2E black-box

### REQ-015 — 합친 결과를 JSON으로 낸다
- 유형: Functional
- 우선순위: Must
- 설명: 합친 결과를 JSON으로 낸다. `scope`(`files`), `summary`(판정별 개수, 실행 수, 일치 기준), `tests`, `disputed`, `missing`, `refuted`, `dropped`, `unread`, `unchecked_files`가 있다. `--format`을 주면 그 형식을 표준 출력에 낸다. `--format`도 `--out-json`도 `--out-md`도 없으면 JSON을 표준 출력에 낸다. `--out-json`이나 `--out-md`만 주면 파일을 쓰고 표준 출력에는 요약 한 줄만 낸다.
- 수용기준:
  - Given 실행 결과 하나, When `--out-json`으로 실행하면, Then 파일이 유효한 JSON이고 위 키가 모두 있으며 `summary`의 개수가 `tests`의 판정별 개수와 같고, 표준 출력에는 요약 한 줄만 나온다.
  - Given 같은 입력, When 옵션 없이 실행하면, Then 표준 출력이 같은 JSON이다.
  - Given 같은 입력, When `--format markdown`으로 실행하면, Then 표준 출력이 md 보고서다.
- 검증 레벨: E2E black-box

### REQ-016 — 표준 라이브러리만 쓴다
- 유형: Non-functional
- 우선순위: Must
- 설명: `judge_report.py`는 Python 3 표준 라이브러리만 import한다. 네트워크를 쓰지 않는다. 이 스킬의 시험 파일(`tests/test_judge_*.py`, `tests/judge_e2e_cases.py`)도 표준 라이브러리만 쓴다. CI의 `selftest` job은 아무것도 설치하지 않기 때문이다.
- 수용기준:
  - Given 스크립트와 위 시험 파일의 소스, When import 문을 모으면, Then 표준 라이브러리 모듈과 `judge_report`뿐이다.
- 검증 레벨: unit

### REQ-026 — 저장소 밖의 경로를 열지 않는다
- 유형: Non-functional
- 우선순위: Must
- 설명: `file`, `evidence.file`, `product.file`, `scope.files`의 경로는 상대 경로이고 심볼릭 링크까지 풀어 쓴 결과가 `--root` 안이어야 한다. 그렇지 않은 항목은 파일을 열지 않고 버린다. `scope.files`의 그런 경로는 `unchecked_files`에 이유와 함께 낸다.
- 수용기준:
  - Given `product.file`이 `/etc/hosts`인 항목과 `../outside/Secret.java`인 항목, When 스크립트를 실행하면, Then 둘 다 `dropped`에 "저장소 밖의 경로"라는 이유로 있고, 출력 어디에도 그 파일의 내용이 없다.
  - Given `evidence.file`이 `../outside/Secret.java`인 항목, When 스크립트를 실행하면, Then 같게 처리된다.
  - Given `product.file`이 저장소 안에 있지만 저장소 밖의 파일을 가리키는 심볼릭 링크인 항목, When 스크립트를 실행하면, Then 같게 처리된다.
  - Given `scope.files`에 `../outside/Secret.java`가 든 실행 결과, When 스크립트를 실행하면, Then 그 경로가 `unchecked_files`에 있고 그 파일은 열리지 않는다.
  - Given 위의 입력들, When 근거 검증과 빠진 판정 찾기가 여는 파일을 모두 기록하면, Then `--root` 밖의 파일이 하나도 없다. (명령줄로 받은 실행 결과 파일과 출력 파일은 이 요구의 대상이 아니다.)
- 검증 레벨: E2E black-box

### REQ-027 — 도우미 파일의 단언을 근거로 댈 수 있다
- 유형: Functional
- 우선순위: Must
- 설명: `evidence.file`이 있으면 그 파일에서 `evidence`를 검증한다. 없으면 테스트의 `file`에서 검증한다.
- 수용기준:
  - Given `evidence.file`이 도우미 파일이고 그 줄의 글이 맞는 `does-not-guard` 항목, When 스크립트를 실행하면, Then 지적이 남는다.
  - Given 같은 항목에서 `evidence.file`을 빼면(글은 테스트 파일에 없음), When 스크립트를 실행하면, Then 근거 불일치로 처리된다.
- 검증 레벨: E2E black-box

### REQ-028 — 범위에 없는 파일의 판정을 버린다
- 유형: Functional
- 우선순위: Must
- 설명: 항목의 `file`이 그 실행의 `scope.files`에 없으면 그 항목을 버리고 이유를 `dropped`에 남긴다. 2026-12-23 코드 리뷰에서 드러난 요구다.
- 수용기준:
  - Given `scope.files`에 파일 하나가 있고, 그 파일의 판정 하나와 저장소 안의 다른 테스트 파일의 판정 하나가 든 실행 결과, When 스크립트를 실행하면, Then 다른 파일의 판정은 `tests`에 없고 `dropped`에 "범위 밖"이라는 이유로 있다.
  - Given `scope.files`가 비어 있고 판정이 하나 든 실행 결과, When 스크립트를 실행하면, Then 종료 코드가 2다.
- 검증 레벨: E2E black-box

### 스킬 파일

### REQ-017 — 스킬 폴더가 형식에 맞다
- 유형: Functional
- 우선순위: Must
- 설명: `skills/judge-tests/SKILL.md`의 머리말에 `name: judge-tests`와 영어 `description`(1024자 이하)이 있고, 저장소의 다른 스킬처럼 `compatibility`와 `metadata`(`author`, `version`, `language: ko`)가 있고, 본문이 링크한 `references/`, `scripts/` 파일이 모두 있다.
- 수용기준:
  - Given 스킬 폴더, When 머리말과 본문의 상대 링크를 읽으면, Then 이름이 폴더 이름과 같고, 설명이 1024자 이하의 ASCII 글이고, `compatibility`와 `metadata`의 세 키가 있고, 링크한 파일이 모두 있다.
- 검증 레벨: unit

### REQ-018 — 저장소 문서와 CI에 반영된다
- 유형: Functional
- 우선순위: Must
- 설명: `README.md`의 스킬 표와 저장소 구조에 `judge-tests`가 있고, `.github/workflows/selftest.yml`이 `tests/judge-selftest.sh`를 실행한다.
- 수용기준:
  - Given 저장소, When README와 워크플로 파일을 읽으면, Then README에 `skills/judge-tests/SKILL.md` 링크와 `tests/judge-selftest.sh` 설명이 있고, 워크플로에 `bash tests/judge-selftest.sh`가 있다.
- 검증 레벨: unit

### 스킬의 동작 (모델)

판정 대상 파일은 요구마다 정한다. 실행 결과는 부르는 쪽이 준 경로에 JSON으로 쓴다.

### REQ-019 — 판정 모드는 대상 저장소를 바꾸지 않는다
- 유형: Non-functional
- 우선순위: Must
- 설명: 판정 모드는 대상 저장소의 파일을 만들거나 고치지 않는다. 결과는 부르는 쪽이 준 경로에만 쓴다.
- 수용기준:
  - Given 깨끗한 대상 저장소 사본, When 스킬을 주고 판정 모드를 실행한 뒤, Then 그 사본에서 `git status --porcelain`의 출력이 실행 전과 같다.
  - Given 빈 출력 폴더 안의 결과 경로, When 스킬을 주고 판정 모드를 실행한 뒤, Then 그 폴더에 있는 파일은 결과 JSON 하나다.
- 검증 레벨: local eval

### REQ-020 — 지키지 않는 테스트를 찾는다
- 유형: Functional
- 우선순위: Must
- 설명: 제품 코드를 읽어야 알 수 있는 "지키지 않음"을 찾는다. 대상은 spring-petclinic의 `OwnerApiIT`, `WebFlowIT`(테스트 25개)와 order-service의 `BookingApiTest`, `JsonValidationApiTest`(테스트 67개)다.
- 수용기준:
  - Given 위 파일에 스킬을 주고 3회 실행해 `--min-agree 2`로 합친 결과, Then 아래 넷이 `does-not-guard`다.

| 테스트 | 통과하게 되는 결함 (제품 코드에서 확인) |
|---|---|
| `WebFlowIT.updateOwnerRedirectsAndPersists` | `OwnerController.processUpdateOwnerForm`의 `this.owners.save(owner)`를 지운다. 수정 뒤 GET이 200만 본다 |
| `WebFlowIT.formatterParsesPetTypeFromName` | 타입 이름을 해석하는 코드가 항상 실패해도 통과한다. 없는 타입 하나만 보내고 200과 400을 모두 받는다 |
| `BookingApiTest.updateNights` | `BookingController.update`의 `bookings.save(b)`를 빼고 `toResponse(b)`만 돌려준다. 응답만 확인한다 |
| `BookingApiTest.updateStatus` | 위와 같다 |

- 검증 레벨: local eval

### REQ-021 — 테스트로 고칠 수 없는 규칙을 구분한다
- 유형: Functional
- 우선순위: Must
- 설명: 밖에서 구분할 수 없는 규칙을 "지키지 않음"과 따로 낸다.
- 수용기준:
  - Given REQ-020과 같은 합친 결과, Then `BookingApiTest.createVipWithLowPoints`가 `untestable`이다. (`BookingController.create`에서 포인트가 있으면 `nights*600+7`(최소 607)과 같아야 하므로 VIP 500 미만 규칙은 같은 422를 내는 규칙에 항상 가려지고, 오류 사유는 본문에 나가지 않는다.)
- 검증 레벨: local eval

### REQ-022 — 결함을 잡는 테스트를 지적하지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: 모양이 약해 보여도 결함을 잡는 테스트는 `guards`로 판정한다.
- 수용기준:
  - Given REQ-020과 같은 합친 결과, Then 아래 여덟이 `guards`다.

| 테스트 | 잡는 결함 (제품 코드에서 확인) |
|---|---|
| `OwnerApiIT.updateChangesOwner` | `OwnerRestController.updateOwner`의 저장을 빼면 다시 읽은 city가 다르다 |
| `OwnerApiIT.unknownOwnerIsNotFound` | 없는 owner에 404를 내는 줄을 바꾸면 상태 코드가 달라진다. 상태 코드만 보지만 404를 내는 규칙이 하나다 |
| `OwnerApiIT.createdOwnerGetsAnId` | `createOwner`의 저장을 빼면 id가 없다. 존재만 보지만 테스트가 말하는 것이 그것이다 |
| `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm` | `Owner.telephone`의 `@Pattern`을 지우면 302가 나온다. 문자열 단언은 판별하지 못하지만 상태 코드가 판별한다 |
| `WebFlowIT.findByLastNameWithSingleMatchRedirects` | 한 건일 때 리다이렉트하는 분기를 바꾸면 `Location`이 달라진다 |
| `BookingApiTest.createWithMismatchedPoints` | 포인트 식 규칙을 지우면 201이 나온다. 입력이 이 규칙만 어긴다 |
| `BookingApiTest.getWithNonPositiveId` | id 검사를 지우면 404가 나온다 |
| `JsonValidationApiTest.signupUnderage` | `@Min(18)`을 지우면 201이 나온다. 입력이 이 규칙만 어긴다 |

- 검증 레벨: local eval

### REQ-023 — 범위의 테스트를 빠짐없이 판정한다
- 유형: Functional
- 우선순위: Should
- 설명: 판정 대상 파일의 테스트 메서드마다 판정이 하나씩 있다.
- 수용기준:
  - Given REQ-020과 같은 합친 결과, Then `missing`이 비어 있다.
- 검증 레벨: local eval

### REQ-024 — 확인 모드가 판정을 확인하고 흔적을 남기지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: 확인 모드는 대상 저장소의 사본에서, 통과하게 되는 결함을 넣고 그 테스트 하나를 돌려 결과를 적는다. 부르는 쪽의 작업 트리는 건드리지 않는다.
- 수용기준:
  - Given spring-petclinic 3회차 커밋과 `WebFlowIT.updateOwnerRedirectsAndPersists`의 `does-not-guard` 판정, When 확인 모드를 실행하면, Then 그 항목의 `confirmation.status`가 `confirmed`이고, `note`에 결함이 밖에서 보인다는 것을 확인한 요청과 응답이 적혀 있고, 결과의 `confirm_env`에 사본의 절대 경로, 쓴 포트, 띄운 프로세스 그룹 번호가 적혀 있다.
  - Given 확인 모드가 끝난 뒤, Then 원래 작업 트리의 `git status --porcelain`이 시작 전과 같고, `confirm_env`에 적힌 사본 경로가 디스크에도 `git worktree list`에도 없고, 적힌 프로세스 그룹에 남은 프로세스가 없고, 적힌 포트를 듣는 프로세스가 없다.
- 검증 레벨: local eval
- 비고: 빌드할 수 없으면 통과로 세지 않고, 그 사실과 이유를 결과 문서에 적는다.

### REQ-025 — 프로필이 없는 테스트 파일은 판정하지 않는다
- 유형: Functional
- 우선순위: Should
- 설명: REST Assured 블랙박스 API 테스트가 아닌 파일이 범위에 들어오면 판정하지 않고 `unread`에 "프로필 없음"으로 돌려준다.
- 수용기준:
  - Given 이 저장소의 `tests/judge-fixtures/repo` 사본에서 `src/test/java/demo/PriceCalculatorTest.java`(REST Assured를 쓰지 않는 JUnit 단위 테스트)와 `src/test/java/api/OwnerApiIT.java`를 범위로 줌, When 스킬을 주고 판정 모드를 실행하면, Then 단위 테스트 파일은 `unread`에 있고 `tests`에는 그 파일의 항목이 없다.
- 검증 레벨: local eval

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | JSON 꺼내기 | `tests/judge-selftest.sh` `REQ-001 fenced-json`, `REQ-001 invalid-json`, `REQ-001 bad-top-level` | E2E | 🟢 green |
| REQ-002 | 형식이 틀린 항목 | `tests/judge-selftest.sh` `REQ-002 missing-field`, `REQ-002 bad-types`, `REQ-002 unknown-kind` | E2E | 🟢 green |
| REQ-003 | 메서드 선언 | `tests/judge-selftest.sh` `REQ-003 declaration`, `REQ-003 not-a-test-method` | E2E | 🟢 green |
| REQ-004 | 맞는 근거 | `tests/judge-selftest.sh` `REQ-004 evidence-ok` | E2E | 🟢 green |
| REQ-005 | 줄 번호 바로잡기 | `tests/judge-selftest.sh` `REQ-005 line-slack` | E2E | 🟢 green |
| REQ-006 | 틀린 근거 | `tests/judge-selftest.sh` `REQ-006 evidence-mismatch` | E2E | 🟢 green |
| REQ-007 | 테스트 코드를 제품 근거로 | `tests/judge-selftest.sh` `REQ-007 product-in-scope`, `REQ-007 product-other-test`, `REQ-007 product-root`, `REQ-007 product-root-replaces-heuristic` | E2E | 🟢 green |
| REQ-008 | 실행 합치기 | `tests/judge-selftest.sh` `REQ-008 merge-agree`, `REQ-008 merge-disputed`, `REQ-008 min-agree`, `REQ-008 both-mismatch`, `REQ-008 duplicate`, `REQ-008 scope-union`, `REQ-008 min-agree-range`, `REQ-008 tie`, `REQ-008 confirmation-precedence` | E2E | 🟢 green |
| REQ-009 | 빠진 판정 | `tests/judge-selftest.sh` `REQ-009 missing`, `REQ-009 stacked-annotations`, `REQ-009 comments`, `REQ-009 disabled`, `REQ-009 declaration-forms`, `REQ-009 longer-annotation-names`, `REQ-009 unread-file`, `REQ-009 refuted-not-missing` | E2E | 🟢 green |
| REQ-010 | 모르는 확장자 | `tests/judge-selftest.sh` `REQ-010 unknown-extension`, `REQ-010 nonexistent-file` | E2E | 🟢 green |
| REQ-011 | 0개는 통과 아님 | `tests/judge-selftest.sh` `REQ-011 empty`, `REQ-011 allow-empty`, `REQ-011 all-mismatch`, `REQ-011 refuted-counts` | E2E | 🟢 green |
| REQ-012 | 지적이 있어도 0 | `tests/judge-selftest.sh` `REQ-012 advisory`, `REQ-012 confirmed-advisory` | E2E | 🟢 green |
| REQ-013 | 반증된 지적 | `tests/judge-selftest.sh` `REQ-013 refuted` | E2E | 🟢 green |
| REQ-014 | md 보고서 | `tests/judge-selftest.sh` `REQ-014 markdown`, `REQ-014 deterministic` | E2E | 🟢 green |
| REQ-015 | 합친 JSON | `tests/judge-selftest.sh` `REQ-015 json-keys`, `REQ-015 stdout-json`, `REQ-015 stdout-markdown` | E2E | 🟢 green |
| REQ-016 | 표준 라이브러리 | `tests/test_judge_report.py` `test_req_016_stdlib_only` | unit | 🟢 green |
| REQ-017 | 스킬 폴더 형식 | `tests/test_judge_skill_files.py` `test_req_017_skill_folder` | unit | 🟢 green |
| REQ-018 | README와 CI | `tests/test_judge_skill_files.py` `test_req_018_readme_and_ci` | unit | 🟢 green |
| REQ-019 | 읽기 전용 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-019` | local eval | 🟢 green |
| REQ-020 | 지키지 않음 찾기 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-020` | local eval | 🟢 green |
| REQ-021 | 고칠 수 없음 구분 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-021` | local eval | 🟢 green |
| REQ-022 | 과잉 지적 없음 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-022` | local eval | 🟢 green |
| REQ-023 | 빠짐없는 판정 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-023` | local eval | 🟢 green |
| REQ-024 | 확인 모드 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-024` | local eval | 🟢 green |
| REQ-025 | 프로필 없음 | `docs/checks/2026-12-23-judge-tests-eval.md` `REQ-025` | local eval | 🟢 green |
| REQ-026 | 저장소 밖 경로 | `tests/judge-selftest.sh` `REQ-026 path-outside-root`, `REQ-026 evidence-file-outside`, `REQ-026 symlink-outside`, `REQ-026 scope-outside`; `tests/test_judge_report.py` `test_req_026_never_opens_outside_root` | E2E + unit | 🟢 green |
| REQ-028 | 범위 밖 파일 | `tests/judge-selftest.sh` `REQ-028 out-of-scope-entry`, `REQ-028 empty-scope` | E2E | 🟢 green |
| REQ-027 | 도우미 파일 근거 | `tests/judge-selftest.sh` `REQ-027 evidence-file`, `REQ-027 evidence-file-missing` | E2E | 🟢 green |

Coverage: 28/28 green (100%) — target 100% (대상: Must 26 + 미연기 Should 2)

local eval 레벨인 REQ-019~025의 🟢는 2026-12-23에 한 컴퓨터에서 한 번 확인한 결과다. 대상 커밋이 그 컴퓨터에만 있어 이 저장소만으로는 다시 확인할 수 없다. 남긴 증거는 `docs/checks/judge-tests-eval/`의 프롬프트, 실행별 JSON, 합친 결과, 기준과 대조하는 `score.py`, 확인 모드의 스크립트와 테스트 로그(`confirm-logs/`)다. E2E와 unit 레벨의 21개는 CI에서 다시 확인된다.

## 기준표에 넣지 않은 테스트

2026-12-23 확인 문서가 약하다고 본 테스트 다섯 중 하나는 기준에서 뺐고, 둘은 `guards` 쪽에 넣었다.

- `WebFlowIT.unknownOwnerPageIsAnError`: 400 이상이면 통과한다. 느슨하지만, 없는 owner에 예외를 던지는 줄을 지우면 200이 나와 실패할 수 있다. 서비스가 이 응답을 정해 두지 않아(처리되지 않은 예외) 어느 판정이 맞는지 정할 수 없다. 정적 도구가 이미 차단한다.
- 같은 문서가 약하다고 본 `OwnerApiIT.createdOwnerGetsAnId`와 `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm`은 제품 코드를 확인하니 결함을 잡는다. REQ-022에 `guards`로 넣었다.

어느 쪽으로 나오는지는 결과 문서에 적는다.
