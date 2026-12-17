#!/usr/bin/env python3
"""Deterministic CI gate for the unslop skills.

Checks only the lines a pull request adds (or whole files with --all-lines),
using the rules in a TSV file. Rules marked "block" fail the job; rules marked
"warn" only leave annotations. Same input, same output: no LLM involved.

Usage:
  unslop_gate.py --rules scripts/rules.tsv --base origin/main
  unslop_gate.py --rules scripts/rules.tsv --files src/test/java/FooTest.java
  unslop_gate.py --rules scripts/rules.tsv --base origin/main --format json
  unslop_gate.py --rules scripts/rules.tsv --base origin/main --list-files
  unslop_gate.py --rules scripts/rules.tsv --base origin/main --pmd-report pmd.txt

Exit codes: 0 = no blocking finding, 1 = at least one blocking finding,
2 = usage or git error.

Rules file (tab separated, '#' starts a comment line):
  @skill    <name>             label used in messages
  @name     <regex>            a file is checked only if its path matches
  @content  <regex>            ... and its content matches (e.g. an import)
  @skip-content <regex>        ... and its content does not match
  <ID>  <block|warn>  <regex>  <message>

Regexes run on the file with comments blanked out, in MULTILINE mode, so a
pattern may span lines. String contents are blanked too, unless the pattern
itself contains a double quote (then it is meant to look inside strings). A match is reported when any
line it covers is an added line.

Suppress one finding with a comment on the same or the previous line that
names the rule and gives a reason:
  // unslop:ignore E6 legacy API only throws Exception
A suppression without a reason is ignored.

--pmd-report reads PMD's text report (pmd check -f text) and adds each
violation in a checked file as a blocking finding, but only when PMD's line
(for UnitTestShouldIncludeAssert: the test method's first line) is an added
line, so old tests in a touched file do not fail the PR.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
PMD_LINE_RE = re.compile(r"^(.+?):(\d+):\s+(\w+):\s+(.*)$")
IGNORE_RE = re.compile(r"unslop:ignore\s+([A-Z]+\d+(?:\s*,\s*[A-Z]+\d+)*)\s+\S")


def die(message):
    print(f"unslop-gate: {message}", file=sys.stderr)
    sys.exit(2)


def run_git(args):
    result = subprocess.run(["git"] + args, capture_output=True, text=True)
    if result.returncode != 0:
        hint = ""
        if "unknown revision" in result.stderr or "bad revision" in result.stderr:
            hint = " (in GitHub Actions, check out with fetch-depth: 0 so the base branch exists)"
        die(f"git {' '.join(args)} failed: {result.stderr.strip()}{hint}")
    return result.stdout


def load_rules(path):
    config = {"skill": os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(path)))),
              "name": None, "content": None, "skip-content": None}
    rules = []
    with open(path, encoding="utf-8") as handle:
        for number, raw_line in enumerate(handle, start=1):
            line = raw_line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            fields = line.split("\t")
            if fields[0].startswith("@"):
                if len(fields) < 2:
                    die(f"{path}:{number}: directive needs a value")
                key = fields[0][1:]
                if key not in config:
                    die(f"{path}:{number}: unknown directive {fields[0]}")
                config[key] = fields[1] if key == "skill" else re.compile(fields[1], re.MULTILINE)
                continue
            if len(fields) != 4:
                die(f"{path}:{number}: expected 4 tab-separated fields, got {len(fields)}")
            rule_id, level, pattern, message = fields
            if level not in ("block", "warn"):
                die(f"{path}:{number}: level must be block or warn")
            try:
                compiled = re.compile(pattern, re.MULTILINE)
            except re.error as error:
                die(f"{path}:{number}: bad regex: {error}")
            rules.append({"id": rule_id, "level": level, "regex": compiled, "message": message})
    return config, rules


def blank_comments(source, blank_strings=False):
    """Replace Java comments with spaces, keeping newlines.

    String literals are kept, or with blank_strings=True their contents become
    spaces (the quotes stay), so code patterns do not match inside strings.
    """
    output = []
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        pair = source[index:index + 2]
        if source.startswith('"""', index):
            end = source.find('"""', index + 3)
            end = length if end == -1 else end + 3
            literal = source[index:end]
            if blank_strings:
                literal = '"""' + re.sub(r"[^\n]", " ", literal[3:-3]) + '"""'
            output.append(literal)
            index = end
        elif char in "\"'":
            end = index + 1
            while end < length and source[end] != char and source[end] != "\n":
                end += 2 if source[end] == "\\" else 1
            end = min(end + 1, length)
            literal = source[index:end]
            if blank_strings and len(literal) >= 2:
                literal = literal[0] + " " * (len(literal) - 2) + literal[-1]
            output.append(literal)
            index = end
        elif pair == "//":
            end = source.find("\n", index)
            end = length if end == -1 else end
            output.append(" " * (end - index))
            index = end
        elif pair == "/*":
            end = source.find("*/", index + 2)
            end = length if end == -1 else end + 2
            output.append(re.sub(r"[^\n]", " ", source[index:end]))
            index = end
        else:
            output.append(char)
            index += 1
    return "".join(output)


