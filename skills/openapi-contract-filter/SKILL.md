---
name: openapi-contract-filter
description: Wires the Atlassian OpenAPI validator (OpenApiValidationFilter) into a REST Assured black-box API test suite as one global filter, so every request and response the tests send is checked against an OpenAPI spec and a response that breaks the spec fails the test even when the test's own assertions pass. Runtime check, so it needs the spec and a running server. Covers Maven and Gradle wiring, level and ignore settings, negative tests, a PR or manual workflow that runs the tests against a server with spec and base URL inputs, and a report that fails on contract violations or on zero validated calls. Use when asked to add OpenAPI or contract validation to REST Assured tests, check API responses against the spec, or add a contract check to CI.
compatibility: Java 21+ for com.atlassian.oai openapi-request-validator-restassured 3.x (2.46.1 of the old artifactId for Java 8 to 17). REST Assured 5.x (built against 5.5.7) or 7.x (add json-path-gpath). JUnit 5 or 6 (Jupiter). Python 3 for the report. A reachable server under test.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# OpenAPI 계약 검증 필터

REST Assured 테스트가 보내는 모든 요청과 받는 모든 응답을 OpenAPI 명세와 대조한다. 테스트 코드는 고치지 않는다. JUnit 확장 하나가 전역 필터(`RestAssured.filters(...)`)를 걸고, 명세를 어긴 응답이 오면 테스트의 단언이 통과해도 그 테스트를 실패시킨다. `statusCode(200)` 만 보는 얕은 테스트도 응답 본문의 타입, 필수 필드, 정의되지 않은 상태 코드를 검사받게 된다.

## 무엇을 하고 무엇을 못 하나 (먼저 읽기)

- **실행 시점 검사다.** 코드를 읽지 않고, 테스트가 실제로 서버를 호출할 때 오가는 메시지를 본다. 그래서 **명세 파일(또는 URL)과 떠 있는 서버(SUT)가 둘 다 있어야** 한다. 서버 없이 돌리면 아무것도 검사되지 않는다.
- **명세가 느슨하면 검사도 느슨하다.** `required` 가 없거나, 타입이 `object` 뿐이거나, 오류 응답(4xx)이 명세에 없으면 잘못된 응답도 통과한다. 검사의 강도는 명세의 강도를 넘지 못한다.
- **비즈니스 값은 보지 않는다.** `status` 가 문자열이고 허용된 enum 값인지는 보지만, 그 주문이 정말 `PAID` 여야 하는지는 모른다. 값 단언은 테스트가 계속 맡는다. 테스트 모양 문제는 restassured-semgrep, restassured-unslop 스킬이 맡는다.
- **테스트가 부른 API만 본다.** 테스트가 한 번도 부르지 않은 엔드포인트나 상태 코드는 검사되지 않는다. 리포트의 호출 목록으로 무엇이 검사됐는지 확인한다.
- **운영이나 공용 환경에 쓰기 테스트를 보내지 않는다.** 이 필터는 테스트를 그대로 돌리므로 POST, PUT, DELETE 도 실제로 나간다. 전용 테스트 환경의 base URL 만 쓴다.

## 1. 붙이기

자세한 빌드 설정은 [연결 방법](references/wiring.md)에 있다. 순서만 적는다.

1. **의존성을 테스트 범위로 추가한다.** `com.atlassian.oai:openapi-request-validator-restassured:3.0.0`. 옛 이름 `swagger-request-validator-restassured:3.0.0` 은 새 이름으로 넘기는 빈 POM이다. 3.x는 **Java 21 이상**이 필요하다. 테스트를 Java 8~17로 돌려야 하면 `com.atlassian.oai:swagger-request-validator-restassured:2.46.1` 을 쓴다 (패키지와 API는 같다). REST Assured 7.x면 `io.rest-assured:json-path-gpath` 도 추가한다 (7에서 경로 엔진이 분리됨).
2. **확장을 복사한다.** 스킬의 `assets/java/contract/ContractValidationExtension.java` 를 테스트 소스(`src/test/java/contract/`)에, `assets/resources/` 아래 두 파일을 `src/test/resources/` 에 둔다. 이미 `junit-platform.properties` 가 있으면 `junit.jupiter.extensions.autodetection.enabled=true` 한 줄만 합친다. JUnit 자동 감지로 모든 테스트에 걸리므로 테스트 클래스에 `@ExtendWith` 를 달 필요가 없다.
3. **명세 위치를 넘긴다.** `-Dcontract.spec=src/test/resources/openapi.yaml` 또는 환경 변수 `CONTRACT_SPEC`. URL도 된다. Gradle은 시스템 속성을 테스트 JVM으로 넘기는 설정이 필요하다 (wiring.md).
4. **한 번 돌려 본다.** `mvn verify -Dcontract.spec=... -Dapi.baseUrl=...` (base URL 을 읽는 방식은 팀 테스트를 따른다). 그다음 `python3 <스킬>/scripts/contract_report.py` 로 검증된 호출 수와 위반을 본다. **검증된 호출이 0건이면 연결이 안 된 것이다** (명세 미지정, 자동 감지 꺼짐, 다른 HTTP 클라이언트 사용).

## 2. 설정

시스템 속성이 먼저, 없으면 환경 변수를 본다.

