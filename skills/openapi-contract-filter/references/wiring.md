# 연결 방법

버전은 2026-12-17에 Maven Central에서 확인했다. 아래 Maven, Gradle 설정은 이 저장소의 `tests/openapi-sample` 과 로컬 Gradle 프로젝트로 실제로 돌려 봤다.

## 어떤 산출물을 쓰나

| 상황 | 의존성 | 비고 |
|---|---|---|
| Java 21 이상 | `com.atlassian.oai:openapi-request-validator-restassured:3.0.0` | 현재 버전. REST Assured 5.5.7 기준으로 빌드됨 |
| Java 8~17 | `com.atlassian.oai:swagger-request-validator-restassured:2.46.1` | 2.x 마지막. 패키지, 클래스 이름 같음 |
| REST Assured 7.x | 위에 더해 `io.rest-assured:json-path-gpath` (같은 버전) | 없으면 "no JSON path engine" 오류. 7.0.0에서 확인함 |

`swagger-request-validator-restassured:3.0.0` 은 새 이름으로 넘기는(relocation) 빈 POM이다. 쓰면 결국 위 3.0.0을 받는다.

패키지는 모두 `com.atlassian.oai.validator.restassured` 다.

## Maven

```xml
<dependency>
  <groupId>com.atlassian.oai</groupId>
  <artifactId>openapi-request-validator-restassured</artifactId>
  <version>3.0.0</version>
  <scope>test</scope>
</dependency>
```

명세와 설정은 명령줄 `-D` 로 넘긴다. Surefire는 Maven 사용자 속성을 테스트 JVM에 넘긴다 (확인함). 환경 변수(`CONTRACT_SPEC` 등)는 포크된 JVM이 물려받으므로 Failsafe를 쓰는 저장소나 설정이 복잡한 저장소에서는 환경 변수가 가장 확실하다.

```bash
mvn -B verify -Dcontract.spec=src/test/resources/openapi.yaml -Dapi.baseUrl=http://localhost:8080
# 또는
CONTRACT_SPEC=src/test/resources/openapi.yaml CONTRACT_REQUIRED=true mvn -B verify -Dapi.baseUrl=...
```

## Gradle (Kotlin DSL)

Gradle은 명령줄 `-D` 를 테스트 JVM에 넘기지 않는다. 넘기는 설정을 넣는다.

```kotlin
dependencies {
    testImplementation(platform("org.junit:junit-bom:6.0.3"))
    testImplementation("org.junit.jupiter:junit-jupiter")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
    testImplementation("io.rest-assured:rest-assured:5.5.7")
    testImplementation("com.atlassian.oai:openapi-request-validator-restassured:3.0.0")
}

tasks.test {
    useJUnitPlatform()
    // -Dcontract.* 와 -Dapi.baseUrl 을 테스트 JVM으로 넘긴다
    System.getProperties().stringPropertyNames()
        .filter { it.startsWith("contract.") || it == "api.baseUrl" }
        .forEach { systemProperty(it, System.getProperty(it)) }
}
```

```bash
./gradlew test -Dcontract.spec=src/test/resources/openapi.yaml -Dapi.baseUrl=http://localhost:8080
```

Gradle 프로젝트에서는 호출 기록이 `build/contract-validation/interactions.tsv` 에 쌓인다 (`target/` 이 없고 `build/` 가 있을 때). 환경 변수는 Gradle에서도 그대로 전달된다.

## 확장 없이 직접 거는 최소 형태

팀이 JUnit 자동 감지를 쓰기 어렵다면 공통 설정 한 곳에 직접 건다. 기록과 `no-contract` 태그, 요청 WARN 기본값은 없어진다.

