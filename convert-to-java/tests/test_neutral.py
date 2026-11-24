"""The converter names no source language: what a source language means comes from the guides in the model."""
import re

from helpers import SKILL

WORDS = ["cobol", "cics", "copybook", "paragraph", "jcl", "c\\+\\+", "cpp", "commarea", "pic", "comp-3",
         "redefines", "occurs", "perform"]
SCANNED = [SKILL / "SKILL.md", *(SKILL / "references").rglob("*"), *(SKILL / "scripts").rglob("*.py"),
           *(SKILL / "scripts" / "templates").rglob("*")]


def test_no_source_language_names():
    hits = []
    for f in SCANNED:
        if f.is_file() and f.suffix != ".pyc" and "__pycache__" not in f.parts:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                for w in WORDS:
                    if re.search(rf"(?<![\w-]){w}(?![\w-])", line, re.I):
                        hits.append(f"{f.relative_to(SKILL)}:{n}: {w}")
    assert hits == []


def frontmatter():
    text = (SKILL / "SKILL.md").read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m
    return m.group(1)


def test_frontmatter():
    fm = frontmatter()
    assert re.search(r"^name: convert-to-java$", fm, re.M)
    assert not re.search(r"^requires-skills:", fm, re.M)  # none required: the key is left out
    assert not re.search(r"^uses-mcp:", fm, re.M)
    assert re.search(r"^dependencies: \[\]$", fm, re.M)
    assert re.search(r"^allowed-tools: run_skill_script$", fm, re.M)
    desc = re.search(r'^description: "(.*)"$', fm, re.M).group(1)
    assert len(desc) <= 1024


def test_scripts_stdlib_only():
    allowed = {"argparse", "ast", "builtins", "symtable", "hashlib", "tempfile", "dataclasses", "typing", "os", "posixpath", "datetime", "json", "math", "re", "shutil", "sys", "pathlib", "uuid", "subprocess", "decimal",
               "javagen", "javanames", "javabytes", "target_lang"}
    for f in (SKILL / "scripts").glob("*.py"):
        for m in re.finditer(r"^(?:from|import)\s+([\w.]+)[^;\n]*$", f.read_text(), re.M):
            assert m.group(1).split(".")[0] in allowed or m.group(1).startswith("core_"), f"{f.name}: {m.group(1)}"
