"""Unit tests for skills/claim-mutation-judge/scripts/changed_tests.py (real git, no network)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "skills", "claim-mutation-judge", "scripts")
sys.path.insert(0, SCRIPTS_DIR)

import changed_tests as ct  # noqa: E402

TEST_SRC = "class T {\n  @Test\n  void works() {}\n}\n"
HELPER_SRC = "class Support {\n  void start() {}\n}\n"


def run_git(root, *args):
    subprocess.run(["git", "-C", root] + list(args), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def write(root, relative, text):
    path = os.path.join(root, relative)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ct.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ChangedTestsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.root = os.path.realpath(cls.tmp.name)
        run_git(root, "init", "-q", "-b", "main")
        run_git(root, "config", "user.email", "t@example.com")
        run_git(root, "config", "user.name", "t")
        write(root, "src/main/java/app/Service.java", "class Service { void run() {} }\n")
        write(root, "src/test/java/app/OldTest.java", TEST_SRC)
        write(root, "src/test/java/app/GoneTest.java", TEST_SRC)
        write(root, "src/test/java/app/MovedTest.java", TEST_SRC + "// moved\n" * 20)
        write(root, "README.md", "x\n")
        run_git(root, "add", "-A")
        run_git(root, "commit", "-q", "-m", "base")
        run_git(root, "checkout", "-q", "-b", "pr")
        write(root, "src/test/java/app/OldTest.java", TEST_SRC + "// changed\n")
        write(root, "src/test/java/app/NewTest.java", TEST_SRC)
        write(root, "src/test/java/app/Support.java", HELPER_SRC)
        write(root, "src/main/java/app/Service.java", "class Service { void run() { } }\n")
        write(root, "src/test/resources/data.csv", "a,b\n")
        write(root, "README.md", "y\n")
        run_git(root, "rm", "-q", "src/test/java/app/GoneTest.java")
        run_git(root, "mv", "src/test/java/app/MovedTest.java", "src/test/java/app/RenamedTest.java")
        run_git(root, "add", "-A")
        run_git(root, "commit", "-q", "-m", "pr")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_lists_changed_test_files_only(self):
        code, out, _ = call("--root", self.root, "--base", "main")
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), ["src/test/java/app/NewTest.java", "src/test/java/app/OldTest.java",
                                       "src/test/java/app/RenamedTest.java"])

    def test_json_separates_helpers_and_ignored_files(self):
        code, out, _ = call("--root", self.root, "--base", "main", "--format", "json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["helpers"], ["src/test/java/app/Support.java"])
        ignored = {item["file"] for item in data["skipped"]}
        self.assertIn("README.md", ignored)
        self.assertIn("src/test/resources/data.csv", ignored)
        self.assertNotIn("src/test/java/app/GoneTest.java", data["files"])  # deleted
        self.assertNotIn("src/main/java/app/Service.java", data["files"] + data["helpers"])  # product code

    def test_judge_prompt_names_files_helpers_and_result_path(self):
        code, out, _ = call("--root", self.root, "--base", "main", "--format", "judge-prompt",
                            "--result", "/tmp/run1.json", "--skill-dir", "SKILLS/x")
        self.assertEqual(code, 0)
        for text in ("SKILLS/x", "- src/test/java/app/OldTest.java", "- src/test/java/app/Support.java",
                     "/tmp/run1.json", self.root, "PR 제목", "읽기만 한다", "넣어 볼 결함"):
            self.assertIn(text, out)

    def test_run_prompt_names_files_results_folder_and_repeat(self):
        code, out, _ = call("--root", self.root, "--base", "main", "--format", "prompt",
                            "--results-dir", "/tmp/results-x", "--repeat", "3", "--skill-dir", "SKILLS/x")
        self.assertEqual(code, 0)
        for text in ("SKILLS/x", "- src/test/java/app/NewTest.java", "- src/test/java/app/Support.java",
                     "/tmp/results-x", "확인 반복 횟수: 3", "서브에이전트 세션 2개", "직접 한다", "PR 제목"):
            self.assertIn(text, out)
        self.assertNotIn("run.json", out)

    def test_repeat_defaults_to_three(self):
        _, out, _ = call("--root", self.root, "--base", "main", "--format", "prompt")
        self.assertIn("확인 반복 횟수: 3", out)

    def test_repeat_below_one_is_rejected(self):
        with self.assertRaises(SystemExit):
            call("--root", self.root, "--base", "main", "--format", "prompt", "--repeat", "0")

    def test_prompt_is_empty_when_no_test_file_changed(self):
        code, out, err = call("--root", self.root, "--base", "pr", "--format", "prompt")
        self.assertEqual((code, out), (0, ""))
        self.assertIn("0 test file(s)", err)

    def test_prompt_out_writes_a_file_only_when_there_is_something_to_judge(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "prompt.txt")
            code, out, err = call("--root", self.root, "--base", "main", "--format", "prompt", "--prompt-out", target)
            self.assertEqual((code, out), (0, ""))
            self.assertIn("OldTest.java", open(target, encoding="utf-8").read())
            self.assertIn("(", err)  # base...head in the summary line
            os.remove(target)
            code, out, err = call("--root", self.root, "--base", "pr", "--format", "prompt", "--prompt-out", target)
            self.assertEqual(code, 0)
            self.assertFalse(os.path.exists(target))
            self.assertIn("nothing to judge", err)

    def test_head_can_be_given(self):
        code, out, _ = call("--root", self.root, "--base", "main", "--head", "main")
        self.assertEqual((code, out), (0, ""))

    def test_unknown_ref_is_exit_2_with_a_hint(self):
        code, _, err = call("--root", self.root, "--base", "origin/nosuch")
        self.assertEqual(code, 2)
        self.assertIn("fetch", err)

    def test_ref_that_looks_like_an_option_is_exit_2(self):
        code, _, err = call("--root", self.root, "--base=--output=/tmp/x")
        self.assertEqual(code, 2)
        self.assertIn("not a usable ref", err)

    def test_not_a_repository_is_exit_2(self):
        with tempfile.TemporaryDirectory() as folder:
            code, _, err = call("--root", folder, "--base", "main")
        self.assertEqual(code, 2)
        self.assertTrue(err)

    def test_root_must_be_the_repository_root(self):
        code, _, err = call("--root", os.path.join(self.root, "src"), "--base", "main")
        self.assertEqual(code, 2)
        self.assertIn("repository root", err)

    def test_script_does_not_write_into_the_repository(self):
        before = subprocess.run(["git", "-C", self.root, "status", "--porcelain"], stdout=subprocess.PIPE,
                                universal_newlines=True).stdout
        call("--root", self.root, "--base", "main", "--format", "prompt")
        after = subprocess.run(["git", "-C", self.root, "status", "--porcelain"], stdout=subprocess.PIPE,
                               universal_newlines=True).stdout
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
