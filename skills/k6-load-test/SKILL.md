---
name: k6-load-test
description: Generates a k6 load test script (.js) and a ZIP package for Distributed Load Testing on AWS (DLT). Asks for the target URL, the load shape (virtual users, ramp-up, steady state, ramp-down), p95 and error-rate thresholds, authentication (JWT login, API key, Basic, OAuth2 client credentials), an ordered list of API calls with expected status codes, CSV test data and teardown calls, then fills a Jinja2 template with a Python generator. Credentials stay in environment variables. Can dry-run the result with Taurus (bzt). Use when asked to write a k6 script, a load or performance test for an HTTP API, or a k6 test package for AWS DLT.
compatibility: Python 3.9+ with Jinja2 3.1+ to generate. Taurus (bzt) only for the optional dry run. The generated script runs on k6 or on Distributed Load Testing on AWS.
metadata:
  author: baekchangjoon
  version: "1.0.0"
  language: ko
---

# K6 Load Test Script Generator for AWS DLT

## Overview

이 스킬은 [AWS Distributed Load Testing on AWS](https://aws.amazon.com/solutions/implementations/distributed-load-testing-on-aws/) 에 업로드하여 사용할 수 있는 **K6 (.js) 성능 테스트 스크립트**를 자동으로 생성합니다.

사용자와 대화하여 정보를 수집한 후, `generate_k6.py`를 실행하여 AWS DLT에서 실행 가능한 K6 스크립트와 패키지(ZIP)를 생성합니다.

### 생성 결과물
- `output/<test_name>/<test_name>.js` — K6 테스트 스크립트
- `output/<test_name>/data/<csv_file>` — 테스트 데이터 파일 (필요 시)
- `output/<test_name>_k6.zip` — AWS DLT 업로드용 패키지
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

이 스킬이 호출되면, 아래 단계별 질문을 통해 정보를 수집하고 `generate_k6.py`를 실행합니다.  
**[필수]** 항목은 반드시 수집해야 하며, **[선택]** 항목은 사용자가 "없음"이라 답하면 기본값 또는 생략으로 처리합니다.

---

## Step 1: [필수] 기본 테스트 설정

다음 정보를 반드시 수집하세요:

```
1. 테스트 이름은 무엇인가요? (예: user-login-flow, checkout-process)
2. 테스트 대상 Base URL은 무엇인가요? (예: https://api.example.com)
3. 공통 Request Headers를 알려주세요. (예: Content-Type: application/json, Accept: application/json)
   → 여러 개면 줄바꿈으로 구분. 없으면 "없음"
4. 공통 Query Parameters를 알려주세요. (예: version=v1&locale=ko)
   → 없으면 "없음"
5. 기본 Request Body 구조를 알려주세요. (JSON 형태)
   → 없으면 "없음"
```

다음은 기본값이 있는 선택 입력입니다 (모르면 Enter/생략 가능):
```
6. 최대 동시 가상 사용자(VU) 수 (기본값: 100)
7. Ramp-up 시간 (기본값: 30s)
8. Steady state 유지 시간 (기본값: 5m)
9. Ramp-down 시간 (기본값: 30s)
10. P95 응답시간 임계값 ms (기본값: 2000)
11. 허용 오류율 0~1 (기본값: 0.01)
```

---

## Step 2: [선택] 인증/보안 설정

```
API 인증 방식을 알려주세요. 없으면 "없음"으로 답해주세요.

선택지:
1) 없음 (Anonymous) ← 기본
2) JWT / Bearer Token — 로그인 API로 토큰 발급
3) API Key — 헤더에 고정 키 포함
4) Basic Authentication
5) OAuth2 Client Credentials
```

[JWT 선택 시 추가 질문]
```
- 로그인 엔드포인트: (예: /api/auth/login)
- 응답에서 토큰 JSON 경로: (예: data.token)
- 토큰 접두사: (기본값: Bearer)
```

[API Key 선택 시]
```
- API 키 헤더명: (예: X-API-Key)
```

[OAuth2 선택 시]
```
- Token URL: (예: https://auth.example.com/oauth/token)
- Client ID 환경변수명: (기본값: OAUTH_CLIENT_ID)
- Client Secret 환경변수명: (기본값: OAUTH_CLIENT_SECRET)
```

> 실제 인증 정보는 스크립트에 하드코딩하지 않고 환경변수로 주입합니다.

---

## Step 3: [선택] 비즈니스 플로우 (API 순차 실행)

```
성능 테스트 시나리오를 구성하는 API 호출 순서를 정의합니다.
없으면 "없음"으로 답해주세요. (기본: 단일 API 1회 호출)

예시 (쇼핑몰 구매 플로우):
1. [GET]  /api/products      → 상품 목록 조회 (200)
2. [GET]  /api/products/{id} → 상품 상세 조회 (200)
3. [POST] /api/cart          → 장바구니 추가  (201)
4. [POST] /api/orders        → 주문 생성     (201) → orderId 추출
5. [GET]  /api/orders/{id}   → 주문 확인     (200)

각 단계:
- 단계 이름
- HTTP 메서드 (GET/POST/PUT/PATCH/DELETE)
- 엔드포인트 경로
- 기대 HTTP 상태코드 (기본: 200)
- Request Body JSON (POST/PUT 시)
- 응답값 추출 변수 (예: orderId = data.id) — 다음 단계에서 사용
- Think time 초 (기본: 1)
```

---

## Step 4: [선택] 테스트 데이터

```
외부 CSV 파일로 테스트 데이터를 제공하시겠습니까?
없으면 "없음"으로 답해주세요.

예시 사용 케이스:
- 여러 사용자 계정으로 동시 테스트
- 다양한 상품 ID로 테스트

[y 선택 시 추가 질문]
1. CSV 파일명 (예: users.csv)
2. CSV 컬럼 목록 (예: username,password,productId)
3. 데이터 선택 방식: sequential(순차) / random(무작위)
```

생성되는 CSV 예시:
```csv
username,password,productId
testuser1,pass123,PROD001
testuser2,pass456,PROD002
```

---

## Step 5: [선택] 테스트 종료 후 처리 (Teardown)

```
테스트 완료 후 데이터 정리나 DB 원복이 필요한가요?
없으면 "없음"으로 답해주세요.

예시:
- 테스트 중 생성된 주문/사용자 데이터 삭제
- 테스트 DB 원복 API 호출

[y 선택 시]
1. 정리 작업 설명
2. 정리 API 단계 정의:
   - HTTP 메서드 + 엔드포인트
   - Request Body (필요 시)
```

---

## Step 6: 스크립트 생성 실행

수집한 정보를 설정 파일(JSON)로 저장하고 `--config` 로 생성기를 실행하세요. 설정 파일의 키와 값 형식은 [예시 설정](assets/example-config.json)을 따릅니다. 대화형 모드는 터미널 입력을 기다리므로 에이전트는 사용하지 않습니다.

`test_name` 과 `base_url` 은 필수입니다. 기능을 켜면 그 기능의 키도 필수가 됩니다: `auth_type` 이 `jwt` 이면 `auth_endpoint`, `oauth2` 이면 `token_url`, `use_test_data` 가 `true` 이면 `csv_columns`, 각 단계에는 `endpoint`. 필수 키가 빠지면 생성기는 종료 코드 2로 멈추고 빠진 키를 알려 줍니다. 나머지 키는 생략하면 위 질문의 기본값이 적용되고, `business_flow` 가 없으면 `GET /` 한 단계가 들어갑니다.

```bash
# 설정 파일로 생성 (에이전트는 이 방식을 사용)
python3 scripts/generate_k6.py --config my-test_config.json --output <출력 폴더>

# Taurus 검증 없이 생성 (대상이 운영 주소이거나 쓰기·삭제 단계가 있을 때)
python3 scripts/generate_k6.py --config my-test_config.json --output <출력 폴더> --no-validate

# 대화형 모드 (사람이 터미널에서 직접 답할 때). 답한 내용은 output/<test_name>_config.json 에 저장됩니다
python3 scripts/generate_k6.py
```

---

## Step 7: Taurus 검증

생성 후 자동으로 Taurus를 통한 검증이 실행됩니다:

```bash
bzt output/<test_name>/<test_name>.js \
  -o execution.concurrency=1 \
  -o execution.hold-for=10s
```

> Taurus가 스크립트를 실행하면 설정의 Base URL로 실제 요청이 약 10초간 나갑니다. 플로우에 쓰기·삭제 단계가 있으면 그 요청도 나갑니다. 운영 주소를 대상으로 할 때는 `--no-validate` 로 검증을 건너뛰거나, 검증용 주소로 생성한 뒤 실행 시 `BASE_URL` 환경변수로 대상을 바꾸세요.

---

## AWS DLT 업로드 방법

1. AWS Console → DLT 솔루션 접속
2. "Create Test" 클릭
3. "Script" 탭 → "K6" 엔진 선택
4. ZIP 파일 업로드: `output/<test_name>_k6.zip`
5. 환경변수 설정 후 테스트 실행

---

## 환경변수 설정

| 변수명 | 설명 | 예시 |
|--------|------|------|
| `BASE_URL` | 테스트 대상 URL | `https://api.prod.example.com` |
| `AUTH_USERNAME` | 인증 사용자명 | `testuser@example.com` |
| `AUTH_PASSWORD` | 인증 비밀번호 | `securepass` |
| `API_KEY` | API 키 | `sk-xxxx` |
| `OAUTH_CLIENT_ID` | OAuth2 Client ID | `my-client-id` |
| `OAUTH_CLIENT_SECRET` | OAuth2 Client Secret | `my-secret` |

---

## 생성 스크립트 특징

- **순차 실행**: `group()`으로 비즈니스 플로우 단계 순서 보장
- **외부 데이터**: `SharedArray` + `papaparse`로 CSV 로드 (행을 요청에 넣는 부분은 직접 작성)
- **동적 인증**: `setup()`에서 토큰 발급, 모든 VU에서 공유
- **커스텀 메트릭**: Counter/Rate/Trend로 상세 성능 측정
- **Teardown**: 테스트 종료 후 자동 데이터 정리
- **상대 경로**: `./data/<filename>` 사용 (AWS DLT 호환)
- **환경변수**: 민감 정보는 `__ENV.VAR_NAME` 참조
- **로그**: 실패한 단계는 상태 코드만 기록. 응답 본문은 `DEBUG` 환경변수를 줬을 때만 앞 500자 기록

---

## 예시 대화

```
사용자: K6 성능 테스트 스크립트 만들어줘. 쇼핑몰 구매 플로우야.

AI: K6 스크립트를 생성하겠습니다. 몇 가지 정보가 필요합니다.

[Step 1 - 필수]
1. 테스트 이름을 알려주세요. (예: shopping-purchase-flow)
2. Base URL은 무엇인가요? (예: https://api.shop.com)
3. 공통 Request Headers를 알려주세요.
4. Query Parameters가 있나요?
5. 기본 Request Body 구조가 있나요?

사용자: 테스트 이름은 shopping-flow, URL은 https://api.myshop.com,
헤더는 Content-Type: application/json, 쿼리/바디는 없음

AI: 감사합니다. 다음으로 인증 방식을 알려주세요 (없으면 "없음")...
```

---

## 알려진 제한

- 응답에서 추출한 값(`ctx`)과 CSV에서 고른 행(`record`)은 스크립트에 변수로만 들어갑니다. 다음 단계의 경로나 본문에 자동으로 들어가지 않으므로, 사용하려면 생성된 스크립트를 직접 고쳐야 합니다.
- 설정값은 이스케이프 없이 스크립트에 들어갑니다. 그래서 요청 본문을 뺀 모든 값에서 작은따옴표, 백틱, 역슬래시, `${`, 줄바꿈을 쓸 수 없고, 있으면 생성기가 종료 코드 2로 멈춥니다. `test_name` 은 영문자로 시작하고 영문자·숫자·밑줄·하이픈만, `test_data_file` 은 폴더 없는 파일 이름만, 메서드는 GET·POST·PUT·PATCH·DELETE만 됩니다. 이 검사는 위험한 문자를 거부할 뿐 이스케이프는 아니므로, 출처를 모르는 설정 파일로 만든 스크립트는 실행 전에 읽어 보세요.
- `default_body` 는 묻기만 하고 스크립트에 쓰이지 않습니다.
- 자체 테스트는 스크립트가 생성되고 JavaScript 문법에 맞는지만 확인합니다. k6에서 실행해 본 결과는 없습니다.
- Taurus가 `.js` 파일을 직접 받아 실행하는지는 확인하지 않았습니다.

---

## 관련 스킬

- `locust-load-test` — Python 기반 Locust 성능 테스트 스크립트 생성
- `jmeter-load-test` — Apache JMeter (.jmx) 성능 테스트 스크립트 생성
