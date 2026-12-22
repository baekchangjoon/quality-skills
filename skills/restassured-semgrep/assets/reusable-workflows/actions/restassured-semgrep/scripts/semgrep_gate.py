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
  SARIF reflects --scope, --exclude-rule, --error-level (gate-based), and includes
  ra-nosemgrep-without-reason findings so it matches the gate summary.
--on-parse-error MODE: warn (default, warn on stderr and list unscanned files in job summary) or
  fail (exit 2 when Semgrep reports parse errors, timeouts, or skipped target files).
--on-conditional-rethrow MODE: warn (default, report ra-conditional-assertion-rethrow as warn) or
  fail (always show ra-conditional-assertion-rethrow and exit 2 if found).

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
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.normpath(os.path.join(HERE, "..", "rules", "restassured.yml"))
MAX_ARG_BYTES = 65536
MAX_BATCH_FILES = 200
SWALLOWED_ASSERT_RULE = "ra-swallowed-assertion-error"
SWALLOWED_ASSERT_MSG = "단언 실패(AssertionError)를 catch해 테스트가 실패할 수 없습니다."
CONDITIONAL_RETHROW_RULE = "ra-conditional-assertion-rethrow"
CONDITIONAL_RETHROW_MSG = (
    "AssertionError catch 안에 조건부 throw만 있어 일부 경로에서 단언 실패가 삼켜질 수 있습니다."
)
NOSEMGREP_RULE = "ra-nosemgrep-without-reason"
RA_IMPORT = re.compile(r"\bio\.restassured\b")
NOSEMGREP = re.compile(r"nosemgrep")
NOSEMGREP_OK = re.compile(r"nosemgrep\s*:\s*[\w.-]+(?:\s*,\s*[\w.-]+)*\s*--\s*\S")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
HELPER_MARKER = re.compile(r"^([ \t]*)# assert-helpers:.*$", re.M)
JAVA_NAME = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")
RULE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
RULE_ID_LINE = re.compile(r"^\s*-\s*id\s*:\s*['\"]?([A-Za-z0-9_.-]+)['\"]?\s*(?:#.*)?$")


def git(*args):
    result = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        raise SystemExit(2)
    return result.stdout


def changed_files(base):
    """Return [(new_path, old_path_or_None), ...] for added, modified, or renamed Java files."""
    out = git("diff", "-M", "--name-status", "-z", "--diff-filter=AMR", f"{base}...HEAD", "--", "*.java")
    tokens = out.split("\0")
    entries = []
    idx = 0
    while idx < len(tokens):
        status = tokens[idx]
        idx += 1
        if not status:
            continue
        if status.startswith("R"):
            if idx + 1 >= len(tokens):
                break
            old_path, new_path = tokens[idx], tokens[idx + 1]
            idx += 2
            entries.append((new_path, old_path))
        else:
            if idx >= len(tokens):
                break
            entries.append((tokens[idx], None))
            idx += 1
    return entries


def added_lines(base, path, old_path=None):
    lines = set()
    diff_paths = [old_path, path] if old_path else [path]
    for row in git("diff", "-M", "-U0", f"{base}...HEAD", "--", *diff_paths).splitlines():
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


def _norm_rel(path, unquote=False):
    raw = urllib.parse.unquote(path) if unquote else path
    if os.path.isabs(raw):
        raw = os.path.relpath(raw)
    return os.path.normpath(raw).replace(os.sep, "/")


def _iter_java_tokens(text, start_pos=0):
    """Yield (kind, value) tokens from Java source, skipping comments and literals."""
    n = len(text)
    i = start_pos
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "/":
                nl = text.find("\n", i + 2)
                i = n if nl == -1 else nl + 1
                continue
            if nxt == "*":
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
        if ch == '"':
            if text[i:i + 3] == '"""':
                i += 3
                while i < n:
                    if text[i] == "\\":
                        i += 2
                    elif text[i:i + 3] == '"""':
                        i += 3
                        break
                    else:
                        i += 1
            else:
                i += 1
                while i < n:
                    if text[i] == "\\":
                        i += 2
                    elif text[i] == '"':
                        i += 1
                        break
                    else:
                        i += 1
            yield ("LIT", '"')
            continue
        if ch == "'":
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                elif text[i] == "'":
                    i += 1
                    break
                else:
                    i += 1
            yield ("LIT", "'")
            continue
        if ch == "-" and i + 1 < n and text[i + 1] == ">":
            yield ("OP", "->")
            i += 2
            continue
        if ch.isalpha() or ch in ("_", "$"):
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in ("_", "$")):
                j += 1
            yield ("WORD", text[i:j])
            i = j
            continue
        yield ("PUNCT", ch)
        i += 1