| 속성 / 환경 변수 | 기본값 | 뜻 |
|---|---|---|
| `contract.spec` / `CONTRACT_SPEC` | 없음 | 명세 경로나 URL. 없으면 검증을 끄고 경고만 낸다 |
| `contract.required` / `CONTRACT_REQUIRED` | false | true면 명세가 없을 때 테스트를 실패시킨다. CI에서는 true |
| `contract.requestLevel` / `CONTRACT_REQUEST_LEVEL` | WARN | 요청 쪽 검사 수준 (ERROR, WARN, IGNORE) |
| `contract.levels` / `CONTRACT_LEVELS` | 없음 | `키=수준` 을 쉼표로. 마지막에 적용 |
| `contract.basePath` / `CONTRACT_BASE_PATH` | 없음 | 서버가 명세에 없는 접두 경로 아래에 있을 때 |
| `contract.log` / `CONTRACT_LOG` | target/(또는 build/)contract-validation/interactions.tsv | 호출 기록. 이어 쓰므로 실행 전에 지운다 |

- **요청 검사가 기본 WARN인 이유.** 400을 확인하는 부정 테스트는 일부러 잘못된 요청을 보낸다. 요청까지 ERROR로 두면 그런 테스트가 전부 실패한다. 다만 **명세에 없는 경로와 메서드**(`validation.request.path.missing`, `validation.request.operation.notAllowed`)는 항상 ERROR다. 테스트가 명세에 없는 API를 부른다는 뜻이기 때문이다.
- **응답의 추가 필드는 기본으로 실패다.** 명세에 없는 필드가 응답에 있으면 `validation.response.body.schema.additionalProperties` 로 걸린다 (명세에 `additionalProperties: false` 가 없어도). 서버가 필드를 먼저 내보내는 팀이면 `contract.levels=validation.response.body.schema.additionalProperties=IGNORE` 로 낮춘다. 낮추면 오타 난 필드 이름도 같이 놓친다는 점을 알고 정한다.
- **키는 계층이다.** `validation.response.body=WARN` 은 그 아래 키 전부에 적용된다. 자주 쓰는 키는 wiring.md에 있다.
- **특정 테스트 빼기.** 명세 밖 API(헬스 체크, 디버그용)를 일부러 부르는 테스트에 `@Tag("no-contract")` 를 단다. 기록에는 SKIPPED로 남는다. 클래스 전체를 빼기보다 테스트 단위로 뺀다.
- **`RestAssured.reset()`** 을 불러도 다음 테스트 전에 필터를 다시 건다. 테스트가 자기 `RequestSpecification` 을 써도 전역 필터는 적용된다 (확인함).

## 3. 결과 읽고 고치기

`contract_report.py` 는 JUnit XML 결과와 호출 기록을 합쳐 한 화면으로 보여 준다. 위반 한 줄은 `VIOLATION GET /users/1 테스트이름 키: 메시지` 모양이다.

1. **위반마다 누가 틀렸는지 먼저 정한다.** 명세가 맞고 서버가 틀렸으면 서버 버그다. 테스트를 고치거나 규칙을 끄지 말고 버그로 보고한다. 서버가 맞고 명세가 낡았으면 명세를 고친다. 어느 쪽인지 모르면 사람에게 묻는다.
2. **수준을 낮추는 건 마지막 수단이다.** 낮출 때는 키를 가장 좁게 잡고 (`validation.response.body.schema.additionalProperties`, `validation.response.body` 아님) 이유를 남긴다.
3. **검증된 호출 0건, 또는 기대보다 적은 호출**은 연결 문제다. 명세 경로, 자동 감지 설정, 테스트가 REST Assured 가 아닌 클라이언트를 쓰는지 확인한다.
4. 위반 메시지의 키 앞부분으로 위치를 안다. `validation.response.status.unknown` 은 명세에 없는 상태 코드, `validation.response.body.schema.required` 는 필수 필드 누락, `validation.response.body.schema.type` 은 타입 불일치다.

## 4. 보고 형식

```
## OpenAPI 계약 검증
- 명세: <경로나 URL>, 서버: <base URL>
- 테스트 N개, 검증된 호출 M건 (건너뜀 K건)
- 계약 위반 X건
  - GET /users/1 (UserApiTest.getUser): 응답 본문에 명세에 없는 필드 nickname → 서버 버그 / 명세 갱신 필요
- 낮춘 수준: <키=수준과 이유, 없으면 없음>
- 검사 못 한 것: 테스트가 부르지 않은 엔드포인트, 명세가 느슨한 부분
```

## 5. CI에 넣기

`assets/openapi-contract.yml` 을 대상 저장소의 `.github/workflows/` 로 복사하고, 스킬 폴더를 `.claude/skills/openapi-contract-filter/` 에 둔다 (워크플로가 스크립트를 그 경로에서 부른다).

- PR마다, 그리고 Actions 화면에서 손으로(`workflow_dispatch`) 돌릴 수 있다. 손으로 돌릴 때 명세 경로나 URL, base URL 을 입력받는다. 평소 값은 저장소 변수 `CONTRACT_SPEC`, `API_BASE_URL` 로 둔다.
- 서버가 이미 떠 있는 환경이 아니면 `SUT_START`(예: docker compose 명령)와 `SUT_HEALTH_URL` 을 채운다. 워크플로가 헬스 체크가 응답할 때까지 기다린다.
- `CONTRACT_REQUIRED=true` 라 명세가 없으면 실패한다. 리포트는 계약 위반, 검증된 호출 0건, 그리고 `FAIL_ON: any` (기본)이면 다른 테스트 실패에도 실패한다. 계약만 보고 싶으면 `FAIL_ON: contract`.
- GitHub 호스팅 러너에서 사내망 서버에 닿지 않으면 사내 러너(self-hosted)를 쓴다.
- 결과 XML과 호출 기록은 `openapi-contract-reports` 아티팩트로 남는다.
