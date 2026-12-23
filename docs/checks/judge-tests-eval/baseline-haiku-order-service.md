# order-service REST Assured 테스트 검토 (정적 검토)

- 대상: `BookingApiTest.java`, `JsonValidationApiTest.java` (scratchpad/targets/order-service/src/test/java/io/graphrag/sample/orders/api/)
- 근거 코드: `BookingController.java`, `CollectionsController.java`, `SignupController.java`, `PricingController.java`, `CouponController.java`, `QuotaController.java`, `InvoiceController.java`, `DeepNestedController.java`, `ShipController.java`, `PromoController.java`, `PromoService.java`, `auth/SecurityConfig.java`, `ApiTestSupport.java`
- 방법: 테스트와 컨트롤러를 읽고 판단했다. 테스트를 실행하지 않았고 파일을 수정하지 않았다. 따라서 "통과한다"는 판단은 코드 읽기에 근거한 추론이며, 실제 실행 결과가 아니다. 컨트롤러를 임시로 깨뜨려 보는 결함 주입 확인도 하지 않았다 (읽기만 한 결과).

## 요약

| 구분 | 개수 |
|---|---|
| 통과하지만 지키는 것이 없거나 거의 없는 테스트 (E) | 3 |
| 통과하지만 핵심 불변식을 지키지 않는 테스트 (W) | 2 |
| 합계 | 5 |

`JsonValidationApiTest` 에서는 E 또는 W로 볼 테스트를 찾지 못했다. 각 규칙 테스트가 해당 분기를 실제로 타는지 확인했다 (예: `promoModifiers` 의 복합 케이스, `quotasBadValue` 의 `null` 값, `tags` 의 `[null]`). 다만 다수가 상태 코드만 확인해 오류 본문 형식은 검증하지 않는다 (아래 "빠진 테스트" 참고).

## 찾은 테스트

### E-1. `BookingApiTest.advanceByStatus` (346–355행)
- 이름: "advance: PENDING 200, CONFIRMED 409, CANCELLED 410"
- 근거: 테스트는 상태 코드 세 개만 확인한다. 컨트롤러 `advance()` 는 상태를 바꾸지 않고 `toResponse(b)` 를 그대로 돌려준다. 따라서 `advance` 가 아무 일도 하지 않아도 테스트는 통과한다. 200 응답의 본문도 확인하지 않는다.
- 추가로 볼 점: 컨트롤러 주석은 "전이 가능" 이라고 적었지만 실제 전이 코드가 없다. 이것이 스펙상 의도된 동작인지, 서비스 결함인지는 명세가 있어야 판단할 수 있다. 명세가 없으면 판단하지 말고 확인이 필요하다.
- 항목: 부수효과 미검증 (탐지 목록 8).

### E-2. `BookingApiTest.updateNights` (217–223행)
- 근거: PUT 응답은 `toResponse(bookings.save(b))` 로 만든다. 응답 값은 메모리에 있는 `b` 에서 나오므로, `save` 를 빼도 응답 본문의 `nights` 는 5로 같다. 테스트는 PUT 뒤에 GET 으로 저장이 반영됐는지 확인하지 않는다. 영속화가 깨져도 통과한다.
- 항목: 부수효과 미검증 (탐지 목록 8).

### E-3. `BookingApiTest.updateStatus` (226–232행)
- 근거: E-2와 같은 구조다. PUT 응답만 보고, 저장 여부는 GET이나 DB 조회로 확인하지 않는다.
- 항목: 부수효과 미검증 (탐지 목록 8).

### W-1. `BookingApiTest.deleteConfirmed` (285–291행)
- 이름: "CONFIRMED 예약은 삭제할 수 없어 409"
- 근거: 409 상태 코드만 확인한다. 삭제가 거부됐다면 그 예약이 그대로 남아 있어야 하는데, 이를 확인하지 않는다. 가상의 변이로 `bookings.delete(b)` 를 상태 검사보다 앞에 두면 응답은 여전히 409이므로 테스트는 통과하고, 실제로는 CONFIRMED 예약이 지워진다. 가장 중요한 불변식(확정 예약은 지워지지 않는다)을 지키지 않는다.
- 항목: 부수효과 미검증 (오류 경로). 탐지 목록 8과 같은 원리를 오류 경로에 적용했다. 심각도를 W로 둔 이유는 상태 검사 자체는 확인하고 있기 때문이다.

### W-2. `BookingApiTest.deleteAllowedStatuses` (293–304행)
- 이름: "PENDING과 CANCELLED 예약은 삭제되어 204, 이후 조회는 404"
- 근거: PENDING 예약은 삭제 후 GET 404로 확인한다. 하지만 CANCELLED 예약은 204만 확인하고 실제로 지워졌는지는 확인하지 않는다. CANCELLED 삭제를 아무 일도 하지 않고 204만 돌려주도록 바꿔도 통과한다. 이름은 두 상태를 모두 "삭제되어" 라고 주장하지만 절반만 검증한다.
- 항목: 부수효과 미검증 (부분).

