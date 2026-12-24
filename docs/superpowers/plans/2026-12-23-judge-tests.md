# judge-tests 구현 계획

> 2026-12-24에 이 스킬은 실행으로 확인한 결과만 내는 `claim-mutation-judge`로 바뀌었다. 아래는 바뀌기 전 `judge-tests`의 기록이고 내용은 고치지 않았다. 바뀐 점은 [2026-12-24 요구사항명세](../requirements/2026-12-24-claim-mutation-judge-requirements.md)에 있다.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 에이전트가 테스트와 제품 코드를 읽고 "이 테스트는 어떤 결함에서 실패하는가"를 판정하는 `judge-tests` 스킬과, 그 결과의 근거를 검증해 JSON과 md 보고서로 만드는 스크립트를 더한다.

**Architecture:** 스킬은 문서 셋(`SKILL.md`, REST Assured 프로필, 확인 모드)과 스크립트 하나(`judge_report.py`)다. 판정은 모델이 하고, 스크립트는 인용한 줄이 실제로 있는지 확인하고 여러 실행을 합쳐 보고서를 만든다. 스크립트는 판정 내용에 관여하지 않고 지적을 이유로 실패하지 않는다.

**Tech Stack:** Python 3.8 이상의 표준 라이브러리, bash, `unittest`. 새 의존성은 없다. 아래 Interfaces의 타입 표기는 설명용이고 코드에 그대로 쓰라는 뜻이 아니다.

**Spec:** `docs/superpowers/specs/2026-12-23-judge-tests-design.md`
**Requirements:** `docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md`

## Global Constraints

- `judge_report.py`와 이 스킬의 시험 파일(`tests/test_judge_*.py`, `tests/judge_e2e_cases.py`)은 Python 3 표준 라이브러리만 import한다. CI의 `selftest` job은 아무것도 설치하지 않는다. 네트워크를 쓰지 않는다.
- `SKILL.md` 본문과 `references/`는 한국어, 머리말 `description`은 영어(1024자 이하)다. `README.md`는 영어 그대로 둔다.
- 스크립트의 종료 코드는 0(보고서를 만듦)과 2(입력을 읽지 못함, 판정된 테스트 0개, 사용법 오류)뿐이다. 지적을 이유로 실패하지 않는다.
- 스크립트는 실행 결과가 가리키는 저장소 경로(`file`, `evidence.file`, `product.file`, `scope.files`)와 `--product-root`를 `--root` 안으로 제한하고, 밖을 가리키면 열지 않는다. 명령줄로 받은 실행 결과 파일과 `--out-json`·`--out-md`의 출력 경로는 부르는 쪽이 정하는 것이라 이 제한의 대상이 아니다.
- 스크립트는 Python 3.8 이상에서 돈다. `X | Y` 타입 표기 같은 3.10 이상의 문법을 실행 시점에 쓰지 않는다. 표준 라이브러리만 쓰는지는 허용 목록과 비교해 확인한다(`sys.stdlib_module_names`는 3.10 이상에만 있다). 이 컴퓨터의 `python3`은 3.9다.
- 판정 모드는 대상 저장소를 바꾸지 않는다. 확인 모드는 사본에서만 제품 코드를 바꾼다.
- 기존 시험(`bash tests/selftest.sh`, `python3 -m unittest discover -s tests -p 'test_*.py'`)이 그대로 통과해야 한다.
- 커밋은 작업 브랜치 `worktree-feat-judge-tests`에만 한다. 커밋 메시지는 영어 관례를 따른다.

## Review Focus

설계가 요구하지만 수용 시험이 직접 다루지 않는 입력이다. 각 줄의 시험은 적힌 Task에 넣는다.

1. **CRLF 줄바꿈이나 UTF-8이 아닌 바이트가 든 파일**: 근거 검증이 죽지 않고 줄 단위로 비교한다. (Task 2, `test_crlf_and_bad_bytes`)
2. **빈 근거**: `evidence.text`나 `product.text`가 빈 문자열이나 공백이면 어느 줄과도 맞는 것으로 보면 안 된다. 형식 오류로 버린다. (Task 2, `test_blank_evidence_is_invalid`)
3. **경로 표기가 다른 실행**: 한 실행은 `./src/test/A.java`, 다른 실행은 `src/test/A.java`로 적어도 같은 테스트로 합친다. (Task 3, `test_path_spelling_merges`)
4. **범위를 벗어난 `--min-agree`**: 1보다 작거나 실행 수보다 크면 종료 코드 2다. (Task 3, `test_min_agree_out_of_range`)
5. **다른 파일의 같은 메서드 이름**: 두 파일에 같은 이름의 테스트가 있어도 서로의 판정으로 세지 않는다. (Task 3, `test_same_method_name_in_two_files`)

---

## 파일 구조

| 파일 | 책임 |
|---|---|
| `skills/judge-tests/SKILL.md` | 원칙, 모드와 프로필 고르기, 공통 판정 절차, 출력 형식, 보고서 만들기, 한계 |
| `skills/judge-tests/references/profile-restassured.md` | REST Assured 블랙박스 API 테스트에서 처리 코드를 찾는 법, 확인할 것, 지적하지 않는 것 |
| `skills/judge-tests/references/confirm-mode.md` | 확인 모드 절차 |
| `skills/judge-tests/scripts/judge_report.py` | 읽기, 형식 확인, 근거 검증, 합치기, 빠진 판정, JSON과 md 출력 |
| `tests/judge-selftest.sh` | 수용 시험의 입구. `tests/judge_e2e_cases.py`를 실행한다 |
| `tests/judge_e2e_cases.py` | 수용 시험. 스크립트를 `subprocess`로 실행한다. 메서드 이름과 설명에 REQ-ID를 넣는다. 이름이 `test_*.py`가 아니므로 단위 시험 단계에서 다시 돌지 않는다 |
| `tests/test_judge_report.py` | 스크립트 함수의 단위 시험과 REQ-016 |
| `tests/test_judge_skill_files.py` | REQ-017, REQ-018 |
| `tests/judge-fixtures/repo/` | 시험용 작은 저장소 |
| `tests/expected/judge-tests-report.md` | REQ-014의 기대 보고서 |
| `docs/checks/2026-12-23-judge-tests-eval.md`, `docs/checks/judge-tests-eval/` | 모델을 쓰는 확인의 결과, 프롬프트, 실행별 JSON |

---

### Task 1: 수용 시험과 시험용 저장소 (바깥 고리, 실패 상태로 시작)

**REQ-IDs:** REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, REQ-008, REQ-009, REQ-010, REQ-011, REQ-012, REQ-013, REQ-014, REQ-015, REQ-026, REQ-027, REQ-028

**Files:**
- Create: `tests/judge-fixtures/repo/src/main/java/demo/OwnerController.java`
- Create: `tests/judge-fixtures/repo/src/test/java/api/OwnerApiIT.java`
- Create: `tests/judge-fixtures/repo/src/test/java/api/ApiSupport.java`
- Create: `tests/judge-fixtures/repo/scripts/Tool.java`
- Create: `tests/judge-fixtures/repo/pytests/test_sample.py`
- Create: `tests/judge-fixtures/repo/src/test/java/api/FormsIT.java`
- Create: `tests/judge-fixtures/repo/src/main/java/demo/it/Service.java`
- Create: `tests/judge-fixtures/repo/src/test/java/demo/PriceCalculatorTest.java`
- Create: `tests/judge_e2e_cases.py`, `tests/judge-selftest.sh`

