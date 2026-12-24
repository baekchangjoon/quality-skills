"""Acceptance cases for skills/claim-mutation-judge/scripts/judge_report.py.

Every case runs the script out of process against a throwaway copy of
tests/judge-fixtures/repo and checks its exit code and output.

Run through tests/judge-selftest.sh. The file name does not match test_*.py on
purpose, so the unit-test discovery step does not run these a second time.
"""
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


SAVE = {"file": CONTROLLER, "line": line_of(CONTROLLER, "owners.save(owner);"), "text": "owners.save(owner);"}
PATTERN = {"file": CONTROLLER, "line": line_of(CONTROLLER, "matches("), "text": "matches("}
STATUS = {"line": line_of(IT, ".statusCode(302);"), "text": ".statusCode(302);"}
CREATE_STATUS = {"line": line_of(IT, ".statusCode(201)"), "text": ".statusCode(201)"}


def defect(expect="pass", product=None, assertion=None, **over):
    item = {"defect": "save 호출을 지운다", "expect": expect, "product": dict(product or SAVE),
            "assertion": dict(assertion or STATUS), "why": "수정 뒤 GET이 상태 코드만 본다"}
    if expect == "pass":
        item.update({"kind": "write-not-read-back", "fix": "수정 뒤 GET에서 바꾼 값을 확인한다"})
    item.update(over)
    item.setdefault("mutated", "(변경) " + item["defect"])
    return item


def entry(method="updatePersists", *defects, file=IT, claim="수정하면 저장된다", **over):
    class_name = os.path.basename(file)[:-len(".java")]
    item = {"test": f"{class_name}.{method}", "file": file, "line": 1, "claim": claim,
            "defects": list(defects) or [defect()]}
    item.update(over)
    return item


def run(tests, files=None, **top):
    data = {"skill": "claim-mutation-judge", "profile": "restassured-blackbox",
            "scope": {"files": [IT] if files is None else files}, "tests": tests}
    data.update(top)
    return data


