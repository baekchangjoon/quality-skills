#!/usr/bin/env python3
"""Check and merge claim-mutation-judge results, then write the report.

Two kinds of input, both written by agents:

  * judging runs (run1.json, run2.json ...): for each test method, the defects a
    reader would inject (the product line, what to change, whether the test is
    expected to fail or to pass) and why;
  * confirmations (--confirmations): what happened when the calling session
    injected each defect into a throwaway copy and ran the test.

A verdict comes only from a run: a test is `does-not-guard` when a defect it
claims to guard passed the test, `guards` when every defect that was run failed
it on the assertion about its claim, and `unverified` otherwise. What the readers
expected is shown next to the result and never counted. This script does not judge.
It does the parts that must be the same on every run:

  1. Read:     each input file holds one JSON document (a ```json fenced block or
               bare JSON). Unreadable input ends with exit 2.
  2. Shape:    an entry or a defect with a missing field, a wrong type or an
               unknown value is dropped, and so is an entry for a file that is not
               in scope.files. A path that points outside --root is never opened.
  3. Evidence: the test method must be declared in its file, and the quoted
               assertion and product lines must be in the files (within 2 lines).
  4. Merge:    defects of the same test with the same product line and the same
               changed line are one candidate, whichever run named it. Each
               candidate gets an id, which the confirmations use.
  5. Records:  a confirmation must name a known candidate, once. A `passed` or
               `failed` record needs the number of runs and of passed runs, and a
               `failed` one the failing line. The numbers must add up and the
               failing line must exist. A record that does not is `inconclusive`.
  6. Missing:  test methods in scope.files that no run mentions are listed.
  7. Output:   merged JSON and a Markdown report.

Usage:
  judge_report.py run1.json [run2.json ...] [--root DIR] [--confirmations PATH]
                  [--out-json PATH] [--out-md PATH] [--format json|markdown]
                  [--product-root DIR ...] [--allow-empty]

Exit codes: 0 report written (findings never fail the run: the report is advisory),
2 unreadable input, bad option, unwritable output path, or no test entry in any run
(unless --allow-empty). Python 3.8+, standard library only.
"""
import argparse
import json
import os
import re
import sys

VERDICTS = ("guards", "does-not-guard", "unverified")
KINDS = ("loose-status", "same-response-other-rule", "write-not-read-back", "non-discriminating-text",
         "existence-only", "claim-not-asserted", "no-assertion", "other")
EXPECTS = ("fail", "pass")
RESULTS = ("passed", "failed", "inconclusive", "not-run")
RESULT_LABELS = {"passed": "통과함", "failed": "실패함", "inconclusive": "확인 못 함", "not-run": "실행 안 함"}
EXPECT_LABELS = {"fail": "실패", "pass": "통과"}
LINE_SLACK = 2
LINE_OFFSETS = (0, -1, 1, -2, 2)
TEST_DIR_NAMES = {"test", "tests", "it", "integrationTest", "testFixtures"}

FENCE_RE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
JAVA_TEST_ANNOTATION_RE = re.compile(
    r"@(?:[A-Za-z_]\w*\s*\.\s*)*(?:Test|ParameterizedTest|RepeatedTest|TestFactory|TestTemplate)\b")
JAVA_ANNOTATION_NAME_RE = re.compile(r"@\s*[A-Za-z_][\w.]*")
# A Java identifier may start with any Unicode letter, so test names like 잡이_성공한다 are methods too.
JAVA_METHOD_NAME_RE = re.compile(r"((?:[^\W\d]|\$)[\w$]*)\s*\(")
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

# ---- entry shape -------------------------------------------------------------

def validate_test(entry):
    """None when a test entry has the fields it needs, else the reason."""
    if not isinstance(entry, dict):
        return "항목이 객체가 아니다"
    for field in ("test", "file", "claim"):
        if not is_text(entry.get(field)):
            return _bad(field)
    if not is_line(entry.get("line")):
        return _bad("line")
    if not method_name(entry["test"]).strip():
        return "test에 메서드 이름이 없다"
    if "defects" in entry:
        if not isinstance(entry["defects"], list) or not entry["defects"]:
            return _bad("defects")
    elif not is_text(entry.get("reason")):
        return _bad("defects 또는 reason")
    if "note" in entry and not isinstance(entry["note"], str):
        return _bad("note")
    return None


