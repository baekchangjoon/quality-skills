#!/usr/bin/env python3
"""Run the REST Assured Semgrep rules on the test files a pull request changes.

- Files: Java files changed since --base (added, modified, renamed) that import io.restassured,
  plus those listed in --targets. Or pass files explicitly after --.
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
  python3 semgrep_gate.py --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
  python3 semgrep_gate.py --exclude-rule ra-no-error-case-in-class --error-level error

--targets FILE: extra target files, one path per line relative to the repo root (written by
  restassured-index-source or restassured-index-jdeps). They are added to the files that import
  io.restassured; in PR mode only the changed ones are checked, as before.
--assert-helpers FILE: names of methods that check a response they are given. ra-status-only
  is not reported in a method that calls one of them. Other rules are unchanged.
--exclude-rule ID: skip one or more rule ids (repeatable or comma-separated; short id or full
  Semgrep check_id — dotted ids are matched by their last segment). Unknown rule ids fail with
  exit 2 for local --config paths (non-local configs like registry packs warn on stderr and skip
  the check). Excluded rules are omitted from findings, exit status, and SARIF output.
--error-level LEVEL: reporting filter — warn (default, report error/block and warn) or error
  (report error/block only). Does not change exit codes (still 1 iff any blocking finding remains).
  SARIF reflects --exclude-rule and --error-level (gate-based), while keeping full-file results for
  scanned files regardless of --scope lines.

Semgrep's default ignore list skips folders named test/ or tests/ (so src/test/java) when
you scan a folder. This script always passes files explicitly, which Semgrep does scan.
"""
import argparse
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.normpath(os.path.join(HERE, "..", "rules", "restassured.yml"))
RA_IMPORT = re.compile(r"\bio\.restassured\b")
NOSEMGREP = re.compile(r"nosemgrep")
NOSEMGREP_OK = re.compile(r"nosemgrep\s*:\s*[\w.-]+(?:\s*,\s*[\w.-]+)*\s*--\s*\S")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
HELPER_MARKER = re.compile(r"^([ \t]*)# assert-helpers:.*$", re.M)
JAVA_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
RULE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
RULE_ID_LINE = re.compile(r"^\s*-\s*id\s*:\s*['\"]?([A-Za-z0-9_.-]+)['\"]?\s*(?:#.*)?$")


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


def read_list(path):
    try:
        with open(path, encoding="utf-8") as handle:
            rows = [row.strip() for row in handle]
    except OSError as exc:
        sys.stderr.write(f"cannot read {path}: {exc}\n")
        raise SystemExit(2)
    return [row for row in rows if row and not row.startswith("#")]


def load_targets(path):
    if not path:
        return set()
    return {os.path.normpath(row) for row in read_list(path)}


def load_known_rule_ids(config):
    if not config or not os.path.exists(config):
        return None
    if os.path.isdir(config):
        paths = []
        for root, _, names in os.walk(config):
            for name in sorted(names):
                if name.endswith((".yml", ".yaml")):
                    paths.append(os.path.join(root, name))
    else:
        paths = [config]
    known = {"ra-nosemgrep-without-reason"}
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    match = RULE_ID_LINE.match(line)
                    if match:
                        known.add(match.group(1).rsplit(".", 1)[-1])
        except OSError as exc:
            sys.stderr.write(f"cannot read {path}: {exc}\n")
            raise SystemExit(2)
    return known


def parse_excluded_rules(raw_values, config=None):
    excluded = set()
    bad = []
    for raw in raw_values or ():
        for part in raw.split(","):
            token = part.strip()
            if not token:
                continue
            if not RULE_ID.match(token):
                bad.append(token)
            else:
                excluded.add(token.rsplit(".", 1)[-1])
    if bad:
        sys.stderr.write(f"--exclude-rule: not a valid rule id: {', '.join(bad[:5])}\n")
        raise SystemExit(2)
    if excluded and config:
        known = load_known_rule_ids(config)
        if known is None:
            sys.stderr.write(
                f"semgrep gate: --config {config} is not a local path; "
                f"skipping unknown --exclude-rule check\n"
            )
        else:
            unknown = sorted(excluded - known)
            if unknown:
                sys.stderr.write(f"--exclude-rule: unknown rule id: {', '.join(unknown[:5])}\n")
                raise SystemExit(2)
    return excluded


