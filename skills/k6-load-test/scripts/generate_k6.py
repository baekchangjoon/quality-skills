#!/usr/bin/env python3
"""
K6 Load Test Script Generator for AWS Distributed Load Testing (DLT)

Usage:
    python generate_k6.py                              # Interactive mode
    python generate_k6.py --config config.json         # Config file mode
    python generate_k6.py --output ./my-tests          # Custom output directory
    python generate_k6.py --config config.json --no-validate   # Skip the Taurus (bzt) dry run
"""

import argparse
import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
DEFAULT_OUTPUT_DIR = Path("./output")


# ---------------------------------------------------------------------------
# Input helpers
# ---------------------------------------------------------------------------

def ask(prompt: str, default=None, required: bool = True) -> str:
    display = prompt
    if default is not None:
        display += f" [기본값: {default}]"
    display += ": "
    while True:
        val = input(display).strip()
        if val:
            return val
        if default is not None:
            return str(default)
        if not required:
            return ""
        print("  ※ 필수 항목입니다. 값을 입력해주세요.")


def ask_yn(prompt: str, default: bool = False) -> bool:
    suffix = " (y/n) [기본값: {}]: ".format("y" if default else "n")
    val = input(prompt + suffix).strip().lower()
    if not val:
        return default
    return val.startswith("y")


def parse_headers(raw: str) -> dict:
    """Parse 'Key: Value\nKey2: Value2' into dict."""
    headers = {}
    for line in raw.splitlines():
        line = line.strip()
        if ":" in line:
            k, _, v = line.partition(":")
            headers[k.strip()] = v.strip()
    return headers


def parse_query_params(raw: str) -> dict:
    """Parse 'key=value&key2=value2' or 'key=value\nkey2=value2' into dict."""
    params = {}
    raw = raw.replace("&", "\n")
    for line in raw.splitlines():
        line = line.strip()
        if "=" in line:
            k, _, v = line.partition("=")
            params[k.strip()] = v.strip()
    return params


# ---------------------------------------------------------------------------
# Information collectors
# ---------------------------------------------------------------------------

def collect_basic_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 1] 기본 테스트 설정 (필수)")
    print("=" * 60)

    config = {}
    config["test_name"] = ask("테스트 이름 (예: user-login-flow)")
    config["base_url"] = ask("Base URL (예: https://api.example.com)")

    print("\n공통 Request Headers를 입력하세요.")
    print("  형식: 'Key: Value' (여러 줄 입력 후 빈 줄로 완료, 없으면 Enter)")
    lines = []
    while True:
        line = input("  Header> ").strip()
        if not line:
            break
        lines.append(line)
    config["common_headers"] = parse_headers("\n".join(lines)) if lines else {}

    print("\n공통 Query Parameters를 입력하세요.")
    print("  형식: 'key=value' (여러 줄 또는 &구분, 없으면 Enter)")
    qp_raw = input("  QueryParams> ").strip()
    config["common_query_params"] = parse_query_params(qp_raw) if qp_raw and qp_raw.lower() != "없음" else {}

    print("\n기본 Request Body 구조를 JSON으로 입력하세요. (없으면 Enter)")
    body_raw = input("  Body JSON> ").strip()
    if body_raw and body_raw.lower() not in ("없음", "none", ""):
        try:
            config["default_body"] = json.loads(body_raw)
        except json.JSONDecodeError:
            print("  ※ JSON 파싱 실패. 문자열로 저장합니다.")
            config["default_body"] = body_raw
    else:
        config["default_body"] = None

    print("\n부하 설정 (Enter 입력 시 기본값 사용)")
    config["peak_users"] = int(ask("최대 가상 사용자 수", default=100))
    config["ramp_up"] = ask("Ramp-up 시간 (예: 30s, 1m)", default="30s")
    config["steady_state"] = ask("Steady state 시간 (예: 5m)", default="5m")
    config["ramp_down"] = ask("Ramp-down 시간", default="30s")
    config["p95_threshold"] = int(ask("P95 응답시간 임계값 (ms)", default=2000))
    config["error_rate_threshold"] = float(ask("허용 오류율 (0~1)", default=0.01))

    return config


