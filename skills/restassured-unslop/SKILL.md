---
name: restassured-unslop
description: Reviews and cleans AI-generated REST Assured API tests in Java. Finds tests that check almost nothing or break easily (status-code-only checks, existence-only body checks, loose status ranges, unverified side effects, order-dependent shared ids, sleeps, whole-body string compares, hardcoded secrets or production URLs), fixes them against the API spec with fault-injection proof, and writes a before/after report. Has a read-only review mode that emits evidence-backed findings in a fixed JSON format for a PR review bot, and a deterministic CI gate (changed lines only, block or warn). Use when asked to review, audit, clean up, de-slop or harden REST Assured or API integration tests, or to review a PR's API tests.
compatibility: Java project built with Gradle or Maven, tests using io.restassured. Needs a shell to run the build and git for diff scope. Python 3 for the CI gate. ripgrep optional.
metadata:
  author: baekchangjoon
  version: "1.1.0"
  language: ko
---

# REST Assured unslop

AI가 만든 REST Assured API 테스트에서 "상태 코드만 보고 끝나는" 테스트, 순서·데이터·환경에 기대서 깨지는 테스트를 찾아 고친다. 목표는 남는 테스트가 API 계약(상태, 헤더, 본문, 부수효과, 오류 형식)의 실제 결함을 잡게 만드는 것이다. JUnit/Mockito 단위 테스트 문제는 이 스킬의 범위가 아니다.

## 모드 고르기

- **고치기 모드 (기본)**: 0~5절. 테스트를 직접 고치고 결함 주입으로 확인한다.
- **리뷰 모드**: "리뷰 모드", "review mode", "PR 리뷰만", 봇 실행일 때. 아무것도 바꾸지 않고, 테스트도 돌리지 않고(서버에 요청이 가므로) [리뷰 모드 문서](references/review-mode.md)의 형식으로 지적만 낸다.
- **CI 게이트 설정**: "CI에 넣어 줘", "워크플로" 요청이면 6절.

## 0. 원칙

- 프로덕션 코드와 API 스펙은 사용자가 요청하지 않으면 바꾸지 않는다. 테스트가 스펙과 다른 응답을 드러내면 보고만 한다.
- 통과시키려고 단언을 약하게 만들지 않는다 (`statusCode(201)` → `statusCode(lessThan(500))`, 본문 단언 제거, 재시도 추가 금지).
- 삭제보다 수정이 기본이다. 삭제는 같은 엔드포인트·같은 조건을 더 강하게 검증하는 테스트가 있음을 보여 줄 수 있을 때만 한다.
- 기존 컨벤션을 따른다: `RequestSpecification`/`ResponseSpecification` 공유 방식, Hamcrest vs AssertJ(추출 후 단언), 테스트 데이터 준비 방식(픽스처, API 선행 호출, DB 시딩, Testcontainers). 새 라이브러리를 추가하지 않는다.
- 운영·공유 환경에 쓰기 요청(POST/PUT/PATCH/DELETE)을 보내지 않는다. 대상 환경이 로컬·테스트 전용인지 먼저 확인하고, 불분명하면 실행하지 말고 사용자에게 묻는다.

## 1. 범위와 환경 확인

- 파일 목록을 주면 그것만, 없으면 `git diff --name-only origin/main...HEAD` 중 `io.restassured` 를 import하는 테스트만 본다.
- 각 테스트가 부르는 엔드포인트의 명세를 함께 읽는다: OpenAPI 파일, 컨트롤러 코드, DTO, 예외 핸들러(`@ControllerAdvice`). 명세 없이 테스트만 보고 기대값을 정하지 않는다.
- baseURI·port·인증 설정이 어디서 오는지 확인한다 (`@SpringBootTest(webEnvironment = RANDOM_PORT)` + `@LocalServerPort`, 시스템 프로퍼티, 환경 변수).

## 2. 기준선 실행

- Gradle: `./gradlew test --tests '<패턴>'` (통합 테스트가 별도 태스크면 그 태스크) / Maven: `mvn -q verify -Dit.test='<패턴>'` 또는 `-Dtest=`
- 기록: 실행 수, 실패 수, 스킵 수, 소요 시간. 같은 묶음을 두 번 돌리고, 가능하면 순서를 섞어(`junit.jupiter.testmethod.order.default=org.junit.jupiter.api.MethodOrderer$Random`) 한 번 더 돌려 결과가 달라지는 테스트를 표시한다.
- 실행된 테스트가 0개면 오류로 보고한다. 서버가 안 떠서 전부 스킵되는 경우도 마찬가지다.

## 3. 탐지