def validate_defect(defect):
    """None when a defect has the fields it needs, else the reason.
    An unknown kind is rewritten to "other" in place."""
    if not isinstance(defect, dict):
        return "결함 항목이 객체가 아니다"
    for field in ("defect", "why", "mutated"):
        if not is_text(defect.get(field)):
            return _bad(field)
    if defect.get("expect") not in EXPECTS:
        return f"expect 값이 틀리다: {defect.get('expect')!r}"
    problem = _check_located(defect, "product", True) or _check_located(defect, "assertion", False)
    if problem:
        return problem
    if defect["expect"] == "pass":
        if not is_text(defect.get("fix")):
            return _bad("fix")
        if not is_text(defect.get("kind")):
            defect["kind"] = "other"
        elif defect["kind"] not in KINDS:
            defect["kind"] = "other"
    for field in ("note", "fix"):
        if field in defect and not isinstance(defect[field], str):
            return _bad(field)
    return None


def validate_confirmation(item):
    """None when a confirmation record has the fields it needs, else the reason."""
    if not isinstance(item, dict):
        return "기록이 객체가 아니다"
    if not is_text(item.get("id")):
        return _bad("id")
    if item.get("result") not in RESULTS:
        return f"result 값이 틀리다: {item.get('result')!r}"
    for field in ("runs", "passed"):
        if field in item and (not isinstance(item[field], int) or isinstance(item[field], bool) or item[field] < 0):
            return _bad(field)
    for field in ("command", "note"):
        if field in item and not isinstance(item[field], str):
            return _bad(field)
    if "failed_at" in item:
        problem = _check_located(item, "failed_at", False)
        if problem:
            return problem
    return None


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


def _locate(root, holder, default_file, fix_line=True):
    """Check that holder's quoted text is on its line. Returns (found line or None, file)."""
    relative = normalize_path(holder.get("file", default_file))
    if inside_root(root, relative) is None:
        return None, relative
    lines = read_lines(root, relative)
    found = matches_line(lines, holder["line"], holder["text"]) if lines else None
    if found is not None and fix_line:
        holder["line"] = found
    return found, relative


def verify_run(run, root, product_roots, run_number=1):
    """Check every test entry of one judging run against the repository.

    Returns (tests, dropped). A defect whose evidence is wrong is dropped. A test left
    with no defect is kept with a reason, so it shows as unverified."""
    scope_files = {normalize_path(item) for item in run["scope"]["files"]}
    tests, dropped, seen = [], [], set()

    def drop(source, reason, defect=None):
        source = source if isinstance(source, dict) else {}
        dropped.append({"run": run_number, "file": str(source.get("file", "")),
                        "test": str(source.get("test", "")), "reason": reason
                        + (": " + normalize(defect["defect"]) if isinstance(defect, dict) and is_text(defect.get("defect")) else "")})

    for raw in run["tests"]:
        reason = validate_test(raw)
        if reason:
            drop(raw, reason)
            continue
        item = json.loads(json.dumps(raw))
        item["file"] = normalize_path(item["file"])
        if inside_root(root, item["file"]) is None:
            drop(item, "저장소 밖의 경로: file")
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

        kept = []
        for defect in item.get("defects", []):
            reason = validate_defect(defect)
            if reason:
                drop(item, reason, defect)
                continue
            defect["product"]["file"] = normalize_path(defect["product"]["file"])
            if "file" in defect["assertion"]:
                defect["assertion"]["file"] = normalize_path(defect["assertion"]["file"])
            outside = [name for name, holder in (("product", defect["product"]), ("assertion", defect["assertion"]))
                       if inside_root(root, holder.get("file", item["file"])) is None]
            if outside:
                drop(item, "저장소 밖의 경로: " + ", ".join(outside), defect)
                continue
            problems = []
            if is_test_code(defect["product"]["file"], scope_files, product_roots):
                problems.append("product.file이 테스트 코드다")
            elif _locate(root, defect["product"], defect["product"]["file"])[0] is None:
                problems.append("product가 그 줄에 없다")
            if _locate(root, defect["assertion"], item["file"])[0] is None:
                problems.append("assertion이 그 줄에 없다")
            if problems:
                drop(item, "근거 불일치: " + "; ".join(problems), defect)
                continue
            kept.append(defect)
        if "defects" in item:
            if kept:
                item["defects"] = kept
            else:
                del item["defects"]
                item["reason"] = "근거가 맞지 않아 결함 후보를 모두 버렸다"
        tests.append(item)
    return tests, dropped


