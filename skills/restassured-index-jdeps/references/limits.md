# restassured-index-jdeps 한계

## 빌드가 필요하다

- 대상 저장소의 테스트가 컴파일돼야 한다. 10개 저장소 중 7개만 이 환경에서 빌드됐다. 실패 3개는 모두 이 머신에 없는 JDK를 요구했다 (Maven `release 23` 1개, Gradle 툴체인 23 1개, 툴체인 17 1개). CI에서는 `setup-java` 로 맞는 JDK를 깔면 된다.
- 빌드는 저장소당 30초~2분 반 걸렸다 (의존성 캐시 없을 때). 소스 도구는 1초 안팎.
- Maven Central이 요청 제한(429)을 걸면 Gradle 빌드가 실패할 수 있다. CI에서는 의존성 캐시를 켠다.
- 클래스가 소스보다 오래됐으면(`stale_sources`) 다시 빌드한다. 오래된 클래스로 만든 목록은 틀릴 수 있다.

## 빌드에 없는 소스는 못 본다

- 빌드 설정에 없는 폴더의 테스트(예: `graphrag-blackbox/generated-tests`)는 클래스가 없어 빠진다. 10개 저장소에서 이런 파일이 27개였고 index.json `sources_without_classes` 에 적힌다. restassured-index-source 로 보완한다.

## 클래스 단위다

- 파일 안 어느 메서드가 REST Assured를 쓰는지는 모른다. 대상 파일 판정에는 충분하다.
- 컴파일러가 인라인한 상수(`static final String`)는 의존으로 남지 않는다. 리플렉션·`Class.forName` 도 마찬가지다.
- 어노테이션에만 쓰인 타입도 의존으로 잡힐 수 있다 (`-filter:none` 이라 같은 패키지도 포함).

## 단언 헬퍼 (javap)

- 바이트코드에서는 "파라미터를 읽는다" 와 "단언을 부른다" 를 따로 본다. 둘이 같은 값인지는 모른다. 그래서 파라미터를 URL에 쓰고 다른 값을 단언하는 메서드도 헬퍼로 잡힐 수 있다. `fail()` 은 단언으로 치지 않는다 (폴링 대기 메서드 오탐 때문).
- 람다 본문(`lambda$...`)은 따로 보지 않는다.
- 외부 jar 클래스는 읽지 않는다. 외부 헬퍼는 이름을 helpers.txt에 직접 더한다.
- 이름으로 끄므로, 같은 이름의 다른 메서드를 부르는 테스트에서도 `ra-status-only` 가 꺼진다.

## 정확도 참고

- 빌드된 7개 저장소에서 손으로 쓴 테스트에 대한 대상 목록은 restassured-index-source 와 완전히 같았다 (petclinic 9개, blackbox-tests 7개 등).