JAVA_KEYWORDS = frozenset({
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "false", "final", "finally", "float", "for", "goto", "if",
    "implements", "import", "instanceof", "int", "interface", "long", "native",
    "new", "null", "package", "private", "protected", "public", "return",
    "short", "static", "strictfp", "super", "switch", "synchronized", "this",
    "throw", "throws", "transient", "true", "try", "void", "volatile", "while",
})


def _slice_from_location(source, start_line, start_col=1, start_offset=None):
    """Return text slice starting at Semgrep's (offset | line, col) byte location."""
    if isinstance(source, (bytes, bytearray)):
        if start_offset is not None and 0 <= start_offset <= len(source):
            return source[start_offset:].decode("utf-8", errors="replace")
        lines = source.splitlines(keepends=True)
        if start_line < 1 or start_line > len(lines):
            return None
        pos = sum(len(lines[k]) for k in range(start_line - 1))
        if start_col and start_col > 1:
            pos += min(start_col - 1, len(lines[start_line - 1]))
        return source[pos:].decode("utf-8", errors="replace")
    lines = source.splitlines(keepends=True)
    if start_line < 1 or start_line > len(lines):
        return None
    line_str = lines[start_line - 1]
    pos = sum(len(lines[k]) for k in range(start_line - 1))
    if start_col and start_col > 1:
        prefix_bytes = line_str.encode("utf-8")[:start_col - 1]
        pos += len(prefix_bytes.decode("utf-8", errors="ignore"))
    return source[pos:]


def _skip_balanced(tokens, open_tok, close_tok):
    """Consume tokens starting just AFTER open_tok until its matching close_tok."""
    depth = 1
    for _, val in tokens:
        if val == open_tok:
            depth += 1
        elif val == close_tok:
            depth -= 1
            if depth == 0:
                return True
    return False


def _collect_balanced_body(tokens):
    """Collect tokens inside a balanced `{ ... }` starting just AFTER `{`."""
    body = []
    depth = 1
    for tok in tokens:
        val = tok[1]
        if val == "{":
            depth += 1
            body.append(tok)
        elif val == "}":
            depth -= 1
            if depth == 0:
                return body
            body.append(tok)
        else:
            body.append(tok)
    return None


def _read_catch_header(tokens):
    """After `catch`, read `( ... )` and return WORD tokens in the header, or None."""
    try:
        _, tv = next(tokens)
    except StopIteration:
        return None
    if tv != "(":
        return None
    paren = 1
    words = []
    while paren > 0:
        try:
            tk, tv = next(tokens)
        except StopIteration:
            return None
        if tv == "(":
            paren += 1
        elif tv == ")":
            paren -= 1
        elif tk == "WORD":
            words.append(tv)
    return words


def _is_anonymous_class_brace(body, brace_idx):
    """Return True if `{` at brace_idx opens an anonymous class `new Type<..>(..) {`."""
    if brace_idx < 2 or body[brace_idx - 1] != ("PUNCT", ")"):
        return False
    paren = 1
    j = brace_idx - 2
    while j >= 0 and paren > 0:
        val = body[j][1]
        if val == ")":
            paren += 1
        elif val == "(":
            paren -= 1
        j -= 1
    if paren != 0:
        return False
    saw_type_token = False
    while j >= 0:
        kind, val = body[j]
        if val == ">":
            angle = 1
            j -= 1
            while j >= 0 and angle > 0:
                v = body[j][1]
                if v == ">":
                    angle += 1
                elif v == "<":
                    angle -= 1
                j -= 1
            if angle != 0:
                return False
            continue
        if kind == "WORD" and val == "new":
            return saw_type_token
        if kind == "WORD" or val in (".", "@"):
            if kind == "WORD" and val in JAVA_KEYWORDS:
                return False
            saw_type_token = True
            j -= 1
            continue
        return False
    return False


def _is_record_decl(body, i):
    """Return True if `record` at index i starts a local Java record declaration."""
    if i > 0 and body[i - 1] == ("PUNCT", "."):
        return False
    n = len(body)
    if i + 1 >= n:
        return False
    nk, nv = body[i + 1]
    if nk != "WORD" or nv in JAVA_KEYWORDS:
        return False
    j = i + 2
    if j < n and body[j] == ("PUNCT", "<"):
        angle = 1
        j += 1
        while j < n and angle > 0:
            v = body[j][1]
            if v == "<":
                angle += 1
            elif v == ">":
                angle -= 1
            j += 1
        if angle != 0:
            return False
    return j < n and body[j] == ("PUNCT", "(")


