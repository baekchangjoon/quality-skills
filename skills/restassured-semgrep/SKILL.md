---
name: restassured-semgrep
description: Runs a Semgrep rule set for REST Assured API tests in Java and fixes what it finds. Static only (reads code, never calls the server), so it works on out-of-process black-box API test repositories. Catches loose or status-only checks, then() with no assertion, swallowed AssertionError, token literals, existence-only body checks, writes with no follow-up read, sleeps, hard-coded hosts and credentials, log().all(), relaxed HTTPS, and classes with no 4xx case. Includes a PR workflow that checks only changed test files, blocks on high-precision rules and reports the rest as annotations and SARIF. Accepts a target list and assertion helper list from restassured-index-source or restassured-index-jdeps, so tests without an io.restassured import are checked and helper-checked tests stop raising status-only warnings. Use when asked to run Semgrep on REST Assured tests, add a Semgrep check for API tests to CI, or fix Semgrep findings in API tests.
compatibility: Semgrep (OSS, tested with 1.189.0) and Python 3. Git for diff scope. Java tests using io.restassured. No network needed with --metrics=off.
metadata:
  author: baekchangjoon
  version: "1.1.0"
  language: ko
---

# REST Assured Semgrep

REST Assured 테스트 코드를 Semgrep 규칙으로 정적 검사하고, 찾은 것을 고친다. 서버를 띄우거나 API를 호출하지 않으므로 별도로 떠 있는 서버를 치는 블랙박스 API 테스트 저장소에서도 그대로 돈다. 판단 기준(각 냄새가 왜 문제이고 어떻게 고치는지)은 restassured-unslop 스킬의 탐지 목록(E1~S22)과 같은 번호를 쓴다.

## 무엇을 잡고 무엇을 못 잡나 (먼저 읽기)

- **모양만 본다.** `statusCode(200)` 뒤에 본문 단언이 있는지는 알지만, 그 단언 값이 명세와 맞는지는 모른다. 응답 계약 검증은 openapi-contract-filter 스킬(실행 시점 검사)이 맡는다.
- **파일 하나만 본다.** Semgrep OSS(무료판)는 파일 사이 분석을 하지 않는다. 단언을 헬퍼 메서드(`assertUser(response)`)나 공통 `ResponseSpecification` 으로 옮긴 테스트는 그 안을 따라가지 못해 `ra-status-only` 같은 경고가 오탐이 될 수 있다. 같은 파일 안 상수는 따라간다 (상수 전파). 헬퍼 목록을 `--assert-helpers` 로 주면 그 헬퍼를 부르는 메서드에서는 `ra-status-only` 를 내지 않는다 (아래 1절).
- **import한 파일만 본다.** 기본 대상은 `io.restassured` 를 import하는 파일이다. 부모 클래스나 헬퍼 덕에 import 없이 REST Assured를 쓰는 테스트는 빠진다. restassured-index-source(소스 파싱, 빌드 불필요) 또는 restassured-index-jdeps(컴파일된 클래스)로 만든 목록을 `--targets` 로 주면 함께 검사한다.
- `ra-no-error-case-in-class` 는 그 클래스 안만 본다. 오류 테스트를 다른 클래스에 모아 두는 팀이면 무시하거나 규칙을 끈다.
- **폴더로 돌리면 테스트가 빠진다.** Semgrep 기본 무시 목록이 `test/`, `tests/` 폴더를 건너뛰어 `semgrep scan src/test/java` 는 0건이 나온다. 이 스킬의 스크립트는 파일을 하나씩 넘겨서 이 문제가 없다. 직접 돌릴 때도 파일 경로를 넘긴다.

규칙 전체와 고치는 방법은 [규칙 목록](references/rules.md)에 있다.

## 1. 돌리기

스킬 폴더 기준 경로다. 대상 Java 저장소 루트에서 실행한다.

```bash
pip install semgrep==1.189.0                     # 없으면
python3 scripts/semgrep_gate.py --base origin/main         # PR이 바꾼 줄만
python3 scripts/semgrep_gate.py --scope files --base origin/main   # 바뀐 파일 전체
python3 scripts/semgrep_gate.py --all                      # 저장소의 REST Assured 테스트 전부
python3 scripts/semgrep_gate.py --error-level error --all  # 차단(error/block) 규칙만 보기
python3 scripts/semgrep_gate.py --exclude-rule ra-no-error-case-in-class --all  # 특정 규칙 제외
python3 scripts/semgrep_gate.py --format json --all > semgrep-findings.json
```

