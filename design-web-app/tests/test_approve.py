"""report.py, approve.py, openapi.py: the review report, the approval and the API document.

The designs judged by the saved answers (tests/fixtures/answers) are approved with the checked-in decisions
(tests/fixtures/decisions/<app>.json: a reviewer's answer to every question left for the review, with why).
"""
import copy
import json
from html import escape as html_escape
from html import unescape as html_unescape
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
BATCH = {"carddemo": FIX / "carddemo" / "batch"}     # the converted batch project (its PROGRAMS) a job's steps run
sys.path.insert(0, str(SKILL / "scripts"))
import approve  # noqa: E402
import discover  # noqa: E402
import openapi  # noqa: E402
import place as place_script  # noqa: E402
import report  # noqa: E402
import validate  # noqa: E402

DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]
USERS = 3       # the CardDemo users resource's index (the accounts, cards and transactions resources come first)


def model(app):
    return APPS[app] / "model"


def discovered(app, tmp):
    design = tmp / "design"
    assert discover.main(["--model", str(model(app)), "--project", str(APPS[app] / "project"),
                          "--design", str(design),
                          *(["--batch-project", str(BATCH[app])] if app in BATCH else [])]) == 0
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


def question_cards(html):
    out = {}
    for part in html.split('<div class="card question')[1:]:
        qid = re.search(r'id="q-([^"]+)"', part).group(1)
        out[qid] = part.split("</details></div>")[0]
    return out


def test_report_gives_every_question_its_source_text(judged_dirs, tmp_path, capsys):
    for design in (discovered("carddemo", tmp_path / "d"), judged_dirs["carddemo"]):
        cards = question_cards(render("carddemo", design, tmp_path, capsys))
        assert cards
        for qid, body in cards.items():
            assert '<pre class="src">' in body, qid


def test_report_evidence_without_lines_falls_back(judged_dirs, tmp_path, capsys):
    """A key's evidence names no lines in the export: the report shows the line of its test in its routine."""
    m = tmp_path / "model"
    shutil.copytree(model("carddemo"), m)
    uf = m / json.loads((m / "model.json").read_text())["files"]["units"]["prog:COUSR02C"]
    u = json.loads(uf.read_text())
    pf3 = next(k for k in u["keys"] if k["aid"] == "PF3")
    pf3["evidence"] = ["ev:0123456789ab"]
    uf.write_text(json.dumps(u))
    design = tmp_path / "design"
    shutil.copytree(judged_dirs["carddemo"], design)
    d = json.loads((design / "decisions.json").read_text())
    q = next(q for q in d["questions"] if q["id"] == "update_pf3_save_and_back")
    q["evidence"] = ["ev:0123456789ab"]
    (design / "decisions.json").write_text(json.dumps(d))
    out = tmp_path / "r.html"
    assert report.main(["--model", str(m), "--project", str(APPS["carddemo"] / "project"),
                        "--design", str(design), "-o", str(out)]) == 0
    body = question_cards(out.read_text())["update_pf3_save_and_back"]
    assert "no lines in the export" not in body
    assert html_escape(source_line("prog:COUSR02C", 111).strip()) in body       # WHEN DFHPF3


def test_report_shows_the_lines_a_question_cites(judged_dirs, tmp_path, capsys):
    """The evidence is the whole paragraph (177-249); the question names lines 198-203: they are shown."""
    body = question_cards(render("carddemo", judged_dirs["carddemo"], tmp_path, capsys))[
        "update_password_not_required"]
    for n in range(198, 204):
        assert f"{n:>5}  " in html_unescape(body), n
    assert "not shown" in body and "are cut here" not in body


def test_report_puts_a_question_of_no_rendered_section_under_other(judged_dirs):
    docs, decisions, final = report.load(judged_dirs["carddemo"])
    docs["resources.json"]["not_available"][0]["forms"] = ["ghost"]
    ex = discover.Export(model("carddemo"))
    rep = report.Report(ex, {}, docs, decisions, final)
    q = next(q for q in decisions["questions"] if q["path"] == "/not_available/0")
    assert rep.where[q["id"]] == ("other", "")
    assert f'id="q-{q["id"]}"' in rep.html()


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


def test_approval_of_invalid_documents_lists_the_problems(fresh, capsys, monkeypatch):
    """Final documents that do not validate stop the approval before the API document is generated."""
    design = fresh("carddemo")
    decide(design, "carddemo")
    real = validate.validate_documents

    def invalid(docs, model, draft=False, api=False):
        return real(docs, model, draft=draft, api=api) if draft else ["resources.json/x: broken on purpose"]

    def generate(*a, **k):
        raise AssertionError("generate must not run on invalid documents")
    monkeypatch.setattr(validate, "validate_documents", invalid)
    monkeypatch.setattr(approve.openapi, "generate", generate)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert out == ["after approval, the documents do not validate:", "resources.json/x: broken on purpose"]
    assert not (design / "resources.json").exists() and not (design / "openapi.yaml").exists()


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
        # R41: the API document is part of the approval
        assert d["approved_hash"]["openapi.yaml"] == validate.document_hash(api_of(design)), app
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
    # R19: the key runs the update, then the client goes back to the calling form
    assert pf3 == [{**pf3[0], "label": "Save and back", "does": "entry", "target": "update",
                    "then": {"does": "back", "target": None}}]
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
    answers["update_pf3_save_and_back"] = {"aid": "PF3", "does": "entry", "target": "update", "after": "back"}
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any("update_password_not_required" in line and "cannot apply" in line
               and "re-run discover.py" in line for line in out)
    assert any("update_pf3_save_and_back" in line and "after: no key property" in line for line in out)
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


def inject(design, question, answer):
    """Add a question (and its answer) to a judged design's decisions.json."""
    d = json.loads((design / "decisions.json").read_text())
    d["questions"].append({"answer": None, "proposal": None, **question})
    (design / "decisions.json").write_text(json.dumps(d))
    return answer


def fixture_answers(app):
    return dict(json.loads((FIX / "decisions" / f"{app}.json").read_text())["answers"])


def test_approval_merges_forms_on_a_grouping_answer(fresh, capsys):
    """R18: a grouping answered merge: true makes the programs' forms one form; every reference follows."""
    design = fresh("carddemo")
    S = load(design / "draft", "screens.json")
    menus = [f for f in S["forms"] if f["kind"] == "menu"]
    answers = fixture_answers("carddemo")
    answers["merge_menus"] = inject(design, {
        "id": "merge_menus", "kind": "grouping", "document": "screens.json",
        "path": f"/forms/{S['forms'].index(menus[0])}",
        "question": "One page?", "proposal": {"programs": [p for f in menus for p in f["programs"]]},
        "model_ids": [p for f in menus for p in f["programs"]], "evidence": menus[0]["evidence"]},
        {"merge": True, "name": "menus", "title": "Menus"})
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    S = load(design, "screens.json")
    merged = next(f for f in S["forms"] if f["name"] == "menus")
    assert merged["programs"] == [p for f in menus for p in f["programs"]] and merged["title"] == "Menus"
    assert not any(f["name"] in ("admin_menu", "main_menu") for f in S["forms"])
    sign_on = next(f for f in S["forms"] if f["kind"] == "login")
    assert [n["to"] for n in sign_on["navigation"]] == ["menus"]
    assert {a["role"]: a["forms"] for a in load(design, "auth.json")["access"]}["user"] == [
        "menus", "accounts", "cards", "card_view", "card_update", "transactions", "transaction_reports",
        "bill_payment"]


def test_approval_keeps_apart_on_a_grouping_answer_false(fresh, capsys):
    design = fresh("carddemo")
    S = load(design / "draft", "screens.json")
    users = next(f for f in S["forms"] if f["name"] == "users")
    answers = fixture_answers("carddemo")
    answers["split_users"] = inject(design, {
        "id": "split_users", "kind": "grouping", "document": "screens.json",
        "path": f"/forms/{S['forms'].index(users)}",
        "question": "One page?", "proposal": {"programs": users["programs"]}, "model_ids": users["programs"],
        "evidence": users["evidence"]}, {"merge": False})
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1
    assert any("split_users" in line and "place.py" in line for line in out)


def test_approval_leaves_out_what_reaches_a_blocked_command(fresh, capsys):
    """R18: not_available keep: false leaves out its forms and operations; the program is then left out."""
    design = fresh("carddemo")
    answers = fixture_answers("carddemo")
    answers["not_available_comen01c"] = {"keep": False}
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    S, R, A = (load(design, n) for n in ("screens.json", "resources.json", "auth.json"))
    assert "main_menu" not in [f["name"] for f in S["forms"]]
    assert not any(n["to"] == "main_menu" for f in S["forms"] for n in f["navigation"])
    assert ("prog:COMEN01C", True) in [(x["program"], x["reason"].startswith("left out at review"))
                                       for x in R["left_out"]]
    assert not any(m["program"] == "prog:COMEN01C" for m in R["messages"])
    # its pages stay the role's
    assert {a["role"]: a["forms"] for a in A["access"]}["user"] == ["accounts", "cards", "card_view", "card_update",
                                                                    "transactions", "transaction_reports",
                                                                    "bill_payment"]
    na = next(n for n in R["not_available"] if n["program"] == "prog:COMEN01C")
    assert na["forms"] == [] and "options" not in na          # the menu's options went with it (R30)
    validate_openapi(api_of(design))


def test_approved_row_actions_and_menu_options(approved):
    """R30 / R31 in the approved documents: the menu options outside the model, and the list's row actions."""
    S, R = load(approved["carddemo"], "screens.json"), load(approved["carddemo"], "resources.json")
    rows = next(li for f in S["forms"] if f["name"] == "users" for li in f["lists"] if li["name"] == "rows")
    assert [(a["values"], a["entry"]) for a in rows["actions"]] == [(["U", "u"], "read_for_update"),
                                                                    (["D", "d"], "read_for_delete")]
    na = next(n for n in R["not_available"] if n["program"] == "prog:COADM01C")
    assert [o["option"] for o in na["options"]] == ["5", "6"]


def test_leaving_out_an_operation_drops_the_row_actions_opening_it(approved):
    docs = {n: load(approved["carddemo"], n) for n in ("resources.json", "screens.json", "auth.json")}
    approve.remove_operations(docs, {"users.read"})
    rows = next(li for f in docs["screens.json"]["forms"] if f["name"] == "users" for li in f["lists"]
                if li["name"] == "rows")
    # R36: the delete program's read is an operation of its own: only the action opening the update read goes
    assert [a["entry"] for a in rows["actions"]] == ["read_for_delete"]
    approve.remove_operations(docs, {"users.read_for_delete"})
    assert rows["actions"] == []


