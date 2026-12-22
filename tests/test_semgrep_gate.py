"""Direct unit tests for skills/restassured-semgrep/scripts/semgrep_gate.py.

Runs without Semgrep installed so tokenizer, catch classifier, chunking,
parse-warning extraction, SARIF merging, and SARIF reclassification logic
are verified directly and quickly.
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "skills", "restassured-semgrep", "scripts")
RULES_JAVA = os.path.join(REPO_ROOT, "skills", "restassured-semgrep", "rules", "restassured.java")

if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import semgrep_gate  # noqa: E402


def _line_col_offset(raw_bytes, needle, occurrence=1):
    """Return 1-based (line, utf8_byte_col, byte_offset) for the Nth occurrence of needle."""
    needle_b = needle.encode("utf-8") if isinstance(needle, str) else needle
    pos = -1
    start = 0
    for _ in range(occurrence):
        pos = raw_bytes.find(needle_b, start)
        if pos == -1:
            raise AssertionError(f"needle {needle!r} occurrence {occurrence} not found")
        start = pos + 1
    line = raw_bytes.count(b"\n", 0, pos) + 1
    last_nl = raw_bytes.rfind(b"\n", 0, pos)
    col = pos - last_nl  # 1-based byte column
    return line, col, pos


class TestIterJavaTokens(unittest.TestCase):
    def test_skips_comments_and_handles_literals_and_arrow(self):
        src = (
            "// line comment with throw e;\n"
            "/* block comment\n"
            "   with throw e; */\n"
            'String s = "escaped \\"throw\\" \\\\";\n'
            'String tb = """\n'
            '    "throw e;"\n'
            '    """;\n'
            "char c1 = '\\''; char c2 = '\\\\';\n"
            "x -> { return $a_1; }\n"
        )
        toks = list(semgrep_gate._iter_java_tokens(src))
        self.assertNotIn(("WORD", "throw"), toks)
        self.assertIn(("OP", "->"), toks)
        self.assertIn(("WORD", "$a_1"), toks)
        self.assertEqual(toks.count(("LIT", '"')), 2)
        self.assertEqual(toks.count(("LIT", "'")), 2)

    def test_spaced_minus_greater_not_arrow(self):
        toks = list(semgrep_gate._iter_java_tokens("a - > b"))
        self.assertNotIn(("OP", "->"), toks)
        self.assertEqual(
            toks,
            [("WORD", "a"), ("PUNCT", "-"), ("PUNCT", ">"), ("WORD", "b")],
        )

    def test_start_pos_slices_from_offset(self):
        src = "skip(); throw e;"
        pos = src.index("throw")
        toks = list(semgrep_gate._iter_java_tokens(src, start_pos=pos))
        self.assertEqual(toks, [("WORD", "throw"), ("WORD", "e"), ("PUNCT", ";")])

    def test_unclosed_comment_string_textblock_and_char_terminate(self):
        for snippet in ("/* unclosed", '"unclosed', '"""unclosed', "'u"):
            with self.subTest(snippet=snippet):
                toks = list(semgrep_gate._iter_java_tokens(snippet))
                self.assertIsInstance(toks, list)


