---
name: response-assertion-coverage
description: Measures how much of a Java/Spring API's output the tests actually check, by static analysis. Denominator 1 is every field of every endpoint's success response (from controller return types and DTOs, records, Lombok, Jackson annotations, Map.of bodies, or from an OpenAPI 3 file); numerator is the fields some test compares to a value (REST Assured body/jsonPath/extract, AssertJ on deserialized bodies incl. recursive comparison, MockMvc jsonPath/content().json, WebTestClient, TestRestTemplate), with presence-only and size-only checks counted apart. Denominator 2 is the entity fields each write endpoint changes (repository save/delete, setters, constructors, builders, JPA dirty checking in @Transactional code); numerator is the fields a test reads back after the write (a later GET of the same resource or a repository/JdbcTemplate query in the test) and checks by value. Use when tests pass with "exists", "302" or "201" checks only, to find unchecked response fields and writes nobody reads back, or to gate a PR on these ratios.
compatibility: Java 17+ to run. Maven and Maven Central once, to build the tool jar (or set ASSERTION_COVERAGE_JAR). Parses Java up to 21 syntax. No build of the target project, no network at run time.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# 응답·상태 단언 커버리지 (response-assertion-coverage)

커버리지는 "지나간 코드"를 센다. 이 스킬은 "확인된 출력"을 센다.

- **응답 필드 값 단언 비율:** 엔드포인트마다 성공 응답 본문의 필드 중, 테스트가 값까지 비교한 필드의 비율. `notNullValue` 만 본 필드는 "존재만", `hasSize` 만 본 필드는 "크기·모양만"으로 따로 센다.
- **쓰기 뒤 다시 읽어 확인한 비율:** POST/PUT/PATCH/DELETE 엔드포인트가 DB에서 바꾸는 엔티티 필드 중, 테스트가 쓰기 뒤에 다시 읽어(같은 자원의 GET, 테스트 안의 리포지토리·JdbcTemplate 조회) 값으로 확인한 필드의 비율. 엔드포인트 단위 비율도 낸다.

"302만 확인", "id가 있는지만 확인", "수정 응답만 보고 다시 읽지 않음" 같은 테스트가 바로 낮게 나온다.

## 1. 돌리기

대상 저장소 루트에서, 스킬 폴더 기준 경로로:

```bash
bash scripts/assertion-coverage.sh --root . --out assertion-coverage
# 테스트가 다른 저장소에 있을 때
bash scripts/assertion-coverage.sh --root ../order-service --tests ../order-api-tests --out assertion-coverage
# 응답 필드를 OpenAPI 문서에서
bash scripts/assertion-coverage.sh --root . --openapi build/openapi.json --out assertion-coverage
```

- 출력 (`--out`): `report.md` (요약, 엔드포인트별 필드 표, 쓰기 엔드포인트별 DB 확인 표, 스키마에 없는 단언 경로, 못 맞춘 호출), `assertion-coverage.json` (필드마다 단언 강도 `value | shape | presence | loose | negative | none`, 근거 테스트, DB 변경과 확인).
- `@Controller` 가 화면을 그리는 메서드(HTML)는 기본으로 뺀다 (`--include-html`). 그 화면을 부르는 테스트 호출은 "HTML 화면 호출"로 따로 센다.
- 종료 코드: 0 정상, 1 `--min-response-ratio` / `--min-db-ratio` 미달, 2 사용법 오류.

## 2. 응답 필드 (분모)