def _scan_body_flow(body):
    """Scan a balanced Java block body and return (has_throw, has_early_exit, last_top_stmt_kw)."""
    depth = 0
    paren_depth = 0
    ignored_scope_depths = []  # list of (brace_depth, is_type_decl)
    switch_label_ctx = None    # (depth, paren_depth) when inside `case`/`default` label
    pending_type_decl = None   # (depth, paren_depth) after local class/interface/enum/record
    last_arrow_was_lambda = False
    has_throw = False
    has_early_exit = False
    at_top_stmt_start = True
    last_top_stmt_kw = None

    n = len(body)
    for i, (kind, val) in enumerate(body):
        if ignored_scope_depths:
            if val == "{":
                depth += 1
            elif val == "}":
                depth -= 1
                if depth == ignored_scope_depths[-1][0]:
                    _, was_type_decl = ignored_scope_depths.pop()
                    if was_type_decl and not ignored_scope_depths and depth == 0 and paren_depth == 0:
                        at_top_stmt_start = True
            continue

        is_lambda_block = last_arrow_was_lambda and val == "{"
        last_arrow_was_lambda = False

        if val == "{":
            if depth == 0 and paren_depth == 0 and at_top_stmt_start:
                last_top_stmt_kw = None
                at_top_stmt_start = False
            is_type_decl = (pending_type_decl == (depth, paren_depth))
            if is_type_decl:
                pending_type_decl = None
            if switch_label_ctx == (depth, paren_depth):
                switch_label_ctx = None
            is_anon_class = (
                not is_lambda_block
                and not is_type_decl
                and _is_anonymous_class_brace(body, i)
            )
            if is_lambda_block or is_type_decl or is_anon_class:
                ignored_scope_depths.append((depth, is_type_decl))
            depth += 1
            continue
        if val == "}":
            depth -= 1
            if depth < 0:
                break
            if pending_type_decl is not None and pending_type_decl[0] > depth:
                pending_type_decl = None
            if switch_label_ctx is not None and switch_label_ctx[0] > depth:
                switch_label_ctx = None
            if depth == 0 and paren_depth == 0:
                at_top_stmt_start = True
            continue
        if val == ";":
            if pending_type_decl == (depth, paren_depth):
                pending_type_decl = None
            if switch_label_ctx == (depth, paren_depth):
                switch_label_ctx = None
            if depth == 0 and paren_depth == 0:
                at_top_stmt_start = True
            continue
        if val == ":" and switch_label_ctx == (depth, paren_depth):
            switch_label_ctx = None
            continue
        if kind == "OP" and val == "->":
            if switch_label_ctx == (depth, paren_depth):
                switch_label_ctx = None
            else:
                last_arrow_was_lambda = True
            continue

        if depth == 0 and paren_depth == 0 and at_top_stmt_start:
            last_top_stmt_kw = val if kind == "WORD" else None
            at_top_stmt_start = False

        if val == "(":
            paren_depth += 1
            continue
        if val == ")":
            if paren_depth > 0:
                paren_depth -= 1
            continue

        if kind == "WORD":
            prev_is_dot = (i > 0 and body[i - 1] == ("PUNCT", "."))
            if val == "throw" and not prev_is_dot:
                has_throw = True
            elif val in ("return", "break", "continue") and not prev_is_dot:
                has_early_exit = True
            elif val in ("case", "default") and not prev_is_dot:
                switch_label_ctx = (depth, paren_depth)
            elif val in ("class", "interface", "enum") and not prev_is_dot:
                if i + 1 < n and body[i + 1][0] == "WORD" and body[i + 1][1] not in JAVA_KEYWORDS:
                    pending_type_decl = (depth, paren_depth)
            elif val == "record" and _is_record_decl(body, i):
                pending_type_decl = (depth, paren_depth)

    return has_throw, has_early_exit, last_top_stmt_kw


def _classify_catch_body(body):
    has_throw, has_early_exit, last_top_stmt_kw = _scan_body_flow(body)
    if not has_throw:
        return "swallowed"
    if last_top_stmt_kw == "throw" and not has_early_exit:
        return "unconditional"
    return "conditional"


