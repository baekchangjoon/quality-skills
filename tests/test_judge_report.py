"""Unit tests for skills/claim-mutation-judge/scripts/judge_report.py.

The out-of-process acceptance cases are in tests/judge_e2e_cases.py
(run by tests/judge-selftest.sh). These cover the functions directly.
"""
import ast
import builtins
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "skills", "claim-mutation-judge", "scripts")
SCRIPT = os.path.join(SCRIPTS_DIR, "judge_report.py")
ROOT = os.path.join(REPO_ROOT, "tests", "judge-fixtures", "repo")
IT = "src/test/java/api/OwnerApiIT.java"
CONTROLLER = "src/main/java/demo/OwnerController.java"
ALLOWED_IMPORTS = {"argparse", "json", "os", "re", "sys"}
TEST_ONLY_IMPORTS = {"ast", "builtins", "contextlib", "copy", "io", "shutil", "subprocess", "tempfile", "unittest",
                     "judge_report"}

if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import judge_report as jr  # noqa: E402


def fixture_lines(relative):
    with open(os.path.join(ROOT, relative), encoding="utf-8") as handle:
        return handle.read().splitlines()


def line_of(relative, needle):
    return [number for number, text in enumerate(fixture_lines(relative), 1) if needle in text][0]


def good_entry(verdict):
    item = {"test": "OwnerApiIT.updatePersists", "file": IT, "line": line_of(IT, "void updatePersists()"),
            "verdict": verdict, "claim": "수정하면 저장된다"}
    if verdict == "guards":
        item["caught_defect"] = "저장을 빼면 실패한다"
    elif verdict == "does-not-guard":
        item.update({
            "kind": "write-not-read-back",
            "evidence": {"line": line_of(IT, ".statusCode(302);"), "text": ".statusCode(302);"},
            "product": {"file": CONTROLLER, "line": line_of(CONTROLLER, "owners.save(owner);"),
                        "text": "owners.save(owner);"},
            "surviving_defect": "save 호출을 지운다", "why": "상태 코드만 본다", "fix": "값을 확인한다",
            "confidence": "high"})
    return item


def raw_run(verdict, files=None):
    return {"skill": "claim-mutation-judge", "mode": "judge", "profile": "restassured-blackbox",
            "scope": {"files": [IT] if files is None else files}, "tests": [good_entry(verdict)]}


def imports_of(path):
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    modules = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names}
    modules |= {node.module.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module}
    return modules


class ExtractJsonTest(unittest.TestCase):
    def test_extract_json_fenced(self):
        text = 'note\n```json\n{"scope": {"files": []}, "tests": []}\n```\nbye'
        self.assertEqual(jr.extract_json(text), {"scope": {"files": []}, "tests": []})

    def test_extract_json_rejects_wrong_shapes(self):
        for text in ("[]", '{"scope": {"files": []}, "tests": {}}', "nope", '{"tests": []}',
                     '{"scope": {"files": "a"}, "tests": []}', '{"scope": {"files": [1]}, "tests": []}'):
            with self.assertRaises(ValueError, msg=text):
                jr.extract_json(text)


class FindTestMethodsTest(unittest.TestCase):
    def test_find_test_methods_java(self):
        names = [name for name, _ in jr.find_test_methods("\n".join(fixture_lines(IT)), ".java")]
        self.assertEqual(names, ["updatePersists", "createReturnsId", "invalidAmount", "skipped"])

    def test_declaration_line_is_the_method_line(self):
        methods = dict(jr.find_test_methods("\n".join(fixture_lines(IT)), ".java"))
        self.assertEqual(methods["invalidAmount"], line_of(IT, "void invalidAmount("))

    def test_find_test_methods_unknown_extension(self):
        self.assertIsNone(jr.find_test_methods("def test_ok(): pass", ".py"))

    def test_text_block_and_unterminated_string_keep_line_numbers(self):
        source = ('class A {\n  String a = """\n    @Test void fake() {}\n    """;\n'
                  '  String b = "unterminated\n  @Test\n  void real() {}\n}\n')
        self.assertEqual(jr.find_test_methods(source, ".java"), [("real", 7)])

    def test_annotation_after_a_modifier(self):
        source = ('class A {\n  @Test public @SuppressWarnings("unchecked") void first() {}\n'
                  '  @ParameterizedTest\n  public static @ValueSource(strings = {"a"}) void second(String s) {}\n}\n')
        self.assertEqual(jr.find_test_methods(source, ".java"), [("first", 2), ("second", 4)])

    def test_escaped_quotes_inside_a_text_block(self):
        source = ('class A {\n  String a = """\n    \\""" @Test void fake() {}\n    """;\n'
                  '  @Test\n  void real() {}\n}\n')
        self.assertEqual(jr.find_test_methods(source, ".java"), [("real", 6)])

    def test_method_name_may_start_with_a_non_ascii_letter(self):
        source = "class A {\n  @Test\n  void 잡이_성공하고_적재된다() throws Exception {}\n}\n"
        self.assertEqual(jr.find_test_methods(source, ".java"), [("잡이_성공하고_적재된다", 3)])

    def test_annotation_on_a_field_is_not_a_method(self):
        self.assertEqual(jr.find_test_methods("class A {\n  @Test int x = 1;\n  void later() {}\n}\n", ".java"), [])


