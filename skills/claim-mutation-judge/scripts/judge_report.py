#!/usr/bin/env python3
"""Check and merge claim-mutation-judge run results, then write the report.

A run result holds, for each test method, what happened when a defect was put into
the product code the test claims to guard and the test was run. This script runs
nothing. It only does the parts that must be the same every time:

  1. Read:     each input file holds one run result (a ```json fenced block or
               bare JSON). Unreadable input ends with exit 2.
  2. Shape:    an entry with a missing field, a wrong type or an unknown value is
               dropped, and so is an entry for a file that is not in scope.files.
               A path that points outside --root is never opened.
  3. Record:   a verdict needs a run record that supports it (passed without the
               defect, the defect was visible from outside, then failed or passed
               with it). The quoted assertion and product line must be in the files
               (within 2 lines). A verdict without that becomes "unverified".
  4. Merge:    with several runs, a run that did not verify a test does not count
               against one that did. Runs that saw different outcomes are listed as
               disputed; there is no majority vote over what was observed.
  5. Missing:  test methods in scope (scope.files, narrowed by scope.tests) that got no
               entry are listed.
  6. Output:   merged JSON and a Markdown report.

The run record is written by the agent. The script checks that it is complete and
consistent, not that the run took place.

Usage:
  judge_report.py run1.json [run2.json ...] [--root DIR]
                  [--out-json PATH] [--out-md PATH] [--format json|markdown]
                  [--product-root DIR ...] [--allow-empty]

Exit codes: 0 report written (findings never fail the run: the report is advisory),
2 unreadable input, bad option, unwritable output path, or no test was verified by a
run (unless --allow-empty). Works on Python 3.8+, standard library only.
"""
import argparse
import json
import os
import re
import sys

SKILL = "claim-mutation-judge"
VERIFIED = ("guards", "does-not-guard")
VERDICTS = VERIFIED + ("unverified",)
KINDS = ("loose-status", "same-response-other-rule", "write-not-read-back", "non-discriminating-text",
         "existence-only", "claim-not-asserted", "no-assertion", "other")
# Why a test has no verdict. The script itself sets only "record-rejected".
REASONS = {
    "no-product-code": "제품 코드를 찾지 못함",
    "service-not-run": "서비스를 띄우지 못함",
    "baseline-failed": "결함 없이도 통과하지 않음",
    "test-not-executed": "테스트가 실행되지 않음",
    "mutated-build-failed": "결함을 넣으면 빌드나 기동이 안 됨",
    "defect-not-visible": "결함이 밖에서 보이지 않음",
    "failed-elsewhere": "다른 이유로 실패함",
    "timeout": "시간 제한을 넘음",
    "record-rejected": "실행 기록이나 근거가 맞지 않음",
    "other": "기타",
}
LINE_SLACK = 2
LINE_OFFSETS = (0, -1, 1, -2, 2)
TEST_DIR_NAMES = {"test", "tests", "it", "integrationTest", "testFixtures"}