def _apply_finally_verdict(verdict, tokens, next_tok=None):
    """If a `finally { ... }` block follows and exits via return/break/continue, downgrade verdict."""
    if verdict == "swallowed":
        return "swallowed"
    tok = next_tok
    if tok is None:
        try:
            tok = next(tokens)
        except StopIteration:
            return verdict
    # When called after a single catch (multi-catch regex), skip any sibling catch clauses first.
    while tok == ("WORD", "catch"):
        if _read_catch_header(tokens) is None:
            return "swallowed"
        try:
            _, tv = next(tokens)
        except StopIteration:
            return "swallowed"
        if tv != "{" or not _skip_balanced(tokens, "{", "}"):
            return "swallowed"
        try:
            tok = next(tokens)
        except StopIteration:
            return verdict
    if tok != ("WORD", "finally"):
        return verdict
    try:
        _, tv = next(tokens)
    except StopIteration:
        return "swallowed"
    if tv != "{":
        return "swallowed"
    finally_body = _collect_balanced_body(tokens)
    if finally_body is None:
        return "swallowed"
    _, has_early_exit, last_top_stmt_kw = _scan_body_flow(finally_body)
    if last_top_stmt_kw in ("return", "break", "continue"):
        return "swallowed"
    if has_early_exit and verdict == "unconditional":
        return "conditional"
    return verdict


def classify_assertion_catch(source, start_line, start_col=1, start_offset=None):
    """Classify the AssertionError/AssertionFailedError catch starting at (start_line, start_col/offset).

    Returns:
      'swallowed'     - no real throw statement in the catch body (or unparseable, fail-closed)
      'unconditional' - catch body ends with a top-level throw and has no early return/break/continue
      'conditional'   - catch body has a throw, but on a conditional path or after an early exit
    """
    snippet = _slice_from_location(source, start_line, start_col=start_col, start_offset=start_offset)
    if not snippet:
        return "swallowed"
    tokens = _iter_java_tokens(snippet, 0)
    first_kw = None
    for kind, val in tokens:
        if kind == "WORD" and val in ("try", "catch"):
            first_kw = val
            break
    if first_kw is None:
        return "swallowed"

    if first_kw == "catch":
        header_words = _read_catch_header(tokens)
        if not header_words or not any(w in ("AssertionError", "AssertionFailedError") for w in header_words):
            return "swallowed"
        try:
            _, tv = next(tokens)
        except StopIteration:
            return "swallowed"
        if tv != "{":
            return "swallowed"
        body = _collect_balanced_body(tokens)
        if body is None:
            return "swallowed"
        return _apply_finally_verdict(_classify_catch_body(body), tokens)

    # first_kw == "try": skip optional try-with-resources `(...)` and the `try { ... }` body,
    # then inspect ONLY the catch clauses attached to this try statement.
    try:
        _, tv = next(tokens)
    except StopIteration:
        return "swallowed"
    if tv == "(":
        if not _skip_balanced(tokens, "(", ")"):
            return "swallowed"
        try:
            _, tv = next(tokens)
        except StopIteration:
            return "swallowed"
    if tv != "{":
        return "swallowed"
    if not _skip_balanced(tokens, "{", "}"):
        return "swallowed"

    verdicts = []
    trailing_tok = None
    for kind, val in tokens:
        if kind != "WORD" or val != "catch":
            trailing_tok = (kind, val)
            break
        header_words = _read_catch_header(tokens)
        if header_words is None:
            return "swallowed"
        try:
            _, tv = next(tokens)
        except StopIteration:
            return "swallowed"
        if tv != "{":
            return "swallowed"
        if any(w in ("AssertionError", "AssertionFailedError") for w in header_words):
            body = _collect_balanced_body(tokens)
            if body is None:
                return "swallowed"
            verdicts.append(_classify_catch_body(body))
        else:
            if not _skip_balanced(tokens, "{", "}"):
                return "swallowed"

    if not verdicts:
        return "swallowed"
    if "swallowed" in verdicts:
        return "swallowed"
    verdict = "conditional" if "conditional" in verdicts else "unconditional"
    return _apply_finally_verdict(verdict, tokens, next_tok=trailing_tok)


