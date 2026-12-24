#!/usr/bin/env python3
"""Check and merge claim-mutation-judge run results, then write the report.

A claim-mutation-judge run is a model's verdict for each test method: does the test fail
when the product code it claims to guard is broken? This script does not judge.
It only does the parts that must be the same on every run:

  1. Read:     each input file holds one run result (a ```json fenced block or
               bare JSON). Unreadable input ends with exit 2.
  2. Shape:    an entry with a missing field, a wrong type or an unknown value is
               dropped, and so is an entry for a file that is not in scope.files.
               A path that points outside --root is never opened.
  3. Evidence: the test method must be declared in its file, and the quoted test
               line and product line must be in the files (within 2 lines). A
               finding whose evidence is wrong becomes "cannot-judge".
  4. Merge:    with several runs, a verdict is kept only when --min-agree runs
               gave it. The rest are listed as disputed.
  5. Missing:  test methods in scope.files that got no verdict are listed.
  6. Output:   merged JSON and a Markdown report.

Usage:
  judge_report.py run1.json [run2.json ...] [--root DIR] [--min-agree N]
                  [--out-json PATH] [--out-md PATH] [--format json|markdown]
                  [--product-root DIR ...] [--allow-empty]

Exit codes: 0 report written (findings never fail the run: verdicts are advisory),
2 unreadable input, bad option, unwritable output path, or no test was judged (unless --allow-empty).
Works on Python 3.8+, standard library only.
"""
import argparse
import json
import os
import re
import sys

VERDICTS = ("guards", "does-not-guard", "untestable", "cannot-judge")
KINDS = ("loose-status", "same-response-other-rule", "write-not-read-back", "non-discriminating-text",
         "existence-only", "claim-not-asserted", "no-assertion", "other")
CONFIDENCES = ("high", "medium")
CONFIRM_STATUSES = ("confirmed", "refuted", "inconclusive", "not-run")
# When agreeing runs carry different confirmation records, the earliest of these wins:
# one run that saw the test fail with the defect in place refutes the finding.
CONFIRM_ORDER = ("refuted", "confirmed", "inconclusive", "not-run")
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


def validate_entry(entry):
    """None when the entry has the fields its verdict needs, else the reason.
    An unknown kind is rewritten to "other" in place."""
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
    if verdict == "guards":
        if not is_text(entry.get("caught_defect")):
            return _bad("caught_defect")
        if "product" in entry:  # where the defect goes; the confirming step needs it
            problem = _check_located(entry, "product", True)
            if problem:
                return problem
    elif verdict == "does-not-guard":
        if not is_text(entry.get("kind")):
            return _bad("kind")
        if entry["kind"] not in KINDS:
            entry["kind"] = "other"
        for field in ("surviving_defect", "why", "fix"):
            if not is_text(entry.get(field)):
                return _bad(field)
        if entry.get("confidence") not in CONFIDENCES:
            return _bad("confidence")
        problem = _check_located(entry, "evidence", False) or _check_located(entry, "product", True)
        if problem:
            return problem
    elif verdict == "untestable":
        if not is_text(entry.get("why")):
            return _bad("why")
        problem = _check_located(entry, "product", True)
        if problem:
            return problem
    elif not is_text(entry.get("why")):
        return _bad("why")
    if "note" in entry and not isinstance(entry["note"], str):
        return _bad("note")
    if "confirmation" in entry:
        confirmation = entry["confirmation"]
        if not isinstance(confirmation, dict) or confirmation.get("status") not in CONFIRM_STATUSES:
            return _bad("confirmation.status")
        for field in ("command", "note"):
            if field in confirmation and not isinstance(confirmation[field], str):
                return _bad("confirmation." + field)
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


def verify_run(run, root, product_roots, run_number=1):
    """Check every entry of one run against the repository.

    Returns (entries, dropped). A finding whose evidence is wrong stays in entries
    as "cannot-judge" and is also listed in dropped."""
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
        used = {"does-not-guard": ("evidence", "product"), "untestable": ("product",),
                "guards": ("product",) if "product" in item else ()}.get(item["verdict"], ())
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
        if item["verdict"] == "does-not-guard":
            evidence = item["evidence"]
            evidence_lines = read_lines(root, evidence.get("file", item["file"]))
            found = matches_line(evidence_lines, evidence["line"], evidence["text"]) if evidence_lines else None
            if found is None:
                problems.append("evidence가 그 줄에 없다")
            else:
                evidence["line"] = found
        if item["verdict"] in ("does-not-guard", "untestable") or (item["verdict"] == "guards" and "product" in item):
            product = item["product"]
            if is_test_code(product["file"], scope_files, product_roots):
                problems.append("product.file이 테스트 코드다")
            else:
                product_lines = read_lines(root, product["file"])
                found = matches_line(product_lines, product["line"], product["text"]) if product_lines else None
                if found is None:
                    problems.append("product가 그 줄에 없다")
                else:
                    product["line"] = found
        if problems:
            why = "근거 불일치: " + "; ".join(problems)
            drop(item, why)
            item = {"test": item["test"], "file": item["file"], "line": item["line"],
                    "verdict": "cannot-judge", "claim": item["claim"], "why": why}
        entries.append(item)
    return entries, dropped


