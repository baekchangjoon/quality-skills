# REST Assured Semgrep 규칙 목록

`rules/restassured.yml` 의 규칙과 고치는 방법. "냄새"는 restassured-unslop 탐지 목록 번호다. 수준은 `metadata.gate` 로 정하고, Semgrep severity도 맞춰 두었다 (block → ERROR, warn → WARNING/INFO).

## 차단 (block)

| 규칙 | 냄새 | 잡는 것 | 고치는 법 |
|---|---|---|---|
| ra-loose-status-code | E3 | `statusCode(lessThan(500))`, `anyOf(is(200), is(204))`, `isIn(..)`, `in(..)`, `not(..)` 등 (`Matchers.*`·`org.hamcrest.Matchers.*`·1단계 중첩 제네릭 타입 인자 `<List<Integer>>` 포함; 2단계 이상 중첩 제네릭은 미지원) | 명세의 정확한 코드 하나로 좁힌다. 코드가 상황에 따라 달라지면 테스트를 상황별로 나눈다. |
| ra-then-without-assertion | E4 | `.then();`, `.then().log().all();`, `.then().log().ifValidationFails(LogDetail.ALL);`, `.then().log().ifStatusCodeMatches(is(400)).assertThat();`, `.then().assertThat();`, `.then().assertThat().log().all();` 로 끝나거나 비단언 호출(`println`, `add`, `Checkout`, `checkpoint`, 반환값을 버리는 래퍼/생성자, `println(window(..then()))` 포함)에 넘겨진 문장. 대입·`return`·삼항 반환·체이닝된 래퍼(`expectReceived(window(..then())).body(..)`)·단어 경계가 맞는 단언 헬퍼 접두(`expect`/`Expect`, `assert`/`Assert`, `verify`/`Verify`, `check`/`Check`, `validate`/`Validate`, `should`/`Should`, `ensure`/`Ensure` 단독 또는 뒤에 대문자·숫자·`_`)로 넘긴 경우는 제외. **한계**: 이름 접두 휴리스틱이므로 `assertNoop`/`shouldRetry`처럼 단어 경계가 맞는 비단언 호출은 미탐이고, `responses.add(..then())`처럼 컬렉션에 모았다가 뒤에서 단언하면 오탐(`// nosemgrep: ra-then-without-assertion -- 이유`로 숨김) | 상태 코드, Content-Type, 핵심 본문 필드를 단언한다. |
| ra-swallowed-assertion-error | E7 | `catch (AssertionError e)` (`java.lang.AssertionError` 포함), `AssertionFailedError` (`org.opentest4j.*`, `junit.framework.*` 포함), 다중 catch 중 `throw` 가 전혀 없는 블록 (`throw e;` 등으로 다시 던지면 제외). 참고: 다중 catch 본문 분류는 `semgrep_gate.py`가 수행하므로 `rules/restassured.yml`만 `semgrep`으로 단독 실행하면 정상 재던짐 다중 catch도 함께 보고됨 | catch를 없애거나 실패 로그 뒤 반드시 다시 던진다. 재시도 목적이면 원인(데이터 준비, 비동기)을 고친다. |
| ra-hardcoded-bearer-token | S19 | `header("Authorization", "Bearer <20자 이상>")`, `oauth2("<20자 이상>")`, JWT 모양 문자열(상수로 넘긴 경우 포함) | 환경 변수·CI 비밀값에서 읽는다. 커밋된 토큰은 폐기한다. 값은 보고서에 옮기지 않는다. |
| ra-nosemgrep-without-reason | - | 규칙 id나 `-- 이유` 없이 추가된 `nosemgrep` (게이트 스크립트가 검사) | `// nosemgrep: ra-xxx -- 이유` 형식으로 적는다. |

## 경고 (warn)

