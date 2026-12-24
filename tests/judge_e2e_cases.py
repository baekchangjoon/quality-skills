"""Acceptance cases for skills/claim-mutation-judge/scripts/judge_report.py.

Every case runs the script out of process against a throwaway copy of
tests/judge-fixtures/repo and checks its exit code and output. Each docstring
names the acceptance test from the traceability matrices in
docs/superpowers/requirements/2026-12-24-claim-mutation-judge-requirements.md (REQ-1xx)
and, for what that change left alone, 2026-12-23-judge-tests-requirements.md (REQ-0xx).

Run through tests/judge-selftest.sh. The file name does not match test_*.py on
purpose, so the unit-test discovery step does not run these a second time.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO_ROOT, "skills", "claim-mutation-judge", "scripts", "judge_report.py")
FIXTURE = os.path.join(REPO_ROOT, "tests", "judge-fixtures", "repo")
EXPECTED_MD = os.path.join(REPO_ROOT, "tests", "expected", "claim-mutation-judge-report.md")

IT = "src/test/java/api/OwnerApiIT.java"
FORMS = "src/test/java/api/FormsIT.java"
SUPPORT = "src/test/java/api/ApiSupport.java"
UNIT = "src/test/java/demo/PriceCalculatorTest.java"
CONTROLLER = "src/main/java/demo/OwnerController.java"
IT_SERVICE = "src/main/java/demo/it/Service.java"
TOOL = "scripts/Tool.java"
PY = "pytests/test_sample.py"


def line_of(relative, needle):
    """1-based number of the only line in a fixture file that contains needle."""
    with open(os.path.join(FIXTURE, relative), encoding="utf-8") as handle:
        hits = [number for number, text in enumerate(handle.read().splitlines(), 1) if needle in text]
    assert len(hits) == 1, (relative, needle, hits)
    return hits[0]


SAVE_LINE = line_of(CONTROLLER, "owners.save(owner);")
STATUS_LINE = line_of(IT, ".statusCode(302);")
UPDATE_LINE = line_of(IT, "void updatePersists()")
CREATE_LINE = line_of(IT, "void createReturnsId()")
HELPER_LINE = line_of(SUPPORT, "equalTo(expected)")


def run_record(verdict):
    """What a run that supports the verdict looks like."""
    record = {
        "command": "./mvnw -Dtest=OwnerApiIT#updatePersists test",
        "baseline": {"result": "pass", "tests_run": 1},
        "probe": {"request": "GET /owners/1", "before": "city=Elsewhere", "after": "city=Seoul"},
        "mutated": {"result": "pass", "tests_run": 1},
    }
    if verdict == "guards":
        record["mutated"] = {"result": "fail", "tests_run": 1, "failure": "Expected: Elsewhere, Actual: Seoul"}
        record["control"] = {"result": "pass", "tests_run": 1}
    return record


def entry(verdict, **overrides):
    """A well-formed entry for OwnerApiIT.updatePersists that matches the fixture repo."""
    item = {
        "test": "OwnerApiIT.updatePersists",
        "file": IT,
        "line": UPDATE_LINE,
        "verdict": verdict,
        "claim": "수정하면 저장된다",
    }
    if verdict in ("guards", "does-not-guard"):
        item.update({
            "evidence": {"line": STATUS_LINE, "text": ".statusCode(302);"},
            "mutation": {"file": CONTROLLER, "line": SAVE_LINE, "text": "owners.save(owner);",
                         "change": "save 호출을 지운다"},
            "run": run_record(verdict),
        })
    if verdict == "does-not-guard":
        item.update({
            "kind": "write-not-read-back",
            "why": "수정 뒤 GET이 상태 코드만 본다",
            "fix": "수정 뒤 GET에서 바꾼 값을 확인한다",
        })
    elif verdict == "unverified":
        item.update({"reason": "service-not-run", "why": "서비스가 뜨지 않았다"})
    for key, value in overrides.items():
        if value is None:
            item.pop(key, None)
        else:
            item[key] = value
    return item


def run(tests, files=None, **top):
    data = {
        "skill": "claim-mutation-judge",
        "profile": "restassured-blackbox",
        "scope": {"files": [IT] if files is None else files},
        "tests": tests,
    }
    data.update(top)
    return data


def other(method, verdict="guards", file=IT, **overrides):
    """An entry for another test method. Line 1 is corrected to the declaration by the script."""
    class_name = os.path.basename(file)[:-len(".java")]
    return entry(verdict, test=f"{class_name}.{method}", file=file, line=1, **overrides)


class JudgeReportAcceptance(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = tempfile.mkdtemp(prefix="judge-e2e-")
        self.repo = os.path.join(self.work, "repo")
        shutil.copytree(FIXTURE, self.repo)
        self.outside = os.path.join(self.work, "outside")
        os.makedirs(self.outside)
        with open(os.path.join(self.outside, "Secret.java"), "w", encoding="utf-8") as handle:
            handle.write("class Secret { String value = \"TOPSECRET\"; }\n")
        self.counter = 0

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def write_run(self, content):
        self.counter += 1
        path = os.path.join(self.work, f"run{self.counter}.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        return path

    def run_report(self, runs, *args):
        files = [self.write_run(item) for item in runs]
        done = subprocess.run([sys.executable, SCRIPT, *files, "--root", self.repo, *args],
                              capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout, done.stderr

    def report(self, runs, *args, code=0):
        actual, out, err = self.run_report(runs, *args)
        self.assertEqual(actual, code, err or out)
        return json.loads(out)

    def verdict_of(self, data, method, file=IT):
        found = [item for item in data["tests"] if item["file"] == file and item["test"].endswith("." + method)]
        self.assertEqual(len(found), 1, data["tests"])
        return found[0]

    def missing_names(self, data):
        return sorted(item["test"] for item in data["missing"])

    # ---- REQ-001 ----------------------------------------------------------

    def test_req_001_fenced_json(self):
        """REQ-001 fenced-json"""
        text = "판정 결과입니다.\n```json\n" + json.dumps(run([entry("guards")]), ensure_ascii=False) + "\n```\n끝."
        data = self.report([text])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "guards")

    def test_req_001_invalid_json(self):
        """REQ-001 invalid-json"""
        code, _, err = self.run_report(["not json"])
        self.assertEqual(code, 2)
        self.assertIn("judge_report:", err)
        self.assertIn("run1.json", err)

    def test_req_001_bad_top_level(self):
        """REQ-001 bad-top-level"""
        for content in ("[]", json.dumps({"scope": {"files": [IT]}, "tests": {}}),
                        json.dumps({"scope": {"files": IT}, "tests": []}),
                        json.dumps({"tests": []})):
            code, _, err = self.run_report([content])
            self.assertEqual(code, 2, content)
            self.assertIn("judge_report:", err, content)

    # ---- REQ-002 ----------------------------------------------------------

    def test_req_002_missing_field(self):
        """REQ-002 missing-field"""
        data = self.report([run([entry("does-not-guard", why=None), other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("why", data["dropped"][0]["reason"])

    def test_req_002_bad_types(self):
        """REQ-002 bad-types"""
        blank = entry("does-not-guard")
        blank["mutation"]["text"] = "   "
        bad = [
            dict(entry("guards"), verdict="weak"),
            entry("guards", line="70"),
            entry("guards", line=True),
            entry("does-not-guard", mutation="x"),
            blank,
            entry("guards", test="OwnerApiIT."),
        ]
        data = self.report([run(bad + [other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["dropped"]), 6)
        for item in data["dropped"]:
            self.assertTrue(item["reason"])

    def test_req_002_unknown_kind(self):
        """REQ-002 unknown-kind"""
        data = self.report([run([entry("does-not-guard", kind="weird")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["kind"]), ("does-not-guard", "other"))

    # ---- REQ-003 ----------------------------------------------------------

    def test_req_003_declaration(self):
        """REQ-003 declaration"""
        data = self.report([run([
            entry("guards", line=3),
            entry("guards", test="OwnerApiIT.ghost"),
            entry("guards", file="src/test/java/api/Gone.java"),
        ])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["line"], UPDATE_LINE)
        self.assertEqual(len(data["tests"]), 1)
        self.assertEqual(len(data["dropped"]), 2)

    def test_req_003_not_a_test_method(self):
        """REQ-003 not-a-test-method"""
        data = self.report([run([entry("guards", test="OwnerApiIT.notATest"), other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertIn("테스트 메서드", data["dropped"][0]["reason"])

    # ---- REQ-004 ----------------------------------------------------------

    def test_req_004_evidence_ok(self):
        """REQ-004 evidence-ok"""
        data = self.report([run([entry("does-not-guard")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")
        self.assertEqual(data["dropped"], [])

    # ---- REQ-005 ----------------------------------------------------------

    def test_req_005_line_slack(self):
        """REQ-005 line-slack"""
        near = entry("does-not-guard")
        near["mutation"]["line"] = SAVE_LINE + 2
        found = self.verdict_of(self.report([run([near])]), "updatePersists")
        self.assertEqual((found["verdict"], found["mutation"]["line"]), ("does-not-guard", SAVE_LINE))

        far = entry("does-not-guard")
        far["mutation"]["line"] = SAVE_LINE + 3
        data = self.report([run([far, other("createReturnsId")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "unverified")

    # ---- REQ-006 ----------------------------------------------------------

    def test_req_006_evidence_mismatch(self):
        """REQ-006 evidence-mismatch"""
        wrong = entry("does-not-guard")
        wrong["mutation"]["text"] = "owners.deleteAll();"
        data = self.report([run([wrong, other("createReturnsId")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual(found["verdict"], "unverified")
        self.assertEqual(found["reason"], "record-rejected")
        self.assertIn("mutation", found["why"])
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("mutation", data["dropped"][0]["reason"])

    # ---- REQ-007 ----------------------------------------------------------

    def assert_test_code_rejected(self, mutation, *args):
        item = entry("does-not-guard", mutation=dict(mutation, change="지운다"))
        data = self.report([run([item, other("createReturnsId")])], *args)
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual(found["verdict"], "unverified")
        self.assertIn("테스트 코드", data["dropped"][0]["reason"])

    def test_req_007_product_in_scope(self):
        """REQ-007 product-in-scope"""
        self.assert_test_code_rejected({"file": IT, "line": STATUS_LINE, "text": ".statusCode(302);"})

    def test_req_007_product_other_test(self):
        """REQ-007 product-other-test"""
        self.assert_test_code_rejected({"file": SUPPORT, "line": HELPER_LINE, "text": "equalTo(expected)"})

    def test_req_007_product_root(self):
        """REQ-007 product-root"""
        product = {"file": TOOL, "line": 3, "text": "int answer = 42;"}
        self.assert_test_code_rejected(product, "--product-root", "src/main")
        data = self.report([run([entry("does-not-guard", mutation=dict(product, change="지운다"))])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")

    def test_req_007_product_root_replaces_heuristic(self):
        """REQ-007 product-root-replaces-heuristic"""
        product = {"file": IT_SERVICE, "line": 5, "text": "int retries = 3;"}
        self.assert_test_code_rejected(product)
        data = self.report([run([entry("does-not-guard", mutation=dict(product, change="지운다"))])], "--product-root", "src/main")
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")

    # ---- REQ-103 merging ---------------------------------------------------

    def test_req_103_same_outcome(self):
        """REQ-103 same-outcome"""
        data = self.report([run([entry("does-not-guard", why="첫 실행의 이유")]),
                            run([entry("does-not-guard", why="둘째 실행의 이유")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["verified_in"], found["why"]),
                         ("does-not-guard", "2/2", "첫 실행의 이유"))
        single = self.report([run([entry("guards")])])
        self.assertEqual(self.verdict_of(single, "updatePersists")["verified_in"], "1/1")

    def test_req_103_no_majority_vote(self):
        """REQ-103 no-majority-vote"""
        data = self.report([run([entry("guards"), other("createReturnsId")]),
                            run([entry("does-not-guard"), other("createReturnsId")]),
                            run([entry("does-not-guard"), other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["disputed"]), 1)
        self.assertEqual((data["disputed"][0]["test"], data["disputed"][0]["line"]),
                         ("OwnerApiIT.updatePersists", UPDATE_LINE))
        self.assertEqual([(vote["run"], vote["verdict"]) for vote in data["disputed"][0]["votes"]],
                         [(1, "guards"), (2, "does-not-guard"), (3, "does-not-guard")])
        for vote in data["disputed"][0]["votes"]:
            self.assertEqual(vote["mutation"], f"{CONTROLLER}:{SAVE_LINE} save 호출을 지운다")

    def test_req_103_unverified_is_not_a_vote(self):
        """REQ-103 unverified-is-not-a-vote"""
        verified, not_run = run([entry("guards")]), run([entry("unverified")])
        for runs in ([verified, not_run, not_run], [not_run, not_run, verified]):
            found = self.verdict_of(self.report(copy.deepcopy(runs)), "updatePersists")
            self.assertEqual((found["verdict"], found["verified_in"]), ("guards", "1/3"))

    def test_req_103_rejected_record_is_not_a_vote(self):
        """REQ-103 rejected-record-is-not-a-vote"""
        wrong = entry("does-not-guard")
        wrong["mutation"]["text"] = "owners.deleteAll();"
        data = self.report([run([wrong]), run([entry("guards")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "guards")
        self.assertEqual(data["disputed"], [])

    def test_req_103_min_agree_is_gone(self):
        """REQ-103 min-agree-is-gone"""
        code, _, err = self.run_report([run([entry("guards")])], "--min-agree", "1")
        self.assertEqual(code, 2)
        self.assertIn("--min-agree", err)

    def test_req_008_duplicate(self):
        """REQ-008 duplicate"""
        data = self.report([run([entry("guards"), entry("does-not-guard")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "guards")
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("중복", data["dropped"][0]["reason"])

    def test_req_008_scope_union(self):
        """REQ-008 scope-union"""
        data = self.report([run([entry("guards")], files=[IT]), run([entry("guards")], files=[FORMS, IT])])
        self.assertEqual(data["scope"]["files"], sorted([IT, FORMS]))

    # ---- REQ-101 a verdict needs a run ------------------------------------

    def assert_rejected(self, item, word):
        data = self.report([run([item, other("createReturnsId")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["reason"]), ("unverified", "record-rejected"))
        self.assertIn(word, found["why"])
        self.assertIn(word, data["dropped"][0]["reason"])
        self.assertEqual(data["summary"]["unverified"], 1)

    def test_req_101_no_run_record(self):
        """REQ-101 no-run-record"""
        for verdict in ("guards", "does-not-guard"):
            self.assert_rejected(entry(verdict, run=None), "실행 기록")
            self.assert_rejected(entry(verdict, run="돌려 봤다"), "실행 기록")

    def test_req_101_missing_step(self):
        """REQ-101 missing-step"""
        steps = {"guards": ("command", "baseline", "probe", "mutated", "control"),
                 "does-not-guard": ("command", "baseline", "probe", "mutated")}
        for verdict, names in steps.items():
            for name in names:
                item = entry(verdict)
                del item["run"][name]
                self.assert_rejected(item, name)

    def test_req_101_outcome_contradicts_verdict(self):
        """REQ-101 outcome-contradicts-verdict"""
        caught, survived = entry("guards"), entry("does-not-guard")
        caught["run"]["mutated"]["result"] = "pass"
        survived["run"]["mutated"]["result"] = "fail"
        for item in (caught, survived):
            self.assert_rejected(item, "mutated")

    def test_req_101_baseline_failed(self):
        """REQ-101 baseline-failed"""
        for verdict in ("guards", "does-not-guard"):
            item = entry(verdict)
            item["run"]["baseline"]["result"] = "fail"
            self.assert_rejected(item, "baseline")

    def test_req_101_control_failed(self):
        """REQ-101 control-failed"""
        item = entry("guards")
        item["run"]["control"]["result"] = "fail"
        self.assert_rejected(item, "control")

    def test_req_101_nothing_executed(self):
        """REQ-101 nothing-executed"""
        for count in (0, None, True, "1"):
            for step in ("baseline", "mutated"):
                item = entry("does-not-guard")
                item["run"][step]["tests_run"] = count
                self.assert_rejected(item, step + ".tests_run")

    def test_req_101_defect_not_visible(self):
        """REQ-101 defect-not-visible"""
        for verdict in ("guards", "does-not-guard"):
            item = entry(verdict)
            item["run"]["probe"]["after"] = " city=Elsewhere "
            self.assert_rejected(item, "밖에서 보이지")

    def test_req_101_guards_needs_the_failure(self):
        """REQ-101 guards-needs-the-failure"""
        item = entry("guards")
        item["run"]["mutated"]["failure"] = " "
        self.assert_rejected(item, "failure")

    def test_req_101_guards_evidence_is_checked(self):
        """REQ-101 guards-evidence-is-checked"""
        item = entry("guards")
        item["evidence"]["text"] = ".statusCode(999);"
        self.assert_rejected(item, "evidence")

    def test_req_101_old_verdicts_are_dropped(self):
        """REQ-101 old-verdicts-are-dropped"""
        old = [
            {"test": "OwnerApiIT.updatePersists", "file": IT, "line": UPDATE_LINE, "verdict": "guards",
             "claim": "수정하면 저장된다", "caught_defect": "저장을 빼면 실패한다"},
            other("invalidAmount", "unverified", verdict_override="untestable"),
        ]
        old[1]["verdict"] = old[1].pop("verdict_override")
        data = self.report([run(old + [other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["dropped"]), 2)
        self.assertIn("OwnerApiIT.updatePersists", self.missing_names(data))

    # ---- REQ-102 unverified -----------------------------------------------

    def test_req_102_unverified(self):
        """REQ-102 unverified"""
        data = self.report([run([entry("unverified", reason="defect-not-visible"), other("createReturnsId")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["reason"]), ("unverified", "defect-not-visible"))
        self.assertEqual((data["summary"]["guards"], data["summary"]["does-not-guard"],
                          data["summary"]["unverified"]), (1, 0, 1))
        self.assertEqual(data["dropped"], [])

    def test_req_102_needs_a_reason(self):
        """REQ-102 needs-a-reason"""
        for field in ("reason", "why"):
            data = self.report([run([entry("unverified", **{field: None}), other("createReturnsId")])])
            self.assertIn(field, data["dropped"][0]["reason"])

    def test_req_102_unknown_reason(self):
        """REQ-102 unknown-reason"""
        data = self.report([run([entry("unverified", reason="weird"), other("createReturnsId")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["reason"], "other")

    # ---- REQ-009 ----------------------------------------------------------

    def test_req_009_missing(self):
        """REQ-009 missing"""
        data = self.report([run([entry("guards"), other("createReturnsId")])])
        self.assertEqual(self.missing_names(data), ["OwnerApiIT.invalidAmount", "OwnerApiIT.skipped"])
        for item in data["missing"]:
            self.assertEqual(item["file"], IT)
            self.assertGreater(item["line"], CREATE_LINE)

    def test_req_009_stacked_annotations(self):
        """REQ-009 stacked-annotations"""
        data = self.report([run([])], "--allow-empty")
        self.assertIn("OwnerApiIT.invalidAmount", self.missing_names(data))

    def test_req_009_comments(self):
        """REQ-009 comments"""
        names = self.missing_names(self.report([run([])], "--allow-empty"))
        for name in ("notATest", "commentedOut", "inString"):
            self.assertFalse([item for item in names if item.endswith("." + name)], names)

    def test_req_009_disabled(self):
        """REQ-009 disabled"""
        self.assertIn("OwnerApiIT.skipped", self.missing_names(self.report([run([])], "--allow-empty")))

    def test_req_009_declaration_forms(self):
        """REQ-009 declaration-forms"""
        names = self.missing_names(self.report([run([], files=[FORMS])], "--allow-empty"))
        for name in ("qualified", "sameLine", "generic", "nested"):
            self.assertTrue([item for item in names if item.endswith("." + name)], names)

    def test_req_009_longer_annotation_names(self):
        """REQ-009 longer-annotation-names"""
        data = self.report([run([], files=[FORMS])], "--allow-empty")
        self.assertEqual(sorted(item["test"].split(".")[-1] for item in data["missing"]),
                         ["generic", "nested", "qualified", "sameLine"])

    def test_req_009_unread_file(self):
        """REQ-009 unread-file"""
        data = self.report([run([entry("guards")], files=[IT, FORMS],
                                unread=[{"file": FORMS, "reason": "프로필 없음"}])])
        self.assertFalse([item for item in data["missing"] if item["file"] == FORMS], data["missing"])
        self.assertEqual(data["unread"], [{"file": FORMS, "reason": "프로필 없음"}])

    # ---- REQ-107 a few tests of a file ------------------------------------

    def test_req_107_narrowed_scope(self):
        """REQ-107 narrowed-scope"""
        narrowed = run([entry("guards")], scope={"files": [IT], "tests": [
            "OwnerApiIT.updatePersists", "OwnerApiIT.skipped", "OwnerApiIT.typo"]})
        data = self.report([narrowed])
        self.assertEqual(self.missing_names(data), ["OwnerApiIT.skipped", "OwnerApiIT.typo"])
        self.assertEqual(data["scope"]["tests"],
                         ["OwnerApiIT.skipped", "OwnerApiIT.typo", "OwnerApiIT.updatePersists"])
        _, markdown, _ = self.run_report([narrowed], "--format", "markdown")
        self.assertIn("고른 테스트 3개만", markdown)

    def test_req_107_whole_file_wins(self):
        """REQ-107 whole-file-wins"""
        narrowed = run([entry("guards")], scope={"files": [IT], "tests": ["OwnerApiIT.updatePersists"]})
        data = self.report([narrowed, run([entry("guards")])])
        self.assertNotIn("tests", data["scope"])
        self.assertEqual(len(data["missing"]), 3)

    def test_req_107_unlisted_file_is_whole(self):
        """REQ-107 unlisted-file-is-whole"""
        data = self.report([run([entry("guards")],
                                scope={"files": [IT, FORMS], "tests": ["OwnerApiIT.updatePersists"]})])
        self.assertEqual({item["file"] for item in data["missing"]}, {FORMS})

    def test_req_107_bad_type(self):
        """REQ-107 bad-type"""
        code, _, _ = self.run_report([run([entry("guards")], scope={"files": [IT], "tests": "x"})])
        self.assertEqual(code, 2)

    # ---- REQ-010 ----------------------------------------------------------

    def test_req_010_unknown_extension(self):
        """REQ-010 unknown-extension"""
        item = entry("guards", test="test_sample.test_ok", file=PY, line=1,
                     evidence={"line": 2, "text": "assert 1 == 1"})
        data = self.report([run([item], files=[PY])])
        self.assertEqual(data["unchecked_files"], [{"file": PY, "reason": "모르는 확장자"}])
        self.assertEqual(self.verdict_of(data, "test_ok", file=PY)["verdict"], "guards")

    def test_req_010_nonexistent_file(self):
        """REQ-010 nonexistent-file"""
        gone = "src/test/java/api/Gone.java"
        data = self.report([run([entry("guards")], files=[IT, gone])])
        self.assertIn({"file": gone, "reason": "파일 없음"}, data["unchecked_files"])

    # ---- REQ-104 nothing verified -----------------------------------------

    def test_req_104_empty(self):
        """REQ-104 empty"""
        code, _, err = self.run_report([run([])])
        self.assertEqual(code, 2)
        self.assertIn("0개", err)

    def test_req_104_only_unverified(self):
        """REQ-104 only-unverified"""
        target = os.path.join(self.work, "report.md")
        code, _, err = self.run_report([run([entry("unverified")])], "--out-md", target)
        self.assertEqual(code, 2)
        self.assertIn("0개", err)
        with open(target, encoding="utf-8") as handle:
            self.assertIn("## 확인 못 함", handle.read())

    def test_req_104_all_rejected(self):
        """REQ-104 all-rejected"""
        self.assertEqual(self.run_report([run([entry("guards", run=None)])])[0], 2)

    def test_req_104_allow_empty(self):
        """REQ-104 allow-empty"""
        self.assertEqual(self.run_report([run([entry("unverified")])], "--allow-empty")[0], 0)

    # ---- REQ-012 ----------------------------------------------------------

    def test_req_012_advisory(self):
        """REQ-012 advisory"""
        self.assertEqual(self.run_report([run([entry("does-not-guard")])])[0], 0)

    # ---- REQ-014 ----------------------------------------------------------

    def markdown_runs(self):
        def forms(method, verdict, path, **overrides):
            needle = f'get("{path}")'
            evidence = {"line": line_of(FORMS, needle), "text": needle}
            overrides.setdefault("evidence", evidence)
            return other(method, verdict, file=FORMS, **overrides)

        no_control = forms("nested", "guards", "/d")
        del no_control["run"]["control"]
        common = [
            entry("does-not-guard", why="상태 코드만 본다 | 본문은 보지 않는다"),
            other("createReturnsId", note="notNullValue 는 값이 맞는지는 보지 않는다"),
            other("invalidAmount", "unverified", claim="잘못된 금액은 거절된다", reason="defect-not-visible",
                  why="amount=0 과 amount=-1 을 보냈지만 둘 다 결함 전후 400 이다",
                  note="추정: 다른 검증이 같은 400 을 낸다"),
            other("skipped", "unverified", claim="느린 화면이 뜬다", reason="test-not-executed", why="@Disabled 가 붙어 있다"),
            forms("qualified", "does-not-guard", "/a", kind="claim-not-asserted", claim="a 화면이 뜬다"),
            no_control,
            entry("guards", test="OwnerApiIT.ghost"),
        ]
        first = common + [forms("generic", "guards", "/c")]
        second = copy.deepcopy(common) + [forms("generic", "does-not-guard", "/c")]
        files = [IT, FORMS, UNIT]
        unread = [{"file": UNIT, "reason": "프로필 없음"}]
        return [run(first, files=files, unread=unread), run(second, files=files, unread=unread)]

    def test_req_014_markdown(self):
        """REQ-014 markdown"""
        target = os.path.join(self.work, "report.md")
        code, _, err = self.run_report(self.markdown_runs(), "--out-md", target)
        self.assertEqual(code, 0, err)
        with open(target, encoding="utf-8") as handle:
            actual = handle.read()
        if os.environ.get("JUDGE_UPDATE_EXPECTED") == "--update":
            os.makedirs(os.path.dirname(EXPECTED_MD), exist_ok=True)
            with open(EXPECTED_MD, "w", encoding="utf-8") as handle:
                handle.write(actual)
            return
        with open(EXPECTED_MD, encoding="utf-8") as handle:
            self.assertEqual(actual, handle.read())
        headings = [line for line in actual.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, [
            "## 지키지 않음", "## 실행마다 결과가 다른 것", "## 확인 못 함", "## 기록이 없는 테스트", "## 버린 항목",
            "## 읽지 않은 파일", "## 지킴"])

    def test_req_014_deterministic(self):
        """REQ-014 deterministic"""
        outputs = []
        for name in ("a.md", "b.md"):
            target = os.path.join(self.work, name)
            self.assertEqual(self.run_report(self.markdown_runs(), "--out-md", target)[0], 0)
            with open(target, encoding="utf-8") as handle:
                outputs.append(handle.read())
        self.assertEqual(outputs[0], outputs[1])

    # ---- REQ-015 ----------------------------------------------------------

    def test_req_015_json_keys(self):
        """REQ-015 json-keys"""
        target = os.path.join(self.work, "merged.json")
        code, out, err = self.run_report(self.markdown_runs(), "--out-json", target)
        self.assertEqual(code, 0, err)
        with open(target, encoding="utf-8") as handle:
            data = json.load(handle)
        for key in ("scope", "summary", "tests", "disputed", "missing", "dropped", "unread", "unchecked_files"):
            self.assertIn(key, data)
        for verdict in ("guards", "does-not-guard", "unverified"):
            self.assertEqual(data["summary"][verdict],
                             len([item for item in data["tests"] if item["verdict"] == verdict]), verdict)
        self.assertEqual(data["summary"]["runs"], 2)
        self.assertEqual(data["summary"]["disputed"], len(data["disputed"]))
        self.assertEqual(data["summary"]["missing"], len(data["missing"]))
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertTrue(out.startswith("claim-mutation-judge:"))

    def test_req_015_stdout_json(self):
        """REQ-015 stdout-json"""
        target = os.path.join(self.work, "merged.json")
        self.run_report(self.markdown_runs(), "--out-json", target)
        with open(target, encoding="utf-8") as handle:
            expected = json.load(handle)
        self.assertEqual(self.report(self.markdown_runs()), expected)

    def test_req_015_stdout_markdown(self):
        """REQ-015 stdout-markdown"""
        code, out, _ = self.run_report(self.markdown_runs(), "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# claim-mutation-judge 보고서"))

    # ---- REQ-026 ----------------------------------------------------------

    def assert_outside_dropped(self, item):
        code, out, err = self.run_report([run([item, other("createReturnsId")])])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual([found["test"] for found in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertIn("저장소 밖의 경로", data["dropped"][0]["reason"])
        self.assertNotIn("TOPSECRET", out + err)

    def test_req_026_path_outside_root(self):
        """REQ-026 path-outside-root"""
        for path in ("/etc/hosts", "../outside/Secret.java"):
            self.assert_outside_dropped(entry("does-not-guard", mutation={
                "file": path, "line": 1, "text": "class", "change": "지운다"}))

    def test_req_026_evidence_file_outside(self):
        """REQ-026 evidence-file-outside"""
        self.assert_outside_dropped(entry("does-not-guard", evidence={
            "file": "../outside/Secret.java", "line": 1, "text": "class Secret"}))

    def test_req_026_symlink_outside(self):
        """REQ-026 symlink-outside"""
        link = "src/main/java/demo/Link.java"
        os.symlink(os.path.join(self.outside, "Secret.java"), os.path.join(self.repo, link))
        self.assert_outside_dropped(entry("does-not-guard", mutation={
            "file": link, "line": 1, "text": "class Secret", "change": "지운다"}))

    def test_req_026_scope_outside(self):
        """REQ-026 scope-outside"""
        outside = "../outside/Secret.java"
        code, out, err = self.run_report([run([entry("guards")], files=[IT, outside])])
        self.assertEqual(code, 0, err)
        self.assertIn({"file": outside, "reason": "저장소 밖의 경로"}, json.loads(out)["unchecked_files"])
        self.assertNotIn("TOPSECRET", out + err)

    # ---- REQ-028 ----------------------------------------------------------

    def test_req_028_out_of_scope_entry(self):
        """REQ-028 out-of-scope-entry"""
        stray = other("qualified", file=FORMS)
        data = self.report([run([entry("guards"), stray], files=[IT])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.updatePersists"])
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("범위 밖", data["dropped"][0]["reason"])

    def test_req_028_empty_scope_is_not_judged(self):
        """REQ-028 empty-scope"""
        code, _, err = self.run_report([run([entry("guards")], files=[])])
        self.assertEqual(code, 2)
        self.assertIn("judge_report:", err)

    # ---- REQ-027 ----------------------------------------------------------

    def test_req_027_evidence_file(self):
        """REQ-027 evidence-file"""
        item = entry("does-not-guard", evidence={"file": SUPPORT, "line": HELPER_LINE, "text": "equalTo(expected)"})
        data = self.report([run([item])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")

    def test_req_027_evidence_file_missing(self):
        """REQ-027 evidence-file-missing"""
        item = entry("does-not-guard", evidence={"line": HELPER_LINE, "text": "equalTo(expected)"})
        data = self.report([run([item, other("createReturnsId")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "unverified")


if __name__ == "__main__":
    unittest.main()
