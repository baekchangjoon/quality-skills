# Joern으로 성공 규칙 찾기

[성공 규칙](success-rules.md)을 [Joern](https://joern.io)으로 찾는다. Joern은 소스를 코드 그래프로 바꾸고, 어떤 조건 때문에 어떤 줄이 실행되는지와 값이 어디로 가는지를 계산한다. `joern/success-rules.sc` 가 그 그래프에서 규칙을 고르고, 테스트와 맞춰 판정하는 일은 `rule-coverage.sh` 가 한다. LLM을 부르지 않고, 같은 소스면 같은 결과가 나온다.

## 필요한 것

- **Java 17 이상.** 21에서 돌려 보았다.
- **디스크와 내려받기:** 처음 한 번 Joern 4.0.722 배포판 1.8GB를 받는다. Java에 쓰는 부분만 풀어 200MB가 `~/.cache/quality-skills/` 에 남는다. 받는 동안은 2GB쯤 비어 있어야 한다. 버전과 SHA-512는 스크립트에 고정했다.
- **메모리:** 작은 서비스(클래스 60개쯤)에서 0.8GB를 썼다. 모자라면 `JOERN_XMX=8g` 처럼 늘린다.
- `curl`, `unzip`, 그리고 `rule-coverage.sh` 가 쓰는 Maven. 대상 서비스는 빌드하지 않아도 된다.
- 배포판은 Linux와 macOS(x86_64, arm64)용이 있다. 직접 돌려 본 것은 Linux x86_64뿐이다.

## 돌리기

```bash
git clone https://github.com/baekchangjoon/quality-skills ~/quality-skills
SKILL=~/quality-skills/skills/business-rule-coverage

cd /path/to/my-service

# 정적 모드
bash $SKILL/scripts/success-rules-joern.sh --root . --out rule-coverage

# 커버리지 모드 (pjacoco가 남긴 .exec 폴더. 컴파일된 클래스가 필요하다)
bash $SKILL/scripts/success-rules-joern.sh --root . --exec-dir /tmp/pjacoco-out --out rule-coverage
```

`rule-coverage.sh` 의 옵션을 모두 그대로 받는다(`--tests`, `--classes`, `--prefix-map`, `--min-ratio` 등). 거절 규칙 결과(`report.md`, `rules.json`)도 함께 나오고, 그 숫자는 `rule-coverage.sh` 만 돌렸을 때와 같다.

| 환경 변수 | 뜻 |
|---|---|
| `JOERN_HOME` | 이미 풀어 둔 `joern-cli` 폴더. 주면 내려받지 않는다. 사내망에서는 배포판(`joern-cli-linux-x86_64.zip` 등)을 따로 받아 풀고 이것으로 지정한다 |
| `JOERN_XMX` | Joern이 쓸 메모리. 예: `8g` |

걸리는 시간은 대부분 Joern이 쓴다. spring-petclinic에서 27초쯤이다.

테스트만 고치고 다시 볼 때는 그래프를 새로 만들지 않아도 된다. 앞에서 만든 규칙 목록을 넘기면 1초 안팎에 끝난다. 소스를 고쳤으면 처음부터 돌린다.

```bash
bash $SKILL/scripts/rule-coverage.sh --root . --success-from rule-coverage/joern/candidates.json --out rule-coverage
```

## 결과

| 파일 | 내용 |
|---|---|
| `success-report.md`, `success-rules.json` | 규칙과 판정. 읽는 법은 [성공 규칙](success-rules.md#결과-파일) |
| `report.md`, `rules.json` | 거절 규칙. 달라지는 것이 없다 |
| `joern/candidates.json` | Joern이 찾은 규칙(판정 전) |
| `joern/parse.log`, `joern/query.log` | Joern의 로그 |

| 종료 코드 | 뜻 |
|---|---|
| 0 | 정상 |
| 1 | `--min-ratio` 미달 (거절 규칙 기준) |
| 2 | 사용법 오류, 소스나 Java가 없음 |
| 3 | 내려받기나 Joern 실행 실패 |
| 4 | 끝났지만 **읽지 못한 코드가 있음.** `success-report.md` 맨 위의 표에 파일과 메서드가 나온다 |

4를 따로 둔 까닭이 있다. Joern은 아주 큰 메서드의 데이터 흐름을 건너뛰거나 파일을 빠뜨리고도 정상 종료한다. 그대로 두면 "규칙 0개" 가 "규칙이 없다" 로 읽힌다.

## CI에 넣기

1. 이 스킬 폴더를 대상 저장소 `.claude/skills/` 아래에 넣는다.
2. `assets/success-rules-joern.yml` 을 `.github/workflows/` 에 복사한다. Joern은 캐시에 두므로 처음 한 번만 내려받는다.
3. 성공 규칙 숫자는 체크를 실패시키지 않는다. 읽지 못한 코드가 있으면(종료 코드 4) 경고만 남긴다. 실패로 만들려면 `FAIL_ON_SKIPPED: 'true'` 로 바꾼다.

## 못 잡는 것

[성공 규칙](success-rules.md)의 "못 잡는 것" 에 더해 다음이 있다.

- **아주 큰 메서드.** 값을 정하는 곳이 4000개를 넘는 메서드는 Joern이 데이터 흐름을 계산하지 않는다. 단순한 `if` 500~1000개가 있는 메서드가 그렇다. 건너뛴 메서드로 알려 준다.
- **객체를 통째로 따라간다.** 생성자에 넣은 값은 생성자가 넣는 필드의 getter로만 나오게 좁혔다. 빌더나 라이브러리 생성자는 좁히지 못해, 상관없는 응답 필드가 바뀌는 값에 섞일 수 있다.
- **응답 필드 이름**은 `return new 레코드(...)`, 핸들러의 `map.put("이름", 값)`, setter에서만 안다. 다른 모양은 `response:` (본문 전체)로 나온다.
- **상위 클래스에 있는 필드**는 바뀌는 값에서 빠질 수 있다.
- `removeIf` 는 세지 않는다.
- **정확도:** petclinic과 backend-samples(order-service)에서 사람이 고른 규칙 21개 중 18개를 찾았다. 놓친 3개는 MyBatis XML이다. 애매한 것을 빼면 19개 중 1개를 잘못 뽑았다(고정 계정 찾기). 이 목록을 보며 고친 뒤의 숫자라 처음 보는 저장소에서는 더 낮을 수 있다.