def changed_files(base):
    output = run_git(["diff", "--name-only", "--diff-filter=AMR", "-z", f"{base}...HEAD"])
    return [path for path in output.split("\0") if path]


def added_lines(base, path):
    lines = set()
    output = run_git(["diff", "-U0", "--no-color", "--no-ext-diff", f"{base}...HEAD", "--", path])
    for line in output.splitlines():
        match = HUNK_RE.match(line)
        if match:
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            lines.update(range(start, start + count))
    return lines


def suppressed_ids(raw_lines, line_number):
    ids = set()
    for candidate in (line_number, line_number - 1):
        if 1 <= candidate <= len(raw_lines):
            match = IGNORE_RE.search(raw_lines[candidate - 1])
            if match:
                ids.update(part.strip() for part in match.group(1).split(","))
    return ids


def wanted_file(source, config):
    if config["content"] is not None and not config["content"].search(source):
        return False
    if config["skip-content"] is not None and config["skip-content"].search(source):
        return False
    return True


def read_pmd_report(path, skill):
    violations = {}
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = PMD_LINE_RE.match(line.rstrip("\n"))
            if not match:
                continue
            file_path = os.path.normpath(match.group(1))
            violations.setdefault(file_path, []).append({
                "skill": skill, "id": f"PMD:{match.group(3)}", "level": "block",
                "line": int(match.group(2)), "message": match.group(4).strip(),
            })
    return violations


def scan_file(path, rules, config, wanted_lines):
    with open(path, encoding="utf-8", errors="replace") as handle:
        source = handle.read()
    if not wanted_file(source, config):
        return None
    views = {False: blank_comments(source), True: blank_comments(source, blank_strings=True)}
    code = views[False]
    raw_lines = source.splitlines()
    line_starts = [0]
    for position, char in enumerate(code):
        if char == "\n":
            line_starts.append(position + 1)

    def line_of(offset):
        low, high = 0, len(line_starts) - 1
        while low < high:
            middle = (low + high + 1) // 2
            if line_starts[middle] <= offset:
                low = middle
            else:
                high = middle - 1
        return low + 1

    findings = []
    seen = set()
    for rule in rules:
        # A pattern that mentions a double quote is about string contents
        # (tokens, URLs, @Disabled reasons); every other pattern ignores strings.
        view = views['"' not in rule["regex"].pattern]
        for match in rule["regex"].finditer(view):
            first = line_of(match.start())
            last = line_of(max(match.end() - 1, match.start()))
            span = range(first, last + 1)
            if wanted_lines is not None and not any(line in wanted_lines for line in span):
                continue
            if rule["id"] in suppressed_ids(raw_lines, first):
                continue
            key = (rule["id"], first)
            if key in seen:
                continue
            seen.add(key)
            snippet = raw_lines[first - 1].strip() if first <= len(raw_lines) else ""
            findings.append({
                "skill": config["skill"], "id": rule["id"], "level": rule["level"],
                "file": path, "line": first, "message": rule["message"], "snippet": snippet[:200],
            })
    return findings