def filter_sarif(sarif_path, excluded_rules, error_level, block_rules,
                 scope_lines=None, extra_findings=(), reclassifications=None,
                 force_error_rules=frozenset()):
    if not sarif_path or not os.path.exists(sarif_path):
        return
    has_scope = any(v is not None for v in (scope_lines or {}).values())
    if (not excluded_rules and error_level != "error" and not has_scope
            and not extra_findings and not reclassifications and not force_error_rules):
        return
    norm_scope = {_norm_rel(k): v for k, v in (scope_lines or {}).items()}
    reclass = reclassifications or {}
    tmp_path = None
    try:
        with open(sarif_path, encoding="utf-8") as handle:
            data = json.load(handle)
        runs = data.get("runs", [])
        reclass_descriptors = {
            CONDITIONAL_RETHROW_RULE: (
                CONDITIONAL_RETHROW_MSG,
                "error" if CONDITIONAL_RETHROW_RULE in force_error_rules else "warning",
            ),
            SWALLOWED_ASSERT_RULE: (SWALLOWED_ASSERT_MSG, "error"),
        }
        for run in runs:
            driver = run.setdefault("tool", {}).setdefault("driver", {})
            rules = driver.setdefault("rules", [])
            short_to_full_id = {}
            for r in rules:
                rid = r.get("id", "")
                if rid:
                    short_to_full_id[rid.rsplit(".", 1)[-1]] = rid
            kept = []
            reclassified_kept = set()
            for res in run.get("results", []):
                short_id = res.get("ruleId", "").rsplit(".", 1)[-1]
                locs = res.get("locations", [])
                uri_norm = ""
                start = None
                start_col = None
                end = None
                if locs:
                    phys = locs[0].get("physicalLocation", {})
                    uri = phys.get("artifactLocation", {}).get("uri", "")
                    uri_norm = _norm_rel(uri, unquote=True)
                    region = phys.get("region", {})
                    start = region.get("startLine")
                    start_col = region.get("startColumn")
                    end = region.get("endLine", start)
                rkey = (uri_norm, start, start_col, short_id)
                if rkey not in reclass and start_col is not None:
                    rkey = (uri_norm, start, None, short_id)
                was_reclassified = False
                if rkey in reclass:
                    target_rule = reclass[rkey]
                    if target_rule is None:
                        continue
                    short_id = target_rule
                    res["ruleId"] = short_to_full_id.get(target_rule, target_rule)
                    was_reclassified = True
                    if target_rule == CONDITIONAL_RETHROW_RULE:
                        res["message"] = {"text": CONDITIONAL_RETHROW_MSG}
                        res["level"] = "error" if target_rule in force_error_rules else "warning"
                    elif target_rule == SWALLOWED_ASSERT_RULE:
                        res["message"] = {"text": SWALLOWED_ASSERT_MSG}
                        res["level"] = "error"
                if short_id in excluded_rules:
                    continue
                if error_level == "error" and short_id not in block_rules:
                    continue
                if has_scope and start is not None:
                    added = norm_scope.get(uri_norm)
                    if added is not None and not added.intersection(range(start, end + 1)):
                        continue
                if short_id in force_error_rules:
                    res["level"] = "error"
                if was_reclassified:
                    reclassified_kept.add(short_id)
                kept.append(res)
            for short_id in sorted(reclassified_kept):
                if short_id not in short_to_full_id and short_id in reclass_descriptors:
                    desc_text, desc_level = reclass_descriptors[short_id]
                    rules.append({
                        "id": short_id,
                        "name": short_id,
                        "shortDescription": {"text": desc_text},
                        "defaultConfiguration": {"level": desc_level},
                    })
                    short_to_full_id[short_id] = short_id
            run["results"] = kept
        if extra_findings and runs:
            run0 = runs[0]
            driver = run0.setdefault("tool", {}).setdefault("driver", {})
            rules = driver.setdefault("rules", [])
            rule_ids = {r.get("id", "").rsplit(".", 1)[-1] for r in rules}
            if NOSEMGREP_RULE not in rule_ids:
                rules.append({
                    "id": NOSEMGREP_RULE,
                    "name": NOSEMGREP_RULE,
                    "shortDescription": {"text": "nosemgrep without rule id and reason"},
                    "defaultConfiguration": {"level": "error"},
                })
            for f in extra_findings:
                run0.setdefault("results", []).append({
                    "ruleId": f["rule"],
                    "level": "error" if f["level"] == "block" else "warning",
                    "message": {"text": f["message"]},
                    "locations": [{
                        "physicalLocation": {
                            "artifactLocation": {"uri": f["file"]},
                            "region": {"startLine": f["line"], "endLine": f["end_line"]},
                        }
                    }],
                })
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
        sys.stderr.write(f"semgrep gate: failed to filter SARIF {escape(sarif_path)}: {escape(str(exc))}\n")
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


def _chunk_files(files, max_arg_bytes=MAX_ARG_BYTES, max_batch_files=MAX_BATCH_FILES):
    chunks = []
    batch = []
    size = 0
    for path in files:
        plen = len(path.encode("utf-8")) + 1
        if batch and (size + plen > max_arg_bytes or len(batch) >= max_batch_files):
            chunks.append(batch)
            batch = []
            size = 0
        batch.append(path)
        size += plen
    if batch:
        chunks.append(batch)
    return chunks