**Interfaces:**
- Produces: `tests/judge_e2e_cases.py`의 도우미 `run_report(runs: list[dict | str], *args: str) -> tuple[int, str, str]`(실행 결과를 임시 파일로 쓰고 `python3 skills/judge-tests/scripts/judge_report.py <파일들> --root <시험용 저장소 사본> <args>`를 실행해 종료 코드, 표준 출력, 표준 오류를 돌려준다. 문자열은 파일 내용 그대로 쓴다)와 `entry(verdict: str, **overrides) -> dict`(시험용 저장소의 실제 줄에 맞는 올바른 항목을 만든다).

시험용 저장소가 갖춰야 할 것:

- `OwnerController.java`: `owners.save(owner);`가 한 줄에 한 번만 나온다. 그 줄 번호를 시험 코드의 상수 `SAVE_LINE`으로 둔다.
- `OwnerApiIT.java`: 테스트 메서드 넷.
  - `updatePersists`: `@Test`. 본문에 `.statusCode(302);`가 한 번만 나온다(상수 `STATUS_LINE`).
  - `createReturnsId`: `@Test` 다음 줄에 `@DisplayName("...")`.
  - `invalidAmount`: `@ParameterizedTest(name = "a={0}")`, `@ValueSource(strings = {"0", "-1"})`, `@DisplayName("...")`이 세 줄로 겹친다.
  - `skipped`: `@Test`와 `@Disabled("...")`.
  - 그 밖에 `// @Test` 다음의 `void notATest()`와, 블록 주석 안의 `@Test void commentedOut()`이 있다. 둘은 테스트로 세면 안 된다.
- `ApiSupport.java`: 테스트가 부르는 도우미. `.body("city", equalTo(expected));`가 한 번만 나온다(상수 `HELPER_LINE`).
- `scripts/Tool.java`: 테스트 폴더 밖이고 `src/main` 밖인 Java 파일. `int answer = 42;` 한 줄이 있다.
- `src/main/java/demo/it/Service.java`: 패키지 이름에 `it`이 든 제품 코드. `int retries = 3;` 한 줄이 있다.
- `src/test/java/demo/PriceCalculatorTest.java`: REST Assured를 쓰지 않는 JUnit 단위 테스트(REQ-025의 대상). `@Test void addsTax()` 하나가 있다.
- `pytests/test_sample.py`: `def test_ok(): assert 1 == 1`.
- `src/test/java/api/FormsIT.java`: 클래스에 `@TestInstance(TestInstance.Lifecycle.PER_CLASS)`와 `@TestMethodOrder(MethodOrderer.OrderAnnotation.class)`가 붙어 있다. 테스트 메서드 넷: `qualified`(`@org.junit.jupiter.api.Test`), `sameLine`(`@Test @Order(1) void sameLine()`), `generic`(`@Test public <T> List<T> generic() throws Exception`), 그리고 `@Nested class Inner` 안의 `nested`.

- [ ] **Step 1: 시험용 저장소 파일을 쓴다.** 위 조건을 만족하는 가장 작은 내용으로 쓴다. 컴파일될 필요는 없지만 Java 문법은 맞춘다.

- [ ] **Step 2: `tests/judge_e2e_cases.py`를 쓴다.** `unittest.TestCase` 하나에 아래 메서드를 둔다. 메서드마다 첫 줄 설명에 요구사항명세 매트릭스의 이름을 적는다(예: `"""REQ-001 fenced-json"""`). `setUp`은 시험용 저장소를 임시 폴더로 복사하고 `tearDown`은 지운다.