def collect_auth_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 2] 인증/보안 설정 (선택 — 없으면 Enter)")
    print("=" * 60)
    print("  1) 없음 (Anonymous)")
    print("  2) JWT / Bearer Token")
    print("  3) API Key")
    print("  4) Basic Authentication")
    print("  5) OAuth2 Client Credentials")

    choice = ask("인증 방식 선택 (1-5)", default="1")
    auth_map = {"1": "none", "2": "jwt", "3": "api_key", "4": "basic", "5": "oauth2"}
    auth_type = auth_map.get(choice, "none")

    cfg = {"auth_type": auth_type}

    if auth_type == "jwt":
        cfg["auth_endpoint"] = ask("로그인 엔드포인트 경로 (예: /api/auth/login)")
        cfg["token_path"] = ask("응답에서 토큰 JSON 경로 (예: data.token)", default="token")
        cfg["token_prefix"] = ask("토큰 접두사", default="Bearer")
    elif auth_type == "api_key":
        cfg["api_key_header"] = ask("API 키 헤더명 (예: X-API-Key)", default="X-API-Key")
    elif auth_type == "oauth2":
        cfg["token_url"] = ask("Token URL")
        cfg["client_id_env"] = ask("Client ID 환경변수명", default="OAUTH_CLIENT_ID")
        cfg["client_secret_env"] = ask("Client Secret 환경변수명", default="OAUTH_CLIENT_SECRET")

    return cfg


def collect_business_flow() -> list:
    print("\n" + "=" * 60)
    print("[Step 3] 비즈니스 플로우 (선택 — 없으면 Enter로 건너뜀)")
    print("=" * 60)
    print("API 호출 순서를 정의합니다. 완료 시 이름 입력란에서 Enter 또는 'done'.")

    steps = []
    idx = 1
    while True:
        print(f"\n  --- 단계 {idx} ---")
        name = input(f"  단계 이름 ('done' 또는 Enter로 완료): ").strip()
        if not name or name.lower() == "done":
            break

        step: dict = {"name": name}
        methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
        method = ask(f"  HTTP 메서드 ({chr(47).join(methods)})", default="GET").upper()
        while method not in methods:
            method = ask(f"  HTTP 메서드 ({chr(47).join(methods)})", default="GET").upper()
        step["method"] = method
        step["endpoint"] = ask("  엔드포인트 경로 (예: /api/users)")
        step["expected_status"] = int(ask("  기대 상태코드", default=200))

        if method in ("POST", "PUT", "PATCH"):
            body_raw = input("  Request Body JSON (없으면 Enter): ").strip()
            if body_raw and body_raw.lower() not in ("없음", "none"):
                try:
                    step["body"] = json.loads(body_raw)
                except json.JSONDecodeError:
                    step["body"] = body_raw

        step["think_time"] = float(ask("  Think time (초)", default=1))

        extract_var = input("  응답값 추출 변수명 (없으면 Enter): ").strip()
        if extract_var:
            step["extract"] = {
                "var": extract_var,
                "path": ask(f"  추출 JSON 경로 (예: data.id)"),
            }

        steps.append(step)
        idx += 1

    return steps


def collect_test_data_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 4] 테스트 데이터 (선택 — 없으면 Enter)")
    print("=" * 60)

    if not ask_yn("외부 CSV 파일로 테스트 데이터를 제공하시겠습니까?", default=False):
        return {"use_test_data": False}

    cfg = {"use_test_data": True}
    cfg["test_data_file"] = ask("CSV 파일명 (예: users.csv)", default="test_data.csv")
    cfg["csv_columns"] = ask("CSV 컬럼 목록 (쉼표 구분, 예: username,password,userId)")
    cfg["select_mode"] = ask("데이터 선택 방식 (sequential/random)", default="sequential")
    return cfg


def collect_cleanup_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 5] 테스트 종료 후 처리 Teardown (선택 — 없으면 Enter)")
    print("=" * 60)

    if not ask_yn("테스트 종료 후 데이터 정리/DB 원복이 필요한가요?", default=False):
        return {"cleanup_enabled": False}

    cfg = {"cleanup_enabled": True}
    cfg["cleanup_description"] = ask("정리 작업 설명 (예: 테스트 주문 삭제)")

    cleanup_steps = []
    idx = 1
    while True:
        print(f"\n  --- 정리 단계 {idx} ---")
        name = input("  단계 이름 ('done' 또는 Enter로 완료): ").strip()
        if not name or name.lower() == "done":
            break

        step: dict = {"name": name}
        step["method"] = ask("  HTTP 메서드", default="DELETE").upper()
        step["endpoint"] = ask("  엔드포인트 경로")
        body_raw = input("  Request Body JSON (없으면 Enter): ").strip()
        if body_raw and body_raw.lower() not in ("없음", "none"):
            try:
                step["body"] = json.loads(body_raw)
            except json.JSONDecodeError:
                step["body"] = body_raw
        cleanup_steps.append(step)
        idx += 1

    cfg["cleanup_steps"] = cleanup_steps
    return cfg