class TestClassifyCatchBody(unittest.TestCase):
    CASES = [
        # --- unconditional ---
        ("simple rethrow", "throw e;", "unconditional"),
        ("log then rethrow", "log(e); throw e;", "unconditional"),
        ("wrap with braces in msg", 'throw new AssertionError("id {0}", e);', "unconditional"),
        ("if block then throw", 'if (v) { log("x {}"); } throw e;', "unconditional"),
        ("braceless if then throw", "if (v) log(e); throw e;", "unconditional"),
        ("local class decl then throw", "class Local {} throw e;", "unconditional"),
        ("throw anonymous subclass", 'throw new AssertionError("m", e) { };', "unconditional"),
        (
            "return inside block lambda then throw",
            "xs.forEach(v -> { if (v == null) return; log(v); }); throw e;",
            "unconditional",
        ),
        (
            "return inside anon class then throw",
            "Runnable r = new Runnable() { public void run() { return; } }; throw e;",
            "unconditional",
        ),
        (
            "return inside local class then throw",
            "class Helper { void m() { return; } } throw e;",
            "unconditional",
        ),
        (
            "return inside local record then throw",
            "record Pair(int a) { void m() { return; } } throw e;",
            "unconditional",
        ),
        (
            "switch arrow without early exit then throw",
            'switch (n) { case 1 -> { log("1"); } default -> {} } throw e;',
            "unconditional",
        ),
        (
            "nested try-catch cleanup then throw",
            "try { cleanup(); } catch (Exception ex) { log(ex); } throw e;",
            "unconditional",
        ),
        # --- conditional ---
        ("if block throw", "if (strict) { throw e; }", "conditional"),
        ("braceless if throw", "if (strict) throw e;", "conditional"),
        ("if-else braceless throw", "if (a) log(e); else throw e;", "conditional"),
        ("if-else block throw", "if (a) { log(e); } else { throw e; }", "conditional"),
        ("early return braceless", "if (a) return; throw e;", "conditional"),
        ("early return block", "if (a) { return; } throw e;", "conditional"),
        ("early continue", "if (n < 2) continue; throw e;", "conditional"),
        ("early break", "if (done) break; throw e;", "conditional"),
        ("record variable in if", "if (record != null) { return; } throw e;", "conditional"),
        ("record instanceof in if", "if (record instanceof Foo) { return; } throw e;", "conditional"),
        (".class literal in if", "if (e.getClass() == AssertionError.class) { return; } throw e;", "conditional"),
        ("new in if early return", "if (e.getMessage().equals(new String())) { return; } throw e;", "conditional"),
        ("new in if conditional throw", "if (e.getMessage().contains(new String())) { throw e; }", "conditional"),
        ("expr lambda in if", "if (xs.stream().anyMatch(v -> (v > 0))) { return; } throw e;", "conditional"),
        ("switch arrow block return", "switch (n) { case 1 -> { return; } default -> {} } throw e;", "conditional"),
        ("switch arrow single return", "switch (n) { case 1 -> return; default -> {} } throw e;", "conditional"),
        (
            "switch when guard with lambda then return",
            "switch (x) { case List l when l.stream().anyMatch(v -> { return v > 0; }) -> { return; } } throw e;",
            "conditional",
        ),
        ("throw inside braceless for", "for (int i = 0; i < 3; i++) throw e;", "conditional"),
        ("throw caught by inner try", "try { throw e; } catch (AssertionError inner) { }", "conditional"),
        # --- swallowed ---
        ("empty body", "", "swallowed"),
        ("log only", "log(e);", "swallowed"),
        ("commented out throw", "/* throw e; */ // throw e;", "swallowed"),
        ("string containing throw", 'log("will not throw e;");', "swallowed"),
        ("text block containing throw", 'String s = """\nthrow e;\n""";', "swallowed"),
        ("throw only inside block lambda", "Runnable r = () -> { throw e; };", "swallowed"),
        ("throw only inside anon class", "Runnable r = new Runnable() { public void run() { throw e; } };", "swallowed"),
        (
            "throw only inside generic anon class",
            "Object r = new java.util.ArrayList<List<String>>() { void f() { throw e; } };",
            "swallowed",
        ),
        (
            "throw only inside qualified outer.new Inner",
            "Object r = outer.new Inner() { void f() { throw e; } };",
            "swallowed",
        ),
        ("throw only inside local class", "class Local { void run() { throw e; } }", "swallowed"),
        ("throw only inside local interface", "interface Local { default void run() { throw new AssertionError(); } }", "swallowed"),
        ("throw only inside local enum", "enum Local { A; void run() { throw new AssertionError(); } }", "swallowed"),
        ("throw only inside local record", "record LocalRec<T>(T x) { void run() { throw e; } }", "swallowed"),
    ]

    def test_table_driven_body_classification(self):
        for name, body_src, expected in self.CASES:
            with self.subTest(case=name):
                tokens = list(semgrep_gate._iter_java_tokens(body_src))
                self.assertEqual(semgrep_gate._classify_catch_body(tokens), expected)