- 컨트롤러 반환 타입에서 `ResponseEntity`, `Mono`, `Optional`, `CompletableFuture` 를 벗기고 컬렉션·배열·`Flux` 는 `[]` 로 적는다. `ResponseEntity<?>` 나 raw 타입이면 성공 `return` 문(`ok(x)`, `body(x)`, `new T(...)`, 같은 클래스 메서드의 반환 타입)에서 본문 타입을 찾는다.
- DTO는 Jackson 기본 직렬화대로 펼친다: record 컴포넌트, public getter(`getX`/`isX`), public 필드, Lombok `@Data`/`@Getter`/`@Value`, `@JsonProperty` 이름, `@JsonIgnore`/`@JsonIgnoreProperties`/`@JsonBackReference` 제외, `@JsonUnwrapped`, 상위 클래스. 저장소 안 타입은 4단계까지 펼친다(순환 차단).
- `Map.of("k", v)`, `map.put("k", v)` 본문은 키를 필드로 쓴다. 키를 모르는 Map 본문은 `(body)` 하나로 세고 ⚠ 표시.
- `Page<T>` 는 `content[]`, `totalElements`, `totalPages`, `size`, `number`.
- 오류 응답은 분모에서 뺀다 (업무 규칙은 business-rule-coverage가 본다).

## 3. 단언 (분자)

| 강도 | 예 |
|---|---|
| value | `body("a", equalTo(1))`, `hasItem("x")`, `containsString`, `isEqualTo`, `jsonPath("$.a").value(1)`, `content().json("{...}")`, 역직렬화 객체 통째 비교(`usingRecursiveComparison().ignoringFields(..)` 반영), GPath `body("pets.name", hasItem("Leo"))` |
| shape | `hasSize`, `body("size()", ...)`, `jsonPath("$.length()")` |
| presence | `notNullValue`, `isNotNull`, `exists()`, `isNotEmpty` |
| loose | `anyOf(..)`, `oneOf(..)` |
| negative | `not(equalTo(..))`, `isNotEqualTo` |

- 테스트가 4xx/5xx를 기대하는 호출의 단언은 응답 필드에 세지 않는다.
- 값이 들어 있는 객체 경로를 value로 비교하면(`body("owner", equalTo(map))`) 그 아래 필드도 value로 센다.

## 4. DB 확인

- 바뀌는 필드: 엔드포인트에서 호출 그래프로 닿는 코드의 `save*`/`persist`/`merge`/`insert`/`update`, `delete*`/`remove`(→ `(deleted)`), 엔티티 setter, 생성자(생성자 안 `this.f = p`), 빌더, 엔티티 도메인 메서드 안의 필드 대입, `@Transactional` 안의 변경(dirty checking). 근거가 전혀 없으면 엔티티의 영속 필드 전체로 추정하고 보고서에 "(필드 추정: 전체)"로 적는다. `@Id`/`@GeneratedValue`/`@Version`/생성·수정 시각 필드는 뺀다.
- 다시 읽기: 같은 테스트에서 쓰기 뒤에 오는 GET 중 경로가 이어지는 것(`/orders` ↔ `/orders/{id}`, `/orders/{id}/cancel` ↔ `/orders/{id}`). 두 쓰기 사이의 GET은 더 최근 쓰기만 확인한 것으로 본다. 삭제는 다시 읽은 GET이 404/410을 단언하면 확인. 테스트 안의 리포지토리·JdbcTemplate·EntityManager 조회 뒤 단언도 센다.
- 필드 매칭은 응답 필드 끝 이름과 엔티티 필드 이름의 일치(대소문자 무시)다.

## 5. 못 잡는 것

[한계](references/limits.md). 요약: 런타임에 조립하는 응답(`Map` 에 동적 키, `JsonNode`), 커스텀 Jackson 직렬화기·네이밍 전략, 도우미가 외부 jar에 있는 단언, 응답 필드와 엔티티 필드 이름이 다른 경우(암호화 컬럼 ↔ 평문 응답 등), 다른 서비스 DB에 쓰는 경우.

## 6. CI에 넣기

1. 이 스킬 폴더를 대상 저장소 `.claude/skills/` 아래에 넣는다.
2. `assets/response-assertion-coverage.yml` 을 `.github/workflows/` 에 복사한다. PR마다 보고서를 작업 요약과 아티팩트로 남긴다. `MIN_RESPONSE_RATIO`, `MIN_DB_RATIO` 를 정하면 게이트가 된다.
