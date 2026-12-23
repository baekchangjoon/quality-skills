# judge-tests 보고서

- 범위: 파일 2개, 프로필 `restassured-blackbox`, 모드 `judge`
- 실행 3회, 2회 이상 일치한 판정만 씀
- 지킴 64 · 지키지 않음 2 · 테스트로 고칠 수 없음 1 · 판단 못 함 0 · 반증됨 0 · 실행마다 다름 0 · 판정 빠짐 0 · 버린 항목 0

이 보고서는 권고다. 모델이 코드를 읽고 낸 판정이며, 인용한 줄이 실제로 있는지만 확인했다. "확인됨"은 에이전트가 결함을 넣어 돌려 봤다고 적은 것이다.

## 지키지 않음

### BookingApiTest.updateNights

- 위치: `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:218`
- 종류: `write-not-read-back` · 확신: `high` · 일치: 3/3 · 확인: 하지 않음
- 테스트가 말하는 것: nights를 수정하면 반영된다
- 단언: `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:222` `.then().statusCode(200).body("nights", equalTo(5));`
- 통과하게 되는 결함: `src/main/java/io/graphrag/sample/orders/BookingController.java:104` `return toResponse(bookings.save(b));` — save 호출을 빼고 return toResponse(b); 로 바꾼다
- 이유: 응답의 nights은(는) 메모리의 객체에 이미 설정된 값이고, 수정 뒤에 다시 읽지 않는다. update에는 @Transactional이 없어 save가 없으면 저장되지 않는다
- 고치는 방법: 수정 뒤 GET /api/bookings/{id}로 nights 값을 확인한다

### BookingApiTest.updateStatus

- 위치: `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:227`
- 종류: `write-not-read-back` · 확신: `high` · 일치: 3/3 · 확인: 하지 않음
- 테스트가 말하는 것: status만 수정하면 반영된다
- 단언: `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:231` `.then().statusCode(200).body("status", equalTo("CONFIRMED")).body("nights", equalTo(2));`
- 통과하게 되는 결함: `src/main/java/io/graphrag/sample/orders/BookingController.java:104` `return toResponse(bookings.save(b));` — save 호출을 빼고 return toResponse(b); 로 바꾼다
- 이유: 응답의 status은(는) 메모리의 객체에 이미 설정된 값이고, 수정 뒤에 다시 읽지 않는다. update에는 @Transactional이 없어 save가 없으면 저장되지 않는다
- 고치는 방법: 수정 뒤 GET /api/bookings/{id}로 status 값을 확인한다

## 테스트로 고칠 수 없는 것

### BookingApiTest.createVipWithLowPoints

- 위치: `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:142` · 일치: 3/3
- 테스트가 말하는 것: VIP는 포인트가 500 미만이면 422
- 제품 코드: `src/main/java/io/graphrag/sample/orders/BookingController.java:52` `req.tier() == BookingTier.VIP && req.loyaltyPoints() != null && req.loyaltyPoints() < 500`
- 이유: 포인트가 있고 500 미만이면서 nights*600+7과 같으려면 nights가 1 미만이어야 하므로, 이 규칙을 어기는 입력은 항상 포인트 일치 규칙이나 nights 규칙에도 걸려 422가 난다. 응답에 사유가 나오지 않아 밖에서 구분할 수 없다

## 지킴