FENCE_RE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
JAVA_TEST_ANNOTATION_RE = re.compile(
    r"@(?:[A-Za-z_]\w*\s*\.\s*)*(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
JAVA_ANNOTATION_NAME_RE = re.compile(r"@\s*[A-Za-z_][\w.]*")
JAVA_METHOD_NAME_RE = re.compile(r"([A-Za-z_$][\w$]*)\s*\(")
JAVA_MODIFIER_RE = re.compile(
    r"(?:public|protected|private|static|final|abstract|synchronized|strictfp|default|native)\b")


# ---- reading a run -----------------------------------------------------------

def extract_json(text):
    """Return the run result in text. Raises ValueError when it is not one."""
    match = FENCE_RE.search(text)
    payload = match.group(1) if match else text
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as error:
        raise ValueError(f"JSON이 아니다 ({error})")
    if not isinstance(data, dict):
        raise ValueError("최상위가 객체가 아니다")
    if not isinstance(data.get("tests"), list):
        raise ValueError("tests가 배열이 아니다")
    scope = data.get("scope")
    files = scope.get("files") if isinstance(scope, dict) else None
    if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
        raise ValueError("scope.files가 문자열의 배열이 아니다")
    tests = scope.get("tests", [])
    if not isinstance(tests, list) or not all(isinstance(item, str) for item in tests):
        raise ValueError("scope.tests가 문자열의 배열이 아니다")
    return data


# ---- paths and files ---------------------------------------------------------

def normalize_path(path):
    """Repository-relative path spelled one way: forward slashes, no leading ./"""
    cleaned = os.path.normpath(path.replace("\\", "/")).replace(os.sep, "/")
    return cleaned


def inside_root(root, relative):
    """Absolute path of a repository file, or None when it would leave the root."""
    if not isinstance(relative, str) or not relative.strip() or os.path.isabs(relative):
        return None
    root_real = os.path.realpath(root)
    target = os.path.realpath(os.path.join(root_real, relative))
    try:
        if os.path.commonpath([root_real, target]) != root_real:
            return None
    except ValueError:
        return None
    return target


def read_lines(root, relative):
    """Lines of a repository file. The only place that opens one. None when the
    path leaves the root or is not a file."""
    target = inside_root(root, relative)
    if target is None or not os.path.isfile(target):
        return None
    with open(target, encoding="utf-8", errors="replace") as handle:
        return handle.read().splitlines()


def is_test_code(path, scope_files, product_roots):
    """True when path must not be cited as product code."""
    if path in scope_files:
        return True
    if product_roots:
        roots = [normalize_path(item).rstrip("/") for item in product_roots]
        return not any(item == "." or path == item or path.startswith(item + "/") for item in roots)
    return any(part in TEST_DIR_NAMES for part in path.split("/")[:-1])


# ---- finding test methods ----------------------------------------------------

def blank_java(source):
    """Java source with comments and string contents replaced by spaces, line breaks kept."""
    out = []
    index, size = 0, len(source)

    def blank(chunk):
        return "".join(char if char == "\n" else " " for char in chunk)

    while index < size:
        if source.startswith("//", index):
            end = source.find("\n", index)
            end = size if end < 0 else end
            out.append(blank(source[index:end]))
            index = end
        elif source.startswith("/*", index):
            end = source.find("*/", index + 2)
            end = size if end < 0 else end + 2
            out.append(blank(source[index:end]))
            index = end
        elif source.startswith('"""', index):
            end = index + 3
            while end < size and not source.startswith('"""', end):
                end += 2 if source[end] == "\\" else 1
            end = min(end + 3, size)
            out.append(blank(source[index:end]))
            index = end
        elif source[index] in "\"'":
            quote = source[index]
            end = index + 1
            while end < size and source[end] != quote and source[end] != "\n":
                end += 2 if source[end] == "\\" else 1
            end = min(end, size)
            if end < size and source[end] == quote:
                out.append(quote + blank(source[index + 1:end]) + quote)
                end += 1
            else:  # unterminated on this line: keep the line break where it is
                out.append(quote + blank(source[index + 1:end]))
            index = end
        else:
            out.append(source[index])
            index += 1
    return "".join(out)


def skip_parentheses(text, index):
    """Index just past the balanced (...) that starts at index."""
    depth = 0
    while index < len(text):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def find_java_tests(source):
    text = blank_java(source)
    found, seen = [], set()
    for match in JAVA_TEST_ANNOTATION_RE.finditer(text):
        index = match.end()
        while True:  # the annotation's own arguments, then any further annotations and modifiers
            while index < len(text) and text[index].isspace():
                index += 1
            if index < len(text) and text[index] == "(":
                index = skip_parentheses(text, index)
                continue
            name = JAVA_ANNOTATION_NAME_RE.match(text, index) or JAVA_MODIFIER_RE.match(text, index)
            if name:  # annotations can also follow modifiers: @Test public @Tag("x") void name()
                index = name.end()
                continue
            break
        stops = [position for position in (text.find("{", index), text.find(";", index)) if position >= 0]
        declaration = JAVA_METHOD_NAME_RE.search(text, index, min(stops) if stops else len(text))
        if not declaration:
            continue
        line = text.count("\n", 0, declaration.start(1)) + 1
        if (declaration.group(1), line) not in seen:
            seen.add((declaration.group(1), line))
            found.append((declaration.group(1), line))
    return found


# One entry per file extension. Adding a test kind in another language adds a line here.
TEST_FINDERS = {".java": find_java_tests}


def find_test_methods(source, extension):
    """[(method name, declaration line)] or None when the extension is not known."""
    finder = TEST_FINDERS.get(extension)
    return None if finder is None else finder(source)


# ---- entry shape -------------------------------------------------------------

def method_name(test):
    return test.rsplit(".", 1)[-1]


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def is_line(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _bad(field):
    return f"필드가 없거나 틀리다: {field}"


def _check_located(entry, field, need_file):
    value = entry.get(field)
    if not isinstance(value, dict):
        return _bad(field)
    if not is_line(value.get("line")):
        return _bad(field + ".line")
    if not is_text(value.get("text")):
        return _bad(field + ".text")
    if need_file or "file" in value:
        if not is_text(value.get("file")):
            return _bad(field + ".file")
    return None


def validate_entry(entry):
    """None when the entry has the fields its verdict needs, else the reason.
    An unknown kind or reason is rewritten to "other" in place. The run record is
    not checked here: a verdict with a bad record is kept as unverified."""
    if not isinstance(entry, dict):
        return "항목이 객체가 아니다"
    for field in ("test", "file", "claim"):
        if not is_text(entry.get(field)):
            return _bad(field)
    if not is_line(entry.get("line")):
        return _bad("line")
    verdict = entry.get("verdict")
    if verdict not in VERDICTS:
        return f"verdict 값이 틀리다: {verdict!r}"
    if not method_name(entry["test"]).strip():
        return "test에 메서드 이름이 없다"
    if verdict in VERIFIED:
        problem = _check_located(entry, "evidence", False) or _check_located(entry, "mutation", True)
        if problem:
            return problem
        if not is_text(entry["mutation"].get("change")):
            return _bad("mutation.change")
    if verdict == "does-not-guard":
        if not is_text(entry.get("kind")):
            return _bad("kind")
        if entry["kind"] not in KINDS:
            entry["kind"] = "other"
        for field in ("why", "fix"):
            if not is_text(entry.get(field)):
                return _bad(field)
    elif verdict == "unverified":
        for field in ("reason", "why"):
            if not is_text(entry.get(field)):
                return _bad(field)
        if entry["reason"] not in REASONS:
            entry["reason"] = "other"
    if "note" in entry and not isinstance(entry["note"], str):
        return _bad("note")
    return None


# ---- run record --------------------------------------------------------------

def _outcome_problem(record, step, expected):
    """None when record[step] says the test really ran and ended as expected."""
    outcome = record.get(step)
    if not isinstance(outcome, dict):
        return f"run.{step}이 없다"
    if not is_line(outcome.get("tests_run")):  # 0 tests run is not a pass
        return f"run.{step}.tests_run이 1 이상이 아니다"
    if outcome.get("result") != expected:
        return f"run.{step}.result가 {expected}가 아니다"
    return None


def record_problems(item):
    """What is missing from, or contradicts, the run record of a verdict."""
    record = item.get("run")
    if not isinstance(record, dict):
        return ["실행 기록(run)이 없다"]
    problems = [] if is_text(record.get("command")) else ["run.command가 없다"]
    guards = item["verdict"] == "guards"
    problems.append(_outcome_problem(record, "baseline", "pass"))
    probe = record.get("probe")
    if not isinstance(probe, dict) or not all(is_text(probe.get(field)) for field in ("request", "before", "after")):
        problems.append("run.probe에 request, before, after가 모두 있지 않다")
    elif normalize(probe["before"]) == normalize(probe["after"]):
        problems.append("run.probe의 before와 after가 같다: 결함이 밖에서 보이지 않았다")
    problems.append(_outcome_problem(record, "mutated", "fail" if guards else "pass"))
    if guards:
        mutated = record.get("mutated")
        if isinstance(mutated, dict) and not is_text(mutated.get("failure")):
            problems.append("run.mutated.failure가 없다")
        problems.append(_outcome_problem(record, "control", "pass"))
    return [problem for problem in problems if problem]


# ---- evidence ----------------------------------------------------------------

def normalize(text):
    return re.sub(r"\s+", " ", text or "").strip()


def matches_line(lines, line, text):
    """Number of the line that holds text, looking at line, then 1 and 2 lines above and below."""
    needle = normalize(text)
    if not needle:
        return None
    for offset in LINE_OFFSETS:
        number = line + offset
        if 1 <= number <= len(lines) and needle in normalize(lines[number - 1]):
            return number
    return None


def _declaration_line(lines, relative, name, wanted):
    """Line where the test method is declared, or None."""
    methods = find_test_methods("\n".join(lines), os.path.splitext(relative)[1])
    if methods is None:  # unknown language: the name only has to appear in the file
        pattern = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
        return wanted if any(pattern.search(text) for text in lines) else None
    candidates = [line for found, line in methods if found == name]
    if not candidates:
        return None
    return min(candidates, key=lambda line: (abs(line - wanted), line))


def verify_run(run, root, product_roots, run_number=1):
    """Check every entry of one run against the repository.

    Returns (entries, dropped). A verdict whose run record or evidence does not hold
    stays in entries as "unverified" and is also listed in dropped."""
    scope_files = {normalize_path(item) for item in run["scope"]["files"]}
    entries, dropped, seen = [], [], set()

    def drop(source, reason):
        source = source if isinstance(source, dict) else {}
        dropped.append({"run": run_number, "file": str(source.get("file", "")),
                        "test": str(source.get("test", "")), "reason": reason})

    for raw in run["tests"]:
        reason = validate_entry(raw)
        if reason:
            drop(raw, reason)
            continue
        item = json.loads(json.dumps(raw))
        item["file"] = normalize_path(item["file"])
        located = [("file", item)]
        used = ("evidence", "mutation") if item["verdict"] in VERIFIED else ()
        for field in used:  # fields the verdict does not use are never read, whatever they hold
            if "file" in item[field]:
                item[field]["file"] = normalize_path(item[field]["file"])
                located.append((field + ".file", item[field]))
        outside = [field for field, holder in located if inside_root(root, holder["file"]) is None]
        if outside:
            drop(item, "저장소 밖의 경로: " + ", ".join(outside))
            continue
        if item["file"] not in scope_files:
            drop(item, "범위 밖의 파일: scope.files에 없다")
            continue
        key = (item["file"], method_name(item["test"]))
        if key in seen:
            drop(item, "중복: 같은 실행에 같은 테스트의 항목이 또 있다")
            continue
        lines = read_lines(root, item["file"])
        if lines is None:
            drop(item, "테스트 파일 없음")
            continue
        declared = _declaration_line(lines, item["file"], key[1], item["line"])
        if declared is None:
            drop(item, "테스트 메서드를 찾지 못함: " + key[1])
            continue
        item["line"] = declared
        seen.add(key)

        problems = []
        if item["verdict"] in VERIFIED:
            evidence = item["evidence"]
            evidence_lines = read_lines(root, evidence.get("file", item["file"]))
            found = matches_line(evidence_lines, evidence["line"], evidence["text"]) if evidence_lines else None
            if found is None:
                problems.append("evidence가 그 줄에 없다")
            else:
                evidence["line"] = found
            mutation = item["mutation"]
            if is_test_code(mutation["file"], scope_files, product_roots):
                problems.append("mutation.file이 테스트 코드다")
            else:
                product_lines = read_lines(root, mutation["file"])
                found = matches_line(product_lines, mutation["line"], mutation["text"]) if product_lines else None
                if found is None:
                    problems.append("mutation이 그 줄에 없다")
                else:
                    mutation["line"] = found
            problems += record_problems(item)
        if problems:
            why = "; ".join(problems)
            drop(item, "판정을 받아들이지 않음: " + why)
            item = {"test": item["test"], "file": item["file"], "line": item["line"], "verdict": "unverified",
                    "claim": item["claim"], "reason": "record-rejected", "why": why}
        entries.append(item)
    return entries, dropped


# ---- merging -----------------------------------------------------------------

def _sort_key(item):
    return (item["file"], item.get("line", 0), item["test"])


def _vote(number, item):
    vote = {"run": number, "verdict": item["verdict"]}
    if item["verdict"] in VERIFIED:
        mutation = item["mutation"]
        vote["mutation"] = f"{mutation['file']}:{mutation['line']} {normalize(mutation['change'])}"
    return vote


def merge_runs(verified):
    """Merge the checked entries of several runs into (tests, disputed).

    What a run observed is not put to a vote. A run that could not verify the test
    says nothing about it; two runs that saw different outcomes are both reported."""
    total = len(verified)
    cast = {}
    for number, entries in enumerate(verified, 1):
        for item in entries:
            cast.setdefault((item["file"], method_name(item["test"])), []).append((number, item))
    tests, disputed = [], []
    for votes in cast.values():
        observed = [item for _, item in votes if item["verdict"] in VERIFIED]
        if len({item["verdict"] for item in observed}) > 1:
            first = votes[0][1]
            disputed.append({"file": first["file"], "test": first["test"], "line": first["line"],
                             "votes": [_vote(number, item) for number, item in votes]})
            continue
        chosen = dict(observed[0] if observed else votes[0][1])
        chosen["verified_in"] = f"{len(observed)}/{total}"
        tests.append(chosen)
    return sorted(tests, key=_sort_key), sorted(disputed, key=_sort_key)


def class_of(relative):
    return os.path.splitext(os.path.basename(relative))[0]


def narrowed_scope(runs):
    """{file: method names} for files that every run listing them narrowed with scope.tests.

    A file missing from the result is in scope as a whole."""
    names, whole = {}, set()
    for run in runs:
        listed = [item.rpartition(".") for item in run["scope"].get("tests", [])]
        for relative in {normalize_path(item) for item in run["scope"]["files"]}:
            wanted = {method for owner, _, method in listed if owner == class_of(relative)}
            if wanted:
                names.setdefault(relative, set()).update(wanted)
            else:
                whole.add(relative)
    return {relative: wanted for relative, wanted in names.items() if relative not in whole}


def find_missing(scope_files, root, judged, unread_files=(), narrowed=None):
    """Test methods in scope with no entry: (missing, unchecked_files)."""
    narrowed = narrowed or {}
    missing, unchecked = [], []
    judged_files = {file for file, _ in judged}
    for relative in sorted(scope_files):
        if inside_root(root, relative) is None:
            unchecked.append({"file": relative, "reason": "저장소 밖의 경로"})
            continue
        lines = read_lines(root, relative)
        if lines is None:
            unchecked.append({"file": relative, "reason": "파일 없음"})
            continue
        if relative in unread_files and relative not in judged_files:
            continue  # reported once, under unread
        methods = find_test_methods("\n".join(lines), os.path.splitext(relative)[1])
        if methods is None:
            unchecked.append({"file": relative, "reason": "모르는 확장자"})
            continue
        wanted = narrowed.get(relative)
        if wanted is not None:  # a listed name the file does not declare stays visible, with no line
            methods = [(name, line) for name, line in methods if name in wanted]
            methods += [(name, None) for name in sorted(wanted - {name for name, _ in methods})]
        for name, line in methods:
            if (relative, name) not in judged:
                missing.append({"file": relative, "test": f"{class_of(relative)}.{name}", "line": line})
    return missing, unchecked


def _merge_unread(runs):
    merged = {}
    for run in runs:
        unread = run.get("unread")
        for item in unread if isinstance(unread, list) else []:
            if isinstance(item, dict) and is_text(item.get("file")) and isinstance(item.get("reason"), str):
                merged.setdefault(normalize_path(item["file"]), item["reason"])
    return [{"file": file, "reason": merged[file]} for file in sorted(merged)]


def build_report(runs, root, product_roots):
    checked, dropped = [], []
    for number, run in enumerate(runs, 1):
        entries, run_dropped = verify_run(run, root, product_roots, number)
        checked.append(entries)
        dropped.extend(run_dropped)
    tests, disputed = merge_runs(checked)

    scope_files = sorted({normalize_path(item) for run in runs for item in run["scope"]["files"]})
    unread = _merge_unread(runs)
    judged = {(item["file"], method_name(item["test"])) for item in tests + disputed}
    narrowed = narrowed_scope(runs)
    missing, unchecked = find_missing(scope_files, root, judged, {item["file"] for item in unread}, narrowed)
    scope = {"files": scope_files}
    if narrowed:
        scope["tests"] = sorted(f"{class_of(file)}.{name}" for file, names in narrowed.items() for name in names)

    summary = {"runs": len(runs)}
    for verdict in VERDICTS:
        summary[verdict] = len([item for item in tests if item["verdict"] == verdict])
    summary.update({"disputed": len(disputed), "missing": len(missing), "dropped": len(dropped)})
    return {
        "skill": SKILL,
        "profile": str(runs[0].get("profile") or ""),
        "scope": scope,
        "summary": summary,
        "tests": tests,
        "disputed": disputed,
        "missing": missing,
        "dropped": dropped,
        "unread": unread,
        "unchecked_files": unchecked,
    }


# ---- output ------------------------------------------------------------------

def summary_line(report):
    summary = report["summary"]
    return (f"{SKILL}: {summary['guards']} guards, {summary['does-not-guard']} does-not-guard, "
            f"{summary['unverified']} unverified, {summary['disputed']} disputed, {summary['missing']} missing, "
            f"{summary['dropped']} dropped ({summary['runs']} runs)")


def _cell(value):
    return normalize(str(value if value is not None else "")).replace("|", "\\|")


def _code(value):
    return "`" + normalize(str(value)).replace("`", "'") + "`"


def _where(item):
    return f"`{item['file']}:{item['line']}`" if item.get("line") else f"`{item['file']}`"


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows]
    return lines + [""]


def _run_lines(item):
    record = item["run"]
    probe, mutated = record["probe"], record["mutated"]
    return [
        f"- 결함이 보인 요청: {_code(probe['request'])} — 결함 전 {_code(probe['before'])}, "
        f"결함 후 {_code(probe['after'])}",
        f"- 결함을 넣고 돌린 결과: {'실패' if mutated['result'] == 'fail' else '통과'} "
        f"({mutated['tests_run']}건 실행) — {_code(record['command'])}",
    ]


def render_markdown(report):
    summary = report["summary"]
    by_verdict = {verdict: [item for item in report["tests"] if item["verdict"] == verdict] for verdict in VERDICTS}
    chosen = report["scope"].get("tests")
    narrowed = f"(고른 테스트 {len(chosen)}개만 보는 파일이 있음. 나머지 테스트는 확인하지 않음)" if chosen else ""
    lines = [
        f"# {SKILL} 보고서",
        "",
        f"- 범위: 파일 {len(report['scope']['files'])}개{narrowed}, 프로필 `{report['profile'] or '없음'}`, "
        f"실행 결과 {summary['runs']}개",
        f"- 지킴 {summary['guards']} · 지키지 않음 {summary['does-not-guard']} · 확인 못 함 {summary['unverified']} "
        f"· 실행마다 다름 {summary['disputed']} · 기록 없음 {summary['missing']} · 버린 항목 {summary['dropped']}",
        "",
        "\"지킴\"과 \"지키지 않음\"은 결함을 실제로 넣고 그 테스트를 돌렸다는 기록이 있는 것만이다. "
        "넣어 본 결함 하나에 대한 결과이고, 다른 결함도 잡는다는 뜻은 아니다. "
        "\"확인 못 함\"과 \"기록 없음\"은 지킨다는 뜻도, 지키지 않는다는 뜻도 아니다.",
        "",
        "실행 기록은 에이전트가 적은 것이다. 스크립트는 기록이 빠짐없고 서로 맞는지, 인용한 줄이 있는지만 확인했다.",
        "",
    ]

    if by_verdict["does-not-guard"]:
        lines += ["## 지키지 않음", ""]
        for item in by_verdict["does-not-guard"]:
            evidence, mutation = item["evidence"], item["mutation"]
            lines += [
                f"### {item['test']}",
                "",
                f"- 위치: {_where(item)}",
                f"- 종류: `{item['kind']}` · 확인한 실행: {item['verified_in']}",
                f"- 테스트가 말하는 것: {normalize(item['claim'])}",
                f"- 넣은 결함: `{mutation['file']}:{mutation['line']}` {_code(mutation['text'])} "
                f"— {normalize(mutation['change'])}",
            ] + _run_lines(item) + [
                f"- 통과해 버린 단언: `{evidence.get('file', item['file'])}:{evidence['line']}` "
                f"{_code(evidence['text'])}",
                f"- 이유: {normalize(item['why'])}",
                f"- 고치는 방법: {normalize(item['fix'])}",
                "",
            ]

    if report["disputed"]:
        lines += ["## 실행마다 결과가 다른 것", ""]
        lines += _table(["테스트", "위치", "실행", "결과", "넣은 결함"], [
            [item["test"], _where(item), vote["run"], vote["verdict"], vote.get("mutation", "")]
            for item in report["disputed"] for vote in item["votes"]])

    if by_verdict["unverified"]:
        lines += ["## 확인 못 함", ""]
        lines += _table(["테스트", "위치", "이유", "설명", "비고"], [
            [item["test"], _where(item), REASONS[item["reason"]], item["why"], item.get("note", "")]
            for item in by_verdict["unverified"]])

    if report["missing"]:
        lines += ["## 기록이 없는 테스트", ""]
        lines += _table(["테스트 메서드", "위치"], [[item["test"], _where(item)] for item in report["missing"]])

    if report["dropped"]:
        lines += ["## 버린 항목", ""]
        lines += _table(["실행", "테스트", "이유"],
                        [[item["run"], item["test"] or item["file"], item["reason"]] for item in report["dropped"]])

    unread = report["unread"] + report["unchecked_files"]
    if unread:
        lines += ["## 읽지 않은 파일", ""]
        lines += _table(["파일", "이유"], [[f"`{item['file']}`", item["reason"]] for item in unread])

    if by_verdict["guards"]:
        lines += ["## 지킴", ""]
        lines += _table(["테스트", "위치", "넣은 결함", "실패한 단언", "실패 내용", "확인한 실행", "비고"], [
            [item["test"], _where(item),
             f"`{item['mutation']['file']}:{item['mutation']['line']}` {item['mutation']['change']}",
             f"`{item['evidence'].get('file', item['file'])}:{item['evidence']['line']}` "
             + _code(item["evidence"]["text"]),
             item["run"]["mutated"]["failure"], item["verified_in"], item.get("note", "")]
            for item in by_verdict["guards"]])

    return "\n".join(lines).rstrip("\n") + "\n"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="judge_report", description=f"Check and merge {SKILL} run results and write the report.")
    parser.add_argument("runs", nargs="+", help="run result files (JSON, or text with one ```json block)")
    parser.add_argument("--root", default=".", help="repository the tests are in (default: current folder)")
    parser.add_argument("--out-json", help="write the merged JSON here")
    parser.add_argument("--out-md", help="write the Markdown report here")
    parser.add_argument("--format", choices=["json", "markdown"], help="print this to stdout")
    parser.add_argument("--product-root", action="append", default=[],
                        help="folder (relative to --root) that holds product code; repeatable")
    parser.add_argument("--allow-empty", action="store_true", help="exit 0 even when no test was verified")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.root):
        print(f"judge_report: --root가 폴더가 아니다: {args.root}", file=sys.stderr)
        return 2
    for item in args.product_root:
        if inside_root(args.root, item) is None:
            print(f"judge_report: --product-root가 --root 밖이다: {item}", file=sys.stderr)
            return 2

    runs = []
    for path in args.runs:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                runs.append(extract_json(handle.read()))
        except (OSError, ValueError) as error:
            print(f"judge_report: {path}: {error}", file=sys.stderr)
            return 2

    report = build_report(runs, args.root, args.product_root)
    as_json = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    as_markdown = render_markdown(report)
    try:
        if args.out_json:
            _write(args.out_json, as_json)
        if args.out_md:
            _write(args.out_md, as_markdown)
    except OSError as error:
        print(f"judge_report: 출력 파일을 쓰지 못했다: {error}", file=sys.stderr)
        return 2
    if args.format == "markdown":
        sys.stdout.write(as_markdown)
    elif args.format == "json" or not (args.out_json or args.out_md):
        sys.stdout.write(as_json)
    else:
        print(summary_line(report))

    summary = report["summary"]
    if not any(summary[verdict] for verdict in VERIFIED) and not args.allow_empty:
        print("judge_report: 실행으로 확인한 테스트가 0개다. 확인하지 못한 것은 통과가 아니다 (--allow-empty로 허용)",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
