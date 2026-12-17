---
name: junit-unslop
description: Reviews and cleans AI-generated Java unit and slice tests (JUnit 5, Mockito, AssertJ, Spring Boot Test). Finds tests that verify nothing or break easily (no assertions, tautologies, mock echoes, swallowed exceptions, over-mocking, time or order dependence), fixes them with fault-injection proof, and writes a before/after report. Has a read-only review mode that emits evidence-backed findings in a fixed JSON format for a PR review bot, and a deterministic CI gate (changed lines only, block or warn). Use when asked to review, audit, clean up, de-slop or harden JUnit tests, to review a PR's tests, or before merging tests written by an AI agent.
compatibility: Java project built with Gradle or Maven. Needs a shell to run the build and git for diff scope. Python 3 for the CI gate. ripgrep optional.
metadata:
  author: baekchangjoon
  version: "1.1.0"
  language: ko
---

# JUnit unslop

AI가 만든 Java 테스트에서 "초록불이지만 아무것도 검증하지 않는" 테스트와 깨지기 쉬운 테스트를 찾아 고친다. 목표는 테스트 수를 줄이는 것이 아니라, 남는 테스트가 실제 결함을 잡게 만드는 것이다. REST Assured API 테스트는 restassured-unslop 스킬이 맡는다.

## 모드 고르기

- **고치기 모드 (기본)**: 0~5절. 테스트를 직접 고치고 결함 주입으로 확인한다.
- **리뷰 모드**: "리뷰 모드", "review mode", "PR 리뷰만", 봇 실행일 때. 아무것도 바꾸지 않고 [리뷰 모드 문서](references/review-mode.md)의 형식으로 지적만 낸다. 0~5절의 수정·실행 단계는 건너뛴다.
- **CI 게이트 설정**: "CI에 넣어 줘", "워크플로" 요청이면 6절.

## 0. 원칙

- 프로덕션 코드는 사용자가 요청하지 않으면 건드리지 않는다. 테스트가 버그를 드러내면 고치지 말고 보고한다.
- 테스트를 통과시키려고 단언을 약하게 만들지 않는다 (`assertEquals` → `assertNotNull`, `verify` 제거, `@Disabled` 추가 등 금지).
- 삭제보다 수정이 기본이다. 삭제는 근거가 있을 때만 한다: (a) 같은 행위를 다른 테스트가 더 강하게 검증함을 테스트 이름과 단언으로 보여 줄 수 있거나, (b) 목의 반환값만 되돌려 확인하는 등 프로덕션 코드를 전혀 실행하지 않음을 보여 줄 수 있을 때.
- 프로젝트의 기존 컨벤션(AssertJ vs JUnit Assertions, BDDMockito, 네이밍 규칙, `@Nested` 사용 여부)을 따른다. 새 라이브러리를 추가하지 않는다.

## 1. 범위 정하기

- 파일 목록을 주면 그것만 본다.
- 없으면 `git diff --name-only origin/main...HEAD -- '*Test.java' '*Tests.java' '*IT.java'` 로 바뀐 테스트만 본다.
- 각 테스트 클래스가 검증하는 프로덕션 클래스를 찾아 함께 읽는다. 테스트만 보고 판단하지 않는다.

## 2. 기준선 실행

- Gradle: `./gradlew test --tests '<패턴>'` / Maven: `mvn -q test -Dtest='<패턴>'`
- 기록: 실행된 테스트 수, 실패 수, 스킵 수, 소요 시간. 실행된 테스트가 0개면 그 자체를 오류로 보고한다 (패턴 오타, JUnit 4/5 혼용으로 vintage 엔진 누락 등).
- 가능하면 커버리지(JaCoCo)와 PIT 뮤테이션 결과도 남긴다. PIT가 설정돼 있지 않으면 추가하지 말고 "뮤테이션 미측정"이라고 적는다.

## 3. 탐지

1. `bash scripts/find-candidates.sh <테스트 디렉터리>` 로 후보 위치를 뽑는다. 후보일 뿐이고 판단은 코드를 읽고 한다. 바뀐 줄만 보려면 `python3 scripts/unslop_gate.py --rules scripts/rules.tsv --base origin/main` 을 쓴다.
2. [탐지 목록](references/smells.md)의 24개 항목(E: 거짓 테스트, W: 취약·저가치, I: 스타일)에 따라 메서드 단위로 판정한다. 단언 없는 테스트는 헬퍼 메서드 안에서 단언하는 경우가 있으니 호출을 따라가서 판단한다.

## 4. 고치는 순서

1. E 항목부터, 클래스 하나씩 고친다.
2. 고칠 때마다 해당 클래스 테스트를 다시 돌린다.
3. **고친 테스트가 실제로 결함을 잡는지 확인한다**: 프로덕션 코드의 해당 줄을 임시로 깨뜨려(반환값 변경, 조건 반전) 테스트가 실패하는지 보고, 즉시 원복한다. 원복 후 `git diff` 로 프로덕션 파일에 변경이 남지 않았는지 확인한다. PIT가 있으면 그걸로 대신한다.
4. 삭제한 테스트는 근거와 함께 목록에 남긴다.
5. 마지막에 전체 테스트를 돌려 기준선과 비교한다.

## 5. 보고 형식

```
## JUnit unslop 결과
- 범위: <파일 수> 파일, <테스트 수> 테스트
- 기준선 → 이후: 실행 <a>→<b>, 실패 <c>→<d>, 시간 <e>→<f>
- 뮤테이션 점수: <전>→<후> (미측정이면 그렇게 적음)

### 먼저 볼 것 (프로덕션 버그 의심)

### 고친 것
| 파일:줄 | 항목 | 무엇을 바꿨나 | 결함 주입 확인 |

### 삭제한 것
| 테스트 | 근거 |

### 고치지 않고 보고만 한 것
| 파일:줄 | 항목 | 이유 (범위 밖, 설계 문제 등) |
```

## 6. CI 게이트 (결정적)

LLM 없이 같은 입력에 같은 결과를 내는 검사다. PR이 **추가한 줄**만 본다.

- `scripts/rules.tsv`: 규칙 목록. `block` 은 정확도가 높은 패턴만 두고 실패 처리, `warn` 은 `::warning` 주석만 남긴다. 팀에서 오탐이 나오면 block 에서 warn 으로 내린다.
- `scripts/unslop_gate.py`: 규칙 실행기. 주석은 무시하고, 문자열 안은 따옴표가 들어간 규칙만 본다. 예외는 그 줄이나 윗줄에 `// unslop:ignore E6 <이유>` (이유 없으면 무시).
- `scripts/pmd-ruleset.xml`: PMD `UnitTestShouldIncludeAssert` (E1 단언 없음). 추가된 줄에서 시작하는 테스트 메서드만 차단한다.
- `scripts/test-classpath.sh`: PMD용 테스트 클래스패스. 없으면 `import org.junit.jupiter.api.*` 쓰는 테스트를 PMD가 테스트로 못 알아보고 **조용히 통과**시킨다.
- `scripts/ci-gate.sh <base>`: 위를 묶어 실행. `assets/unslop-gate.yml` 을 `.github/workflows/` 에 복사하면 PR마다 돈다 (스킬은 `.claude/skills/` 아래에 있다고 가정).
- 리뷰 봇을 함께 쓰면 [리뷰 모드 문서](references/review-mode.md) 5절 순서대로 `scripts/review_intersect.py` 로 두 번 실행 결과를 거른다.
