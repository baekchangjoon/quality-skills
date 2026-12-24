"""Checks that the claim-mutation-judge skill folder is well formed and wired into the repository.

REQ-017 and REQ-018 in docs/superpowers/requirements/2026-12-23-judge-tests-requirements.md.
"""
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO_ROOT, "skills", "claim-mutation-judge")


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


if __name__ == "__main__":
    unittest.main()