1. `bash scripts/find-candidates.sh <테스트 디렉터리>` 로 후보 위치를 뽑는다. 후보일 뿐이고 판단은 코드를 읽고 한다. 바뀐 줄만 보려면 `python3 scripts/unslop_gate.py --rules scripts/rules.tsv --base origin/main` 을 쓴다.
2. [탐지 목록](references/smells.md)의 26개 항목(E: 거의 검증 안 함, W: 취약·저가치, S: 보안·환경, I: 스타일)에 따라 메서드 단위로 판정한다. 공통 `ResponseSpecification` 에 단언이 들어 있을 수 있으니 따라가서 판단한다.

## 4. 고치는 순서

1. S 항목 중 운영 URL·비밀값은 고치기 전에 먼저 보고한다. 비밀값 자체는 보고서에 옮기지 않는다.
2. E 항목부터, 클래스 하나씩 고친다. 기대값은 명세(OpenAPI·컨트롤러·DTO)에서 가져오고, 명세와 현재 응답이 다르면 고치지 말고 보고한다.
3. 고칠 때마다 해당 클래스를 다시 돌린다.
4. **단언이 실제로 결함을 잡는지 확인한다.** 가능한 것 중 하나:
   - 로컬에서 돌리는 서버면 컨트롤러·서비스의 해당 줄을 임시로 깨뜨려(필드 누락, 값 변경, 상태 코드 변경) 테스트가 실패하는지 보고 즉시 원복한다. `git diff` 로 프로덕션 파일에 변경이 남지 않았는지 확인한다.
   - 외부 서버면 테스트의 기대값을 임시로 틀리게 바꿔 실패하는지만 확인하고 원복한다 (단언이 실행되는지만 알 수 있다고 보고서에 적는다).
5. 마지막에 묶음 전체를 순서를 섞어 두 번 돌려 기준선과 비교한다.

## 5. 보고 형식

```
## REST Assured unslop 결과
- 범위: <파일 수> 파일, <테스트 수> 테스트, 엔드포인트 <n>개
- 대상 환경: <로컬/테스트 전용/기타>
- 기준선 → 이후: 실행 <a>→<b>, 실패 <c>→<d>, 순서 섞은 재실행 불안정 <e>→<f>, 시간 <g>→<h>

### 먼저 볼 것 (보안·운영 환경·명세 불일치)

### 고친 것
| 파일:줄 | 항목 | 무엇을 바꿨나 | 결함 주입 확인(방식) |

### 삭제한 것
| 테스트 | 근거 |

### 고치지 않고 보고만 한 것
| 파일:줄 | 항목 | 이유 |

### 빠진 테스트 (엔드포인트별 명세된 오류 코드 중 미테스트)
| 엔드포인트 | 빠진 상태 코드 |
```

## 6. CI 게이트 (결정적)

LLM 없이 같은 입력에 같은 결과를 내는 검사다. PR이 **추가한 줄**만 보고, `io.restassured` 를 import하는 파일만 본다. 서버를 띄우거나 API를 호출하지 않는 정적 검사라서 out-of-process 블랙박스 테스트 저장소에서도 돈다.

- `scripts/rules.tsv`: 규칙 목록. `block` 은 정확도가 높은 패턴(느슨한 상태 코드, 단언 없는 `then()`, 단언 실패 삼키기, 재시도, 이유 없는 `@Disabled`, 토큰 리터럴)만 두고 실패 처리, `warn` 은 `::warning` 주석만 남긴다.
- `scripts/unslop_gate.py`: 규칙 실행기. 주석은 무시하고, 문자열 안은 따옴표가 들어간 규칙만 본다. 예외는 그 줄이나 윗줄에 `// unslop:ignore S21 <이유>` (이유 없으면 무시).
- `scripts/pmd-ruleset.xml`: PMD `UnitTestShouldIncludeAssert` 에 `statusCode`, `statusLine` 을 단언 메서드로 추가한 설정 (E4 단언 없는 호출). `body`·`header`·`contentType`·`spec` 은 요청 쪽(`given().body(..)`)에도 있어 넣지 않았다. 그래서 `.then().spec(responseSpec)` 만 있는 테스트는 오탐이 난다. `.then().assertThat()` 을 쓰거나 팀 헬퍼 이름을 `extraAssertMethodNames` 에 더한다.
- `scripts/test-classpath.sh`: PMD용 테스트 클래스패스. 없으면 와일드카드 import를 쓰는 테스트를 PMD가 **조용히 통과**시킨다.
- `scripts/ci-gate.sh <base>`: 위를 묶어 실행. `assets/unslop-gate.yml` 을 `.github/workflows/` 에 복사하면 PR마다 돈다 (스킬은 `.claude/skills/` 아래에 있다고 가정).
- 리뷰 봇을 함께 쓰면 [리뷰 모드 문서](references/review-mode.md) 5절 순서대로 `scripts/review_intersect.py` 로 두 번 실행 결과를 거른다.
