# REST Assured 테스트 리뷰: spring-petclinic blackbox (OwnerApiIT, WebFlowIT)

## 방법과 한계

- 대상: `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java` (9개), `WebFlowIT.java` (16개). 합계 25개.
- 정적 검토만 했다. 테스트를 실행하지 않았고, 대상 파일을 고치지 않았으며, 저장소 안에 파일을 만들지 않았다.
- 따라서 "통과한다"는 것은 확인하지 않았다. 아래 판단은 "통과한다고 가정했을 때 결함을 잡는가"를 코드로 따진 결과다.
- 근거로 읽은 코드: `OwnerRestController`, `OwnerController`, `PetController`, `PetValidator`, `PetTypeFormatter`, `OwnerRepository`, `SecurityConfig`, `Owner`/`Person`, `messages.properties`, `createOrUpdateOwnerForm`/`inputField` 템플릿, `data.sql`, `BlackboxSupport`, `OwnerSupport`.
- 명세(OpenAPI)는 읽지 않았다. 기대값은 컨트롤러 코드 기준이다.
- "추측"이라고 적은 항목은 실행으로 확인하지 않은 것이다.

## 요약

- 지키는 것이 없는 테스트: **3개** (A 항목)
- 약한 테스트 (일부만 지킴): **9개** (B 항목)
- 나머지 13개는 실제 동작을 단언한다 (아래 "지키는 것을 확인한 테스트").

## A. 지키는 것이 없는 테스트

### A1. `WebFlowIT.formatterParsesPetTypeFromName` (WebFlowIT.java 243-252)

- 단언: 상태가 200 또는 400 중 하나면 통과.
- 이유: 두 결과 중 무엇이 나와도 통과한다. 이름은 "타입 파싱"을 검증한다고 하지만, 파싱 결과(펫 타입이 무엇으로 저장됐는지)를 어디에서도 확인하지 않는다.
- 코드 근거: `PetTypeFormatter.parse`는 알 수 없는 이름에 `ParseException`을 던진다. 바인딩 오류가 나면 폼이 다시 그려져 200이 된다. 400 분기는 이 코드 경로에서 나오지 않는다 (추측 아님: 400을 만드는 코드가 없다).
- 결과: 포매터가 유효한 타입("cat")을 잘못 파싱해도 이 테스트는 잡지 못한다.
- 보강 방향: 유효 타입으로 저장한 뒤 상세 화면이나 API에서 타입 이름을 확인한다. 무효 타입은 200과 오류 메시지 "is required"가 아니라 타입 오류 문구를 확인한다.

### A2. `WebFlowIT.updateOwnerRedirectsAndPersists` (WebFlowIT.java 99-110)

- 이름은 "persists"(저장되는지)인데, 실제 단언은 POST 응답 302 하나와 상세 페이지 200 하나뿐이다.
- 상세 페이지는 어떤 주인이든 200을 돌려준다. "Elsewhere"가 저장됐는지 확인하지 않는다. 수정이 아무것도 바꾸지 않아도 통과한다.
- 추가 의심 (추측, 실행 안 함): `ownerForm(lastName)`이 이미 `city=Webtown`을 넣은 뒤, 같은 테스트에서 `formParam("city", "Elsewhere")`를 또 추가한다. RestAssured가 같은 이름의 파라미터를 누적한다면 `city`가 두 번 전송된다. Spring 바인딩 결과가 "Webtown,Elsewhere" 같은 값이 될 수 있어, 테스트가 보내려던 값이 실제로 가지 않을 수 있다.
- 보강 방향: 수정 후 상세 페이지 또는 REST GET으로 `city`가 "Elsewhere"인지 확인한다. 중복 파라미터를 없앤다 (`ownerForm`에 값을 덮어쓰는 방식이 없다면 폼 본문을 직접 만든다).

### A3. `WebFlowIT.unknownOwnerPageIsAnError` (WebFlowIT.java 238-241)

- 단언: `statusCode(>= 400)`. 404도 통과하고 500도 통과한다.
- 코드 근거: `OwnerController.showOwner`는 없는 id에 `IllegalArgumentException`을 던진다. `src/main`에는 이 예외를 처리하는 `@ControllerAdvice`나 `@ResponseStatus`가 owner 쪽에 없다 (grep 확인). 따라서 500이 나올 가능성이 높다 (추측, 실행 안 함).
- 결과: 서버 오류(500)를 정상 결과로 통과시킨다. 같은 저장소의 REST `GET /api/owners/{id}`는 404를 돌려주고 `OwnerApiIT.unknownOwnerIsNotFound`가 이를 잡는다. HTML 경로와 REST 경로의 불일치가 테스트에서 보이지 않는다.
- 보강 방향: `statusCode(404)`로 좁힌다. 실제 응답이 500이면 테스트를 고치는 것이 아니라 프로덕션 결함으로 보고한다 (테스트는 현재 그 결함을 "정상"으로 숨기고 있다).

## B. 약한 테스트 (일부만 지킴)

