"""Checks that the claim-mutation-judge skill folder is well formed and wired into the repository.

REQ-105 in docs/superpowers/requirements/2026-12-24-claim-mutation-judge-requirements.md, and
REQ-017 and REQ-018 in 2026-12-23-judge-tests-requirements.md with the new folder name.
"""
import json
import os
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
        for name in ("references/profile-restassured.md", "references/run-procedure.md", "scripts/judge_report.py"):
            self.assertIn(name, text)
            self.assertTrue(os.path.isfile(os.path.join(SKILL, name)), name)

    def test_req_018_readme_and_ci(self):
        """REQ-018: the README lists the skill and its self-test, and CI runs the self-test."""
        readme = read(REPO_ROOT, "README.md")
        self.assertIn("(skills/claim-mutation-judge/SKILL.md)", readme)
        self.assertIn("tests/judge-selftest.sh", readme)
        workflow = read(REPO_ROOT, ".github", "workflows", "selftest.yml")
        self.assertIn("bash tests/judge-selftest.sh", workflow)

    def test_req_105_documented_json_is_accepted(self):
        """REQ-105: every example entry in the skill's documents passes the script's own checks."""
        entries = []
        for name in ("SKILL.md", os.path.join("references", "profile-restassured.md")):
            for block in re.findall(r"```json\n(.*?)\n```", read(SKILL, name), re.DOTALL):
                data = json.loads(block)
                entries += data.get("tests", [data])
        self.assertEqual({item["verdict"] for item in entries}, set(jr.VERDICTS))
        for item in entries:
            self.assertIsNone(jr.validate_entry(item), item["test"])
            if item["verdict"] in jr.VERIFIED:
                self.assertEqual(jr.record_problems(item), [], item["test"])

    def test_req_105_documented_reasons_match_the_script(self):
        """REQ-105: SKILL.md lists the reasons the script knows, except the one only the script sets."""
        text = read(SKILL, "SKILL.md")
        section = text[text.index("`unverified`의 `reason`"):text.index("**`defect-not-visible`에 대해.**")]
        documented = set(re.findall(r"(?m)^\| `([a-z-]+)` \|", section)) - {"reason"}
        self.assertEqual(documented, set(jr.REASONS) - {"record-rejected"})

    def test_req_105_old_name_is_gone(self):
        """REQ-105: nothing outside docs/ uses the old skill name."""
        for top in ("skills", "tests", ".github"):
            for folder, _, names in os.walk(os.path.join(REPO_ROOT, top)):
                for name in names:
                    path = os.path.join(folder, name)
                    if path == os.path.abspath(__file__) or not name.endswith((".md", ".py", ".sh", ".yml", ".java")):
                        continue
                    text = read(path).replace("2026-12-23-judge-tests-requirements.md", "")
                    self.assertNotIn("judge-tests", text, path)


if __name__ == "__main__":
    unittest.main()
