#!/usr/bin/env python3
"""Summarise an OpenAPI contract-validated REST Assured run and decide pass or fail.

Reads JUnit XML reports (Maven surefire/failsafe, Gradle test-results) and the call log that
ContractValidationExtension writes (interactions.tsv: result, method, path, status, test, message).

Fails (exit 1) when:
  - no test ran,
  - no call was validated (spec not set, filter not wired, or every call skipped),
  - any contract violation was recorded,
  - --fail-on any and some other test failed (or --test-exit is non-zero).
Exit 0 otherwise. Prints text, or GitHub annotations plus a job summary with --format github.

Usage:
  python3 contract_report.py [--reports DIR ...] [--log FILE] [--test-exit N]
                             [--fail-on any|contract] [--format text|github]
"""
import argparse
import glob
import os
import sys
import xml.etree.ElementTree as ET

DEFAULT_REPORTS = ["target/surefire-reports", "target/failsafe-reports", "build/test-results",
                   "**/target/surefire-reports", "**/target/failsafe-reports", "**/build/test-results"]
DEFAULT_LOGS = ["target/contract-validation/interactions.tsv", "build/contract-validation/interactions.tsv",
                "**/target/contract-validation/interactions.tsv", "**/build/contract-validation/interactions.tsv"]
MARKER = "OpenApiValidationException"


def report_files(patterns):
    files = set()
    for pattern in patterns:
        for folder in glob.glob(pattern, recursive=True):
            files.update(os.path.normpath(f) for f in glob.glob(os.path.join(folder, "**", "*.xml"), recursive=True))
    return sorted(files)


def read_tests(files):
    tests, failures = 0, []
    for path in files:
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        for case in root.iter("testcase"):
            tests += 1
            for tag in ("failure", "error"):
                node = case.find(tag)
                if node is not None:
                    text = " ".join(filter(None, [node.get("type"), node.get("message"), node.text]))
                    failures.append({
                        "test": f"{case.get('classname', '')}#{case.get('name', '')}",
                        "contract": MARKER in text,
                        "message": first_lines(node.get("message") or node.text or ""),
                    })
    return tests, failures


def read_log(patterns):
    rows = []
    paths = sorted({os.path.normpath(p) for pattern in patterns for p in glob.glob(pattern, recursive=True)})
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 5:
                    rows.append(parts + [""] * (6 - len(parts)))
    return rows


def first_lines(text, limit=300):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + " ..."


def escape(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reports", nargs="*", default=DEFAULT_REPORTS)
    parser.add_argument("--log", nargs="*", default=DEFAULT_LOGS)
    parser.add_argument("--test-exit", type=int, default=0, help="exit code of the test command")
    parser.add_argument("--fail-on", choices=["any", "contract"], default="any")
    parser.add_argument("--format", choices=["text", "github"], default="text")
    args = parser.parse_args()

    tests, failures = read_tests(report_files(args.reports))
    rows = read_log(args.log)
    counts = {key: sum(1 for r in rows if r[0] == key) for key in ("OK", "VIOLATION", "SKIPPED")}
    violations = [r for r in rows if r[0] == "VIOLATION"]
    contract_failures = [f for f in failures if f["contract"]]
    other_failures = [f for f in failures if not f["contract"]]

    problems = []
    if tests == 0:
        problems.append("실행된 테스트가 없습니다 (리포트 폴더를 확인하세요).")
    if counts["OK"] + counts["VIOLATION"] == 0:
        problems.append("검증된 호출이 0건입니다. 스펙(contract.spec / CONTRACT_SPEC)이 비었거나 "
                        "필터가 설치되지 않았습니다.")
    if violations or contract_failures:
        problems.append(f"계약 위반 {max(len(violations), len(contract_failures))}건")
    if args.fail_on == "any" and (other_failures or (args.test_exit != 0 and not contract_failures)):
        problems.append(f"계약 외 테스트 실패 {len(other_failures)}건 (테스트 종료 코드 {args.test_exit})")

    lines = [
        f"테스트 {tests}개, 실패 {len(failures)}개 (계약 위반 {len(contract_failures)}, 그 외 {len(other_failures)})",
        f"호출 검증 {counts['OK'] + counts['VIOLATION']}건 (통과 {counts['OK']}, 위반 {counts['VIOLATION']}), "
        f"제외(no-contract) {counts['SKIPPED']}건",
    ]
    if args.format == "github":
        for v in violations:
            print(f"::error title=OpenAPI 계약 위반 {v[1]} {v[2]}::{escape(v[4] + ': ' + first_lines(v[5]))}")
        for f in other_failures:
            print(f"::warning title=테스트 실패 (계약 외)::{escape(f['test'] + ': ' + f['message'])}")
        for p in problems:
            print(f"::error title=OpenAPI 계약 검사::{escape(p)}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as out:
                out.write("## OpenAPI 계약 검사\n\n" + "\n\n".join(lines) + "\n\n")
                if violations:
                    out.write("| 호출 | 테스트 | 위반 내용 |\n|---|---|---|\n")
                    for v in violations:
                        msg = first_lines(v[5], 200).replace("|", "\\|")
                        out.write(f"| {v[1]} {v[2]} | {v[4]} | {msg} |\n")
                out.write("\n" + ("**실패**: " + " / ".join(problems) if problems else "**통과**") + "\n")
    for line in lines:
        print(line)
    for v in violations:
        print(f"VIOLATION {v[1]} {v[2]} {v[4]} {first_lines(v[5])}")
    for p in problems:
        print(f"FAIL: {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
