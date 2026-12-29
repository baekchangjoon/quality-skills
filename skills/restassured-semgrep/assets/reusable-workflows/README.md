# 공용 `reusable-workflows` 저장소 직접 통합 가이드

GitHub Enterprise 내 여러 Org가 공용 `reusable-workflows` 저장소 하나를 참조하는 환경에서 `restassured-semgrep`을 직접 넣어 배포하는 템플릿이다.

Reusable Workflow가 실행될 때는 호출한 대상 저장소만 체크아웃되므로, 공용 저장소 안에 Composite Action(`actions/restassured-semgrep/action.yml`)을 함께 두고 Reusable Workflow가 이를 호출하는 구조를 쓴다.

## 1. 파일 구성

이 폴더의 `.github/` 와 `actions/` 를 공용 `reusable-workflows` 저장소 루트에 그대로 복사한다.

```text
reusable-workflows/
├── .github/
│   └── workflows/
│       └── restassured-semgrep.yml      # 다른 저장소에서 호출하는 Reusable Workflow
└── actions/
    └── restassured-semgrep/
        ├── action.yml                   # Composite Action
        ├── rules/
        │   └── restassured.yml          # Semgrep 규칙
        └── scripts/
            └── semgrep_gate.py          # 게이트 실행 스크립트
```

- `semgrep_gate.py` 는 자기 경로 기준 `../rules/restassured.yml` 을 자동으로 읽으므로 별도 코드 수정이 필요 없다.
- 공용 저장소 자체 CI에서 `semgrep --test` 까지 돌리려면 `skills/restassured-semgrep/rules/restassured.java` 도 `actions/restassured-semgrep/rules/` 에 함께 복사한다.

## 2. Composite Action: 검사를 묶은 액션 (`actions/restassured-semgrep/action.yml`)

- 모든 `inputs.*` 는 `env:` 로 전달해 셸 인젝션을 방지한다.
- 주요 입력값:
  - `scope`: `lines`(기본값, PR에서 추가된 줄만) 또는 `files`(변경 파일 전체)
  - `error-level`: `warn`(기본값, 차단 + 경고) 또는 `error`(차단만 표시)
  - `exclude-rules`: 제외할 규칙 이름(쉼표 구분, 예: `ra-no-error-case-in-class,ra-status-only`)
  - `on-parse-error`: `warn`(기본값, 작업 요약에 `검사 못한 파일 N개` 표시) 또는 `fail`(종료 코드 2)
  - `on-conditional-rethrow`: `warn`(기본값, 경고로 표시) 또는 `fail`(종료 코드 2)
  - `all`: `true` 로 주면 PR diff 대신 저장소 전체 REST Assured 파일을 검사
  - `pip-index-url`: 사내 PyPI 미러 주소가 필요할 때 지정

## 3. Reusable Workflow: 다른 저장소가 부르는 워크플로 (`.github/workflows/restassured-semgrep.yml`)

복사한 뒤 아래 한 줄의 `<MY_ORG>/<REUSABLE_WORKFLOWS_REPO>@v1` 을 실제 공용 저장소 주소와 릴리스 태그로 바꾼다.

```yaml
uses: <MY_ORG>/<REUSABLE_WORKFLOWS_REPO>/actions/restassured-semgrep@v1
```

## 4. 다른 Org/서비스 저장소에서 호출하기

`caller-example.yml` 을 대상 저장소의 `.github/workflows/api-test-semgrep.yml` 로 복사하고 `<MY_ORG>/<REUSABLE_WORKFLOWS_REPO>@v1` 을 바꾼다.

```yaml
name: REST Assured Semgrep

on:
  pull_request:
    paths:
      - '**/*.java'

permissions:
  contents: read

jobs:
  semgrep:
    uses: <MY_ORG>/<REUSABLE_WORKFLOWS_REPO>/.github/workflows/restassured-semgrep.yml@v1
    with:
      error-level: error
      exclude-rules: ra-no-error-case-in-class
```

## 5. 적용 전 체크포인트

1. **상대 경로 사용 금지 및 태그 동기화**: Reusable Workflow 안에서 같은 저장소의 Composite Action을 `./actions/restassured-semgrep` 처럼 상대 경로로 부르면 호출한 대상 저장소 기준으로 해석되어 실패한다. 반드시 `<org>/<reusable-workflows>/actions/restassured-semgrep@<ref>` 전체 경로를 쓰고, 릴리스 태그(`v1`)를 맞춘다.
2. **권한(`security-events: write`)**: 기본 템플릿은 `contents: read` 만 요구하므로 호출 저장소도 `contents: read` 만 있으면 동작한다. `upload-sarif: true` 로 GitHub Code Scanning에 올릴 때만 Reusable Workflow와 호출 저장소 양쪽에 `security-events: write` 를 추가한다.
3. **Enterprise 접근 설정**: 공용 `reusable-workflows` 저장소를 **Internal** 로 두고 `Settings → Actions → General → Access` 에서 **Accessible from repositories in the enterprise** 를 켜면, 같은 설정으로 Reusable Workflow와 내부 Composite Action 모두 다른 Org에서 호출할 수 있다.
