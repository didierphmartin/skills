"""SKILL.md frontmatter follows the skill format: the rules of skill-creator/scripts/quick_validate.py, plus the
SynergyAI context-references key (and the dependencies / requires-skills keys SynergyAI's skill-creator accepts)."""
import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ALLOWED = {"name", "description", "license", "allowed-tools", "metadata", "compatibility", "context-references",
           "dependencies", "requires-skills"}


def frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "no frontmatter"
    return dict(re.findall(r"^([a-z-]+): ?(.*)$", m.group(1), re.M))


def test_keys_are_allowed():
    fm = frontmatter()
    assert set(fm) <= ALLOWED, sorted(set(fm) - ALLOWED)
    assert "uses-mcp" not in fm


def test_name_matches_folder():
    name = frontmatter()["name"].strip()
    assert name == SKILL.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64


def test_description():
    d = frontmatter()["description"].strip().strip('"')
    assert 0 < len(d) <= 1024, len(d)
    assert "<" not in d and ">" not in d


def test_context_references_exist():
    refs = frontmatter().get("context-references")
    for ref in (refs or "").split(","):
        if ref.strip():
            assert (SKILL / ref.strip()).is_file(), ref