class TestClassifyAssertionCatch(unittest.TestCase):
    def test_table_driven_full_source_bytes_and_col(self):
        cases = [
            (
                "single catch swallowed",
                "try { a(); } catch (AssertionError e) { log(e); }",
                "try", 1, "swallowed",
            ),
            (
                "qualified java.lang.AssertionError unconditional",
                "try { a(); } catch (java.lang.AssertionError e) { log(e); throw e; }",
                "try", 1, "unconditional",
            ),
            (
                "AssertionFailedError conditional",
                "try { a(); } catch (org.opentest4j.AssertionFailedError e) { if (x) throw e; }",
                "try", 1, "conditional",
            ),
            (
                "multi-catch starting at catch swallowed",
                "try { a(); } catch (RuntimeException | AssertionError e) { log(e); }",
                "catch", 1, "swallowed",
            ),
            (
                "multi-catch starting at catch unconditional",
                "try { a(); } catch (RuntimeException | AssertionError e) { log(e); throw e; }",
                "catch", 1, "unconditional",
            ),
            (
                "multi-catch starting at catch conditional",
                "try { a(); } catch (RuntimeException | AssertionError e) { if (a) return; throw e; }",
                "catch", 1, "conditional",
            ),
            (
                "nested try: inner rethrows, outer swallows (outer try)",
                "try { try { a(); } catch (AssertionError e) { throw e; } b(); } catch (AssertionError e) { log(e); }",
                "try", 1, "swallowed",
            ),
            (
                "nested try: inner swallows, outer rethrows (outer vs inner)",
                "try { try { a(); } catch (AssertionError e) { log(e); } } catch (AssertionError e) { throw e; }",
                "try", 1, "unconditional",
            ),
            (
                "nested try: inner swallows (inner try)",
                "try { try { a(); } catch (AssertionError e) { log(e); } } catch (AssertionError e) { throw e; }",
                "try", 2, "swallowed",
            ),
            (
                "same-line two tries with Korean UTF-8 prefix (1st try)",
                "/* 한글주석 */ try { a(); } catch (AssertionError e) { throw e; } try { b(); } catch (AssertionError e) { log(e); }",
                "try", 1, "unconditional",
            ),
            (
                "same-line two tries with Korean UTF-8 prefix (2nd try)",
                "/* 한글주석 */ try { a(); } catch (AssertionError e) { throw e; } try { b(); } catch (AssertionError e) { log(e); }",
                "try", 2, "swallowed",
            ),
            (
                "try-with-resources swallowed",
                "try (AutoCloseable c = () -> {}) { a(); } catch (AssertionError e) { log(e); }",
                "try", 1, "swallowed",
            ),
            (
                "try-with-resources unconditional",
                "try (AutoCloseable c = () -> {}) { a(); } catch (AssertionError e) { throw e; }",
                "try", 1, "unconditional",
            ),
            (
                "earlier IOException catch skipped before AssertionError swallow",
                "try { a(); } catch (IOException e) { throw e; } catch (AssertionError e) { log(e); }",
                "try", 1, "swallowed",
            ),
            (
                "two AssertionError catches: one swallows, one rethrows -> fail-closed swallowed",
                "try { a(); } catch (AssertionFailedError e) { log(e); } catch (AssertionError e) { throw e; }",
                "try", 1, "swallowed",
            ),
            (
                "two AssertionError catches: one conditional, one unconditional -> conditional",
                "try { a(); } catch (AssertionFailedError e) { if (x) throw e; } catch (AssertionError e) { throw e; }",
                "try", 1, "conditional",
            ),
            (
                "two AssertionError catches: both unconditional -> unconditional",
                "try { a(); } catch (AssertionFailedError e) { throw e; } catch (AssertionError e) { throw e; }",
                "try", 1, "unconditional",
            ),
            (
                "finally with unconditional return swallows rethrow",
                "try { a(); } catch (AssertionError e) { throw e; } finally { return; }",
                "try", 1, "swallowed",
            ),
            (
                "finally with unconditional break swallows rethrow",
                "try { a(); } catch (AssertionError e) { throw e; } finally { break; }",
                "try", 1, "swallowed",
            ),
            (
                "finally with conditional return downgrades to conditional",
                "try { a(); } catch (AssertionError e) { throw e; } finally { if (flag) return; }",
                "try", 1, "conditional",
            ),
            (
                "finally with harmless cleanup preserves unconditional",
                "try { a(); } catch (AssertionError e) { throw e; } finally { cleanup(); }",
                "try", 1, "unconditional",
            ),
            (
                "finally with lambda return preserves unconditional",
                "try { a(); } catch (AssertionError e) { throw e; } finally { xs.forEach(x -> { return; }); }",
                "try", 1, "unconditional",
            ),
            (
                "multi-catch with trailing finally return swallows rethrow",
                "try { a(); } catch (RuntimeException | AssertionError e) { throw e; } finally { return; }",
                "catch", 1, "swallowed",
            ),
            (
                "multi-catch with sibling catch then finally return swallows rethrow",
                "try { a(); } catch (IllegalStateException | AssertionError e) { throw e; } catch (Error err) { throw err; } finally { return; }",
                "catch", 1, "swallowed",
            ),
        ]
        for name, src, needle, occ, expected in cases:
            raw = src.encode("utf-8")
            line, col, offset = _line_col_offset(raw, needle, occurrence=occ)
            with self.subTest(case=name, mode="bytes+col"):
                self.assertEqual(
                    semgrep_gate.classify_assertion_catch(raw, line, start_col=col),
                    expected,
                )
            with self.subTest(case=name, mode="bytes+offset"):
                self.assertEqual(
                    semgrep_gate.classify_assertion_catch(raw, line, start_col=col, start_offset=offset),
                    expected,
                )
            with self.subTest(case=name, mode="str+col"):
                self.assertEqual(
                    semgrep_gate.classify_assertion_catch(src, line, start_col=col),
                    expected,
                )

    def test_euc_kr_bytes_before_try(self):
        src = "/* 한글 EUC-KR 주석 */ try { a(); } catch (AssertionError e) { log(e); }\n"
        raw = src.encode("euc-kr")
        line, col, offset = _line_col_offset(raw, b"try")
        self.assertEqual(
            semgrep_gate.classify_assertion_catch(raw, line, start_col=col, start_offset=offset),
            "swallowed",
        )
        self.assertEqual(
            semgrep_gate.classify_assertion_catch(raw, line, start_col=col),
            "swallowed",
        )

    def test_fail_closed_on_malformed_or_out_of_range(self):
        cases = [
            ("empty bytes", b"", 1, 1),
            ("line 0", b"try { a(); } catch (AssertionError e) { throw e; }", 0, 1),
            ("line past EOF", b"try { a(); } catch (AssertionError e) { throw e; }", 5, 1),
            ("unclosed catch brace", b"try { a(); } catch (AssertionError e) { throw e;", 1, 1),
            ("unclosed try brace", b"try { a();", 1, 1),
            ("non-assertion catch only", b"try { a(); } catch (IllegalStateException e) { throw e; }", 1, 1),
        ]
        for name, raw, line, col in cases:
            with self.subTest(case=name):
                self.assertEqual(
                    semgrep_gate.classify_assertion_catch(raw, line, start_col=col),
                    "swallowed",
                )