# Defaults for a config file that leaves keys out. Same values as the questions in interactive mode.
CONFIG_DEFAULTS = {
    "common_headers": {}, "common_query_params": {}, "default_body": None,
    "peak_users": 100, "ramp_up": "30s", "steady_state": "5m", "ramp_down": "30s",
    "p95_threshold": 2000, "error_rate_threshold": 0.01,
    "auth_type": "none", "use_test_data": False, "cleanup_enabled": False,
}
DEFAULT_STEP = {"name": "API 호출", "method": "GET", "endpoint": "/", "expected_status": 200, "think_time": 1}


AUTH_TYPES = ("none", "jwt", "api_key", "basic", "oauth2")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Config values are written into the generated script as text, without escaping. These checks
# refuse the values that could end a string, be run as code, or name a file outside the output folder.
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
ENV_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STEP_NAME_PATTERN = re.compile(r"[\w -]+")
FORBIDDEN = ("'", "`", "\\", "${")
# Request bodies are serialized by the template, not pasted in. Only these exact places are bodies:
# a header or query parameter that is merely named "body" is checked like any other value.
BODY_PLACE = re.compile(r"default_body|(business_flow|cleanup_steps)\[\d+\]\.body")
# Values the template writes as bare numbers, outside any quotes.
NUMBERS = {"peak_users": int, "p95_threshold": int, "error_rate_threshold": float}
STEP_NUMBERS = {"expected_status": int, "think_time": float}


def _stop(message: str) -> None:
    print(f"설정 파일 오류: {message}", file=sys.stderr)
    sys.exit(2)


def _complete_step(step: dict, where: str, default_method: str) -> None:
    if not step.get("endpoint"):
        _stop(f"{where}.endpoint 가 없습니다")
    for key in ("endpoint", "name"):
        if key in step and not isinstance(step[key], str):
            _stop(f"{where}.{key}: 문자열이어야 합니다")
    step.setdefault("name", "step " + re.sub(r"\D", "", where))
    step["method"] = str(step.get("method") or default_method).upper()
    if step["method"] not in METHODS:
        _stop(f"{where}.method 는 {', '.join(METHODS)} 중 하나여야 합니다: {step['method']}")


def _strings(value, where: str):
    """Every key and string value in a config, with its place. Request bodies are left out."""
    if isinstance(value, dict):
        for key, item in value.items():
            place = f"{where}.{key}" if where else str(key)
            yield place, str(key)
            if not BODY_PLACE.fullmatch(place):
                yield from _strings(item, place)
    elif isinstance(value, list):
        for number, item in enumerate(value, 1):
            yield from _strings(item, f"{where}[{number}]")
    elif isinstance(value, str):
        yield where, value


# The only places where a config holds an object or a list. Anywhere else the template would
# paste the container in as Python text, quotes and brackets included.
CONTAINERS = {"common_headers": dict, "common_query_params": dict, "business_flow": list, "cleanup_steps": list}


def _one_value(value, where: str) -> None:
    if isinstance(value, (dict, list)):
        _stop(f"{where}: 객체나 배열이 아니라 값 하나여야 합니다")


def _check_shapes(config: dict) -> None:
    for key, kind in CONTAINERS.items():
        if key in config and config[key] is None:
            config[key] = kind()  # null for "none": same as leaving the key out
    for key, value in config.items():
        kind = CONTAINERS.get(key)
        if key == "default_body":
            continue
        if kind is None:
            _one_value(value, key)
        elif not isinstance(value, kind):
            _stop(f"{key}: {'객체' if kind is dict else '배열'}여야 합니다")
    for key in ("common_headers", "common_query_params"):
        for name, value in config.get(key, {}).items():
            _one_value(value, f"{key}.{name}")
    for group in ("business_flow", "cleanup_steps"):
        for number, step in enumerate(config.get(group, []), 1):
            where = f"{group}[{number}]"
            if not isinstance(step, dict):
                _stop(f"{where}: 객체여야 합니다")
            if "extract" in step and step["extract"] is None:
                del step["extract"]  # null for "none"
            for key, value in step.items():
                if key == "body":
                    continue
                if key == "extract":
                    names = value if isinstance(value, dict) else {}
                    if not (isinstance(names.get("var"), str) and isinstance(names.get("path"), str)) or len(names) != 2:
                        _stop(f"{where}.extract: 문자열 var 와 path 만 가진 객체여야 합니다")
                else:
                    _one_value(value, f"{where}.{key}")


