#!/usr/bin/env python3
"""
JMeter Load Test Script Generator for AWS Distributed Load Testing (DLT)

Usage:
    python generate_jmeter.py                        # Interactive mode
    python generate_jmeter.py --config config.json   # Config file mode
    python generate_jmeter.py --output ./my-tests    # Custom output directory
    python generate_jmeter.py --config config.json --no-validate   # Skip the Taurus (bzt) dry run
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
        print("  ※ 필수 항목입니다.")


def ask_yn(prompt: str, default: bool = False) -> bool:
    suffix = " (y/n) [기본값: {}]: ".format("y" if default else "n")
    val = input(prompt + suffix).strip().lower()
    if not val:
        return default
    return val.startswith("y")


def parse_headers(raw: str) -> dict:
    headers = {}
    for line in raw.splitlines():
        line = line.strip()
        if ":" in line:
            k, _, v = line.partition(":")
            headers[k.strip()] = v.strip()
    return headers


def parse_query_params(raw: str) -> dict:
    params = {}
    raw = raw.replace("&", "\n")
    for line in raw.splitlines():
        line = line.strip()
        if "=" in line:
            k, _, v = line.partition("=")
            params[k.strip()] = v.strip()
    return params


def collect_basic_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 1] 기본 테스트 설정 (필수)")
    print("=" * 60)

    config = {}
    config["test_name"] = ask("테스트 이름 (예: user-login-flow)")
    config["base_url"] = ask("Base URL (예: https://api.example.com)")

    # Parse base URL into protocol + host + port
    import urllib.parse
    parsed = urllib.parse.urlparse(config["base_url"])
    config["protocol"] = parsed.scheme or "https"
    config["host"] = parsed.hostname or ""
    config["port"] = str(parsed.port) if parsed.port else ("443" if parsed.scheme == "https" else "80")

    print("\n공통 Request Headers 입력 (없으면 Enter):")
    lines = []
    while True:
        line = input("  Header> ").strip()
        if not line:
            break
        lines.append(line)
    config["common_headers"] = parse_headers("\n".join(lines)) if lines else {}

    qp_raw = input("\n공통 Query Parameters (없으면 Enter): ").strip()
    config["common_query_params"] = parse_query_params(qp_raw) if qp_raw and qp_raw.lower() != "없음" else {}

    body_raw = input("\n기본 Request Body JSON (없으면 Enter): ").strip()
    if body_raw and body_raw.lower() not in ("없음", "none", ""):
        try:
            config["default_body"] = json.dumps(json.loads(body_raw))
        except json.JSONDecodeError:
            config["default_body"] = body_raw
    else:
        config["default_body"] = None

    print("\n부하 설정 (Enter = 기본값 사용)")
    config["num_threads"] = int(ask("스레드(사용자) 수", default=100))
    config["ramp_time"] = int(ask("Ramp-up 시간 (초)", default=30))
    config["loop_count"] = int(ask("Loop count (-1 = 무한)", default=-1))
    config["duration"] = int(ask("테스트 지속 시간 (초)", default=300))
    config["p95_threshold"] = int(ask("P95 응답시간 임계값 (ms)", default=2000))

    return config


def collect_auth_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 2] 인증/보안 설정 (선택)")
    print("=" * 60)
    print("  1) 없음  2) JWT  3) API Key  4) Basic Auth  5) OAuth2")

    choice = ask("인증 방식 (1-5)", default="1")
    auth_map = {"1": "none", "2": "jwt", "3": "api_key", "4": "basic", "5": "oauth2"}
    auth_type = auth_map.get(choice, "none")
    cfg = {"auth_type": auth_type}

    if auth_type == "jwt":
        cfg["auth_endpoint"] = ask("로그인 엔드포인트 (예: /api/auth/login)")
        cfg["token_path"] = ask("응답에서 토큰 JSON 경로 (예: $.token, $.data.token)", default="$.token")
        cfg["token_prefix"] = ask("토큰 접두사", default="Bearer")
    elif auth_type == "api_key":
        cfg["api_key_header"] = ask("API 키 헤더명", default="X-API-Key")
    elif auth_type == "oauth2":
        cfg["token_url"] = ask("Token URL")
        cfg["client_id_env"] = ask("Client ID 환경변수명", default="OAUTH_CLIENT_ID")
        cfg["client_secret_env"] = ask("Client Secret 환경변수명", default="OAUTH_CLIENT_SECRET")

    return cfg


def collect_business_flow() -> list:
    print("\n" + "=" * 60)
    print("[Step 3] 비즈니스 플로우 (선택 — Enter로 건너뜀)")
    print("=" * 60)

    steps = []
    idx = 1
    while True:
        print(f"\n  --- 단계 {idx} ---")
        name = input("  단계 이름 ('done'/Enter로 완료): ").strip()
        if not name or name.lower() == "done":
            break

        step: dict = {"name": name}
        methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
        method = ask("  HTTP 메서드", default="GET").upper()
        while method not in methods:
            method = ask("  HTTP 메서드", default="GET").upper()
        step["method"] = method
        step["endpoint"] = ask("  엔드포인트 경로")
        step["expected_status"] = str(int(ask("  기대 상태코드", default=200)))

        if method in ("POST", "PUT", "PATCH"):
            body_raw = input("  Request Body JSON (없으면 Enter): ").strip()
            if body_raw and body_raw.lower() not in ("없음", "none"):
                try:
                    step["body"] = json.dumps(json.loads(body_raw))
                except json.JSONDecodeError:
                    step["body"] = body_raw

        step["think_time_ms"] = int(float(ask("  Think time (밀리초)", default=1000)))

        extract_var = input("  응답값 추출 변수명 (없으면 Enter): ").strip()
        if extract_var:
            step["extract"] = {
                "var": extract_var,
                "path": ask(f"  JSON Path 식 (예: $.data.id)"),
            }

        steps.append(step)
        idx += 1

    return steps


def collect_test_data_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 4] 테스트 데이터 (선택)")
    print("=" * 60)

    if not ask_yn("외부 CSV 파일 사용?", default=False):
        return {"use_test_data": False}

    cfg = {"use_test_data": True}
    cfg["test_data_file"] = ask("CSV 파일명", default="test_data.csv")
    cfg["csv_columns"] = ask("CSV 컬럼 (쉼표 구분, 예: username,password)")
    cfg["csv_sharing"] = ask("공유 방식 (all threads/each thread)", default="all threads")
    return cfg


def collect_cleanup_info() -> dict:
    print("\n" + "=" * 60)
    print("[Step 5] Teardown / 후처리 (선택)")
    print("=" * 60)

    if not ask_yn("테스트 종료 후 정리 작업 필요?", default=False):
        return {"cleanup_enabled": False}

    cfg = {"cleanup_enabled": True}
    cfg["cleanup_description"] = ask("정리 작업 설명")

    cleanup_steps = []
    idx = 1
    while True:
        print(f"\n  --- 정리 단계 {idx} ---")
        name = input("  단계 이름 ('done'/Enter로 완료): ").strip()
        if not name or name.lower() == "done":
            break
        step: dict = {"name": name}
        step["method"] = ask("  HTTP 메서드", default="DELETE").upper()
        step["endpoint"] = ask("  엔드포인트 경로")
        body_raw = input("  Request Body JSON (없으면 Enter): ").strip()
        if body_raw and body_raw.lower() not in ("없음", "none"):
            try:
                step["body"] = json.dumps(json.loads(body_raw))
            except json.JSONDecodeError:
                step["body"] = body_raw
        cleanup_steps.append(step)
        idx += 1

    cfg["cleanup_steps"] = cleanup_steps
    return cfg


# Defaults for a config file that leaves keys out. Same values as the questions in interactive mode.
CONFIG_DEFAULTS = {
    "common_headers": {}, "common_query_params": {}, "default_body": None,
    "num_threads": 100, "ramp_time": 30, "loop_count": -1, "duration": 300, "p95_threshold": 2000,
    "auth_type": "none", "use_test_data": False, "cleanup_enabled": False,
}
DEFAULT_STEP = {"name": "API 호출", "method": "GET", "endpoint": "/", "expected_status": "200", "think_time_ms": 1000}


AUTH_TYPES = ("none", "jwt", "api_key", "basic", "oauth2")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Config values are written into the generated script as text, without escaping. These checks
# refuse the values that could end a string, be run as code, or name a file outside the output folder.
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
ENV_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STEP_NAME_PATTERN = re.compile(r"[\w -]+")
FORBIDDEN = ("<", ">", "&", '"', "--")
# Request bodies are serialized by the template, not pasted in. Only these exact places are bodies:
# a header or query parameter that is merely named "body" is checked like any other value.
BODY_PLACE = re.compile(r"default_body|(business_flow|cleanup_steps)\[\d+\]\.body")
# Values the template writes as bare numbers, outside any quotes.
NUMBERS = {"num_threads": int, "ramp_time": int, "loop_count": int, "duration": int, "p95_threshold": int}
STEP_NUMBERS = {"expected_status": int, "think_time_ms": int}
VARIABLE_REFERENCE = re.compile(r'[$][{][A-Za-z][A-Za-z0-9_]*[}]')  # a JMeter variable, not a function call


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
    body = step.get("body")
    if isinstance(body, (dict, list)):
        step["body"] = json.dumps(body, ensure_ascii=False)  # the plan takes the body as text
    if isinstance(step.get("body"), str) and "${" in VARIABLE_REFERENCE.sub("", step["body"]):
        _stop(f"{where}.body: ${{...}} 는 변수 이름만 쓸 수 있습니다. JMeter 함수 호출은 쓸 수 없습니다")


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
                _stop(f"{where}: {bad} 는 쓸 수 없습니다. 생성되는 스크립트에서 XML이 깨집니다")
        if '${' in VARIABLE_REFERENCE.sub('', text):
            _stop(f'{where}: ${{...}} 는 변수 이름만 쓸 수 있습니다. JMeter 함수 호출은 쓸 수 없습니다')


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
        config.setdefault("token_path", "$.token")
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
        config.setdefault("csv_sharing", "all threads")

    if not config.get("business_flow"):
        config["business_flow"] = [dict(DEFAULT_STEP)]
    for number, step in enumerate(config["business_flow"], 1):
        _complete_step(step, f"business_flow[{number}]", "GET")
        step.setdefault("expected_status", DEFAULT_STEP["expected_status"])
        step.setdefault("think_time_ms", DEFAULT_STEP["think_time_ms"])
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
    for step in config["business_flow"]:
        step["expected_status"] = str(step["expected_status"])  # the plan compares the code as text
    _check_values(config)
    return config


def generate_script(config: dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    template = env.get_template("test_plan.jmx.j2")
    return template.render(**config)


def create_package(config: dict, script_content: str, output_dir: Path) -> tuple[Path, Path]:
    test_name = config["test_name"]
    test_dir = output_dir / test_name
    test_dir.mkdir(parents=True, exist_ok=True)

    script_path = test_dir / f"{test_name}.jmx"
    script_path.write_text(script_content, encoding="utf-8")
    print(f"\n  ✓ 스크립트 생성: {script_path}")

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
            print(f"  ✓ 샘플 CSV 생성: {csv_path}")

    zip_path = output_dir / f"{test_name}_jmeter.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in test_dir.rglob("*"):
            if fp.is_file():
                zf.write(fp, fp.relative_to(test_dir))
    print(f"  ✓ 패키지 생성: {zip_path}")

    return zip_path, script_path


def validate_with_taurus(script_path: Path) -> bool:
    print("\n" + "=" * 60)
    print("[Taurus 검증]")
    print("=" * 60)

    if not shutil.which("bzt"):
        print("  ※ Taurus(bzt) 미설치 — 검증 건너뜀 (pip install bzt)")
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
            timeout=180,
        )
        if result.returncode == 0:
            print("  ✓ Taurus 검증 통과!")
            return True
        else:
            print("  ✗ Taurus 검증 실패:")
            print((result.stderr or result.stdout)[-2000:])
            return False
    except Exception as exc:
        print(f"  ✗ Taurus 오류: {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(description="JMeter Load Test Script Generator for AWS DLT")
    parser.add_argument("--config", "-c", help="JSON 설정 파일 경로")
    parser.add_argument("--output", "-o", default="./output", help="출력 디렉토리")
    parser.add_argument("--no-validate", action="store_true", help="Taurus(bzt) 검증을 건너뜀 (검증은 Base URL로 실제 요청을 보냄)")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("  JMeter Load Test Script Generator for AWS DLT")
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
                "expected_status": "200",
                "think_time_ms": 1000,
            }
        ]
        config.update(collect_test_data_info())
        config.update(collect_cleanup_info())
        config["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        config_path = output_dir / f"{config['test_name']}_config.json"
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n  ✓ 설정 저장: {config_path}")

    config = complete_config(config)
    if "generated_at" not in config:
        config["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Ensure protocol/host/port are derived if loaded from config
    if "host" not in config or not config["host"]:
        import urllib.parse
        parsed = urllib.parse.urlparse(config["base_url"])
        config.setdefault("protocol", parsed.scheme or "https")
        config.setdefault("host", parsed.hostname or "")
        config.setdefault("port", str(parsed.port) if parsed.port else ("443" if parsed.scheme == "https" else "80"))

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
    print("    2. Create Test → Script → JMeter")
    print(f"    3. 파일 업로드: {zip_path}")


if __name__ == "__main__":
    main()
