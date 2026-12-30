---
name: business-rule-coverage
description: Measures business-rule coverage of a Java/Spring service's tests, grouped by domain area. Extracts the rules from main sources (guarded throws, ResponseStatusException, orElseThrow lambdas, error ResponseEntity returns, Bean Validation constraints), maps each to the error response the client sees, and checks per rule whether a test made it fire (pjacoco per-test .exec, JaCoCo XML or a line map) and asserted what tells it apart from other rejections (status if unique on the endpoint, else message or code). Then lays rules, tests and assertions over a jQAssistant bytecode graph to show, per entity (e.g. Reservation), which rules are pinned down and which are empty. Works from source alone without the graph. Can also list success rules (conditions that change what an accepted request returns or stores) as a separate, non-gating number. Use when a coverage target produced tests with loose or status-only assertions, to see which rules of a domain have no real test, or to gate a PR on satisfied rules.
compatibility: Java 17+. Maven and Maven Central once, to build the tool jar (or set RULE_COVERAGE_JAR). Parses Java up to 21 syntax. Reads JaCoCo .exec files written by JaCoCo 0.8.11-0.8.13 (pjacoco 3.x). The domain graph (scripts/rule-graph.sh) also needs the target's compiled main classes, curl, and Maven Central once for jQAssistant 2.9.1 (140 MB, or set JQASSISTANT_HOME). scripts/rule-coverage.sh needs no build of the target; compiled classes only for --exec-dir.
metadata:
  author: baekchangjoon
  version: "1.2.0"
  language: ko
---

# 업무 규칙 커버리지 (business-rule-coverage)

예약 API에 거절 규칙이 두 개 있다. 둘 다 422로 응답하고 메시지만 다르다.

```java
if (nights < 1 || nights > 30)            throw new BookingRejectedException("nights must be 1 to 30");   // 숙박일 규칙
if (tier.equals("VIP") && points < 500)   throw new BookingRejectedException("VIP needs 500 points");     // VIP 규칙
```

"포인트가 모자란 VIP 예약은 거절된다"는 테스트가 있는데, 요청 본문에 숙박일을 빠뜨렸다. 숙박일이 0으로 들어가 첫 줄의 숙박일 규칙이 먼저 422를 낸다. 테스트가 `statusCode(422)` 만 확인하면 통과한다. VIP 규칙은 한 번도 실행되지 않았고, 그 줄을 지워도 깨지는 테스트가 없다. 메시지까지 확인했다면 바로 실패했을 것이다.

그래서 이 스킬은 규칙마다 두 가지를 확인한다.

1. **발동:** 바로 그 규칙이 요청을 거절한 테스트가 있는가. 위 테스트는 숙박일 규칙을 발동시켰고 VIP 규칙은 발동시키지 않았다.
2. **구분되는 단언:** 그 테스트가 다른 규칙의 거절과 헷갈리지 않는 것을 확인했는가. 같은 엔드포인트에서 422를 내는 규칙이 하나뿐이면 상태 코드로 충분하고, 위처럼 둘이면 메시지나 오류 코드를 봐야 한다.

둘 다 맞는 규칙이 **충족**이고, 지표는 **충족 규칙 / 전체 규칙**이다. 브랜치 커버리지는 1번까지만 본다. 결과는 예약, 회원 같은 도메인별로 묶어서, 어느 도메인의 어떤 규칙이 비었는지 보여 준다.

## 1. 돌리기

명령은 모두 셸 스크립트이고 LLM을 부르지 않는다. 에이전트 없이 터미널이나 CI에서 그대로 돌릴 수 있다. 두 가지가 있고 판정은 같다.

| | `rule-graph.sh` (기본) | `rule-coverage.sh` |
|---|---|---|
| 얻는 것 | 도메인별 보고서, 규칙이 보는 값, 규칙 목록 | 규칙 목록 |
| 대상 빌드 | 필요 (컴파일된 main 클래스) | 필요 없음 (`--exec-dir` 를 줄 때만 필요) |
| 더 드는 것 | jQAssistant 첫 내려받기 140MB, 돌릴 때마다 15초쯤 | 없음 |
| 쓸 때 | 어느 도메인이 비었는지 볼 때 | 빌드가 안 되는 저장소, 빠른 확인 |

