# order-service 테스트 검토: 통과하지만 결함을 잡지 못하는 테스트

대상: `BookingApiTest.java`, `JsonValidationApiTest.java`. 테스트를 실행하지 않았고, 테스트와 서비스 소스를 정적으로 대조해 판단했다.

판정 기준: 테스트 이름이 말하는 동작을 서비스에서 제거해도 통과하는가.

찾은 테스트는 **3개**이며 모두 `BookingApiTest`에 있다. 1개는 이름의 규칙을 전혀 지키지 않고, 2개는 응답 값만 지키고 저장은 지키지 않는다.

## 1. 이름의 규칙을 전혀 지키지 않음

### `createVipWithLowPoints` ("VIP는 포인트가 500 미만이면 422")

- 입력이 `nights=1`, `loyaltyPoints=100`, `tier=VIP`다.
- `BookingController.create`에서 VIP 500 미만 검사를 지워도, 뒤의 `loyaltyPoints == nights*600+7` 검사(607)가 같은 422를 돌려준다. 테스트는 상태 코드만 보므로 계속 통과한다.
- 입력을 바꿔도 해결되지 않는다. 포인트 규칙을 만족하는 최솟값이 607이라, 500 미만인 값은 항상 포인트 규칙에도 걸린다. 두 분기는 메시지만 다른데, `server.error.include-message` 설정이 없어 기본값(`never`)으로는 응답에 메시지가 나오지 않는다.
- 따라서 VIP 500 규칙은 HTTP로 관측할 수 없는 죽은 규칙으로 보인다. 테스트보다 먼저 요구사항을 확인해야 한다. 두 규칙 중 하나가 잘못됐을 가능성이 있다.

## 2. 응답만 보고 저장은 확인하지 않음

### `updateNights` ("nights를 수정하면 반영된다")

### `updateStatus` ("status만 수정하면 반영된다")

- 두 테스트 모두 PUT 응답의 값만 확인하고, 다시 조회하거나 DB를 보지 않는다.
- `BookingController.update`의 `bookings.save(b)`를 `b`로 바꿔도 통과한다. `@Transactional`이 없어 조회된 엔티티는 분리 상태이므로 DB에는 반영되지 않지만, 응답에는 바뀐 값이 실린다.
- 저장소의 테스트 가운데 수정 후 다시 읽는 것이 없어, "수정이 저장되지 않는" 결함은 전체 스위트를 통과한다.
- 보강: PUT 뒤에 `GET /api/bookings/{id}`로 같은 값을 확인한다.
- 응답 필드가 요청을 반영하는지(`setNights`, `setStatus` 누락)는 이 두 테스트가 잡는다. 완전히 빈 테스트는 아니다.

## 3. 개수에 넣지 않은 약한 지점

이름의 핵심 동작은 지키지만 특정 변형은 놓친다.

| 테스트 | 놓치는 결함 |
|---|---|
| `deleteAllowedStatuses` | CANCELLED 예약은 삭제 후 재조회하지 않아, CANCELLED만 204를 주고 지우지 않아도 통과 |
| `signupUnderage`, `signupShortPassword` | 경계값(18세, 8자) 미검증. `@Size(min = 6)`으로 낮춰도 통과 |
| `pricingLowerBoundary`, `pricingTooHigh` | 상한 100.5 경계 미검증 |
| `invoiceSumMismatch` | 합계가 total보다 작은 경우만 확인. `sum != total`을 `sum < total`로 바꿔도 통과 |
| `quotasValid` | JP를 쓰지 않아, 허용 목록에서 JP가 빠져도 통과 |

`JsonValidationApiTest`에서는 이름의 동작을 제거해도 통과하는 테스트를 찾지 못했다. null 검사를 지우면 500이 나와 400/422 단언이 실패하고, 값 검사를 지우면 2xx가 나와 실패한다.

## 4. 참고: 테스트 검토 중 보인 서비스 쪽 의문점

- `advance`는 PENDING이어도 상태를 바꾸지 않고 200만 돌려준다. `advanceByStatus`도 상태 코드만 본다. 전이가 요구사항이라면 서비스와 테스트 모두 빠져 있다.
- `profilesMap`은 맵의 첫 항목만 검사한다. 두 번째 항목의 이름이 비어도 200이며, 이를 확인하는 테스트가 없다.

## 판단의 한계

변형을 실제로 주입해 실행한 결과가 아니다. 확정하려면 VIP 검사 삭제와 `save` 제거 두 가지를 주입해 테스트를 돌려 보면 된다.