| 규칙 | 냄새 | 잡는 것 | 오탐이 나는 경우 |
|---|---|---|---|
| ra-status-only | E1 | 체인이 `.then().statusCode(200);` (중간에 `assertThat()`·`log().$LOG(...)` 포함)로 끝나고, 같은 메서드에 `body(..)`, `extract()`, `jsonPath()`, `as(..)`, `assertThat(..)`, `assertEquals(..)` 가 없음. 204/205/304 (`HttpStatus.SC_NO_CONTENT`/`SC_NOT_MODIFIED`/`NO_CONTENT.value()`, 한정 `is`/`equalTo` 포함)와 느슨한 매처는 제외 | 헬퍼 메서드·공통 `ResponseSpecification` 안에서 본문을 검증할 때 (파일 밖이라 못 봄. `--assert-helpers` 로 헬퍼 이름을 주면 그 헬퍼를 부르는 메서드는 제외), `spec(..)` 이 본문을 검증할 때 |
| ra-conditional-assertion-rethrow | E7 | `AssertionError`/`AssertionFailedError` catch 안에 `throw` 가 있지만 조건문·조기 `return`/`break`/`continue` 등으로 일부 경로에서 단언 실패가 삼켜질 수 있음. **기존 `block`에서 기본 `warn`으로 완화**되었으며, `--on-conditional-rethrow fail` 로 주면 `error` 수준 표시와 함께 종료 코드 2로 차단 | `if/else` 양쪽 분기가 모두 `throw` 하는 경우 |
| ra-existence-only-body | E2 | `body(path, notNullValue())`, `not(nullValue())`, `not(empty())`, `not(emptyString())`, `greaterThan(0)` (`Matchers.*`·`org.hamcrest.Matchers.*`·`is(..)` 감싸기 포함) | 서버가 만드는 값(생성 id, 타임스탬프)은 존재 확인 외에 할 게 없을 수 있다. 이 경우 다른 필드 단언이 함께 있으면 숨긴다. |
| ra-body-contains-string | E5 | `asString().contains(..)`, `body(containsString(..))` (`Matchers.*`·`is(..)`·`containsStringIgnoringCase` 포함), `assertThat(r.asString()).contains(..)` | 본문이 JSON이 아닌 텍스트·HTML일 때 |
| ra-write-without-follow-up (INFO) | E8 | `post/put/patch/delete(..).then().statusCode(..);` (`assertThat()`·`log().$LOG(...)` 포함)로 끝나고 같은 메서드에 `get(..)`, 본문 단언, `extract()` 가 없음 (`return`·변수 대입은 제외) | 반영 확인을 다른 테스트나 DB 조회로 할 때 |
| ra-thread-sleep | W13 | `Thread.sleep`, `TimeUnit.X.sleep` | 속도 제한 같은 의도된 대기 (이유를 적어 숨김) |
| ra-response-time-assertion (INFO) | W14 | `time(lessThan(..))`, `time(lessThanOrEqualTo(..))` (`Matchers.*`·`is(..)` 포함) | 성능 SLA를 일부러 기능 테스트에서 볼 때 |
| ra-hardcoded-base-uri | S21 | `baseUri("http..")`, `RestAssured.baseURI = "http.."`, `get("http://..")` 같은 절대 URL | 외부 고정 주소(공개 스텁 등)를 일부러 칠 때 |
| ra-hardcoded-credentials | S19 | `basic("id", "pw")`, `preemptive().basic(..)`, `digest(..)`, `form(..)` 리터럴 | 로컬 전용 가짜 계정 (그래도 설정으로 모으는 것을 권장) |
| ra-log-all | S20 | `log().all()`, `log().headers()` | 로컬 디버깅 중인 코드 (커밋 전에 `ifValidationFails()` 로) |
| ra-relaxed-https | S22 | `relaxedHTTPSValidation()` | 로컬 자체 서명 인증서 전용 프로필 |
| ra-no-error-case-in-class (INFO) | W15 | `statusCode(..)` 를 쓰는데 4xx(숫자, `SC_*`, `HttpStatus.SC_*`, `HttpStatus.*`, `Matchers.is(4xx)`/`equalTo`/`anyOf` 포함) 단언이 하나도 없는 클래스 | 오류 테스트를 다른 클래스에 모아 둔 경우 (파일 밖이라 못 봄) |

## 정규식 게이트(restassured-unslop)와 차이

- unslop 게이트는 줄 단위 정규식이라 빠르고 의존성이 없지만 여러 줄 체인, 주석, 메서드 단위 문맥을 다루기 어렵다.
- Semgrep은 구문 트리를 보므로 여러 줄 체인, "같은 메서드에 다른 단언이 있으면 제외", 상수로 넘긴 토큰, 클래스 단위 판단을 할 수 있다.
- 둘 다 정적이고 모양만 본다. 같은 PR에 둘 다 돌려도 되지만 같은 냄새가 두 번 주석으로 달린다. 하나만 고른다면 Semgrep을 설치할 수 있는 CI에서는 이 스킬을 권한다.

## 규칙 바꾸기

1. `rules/restassured.yml` 을 고친다. 문장 패턴(`$X.then();`)은 Semgrep에서 하위 식에도 걸리므로, "체인이 여기서 끝남"은 `pattern-not-inside: $R.then().$NEXT(...)` 로 표현한다.
2. `rules/restassured.java` 에 걸려야 할 줄 위에 `// ruleid: <id>`, 걸리면 안 되는 줄 위에 `// ok: <id>` 를 단다. 표시 위치는 식이 시작하는 줄이다.
3. `semgrep --test --metrics=off --disable-version-check rules/` 로 확인한다.
