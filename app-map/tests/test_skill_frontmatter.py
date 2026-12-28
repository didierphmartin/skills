"""Standalone tests (no pytest needed): python3 tests/test_skill_frontmatter.py

SKILL.md frontmatter follows the skill format (the rules of skill-creator/scripts/quick_validate.py)."""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
ALLOWED = {"name", "description", "license", "allowed-tools", "metadata", "compatibility", "context-references", "dependencies", "requires-skills"}


class FrontmatterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        assert m, "no frontmatter"
        cls.fm = dict(re.findall(r"^([a-z-]+): ?(.*)$", m.group(1), re.M))

    def test_keys_are_allowed(self):
        self.assertLessEqual(set(self.fm), ALLOWED)

    def test_name_matches_folder(self):
        name = self.fm["name"].strip()
        self.assertEqual(name, SKILL.name)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)

    def test_description(self):
        d = self.fm["description"].strip().strip('"')
        self.assertTrue(0 < len(d) <= 1024, len(d))
        self.assertNotRegex(d, "[<>]")

    def test_context_references_exist(self):
        for ref in self.fm.get("context-references", "").split(","):
            if ref.strip():
                self.assertTrue((SKILL / ref.strip()).is_file(), ref)

    def test_compatibility_names_the_server(self):
        self.assertIn("codemap MCP server", self.fm["compatibility"])


if __name__ == "__main__":
    unittest.main()