def test_approval_chooses_the_login_program(fresh, capsys):
    """R18: the login choice names a program: its login is drafted again from the model (discovery forced to
    that program) and placed on the judged documents."""
    design = fresh("carddemo")
    drafts = {n: load(design / "draft", n) for n in DOCS}
    want = copy.deepcopy(drafts["auth.json"])
    approve.remove_login({**drafts, "decisions.json": load(design, "decisions.json")})
    for n in DOCS:
        (design / "draft" / n).write_text(json.dumps(drafts[n]))
    answers = fixture_answers("carddemo")
    answers["login_form"] = {"program": "prog:COSGN00C"}
    answers["access_roles"] = True
    decide(design, "carddemo", answers)
    capsys.readouterr()
    assert approve.main(["--model", str(model("carddemo")), "--design", str(design)]) == 2   # needs the project
    assert "NEED_SETTINGS: --project" in capsys.readouterr().out
    code = approve.main(["--model", str(model("carddemo")), "--design", str(design),
                         "--project", str(APPS["carddemo"] / "project")])
    out = capsys.readouterr().out
    assert code == 0, out
    A = load(design, "auth.json")
    assert {k: v for k, v in A["login"].items() if k != "decided_by"} == \
        {k: v for k, v in want["login"].items() if k != "decided_by"}
    assert A["login"]["decided_by"] == "review"
    assert A["claims"] == want["claims"] and A["session"] == want["session"]
    assert [(a["role"], a["forms"]) for a in A["access"]] == [(a["role"], a["forms"]) for a in want["access"]]
    assert A["access"][0]["operations"] == ["users.list", "users.create", "users.read", "users.update",
                                            "users.read_for_delete", "users.delete"]   # two programs' reads (R36)
    assert next(f for f in load(design, "screens.json")["forms"] if f["name"] == "sign_on")["kind"] == "login"
    cols = [c for e in load(design, "entities.json")["entities"] for c in e["columns"] if c.get("role")]
    assert [c["field"] for c in cols] == ["cpy:CSUSR01Y#SEC-USR-PWD"]


def test_approval_refuses_a_login_program_that_is_no_candidate(fresh, capsys):
    design = fresh("carddemo")
    answers = fixture_answers("carddemo")
    answers["login_form"] = {"program": "prog:COUSR02C"}
    decide(design, "carddemo", answers)
    capsys.readouterr()
    code = approve.main(["--model", str(model("carddemo")), "--design", str(design),
                         "--project", str(APPS["carddemo"] / "project")])
    out = capsys.readouterr().out
    assert code == 1
    assert "prog:COUSR02C is no login candidate" in out and "re-run discover.py" in out


def test_reapproval_after_a_dropped_rule(fresh, tmp_path, capsys):
    """decisions.json keeps the draft paths (final_path beside them): approving again gives the same files."""
    design = fresh("carddemo")
    S = load(design / "draft", "screens.json")
    fi = next(i for i, f in enumerate(S["forms"]) if f["name"] == "users")
    ri = next(j for j, r in enumerate(S["forms"][fi]["rules"]) if r["origin"] == "program")
    rule = S["forms"][fi]["rules"][ri]
    answers = fixture_answers("carddemo")
    answers["drop_rule"] = inject(design, {
        "id": "drop_rule", "kind": "rule", "document": "screens.json", "path": f"/forms/{fi}/rules/{ri}",
        "question": "Keep it?", "proposal": {"keep": True}, "model_ids": rule["model_ids"],
        "evidence": rule["evidence"]}, {"keep": False})
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    q = next(q for q in load(design, "decisions.json")["questions"] if q["id"] == "drop_rule")
    assert q["path"] == f"/forms/{fi}/rules/{ri}" and q["final_path"] == f"/forms/{fi}"
    assert len(load(design, "screens.json")["forms"][fi]["rules"]) == len(S["forms"][fi]["rules"]) - 1
    before = {n: (design / n).read_bytes() for n in [*DOCS, "decisions.json", "openapi.yaml"]}
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    assert {n: (design / n).read_bytes() for n in before} == before
    assert validate.validate(design, validate.Model(model("carddemo"))) == []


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


def body_of(op):
    return op["requestBody"]["content"]["application/json"]["schema"]


def ok_of(op):
    return op["responses"]["200"]["content"]["application/json"]["schema"]


def test_openapi_validates(approved):
    for app, design in approved.items():
        validate_openapi(api_of(design))


def test_openapi_is_resource_shaped(approved):
    """R17: list GET /r, create POST /r, read GET /r/{key}, update PUT /r/{key}, delete DELETE /r/{key}, other
    actions POST /r[/{key}]/<action>, the sign-on POST /session; two operations of one kind by their names."""
    api = api_of(approved["carddemo"])
    routes = {(m, p): o["operationId"] for p, item in api["paths"].items() for m, o in item.items()}
    assert routes == {
        ("get", "/accounts/{key}"): "accounts_read",
        ("put", "/accounts/{key}"): "accounts_update",
        ("get", "/accounts/{key}/read_for_update"): "accounts_read_for_update",   # R36: the update program's read
        ("post", "/session"): "users_sign_on",
        ("get", "/users"): "users_list",
        ("post", "/users"): "users_create",
        ("get", "/users/{key}"): "users_read",
        ("put", "/users/{key}"): "users_update",
        ("delete", "/users/{key}"): "users_delete",
        ("get", "/users/{key}/read_for_delete"): "users_read_for_delete",     # R36: the delete program's own read
        ("get", "/cards"): "cards_list",
        ("get", "/cards/{key}"): "cards_read",
        ("put", "/cards/{key}"): "cards_update",
        ("get", "/cards/{key}/read_for_update"): "cards_read_for_update",
        ("get", "/accounts/{key}/read_balance"): "accounts_read_balance",     # R36: the bill payment's own read
        ("post", "/accounts/{key}/pay"): "accounts_pay",                       # an action keyed by the account
        ("get", "/transactions"): "transactions_list",
        ("post", "/transactions"): "transactions_create",                     # the key is allocated: no key in it
        ("get", "/transactions/{key}"): "transactions_read",
        ("post", "/jobs/transaction_report"): "jobs_submit",                  # D4 / P2: POST /jobs/<job>
        ("get", "/jobs"): "jobs_submitted",                                   # D5: the caller's submissions
        ("get", "/jobs/{id}"): "jobs_status",
        ("get", "/jobs/{id}/output/{dd}"): "jobs_output",
    }
    read = api["paths"]["/users/{key}"]["get"]
    assert "requestBody" not in read                         # only the key, in the path
    assert [p["name"] for p in read["parameters"]] == ["key"]
    assert read["parameters"][0]["schema"] == {"$ref": "#/components/schemas/users_record/properties/sec_usr_id"}
    assert "requestBody" not in api["paths"]["/users/{key}"]["delete"]
    lst = api["paths"]["/users"]["get"]
    assert "requestBody" not in lst and {p.get("name") for p in lst["parameters"]} >= {"sec_usr_id"}
    orders = api_of(approved["orders-list"])
    assert list(orders["paths"]) == ["/orders/count"] and "post" in orders["paths"]["/orders/count"]
    assert "requestBody" not in orders["paths"]["/orders/count"]["post"]     # no request fields


def test_reads_by_different_programs_never_merge(approved):
    """R36: the update and the delete programs' show steps read the same record and show the same fields, but each
    runs its own program, whose messages are its own: two reads; the first by program has the plain route, the
    other its named one, and the delete entry runs the delete program's read (its x-messages are that program's)."""
    R = load(approved["carddemo"], "resources.json")
    reads = [o for o in R["resources"][USERS]["operations"] if o["kind"] == "read"]
    assert [(o["name"], o["program"]) for o in reads] == [("read", "prog:COUSR02C"),
                                                          ("read_for_delete", "prog:COUSR03C")]
    assert not any(o.get("merged") for o in reads)
    S = load(approved["carddemo"], "screens.json")
    users = next(f for f in S["forms"] if f["name"] == "users")
    assert [(e["name"], e["operation"]) for e in users["entries"] if e["kind"] == "view"] == [
        ("read_for_update", "users.read"), ("read_for_delete", "users.read_for_delete")]
    api = api_of(approved["carddemo"])
    mine = {m["id"] for m in R["messages"] if "users.read_for_delete" in m["operations"]}
    got = api["paths"]["/users/{key}/read_for_delete"]["get"]["x-messages"]
    assert got and {m["id"] for m in got} == mine
    assert all(m["id"].split("_")[0] == "cousr03c" or "cousr03c" in m["id"] for m in got), got


def test_reads_by_one_program_with_one_key_and_response_are_one_read(approved):
    """R20 as R36 keeps it: two reads by the same program with the same key and response are one read (the first
    by name keeps its conversation, the other is recorded in its `merged`), every reference following."""
    docs = {n: load(approved["carddemo"], n) for n in [*DOCS, "decisions.json"]}
    r = docs["resources.json"]["resources"][USERS]
    first = next(o for o in r["operations"] if o["name"] == "read")
    r["operations"].append({**copy.deepcopy(first), "name": "read_again"})
    users = next(f for f in docs["screens.json"]["forms"] if f["name"] == "users")
    users["entries"].append({"name": "again", "kind": "view", "operation": "users.read_again"})
    approve.normalize_operations(docs)
    reads = [o for o in r["operations"] if o["kind"] == "read"]
    assert [o["name"] for o in reads] == ["read", "read_for_delete"]
    assert [x["operation"] for x in reads[0]["merged"]] == ["read_again"]
    assert users["entries"][-1]["operation"] == "users.read"


def test_routes_do_not_depend_on_other_operations(approved, fresh, capsys):
    """Dropping an operation leaves every other operation's path as it was."""
    design = fresh("carddemo")
    p = design / "draft" / "resources.json"
    R = json.loads(p.read_text())
    ops = {o["name"]: o for o in R["resources"][USERS]["operations"]}
    ops["read_for_update"]["version"] = [{"name": "fname", "field": "cpy:CSUSR01Y#SEC-USR-FNAME"}]
    p.write_text(json.dumps(R))
    decide(design, "carddemo")
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    docs = {n: load(design, n) for n in [*DOCS, "decisions.json"]}
    ex = discover.Export(model("carddemo"))

    def routes(d):
        return {o["operationId"]: (m, p) for p, item in openapi.generate(d, ex)["paths"].items()
                for m, o in item.items()}
    every = routes(docs)
    assert every["users_read"] == ("get", "/users/{key}")
    assert every["users_read_for_delete"] == ("get", "/users/{key}/read_for_delete")
    for drop in ("read", "read_for_delete", "list", "create"):
        d = copy.deepcopy(docs)
        r = d["resources.json"]["resources"][USERS]
        r["operations"] = [o for o in r["operations"] if o["name"] != drop]
        got = routes(d)
        assert got == {k: v for k, v in every.items() if k != f"users_{drop}"}, drop


