---
name: locust-load-test
description: Generates a Locust load test script (locustfile.py) and a ZIP package for Distributed Load Testing on AWS (DLT). Asks for the target URL, the wait time between tasks, authentication (JWT login, API key, Basic, OAuth2 client credentials), an ordered list of API calls run as a SequentialTaskSet with expected status codes, CSV test data and teardown calls, then fills a Jinja2 template with a Python generator. User count, spawn rate and run time are not written into the file; set them in DLT or on the locust command line. Credentials stay in environment variables. Can dry-run the result with Taurus (bzt). Use when asked to write a locustfile, a Python load or performance test for an HTTP API, or a Locust test package for AWS DLT.
compatibility: Python 3.9+ with Jinja2 3.1+ to generate. Taurus (bzt) only for the optional dry run. The generated locustfile needs Python 3.10+ and Locust 2.15+, and runs on Locust or on Distributed Load Testing on AWS.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# Locust Load Test Script Generator for AWS DLT

## Overview

이 스킬은 [AWS Distributed Load Testing on AWS](https://aws.amazon.com/solutions/implementations/distributed-load-testing-on-aws/) 에 업로드하여 사용할 수 있는 **Locust (.py) 성능 테스트 스크립트**를 자동으로 생성합니다.

사용자와 대화하여 정보를 수집한 후, `generate_locust.py`를 실행하여 AWS DLT에서 실행 가능한 Locust 스크립트와 패키지(ZIP)를 생성합니다.

### 생성 결과물
- `output/<test_name>/locustfile.py` — Locust 테스트 스크립트
- `output/<test_name>/data/<csv_file>` — 테스트 데이터 파일 (필요 시)
- `output/<test_name>_locust.zip` — AWS DLT 업로드용 패키지
- `output/<test_name>_config.json` — 재사용 가능한 설정 파일

---

## Prerequisites

### 시스템 요구사항
- Python 3.9+

### 설치
아래 경로는 모두 이 스킬 폴더 기준입니다.

```bash
pip install -r requirements.txt     # Jinja2와 Taurus(bzt)
pip install "jinja2>=3.1.0"         # 생성만 할 때. Taurus 검증은 건너뜁니다
```

---

## AI Agent Instructions

> **이 섹션은 AI 에이전트가 사용자와 인터랙션하는 방식을 정의합니다.**

이 스킬이 호출되면, 아래 단계별 질문을 통해 정보를 수집하고 `generate_locust.py`를 실행합니다.  
**[필수]** 항목은 반드시 수집해야 하며, **[선택]** 항목은 사용자가 "없음"이라 답하면 기본값 또는 생략으로 처리합니다.

---

## Step 1: [필수] 기본 테스트 설정

다음 정보를 반드시 수집하세요:

```
1. 테스트 이름은 무엇인가요? (예: user-login-flow, checkout-process)
2. 테스트 대상 Base URL은 무엇인가요? (예: https://api.example.com)
3. 공통 Request Headers를 알려주세요. (예: Content-Type: application/json)
   → 없으면 "없음"
4. 공통 Query Parameters를 알려주세요. (예: version=v1&locale=ko)
   → 없으면 "없음"
5. 기본 Request Body 구조를 알려주세요. (JSON 형태)
   → 없으면 "없음"
```

선택 입력 (기본값 제공):
```
6. 최대 동시 사용자 수 (기본값: 100)
7. 사용자 증가 속도 (spawn-rate, 초당 증가, 기본값: 10)
8. 테스트 지속 시간 (기본값: 5m)
9. Wait time 최솟값 초 (기본값: 1)
10. Wait time 최댓값 초 (기본값: 3)
```

---

## Step 2: [선택] 인증/보안 설정

```
API 인증 방식을 알려주세요. 없으면 "없음":

1) 없음 (Anonymous) ← 기본
2) JWT / Bearer Token
3) API Key
4) Basic Authentication
5) OAuth2 Client Credentials
```

---

## Step 3: [선택] 비즈니스 플로우 (API 순차 실행)

```
SequentialTaskSet으로 API 호출 순서를 정의합니다.
없으면 "없음" (기본: 단일 API 1회 호출)

각 단계:
- 단계 이름
- HTTP 메서드
- 엔드포인트 경로
- 기대 HTTP 상태코드 (기본: 200)
- Request Body JSON (POST/PUT 시)
- 응답값 추출 변수 (다음 단계 사용 시)
- Think time 초 (기본: 1)
```

---

## Step 4: [선택] 테스트 데이터

```
외부 CSV 파일로 테스트 데이터를 제공하시겠습니까? (없으면 "없음")

[y 선택 시]
1. CSV 파일명 (예: users.csv)
2. CSV 컬럼 목록 (예: username,password)
3. 데이터 선택 방식: sequential / random
```

---

## Step 5: [선택] 테스트 종료 후 처리 (Teardown)

```
테스트 완료 후 데이터 정리/DB 원복이 필요한가요? (없으면 "없음")

Locust의 @events.test_stop 리스너로 구현됩니다.

[y 선택 시]
1. 정리 작업 설명
2. 정리 API 단계 정의
```

---

## Step 6: 스크립트 생성 실행

수집한 정보를 설정 파일(JSON)로 저장하고 `--config` 로 생성기를 실행하세요. 설정 파일의 키와 값 형식은 [예시 설정](assets/example-config.json)을 따릅니다. 대화형 모드는 터미널 입력을 기다리므로 에이전트는 사용하지 않습니다.

`test_name` 과 `base_url` 은 필수입니다. 기능을 켜면 그 기능의 키도 필수가 됩니다: `auth_type` 이 `jwt` 이면 `auth_endpoint`, `oauth2` 이면 `token_url`, `use_test_data` 가 `true` 이면 `csv_columns`, 각 단계에는 `endpoint`. 필수 키가 빠지면 생성기는 종료 코드 2로 멈추고 빠진 키를 알려 줍니다. 나머지 키는 생략하면 위 질문의 기본값이 적용되고, `business_flow` 가 없으면 `GET /` 한 단계가 들어갑니다.

```bash
# 설정 파일로 생성 (에이전트는 이 방식을 사용)
python3 scripts/generate_locust.py --config my-test_config.json --output <출력 폴더>

# Taurus 검증 없이 생성 (대상이 운영 주소이거나 쓰기·삭제 단계가 있을 때)
python3 scripts/generate_locust.py --config my-test_config.json --output <출력 폴더> --no-validate

# 대화형 모드 (사람이 터미널에서 직접 답할 때). 답한 내용은 output/<test_name>_config.json 에 저장됩니다
python3 scripts/generate_locust.py
```

---

## Step 7: Taurus 검증

```bash
bzt output/<test_name>/locustfile.py \
  -o execution.concurrency=1 \
  -o execution.hold-for=10s
```

> Taurus가 스크립트를 실행하면 설정의 Base URL로 실제 요청이 약 10초간 나갑니다. 플로우에 쓰기·삭제 단계가 있으면 그 요청도 나갑니다. 운영 주소를 대상으로 할 때는 `--no-validate` 로 검증을 건너뛰세요.

---

## AWS DLT 업로드 방법

1. AWS Console → DLT 솔루션 접속
2. "Create Test" 클릭
3. "Script" 탭 → "Locust" 엔진 선택
4. ZIP 파일 업로드: `output/<test_name>_locust.zip`
5. 환경변수 설정 후 테스트 실행

---

## 환경변수 설정

| 변수명 | 설명 |
|--------|------|
| `BASE_URL` | 테스트 대상 URL |
| `AUTH_USERNAME` | 인증 사용자명 |
| `AUTH_PASSWORD` | 인증 비밀번호 |
| `API_KEY` | API 키 |
| `OAUTH_CLIENT_ID` | OAuth2 Client ID |
| `OAUTH_CLIENT_SECRET` | OAuth2 Client Secret |

---

## 생성 스크립트 특징

- **순차 실행**: `SequentialTaskSet`으로 API 호출 순서 보장
- **외부 데이터**: 모듈 레벨 CSV 로드 (상대 경로 `./data/` 사용)
- **인증**: `on_start()`에서 인증 처리 (VU별)
- **Teardown**: `@events.test_stop` 리스너로 테스트 종료 후 처리
- **catch_response**: 상세한 오류 추적을 위해 context manager 패턴 사용

---

## 알려진 제한

- `peak_users`, `spawn_rate`, `run_time` 은 스크립트에 들어가지 않습니다. 사용자 수·증가 속도·지속 시간은 AWS DLT 테스트 설정이나 `locust -u <사용자 수> -r <증가 속도> -t <시간>` 으로 지정하세요. 스크립트에 반영되는 부하 설정은 대기 시간(`wait_min`, `wait_max`)뿐입니다.
- 응답에서 추출한 값(`self.ctx`)과 CSV에서 고른 행(`self.record`)은 다음 단계의 경로나 본문에 자동으로 들어가지 않습니다. 추출 경로는 응답 최상위 키만 됩니다(`data.id` 같은 중첩 경로는 안 됨).
- 요청 본문에 `true`, `false`, `null` 이 있으면 생성된 파일이 실행 중 `NameError` 로 멈춥니다(JSON 표기가 Python 코드에 그대로 들어감).
- 정리(teardown) 호출에는 인증 헤더가 붙지 않습니다. 대상 주소는 `--host` 를 주지 않으면 생성 시점의 Base URL입니다(`BASE_URL` 환경변수는 부하 단계에만 적용).
- `sequential` 데이터 선택은 사용자마다 첫 행부터 시작하므로 모든 사용자가 같은 행을 씁니다.
- 설정값은 이스케이프 없이 파일에 들어갑니다. 그래서 요청 본문을 뺀 모든 값에서 큰따옴표, 역슬래시, 중괄호, 줄바꿈을 쓸 수 없고, 있으면 생성기가 종료 코드 2로 멈춥니다. 단계 이름은 함수 이름이 되므로 글자·숫자·밑줄·공백·하이픈만 됩니다. `test_name` 은 영문자로 시작하고 영문자·숫자·밑줄·하이픈만, `test_data_file` 은 폴더 없는 파일 이름만, 메서드는 GET·POST·PUT·PATCH·DELETE만 됩니다. 이 검사는 위험한 문자를 거부할 뿐 이스케이프는 아니므로, 출처를 모르는 설정 파일로 만든 스크립트는 실행 전에 읽어 보세요.
- `default_body` 는 묻기만 하고 스크립트에 쓰이지 않습니다.
- 생성된 파일은 Python 3.10 이상이 필요합니다.
- 자체 테스트는 파일이 생성되고 Python 문법에 맞는지만 확인합니다. Locust에서 실행해 본 결과는 없습니다. Taurus가 `.py` 파일을 직접 받아 실행하는지도 확인하지 않았습니다.

---

## 관련 스킬

- `k6-load-test` — K6 (.js) 성능 테스트 스크립트 생성
- `jmeter-load-test` — Apache JMeter (.jmx) 성능 테스트 스크립트 생성
