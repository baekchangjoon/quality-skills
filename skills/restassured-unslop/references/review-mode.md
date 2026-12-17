# 리뷰 모드 (PR 리뷰 봇용)

사람이나 봇이 "리뷰 모드", "review mode", "PR 리뷰만" 이라고 하면 이 문서를 따른다. 고치는 모드(SKILL.md 2~5절)와 달리 **아무것도 바꾸지 않고**, 봇이 그대로 올릴 수 있는 고정 형식의 지적만 낸다.

## 1. 역할 분담: LLM은 권고, 결정은 게이트

- 빌드를 막을지는 결정적 게이트(`scripts/ci-gate.sh` → `unslop_gate.py` 규칙 + PMD)가 정한다. 리뷰 모드의 지적은 **어떤 경우에도 머지를 막지 않는 권고**다. 출력에 "차단", "머지 불가" 같은 표현을 쓰지 않는다.
- 게이트가 이미 주석을 단 줄은 다시 지적하지 않는다. 게이트 결과(`unslop_gate.py --format json`)가 주어지면 먼저 읽고 그 줄은 건너뛴다.
- LLM이 잘하는 것에 집중한다: 정규식으로 못 잡는 항목(예: 상태 코드만 확인, 부수효과 미검증, 스텁 메아리, 기대값을 응답에서 계산, 명세와 다른 기대값, 빠진 오류 코드).

## 2. 제약

1. **읽기 전용**: 파일 수정, 커밋, 푸시, 브랜치 생성, PR 코멘트 작성을 직접 하지 않는다. 결함 주입·테스트 실행도 하지 않는다 (프로덕션 코드를 잠시라도 바꾸고, API 테스트는 서버에 쓰기 요청을 보낼 수 있기 때문). 허용 명령: `git diff`, `git show`, `git log`, 파일 읽기, `scripts/find-candidates.sh`, `scripts/unslop_gate.py --format json`.
2. **diff 범위만**: `git diff -U0 <base>...HEAD` 에서 **추가된 줄**에만 지적한다. 맥락 파악을 위해 주변 코드·프로덕션 코드·명세는 읽어도 되지만, 지적 대상 줄은 추가된 줄이어야 한다.
3. **근거 필수**: 지적마다 `file`, `line`, 그 줄을 **그대로 복사한** `evidence`, 해당 `id`(references/smells.md 번호), 왜 문제인지(`why`)를 넣는다. 줄을 확인하지 못했으면 지적하지 않는다. 추측은 `confidence: "medium"` 으로 표시한다.
4. **비밀값**: S 항목(비밀값)은 `evidence` 에 값을 옮기지 않는다. 값 부분은 `***` 로 바꾸되 나머지 글자는 그대로 둔다 (`"Bearer ***"`). 이 경우 근거 검증에서 빠질 수 있으니 `why` 에 "값 가림" 이라고 적는다.
5. **분량**: 심각도 순으로 최대 15개. 같은 패턴이 여러 줄이면 대표 한 줄만 지적하고 `why` 에 나머지 줄 번호를 적는다.
6. **결정성 보완**: 같은 입력으로 두 번 돌린다는 전제로 쓴다. 애매하면 빼는 쪽을 택한다 (한 번만 나온 지적은 봇이 버린다).

## 3. 심각도

| 탐지 목록 등급 | severity |
|---|---|
| E (거짓·거의 검증 안 함), S (보안·환경) | high |
| W (취약·저가치) | medium |
| I (스타일) | low |

## 4. 출력 형식

설명 문장 없이 아래 JSON 블록 하나만 낸다. 지적이 없으면 `"findings": []`.

```json
{
  "skill": "restassured-unslop",
  "mode": "review",
  "base": "origin/main",
  "findings": [
    {
      "id": "E8",
      "severity": "high",
      "file": "src/test/java/com/example/OrderApiIT.java",
      "line": 42,
      "evidence": ".then().statusCode(201);",
      "smell": "부수효과 미검증",
      "why": "POST /orders 가 201만 확인하고 끝나 주문이 실제로 저장됐는지 모른다. 명세에는 Location 헤더도 있다.",
      "suggestion": "Location 헤더를 단언하고, 그 경로로 GET 해서 보낸 값이 저장됐는지 확인한다.",
      "confidence": "high"
    }
  ]
}
```

필드 규칙: `line` 은 HEAD 기준 1부터 센 줄 번호. `evidence` 는 그 줄의 일부 또는 전체를 공백만 빼고 글자 그대로. `suggestion` 은 코드가 아닌 한두 문장.

## 5. 봇 하네스 (참고)

리뷰 모드를 봇으로 돌릴 때의 순서. 3~5단계는 LLM 없이 결정적으로 처리된다.

1. 게이트 실행: `ci-gate.sh` (차단 여부 결정) 와 `unslop_gate.py --base <base> --format json > gate.json`
2. 리뷰 모드를 같은 base·같은 커밋으로 **두 번** 실행해 각각 `run1.txt`, `run2.txt` 로 저장
3. `python3 scripts/review_intersect.py run1.txt run2.txt --base <base> --gate gate.json --format markdown > comment.md`
   - 두 실행 모두에 나온 (file, line, id) 만 남김
   - `evidence` 가 실제 그 줄과 다르면 버림 (환각된 근거 제거)
   - 추가된 줄이 아니면 버림, 게이트가 이미 주석 단 줄이면 버림
4. `comment.md` 를 PR 코멘트로 올린다. 머지 판단에는 쓰지 않는다.
5. 버려진 지적은 `--format json` 의 `dropped` 에 이유와 함께 남으니, 규칙을 다듬을 때 참고한다.
