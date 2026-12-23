---
name: business-rule-coverage
description: Measures business-rule coverage of a Java/Spring service's tests instead of branch coverage. Extracts the rules from main sources (guarded throws, ResponseStatusException, orElseThrow lambdas, error ResponseEntity returns, Bean Validation constraints on @Valid request types), maps each to the error response the client sees (@ExceptionHandler / @ControllerAdvice, @ResponseStatus, Spring Boot defaults and server.error.* / problem-details settings), and flags rules that no response can tell apart. Then checks, per rule, whether a test made it fire (pjacoco per-test .exec, per-test JaCoCo XML or a JSON line map) and asserted what distinguishes it (the status when unique on the endpoint, otherwise the message or error code). Static mode without coverage. Use when a coverage target produced tests that pass through branches with loose or status-only assertions, to find which rules the tests really pin down, or to gate a PR on "satisfied rules / extracted rules".
compatibility: Java 17+ to run. Maven and Maven Central once, to build the tool jar (or set RULE_COVERAGE_JAR). Parses Java up to 21 syntax. Reads JaCoCo .exec files written by JaCoCo 0.8.11-0.8.13 (pjacoco 3.x). No build of the target project; compiled main classes are needed only for --exec-dir.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# 업무 규칙 커버리지 (business-rule-coverage)

브랜치 커버리지는 "분기를 지나갔는가"만 센다. 이 스킬은 **업무 규칙마다** "그 규칙을 발동시킨 테스트가 있고, 그 테스트가 다른 거절과 이 규칙을 구분하는 것을 단언했는가"를 센다. 지표는 **충족 규칙 / 범위 안 규칙**이다.

같은 엔드포인트에서 422를 내는 규칙이 여럿이면, 상태 코드 422만 확인하는 테스트는 어느 규칙이 거절했는지 모른다. VIP 하한 규칙이 사라져도 다른 규칙이 같은 422를 내면 테스트는 통과한다. 이 도구는 그런 테스트를 `status-only` 로, 응답에 규칙을 구분할 내용이 아예 없는 규칙을 `indistinguishable` 로 표시한다.

## 1. 돌리기

대상 저장소 루트에서, 스킬 폴더 기준 경로로:

```bash
# 정적 모드: 테스트별 커버리지 없이
bash scripts/rule-coverage.sh --root . --out rule-coverage

# 커버리지 모드: pjacoco가 테스트마다 남긴 .exec 와 컴파일된 main 클래스
bash scripts/rule-coverage.sh --root . --exec-dir /tmp/pjacoco-out --classes build/classes/java/main --out rule-coverage
```

- 출력 (`--out`): `report.md` (요약, 규칙 표, 못 맞춘 호출), `rules.json` (규칙마다 위치, 조건, 상태 코드, 응답에 보이는 토큰, 엔드포인트, 판정, 근거 테스트).
- 다른 커버리지 입력: `--xml-dir` (테스트마다 `<testId>.xml` JaCoCo XML), `--lines-json` (`{"Class#method": {"pkg/File.java": [줄...]}}`).
- 테스트가 다른 저장소에 있으면 `--tests ../api-tests` (블랙박스 테스트 저장소), 게이트웨이 경로가 다르면 `--prefix-map /api/diary=/diaries`.
- 종료 코드: 0 정상, 1 `--min-ratio` 미달, 2 사용법 오류.
- 저장소당 수 초 (main 60파일, 테스트 30파일 기준 1~3초, `.exec` 50개 분석에 수 초 더).

