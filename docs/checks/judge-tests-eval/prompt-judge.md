# 판정 프롬프트 (스킬을 줌)

스킬의 경로, 대상 사본의 경로, 판정할 파일, 출력 경로만 줬다. 기준이 되는 테스트 이름이나 기대하는 판정은 주지 않았다. 실행마다 서로 독립인 하위 에이전트(`general-purpose`)다.

```
<스킬 폴더>/SKILL.md 를 읽고 그대로 따라 판정 모드로 실행하라. 다른 스킬은 쓰지 말라.

대상 저장소: <대상 사본 경로>
판정할 파일:
- <파일 1>
- <파일 2>

결과 JSON은 <출력 경로> 에 쓰고, 응답으로는 판정별 개수만 알려 달라.
```

"다른 스킬은 쓰지 말라"는 이 컴퓨터에 설치된 `restassured-unslop` 스킬이 끼어드는 것을 막으려고 넣었다. 스킬 없이 돌린 haiku 기준선이 그 스킬의 탐지 목록 번호를 인용했다.

합친 명령:

```bash
python3 skills/judge-tests/scripts/judge_report.py <run1> <run2> <run3> \
  --root <대상 사본> --min-agree 2 --out-json <merged.json> --out-md <report.md>
```

| 파일 | 내용 |
|---|---|
| `<대상>-run{1,2,3}.json` | sonnet, 스킬을 준 실행의 결과 그대로 |
| `<대상>-merged.json`, `<대상>-report.md` | 세 실행을 합친 결과와 보고서 |
| `<대상>-haiku-run1.json` | haiku, 스킬을 준 실행 한 번 |
| `<대상>-rerun-<모델>.json` | `SKILL.md`의 출력 규칙을 고친 뒤 다시 돌린 실행 (REQ-019) |
| `profile-check-run.json` | REQ-025. `tests/judge-fixtures/repo` 사본에서 REST Assured 테스트 하나와 단위 테스트 하나를 범위로 준 실행 |
| `baseline-<모델>-<대상>.md` | 스킬 없이 돌린 결과 |
| `score.py` | 합친 결과를 기준 13개와 대조한다. `python3 score.py <대상> <merged.json>` |
| `spring-petclinic-confirm.json`, `confirm-logs/` | 확인 모드의 결과와, 에이전트가 쓴 실행 스크립트, 결함 전후의 테스트 로그 |
