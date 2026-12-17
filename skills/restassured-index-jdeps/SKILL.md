---
name: restassured-index-jdeps
description: Finds which Java test files really use REST Assured from the compiled test classes (jdeps class dependencies, javap bytecode), so it sees REST Assured types that arrive through helper return values, base classes or external test libraries with no import in the test file. Also lists assertion helpers (methods that check a response they are given). Needs a build first (mvn test-compile or gradle testClasses) and stops with a clear message when no classes exist. Writes targets.txt and helpers.txt for restassured-semgrep --targets / --assert-helpers. Use when restassured-semgrep skips test files and the project builds, or to cross-check restassured-index-source.
compatibility: JDK 11+ (jdeps, javap) and Python 3. The target project must compile its tests (Maven or Gradle). Class-level dependencies only.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# REST Assured 대상 찾기 (jdeps)

컴파일된 테스트 클래스를 jdeps로 읽어 `io.restassured` 에 의존하는 클래스를 찾고, 그 소스 파일 목록을 만든다. 바이트코드는 메서드 호출마다 소유 타입을 적어 두므로, 테스트 파일에 import가 없어도 부모 클래스의 `api()` 가 돌려준 `RequestSpecification` 을 쓰면 잡힌다. 외부 jar의 헬퍼가 REST Assured 타입을 돌려줘도 잡힌다 (소스 파싱으로는 못 하는 부분).

소스만으로 하는 도구는 restassured-index-source 다. 둘은 서로 독립이다.

## 1. 돌리기

대상 저장소 루트에서:

```bash
mvn -q -DskipTests test-compile        # 또는 ./gradlew testClasses
python3 scripts/ra_jdeps_index.py --root . --out ra-index
# 빌드까지 한 번에: bash scripts/ra-jdeps-index.sh --build --root . --out ra-index
python3 ../restassured-semgrep/scripts/semgrep_gate.py --all \
  --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
```

- 클래스 폴더는 `target/test-classes`, `build/classes/java/test` 를 저장소 아래에서 모두 찾는다 (멀티 모듈 포함). 다른 곳이면 `--classes DIR` (여러 번 가능).
- 클래스가 하나도 없으면 **종료 코드 2** 로 멈추고 빌드 명령을 알려 준다. 빈 목록으로 통과시키지 않는다.
- 출력: `targets.txt`, `helpers.txt`, `index.json`. index.json에는 클래스가 없는 소스(`sources_without_classes`, 빌드 밖 생성 테스트 등), 소스를 못 찾은 클래스, 클래스보다 새로 고친 소스(`stale_sources`, 다시 빌드 필요)도 적는다.

## 2. 판정

- 대상: 클래스(내부 클래스·람다 포함)가 `io.restassured.*` 에 의존하는 소스 파일. 내부 클래스는 바깥 파일로 모은다.
- `--include-indirect`: REST Assured에는 직접 의존하지 않지만 대상 클래스에 의존하는 파일도 넣는다 (고정점).
- 단언 헬퍼 (javap): 테스트·생명주기 어노테이션이 없고 파라미터가 있는 메서드가 파라미터를 읽으면서
  - `assert`: Hamcrest `MatcherAssert`, JUnit `Assertions`, AssertJ, TestNG, Truth, JsonUnit 의 assert 계열을 부름
  - `response`: REST Assured 응답 타입 파라미터를 받고 `body/jsonPath/extract/path/as` 등을 부름
  - `calls-helper`: 파라미터를 읽으며 다른 헬퍼를 부름 (고정점)
  - 대상 클래스의 메서드만 낸다.

## 3. 언제 어느 쪽

- 빌드가 되는 저장소에서 가장 넓게 잡고 싶을 때, 외부 테스트 라이브러리를 쓸 때: 이 스킬.
- 빌드가 안 되거나(JDK 버전, 사내 저장소, 요청 제한) 빌드에 안 들어가는 생성 테스트가 있을 때: restassured-index-source.

## 4. 못 잡는 것

[한계](references/limits.md). 요약: 빌드가 필요하고, 클래스 단위라 메서드 단위 정밀도가 없고, 컴파일 때 인라인된 상수와 리플렉션은 의존으로 남지 않으며, 빌드에 안 들어간 소스는 보지 못한다.

## 5. CI에 넣기

1. 이 스킬 폴더와 restassured-semgrep 을 대상 저장소 `.claude/skills/` 아래에 넣는다.
2. `assets/restassured-semgrep-jdeps-index.yml` 을 `.github/workflows/` 에 복사하고 `JAVA_VERSION` 과 `BUILD` 명령을 저장소에 맞춘다. 기존 restassured-semgrep.yml 대신 쓴다.
3. PR마다 테스트를 컴파일하고(실행은 안 함), 인덱스를 만든 뒤, PR이 바꾼 줄만 검사한다. 컴파일이 실패하면 체크가 실패한다.