class TestRestassuredJavaSwallowCases(unittest.TestCase):
    """Run classify_assertion_catch directly against every AssertionError case in rules/restassured.java."""

    EXPECTED = {
        "swallow": "swallowed",
        "swallowQualified": "swallowed",
        "swallowJunit4Failed": "swallowed",
        "multiCatch": "swallowed",
        "rethrowAfterLog": "unconditional",
        "wrapAndRethrow": "unconditional",
        "multiCatchNestedBracesAndSlf4j": "swallowed",
        "multiCatchLogContainsThrowWord": "swallowed",
        "multiCatchCommentedOutThrow": "swallowed",
        "conditionalRethrow": "conditional",
        "conditionalRethrowEarlyReturn": "conditional",
        "conditionalRethrowContinue": "conditional",
        "swallowFirstCatchRethrowSecond": "swallowed",
        "nestedTryInnerRethrowOuterSwallow": "swallowed",
        "conditionalRethrowRecordVar": "conditional",
        "conditionalRethrowClassLiteral": "conditional",
        "conditionalRethrowNewInIfCondition": "conditional",
        "conditionalRethrowExprLambdaInIfCondition": "conditional",
        "conditionalRethrowSwitchArrowReturn": "conditional",
    }

    def test_all_swallow_test_methods_match_expected_classification(self):
        with open(RULES_JAVA, "rb") as handle:
            raw = handle.read()
        text = raw.decode("utf-8")
        cls_match = re.search(r"class SwallowTest \{.*?\r?\n\}\r?\n", text, re.DOTALL)
        self.assertIsNotNone(cls_match, "SwallowTest class not found in restassured.java")
        cls_start = cls_match.start()
        cls_text = cls_match.group(0)

        method_re = re.compile(
            r"@(?:Test|ParameterizedTest|RepeatedTest)\b[^{]*?"
            r"(?:(?:public|protected|private|static|final)\s+)*void\s+(\w+)\s*\([^)]*\)"
            r"(?:\s+throws\s+[^{]+)?\s*\{",
            re.DOTALL,
        )
        ann_re = re.compile(r"//\s*(ruleid|ok):\s*([^\r\n]+)\r?\n([^\r\n]+)")
        matches = list(method_re.finditer(cls_text))
        discovered = {}
        for idx, m in enumerate(matches):
            name = m.group(1)
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(cls_text)
            body = cls_text[m.start():end]
            if "AssertionError" not in body and "AssertionFailedError" not in body:
                continue
            anns = list(ann_re.finditer(body))
            self.assertTrue(anns, f"missing ruleid/ok annotation in SwallowTest.{name}")
            entries = []
            for ann in anns:
                directive = ann.group(1)
                rule_list = [r.strip() for r in ann.group(2).split(",")]
                target_line_text = ann.group(3)
                kw = re.search(r"\b(try|catch)\b", target_line_text)
                self.assertIsNotNone(kw, f"expected try/catch after annotation in SwallowTest.{name}")
                char_pos = cls_start + m.start() + ann.start(3) + kw.start(1)
                byte_pos = len(text[:char_pos].encode("utf-8"))
                line = raw.count(b"\n", 0, byte_pos) + 1
                col = byte_pos - raw.rfind(b"\n", 0, byte_pos)
                entries.append((directive, rule_list, line, col, byte_pos))
            discovered[name] = entries

        self.assertEqual(
            set(discovered.keys()),
            set(self.EXPECTED.keys()),
            "SwallowTest AssertionError methods drifted from TestRestassuredJavaSwallowCases.EXPECTED",
        )
        for name, expected in self.EXPECTED.items():
            for ann_idx, (directive, rule_list, line, col, offset) in enumerate(discovered[name]):
                if directive == "ok":
                    expected_from_ann = "unconditional"
                elif semgrep_gate.SWALLOWED_ASSERT_RULE in rule_list:
                    expected_from_ann = "swallowed"
                elif semgrep_gate.CONDITIONAL_RETHROW_RULE in rule_list:
                    expected_from_ann = "conditional"
                else:
                    self.fail(f"unexpected annotation {directive}: {rule_list} in SwallowTest.{name}")
                self.assertEqual(
                    expected_from_ann,
                    expected,
                    f"annotation in SwallowTest.{name} disagrees with EXPECTED",
                )
                with self.subTest(method=name, ann=ann_idx, mode="line+col"):
                    self.assertEqual(
                        semgrep_gate.classify_assertion_catch(raw, line, start_col=col),
                        expected,
                    )
                with self.subTest(method=name, ann=ann_idx, mode="offset"):
                    self.assertEqual(
                        semgrep_gate.classify_assertion_catch(raw, line, start_col=col, start_offset=offset),
                        expected,
                    )