pjacoco로 테스트별 `.exec` 를 만드는 법은 [testseam/pjacoco](https://github.com/testseam/pjacoco) README의 "Quick start" 와 spring-petclinic 예제를 따른다. 블랙박스 테스트면 서버를 `-javaagent:pjacoco-agent.jar=destfile=DIR,port=6310,includes=com.example.*` 로 띄우고 테스트에 `PjacocoExtension` 과 `PjacocoRestAssured.enable()` 을 붙인다.

## 2. 규칙으로 세는 것

| kind | 무엇 | 위치(줄) |
|---|---|---|
| `throw` | `throw new X(...)`, `throw factory(...)` | `throw` 줄 |
| `lazy-throw` | `orElseThrow(() -> new X(..))`, `orElseThrow(X::new)` 등 람다·메서드 참조 안의 예외 | `new` 줄 |
| `eager-error` | `Mono.error(new X())` 처럼 람다 밖에서 미리 만드는 예외 | `new` 줄 |
| `error-response` | 4xx/5xx `ResponseEntity`·`ServerResponse` 반환, `sendError`, `setStatusCode(4xx)`. private 도우미 안이면 도우미를 부르는 곳마다 하나 | `return` 줄 또는 호출 줄 |
| `validation` | `@Valid`/`@Validated` 로 받는 요청 타입(상위 클래스, `@Valid` 중첩 포함)의 제약 어노테이션, `@Validated` 컨트롤러의 파라미터 제약 | 어노테이션 줄 |

범위 밖(지표에서 뺌, `--include-out-of-scope` 로 포함): catch 안의 변환(`translation`), 메서드 전체가 throw 하나인 것과 조건 없는 switch default(`default`), `@Configuration`·`@Bean`·빈 생성자(`startup`), Kafka·스케줄러에서만 닿는 것.

## 3. 응답 매핑과 구분 가능성

- 상태 코드: 컨트롤러 안 `@ExceptionHandler` → `@ControllerAdvice` (assignableTypes·basePackages 반영, 가장 가까운 예외 타입) → 예외 클래스의 `@ResponseStatus` → `ResponseStatusException` 인자 → Spring Security(401/403) → 바인딩 변환기(400) → 기본 500.
- 응답에 보이는 것: 핸들러가 `ex.getMessage()` 를 본문에 넣으면 메시지, 다른 getter를 넣으면 오류 코드(생성자 인자를 필드로 따라가 값을 찾음). 핸들러가 없으면 Spring Boot 기본 규칙: `server.error.include-message=always` 일 때만 메시지, `include-binding-errors=always` 일 때만 필드 오류, problem details가 켜져 있으면 `ResponseStatusException` 의 reason.
- `spring.mvc.problemdetails.enabled=true` 이면 Boot의 `@Order(0)` 핸들러가 순서 없는 앱 `@ControllerAdvice` 보다 먼저 검증 오류를 처리해 본문이 "Invalid request content." 뿐이다. 도구는 이것을 반영한다.
- 구분 가능성(`distinguishable`): 같은 엔드포인트에 닿는 다른 규칙과 상태 코드가 다르면 `status`, 같지만 보이는 토큰이 다르면 `token`, 둘 다 같으면 `no`.

## 4. 판정

| 판정 | 뜻 |
|---|---|
| `satisfied` | 발동한 테스트가 구분에 필요한 것(유일한 상태 코드, 또는 메시지·오류 코드)을 단언함 |
| `status-only` | 발동했지만 상태 코드만 단언함 (상태 코드로는 구분이 안 되는 규칙) |
| `fired-unasserted` | 발동했지만 단언이 없음 (예: `@AfterEach` 정리 호출) |
| `indistinguishable` | 응답만으로는 다른 규칙과 구분할 수 없음. 테스트를 고치기 전에 응답(오류 코드)을 고쳐야 함 |
| `not-fired` / `no-test` | 발동한 테스트 없음 (커버리지 모드) / 엔드포인트를 부르는 테스트 없음 (정적 모드) |
| `(static)` 접미사 | 커버리지 모드에서도 줄 커버리지로 판단할 수 없어 정적으로 본 규칙 (검증 어노테이션, 미리 만드는 예외, `orElse(ResponseEntity.notFound()...)`) |

정적 모드는 "엔드포인트를 부른 테스트"를 발동 후보로 본다. 같은 엔드포인트의 다른 규칙을 발동시킨 테스트도 후보가 되므로 `status-only` 와 `unasserted` 를 실제보다 많이 낸다. 수치를 게이트로 쓰려면 커버리지 모드를 쓴다.

## 5. 못 잡는 것

[한계](references/limits.md)를 먼저 읽는다. 요약: 규칙 엔진·설정·DB에 있는 규칙, 예외 없이 조용히 거르는 규칙, 같은 줄의 `if (...) throw` 는 줄 커버리지로 발동을 확정 못 함, 리플렉션·동적 호출, 테스트의 어느 호출이 규칙을 발동시켰는지는 테스트 메서드 단위로만 봄.

## 6. CI에 넣기

1. 이 스킬 폴더를 대상 저장소 `.claude/skills/` 아래에 넣는다.
2. `assets/business-rule-coverage.yml` 을 `.github/workflows/` 에 복사한다. 기본은 정적 모드로 보고서만 남긴다.
3. 커버리지 모드로 게이트를 걸려면 워크플로의 주석대로 pjacoco를 붙여 테스트를 돌리는 단계를 채우고 `EXEC_DIR`, `MIN_RATIO` 를 정한다.

검증 결과(대상 13개, 사람이 만든 정답 목록과 비교): 저장소 README의 "Rule and assertion coverage" 절.
