# 그래프 모델

`scripts/rule-graph.sh` 가 하는 일은 네 단계다.

1. `rule-coverage.sh` 가 규칙을 뽑고 판정한 뒤 `graph/facts.json` 에 규칙, 엔드포인트, 테스트, 단언과 그 사이 관계를 쓴다.
2. jQAssistant가 컴파일된 클래스와 `facts.json` 을 한 저장소로 읽는다.
3. `jqa/rules/business-rule.xml` 의 개념(Cypher)이 `facts.json` 을 노드로 만들고 바이트코드와 잇고 도메인을 고른다.
4. 결과를 `facts.json` 과 대조한 뒤 `domain-report.md` 와 `rule-graph.json` 을 쓴다.

## 노드

| 노드 | 무엇 | 주요 속성 |
|---|---|---|
| `:BusinessRule` | 규칙 하나 | `id`(파일:줄), `kind`, `condition`, `exception`, `status`, `visible`, `distinguishable`, `verdict`, `join` |
| `:HttpEndpoint` | 엔드포인트 | `id`(`POST /api/bookings`) |
| `:TestMethod` | 테스트 메서드 | `id`(`Class#method`), `file`, `line` |
| `:TestAssertion` | 규칙의 근거가 된 단언 | `id`(파일:줄), `asserts`(`status 422`, `error = ...`) |
| `:DomainArea` | 도메인 | `name`, `kind`(`entity`, `package`), `fqn` |
| `:Type`, `:Method`, `:Field` | jQAssistant가 만든 바이트코드 노드 | `fqn`, `name`, `firstLineNumber` |

## 관계

| 관계 | 출처 |
|---|---|
| `(TestMethod)-[:FIRED]->(BusinessRule)` | 테스트별 커버리지 |
| `(TestMethod)-[:MAY_FIRE]->(BusinessRule)` | 커버리지로 볼 수 없는 규칙: 그 엔드포인트를 부른 테스트 |
| `(TestMethod)-[:MAKES]->(TestAssertion)` | 테스트 소스 |
| `(TestAssertion)-[:TELLS_APART]->(BusinessRule)` | 이 규칙의 응답에 보이는 메시지나 오류 코드를 확인함 |
| `(TestAssertion)-[:CHECKS_STATUS_OF]->(BusinessRule)` | 상태 코드를 확인함 |
| `(TestMethod)-[:CALLS]->(HttpEndpoint)`, `(BusinessRule)-[:REJECTS]->(HttpEndpoint)` | 소스 |
| `(HttpEndpoint)-[:HANDLED_BY]->(Method)` | 바이트코드 |
| `(BusinessRule)-[:LOCATED_IN]->(Method 또는 Field)` | 바이트코드: 규칙이 있는 곳 |
| `(BusinessRule)-[:WITHIN]->(Method)` | 규칙이 있는 메서드와 그 안의 람다 |
| `(BusinessRule)-[:CHECKS]->(Field)` | 바이트코드: 조건이 읽는 필드 |
| `(BusinessRule)-[:ABOUT {weight, why, hits}]->(DomainArea)` | 도메인 후보와 이유 |
| `(BusinessRule)-[:IN_AREA {why}]->(DomainArea)` | 고른 도메인 하나 |
| `(Method)-[:TOUCHES]->(DomainArea)`, `(DomainArea)-[:IS]->(Type)` | 엔티티와 그 저장소의 메서드 |

## 규칙을 바이트코드에서 찾는 키

`클래스 폴더(:Artifact.fileName) + 타입(:Type.fqn) + 줄 번호`. 멀티 모듈에서 같은 이름의 타입이 있어도 섞이지 않는다. jQAssistant의 `THROWS` 는 던지는 곳마다 하나씩 있고 `lineNumber` 를 가져서, 같은 예외를 11군데서 던져도 11개로 나뉜다. `BusinessRule.join` 에 맞춘 정도가 남는다.

| `join` | 뜻 |
|---|---|
| `throw-line` | 규칙의 줄에 `THROWS` 가 있음 |
| `call-line` | 규칙의 줄에 `INVOKES` 가 있음 (`orElseThrow` 람다, `ResponseEntity` 반환) |
| `member` | 제약 어노테이션이 붙은 필드 |
| `method`, `none` | 줄이 맞지 않음. 클래스가 소스보다 오래됐을 수 있음 |

## 직접 질의하기

`rule-graph.sh` 가 만든 저장소를 그대로 연다. 브라우저에서 `http://localhost:7474` 로 들어가 질의한다.

```bash
cd rule-coverage/graph && ~/.cache/quality-skills/jqassistant-commandline-neo4jv5-2.9.1/bin/jqassistant server
```

예약 도메인에서 어떤 값에 대한 규칙이 비었나:

```cypher
MATCH (:DomainArea {name: 'Reservation'})<-[:IN_AREA]-(r:BusinessRule)-[:CHECKS]->(f:Field)<-[:DECLARES]-(t:Type)
RETURN t.name + '.' + f.name AS value, count(r) AS rules,
       sum(CASE WHEN r.verdict STARTS WITH 'satisfied' THEN 1 ELSE 0 END) AS satisfied
ORDER BY rules DESC
```

규칙을 발동시켜 놓고 구분되는 것은 확인하지 않은 테스트와, 확인해야 할 메시지:

```cypher
MATCH (t:TestMethod)-[:FIRED]->(r:BusinessRule {distinguishable: 'token'})
WHERE NOT EXISTS { (t)-[:MAKES]->(:TestAssertion)-[:TELLS_APART]->(r) }
RETURN t.id AS test, r.id AS rule, r.visible AS assertThis
```