def test_openapi_title_summaries_and_list_state(approved):
    api = api_of(approved["carddemo"])
    assert api["info"]["title"] == "CardDemo API"
    assert api_of(approved["orders-list"])["info"]["title"] == "Order list API"
    summaries = [o["summary"] for item in api["paths"].values() for o in item.values()]
    assert "List users" in summaries and "Sign on" in summaries and not any("prog:" in s for s in summaries)
    lst = api["paths"]["/users"]["get"]
    assert lst["x-program"] == "prog:COUSR00C"
    # the page number is the program's paging state (it moves CDEMO-CU00-PAGE-NUM there), not the resource
    assert "page" not in ok_of(lst)["properties"] and "message" in ok_of(lst)["properties"]
    assert lst["x-screen-state"] == [{"map_field": "PAGENUM", "to": "page"}]


def test_openapi_bodies_are_record_shaped(approved):
    api = api_of(approved["carddemo"])
    create = body_of(api["paths"]["/users"]["post"])
    assert create["x-record"] == "#/components/schemas/users_record"
    fname = create["properties"]["sec_usr_fname"]
    assert fname["$ref"] == "#/components/schemas/users_record/properties/sec_usr_fname"
    assert fname["x-map-length"] == 20 and fname["x-request-field"] == "fname"
    update = body_of(api["paths"]["/users/{key}"]["put"])
    assert "sec_usr_id" not in update["properties"]          # the key is in the path
    rec = api["components"]["schemas"]["users_record"]["properties"]
    assert rec["sec_usr_fname"]["maxLength"] == 20
    assert rec["sec_usr_pwd"]["writeOnly"] is True           # the stored password is never sent back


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
    sign_on = api["paths"]["/session"]["post"]
    assert sign_on["security"] == []
    body = ok_of(sign_on)
    # success: the JWT and the form the program transferred to; COMMAREA values read back stay on the server
    assert set(body["properties"]) == {"token", "next"} and body["required"] == ["token", "next"]
    assert body["properties"]["next"]["enum"] == ["admin_menu", "main_menu"]
    # a refused sign-on is a 401 with the error model (the program's message)
    assert sign_on["responses"]["401"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Error"}
    lst = api["paths"]["/users"]["get"]
    assert lst["x-roles"] == ["admin"]
    assert "401" in lst["responses"] and "403" in lst["responses"]
    assert "state_to" not in json.dumps(api) and "user_type" not in json.dumps(ok_of(sign_on))


def test_openapi_error_model_messages_and_list(approved):
    api = api_of(approved["carddemo"])
    err = api["components"]["schemas"]["Error"]
    assert set(err["properties"]) == {"code", "message", "fields", "abend"} and err["required"] == ["code", "message"]
    assert all(c in err["description"] for c in ("ABEND", "RefusedValue", "invalid_request", "not_available"))
    for ops in api["paths"].values():
        for op in ops.values():
            # every route that runs a program; the job routes (x-jobs, D5) run none: no runtime refusal
            assert ({"500"} if op.get("x-jobs") else {"422", "500"}) <= set(op["responses"]), op["operationId"]
    lst = api["paths"]["/users"]["get"]
    assert any(p.get("$ref", "").endswith("/cursor") for p in lst["parameters"])
    props = ok_of(lst)["properties"]
    rows = props["rows"]
    assert set(rows["items"]["properties"]) == {"user_id", "first_name", "last_name", "user_type"}
    assert rows["items"]["properties"]["first_name"]["maxLength"] == 20
    assert {"next_cursor", "previous_cursor", "message"} <= set(props)
    R = load(approved["carddemo"], "resources.json")
    texts = {m["text"] for m in R["messages"] if "users.list" in m["operations"]}
    assert texts and {m["text"] for m in lst["x-messages"]} == texts
    assert all("condition" in m for m in lst["x-messages"])
    assert "x-length" not in json.dumps(api)      # every length is the map's or the record's


def test_openapi_version_token(approved, fresh, capsys):
    """A read with a version returns the signed token; the update that uses it sends it back."""
    design = fresh("carddemo")
    p = design / "draft" / "resources.json"
    R = json.loads(p.read_text())
    ops = {o["name"]: o for o in R["resources"][USERS]["operations"]}
    ops["read_for_update"]["version"] = [{"name": "fname", "field": "cpy:CSUSR01Y#SEC-USR-FNAME"}]
    ops["update"]["uses_version"] = "users.read_for_update"
    p.write_text(json.dumps(R))
    decide(design, "carddemo")
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    api = api_of(design)
    # the reads now differ (one keeps a version): the first (by program) is the read, the other keeps its name
    read = api["paths"]["/users/{key}"]["get"]
    assert "version" in ok_of(read)["required"]
    assert "get" in api["paths"]["/users/{key}/read_for_delete"]
    upd = api["paths"]["/users/{key}"]["put"]
    assert "version" in body_of(upd)["required"] and "409" in upd["responses"]
    validate_openapi(api)


def test_a_response_field_showing_a_bytes_column_is_base64(approved):
    """A map field fed from a bytes entity column goes out as base64 (as the record's column does); its sibling
    text fields stay text."""
    docs = {n: load(approved["carddemo"], n) for n in [*DOCS, "decisions.json"]}
    ex = discover.Export(model("carddemo"))
    fid = "cpy:CSUSR01Y#SEC-USR-FNAME"
    col = next(c for e in docs["entities.json"]["entities"] for c in e["columns"] if c["field"] == fid)
    col["type"] = {"sql": "bytes", "length": 20}
    api = openapi.generate(docs, ex)
    read = api["paths"]["/users/{key}"]["get"]
    props = ok_of(read)["properties"]
    assert props["first_name"] == {"type": "string", "contentEncoding": "base64", "x-max-bytes": 20}
    assert "contentEncoding" not in props["last_name"] and props["last_name"]["type"] == "string"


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


def test_a_changed_openapi_is_refused(approved, tmp_path, capsys):
    """R41: openapi.yaml joins approved_hash: validate.py refuses an API document changed after the approval, and
    openapi.py refuses to write one that is not the approved one (approve again)."""
    design = tmp_path / "design"
    shutil.copytree(approved["carddemo"], design)
    api = api_of(design)
    api["info"]["title"] = "Another API"
    (design / "openapi.yaml").write_text(openapi.dump(api))
    capsys.readouterr()
    assert validate.main(["--design", str(design), "--model", str(model("carddemo"))]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "decisions.json/approved_hash/openapi.yaml: does not match openapi.yaml (changed since approval: approve again)"]
    D = load(design, "decisions.json")
    D["approved_hash"]["openapi.yaml"] = "0" * 64        # as if approved with another generator
    (design / "decisions.json").write_text(json.dumps(D))
    assert openapi.main(["--model", str(model("carddemo")), "--design", str(design)]) == 1
    assert "not the approved API document" in capsys.readouterr().out
    assert api_of(design)["info"]["title"] == "Another API"        # nothing written


def test_record_values_are_strings_with_their_cobol_type(approved):
    """R40: every value is a string on the wire; a number's column says its digits, scale and sign
    (x-cobol-type), a bytes column is base64."""
    def strings(node):
        if isinstance(node, dict):
            t = node.get("type")
            if t is not None and "properties" not in node and "items" not in node:
                assert [x for x in (t if isinstance(t, list) else [t]) if x != "null"] == ["string"], node
            for v in node.values():
                strings(v)
        elif isinstance(node, list):
            for v in node:
                strings(v)
    for design in approved.values():
        api = api_of(design)
        strings({k: v for k, v in api["components"]["schemas"].items() if k != "Error"})
        strings(api["paths"])
    # the slice-1 records hold no number: validate.py's hand-written application has one (PART-QTY, PIC 9(5))
    parts = api_of(FIX / "design")["components"]["schemas"]
    qty = next(p for r in parts.values() for n, p in (r.get("properties") or {}).items() if n == "part_qty")
    assert qty == {"type": "string", "x-cobol-type": {"numeric": True, "digits": 5, "scale": 0, "signed": False},
                   "x-field": "cpy:PDPART#PART-QTY"}
    users = api_of(approved["carddemo"])["components"]["schemas"]["users_record"]["properties"]
    assert users["sec_usr_filler"]["contentEncoding"] == "base64"


def test_approval_notes_each_rename_to_the_kind(fresh, capsys):
    """Task 5: the kind-rename replaces the judgment's or the review's name: approve.py says so."""
    design = fresh("carddemo")
    decide(design, "carddemo")
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    notes = [x for x in out if x.startswith("NOTE: ")]
    assert any(x.startswith("NOTE: users.read_for_update (prog:COUSR02C) is renamed users.read") for x in notes), out


def _path_approval(tmp, app=FIX / "txseries-paths", project="project"):
    """An Approval of drafts with paths (default: tests/fixtures/txseries-paths), its answers applied one by one."""
    design = tmp / "design"
    assert discover.main(["--model", str(app / "model"), "--project", str(app / project),
                          "--design", str(design)]) == 0
    drafts = {n: load(design / "draft", n) for n in DOCS}
    decisions = load(design, "decisions.json")
    a = approve.Approval(drafts, decisions, validate.Model(app / "model"), discover.Export(app / "model"))
    a.pre = [a.anchor(q) for q in a.D["questions"]]
    return a


@pytest.mark.parametrize("answer, unique", [(True, False), ({"unique": False}, False), ({"unique": True}, True)])
def test_approval_applies_a_path_unique_answer(answer, unique, tmp_path):
    """The path's unique question: true accepts the proposal ({unique: false}); {unique: true} makes the path and
    its index unique."""
    a = _path_approval(tmp_path)
    i = next(k for k, q in enumerate(a.D["questions"]) if q["id"] == "path_unique_orders_ordbycus")
    q = a.D["questions"][i]
    q["answer"] = answer
    a.cur = i
    a.apply(i, q)
    assert a.problems == []
    (e,) = a.docs["entities.json"]["entities"]
    assert e["paths"][0]["unique"] is unique and e["indexes"][0]["unique"] is unique


def test_approval_refuses_a_path_unique_answer_of_another_shape(tmp_path):
    a = _path_approval(tmp_path)
    i = next(k for k, q in enumerate(a.D["questions"]) if q["id"] == "path_unique_orders_ordbycus")
    q = a.D["questions"][i]
    q["answer"] = "yes"
    a.cur = i
    a.apply(i, q)
    assert a.problems == [f'decisions.json/questions/{i}: path_unique_orders_ordbycus: the answer is true (the '
                          f'proposal) or {{"unique": true | false}}']


def test_approval_refuses_a_rejected_path_proposal(tmp_path):
    """A path proposal answered false is no edit approve.py makes (the store would need a table and resource of
    its own): it says to re-run discovery with the decision as input."""
    a = _path_approval(tmp_path, FIX / "carddemo", "project-full")
    i = next(k for k, q in enumerate(a.D["questions"]) if q["id"] == "path_ccxref_cxacaix")
    q = a.D["questions"][i]
    q["answer"] = False
    a.cur = i
    a.apply(i, q)
    assert len(a.problems) == 1
    assert a.problems[0].startswith(f"decisions.json/questions/{i}: path_ccxref_cxacaix: approve.py cannot apply")
    assert "re-run discover.py" in a.problems[0]


def test_report_shows_a_tables_paths(tmp_path, capsys):
    app = FIX / "txseries-paths"
    design = tmp_path / "design"
    assert discover.main(["--model", str(app / "model"), "--project", str(app / "project"),
                          "--design", str(design)]) == 0
    out = tmp_path / "report.html"
    assert report.main(["--model", str(app / "model"), "--project", str(app / "project"), "--design", str(design),
                        "-o", str(out)]) == 0
    html = out.read_text()
    assert "index <code>orders_ordbycus</code> on ord_cust (not unique)" in html
    assert ("path <code>file:ORDBYCUS</code>: no table of its own, it reads orders through the index "
            "<code>orders_ordbycus</code> (not unique)") in html
    assert "path_unique_orders_ordbycus" in html


# --------------------------------------------------------------------------- slice 2: accounts (view, update)

def account_ops(design):
    R = load(design, "resources.json")
    res = next(r for r in R["resources"] if r["name"] == "accounts")
    return R, res, {o["name"]: o for o in res["operations"]}


def unit_routines(unit):
    m = json.loads((model("carddemo") / "model.json").read_text())
    u = json.loads((model("carddemo") / m["files"]["units"][unit]).read_text())
    return {r["name"]: r for r in u["routines"]}


def test_account_resource_from_view_and_update_programs(approved):
    """The view program and the update program act on one resource, on the account store; the other stores their
    requests reach (the cross-reference read through its alternate index, the customer) are no resources."""
    design = approved["carddemo"]
    R, res, ops = account_ops(design)
    assert (res["store"], res["record"], res["key"]) == ("file:ACCTDAT", "cpy:CVACT01Y", "cpy:CVACT01Y#ACCT-ID")
    assert {n: (o["kind"], o["program"]) for n, o in ops.items()} == {
        "read": ("read", "prog:COACTVWC"), "read_for_update": ("read", "prog:COACTUPC"),
        "update": ("update", "prog:COACTUPC"),
        "read_balance": ("read", "prog:COBIL00C"), "pay": ("action", "prog:COBIL00C")}     # slice 3: bill payment
    assert not any(o.get("merged") for o in ops.values())                  # R36: reads by two programs stay apart
    assert {r["store"] for r in R["resources"]} == {"file:ACCTDAT", "file:CARDDAT", "file:TRANSACT", "file:USRSEC",
                                                    "queue:JOBS"}
    tables = {e["store"]: e for e in load(design, "entities.json")["entities"]}
    assert {"file:ACCTDAT", "file:CUSTDAT", "file:CCXREF"} <= set(tables)
    assert [p["store"] for p in tables["file:CCXREF"]["paths"]] == ["file:CXACAIX"]
    form = next(f for f in load(design, "screens.json")["forms"] if f["resource"] == "accounts")
    assert form["programs"] == ["prog:COACTUPC", "prog:COACTVWC"]
    assert {e["name"]: e["kind"] for e in form["entries"]} == {"read_for_update": "view", "update": "edit",
                                                                "read": "view"}
    # the keys the programs map to ENTER (every other PF key) are taken off the form (an answer's does: null)
    assert [(k["aid"], k["does"]) for k in form["keys"] if k["screen"] == "screen:COACTUP.CACTUPA"] == [
        ("ENTER", "entry"), ("PF3", "back"), ("PF5", "entry"), ("PF12", "entry")]
    assert [k["aid"] for k in form["keys"] if k["screen"] == "screen:COACTVW.CACTVWA"] == ["ENTER", "PF3"]
    menu = next(f for f in load(design, "screens.json")["forms"] if f["name"] == "main_menu")
    assert [(n["option"], n["to"], n.get("entry")) for n in menu["navigation"] if n["option"] in ("1", "2")] == [
        ("1", "accounts", "read"), ("2", "accounts", "read_for_update")]
    paths = api_of(design)["paths"]
    assert set(paths["/accounts/{key}"]) >= {"get", "put"}
    assert "get" in paths["/accounts/{key}/read_for_update"]
    assert paths["/accounts/{key}"]["get"]["x-program"] == "prog:COACTVWC"
    assert paths["/accounts/{key}/read_for_update"]["get"]["x-program"] == "prog:COACTUPC"
    put = paths["/accounts/{key}"]["put"]
    body = body_of(put)
    assert "version" in body["required"]
    assert all(s.get("type") == "string" for s in body["properties"].values())          # R40: strings
    record = api_of(design)["components"]["schemas"]["accounts_record"]["properties"]
    assert record["acct_curr_bal"]["x-cobol-type"] == {"numeric": True, "digits": 12, "scale": 2, "signed": True}


def test_update_conversation_has_its_confirmation_exchange(approved):
    """C1: changes + ENTER (the program answers 'validated, press F5'), then F5: one update; the confirming exchange
    names the program's own message, attached to the update, so the client can show it before sending."""
    design = approved["carddemo"]
    R, _, ops = account_ops(design)
    xs = ops["update"]["conversation"]["exchanges"]
    assert [(x["aid"], x.get("confirms", False)) for x in xs] == [("ENTER", True), ("PF5", False)]
    cm = xs[0]["confirm_message"]
    msg = next(m for m in R["messages"] if m["id"] == cm["id"])
    assert msg["text"] == "Changes validated.Press F5 to save" and cm["map_field"] == "INFOMSG"
    assert "accounts.update" in msg["operations"] and msg["program"] == "prog:COACTUPC"
    request = {q["name"] for q in ops["update"]["request"]}
    for x in xs:                                    # every editable field goes in, on the changes and on the save
        assert {f["from"].split(".", 1)[1] for f in x["fields_from"]} == request
    put = api_of(design)["paths"]["/accounts/{key}"]["put"]
    assert put["x-confirm"] == {"message": cm["id"], "text": msg["text"], "map_field": "INFOMSG"}
    assert "not_confirmed" in put["responses"]["422"]["description"]


def test_an_operation_rewriting_a_second_store_lists_it(approved):
    """C3: the update rewrites the customer as well as the account: its stores[] lists every store its program
    reads or rewrites (the path read included), each with evidence; the customer is a table, no resource."""
    design = approved["carddemo"]
    _, _, ops = account_ops(design)
    got = {(s["store"], s["access"]) for s in ops["update"]["stores"]}
    assert got == {("file:ACCTDAT", "read"), ("file:ACCTDAT", "rewrite"), ("file:CUSTDAT", "read"),
                   ("file:CUSTDAT", "rewrite"), ("file:CXACAIX", "read")}
    rewrite = next(s for s in ops["update"]["stores"] if s["store"] == "file:CUSTDAT" and s["access"] == "rewrite")
    assert rewrite["evidence"] == unit_routines("prog:COACTUPC")["9600-WRITE-PROCESSING"]["commands"][3]["evidence"]
    assert {(s["store"], s["access"]) for s in ops["read"]["stores"]} == {
        ("file:ACCTDAT", "read"), ("file:CUSTDAT", "read"), ("file:CXACAIX", "read")}
    custdat = next(e for e in load(design, "entities.json")["entities"] if e["store"] == "file:CUSTDAT")
    assert custdat["record"] == "cpy:CVCUS01Y" and custdat["primary_key"] == ["cust_id"]
    assert api_of(design)["paths"]["/accounts/{key}"]["put"]["x-stores"] == [
        {"store": s["store"], "access": s["access"]} for s in ops["update"]["stores"]]


def test_account_version_holds_the_values_kept_between_show_and_save(approved):
    """R11: the update program keeps the values it fetched (compared again before its REWRITEs), its state and the
    customer key in its COMMAREA between show and save: they are the read's version, and the update puts each back."""
    design = approved["carddemo"]
    _, _, ops = account_ops(design)
    version = {v["field"]: v["name"] for v in ops["read_for_update"]["version"]}
    assert ops["read"].get("version") is None
    assert ops["update"]["uses_version"] == "accounts.read_for_update"
    # every old value 9700-CHECK-CHANGE-IN-REC compares with the record read for update is in the version
    lines = unit_routines("prog:COACTUPC")["9700-CHECK-CHANGE-IN-REC"]["lines"]
    text = " ".join(source_line("prog:COACTUPC", n) for n in range(lines[0], lines[1] + 1))
    compared = set(re.findall(r"ACUP-OLD-[A-Z0-9-]+", text))
    ex = discover.Export(model("carddemo"))
    d = discover.Discovery(ex, discover.Project(APPS["carddemo"] / "project"))
    kept = set()                                    # the version fields, the fields sharing their bytes, inside them
    for fid in version:
        for a in d.aliases(fid):
            kept |= {ex.fields[x]["name"] for x in {a} | ex.all_fields(a) if x in ex.fields}
    assert compared and compared <= kept, compared - kept
    assert {"prog:COACTUPC#ACUP-CHANGE-ACTION", "cpy:COCOM01Y#CDEMO-CUST-ID"} <= set(version)
    first = ops["update"]["conversation"]["exchanges"][0]
    put_back = {s["from"]: s["field"] for s in first["state_from"] if s["from"].startswith("version.")}
    assert put_back == {f"version.{n}": f for f, n in version.items()}
    get = api_of(design)["paths"]["/accounts/{key}/read_for_update"]["get"]
    assert "version" in ok_of(get)["properties"]


def test_cross_field_check_is_a_server_only_question(approved):
    """The state <-> zip prefix check is no rule the client can run: a custom rule, asked with 'server only, message
    shown as returned' proposed."""
    design = approved["carddemo"]
    form = next(f for f in load(design, "screens.json")["forms"] if f["name"] == "accounts")
    i, rule = next((i, r) for i, r in enumerate(form["rules"]) if r["kind"] == "custom" and r["field"] == "acszipc")
    assert rule["message"] == "Invalid zip code for state"
    assert (rule["lines"]["from"], rule["lines"]["to"]) == tuple(
        unit_routines("prog:COACTUPC")["1280-EDIT-US-STATE-ZIP-CD"]["lines"])
    S_index = next(k for k, f in enumerate(load(design, "screens.json")["forms"]) if f["name"] == "accounts")
    q = next(q for q in load(design, "decisions.json")["questions"]
             if q["document"] == "screens.json" and q.get("final_path", q["path"]) == f"/forms/{S_index}/rules/{i}")
    assert q["kind"] == "rule" and q["proposal"]["runs"] == "server only, message shown as returned"
    assert "server only" in q["question"]


def test_date_check_by_a_called_routine_becomes_a_date_rule(approved):
    """The program checks a date typed in three fields with a CALL to a date service (CSUTLDTC, 'YYYYMMDD'): a date
    rule over the three fields, citing the CALL."""
    design = approved["carddemo"]
    form = next(f for f in load(design, "screens.json")["forms"] if f["name"] == "accounts")
    dates = [r for r in form["rules"] if r["kind"] == "date"]
    assert [{k: v for k, v in r["params"].items() if k != "messages"} for r in dates] == [
        {"format": "YYYYMMDD", "parts": ["opnyear", "opnmon", "opnday"]},
        {"format": "YYYYMMDD", "parts": ["expyear", "expmon", "expday"]},
        {"format": "YYYYMMDD", "parts": ["risyear", "rismon", "risday"]},
        {"format": "YYYYMMDD", "parts": ["dobyear", "dobmon", "dobday"]}]
    call = next(c for c in unit_routines("prog:COACTUPC")["EDIT-DATE-LE"]["calls"] if "CSUTLDTC" in c["expr"])
    for r in dates:
        assert call["evidence"][0] in r["evidence"]
        assert r["lines"]["from"] == call["line"] and r["operations"] == ["accounts.update"]
        assert r["screen"] == "screen:COACTUP.CACTUPA"
    signed = [r for r in form["rules"] if r["kind"] == "decimal"]
    assert {r["field"] for r in signed} == {"acrdlim", "acshlim", "acurbal", "acrcycr", "acrcydb"}
    assert all(r["params"] == {"precision": 12, "scale": 2, "signed": True, "format": "numval-c", "currency": "$",
                               "decimal_point": ".", "notation": {"from": "default", "why": "no SPECIAL-NAMES clause",
                                                                  "evidence": ["ev:5c21ace74502"]}} for r in signed)
    states = next(r for r in form["rules"] if r["kind"] == "in" and r["field"] == "acsstte")
    assert "NY" in states["params"]["values"] and len(states["params"]["values"]) > 50


def test_approval_applies_a_table_key_answer(fresh, capsys):
    """A table with no resource (the customer store the account update reaches) gets its key from the answer."""
    design = fresh("carddemo")
    answers = fixture_answers("carddemo")
    answers["key_custdat"] = "cpy:CVCUS01Y#CUST-SSN"
    decide(design, "carddemo", answers)
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    custdat = next(e for e in load(design, "entities.json")["entities"] if e["store"] == "file:CUSTDAT")
    assert custdat["primary_key"] == ["cust_ssn"]
    answers["key_custdat"] = "cpy:CVACT01Y#ACCT-ID"              # a field of another record: refused
    decide(design, "carddemo", answers)                       # approval works from the drafts again
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1 and any("key_custdat" in x and "a field id of the record cpy:CVCUS01Y" in x for x in out), out


def test_a_rule_message_takes_the_literal_the_program_moves_on_the_path(approved):
    """S12: COACTUPC's edits STRING FUNCTION TRIM(WS-EDIT-VARIABLE-NAME) into their messages; each rule cites the
    literal the program MOVEs there before performing the check (MOVE 'Account Status' ..., then 1220-EDIT-YESNO)."""
    form = next(f for f in load(approved["carddemo"], "screens.json")["forms"] if f["name"] == "accounts")
    req = next(r for r in form["rules"] if r["field"] == "acsttus" and r["kind"] == "required")
    assert req["message"] == "{WS-EDIT-VARIABLE-NAME} must be supplied."
    (v,) = req["message_values"]
    assert (v["name"], v["value"], v["lines"]["from"]) == ("WS-EDIT-VARIABLE-NAME", "Account Status", 1472)
    assert "MOVE 'Account Status'" in source_line("prog:COACTUPC", 1472)
    ssn = next(r for r in form["rules"] if r["field"] == "actssn1" and r["kind"] == "pattern")
    assert ssn["message_values"][0]["value"] == "SSN: First 3 chars"     # moved in the check's own paragraph
    for r in form["rules"]:                                             # no client message keeps a hole
        names = set(re.findall(r"\{([^}]+)\}", r["message"] or ""))
        assert names <= {v["name"] for v in r.get("message_values") or []}, r


def test_a_message_with_run_time_values_is_no_client_message(approved):
    """S13: the date service's message carries the severity and message number it returns: no client message (a
    question); the date rule carries the program's own messages for the failures it checks before the call."""
    design = approved["carddemo"]
    S = load(design, "screens.json")
    i = next(k for k, f in enumerate(S["forms"]) if f["name"] == "accounts")
    j, date = next((j, r) for j, r in enumerate(S["forms"][i]["rules"]) if r["kind"] == "date"
                   and r["field"] == "opnyear")
    assert date["message"] is None
    assert date["params"]["messages"] == {
        "day_31": "{WS-EDIT-VARIABLE-NAME}:Cannot have 31 days in this month.",
        "february_30": "{WS-EDIT-VARIABLE-NAME}:Cannot have 30 days in this month.",
        "february_29": "{WS-EDIT-VARIABLE-NAME}:Not a leap year.Cannot have 29 days in this month."}
    assert date["message_values"][0]["value"] == "Open Date"
    q = next(q for q in load(design, "decisions.json")["questions"] if q["id"] == "message_accounts_opnyear")
    assert q["kind"] == "rule" and q.get("final_path", q["path"]) == f"/forms/{i}/rules/{j}"
    assert "{WS-SEVERITY}" in q["question"] and q["proposal"]["message"] is None


def test_the_information_line_is_returned(approved):
    """S14: the account programs show their information line in INFOMSG (the save's 'Changes committed to database'):
    the result names it and the API returns info_message."""
    _, _, ops = account_ops(approved["carddemo"])
    assert {n: o["conversation"]["result"].get("info_message") for n, o in ops.items()} == {
        "read": "INFOMSG", "read_for_update": "INFOMSG", "update": "INFOMSG",
        "read_balance": None, "pay": None}              # the bill payment's map has one message line (ERRMSG)
    put = api_of(approved["carddemo"])["paths"]["/accounts/{key}"]["put"]
    assert {"message", "info_message"} <= set(ok_of(put)["properties"])
    users = api_of(approved["carddemo"])["paths"]["/users/{key}"]["put"]
    assert "info_message" not in ok_of(users)["properties"]      # the user programs have no information line


# --------------------------------------------------------------------------- slice 2: cards (Task 5)

def card_ops(design):
    R = load(design, "resources.json")
    res = next(r for r in R["resources"] if r["name"] == "cards")
    return R, res, {o["name"]: o for o in res["operations"]}


def card_form(design, name):
    return next(f for f in load(design, "screens.json")["forms"] if f["name"] == name)


def test_card_resource_and_its_three_forms(approved):
    """The card list, view and update programs act on one resource on the card file, keyed by the card number; three
    forms (not merged: their screens differ), each opened from the main menu's card options."""
    design = approved["carddemo"]
    _, res, ops = card_ops(design)
    assert (res["store"], res["record"], res["key"]) == ("file:CARDDAT", "cpy:CVACT02Y", "cpy:CVACT02Y#CARD-NUM")
    assert {n: (o["kind"], o["program"]) for n, o in ops.items()} == {
        "list": ("list", "prog:COCRDLIC"), "read": ("read", "prog:COCRDSLC"),
        "read_for_update": ("read", "prog:COCRDUPC"), "update": ("update", "prog:COCRDUPC")}
    assert not any(o.get("merged") for o in ops.values())                  # R36
    assert {f["name"]: f["programs"] for f in load(design, "screens.json")["forms"] if f["resource"] == "cards"} == {
        "cards": ["prog:COCRDLIC"], "card_view": ["prog:COCRDSLC"], "card_update": ["prog:COCRDUPC"]}
    menu = card_form(design, "main_menu")
    assert [(n["option"], n["label"], n["to"]) for n in menu["navigation"] if n["option"] in ("3", "4", "5")] == [
        ("3", "Credit Card List", "cards"), ("4", "Credit Card View", "card_view"),
        ("5", "Credit Card Update", "card_update")]
    na = next(n for n in load(design, "resources.json")["not_available"] if n["program"] == "prog:COMEN01C")
    assert not {"3", "4", "5"} & {o["option"] for o in na["options"]}
    carddat = next(e for e in load(design, "entities.json")["entities"] if e["store"] == "file:CARDDAT")
    assert carddat["paths"] == [{**carddat["paths"][0], "store": "file:CARDAIX", "index": "carddat_cardaix",
                                 "unique": False}]
    user = next(a for a in load(design, "auth.json")["access"] if a["role"] == "user")
    assert {"cards", "card_view", "card_update"} <= set(user["forms"])
    assert {"cards.list", "cards.read", "cards.read_for_update", "cards.update"} <= set(user["operations"])


def test_card_list_filters_are_query_parameters(approved):
    """C4: the account and card numbers typed on the list's screen are the list's filters: optional query
    parameters of GET /cards, checked by the form's rules first; COCRDLIC compares each record read with them
    (9500-FILTER-RECORDS)."""
    design = approved["carddemo"]
    _, _, ops = card_ops(design)
    lst = card_form(design, "cards")["lists"][0]
    assert [(f["field"], f["query"], f["rules"], f["lines"]) for f in lst["filters"]] == [
        ("acctsid", "acctsid", ["account_filter_digits"], {"unit": "prog:COCRDLIC", "from": 1385, "to": 1394}),
        ("cardsid", "cardsid", ["card_filter_digits"], {"unit": "prog:COCRDLIC", "from": 1396, "to": 1405})]
    # S21: the filter's rules are references to the form's rules on its field
    for flt in lst["filters"]:
        assert all(next(r for r in card_form(design, "cards")["rules"] if r.get("id") == rid)["field"] == flt["field"]
                   for rid in flt["rules"])
    assert source_line("prog:COCRDLIC", 1386).strip() == "IF  CARD-ACCT-ID = CC-ACCT-ID"
    first = ops["list"]["conversation"]["exchanges"][0]
    assert {"map_field": "ACCTSID", "from": "request.acctsid"} in first["fields_from"]
    rules = {r["field"]: r for r in card_form(design, "cards")["rules"] if r["origin"] == "program"}
    assert rules["acctsid"]["params"] == {"regex": "^[0-9]{11}$", "allow_blank": True, "example": "00000000002"}
    assert rules["cardsid"]["operations"] == ["cards.list"]
    get = api_of(design)["paths"]["/cards"]["get"]
    params = {p["name"]: p for p in get["parameters"] if "name" in p}
    assert set(params) == {"acctsid", "cardsid"}
    assert all(p["in"] == "query" and p["required"] is False for p in params.values())
    assert params["acctsid"]["x-filter"] == {"form": "cards", "list": "rows", "field": "acctsid"}
    assert {"$ref": "#/components/parameters/cursor"} in get["parameters"]
    users = api_of(design)["paths"]["/users"]["get"]       # the user list's typed id is where it starts, no filter
    assert not any("x-filter" in p for p in users["parameters"] if "name" in p)


def test_end_of_list_flag_from_the_program(approved):
    """C5: COCRDLIC sets CA-NEXT-PAGE-NOT-EXISTS (WS-CA-NEXT-PAGE-IND LOW-VALUES) when its browse reaches the end of
    the card file: the list's end_when; the cursor keys hold the filters, so a filtered list pages both ways."""
    design = approved["carddemo"]
    _, _, ops = card_ops(design)
    paging = ops["list"]["paging"]
    end = paging["end_when"]
    assert (end["field"], end["values"]) == ("prog:COCRDLIC#WS-CA-NEXT-PAGE-IND", ["\u0000"])
    flag = discover.Export(model("carddemo")).fields[end["field"]]
    assert {"name": "CA-NEXT-PAGE-NOT-EXISTS", "values": [{"text": "LOW-VALUES", "kind": "figurative"}]} in \
        flag["conditions"]
    assert source_line("prog:COCRDLIC", 1235).strip() == "SET CA-NEXT-PAGE-NOT-EXISTS     TO TRUE"
    assert end["evidence"] and end["model_ids"]
    assert paging["page_size"] == 7
    keys = {k["name"]: k["field"] for k in paging["cursor_keys"]}
    assert keys["account_filter"] == "cpy:COCOM01Y#CDEMO-ACCT-ID" and keys["card_filter"] == "cpy:COCOM01Y#CDEMO-CARD-NUM"
    for side, aid in (("next_exchange", "PF8"), ("previous_exchange", "PF7")):
        x = paging[side]
        assert x["aid"] == aid
        assert {"map_field": "ACCTSID", "from": "cursor.account_filter"} in x["fields_from"]
        assert {"map_field": "CARDSID", "from": "cursor.card_filter"} in x["fields_from"]
    assert {k["key"] for k in paging["previous_from"]} == set(keys) == {k["key"] for k in paging["next_from"]}
    get = api_of(design)["paths"]["/cards"]["get"]
    assert get["x-paging"]["end_when"] == {"field": end["field"], "values": ["\u0000"]}
    assert {"next_cursor", "previous_cursor"} <= set(ok_of(get)["properties"])
    users = api_of(design)["paths"]["/users"]["get"]
    assert "end_when" not in users["x-paging"]                  # slice 1's short-page rule stays


def test_row_actions_open_other_forms(approved):
    """R31/R32: S and U on a row transfer to the view and the update programs with the row's account and card
    numbers in the COMMAREA: buttons opening the view form's read and the update form's read for update, the card
    number as the key and the account number typed into the target's account field."""
    design = approved["carddemo"]
    lst = card_form(design, "cards")["lists"][0]
    sel = next(c for c in lst["columns"] if c["name"] == "crdsel")
    assert sel["input"] is True                    # PROT in the map, unprotected (DFHBMFSE) and read by the program
    got = [(a["values"], a["label"], a["form"], a["entry"], a["key_from"], a.get("fill"), a["lines"]["from"],
            a["lines"]["to"]) for a in lst["actions"]]
    fill = [{"column": "acctno", "field": "acctsid"}]
    assert got == [(["S"], "View", "card_view", "read", "crdnum", fill, 517, 541),
                   (["U"], "Update", "card_update", "read_for_update", "crdnum", fill, 545, 569)]
    for a, target in zip(lst["actions"], ("card_view", "card_update")):
        entry = next(e for e in card_form(design, target)["entries"] if e["name"] == a["entry"])
        op = card_ops(design)[2][entry["operation"].split(".")[1]]
        assert op["kind"] == "read"
        assert any(f["name"] == "acctsid" and f["input"] for f in card_form(design, target)["fields"])
    assert source_line("prog:COCRDLIC", 531).strip() == "MOVE WS-ROW-ACCTNO (I-SELECTED)"
    assert not [q for q in load(design, "decisions.json")["questions"] if q["id"].startswith("row_action_cocrdlic")]


def test_selection_checks_replaced_by_row_actions_are_reported(approved):
    """COCRDLIC's 'select only one' and 'invalid action' checks (2250-EDIT-ARRAY) cannot fail once the selection
    column is the rows' buttons: their messages are dropped in the judgment record with why (replaced by row
    actions) and evidence; no rule stands for them."""
    design = approved["carddemo"]
    rec = json.loads((design / "judgment" / "prog_COCRDLIC.json").read_text())
    dropped = {m["id"]: m for m in rec["answer"]["messages"] if m["keep"] is False}
    routine = unit_routines("prog:COCRDLIC")["2250-EDIT-ARRAY"]
    for mid, text in (("cocrdlic_7", "PLEASE SELECT ONLY ONE RECORD TO VIEW OR UPDATE"),
                      ("cocrdlic_8", "INVALID ACTION CODE")):
        assert dropped[mid]["why"].startswith("replaced by row actions")
        assert routine["evidence"][0] in dropped[mid]["evidence"]
        assert not any(m["text"] == text for m in load(design, "resources.json")["messages"])
    assert not [r for r in card_form(design, "cards")["rules"] if r["field"] == "crdsel" and r["origin"] == "program"]
    # every value the program accepts (88 SELECT-OK VALUES 'S', 'U') is a row action
    select = discover.Export(model("carddemo")).fields["prog:COCRDLIC#WS-EDIT-SELECT"]["conditions"]
    assert next(c for c in select if c["name"] == "SELECT-OK")["values"] == [
        {"text": "S", "kind": "literal"}, {"text": "U", "kind": "literal"}]
    assert sorted(v for a in card_form(design, "cards")["lists"][0]["actions"] for v in a["values"]) == ["S", "U"]


def test_card_update_conversation_and_version(approved):
    """COCRDUPC as COACTUPC: read for update (the version: the state and every CCUP-OLD-* value 9300 compares before
    the REWRITE), then changes + ENTER (confirms: 'Changes validated.Press F5 to save'), then PF5. The account
    number and the expiry day, protected while the card is changed, come back from the version."""
    design = approved["carddemo"]
    R, _, ops = card_ops(design)
    rfu, upd = ops["read_for_update"], ops["update"]
    version = {v["field"]: v["name"] for v in rfu["version"]}
    lines = unit_routines("prog:COCRDUPC")["9300-CHECK-CHANGE-IN-REC"]["lines"]
    text = " ".join(source_line("prog:COCRDUPC", n) for n in range(lines[0], lines[1] + 1))
    compared = {f"prog:COCRDUPC#{n}" for n in re.findall(r"CCUP-OLD-[A-Z0-9-]+", text)}
    assert compared and compared <= set(version)
    assert "prog:COCRDUPC#CCUP-CHANGE-ACTION" in version
    assert upd["uses_version"] == "cards.read_for_update"
    xs = upd["conversation"]["exchanges"]
    assert [(x["aid"], x.get("confirms", False)) for x in xs] == [("ENTER", True), ("PF5", False)]
    msg = next(m for m in R["messages"] if m["id"] == xs[0]["confirm_message"]["id"])
    assert (msg["text"], xs[0]["confirm_message"]["map_field"]) == ("Changes validated.Press F5 to save", "INFOMSG")
    put_back = {s["from"]: s["field"] for s in xs[0]["state_from"] if s["from"].startswith("version.")}
    assert put_back == {f"version.{n}": f for f, n in version.items()}
    for x in xs:
        typed = {f["map_field"]: f["from"] for f in x["fields_from"]}
        assert typed["ACCTSID"] == "version.old_account" and typed["EXPDAY"] == "version.old_expiry_day"
        assert typed["CRDNAME"] == "request.crdname"
    assert {r["conversation"]["result"]["info_message"] for r in (rfu, upd, ops["read"], ops["list"])} == {"INFOMSG"}
    rules = [(r["field"], r["kind"], r["params"], r["operations"]) for r in card_form(design, "card_update")["rules"]
             if r["origin"] == "program"]
    assert ("expmon", "range", {"min": 1, "max": 12}, ["cards.update"]) in rules
    assert ("expyear", "range", {"min": 1950, "max": 2099}, ["cards.update"]) in rules
    assert ("crdstcd", "in", {"values": ["Y", "N"]}, ["cards.update"]) in rules
    assert ("acctsid", "pattern", {"regex": "^[0-9]{11}$", "example": "00000000001"}, ["cards.read_for_update"]) in rules
    assert card_form(design, "card_update")["first_failure_only"] == ["prog:COCRDUPC"]
    for mid in ("Record changed by some one else. Please review", "Could not lock record for update"):
        assert "cards.update" in next(m for m in R["messages"] if m["text"] == mid
                                      and m["program"] == "prog:COCRDUPC")["operations"]


def test_card_routes(approved):
    """The card routes: GET /cards (filters and cursor), GET /cards/{key} (the view program's read, the account
    number as a query parameter), GET /cards/{key}/read_for_update (its version), PUT /cards/{key} (the version
    required, x-confirm; no account number in the body: it comes back from the version)."""
    design = approved["carddemo"]
    paths = api_of(design)["paths"]
    assert {p for p in paths if p.startswith("/cards")} == {"/cards", "/cards/{key}", "/cards/{key}/read_for_update"}
    assert set(paths["/cards"]) == {"get"} and set(paths["/cards/{key}"]) == {"get", "put"}
    get = paths["/cards/{key}"]["get"]
    assert get["x-program"] == "prog:COCRDSLC"
    assert [(p["name"], p["in"]) for p in get["parameters"] if "name" in p] == [("key", "path"), ("acctsid", "query")]
    assert {"embossed_name", "expiry_month", "expiry_year", "active_status", "message", "info_message"} <= set(
        ok_of(get)["properties"])
    rfu = paths["/cards/{key}/read_for_update"]["get"]
    assert rfu["x-program"] == "prog:COCRDUPC" and "version" in ok_of(rfu)["properties"]
    put = paths["/cards/{key}"]["put"]
    body = body_of(put)
    assert "version" in body["required"] and "acctsid" not in body["properties"]
    assert set(body["properties"]) == {"crdname", "crdstcd", "expmon", "expyear", "version"}
    assert put["x-confirm"]["text"] == "Changes validated.Press F5 to save"
    assert {(s["store"], s["access"]) for s in put["x-stores"]} == {("file:CARDDAT", "read"), ("file:CARDDAT", "rewrite")}
    assert "409" in put["responses"] and "not_confirmed" in put["responses"]["422"]["description"]
    assert paths["/cards"]["get"]["x-roles"] == ["user"]


# --------------------------------------------------------------------------- slice 3: the written cases are accounted for

CARDDEMO_CASES = Path(__import__("os").environ.get("CARDDEMO_CASES") or
                      "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle/cases/carddemo")
EMPTY_FORM = ("left_out", "the program's first entry shows its empty form: the client shows the form")
NO_COMMAREA = ("left_out", "EIBCALEN 0 transfers to the sign-on: the API always gives the program its COMMAREA")
OTHER_KEY = ("left_out", "a key the program does not test (WHEN OTHER): the web form offers only the keys it tests")
# every written case of slice 3's transaction, bill payment and report programs: the design entry that runs it (an
# operation, a form's key, a list's row action) or why the design does not
SLICE3_CASES = {
    "COTRN00C": {
        "enter-from-tran-id": ("operation", "transactions.list"),
        "enter-not-numeric": ("operation", "transactions.list"),
        "enter-past-last-key": ("operation", "transactions.list"),      # the program abends (AEIP): the API's 500
        "first-entry": ("operation", "transactions.list"),               # the first page from the start
        "pf7-previous-page": ("operation", "transactions.list"),         # paging.previous_exchange
        "pf8-next-page": ("operation", "transactions.list"),             # paging.next_exchange
        "enter-select": ("row_action", "transactions", "rows", "transactions.read"),
        "enter-invalid-selection": ("left_out", "the selection is row actions (S only): no other value is sent "
                                                "(cotrn00c_2 dropped)"),
        "pf7-at-top": ("left_out", "the first page has no previous cursor (S17): PF7 on it is never sent"),
        "pf8-at-bottom": ("left_out", "the last page has no next cursor (the program's end flag, end_when): PF8 on "
                                      "it is never sent"),
        "no-commarea": NO_COMMAREA, "other-key": OTHER_KEY,
        "pf3": ("key", "transactions", "screen:COTRN00.COTRN0A", "PF3"),
    },
    "COTRN01C": {
        "enter-empty": ("operation", "transactions.read"),
        "enter-found": ("operation", "transactions.read"),
        "enter-not-found": ("operation", "transactions.read"),
        "first-entry-selected": ("row_action", "transactions", "rows", "transactions.read"),
        "first-entry-no-selection": EMPTY_FORM, "no-commarea": NO_COMMAREA, "other-key": OTHER_KEY,
        "pf3-to-caller": ("key", "transactions", "screen:COTRN01.COTRN1A", "PF3"),
        "pf3-to-menu": ("key", "transactions", "screen:COTRN01.COTRN1A", "PF3"),
        "pf4-clear": ("key", "transactions", "screen:COTRN01.COTRN1A", "PF4"),
        "pf5-to-list": ("key", "transactions", "screen:COTRN01.COTRN1A", "PF5"),
    },
    "COTRN02C": {
        **{c: ("operation", "transactions.create") for c in (
            "enter-account-not-found", "enter-account-not-numeric", "enter-add", "enter-amount-format",
            "enter-card-not-found", "enter-card-type-empty", "enter-merchant-not-numeric", "enter-no-key",
            "enter-orig-date-format", "enter-orig-date-invalid", "enter-type-not-numeric",
            "enter-confirm-no")},       # N is blank to the program: the create's confirming exchange
        "enter-confirm-invalid": ("left_out", "CONFIRM is the typed confirmation: only the conversation types it (Y), "
                                              "no other value is ever sent (cotrn02c_3 dropped)"),
        "pf5-copy-last": ("left_out", "PF5 (copy the last transaction into the inputs) is not offered: question "
                                      "add_pf5_copy_last"),
        "first-entry": EMPTY_FORM, "no-commarea": NO_COMMAREA, "other-key": OTHER_KEY,
        "pf3": ("key", "transactions", "screen:COTRN02.COTRN2A", "PF3"),
        "pf4-clear": ("key", "transactions", "screen:COTRN02.COTRN2A", "PF4"),
    },
    "COBIL00C": {
        "enter-confirm-prompt": ("operation", "accounts.read_balance"),  # and accounts.pay's confirming exchange
        "enter-empty": ("operation", "accounts.read_balance"),
        "enter-nothing-to-pay": ("operation", "accounts.pay"),     # the confirming exchange: not_confirmed (S25)
        "enter-pay": ("operation", "accounts.pay"),
        "first-entry": EMPTY_FORM, "no-commarea": NO_COMMAREA, "other-key": OTHER_KEY,
        "pf3": ("key", "bill_payment", None, "PF3"),
        "pf4-clear": ("key", "bill_payment", None, "PF4"),
    },
    "CORPT00C": {
        **{c: ("operation", "jobs.submit") for c in (
            "enter-monthly", "enter-yearly", "enter-custom",          # the submitting exchange (CONFIRM Y / y)
            "enter-monthly-confirm",          # the confirming exchange: the prompt with the report's name (D3)
            # the confirming exchange answered by the program's own message: not_confirmed (S25)
            "enter-custom-bad-date", "enter-custom-bad-month", "enter-custom-no-month", "enter-no-type")},
        "enter-confirm-no": ("left_out", "CONFIRM is the typed confirmation: only the conversation types it (Y); N "
                                         "(clear the inputs) is never sent"),
        "enter-confirm-invalid": ("left_out", "CONFIRM is the typed confirmation: only the conversation types it (Y), "
                                              "no other value is ever sent (corpt00c_22 dropped)"),
        "first-entry": EMPTY_FORM, "no-commarea": NO_COMMAREA, "other-key": OTHER_KEY,
        "pf3": ("key", "transaction_reports", None, "PF3"),
    },
}


def test_every_written_case_of_the_transaction_and_payment_programs_has_its_design_entry(approved):
    """Every written case (codemap-java oracle/cases/carddemo) of COTRN00C, COTRN01C, COTRN02C, COBIL00C and
    CORPT00C (its 14 cases: Task 4) is
    matched by an entry of the approved design (an operation, a form's key, a list's row action) or a reason the design
    does not run it, as slice 2's backend tests account for theirs."""
    design = approved["carddemo"]
    R, S = load(design, "resources.json"), load(design, "screens.json")
    refs = {f"{r['name']}.{o['name']}" for r in R["resources"] for o in r["operations"]}
    forms = {f["name"]: f for f in S["forms"]}
    for prog, cases in SLICE3_CASES.items():
        folder = CARDDEMO_CASES / prog
        if not folder.is_dir():
            pytest.skip(f"the CardDemo written cases are not at {CARDDEMO_CASES} (set CARDDEMO_CASES)")
        written = sorted(x.name for x in folder.iterdir() if (x / "case.json").is_file())
        assert sorted(cases) == written, prog
        for name, entry in cases.items():
            where = f"{prog}/{name}"
            if entry[0] == "operation":
                assert entry[1] in refs, where
            elif entry[0] == "key":
                f = forms[entry[1]]
                assert any(k["aid"] == entry[3] and k.get("screen") == entry[2] and k["does"] for k in f["keys"]), where
            elif entry[0] == "row_action":
                lst = next(li for li in forms[entry[1]]["lists"] if li["name"] == entry[2])
                assert any(a["form"] == entry[1] and
                           next(e for e in forms[a["form"]]["entries"] if e["name"] == a["entry"])["operation"]
                           == entry[3] for a in lst.get("actions") or []), where
            else:
                assert entry[0] == "left_out" and entry[1], where
    assert not R["left_out"]                     # every screen program of the export is in the design


# --------------------------------------------------------------------------- slice 3 Task 4: reports and job submission

def test_approved_report_submission(approved):
    """D4 approved: the reports form submits the transaction report job; its IDCAMS step is the REPRO the review
    confirmed; the confirm text's report name is chosen by the input typed (D3); the user role may submit it."""
    design = approved["carddemo"]
    R, S, A = (load(design, n) for n in ("resources.json", "screens.json", "auth.json"))
    jobs = next(r for r in R["resources"] if r["name"] == "jobs")
    (op,) = jobs["operations"]
    assert (op["name"], op["kind"], op["job"], jobs["key"]) == ("submit", "action", "transaction_report", None)
    first, second = op["conversation"]["exchanges"]
    assert first["confirms"] and first["confirm_message"] == {"id": "corpt00c_21", "map_field": "ERRMSG"}
    assert {"map_field": "CONFIRM", "from": "literal:Y"} in second["fields_from"]
    (job,) = R["jobs"]
    assert job["name"] == "transaction_report"
    assert [s["run"] for s in job["steps"]] == ["utility:repro", "utility:sort", "program:CBTRN03C"]
    msg = next(m for m in R["messages"] if m["id"] == "corpt00c_21")
    assert [c["literal"] for c in msg["message_values"][0]["cases"]] == ["Monthly", "Yearly", "Custom"]
    reports = next(f for f in S["forms"] if f["name"] == "transaction_reports")
    assert reports["resource"] == "jobs" and reports["entries"][0]["operation"] == "jobs.submit"
    # P14: the selection check and the custom dates' checks are the client's, each with the condition the program's
    # EVALUATE TRUE gives it (`when`): the custom dates only when CUSTOM is typed and MONTHLY and YEARLY are not, the
    # selection when none of the three is typed; the program shows its first failure only
    checks = [r for r in reports["rules"] if r["origin"] == "program"]
    assert len(checks) == 15 and "custom" not in {r["kind"] for r in checks}
    texts = {m["id"]: m["text"] for m in R["messages"]}
    assert {texts[m] for m in (f"corpt00c_{n}" for n in [*range(4, 18), 19])} == {r["message"] for r in checks}
    blank, filled = (lambda f: {"field": f, "test": "blank"}), (lambda f: {"field": f, "test": "filled"})
    select = next(r for r in checks if r["message"] == texts["corpt00c_19"])
    assert (select["field"], select["kind"], select["when"]) == \
        ("monthly", "required", [blank("monthly"), blank("yearly"), blank("custom")])
    assert all(r["when"] == [blank("monthly"), blank("yearly"), filled("custom")] for r in checks if r is not select)
    kinds = {texts[f"corpt00c_{n}"]: (r["field"], r["kind"], r["params"]) for r in checks
             for n in [4, 10, 12, 16] if r["message"] == texts[f"corpt00c_{n}"]}
    assert kinds == {texts["corpt00c_4"]: ("sdtmm", "required", {}),
                     texts["corpt00c_10"]: ("sdtmm", "range", {"min": 0, "max": 12}),
                     texts["corpt00c_12"]: ("sdtyyyy", "numeric", {}),
                     texts["corpt00c_16"]: ("sdtyyyy", "date", {"format": "YYYYMMDD",
                                                                "parts": ["sdtyyyy", "sdtmm", "sdtdd"]})}
    assert reports["first_failure_only"] == ["prog:CORPT00C"]
    access = {a["role"]: a for a in A["access"]}
    assert "jobs.submit" in access["user"]["operations"] and "transaction_reports" in access["user"]["forms"]
    assert "jobs.submit" not in access["admin"]["operations"]
    assert validate.validate_documents({n: load(design, n) for n in [*DOCS, "decisions.json"]},
                                       validate.Model(model("carddemo")), api=False) == []


def test_openapi_job_routes(approved):
    """P2 / D5: POST /jobs/<job name> runs the submitting program (its typed confirmation, the confirm text's
    values); GET /jobs, GET /jobs/{id} and GET /jobs/{id}/output/{dd} give the caller's submissions."""
    paths = api_of(approved["carddemo"])["paths"]
    post = paths["/jobs/transaction_report"]["post"]
    assert (post["x-operation"], post["x-job"], post["x-program"]) == ("jobs.submit", "transaction_report",
                                                                       "prog:CORPT00C")
    assert post["x-confirm"]["text"] == "Please confirm to print the {WS-REPORT-NAME} report..."
    assert post["x-confirm"]["message_values"][0]["placeholder"] == "WS-REPORT-NAME"
    assert set(body_of(post)["properties"]) == {"monthly", "yearly", "custom", "sdtmm", "sdtdd", "sdtyyyy", "edtmm",
                                                "edtdd", "edtyyyy"}
    assert "job_id" in ok_of(post)["properties"] and post["x-roles"] == ["user"]
    listing = paths["/jobs"]["get"]
    status = paths["/jobs/{id}"]["get"]
    output = paths["/jobs/{id}/output/{dd}"]["get"]
    assert listing["x-roles"] == status["x-roles"] == output["x-roles"] == ["user"]
    assert "404" in status["responses"] and "404" in output["responses"]
    assert "application/octet-stream" in output["responses"]["200"]["content"]
    assert status["x-jobs"]["transaction_report"]["steps"] == ["STEP10.STEP01R.PRC001", "STEP10.STEP05R",
                                                                "STEP10.STEP10R"]


def test_approval_applies_a_job_step_answer(fresh, capsys):
    """The review's answer to a job step question sets what the step runs; a value of another shape is refused."""
    answers = json.loads((FIX / "decisions" / "carddemo.json").read_text())["answers"]
    design = fresh("carddemo")
    decide(design, "carddemo", {**answers, "job_corpt00c_step_1": "refused:IDCAMS commands not reviewed"})
    code, out = run_approve("carddemo", design, capsys)
    assert code == 0, out
    assert load(design, "resources.json")["jobs"][0]["steps"][0]["run"] == "refused:IDCAMS commands not reviewed"
    shutil.rmtree(design)
    design = fresh("carddemo")
    decide(design, "carddemo", {**answers, "job_corpt00c_step_1": "utility:iebgener"})
    code, out = run_approve("carddemo", design, capsys)
    assert code == 1 and any("job_corpt00c_step_1" in x and "approve.py cannot apply" in x for x in out), out


def test_jobs_cross_checks(approved):
    """A submit naming no job, a job no operation submits, and a data set bound to a store with no table are
    refused; so is a confirm text with a {NAME} that has no message_values."""
    design = approved["carddemo"]
    docs = {n: load(design, n) for n in [*DOCS, "decisions.json"]}
    m = validate.Model(model("carddemo"))
    bad = copy.deepcopy(docs)
    R = bad["resources.json"]
    jobs = next(r for r in R["resources"] if r["name"] == "jobs")
    jobs["operations"][0]["job"] = "nothing"
    R["jobs"][0]["datasets"][0]["bind"] = "store:file:NOSUCH"
    msg = next(x for x in R["messages"] if x["id"] == "corpt00c_21")
    del msg["message_values"]
    lines = validate.validate_documents(bad, m, api=False)
    i = R["resources"].index(jobs)
    assert f"resources.json/resources/{i}/operations/0/job: no job named nothing" in lines
    assert "resources.json/jobs/0: no operation submits the job transaction_report" in lines
    assert "resources.json/jobs/0/datasets/0/bind: file:NOSUCH has no table and is no path of one" in lines
    assert any(x.endswith("confirm_message/id: corpt00c_21 holds {WS-REPORT-NAME} with no message_values entry: "
                          "the client cannot show the program's words") for x in lines), lines


def test_d3_cases_given_by_the_answer_and_the_review_approve(tmp_path, capsys):
    """Fix round 1 (Important 4): when discovery cannot draft a {NAME}'s cases (here YEARLY's WHEN also tests
    MONTHLY: the question message_values_<message>), the judgment's answer gives them on the message
    (`message_values`), or the review answers the question with them; either way the confirm text gets its values
    and the design approves. A case on a field that is no input is refused."""
    m = tmp_path / "model"
    shutil.copytree(model("carddemo"), m)
    f = m / "items" / "item_prog_CORPT00C.json"
    f.write_text(f.read_text().replace("WHEN YEARLYI OF CORPT0AI NOT = SPACES AND LOW-VALUES",
                                       "WHEN YEARLYI OF CORPT0AI NOT = SPACES AND MONTHLYI OF CORPT0AI = 'X'"))
    design = tmp_path / "design"
    assert discover.main(["--model", str(m), "--project", str(APPS["carddemo"] / "project"), "--design", str(design),
                          "--batch-project", str(BATCH["carddemo"])]) == 0
    files = sorted((FIX / "answers" / "carddemo").glob("*.json"), key=lambda f: int(f.name.split("_", 1)[0]))
    for a in files[:-1]:
        assert place_script.main(["--model", str(m), "--design", str(design), "-i", str(a)]) == 0, a.name
    D = json.loads((design / "decisions.json").read_text())
    asked = sorted(q["id"] for q in D["questions"] if q["id"].startswith("message_values_"))
    assert asked == ["message_values_corpt00c_20", "message_values_corpt00c_21"]
    ev = "ev:a701492bfbff"
    cases = [{"when": {"field": f, "test": "filled"}, "literal": lit, "evidence": [ev]}
             for f, lit in (("MONTHLY", "Monthly"), ("YEARLY", "Yearly"), ("CUSTOM", "Custom"))]
    ans = json.loads(files[-1].read_text())
    # P14: here the custom dates' checks stand under a WHEN testing two inputs (YEARLY and MONTHLY): no `when` states
    # it, so the plain rules are refused and the checks stay the program's (custom, each with its question)
    capsys.readouterr()
    (tmp_path / "plain.json").write_text(json.dumps(ans))
    assert place_script.main(["--model", str(m), "--design", str(design), "-i", str(tmp_path / "plain.json")]) == 1
    assert "a check across fields whose condition no `when` states" in capsys.readouterr().out
    for r in ans["rules"]:          # the selection check too: its WHEN OTHER negates that WHEN
        r.update({"kind": "custom", "params": {"description": "a check across the report type's inputs"}})
    msg21 = next(x for x in ans["messages"] if x["id"] == "corpt00c_21")
    ans["review"] = [{"question": "message_values_corpt00c_20", "why": "the review decides the success text"}]
    bad = copy.deepcopy(ans)
    next(x for x in bad["messages"] if x["id"] == "corpt00c_21")["message_values"] = [
        {"placeholder": "WS-REPORT-NAME", "cases": [{**cases[0], "when": {"field": "ERRMSG", "test": "filled"}}]}]
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    capsys.readouterr()
    assert place_script.main(["--model", str(m), "--design", str(design), "-i", str(tmp_path / "bad.json")]) == 1
    assert "ERRMSG is no input field of prog:CORPT00C's screens" in capsys.readouterr().out
    msg21["message_values"] = [{"placeholder": "WS-REPORT-NAME", "cases": cases}]
    (tmp_path / "ans.json").write_text(json.dumps(ans))
    assert place_script.main(["--model", str(m), "--design", str(design), "-i", str(tmp_path / "ans.json")]) == 0
    answers = {**fixture_answers("carddemo"),
               "message_values_corpt00c_20": {"placeholder": "WS-REPORT-NAME", "cases": cases},
               **{q["id"]: True for q in json.loads((design / "decisions.json").read_text())["questions"]
                  if q["id"].startswith("rule_transaction_reports")}}
    decide(design, "carddemo", answers)
    capsys.readouterr()
    assert approve.main(["--model", str(m), "--design", str(design)]) == 0, capsys.readouterr().out
    msgs = {x["id"]: x for x in load(design, "resources.json")["messages"]}
    for mid in ("corpt00c_20", "corpt00c_21"):
        assert [c["literal"] for c in msgs[mid]["message_values"][0]["cases"]] == ["Monthly", "Yearly", "Custom"]
