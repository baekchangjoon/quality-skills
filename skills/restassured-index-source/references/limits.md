# restassured-index-source 한계

10개 저장소(spring-petclinic, tainted-spring-* 9개)로 확인한 것과 설계상 한계다.

## 대상 파일

- **외부 jar 타입**: 외부 테스트 라이브러리(예: `io.graphrag.testlib.api.TestScope`)가 REST Assured를 감싸면 타입을 모른다. `given()...then()` 모양으로 잡지만(`shape`), 모양이 다르면(`scope.http().send(...)` 같은 자체 API) 빠진다. 그 jar가 있으면 `--jar` 로 넘기고, 없으면 `--ra-method rest` 처럼 래퍼 메서드 이름을 준다.
- **모양 오탐**: `given()` 다음에 `when()` 이 오는 다른 DSL(BDDMockito `given(x).willReturn` 은 인자가 있어 제외, Spring `WebTestClient` 는 모양이 다름)은 대부분 걸러지지만, 인자 없는 `given()` 으로 시작하는 자체 DSL이 있으면 섞일 수 있다. `--no-shape` 로 끈다.
- **생성 코드**: Lombok, MapStruct, 어노테이션 프로세서가 만드는 메서드는 소스에 없어 해석이 실패한다. 실패하면 `name` → `shape` 순으로 내려가고, 그래도 안 되면 빠진다.
- **리플렉션, 동적 프록시, 스크립트(Groovy·Kotlin 테스트)**: 보지 않는다. `.java` 만 읽는다.
- **격리(quarantine)·원본 보관 파일**: `.java` 면 대상에 들어간다. 검사하기 싫으면 `--src` 로 폴더를 고른다.

## 단언 헬퍼

- 파라미터가 단언에 쓰여야 헬퍼다. 자기가 보낸 요청을 스스로 확인하는 메서드(`login()`, `newToken()`)는 헬퍼가 아니다.
- 메서드 본문 안의 람다(`assertAll(() -> ...)`)에 든 단언은 잡지만, 람다를 필드에 담아 두고 부르는 헬퍼는 못 잡는다.
- 외부 jar 안의 헬퍼는 소스가 없어 못 잡는다. 이름을 알면 helpers.txt에 직접 한 줄 더한다.
- 이름으로 끈다: 같은 이름의 다른 메서드를 부르는 테스트도 `ra-status-only` 가 꺼진다. 그래서 REST Assured에 닿는 파일의 헬퍼만 낸다.
- 조건부 단언(`if (x) assertThat(...)`)도 헬퍼로 본다.

## 정확도 참고

- 10개 저장소에서 import 기준 17개 파일 → 51개. 늘어난 34개 중 27개가 빌드 밖 생성 테스트(`shape`), 7개가 부모 클래스 경유(`resolved`).
- Kafka 소비자 생성 테스트 4개는 REST Assured를 쓰지 않아 정확히 빠졌다.
- 이 10개 저장소에는 응답을 넘겨받아 단언하는 헬퍼가 없어 헬퍼 제외의 실효는 샘플 프로젝트(tests/index-sample)로만 확인했다.