| 테스트 | 줄 | 약한 이유 |
|---|---|---|
| `OwnerApiIT.listWithoutFilterIncludesSeededOwners` | 55-57 | `hasItem("Franklin")`만 확인. 필터가 없을 때 전체가 나오는지는 보지 않고, 시드 데이터에 기대고 있다. |
| `OwnerApiIT.listWithEmptyFilterReturnsAll` | 60-67 | 빈 필터와 필터 없음은 응답이 같다. 앞 테스트와 중복이며, 시드 데이터 "Davis"에 기댄다. |
| `OwnerApiIT.createdOwnerGetsAnId` | 96-103 | `id notNullValue()`만 단언한다. 보낸 값이 돌아오는지 보지 않는다. `OwnerSupport.createOwner`가 이미 201을 확인하므로 이 테스트의 고유 가치는 "요청 본문 에코"뿐인데 그것도 없다. |
| `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm` | 59-70 | `containsString("Telephone")`은 무의미하다. `createOrUpdateOwnerForm`은 항상 `#{telephone}` 라벨("Telephone")을 그리므로 본문에 항상 있다. 상태 200(302 아님)이 거부를 지키지만, 메시지 "Telephone must be a 10-digit number"는 확인하지 않는다. |
| `WebFlowIT.findWithManyMatchesListsOwners` | 93-97 | 두 번째 요청(`page=2`)은 상태 200만 본다. 페이지 파라미터가 무시돼도 통과한다. 1페이지에 Franklin이 있는지는 정렬 없는 페이징에 기댄다 (추측). |
| `WebFlowIT.welcomeAndFindPagesRender` | 43-49 | 대부분 상태 200만 본다. 페이지가 500으로 죽지 않는지만 보는 스모크 테스트다. 이름에 비해 검증 범위가 좁다. |
| `WebFlowIT.updateOwnerWithInvalidDataShowsForm` | 112-124 | 200만 본다. 검증이 사라지면 302가 되어 잡히긴 하지만, 어떤 오류가 표시됐는지는 보지 않는다. |
| `WebFlowIT.createPetWithFutureBirthDateIsRejected` | 172-182 | 200만 본다. 거부 메시지("invalid date")와 "펫이 저장되지 않았다"는 확인하지 않는다. |
| `WebFlowIT.editPetAndBookVisit` | 184-220 | 정상 흐름("Edited", "Checkup" 확인)은 실제로 검증한다. 하지만 미래 날짜 수정과 빈 설명 방문 등록은 200만 보고, 값이 반영되지 않았는지는 보지 않는다. |

## 지키는 것을 확인한 테스트 (근거 있음)

- `OwnerApiIT.ownersRequireAuthentication`: `SecurityConfig`의 `/api/**` authenticated 규칙과 일치. 익명 요청이 403.
- `OwnerApiIT.createdOwnerCanBeReadBack`: 생성 후 조회로 필드 세 개를 확인한다.
- `OwnerApiIT.unknownOwnerIsNotFound`: REST 404 (`ResponseEntity.notFound()`)와 일치.
- `OwnerApiIT.listFilteredByLastNamePrefixIsCaseInsensitive`: 대소문자 무시 prefix 필터(`toLowerCase().startsWith`)와 일치. 개수 1도 확인.
- `OwnerApiIT.updateChangesOwner`: PUT 응답과 이어지는 GET 둘 다 `city` 변경을 확인.
- `OwnerApiIT.updateUnknownOwnerIsNotFound`: `existsById` 실패 시 404와 일치.
- `WebFlowIT.createOwnerRedirectsToDetails`: 302 후 상세 페이지에 성씨가 나타남.
- `WebFlowIT.findByLastNameWithSingleMatchRedirects`: 결과 1개일 때 상세로 리다이렉트 (`getTotalElements() == 1`).
- `WebFlowIT.findByUnknownLastNameStaysOnFindPage`: `notFound` 메시지 키가 "has not been found"로 해석되고, `findOwners.html`의 `#fields.allErrors()`로 출력됨.
- `WebFlowIT.updateOwnerIgnoresIdSubmittedInForm`: `setDisallowedFields("id")`로 폼 id가 무시되고, Location이 `/owners/{id}`로 끝남. 불일치였다면 `/edit`로 가므로 이 단언은 실제로 구분한다.
- `WebFlowIT.createPetWithMissingFieldsShowsErrors`: `PetValidator`의 필수 오류가 "is required"로 출력됨. "required" 문자열은 generic하지만 실제 오류에서 나온다.
- `WebFlowIT.duplicateNameOnEditIsRejected`: `PetController`의 중복 이름 검사와 일치 ("is already in use").
- `WebFlowIT.petLifecycleThroughForms`: 추가 302, 상세에 "Fluffy", 중복 이름 200 + "is already in use". 모두 코드와 일치.

## 빠진 테스트 (관찰)

- 인증 실패 변형이 없다. `OwnerApiIT`의 인증 테스트는 토큰 없는 익명 요청 하나뿐이다. 잘못된 토큰, 만료된 토큰은 확인하지 않는다.
- REST `POST /api/owners`에는 검증이 없다. `OwnerRestController.createOwner`의 `@RequestBody Owner`에 `@Valid`가 없어서 `Owner`의 `@NotBlank`가 적용되지 않는다 (코드 확인). 필수 필드가 빠진 요청이 저장될 수 있다. 테스트가 없어서 드러나지 않는 프로덕션 결함 가능성이다. 테스트가 아니라 코드 문제이므로 보고만 한다.
- 명세(OpenAPI)와 대조하지 않았다.

## 먼저 볼 것 (보안·환경)

- 이 두 파일에는 보안 위험 항목이 없다 (URL은 시스템 프로퍼티, 기본값 localhost. 공유·운영 도메인 없음).
- 같은 패키지의 `BlackboxSupport.java`에 테스트 계정 자격증명이 코드에 하드코딩되어 있다. 값은 이 보고서에 옮기지 않았다. 테스트 전용이라 위험은 낮지만, 환경 변수나 테스트 설정으로 옮기는 것이 맞다. 이 파일은 범위 밖이다.

## 실행 대신 하지 않은 것

- 테스트 실행, 통과/실패 수, 무작위 순서 재실행 결과 확인: 하지 않았다 (요청에 따름).
- 결함 주입으로 단언이 실제로 실패하는지 확인: 하지 않았다. A 항목과 B 항목은 모두 코드 읽기로 판단했다.