class PathTest(unittest.TestCase):
    def test_inside_root(self):
        self.assertIsNone(jr.inside_root(ROOT, "/etc/hosts"))
        self.assertIsNone(jr.inside_root(ROOT, "../x"))
        self.assertIsNone(jr.inside_root(ROOT, ""))
        self.assertTrue(jr.inside_root(ROOT, "./" + CONTROLLER))
        self.assertTrue(jr.inside_root(ROOT, "src/../" + CONTROLLER))

    def test_sibling_folder_with_same_prefix_is_outside(self):
        with tempfile.TemporaryDirectory() as work:
            os.makedirs(os.path.join(work, "repo"))
            os.makedirs(os.path.join(work, "repo-other"))
            self.assertIsNone(jr.inside_root(os.path.join(work, "repo"), "../repo-other/A.java"))

    def test_is_test_code(self):
        self.assertTrue(jr.is_test_code("src/test/java/api/ApiSupport.java", set(), []))
        self.assertFalse(jr.is_test_code("scripts/Tool.java", set(), []))
        self.assertTrue(jr.is_test_code("scripts/Tool.java", set(), ["src/main"]))
        self.assertTrue(jr.is_test_code("a/B.java", {"a/B.java"}, []))
        self.assertTrue(jr.is_test_code("a/B.java", {"a/B.java"}, ["a"]))
        self.assertTrue(jr.is_test_code("src/main/java/demo/it/Service.java", set(), []))
        self.assertFalse(jr.is_test_code("src/main/java/demo/it/Service.java", set(), ["src/main"]))
        self.assertTrue(jr.is_test_code("src/mainline/A.java", set(), ["src/main"]))
        for whole in (".", "./"):
            self.assertFalse(jr.is_test_code("src/test/java/api/ApiSupport.java", set(), [whole]))
            self.assertTrue(jr.is_test_code("a/B.java", {"a/B.java"}, [whole]))

    def test_req_026_never_opens_outside_root(self):
        """REQ-026: no file outside --root is opened while verifying or looking for missing verdicts."""
        with tempfile.TemporaryDirectory() as work:
            repo = os.path.join(work, "repo")
            shutil.copytree(ROOT, repo)
            secret = os.path.join(work, "Secret.java")
            with open(secret, "w", encoding="utf-8") as handle:
                handle.write("class Secret {}\n")
            link = "src/main/java/demo/Link.java"
            os.symlink(secret, os.path.join(repo, link))

            def citing(product_file=CONTROLLER, evidence_file=None):
                item = good_entry("does-not-guard")
                item["product"]["file"] = product_file
                if evidence_file:
                    item["evidence"]["file"] = evidence_file
                return item

            entries = [citing(product_file=secret), citing(product_file="../Secret.java"),
                       citing(product_file=link), citing(evidence_file="../Secret.java"),
                       dict(good_entry("guards"), file="../Secret.java")]
            run = {"scope": {"files": [IT, "../Secret.java", secret, link]}, "tests": entries}
            opened = []
            real_open = builtins.open

            def recording_open(file, *args, **kwargs):
                opened.append(os.path.realpath(file))
                return real_open(file, *args, **kwargs)

            with mock.patch.object(builtins, "open", recording_open):
                verified, dropped = jr.verify_run(run, repo, [])
                jr.find_missing(run["scope"]["files"], repo, set())
            repo_real = os.path.realpath(repo)
            self.assertTrue(opened)
            for path in opened:
                self.assertEqual(os.path.commonpath([repo_real, path]), repo_real, path)
            self.assertEqual(verified, [])
            self.assertEqual(len(dropped), len(entries))