class TestChunkFiles(unittest.TestCase):
    def test_empty_returns_empty(self):
        self.assertEqual(semgrep_gate._chunk_files([]), [])

    def test_single_batch_within_limits(self):
        files = ["a.java", "b.java"]
        self.assertEqual(semgrep_gate._chunk_files(files, max_arg_bytes=100, max_batch_files=10), [files])

    def test_splits_by_max_batch_files(self):
        files = [f"f{i}.java" for i in range(5)]
        self.assertEqual(
            semgrep_gate._chunk_files(files, max_arg_bytes=10000, max_batch_files=2),
            [["f0.java", "f1.java"], ["f2.java", "f3.java"], ["f4.java"]],
        )

    def test_splits_by_utf8_byte_budget(self):
        # Each Korean char is 3 UTF-8 bytes; "주문.java" = 6 + 5 = 11 bytes (+1 = 12)
        files = ["주문.java", "결제.java", "배송.java"]
        chunks = semgrep_gate._chunk_files(files, max_arg_bytes=24, max_batch_files=100)
        self.assertEqual(chunks, [["주문.java", "결제.java"], ["배송.java"]])

    def test_oversized_single_path_still_emitted(self):
        files = ["very_long_filename_exceeding_budget.java", "a.java"]
        chunks = semgrep_gate._chunk_files(files, max_arg_bytes=5, max_batch_files=10)
        self.assertEqual(chunks, [["very_long_filename_exceeding_budget.java"], ["a.java"]])


class TestExtractParseWarnings(unittest.TestCase):
    def test_empty_data(self):
        self.assertEqual(semgrep_gate._extract_parse_warnings({}), [])

    def test_error_level_exits_2_with_escaped_stderr(self):
        data = {"errors": [{"level": "error", "message": "boom\n::error::injected"}]}
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as ctx:
                semgrep_gate._extract_parse_warnings(data)
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("boom%0A::error::injected", buf.getvalue())
        self.assertNotIn("\n::error::injected", buf.getvalue())

    def test_parses_list_type_span_fallback_skipped_and_dedupes(self):
        data = {
            "errors": [
                {
                    "level": "warn",
                    "type": ["PartialParsing", [{"start": 1}]],
                    "spans": [{"file": "src/A.java"}],
                    "message": "Syntax\n  error",
                },
                {
                    "level": "warn",
                    "type": "Syntax error",
                    "path": "src/A.java",
                    "message": "Syntax error",  # duplicate of normalized message above
                },
                {
                    "level": "warn",
                    "message": "global timeout",
                },
            ],
            "paths": {
                "skipped": [
                    {"path": "src/Ignored.java", "reason": "excluded_by_config"},
                    {"path": "src/Empty.java", "reason": ""},
                    {"path": "src/Big.java", "reason": "too_big", "details": "exceeds max target bytes"},
                    {"path": "src/Slow.java", "reason": "timeout"},
                ]
            },
        }
        warnings = semgrep_gate._extract_parse_warnings(data)
        self.assertEqual(
            warnings,
            [
                {"file": "src/A.java", "type": "PartialParsing", "message": "Syntax error"},
                {"file": "<unknown>", "type": "warn", "message": "global timeout"},
                {"file": "src/Big.java", "type": "too_big", "message": "exceeds max target bytes"},
                {"file": "src/Slow.java", "type": "timeout", "message": "timeout"},
            ],
        )