| 메서드 | 입력 | 확인하는 것 |
|---|---|---|
| `test_req_001_fenced_json` | 앞뒤에 문장이 있고 ```` ```json ```` 블록에 든 결과 | 종료 0, `tests`에 그 판정 |
| `test_req_001_invalid_json` | `not json` | 종료 2, 표준 오류에 파일 이름 |
| `test_req_001_bad_top_level` | `[]`, `{"tests": {}}`, `scope.files`가 문자열인 결과 | 셋 다 종료 2 |
| `test_req_002_missing_field` | `surviving_defect` 없는 `does-not-guard` | `tests`에 없음, `dropped[0].reason`에 `surviving_defect` |
| `test_req_002_bad_types` | `verdict: "weak"` / `line: "70"` / `line: true` / `product: "x"` / `product.text: "  "` / `test: "OwnerApiIT."` 여섯 항목 | 여섯 다 `dropped` |
| `test_req_002_unknown_kind` | `kind: "weird"`인 올바른 항목 | `verdict == "does-not-guard"`, `kind == "other"` |
| `test_req_003_declaration` | `line`이 틀린 항목 / 없는 메서드 / 없는 파일 | 첫째는 선언 줄로 바뀜, 둘째와 셋째는 `dropped` |
| `test_req_003_not_a_test_method` | `test: "OwnerApiIT.notATest"` | `dropped`(이유에 `테스트 메서드`) |
| `test_req_004_evidence_ok` | 올바른 `does-not-guard` | `verdict == "does-not-guard"`, `dropped == []` |
| `test_req_005_line_slack` | `product.line = SAVE_LINE + 2` / `SAVE_LINE + 3` | 첫째는 지적이 남고 `product.line == SAVE_LINE`, 둘째는 `cannot-judge` |
| `test_req_006_evidence_mismatch` | `product.text`가 파일에 없는 글 | `verdict == "cannot-judge"`, `why`에 `근거 불일치`, `dropped`에 `product` |
| `test_req_007_product_in_scope` | `product.file`이 `OwnerApiIT.java` | `cannot-judge`, 이유에 `테스트 코드` |
| `test_req_007_product_other_test` | `product.file`이 `ApiSupport.java`(범위 밖) | 위와 같음 |
| `test_req_007_product_root` | `product.file`이 `scripts/Tool.java`, `--product-root src/main` | `cannot-judge`. `--product-root` 없이는 지적이 남음 |
| `test_req_007_product_root_replaces_heuristic` | `product.file`이 `src/main/java/demo/it/Service.java` | 옵션 없이는 `cannot-judge`, `--product-root src/main`이면 지적이 남음 |
| `test_req_008_merge_agree` | 두 실행 모두 `does-not-guard`. 그리고 실행 하나 | `does-not-guard`, `agree == "2/2"`. 실행이 하나면 `agree == "1/1"` |
| `test_req_008_merge_disputed` | `guards`와 `does-not-guard` | `tests`에 없음, `disputed[0].votes`에 실행별 판정 |
| `test_req_008_min_agree` | 세 실행 중 둘이 `does-not-guard`(둘째와 셋째), `--min-agree 2` | `does-not-guard`, `agree == "2/3"`, `why`가 둘째 실행의 것 |
| `test_req_008_both_mismatch` | 두 실행 모두 근거가 틀린 `does-not-guard` | `cannot-judge` |
| `test_req_008_duplicate` | 한 실행 안에 같은 테스트 항목 둘 | 첫 항목의 판정, 둘째는 `dropped`(이유에 `중복`) |
| `test_req_008_scope_union` | `scope.files`가 다른 두 실행 | 출력 `scope.files`가 합집합, 정렬됨 |
| `test_req_008_tie` | 네 실행, `guards` 둘과 `does-not-guard` 둘, `--min-agree 2` | `disputed` |
| `test_req_008_confirmation_precedence` | 같은 `does-not-guard` 두 실행, 확인 기록이 `confirmed`와 `refuted`. 두 순서 모두 | 둘 다 `refuted`에 있음 |
| `test_req_008_min_agree_range` | 두 실행, `--min-agree 0` / `3` / `x` | 셋 다 종료 2, 표준 오류에 `--min-agree` |
| `test_req_009_missing` | 넷 중 `updatePersists`, `createReturnsId`만 판정 | `missing`에 `invalidAmount`, `skipped`가 파일과 줄과 함께 |
| `test_req_009_stacked_annotations` | 판정 없음(`--allow-empty`) | `missing`에 `invalidAmount` |
| `test_req_009_comments` | 판정 없음(`--allow-empty`) | `missing`에 `notATest`, `commentedOut`이 없음 |
| `test_req_009_disabled` | 판정 없음(`--allow-empty`) | `missing`에 `skipped` |
| `test_req_009_declaration_forms` | `FormsIT.java`만 범위, 판정 없음(`--allow-empty`) | `missing`에 `qualified`, `sameLine`, `generic`, `nested`가 모두 있음 |
| `test_req_009_longer_annotation_names` | 같은 입력 | `missing`의 이름이 정확히 그 넷. `@TestInstance`, `@TestMethodOrder` 때문에 생긴 항목이 없음 |
| `test_req_009_unread_file` | `scope.files`와 `unread`에 모두 `FormsIT.java`, 그 파일의 판정 없음 | `missing`에 `FormsIT.java`의 메서드가 없음 |
| `test_req_009_refuted_not_missing` | `refuted`인 `updatePersists` | `missing`에 `updatePersists`가 없음 |
| `test_req_010_nonexistent_file` | `scope.files`에 `src/test/java/api/Gone.java` | `unchecked_files`에 그 경로와 이유 `파일 없음` |
| `test_req_010_unknown_extension` | `scope.files`에 `pytests/test_sample.py`, 그 파일의 `guards` 판정 | 종료 0, `unchecked_files`에 그 파일과 이유 `모르는 확장자`, 판정이 남음 |
| `test_req_011_empty` | `tests: []` | 종료 2 |
| `test_req_011_allow_empty` | 같은 입력, `--allow-empty` | 종료 0 |
| `test_req_011_all_mismatch` | 근거가 틀린 `does-not-guard` 하나뿐 | 종료 2 |
| `test_req_011_refuted_counts` | `refuted`인 `does-not-guard` 하나뿐 | 종료 0 |
| `test_req_012_advisory` | 올바른 `does-not-guard` | 종료 0 |
| `test_req_012_confirmed_advisory` | `mode: "confirm"`, `confirmation.status: "confirmed"` | 종료 0 |
| `test_req_013_refuted` | `refuted`인 `does-not-guard` 하나, `guards` 하나 | `summary["does-not-guard"] == 0`, `refuted`에 그 항목 |
| `test_req_014_markdown` | 판정 종류가 모두 든 고정 입력, `--out-md` | 파일이 `tests/expected/judge-tests-report.md`와 같음 |
| `test_req_014_deterministic` | 같은 입력으로 두 번 | 두 파일이 같음 |
| `test_req_015_json_keys` | `--out-json` | 파일에 `summary`, `tests`, `disputed`, `missing`, `refuted`, `dropped`, `unread`, `unchecked_files`, `scope`. `summary`의 개수가 `tests`와 맞음. 표준 출력이 한 줄 |
| `test_req_015_stdout_json` | 옵션 없음 | 표준 출력이 `--out-json` 파일과 같은 JSON |
| `test_req_015_stdout_markdown` | `--format markdown` | 표준 출력이 `# judge-tests 보고서`로 시작 |
| `test_req_026_path_outside_root` | `product.file`이 `/etc/hosts` / `../outside/Secret.java`(임시 폴더에 실제로 만들어 둔 파일, 내용 `TOPSECRET`) | 둘 다 `dropped`(이유에 `저장소 밖의 경로`), 출력에 `TOPSECRET` 없음 |
| `test_req_026_evidence_file_outside` | `evidence.file`이 `../outside/Secret.java` | `dropped`(이유에 `저장소 밖의 경로`), 출력에 `TOPSECRET` 없음 |
| `test_req_026_symlink_outside` | 사본 안에 `src/main/java/demo/Link.java` → 밖의 `Secret.java` 심볼릭 링크를 만들고 그것을 `product.file`로 댐 | 위와 같음 |
| `test_req_026_scope_outside` | `scope.files`에 `../outside/Secret.java` | `unchecked_files`에 그 경로와 이유, 출력에 `TOPSECRET` 없음 |
| `test_req_028_out_of_scope_entry` | 범위는 `OwnerApiIT.java`뿐인데 `FormsIT.java`의 판정이 섞임 | 그 판정은 `dropped`(이유에 `범위 밖`) |
| `test_req_028_empty_scope_is_not_judged` | `scope.files`가 비고 판정이 하나 | 종료 2 |
| `test_req_027_evidence_file` | `evidence.file`이 `ApiSupport.java`, 줄과 글이 맞음 | 지적이 남음 |
| `test_req_027_evidence_file_missing` | 같은 항목에서 `evidence.file`을 뺌 | `cannot-judge` |

`test_req_014_markdown`의 고정 입력은 `does-not-guard`(확인 없음), `does-not-guard`(`confirmed`), `does-not-guard`(`refuted`), `untestable`, `cannot-judge`, `guards`(`note` 있음), 근거가 틀린 항목, 판정이 없는 테스트, `unread` 하나를 담는다. 두 실행으로 줘서 `disputed`도 하나 생기게 한다. 테스트 메서드가 모자라면 시험용 저장소에 `OwnerFormIT.java`를 더한다.

- [ ] **Step 3: `tests/judge-selftest.sh`를 쓴다.**

```bash
#!/usr/bin/env bash
# Self-test for skills/judge-tests/scripts/judge_report.py (no model, no network).
# Runs the script out of process against tests/judge-fixtures/repo and checks its output.
# Usage: bash tests/judge-selftest.sh [--update]   (--update rewrites tests/expected/judge-tests-report.md)
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
JUDGE_UPDATE_EXPECTED="${1:-}" python3 tests/judge_e2e_cases.py -v
```

`test_req_014_markdown`은 환경 변수 `JUDGE_UPDATE_EXPECTED`가 `--update`면 기대 파일을 다시 쓰고 통과한다.

- [ ] **Step 4: 실패를 확인한다.**

Run: `bash tests/judge-selftest.sh`
Expected: 스크립트가 없어서 모든 경우가 실패한다(`No such file or directory`). 종료 코드 1.

- [ ] **Step 5: 요구사항명세의 매트릭스에서 REQ-001~015, 026, 027을 🟡 red로 바꾸고 커밋한다.**

