# quality-skills

소프트웨어 품질 업무에 쓰는 Agent Skills([agentskills.io](https://agentskills.io) 형식) 모음이다. 테스트를 검토해 단단하게 만들고, 결정적 검사로 PR을 거르고, 부하 테스트 스크립트를 만든다. Claude Code에서 쓸 수 있고, `SKILL.md` 폴더를 읽는 다른 에이전트에서도 쓸 수 있다.

| 스킬 | 하는 일 |
|---|---|
| [junit-unslop](skills/junit-unslop/SKILL.md) | AI가 만든 JUnit 5 / Mockito / AssertJ / Spring 테스트에서 아무것도 검증하지 않거나 쉽게 깨지는 것을 찾아 고친다 |
| [restassured-unslop](skills/restassured-unslop/SKILL.md) | 같은 일을 REST Assured API 테스트에 한다. 서비스 밖에서 호출하는(out-of-process) 블랙박스 API 테스트 저장소도 된다 |
| [restassured-semgrep](skills/restassured-semgrep/SKILL.md) | REST Assured 테스트용 Semgrep 규칙 16개와, 바뀐 테스트 파일만 검사하는 PR 워크플로. 정적 검사라 코드만 읽고 서버를 부르지 않는다 |
| [restassured-index-source](skills/restassured-index-source/SKILL.md) | 소스를 파싱해 REST Assured에 닿는 테스트 파일과 단언 헬퍼를 찾는다. import 없이 부모 클래스, 헬퍼, 래퍼 라이브러리를 거쳐 쓰는 파일도 찾는다. 빌드가 필요 없다. 결과를 restassured-semgrep의 `--targets` / `--assert-helpers` 에 넘긴다 |
| [restassured-index-jdeps](skills/restassured-index-jdeps/SKILL.md) | 같은 일을 컴파일된 테스트 클래스와 jdeps, javap로 한다. 빌드가 필요하다. 외부 테스트 라이브러리의 타입까지 본다 |
| [openapi-contract-filter](skills/openapi-contract-filter/SKILL.md) | REST Assured 테스트에 OpenAPI 검증기를 전역 필터 하나로 붙여, 모든 요청과 응답을 명세와 대조한다. 실행 시점 검사라 명세와 떠 있는 서버가 필요하다 |
| [business-rule-coverage](skills/business-rule-coverage/SKILL.md) | Java/Spring 서비스의 업무 규칙 커버리지를 잰다. 코드에서 규칙(조건이 붙은 throw, 오류 응답, Bean Validation 제약)을 뽑아 클라이언트가 받는 오류 응답과 잇는다. 그중 테스트가 실제로 걸리게 했고(pjacoco 테스트별 커버리지) 다른 규칙과 구분되게 단언한 규칙을 센다. 빌드된 클래스가 있으면 규칙을 jQAssistant 그래프에 얹어 엔티티(도메인)별로 어떤 규칙이 비었는지 보여 준다. 소스만 읽는 방식과 커버리지 없이 도는 정적 모드도 있다. 옵션을 켜면 요청을 받아 준 뒤 응답이나 저장 값을 바꾸는 조건(성공 규칙)도 별도 숫자로 센다 |
| [response-assertion-coverage](skills/response-assertion-coverage/SKILL.md) | 테스트가 값까지 확인한 응답 필드(있는지만 본 것은 빼고)와, 쓰기 엔드포인트가 바꾼 뒤 테스트가 다시 읽어 확인한 엔티티 필드를 센다. 정적 검사라 코드만 읽고 서버를 부르지 않는다 |
| [claim-mutation-judge](skills/claim-mutation-judge/SKILL.md) | 테스트가 지킨다고 말하는 제품 코드를 사본에서 일부러 깨뜨리고 그 테스트를 돌려, 실패하는지 본다. 통과하지만 아무것도 지키지 않는 테스트를 찾는다. 모양만 보는 규칙으로는 보이지 않는 것들이다. 결과는 권고이고, 스크립트가 인용한 줄을 확인해 JSON과 Markdown 보고서를 쓴다 |
| [extract-factors](skills/extract-factors/SKILL.md) | 테스트를 거꾸로 읽어, 어떤 입력을 바꿔 봤고 서비스 코드가 받는 값 가운데 무엇을 안 써 봤는지 찾는다. 유망한 것은 일회용 서비스에 한 번씩 보내 보고 입력 후보(보강 추천, 결함 의심, 규칙 확인 필요 등)로 돌려준다. 코드가 검증을 빠뜨린 입력을 찾는다. 결과는 권고이고 테스트를 쓰지는 않는다 |
| [k6-load-test](skills/k6-load-test/SKILL.md) | 설정에서 k6 부하 테스트 스크립트(`.js`)와 Distributed Load Testing on AWS용 ZIP 패키지를 만든다. 부하 단계, p95와 오류율 임계값, 인증, 순서가 있는 API 호출 목록, CSV 읽기, 종료 후 정리를 담는다 |
| [locust-load-test](skills/locust-load-test/SKILL.md) | `locustfile.py` 와 ZIP 패키지를 만든다. API 호출은 `SequentialTaskSet` 으로 넣고, 인증, 대기 시간, CSV 읽기, 종료 후 정리를 담는다. 사용자 수, 증가 속도, 실행 시간은 파일 밖에서 정한다 |
| [jmeter-load-test](skills/jmeter-load-test/SKILL.md) | Apache JMeter `.jmx` 테스트 플랜과 ZIP 패키지를 만든다. setUp(로그인), 본 실행, tearDown 스레드 그룹과 스레드 수, ramp-up, 지속 시간, 상태 코드 단언, CSV 데이터를 담는다. 응답 시간 임계값은 없다 |

unslop 스킬 두 개에는 모드가 셋 있다.

- **고치기 모드**(기본): 찾아서 고치고, 고친 것마다 결함을 넣어 실제로 잡는지 확인한 뒤 전후를 보고한다.
- **리뷰 모드**: 읽기만 한다. 바뀐 줄만 보고, 근거가 있는 지적만 PR 봇이 올릴 수 있는 고정된 JSON 형식으로 낸다. 결과는 권고다. `references/review-mode.md` 를 본다.
- **CI 게이트**: PR이 추가한 줄에 정규식 규칙과 PMD를 돌린다. `block` 규칙은 체크를 실패시키고 `warn` 규칙은 주석만 남긴다. 통과와 실패를 LLM이 정하지 않는다.

## 설치

이 저장소를 받은 뒤 스킬 폴더를 에이전트의 스킬 폴더로 복사한다. 아래는 Claude Code의 예다. `skills/...` 경로는 이 저장소의 루트 기준이다. 그래서 루트에서 실행하거나, 다른 곳에서 복사할 때는 전체 경로를 적는다.

```bash
# 프로젝트마다 (이 저장소의 루트에서 실행. 대상은 테스트가 있는 저장소)
mkdir -p /path/to/your-repo/.claude/skills && cp -r skills/junit-unslop skills/restassured-unslop /path/to/your-repo/.claude/skills/
# 또는 내 계정 전체에
mkdir -p ~/.claude/skills && cp -r skills/junit-unslop ~/.claude/skills/
```

`skills/claim-mutation-judge` 를 비롯한 다른 스킬 폴더도 같은 방법으로 설치한다.

## PR에 CI 게이트 걸기

1. Java 저장소의 `.claude/skills/` 아래에 스킬을 넣고(위 참고) 커밋한다.
2. `skills/junit-unslop/assets/unslop-gate.yml` 을 `.github/workflows/unslop-gate.yml` 로 복사한다.
3. PR을 연다. 찾은 것은 바뀐 줄의 주석과 작업 요약에 나온다.

차단하는 것(체크가 실패한다):

| 스킬 | 차단 규칙 |
|---|---|
| junit-unslop | 항상 참인 단언(E2), 넓은 예외의 빈 catch나 AssertionError를 잡는 catch(E5), 넓은 `assertThrows(Exception.class)`(E6), 이유 없는 `@Disabled`/`@Ignore` 나 `assumeTrue(false)`(E8), 단언이 없는 테스트 메서드(E1, PMD로 찾음) |
| restassured-unslop | `statusCode(lessThan(500))` 같은 느슨한 상태 코드(E3), 뒤에 아무것도 없는 `.then();` 과 단언 없는 API 호출(E4, 뒤의 것은 PMD로 찾음), AssertionError 삼키기와 재시도(E7), 이유 없는 `@Disabled`(E9), Bearer/JWT/OAuth2 토큰 리터럴(S19) |

나머지는 모두 경고다. 규칙은 `skills/<이름>/scripts/rules.tsv` 에서 조정한다. 우리 코드에서 오탐이 나는 규칙은 `block` 에서 `warn` 으로 내린다. 하나만 숨기려면 같은 줄이나 윗줄에 `// unslop:ignore <ID> <이유>` 를 적는다.

시험하면서 알게 된 것(PMD 7.30.0):

- PMD에는 테스트 클래스패스가 필요하다. 없으면 `import org.junit.jupiter.api.*` 를 쓰는 테스트를 테스트로 알아보지 못해 아무것도 보고하지 않는다. 클래스패스는 `scripts/test-classpath.sh` 가 만든다(Maven은 `test-compile` + `dependency:build-classpath`, Gradle은 init 스크립트). 그래서 PMD 단계는 테스트를 컴파일한다.
- REST Assured에서는 `statusCode` 와 `statusLine` 만 단언 이름으로 더했다. `body`, `header`, `contentType`, `spec` 은 요청 쪽에도 있어서, 이것까지 더하면 단언 없는 테스트가 통과한다. 확인이 `.then().spec(responseSpec)` 뿐인 테스트는 알려진 오탐이다.
- 워크플로에 `RUN_PMD: 'false'` 를 주면 PMD를 건너뛴다(정규식 규칙만 돌고 빌드하지 않는다).

## PR에 Semgrep 검사 걸기 (restassured-semgrep)

1. 테스트 저장소의 `.claude/skills/` 아래에 `skills/restassured-semgrep` 을 넣는다.
2. `skills/restassured-semgrep/assets/restassured-semgrep.yml` 을 `.github/workflows/` 에 복사한다.
3. REST Assured 테스트를 바꾸는 PR을 연다. 바뀐 `.java` 파일 가운데 `io.restassured` 를 import하는 것만 검사하고, 추가된 줄에서 나온 것만 센다(파일 전체를 보려면 `SCOPE: files`).

차단 규칙은 느슨한 상태 코드(`ra-loose-status-code`), 단언 없는 `.then()`(`ra-then-without-assertion`), AssertionError 삼키기(`ra-swallowed-assertion-error`), 토큰 리터럴(`ra-hardcoded-bearer-token`), 그리고 규칙 이름과 이유 없이 추가한 `// nosemgrep` 이다. 나머지 규칙 12개는 경고(주석)다. 결과는 SARIF로도 저장한다. `UPLOAD_SARIF: 'true'` 를 주면 GitHub code scanning으로 보낸다(비공개 저장소는 GitHub Code Security가 필요하다).

한계: Semgrep은 코드의 모양을 볼 뿐 명세를 모른다. Semgrep OSS는 다른 파일로 이어지는 호출을 따라가지 않으므로, 단언을 헬퍼 메서드로 옮긴 테스트에서 `ra-status-only` 오탐이 날 수 있다. Semgrep 1.189.0으로 시험했다. 로컬에서 돌리는 법:

```bash
pip install semgrep
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --base origin/main   # 또는 --all
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --error-level error --exclude-rule ra-no-error-case-in-class --all
```

- `--exclude-rule ID`(워크플로는 `EXCLUDE_RULES`): `rules/restassured.yml` 을 고치지 않고 특정 규칙을 뺀다. 여러 번 쓰거나 쉼표로 잇는다. 모르는 규칙 이름을 주면 종료 코드 2로 실패한다.
- `--error-level error`(`ERROR_LEVEL: error`): 차단 오류만 보여 준다. 기본값 `warn` 은 오류와 경고를 모두 보여 준다. 표시만 거르는 옵션이다. 종료 코드는 언제나 차단 규칙을 찾았는지로만 정해진다.
- `--on-parse-error fail`(`ON_PARSE_ERROR: fail`), `--on-conditional-rethrow fail`(`ON_CONDITIONAL_RETHROW: fail`): 경고로 끝내지 않고 종료 코드 2로 실패시킨다. 기본값은 둘 다 `warn` 이다.
- SARIF에도 `--scope`, `--exclude-rule`, `--error-level`(`metadata.gate` 기준)이 똑같이 적용되고 `ra-nosemgrep-without-reason` 이 들어간다.

### 대상을 넓히고 헬퍼를 알아보게 하기 (restassured-index-*)

기본으로는 `io.restassured` 를 import하는 파일만 검사한다. 그래서 부모 클래스나 헬퍼를 거쳐 REST Assured를 쓰는 테스트는 빠진다. 별도 도구 두 개가 게이트에 줄 대상 목록과 단언 헬퍼 목록을 만든다.

| | restassured-index-source | restassured-index-jdeps |
|---|---|---|
| 읽는 것 | `.java` 소스(JavaParser, 심볼 해석) | 컴파일된 테스트 클래스(`jdeps`, `javap`) |
| 저장소 빌드 | 필요 없음 | 필요함(`mvn test-compile` / `gradle testClasses`). 클래스가 없으면 안내를 내고 종료 코드 2 |
| 찾는 것 | import, 부모 클래스와 헬퍼를 거친 사용, `given()...then()` 모양으로 알아보는 래퍼 라이브러리 | `io.restassured` 에 의존하는 모든 클래스. 외부 jar를 거친 것도 찾는다 |
| 놓치는 것 | 해석하지 못한 외부 jar의 헬퍼, 생성된 코드(Lombok), 리플렉션 | 빌드에 들어가지 않는 소스(`index.json` 에 적는다), 인라인된 상수, 리플렉션 |
| 속도(예제 저장소 10개) | 저장소당 약 1초 | 저장소당 빌드 30초~2분 30초, 그 뒤 약 1초 |

```bash
bash skills/restassured-index-source/scripts/ra-source-index.sh --root . --out ra-index
#   또는: mvn -q -DskipTests test-compile && python3 skills/restassured-index-jdeps/scripts/ra_jdeps_index.py --root . --out ra-index
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --base origin/main \
  --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
```

`--targets` 는 검사할 파일을 더한다. PR 모드에서는 그대로 바뀐 파일과 추가된 줄만 본다. `--assert-helpers` 는 목록의 헬퍼를 부르는 메서드에서 `ra-status-only` 를 끈다. 차단 규칙은 그대로다. 두 도구 모두 `assets/` 폴더에 `restassured-semgrep.yml` 을 대신하는 PR 워크플로 템플릿이 있다.

## OpenAPI 계약 검사 (openapi-contract-filter)

1. `com.atlassian.oai:openapi-request-validator-restassured:3.0.0` 을 테스트 범위로 추가하고(Java 21 이상. Java 8~17은 `swagger-request-validator-restassured:2.46.1`), `assets/` 의 확장을 테스트 소스에 복사한다. 테스트 클래스는 고치지 않는다. JUnit 자동 감지가 확장을 등록한다. Maven과 Gradle 설정은 `references/wiring.md` 에 있다.
2. 떠 있는 서버를 상대로 `-Dcontract.spec=<경로 또는 URL>`(또는 `CONTRACT_SPEC`)을 주고 테스트를 돌린다. 명세를 어긴 응답이 오면 테스트의 단언이 통과해도 그 테스트는 실패한다.
3. CI에서는 `assets/openapi-contract.yml` 을 `.github/workflows/` 에 복사한다. PR마다 돌고, 명세와 base URL을 입력해 손으로도 돌린다. 서버를 먼저 띄우게 할 수 있다. 계약 위반이 있거나 검증된 호출이 하나도 없으면 실패한다.

한계: 테스트가 부른 호출만 검사한다. 명세가 느슨하면(`required` 가 없거나 오류 응답이 없으면) 잘못된 응답도 통과한다. 업무 값은 보지 않는다. 요청 쪽 검사는 기본이 WARN이라, 일부러 잘못된 요청을 보내는 테스트도 돌릴 수 있다. 명세에 없는 경로와 메서드는 그대로 오류다.

## 규칙 커버리지와 단언 커버리지 (business-rule-coverage, response-assertion-coverage)

테스트가 코드를 지나갔다는 것만으로는 점수를 주지 않는 지표 두 가지다.

- **업무 규칙 커버리지** = 충족한 규칙 / 뽑아낸 규칙. 테스트가 그 규칙에 걸리게 했고, 같은 엔드포인트의 다른 거절과 구분되는 것을 단언했으면 충족이다. 그 상태 코드를 내는 규칙이 거기에 하나뿐이면 상태 코드로 충분하고, 아니면 메시지나 오류 코드를 봐야 한다. 오류 응답이 다른 규칙과 똑같은 규칙은 `indistinguishable` 로 보고한다. 이때는 테스트보다 응답을 먼저 고친다.
- **응답·상태 단언 커버리지** = 값으로 확인한 응답 필드 / 성공 응답의 모든 필드, 그리고 쓰기 뒤에 다시 읽어 확인한 엔티티 필드 / 바뀐 모든 필드.

```bash
bash skills/business-rule-coverage/scripts/rule-coverage.sh --root . --out rule-coverage                     # 정적 모드
bash skills/business-rule-coverage/scripts/rule-coverage.sh --root . --exec-dir build/pjacoco \
     --classes build/classes/java/main --out rule-coverage                                                  # pjacoco 테스트별 .exec 사용
bash skills/business-rule-coverage/scripts/rule-graph.sh --root . --exec-dir build/pjacoco \
     --classes build/classes/java/main --out rule-coverage                                                  # 위와 같은 판정 + 도메인별 보고서
bash skills/response-assertion-coverage/scripts/assertion-coverage.sh --root . --out assertion-coverage
```

`rule-graph.sh` 는 규칙, 테스트, 단언을 jQAssistant 바이트코드 그래프에 얹어 엔티티별로 묶는다(`domain-report.md`). 빌드된 클래스가 필요하고, 처음에 jQAssistant 140MB를 받는다. 판정은 `rule-coverage.sh` 와 같다. pjacoco를 붙여 돌린 spring-petclinic에서는 Reservation이 27개 중 1개, Owner가 10개 중 5개 충족이었다.

두 도구는 파서(JavaParser, 클래스패스 없음)를 `qualityskills.springcov.core` 에서 함께 쓴다. 따로 설치할 수 있게 스킬 폴더마다 사본을 두고, 자체 테스트가 두 사본이 같은지 확인한다.

`success-rules-joern.sh` 는 **성공 규칙**도 센다. 요청을 거절하지 않으면서 응답 값, 저장되는 값, 목록에 들어갈 항목을 정하는 조건이다(`success-report.md`). 코드 그래프 도구 [Joern](https://joern.io)으로 찾는다. 처음에 1.8GB를 받고 돌릴 때마다 30초쯤 걸린다. 거절 규칙과 다른 숫자이고 `--min-ratio` 에 들어가지 않는다. spring-petclinic에서는 12개 중 5개 충족이었다. 설명은 [Joern으로 성공 규칙 찾기](skills/business-rule-coverage/references/success-rules-joern.md)에 있다.

```bash
bash skills/business-rule-coverage/scripts/success-rules-joern.sh --root . --out rule-coverage
```

사람이 만든 목록과 비교한 정확도다. 대상은 공개 예제 저장소 13개(backend-samples 5개, spring-petclinic, tainted-spring 7개)이고, 목록은 별도 작성자가 도구의 출력을 보기 전에 코드에서 만들었다.

| | 이 목록으로 조정하기 전 | 조정한 뒤 |
|---|---|---|
| 찾은 규칙 (목록에 183개) | 정밀도 1.000, 재현율 0.978 | 183 / 183 |
| 클라이언트가 받는 상태 코드 | 154 / 162 = 95.1% | 164 / 166 = 98.8% |
| 규칙이 스스로 구분되는지 (상태 코드 / 토큰 / 안 됨) | 146 / 162 = 90.1% | 159 / 166 = 95.8% |
| 응답 필드 (목록에 285개, 엔드포인트 36개) | 정밀도 0.993, 재현율 0.968 | 285 / 285 |
| 값으로 확인한 필드 (목록에 57개) | 정밀도 1.000, 재현율 0.981 | 57 / 57 |
| 쓰기가 바꾸는 엔티티 필드 (목록에 72개) | 정밀도 0.791, 재현율 0.736 | 정밀도 0.873, 재현율 0.861 |
| 바뀐 필드를 테스트가 다시 읽은 것 (목록에 8개) | 정밀도 0.833, 재현율 0.625 | 정밀도 1.000, 재현율 0.625 |

"조정한 뒤" 열은 고칠 때 기준으로 삼은 바로 그 목록으로 잰 값이라 상한으로 봐야 한다. 목록도 도구와 같은 규칙 정의로 만들었다. 정적 모드는 "걸렸다"를 실제보다 많이 센다. spring-petclinic에서 상태 코드만 확인한 규칙을 13개로 보고했지만, 테스트별 커버리지로 보면 3개였다. 게이트에는 커버리지 모드를 쓴다.

## 테스트 판정 (claim-mutation-judge)

위의 게이트들은 테스트 코드의 모양을 본다. 제품 코드를 읽어야 드러나는 빈 테스트도 있다. 쓰기 뒤에 다시 읽지 않는 테스트, 반대 경우의 응답에도 나오는 문자열을 확인하는 테스트, 다른 규칙이 같은 상태 코드로 먼저 거절하는 입력을 쓰는 오류 테스트가 그렇다. `claim-mutation-judge` 는 테스트 메서드마다 한 가지를 묻는다. 이 테스트가 지킨다고 말하는 코드에 어떤 결함이 생기면 테스트가 실패하는가?

한 번 돌리면 두 단계를 거친다. 모드는 없다.

1. **읽기.** 서로 독립인 서브에이전트 세션 두 개가 각각 테스트와 제품 코드를 읽는다. 테스트 메서드마다 그 테스트가 지킨다고 말하는 결함을 고르고 제품 코드의 줄, 바꾼 뒤의 줄, 테스트가 실패할지 통과할지의 예측을 적는다. 이 세션들은 읽기만 한다. 저장소에 쓰지 않고, 테스트를 돌리지 않고, 서버를 띄우지 않고, 네트워크를 쓰지 않는다. 고를 결함이 없는 테스트에는 이유를 적는다(제품 코드를 찾지 못함, 결함이 밖에서 보이지 않음, 외부 라이브러리 안의 동작).
2. **돌리기.** 스킬을 부른 세션이 고른 결함을 합친다. 테스트, 제품 코드의 줄, 바꾼 줄이 모두 같으면 후보 하나다. 결함을 하나씩 버릴 사본에 넣고 그 테스트만 돌린다. 기본은 3번이고 `N` 번으로 바꿀 수 있다. 테스트가 실제로 돌지 않은 회차는 세지 않는다. 결과는 넷 중 하나다. `passed` 는 결함이 밖에서 보이는데도 테스트가 통과한 것이다. `failed` 는 테스트가 지킨다고 말한 것을 확인하는 단언에서 실패하고, 결함을 빼면 다시 통과한 것이다. 나머지는 `inconclusive` 와 `not-run` 이다. 작업 트리는 바꾸지 않는다. 이 단계는 결함마다 서비스를 빌드하고 띄운다(포트, 경우에 따라 Docker, 의존성 내려받기).

판정은 돌린 결과에서만 나온다. 결함이 있는데 테스트가 통과했으면 `does-not-guard`, 돌려 본 결함 모두에서 실패했으면 `guards`, 돌리지 못했으면 이유와 함께 `unverified` 다. 읽기 세션의 예측은 결과 옆에 보여 줄 뿐 판정으로 세지 않는다. 서비스를 로컬에서 띄울 수 없으면 모든 테스트가 `unverified` 다.

지금 있는 프로필은 둘이다. Java REST Assured 블랙박스 API 테스트와, 배치 잡 블랙박스 테스트(초안. 프로세스 실행이나 스케줄러로 시작하고 DB, 파일, 잡 이력에서 결과를 읽는다)다. 다른 종류의 테스트는 나중에 프로필 파일을 더한다. 맞는 프로필이 없는 파일은 목록에만 적고 판정하지 않는다.

쓰려면 `skills/claim-mutation-judge` 를 에이전트의 스킬 폴더에 복사하고([설치](#설치) 참고), 테스트와 제품 코드가 있는 저장소에서 에이전트에게 시킨다. 예: "claim-mutation-judge로 `src/test/java/api` 아래 테스트를 확인하고 결과는 `/tmp/cmj-out` 에 넣어 줘". 에이전트가 읽기 세션 두 개를 띄우고, 고른 결함을 합쳐 돌리고, `judge.md` 를 쓴다. 절차와 JSON 형식은 `SKILL.md` 에 있다.

읽기 세션은 고른 결함을 JSON으로 쓰고, 부른 세션은 돌려서 본 것을 `confirmations.json` 으로 쓴다. 스크립트가 이것을 확인해 보고서를 만든다. 아래 경로는 이 저장소 기준이고, 설치한 뒤에는 스킬 폴더 아래에 있다.

```bash
python3 skills/claim-mutation-judge/scripts/judge_report.py run1.json run2.json \
  --root . --confirmations confirmations.json --out-json judge.json --out-md judge.md
```

`--confirmations` 없이 돌리면 후보와 id를 보여 준다. 스크립트가 하는 일은 이렇다.

- 인용한 단언이나 제품 코드의 줄이 파일에 없으면(앞뒤 2줄까지 찾는다) 그 결함을 뺀다. `--root` 밖의 경로는 열지 않는다.
- 두 세션이 고른 것을 합친다.
- 기록마다 아는 후보를 가리키는지, 앞뒤가 맞는지(통과 횟수와 돌린 횟수, 실패한 줄이 실제로 있는지) 확인한다.
- 어느 세션도 다루지 않은 테스트 메서드를 적는다. 보고서 머리에는 범위의 테스트 메서드 가운데 몇 개를 봤고 결함을 몇 개 돌렸는지 나온다.

종료 코드 0은 보고서를 썼다는 뜻이다. 2는 입력이나 옵션이 틀렸거나, 출력 파일을 쓸 수 없거나, 어느 실행에도 테스트 항목이 없다는 뜻이다. 지적이 있다고 실패하지는 않는다. 보고서는 권고다. Python 3.8 이상이면 되고 표준 라이브러리만 쓴다.

**PR에서 쓰기.** 에이전트에게 PR 주소가 아니라, PR 헤드를 체크아웃한 저장소와 PR이 바꾼 테스트 파일을 준다. PR의 제목, 본문, 코멘트는 누구나 쓸 수 있는 글이라 에이전트가 읽지 않게 한다. `changed_tests.py` 가 바뀐 테스트 파일을 추리고(Git만 쓰고 저장소에는 쓰지 않는다) 에이전트에게 줄 요청문을 만든다. 테스트가 있는 저장소에서 PR 헤드를 체크아웃하고 돌린다.

```bash
# 한 번만: 스킬을 그 저장소에 복사한다 (경로는 이 저장소를 받아 둔 곳)
mkdir -p .claude/skills && cp -r /path/to/quality-skills/skills/claim-mutation-judge .claude/skills/

SKILL=.claude/skills/claim-mutation-judge
out="$(mktemp -d)"                       # 결과는 저장소 밖에 둔다
git fetch origin main                    # 기준 브랜치가 로컬에 있어야 한다 (CI: fetch-depth: 0)
python3 "$SKILL/scripts/changed_tests.py" --root . --base origin/main \
  --results-dir "$out" --repeat 3 --format prompt --prompt-out "$out/request.txt"
ls "$out"        # request.txt가 없으면 바뀐 테스트 파일이 없는 것이고, 판정할 것도 없다
# request.txt를 에이전트에게 준다 (이 저장소에서 새로 연 세션에 붙여 넣는다). 보고서는 $out/judge.md
```

- `changed_tests.py` 는 stderr에 비교한 기준 커밋과 헤드 커밋을 적는다. 의도한 커밋인지 확인한다. `--format json` 은 무시한 파일까지 보여 준다.
- 에이전트가 서브에이전트 세션을 띄울 수 없으면 `--format judge-prompt --result "$out/run1.json"`(그리고 `run2.json`)으로 읽기 세션마다 요청문을 하나씩 만든다. 각각 새 세션에 주고, 두 결과를 결함을 돌릴 세션에 넘긴다(`references/confirm.md`).
- `judge.md` 는 PR 코멘트로 올린다. 권고일 뿐 PR을 실패시키지 않는다.
- 모두 `guards` 인 보고서는 돌려 본 결함에서 테스트가 실패했다는 뜻이다. 테스트가 충분하다는 뜻은 아니다. 올릴지 말지는 팀이 정한다.
- 확인 단계는 PR의 코드를 실행한다. 같은 저장소에서 올린 PR에만 쓴다.
- 제품 코드만 바꿔서 기존 테스트가 그 줄을 지키지 못하게 된 PR은 바뀐 테스트 파일이 없어 판정하지 않는다.
- `skills/claim-mutation-judge/assets/claim-mutation-judge.yml` 은 이 순서를 그대로 하는 GitHub Actions 템플릿이다. 에이전트를 띄우는 명령(`JUDGE_AGENT_CMD`)은 직접 정한다. 이 저장소에서 GitHub에 올려 돌려 본 적은 없다.

한계: 스크립트는 인용한 줄이 있는지, 기록의 앞뒤가 맞는지만 확인한다. 정말 돌렸는지, 결함을 고른 이유가 옳은지는 확인하지 못한다. 시도한 결함에 대해서만 말하므로, `guards` 인 테스트도 다른 결함에서는 통과할 수 있다. 돌리지 않으면 판정이 없다. 시간, 순서, 무작위 값에 기대는 테스트는 한 번 통과하고 다음에 실패할 수 있으니 `--repeat`(기본 3)을 올린다. 비용은 결함 수와 테스트 수에 따라 는다. 결함마다 빌드하고 서비스를 띄우고, 테스트마다 처리 코드를 두 번 읽기 때문이다.

## 빠진 입력 찾기 (extract-factors)

위의 도구들은 이미 있는 테스트와 규칙을 본다. `extract-factors` 는 아무도 써 보지 않은 입력을 찾는다. 에이전트가 엔드포인트마다 테스트가 바꾸는 팩터(필드, 헤더, DB 상태, 대역의 응답, "이미 있는 id인지" 같은 관계)와 쓴 값을 적고, 코드와 스키마가 받는 값과 비교한다. 빠진 입력 가운데 유망한 것은 직접 띄운 서비스에 보내 본다.

쓰려면 `skills/extract-factors` 를 에이전트의 스킬 폴더에 복사하고([설치](#설치) 참고) 에이전트에게 시킨다. 예: "extract-factors로 `src/test/java/api` 아래 테스트가 안 써 본 입력을 찾아 결과를 `/tmp/ef-out` 에 넣어 줘". 결과 폴더에 `factors.md` 를 쓰고 저장소는 바꾸지 않는다. 응답만으로 구분되지 않는 실패가 있으면 서비스를 맡은 팀에 줄 `error-code-report.md` 도 쓴다. 둘 다 쓰기만 하고 보내지 않는다. 후보를 보내 보려면 저장소의 코드를 빌드하고 실행해야 한다. 믿을 수 있는 코드에만 쓰고, 포크에서 온 PR에는 쓰지 않는다.

가능하면 `business-rule-coverage` 를 먼저 돌린다. 모델 없이 몇 초 만에 테스트가 없는 규칙을 찾아 준다. `extract-factors` 는 아직 코드에 규칙이 없는 것을 찾는 데 쓴다.

지금까지 확인한 것은 예제 Spring 서비스 9개로 한 실험 한 번에서 나왔다(서비스와 설정마다 한 번씩 실행).

- 역추출을 쓴 실행에서만 나온 결함 의심이 27건이었다. 코드를 읽어 확인하니 15건이 결함이었고, 11건은 규칙을 정해야 했고, 1건은 의도한 동작으로 보였다. 15건 가운데 12건은 역추출 단계나 그 뒤에 처음 나왔다. 예: 만들기 요청이 이미 있는 행을 덮어쓴다, DB가 대소문자를 구분하지 않아 외부 계정 두 개가 합쳐진다, 비밀번호를 빼도 된다.
- 역추출을 더하면 테스트가 잡는 주입 결함의 비율이 오르는지는 판단하지 못했다. 차이가 난 서비스가 너무 적었다. 테스트가 아예 없는 기능은 찾지 못한다.
- 실험에 없던 공개 예제 하나에 한 번 써 봤다. 결함 의심 8건이 나왔고, 8건 모두 코드와 맞았다. 예를 들어 제목이 같은 글을 두 개 만들 수 있고, 그 뒤로 그 제목을 읽으면 매번 500이 난다. 서비스 하나로 본 결과다.

## 부하 테스트 스크립트 (k6-load-test, locust-load-test, jmeter-load-test)

스킬마다 테스트 설정을 물어 설정 파일로 쓰고, Python 생성기로 Jinja2 템플릿을 채운다. 결과는 스크립트 하나와 [Distributed Load Testing on AWS](https://aws.amazon.com/solutions/implementations/distributed-load-testing-on-aws/)에 올릴 ZIP 패키지다. 스킬 폴더에서 돌린다.

```bash
pip install "jinja2>=3.1.0"
python3 scripts/generate_k6.py --config assets/example-config.json --output ~/loadtest-output --no-validate
# ~/loadtest-output/shop-order-flow/shop-order-flow.js, .../shop-order-flow/data/users.csv, ~/loadtest-output/shop-order-flow_k6.zip
```

`generate_locust.py` 와 `generate_jmeter.py` 도 옵션이 같다. `assets/example-config.json` 을 복사해 고쳐 쓴다.

- **필수 키**: `test_name` 과 `base_url`, 그리고 켠 기능의 키다. JWT는 `auth_endpoint`, OAuth2는 `token_url`, CSV 데이터는 `csv_columns`, 각 단계는 `endpoint` 다. 빠지면 생성기가 종료 코드 2로 멈춘다. 나머지 키는 기본값을 쓴다.
- **거부하는 값**: 설정값은 스크립트에 글자 그대로 들어간다. 그래서 그 스크립트 언어에서 문자열을 끝내거나 코드로 실행될 문자, GET/POST/PUT/PATCH/DELETE가 아닌 HTTP 메서드, 경로가 든 테스트 이름과 데이터 파일 이름은 거부한다(종료 코드 2). 거부 목록일 뿐 이스케이프는 아니다. 직접 쓰지 않은 설정으로 만든 스크립트는 돌리기 전에 읽어 본다.
- **JMeter**: 설정 키 몇 개가 다르다(상태 코드는 문자열이고, 대기 시간은 `think_time_ms` 다).
- `--config` 없이 돌리면 생성기가 터미널에서 질문한다.

인증 정보는 스크립트에 쓰지 않는다. 실행할 때 `AUTH_USERNAME`, `AUTH_PASSWORD`, `API_KEY` 나 OAuth2 클라이언트 변수에서 읽는다(JMeter는 같은 이름의 속성).

`--no-validate` 를 주지 않았고 Taurus가 설치돼 있으면(`pip install bzt`), 생성기가 스크립트를 `bzt` 로 10초간 돌린다. 이때 설정의 base URL로 실제 요청이 나간다. 쓰기와 삭제 단계도 나간다.

한계: 자체 테스트는 스크립트가 만들어지고, 문법에 맞고, 기대한 호출이 들어 있는지만 확인한다. k6, Locust, JMeter에서 돌려 본 적은 없다. 응답에서 뽑은 값을 다음 요청에 넣어 주지는 않는다(k6, Locust). `SKILL.md` 마다 끝에 알려진 제한이 있다. JMeter 플랜의 OAuth2, 인증 없이 나가는 정리 호출 같은 것이다.

## 리뷰 봇 (선택)

같은 커밋에 리뷰 모드를 두 번 돌리고, 결정적인 도우미 스크립트로 거른다.

```bash
python3 skills/junit-unslop/scripts/unslop_gate.py --rules skills/junit-unslop/scripts/rules.tsv --base origin/main --format json > gate.json
python3 skills/junit-unslop/scripts/review_intersect.py run1.txt run2.txt --base origin/main --gate gate.json --format markdown > comment.md
```

두 번 모두 나온 지적 가운데, 인용한 근거가 실제 줄과 같고, 추가된 줄에 있고, 게이트가 아직 잡지 않은 것만 남긴다.

## 저장소 구조

```
skills/<skill-name>/      폴더마다 Agent Skill 하나 (SKILL.md, references/, scripts/, assets/)
skills/*-load-test/templates/  부하 테스트 생성기가 채우는 Jinja2 템플릿
skills/restassured-index-source/tool/  JavaParser 인덱스 jar의 Maven 프로젝트 (처음 쓸 때 빌드)
skills/business-rule-coverage/tool/, skills/response-assertion-coverage/tool/  커버리지 jar 두 개의 Maven 프로젝트 (공용 코어를 양쪽에 복사해 둠)
tests/selftest.sh         픽스처로 돌리는 unslop 게이트 자체 테스트 (.github/workflows/selftest.yml이 실행)
tests/test_semgrep_gate.py semgrep_gate.py를 직접 부르는 Python 단위 테스트 (python3 -m unittest discover -s tests -p 'test_*.py')
tests/semgrep-selftest.sh Python 단위 테스트 + Semgrep 규칙 테스트 + 같은 픽스처로 돌리는 Semgrep PR 게이트
tests/openapi-selftest.sh 스텁 서버로 돌리는 계약 필터 (정상, 위반, 명세 없음), REST Assured 5와 7
tests/index-selftest.sh   tests/index-sample에 restassured-index 도구 두 개를 돌리고, 각 인덱스로 Semgrep 게이트 실행
tests/judge-selftest.sh   픽스처 저장소에서 judge_report.py를 별도 프로세스로 실행 (사례는 tests/judge_e2e_cases.py)
tests/test_judge_report.py, tests/test_changed_tests.py, tests/test_judge_skill_files.py  judge_report.py, changed_tests.py, claim-mutation-judge 스킬 폴더의 단위 테스트
tests/test_extract_factors_skill_files.py  extract-factors 스킬 폴더 확인 (머리말, 링크, 판정 이름)
tests/make-fixture-repo.sh 게이트 테스트가 쓰는 임시 git 저장소를 만든다 (기준 브랜치 + PR 브랜치)
tests/fixtures/           예제 테스트 파일의 기준 버전과 PR 버전
tests/openapi-sample/     계약 필터용 예제 명세, 스텁 서버, Maven 테스트 프로젝트
tests/index-sample/       예제 Maven 테스트 프로젝트 (부모 클래스, 헬퍼, 빌드 밖의 생성 테스트)
tests/springcov-selftest.sh tests/springcov-sample에 커버리지 도구 두 개를 실행 (정적, 테스트별 줄 목록 사용)
tests/springcov-sample/   예제 Spring 서비스 소스와 블랙박스 테스트 (빌드하거나 실행하지 않음)
tests/success-rules-sample/ 성공 규칙용 예제 서비스 소스와 블랙박스 테스트 (빌드하거나 실행하지 않음)
tests/success_rules_summary.py, tests/make_large_service.py  성공 규칙 자체 테스트가 쓰는 도우미 (결과 요약, 아주 큰 메서드 만들기)
tests/rule-graph-selftest.sh tests/rule-graph-sample을 컴파일하고 rule-graph.sh를 실행 (도메인 묶음, 판정 대조, 오래된 클래스, 멀티 모듈. jQAssistant를 받음)
tests/rule-graph-sample/  예제 Spring 서비스 (컴파일만 하고 실행하지 않음)
tests/judge-fixtures/     judge_report.py 테스트가 인용하는 작은 저장소 (제품 코드, 테스트, 헬퍼)
tests/loadtest-selftest.sh 부하 테스트 생성기 세 개를 예시 설정으로 별도 프로세스에서 실행 (사례는 tests/loadtest_cases.py, Jinja2 필요)
tests/success-rules-joern-selftest.sh  tests/success-rules-sample에 success-rules-joern.sh를 실행 (찾은 규칙과 판정, 같은 결과가 다시 나오는지, 읽지 못한 코드 알림. Joern을 받음)
tests/expected/           스킬마다 기대하는 결과
```

스킬을 더하려면 `skills/<new-name>/SKILL.md` 를 만든다. 게이트가 있으면 픽스처와 기대 결과 파일도 더한다.
