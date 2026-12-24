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


def defect(expect="pass", **over):
    item = {"defect": "save 호출을 지운다", "expect": expect,
            "product": {"file": CONTROLLER, "line": line_of(CONTROLLER, "owners.save(owner);"), "text": "owners.save(owner);"},
            "assertion": {"line": line_of(IT, ".statusCode(302);"), "text": ".statusCode(302);"},
            "why": "수정 뒤 GET이 상태 코드만 본다"}
    if expect == "pass":
        item.update({"kind": "write-not-read-back", "fix": "수정 뒤 GET에서 바꾼 값을 확인한다"})
    item.update(over)
    item.setdefault("mutated", "(변경) " + item["defect"])
    return item


def test_entry(*defects, **over):
    item = {"test": "OwnerApiIT.updatePersists", "file": IT, "line": line_of(IT, "void updatePersists()"),
            "claim": "수정하면 저장된다", "defects": list(defects) or [defect()]}
    item.update(over)
    return item


def raw_run(*tests, files=None, **top):
    run = {"skill": "claim-mutation-judge", "profile": "restassured-blackbox",
           "scope": {"files": [IT] if files is None else files}, "tests": list(tests) or [test_entry()]}
    run.update(top)
    return run


def candidate_id(item=None, defect_=None):
    item = item or test_entry()
    return jr.candidate_id(item, defect_ or item["defects"][0])


def record(result="passed", runs=3, passed=None, **over):
    item = {"id": candidate_id(), "result": result, "runs": runs}
    item["passed"] = (runs if result == "passed" else 0) if passed is None else passed
    if result == "failed":
        item["failed_at"] = {"line": line_of(IT, ".statusCode(302);"), "text": ".statusCode(302);"}
    item.update(over)
    return item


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


class NeverOpensOutsideRootTest(unittest.TestCase):
    def test_req_026_never_opens_outside_root(self):
        """REQ-026: no file outside --root is opened while verifying or looking for missing tests."""
        with tempfile.TemporaryDirectory() as work:
            repo = os.path.join(work, "repo")
            shutil.copytree(ROOT, repo)
            secret = os.path.join(work, "Secret.java")
            with open(secret, "w", encoding="utf-8") as handle:
                handle.write("class Secret {}\n")
            link = "src/main/java/demo/Link.java"
            os.symlink(secret, os.path.join(repo, link))
            tests = [test_entry(defect(product=dict(defect()["product"], file=secret))),
                     test_entry(defect(product=dict(defect()["product"], file="../Secret.java"))),
                     test_entry(defect(product=dict(defect()["product"], file=link))),
                     test_entry(defect(assertion={"file": "../Secret.java", "line": 1, "text": "class"})),
                     test_entry(file="../Secret.java")]
            run = {"scope": {"files": [IT, "../Secret.java", secret, link]}, "tests": tests}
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
            self.assertEqual(sum(len(item.get("defects", [])) for item in verified), 0)
            self.assertGreaterEqual(len(dropped), len(tests))


class ValidateTest(unittest.TestCase):
    def test_good_entries(self):
        self.assertIsNone(jr.validate_test(test_entry()))
        self.assertIsNone(jr.validate_test(test_entry(defects=None) if False else {
            "test": "A.b", "file": IT, "line": 1, "claim": "x", "reason": "처리 코드를 찾지 못했다"}))
        self.assertIsNone(jr.validate_defect(defect("pass")))
        self.assertIsNone(jr.validate_defect(defect("fail")))

    def test_test_entry_needs_defects_or_a_reason(self):
        item = test_entry()
        del item["defects"]
        self.assertIn("defects 또는 reason", jr.validate_test(item))
        self.assertIn("defects", jr.validate_test(test_entry(defects=[])))

    def test_bad_defects(self):
        for change in ({"expect": "maybe"}, {"defect": ""}, {"why": None}, {"mutated": ""}, {"product": {"line": 1, "text": "x"}},
                       {"assertion": {"line": 0, "text": "x"}}):
            self.assertTrue(jr.validate_defect(dict(defect("fail"), **change)), change)

    def test_a_defect_the_test_lets_through_needs_a_fix(self):
        item = defect("pass")
        del item["fix"]
        self.assertIn("fix", jr.validate_defect(item))

    def test_unknown_kind_becomes_other(self):
        item = defect("pass", kind="brand-new-kind")
        self.assertIsNone(jr.validate_defect(item))
        self.assertEqual(item["kind"], "other")

    def test_confirmation_records(self):
        self.assertIsNone(jr.validate_confirmation(record()))
        for change in ({"result": "maybe"}, {"id": ""}, {"runs": -1}, {"passed": "x"}, {"note": 3},
                       {"failed_at": {"line": 0, "text": "x"}}):
            self.assertTrue(jr.validate_confirmation(dict(record(), **change)), change)