def _number(value, kind, where: str):
    """The value as a number of the given kind, or stop: these are written into the script unquoted."""
    try:
        if isinstance(value, bool):
            raise ValueError
        number = float(value)
        if not math.isfinite(number) or (kind is int and not number.is_integer()):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        _stop(f"{where}: {'정수' if kind is int else '숫자'}여야 합니다")
    if isinstance(value, (int, float)) and not (kind is int and isinstance(value, float)):
        return value
    return kind(number)


def _check_values(config: dict) -> None:
    if not NAME_PATTERN.fullmatch(str(config["test_name"])):
        _stop("test_name: 영문자로 시작하고 영문자, 숫자, 밑줄, 하이픈만 쓸 수 있습니다 (파일과 폴더 이름이 됩니다)")
    data_file = config.get("test_data_file")
    if data_file is not None and (os.path.basename(str(data_file)) != data_file or data_file in (".", "..") or "\\" in data_file):
        _stop("test_data_file: 폴더 없이 파일 이름만 쓸 수 있습니다")
    for key in ("client_id_env", "client_secret_env"):
        if key in config and not ENV_NAME_PATTERN.fullmatch(str(config[key])):
            _stop(f"{key}: 환경변수 이름이어야 합니다")
    for where, text in _strings(config, ""):
        # Cc: control characters. Zl, Zp: U+2028 and U+2029, which end a line in JavaScript.
        # Cs: a lone surrogate, which cannot be written to the UTF-8 script file.
        if any(unicodedata.category(char) in ("Cc", "Zl", "Zp", "Cs") for char in text):
            _stop(f"{where}: 줄바꿈이나 제어 문자는 쓸 수 없습니다")
        for bad in FORBIDDEN:
            if bad in text:
                _stop(f"{where}: {bad} 는 쓸 수 없습니다. 생성되는 스크립트에서 문자열을 끝내거나 코드로 실행될 수 있습니다")


def complete_config(config: dict) -> dict:
    """Check a config file and fill in the keys it leaves out with the interactive defaults.

    Required: test_name, base_url, and the keys a switched-on feature cannot work without
    (jwt: auth_endpoint, oauth2: token_url, use_test_data: csv_columns, every step: endpoint).
    """
    if not isinstance(config, dict):
        _stop("설정 파일의 최상위는 객체여야 합니다")
    _check_shapes(config)
    missing = [key for key in ("test_name", "base_url") if not config.get(key)]
    if missing:
        _stop("필수 키가 없습니다: " + ", ".join(missing))
    for key in ("test_name", "base_url", "csv_columns", "test_data_file"):
        if config.get(key) is not None and not isinstance(config[key], str):
            _stop(f"{key}: 문자열이어야 합니다")
    for key, value in CONFIG_DEFAULTS.items():
        config.setdefault(key, copy.deepcopy(value))

    auth_type = config["auth_type"]
    if auth_type not in AUTH_TYPES:
        _stop(f"auth_type 은 {', '.join(AUTH_TYPES)} 중 하나여야 합니다: {auth_type!r}")
    if auth_type == "jwt":
        if not config.get("auth_endpoint"):
            _stop("auth_type 이 jwt 이면 auth_endpoint 가 필요합니다")
        config.setdefault("token_path", "token")
        config.setdefault("token_prefix", "Bearer")
    elif auth_type == "api_key":
        config.setdefault("api_key_header", "X-API-Key")
    elif auth_type == "oauth2":
        if not config.get("token_url"):
            _stop("auth_type 이 oauth2 이면 token_url 이 필요합니다")
        config.setdefault("client_id_env", "OAUTH_CLIENT_ID")
        config.setdefault("client_secret_env", "OAUTH_CLIENT_SECRET")

    if config["use_test_data"]:
        if not config.get("csv_columns"):
            _stop("use_test_data 가 true 이면 csv_columns 가 필요합니다")
        config.setdefault("test_data_file", "test_data.csv")
        config.setdefault("select_mode", "sequential")

    if not config.get("business_flow"):
        config["business_flow"] = [dict(DEFAULT_STEP)]
    for number, step in enumerate(config["business_flow"], 1):
        _complete_step(step, f"business_flow[{number}]", "GET")
        step.setdefault("expected_status", DEFAULT_STEP["expected_status"])
        step.setdefault("think_time", DEFAULT_STEP["think_time"])
    if config["cleanup_enabled"]:
        config.setdefault("cleanup_description", "")
        for number, step in enumerate(config.setdefault("cleanup_steps", []), 1):
            _complete_step(step, f"cleanup_steps[{number}]", "DELETE")
    for key, kind in NUMBERS.items():
        config[key] = _number(config[key], kind, key)
    for group in ("business_flow", "cleanup_steps"):
        for number, step in enumerate(config.get(group) or [], 1):
            for key, kind in STEP_NUMBERS.items():
                if key in step:
                    step[key] = _number(step[key], kind, f"{group}[{number}].{key}")
    _check_values(config)
    return config