def _extract_parse_warnings(data):
    warnings = []
    seen = set()
    for err in data.get("errors", []):
        level = err.get("level", "")
        if level == "error":
            sys.stderr.write(f"semgrep error: {escape(err.get('message', err))}\n")
            raise SystemExit(2)
        path = err.get("path")
        if not path:
            spans = err.get("spans") or []
            if spans and isinstance(spans[0], dict):
                path = spans[0].get("file", "")
        path = _norm_rel(path) if path else "<unknown>"
        raw_type = err.get("type")
        if isinstance(raw_type, list) and raw_type:
            kind = str(raw_type[0])
        else:
            kind = str(raw_type or level or "warning")
        msg = " ".join(str(err.get("message", kind)).split())
        key = (path, msg)
        if key not in seen:
            seen.add(key)
            warnings.append({"file": path, "type": str(kind), "message": msg})
    for skip in data.get("paths", {}).get("skipped", []) or []:
        if not isinstance(skip, dict):
            continue
        reason = str(skip.get("reason", ""))
        if reason in ("", "excluded_by_config"):
            continue
        path = _norm_rel(skip.get("path", "")) if skip.get("path") else "<unknown>"
        msg = skip.get("details") or reason
        key = (path, msg)
        if key not in seen:
            seen.add(key)
            warnings.append({"file": path, "type": reason, "message": str(msg)})
    return warnings


def _merge_sarif_files(chunk_paths, dest_path):
    merged = None
    tmp_path = None
    try:
        for path in chunk_paths:
            if not os.path.exists(path):
                continue
            with open(path, encoding="utf-8") as handle:
                part = json.load(handle)
            if merged is None:
                merged = part
                continue
            if not part.get("runs"):
                continue
            if not merged.get("runs"):
                merged["runs"] = part["runs"]
                continue
            dst_run = merged["runs"][0]
            src_run = part["runs"][0]
            dst_rules = dst_run.setdefault("tool", {}).setdefault("driver", {}).setdefault("rules", [])
            seen_ids = {r.get("id") for r in dst_rules}
            for r in src_run.get("tool", {}).get("driver", {}).get("rules", []):
                if r.get("id") not in seen_ids:
                    dst_rules.append(r)
                    seen_ids.add(r.get("id"))
            dst_run.setdefault("results", []).extend(src_run.get("results", []))
        if merged is not None:
            sarif_dir = os.path.dirname(os.path.abspath(dest_path))
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=sarif_dir, delete=False, prefix=".sarif-merge-"
            ) as tmp:
                tmp_path = tmp.name
                json.dump(merged, tmp, ensure_ascii=False)
            os.replace(tmp_path, dest_path)
    except (OSError, json.JSONDecodeError, TypeError, KeyError, AttributeError) as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        sys.stderr.write(f"semgrep gate: failed to merge SARIF {escape(dest_path)}: {escape(str(exc))}\n")
        raise SystemExit(2)


def run_semgrep(semgrep, config, files, sarif, max_arg_bytes=MAX_ARG_BYTES):
    chunks = _chunk_files(files, max_arg_bytes=max_arg_bytes)
    all_results = []
    all_warnings = []
    seen_warnings = set()
    chunk_sarifs = []
    sarif_tmp_dir = None
    if sarif and len(chunks) > 1:
        sarif_tmp_dir = tempfile.mkdtemp(prefix="ra-sarif-")
        atexit.register(shutil.rmtree, sarif_tmp_dir, True)
    for idx, chunk in enumerate(chunks):
        cmd = [semgrep, "scan", "--config", config, "--metrics=off", "--disable-version-check",
               "--quiet", "--json"]
        if sarif:
            chunk_sarif = sarif if len(chunks) == 1 else os.path.join(sarif_tmp_dir, f"chunk-{idx}.sarif")
            cmd.append(f"--sarif-output={chunk_sarif}")
            chunk_sarifs.append(chunk_sarif)
        cmd.append("--")
        cmd.extend(chunk)
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        if result.returncode not in (0, 1):
            sys.stderr.write(result.stderr)
            raise SystemExit(2)
        data = json.loads(result.stdout or "{}")
        for w in _extract_parse_warnings(data):
            key = (w["file"], w["message"])
            if key not in seen_warnings:
                seen_warnings.add(key)
                all_warnings.append(w)
        all_results.extend(data.get("results", []))
    if sarif and len(chunks) > 1:
        _merge_sarif_files(chunk_sarifs, sarif)
    return all_results, all_warnings