```bash
# 스킬 폴더의 위치. 터미널에서 처음 쓰면 저장소를 한 번 받는다
git clone https://github.com/baekchangjoon/quality-skills ~/quality-skills
SKILL=~/quality-skills/skills/business-rule-coverage

cd /path/to/my-service                 # 확인할 저장소
./gradlew classes                      # 또는 mvn compile. rule-coverage.sh를 --exec-dir 없이 쓰면 필요 없다

# 도메인별 (정적 모드)
bash $SKILL/scripts/rule-graph.sh --root . --out rule-coverage

# 도메인별 (커버리지 모드: pjacoco가 남긴 .exec 폴더를 준다)
bash $SKILL/scripts/rule-graph.sh --root . --exec-dir /tmp/pjacoco-out --out rule-coverage

# 규칙 목록만: 소스만 읽는다
bash $SKILL/scripts/rule-coverage.sh --root . --out rule-coverage
```

결과는 `rule-coverage/domain-report.md` 부터 본다. 결과 폴더는 `.gitignore` 에 넣는다.

- **`--exec-dir` 를 주면 커버리지 모드다.** pjacoco가 테스트마다 남긴 `.exec` 로 발동을 확인한다. 빼면 정적 모드이고, 그 엔드포인트를 부른 테스트를 모두 발동 후보로 본다. 게이트에는 커버리지 모드를 쓴다.
- **출력 (`--out`):** `report.md` 와 `rules.json` (규칙마다 위치, 조건, 상태 코드, 응답에 보이는 것, 엔드포인트, 판정, 근거 테스트와 단언). `rule-graph.sh` 는 `domain-report.md`, `rule-graph.json` (규칙마다 도메인, 보는 값, 묶은 이유)과 그래프 저장소 `graph/` 를 더 만든다.
- 다른 커버리지 입력: `--xml-dir` (테스트마다 `<testId>.xml` JaCoCo XML), `--lines-json` (`{"Class#method": {"pkg/File.java": [줄...]}}`).
- 테스트가 다른 저장소에 있으면 `--tests ../api-tests` (블랙박스 테스트 저장소), 게이트웨이 경로가 다르면 `--prefix-map /api/diary=/diaries`.
- 그 밖의 옵션: `--main`(소스 폴더 지정), `--classes`(컴파일된 클래스 폴더), `--min-ratio 0.6`(충족 비율이 이보다 낮으면 1로 끝남), `--include-out-of-scope`, `--quiet`. 전체 목록은 `bash $SKILL/scripts/rule-coverage.sh --help`.
- 종료 코드: 0 정상, 1 `--min-ratio` 미달, 2 사용법 오류나 클래스 없음, 3 그래프 단계 실패.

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

### 성공 규칙 (`--success-rules`)

여기까지는 요청을 **거절하는** 규칙이다. `--success-rules` 를 주면 요청을 받아 준 뒤 응답 값, 저장되는 값, 목록에 들어갈 항목을 정하는 조건도 센다. 예: `if ("WELCOME10".equals(code)) points += 100;`. 거절 규칙과 다른 숫자이고 `--min-ratio` 와 종료 코드에 영향을 주지 않는다. 더 걸리는 시간은 보통 1초 안쪽이다.

```bash
bash $SKILL/scripts/rule-coverage.sh --root . --success-rules --out rule-coverage                              # 정적 모드
bash $SKILL/scripts/rule-coverage.sh --root . --success-rules --exec-dir /tmp/pjacoco-out --out rule-coverage   # 커버리지 모드 (컴파일된 클래스가 필요)
```

`rule-coverage/success-report.md` 와 `success-rules.json` 이 더 생긴다. `rule-graph.sh` 에도 같은 옵션을 줄 수 있지만 도메인 보고서에는 넣지 않는다. 무엇을 세는지, 판정, 결과 파일 읽는 법은 [성공 규칙](references/success-rules.md)에 있다.

