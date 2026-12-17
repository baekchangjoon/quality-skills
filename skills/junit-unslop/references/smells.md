# JUnit 테스트 탐지 목록

심각도: E = 거짓 테스트(반드시 고침), W = 취약·저가치(고치거나 근거 남김), I = 스타일.

## E. 아무것도 검증하지 않음

1. **단언 없음**: 단언·`verify`·`assertThrows`가 하나도 없는 `@Test`. 예외가 안 나는지만 보려면 `assertDoesNotThrow`로 의도를 드러내고, 결과값 단언을 추가한다.
2. **항상 참인 단언**: `assertTrue(true)`, `assertEquals(x, x)`, 방금 `new` 한 객체에 `assertNotNull`, `assertThat(list).isNotNull()` 만 있는 경우.
3. **목 메아리(mock echo)**: `when(repo.findById(1L)).thenReturn(Optional.of(user));` 후 `assertEquals(user, service.find(1L))` 만 하고, 서비스가 단순 위임이라 프로덕션 로직이 검증되지 않는 경우. 서비스에 변환·분기·예외 처리가 있으면 그 부분을 단언하도록 고치고, 정말 위임뿐이면 삭제 후보로 근거를 남긴다.
4. **테스트 대상 자체를 목으로 만듦**: SUT에 `@Mock`/`mock()`, 또는 `@Spy` 로 테스트하려는 메서드를 `doReturn` 해 버리는 경우.
5. **삼켜진 실패**: `try { ... } catch (Exception e) {}`, catch 안에서만 단언, `fail()` 누락. `assertThrows`/`assertThatThrownBy`로 바꾸고 예외 타입과 메시지(또는 핵심 필드)를 단언한다.
6. **넓은 assertThrows**: `assertThrows(Exception.class, ...)` 또는 준비 코드까지 람다에 넣어 엉뚱한 줄에서 예외가 나도 통과하는 경우. 타입을 좁히고 람다는 호출 한 줄로 줄인다.
7. **구현 복붙 기대값**: 기대값을 프로덕션과 같은 공식·같은 헬퍼로 계산 (`expected = price * rate` 를 그대로 재현). 손으로 계산한 고정 값이나 독립적인 오라클로 바꾼다.
8. **비활성 단언**: 주석 처리된 단언, 이유 없는 `@Disabled`, `assumeTrue(false)` 등으로 사실상 실행 안 됨.

## W. 취약하거나 가치가 낮음

9. **verify 남용**: 반환값을 단언할 수 있는데 `verify(repo).save(any())` 만 확인. 상태·반환값 단언을 우선하고, 부수효과가 핵심일 때만 `verify`를 쓰되 `ArgumentCaptor`로 인자 내용을 확인한다.
10. **any() 남용**: `verify(x).call(any(), any())` 로 어떤 인자든 통과. 실제 값이나 `argThat`으로 좁힌다.
11. **과잉 목**: DTO·값 객체·`record`·`LocalDate`·컬렉션을 목으로 만듦. 실제 인스턴스를 쓴다. 목이 5개를 넘으면 설계 냄새로 보고만 한다.
12. **Strictness 낮춤**: `@MockitoSettings(strictness = LENIENT)`, `lenient()` 로 불필요한 스텁 경고를 숨김. 쓰지 않는 스텁을 지운다.
13. **시간·난수·순서 의존**: `LocalDateTime.now()`, `new Random()`, `Thread.sleep`, `HashMap`/`HashSet` 순서 단언, 테스트 간 static 상태 공유, `@TestMethodOrder` 에 기대는 테스트. `Clock` 주입, 고정 시드, Awaitility, `containsExactlyInAnyOrder`로 바꾼다.
14. **과한 컨텍스트**: 단위 수준 검증에 `@SpringBootTest` 전체 로딩. `@WebMvcTest`/`@DataJpaTest`/`@JsonTest` 같은 슬라이스나 순수 단위 테스트로 바꿀 수 있는지 제안한다 (바꾸는 것은 범위 안일 때만).
15. **실제 외부 호출**: 실제 HTTP·DB·메시지 브로커 접속. 단위 테스트면 목·MockWebServer·WireMock, 통합이면 Testcontainers 등 프로젝트가 이미 쓰는 방식으로.
16. **private 메서드를 리플렉션으로 테스트**: 공개 행위를 통해 검증하도록 바꾼다.
17. **getter/setter·Lombok·생성자만 확인하는 테스트**: 로직이 없으면 삭제 후보 (근거: 분기 없음).
18. **테스트 안의 로직**: `if`/`for`/`switch` 로 기대값을 만들거나 분기. `@ParameterizedTest` 와 `@CsvSource`/`@MethodSource` 로 펼친다.
19. **중복 테스트**: 이름만 다르고 입력·단언이 같은 테스트. 하나로 합치거나 파라미터화한다.
20. **엣지 누락**: 정상 경로만 있음. null·빈 컬렉션·경계값·예외 경로 중 SUT 코드에 분기가 있는데 테스트가 없는 것을 목록으로 보고한다. 추가는 요청이 있을 때만.

## I. 스타일 (AI 특유의 군더더기)

21. `// Arrange // Act // Assert`, `// Verify the result` 처럼 코드를 되풀이하는 주석. 프로젝트가 given/when/then 주석을 컨벤션으로 쓰면 유지한다.
22. `@DisplayName` 이나 메서드 이름이 실제 단언과 맞지 않음 (예: "saves user and sends email" 인데 이메일 검증 없음). 이름을 고치거나 단언을 추가한다.
23. `System.out.println`, 사용하지 않는 import·필드·`@Mock`.
24. 단언 하나마다 같은 객체를 반복 조회 → AssertJ `extracting`/`satisfies` 또는 `assertAll` 로 묶는다 (실패 메시지가 무엇이 틀렸는지 말하게).

## 결정적 게이트와의 관계

`scripts/rules.tsv` 의 `block` 규칙(E2 일부, E5 일부, E6, E8 일부)은 CI에서 빌드를 막는다. 나머지 항목은 `warn` 주석이거나, 정규식으로 잡을 수 없어 리뷰 모드(LLM)가 권고로만 남긴다. E1(단언 없음)은 정규식 대신 PMD `UnitTestShouldIncludeAssert` 로 잡는다.