def filter_sarif(sarif_path, excluded_rules, error_level, block_rules):
    if not sarif_path or not os.path.exists(sarif_path):
        return
    if not excluded_rules and error_level != "error":
        return
    tmp_path = None
    try:
        with open(sarif_path, encoding="utf-8") as handle:
            data = json.load(handle)
        for run in data.get("runs", []):
            kept = []
            for res in run.get("results", []):
                short_id = res.get("ruleId", "").rsplit(".", 1)[-1]
                if short_id in excluded_rules:
                    continue
                if error_level == "error" and short_id not in block_rules:
                    continue
                kept.append(res)
            run["results"] = kept
        sarif_dir = os.path.dirname(os.path.abspath(sarif_path))
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=sarif_dir, delete=False, prefix=".sarif-tmp-"
        ) as tmp:
            tmp_path = tmp.name
            json.dump(data, tmp, ensure_ascii=False)
        os.replace(tmp_path, sarif_path)
    except (OSError, json.JSONDecodeError, TypeError, KeyError, AttributeError) as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        sys.stderr.write(f"semgrep gate: failed to filter SARIF {sarif_path}: {exc}\n")
        raise SystemExit(2)


def config_with_helpers(config, path):
    """Copy the rule file with one ra-status-only exclusion per assertion helper."""
    if not path:
        return config
    names = sorted(set(read_list(path)))
    bad = [n for n in names if not JAVA_NAME.match(n)]
    if bad:
        sys.stderr.write(f"--assert-helpers: not a Java method name: {', '.join(bad[:5])}\n")
        raise SystemExit(2)
    if os.path.isdir(config):
        sys.stderr.write("--assert-helpers needs --config to be a single rule file\n")
        raise SystemExit(2)
    with open(config, encoding="utf-8") as handle:
        text = handle.read()
    match = HELPER_MARKER.search(text)
    if not match:
        sys.stderr.write(f"{config}: no '# assert-helpers:' marker in ra-status-only\n")
        raise SystemExit(2)
    if not names:
        return config
    indent = match.group(1)
    rows = []
    for name in names:
        for call in (f"{name}(...);", f"$Q.{name}(...);"):
            rows.append(f"{indent}- pattern-not-inside: |")
            rows.append(f"{indent}    $T $M(...) {{ ... {call} ... }}")
    text = text[:match.end()] + "\n" + "\n".join(rows) + text[match.end():]
    out_dir = tempfile.mkdtemp(prefix="ra-semgrep-")
    atexit.register(shutil.rmtree, out_dir, True)
    out = os.path.join(out_dir, os.path.basename(config))
    with open(out, "w", encoding="utf-8") as handle:
        handle.write(text)
    return out


def is_target(path, targets=frozenset()):
    norm = path.replace(os.sep, "/")
    if "/restassured-semgrep/rules/" in norm:  # the rule set's own test cases
        return False
    if os.path.normpath(path) in targets:
        return True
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
    excluded = parse_excluded_rules(args.exclude_rule, args.config)
    targets = load_targets(args.targets)
    config = config_with_helpers(args.config, args.assert_helpers)
    if args.files or args.all:
        candidates = args.files or git("ls-files", "--", "*.java").splitlines()
        if args.all:
            known = {os.path.normpath(c) for c in candidates}
            candidates += sorted(t for t in targets if t not in known and os.path.exists(t))
        files = [f for f in candidates if is_target(f, targets)]
        scope_lines = {f: None for f in files}
    else:
        files = [f for f in changed_files(args.base) if os.path.exists(f) and is_target(f, targets)]
        scope_lines = {f: (added_lines(args.base, f) if args.scope == "lines" else None)
                       for f in files}
    findings = []
    hidden_warnings = 0
    if not files:
        return files, findings, excluded, hidden_warnings
    block_rules = set()
    for item in run_semgrep(args.semgrep, config, files, args.sarif):
        meta = item.get("extra", {}).get("metadata", {})
        rule = item["check_id"].rsplit(".", 1)[-1]
        is_block = meta.get("gate") == "block"
        if is_block:
            block_rules.add(rule)
        if rule in excluded:
            continue
        path = os.path.relpath(item["path"]) if os.path.isabs(item["path"]) else item["path"]
        start, end = item["start"]["line"], item["end"]["line"]
        added = scope_lines.get(path)
        if added is not None and not added.intersection(range(start, end + 1)):
            continue
        if args.error_level == "error" and not is_block:
            hidden_warnings += 1
            continue
        findings.append({
            "rule": rule,
            "level": "block" if is_block else "warn",
            "smell": meta.get("smell", ""),
            "file": path,
            "line": start,
            "end_line": end,
            "message": " ".join(item.get("extra", {}).get("message", "").split()),
        })
    if args.sarif:
        filter_sarif(args.sarif, excluded, args.error_level, block_rules)
    # A suppression must say which rule and why.
    if "ra-nosemgrep-without-reason" not in excluded:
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
    return files, findings, excluded, hidden_warnings


