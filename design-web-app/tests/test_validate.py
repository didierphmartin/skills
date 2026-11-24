"""validate.py: the five design documents against their schemas and against the model export.

The fixtures are a fictional application (tests/fixtures/model: a hand-written codemap export) and a valid set of
design documents for it (tests/fixtures/design). Each tests/fixtures/invalid/<case>.json edits a copy of the valid
set and names the exact `path: problem` line validate.py must print for it.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
MODEL = FIX / "model"
DESIGN = FIX / "design"
sys.path.insert(0, str(SKILL / "scripts"))
import validate  # noqa: E402

CASES = sorted((FIX / "invalid").glob("*.json"))


def _pointer(doc, path):
    parts = [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]]
    parent = doc
    for p in parts[:-1]:
        parent = parent[int(p)] if isinstance(parent, list) else parent[p]
    last = parts[-1]
    return parent, (int(last) if isinstance(parent, list) else last)


def apply_edits(design, edits):
    for e in edits:
        f = design / e["doc"]
        if e["op"] == "remove_file":
            f.unlink()
            continue
        if e["op"] == "write_text":
            f.write_text(e["value"])
            continue
        doc = json.loads(f.read_text())
        parent, key = _pointer(doc, e["path"])
        if e["op"] == "set":
            parent[key] = e["value"]
        elif e["op"] == "delete":
            del parent[key]
        elif e["op"] == "append":
            parent[key].append(e["value"])
        else:
            raise AssertionError(f"unknown edit op {e['op']}")
        f.write_text(json.dumps(doc, indent=1))


def run(design, capsys):
    code = validate.main(["--design", str(design), "--model", str(MODEL)])
    return code, capsys.readouterr().out.splitlines()


def test_schemas_are_valid_2020_12():
    from jsonschema import Draft202012Validator
    for f in sorted((SKILL / "schemas").glob("*.schema.json")):
        schema = json.loads(f.read_text())
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema", f.name
        Draft202012Validator.check_schema(schema)


def test_valid_set_passes(capsys):
    code, out = run(DESIGN, capsys)
    assert code == 0, "\n".join(out)
    assert out == ["VALID: 5 documents"]


def test_every_invalid_case_names_its_problem():
    assert len(CASES) > 60


@pytest.mark.parametrize("case", CASES, ids=[c.stem for c in CASES])
def test_invalid_case(case, tmp_path, capsys):
    spec = json.loads(case.read_text())
    design = tmp_path / "design"
    shutil.copytree(DESIGN, design)
    apply_edits(design, spec["edits"])
    code, out = run(design, capsys)
    assert code == 1, f"{spec['why']}: passed"
    assert spec["expect"] in out, f"{spec['why']}\nexpected: {spec['expect']}\ngot:\n" + "\n".join(out)
    for line in out:
        assert ": " in line, line


def test_schema_problems_stop_the_cross_checks(tmp_path, capsys):
    """A document that breaks its schema is not cross-checked: the lines are the schema's only."""
    design = tmp_path / "design"
    shutil.copytree(DESIGN, design)
    apply_edits(design, [{"doc": "resources.json", "op": "delete", "path": "/resources/1/key"},
                         {"doc": "screens.json", "op": "set", "path": "/forms/2/resource", "value": "stock"}])
    code, out = run(design, capsys)
    assert code == 1
    assert out == ["resources.json/resources/1: missing 'key'"]


def test_command_line(tmp_path):
    ok = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate.py"), "--design", str(DESIGN),
                         "--model", str(MODEL)], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    design = tmp_path / "design"
    shutil.copytree(DESIGN, design)
    (design / "auth.json").unlink()
    bad = subprocess.run([sys.executable, str(SKILL / "scripts" / "validate.py"), "--design", str(design),
                          "--model", str(MODEL)], capture_output=True, text=True)
    assert bad.returncode == 1
    assert bad.stdout.splitlines() == ["auth.json: missing"]


def test_unreadable_model_is_exit_2(tmp_path, capsys):
    code = validate.main(["--design", str(DESIGN), "--model", str(tmp_path / "nowhere")])
    assert code == 2
    assert capsys.readouterr().out.startswith("model: ")


GENERIC_FORBIDDEN = [
    # the fixture application
    "PDSIGN", "PDMENU", "PDLIST", "PDADD", "PDRPT", "PDSET", "PDUSER", "PDPART", "PDCOMM", "parts-depot",
    # the test applications of slice 1
    "COSGN", "COADM", "COUSR", "CSUSR", "CardDemo", "carddemo", "ORDLIST", "ORDMENU", "ORDCALC", "ORDSET",
]


def test_nothing_application_specific_outside_the_tests():
    for f in [SKILL / "SKILL.md", *(SKILL / "scripts").rglob("*.py"), *(SKILL / "schemas").glob("*.json"),
              *(SKILL / "references").glob("*.md")]:
        text = f.read_text()
        for word in GENERIC_FORBIDDEN:
            assert word not in text, f"{f.relative_to(SKILL)} names {word}"