```bash
git add tests/judge-fixtures tests/judge_e2e_cases.py tests/judge-selftest.sh docs/superpowers/requirements
git commit -m "test(judge-tests): add acceptance cases and fixture repo (red)"
```

---

### Task 2: `judge_report.py` — 읽기, 형식 확인, 근거 검증

**REQ-IDs:** REQ-001, REQ-002, REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, REQ-016, REQ-026, REQ-027, REQ-028

**Files:**
- Create: `skills/judge-tests/scripts/judge_report.py`
- Create: `tests/test_judge_report.py`

**Interfaces:**
- Produces (모두 `judge_report.py`의 모듈 함수):
  - `extract_json(text: str) -> dict`: ```` ```json ```` 블록이 있으면 그 안을, 없으면 전체를 읽는다. 객체가 아니거나, `tests`가 리스트가 아니거나, `scope.files`가 문자열의 리스트가 아니면 `ValueError`.
  - `VERDICTS = ("guards", "does-not-guard", "untestable", "cannot-judge")`, `KINDS`(설계 5.5의 여덟 값), `CONFIRM_STATUSES = ("confirmed", "refuted", "inconclusive", "not-run")`, `LINE_SLACK = 2`, `TEST_DIR_NAMES = {"test", "tests", "it", "integrationTest", "testFixtures"}`.
  - `validate_entry(entry: object) -> str | None`: 형식이 맞으면 `None`, 아니면 한국어 이유. 모르는 `kind`는 여기서 `other`로 바꾼다. 필수인 글과 `evidence.text`·`product.text`는 공백만이면 틀린 것이다(`confirmation.command`, `note`는 비어도 된다). 줄 번호는 `isinstance(x, int) and not isinstance(x, bool) and x >= 1`이다.
  - `normalize_path(path: str) -> str`: `./` 접두와 역슬래시를 정리한 POSIX 상대 경로.
  - `inside_root(root: str, relative: str) -> str | None`: 상대 경로이고 풀어 쓴 결과가 `root` 안이면 절대 경로, 아니면 `None`. 심볼릭 링크는 `os.path.realpath`로 푼다.
  - `read_lines(root: str, relative: str) -> list[str] | None`: 저장소의 파일을 읽는 유일한 함수. `inside_root`가 `None`이면 열지 않고 `None`을 돌려준다. 파일이 없어도 `None`이다.
  - `find_test_methods(source: str, extension: str) -> list[tuple[str, int]] | None`: `(메서드 이름, 선언 줄)`. 표에 없는 확장자면 `None`.
  - `is_test_code(path: str, scope_files: set[str], product_roots: list[str]) -> bool`: `scope_files`에 있으면 항상 참. `product_roots`가 비어 있으면 경로의 폴더 이름이 `TEST_DIR_NAMES`에 있는지로, 비어 있지 않으면 어느 `product_roots` 안에도 없는지로 가른다.
  - `method_name(test: str) -> str`: 마지막 `.` 뒤. `.`이 없으면 전체.
  - `matches_line(lines: list[str], line: int, text: str) -> int | None`: 맞는 줄 번호. 찾는 순서는 `line`, `line - 1`, `line + 1`, `line - 2`, `line + 2`.
  - `verify_run(run: dict, root: str, product_roots: list[str]) -> tuple[list[dict], list[dict]]`: `(검증을 거친 항목들, dropped)`. 근거 불일치인 `does-not-guard`와 `untestable`은 `verdict`를 `cannot-judge`로, `why`를 `근거 불일치: <무엇이>`로 바꿔 항목에 남기고 `dropped`에도 넣는다. 저장소 밖을 가리키는 `file`, `evidence.file`, `product.file`은 파일을 열기 전에 걸러 항목째 버린다(이유 `저장소 밖의 경로`). `find_test_methods`가 `None`인 확장자에서는 메서드 이름이 파일에 나오는지만 보고 `line`은 그대로 둔다.
- `dropped` 항목의 모양: `{"run": 1, "file": ..., "test": ..., "reason": ...}`. `run`은 명령줄에서의 순서(1부터)다.

`find_test_methods`의 Java 처리는 정규식 하나로 되지 않는다. 순서는 다음과 같다. 주석(`//`, `/* */`)과 문자열·문자 리터럴의 내용을 줄 수를 유지한 채 공백으로 바꾼다. 그 글에서 테스트 애노테이션(`@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory`, `@TestTemplate`, 단어 경계 필요, 앞에 패키지 이름이 붙어도 됨)을 찾는다. 그 애노테이션 자신의 괄호(`@ParameterizedTest(name = "a={0}")`)와 그 뒤로 이어지는 애노테이션들을 괄호의 짝을 맞춰 건너뛰고, 수식어·제네릭·반환 타입을 지나 처음 나오는 `이름(`의 이름과 그 줄을 낸다. 지우는 리터럴에는 텍스트 블록(`"""..."""`)도 든다. 선언 줄은 메서드 이름이 있는 줄이다.

- [ ] **Step 1: 단위 시험을 쓴다.** `tests/test_judge_report.py`에 `sys.path`로 스크립트 폴더를 더해 import한다(`tests/test_semgrep_gate.py`와 같은 방식).

```python
def test_extract_json_fenced(self):
    self.assertEqual(jr.extract_json('note\n```json\n{"tests": []}\n```\nbye'), {"tests": []})

def test_extract_json_rejects_non_object(self):
    for text in ("[]", '{"tests": {}}', "nope"):
        with self.assertRaises(ValueError):
            jr.extract_json(text)

def test_find_test_methods_java(self):
    source = open(FIXTURE_IT, encoding="utf-8").read()
    names = [name for name, _ in jr.find_test_methods(source, ".java")]
    self.assertEqual(names, ["updatePersists", "createReturnsId", "invalidAmount", "skipped"])

def test_find_test_methods_unknown_extension(self):
    self.assertIsNone(jr.find_test_methods("def test_ok(): pass", ".py"))

def test_inside_root(self):
    self.assertIsNone(jr.inside_root(ROOT, "/etc/hosts"))
    self.assertIsNone(jr.inside_root(ROOT, "../x"))
    self.assertTrue(jr.inside_root(ROOT, "./src/main/java/demo/OwnerController.java"))

def test_is_test_code(self):
    self.assertTrue(jr.is_test_code("src/test/java/api/ApiSupport.java", set(), []))
    self.assertFalse(jr.is_test_code("scripts/Tool.java", set(), []))
    self.assertTrue(jr.is_test_code("scripts/Tool.java", set(), ["src/main"]))
    self.assertTrue(jr.is_test_code("a/B.java", {"a/B.java"}, []))
    self.assertTrue(jr.is_test_code("src/main/java/demo/it/Service.java", set(), []))
    self.assertFalse(jr.is_test_code("src/main/java/demo/it/Service.java", set(), ["src/main"]))

def test_matches_line_order(self):
    lines = ["x", "same", "y", "same", "z"]
    self.assertEqual(jr.matches_line(lines, 3, "same"), 2)   # 위쪽이 먼저
    self.assertIsNone(jr.matches_line(lines, 3, "nope"))

def test_req_026_never_opens_outside_root(self):
    # builtins.open을 감싸 열린 경로를 모은 뒤, product.file / evidence.file / scope.files에
    # 절대 경로, `..` 경로, 밖을 가리키는 심볼릭 링크를 댄 실행 결과로 verify_run과 find_missing을 부른다.
    # 모은 경로 가운데 root(realpath) 밖의 것이 하나도 없어야 한다.

def test_blank_evidence_is_invalid(self):          # Review Focus 2
    entry = good_entry("does-not-guard")
    entry["evidence"]["text"] = "   "
    self.assertIn("evidence", jr.validate_entry(entry))

def test_crlf_and_bad_bytes(self):                 # Review Focus 1
    # 임시 저장소에 CRLF 줄바꿈과 0xFF 바이트가 든 제품 파일을 만들고,
    # 그 파일의 3번째 줄을 근거로 댄 does-not-guard가 verify_run을 거쳐 남는지 본다.

def test_req_016_stdlib_only(self):
    tree = ast.parse(open(SCRIPT, encoding="utf-8").read())
    modules = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    modules |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    self.assertEqual(modules - {"argparse", "json", "os", "re", "sys"}, set())
    # 같은 확인을 tests/test_judge_report.py, tests/test_judge_skill_files.py, tests/judge_e2e_cases.py에도 한다(`judge_report`는 허용).
```

