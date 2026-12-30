# 성공 규칙

SKILL.md 본문의 규칙은 모두 **거절 규칙**이다. 요청을 4xx, 5xx로 돌려보내는 조건을 센다. 그런데 요청을 받아 준 뒤에도 규칙은 있다.

```java
if ("WELCOME10".equals(code)) points += 100;                  // 저장되는 포인트가 달라진다
return all.stream().filter(b -> b.getNights() >= min).toList(); // 목록에 들어갈 항목이 달라진다
```

첫 줄을 지워도 요청은 여전히 200이다. 상태 코드만 보는 테스트는 알아채지 못한다. **성공 규칙**은 이렇게 요청을 거절하지 않으면서 응답 값, 저장되는 값, 목록에 들어갈 항목을 정하는 조건이다.

거절 규칙과 섞지 않는다. 결과 파일이 따로 있고, `--min-ratio` 와 종료 코드에 들어가지 않는다. 숫자가 낮아도 CI는 실패하지 않는다.

## 세는 것

| kind | 무엇 | 예 |
|---|---|---|
| `if` | 어느 쪽도 거절하지 않고, 한쪽이 값을 바꾸거나 다른 값을 돌려준다. `continue` 나 빈 `return` 으로 뒤의 일을 건너뛰는 것도 센다 | `if (vip) points += 100;` |
| `ternary` | 삼항식의 결과가 응답이나 저장 값이 된다 | `points == null ? 0 : points` |
| `filter` | 스트림의 `filter` 가 응답 목록을 좁힌다 | `filter(b -> b.getNights() >= min)` |
| `expression` | 비교 결과가 그대로 응답 필드가 된다 | `new Response(nights >= 7)` |

`if (x != null) booking.setStatus(x)` 처럼 **값이 왔는지만 보는 분기**는 규칙으로도, 단순한 null 방어로도 읽힌다. `presence` 로 따로 적고 비율에서 뺀다.

세지 않는 것: 거절하는 분기, 목록에서 하나를 찾는 반복문과 `findFirst`, 비어 있으면 만드는 늦은 초기화, `catch` 안, `toString`·`equals`·`hashCode`, HTTP 엔드포인트에서 닿지 않는 코드.

## 판정

| 판정 | 뜻 |
|---|---|
| `satisfied` | 이 조건을 탄 테스트가, 조건이 없으면 달라질 값을 확인했다 |
| `weak-assertion` | 같은 자리를 보지만 있는지, 개수, 일부만 확인했다 (`notNullValue()`, 필터에 `hasItem`) |
| `fired-unasserted` / `unasserted` | 바뀌는 값을 확인하지 않았다. 앞은 조건을 탄 것까지 확인한 커버리지 모드, 뒤는 정적 모드 |
| `not-fired` / `no-test` | 조건을 탄 테스트가 없다 (커버리지 모드) / 엔드포인트를 부르는 테스트가 없다 (정적 모드) |

확인하는 방법은 바뀌는 값의 종류에 따라 다르다.

- **응답 필드나 저장 값:** 이름이 같은 필드를 값으로 확인했는가. 응답 필드 이름이 다르면 알아보지 못한다.
- **문자열 하나만 돌려주는 응답:** 본문 전체를 값으로 확인했는가. `containsString` 처럼 일부만 보면, 그 분기가 쓰는 문자열이 들어 있을 때만 `satisfied` 다.
- **목록:** 개수나 목록 전체를 확인했거나, `everyItem` 으로 조건에 나온 필드를 확인했는가.

정적 모드는 엔드포인트를 부른 테스트를 모두 후보로 보므로 `satisfied` 가 실제보다 많다. 비율을 볼 때는 커버리지 모드(`--exec-dir`)를 쓴다.

## 결과 파일

`success-report.md` 를 먼저 본다. 맨 위에 "끝까지 읽지 못한 곳" 표가 있으면 **그곳의 규칙은 숫자에 없다는 뜻**이니 그것부터 본다. 다음은 규칙마다 위치, 조건, 바뀌는 값, 판정, 근거 테스트다.

`success-rules.json` 은 같은 내용을 담은 기계용 파일이다.

| 필드 | 뜻 |
|---|---|
| `engine`, `mode` | 규칙을 찾은 방식, `static` 또는 `coverage` |
| `summary` | `rules`, `satisfied`, `ratio` (규칙이 없으면 `null`), `presence`, `presence_satisfied`, `skipped` |
| `by_verdict` | 판정마다 개수. `presence` 는 뺀다 |
| `skipped` | 끝까지 읽지 못한 곳: `file`, `method` (파일 전체면 `null`), `reason` |
| `rules[].id` | `파일:줄`. 두 결과를 맞춰 볼 때 쓴다 |
| `rules[].kind`, `group`, `lines`, `method`, `condition` | 종류, `rule` 또는 `presence`, 조건이 있는 줄, 메서드, 조건문 |
| `rules[].effects` | 바뀌는 값. `response:필드`, `response:` (본문 전체), `db:엔티티.필드`, `view:이름`. 끝의 `[]` 는 목록에 무엇이 들어가는지 |
| `rules[].endpoints` | 이 조건에 닿는 엔드포인트 |
| `rules[].verdict`, `fired_by`, `satisfied_by`, `weak_by`, `notes` | 판정과 근거 |

어떤 방식으로 찾았든 파일 형식과 판정하는 코드는 같다. 그래서 같은 저장소의 결과 두 개를 바로 비교할 수 있다.

```bash
ids() { python3 -c 'import json,sys; print("\n".join(sorted(r["id"] for r in json.load(open(sys.argv[1]))["rules"])))' "$1"; }
diff <(ids first/success-rules.json) <(ids second/success-rules.json)     # 한쪽에만 있는 규칙
```

## 못 잡는 것

- SQL, MyBatis XML, 설정 파일, DB 테이블에 있는 조건.
- `switch`, `Math.min` 같은 상한 처리, 조건 없는 계산식.
- 고정된 계정이나 값 하나를 찾는 `if` 도 코드 모양이 등급 할인과 같아 규칙으로 센다.
- 응답을 200으로 주면서 `valid: false` 로 알리는 거절은 성공 규칙으로 센다.
- 단위 테스트는 보지 않는다. 거절 규칙과 같이 HTTP로 부르는 테스트만 읽는다.
- 필터는 조건이 있는 줄이 실행됐는지만 본다. `minNights` 를 주지 않고 목록을 부른 테스트도 필터를 탄 것으로 센다.
