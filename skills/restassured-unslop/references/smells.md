# REST Assured 테스트 탐지 목록

심각도: E = 거의 검증 안 함(반드시 고침), W = 취약·저가치, S = 보안·환경 위험, I = 스타일.

## E. 거의 검증하지 않음

1. **상태 코드만 확인**: `.then().statusCode(200)` 로 끝. 응답 본문의 핵심 필드(id, 상태값, 계산 결과)와 `Content-Type` 을 단언한다.
2. **존재만 확인**: `body("id", notNullValue())`, `body("size()", greaterThan(0))`, `body("$", not(empty()))` 만 있는 경우. 요청으로 보낸 값이 그대로 돌아오는지, 개수가 준비한 데이터와 같은지를 단언한다.
3. **느슨한 상태 코드**: `statusCode(lessThan(500))`, `anyOf(is(200), is(201), is(204))` 류. 명세의 정확한 코드로 좁힌다.
4. **단언 없는 호출**: `given()...when().get(...)` 만 하고 `.then()` 이 없거나, `extract().response()` 후 아무것도 확인하지 않음.
5. **문자열 contains 단언**: `asString()` 후 `contains("success")`, `contains("id")`. JSONPath로 필드를 집어 값을 단언한다.
6. **스텁 메아리**: WireMock/MockServer가 돌려주는 값을 그대로 단언해 실제 서비스 코드가 하는 일(변환·매핑·오류 처리)이 검증되지 않는 경우. 테스트 대상이 스텁 서버 자체인지 확인한다.
7. **실패 삼키기·재시도**: `try { ... } catch (AssertionError e) {}`, 통과할 때까지 반복하는 루프, `@RetryingTest` 로 불안정을 가림.
8. **부수효과 미검증**: POST/PUT/DELETE 가 2xx 만 확인하고 끝. 이어서 GET(또는 DB 조회)으로 생성·변경·삭제가 실제로 반영됐는지 확인한다. `Location` 헤더가 명세에 있으면 그것도.
9. **비활성 테스트**: 주석 처리된 `.then()`, 이유 없는 `@Disabled`, 서버가 없으면 조용히 통과하는 `assumeTrue`.

## W. 취약하거나 가치가 낮음

10. **테스트 간 순서 의존**: static 필드에 앞 테스트가 만든 id를 담아 뒤 테스트가 쓰고 `@Order` 로 엮음. 각 테스트가 필요한 데이터를 스스로 만들고 지우게 한다 (`@BeforeEach` 또는 테스트 안 선행 호출).
11. **정리 없음·공유 데이터 의존**: 테스트가 만든 리소스를 지우지 않거나, 미리 있는 특정 id(`/users/1`)·특정 계정에 기댐. 고유 값(UUID 접미사)으로 만들고 정리한다.
12. **통짜 본문 비교**: 응답 JSON 전체를 문자열로 `equalTo` 비교해 타임스탬프·생성 id·필드 순서 때문에 깨짐. 필요한 필드만 단언하거나 JSONAssert LENIENT 모드/JSON Schema 검증(`matchesJsonSchemaInClasspath`)으로 바꾼다. 프로젝트에 이미 있는 도구만 쓴다.
13. **고정 대기**: 비동기 처리 결과를 `Thread.sleep(3000)` 후 조회. Awaitility로 조건 대기를 쓰고 상한을 둔다.
14. **응답 시간 단언**: `time(lessThan(500L))` 같은 성능 단언을 기능 테스트에 넣어 CI에서 흔들림. 제거하고 성능 테스트 영역으로 넘기라고 보고한다 (사용자 판단).
15. **정상 경로만 있음**: 명세에 있는 400·401·403·404·409·422 중 테스트가 없는 것을 목록으로 보고한다. 오류 테스트가 있으면 상태 코드뿐 아니라 오류 본문 형식(code, message, field 오류)까지 단언하게 한다. 추가는 요청이 있을 때만.
16. **인증 우회 테스트만 있음**: 모든 테스트가 관리자 토큰이나 보안 해제 프로필로만 돌아 권한 검사가 한 번도 검증되지 않음. 보고한다.
17. **기대값을 응답에서 계산**: 응답에서 꺼낸 값으로 기대값을 만들어 다시 같은 응답과 비교(자기 참조). 요청 입력이나 손으로 계산한 값으로 바꾼다.
18. **중복·복붙 테스트**: 파라미터만 다른 거의 같은 메서드. `@ParameterizedTest` + `@CsvSource`/`@MethodSource` 로 합친다.

## S. 보안·환경 위험

19. **하드코딩된 비밀값**: 토큰·비밀번호·API 키가 코드에 있음. 환경 변수나 테스트 전용 설정으로 옮기라고 보고하고, 값을 보고서에 옮기지 않는다.
20. **항상 log().all()**: 토큰·개인정보가 CI 로그에 남음. `log().ifValidationFails()` 로 바꾸고, 필요하면 `blacklistHeader("Authorization")`.
21. **하드코딩된 URL·포트**: `"http://localhost:8080"`, 스테이징·운영 도메인이 코드에 있음. 공통 `RequestSpecification` 이나 설정으로 모은다. 운영 도메인이 보이면 맨 위에 보고한다.
22. **relaxedHTTPSValidation 상시 사용**: 로컬 자체 서명 인증서 외의 환경에서 쓰면 보고한다.

## I. 스타일

23. 테스트마다 반복되는 `given().contentType(JSON).header(...)` → 공통 `RequestSpecBuilder`.
24. 문자열 연결로 만든 JSON 요청 본문 → DTO나 `Map` 직렬화 (프로젝트 방식대로).
25. 경로 문자열 연결 `"/users/" + id` → `pathParam`.
26. 코드를 되풀이하는 주석, `@DisplayName` 과 맞지 않는 단언, `System.out.println(response.asString())`.

## 결정적 게이트와의 관계

`scripts/rules.tsv` 의 `block` 규칙(E3, E4 일부, E7, E9 일부, S19 중 토큰 리터럴)은 CI에서 빌드를 막는다. 나머지는 `warn` 주석이거나, 정규식으로 잡을 수 없어 리뷰 모드(LLM)가 권고로만 남긴다 (E1, E6, E8, W11, W15~W17 등은 명세와 코드를 읽어야 판단할 수 있다).
