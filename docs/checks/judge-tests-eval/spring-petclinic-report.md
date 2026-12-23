# judge-tests 보고서

- 범위: 파일 2개, 프로필 `restassured-blackbox`, 모드 `judge`
- 실행 3회, 2회 이상 일치한 판정만 씀
- 지킴 21 · 지키지 않음 4 · 테스트로 고칠 수 없음 0 · 판단 못 함 0 · 반증됨 0 · 실행마다 다름 0 · 판정 빠짐 0 · 버린 항목 0

이 보고서는 권고다. 모델이 코드를 읽고 낸 판정이며, 인용한 줄이 실제로 있는지만 확인했다. "확인됨"은 에이전트가 결함을 넣어 돌려 봤다고 적은 것이다.

## 지키지 않음

### OwnerApiIT.listFilteredByLastNamePrefixIsCaseInsensitive

- 위치: `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:41`
- 종류: `claim-not-asserted` · 확신: `high` · 일치: 2/3 · 확인: 하지 않음
- 테스트가 말하는 것: lastName 접두로 거른 목록은 대소문자를 가리지 않는다
- 단언: `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:50` `.body("$", hasSize(1))`
- 통과하게 되는 결함: `src/main/java/org/springframework/samples/petclinic/owner/OwnerRestController.java:43` `.filter(owner -> owner.getLastName().toLowerCase().startsWith(lastName.toLowerCase()))` — startsWith를 equals로 바꿔 접두 검색을 전체 일치 검색으로 만든다
- 이유: 검색어가 성 전체를 소문자로 바꾼 값이라 전체 일치로도 같은 1건이 나온다. 대소문자 무시는 지키지만 접두 일치는 지키지 않는다
- 고치는 방법: 성의 앞부분만 소문자로 보내고 해당 id가 결과에 있는지 확인한다

### WebFlowIT.updateOwnerRedirectsAndPersists

- 위치: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:100`
- 종류: `write-not-read-back` · 확신: `high` · 일치: 3/3 · 확인: 하지 않음
- 테스트가 말하는 것: 소유자를 수정하면 리다이렉트하고 저장된다
- 단언: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:109` `web().get("/owners/{id}", id).then().statusCode(200);`
- 통과하게 되는 결함: `src/main/java/org/springframework/samples/petclinic/owner/OwnerController.java:156` `this.owners.save(owner);` — 수정 처리의 save 호출을 지운다
- 이유: 수정 요청의 302와 뒤의 GET 200만 확인하고 바뀐 값을 읽지 않는다
- 고치는 방법: city를 한 번만 새 값으로 보내고 상세 화면에 그 값이 있는지 확인한다

### WebFlowIT.createPetWithMissingFieldsShowsErrors

- 위치: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:162`
- 종류: `same-response-other-rule` · 확신: `high` · 일치: 2/3 · 확인: 하지 않음
- 테스트가 말하는 것: 필드가 빠진 반려동물 생성은 오류를 보여 준다
- 단언: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:169` `.body(containsString("required"));`
- 통과하게 되는 결함: `src/main/java/org/springframework/samples/petclinic/owner/PetValidator.java:52` `errors.rejectValue("birthDate", REQUIRED, REQUIRED);` — birthDate 필수 규칙을 지운다
- 이유: name, type, birthDate를 한꺼번에 비워 보낸다. 한 규칙을 지워도 다른 규칙의 오류 때문에 200과 required가 그대로 나온다
- 고치는 방법: 한 필드만 빠진 입력으로 나눠 각각 200과 오류 문구를 확인한다

### WebFlowIT.formatterParsesPetTypeFromName

