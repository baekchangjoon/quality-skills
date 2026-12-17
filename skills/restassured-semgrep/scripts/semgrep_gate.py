#!/usr/bin/env python3
"""Run the REST Assured Semgrep rules on the test files a pull request changes.

- Files: Java files changed since --base (added, modified, renamed) that import io.restassured.
  Or pass files explicitly after --.
- Scope: by default a finding counts only if its line range touches a line the PR added
  (--scope lines). --scope files reports every finding in the changed files.
- Gate: rules with metadata.gate == block fail the run (exit 1). Others are warnings.
  A `nosemgrep` comment added without a rule id and a reason ("-- why") is itself a block finding.
- Output: text (default), json, or github (::error/::warning annotations + job summary).
- Exit codes: 0 pass, 1 blocking findings, 2 tool error (semgrep missing or failed).

Usage:
  python3 semgrep_gate.py --base origin/main [--format github] [--sarif semgrep.sarif]
  python3 semgrep_gate.py --scope files -- src/test/java/api/UserApiIT.java
  python3 semgrep_gate.py --all            # every tracked REST Assured file, whole files

Semgrep's default ignore list skips folders named test/ or tests/ (so src/test/java) when
you scan a folder. This script always passes files explicitly, which Semgrep does scan.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.normpath(os.path.join(HERE, "..", "rules", "restassured.yml"))
RA_IMPORT = re.compile(r"\bio\.restassured\b")
NOSEMGREP = re.compile(r"nosemgrep")
NOSEMGREP_OK = re.compile(r"nosemgrep\s*:\s*[\w.-]+(?:\s*,\s*[\w.-]+)*\s*--\s*\S")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        raise SystemExit(2)
    return result.stdout


def changed_files(base):
    out = git("diff", "--name-only", "--diff-filter=AMR", f"{base}...HEAD", "--", "*.java")
    return [line for line in out.splitlines() if line.strip()]


def added_lines(base, path):
    lines = set()
    for row in git("diff", "-U0", f"{base}...HEAD", "--", path).splitlines():
        match = HUNK.match(row)
        if match:
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            lines.update(range(start, start + count))
    return lines


def is_target(path):
    norm = path.replace(os.sep, "/")
    if "/restassured-semgrep/rules/" in norm:  # the rule set's own test cases
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return bool(RA_IMPORT.search(handle.read()))
    except OSError:
        return False


def run_semgrep(semgrep, config, files, sarif):
    cmd = [semgrep, "scan", "--config", config, "--metrics=off", "--disable-version-check",
           "--quiet", "--json"]
    if sarif:
        cmd.append(f"--sarif-output={sarif}")
    cmd.extend(files)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode not in (0, 1):
        sys.stderr.write(result.stderr)
        raise SystemExit(2)
    data = json.loads(result.stdout or "{}")
    for err in data.get("errors", []):
        level = err.get("level", "")
        if level == "error":
            sys.stderr.write(f"semgrep error: {err.get('message', err)}\n")
            raise SystemExit(2)
    return data.get("results", [])


def collect(args):
    if args.files or args.all:
        candidates = args.files or git("ls-files", "--", "*.java").splitlines()
        files = [f for f in candidates if is_target(f)]
        scope_lines = {f: None for f in files}
    else:
        files = [f for f in changed_files(args.base) if os.path.exists(f) and is_target(f)]
        scope_lines = {f: (added_lines(args.base, f) if args.scope == "lines" else None)
                       for f in files}
    findings = []
    if not files:
        return files, findings
    for item in run_semgrep(args.semgrep, args.config, files, args.sarif):
        path = os.path.relpath(item["path"]) if os.path.isabs(item["path"]) else item["path"]
        start, end = item["start"]["line"], item["end"]["line"]
        added = scope_lines.get(path)
        if added is not None and not added.intersection(range(start, end + 1)):
            continue
        meta = item.get("extra", {}).get("metadata", {})
        rule = item["check_id"].rsplit(".", 1)[-1]
        findings.append({
            "rule": rule,
            "level": "block" if meta.get("gate") == "block" else "warn",
            "smell": meta.get("smell", ""),
            "file": path,
            "line": start,
            "end_line": end,
            "message": " ".join(item.get("extra", {}).get("message", "").split()),
        })
    # A suppression must say which rule and why.
    for path in files:
        added = scope_lines.get(path)
        with open(path, encoding="utf-8", errors="replace") as handle:
            for number, text in enumerate(handle, start=1):
                if added is not None and number not in added:
                    continue
                if NOSEMGREP.search(text) and not NOSEMGREP_OK.search(text):
                    findings.append({
                        "rule": "ra-nosemgrep-without-reason", "level": "block", "smell": "",
                        "file": path, "line": number, "end_line": number,
                        "message": "nosemgrep에는 규칙 id와 이유를 적으세요: // nosemgrep: ra-xxx -- 이유",
                    })
    findings.sort(key=lambda f: (f["file"], f["line"], f["rule"]))
    return files, findings


def escape(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def report(files, findings, fmt):
    blocking = [f for f in findings if f["level"] == "block"]
    if fmt == "json":
        print(json.dumps({"files": files, "findings": findings,
                          "blocking": len(blocking)}, ensure_ascii=False, indent=2))
        return
    if fmt == "github":
        for f in findings:
            kind = "error" if f["level"] == "block" else "warning"
            print(f"::{kind} file={f['file']},line={f['line']},endLine={f['end_line']},"
                  f"title=semgrep {f['rule']}::{escape(f['message'])}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as out:
                out.write("## REST Assured Semgrep\n\n")
                out.write(f"검사한 파일 {len(files)}개, 차단 {len(blocking)}건, "
                          f"경고 {len(findings) - len(blocking)}건\n\n")
                if findings:
                    out.write("| 수준 | 규칙 | 위치 | 내용 |\n|---|---|---|---|\n")
                    for f in findings:
                        msg = f["message"].replace("|", "\\|")
                        out.write(f"| {f['level']} | {f['rule']} | {f['file']}:{f['line']} | {msg} |\n")
    else:
        for f in findings:
            print(f"{f['level']:5} {f['rule']} {f['file']}:{f['line']} {f['message']}")
    print(f"semgrep gate: {len(files)} files, {len(blocking)} blocking, "
          f"{len(findings) - len(blocking)} warnings", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="base ref for git diff")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="Semgrep rule file or folder")
    parser.add_argument("--scope", choices=["lines", "files"], default="lines")
    parser.add_argument("--format", choices=["text", "json", "github"], default="text")
    parser.add_argument("--sarif", help="also write SARIF to this path")
    parser.add_argument("--all", action="store_true",
                        help="check every git-tracked REST Assured file, whole files")
    parser.add_argument("--semgrep", default=os.environ.get("SEMGREP_BIN", "semgrep"))
    parser.add_argument("files", nargs="*", help="check these files instead of the git diff")
    args = parser.parse_args()
    if not shutil.which(args.semgrep):
        sys.stderr.write(f"semgrep not found ({args.semgrep}). pip install semgrep\n")
        return 2
    files, findings = collect(args)
    report(files, findings, args.format)
    return 1 if any(f["level"] == "block" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