# ---- merging -----------------------------------------------------------------

def _sort_key(item):
    return (item["file"], item.get("line", 0), item["test"])


def _short_hash(text):
    """Six hex digits of a 32-bit FNV-1a hash of the text, to tell two defects on one line apart."""
    value = 2166136261
    for byte in normalize(text).encode("utf-8"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return "%06x" % (value & 0xFFFFFF)


def candidate_id(test, defect):
    product = defect["product"]
    return "%s::%s::%s:%s#%s" % (test["file"], method_name(test["test"]), product["file"], product["line"],
                                 _short_hash(defect["mutated"]))


def merge_runs(verified):
    """One entry per test across the runs, with its candidate defects (same product line = one candidate)."""
    merged = {}
    for number, tests in enumerate(verified, 1):
        for item in tests:
            key = (item["file"], method_name(item["test"]))
            target = merged.setdefault(key, {"test": item["test"], "file": item["file"], "line": item["line"],
                                              "claim": item["claim"], "candidates": {}, "reasons": []})
            for defect in item.get("defects", []):
                where = (defect["product"]["file"], defect["product"]["line"], normalize(defect["mutated"]))
                candidate = target["candidates"].get(where)
                if candidate is None:
                    candidate = dict(defect)
                    candidate["id"] = candidate_id(item, defect)
                    candidate["predicted"] = []
                    candidate["notes"] = []
                    target["candidates"][where] = candidate
                candidate["predicted"].append({"run": number, "expect": defect["expect"]})
                if is_text(defect.get("note")) and normalize(defect["note"]) not in candidate["notes"]:
                    candidate["notes"].append(normalize(defect["note"]))
            if "reason" in item:
                target["reasons"].append({"run": number, "reason": normalize(item["reason"])})
    return merged


def find_missing(scope_files, root, judged, unread_files=()):
    """Test methods in scope.files that no run mentions: (missing, unchecked_files)."""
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
        class_name = os.path.splitext(os.path.basename(relative))[0]
        for name, line in methods:
            if (relative, name) not in judged:
                missing.append({"file": relative, "test": f"{class_name}.{name}", "line": line})
    return missing, unchecked


def _merge_unread(runs):
    merged = {}
    for run in runs:
        unread = run.get("unread")
        for item in unread if isinstance(unread, list) else []:
            if isinstance(item, dict) and is_text(item.get("file")) and isinstance(item.get("reason"), str):
                merged.setdefault(normalize_path(item["file"]), item["reason"])
    return [{"file": file, "reason": merged[file]} for file in sorted(merged)]


def apply_confirmations(merged, records, root):
    """Attach each confirmation record to its candidate. Returns the records that were dropped.

    A `passed` or `failed` record that does not say how many runs it rests on, whose numbers
    do not add up, or (for `failed`) that does not name an existing failing line, is
    `inconclusive`. Two records for one candidate are both set aside."""
    by_id = {}
    for test in merged.values():
        for candidate in test["candidates"].values():
            by_id[candidate["id"]] = (test, candidate)
    dropped, valid = [], []
    for position, record in enumerate(records, 1):
        reason = validate_confirmation(record)
        if reason:
            dropped.append({"run": "확인", "file": "", "test": str(record.get("id", "")) if isinstance(record, dict) else "",
                            "reason": f"확인 기록 {position}: {reason}"})
        elif record["id"] not in by_id:
            dropped.append({"run": "확인", "file": "", "test": record["id"], "reason": "확인 기록: 알 수 없는 id"})
        else:
            valid.append(record)
    counts = {}
    for record in valid:
        counts[record["id"]] = counts.get(record["id"], 0) + 1
    for record in valid:
        test, candidate = by_id[record["id"]]
        if counts[record["id"]] > 1:
            if "confirmation" not in candidate:
                dropped.append({"run": "확인", "file": test["file"], "test": record["id"],
                                "reason": "확인 기록이 둘 이상이다: 모두 inconclusive로 본다"})
                candidate["confirmation"] = {"id": record["id"], "result": "inconclusive",
                                             "note": "같은 후보의 기록이 둘 이상이라 판정에 쓰지 않았다"}
            continue
        record = json.loads(json.dumps(record))
        notes = []
        runs, passed = record.get("runs"), record.get("passed")
        if record["result"] in ("passed", "failed"):
            if runs is None or runs < 1 or passed is None:
                notes.append("돌린 횟수(runs 1 이상)와 통과한 횟수(passed)가 없다")
            elif passed > runs:
                notes.append("기록이 서로 맞지 않는다: passed가 runs보다 크다")
            elif record["result"] == "passed" and passed != runs:
                notes.append("기록이 서로 맞지 않는다: 일부 실행이 실패했는데 passed로 적혀 있다")
            elif record["result"] == "failed" and passed >= runs:
                notes.append("기록이 서로 맞지 않는다: 모든 실행이 통과했는데 failed로 적혀 있다")
            elif record["result"] == "failed":
                if "failed_at" not in record:
                    notes.append("failed_at이 없다")
                elif _locate(root, record["failed_at"], test["file"])[0] is None:
                    notes.append("failed_at이 그 줄에 없다")
        if notes:
            record["result"] = "inconclusive"
            record["note"] = normalize(record.get("note", "") + " [" + "; ".join(notes) + "]")
        candidate["confirmation"] = record
    return dropped


def verdict_of(test):
    results = [candidate.get("confirmation", {}).get("result") for candidate in test["candidates"].values()]
    if "passed" in results:
        return "does-not-guard"
    if "failed" in results:
        return "guards"
    return "unverified"


def unverified_reason(test):
    parts = []
    for candidate in test["candidates"].values():
        record = candidate.get("confirmation")
        if record is None:
            parts.append("실행하지 않음")
        else:
            parts.append(RESULT_LABELS[record["result"]] + (": " + record["note"] if record.get("note") else ""))
    if not parts:
        parts = [item["reason"] for item in test["reasons"]] or ["결함 후보가 없다"]
    return "; ".join(dict.fromkeys(parts))


def build_report(runs, root, product_roots, confirmations=None):
    verified, dropped = [], []
    for number, run in enumerate(runs, 1):
        tests, run_dropped = verify_run(run, root, product_roots, number)
        verified.append(tests)
        dropped.extend(run_dropped)
    merged = merge_runs(verified)
    dropped.extend(apply_confirmations(merged, confirmations or [], root))

    scope_files = sorted({normalize_path(item) for run in runs for item in run["scope"]["files"]})
    unread = _merge_unread(runs)
    missing, unchecked = find_missing(scope_files, root, set(merged), {item["file"] for item in unread})
    tests_in_scope = 0
    for relative in scope_files:
        lines = read_lines(root, relative)
        methods = find_test_methods("\n".join(lines), os.path.splitext(relative)[1]) if lines is not None else None
        tests_in_scope += len(methods or [])

    tests = []
    for test in sorted(merged.values(), key=_sort_key):
        item = {"test": test["test"], "file": test["file"], "line": test["line"], "claim": test["claim"],
                "verdict": verdict_of(test), "defects": list(test["candidates"].values())}
        if item["verdict"] == "unverified":
            item["reason"] = unverified_reason(test)
        tests.append(item)

    candidates = [candidate for test in tests for candidate in test["defects"]]
    summary = {"runs": len(runs), "tests_in_scope": tests_in_scope, "judged": len(tests),
               "candidates": len(candidates),
               "executed": len([c for c in candidates if c.get("confirmation", {}).get("result") in ("passed", "failed")])}
    for verdict in VERDICTS:
        summary[verdict] = len([item for item in tests if item["verdict"] == verdict])
    summary["missing"], summary["dropped"] = len(missing), len(dropped)
    summary["results"] = {}
    for candidate in candidates:
        result = candidate.get("confirmation", {}).get("result")
        if result:
            summary["results"][result] = summary["results"].get(result, 0) + 1
    env = next((run["confirm_env"] for run in runs if isinstance(run.get("confirm_env"), dict)), None)
    return {
        "skill": "claim-mutation-judge",
        "profile": str(runs[0].get("profile") or ""),
        "scope": {"files": scope_files},
        "summary": summary,
        "tests": tests,
        "missing": missing,
        "dropped": dropped,
        "unread": unread,
        "unchecked_files": unchecked,
        "confirm_env": env,
    }


# ---- output ------------------------------------------------------------------

def summary_line(report):
    summary = report["summary"]
    return ("claim-mutation-judge: {guards} guards, {dng} does-not-guard, {unverified} unverified, {missing} missing, "
            "{dropped} dropped ({executed} of {candidates} defects run, {runs} judging runs)").format(
                guards=summary["guards"], dng=summary["does-not-guard"], unverified=summary["unverified"],
                missing=summary["missing"], dropped=summary["dropped"], executed=summary["executed"],
                candidates=summary["candidates"], runs=summary["runs"])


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


def _expected(candidate):
    kinds = sorted({EXPECT_LABELS[entry["expect"]] for entry in candidate["predicted"]})
    return "/".join(kinds)


def _run_text(record):
    if not record:
        return "실행하지 않음"
    runs, passed = record.get("runs"), record.get("passed")
    count = f" ({runs}번 중 {passed}번 통과)" if runs is not None and passed is not None else ""
    return RESULT_LABELS[record["result"]] + count


def _surprise(candidate):
    """A note when the readers' expectation and the run disagree."""
    record = candidate.get("confirmation")
    if not record or record["result"] not in ("passed", "failed"):
        return ""
    expected = {entry["expect"] for entry in candidate["predicted"]}
    actual = "pass" if record["result"] == "passed" else "fail"
    if expected == {actual}:
        return ""
    return f"읽기 예측: {_expected(candidate)}"


def render_markdown(report):
    summary = report["summary"]
    by_verdict = {verdict: [item for item in report["tests"] if item["verdict"] == verdict] for verdict in VERDICTS}
    results = summary["results"]
    lines = [
        "# claim-mutation-judge 보고서",
        "",
        f"- 범위: 파일 {len(report['scope']['files'])}개, 테스트 메서드 {summary['tests_in_scope']}개 중 "
        f"{summary['judged']}개 대상, 프로필 `{report['profile'] or '없음'}`",
        f"- 결함 후보 {summary['candidates']}개 중 {summary['executed']}개를 실행함 (읽기 세션 {summary['runs']}회)"
        + (": " + ", ".join(f"{RESULT_LABELS[name]} {results[name]}" for name in RESULTS if name in results) if results else ""),
        f"- 지킴 {summary['guards']} · 지키지 않음 {summary['does-not-guard']} · 확인 못 함 {summary['unverified']} "
        f"· 판정 빠짐 {summary['missing']} · 버린 항목 {summary['dropped']}",
        "",
        "이 보고서는 권고다. \"지킴\"과 \"지키지 않음\"은 결함을 넣어 테스트를 돌린 기록에서만 나온다. 기록은 에이전트가 적은 것이고, "
        "스크립트는 인용한 줄이 있는지와 기록끼리 맞는지만 확인했다. \"지킴\"은 시도한 결함에 한해서이며 테스트가 충분하다는 보증이 아니다.",
        "",
    ]

    if by_verdict["does-not-guard"]:
        lines += ["## 지키지 않음", ""]
        for item in by_verdict["does-not-guard"]:
            lines += [f"### {item['test']}", "", f"- 위치: {_where(item)}", f"- 테스트가 말하는 것: {normalize(item['claim'])}"]
            for candidate in item["defects"]:
                record = candidate.get("confirmation")
                if not record or record["result"] != "passed":
                    continue
                assertion, product = candidate["assertion"], candidate["product"]
                lines += [
                    f"- 통과한 결함: `{product['file']}:{product['line']}` {_code(product['text'])} — {normalize(candidate['defect'])}",
                    f"  - 실행: {_run_text(record)}" + (f" · {normalize(record['note'])}" if record.get("note") else ""),
                    f"  - 바꾼 뒤: {_code(candidate['mutated'])}",
                    f"  - 단언: `{assertion.get('file', item['file'])}:{assertion['line']}` {_code(assertion['text'])}",
                ]
                if candidate["expect"] == "pass" or any(entry["expect"] == "pass" for entry in candidate["predicted"]):
                    lines += [f"  - 종류: `{candidate.get('kind', 'other')}`"]
                lines += [f"  - 이유: {normalize(candidate['why'])}"]
                if candidate.get("fix"):
                    lines += [f"  - 고치는 방법: {normalize(candidate['fix'])}"]
                if _surprise(candidate):
                    lines += [f"  - {_surprise(candidate)}"]
            for candidate in item["defects"]:
                record = candidate.get("confirmation")
                if not record or record["result"] != "passed":
                    product = candidate["product"]
                    lines += [f"- 함께 시도한 결함: `{product['file']}:{product['line']}` {_code(product['text'])} "
                              f"— {normalize(candidate['defect'])} ({_run_text(record)})"]
            lines += [""]

    if by_verdict["guards"]:
        lines += ["## 지킴", ""]
        rows = []
        for item in by_verdict["guards"]:
            tried = [c for c in item["defects"] if c.get("confirmation", {}).get("result") == "failed"]
            rest = [c for c in item["defects"] if c not in tried]
            rows.append([
                item["test"], _where(item),
                " / ".join(normalize(c["defect"]) for c in tried),
                " / ".join(_code(c["confirmation"]["failed_at"]["text"]) if c["confirmation"].get("failed_at") else "-" for c in tried),
                " / ".join(_run_text(c["confirmation"]) for c in tried),
                " ".join(filter(None, [_surprise(c) for c in tried] + [n for c in tried for n in c["notes"]]
                                 + (["다른 후보 %d개는 확인하지 못했다" % len(rest)] if rest else []))),
            ])
        lines += _table(["테스트", "위치", "시도한 결함", "실패한 단언", "실행", "비고"], rows)

    if by_verdict["unverified"]:
        lines += ["## 확인 못 함", ""]
        lines += _table(["테스트", "위치", "이유"], [[item["test"], _where(item), item["reason"]] for item in by_verdict["unverified"]])

    if report["missing"]:
        lines += ["## 판정이 빠진 테스트", ""]
        lines += _table(["테스트 메서드", "위치"], [[item["test"], _where(item)] for item in report["missing"]])

    if report["dropped"]:
        lines += ["## 버린 항목", ""]
        lines += _table(["실행", "테스트", "이유"],
                        [[item["run"], item["test"] or item["file"], item["reason"]] for item in report["dropped"]])

    unread = report["unread"] + report["unchecked_files"]
    if unread:
        lines += ["## 읽지 않은 파일", ""]
        lines += _table(["파일", "이유"], [[f"`{item['file']}`", item["reason"]] for item in unread])

    return "\n".join(lines).rstrip("\n") + "\n"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _read_json(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return extract_json_any(handle.read())


def extract_json_any(text):
    """A JSON document (object or list) from bare text or a ```json block."""
    candidates = [match.group(1) for match in FENCE_RE.finditer(text)] or [text]
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    raise ValueError("JSON을 읽지 못했다")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="judge_report", description="Check and merge claim-mutation-judge results and write the report.")
    parser.add_argument("runs", nargs="+", help="judging run results (JSON, or text with one ```json block)")
    parser.add_argument("--root", default=".", help="repository the runs judged (default: current folder)")
    parser.add_argument("--confirmations", help="JSON file with the records of the defects that were run "
                        "({\"confirmations\": [...]}, see SKILL.md)")
    parser.add_argument("--out-json", help="write the merged JSON here")
    parser.add_argument("--out-md", help="write the Markdown report here")
    parser.add_argument("--format", choices=["json", "markdown"], help="print this to stdout")
    parser.add_argument("--product-root", action="append", default=[],
                        help="folder (relative to --root) that holds product code; repeatable")
    parser.add_argument("--allow-empty", action="store_true", help="exit 0 even when no run has a test entry")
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
    records = []
    if args.confirmations:
        try:
            data = _read_json(args.confirmations)
        except (OSError, ValueError) as error:
            print(f"judge_report: {args.confirmations}: {error}", file=sys.stderr)
            return 2
        records = data.get("confirmations") if isinstance(data, dict) else data
        if not isinstance(records, list):
            print(f"judge_report: {args.confirmations}: confirmations 목록이 없다", file=sys.stderr)
            return 2
        if isinstance(data, dict) and isinstance(data.get("confirm_env"), dict):
            for run in runs:
                run.setdefault("confirm_env", data["confirm_env"])

    report = build_report(runs, args.root, args.product_root, records)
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

    if report["summary"]["judged"] == 0 and not args.allow_empty:
        print("judge_report: 어느 실행에도 유효한 테스트 항목이 없다. 판정하지 않은 것은 통과가 아니다 (--allow-empty로 허용)",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