# ---- merging -----------------------------------------------------------------

def _sort_key(item):
    return (item["file"], item.get("line", 0), item["test"])


VARIANT_FIELDS = ("note",)  # the other text fields differ only in wording between sessions


def _variants(agreeing_cast):
    """Fields whose text differs between the runs that gave the winning verdict:
    {field: [{"run": n, "text": ...}]}. Empty when the runs wrote the same thing."""
    variants = {}
    for field in VARIANT_FIELDS:
        texts = [(number, normalize(item[field])) for number, item in agreeing_cast
                 if isinstance(item.get(field), str) and normalize(item[field])]
        if len({text for _, text in texts}) > 1 or (texts and len(texts) < len(agreeing_cast)):
            variants[field] = [{"run": number, "text": text} for number, text in texts]
    return variants


def merge_runs(verified, min_agree):
    """Merge the verified entries of several runs into (tests, disputed)."""
    total = len(verified)
    votes = {}
    for number, entries in enumerate(verified, 1):
        for item in entries:
            votes.setdefault((item["file"], method_name(item["test"])), []).append((number, item))
    tests, disputed = [], []
    for cast in votes.values():
        counts = {verdict: len([1 for _, item in cast if item["verdict"] == verdict]) for verdict in VERDICTS}
        winners = [verdict for verdict in VERDICTS if counts[verdict] >= min_agree]
        # A confirmation that ran the test with the defect in place outranks the votes.
        decisive = [(number, item) for number, item in cast if item["verdict"] in ("does-not-guard", "guards")
                    and item.get("confirmation", {}).get("status") in ("confirmed", "refuted")]
        decisive.sort(key=lambda pair: pair[1]["verdict"] != "does-not-guard")  # a confirmed hole first
        if decisive:
            winners = [decisive[0][1]["verdict"]]
        if len(winners) != 1:
            first = cast[0][1]
            disputed.append({"file": first["file"], "test": first["test"], "line": first["line"],
                             "votes": [{"run": number, "verdict": item["verdict"]} for number, item in cast]})
            continue
        agreeing_cast = [(number, item) for number, item in cast if item["verdict"] == winners[0]]
        if decisive:
            decisive = [pair for pair in decisive if pair[1]["verdict"] == winners[0]]
            agreeing_cast = decisive + [pair for pair in agreeing_cast if pair not in decisive]
        agreeing = [item for _, item in agreeing_cast]
        chosen = dict(agreeing[0])
        chosen["agree"] = f"{len(agreeing)}/{total}"
        variants = _variants(agreeing_cast)
        if variants:
            chosen["variants"] = variants
        confirmations = [item["confirmation"] for item in agreeing if "confirmation" in item]
        if confirmations:
            chosen["confirmation"] = min(confirmations, key=lambda record: CONFIRM_ORDER.index(record["status"]))
        tests.append(chosen)
    return sorted(tests, key=_sort_key), sorted(disputed, key=_sort_key)


def find_missing(scope_files, root, judged, unread_files=()):
    """Test methods in scope.files with no verdict: (missing, unchecked_files)."""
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


def build_report(runs, root, min_agree, product_roots):
    verified, dropped = [], []
    for number, run in enumerate(runs, 1):
        entries, run_dropped = verify_run(run, root, product_roots, number)
        verified.append(entries)
        dropped.extend(run_dropped)
    merged, disputed = merge_runs(verified, min_agree)
    refuted = [item for item in merged if item.get("confirmation", {}).get("status") == "refuted"]
    tests = [item for item in merged if item not in refuted]

    scope_files = sorted({normalize_path(item) for run in runs for item in run["scope"]["files"]})
    unread = _merge_unread(runs)
    judged = {(item["file"], method_name(item["test"])) for item in tests + disputed + refuted}
    missing, unchecked = find_missing(scope_files, root, judged, {item["file"] for item in unread})

    confirm = any(run.get("mode") == "confirm" for run in runs) or any("confirmation" in item for item in merged)
    tests_in_scope = 0
    for relative in scope_files:
        lines = read_lines(root, relative)
        methods = find_test_methods("\n".join(lines), os.path.splitext(relative)[1]) if lines is not None else None
        tests_in_scope += len(methods or [])
    confirmations = {}
    for item in tests + refuted:
        status = item.get("confirmation", {}).get("status")
        if status:
            confirmations[status] = confirmations.get(status, 0) + 1
    summary = {"runs": len(runs), "min_agree": min_agree, "tests_in_scope": tests_in_scope,
               "judged": len(tests) + len(refuted) + len(disputed), "confirmations": confirmations}
    for verdict in VERDICTS:
        summary[verdict] = len([item for item in tests if item["verdict"] == verdict])
    summary["guards_with_note"] = len([item for item in tests if item["verdict"] == "guards"
                                       and (normalize(item.get("note", "")) or item.get("variants", {}).get("note"))])
    summary.update({"refuted": len(refuted), "disputed": len(disputed), "missing": len(missing),
                    "dropped": len(dropped)})
    return {
        "skill": "claim-mutation-judge",
        "mode": "confirm" if confirm else str(runs[0].get("mode") or "judge"),
        "profile": str(runs[0].get("profile") or ""),
        "scope": {"files": scope_files},
        "summary": summary,
        "tests": tests,
        "refuted": refuted,
        "disputed": disputed,
        "missing": missing,
        "dropped": dropped,
        "unread": unread,
        "unchecked_files": unchecked,
    }