def collect(args):
    excluded = parse_excluded_rules(args.exclude_rule, args.config)
    targets = load_targets(args.targets)
    config = config_with_helpers(args.config, args.assert_helpers)
    if args.files or args.all:
        if args.files:
            candidates = list(args.files)
        else:
            candidates = [p for p in git("ls-files", "-z", "--", "*.java").split("\0") if p]
        if args.all:
            known = {os.path.normpath(c) for c in candidates}
            candidates += sorted(t for t in targets if t not in known and os.path.exists(t))
        files = [f for f in candidates if is_target(f, targets)]
        scope_lines = {f: None for f in files}
    else:
        changed = [(new, old) for new, old in changed_files(args.base)
                   if os.path.exists(new) and is_target(new, targets)]
        files = [new for new, _ in changed]
        scope_lines = {new: (added_lines(args.base, new, old) if args.scope == "lines" else None)
                       for new, old in changed}
    findings = []
    hidden_warnings = 0
    parse_warnings = []
    if not files:
        return files, findings, excluded, hidden_warnings, parse_warnings
    block_rules = set()
    force_error_rules = (
        {CONDITIONAL_RETHROW_RULE} if args.on_conditional_rethrow == "fail" else frozenset()
    )
    source_cache = {}
    reclassifications = {}
    raw_results, parse_warnings = run_semgrep(args.semgrep, config, files, args.sarif)
    for item in raw_results:
        meta = item.get("extra", {}).get("metadata", {})
        orig_rule = item["check_id"].rsplit(".", 1)[-1]
        rule = orig_rule
        is_block = meta.get("gate") == "block"
        msg = " ".join(item.get("extra", {}).get("message", "").split())
        path = os.path.relpath(item["path"]) if os.path.isabs(item["path"]) else item["path"]
        start, end = item["start"]["line"], item["end"]["line"]
        start_col = item["start"].get("col")
        start_offset = item["start"].get("offset")
        if orig_rule in (SWALLOWED_ASSERT_RULE, CONDITIONAL_RETHROW_RULE):
            if path not in source_cache:
                try:
                    with open(path, "rb") as handle:
                        source_cache[path] = handle.read()
                except OSError:
                    source_cache[path] = b""
            verdict = classify_assertion_catch(
                source_cache[path], start, start_col=start_col or 1, start_offset=start_offset
            )
            rkey = (_norm_rel(path), start, start_col, orig_rule)
            if verdict == "unconditional":
                reclassifications[rkey] = None
                continue
            if verdict == "conditional":
                if orig_rule != CONDITIONAL_RETHROW_RULE:
                    reclassifications[rkey] = CONDITIONAL_RETHROW_RULE
                rule = CONDITIONAL_RETHROW_RULE
                is_block = False
                msg = CONDITIONAL_RETHROW_MSG
            else:
                if orig_rule != SWALLOWED_ASSERT_RULE:
                    reclassifications[rkey] = SWALLOWED_ASSERT_RULE
                    msg = SWALLOWED_ASSERT_MSG
                rule = SWALLOWED_ASSERT_RULE
                is_block = True
        force_show = rule in force_error_rules
        if is_block or force_show:
            block_rules.add(rule)
        if rule in excluded:
            continue
        added = scope_lines.get(path)
        if added is not None and not added.intersection(range(start, end + 1)):
            continue
        if args.error_level == "error" and not is_block and not force_show:
            hidden_warnings += 1
            continue
        findings.append({
            "rule": rule,
            "level": "block" if is_block else "warn",
            "smell": meta.get("smell", ""),
            "file": path,
            "line": start,
            "end_line": end,
            "message": msg,
        })
    # A suppression must say which rule and why.
    nosemgrep_findings = []
    if NOSEMGREP_RULE not in excluded:
        for path in files:
            added = scope_lines.get(path)
            with open(path, encoding="utf-8", errors="replace") as handle:
                for number, text in enumerate(handle, start=1):
                    if added is not None and number not in added:
                        continue
                    if NOSEMGREP.search(text) and not NOSEMGREP_OK.search(text):
                        nosemgrep_findings.append({
                            "rule": NOSEMGREP_RULE, "level": "block", "smell": "",
                            "file": path, "line": number, "end_line": number,
                            "message": "nosemgrep에는 규칙 id와 이유를 적으세요: // nosemgrep: ra-xxx -- 이유",
                        })
        findings.extend(nosemgrep_findings)
    if args.sarif:
        filter_sarif(args.sarif, excluded, args.error_level, block_rules,
                     scope_lines=scope_lines, extra_findings=nosemgrep_findings,
                     reclassifications=reclassifications,
                     force_error_rules=force_error_rules)
    findings.sort(key=lambda f: (f["file"], f["line"], f["rule"]))
    return files, findings, excluded, hidden_warnings, parse_warnings


def escape(text):
    return str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_prop(text):
    return escape(text).replace(":", "%3A").replace(",", "%2C")


