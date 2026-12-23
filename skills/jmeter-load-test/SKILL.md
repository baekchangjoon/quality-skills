---
name: jmeter-load-test
description: Generates an Apache JMeter test plan (.jmx) and a ZIP package for Distributed Load Testing on AWS (DLT). Asks for the target URL, the load shape (threads, ramp-up, loop count, duration), authentication (JWT login, API key, Basic, OAuth2 client credentials), an ordered list of HTTP samplers with expected status codes and JSON values extracted into JMeter variables, CSV test data and teardown calls, then fills a Jinja2 template with a Python generator. Credentials stay in JMeter properties. Can dry-run the result with Taurus (bzt). Use when asked to write a JMeter test plan, a .jmx load or performance test for an HTTP API, or a JMeter test package for AWS DLT.
compatibility: Python 3.9+ with Jinja2 3.1+ to generate. Taurus (bzt) only for the optional dry run. The generated plan targets JMeter 5.x and runs on JMeter or on Distributed Load Testing on AWS.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# JMeter Load Test Script Generator for AWS DLT

## Overview

이 스킬은 [AWS Distributed Load Testing on AWS](https://aws.amazon.com/solutions/implementations/distributed-load-testing-on-aws/) 에 업로드하여 사용할 수 있는 **Apache JMeter (.jmx) 성능 테스트 스크립트**를 자동으로 생성합니다.

사용자와 대화하여 정보를 수집한 후, `generate_jmeter.py`를 실행하여 AWS DLT에서 실행 가능한 JMeter .jmx 파일과 패키지(ZIP)를 생성합니다.

### 생성 결과물
- `output/<test_name>/<test_name>.jmx` — JMeter 테스트 플랜 파일
- `output/<test_name>/data/<csv_file>` — 테스트 데이터 파일 (필요 시)
- `output/<test_name>_jmeter.zip` — AWS DLT 업로드용 패키지
- `output/<test_name>_config.json` — 재사용 가능한 설정 파일

---

## Prerequisites

### 시스템 요구사항
- Python 3.9+
- JMeter 5.x+ (Taurus가 자동 관리 가능)

### 설치
아래 경로는 모두 이 스킬 폴더 기준입니다.

```bash
pip install -r requirements.txt     # Jinja2와 Taurus(bzt)
pip install "jinja2>=3.1.0"         # 생성만 할 때. Taurus 검증은 건너뜁니다
```

---

## AI Agent Instructions

> **이 섹션은 AI 에이전트가 사용자와 인터랙션하는 방식을 정의합니다.**

이 스킬이 호출되면, 아래 단계별 질문으로 정보를 수집하고 `generate_jmeter.py`를 실행합니다.  
**[필수]** 항목은 반드시 수집해야 하며, **[선택]** 항목은 없으면 기본값 또는 생략 처리합니다.

---

## Step 1: [필수] 기본 테스트 설정

```
1. 테스트 이름 (예: user-login-flow)
2. 테스트 대상 Base URL (예: https://api.example.com)
3. 공통 Request Headers (예: Content-Type: application/json) — 없으면 "없음"
4. 공통 Query Parameters (예: version=v1) — 없으면 "없음"
5. 기본 Request Body JSON — 없으면 "없음"
```

선택 입력 (기본값 있음):
```
6. 스레드(사용자) 수 (기본값: 100)
7. Ramp-up 시간 초 (기본값: 30)
8. Loop count — -1은 무한 반복 (기본값: -1)
9. 테스트 지속 시간 초 (기본값: 300 = 5분)
10. P95 응답시간 임계값 ms (기본값: 2000)
```

---

## Step 2: [선택] 인증/보안 설정

```
1) 없음 (Anonymous) ← 기본
2) JWT / Bearer Token — setUp ThreadGroup에서 토큰 발급
3) API Key — HTTP Header Manager에 추가
4) Basic Authentication
5) OAuth2 Client Credentials
```

JWT 선택 시 setUp ThreadGroup이 생성되어:
- HTTP Sampler로 로그인 API 호출
- JSON Extractor로 토큰 추출
- BeanShell PostProcessor로 JMeter 전역 변수에 저장

---

## Step 3: [선택] 비즈니스 플로우

```
JMeter ThreadGroup 내 HTTP Sampler 순서를 정의합니다.
없으면 "없음" (기본: 단일 HTTP Sampler 1개)

각 단계:
- 단계 이름
- HTTP 메서드
- 엔드포인트 경로
- 기대 상태코드 (기본: 200)
- Request Body JSON (POST/PUT 시)
- 응답값 추출 (JSON Extractor 변수명)
- Think time 밀리초 (기본: 1000ms)
```

---

## Step 4: [선택] 테스트 데이터

```
CSV Data Set Config로 외부 데이터를 로드합니다.
없으면 "없음"

[y 선택 시]
- CSV 파일명 (예: users.csv)
- CSV 컬럼 목록 (예: username,password)
- 공유 방식: all threads (기본) / each thread
```

---

## Step 5: [선택] Teardown

```
tearDown ThreadGroup으로 테스트 종료 후 처리합니다.
없으면 "없음"

[y 선택 시]
- 정리 작업 설명
- 정리 API 단계 정의
```

---

## Step 6: 스크립트 생성 실행

수집한 정보를 설정 파일(JSON)로 저장하고 `--config` 로 생성기를 실행하세요. 설정 파일의 키와 값 형식은 [예시 설정](assets/example-config.json)을 따릅니다. 대화형 모드는 터미널 입력을 기다리므로 에이전트는 사용하지 않습니다.

`test_name` 과 `base_url` 은 필수입니다. 기능을 켜면 그 기능의 키도 필수가 됩니다: `auth_type` 이 `jwt` 이면 `auth_endpoint`, `oauth2` 이면 `token_url`, `use_test_data` 가 `true` 이면 `csv_columns`, 각 단계에는 `endpoint`. 필수 키가 빠지면 생성기는 종료 코드 2로 멈추고 빠진 키를 알려 줍니다. 나머지 키는 생략하면 위 질문의 기본값이 적용되고, `business_flow` 가 없으면 `GET /` 한 단계가 들어갑니다.

JMeter 설정 파일은 다른 두 스킬과 형식이 다릅니다. `expected_status` 는 문자열, 대기 시간은 밀리초 단위 `think_time_ms` 입니다. 단계의 `body` 는 JSON 문자열이나 객체로 줄 수 있습니다.

```bash
# 설정 파일로 생성 (에이전트는 이 방식을 사용)
python3 scripts/generate_jmeter.py --config my-test_config.json --output <출력 폴더>

# Taurus 검증 없이 생성 (대상이 운영 주소이거나 쓰기·삭제 단계가 있을 때)
python3 scripts/generate_jmeter.py --config my-test_config.json --output <출력 폴더> --no-validate

# 대화형 모드 (사람이 터미널에서 직접 답할 때). 답한 내용은 output/<test_name>_config.json 에 저장됩니다
python3 scripts/generate_jmeter.py
```

---

## Step 7: Taurus 검증

```bash
bzt output/<test_name>/<test_name>.jmx \
  -o execution.concurrency=1 \
  -o execution.hold-for=10s
```

> Taurus가 스크립트를 실행하면 설정의 Base URL로 실제 요청이 약 10초간 나갑니다. 플로우에 쓰기·삭제 단계가 있으면 그 요청도 나갑니다. 운영 주소를 대상으로 할 때는 `--no-validate` 로 검증을 건너뛰세요. 이 테스트 플랜은 대상 호스트를 생성 시점의 Base URL로 고정하므로 실행 시 `BASE_URL` 로 바꿀 수 없습니다.

---

## AWS DLT 업로드 방법

1. AWS Console → DLT 솔루션 접속
2. "Create Test" 클릭
3. "Script" 탭 → "JMeter" 엔진 선택
4. ZIP 파일 업로드: `output/<test_name>_jmeter.zip`
5. 환경변수 설정 후 테스트 실행

---

## JMeter 테스트 플랜 구조

```
TestPlan
├── setUp ThreadGroup          ← 인증 토큰 발급 (JWT/OAuth2 시)
│   └── HTTP Sampler (login)
│   └── JSON Extractor (token)
│   └── BeanShell PostProcessor
│
├── ThreadGroup (main)
│   ├── HTTP Request Defaults  ← Base URL 설정
│   ├── HTTP Header Manager    ← 공통 헤더 + 인증 헤더
│   ├── CSV Data Set Config    ← 테스트 데이터 (선택)
│   └── [각 API 단계]
│       ├── HTTP Sampler
│       ├── Response Assertion
│       ├── JSON Extractor     ← 응답값 추출 (선택)
│       └── Constant Timer     ← Think time
│
├── tearDown ThreadGroup       ← 후처리 (선택)
│   └── HTTP Sampler (cleanup)
│
├── ResultCollector (Summary)
└── ResultCollector (View Results Tree)
```

---

## 환경변수 설정

| 변수명 | 설명 |
|--------|------|
| `BASE_URL` | 적용되지 않음. 대상은 생성 시점의 Base URL로 고정됩니다 (알려진 제한 참고) |
| `AUTH_USERNAME` | 인증 사용자명 |
| `AUTH_PASSWORD` | 인증 비밀번호 |
| `API_KEY` | API 키 |
| `OAUTH_CLIENT_ID` | OAuth2 Client ID |
| `OAUTH_CLIENT_SECRET` | OAuth2 Client Secret |

---

## 생성 스크립트 특징

- **순차 실행**: ThreadGroup 내 HTTP Sampler가 순서대로 실행
- **외부 데이터**: CSV Data Set Config로 `./data/<filename>` 상대 경로 사용
- **토큰 공유**: setUp ThreadGroup에서 토큰 발급 → `__P(token)` 전역 변수
- **응답 검증**: Response Assertion으로 상태코드 검증
- **변수 추출**: JSON Extractor로 응답값 추출 및 다음 단계 전달
- **Teardown**: tearDown ThreadGroup으로 테스트 종료 후 자동 실행

---

## 알려진 제한

- 대상 호스트·포트·프로토콜은 생성 시점의 Base URL로 고정됩니다. 실행 시 `BASE_URL` 로 바꿀 수 없고, Base URL의 경로 부분(`https://host/api` 의 `/api`)은 버려집니다.
- OAuth2는 Token URL 전체를 서버 이름 칸에 넣으므로 토큰 요청이 만들어지지 않습니다.
- 정리(tearDown) 요청에는 공통 헤더와 인증 헤더가 붙지 않습니다.
- `p95_threshold` 와 `default_body` 는 묻기만 하고 테스트 플랜에 쓰이지 않습니다.
- POST·PUT 본문에 `Content-Type` 이 자동으로 붙지 않습니다. 공통 헤더에 `Content-Type: application/json` 을 넣으세요.
- 값 추출에 쓰는 `JSONPathExtractor` 는 JMeter 기본 구성요소가 아니라 플러그인일 수 있습니다(확인하지 않음).
- 설정값은 이스케이프 없이 XML에 들어갑니다(요청 본문과 공통 쿼리 파라미터 제외). 그래서 `<`, `>`, `&`, 큰따옴표, `--`, 줄바꿈을 쓸 수 없고, 있으면 생성기가 종료 코드 2로 멈춥니다. `${이름}` 형태의 JMeter 변수는 경로와 본문에 쓸 수 있지만 `${__함수()}` 호출은 거부합니다. `test_name` 은 영문자로 시작하고 영문자·숫자·밑줄·하이픈만, `test_data_file` 은 폴더 없는 파일 이름만, 메서드는 GET·POST·PUT·PATCH·DELETE만 됩니다. 이 검사는 위험한 문자를 거부할 뿐 이스케이프는 아니므로, 출처를 모르는 설정 파일로 만든 스크립트는 실행 전에 읽어 보세요.
- 자체 테스트는 테스트 플랜이 생성되고 XML 형식에 맞는지만 확인합니다. JMeter에서 실행해 본 결과는 없습니다.

---

## 관련 스킬

- `k6-load-test` — K6 (.js) 성능 테스트 스크립트 생성
- `locust-load-test` — Python 기반 Locust 성능 테스트 스크립트 생성