- 대상: `io.restassured` 를 import하는 `.java` 파일, 그리고 `--targets FILE` 에 적힌 파일 (한 줄에 하나, 저장소 루트 기준 경로). PR 모드에서는 이 중 바뀐 파일만 본다.
- `--assert-helpers FILE`: 단언 헬퍼 이름 목록 (한 줄에 하나). 규칙 파일의 `ra-status-only` 안 `# assert-helpers:` 표시 자리에 이름마다 `pattern-not-inside` 를 넣은 임시 규칙으로 돈다. 다른 규칙, 차단 규칙, 줄 범위는 그대로다.

  ```bash
  bash ../restassured-index-source/scripts/ra-source-index.sh --root . --out ra-index
  python3 scripts/semgrep_gate.py --base origin/main \
    --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
  ```
- `--exclude-rule ID`: 제외할 규칙 이름(반복 지정하거나 쉼표로 구분, 예: `--exclude-rule ra-no-error-case-in-class,ra-status-only`). 점으로 구분된 전체 Semgrep `check_id` 를 넘겨도 마지막 토큰(짧은 규칙 이름)만 비교한다. 원본 `rules/restassured.yml` 을 수정하지 않고 결과·종료 코드·SARIF에서 모두 제외한다. 로컬 `--config` 규칙 파일에 없는 이름(오타 포함)을 넘기면 종료 코드 2로 실패하며, 레지스트리 설정(`p/...`)처럼 로컬 경로가 아닌 `--config` 에서는 미검증 경고를 stderr에 남기고 넘어간다. `ra-status-only` 를 `--assert-helpers` 와 함께 제외하거나 `ra-nosemgrep-without-reason` 을 제외할 때도 그대로 동작한다.
- `--error-level LEVEL`: 표시 수준 필터다. `warn`(기본값)은 차단(`block`/error)과 경고를 모두 보여 주고, `error` 는 차단 규칙만 보여 준다(종료 코드는 항상 차단 규칙 발견 여부로 결정되며 바뀌지 않는다). SARIF에도 `--scope`, `--exclude-rule`, `--error-level`(모두 `metadata.gate` 기준)과 `ra-nosemgrep-without-reason` 이 반영되어 작업 요약과 일치한다.
- `--on-parse-error MODE`: Semgrep이 파싱 실패·타임아웃 등 비-error 경고를 내거나 파일을 건너뛴 경우 동작을 고른다. `warn`(기본값)은 stderr·GitHub 경고와 작업 요약의 `검사 못한 파일 N개`로 알리고 계속 진행하며, `fail` 은 동일하게 알린 뒤 종료 코드 2로 실패한다.
- `--on-conditional-rethrow MODE`: `AssertionError` catch 안에 조건부 `throw` 나 조기 `return`/`break`/`continue` 가 있는 경우(`ra-conditional-assertion-rethrow`) 동작을 고른다. `warn`(기본값, 기존 `block`에서 완화)은 경고로만 보고하고, `fail` 은 `--error-level error`에서도 `error` 수준으로 표시(SARIF 포함)하고 종료 코드 2로 실패한다.
- 종료 코드: 0 통과, 1 차단(block) 규칙 발견, 2 도구 오류 또는 정책 실패(Semgrep 없음·규칙 오류·알 수 없는 `--exclude-rule`·SARIF 처리 실패·`--on-parse-error fail`·`--on-conditional-rethrow fail`). 차단 발견(1)과 `fail` 정책(2)이 겹치면 2가 우선한다. 2는 "문제 없음"이 아니다.
- 출력 한 줄 = `수준 규칙 파일:줄 메시지`. 줄 번호는 Semgrep 관례대로 **식이 시작하는 줄**이다. 여러 줄 체인이면 `given()` 줄을 가리킨다.

## 2. 결과 읽고 고치기

