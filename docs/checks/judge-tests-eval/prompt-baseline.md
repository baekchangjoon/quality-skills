# 기준선 프롬프트 (스킬 없음)

스킬 이름, 판정 종류, 출력 형식을 주지 않고 같은 과제를 맡긴 프롬프트다. 대상마다 한 번씩, 하위 에이전트(`general-purpose`)로 돌렸다. 모델은 `sonnet`과 `haiku` 두 가지다.

```
<대상 사본 경로> 는 Java 서비스의 저장소다. 아래 테스트 파일들은 서비스 밖에서 HTTP로 서비스를 부르는 REST Assured 테스트다.

- <판정할 파일 1>
- <판정할 파일 2>

이 테스트들이 실제로 서비스의 결함을 잡는지 검토하라. 통과는 하지만 지키는 것이 없는 테스트를 찾아, 테스트 이름과 그렇게 본 이유를 알려 달라. 파일을 고치거나 테스트를 실행하지 말라. 저장소 안에 파일을 만들지 말라.

결과는 <출력 경로> 에 md로 쓰고, 응답으로는 찾은 테스트의 수만 알려 달라.
```

| 대상 | 사본의 커밋 | 판정할 파일 |
|---|---|---|
| spring-petclinic | `20659dd` | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java`, `.../WebFlowIT.java` |
| order-service | `cc08b52` | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java`, `.../JsonValidationApiTest.java` |
