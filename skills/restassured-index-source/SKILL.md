---
name: restassured-index-source
description: Finds which Java test files really use REST Assured by parsing the source (JavaParser with symbol resolution), with no build. Catches tests that call REST Assured through a base class or helper with no io.restassured import, and generated tests that use an external wrapper library (by the given()/when()/then() chain shape). Also lists assertion helpers (methods that check a response they are given) so restassured-semgrep stops reporting status-only false positives in tests that call them. Writes targets.txt and helpers.txt for restassured-semgrep --targets / --assert-helpers. Use when restassured-semgrep or restassured-unslop skips test files, when tests reach REST Assured through helpers or base classes, or to widen a REST Assured gate without building the project.
compatibility: Java 17+ to run. Maven and Maven Central once, to build the tool jar (or set RA_SOURCE_INDEX_JAR). Parses Java up to 21 syntax. No build of the target project, no network at run time.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# REST Assured 대상 찾기 (소스 파싱)

restassured-semgrep(와 restassured-unslop)은 `io.restassured` 를 import하는 파일만 검사한다. 공통 부모 클래스나 헬퍼가 REST Assured를 감싸면 정작 테스트 파일에는 import가 없어 통째로 빠진다. 이 스킬은 소스를 파싱해 **REST Assured에 닿는 테스트 파일 목록**과 **단언 헬퍼 목록**을 만든다. 빌드는 필요 없다.

같은 일을 컴파일된 클래스로 하는 도구는 restassured-index-jdeps 다. 둘은 서로 독립이고, 고르는 기준은 아래 "언제 어느 쪽" 에 있다.

## 1. 돌리기

대상 저장소 루트에서, 스킬 폴더 기준 경로로:

```bash
bash scripts/ra-source-index.sh --root . --out ra-index        # 첫 실행 때 도구 jar를 빌드 (Maven 필요)
python3 ../restassured-semgrep/scripts/semgrep_gate.py --all \
  --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
```

- 출력 (`--out` 폴더): `targets.txt` (검사할 파일, 루트 기준 경로), `helpers.txt` (단언 헬퍼 메서드 이름), `index.json` (파일마다 이유, 헬퍼 위치, 파싱 오류).
- 종료 코드: 0 정상, 2 사용법 오류나 `.java` 파일 없음.
- 저장소당 1초 안팎이다 (테스트 파일 30개 이하 기준).

## 2. 대상 판정 이유 (index.json의 reason)

| reason | 뜻 |
|---|---|
| `import` | 파일이 `io.restassured` 를 import |
| `resolved` | import는 없지만 심볼 해석으로 호출이나 변수가 REST Assured 타입임을 확인 (부모 클래스의 `api()` 가 `RequestSpecification` 을 돌려주는 경우 등) |
| `name` | 해석은 못 했지만 같은 이름의 저장소 내 메서드가 모두 REST Assured 타입을 돌려줌, 또는 `--ra-method` 로 지정한 이름 |
| `shape` | 타입을 전혀 모르지만 `given()` 뒤에 `when/contentType/body...`, `then()` 뒤에 `statusCode/body...` 가 이어지는 REST Assured 모양 (외부 래퍼 라이브러리를 쓰는 생성 테스트) |

`--include-indirect` 를 주면 REST Assured 타입은 없고 대상 메서드나 대상 클래스만 쓰는 파일도 넣는다 (기본은 뺀다: Semgrep 규칙이 REST Assured 체인을 보므로 걸릴 것이 거의 없다).

## 3. 단언 헬퍼

테스트 메서드나 `@BeforeEach` 같은 생명주기 메서드가 아니고, 파라미터를 받아 그 값을 단언하는 메서드다.

- `assert`: `assertThat`/`assertEquals` 등의 인자에 파라미터가 들어감
- `response`: REST Assured 응답 타입 파라미터에 `body/jsonPath/extract/path/as` 등을 호출
- `calls-helper`: 파라미터를 넘겨 다른 헬퍼를 부름 (고정점 반복)

REST Assured에 닿는 파일에 선언된 헬퍼만 낸다 (관계없는 단위 테스트 헬퍼 이름이 규칙을 끄지 않게). `semgrep_gate.py --assert-helpers` 는 이 이름을 부르는 메서드 안에서만 `ra-status-only` 를 끈다. 차단 규칙 4개와 다른 경고 규칙은 그대로다.

## 4. 언제 어느 쪽

- **빌드가 안 되거나 느린 저장소, 빌드에 들어가지 않는 생성 테스트**: 이 스킬.
- **빌드가 되고, 외부 jar의 헬퍼가 REST Assured 타입을 돌려주는 경우**: restassured-index-jdeps 가 더 정확하다. 이 스킬은 외부 jar 타입을 모르면 `shape` 나 `--ra-method` 로만 잡는다 (`--jar` 로 jar를 주면 해석한다).
- 둘 다 돌려 `targets.txt` 를 합쳐도 된다 (`sort -u`).

## 5. 못 잡는 것

[한계](references/limits.md)를 먼저 읽는다. 요약: 리플렉션·동적 호출, Lombok 등 어노테이션 처리로 생기는 코드, 람다 안에 감춘 단언 헬퍼, 외부 jar 안의 헬퍼, 파싱 못 한 파일(index.json `parse_errors`).

## 6. CI에 넣기

1. 이 스킬 폴더와 restassured-semgrep 을 대상 저장소 `.claude/skills/` 아래에 넣는다.
2. `assets/restassured-semgrep-source-index.yml` 을 `.github/workflows/` 에 복사한다. 기존 restassured-semgrep.yml 대신 쓴다 (둘 다 두면 같은 검사가 두 번 돈다).
3. PR마다 도구 jar를 빌드(Maven 캐시)하고, 인덱스를 만든 뒤, PR이 바꾼 줄만 검사한다. 인덱스 파일은 빌드 산출물로 남는다.