class VerifyRunTest(unittest.TestCase):
    def verify(self, *tests, **top):
        return jr.verify_run(raw_run(*tests, **top), ROOT, [])

    def test_good_run(self):
        tests, dropped = self.verify()
        self.assertEqual(dropped, [])
        self.assertEqual(len(tests[0]["defects"]), 1)

    def test_line_numbers_are_corrected_within_two_lines(self):
        shifted = defect(product=dict(defect()["product"], line=defect()["product"]["line"] + 2))
        tests, dropped = self.verify(test_entry(shifted))
        self.assertEqual(dropped, [])
        self.assertEqual(tests[0]["defects"][0]["product"]["line"], defect()["product"]["line"])

    def test_product_line_that_is_not_there_drops_the_defect_and_leaves_a_reason(self):
        tests, dropped = self.verify(test_entry(defect(product=dict(defect()["product"], text="no such line"))))
        self.assertIn("product가 그 줄에 없다", dropped[0]["reason"])
        self.assertNotIn("defects", tests[0])
        self.assertIn("근거", tests[0]["reason"])

    def test_assertion_line_that_is_not_there_is_dropped(self):
        tests, dropped = self.verify(test_entry(defect(assertion={"line": 19, "text": "nothing like this"})))
        self.assertIn("assertion이 그 줄에 없다", dropped[0]["reason"])

    def test_product_in_test_code_is_dropped(self):
        bad = defect(product={"file": IT, "line": 1, "text": "package"})
        tests, dropped = self.verify(test_entry(bad))
        self.assertIn("테스트 코드", dropped[0]["reason"])

    def test_one_bad_defect_does_not_drop_the_good_one(self):
        bad = defect(product=dict(defect()["product"], text="no such line"))
        tests, dropped = self.verify(test_entry(bad, defect("fail")))
        self.assertEqual(len(tests[0]["defects"]), 1)
        self.assertEqual(len(dropped), 1)

    def test_file_outside_scope_is_dropped(self):
        tests, dropped = self.verify(test_entry(), files=["src/test/java/api/FormsIT.java"])
        self.assertEqual(tests, [])
        self.assertIn("범위 밖", dropped[0]["reason"])

    def test_unknown_method_is_dropped(self):
        tests, dropped = self.verify(test_entry(test="OwnerApiIT.nothingLikeIt"))
        self.assertEqual(tests, [])
        self.assertIn("메서드를 찾지 못함", dropped[0]["reason"])

    def test_same_test_twice_in_one_run_is_dropped(self):
        tests, dropped = self.verify(test_entry(), test_entry())
        self.assertEqual(len(tests), 1)
        self.assertIn("중복", dropped[0]["reason"])

    def test_a_test_with_only_a_reason_is_kept(self):
        item = {"test": "OwnerApiIT.updatePersists", "file": IT, "line": 1, "claim": "x", "reason": "외부 라이브러리 동작"}
        tests, dropped = self.verify(item)
        self.assertEqual(dropped, [])
        self.assertEqual(tests[0]["reason"], "외부 라이브러리 동작")
        self.assertEqual(tests[0]["line"], line_of(IT, "void updatePersists()"))