def short_hash(text):
    value = 2166136261
    for byte in " ".join(text.split()).encode("utf-8"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return "%06x" % (value & 0xFFFFFF)


def cid(method, product=SAVE, file=IT, defect_text="save 호출을 지운다"):
    return f"{file}::{method}::{product['file']}:{product['line']}#{short_hash('(변경) ' + defect_text)}"


def record(method="updatePersists", result="passed", runs=3, passed=None, product=SAVE, defect_text="save 호출을 지운다", **over):
    item = {"id": cid(method, product, defect_text=defect_text), "result": result, "runs": runs,
            "passed": (runs if result == "passed" else 0) if passed is None else passed,
            "command": "mvn -q test -Dtest=OwnerApiIT#%s" % method, "note": "결함을 넣어 돌림"}
    if result == "failed":
        item["failed_at"] = dict(STATUS)
    item.update(over)
    return item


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

    def write(self, content, name=None):
        self.counter += 1
        path = os.path.join(self.work, name or f"run{self.counter}.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
        return path

    def run_report(self, runs, *args, records=None):
        files = [self.write(item) for item in runs]
        extra = ["--confirmations", self.write({"confirmations": records}, "confirmations.json")] if records is not None else []
        done = subprocess.run([sys.executable, SCRIPT, *files, "--root", self.repo, *extra, *args],
                              capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout, done.stderr

    def report(self, runs, *args, records=None, code=0):
        actual, out, err = self.run_report(runs, *args, records=records)
        self.assertEqual(actual, code, err or out)
        return json.loads(out)

    def find_test(self, data, method, file=IT):
        found = [item for item in data["tests"] if item["file"] == file and item["test"].endswith("." + method)]
        self.assertEqual(len(found), 1, data["tests"])
        return found[0]

    # ---- reading ----------------------------------------------------------

    def test_fenced_json_is_read(self):
        text = "결과입니다.\n```json\n" + json.dumps(run([entry()]), ensure_ascii=False) + "\n```\n끝."
        self.assertEqual(self.find_test(self.report([text]), "updatePersists")["verdict"], "unverified")

    def test_unreadable_input_is_exit_2(self):
        for content in ("not json", "[]", json.dumps({"scope": {"files": [IT]}, "tests": {}}),
                        json.dumps({"scope": {"files": IT}, "tests": []}), json.dumps({"tests": []})):
            code, _, err = self.run_report([content])
            self.assertEqual(code, 2, content)
            self.assertIn("judge_report:", err, content)

    def test_no_test_entry_is_exit_2_unless_allowed(self):
        self.assertEqual(self.run_report([run([])])[0], 2)
        self.assertEqual(self.run_report([run([])], "--allow-empty")[0], 0)

    # ---- the verdict comes from the run -----------------------------------

    def test_no_confirmations_means_everything_is_unverified_with_candidate_ids(self):
        data = self.report([run([entry()]), run([entry()])])
        item = self.find_test(data, "updatePersists")
        self.assertEqual(item["verdict"], "unverified")
        self.assertEqual([c["id"] for c in item["defects"]], [cid("updatePersists")])
        self.assertEqual(data["summary"]["executed"], 0)

    def test_a_defect_that_passed_is_does_not_guard(self):
        data = self.report([run([entry()]), run([entry()])], records=[record(result="passed")])
        item = self.find_test(data, "updatePersists")
        self.assertEqual(item["verdict"], "does-not-guard")
        self.assertEqual(item["defects"][0]["confirmation"]["runs"], 3)

    def test_a_defect_that_failed_is_guards(self):
        data = self.report([run([entry("updatePersists", defect("fail"))])], records=[record(result="failed")])
        self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "guards")

    def test_the_readers_expectation_does_not_decide(self):
        data = self.report([run([entry("updatePersists", defect("fail"))])], records=[record(result="passed")])
        self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "does-not-guard")

    def test_not_run_and_inconclusive_stay_unverified(self):
        for result in ("not-run", "inconclusive"):
            data = self.report([run([entry()])], records=[record(result=result, runs=0, passed=0, note="서비스가 뜨지 않음")])
            item = self.find_test(data, "updatePersists")
            self.assertEqual(item["verdict"], "unverified")
            self.assertIn("서비스가 뜨지 않음", item["reason"])

    def test_two_runs_naming_the_same_line_make_one_candidate_and_different_lines_two(self):
        second = defect("fail", product=PATTERN, defect="전화번호 검사를 지운다")
        data = self.report([run([entry()]), run([entry("updatePersists", second)])])
        self.assertEqual(len(self.find_test(data, "updatePersists")["defects"]), 2)
        data = self.report([run([entry()]), run([entry()])])
        self.assertEqual(len(self.find_test(data, "updatePersists")["defects"]), 1)

    def test_two_defects_on_one_line_are_both_candidates(self):
        a = defect("fail", mutated="// removed")
        b = defect("pass", defect="save 전에 city를 비운다", mutated="owner.setCity(null); owners.save(owner);")
        data = self.report([run([entry("updatePersists", a)]), run([entry("updatePersists", b)])])
        item = self.find_test(data, "updatePersists")
        self.assertEqual(len(item["defects"]), 2)
        self.assertEqual(len({d["id"] for d in item["defects"]}), 2)

    def test_records_without_the_numbers_they_rest_on_are_not_verdicts(self):
        for bad in ({"id": cid("updatePersists"), "result": "passed"},
                    dict(record(result="passed"), runs=0, passed=0),
                    {"id": cid("updatePersists"), "result": "failed", "runs": 3, "passed": 0}):
            data = self.report([run([entry()])], records=[bad])
            self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "unverified", bad)

    def test_two_records_for_one_candidate_are_not_used(self):
        for records in ([record(result="passed"), record(result="failed", runs=3, passed=0)],
                        [record(result="failed", runs=3, passed=0), record(result="passed")]):
            data = self.report([run([entry()])], records=records)
            self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "unverified")
            self.assertEqual(len(data["dropped"]), 1)

    def test_a_record_that_does_not_add_up_is_inconclusive(self):
        data = self.report([run([entry()])], records=[record(result="passed", runs=3, passed=2)])
        self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "unverified")

    def test_unknown_record_id_is_dropped(self):
        data = self.report([run([entry()])], records=[dict(record(), id="nope")])
        self.assertEqual(data["summary"]["dropped"], 1)

    # ---- evidence ---------------------------------------------------------

    def test_declaration_line_is_found_whatever_the_run_says(self):
        data = self.report([run([entry(line=999)])])
        self.assertEqual(self.find_test(data, "updatePersists")["line"], line_of(IT, "void updatePersists()"))

    def test_not_a_test_method_is_dropped(self):
        for method in ("notATest", "commentedOut", "inString", "nothingLikeIt"):
            data = self.report([run([entry(method)]), run([entry("createReturnsId")])])
            self.assertEqual([d["test"] for d in data["dropped"]], ["OwnerApiIT." + method], method)

    def test_quoted_lines_may_be_two_lines_off_but_not_wrong(self):
        shifted = defect(product=dict(SAVE, line=SAVE["line"] + 2))
        data = self.report([run([entry("updatePersists", shifted)])])
        self.assertEqual(self.find_test(data, "updatePersists")["defects"][0]["product"]["line"], SAVE["line"])
        wrong = defect(product=dict(SAVE, text="no such line"))
        data = self.report([run([entry("updatePersists", wrong), entry("createReturnsId")])])
        self.assertTrue(any("product가 그 줄에 없다" in item["reason"] for item in data["dropped"]))
        self.assertEqual(self.find_test(data, "updatePersists")["verdict"], "unverified")

    def test_product_code_must_not_be_test_code(self):
        data = self.report([run([entry("updatePersists", defect(product={"file": FORMS, "line": 1, "text": "package"}))])])
        self.assertTrue(any("테스트 코드" in item["reason"] for item in data["dropped"]))

    def test_product_in_a_package_called_it_needs_product_root(self):
        service = {"file": IT_SERVICE, "line": 5, "text": "int retries"}
        self.assertTrue(self.report([run([entry("updatePersists", defect(product=service))])])["dropped"])
        data = self.report([run([entry("updatePersists", defect(product=service))])], "--product-root", "src/main")
        self.assertEqual(data["dropped"], [])
        tool = {"file": TOOL, "line": 3, "text": "int answer"}
        self.assertTrue(self.report([run([entry("updatePersists", defect(product=tool))])], "--product-root", "src/main")["dropped"])

    def test_entries_for_files_outside_scope_are_dropped(self):
        data = self.report([run([entry(), entry("sameName", file=FORMS)])])
        self.assertTrue(any("범위 밖" in item["reason"] for item in data["dropped"]))

    def test_the_same_test_twice_in_one_run_is_dropped(self):
        data = self.report([run([entry(), entry()])])
        self.assertTrue(any("중복" in item["reason"] for item in data["dropped"]))

    def test_unknown_extension_needs_only_the_name(self):
        item = entry("test_ok", defect(assertion={"line": 2, "text": "assert 1 == 1"}), file=PY)
        data = self.report([run([item], files=[PY])])
        self.assertEqual(self.find_test(data, "test_ok", PY)["file"], PY)
        self.assertEqual(data["dropped"], [])

    # ---- missing and unread -----------------------------------------------

    def test_methods_nobody_mentioned_are_missing(self):
        data = self.report([run([entry()])])
        self.assertEqual(sorted(item["test"] for item in data["missing"]),
                         ["OwnerApiIT.createReturnsId", "OwnerApiIT.invalidAmount", "OwnerApiIT.skipped"])

    def test_unread_file_is_listed_not_missing(self):
        data = self.report([run([entry()], files=[IT, UNIT], unread=[{"file": UNIT, "reason": "프로필 없음"}])])
        self.assertEqual(data["unread"], [{"file": UNIT, "reason": "프로필 없음"}])
        self.assertFalse([item for item in data["missing"] if item["file"] == UNIT])

    def test_missing_file_in_scope_is_unchecked(self):
        data = self.report([run([entry()], files=[IT, "src/test/java/api/Nope.java"])])
        self.assertEqual(data["unchecked_files"], [{"file": "src/test/java/api/Nope.java", "reason": "파일 없음"}])

    # ---- paths ------------------------------------------------------------

    def test_nothing_outside_root_is_read(self):
        secret = os.path.join(self.outside, "Secret.java")
        link = os.path.join(self.repo, "src/main/java/demo/Link.java")
        os.symlink(secret, link)
        tests = [entry("updatePersists", defect(product={"file": "../outside/Secret.java", "line": 1, "text": "class Secret"})),
                 entry("createReturnsId", defect(product={"file": secret, "line": 1, "text": "class Secret"})),
                 entry("invalidAmount", defect(product={"file": "src/main/java/demo/Link.java", "line": 1, "text": "class Secret"})),
                 entry("skipped", defect(assertion={"file": "../outside/Secret.java", "line": 1, "text": "TOPSECRET"}))]
        code, out, err = self.run_report([run(tests, files=[IT, "../outside/Secret.java"])], "--format", "markdown")
        self.assertEqual(code, 0, err)
        self.assertNotIn("TOPSECRET", out + err)

    # ---- output -----------------------------------------------------------

    def test_json_and_markdown_files_and_summary_line(self):
        out_json, out_md = os.path.join(self.work, "o.json"), os.path.join(self.work, "o.md")
        code, out, _ = self.run_report([run([entry()])], "--out-json", out_json, "--out-md", out_md,
                                       records=[record(result="passed")])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "claim-mutation-judge: 0 guards, 1 does-not-guard, 0 unverified, 3 missing, "
                                      "0 dropped (1 of 1 defects run, 1 judging runs)")
        with open(out_json, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["summary"]["does-not-guard"], 1)
        with open(out_md, encoding="utf-8") as handle:
            self.assertIn("# claim-mutation-judge 보고서", handle.read())

    def test_output_is_deterministic(self):
        runs = [run([entry(), entry("createReturnsId", defect("fail", assertion=CREATE_STATUS))])]
        first = self.run_report(runs, records=[record()])[1]
        self.assertEqual(first, self.run_report(runs, records=[record()])[1])

    def test_findings_never_fail_the_run(self):
        self.assertEqual(self.run_report([run([entry()])], records=[record(result="passed")])[0], 0)

    def test_markdown_report_matches_the_expected_file(self):
        invalid = {"test": "OwnerApiIT.invalidAmount", "file": IT, "line": 1, "claim": "잘못된 금액은 거부된다",
                   "reason": "외부 라이브러리 동작: 저장소에 대응하는 줄이 없다"}
        skipped = {"test": "OwnerApiIT.skipped", "file": IT, "line": 1, "claim": "건너뛴 테스트",
                   "reason": "기준 실행에서 이미 실패했다"}
        phone = defect("fail", product=PATTERN, defect="전화번호 검사를 지운다", assertion=CREATE_STATUS)
        first = run([entry("updatePersists", defect("fail")), entry("createReturnsId", phone), invalid, skipped])
        second = run([entry("updatePersists", defect("fail"), dict(phone, expect="pass", kind="existence-only",
                                                                    fix="본문의 값을 확인한다", note="상태 코드만 본다")),
                      entry("createReturnsId", phone)])
        records = [record("updatePersists", "passed", product=PATTERN, defect_text="전화번호 검사를 지운다"),
                   record("updatePersists", "failed", runs=3, passed=0),
                   record("createReturnsId", "failed", runs=3, passed=0, product=PATTERN, defect_text="전화번호 검사를 지운다",
                          failed_at=dict(CREATE_STATUS),
                          note="3번 모두 201 단언에서 실패, 되돌린 뒤 통과")]
        code, out, err = self.run_report([first, second], "--format", "markdown", records=records)
        self.assertEqual(code, 0, err)
        if os.environ.get("JUDGE_UPDATE_EXPECTED"):
            with open(EXPECTED_MD, "w", encoding="utf-8") as handle:
                handle.write(out)
        with open(EXPECTED_MD, encoding="utf-8") as handle:
            self.assertEqual(out, handle.read())


if __name__ == "__main__":
    unittest.main()
