"""report.py, approve.py, openapi.py: the review report, the approval and the API document.

The designs judged by the saved answers (tests/fixtures/answers) are approved with the checked-in decisions
(tests/fixtures/decisions/<app>.json: a reviewer's answer to every question left for the review, with why).
"""
import json
from html import escape as html_escape
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from openapi_spec_validator import validate as validate_openapi

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
APPS = {"carddemo": FIX / "carddemo", "orders-list": FIX / "orders-list"}
sys.path.insert(0, str(SKILL / "scripts"))
import approve  # noqa: E402
import discover  # noqa: E402
import openapi  # noqa: E402
import place as place_script  # noqa: E402
import report  # noqa: E402
import validate  # noqa: E402

DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]


def model(app):
    return APPS[app] / "model"


def discovered(app, tmp):
    design = tmp / "design"
    assert discover.main(["--model", str(model(app)), "--project", str(APPS[app] / "project"),
                          "--design", str(design)]) == 0
    return design


def judged(app, tmp):
    design = discovered(app, tmp)
    files = sorted((FIX / "answers" / app).glob("*.json"), key=lambda f: int(f.name.split("_", 1)[0]))
    for f in files:
        assert place_script.main(["--model", str(model(app)), "--design", str(design), "-i", str(f)]) == 0, f.name
    return design


def decide(design, app, answers=None, approved=True):
    """Write the reviewer's answers (the fixture's, or those given) into decisions.json."""
    fx = json.loads((FIX / "decisions" / f"{app}.json").read_text())
    answers = fx["answers"] if answers is None else answers
    d = json.loads((design / "decisions.json").read_text())
    for q in d["questions"]:
        if q["id"] in answers:
            q["answer"] = answers[q["id"]]
    d["approved"] = approved
    (design / "decisions.json").write_text(json.dumps(d, indent=1))
    return d


def run_approve(app, design, capsys):
    capsys.readouterr()
    code = approve.main(["--model", str(model(app)), "--design", str(design)])
    return code, capsys.readouterr().out.splitlines()


@pytest.fixture(scope="module")
def judged_dirs(tmp_path_factory):
    return {app: judged(app, tmp_path_factory.mktemp(f"judged-{app}")) for app in APPS}


@pytest.fixture
def fresh(judged_dirs, tmp_path):
    """A copy of a judged design folder."""
    def get(app):
        dst = tmp_path / app / "design"
        shutil.copytree(judged_dirs[app], dst)
        return dst
    return get


@pytest.fixture(scope="module")
def approved(judged_dirs, tmp_path_factory):
    out = {}
    for app in APPS:
        dst = tmp_path_factory.mktemp(f"approved-{app}") / "design"
        shutil.copytree(judged_dirs[app], dst)
        decide(dst, app)
        assert approve.main(["--model", str(model(app)), "--design", str(dst)]) == 0
        out[app] = dst
    return out


def source_line(unit, n):
    m = json.loads((model("carddemo") / "model.json").read_text())
    for rel in m["files"]["items"].values():
        it = json.loads((model("carddemo") / rel).read_text())
        if it.get("unit") == unit:
            for s in it["source"]:
                if s["lines"][0] <= n <= s["lines"][1]:
                    return s["text"].split("\n")[n - s["lines"][0]]
    raise AssertionError(unit)


def load(design, name):
    return json.loads((design / name).read_text())


# --------------------------------------------------------------------------- the report


def render(app, design, tmp, capsys):
    out = tmp / "report.html"
    capsys.readouterr()
    code = report.main(["--model", str(model(app)), "--project", str(APPS[app] / "project"),
                        "--design", str(design), "-o", str(out)])
    assert code == 0, capsys.readouterr().out
    return out.read_text()


def test_report_renders_every_discovery_question(tmp_path, capsys):
    design = discovered("carddemo", tmp_path)
    html = render("carddemo", design, tmp_path, capsys)
    questions = load(design, "decisions.json")["questions"]
    assert len(questions) > 10
    for q in questions:
        assert f'id="q-{q["id"]}"' in html, q["id"]
    # grouped per kind, with counts
    for kind in {q["kind"] for q in questions}:
        n = len([q for q in questions if q["kind"] == kind])
        assert f'data-kind="{kind}" data-count="{n}"' in html, kind


