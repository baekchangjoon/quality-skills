"""Checks that the claim-mutation-judge skill folder is well formed and wired into the repository.

REQ-017 and REQ-018 in docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md.
"""
import os
import json
import re
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO_ROOT, "skills", "claim-mutation-judge")
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import judge_report as jr  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


class JudgeSkillFilesTest(unittest.TestCase):
    def test_req_017_skill_folder(self):
        """REQ-017: front matter follows the repository's conventions and every linked file exists."""
        text = read(SKILL, "SKILL.md")
        head = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL).group(1)
        self.assertRegex(head, r"(?m)^name: claim-mutation-judge$")
        description = re.search(r"(?m)^description: (.+)$", head).group(1)
        self.assertLessEqual(len(description), 1024)
        self.assertTrue(description.isascii(), "description must be English")
        for key in ("compatibility:", "metadata:", "author:", "version:", "language: ko"):
            self.assertIn(key, head)
        links = re.findall(r"\]\(((?:references|scripts)/[^)#]+)\)", text)
        self.assertTrue(links)
        for link in links:
            self.assertTrue(os.path.isfile(os.path.join(SKILL, link)), link)
        for name in ("references/profile-restassured.md", "references/confirm.md", "scripts/judge_report.py"):
            self.assertIn(name, text)
            self.assertTrue(os.path.isfile(os.path.join(SKILL, name)), name)

    def test_req_018_readme_and_ci(self):
        """REQ-018: the README lists the skill and its self-test, and CI runs the self-test."""
        readme = read(REPO_ROOT, "README.md")
        self.assertIn("(skills/claim-mutation-judge/SKILL.md)", readme)
        self.assertIn("tests/judge-selftest.sh", readme)
        workflow = read(REPO_ROOT, ".github", "workflows", "selftest.yml")
        self.assertIn("bash tests/judge-selftest.sh", workflow)

    def json_blocks(self, *parts):
        text = read(SKILL, *parts)
        return [json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)]

    def test_json_examples_in_the_documents_pass_the_script(self):
        """The JSON in SKILL.md and the profiles is what the script accepts."""
        run, confirmations = self.json_blocks("SKILL.md")
        self.assertEqual(jr.extract_json(json.dumps(run))["scope"]["files"], run["scope"]["files"])
        for entry in run["tests"]:
            self.assertIsNone(jr.validate_test(entry), entry["test"])
            for defect in entry.get("defects", []):
                self.assertIsNone(jr.validate_defect(defect), entry["test"])
        for item in confirmations["confirmations"]:
            self.assertIsNone(jr.validate_confirmation(item), item["id"])
        for name in ("profile-restassured.md", "profile-batch.md"):
            for entry in self.json_blocks("references", name):
                self.assertIsNone(jr.validate_test(entry), name)
                for defect in entry["defects"]:
                    self.assertIsNone(jr.validate_defect(defect), name)

    def test_confirm_rules_that_the_review_found_missing(self):
        """Gradle reruns with --rerun-tasks (cleanTest can end FROM-CACHE); the visibility probe comes after the runs."""
        confirm = read(SKILL, "references", "confirm.md")
        self.assertIn("--rerun-tasks", confirm)
        self.assertNotIn("(또는 `cleanTest`)", confirm)
        self.assertIn("FROM-CACHE", confirm)
        self.assertIn("--rerun-tasks", read(SKILL, "SKILL.md"))
        steps = confirm[confirm.index("후보(보고서 JSON의"):confirm.index("| 결과 | `result` |")]
        self.assertLess(steps.index("그 테스트 하나만 돌린다"), steps.index("요청 하나로 확인한다"))
        self.assertIn("모두 통과했을 때만", steps)

    def test_the_documents_do_not_use_the_removed_vocabulary(self):
        for name in ("SKILL.md", "references/confirm.md", "references/profile-restassured.md", "references/profile-batch.md"):
            text = read(SKILL, name)
            for word in ("untestable", "cannot-judge", "--min-agree", "confidence", "판정 모드", "확인 모드"):
                self.assertNotIn(word, text, f"{name}: {word}")


if __name__ == "__main__":
    unittest.main()
