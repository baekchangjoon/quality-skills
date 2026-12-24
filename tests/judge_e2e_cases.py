"""Acceptance cases for skills/claim-mutation-judge/scripts/judge_report.py.

Every case runs the script out of process against a throwaway copy of
tests/judge-fixtures/repo and checks its exit code and output. Each docstring
names the acceptance test from the traceability matrix in
docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md.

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
PATTERN_LINE = line_of(CONTROLLER, "matches(")
STATUS_LINE = line_of(IT, ".statusCode(302);")
UPDATE_LINE = line_of(IT, "void updatePersists()")
CREATE_LINE = line_of(IT, "void createReturnsId()")
HELPER_LINE = line_of(SUPPORT, "equalTo(expected)")


def entry(verdict, **overrides):
    """A well-formed verdict for OwnerApiIT.updatePersists that matches the fixture repo."""
    item = {
        "test": "OwnerApiIT.updatePersists",
        "file": IT,
        "line": UPDATE_LINE,
        "verdict": verdict,
        "claim": "수정하면 저장된다",
    }
    if verdict == "guards":
        item["caught_defect"] = "저장을 빼면 다시 읽은 값이 달라 실패한다"
    elif verdict == "does-not-guard":
        item.update({
            "kind": "write-not-read-back",
            "evidence": {"line": STATUS_LINE, "text": ".statusCode(302);"},
            "product": {"file": CONTROLLER, "line": SAVE_LINE, "text": "owners.save(owner);"},
            "surviving_defect": "save 호출을 지운다",
            "why": "수정 뒤 GET이 상태 코드만 본다",
            "fix": "수정 뒤 GET에서 바꾼 값을 확인한다",
            "confidence": "high",
        })
    elif verdict == "untestable":
        item.update({
            "product": {"file": CONTROLLER, "line": PATTERN_LINE, "text": "matches("},
            "why": "다른 규칙에 가려 밖에서 구분할 수 없다",
        })
    elif verdict == "cannot-judge":
        item["why"] = "처리 코드를 찾지 못했다"
    for key, value in overrides.items():
        if value is None:
            item.pop(key, None)
        else:
            item[key] = value
    return item


def run(tests, files=None, **top):
    data = {
        "skill": "claim-mutation-judge",
        "mode": "judge",
        "profile": "restassured-blackbox",
        "scope": {"files": [IT] if files is None else files},
        "tests": tests,
    }
    data.update(top)
    return data


def other(method, verdict="guards", file=IT, **overrides):
    """A verdict for another test method. Line 1 is corrected to the declaration by the script."""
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
        data = self.report([run([entry("does-not-guard", surviving_defect=None), other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("surviving_defect", data["dropped"][0]["reason"])

    def test_req_002_bad_types(self):
        """REQ-002 bad-types"""
        blank = entry("does-not-guard")
        blank["product"]["text"] = "   "
        bad = [
            dict(entry("guards"), verdict="weak"),
            entry("guards", line="70"),
            entry("guards", line=True),
            entry("does-not-guard", product="x"),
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
        near["product"]["line"] = SAVE_LINE + 2
        found = self.verdict_of(self.report([run([near])]), "updatePersists")
        self.assertEqual((found["verdict"], found["product"]["line"]), ("does-not-guard", SAVE_LINE))

        far = entry("does-not-guard")
        far["product"]["line"] = SAVE_LINE + 3
        data = self.report([run([far, other("createReturnsId")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "cannot-judge")

    # ---- REQ-006 ----------------------------------------------------------

    def test_req_006_evidence_mismatch(self):
        """REQ-006 evidence-mismatch"""
        wrong = entry("does-not-guard")
        wrong["product"]["text"] = "owners.deleteAll();"
        data = self.report([run([wrong, other("createReturnsId")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual(found["verdict"], "cannot-judge")
        self.assertIn("근거 불일치", found["why"])
        self.assertEqual(len(data["dropped"]), 1)
        self.assertIn("product", data["dropped"][0]["reason"])

    # ---- REQ-007 ----------------------------------------------------------

    def assert_test_code_rejected(self, product, *args):
        item = entry("does-not-guard", product=product)
        data = self.report([run([item, other("createReturnsId")])], *args)
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual(found["verdict"], "cannot-judge")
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
        data = self.report([run([entry("does-not-guard", product=product)])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")

    def test_req_007_product_root_replaces_heuristic(self):
        """REQ-007 product-root-replaces-heuristic"""
        product = {"file": IT_SERVICE, "line": 5, "text": "int retries = 3;"}
        self.assert_test_code_rejected(product)
        data = self.report([run([entry("does-not-guard", product=product)])], "--product-root", "src/main")
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "does-not-guard")

    # ---- REQ-008 ----------------------------------------------------------

    def test_req_008_merge_agree(self):
        """REQ-008 merge-agree"""
        data = self.report([run([entry("does-not-guard")]), run([entry("does-not-guard")])])
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["agree"]), ("does-not-guard", "2/2"))
        single = self.report([run([entry("guards")])])
        self.assertEqual(self.verdict_of(single, "updatePersists")["agree"], "1/1")

    def test_req_008_merge_disputed(self):
        """REQ-008 merge-disputed"""
        data = self.report([run([entry("guards"), other("createReturnsId")]),
                            run([entry("does-not-guard"), other("createReturnsId")])])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])
        self.assertEqual(len(data["disputed"]), 1)
        self.assertEqual(data["disputed"][0]["test"], "OwnerApiIT.updatePersists")
        self.assertEqual(data["disputed"][0]["line"], UPDATE_LINE)
        self.assertEqual(data["disputed"][0]["votes"],
                         [{"run": 1, "verdict": "guards"}, {"run": 2, "verdict": "does-not-guard"}])

    def test_req_008_min_agree(self):
        """REQ-008 min-agree"""
        data = self.report([run([entry("guards")]),
                            run([entry("does-not-guard", why="둘째 실행의 이유")]),
                            run([entry("does-not-guard", why="셋째 실행의 이유")])], "--min-agree", "2")
        found = self.verdict_of(data, "updatePersists")
        self.assertEqual((found["verdict"], found["agree"], found["why"]),
                         ("does-not-guard", "2/3", "둘째 실행의 이유"))

    def test_req_008_both_mismatch(self):
        """REQ-008 both-mismatch"""
        wrong = entry("does-not-guard")
        wrong["product"]["text"] = "owners.deleteAll();"
        data = self.report([run([copy.deepcopy(wrong), other("createReturnsId")]),
                            run([copy.deepcopy(wrong), other("createReturnsId")])])
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "cannot-judge")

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

    def test_req_008_tie(self):
        """REQ-008 tie"""
        runs = [run([entry("guards")]), run([entry("does-not-guard")]),
                run([entry("guards")]), run([entry("does-not-guard")])]
        code, out, _ = self.run_report(runs, "--min-agree", "2", "--allow-empty")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["tests"], [])
        self.assertEqual(data["disputed"][0]["test"], "OwnerApiIT.updatePersists")

    def test_req_008_confirmation_precedence(self):
        """REQ-008 confirmation-precedence"""
        confirmed = run([entry("does-not-guard", confirmation={"status": "confirmed"})], mode="confirm")
        refuted = run([entry("does-not-guard", confirmation={"status": "refuted"})], mode="confirm")
        for runs in ([confirmed, refuted], [refuted, confirmed]):
            data = self.report(copy.deepcopy(runs))
            self.assertEqual(data["tests"], [])
            self.assertEqual([item["test"] for item in data["refuted"]], ["OwnerApiIT.updatePersists"])

    def test_req_008_min_agree_range(self):
        """REQ-008 min-agree-range"""
        for value in ("0", "3", "x"):
            code, _, err = self.run_report([run([entry("guards")]), run([entry("guards")])], "--min-agree", value)
            self.assertEqual(code, 2, value)
            self.assertIn("--min-agree", err)
            self.assertIn("judge_report", err)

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

    def test_req_009_refuted_not_missing(self):
        """REQ-009 refuted-not-missing"""
        data = self.report([run([entry("does-not-guard", confirmation={"status": "refuted"})], mode="confirm")])
        self.assertNotIn("OwnerApiIT.updatePersists", self.missing_names(data))

    # ---- REQ-010 ----------------------------------------------------------

    def test_req_010_unknown_extension(self):
        """REQ-010 unknown-extension"""
        item = entry("guards", test="test_sample.test_ok", file=PY, line=1)
        data = self.report([run([item], files=[PY])])
        self.assertEqual(data["unchecked_files"], [{"file": PY, "reason": "모르는 확장자"}])
        self.assertEqual(self.verdict_of(data, "test_ok", file=PY)["verdict"], "guards")

    def test_req_010_nonexistent_file(self):
        """REQ-010 nonexistent-file"""
        gone = "src/test/java/api/Gone.java"
        data = self.report([run([entry("guards")], files=[IT, gone])])
        self.assertIn({"file": gone, "reason": "파일 없음"}, data["unchecked_files"])

    # ---- REQ-011 ----------------------------------------------------------

    def test_req_011_empty(self):
        """REQ-011 empty"""
        code, _, err = self.run_report([run([])])
        self.assertEqual(code, 2)
        self.assertIn("0개", err)

    def test_req_011_allow_empty(self):
        """REQ-011 allow-empty"""
        self.assertEqual(self.run_report([run([])], "--allow-empty")[0], 0)

    def test_req_011_all_mismatch(self):
        """REQ-011 all-mismatch"""
        wrong = entry("does-not-guard")
        wrong["evidence"]["text"] = ".statusCode(999);"
        code, _, err = self.run_report([run([wrong])])
        self.assertEqual(code, 2)
        self.assertIn("judge_report:", err)

    def test_req_011_refuted_counts(self):
        """REQ-011 refuted-counts"""
        only = run([entry("does-not-guard", confirmation={"status": "refuted"})], mode="confirm")
        self.assertEqual(self.run_report([only])[0], 0)

    # ---- REQ-012 ----------------------------------------------------------

    def test_req_012_advisory(self):
        """REQ-012 advisory"""
        self.assertEqual(self.run_report([run([entry("does-not-guard")])])[0], 0)

    def test_req_012_confirmed_advisory(self):
        """REQ-012 confirmed-advisory"""
        confirmed = run([entry("does-not-guard", confirmation={"status": "confirmed"})], mode="confirm")
        data = self.report([confirmed])
        self.assertEqual(self.verdict_of(data, "updatePersists")["confirmation"]["status"], "confirmed")

    # ---- REQ-013 ----------------------------------------------------------

    def test_req_013_refuted(self):
        """REQ-013 refuted"""
        data = self.report([run([entry("does-not-guard", confirmation={"status": "refuted", "note": "테스트가 실패했다"}),
                                 other("createReturnsId")], mode="confirm")])
        self.assertEqual(data["summary"]["does-not-guard"], 0)
        self.assertEqual(data["summary"]["refuted"], 1)
        self.assertEqual([item["test"] for item in data["refuted"]], ["OwnerApiIT.updatePersists"])
        self.assertEqual([item["test"] for item in data["tests"]], ["OwnerApiIT.createReturnsId"])

    # ---- REQ-014 ----------------------------------------------------------

    def markdown_runs(self):
        def forms(method, verdict, path, **overrides):
            needle = f'get("{path}")'
            evidence = {"line": line_of(FORMS, needle), "text": needle}
            if verdict == "does-not-guard":
                overrides.setdefault("evidence", evidence)
            return other(method, verdict, file=FORMS, **overrides)

        common = [
            entry("does-not-guard", confirmation={
                "status": "confirmed", "command": "./mvnw -Dtest=OwnerApiIT#updatePersists test",
                "note": "GET /owners/1 의 city 가 결함 전 Elsewhere, 결함 후 Seoul"}),
            other("createReturnsId", note="notNullValue 는 값이 맞는지는 보지 않는다"),
            other("invalidAmount", "untestable", claim="잘못된 금액은 거절된다"),
            other("skipped", "cannot-judge", claim="느린 화면이 뜬다", why="처리 코드를 찾지 못했다"),
            forms("qualified", "does-not-guard", "/a", kind="claim-not-asserted", confidence="medium",
                  claim="a 화면이 뜬다", why="상태 코드만 본다 | 본문은 보지 않는다"),
            forms("sameLine", "does-not-guard", "/b", claim="b 화면이 뜬다",
                  confirmation={"status": "refuted", "note": "결함을 넣자 테스트가 실패했다"}),
            entry("guards", test="OwnerApiIT.ghost"),
        ]
        first = common + [forms("generic", "guards", "/c")]
        second = copy.deepcopy(common) + [forms("generic", "does-not-guard", "/c")]
        files = [IT, FORMS, UNIT]
        unread = [{"file": UNIT, "reason": "프로필 없음"}]
        return [run(first, files=files, unread=unread, mode="confirm"),
                run(second, files=files, unread=unread, mode="confirm")]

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
            "## 지키지 않음", "## 테스트로 고칠 수 없는 것", "## 판단 못 함", "## 실행마다 판정이 다른 것",
            "## 판정이 빠진 테스트", "## 반증된 지적", "## 버린 항목", "## 읽지 않은 파일", "## 지킴"])
        self.assertIn("권고", actual)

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
        for key in ("scope", "summary", "tests", "disputed", "missing", "refuted", "dropped", "unread",
                    "unchecked_files"):
            self.assertIn(key, data)
        for verdict in ("guards", "does-not-guard", "untestable", "cannot-judge"):
            self.assertEqual(data["summary"][verdict],
                             len([item for item in data["tests"] if item["verdict"] == verdict]), verdict)
        self.assertEqual(data["summary"]["runs"], 2)
        self.assertEqual(data["summary"]["min_agree"], 2)
        self.assertEqual(data["summary"]["disputed"], len(data["disputed"]))
        self.assertEqual(data["summary"]["missing"], len(data["missing"]))
        self.assertEqual(data["summary"]["refuted"], len(data["refuted"]))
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
            self.assert_outside_dropped(entry("does-not-guard", product={"file": path, "line": 1, "text": "class"}))

    def test_req_026_evidence_file_outside(self):
        """REQ-026 evidence-file-outside"""
        self.assert_outside_dropped(entry("does-not-guard", evidence={
            "file": "../outside/Secret.java", "line": 1, "text": "class Secret"}))

    def test_req_026_symlink_outside(self):
        """REQ-026 symlink-outside"""
        link = "src/main/java/demo/Link.java"
        os.symlink(os.path.join(self.outside, "Secret.java"), os.path.join(self.repo, link))
        self.assert_outside_dropped(entry("does-not-guard", product={"file": link, "line": 1, "text": "class Secret"}))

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
        self.assertEqual(self.verdict_of(data, "updatePersists")["verdict"], "cannot-judge")


if __name__ == "__main__":
    unittest.main()
