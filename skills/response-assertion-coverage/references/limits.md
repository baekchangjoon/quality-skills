# response-assertion-coverage 한계

## 응답 필드

- 컨트롤러 반환 타입과 DTO 소스로 Jackson 기본 직렬화를 흉내 낸다. 커스텀 `JsonSerializer`, `@JsonView`, `@JsonFormat(shape=OBJECT)`, 전역 `PropertyNamingStrategy`(snake_case), `@JsonAnyGetter`, Kotlin 클래스는 반영하지 않는다. 이런 서비스는 `--openapi` 로 실제 스펙을 준다(springdoc이면 `/v3/api-docs` 를 저장).
- 외부 jar에 있는 DTO 타입은 펼치지 못해 필드 하나로 센다(`body_unknown`).
- 반환 타입이 `ResponseEntity<?>` 이고 본문을 지역 변수 여러 단계로 만들면 타입 추론이 실패할 수 있다(⚠).
- 같은 엔드포인트가 상황에 따라 다른 DTO를 돌려주면 첫 성공 `return` 만 본다.

## 단언

- 테스트 메서드 단위로 호출과 단언을 순서대로 읽는다. 도우미 메서드는 테스트 소스 안에서 3단계까지 펼친다. 외부 jar 도우미와 리플렉션은 못 본다.
- 경로를 런타임에 조립하면 `{*}` 로 맞춘다. 기본 경로가 다르면 `--prefix-map` 이 필요하다.
- 사용자 정의 Hamcrest matcher와 값을 돌려주는 도우미 호출은 value로 센다(값을 비교한다고 가정).
- 단언 경로가 스키마에 없으면 보고서의 "단언했지만 스키마에 없는 경로"에 남긴다. 스키마를 덜 읽었거나, 테스트가 없는 필드를 본 경우다.

## DB 확인

- 이름 기반 호출 그래프다. 이벤트·메시지로 다른 서비스가 쓰는 DB, 저장 프로시저, MyBatis XML 매퍼의 SQL은 엔티티를 모른다(`?`).
- 엔티티 필드와 응답 필드의 이름이 다르면(암호화 컬럼과 복호화된 응답, DTO에서 이름을 바꾼 필드) 다시 읽어도 확인으로 세지 않는다.
- 생성된 id(`@GeneratedValue`)는 바뀌는 필드에서 뺀다. 연관관계 필드는 컬럼명(`owner_id`)이 아니라 엔티티 필드명(`owner`, `pets`)으로 센다.
- 영속성 전이(cascade)로 저장되는 자식 엔티티는 setter가 보일 때만 센다.
