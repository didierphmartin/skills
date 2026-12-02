"""Acceptance on the three WebSphere applications, and a fourth one never used during development (spec §9).

DayTrader 7, Plants by WebSphere and websphere-cafe each run the whole of node 3 as wf 9 does it: discover.py →
judgment from the reference answers (tests/fixtures/answers/<app>/) → decide.py with the Java standing rules
(tests/fixtures/java/rules.json) → close → approve.py. Each run is checked against spec §9 and against the counts of
expected_java_apps.json (every number explained there from the application's source).

Eclipse Cargo Tracker (tests/fixtures/java/cargotracker, see the fixtures README) is the unseen application: it has
no reference answers, so it is checked for what runs without judgment (discovery, every bundle, the drafts, the
report) and for the scripts' path to approval when each bundle is placed with its own answer_template unchanged (a
mechanical answer, no judgment): every script runs and the documents validate.
"""
import collections
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from openapi_spec_validator import validate as validate_openapi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from conftest import JAVA_FIX, SKILL  # noqa: E402
from test_java_approve import (APP_NAME, APPS, RULES, approve, decide_by_rules, discover, judge,  # noqa: E402
                               next_script, place_script, quiet, validate)

sys.path.insert(0, str(SKILL / "scripts"))
import report  # noqa: E402

EXPECTED = json.loads((Path(__file__).parent / "expected_java_apps.json").read_text()) \
    if (Path(__file__).parent / "expected_java_apps.json").exists() else {}
CARGO = JAVA_FIX / "cargotracker" / "model"
DTP = "cls:com.ibm.websphere.samples.daytrader."
BUNDLE_LIMIT = 60_000
PREFIXES = sorted({m for r in RULES for m in r["match"] if m}, key=len, reverse=True)


def load(design, name):
    return json.loads((design / name).read_text())


def prefix(qid):
    """A question's family: the longest standing-rule prefix it matches, else its first word."""
    return next((p for p in PREFIXES if qid == p or qid.startswith(p)), qid.split("_", 1)[0] + "_")


def page_docs(model):
    """{screen id: its screen document} of the page screens of a model export."""
    files = json.loads((Path(model) / "model.json").read_text())["files"].get("screens") or {}
    docs = {sid: json.loads((Path(model) / rel).read_text()) for sid, rel in files.items()}
    return {sid: d for sid, d in docs.items() if d.get("layout") == "page"}


def counts(design, closed):
    S, R, E, D = (load(design, n) for n in ("screens.json", "resources.json", "entities.json", "decisions.json"))
    ops = [o for r in R["resources"] for o in r["operations"]]
    rules = collections.Counter(r["origin"] for f in S["forms"] for r in f.get("rules", []))
    return {
        "forms": len(S["forms"]),
        "merged_forms": sum(1 for f in S["forms"] if len(f["screens"]) > 1),
        "left_out_pages": sum(1 for x in R["left_out"] if x.get("page")),
        "admin_forms": sum(1 for f in S["forms"] if f.get("admin")),
        "operations": len(ops),
        "endpoints_kept": sum(1 for o in ops if o.get("endpoint")),
        "entities": len(E["entities"]),
        "rules_by_origin": dict(sorted(rules.items())),
        "questions_by_prefix": dict(sorted(collections.Counter(prefix(q["id"]) for q in D["questions"]).items())),
        "flagged": sorted(x.split(": ", 1)[1] for x in closed.splitlines() if x.startswith("FLAGGED: ")),
    }


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """{app: (design, close's output, approve's exit code, approve's output)}, each made once."""
    out = {}
    for key, (model, app) in APPS.items():
        design = tmp_path_factory.mktemp(key) / "design"
        judge(model, app, design)
        closed = decide_by_rules(design, APP_NAME[key])
        code, text = quiet(approve.main, ["--model", str(model), "--design", str(design)])
        out[key] = (design, closed, code, text)
    return out


def values(expected):
    """The expected file's numbers without their `why`."""
    if isinstance(expected, dict) and "value" in expected:
        return expected["value"]
    if isinstance(expected, dict):
        return {k: values(v) for k, v in expected.items() if k != "why"}
    return expected


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_java_app(key, runs):
    design, closed, code, out = runs[key]
    model = APPS[key][0]
    assert code == 0, out
    lines = out.splitlines()
    assert any(x.startswith("APPROVED: ") for x in lines), out
    assert "VALID: 5 documents" in lines
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    validate_openapi(api)
    assert validate.validate(design, validate.Model(model)) == []
    S, R = load(design, "screens.json"), load(design, "resources.json")
    # every page is in exactly one form or left out
    in_forms = [s for f in S["forms"] for s in f["screens"]]
    left = [x["page"] for x in R["left_out"] if x.get("page")]
    assert len(in_forms) == len(set(in_forms)) and not set(in_forms) & set(left)
    pages = page_docs(model)
    assert sorted(in_forms + left) == sorted(pages)
    # only pages calling nothing are left out: a template or component is part of the pages using it; any other
    # left-out page holds no command calling a bean's method
    for x in R["left_out"]:
        if not x.get("page"):
            continue
        if x["reason"].startswith(("a template", "a composite component")):
            assert set(x["model_ids"][1:]) <= set(pages), x["page"]
            continue
        assert not [c for f in pages[x["page"]].get("forms", []) for c in f.get("commands", [])
                    if (c.get("action") or {}).get("method")], x["page"]
    assert values(EXPECTED[key]) == counts(design, closed)