def escape_data(text):
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text):
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def print_github(findings):
    for finding in findings:
        command = "error" if finding["level"] == "block" else "warning"
        title = escape_property(f"{finding['skill']} {finding['id']}")
        print(f"::{command} file={escape_property(finding['file'])},line={finding['line']},title={title}::"
              f"{escape_data(finding['message'])}")


def write_summary(findings, checked_count):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    blocking = [item for item in findings if item["level"] == "block"]
    skill = findings[0]["skill"] if findings else "unslop"
    with open(summary_path, "a", encoding="utf-8") as handle:
        handle.write(f"### {skill} gate: {len(blocking)} blocking, "
                     f"{len(findings) - len(blocking)} warnings, {checked_count} files checked\n\n")
        if findings:
            handle.write("| level | rule | file:line | message |\n|---|---|---|---|\n")
            for item in findings:
                handle.write(f"| {item['level']} | {item['id']} | `{item['file']}:{item['line']}` | "
                             f"{item['message']} |\n")
            handle.write("\n")


def main():
    parser = argparse.ArgumentParser(description="Deterministic unslop gate for changed test files.")
    parser.add_argument("--rules", required=True, help="rules TSV file")
    parser.add_argument("--base", help="base ref to diff against, e.g. origin/main")
    parser.add_argument("--files", nargs="*", help="check these files instead of the git diff")
    parser.add_argument("--all-lines", action="store_true", help="check whole files, not only added lines")
    parser.add_argument("--list-files", action="store_true",
                        help="only print the files this rules file would check, one per line")
    parser.add_argument("--pmd-report", help="PMD text report to merge as blocking findings")
    parser.add_argument("--format", choices=["github", "text", "json"], default=None,
                        help="default: github inside GitHub Actions, text elsewhere")
    args = parser.parse_args()

    if not args.base and args.files is None:
        die("give --base <ref> or --files <paths>")
    output_format = args.format or ("github" if os.environ.get("GITHUB_ACTIONS") == "true" else "text")
    config, rules = load_rules(args.rules)

    paths = args.files if args.files is not None else changed_files(args.base)
    pmd = read_pmd_report(args.pmd_report, config["skill"]) if args.pmd_report else {}
    findings = []
    checked = 0
    for path in paths:
        if not os.path.isfile(path):
            continue
        if config["name"] is not None and not config["name"].search(path):
            continue
        wanted = None
        if not args.all_lines and args.base:
            wanted = added_lines(args.base, path)
            if not wanted:
                continue
        if args.list_files:
            with open(path, encoding="utf-8", errors="replace") as handle:
                if wanted_file(handle.read(), config):
                    print(path)
            continue
        file_findings = scan_file(path, rules, config, wanted)
        if file_findings is None:
            continue
        checked += 1
        findings.extend(file_findings)
        for violation in pmd.get(os.path.normpath(path), []):
            if wanted is None or violation["line"] in wanted:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    source_lines = handle.read().splitlines()
                snippet = source_lines[violation["line"] - 1].strip() if violation["line"] <= len(source_lines) else ""
                findings.append(dict(violation, file=path, snippet=snippet[:200]))

    if args.list_files:
        return 0

    findings.sort(key=lambda item: (item["level"] != "block", item["file"], item["line"], item["id"]))
    blocking = sum(1 for item in findings if item["level"] == "block")

    if output_format == "json":
        print(json.dumps({"skill": config["skill"], "files_checked": checked, "blocking": blocking,
                          "findings": findings}, ensure_ascii=False, indent=2))
    elif output_format == "github":
        print_github(findings)
        print(f"{config['skill']} gate: {blocking} blocking, {len(findings) - blocking} warnings, "
              f"{checked} files checked")
    else:
        for item in findings:
            print(f"{item['level'].upper():5} {item['id']:4} {item['file']}:{item['line']}  {item['message']}")
            print(f"      {item['snippet']}")
        print(f"{config['skill']} gate: {blocking} blocking, {len(findings) - blocking} warnings, "
              f"{checked} files checked")
    write_summary(findings, checked)
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