# ---- output ------------------------------------------------------------------

CONFIRM_LABELS = {"confirmed": "확인됨", "refuted": "반증됨", "inconclusive": "확인 못 함", "not-run": "실행 안 함"}
# For a guards verdict "confirmed" means the test failed with the defect in place.
GUARD_CONFIRM_LABELS = {"confirmed": "실행으로 확인(실패함)", "inconclusive": "확인 못 함", "not-run": "실행 안 함"}


def summary_line(report):
    summary = report["summary"]
    return ("claim-mutation-judge: {guards} guards, {dng} does-not-guard, {untestable} untestable, {cannot} cannot-judge, "
            "{refuted} refuted, {disputed} disputed, {missing} missing, {dropped} dropped "
            "({runs} runs, min-agree {min_agree})").format(
                guards=summary["guards"], dng=summary["does-not-guard"], untestable=summary["untestable"],
                cannot=summary["cannot-judge"], refuted=summary["refuted"], disputed=summary["disputed"],
                missing=summary["missing"], dropped=summary["dropped"], runs=summary["runs"],
                min_agree=summary["min_agree"])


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


def _confirmation_lines(item):
    record = item.get("confirmation")
    if not record:
        return []
    detail = " — ".join(part for part in (
        _code(record["command"]) if record.get("command") else "", normalize(record.get("note", ""))) if part)
    return ["- 확인 기록: " + detail] if detail else []


def _confirmation_summary(summary):
    counts = summary.get("confirmations") or {}
    if not counts:
        return "하지 않음"
    return ", ".join(f"{CONFIRM_LABELS.get(status, status)} {number}" for status, number in sorted(counts.items()))


def _with_variants(item, field):
    """The text of a field; when runs that agreed on the verdict wrote different text, all of it, by run."""
    base = normalize(item.get(field, ""))
    other = item.get("variants", {}).get(field)
    if not other:
        return base
    return " ".join(f"[{entry['run']}회차] {entry['text']}" for entry in other)