def form_with(S, screen):
    forms = [f for f in S["forms"] if screen in f["screens"]]
    assert len(forms) == 1, screen
    return forms[0]


def ops_of(design):
    return {f"{r['name']}.{o['name']}": o for r in load(design, "resources.json")["resources"]
            for o in r["operations"]}


def test_dt7_spec_checks(runs):
    design, _, code, out = runs["dt7"]
    assert code == 0, out
    S = load(design, "screens.json")
    reg = form_with(S, "screen:/register.xhtml")
    assert "screen:/register.jsp" in reg["screens"], "the register twins are one form"
    op = ops_of(design)[next(e["operation"] for e in reg["entries"] if e["name"] == "register")]
    sig = "register(String,String,String,String,String,String,BigDecimal)"
    assert op["call"]["routine"] == DTP + "direct.TradeAction#" + sig or op["call"]["routine"].endswith(
        "TradeAction#" + sig), op["call"]["routine"]
    assert op["call"]["interface"] == DTP + "TradeServices#" + sig
    assert len(op["request"]) == 7
    assert any(r["origin"] == "program" and r["field"] == "confirm_passwd" for r in reg["rules"]), \
        "the password-confirmation rule"
    for page in ("screen:/config.xhtml", "screen:/config.jsp"):
        assert form_with(S, page).get("admin") is True, page


def test_pbw_template_no_form(runs):
    design, _, code, out = runs["pbw"]
    assert code == 0, out
    S, R = load(design, "screens.json"), load(design, "resources.json")
    tpl = "screen:/WEB-INF/PlantTemplate.xhtml"
    assert tpl not in {s for f in S["forms"] for s in f["screens"]}
    assert any(x.get("page") == tpl and x["reason"].startswith("a template") for x in R["left_out"])


def test_cafe_component_no_form_commands_on_existing_endpoints(runs):
    design, _, code, out = runs["cafe"]
    assert code == 0, out
    S, R = load(design, "screens.json"), load(design, "resources.json")
    comp = "screen:/resources/components/inputPrice.xhtml"
    assert comp not in {s for f in S["forms"] for s in f["screens"]}
    assert any(x.get("page") == comp for x in R["left_out"])
    ops = ops_of(design)
    page = form_with(S, "screen:/index.xhtml")
    reached = {(ops[e["operation"]]["endpoint"]["method"], ops[e["operation"]]["endpoint"]["path"])
               for e in page["entries"] if e.get("operation")}
    assert reached == {("GET", "/coffees"), ("POST", "/coffees"), ("DELETE", "/coffees/{id}")}


# ---- the fourth application: Eclipse Cargo Tracker, never used during development

def test_cargotracker_without_judgment(tmp_path):
    """discover, every bundle (each under the size limit), the drafts, the report: no error, no app-specific input."""
    design = tmp_path / "design"
    code, out = quiet(discover.main, ["--model", str(CARGO), "--design", str(design)])
    assert code == 0, out
    assert out.splitlines()[0] == "SOURCE: java" and "VALID: 5 documents (draft)" in out
    code, out = quiet(next_script.main, ["--model", str(CARGO), "--design", str(design)])
    assert code == 0, out
    assert json.loads(out)["status"] == "BUNDLE"
    import judgment
    for program in judgment.Design(design, CARGO).jw.programs():
        code, out = quiet(next_script.main, ["--model", str(CARGO), "--design", str(design), "--program", program])
        assert code == 0, out
        assert len(out.encode()) <= BUNDLE_LIMIT, (program, len(out.encode()))
    code, out = quiet(validate.main, ["--model", str(CARGO), "--design", str(design / "draft"), "--draft"])
    assert code == 0 and out.strip() == "VALID: 5 documents (draft)", out
    code, out = quiet(report.main, ["--model", str(CARGO), "--design", str(design), "-o", str(tmp_path / "r.html")])
    assert code == 0 and out.startswith("REPORT: "), out


def test_cargotracker_template_answers_to_approval(tmp_path):
    """Each bundle placed with its own answer_template unchanged (no judgment), the Java rules, close, approve:
    every script runs and the approved documents and openapi.yaml validate."""
    design = tmp_path / "design"
    code, out = quiet(discover.main, ["--model", str(CARGO), "--design", str(design)])
    assert code == 0, out
    while True:
        code, out = quiet(next_script.main, ["--model", str(CARGO), "--design", str(design)])
        assert code == 0, out
        b = json.loads(out)
        if b["status"] == "ALL_DONE":
            break
        f = tmp_path / "answer.json"
        f.write_text(json.dumps(b["answer_template"]))
        code, out = quiet(place_script.main, ["--model", str(CARGO), "--design", str(design), "-i", str(f)])
        assert code == 0, out
    decide_by_rules(design, "the fourth app")
    code, out = quiet(approve.main, ["--model", str(CARGO), "--design", str(design)])
    assert code == 0, out
    assert "VALID: 5 documents" in out.splitlines()
    validate_openapi(yaml.safe_load((design / "openapi.yaml").read_text()))
    assert validate.validate(design, validate.Model(CARGO)) == []
    shutil.rmtree(design)