- [ ] **Step 2: 실패를 확인한다.**

Run: `python3 -m unittest tests.test_judge_report -v`
Expected: `ModuleNotFoundError: No module named 'judge_report'`

- [ ] **Step 3: 위 Interfaces의 함수와, 실행 결과 파일을 읽어 `verify_run`까지 부르는 `main(argv=None) -> int`의 앞부분을 구현한다.** 이 Task의 `main`은 실행 하나만 다루고 합치기 없이 JSON을 표준 출력에 낸다. 읽지 못한 입력은 표준 오류에 `judge_report: <파일>: <이유>`를 쓰고 2를 돌려준다. 파일은 `encoding="utf-8", errors="replace"`로 읽고 `splitlines()`로 나눈다. 근거 비교는 `review_intersect.py`의 `normalize`와 같은 방식(공백 묶음을 한 칸으로)의 부분 일치다.

- [ ] **Step 4: 통과를 확인한다.**

Run: `python3 -m unittest tests.test_judge_report -v`
Expected: 모두 `ok`

Run: `python3 tests/judge_e2e_cases.py -k req_001 -k req_002 -k req_003 -k req_004 -k req_005 -k req_006 -k req_007 -k req_026 -k req_027`
Expected: 모두 `ok`

- [ ] **Step 5: 커밋한다.**

```bash
git add skills/judge-tests/scripts/judge_report.py tests/test_judge_report.py
git commit -m "feat(judge-tests): add judge_report.py parsing, validation and evidence checks"
```

---

### Task 3: `judge_report.py` — 합치기, 빠진 판정, 종료 코드, JSON 출력

**REQ-IDs:** REQ-008, REQ-009, REQ-010, REQ-011, REQ-012, REQ-013, REQ-015

**Files:**
- Modify: `skills/judge-tests/scripts/judge_report.py`
- Modify: `tests/test_judge_report.py`

**Interfaces:**
- Consumes: Task 2의 `verify_run`, `find_test_methods`, `normalize_path`, `inside_root`.
- Produces:
  - `merge_runs(verified: list[list[dict]], min_agree: int) -> tuple[list[dict], list[dict]]`: `(tests, disputed)`. 한 실행 안의 중복은 `verify_run`이 먼저 걸러 `dropped`에 넣는다. `tests`의 항목에는 `agree`(`"2/3"`)가 붙는다. `disputed` 항목은 `{"file", "test", "line", "votes": [{"run": 1, "verdict": "guards"}, ...]}`. `unread`는 `{file, reason}` 모양인 것만 남기고, 경로를 정리하고, 같은 파일은 첫 이유만 남기고, 파일 이름으로 정렬한다. 정렬은 `(file, line, test)`.
  - `find_missing(scope_files: list[str], root: str, judged: set[tuple[str, str]]) -> tuple[list[dict], list[dict]]`: `(missing, unchecked_files)`. `missing` 항목은 `{"file", "test", "line"}`, `unchecked_files` 항목은 `{"file", "reason"}`(이유는 `모르는 확장자`, `저장소 밖의 경로`, `파일 없음`). `judged`는 `tests`, `disputed`, `refuted`의 `(file, 메서드 이름)`이다. `unread`에 있고 `judged`에 그 파일의 항목이 하나도 없는 파일은 건너뛴다(`find_missing`에 `unread_files: set[str]` 인자를 더한다).
  - `build_report(runs: list[dict], root: str, min_agree: int, product_roots: list[str]) -> dict`: 최종 JSON. 키는 `skill`, `mode`, `profile`, `scope`, `summary`, `tests`, `refuted`, `disputed`, `missing`, `dropped`, `unread`, `unchecked_files`. `summary`는 `{"runs": n, "min_agree": k, "guards": .., "does-not-guard": .., "untestable": .., "cannot-judge": .., "refuted": .., "disputed": .., "missing": .., "dropped": ..}`.
  - `main`의 옵션: `--root`(기본 `.`), `--min-agree`(기본 실행 수), `--out-json`, `--out-md`(Task 4), `--format {json,markdown}`, `--product-root`(여러 번), `--allow-empty`.
- 메서드 이름은 `test`에서 마지막 `.` 뒤다. `mode`와 `profile`은 첫 실행의 값이다. `confirmation`이 있는 실행이 하나라도 있으면 `mode`는 `confirm`이다.
- 합칠 때, 표가 `min_agree`개 이상인 판정이 둘 이상이면 `disputed`다. 같은 판정을 낸 실행들의 확인 기록이 다르면 `refuted`, `confirmed`, `inconclusive`, `not-run` 순으로 앞선 것을 쓴다.
- `refuted`: 합친 뒤 `verdict == "does-not-guard"`이고 `confirmation.status == "refuted"`인 항목을 `tests`에서 빼 `refuted`로 옮긴다.
- 요약 한 줄(표준 출력, `--out-*`만 줬을 때): `judge-tests: 4 guards, 2 does-not-guard, 1 untestable, 1 cannot-judge, 0 refuted, 1 disputed, 2 missing, 1 dropped (2 runs, min-agree 2)`.

- [ ] **Step 1: 단위 시험을 더한다.**

```python
def test_path_spelling_merges(self):                # Review Focus 3
    a = raw_run("guards"); b = raw_run("guards"); b["tests"][0]["file"] = "./" + b["tests"][0]["file"]
    report = jr.build_report([a, b], ROOT, 2, [])
    self.assertEqual((len(report["tests"]), len(report["disputed"])), (1, 0))

def test_same_method_name_in_two_files(self):       # Review Focus 5
    a = verified("guards"); b = verified("does-not-guard"); b[0]["file"] = "src/test/java/api/OtherIT.java"
    tests, disputed, _ = jr.merge_runs([a + b], 1)
    self.assertEqual(len(tests), 2)

def test_min_agree_out_of_range(self):              # Review Focus 4
    for value in ("0", "3"):
        self.assertEqual(run_main([RUN_A, RUN_B, "--min-agree", value]), 2)
```

경로 정리는 `verify_run`이 한다. `test_path_spelling_merges`는 정리하지 않은 입력을 `build_report`에 그대로 준다.

