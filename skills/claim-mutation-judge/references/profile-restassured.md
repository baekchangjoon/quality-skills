# 프로필: REST Assured 블랙박스 API 테스트 (`restassured-blackbox`)

서비스 밖에서 HTTP로 서비스를 부르는 Java REST Assured 테스트에 쓴다. 테스트 파일이 `io.restassured`를 import하지 않아도, 부르는 도우미(`ApiSupport.authed()`, 부모 클래스의 `api()` 등)가 REST Assured의 요청을 돌려주면 이 프로필이다. REST Assured에 닿지 않는 단위 테스트는 이 프로필이 아니다.

## 제품 코드 찾기

테스트가 보내는 요청의 메서드와 경로에서 시작한다.

- **처리 메서드**: `@GetMapping`, `@PostMapping`, `@RequestMapping` 등의 경로를 저장소에서 찾는다. 클래스의 `@RequestMapping` 접두와 메서드의 경로를 합쳐 본다. 같은 경로에 JSON 처리(`@RestController`)와 화면 처리(`@Controller`)가 따로 있을 수 있으니, 테스트가 보내는 `Content-Type`과 경로로 가른다.
- **처리 메서드 밖에서 응답을 정하는 것**: 요청 객체의 검증 애노테이션(`@NotBlank`, `@Min`, `@Pattern`), 예외 처리기(`@ControllerAdvice`, `@ExceptionHandler`), 보안 설정(필터, `SecurityFilterChain`), 형 변환기(`Formatter`, `Converter`), 처리 메서드가 부르는 서비스와 저장소.
- **응답 본문에 무엇이 나가는지**: 오류 사유를 본문에 싣는지는 설정(`server.error.include-message` 등)과 예외 처리기에 달려 있다. 싣지 않으면 테스트는 사유로 규칙을 구분할 수 없다.

## 단언 모으기

- `.then()` 뒤의 `statusCode`, `body`, `header`, `contentType`과, `extract()` 뒤의 `assertThat`/`assertEquals`.
- 도우미가 `ValidatableResponse`나 `Response`를 돌려주면(`create(body).statusCode(422)`) 도우미 안의 요청과 테스트 쪽의 단언을 이어서 본다.
- 도우미 안의 단언(`.then().statusCode(201).extract()`)도 그 테스트가 실행하는 단언이다.
- 테스트가 DB를 직접 읽거나 외부 호출 대역(WireMock의 `verify`)을 확인하면 그것도 단언이다.

## 확인할 것

테스트의 종류에 따라 아래를 본다. 모두 "그 줄이 깨져도 이 테스트의 입력으로 통과하는가"를 묻는 다른 방법이다.

| 테스트 | 묻는 것 |
|---|---|
| 오류 응답을 확인한다 | 그 규칙을 지워도, 이 입력이 다른 규칙에 걸려 같은 응답이 나오는가. 나오면 그 규칙을 지키지 않는다. 입력이 그 규칙 하나만 어기면 상태 코드만 봐도 지킨다 |
| 쓰기 요청(POST, PUT, PATCH, DELETE)을 보낸다 | 저장을 빼도 통과하는가. 쓰기 응답이 요청 값을 그대로 돌려주는 구조면 응답만 봐서는 저장을 지키지 못한다. 다시 읽기나 DB 조회로 값을 확인하는지 본다 |
| 본문에 문자열이 있는지 본다 | 그 문자열이 반대 경우(오류가 없을 때, 다른 분기)의 응답에도 나오는가. 나오면 그 단언은 판별하지 못한다. 다른 단언(상태 코드 등)이 판별하는지 이어서 본다 |
| 값이 있는지만 본다(`notNullValue`) | 그 값이 생기는 줄(저장, 생성)이 깨지면 값이 없어지는가. 없어지면 지킨다 |
| 상태 코드를 범위나 여러 값으로 받는다 | 받아들이는 값 가운데 `claim`이 깨졌을 때 나오는 응답이 들어 있는가 |

밖에서 구분할 수 없는 규칙인지 볼 때: 그 규칙만 어기는 입력을 만들 수 있는지 먼저 본다. 만들 수 있으면 결함 후보를 고르고(그 입력이 고치는 방법이다), 어떤 입력도 다른 규칙에 먼저 걸리거나 같이 걸려 응답에서 사유를 구분할 수 없으면 후보 없이 `reason`을 `defect-not-visible`로 내며 그 줄과 이유를 적는다. 읽어서는 "어떤 입력으로도 안 보인다"를 증명할 수 없으므로 의심이 있으면 후보로 고르고 돌려서 정한다.

## 지적하지 않는 것

- 상태 코드만 확인하지만 입력이 그 규칙 하나만 어기는 오류 테스트.
- 본문이 없는 응답(204 등)의 상태 코드 확인.
- 사전 준비를 위한 호출의 상태 코드 확인(도우미의 `createOwner` 안의 201 등).
- 서버가 만드는 값(id, 시각)의 존재 확인. 그 값이 생기는지를 말하는 테스트이거나, 같은 테스트가 다른 필드의 값을 함께 확인할 때.
- 경계값이 빠졌다, 필드 일부만 확인한다 같은 것. 테스트가 더 강해질 수 있다는 뜻이지 지키지 않는다는 뜻이 아니다. 적고 싶으면 결함 후보의 `note`에 적는다.

## 판정의 예

쓰기 뒤에 다시 읽지만 값을 보지 않는 테스트다.

```java
@Test
@DisplayName("별명을 바꾸면 저장된다")
void changeNicknamePersists() {
    long id = Accounts.create("first");
    Accounts.authed().body("{\"nickname\":\"second\"}")
        .patch("/api/accounts/{id}", id)
        .then()
        .statusCode(200);
    Accounts.authed().get("/api/accounts/{id}", id).then().statusCode(200);
}
```

처리 메서드가 `accounts.save(account);` 뒤에 200을 돌려준다면, 저장을 지워도 PATCH는 200이고 뒤의 GET도 200이다. 이름은 저장된다고 말하지만 저장을 확인하는 단언이 없다.

```json
{
  "test": "AccountApiTest.changeNicknamePersists",
  "file": "src/test/java/api/AccountApiTest.java",
  "line": 34,
  "claim": "별명을 바꾸면 저장된다",
  "defects": [
    {
      "defect": "save 호출을 지운다",
      "product": {"file": "src/main/java/app/AccountController.java", "line": 72, "text": "accounts.save(account);"},
      "mutated": "(삭제)",
      "expect": "pass",
      "assertion": {"line": 40, "text": "Accounts.authed().get(\"/api/accounts/{id}\", id).then().statusCode(200);"},
      "kind": "write-not-read-back",
      "why": "PATCH는 200만, 뒤의 GET도 200만 확인한다. 저장하지 않아도 둘 다 그대로다",
      "fix": "뒤의 GET 응답에서 nickname이 second인지 확인한다"
    }
  ]
}
```