class ValidateEntryTest(unittest.TestCase):
    def test_good_entries(self):
        for verdict in ("guards", "does-not-guard"):
            self.assertIsNone(jr.validate_entry(good_entry(verdict)))

    def test_blank_evidence_is_invalid(self):
        entry = good_entry("does-not-guard")
        entry["evidence"]["text"] = "   "
        self.assertIn("evidence", jr.validate_entry(entry))

    def test_boolean_is_not_a_line_number(self):
        self.assertIn("line", jr.validate_entry(dict(good_entry("guards"), line=True)))

    def test_empty_confirmation_command_is_allowed(self):
        entry = dict(good_entry("does-not-guard"), confirmation={"status": "not-run", "command": "", "note": ""})
        self.assertIsNone(jr.validate_entry(entry))

    def test_unknown_confirmation_status(self):
        entry = dict(good_entry("does-not-guard"), confirmation={"status": "done"})
        self.assertIn("confirmation", jr.validate_entry(entry))

    def test_non_object(self):
        self.assertTrue(jr.validate_entry("guards"))


class EvidenceTest(unittest.TestCase):
    def test_matches_line_order(self):
        lines = ["x", "same", "y", "same", "z"]
        self.assertEqual(jr.matches_line(lines, 3, "same"), 2)
        self.assertEqual(jr.matches_line(lines, 4, "same"), 4)
        self.assertIsNone(jr.matches_line(lines, 3, "nope"))
        self.assertIsNone(jr.matches_line(lines, 3, "  "))

    def test_whitespace_runs_are_collapsed(self):
        self.assertEqual(jr.matches_line(["  owners.save( owner )  ;"], 1, "owners.save(  owner ) ;"), 1)
        self.assertIsNone(jr.matches_line(["owners.save(owner);"], 1, "owners.save( owner );"))

    def test_crlf_and_bad_bytes(self):
        with tempfile.TemporaryDirectory() as work:
            shutil.copytree(ROOT, os.path.join(work, "repo"))
            repo = os.path.join(work, "repo")
            product = "src/main/java/demo/Crlf.java"
            with open(os.path.join(repo, product), "wb") as handle:
                handle.write(b"class Crlf {\r\n  // \xff\xfe broken bytes\r\n  int limit = 30;\r\n}\r\n")
            entry = good_entry("does-not-guard")
            entry["product"] = {"file": product, "line": 3, "text": "int limit = 30;"}
            verified, dropped = jr.verify_run({"scope": {"files": [IT]}, "tests": [entry]}, repo, [])
            self.assertEqual(dropped, [])
            self.assertEqual(verified[0]["verdict"], "does-not-guard")