- 위치: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:244`
- 종류: `claim-not-asserted` · 확신: `high` · 일치: 3/3 · 확인: 하지 않음
- 테스트가 말하는 것: PetType 변환기가 이름으로 종류를 해석한다
- 단언: `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:251` `.statusCode(org.hamcrest.Matchers.anyOf(org.hamcrest.Matchers.is(200), org.hamcrest.Matchers.is(400)));`
- 통과하게 되는 결함: `src/main/java/org/springframework/samples/petclinic/owner/PetTypeFormatter.java:55` `if (Objects.equals(type.getName(), text)) {` — 이름 비교가 항상 거짓이 되게 바꾼다
- 이유: 없는 종류 이름만 보내고 200 또는 400을 받는다. 어떤 이름도 해석하지 못해도 통과한다
- 고치는 방법: 있는 종류 이름(예: hamster)으로 등록하고 상세 화면에서 그 종류를 확인한다

## 지킴

| 테스트 | 위치 | 잡는 결함 | 비고 |
|---|---|---|---|
| OwnerApiIT.ownersRequireAuthentication | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:17` | /api/** 인증 요구를 빼면 익명 GET이 200이 되어 403 단언이 실패한다 |  |
| OwnerApiIT.createdOwnerCanBeReadBack | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:22` | 생성 처리에서 저장을 빼면 id가 없거나 다시 읽기가 실패한다 |  |
| OwnerApiIT.unknownOwnerIsNotFound | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:36` | 빈 결과의 notFound를 다른 응답으로 바꾸면 404 단언이 실패한다 |  |
| OwnerApiIT.listWithoutFilterIncludesSeededOwners | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:55` | 필터가 없을 때 빈 목록을 돌려주면 Franklin이 없어 실패한다 |  |
| OwnerApiIT.listWithEmptyFilterReturnsAll | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:60` | 빈 필터에 빈 목록을 돌려주면 Davis가 없어 실패한다 | 시드 항목 하나만 확인하므로 전체인지까지는 판별하지 않는다 |
| OwnerApiIT.updateChangesOwner | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:70` | 수정 처리에서 저장을 빼면 다시 읽은 city가 달라 실패한다 |  |
| OwnerApiIT.updateUnknownOwnerIsNotFound | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:87` | existsById 확인을 빼면 404가 아닌 응답이 나와 실패한다 |  |
| OwnerApiIT.createdOwnerGetsAnId | `src/test/java/org/springframework/samples/petclinic/blackbox/OwnerApiIT.java:96` | 저장을 빼면 응답의 id가 null이라 실패한다 |  |
| WebFlowIT.welcomeAndFindPagesRender | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:44` | 매핑을 빼거나 템플릿 렌더링이 깨지면 200 단언이 실패한다 | 'Find Owners'는 layout.html의 메뉴에도 있어 어느 화면인지 판별하지 못한다 |
| WebFlowIT.createOwnerRedirectsToDetails | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:52` | 저장이나 상세 화면 리다이렉트를 깨면 Location의 id 해석 또는 상세 화면의 성 확인이 실패한다 |  |
| WebFlowIT.createOwnerWithInvalidTelephoneShowsForm | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:60` | telephone의 @Pattern을 빼면 302가 되어 200 단언이 실패한다 |  |
| WebFlowIT.findByLastNameWithSingleMatchRedirects | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:73` | 단일 결과 분기를 빼면 302와 Location 단언이 실패한다 |  |
| WebFlowIT.findByUnknownLastNameStaysOnFindPage | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:85` | notFound 거절을 빼면 'has not been found'가 없어 실패한다 |  |
| WebFlowIT.findWithManyMatchesListsOwners | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:94` | 모델에 listOwners를 넣지 않으면 Franklin이 없어 실패한다 | 2쪽은 상태 코드만 보아 page 값이 무시되는 것은 판별하지 않는다 |
| WebFlowIT.updateOwnerWithInvalidDataShowsForm | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:113` | hasErrors 분기를 빼면 200 폼이 나오지 않아 실패한다 | 상태 코드만 보아 어떤 화면인지는 판별하지 않는다 |
| WebFlowIT.updateOwnerIgnoresIdSubmittedInForm | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:127` | id 바인딩 금지를 빼면 /edit로 리다이렉트되어 Location 단언이 실패한다 |  |
| WebFlowIT.petLifecycleThroughForms | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:139` | 저장을 빼면 상세 화면에 Fluffy가 없고, 중복 이름 규칙을 빼면 200 단언이 실패한다 |  |
| WebFlowIT.createPetWithFutureBirthDateIsRejected | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:173` | 미래 날짜 거절 규칙을 빼면 302가 되어 200 단언이 실패한다 |  |
| WebFlowIT.editPetAndBookVisit | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:185` | 수정이나 방문의 저장을 빼면 상세 화면에 Edited 또는 Checkup이 없어 실패한다 | 주석은 중복 이름 거절도 말하지만 그 요청은 보내지 않는다 |
| WebFlowIT.duplicateNameOnEditIsRejected | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:223` | 수정 처리의 중복 이름 규칙을 빼면 200과 'is already in use' 단언이 실패한다 |  |
| WebFlowIT.unknownOwnerPageIsAnError | `src/test/java/org/springframework/samples/petclinic/blackbox/WebFlowIT.java:239` | 예외 대신 빈 Owner로 화면을 그려 200을 돌려주면 400 이상 단언이 실패한다 | 404와 500을 구분하지 않는다. 빈 Owner 렌더링이 200이 되는 것은 템플릿 동작 추론이다 |