# ---------------------------------------------------------------------------
# Script generation
# ---------------------------------------------------------------------------

def generate_script(config: dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("k6_script.js.j2")
    return template.render(**config)


def create_package(config: dict, script_content: str, output_dir: Path) -> tuple[Path, Path]:
    test_name = config["test_name"]
    test_dir = output_dir / test_name
    test_dir.mkdir(parents=True, exist_ok=True)

    # Write main script
    script_path = test_dir / f"{test_name}.js"
    script_path.write_text(script_content, encoding="utf-8")
    print(f"\n  v 스크립트 생성: {script_path}")

    # Create data directory and sample CSV
    if config.get("use_test_data") and config.get("test_data_file"):
        data_dir = test_dir / "data"
        data_dir.mkdir(exist_ok=True)
        csv_path = data_dir / config["test_data_file"]
        if not csv_path.exists():
            columns = [c.strip() for c in config["csv_columns"].split(",")]
            lines = [",".join(columns)]
            for i in range(1, 4):
                lines.append(",".join([f"sample_{col}_{i}" for col in columns]))
            csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"  v 샘플 CSV 생성: {csv_path}")
            print("    ※ 실제 테스트 데이터로 교체 후 사용하세요.")

    # ZIP packaging
    zip_path = output_dir / f"{test_name}_k6.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in test_dir.rglob("*"):
            if fp.is_file():
                zf.write(fp, fp.relative_to(test_dir))
    print(f"  v 패키지 생성: {zip_path}")

    return zip_path, script_path


def validate_with_taurus(script_path: Path) -> bool:
    print("\n" + "=" * 60)
    print("[Taurus 검증]")
    print("=" * 60)

    if not shutil.which("bzt"):
        print("  ※ Taurus(bzt)가 설치되지 않아 검증을 건너뜁니다.")
        print("     설치: pip install bzt")
        return False

    try:
        result = subprocess.run(
            [
                "bzt", str(script_path),
                "-o", "execution.concurrency=1",
                "-o", "execution.hold-for=10s",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode == 0:
            print("  v Taurus 검증 통과!")
            return True
        else:
            print("  x Taurus 검증 실패:")
            print(result.stderr[-2000:] if result.stderr else result.stdout[-2000:])
            return False
    except subprocess.TimeoutExpired:
        print("  x Taurus 검증 타임아웃")
        return False
    except Exception as exc:
        print(f"  x Taurus 검증 오류: {exc}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="K6 Load Test Script Generator for AWS DLT"
    )
    parser.add_argument("--config", "-c", help="JSON 설정 파일 경로 (재사용 시)")
    parser.add_argument("--output", "-o", default="./output", help="출력 디렉토리")
    parser.add_argument("--no-validate", action="store_true", help="Taurus(bzt) 검증을 건너뜀 (검증은 Base URL로 실제 요청을 보냄)")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("  K6 Load Test Script Generator for AWS DLT")
    print("=" * 60)

    if args.config:
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
        print(f"  설정 파일 로드: {args.config}")
    else:
        config = {}
        config.update(collect_basic_info())
        config.update(collect_auth_info())
        flow = collect_business_flow()
        config["business_flow"] = flow if flow else [
            {
                "name": "API 호출",
                "method": "GET",
                "endpoint": "/",
                "expected_status": 200,
                "think_time": 1,
            }
        ]
        config.update(collect_test_data_info())
        config.update(collect_cleanup_info())
        config["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Save config for reuse
        config_path = output_dir / f"{config['test_name']}_config.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  v 설정 저장: {config_path}")

    config = complete_config(config)
    if "generated_at" not in config:
        config["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print("\n  스크립트 생성 중...")
    script_content = generate_script(config)

    zip_path, script_path = create_package(config, script_content, output_dir)

    if args.no_validate:
        print("\n  ※ --no-validate: Taurus 검증을 건너뜁니다.")
    else:
        validate_with_taurus(script_path)

    print("\n" + "=" * 60)
    print("  완료 요약")
    print("=" * 60)
    print(f"  테스트명  : {config['test_name']}")
    print(f"  스크립트  : {script_path}")
    print(f"  패키지    : {zip_path}")
    print("\n  AWS DLT 업로드:")
    print("    1. AWS Console → DLT 솔루션")
    print("    2. Create Test → Script → K6")
    print(f"    3. 파일 업로드: {zip_path}")


if __name__ == "__main__":
    main()