class TestMergeSarifFiles(unittest.TestCase):
    def _write_json(self, path, obj):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(obj, handle)

    def test_merges_results_and_deduplicates_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "c1.sarif")
            p2 = os.path.join(tmp, "c2.sarif")
            missing = os.path.join(tmp, "missing.sarif")
            dest = os.path.join(tmp, "merged.sarif")
            self._write_json(p1, {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [{"id": "r1"}, {"id": "r2"}]}},
                    "results": [{"ruleId": "r1"}],
                }],
            })
            self._write_json(p2, {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [{"id": "r2"}, {"id": "r3"}]}},
                    "results": [{"ruleId": "r2"}, {"ruleId": "r3"}],
                }],
            })
            semgrep_gate._merge_sarif_files([p1, missing, p2], dest)
            with open(dest, encoding="utf-8") as handle:
                merged = json.load(handle)
            run0 = merged["runs"][0]
            self.assertEqual([r["id"] for r in run0["tool"]["driver"]["rules"]], ["r1", "r2", "r3"])
            self.assertEqual([r["ruleId"] for r in run0["results"]], ["r1", "r2", "r3"])

    def test_handles_empty_runs_chunk(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "empty.sarif")
            p2 = os.path.join(tmp, "full.sarif")
            dest = os.path.join(tmp, "merged.sarif")
            self._write_json(p1, {"version": "2.1.0", "runs": []})
            self._write_json(p2, {
                "version": "2.1.0",
                "runs": [{"tool": {"driver": {"rules": [{"id": "r1"}]}}, "results": [{"ruleId": "r1"}]}],
            })
            semgrep_gate._merge_sarif_files([p1, p2], dest)
            with open(dest, encoding="utf-8") as handle:
                merged = json.load(handle)
            self.assertEqual(len(merged["runs"]), 1)
            self.assertEqual([r["ruleId"] for r in merged["runs"][0]["results"]], ["r1"])

    def test_broken_chunk_exits_2_with_escaped_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.sarif")
            dest = os.path.join(tmp, "out\n::error::inj.sarif")
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("{broken json")
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf):
                with self.assertRaises(SystemExit) as ctx:
                    semgrep_gate._merge_sarif_files([bad], dest)
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn("%0A::error::inj.sarif", buf.getvalue())

    def test_replace_failure_unlinks_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p1 = os.path.join(tmp, "c1.sarif")
            dest = os.path.join(tmp, "merged.sarif")
            self._write_json(p1, {
                "version": "2.1.0",
                "runs": [{"tool": {"driver": {"rules": [{"id": "r1"}]}}, "results": [{"ruleId": "r1"}]}],
            })
            buf = io.StringIO()
            with contextlib.redirect_stderr(buf), mock.patch("os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(SystemExit) as ctx:
                    semgrep_gate._merge_sarif_files([p1], dest)
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn("disk full", buf.getvalue())
            self.assertFalse(any(n.startswith(".sarif-merge-") for n in os.listdir(tmp)))


class TestFilterSarifReclassification(unittest.TestCase):
    def _make_result(self, rule_id, uri, start_line, start_col=None, end_line=None, level="error"):
        region = {"startLine": start_line, "endLine": end_line or start_line}
        if start_col is not None:
            region["startColumn"] = start_col
        return {
            "ruleId": rule_id,
            "level": level,
            "message": {"text": "orig msg"},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": uri},
                    "region": region,
                }
            }],
        }

    def test_reclassification_column_disambiguation_scope_and_extra_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            sarif_path = os.path.join(tmp, "out.sarif")
            sarif = {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [{"id": "ra-swallowed-assertion-error"}]}},
                    "results": [
                        # Same line (10), col 5 -> dropped (unconditional rethrow)
                        self._make_result("pkg.ra-swallowed-assertion-error", "src/A.java", 10, start_col=5),
                        # Same line (10), col 60 -> reclassified to conditional rethrow
                        self._make_result("pkg.ra-swallowed-assertion-error", "src/A.java", 10, start_col=60),
                        # Missing startColumn -> falls back to None key and reclassifies to swallowed
                        self._make_result("pkg.ra-conditional-assertion-rethrow", "src/A.java", 20, start_col=None, level="warning"),
                        # Outside scope_lines -> dropped
                        self._make_result("pkg.ra-log-all", "src/A.java", 99, start_col=1, level="warning"),
                        # Percent-encoded UTF-8 URI inside scope_lines -> kept
                        self._make_result("pkg.ra-then-without-assertion", "src/%EC%A3%BC%EB%AC%B8.java", 5, start_col=1),
                    ],
                }],
            }
            with open(sarif_path, "w", encoding="utf-8") as handle:
                json.dump(sarif, handle)

            reclassifications = {
                ("src/A.java", 10, 5, "ra-swallowed-assertion-error"): None,
                ("src/A.java", 10, 60, "ra-swallowed-assertion-error"): semgrep_gate.CONDITIONAL_RETHROW_RULE,
                ("src/A.java", 20, None, "ra-conditional-assertion-rethrow"): semgrep_gate.SWALLOWED_ASSERT_RULE,
            }
            extra = [{
                "rule": semgrep_gate.NOSEMGREP_RULE,
                "level": "block",
                "file": "src/A.java",
                "line": 12,
                "end_line": 12,
                "message": "nosemgrep reason required",
            }]
            semgrep_gate.filter_sarif(
                sarif_path,
                excluded_rules=frozenset(),
                error_level="warn",
                block_rules={"ra-swallowed-assertion-error", "ra-then-without-assertion"},
                scope_lines={"src/A.java": {10, 12, 20}, "src/주문.java": {5}},
                extra_findings=extra,
                reclassifications=reclassifications,
                force_error_rules={semgrep_gate.CONDITIONAL_RETHROW_RULE},
            )
            with open(sarif_path, encoding="utf-8") as handle:
                out = json.load(handle)
            run0 = out["runs"][0]
            results = run0["results"]
            summary = [
                (
                    r["ruleId"].rsplit(".", 1)[-1],
                    r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                    r["locations"][0]["physicalLocation"]["region"]["startLine"],
                    r["locations"][0]["physicalLocation"]["region"].get("startColumn"),
                    r["level"],
                )
                for r in results
            ]
            self.assertEqual(
                summary,
                [
                    ("ra-conditional-assertion-rethrow", "src/A.java", 10, 60, "error"),
                    ("ra-swallowed-assertion-error", "src/A.java", 20, None, "error"),
                    ("ra-then-without-assertion", "src/%EC%A3%BC%EB%AC%B8.java", 5, 1, "error"),
                    ("ra-nosemgrep-without-reason", "src/A.java", 12, None, "error"),
                ],
            )
            self.assertEqual(results[0]["message"]["text"], semgrep_gate.CONDITIONAL_RETHROW_MSG)
            self.assertEqual(results[1]["message"]["text"], semgrep_gate.SWALLOWED_ASSERT_MSG)
            driver_ids = [r["id"] for r in run0["tool"]["driver"]["rules"]]
            self.assertIn(semgrep_gate.NOSEMGREP_RULE, driver_ids)
            self.assertIn(results[0]["ruleId"], driver_ids)
            self.assertIn(results[1]["ruleId"], driver_ids)

    def test_reclassified_conditional_defaults_to_warning_and_links_driver_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            sarif_path = os.path.join(tmp, "out.sarif")
            sarif = {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [{"id": "pkg.ra-swallowed-assertion-error"}]}},
                    "results": [
                        self._make_result("pkg.ra-swallowed-assertion-error", "src/A.java", 10, start_col=1),
                    ],
                }],
            }
            with open(sarif_path, "w", encoding="utf-8") as handle:
                json.dump(sarif, handle)

            reclassifications = {
                ("src/A.java", 10, 1, "ra-swallowed-assertion-error"): semgrep_gate.CONDITIONAL_RETHROW_RULE,
            }
            semgrep_gate.filter_sarif(
                sarif_path,
                excluded_rules=frozenset(),
                error_level="warn",
                block_rules={"ra-swallowed-assertion-error"},
                reclassifications=reclassifications,
            )
            with open(sarif_path, encoding="utf-8") as handle:
                out = json.load(handle)
            run0 = out["runs"][0]
            self.assertEqual(len(run0["results"]), 1)
            res = run0["results"][0]
            self.assertEqual(res["ruleId"], semgrep_gate.CONDITIONAL_RETHROW_RULE)
            self.assertEqual(res["level"], "warning")
            self.assertEqual(res["message"]["text"], semgrep_gate.CONDITIONAL_RETHROW_MSG)
            driver_ids = [r["id"] for r in run0["tool"]["driver"]["rules"]]
            self.assertIn(res["ruleId"], driver_ids)

    def test_reclassified_rule_reuses_existing_dotted_driver_rule_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            sarif_path = os.path.join(tmp, "out.sarif")
            dotted_cond = "skills.restassured-semgrep.rules.ra-conditional-assertion-rethrow"
            sarif = {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [
                        {"id": "skills.restassured-semgrep.rules.ra-swallowed-assertion-error"},
                        {"id": dotted_cond},
                    ]}},
                    "results": [
                        self._make_result(
                            "skills.restassured-semgrep.rules.ra-swallowed-assertion-error",
                            "src/A.java", 10, start_col=1,
                        ),
                    ],
                }],
            }
            with open(sarif_path, "w", encoding="utf-8") as handle:
                json.dump(sarif, handle)

            semgrep_gate.filter_sarif(
                sarif_path,
                excluded_rules=frozenset(),
                error_level="warn",
                block_rules={"ra-swallowed-assertion-error"},
                reclassifications={
                    ("src/A.java", 10, 1, "ra-swallowed-assertion-error"): semgrep_gate.CONDITIONAL_RETHROW_RULE,
                },
            )
            with open(sarif_path, encoding="utf-8") as handle:
                out = json.load(handle)
            run0 = out["runs"][0]
            self.assertEqual(run0["results"][0]["ruleId"], dotted_cond)
            self.assertEqual(len(run0["tool"]["driver"]["rules"]), 2)

    def test_reclassified_conditional_filtered_out_under_error_level_and_no_orphan_descriptor(self):
        with tempfile.TemporaryDirectory() as tmp:
            sarif_path = os.path.join(tmp, "out.sarif")
            sarif = {
                "version": "2.1.0",
                "runs": [{
                    "tool": {"driver": {"name": "Semgrep", "rules": [{"id": "ra-swallowed-assertion-error"}]}},
                    "results": [
                        self._make_result("ra-swallowed-assertion-error", "src/A.java", 10, start_col=1),
                        self._make_result("ra-swallowed-assertion-error", "src/A.java", 20, start_col=1),
                    ],
                }],
            }
            with open(sarif_path, "w", encoding="utf-8") as handle:
                json.dump(sarif, handle)

            reclassifications = {
                ("src/A.java", 10, 1, "ra-swallowed-assertion-error"): semgrep_gate.CONDITIONAL_RETHROW_RULE,
            }
            semgrep_gate.filter_sarif(
                sarif_path,
                excluded_rules=frozenset(),
                error_level="error",
                block_rules={"ra-swallowed-assertion-error"},
                reclassifications=reclassifications,
            )
            with open(sarif_path, encoding="utf-8") as handle:
                out = json.load(handle)
            run0 = out["runs"][0]
            results = run0["results"]
            # Line 10 became conditional (warn) and was filtered out by error_level="error"; line 20 remains.
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["locations"][0]["physicalLocation"]["region"]["startLine"], 20)
            driver_ids = [r["id"] for r in run0["tool"]["driver"]["rules"]]
            self.assertNotIn(semgrep_gate.CONDITIONAL_RETHROW_RULE, driver_ids)


