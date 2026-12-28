"""Checks that the extract-factors skill folder is well formed, stands on its own and is listed in the README."""
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO_ROOT, "skills", "extract-factors")
DOCUMENTS = ("SKILL.md", "references/inputs-to-try.md", "references/error-code-report.md")
VERDICTS = ("보강 추천", "결함 의심", "규칙 확인 필요", "에러 코드 노출 필요", "같은 경로", "확인 못 함")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


class ExtractFactorsSkillFilesTest(unittest.TestCase):
    def test_front_matter_and_links(self):
        """The front matter follows the repository's conventions and every linked file exists."""
        text = read(SKILL, "SKILL.md")
        head = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL).group(1)
        self.assertRegex(head, r"(?m)^name: extract-factors$")
        description = re.search(r"(?m)^description: (.+)$", head).group(1)
        self.assertLessEqual(len(description), 1024)
        self.assertTrue(description.isascii(), "description must be English")
        for key in ("compatibility:", "metadata:", "author:", "version:", "language: ko"):
            self.assertIn(key, head)
        links = set(re.findall(r"\]\(((?:references|scripts|assets)/[^)#]+)\)", text))
        self.assertEqual(links, set(DOCUMENTS[1:]))
        for link in links:
            self.assertTrue(os.path.isfile(os.path.join(SKILL, link)), link)

    def test_every_verdict_is_defined_once_and_used_in_the_report(self):
        text = read(SKILL, "SKILL.md")
        table = text[text.index("## 판정"):text.index("## 보고서")]
        report = text[text.index("## 보고서"):text.index("## 한계")]
        self.assertEqual(len(re.findall(r"(?m)^\| `", table)), len(VERDICTS))
        for verdict in VERDICTS:
            self.assertEqual(len(re.findall(rf"(?m)^\| `{verdict}` \|", table)), 1, verdict)
            self.assertIn(verdict, report)

    def test_a_defect_needs_a_request_that_was_sent(self):
        """The two verdicts a caller acts on come only from a request that was sent."""
        text = read(SKILL, "SKILL.md")
        table = text[text.index("## 판정"):text.index("## 보고서")]
        for verdict in ("보강 추천", "결함 의심"):
            row = re.search(rf"(?m)^\| `{verdict}` \|.*$", table).group(0)
            self.assertTrue(row.rstrip().endswith("| 필요 |"), row)

    def test_the_rules_that_keep_a_run_harmless(self):
        """No shared database, no build in the repository, no foreign service or process, nothing taken as sent."""
        text = read(SKILL, "SKILL.md")
        sending = text[text.index("## 보내 보기"):text.index("## 판정")]
        for rule in ("하나라도 공유 환경이나 운영 환경이면 보내지 않고", "처음부터 저장소 밖의 사본에서", "git status --porcelain --ignored",
                     "내가 띄운 것인지 확인한다", "`pkill -f java` 금지", "명령을 나눠 돌릴 때는 걸지 않고", "그 후보만 쓰는 데이터를 새로 만들어",
                     "믿을 수 있는 코드에서만", "후보보다 먼저 정상 요청을 보낸다",
                     "바꾼 DB로 판정하지 않고"):
            self.assertIn(rule, sending)
        self.assertIn("보내 보지 않음(코드로 판단)", text)

    def test_neighbouring_skills_are_named_and_exist(self):
        text = read(SKILL, "SKILL.md")
        for name in ("business-rule-coverage", "claim-mutation-judge", "response-assertion-coverage"):
            self.assertIn(f"`{name}`", text)
            self.assertTrue(os.path.isfile(os.path.join(REPO_ROOT, "skills", name, "SKILL.md")), name)

    def test_the_documents_do_not_lean_on_the_tool_the_skill_came_from(self):
        for name in DOCUMENTS:
            text = read(SKILL, name).lower()
            for word in ("bbtg", "notify", "과제 설명", "맡긴 쪽", "/opt/", "흔적"):
                self.assertNotIn(word, text, f"{name}: {word}")

    def test_readme_lists_the_skill(self):
        readme = read(REPO_ROOT, "README.md")
        self.assertIn("(skills/extract-factors/SKILL.md)", readme)
        self.assertIn("## Missing inputs (extract-factors)", readme)
        self.assertIn("tests/test_extract_factors_skill_files.py", readme)


if __name__ == "__main__":
    unittest.main()