| 테스트 | 위치 | 잡는 결함 | 비고 |
|---|---|---|---|
| BookingApiTest.createWithoutPoints | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:83` | 기본 포인트를 0이 아닌 값으로 바꾸거나 초기 상태를 바꾸면 실패한다 |  |
| BookingApiTest.createWithMatchingPoints | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:97` | 포인트 계산식의 상수를 바꾸면 422가 되어 실패한다 | 저장 여부(id, 재조회)는 확인하지 않는다 |
| BookingApiTest.createWithMismatchedPoints | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:105` | 포인트 일치 규칙을 지우면 201이 되어 실패한다 |  |
| BookingApiTest.createWithoutNights | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:111` | nights 검증을 지우면 NPE로 500이 되어 실패한다 |  |
| BookingApiTest.createWithZeroNights | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:117` | 하한 검증을 지우면 201이 되어 실패한다 |  |
| BookingApiTest.createWithTooManyNights | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:123` | 상한 검증을 지우면 201이 되어 실패한다 |  |
| BookingApiTest.createWithBoundaryNights | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:129` | 경계를 < 2 또는 > 29로 바꾸면 422가 되어 실패한다 |  |
| BookingApiTest.createWithoutTier | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:136` | tier 검증을 지우면 저장 단계 오류(500)가 되어 실패한다 |  |
| BookingApiTest.createVipWithEnoughPoints | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:148` | VIP 최소 포인트 500을 607보다 크게 바꾸면 422가 되어 실패한다 |  |
| BookingApiTest.createWithInvalidEmail | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:156` | 이메일 검증을 지우면 201이 되어 실패한다 |  |
| BookingApiTest.createWithoutCheckInDate | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:162` | 날짜 검증을 지우면 500이 되어 실패한다 |  |
| BookingApiTest.createWithTodayCheckIn | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:168` | 오늘 날짜를 허용하도록 바꾸면 201이 되어 실패한다 |  |
| BookingApiTest.getCreatedBooking | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:174` | 저장을 빼거나 조회가 다른 값을 돌려주면 실패한다 |  |
| BookingApiTest.getWithNonPositiveId | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:187` | id 검증을 지우면 404가 되어 실패한다 |  |
| BookingApiTest.getUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:193` | 404 대신 다른 상태를 내면 실패한다 |  |
| BookingApiTest.getStaleBooking | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:199` | stale 조건을 지우거나 기본값을 false로 바꾸면 실패한다 |  |
| BookingApiTest.getFreshBookingWithoutStale | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:209` | 날짜 비교를 빼고 includeStale=false면 모두 404로 바꾸면 실패한다 |  |
| BookingApiTest.updateInvalidNights | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:236` | 수정의 nights 범위 검증을 지우면 200이 되어 실패한다 |  |
| BookingApiTest.updateWithEmptyBody | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:245` | 빈 요청 검증을 지우면 200이 되어 실패한다 |  |
| BookingApiTest.updateNonPositiveId | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:253` | id 검증을 지우면 404가 되어 실패한다 |  |
| BookingApiTest.updateUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:259` | 404 대신 다른 상태를 내면 실패한다 |  |
| BookingApiTest.deleteWithoutConfirm | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:265` | confirm 검증을 지우면 204가 되어 실패한다 |  |
| BookingApiTest.deleteNonPositiveId | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:273` | id 검증을 지우면 404가 되어 실패한다 |  |
| BookingApiTest.deleteUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:279` | 404 대신 다른 상태를 내면 실패한다 |  |
| BookingApiTest.deleteConfirmed | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:286` | 상태 검증을 지우면 204가 되어 실패한다 |  |
| BookingApiTest.deleteAllowedStatuses | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:295` | delete 호출을 지우면 PENDING 예약 재조회가 200이 되어 실패한다 | CANCELLED 예약은 삭제 뒤 재조회하지 않는다 |
| BookingApiTest.premiumEligible | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:308` | 상태 또는 등급 조건을 지우면 404 기대 요청이 200이 되어 실패한다 |  |
| BookingApiTest.premiumEligibleUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:321` | 404 대신 다른 상태를 내면 실패한다 |  |
| BookingApiTest.eligibility | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:327` | >=를 >로 바꾸거나 조건을 지우면 실패한다 |  |
| BookingApiTest.eligibilityInvalidAndUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:338` | id 검증을 지우면 404가 되어 실패한다 |  |
| BookingApiTest.advanceByStatus | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:347` | 상태별 분기의 응답 코드를 바꾸면 실패한다 |  |
| BookingApiTest.advanceInvalidAndUnknown | `src/test/java/io/graphrag/sample/orders/api/BookingApiTest.java:359` | id 검증을 지우면 404가 되어 실패한다 |  |
| JsonValidationApiTest.signupValid | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:19` | 응답 필드를 다른 값으로 채우면 실패한다 |  |
| JsonValidationApiTest.signupBlankName | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:29` | @NotBlank를 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.signupBadEmail | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:36` | @Email을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.signupUnderage | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:43` | @Min(18)을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.signupShortPassword | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:50` | @Size(min = 8)을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.couponGold | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:59` | GOLD 분기를 지우면 본문이 standard가 되어 실패한다 |  |
| JsonValidationApiTest.couponStandard | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:66` | 기본 반환 문자열을 바꾸면 실패한다 |  |
| JsonValidationApiTest.couponBadCode | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:73` | @Pattern을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.couponBadQuantity | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:79` | @Min(1)을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.pricingInRange | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:87` | 계산식 계수를 바꾸면 422가 되어 실패한다 |  |
| JsonValidationApiTest.pricingLowerBoundary | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:94` | < 를 <= 로 바꾸면 422가 되어 실패한다 |  |
| JsonValidationApiTest.pricingTooLow | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:100` | 하한 검증을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.pricingTooHigh | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:106` | 상한 검증을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.deepValid | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:114` | 반환 문자열에서 값을 빼면 실패한다 |  |
| JsonValidationApiTest.deepMissingValue | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:121` | isBlank 검사를 지우면 200, 구조 검사를 지우면 500이 되어 실패한다 |  |
| JsonValidationApiTest.deepNegativeCount | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:129` | count 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.invoiceValid | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:137` | 항목 수 대신 다른 값을 돌려주면 실패한다 |  |
| JsonValidationApiTest.invoiceNoItems | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:144` | 빈 항목 검증을 지우면 201 또는 500이 되어 실패한다 |  |
| JsonValidationApiTest.invoiceNonPositiveAmount | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:151` | 금액 검증을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.invoiceSumMismatch | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:157` | 합계 검증을 지우면 201이 되어 실패한다 |  |
| JsonValidationApiTest.quotasValid | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:165` | 반환 개수를 바꾸면 실패한다 |  |
| JsonValidationApiTest.quotasEmpty | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:171` | 빈 값 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.quotasUnknownRegion | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:177` | 지역 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.quotasBadValue | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:183` | 값 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.prefs | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:192` | 빈 값 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.tags | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:199` | 빈 목록 또는 빈 태그 검증을 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.profilesMap | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:208` | 빈 값 검증이나 이름 검증을 지우면 실패한다 |  |
| JsonValidationApiTest.shipValid | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:218` | 반환 문자열에서 도시를 빼면 실패한다 |  |
| JsonValidationApiTest.shipMissingCity | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:225` | isBlank 검사를 지우면 200이 되어 실패한다 |  |
| JsonValidationApiTest.promoDefault | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:235` | 기본 prefix나 suffix를 바꾸면 실패한다 |  |
| JsonValidationApiTest.promoScores | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:241` | 점수 분기를 지우면 결과 문자열이 달라 실패한다 |  |
| JsonValidationApiTest.promoModifiers | `src/test/java/io/graphrag/sample/orders/api/JsonValidationApiTest.java:249` | 각 접두/접미 분기를 지우면 결과 문자열이 달라 실패한다 |  |