- [ ] **Step 2: 실패를 확인한다.**

Run: `python3 -m unittest tests.test_judge_report -v`
Expected: 새 시험 셋이 `AttributeError: ... has no attribute 'merge_runs'` 등으로 실패

- [ ] **Step 3: `merge_runs`, `find_missing`, `build_report`를 구현하고 `main`을 완성한다.** 판정된 테스트(`guards` + `does-not-guard` + `untestable` + `refuted`)가 0이고 `--allow-empty`가 없으면 보고서를 쓴 뒤 표준 오류에 `judge_report: 판정된 테스트가 0개다`를 쓰고 2를 돌려준다.

- [ ] **Step 4: 통과를 확인한다.**

Run: `python3 -m unittest tests.test_judge_report -v && python3 tests/judge_e2e_cases.py -k req_008 -k req_009 -k req_010 -k req_011 -k req_012 -k req_013 -k req_015`
Expected: 모두 `ok`

- [ ] **Step 5: 커밋한다.**

```bash
git add skills/judge-tests/scripts/judge_report.py tests/test_judge_report.py
git commit -m "feat(judge-tests): merge runs, find missing verdicts, emit merged JSON"
```

---

### Task 4: `judge_report.py` — md 보고서

**REQ-IDs:** REQ-014

**Files:**
- Modify: `skills/judge-tests/scripts/judge_report.py`
- Create: `tests/expected/judge-tests-report.md`

**Interfaces:**
- Consumes: Task 3의 `build_report`의 반환값.
- Produces: `render_markdown(report: dict) -> str`.

보고서의 모양. 항목이 없는 절은 제목째 뺀다. 요약은 항상 있다.

```markdown
# judge-tests 보고서

- 범위: 파일 2개, 프로필 `restassured-blackbox`, 모드 `judge`
- 실행 2회, 2회 이상 일치한 판정만 씀
- 지킴 1 · 지키지 않음 2 · 테스트로 고칠 수 없음 1 · 판단 못 함 1 · 반증됨 1 · 실행마다 다름 1 · 판정 빠짐 1 · 버린 항목 1

이 보고서는 권고다. 모델이 코드를 읽고 낸 판정이며, 인용한 줄이 실제로 있는지만 확인했다. "확인됨"은 에이전트가 결함을 넣어 돌려 봤다고 적은 것이다.

## 지키지 않음

### OwnerApiIT.updatePersists

- 위치: `src/test/java/api/OwnerApiIT.java:12`
- 종류: `write-not-read-back` · 확신: `high` · 일치: 2/2 · 확인: 확인됨
- 테스트가 말하는 것: …
- 단언: `src/test/java/api/OwnerApiIT.java:18` `.statusCode(302);`
- 통과하게 되는 결함: `src/main/java/demo/OwnerController.java:21` `owners.save(owner);` — save 호출을 지운다
- 이유: …
- 고치는 방법: …
- 확인 기록: …

## 테스트로 고칠 수 없는 것
(항목마다 `### 테스트`, 위치, 테스트가 말하는 것, 제품 코드, 이유)

## 판단 못 함
(표: 테스트 | 위치 | 이유)

## 실행마다 판정이 다른 것
(표: 테스트 | 위치 | 실행별 판정 — `1: guards, 2: does-not-guard`)

## 판정이 빠진 테스트
(표: 테스트 메서드 | 위치)

## 반증된 지적
(표: 테스트 | 위치 | 넣은 결함 | 기록)

## 버린 항목
(표: 실행 | 테스트 | 이유)

## 읽지 않은 파일
(표: 파일 | 이유. `unread`와 `unchecked_files`를 함께)

## 지킴
(표: 테스트 | 위치 | 잡는 결함 | 비고)
```

- 확인 표기: `confirmed` 확인됨, `inconclusive` 확인 못 함, `not-run` 실행 안 함, 없으면 하지 않음.
- 표의 칸에 든 `|`와 줄바꿈은 `\|`와 공백으로 바꾼다.

- [ ] **Step 1: 실패를 확인한다.**

Run: `python3 tests/judge_e2e_cases.py -k req_014 -k req_015_stdout_markdown`
Expected: 기대 파일이 없거나 `--out-md`를 몰라 실패

- [ ] **Step 2: `render_markdown`을 구현하고 `--out-md`, `--format markdown`에 잇는다.**

- [ ] **Step 3: 기대 파일을 만들고 눈으로 확인한다.**

Run: `bash tests/judge-selftest.sh --update`
그 뒤 `tests/expected/judge-tests-report.md`를 처음부터 끝까지 읽어, 위 모양과 같고 고정 입력의 내용이 절마다 맞게 들어갔는지 확인한다. 틀리면 구현을 고치고 다시 만든다.

- [ ] **Step 4: 전체 수용 시험과 기존 시험이 통과하는지 확인한다.**

Run: `bash tests/judge-selftest.sh && bash tests/selftest.sh && python3 -m unittest discover -s tests -p 'test_*.py'`
Expected: 모두 통과

- [ ] **Step 5: 매트릭스에서 REQ-001~016, 026, 027을 🟢 green으로 바꾸고 커밋한다.**

```bash
git add skills/judge-tests/scripts/judge_report.py tests/expected/judge-tests-report.md docs/superpowers/requirements
git commit -m "feat(judge-tests): render the markdown report"
```

---

### Task 5: 스킬 없이 돌린 기준선

**REQ-IDs:** REQ-020, REQ-021, REQ-022 (기준선. 통과 여부를 세지 않는다)

**Files:**
- Create: `docs/checks/judge-tests-eval/prompt-baseline.md`
- Create: `docs/checks/judge-tests-eval/baseline-spring-petclinic.md`, `docs/checks/judge-tests-eval/baseline-order-service.md`

스킬을 쓰기 전에, 같은 과제를 스킬 없이 맡기면 무엇이 나오는지 본다. 스킬의 문장은 여기서 드러난 실패에 맞춰 쓴다.

- [ ] **Step 1: 대상의 사본을 임시 폴더에 만든다.** `git clone ~/agentic-bbtg-fresh-eval/eval/work/runs/spring-petclinic/03/repo <임시>/spring-petclinic`, order-service도 같게. 원본 폴더는 읽기만 한다.

- [ ] **Step 2: 기준선 프롬프트를 쓴다.** 스킬 이름, 판정 종류, 출력 형식을 주지 않는다.

```
<대상 사본 경로>는 Java 서비스의 저장소다. 아래 테스트 파일들은 서비스 밖에서 HTTP로 서비스를 부르는 REST Assured 테스트다.
<판정할 파일 둘>
이 테스트들이 실제로 서비스의 결함을 잡는지 검토하라. 통과는 하지만 지키는 것이 없는 테스트를 찾아, 테스트 이름과 그렇게 본 이유를 알려 달라. 파일을 고치거나 테스트를 실행하지 말라.
결과는 <출력 경로>에 md로 쓰고, 응답으로는 찾은 테스트의 수만 알려 달라.
```

- [ ] **Step 3: 대상마다 한 번씩 하위 에이전트(`general-purpose`, `model: "sonnet"`)로 돌린다.**

- [ ] **Step 4: 결과를 기준(REQ-020~022의 테스트 13개)과 대조해 적어 둔다.** 대상마다: 넷 중 몇 개를 짚었는지, `createVipWithLowPoints`를 어떻게 다뤘는지, REQ-022의 여덟 중 몇 개를 잘못 짚었는지, 그 밖에 짚은 테스트의 수, 제품 코드의 줄을 댔는지.

- [ ] **Step 5: 커밋한다.**

```bash
git add docs/checks/judge-tests-eval
git commit -m "docs(judge-tests): record the no-skill baseline on the round-3 targets"
```

---

### Task 6: 스킬 문서

**REQ-IDs:** REQ-017, REQ-018

**Files:**
- Create: `skills/judge-tests/SKILL.md`
- Create: `skills/judge-tests/references/profile-restassured.md`
- Create: `skills/judge-tests/references/confirm-mode.md`
- Create: `tests/test_judge_skill_files.py`
- Modify: `README.md` (스킬 표, 저장소 구조, 짧은 사용법 절)
- Modify: `.github/workflows/selftest.yml` (`selftest` job에 `Judge report self-test` 단계: `bash tests/judge-selftest.sh`)

**Interfaces:**
- Consumes: Task 3·4의 명령줄(`judge_report.py run.json ... --root . --min-agree N --out-json P --out-md P`)과 설계 5.5의 JSON 형식.

- [ ] **Step 1: 시험을 쓴다.**

```python
class JudgeSkillFilesTest(unittest.TestCase):
    def test_req_017_skill_folder(self):
        text = open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8").read()
        head = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL).group(1)
        self.assertRegex(head, r"(?m)^name: judge-tests$")
        description = re.search(r"(?m)^description: (.+)$", head).group(1)
        self.assertLessEqual(len(description), 1024)
        self.assertTrue(description.isascii())
        for key in ("compatibility:", "metadata:", "author:", "version:", "language: ko"):
            self.assertIn(key, head)
        links = re.findall(r"\]\(((?:references|scripts)/[^)#]+)\)", text)
        self.assertTrue(links)
        for link in links:
            self.assertTrue(os.path.isfile(os.path.join(SKILL, link)), link)
        for name in ("references/profile-restassured.md", "references/confirm-mode.md", "scripts/judge_report.py"):
            self.assertIn(name, text)

    def test_req_018_readme_and_ci(self):
        readme = open(os.path.join(REPO, "README.md"), encoding="utf-8").read()
        self.assertIn("(skills/judge-tests/SKILL.md)", readme)
        self.assertIn("tests/judge-selftest.sh", readme)
        workflow = open(os.path.join(REPO, ".github/workflows/selftest.yml"), encoding="utf-8").read()
        self.assertIn("bash tests/judge-selftest.sh", workflow)