class MergeTest(unittest.TestCase):
    def merged(self, *runs):
        verified = [jr.verify_run(run, ROOT, [], number)[0] for number, run in enumerate(runs, 1)]
        return jr.merge_runs(verified)

    def test_same_product_line_from_two_runs_is_one_candidate(self):
        merged = self.merged(raw_run(test_entry(defect("pass"))),
                             raw_run(test_entry(defect("fail", defect="저장 호출을 건너뛴다", mutated="(변경) save 호출을 지운다"))))
        (test,) = merged.values()
        self.assertEqual(len(test["candidates"]), 1)
        candidate = next(iter(test["candidates"].values()))
        self.assertEqual([entry["expect"] for entry in candidate["predicted"]], ["pass", "fail"])
        self.assertEqual(candidate["id"], candidate_id())

    def test_different_product_lines_are_two_candidates(self):
        other = defect("fail", product={"file": CONTROLLER, "line": line_of(CONTROLLER, "owner.setId(ownerId);"),
                                        "text": "owner.setId(ownerId);"})
        merged = self.merged(raw_run(test_entry(defect("pass"))), raw_run(test_entry(other)))
        (test,) = merged.values()
        self.assertEqual(len(test["candidates"]), 2)

    def test_different_notes_are_kept_once_each(self):
        merged = self.merged(raw_run(test_entry(defect("pass", note="가"))), raw_run(test_entry(defect("pass", note="가"))),
                             raw_run(test_entry(defect("pass", note="나"))))
        candidate = next(iter(next(iter(merged.values()))["candidates"].values()))
        self.assertEqual(candidate["notes"], ["가", "나"])


class VerdictTest(unittest.TestCase):
    def report(self, records, *tests):
        return jr.build_report([raw_run(*tests)], ROOT, [], records)

    def verdict(self, records, *tests):
        return self.report(records, *tests)["tests"][0]["verdict"]

    def test_no_records_means_unverified(self):
        report = self.report([])
        self.assertEqual(report["tests"][0]["verdict"], "unverified")
        self.assertIn("실행하지 않음", report["tests"][0]["reason"])
        self.assertEqual(report["summary"]["executed"], 0)

    def test_a_defect_that_passed_is_does_not_guard(self):
        self.assertEqual(self.verdict([record("passed")]), "does-not-guard")

    def test_a_defect_that_failed_is_guards(self):
        self.assertEqual(self.verdict([record("failed", runs=3, passed=0)]), "guards")

    def test_one_surviving_defect_outweighs_a_caught_one(self):
        other = defect("fail", product={"file": CONTROLLER, "line": line_of(CONTROLLER, "owner.setId(ownerId);"),
                                        "text": "owner.setId(ownerId);"})
        item = test_entry(defect("pass"), other)
        other_id = jr.candidate_id(item, other)
        records = [record("failed", passed=0), dict(record("passed"), id=other_id)]
        self.assertEqual(self.verdict(records, item), "does-not-guard")

    def test_inconclusive_and_not_run_stay_unverified_with_the_note(self):
        for result in ("inconclusive", "not-run"):
            report = self.report([record(result, runs=0, passed=0, note="서비스가 뜨지 않음")])
            self.assertEqual(report["tests"][0]["verdict"], "unverified")
            self.assertIn("서비스가 뜨지 않음", report["tests"][0]["reason"])

    def test_unknown_id_is_dropped(self):
        report = self.report([dict(record(), id="nope")])
        self.assertEqual(report["summary"]["dropped"], 1)
        self.assertEqual(report["tests"][0]["verdict"], "unverified")

    def test_a_record_that_does_not_add_up_is_inconclusive(self):
        cases = [record("passed", runs=3, passed=2), record("failed", runs=3, passed=3), record("passed", runs=1, passed=2)]
        for item in cases:
            report = self.report([item])
            self.assertEqual(report["tests"][0]["verdict"], "unverified", item)
            self.assertIn("서로 맞지 않는다", report["tests"][0]["reason"])

    def test_a_failing_line_that_is_not_there_is_inconclusive(self):
        item = dict(record("failed", passed=0), failed_at={"line": 19, "text": "nothing like this"})
        report = self.report([item])
        self.assertEqual(report["tests"][0]["verdict"], "unverified")
        self.assertIn("failed_at", report["tests"][0]["reason"])

    def test_the_readers_expectation_is_shown_but_does_not_decide(self):
        text = jr.render_markdown(self.report([record("passed")], test_entry(defect("fail"))))
        self.assertIn("읽기 예측: 실패", text)
        self.assertIn("지키지 않음", text)

    def test_a_test_with_only_a_reason_is_unverified_with_it(self):
        item = {"test": "OwnerApiIT.updatePersists", "file": IT, "line": 1, "claim": "x", "reason": "외부 라이브러리 동작"}
        report = self.report([], item)
        self.assertEqual((report["tests"][0]["verdict"], report["tests"][0]["reason"]), ("unverified", "외부 라이브러리 동작"))