1. 차단(block)부터, 파일 하나씩 고친다. 차단 규칙은 정확도가 높은 것만 골랐다: `ra-loose-status-code`, `ra-then-without-assertion`, `ra-swallowed-assertion-error`, `ra-hardcoded-bearer-token`, `ra-nosemgrep-without-reason`.
2. 기대값은 API 명세(OpenAPI, 컨트롤러, DTO, 오류 형식)에서 가져온다. 명세 없이 현재 응답을 보고 기대값을 만들지 않는다.
3. 토큰 리터럴(`ra-hardcoded-bearer-token`)은 고치기 전에 사용자에게 먼저 알린다. 값은 보고서에 옮기지 않고, 이미 커밋됐으니 폐기가 필요하다고 적는다.
4. 경고(warn)는 코드를 읽고 판단한다. 헬퍼나 공통 스펙에서 이미 확인하면 고치지 않고, 그 자리에 이유를 남겨 숨긴다:
   ```java
   .then().spec(userResponse).statusCode(200); // nosemgrep: ra-status-only -- userResponse 스펙이 본문을 검증
   ```
   이유(`-- ...`) 없는 `nosemgrep` 은 게이트가 차단한다.
5. 단언을 약하게 만들어 경고를 없애지 않는다 (`statusCode(200)` → `statusCode(lessThan(500))` 금지, 단언 삭제 금지).
6. 고친 뒤 다시 돌려 0건(또는 이유 있는 숨김만) 남았는지 확인한다. 서버를 띄울 수 있으면 restassured-unslop 4절처럼 결함 주입으로 새 단언이 실제로 실패하는지도 본다. 운영·공유 환경에 쓰기 요청을 보내지 않는다.

## 3. 보고 형식

```
## REST Assured Semgrep 결과
- 범위: <파일 수> 파일 (--base <ref> / --all), Semgrep <버전>
- 차단 <n>건 → <m>건, 경고 <a>건 → <b>건

### 먼저 볼 것 (토큰·운영 주소)
### 고친 것
| 파일:줄 | 규칙 | 무엇을 바꿨나 |
### 고치지 않고 숨긴 것 (nosemgrep 이유)
| 파일:줄 | 규칙 | 이유 |
### 도구가 못 보는 것
- 단언 값이 명세와 맞는지 (openapi-contract-filter로 확인)
- 헬퍼·공통 스펙 안의 단언 (파일 밖)
```

## 4. CI에 넣기

1. 이 스킬 폴더를 대상 저장소 `.claude/skills/restassured-semgrep/` 에 넣고 커밋한다.
2. `assets/restassured-semgrep.yml` 을 `.github/workflows/` 에 복사한다.
3. PR을 열면 바뀐 테스트 파일만 검사해, 추가된 줄의 차단 규칙은 체크를 실패시키고 나머지는 주석(annotation)과 작업 요약에 남긴다. SARIF는 빌드 산출물로 남는다.

조정:

- `SCOPE: files` 로 바꾸면 바뀐 파일 전체를 본다. 클래스 단위 규칙(`ra-no-error-case-in-class`)은 클래스 선언 줄이 추가됐을 때만 줄 범위에 걸린다.
- `ERROR_LEVEL: error` 로 바꾸면 경고 주석을 숨기고 차단(error) 규칙만 남긴다. 기본값은 `warn`(차단 + 경고)이다.
- `EXCLUDE_RULES: 'ra-no-error-case-in-class,ra-status-only'` 처럼 쉼표로 규칙 이름을 적으면 규칙 파일을 고치지 않고 해당 규칙을 끌 수 있다.
- `ON_PARSE_ERROR: fail` 로 바꾸면 파싱 실패·타임아웃으로 검사하지 못한 파일이 있을 때 경고에 그치지 않고 종료 코드 2로 체크를 실패시킨다(기본값 `warn`).
- `ON_CONDITIONAL_RETHROW: fail` 로 바꾸면 `AssertionError` catch 안의 조건부 `throw`(`ra-conditional-assertion-rethrow`)를 종료 코드 2로 실패시킨다(기본값 `warn`).
- 규칙의 수준은 `rules/restassured.yml` 의 `metadata.gate`(block/warn)로 정한다. 오탐이 잦은 규칙은 block에서 warn으로 내린다. 팀 헬퍼 이름은 `--assert-helpers` 파일로 넘긴다 (규칙 파일을 고치지 않아도 된다). 대상 목록과 헬퍼 목록까지 자동으로 만들려면 restassured-index-source 나 restassured-index-jdeps 의 워크플로 템플릿을 이 템플릿 대신 쓴다.
- 규칙을 바꾸면 `rules/restassured.java` 에 `// ruleid:` / `// ok:` 사례를 더하고 `semgrep --test --metrics=off rules/` 로 확인한다.
- `UPLOAD_SARIF: 'true'` 는 GitHub code scanning이 켜진 저장소에서만 쓴다 (비공개 저장소는 GitHub Code Security 필요).