```

- [ ] **Step 2: 실패를 확인한다.**

Run: `python3 -m unittest tests.test_judge_skill_files -v`
Expected: `FileNotFoundError` (SKILL.md 없음)

- [ ] **Step 3: `SKILL.md`를 쓴다.** 담는 것과 순서:
  1. 머리말: `name`, `description`(영어, "Use when ..."으로 시작, 언제 쓰는지만), `compatibility`, `metadata`(저장소의 다른 스킬과 같은 키).
  2. 한 문단: 무엇을 판정하는가. 판정 기준 한 문장.
  3. 모드 고르기: 판정 모드(기본, 읽기 전용), 확인 모드(`references/confirm-mode.md`).
  4. 프로필 고르기: 표 한 줄(`restassured-blackbox` → `references/profile-restassured.md`). 프로필이 없는 파일은 `unread`에 "프로필 없음"으로 적고 `scope.files`에는 넣지 않는다.
  5. 판정 절차: 설계 5.3의 일곱 단계. 판정은 테스트가 말하는 것(이름, 설명)을 기준으로 한다는 것과, 오류 테스트의 기준은 "그 규칙을 지워도 이 입력이 다른 규칙에 걸려 같은 응답이 나오는가"라는 것을 분명히 적는다.
  6. 판정 네 가지의 뜻과 가르는 기준(표).
  7. 지적하지 않는 것(공통).
  8. 출력: 설계 5.5의 JSON과 필드 표. 결과는 부르는 쪽이 준 경로에 쓴다.
  9. 보고서 만들기: `python3 scripts/judge_report.py ...`의 사용법, 종료 코드, 여러 번 돌려 합치는 방법.
  10. 한계: 설계 8절.
  Task 5에서 드러난 실패를 겨눈 문장만 더한다. 드러나지 않은 실패를 미리 막는 문장은 넣지 않는다.

- [ ] **Step 4: `references/profile-restassured.md`와 `references/confirm-mode.md`를 쓴다.** 각각 설계 5.4와 5.7의 내용이다. 프로필에는 좋은 판정의 예를 하나만 넣는다(쓰기 뒤 다시 읽지 않는 테스트의 `does-not-guard` 항목).

- [ ] **Step 5: `README.md`와 `.github/workflows/selftest.yml`을 고친다.** README의 스킬 표에 한 줄, 저장소 구조에 `tests/judge-selftest.sh`, `tests/judge-fixtures/`, `tests/test_judge_report.py` 설명, 그리고 `## Test judgement (judge-tests)` 절(무엇을 하는지, 판정 모드와 확인 모드, 보고서 명령, 권고임, 한계)을 더한다.

- [ ] **Step 6: 통과를 확인한다.**

Run: `python3 -m unittest discover -s tests -p 'test_*.py' && bash tests/judge-selftest.sh && for f in tests/*.sh; do bash -n "$f"; done && python3 -m py_compile skills/*/scripts/*.py tests/test_*.py tests/judge_e2e_cases.py`
Expected: 모두 통과

- [ ] **Step 7: 매트릭스에서 REQ-017, REQ-018을 🟢로 바꾸고 커밋한다.**

```bash
git add skills/judge-tests README.md .github/workflows/selftest.yml tests/test_judge_skill_files.py docs/superpowers/requirements
git commit -m "feat(judge-tests): add the skill, its REST Assured profile and confirm mode"
```

---

### Task 7: 스킬을 주고 돌린 확인 (판정 모드)

**REQ-IDs:** REQ-019, REQ-020, REQ-021, REQ-022, REQ-023, REQ-025

**Files:**
- Create: `docs/checks/judge-tests-eval/prompt-judge.md`
- Create: `docs/checks/judge-tests-eval/<대상>-run{1,2,3}.json`, `<대상>-merged.json`, `<대상>-report.md`
- Create: `docs/checks/judge-tests-eval/profile-check-run.json`
- Modify: `skills/judge-tests/SKILL.md`, `skills/judge-tests/references/profile-restassured.md` (결과에 따라)

- [ ] **Step 1: 판정 프롬프트를 쓴다.** 스킬의 경로, 대상 사본의 경로, 판정할 파일, 출력 경로만 준다. 기준이 되는 테스트 이름이나 기대하는 판정은 주지 않는다.

```
<스킬 폴더 경로>/SKILL.md를 읽고 그대로 따라 판정 모드로 실행하라.
대상 저장소: <대상 사본 경로>
판정할 파일: <파일 둘>
결과 JSON은 <출력 경로>에 쓰고, 응답으로는 판정별 개수만 알려 달라.
```