class MergeTest(unittest.TestCase):
    def test_path_spelling_merges(self):
        first, second = raw_run("guards"), raw_run("guards")
        second["tests"][0]["file"] = "./" + second["tests"][0]["file"]
        second["scope"]["files"] = ["./" + IT]
        report = jr.build_report([first, second], ROOT, 2, [])
        self.assertEqual((len(report["tests"]), len(report["disputed"])), (1, 0))
        self.assertEqual(report["scope"]["files"], [IT])

    def test_same_method_name_in_two_files(self):
        with tempfile.TemporaryDirectory() as work:
            repo = os.path.join(work, "repo")
            shutil.copytree(ROOT, repo)
            twin = "src/test/java/api/OtherIT.java"
            shutil.copyfile(os.path.join(repo, IT), os.path.join(repo, twin))
            run = raw_run("guards", files=[IT, twin])
            run["tests"].append(dict(good_entry("does-not-guard"), test="OtherIT.updatePersists", file=twin))
            report = jr.build_report([run], repo, 1, [])
            verdicts = {item["file"]: item["verdict"] for item in report["tests"]}
            self.assertEqual(verdicts, {IT: "guards", twin: "does-not-guard"})

    def test_null_fields_the_verdict_does_not_use_are_ignored(self):
        guards = dict(good_entry("guards"), evidence={"file": None}, why=None, fix=None)
        verified, dropped = jr.verify_run({"scope": {"files": [IT]}, "tests": [guards]}, ROOT, [])
        self.assertEqual(dropped, [])
        self.assertEqual(verified[0]["verdict"], "guards")

    def guards_with_product(self, **changes):
        product = {"file": CONTROLLER, "line": line_of(CONTROLLER, "owners.save(owner);"), "text": "owners.save(owner);"}
        product.update(changes)
        return dict(good_entry("guards"), product=product)

    def test_guards_may_name_the_line_the_defect_goes_in(self):
        verified, dropped = jr.verify_run({"scope": {"files": [IT]}, "tests": [self.guards_with_product()]}, ROOT, [])
        self.assertEqual((dropped, verified[0]["verdict"]), ([], "guards"))
        self.assertEqual(verified[0]["product"]["text"], "owners.save(owner);")

    def test_guards_product_line_that_is_not_there_is_dropped(self):
        entry = self.guards_with_product(text="no such line")
        verified, dropped = jr.verify_run({"scope": {"files": [IT]}, "tests": [entry]}, ROOT, [])
        self.assertEqual(verified[0]["verdict"], "cannot-judge")
        self.assertIn("product가 그 줄에 없다", dropped[0]["reason"])

    def test_guards_product_in_test_code_is_dropped(self):
        entry = self.guards_with_product(file=IT, line=1, text="package")
        verified, dropped = jr.verify_run({"scope": {"files": [IT]}, "tests": [entry]}, ROOT, [])
        self.assertEqual(verified[0]["verdict"], "cannot-judge")
        self.assertIn("테스트 코드", dropped[0]["reason"])

    def test_unread_that_is_not_a_list_is_ignored(self):
        for value in (True, 1, "x", {"file": "a"}):
            run = raw_run("guards")
            run["unread"] = value
            self.assertEqual(jr.build_report([run], ROOT, 1, [])["unread"], [])

    def test_unread_file_with_unknown_extension_is_listed_once(self):
        run = raw_run("guards", files=[IT, "pytests/test_sample.py"])
        run["unread"] = [{"file": "pytests/test_sample.py", "reason": "프로필 없음"}]
        report = jr.build_report([run], ROOT, 1, [])
        self.assertEqual(report["unread"], [{"file": "pytests/test_sample.py", "reason": "프로필 없음"}])
        self.assertEqual(report["unchecked_files"], [])

    def test_unread_is_normalized_deduplicated_and_sorted(self):
        first, second = raw_run("guards"), raw_run("guards")
        first["unread"] = [{"file": "./b/B.java", "reason": "프로필 없음"}, "junk", {"file": "a/A.java"}]
        second["unread"] = [{"file": "b/B.java", "reason": "다른 이유"}, {"file": "a/A.java", "reason": "프로필 없음"}]
        report = jr.build_report([first, second], ROOT, 2, [])
        self.assertEqual(report["unread"], [{"file": "a/A.java", "reason": "프로필 없음"},
                                            {"file": "b/B.java", "reason": "프로필 없음"}])


class ReportDetailsTest(unittest.TestCase):
    def report(self, notes):
        runs = []
        for note in notes:
            run = raw_run("guards")
            if note:
                run["tests"][0]["note"] = note
            runs.append(run)
        report = jr.build_report(runs, ROOT, len(runs), [])
        return report, jr.render_markdown(report)

    def test_header_counts_tests_in_scope_and_judged(self):
        report, text = self.report(["", ""])
        self.assertEqual(report["summary"]["judged"], 1)
        self.assertGreaterEqual(report["summary"]["tests_in_scope"], 1)
        self.assertIn("테스트 메서드 %d개 중 1개 판정" % report["summary"]["tests_in_scope"], text)

    def test_notes_that_differ_between_runs_are_all_shown(self):
        report, text = self.report(["첫 번째 비고", "두 번째 비고"])
        self.assertIn("[1회차] 첫 번째 비고", text)
        self.assertIn("[2회차] 두 번째 비고", text)
        self.assertEqual(report["summary"]["guards_with_note"], 1)
        self.assertIn("지킴 1 (비고 있음 1)", text)

    def test_same_note_is_shown_once_without_run_labels(self):
        _, text = self.report(["같은 비고", "같은 비고"])
        self.assertEqual(text.count("같은 비고"), 1)
        self.assertNotIn("[1회차]", text)

    def test_a_note_only_one_run_wrote_is_labelled(self):
        _, text = self.report(["하나만 쓴 비고", ""])
        self.assertIn("[1회차] 하나만 쓴 비고", text)

    def test_no_note_no_marker_in_the_header(self):
        report, text = self.report(["", ""])
        self.assertEqual(report["summary"]["guards_with_note"], 0)
        self.assertNotIn("비고 있음", text)


class GuardsConfirmationTest(unittest.TestCase):
    def run_with(self, status):
        run = raw_run("guards")
        run["tests"][0]["confirmation"] = {"status": status, "note": "결함을 넣고 돌림"}
        run["mode"] = "confirm"
        return jr.build_report([run], ROOT, 1, [])

    def test_confirmed_guard_stays_a_guard_and_shows_in_the_table(self):
        report = self.run_with("confirmed")
        text = jr.render_markdown(report)
        self.assertEqual(report["summary"]["guards"], 1)
        self.assertIn("실행으로 확인(실패함)", text)
        self.assertEqual(report["summary"]["confirmations"], {"confirmed": 1})

    def test_refuted_guard_moves_to_the_refuted_section(self):
        report = self.run_with("refuted")
        text = jr.render_markdown(report)
        self.assertEqual((report["summary"]["guards"], report["summary"]["refuted"]), (0, 1))
        self.assertIn("지킴으로 판정", text)

    def test_unrun_guard_says_so(self):
        text = jr.render_markdown(self.run_with("not-run"))
        self.assertIn("실행 안 함", text)