def test_report_renders_every_rule_with_its_cobol_lines(judged_dirs, tmp_path, capsys):
    design = judged_dirs["carddemo"]
    html = render("carddemo", design, tmp_path, capsys)
    S = load(design / "draft", "screens.json")
    rules = [(f, r) for f in S["forms"] for r in f["rules"]]
    assert len(rules) == html.count('class="rule"')
    for f, r in rules:
        if r["origin"] == "program":
            ln = r["lines"]
            unit = ln["unit"].split(":", 1)[1]
            assert f'{unit} {ln["from"]}-{ln["to"]}' in html
            for ref in r["operations"]:
                assert ref in html
    # the COBOL text of each check is shown
    for f, r in rules:
        if r["origin"] == "program":
            first = source_line(r["lines"]["unit"], r["lines"]["from"])
            assert html_escape(first.strip()) in html, (r["lines"], first)
    for q in load(design, "decisions.json")["questions"]:
        assert f'id="q-{q["id"]}"' in html


def test_report_shows_the_3270_layout_and_the_web_form(judged_dirs, tmp_path, capsys):
    html = render("carddemo", judged_dirs["carddemo"], tmp_path, capsys)
    assert 'class="screen3270"' in html
    assert 'data-screen="screen:COSGN00.COSGN0A"' in html
    # literal map text placed on the grid, named fields from LAYOUTS marked
    assert "Tran:" in html
    assert 'data-layout="USERID"' in html
    assert 'class="webform"' in html
    # self-contained: no external resources
    assert not re.search(r'<(script|link|img)[^>]+(src|href)=', html)


def test_report_marks_a_field_missing_from_layouts(judged_dirs, tmp_path, capsys):
    project = tmp_path / "project"
    shutil.copytree(APPS["carddemo"] / "project", project)
    text = (project / "screen_layouts.py").read_text()
    text = re.sub(r"\n\s*MapField\('USERID',[^\n]*", "", text, count=1)
    (project / "screen_layouts.py").write_text(text)
    out = tmp_path / "r.html"
    assert report.main(["--model", str(model("carddemo")), "--project", str(project),
                        "--design", str(judged_dirs["carddemo"]), "-o", str(out)]) == 0
    html = out.read_text()
    assert 'data-missing="USERID"' in html


def test_report_lists_answers_and_where_they_land(approved, tmp_path, capsys):
    html = render("carddemo", approved["carddemo"], tmp_path, capsys)
    assert "approved" in html.lower()
    assert "auth.json/login" in html
    assert "update_pf3_save_and_back" in html


def test_report_needs_settings(capsys):
    assert report.main([]) == 2
    assert "NEED_SETTINGS" in capsys.readouterr().out


# --------------------------------------------------------------------------- the approval


def test_approval_refuses_while_not_approved(fresh, capsys):
    design = fresh("carddemo")
    decide(design, "carddemo", approved=False)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any("approved is false" in line for line in out)
    assert not (design / "resources.json").exists()


def test_approval_refuses_unanswered_questions(fresh, capsys):
    design = fresh("carddemo")
    answers = dict(json.loads((FIX / "decisions" / "carddemo.json").read_text())["answers"])
    answers.pop("login_form")
    answers.pop("access_roles")
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any("login_form" in line and "unanswered" in line for line in out)
    assert any("access_roles" in line and "unanswered" in line for line in out)
    assert not (design / "resources.json").exists() and not (design / "openapi.yaml").exists()


def test_approved_documents_and_hashes(approved):
    for app, design in approved.items():
        d = load(design, "decisions.json")
        assert d["approved"] is True
        for name in DOCS:
            assert d["approved_hash"][name] == validate.document_hash(load(design, name)), (app, name)
        assert all(q["answer"] is not None for q in d["questions"])
        assert validate.validate(design, validate.Model(model(app))) == []
        text = "".join((design / n).read_text() for n in DOCS)
        assert "discovery-proposal" not in text


def test_approval_records_review_decisions(approved):
    d = approved["carddemo"]
    A = load(d, "auth.json")
    assert A["login"]["decided_by"] == "review"
    assert all(a["decided_by"] == "review" for a in A["access"])
    S = load(d, "screens.json")
    users = next(f for f in S["forms"] if f["name"] == "users")
    assert users["decided_by"] == "review"
    pf3 = [k for k in users["keys"] if k["aid"] == "PF3" and k.get("screen") == "screen:COUSR02.COUSR2A"]
    assert pf3 == [{**pf3[0], "label": "Save", "does": "entry", "target": "update"}]
    R = load(approved["orders-list"], "resources.json")
    assert R["resources"][0]["decided_by"] == "review" and R["resources"][0]["key"] == "cpy:ORDREC#ORD-KEY"