- 보고서 맨 위에 "끝까지 읽지 못한 곳" 이 있으면 그곳의 규칙은 숫자에 없다. 같은 내용이 경고로도 나온다. 종료 코드는 바뀌지 않는다.
- 메서드 하나가 너무 크면 건너뛰고 그 표에 적는다. 한도는 `--success-method-limit N` 으로 바꾼다(기본 10000000, `0` 은 한도 없음). 단순한 `if` 1000개가 있는 메서드가 4만쯤이라 보통은 걸리지 않는다.

## 5. 도메인 그래프

`rule-graph.sh` 는 jQAssistant로 클래스를 읽어 만든 그래프에 규칙, 테스트, 단언을 노드로 얹는다. **판정은 바꾸지 않는다.** 그래프의 규칙 수나 판정이 `rules.json` 과 하나라도 다르면 보고서를 쓰지 않고 3으로 끝난다.

- **도메인:** 저장되는 엔티티(JPA `@Entity`, MongoDB `@Document` 등) 하나가 도메인 하나다. 규칙은 도메인 한 곳에만 들어가므로 도메인별 합이 전체와 같다. 규칙이 있는 클래스의 이름(`PetController` → `Pet`)을 먼저 보고, 없으면 조건이 읽거나 부르는 엔티티, 그 메서드와 엔드포인트가 쓰는 엔티티 순서로 찾는다. 이어지는 엔티티가 없으면 패키지로 묶는다.
- **보는 값:** 조건이 있는 줄에서 읽는 필드다. 위 VIP 규칙이면 `BookingRequest.tier, Guest.points`.
- **맞춘 결과:** 규칙을 `클래스 폴더 + 타입 + 줄 번호` 로 찾는다. 줄이 안 맞는 규칙이 보고서 끝에 나오면 클래스가 소스보다 오래된 것이니 다시 빌드한다.

노드와 관계, 직접 질의하는 법은 [그래프 모델](references/graph.md)에 있다. 엔티티가 하나뿐인 서비스에서는 도메인으로 나눌 것이 없어 `report.md` 와 큰 차이가 없다.

## 6. 못 잡는 것

[한계](references/limits.md)를 먼저 읽는다. 요약: 규칙 엔진·설정·DB에 있는 규칙, 예외 없이 조용히 거르는 규칙([성공 규칙](references/success-rules.md)으로 따로 본다), 같은 줄의 `if (...) throw` 는 줄 커버리지로 발동을 확정 못 함, 리플렉션·동적 호출, 테스트의 어느 호출이 규칙을 발동시켰는지는 테스트 메서드 단위로만 봄.

## 7. CI에 넣기

GitHub Actions용 틀이 있다. 다른 CI에서는 1번의 셸 명령을 그대로 쓰고 종료 코드로 성공과 실패를 가른다.

1. 이 스킬 폴더를 대상 저장소 `.claude/skills/` 아래에 넣는다. 점으로 시작하는 폴더는 분석에서 빠지므로 스킬의 코드는 규칙으로 세지 않는다.
2. `assets/business-rule-coverage.yml` 을 `.github/workflows/` 에 복사한다. 기본은 정적 모드로 보고서만 남긴다. 도메인별로 보려면 빌드 단계를 켜고 `GRAPH: 'true'` 로 바꾼다.
3. 커버리지 모드로 게이트를 걸려면 워크플로의 주석대로 pjacoco를 붙여 테스트를 돌리는 단계를 채우고 `EXEC_DIR`, `MIN_RATIO` 를 정한다.
4. 성공 규칙도 보려면 `SUCCESS_RULES: 'true'` 로 바꾼다. 요약에 표가 하나 더 붙고, 체크를 실패시키지는 않는다.

검증 결과(대상 13개, 사람이 만든 정답 목록과 비교): 저장소 README의 "규칙 커버리지와 단언 커버리지" 절.