class ReviewCasesTest(unittest.TestCase):
    """Cases from the review of the pull request: what must not become a verdict."""

    def report(self, records, *tests):
        return jr.build_report([raw_run(*tests)], ROOT, [], records)

    def test_two_defects_on_one_line_are_two_candidates_with_their_own_ids(self):
        first = defect("fail", defect="save 호출을 지운다", mutated="// removed")
        second = defect("pass", defect="save 전에 city를 비운다", mutated="owner.setCity(null); owners.save(owner);")
        report = jr.build_report([raw_run(test_entry(first)), raw_run(test_entry(second))], ROOT, [], [])
        defects = report["tests"][0]["defects"]
        self.assertEqual(len(defects), 2)
        self.assertEqual(len({item["id"] for item in defects}), 2)
        self.assertEqual({item["mutated"] for item in defects}, {"// removed", "owner.setCity(null); owners.save(owner);"})

    def test_the_second_defect_is_run_and_shown(self):
        first = dict(defect("fail"), mutated="// removed")
        second = dict(defect("pass", defect="city를 비운다"), mutated="owner.setCity(null); owners.save(owner);")
        runs = [raw_run(test_entry(first)), raw_run(test_entry(second))]
        ids = [item["id"] for item in jr.build_report(runs, ROOT, [], [])["tests"][0]["defects"]]
        records = [dict(record("failed", runs=3, passed=0), id=ids[0]), dict(record("passed"), id=ids[1])]
        text = jr.render_markdown(jr.build_report(runs, ROOT, [], records))
        self.assertIn("city를 비운다", text)
        self.assertIn("owner.setCity(null)", text)

    def test_the_same_line_and_the_same_change_is_one_candidate(self):
        one = dict(defect("fail"), mutated="// removed")
        two = dict(defect("pass", defect="호출 삭제"), mutated="//   removed")
        report = jr.build_report([raw_run(test_entry(one)), raw_run(test_entry(two))], ROOT, [], [])
        self.assertEqual(len(report["tests"][0]["defects"]), 1)

    def test_a_passed_record_without_a_run_count_is_inconclusive(self):
        for item in (record("passed", runs=0, passed=0), {"id": candidate_id(), "result": "passed"},
                     {"id": candidate_id(), "result": "passed", "runs": 3}):
            report = self.report([item], test_entry(defect("pass")))
            self.assertEqual(report["tests"][0]["verdict"], "unverified", item)

    def test_a_failed_record_needs_runs_passed_and_the_failing_line(self):
        for item in ({"id": candidate_id(), "result": "failed"}, {"id": candidate_id(), "result": "failed", "runs": 3, "passed": 0},
                     {"id": candidate_id(), "result": "failed", "runs": 3}):
            self.assertEqual(self.report([item])["tests"][0]["verdict"], "unverified", item)

    def test_two_records_for_one_candidate_are_not_used(self):
        for records in ([record("passed"), record("failed", runs=3, passed=0)],
                        [record("failed", runs=3, passed=0), record("passed")]):
            report = self.report(records)
            self.assertEqual(report["tests"][0]["verdict"], "unverified")
            self.assertEqual(len(report["dropped"]), 1)
            self.assertIn("둘 이상", report["dropped"][0]["reason"])


class ReportDetailsTest(unittest.TestCase):
    def test_header_counts_tests_in_scope_and_judged(self):
        report = jr.build_report([raw_run()], ROOT, [], [record("passed")])
        text = jr.render_markdown(report)
        self.assertEqual(report["summary"]["judged"], 1)
        self.assertGreaterEqual(report["summary"]["tests_in_scope"], 1)
        self.assertIn("테스트 메서드 %d개 중 1개 대상" % report["summary"]["tests_in_scope"], text)
        self.assertIn("결함 후보 1개 중 1개를 실행함", text)

    def test_guards_table_shows_the_failing_assertion_and_runs(self):
        text = jr.render_markdown(jr.build_report([raw_run(test_entry(defect("fail")))], ROOT, [],
                                                  [record("failed", runs=3, passed=0)]))
        self.assertIn("## 지킴", text)
        self.assertIn(".statusCode(302);", text)
        self.assertIn("실패함 (3번 중 0번 통과)", text)

    def test_does_not_guard_section_has_defect_assertion_reason_and_fix(self):
        text = jr.render_markdown(jr.build_report([raw_run()], ROOT, [], [record("passed")]))
        for needle in ("## 지키지 않음", "owners.save(owner);", "수정 뒤 GET이 상태 코드만 본다", "고치는 방법",
                       "3번 중 3번 통과", "write-not-read-back"):
            self.assertIn(needle, text)

    def test_missing_tests_are_listed(self):
        report = jr.build_report([raw_run()], ROOT, [], [])
        self.assertEqual({item["test"] for item in report["missing"]},
                         {"OwnerApiIT.createReturnsId", "OwnerApiIT.invalidAmount", "OwnerApiIT.skipped"})

    def test_unread_files_are_listed_once(self):
        run = raw_run(unread=[{"file": "src/test/java/demo/PriceCalculatorTest.java", "reason": "프로필 없음"}])
        report = jr.build_report([run], ROOT, [], [])
        self.assertEqual(report["unread"], [{"file": "src/test/java/demo/PriceCalculatorTest.java", "reason": "프로필 없음"}])

    def test_candidate_ids_are_stable_and_unique(self):
        report = jr.build_report([raw_run(), raw_run()], ROOT, [], [])
        ids = [c["id"] for item in report["tests"] for c in item["defects"]]
        self.assertEqual(ids, [candidate_id()])


