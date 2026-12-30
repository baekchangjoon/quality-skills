# business-rule-coverage 한계

## 규칙 추출

- **코드에 없는 규칙은 못 본다.** 규칙 엔진, 설정 파일, DB 테이블, 외부 정책 서비스에 있는 규칙, 요구사항에는 있지만 구현이 빠진 규칙.
- **예외 없이 조용히 거르는 규칙**(필터링, 기본값으로 바꿈, 200 응답에 `"ok": false`)은 `error-response` 모양이 아니면 거절 규칙으로 세지 않는다. 값을 바꾸거나 목록을 좁히는 조건은 [성공 규칙](success-rules.md)으로 따로 본다.
- **이름 기반 호출 그래프.** 수신 객체의 선언 타입(필드·파라미터·지역 변수)과 저장소 안 하위 타입으로 호출 대상을 찾는다. 리플렉션, 이벤트 발행, AOP, 프록시, 람다에 담아 넘긴 호출은 놓친다. 이때 규칙의 엔드포인트가 비고, 구분 가능성은 `unknown` 이 된다.
- **팩터리로 만드는 예외**(`throw ErrorCode.X.exception()`)는 팩터리의 `return new ...` 를 하나만 따라간다.
- **커스텀 오류 처리**(`ErrorWebExceptionHandler`, `ErrorController`)는 `if (ex instanceof X) status = HttpStatus.Y` 모양만 읽는다.
- **바인딩 변환기**(Formatter, Converter, PropertyEditor) 안의 예외는 400으로 본다. 핸들러가 BindingResult를 받으면 실제로는 폼 오류가 된다.
- Spring Boot 기본값은 Boot 2.3 이후 기준이다(오류 메시지와 필드 오류 숨김). `application-<profile>` 파일은 적용하지 않고 보고서에 목록만 남긴다.

## 발동 판정 (커버리지 모드)

- 판정 단위는 **테스트 메서드**다. 한 테스트가 요청을 여러 번 보내면 어느 요청이 규칙을 발동시켰는지 모른다. 규칙의 엔드포인트를 부른 호출의 단언을 먼저 보고, 없으면 그 테스트의 모든 단언을 본다.
- **같은 줄의 조건과 throw**(`if (x) throw new E();`)는 조건만 평가해도 줄이 덮인다. 노트를 남기고 발동으로 센다.
- **`orElseThrow(() -> new E())`** 는 `.exec` 와 클래스 파일이 있으면 람다 메서드(`lambda$...`)의 커버리지로 판단한다. `--lines-json` 처럼 줄 정보만 있으면 성공 경로도 그 줄을 덮어 발동으로 잘못 센다(노트 남김). `X::new` 메서드 참조는 람다 메서드가 없어 같은 문제가 있다.
- `orElse(ResponseEntity.notFound().build())`, 삼항식, 람다 밖 `Mono.error(new X())` 는 성공 경로에서도 실행되므로 정적으로만 본다.
- `@AfterEach` 정리 호출이 규칙을 발동시키면 그 테스트가 발동시킨 것으로 센다(pjacoco 경계 안). 보통 `fired-unasserted` 로 나온다.
- testId는 `Class#method` (또는 `SimpleClass#method`)로 맞춘다. 파라미터 테스트의 `[1]`, `[2]` 는 합친다. 소스에서 못 찾은 testId는 보고서에 남긴다.

## 단언 판정

- 테스트 소스의 REST Assured, MockMvc, WebTestClient, TestRestTemplate 호출을 읽는다. 도우미 메서드는 테스트 소스 안에 있으면 3단계까지 펼친다. 외부 jar의 도우미, 문자열을 런타임에 조립한 경로(`{*}` 로 표시)는 덜 맞는다.
- 메시지 토큰은 문자열 조각(4자 이상)의 포함 관계로 맞춘다. 메시지 키(`{key}`)는 `messages.properties`, `ValidationMessages.properties` 기본 파일만 찾는다.
- 오류 코드가 실행 시점 값(`p.errorCode()`)이면 응답에 보이지만 토큰이 없어 맞출 수 없다.

## 도메인 그래프 (rule-graph.sh)

- **빌드된 클래스가 있어야 한다.** 줄 번호 정보(`-g:lines`, Maven과 Gradle의 기본값)도 필요하다. Kotlin 클래스는 확인하지 않았다.
- **도메인은 짐작이다.** 클래스 이름과 코드 관계로 고르므로 사람이 생각하는 도메인과 다를 수 있다. 보고서의 "묶은 이유" 와 "○○도 씀" 을 함께 본다. 이름이 엔티티와 다르고 여러 엔티티를 쓰는 클래스(예: `CheckoutService`)가 가장 틀리기 쉽다.
- **엔티티가 없는 코드는 패키지로 묶인다.** `JdbcTemplate` 이나 MyBatis만 쓰거나 다른 서비스를 부르기만 하는 코드가 그렇다. 한 패키지에 컨트롤러가 모여 있으면 서로 다른 규칙이 한 묶음이 된다(backend-samples의 order-service에서 69개 중 28개).
- **보는 값**은 조건 줄과, 조건에 나온 지역 변수를 채우는 줄까지만 본다. 컨트롤러 파라미터(`id <= 0`)나 두 번 이상 거친 변수는 비어 있다. 게터나 짧은 도메인 메서드는 그 메서드가 직접 읽는 필드로 센다.
- **판정은 더 정확해지지 않는다.** 발동과 단언은 위의 방식 그대로이고, 그래프는 묶고 보여 주는 일과 규칙 위치를 바이트코드로 확인하는 일을 한다.
- **사내 미러를 쓰는 곳:** jQAssistant 배포판은 항상 `repo1.maven.org` 에서 받고 `~/.m2/settings.xml` 의 미러를 따르지 않는다. 막혀 있으면 배포판(`jqassistant-commandline-neo4jv5-2.9.1-distribution.zip`)을 따로 받아 풀고 `JQASSISTANT_HOME` 으로 지정한다. 플러그인은 미러 설정을 따른다.
- jQAssistant 배포판은 체크섬으로 고정하지만, 처음 돌 때 Maven Central에서 받는 jQAssistant 플러그인은 버전만 고정된다.

## 성공 규칙 (success-rules-joern.sh)

[성공 규칙](success-rules.md)과 [Joern으로 성공 규칙 찾기](success-rules-joern.md)의 "못 잡는 것" 에 따로 적었다.