def render_markdown(report):
    summary = report["summary"]
    by_verdict = {verdict: [item for item in report["tests"] if item["verdict"] == verdict] for verdict in VERDICTS}
    lines = [
        "# claim-mutation-judge 보고서",
        "",
        f"- 범위: 파일 {len(report['scope']['files'])}개, 테스트 메서드 {summary['tests_in_scope']}개 중 "
        f"{summary['judged']}개 판정, 프로필 `{report['profile'] or '없음'}`",
        f"- 판정 {summary['runs']}회, {summary['min_agree']}회 이상 일치한 판정만 씀 · 확인(결함을 넣어 실행): "
        + _confirmation_summary(summary),
        "- 지킴 {guards}{guard_notes} · 지키지 않음 {dng} · 테스트로 고칠 수 없음 {untestable} · 판단 못 함 {cannot} · 반증됨 {refuted} "
        "· 실행마다 다름 {disputed} · 판정 빠짐 {missing} · 버린 항목 {dropped}".format(
            guards=summary["guards"],
            guard_notes=f" (비고 있음 {summary['guards_with_note']})" if summary["guards_with_note"] else "",
            dng=summary["does-not-guard"], untestable=summary["untestable"],
            cannot=summary["cannot-judge"], refuted=summary["refuted"], disputed=summary["disputed"],
            missing=summary["missing"], dropped=summary["dropped"]),
        "",
        "이 보고서는 권고다. 모델이 코드를 읽고 낸 판정이며, 인용한 줄이 실제로 있는지만 확인했다. "
        "\"지킴\"은 모델이 그렇게 판단했다는 뜻이고, 테스트가 충분하다는 보증이 아니다."
        + (" \"확인\"은 에이전트가 결함을 넣어 돌려 봤다고 적은 것이다." if report["mode"] == "confirm" else ""),
        "",
    ]

    if by_verdict["does-not-guard"]:
        lines += ["## 지키지 않음", ""]
        for item in by_verdict["does-not-guard"]:
            status = item.get("confirmation", {}).get("status")
            evidence, product = item["evidence"], item["product"]
            lines += [
                f"### {item['test']}",
                "",
                f"- 위치: {_where(item)}",
                f"- 종류: `{item['kind']}` · 확신: `{item['confidence']}` · 일치: {item['agree']} "
                f"· 확인: {CONFIRM_LABELS.get(status, '하지 않음')}",
                f"- 테스트가 말하는 것: {normalize(item['claim'])}",
                f"- 단언: `{evidence.get('file', item['file'])}:{evidence['line']}` {_code(evidence['text'])}",
                f"- 통과하게 되는 결함: `{product['file']}:{product['line']}` {_code(product['text'])} "
                f"— {normalize(item['surviving_defect'])}",
                f"- 이유: {normalize(item['why'])}",
                f"- 고치는 방법: {normalize(item['fix'])}",
            ] + _confirmation_lines(item) + [""]

    if by_verdict["untestable"]:
        lines += ["## 테스트로 고칠 수 없는 것", ""]
        for item in by_verdict["untestable"]:
            product = item["product"]
            lines += [
                f"### {item['test']}",
                "",
                f"- 위치: {_where(item)} · 일치: {item['agree']}",
                f"- 테스트가 말하는 것: {normalize(item['claim'])}",
                f"- 제품 코드: `{product['file']}:{product['line']}` {_code(product['text'])}",
                f"- 이유: {normalize(item['why'])}",
                "",
            ]

    if by_verdict["cannot-judge"]:
        lines += ["## 판단 못 함", ""]
        lines += _table(["테스트", "위치", "이유"],
                        [[item["test"], _where(item), item["why"]] for item in by_verdict["cannot-judge"]])

    if report["disputed"]:
        lines += ["## 실행마다 판정이 다른 것", ""]
        lines += _table(["테스트", "위치", "실행별 판정"], [
            [item["test"], _where(item), ", ".join(f"{vote['run']}: {vote['verdict']}" for vote in item["votes"])]
            for item in report["disputed"]])

    if report["missing"]:
        lines += ["## 판정이 빠진 테스트", ""]
        lines += _table(["테스트 메서드", "위치"], [[item["test"], _where(item)] for item in report["missing"]])

    if report["refuted"]:
        lines += ["## 반증된 지적", ""]
        lines += _table(["테스트", "위치", "넣은 결함", "기록"], [
            [item["test"], _where(item) + (" (지킴으로 판정)" if item["verdict"] == "guards" else ""),
             item.get("surviving_defect") or item.get("caught_defect", ""), item["confirmation"].get("note", "")]
            for item in report["refuted"]])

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
        lines += _table(["테스트", "위치", "잡는 결함", "실행 확인", "비고"], [
            [item["test"], _where(item), normalize(item["caught_defect"]),
             GUARD_CONFIRM_LABELS.get(item.get("confirmation", {}).get("status"), "하지 않음"),
             _with_variants(item, "note")]
            for item in by_verdict["guards"]])

    return "\n".join(lines).rstrip("\n") + "\n"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="judge_report", description="Check and merge claim-mutation-judge run results and write the report.")
    parser.add_argument("runs", nargs="+", help="run result files (JSON, or text with one ```json block)")
    parser.add_argument("--root", default=".", help="repository the runs judged (default: current folder)")
    parser.add_argument("--min-agree", type=int, help="runs that must give the same verdict (default: all)")
    parser.add_argument("--out-json", help="write the merged JSON here")
    parser.add_argument("--out-md", help="write the Markdown report here")
    parser.add_argument("--format", choices=["json", "markdown"], help="print this to stdout")
    parser.add_argument("--product-root", action="append", default=[],
                        help="folder (relative to --root) that holds product code; repeatable")
    parser.add_argument("--allow-empty", action="store_true", help="exit 0 even when no test was judged")
    args = parser.parse_args(argv)

    min_agree = len(args.runs) if args.min_agree is None else args.min_agree
    if not 1 <= min_agree <= len(args.runs):
        print(f"judge_report: --min-agree는 1 이상 {len(args.runs)} 이하여야 한다 (받은 값 {min_agree})", file=sys.stderr)
        return 2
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

    report = build_report(runs, args.root, min_agree, args.product_root)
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
    judged = summary["guards"] + summary["does-not-guard"] + summary["untestable"] + summary["refuted"]
    if judged == 0 and not args.allow_empty:
        print("judge_report: 판정된 테스트가 0개다. 판정하지 않은 것은 통과가 아니다 (--allow-empty로 허용)",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
