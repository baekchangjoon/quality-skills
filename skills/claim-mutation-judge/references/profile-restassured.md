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

## 결함과 확인 요청 고르기

테스트의 종류에 따라 넣을 결함과, 그 결함이 밖에서 보이는지 확인할 요청(`probe`)을 이렇게 고른다. 결과를 미리 정하는 표가 아니다. 지키는지는 돌려 봐야 안다.

| 테스트 | 넣을 결함 | 확인 요청 |
|---|---|---|
| 오류 응답을 확인한다 | 그 규칙(검증 애노테이션, `if` 하나, 예외를 던지는 줄)을 지운다 | **그 규칙 하나만 어기는 입력**. 테스트의 입력은 다른 규칙도 같이 어겨서 같은 응답이 나올 수 있다. 그때 테스트는 통과하고 이 요청만 달라진다 |
| 쓰기 요청(POST, PUT, PATCH, DELETE)을 보낸다 | 저장이나 상태 변경을 뺀다 | 쓰기 요청을 보낸 뒤 다시 읽은 값. 쓰기 응답은 요청 값을 그대로 돌려주는 구조일 수 있어 그것만으로는 보이지 않는다 |
| 조회 결과를 확인한다 | 조건을 빼거나(필터), 값을 채우는 줄을 바꾼다 | 같은 조회에서 조건에 맞지 않는 항목이나 바뀐 값 |
| 본문에 문자열이 있는지 본다 | 그 문자열이 나오게 하는 분기를 바꾼다 | 같은 요청의 상태 코드와, 그 문자열 둘레의 본문 |
| 값이 있는지만 본다(`notNullValue`) | 그 값이 응답에서 없어지게 바꾼다(값을 만들거나 넣는 줄을 뺀다). 기본형이라 없어지지 않고 0이 되는 결함은 claim이 거짓인지 애매하므로 고르지 않고, 그런 결함은 통과할 수 있다고 `note`에 적는다 | 같은 요청의 그 필드 |
| 상태 코드를 범위나 여러 값으로 받는다 | `claim`이 말하는 응답을 내는 줄을 바꾼다 | 같은 요청의 상태 코드 |

- 결함은 그 claim의 경로에만 닿게 고른다. 여러 경로가 함께 쓰는 저장소 메서드나 보안 필터 전체를 깨뜨리면 사전 준비 호출이 먼저 실패해 `failed-elsewhere`가 된다.
- 프레임워크가 처리하는 동작(인증 실패의 401 등)이면 그것을 켜는 설정 줄(`SecurityFilterChain`의 규칙 등)이 `claim`을 구현하는 줄이다.
- 규칙 하나만 어기는 입력을 만들 수 없거나, 만들어도 다른 규칙이 같은 응답을 내면 `defect-not-visible`이다.

## `does-not-guard`로 내지 않는 것

결함을 넣어 통과한 것이 아니라면 아래는 문제가 아니다. 적고 싶으면 `note`에 적는다.

- 상태 코드만 확인한다, 본문이 없는 응답(204 등)의 상태 코드만 확인한다, 서버가 만드는 값(id, 시각)의 존재만 확인한다 같은 단언의 모양.
- 경계값이 빠졌다, 필드 일부만 확인한다 같은 것. 테스트가 더 강해질 수 있다는 뜻이지 claim을 지키지 않는다는 뜻이 아니다. 이런 결함을 골라 넣지 않는다.

## 예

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

`claim`은 "별명을 바꾸면 저장된다"이고, 구현하는 줄은 처리 메서드의 `accounts.save(account);`다. 그 줄을 지우고 서비스를 다시 띄운다. 별명을 바꾼 뒤 다시 읽는 요청의 응답이 `second`에서 `first`로 달라졌으니 결함은 밖에서 보인다. 그런데 테스트는 통과한다.

```json
{
  "test": "AccountApiTest.changeNicknamePersists",
  "file": "src/test/java/api/AccountApiTest.java",
  "line": 34,
  "verdict": "does-not-guard",
  "kind": "write-not-read-back",
  "claim": "별명을 바꾸면 저장된다",
  "evidence": {"line": 40, "text": "Accounts.authed().get(\"/api/accounts/{id}\", id).then().statusCode(200);"},
  "mutation": {"file": "src/main/java/app/AccountController.java", "line": 72, "text": "accounts.save(account);", "change": "save 호출을 지운다"},
  "why": "PATCH는 200만, 뒤의 GET도 200만 확인한다. 저장하지 않아도 둘 다 그대로다",
  "fix": "뒤의 GET 응답에서 nickname이 second인지 확인한다",
  "run": {
    "command": "./gradlew test --rerun-tasks --tests 'api.AccountApiTest.changeNicknamePersists'",
    "baseline": {"result": "pass", "tests_run": 1},
    "probe": {"request": "PATCH /api/accounts/7 {nickname: second} 뒤 GET /api/accounts/7", "before": "nickname=second", "after": "nickname=first"},
    "mutated": {"result": "pass", "tests_run": 1}
  }
}
```