class TestCollectReclassificationContract(unittest.TestCase):
    """End-to-end contract tests for collect() <-> filter_sarif() without invoking real semgrep."""

    def test_collect_upgrades_conditional_to_swallowed_with_matching_message_and_sarif(self):
        java_src = (
            "import static io.restassured.RestAssured.given;\n"
            "class SampleTest {\n"
            "    void f(boolean flag) {\n"
            "        try { given().when().get(\"/a\").then().statusCode(200); }\n"
            "        catch (AssertionError e) {\n"
            "            if (flag) return;\n"
            "            Runnable r = () -> { throw e; };\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            java_path = os.path.join(tmp, "SampleTest.java")
            sarif_path = os.path.join(tmp, "out.sarif")
            with open(java_path, "w", encoding="utf-8") as handle:
                handle.write(java_src)
            raw = java_src.encode("utf-8")
            line, col, offset = _line_col_offset(raw, "try")

            def fake_run_semgrep(_semgrep, _config, _files, sarif):
                sarif_doc = {
                    "version": "2.1.0",
                    "runs": [{
                        "tool": {"driver": {"name": "Semgrep", "rules": [
                            {"id": "pkg.ra-conditional-assertion-rethrow"},
                        ]}},
                        "results": [{
                            "ruleId": "pkg.ra-conditional-assertion-rethrow",
                            "level": "warning",
                            "message": {"text": semgrep_gate.CONDITIONAL_RETHROW_MSG},
                            "locations": [{
                                "physicalLocation": {
                                    "artifactLocation": {"uri": java_path},
                                    "region": {"startLine": line, "startColumn": col, "endLine": 8},
                                }
                            }],
                        }],
                    }],
                }
                with open(sarif, "w", encoding="utf-8") as handle:
                    json.dump(sarif_doc, handle)
                return ([{
                    "check_id": "pkg.ra-conditional-assertion-rethrow",
                    "path": java_path,
                    "start": {"line": line, "col": col, "offset": offset},
                    "end": {"line": 8, "col": 9},
                    "extra": {
                        "message": semgrep_gate.CONDITIONAL_RETHROW_MSG,
                        "metadata": {"gate": "warn", "smell": "E7"},
                    },
                }], [])

            args = types.SimpleNamespace(
                exclude_rule=[],
                config=semgrep_gate.DEFAULT_CONFIG,
                targets=None,
                assert_helpers=None,
                files=[java_path],
                all=False,
                base="origin/main",
                scope="lines",
                sarif=sarif_path,
                semgrep="semgrep",
                error_level="warn",
                on_conditional_rethrow="warn",
            )
            with mock.patch.object(semgrep_gate, "run_semgrep", side_effect=fake_run_semgrep):
                _, findings, _, _, _ = semgrep_gate.collect(args)

            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["rule"], semgrep_gate.SWALLOWED_ASSERT_RULE)
            self.assertEqual(findings[0]["level"], "block")
            self.assertEqual(findings[0]["message"], semgrep_gate.SWALLOWED_ASSERT_MSG)

            with open(sarif_path, encoding="utf-8") as handle:
                sarif_out = json.load(handle)
            run0 = sarif_out["runs"][0]
            self.assertEqual(len(run0["results"]), 1)
            sres = run0["results"][0]
            self.assertEqual(sres["ruleId"], semgrep_gate.SWALLOWED_ASSERT_RULE)
            self.assertEqual(sres["level"], "error")
            self.assertEqual(sres["message"]["text"], semgrep_gate.SWALLOWED_ASSERT_MSG)
            self.assertIn(sres["ruleId"], [r["id"] for r in run0["tool"]["driver"]["rules"]])


if __name__ == "__main__":
    unittest.main()