def escape(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def report(files, findings, fmt, excluded=frozenset(), hidden_warnings=0, error_level="warn"):
    blocking = [f for f in findings if f["level"] == "block"]
    extras = []
    if error_level == "error":
        extras.append(f"{hidden_warnings} warnings hidden (--error-level error)")
    if excluded:
        extras.append(f"excluded: {', '.join(sorted(excluded))}")
    suffix = f" ({'; '.join(extras)})" if extras else ""
    if fmt == "json":
        print(json.dumps({"files": files, "findings": findings,
                          "blocking": len(blocking)}, ensure_ascii=False, indent=2))
        if extras:
            print(f"semgrep gate: {len(files)} files, {len(blocking)} blocking, "
                  f"{len(findings) - len(blocking)} warnings{suffix}", file=sys.stderr)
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
                if error_level == "error":
                    out.write(f"- 보고 수준: `error` (숨긴 경고 {hidden_warnings}건)\n")
                if excluded:
                    out.write(f"- 제외한 규칙: `{', '.join(sorted(excluded))}`\n")
                if error_level == "error" or excluded:
                    out.write("\n")
                if findings:
                    out.write("| 수준 | 규칙 | 위치 | 내용 |\n|---|---|---|---|\n")
                    for f in findings:
                        msg = f["message"].replace("|", "\\|")
                        out.write(f"| {f['level']} | {f['rule']} | {f['file']}:{f['line']} | {msg} |\n")
    else:
        for f in findings:
            print(f"{f['level']:5} {f['rule']} {f['file']}:{f['line']} {f['message']}")
    print(f"semgrep gate: {len(files)} files, {len(blocking)} blocking, "
          f"{len(findings) - len(blocking)} warnings{suffix}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="base ref for git diff")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="Semgrep rule file or folder")
    parser.add_argument("--scope", choices=["lines", "files"], default="lines")
    parser.add_argument("--format", choices=["text", "json", "github"], default="text")
    parser.add_argument("--sarif", help="also write SARIF to this path")
    parser.add_argument("--all", action="store_true",
                        help="check every git-tracked REST Assured file, whole files")
    parser.add_argument("--targets", help="file with extra target paths (restassured-index-*)")
    parser.add_argument("--assert-helpers", dest="assert_helpers",
                        help="file with assertion helper names (restassured-index-*)")
    parser.add_argument("--exclude-rule", action="append", default=[],
                        help="rule id to skip (repeatable or comma-separated, e.g. ra-no-error-case-in-class)")
    parser.add_argument("--error-level", choices=["warn", "error"], default="warn",
                        help="minimum level to report: warn (block + warn, default) or error (block only)")
    parser.add_argument("--semgrep", default=os.environ.get("SEMGREP_BIN", "semgrep"))
    parser.add_argument("files", nargs="*", help="check these files instead of the git diff")
    args = parser.parse_args()
    if not shutil.which(args.semgrep):
        sys.stderr.write(f"semgrep not found ({args.semgrep}). pip install semgrep\n")
        return 2
    files, findings, excluded, hidden_warnings = collect(args)
    report(files, findings, args.format, excluded=excluded,
           hidden_warnings=hidden_warnings, error_level=args.error_level)
    return 1 if any(f["level"] == "block" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