```java
import com.atlassian.oai.validator.OpenApiInteractionValidator;
import com.atlassian.oai.validator.report.LevelResolver;
import com.atlassian.oai.validator.report.ValidationReport;
import com.atlassian.oai.validator.restassured.OpenApiValidationFilter;

OpenApiInteractionValidator validator = OpenApiInteractionValidator
    .createFor("src/test/resources/openapi.yaml")          // 파일 경로, URL, 클래스패스 모두 됨
    .withLevelResolver(LevelResolver.create()
        .withLevel("validation.request", ValidationReport.Level.WARN)
        .withLevel("validation.request.path.missing", ValidationReport.Level.ERROR)
        .withLevel("validation.request.operation.notAllowed", ValidationReport.Level.ERROR)
        .build())
    .build();
RestAssured.filters(new OpenApiValidationFilter(validator));
```

테스트 하나에만 걸려면 `given().filter(new OpenApiValidationFilter(validator))`.

위반이면 `OpenApiValidationFilter.OpenApiValidationException` 이 나고, `getValidationReport()` 로 메시지 목록을 얻는다.

## 빌더 옵션

`OpenApiInteractionValidator.createFor(spec)` 다음에 붙인다.

| 메서드 | 쓰임 |
|---|---|
| `withLevelResolver(LevelResolver)` | 키별 수준. 확장의 `contract.requestLevel`, `contract.levels` 가 이걸로 만든다 |
| `withBasePathOverride(String)` | 서버가 `/api/v1` 같은 접두 경로 아래에 있는데 명세 `servers` 에 없을 때 |
| `withWhitelist(ValidationErrorsWhitelist)` | 특정 조건(경로, 메서드, 메시지)에서만 특정 오류를 무시. 수준보다 좁게 끌 수 있다 |
| `withAuthHeaderData(name, value)` | 보안 스킴 검사에 쓸 인증 헤더 |
| `withStrictOperationPathMatching()` | 경로 매칭을 엄격하게 (끝의 `/` 등) |

`createForSpecificationUrl(url)`, `createForInlineApiSpecification(text)` 로 만들 수도 있다.

수준 파일도 읽는다: 작업 디렉터리의 `.swagger-validator`, 클래스패스의 `swagger-validator.properties` (라이브러리 코드에서 확인. 이 스킬에서 따로 돌려 보지는 않음). 확장은 명령줄과 환경 변수 설정을 쓰므로 둘을 섞지 않는다.

## 자주 쓰는 수준 키

키는 계층이라 위 키의 수준이 아래 키에 적용된다 (`validation.request=WARN` 이 그 아래 전부에 적용되는 것을 확인함).

| 키 | 뜻 |
|---|---|
| `validation.request` | 요청 쪽 전체 |
| `validation.request.path.missing` | 명세에 없는 경로 |
| `validation.request.operation.notAllowed` | 경로는 있는데 메서드가 없음 |
| `validation.request.body.schema.<키워드>` | 요청 본문 스키마 (required, type 등) |
| `validation.request.parameter.query.missing` | 필수 쿼리 파라미터 누락 |
| `validation.request.security.missing` | 보안 스킴이 요구하는 인증 없음 |
| `validation.response.status.unknown` | 명세에 없는 응답 상태 코드 |
| `validation.response.body.missing` | 명세는 본문이 있다는데 응답이 비었음 |
| `validation.response.body.schema.required` | 응답 필수 필드 누락 |
| `validation.response.body.schema.type` | 응답 필드 타입 불일치 |
| `validation.response.body.schema.enum` | enum 밖의 값 |
| `validation.response.body.schema.additionalProperties` | 명세에 없는 응답 필드 (기본 ERROR) |
| `validation.response.contentType.notAllowed` | 명세에 없는 Content-Type |

수준은 `ERROR`, `WARN`, `INFO`, `IGNORE`. 확장에서는 `-Dcontract.levels=키=수준,키=수준`.

## 병렬 실행

호출 기록은 한 파일에 이어 쓴다. 한 JVM 안 병렬 테스트는 잠금으로 안전하다. 여러 포크(`forkCount>1`, Gradle `maxParallelForks`)는 같은 파일에 동시에 쓰므로 줄이 섞일 수 있다. 그럴 때는 포크마다 `contract.log` 를 다르게 주고 리포트에 `--log` 로 모두 넘긴다.