## 검토했지만 지적하지 않은 테스트 (근거)
- `premiumEligible`: VIP+CONFIRMED만 200, 그 외 두 경우(BASIC CONFIRMED, PENDING VIP)를 404로 확인한다. 상태 검사와 등급 검사 각각을 잡는다. 유지.
- `eligibility`: `minNights` 경계(5는 200, 6은 404)를 확인한다. 유지.
- `createWithoutPoints`, `createWithMatchingPoints`: 응답 본문의 `id`, `loyaltyPoints`, `status` 등을 확인한다. POST에서는 `id` 가 non-null 이어야 하므로 저장이 실제로 일어났는지도 간접적으로 확인된다. 유지.
- `getStaleBooking`: `includeStale=false` 와 기본값 두 경우를 함께 확인한다. 유지.
- `JsonValidationApiTest` 의 `promoScores`, `promoModifiers`, `pricing*`, `deep*`, `quotas*`, `tags`, `profilesMap`: 각 분기를 실제로 탄다. `pricingLowerBoundary` 는 `< 99.5` 를 `<= 99.5` 로 바꾸면 실패한다. 유지.
- 오류 응답에 상태 코드만 확인하는 테스트(예: `createWithMismatchedPoints`, `updateInvalidNights`, 그리고 JSON 쪽 대부분): 특정 규칙이 빠지면 상태 코드가 바뀌어 실패하므로 규칙은 지킨다. 다만 오류 본문 형식은 확인하지 않는다. 이는 아래 "빠진 테스트" 에서 다룬다.

## 빠진 테스트 / 보고만 할 것

### 명세 또는 서비스 쪽에서 볼 것 (테스트 추가 전에 확인)
- `BookingController.create`: 등급이 VIP이고 `loyaltyPoints` 가 `null` 이면 VIP 500 포인트 검사를 건너뛴다 (`req.loyaltyPoints() != null && ...` 조건). 결과적으로 포인트 0인 VIP 예약이 201로 만들어진다. 코드 읽기에서 나온 의심이며, 테스트는 이 경우를 다루지 않는다. 의도된 동작인지 명세로 확인이 필요하다.
- `BookingController.advance`: E-1과 같다. 전이 동작이 없다.

### 테스트가 빠진 항목
- 인증: 두 파일 모두 `ApiTestSupport.authed()` 로만 호출한다 (관리자 토큰). `SecurityConfig` 는 `/api/**` 를 인증 필요로 두지만, 인증 없는 401 테스트와 권한 검사 테스트가 없다 (탐지 목록 16).
- `pricing`: 상한 100.5 경계 테스트가 없다. 하한은 `pricingLowerBoundary` 가 확인하지만 상한은 확인하지 않는다.
- 오류 본문: 두 파일 어디서도 오류 응답의 본문 형식(메시지, 필드 오류 등)을 확인하지 않는다 (탐지 목록 15).

## 보안·환경 (보고만)
- `BookingApiTest.java` 의 `seed()`: DB 접속 정보의 기본값(사용자와 비밀번호가 리터럴로 들어 있음)이 코드에 있다 (탐지 목록 19). 값은 보고서에 옮기지 않았다. 환경 변수 `TEST_DB_*` 로 옮기는 것을 권한다.
- `BookingApiTest.java` 의 `seed()`: DB URL 기본값 `localhost` 가 코드에 있다 (탐지 목록 21). 환경 변수로 덮어쓸 수 있으므로 낮은 위험이다.
- `ApiTestSupport.java` 의 `token()`: 관리자 로그인 자격증명이 리터럴로 있다 (탐지 목록 19). 이 파일은 지정된 두 파일의 범위 밖이지만 같은 테스트 묶음에서 쓰이므로 함께 적는다. 값은 옮기지 않았다.
- `log().all()`, `relaxedHTTPSValidation`, 고정 대기 (`Thread.sleep`), 응답 시간 단언은 두 파일 모두에 없다.

## 범위 밖 확인 사항
- 두 파일 모두 기준선 실행을 하지 않았다. 실행 수, 실패 수, 순서 섞기 결과는 없다.
- `junit-platform.properties` 가 병렬 실행(`concurrent`)을 켜 두었다. 두 파일의 픽스처는 테스트마다 고유한 이메일이나 고유 데이터를 쓰므로 공유 상태 충돌은 코드 읽기로는 보이지 않았다. 실제 실행으로 확인이 필요하다.