def md_code(text):
    cleaned = str(text).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    ticks = "`"
    while ticks in cleaned:
        ticks += "`"
    pad = " " if cleaned.startswith("`") or cleaned.endswith("`") else ""
    return f"{ticks}{pad}{cleaned}{pad}{ticks}"


def report(files, findings, fmt, excluded=frozenset(), hidden_warnings=0,
           error_level="warn", parse_warnings=(), on_conditional_rethrow="warn"):
    blocking = [f for f in findings if f["level"] == "block"]
    unscanned_files = sorted({w["file"] for w in parse_warnings})
    extras = []
    if error_level == "error":
        extras.append(f"{hidden_warnings} warnings hidden (--error-level error)")
    if excluded:
        extras.append(f"excluded: {', '.join(sorted(excluded))}")
    if unscanned_files:
        extras.append(f"{len(unscanned_files)} unscanned files")
    suffix = f" ({'; '.join(extras)})" if extras else ""
    for w in parse_warnings:
        sys.stderr.write(
            f"semgrep warning ({escape(w['type'])}): {escape(w['file'])}: {escape(w['message'])}\n"
        )
    if fmt == "json":
        payload = {"files": files, "findings": findings, "blocking": len(blocking)}
        if parse_warnings:
            payload["unscanned"] = list(parse_warnings)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if extras:
            print(f"semgrep gate: {len(files)} files, {len(blocking)} blocking, "
                  f"{len(findings) - len(blocking)} warnings{suffix}", file=sys.stderr)
        return
    if fmt == "github":
        for f in findings:
            is_error = (
                f["level"] == "block"
                or (on_conditional_rethrow == "fail" and f["rule"] == CONDITIONAL_RETHROW_RULE)
            )
            kind = "error" if is_error else "warning"
            print(f"::{kind} file={escape_prop(f['file'])},line={f['line']},endLine={f['end_line']},"
                  f"title={escape_prop('semgrep ' + f['rule'])}::{escape(f['message'])}")
        for w in parse_warnings:
            print(f"::warning file={escape_prop(w['file'])},"
                  f"title={escape_prop('semgrep ' + w['type'])}::{escape(w['message'])}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as out:
                out.write("## REST Assured Semgrep\n\n")
                out.write(f"검사한 파일 {len(files)}개, 차단 {len(blocking)}건, "
                          f"경고 {len(findings) - len(blocking)}건\n\n")
                if error_level == "error":
                    out.write(f"- 보고 수준: `error` (숨긴 경고 {hidden_warnings}건)\n")
                if excluded:
                    out.write(f"- 제외한 규칙: {md_code(', '.join(sorted(excluded)))}\n")
                if unscanned_files:
                    out.write(f"- 검사 못한 파일 {len(unscanned_files)}개: "
                              f"{', '.join(md_code(p) for p in unscanned_files)}\n")
                if error_level == "error" or excluded or unscanned_files:
                    out.write("\n")
                if findings:
                    out.write("| 수준 | 규칙 | 위치 | 내용 |\n|---|---|---|---|\n")
                    for f in findings:
                        msg = f["message"].replace("|", "\\|").replace("\n", " ")
                        loc = md_code(f"{f['file']}:{f['line']}")
                        out.write(f"| {f['level']} | {f['rule']} | {loc} | {msg} |\n")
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
    parser.add_argument("--on-parse-error", choices=["warn", "fail"], default="warn",
                        help="when Semgrep reports parse/timeout warnings: warn (default) or fail (exit 2)")
    parser.add_argument("--on-conditional-rethrow", choices=["warn", "fail"], default="warn",
                        help="when ra-conditional-assertion-rethrow matches: warn (default) or fail (exit 2)")
    parser.add_argument("--semgrep", default=os.environ.get("SEMGREP_BIN", "semgrep"))
    parser.add_argument("files", nargs="*", help="check these files instead of the git diff")
    args = parser.parse_args()
    if not shutil.which(args.semgrep):
        sys.stderr.write(f"semgrep not found ({args.semgrep}). pip install semgrep\n")
        return 2
    files, findings, excluded, hidden_warnings, parse_warnings = collect(args)
    report(files, findings, args.format, excluded=excluded,
           hidden_warnings=hidden_warnings, error_level=args.error_level,
           parse_warnings=parse_warnings,
           on_conditional_rethrow=args.on_conditional_rethrow)
    if args.on_parse_error == "fail" and parse_warnings:
        return 2
    if args.on_conditional_rethrow == "fail" and any(
        f["rule"] == CONDITIONAL_RETHROW_RULE for f in findings
    ):
        return 2
    return 1 if any(f["level"] == "block" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
