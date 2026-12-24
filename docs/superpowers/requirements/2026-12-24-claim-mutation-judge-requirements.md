# claim-mutation-judge 요구사항명세

작성일 2026-12-24. `judge-tests`(1.0.0)를 `claim-mutation-judge`(2.0.0)로 바꾸며 달라진 것만 적는다. 여기에 없는 요구는 [2026-12-23 명세](2026-12-23-judge-tests-requirements.md)의 것이 그대로다.

## 정한 것

- **사용자 결정 (2026-12-24):** 실행 확인만 남긴다. 이름은 `claim-mutation-judge`로 한다.
- **구현하며 더한 판단 (사용자 결정 아님):**
  - `guards`도 결함을 넣어 확인한다. 전에는 `does-not-guard`만 확인했고 `guards`의 `caught_defect`는 검증하지 않았다. 확인한 것만 남긴다면 잡는다는 판정에도 실행이 있어야 한다고 읽었다.
  - `guards`는 결함을 뺀 뒤의 재실행(`control`)까지 통과해야 한다. 한 번의 실패는 결함이 아니라 환경이나 남은 데이터 때문일 수 있다.
  - `untestable`과 `cannot-judge`를 없애고 `unverified` 하나로 모았다. 요청 몇 개를 보내 보는 것으로는 "어떤 입력으로도 보이지 않는다"를 증명하지 못한다. 그 경우는 이유 `defect-not-visible`로 남고, 보내 본 요청이 적힌다.
  - `--min-agree`를 없앴다. 읽고 낸 의견은 다수결로 거를 수 있지만, 돌려 본 결과는 표가 적다고 틀린 것이 되지 않는다.
  - `confidence`를 없앴다. 추론의 확신을 적는 값이었다.
- **고르지 않은 대안:** 스크립트가 직접 빌드하고 돌리며 기록을 모으는 것. 기록을 믿을 수 있게 되지만 빌드 도구와 기동 방법이 저장소마다 달라 이번 범위에서 뺐다.

## 요구사항

### REQ-101 — 판정에는 그것을 뒷받침하는 실행 기록이 있다
- 우선순위: Must. 검증 레벨: E2E black-box
- 설명: `guards`와 `does-not-guard`는 `run`이 있어야 한다. `command`, `baseline`(통과), `probe`(전후가 다름), `mutated`(`guards`는 실패와 `failure`, `does-not-guard`는 통과), 그리고 `guards`는 `control`(통과)이 있고, 실행 건수가 1 이상이어야 한다. 두 판정 모두 인용한 단언(`evidence`)과 제품 줄(`mutation`)이 파일의 그 줄에 있어야 한다. 하나라도 어긋나면 `unverified`(`record-rejected`)로 바꾸고 `dropped`에 이유를 남긴다.
- 대신하는 것: REQ-004~007의 `product`는 `mutation`으로 이름이 바뀌고 `guards`에도 적용된다. REQ-006의 `cannot-judge`는 `unverified`다.

### REQ-102 — 돌리지 못한 테스트는 확인 못 함으로 드러난다
- 우선순위: Must. 검증 레벨: E2E black-box
- 설명: `unverified`에는 `reason`과 `why`가 있다. 모르는 `reason`은 `other`로 바꾼다. 요약과 보고서에서 다른 판정과 따로 센다.
- 대신하는 것: REQ-013(반증된 지적), REQ-021(고칠 수 없는 규칙)은 없어졌다.

### REQ-103 — 여러 결과를 합칠 때 관찰을 다수결로 버리지 않는다
- 우선순위: Must. 검증 레벨: E2E black-box
- 설명: 확인한 실행의 판정이 모두 같으면 그 판정이고 `verified_in`에 "확인한 실행/전체"를 적는다. `guards`와 `does-not-guard`가 섞이면 넣은 결함과 함께 `disputed`에 낸다. `unverified`는 다른 실행의 판정을 바꾸지 않는다. `--min-agree`를 주면 종료 코드 2다.
- 대신하는 것: REQ-008 중 표를 세는 부분과 확인 기록의 우선순위. 중복 항목과 범위의 합집합은 그대로다.

### REQ-104 — 실행으로 확인한 테스트가 0개면 통과로 끝나지 않는다
- 우선순위: Must. 검증 레벨: E2E black-box
- 설명: `guards`와 `does-not-guard`가 하나도 없으면 보고서는 쓰되 종료 코드가 2다. `--allow-empty`를 주면 0이다.
- 대신하는 것: REQ-011.

### REQ-105 — 스킬 문서와 스크립트가 맞는다
- 우선순위: Must. 검증 레벨: unit
- 설명: 문서의 예시 JSON이 스크립트의 점검을 통과하고, 문서의 `reason` 목록이 스크립트의 것과 같고, `docs/` 밖에 옛 이름이 남지 않는다.

### REQ-106 — 새 절차가 실제로 돌아간다
- 우선순위: Must. 검증 레벨: local eval (모델과 서비스가 필요해 CI에서 돌지 않는다)
- 설명: 띄울 수 있는 서비스에서 스킬만 받은 에이전트가 `guards`와 `does-not-guard`를 하나 이상씩 실행으로 확인하고, 끝난 뒤 사본, 프로세스, 포트를 남기지 않고, 대상 저장소의 작업 트리를 바꾸지 않는다.
- 대신하는 것: REQ-019, REQ-020, REQ-022~024.

### REQ-107 — 파일의 테스트 몇 개만 범위로 할 수 있다
- 우선순위: Must. 검증 레벨: E2E black-box
- 설명: 결함마다 빌드가 드니 부르는 쪽이 테스트 메서드를 골라 줄 수 있다. `scope.tests`(`클래스.메서드`)에 적으면 그 파일에서는 적힌 메서드만 `missing`의 대상이다. 적힌 이름이 파일에 없으면 `missing`에 남는다. 범위를 좁혔다는 것은 보고서 머리에 나온다. 파일 전체를 다룬 실행과 합치면 전체가 범위다. 2026-12-24의 둘째 실행에서 드러난 요구다.

## 추적 매트릭스

| REQ-ID | 수용 테스트 | Level | Status |
|---|---|---|---|
| REQ-101 | `tests/judge-selftest.sh` `REQ-101 *` | E2E | 🟢 green |
| REQ-102 | `tests/judge-selftest.sh` `REQ-102 *` | E2E | 🟢 green |
| REQ-103 | `tests/judge-selftest.sh` `REQ-103 *` | E2E | 🟢 green |
| REQ-104 | `tests/judge-selftest.sh` `REQ-104 *` | E2E | 🟢 green |
| REQ-105 | `tests/test_judge_skill_files.py` `test_req_105_*` | unit | 🟢 green |
| REQ-106 | `docs/checks/2026-12-24-claim-mutation-judge-eval.md` | local eval | 🟢 green |
| REQ-107 | `tests/judge-selftest.sh` `REQ-107 *` | E2E | 🟢 green |