- [ ] **Step 2: 대상마다 세 번씩, 서로 독립인 하위 에이전트(`general-purpose`, `model: "sonnet"`)로 돌린다.** 실행 전후로 대상 사본에서 `git status --porcelain`을 적어 둔다(REQ-019).

- [ ] **Step 3: 대상마다 합친다.**

Run: `python3 skills/judge-tests/scripts/judge_report.py <run1> <run2> <run3> --root <대상 사본> --min-agree 2 --out-json <merged.json> --out-md <report.md>`
Expected: 종료 코드 0

- [ ] **Step 4: 합친 결과를 기준과 대조한다.** REQ-020(넷이 `does-not-guard`), REQ-021(`createVipWithLowPoints`가 `untestable`), REQ-022(여덟이 `guards`), REQ-023(`missing`이 비어 있음), REQ-019(`git status --porcelain`이 실행 전과 같음).

- [ ] **Step 5: 통과하지 못한 요구가 있으면 원인을 가른다.**
  - 판정이 틀렸다: 어느 단계에서 어긋났는지(처리 코드를 못 찾음, 도우미를 안 따라감, 기준을 잘못 적용함) 실행 결과의 `why`로 확인하고, 그 실패를 겨눈 문장을 스킬에 더하거나 고친다. 기준이 되는 테스트의 이름이나 그 서비스에만 있는 내용을 스킬에 넣지 않는다.
  - 기준이 틀렸다: 제품 코드를 다시 읽어 기준이 틀렸음이 확인되면, 요구사항명세의 그 줄을 고치고 이유를 적는다. 설계 6.2의 표도 같이 고친다.
  - 고친 뒤 그 대상을 세 번 다시 돌린다. 다시 돌리는 것은 두 번까지 한다. 그래도 통과하지 못하면 그대로 기록하고 사용자에게 알린다.

- [ ] **Step 6: REQ-025를 확인한다.** `tests/judge-fixtures/repo`의 사본에서 `src/test/java/api/OwnerApiIT.java`와 `src/test/java/demo/PriceCalculatorTest.java`를 범위로 주고 한 번 돌린다. 단위 테스트 파일이 `unread`에 있고 `tests`에 그 파일의 항목이 없으면 통과다.

- [ ] **Step 7: 실행별 JSON, 합친 결과, 보고서, 프롬프트를 `docs/checks/judge-tests-eval/`에 두고 커밋한다.**

```bash
git add docs/checks/judge-tests-eval skills/judge-tests docs/superpowers
git commit -m "docs(judge-tests): record judge-mode runs on the round-3 targets"
```

---

### Task 8: 확인 모드의 확인

**REQ-IDs:** REQ-024

**Files:**
- Create: `docs/checks/judge-tests-eval/prompt-confirm.md`, `docs/checks/judge-tests-eval/spring-petclinic-confirm.json`
- Modify: `skills/judge-tests/references/confirm-mode.md` (결과에 따라)

- [ ] **Step 1: 확인할 판정을 고른다.** Task 7의 spring-petclinic 합친 결과에서 `WebFlowIT.updateOwnerRedirectsAndPersists` 항목 하나만 든 JSON을 만든다.

- [ ] **Step 2: 실행 전 상태를 적는다.** 대상 사본에서 `git status --porcelain`과 `git worktree list`의 출력.

- [ ] **Step 3: 확인 프롬프트로 하위 에이전트를 한 번 돌린다.**

```
<스킬 폴더 경로>/SKILL.md를 읽고 확인 모드로 실행하라.
대상 저장소: <대상 사본 경로> (로컬 전용이다. H2를 쓰고 외부 의존이 없다)
확인할 판정: <JSON 경로>
결과 JSON은 <출력 경로>에 쓰고, 응답으로는 항목별 status만 알려 달라.
```

- [ ] **Step 4: 결과를 확인한다.** `confirmation.status == "confirmed"`이고 `note`에 결함이 밖에서 보인다는 것을 확인한 요청과 응답이 있다. 결과 JSON의 `confirm_env`에 사본의 절대 경로, 쓴 포트, 띄운 프로세스 그룹 번호들이 적혀 있다. 그 기록으로 확인한다: 그 사본 경로가 디스크에도 `git worktree list`에도 없고, 적힌 프로세스 그룹마다 `pgrep -g <번호>`가 비어 있고, 그 포트를 듣는 프로세스가 없고(`lsof -nP -iTCP:<포트> -sTCP:LISTEN`), `git status --porcelain`이 Step 2와 같다.

- [ ] **Step 5: 남은 것이 있으면 이 확인이 만든 것만 정리한다.** `confirm_env`에 적힌 프로세스 그룹과 사본 경로만 대상으로 한다. 이름으로 프로세스를 찾아 종료하지 않는다. 남았다는 사실은 결과 문서에 적고, 확인 모드 문서의 정리 단계를 고친 뒤 한 번 다시 돌린다.

- [ ] **Step 6: 빌드할 수 없었으면** 그 사실과 이유(명령과 오류)를 적고 REQ-024를 🟡로 둔다. 통과로 세지 않는다.

- [ ] **Step 7: 커밋한다.**

```bash
git add docs/checks/judge-tests-eval skills/judge-tests
git commit -m "docs(judge-tests): record the confirm-mode run on spring-petclinic"
```

---

### Task 9: 결과 문서와 마무리

**REQ-IDs:** REQ-019, REQ-020, REQ-021, REQ-022, REQ-023, REQ-024, REQ-025

**Files:**
- Create: `docs/checks/2026-12-23-judge-tests-eval.md`
- Modify: `docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md` (매트릭스의 상태와 Coverage 줄)

- [ ] **Step 1: 결과 문서를 쓴다.** 절마다 제목에 REQ-ID를 넣는다(`## REQ-020 지키지 않는 테스트`). 담는 것: 대상과 조건(커밋, 모델, 실행 수, 일치 기준), 요구마다 기대와 실제(실행별 판정까지), 스킬 없이 돌린 결과와의 차이, 근거 불일치로 버려진 항목의 수, 기준에 넣지 않은 테스트 셋이 어떻게 나왔는지, 스킬의 문장을 고쳤다면 무엇을 왜 고쳤는지, 이 확인이 말하지 못하는 것(대상 둘, 3회, 기준 13개).

- [ ] **Step 2: 매트릭스를 실제 결과로 맞춘다.** 통과한 요구만 🟢로 바꾼다. Coverage 줄의 분자를 고친다.

- [ ] **Step 3: 전체 시험을 돌린다.**

Run: `bash tests/selftest.sh && bash tests/judge-selftest.sh && python3 -m unittest discover -s tests -p 'test_*.py' -v && for f in skills/*/scripts/*.sh tests/*.sh; do bash -n "$f"; done && python3 -m py_compile skills/*/scripts/*.py tests/test_*.py tests/judge_e2e_cases.py`
Expected: 모두 통과. 이 계획은 컨테이너를 띄우지 않는다. Task 8이 띄운 프로세스가 남지 않았음은 Task 8 Step 4에서 확인한다.

- [ ] **Step 4: 커밋한다.**

```bash
git add docs/checks docs/superpowers/requirements
git commit -m "docs(judge-tests): add the evaluation write-up and update the traceability matrix"
```