def test_validate_cli_on_approved(approved, capsys):
    capsys.readouterr()
    assert validate.main(["--design", str(approved["carddemo"]), "--model", str(model("carddemo"))]) == 0
    assert capsys.readouterr().out.strip() == "VALID: 5 documents"


def test_approval_applies_an_access_answer(fresh, capsys):
    design = fresh("carddemo")
    answers = dict(json.loads((FIX / "decisions" / "carddemo.json").read_text())["answers"])
    answers["access_roles"] = [{"role": "admin", "forms": ["admin_menu"]}, {"role": "user", "forms": ["main_menu"]}]
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    access = {a["role"]: a for a in load(design, "auth.json")["access"]}
    assert access["admin"]["forms"] == ["admin_menu"] and access["admin"]["operations"] == []
    assert access["admin"]["decided_by"] == "review"


def test_approval_renames_on_a_name_answer(fresh, capsys):
    design = fresh("orders-list")
    d = json.loads((design / "decisions.json").read_text())
    r = json.loads((design / "draft" / "resources.json").read_text())["resources"][0]
    d["questions"].append({"id": "name_resource_orders", "kind": "name", "document": "resources.json",
                           "path": "/resources/0/name", "question": "Its name?", "proposal": "orders",
                           "answer": None, "model_ids": r["model_ids"], "evidence": r["evidence"]})
    (design / "decisions.json").write_text(json.dumps(d))
    answers = dict(json.loads((FIX / "decisions" / "orders-list.json").read_text())["answers"])
    answers["name_resource_orders"] = "purchase_orders"
    decide(design, "orders-list", answers)
    code, out = run_approve("orders-list", design, capsys)
    assert code == 0, out
    R = load(design, "resources.json")
    assert R["resources"][0]["name"] == "purchase_orders"
    assert R["not_available"][0]["operations"] == ["purchase_orders.count"]
    S = load(design, "screens.json")
    assert S["forms"][0]["resource"] == "purchase_orders"
    assert S["forms"][0]["entries"][0]["operation"] == "purchase_orders.count"
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    assert "/purchase_orders/count" in api["paths"]


def test_approval_refuses_an_answer_it_cannot_apply(fresh, capsys):
    design = fresh("carddemo")
    answers = dict(json.loads((FIX / "decisions" / "carddemo.json").read_text())["answers"])
    answers["update_password_not_required"] = {"client_rule": "required", "empty_keeps_current": False}
    answers["update_pf3_save_and_back"] = True     # the proposal's `then` is no key property
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any("update_password_not_required" in line and "cannot apply" in line for line in out)
    assert any("update_pf3_save_and_back" in line and "then" in line for line in out)
    assert not (design / "resources.json").exists()


def test_approval_refuses_a_proposal_left_in_the_documents(fresh, capsys):
    design = fresh("carddemo")
    p = design / "draft" / "screens.json"
    S = json.loads(p.read_text())
    S["forms"][0]["decided_by"] = "discovery-proposal"
    p.write_text(json.dumps(S))
    decide(design, "carddemo")
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any(line.startswith("screens.json/forms/0") and "discovery-proposal" in line for line in out)


def test_approval_needs_settings(capsys):
    assert approve.main(["--design", "x"]) == 2
    assert "NEED_SETTINGS" in capsys.readouterr().out


def test_approval_is_repeatable(approved, tmp_path, capsys):
    """Approving the same decisions again gives the same documents."""
    design = tmp_path / "design"
    shutil.copytree(approved["orders-list"], design)
    before = {n: (design / n).read_bytes() for n in [*DOCS, "openapi.yaml"]}
    code, out = run_approve("orders-list", design, capsys)
    assert code == 0, out
    assert {n: (design / n).read_bytes() for n in before} == before


# --------------------------------------------------------------------------- openapi.yaml


def api_of(design):
    return yaml.safe_load((design / "openapi.yaml").read_text())


def test_openapi_validates(approved):
    for app, design in approved.items():
        validate_openapi(api_of(design))


