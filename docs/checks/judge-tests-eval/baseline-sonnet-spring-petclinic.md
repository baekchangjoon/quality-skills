# REST Assured 테스트 검토: OwnerApiIT, WebFlowIT

검토 방식: 테스트 코드와 서비스 코드를 읽어 판단했다. 테스트를 실행하거나 결함을 주입해 확인하지 않았으므로, 아래의 "통과한다"는 모두 코드에 근거한 추론이다.

판정 기준: 이름이 말하는 동작이 깨져도 통과하는 테스트.

## 지키는 것이 없는 테스트: 2개

### 1. `WebFlowIT.updateOwnerRedirectsAndPersists` (100~110행)

이름은 "리다이렉트하고 저장한다"이지만 저장 여부와 리다이렉트 대상을 모두 확인하지 않는다.

- POST 뒤의 `GET /owners/{id}`는 상태 200만 본다. 본문의 `city`를 확인하지 않는다.
- `OwnerController.processUpdateOwnerForm`에서 `owners.save(owner)`를 지워도 302와 200이 그대로라 통과한다.
- POST는 상태 302만 보고 `Location`을 보지 않는다. ID 불일치 분기(`redirect:/owners/{ownerId}/edit`)도 302이므로, 수정이 거부되어도 통과한다.
- `ownerForm(lastName)`이 이미 `city=Webtown`을 넣은 뒤 `formParam("city", "Elsewhere")`를 더한다. `city`가 두 값으로 전송되어 `Webtown,Elsewhere`로 바인딩될 가능성이 크다(실행 확인 안 함). 본문 확인을 추가할 때는 이 부분도 고쳐야 한다.

### 2. `WebFlowIT.formatterParsesPetTypeFromName` (244~252행)

이름은 "펫 타입 이름을 파싱한다"이지만 파싱에 성공하는 경우가 없다.

- 입력이 `type=nonexistent` 하나뿐이다. `PetTypeFormatter.parse`가 모든 입력에 `ParseException`을 던지도록 깨져도 통과한다.
- `parse`가 예외 대신 `null`을 반환해도 `PetValidator`의 필수 검사 때문에 200이라 통과한다.
- 200과 400을 모두 허용하고, 오류 메시지나 펫이 저장되지 않았는지를 확인하지 않는다.
- 남는 보호는 "알 수 없는 타입이 302로 저장 성공하지 않는다"뿐이다. 이름이 말하는 동작은 `petLifecycleThroughForms`가 `type=cat`으로 등록할 때 간접적으로만 거친다.

## 위 2개에 넣지 않은 약한 테스트

무언가는 잡지만 확인 범위가 좁다.

| 테스트 | 잡는 것 | 놓치는 것 |
|---|---|---|
| `WebFlowIT.unknownOwnerPageIsAnError` | 없는 owner가 정상 페이지로 나오는 것 | 400 이상이면 모두 통과. 라우트가 사라진 404, 무관한 500도 통과 |
| `WebFlowIT.createOwnerWithInvalidTelephoneShowsForm` | 전화번호 검증 제거(302가 됨) | `"Telephone"`은 폼 라벨에 항상 있어 본문 확인은 의미가 없음. 오류 메시지 미확인 |
| `WebFlowIT.updateOwnerWithInvalidDataShowsForm` | 검증 전체가 사라지는 것 | 모든 필드를 비워서, 필드 하나의 검증이 빠져도 통과 |
| `WebFlowIT.createPetWithMissingFieldsShowsErrors` | 검증 전체가 사라지는 것 | `name`, `birthDate`, `type` 중 하나만 오류여도 `"required"`가 나옴 |
| `WebFlowIT.findWithManyMatchesListsOwners` | 1페이지 목록 출력 | 2페이지는 200만 확인. `page` 파라미터를 무시해도 통과 |
| `OwnerApiIT.listFilteredByLastNamePrefixIsCaseInsensitive` | 대소문자 무시 | 전체 성(姓)을 넣으므로 `startsWith`가 `equals`로 바뀌어도 통과. 이름의 "Prefix"는 검증 안 됨 |
| `OwnerApiIT.createdOwnerGetsAnId` | 201과 `id` 존재 | `createdOwnerCanBeReadBack`이 거치는 경로와 중복 |
| `OwnerApiIT.createdOwnerCanBeReadBack` | `lastName`, `city`, `telephone` 저장 | `firstName`, `address` 미확인 |

## 두 파일에 없는 검증 (서비스 결함 후보)

- `OwnerRestController`의 `POST`와 `PUT`에는 `@Valid`가 없다. 빈 값이나 잘못된 전화번호를 보내는 API 테스트가 없다. 저장 시점의 JPA 검증이 막더라도 응답이 400이 아닐 수 있다(추론).
- `PUT /api/owners/{id}`는 요청 본문의 `Owner`를 그대로 저장한다. 본문에 `pets`가 없으면 기존 펫의 연결이 끊길 수 있다(추론, 실행 확인 필요). `updateChangesOwner`는 펫이 없는 owner만 수정하므로 이를 잡지 못한다.
