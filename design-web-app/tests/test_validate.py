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
    # the test applications of the Java round
    "daytrader", "DayTrader", "TradeAction", "TradeServices", "TradeAppJSF", "TradeServletAction", "plantsby",
    "PlantTemplate", "ShoppingBean", "websphere-cafe", "CafeRepository", "CafeResource", "inputPrice",
    "Plants by WebSphere", "Coffee", "Inventory", "ShoppingCart", "TradeConfig", "orderProcessingMode", "holdings",
    "trade_app",
    # the unseen application of the Java round (Eclipse Cargo Tracker): never seen during development
    "BookingServiceFacade", "BookingService", "HandlingEvent", "HandlingReport", "UnLocode", "unlocode", "Voyage",
    "voyage", "Itinerary", "itinerary", "RouteSpecification", "EventLogger", "eventLogger", "event-logger",
    "booking-flow", "pathfinder", "GraphTraversal", "TrackingId", "mapFrame", "listCargo", "cargoDetails",
]
# matched in any case
GENERIC_FORBIDDEN_ANY_CASE = ["coffee", "cargo"]


def test_nothing_application_specific_outside_the_tests():
    for f in [SKILL / "SKILL.md", *(SKILL / "scripts").rglob("*.py"), *(SKILL / "schemas").glob("*.json"),
              *(SKILL / "references").glob("*.md"), *(SKILL / "templates").glob("*"),
              SKILL / "tests" / "fixtures" / "java" / "rules.json"]:     # wf 9's Java policy is copied from it
        text = f.read_text()
        for word in GENERIC_FORBIDDEN:
            assert word not in text, f"{f.relative_to(SKILL)} names {word}"
        for word in GENERIC_FORBIDDEN_ANY_CASE:
            assert word.lower() not in text.lower(), f"{f.relative_to(SKILL)} names {word}"


def test_canonical_json_and_hash():
    """documents.md, "Approval": sorted keys, no whitespace, UTF-8, integral numbers without a fraction."""
    doc = {"b": 1, "a": [1.0, "é", {"z": None, "y": True}], "c": 0.5}
    assert validate.canonical_json(doc) == '{"a":[1,"é",{"y":true,"z":null}],"b":1,"c":0.5}'.encode("utf-8")
    import hashlib
    assert validate.document_hash(doc) == hashlib.sha256(validate.canonical_json(doc)).hexdigest()


def test_valid_set_is_the_approved_one():
    hashes = json.loads((DESIGN / "decisions.json").read_text())["approved_hash"]
    for name, digest in hashes.items():
        doc = validate.read_api(DESIGN) if name == "openapi.yaml" else json.loads((DESIGN / name).read_text())
        assert validate.document_hash(doc) == digest, name


def _draft(tmp_path):
    """design/draft/ with the four drafts, design/decisions.json beside it, not approved."""
    design = tmp_path / "design"
    draft = design / "draft"
    shutil.copytree(DESIGN, draft)
    (draft / "decisions.json").rename(design / "decisions.json")
    decisions = json.loads((design / "decisions.json").read_text())
    decisions["approved"] = False
    decisions["approved_hash"] = None
    (design / "decisions.json").write_text(json.dumps(decisions))
    return design, draft


def test_draft_may_lack_conversations_and_paging(tmp_path, capsys):
    design, draft = _draft(tmp_path)
    res = json.loads((draft / "resources.json").read_text())
    for r in res["resources"]:
        for o in r["operations"]:
            o["conversation"] = None
            if "paging" in o:
                o["paging"] = None
    (draft / "resources.json").write_text(json.dumps(res))
    code = validate.main(["--design", str(draft), "--model", str(MODEL), "--draft"])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out)
    assert out == ["VALID: 5 documents (draft)"]


def test_final_documents_need_conversations(tmp_path, capsys):
    design, draft = _draft(tmp_path)
    shutil.move(str(design / "decisions.json"), str(draft / "decisions.json"))
    res = json.loads((draft / "resources.json").read_text())
    res["resources"][1]["operations"][0]["paging"] = None
    (draft / "resources.json").write_text(json.dumps(res))
    code, out = run(draft, capsys)
    assert code == 1
    assert "resources.json/resources/1/operations/0/paging: null is not of type object" in out


def test_draft_cannot_be_approved(tmp_path, capsys):
    design, draft = _draft(tmp_path)
    decisions = json.loads((design / "decisions.json").read_text())
    decisions["approved"] = True
    decisions["approved_hash"] = json.loads((DESIGN / "decisions.json").read_text())["approved_hash"]
    (design / "decisions.json").write_text(json.dumps(decisions))
    code = validate.main(["--design", str(draft), "--model", str(MODEL), "--draft"])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert out == ["decisions.json/approved: a draft cannot be approved"]


def test_draft_still_runs_the_cross_checks(tmp_path, capsys):
    design, draft = _draft(tmp_path)
    res = json.loads((draft / "resources.json").read_text())
    del res["left_out"][0]
    (draft / "resources.json").write_text(json.dumps(res))
    code = validate.main(["--design", str(draft), "--model", str(MODEL), "--draft"])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert out == ["resources.json/left_out: screen program prog:PDRPT is accounted for nowhere "
                   "(no operation, form or left_out entry)"]


def test_draft_may_leave_a_key_open(tmp_path, capsys):
    """Discovery cannot always tell a store's key (no key field inside the record): the draft leaves the resource's
    key and the table's primary key null, with a decisions.json question; final documents need both."""
    design, draft = _draft(tmp_path)
    res = json.loads((draft / "resources.json").read_text())
    res["resources"][1]["key"] = None
    (draft / "resources.json").write_text(json.dumps(res))
    ent = json.loads((draft / "entities.json").read_text())
    ent["entities"][1]["primary_key"] = None
    (draft / "entities.json").write_text(json.dumps(ent))
    code = validate.main(["--design", str(draft), "--model", str(MODEL), "--draft"])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out)


def test_rule_lines_of_a_unit_with_no_known_span(tmp_path, capsys):
    """A program rule's lines cannot be checked when the model gives its unit no lines: said, not passed."""
    model = tmp_path / "model"
    shutil.copytree(MODEL, model)
    unit = model / "units" / "prog_PDADD.json"
    u = json.loads(unit.read_text())
    del u["lines"]
    unit.write_text(json.dumps(u))
    code = validate.main(["--design", str(DESIGN), "--model", str(model)])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert ("screens.json/forms/2/rules/1/lines: the lines of prog:PDADD are not known in the model: lines 40-42 "
            "cannot be checked") in out