def test_openapi_order_app_has_no_security(approved):
    api = api_of(approved["orders-list"])
    assert "security" not in api
    assert "securitySchemes" not in api.get("components", {})
    op = api["paths"]["/orders/count"]["post"]
    assert "security" not in op
    # the session id stands for the terminal: the client sends one per browser tab
    assert any(p.get("$ref", "").endswith("/session_id") for p in op["parameters"])
    assert api["components"]["parameters"]["session_id"]["in"] == "header"
    assert op["x-not-available"][0]["commands"] == ["DUMP TRANSACTION"]


def test_openapi_login_app_is_jwt_bearer(approved):
    api = api_of(approved["carddemo"])
    assert api["components"]["securitySchemes"]["bearer"] == {"type": "http", "scheme": "bearer",
                                                               "bearerFormat": "JWT"}
    assert api["security"] == [{"bearer": []}]
    sign_on = api["paths"]["/users/sign_on"]["post"]
    assert sign_on["security"] == []
    body = sign_on["responses"]["200"]["content"]["application/json"]["schema"]
    assert "token" in body["required"]
    # the conditional transfer comes back as response data: the form the client opens next
    assert body["properties"]["next"]["enum"] == ["admin_menu", "main_menu"]
    lst = api["paths"]["/users/list"]["post"]
    assert lst["x-roles"] == ["admin"]
    assert "401" in lst["responses"] and "403" in lst["responses"]


def test_openapi_error_model_messages_and_list(approved):
    api = api_of(approved["carddemo"])
    err = api["components"]["schemas"]["Error"]
    assert set(err["properties"]) == {"code", "message", "fields"} and err["required"] == ["code", "message"]
    lst = api["paths"]["/users/list"]["post"]
    assert any(p.get("$ref", "").endswith("/cursor") for p in lst["parameters"])
    rows = lst["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["rows"]
    assert set(rows["items"]["properties"]) == {"user_id", "first_name", "last_name", "user_type"}
    assert rows["items"]["properties"]["first_name"]["maxLength"] == 20
    props = lst["responses"]["200"]["content"]["application/json"]["schema"]["properties"]
    assert {"next_cursor", "previous_cursor", "message"} <= set(props)
    R = load(approved["carddemo"], "resources.json")
    texts = {m["text"] for m in R["messages"] if "users.list" in m["operations"]}
    assert texts and {m["text"] for m in lst["x-messages"]} == texts
    assert all("condition" in m for m in lst["x-messages"])
    create = api["paths"]["/users/create"]["post"]
    req = create["requestBody"]["content"]["application/json"]["schema"]
    assert req["properties"]["fname"]["maxLength"] == 20
    # every record type is a schema
    assert "users_record" in api["components"]["schemas"]
    # the stored password is never sent back
    rec = api["components"]["schemas"]["users_record"]["properties"]
    assert rec["sec_usr_pwd"]["writeOnly"] is True


def test_openapi_version_token(approved, fresh, capsys):
    """A read with a version returns the signed token; the update that uses it sends it back."""
    design = fresh("carddemo")
    p = design / "draft" / "resources.json"
    R = json.loads(p.read_text())
    ops = {o["name"]: o for o in R["resources"][0]["operations"]}
    ops["read_for_update"]["version"] = [{"name": "fname", "field": "cpy:CSUSR01Y#SEC-USR-FNAME"}]
    ops["update"]["uses_version"] = "users.read_for_update"
    p.write_text(json.dumps(R))
    decide(design, "carddemo")
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    api = api_of(design)
    read = api["paths"]["/users/read_for_update"]["post"]
    assert "version" in read["responses"]["200"]["content"]["application/json"]["schema"]["required"]
    upd = api["paths"]["/users/update"]["post"]
    assert "version" in upd["requestBody"]["content"]["application/json"]["schema"]["required"]
    validate_openapi(api)


def test_openapi_cli_regenerates_and_refuses_changed_documents(approved, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(approved["carddemo"], design)
    before = (design / "openapi.yaml").read_text()
    (design / "openapi.yaml").unlink()
    capsys.readouterr()
    assert openapi.main(["--model", str(model("carddemo")), "--design", str(design)]) == 0
    assert (design / "openapi.yaml").read_text() == before
    S = load(design, "screens.json")
    S["forms"][0]["title"] = "changed"
    (design / "screens.json").write_text(json.dumps(S))
    capsys.readouterr()
    assert openapi.main(["--model", str(model("carddemo")), "--design", str(design)]) == 1
    assert "approved_hash" in capsys.readouterr().out