class MainTest(unittest.TestCase):
    def run_main(self, runs, *args, records=None):
        with tempfile.TemporaryDirectory() as work:
            paths = []
            for number, run in enumerate(runs):
                paths.append(os.path.join(work, f"run{number}.json"))
                with open(paths[-1], "w", encoding="utf-8") as handle:
                    json.dump(run, handle)
            extra = []
            if records is not None:
                path = os.path.join(work, "confirmations.json")
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump({"confirmations": records}, handle)
                extra = ["--confirmations", path]
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = jr.main(paths + ["--root", ROOT, *extra, *args])
                except SystemExit as stop:
                    code = stop.code
            return code, out.getvalue(), err.getvalue()

    def test_min_agree_is_gone(self):
        code, _, err = self.run_main([raw_run()], "--min-agree", "2")
        self.assertEqual(code, 2)
        self.assertIn("--min-agree", err)

    def test_product_root_outside_root_is_refused(self):
        code, _, err = self.run_main([raw_run()], "--product-root", "../elsewhere")
        self.assertEqual(code, 2)
        self.assertIn("--product-root", err)

    def test_root_that_is_not_a_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "run.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(raw_run(), handle)
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = jr.main([path, "--root", os.path.join(work, "nope"), "--allow-empty"])
        self.assertEqual(code, 2)
        self.assertIn("--root", err.getvalue())

    def test_unwritable_output_path_is_exit_2(self):
        code, _, err = self.run_main([raw_run()], "--out-md", os.path.join(ROOT, "no-such-dir", "o.md"))
        self.assertEqual(code, 2)
        self.assertIn("judge_report:", err)

    def test_confirmations_file_that_is_not_json_is_exit_2(self):
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "run.json")
            bad = os.path.join(work, "c.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(raw_run(), handle)
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("not json")
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = jr.main([path, "--root", ROOT, "--confirmations", bad])
        self.assertEqual(code, 2)

    def test_summary_line(self):
        with tempfile.TemporaryDirectory() as work:
            code, out, _ = self.run_main([raw_run()], "--out-json", os.path.join(work, "o.json"), records=[record("passed")])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "claim-mutation-judge: 0 guards, 1 does-not-guard, 0 unverified, 3 missing, "
                                      "0 dropped (1 of 1 defects run, 1 judging runs)")

    def test_no_test_entry_in_any_run_is_exit_2_unless_allowed(self):
        empty = raw_run(files=[IT])
        empty["tests"] = []
        code, _, err = self.run_main([empty])
        self.assertEqual(code, 2)
        self.assertEqual(self.run_main([empty], "--allow-empty")[0], 0)

    def test_confirm_env_is_passed_through(self):
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "run.json")
            conf = os.path.join(work, "c.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(raw_run(), handle)
            with open(conf, "w", encoding="utf-8") as handle:
                json.dump({"confirmations": [record("passed")], "confirm_env": {"copy": "/tmp/x", "port": 1}}, handle)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                jr.main([path, "--root", ROOT, "--confirmations", conf, "--format", "json"])
        self.assertEqual(json.loads(out.getvalue())["confirm_env"], {"copy": "/tmp/x", "port": 1})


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