class ConfirmationOutranksVotesTest(unittest.TestCase):
    def runs(self, first, second, status):
        a, b = raw_run(first), raw_run(second)
        for run, verdict in ((a, first), (b, second)):
            if verdict == "does-not-guard" and status:
                run["tests"][0]["confirmation"] = {"status": status, "note": "실행함"}
        return jr.build_report([a, b], ROOT, 2, [])

    def test_split_vote_resolved_by_a_confirmed_defect(self):
        report = self.runs("does-not-guard", "guards", "confirmed")
        self.assertEqual([item["verdict"] for item in report["tests"]], ["does-not-guard"])
        self.assertEqual(report["disputed"], [])
        self.assertEqual(report["tests"][0]["agree"], "1/2")

    def test_split_vote_resolved_by_a_refuted_defect(self):
        report = self.runs("does-not-guard", "guards", "refuted")
        self.assertEqual(report["tests"], [])
        self.assertEqual(len(report["refuted"]), 1)
        self.assertEqual(report["disputed"], [])

    def test_split_vote_without_a_confirmation_stays_disputed(self):
        report = self.runs("does-not-guard", "guards", None)
        self.assertEqual(len(report["disputed"]), 1)
        self.assertEqual(report["tests"], [])

    def test_inconclusive_confirmation_does_not_decide(self):
        report = self.runs("does-not-guard", "guards", "inconclusive")
        self.assertEqual(len(report["disputed"]), 1)


class MainTest(unittest.TestCase):
    def run_main(self, runs, *args):
        with tempfile.TemporaryDirectory() as work:
            paths = []
            for number, run in enumerate(runs):
                paths.append(os.path.join(work, f"run{number}.json"))
                with open(paths[-1], "w", encoding="utf-8") as handle:
                    json.dump(run, handle)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = jr.main(paths + ["--root", ROOT, *args])
                except SystemExit as stop:
                    code = stop.code
            return code, out.getvalue(), err.getvalue()

    def test_min_agree_out_of_range(self):
        for value in ("0", "3"):
            code, _, err = self.run_main([raw_run("guards"), raw_run("guards")], "--min-agree", value)
            self.assertEqual(code, 2)
            self.assertIn("--min-agree", err)

    def test_product_root_outside_root_is_refused(self):
        code, _, err = self.run_main([raw_run("guards")], "--product-root", "../elsewhere")
        self.assertEqual(code, 2)
        self.assertIn("--product-root", err)

    def test_root_that_is_not_a_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "run.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(raw_run("guards"), handle)
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = jr.main([path, "--root", os.path.join(work, "nope"), "--allow-empty"])
        self.assertEqual(code, 2)
        self.assertIn("--root", err.getvalue())

    def test_unwritable_output_path_is_exit_2(self):
        code, _, err = self.run_main([raw_run("guards")], "--out-md", os.path.join(ROOT, "no-such-dir", "o.md"))
        self.assertEqual(code, 2)
        self.assertIn("judge_report:", err)

    def test_summary_line(self):
        with tempfile.TemporaryDirectory() as work:
            code, out, _ = self.run_main([raw_run("guards")], "--out-json", os.path.join(work, "o.json"))
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "claim-mutation-judge: 1 guards, 0 does-not-guard, 0 untestable, 0 cannot-judge, "
                                      "0 refuted, 0 disputed, 3 missing, 0 dropped (1 runs, min-agree 1)")


class StdlibOnlyTest(unittest.TestCase):
    def test_req_016_stdlib_only(self):
        """REQ-016: the script imports only the standard library, and so do its tests."""
        self.assertEqual(imports_of(SCRIPT) - ALLOWED_IMPORTS, set())
        for name in ("test_judge_report.py", "test_judge_skill_files.py", "judge_e2e_cases.py"):
            path = os.path.join(REPO_ROOT, "tests", name)
            if os.path.isfile(path):
                self.assertEqual(imports_of(path) - ALLOWED_IMPORTS - TEST_ONLY_IMPORTS, set(), name)


if __name__ == "__main__":
    unittest.main()
