"""build.py: the React client generated from approved design documents.

CardDemo (sign-on, two menus by role, Users as one form with several entries) is the application with a login
form; the order list the one without. The generated project is built and its own Vitest tests run (npm), with
fetch mocked: no backend is called.
"""
import json
import re
import shutil

import pytest
import yaml

import build
from conftest import DESIGNS, GATE, KEEPER, SKILL, npm

DOCS = ["resources.json", "entities.json", "screens.json", "auth.json"]


def copy_design(app, tmp):
    dst = tmp / "design"
    shutil.copytree(DESIGNS[app], dst)
    return dst


def approve_api(design, api):
    """Write an edited openapi.yaml and its hash into approved_hash (as if approved so: R41), so that the checks
    after the approval's see it."""
    p = design / "openapi.yaml"
    p.write_text(yaml.safe_dump(api, sort_keys=False))
    d = design / "decisions.json"
    D = json.loads(d.read_text())
    D["approved_hash"]["openapi.yaml"] = build._validate_module().document_hash(yaml.safe_load(p.read_text()))
    d.write_text(json.dumps(D, indent=1))


def run_build(design, out, capsys):
    capsys.readouterr()
    code = build.main(["--design", str(design), "--out", str(out)])
    return code, capsys.readouterr().out.splitlines()


def app_model(project):
    return json.loads((project / "src" / "generated" / "app.json").read_text())


def form(model, name):
    return next(f for f in model["forms"] if f["name"] == name)


# --------------------------------------------------------------------------- approval and inputs


def test_refuses_a_document_changed_since_approval(tmp_path, capsys):
    design = copy_design("carddemo", tmp_path)
    p = design / "screens.json"
    S = json.loads(p.read_text())
    S["forms"][0]["title"] += "!"
    p.write_text(json.dumps(S, indent=1))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1
    assert out == ["screens.json: does not match decisions.json approved_hash (changed since approval)"]
    assert not (tmp_path / "client").exists()


def test_refuses_a_changed_openapi(tmp_path, capsys):
    """R41: openapi.yaml is part of the approval: one changed since (or approved before it joined) is refused."""
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    p.write_text(p.read_text().replace("CardDemo API", "Another API", 1))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1
    assert out == ["openapi.yaml: does not match decisions.json approved_hash (changed since approval)"]
    d = design / "decisions.json"
    D = json.loads(d.read_text())
    del D["approved_hash"]["openapi.yaml"]
    d.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved_hash: no hash of openapi.yaml")
    assert not (tmp_path / "client").exists()


def test_the_delete_entry_runs_the_delete_programs_read(built):
    """R36: the entry the delete screen opens with runs its own program's read, not the update program's."""
    m = app_model(built["carddemo"])
    users = form(m, "users")
    assert users["entries"]["read_for_delete"]["operation"] == "users.read_for_delete"
    assert users["entries"]["read_for_update"]["operation"] == "users.read"
    assert m["operations"]["users.read_for_delete"]["path"] == "/users/{key}/read_for_delete"


def test_values_go_as_strings_bytes_as_base64(tmp_path, capsys):
    """R40: every API input is a string; one whose schema is contentEncoding base64 is marked bytes (the runtime
    sends and reads its base64), so is a response field; a number's x-cobol-type is kept for the client's own
    formatting (build-web-backend's fictional gate design has both)."""
    code, out = run_build(GATE, tmp_path / "client", capsys)
    assert code == 0, out
    ops = app_model(tmp_path / "client")["operations"]
    save = {p["name"]: (p["bytes"], p["cobol"]) for p in ops["users.gt_save"]["params"]}
    assert save == {"gu_limit": (False, {"numeric": True, "digits": 4, "scale": 0, "signed": False}),
                    "gu_note": (True, None)}
    assert ops["users.gt_show"]["response_bytes"] == ["gt_note"]


def test_refuses_documents_not_approved(tmp_path, capsys):
    design = copy_design("orders-list", tmp_path)
    p = design / "decisions.json"
    D = json.loads(p.read_text())
    D["approved"] = False
    p.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved: false: the documents are not approved")
    D["approved"], D["approved_hash"] = True, None
    p.write_text(json.dumps(D))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and out[0].startswith("decisions.json/approved_hash: missing")
    assert not (tmp_path / "client").exists()


def test_a_reformatted_document_is_still_approved(tmp_path, capsys):
    """The hash is design-web-app's (canonical JSON): indentation and key order do not change it."""
    design = copy_design("orders-list", tmp_path)
    p = design / "screens.json"
    S = json.loads(p.read_text())
    p.write_text(json.dumps(dict(reversed(list(S.items()))), indent=4))
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 0, out


def test_refuses_an_api_document_not_written_from_the_approved_documents(tmp_path, capsys):
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    api = yaml.safe_load(p.read_text())
    api["info"]["version"] = "0.1+000000000000"
    del api["paths"]["/users"]["post"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1
    assert out[0].startswith("openapi.yaml/info/version: '0.1+000000000000' is not")
    assert "openapi.yaml: no route for users.create (write it again with design-web-app's openapi.py)" in out


def test_settings_and_unreadable_inputs(tmp_path, capsys):
    capsys.readouterr()
    assert build.main(["--out", str(tmp_path)]) == 2
    assert capsys.readouterr().out.strip() == "NEED_SETTINGS: --design"
    assert build.main(["--design", str(DESIGNS["carddemo"])]) == 2
    assert capsys.readouterr().out.strip() == "NEED_SETTINGS: --out"
    code, out = run_build(tmp_path / "nowhere", tmp_path / "client", capsys)
    assert code == 2 and out[0].startswith("design: ") and "is missing" in out[0]
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "mine.txt").write_text("x")
    code, out = run_build(DESIGNS["carddemo"], tmp_path / "busy", capsys)
    assert code == 2 and out == [f"out: {tmp_path / 'busy'} is not empty and was not written by build-web-client"]


def test_a_rebuild_replaces_what_it_wrote_and_keeps_the_rest(tmp_path, capsys):
    out_dir = tmp_path / "client"
    assert run_build(DESIGNS["carddemo"], out_dir, capsys)[0] == 0
    (out_dir / "node_modules").mkdir()
    (out_dir / "node_modules" / "kept").write_text("x")
    (out_dir / "src" / "stale.ts").write_text("x")
    code, out = run_build(DESIGNS["orders-list"], out_dir, capsys)
    assert code == 0 and out[0] == f"BUILT: {out_dir} (1 forms, 1 operations, login none)"
    assert (out_dir / "node_modules" / "kept").is_file()
    assert not (out_dir / "src" / "stale.ts").exists()
    assert sorted(p.name for p in (out_dir / "src" / "validation").iterdir()) == \
        ["index.ts", "orders.test.ts", "orders.ts"]
    assert not [p for p in out_dir.iterdir() if p.name.startswith((".build-new-", ".build-old-"))]


# --------------------------------------------------------------------------- what the client is made of


def test_layout(built):
    p = built["carddemo"]
    for rel in ("package.json", "package-lock.json", "index.html", "vite.config.ts", "tsconfig.json", ".gitignore",
                "src/main.tsx", "src/App.tsx", "src/generated/app.json", "src/api/operations.ts",
                "src/validation/index.ts", "src/__tests__/app.test.tsx", ".build-web-client.json"):
        assert (p / rel).is_file(), rel
    for name in DOCS + ["decisions.json", "openapi.yaml"]:
        assert (p / "design" / name).read_bytes() == (DESIGNS["carddemo"] / name).read_bytes()
    pkg = json.loads((p / "package.json").read_text())
    for deps in (pkg["dependencies"], pkg["devDependencies"]):
        assert all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in deps.values()), deps   # exact pins only
    assert pkg["dependencies"]["react"] == "18.3.1"
    assert "openapi-typescript design/openapi.yaml" in pkg["scripts"]["gen:api"]
    lock = json.loads((p / "package-lock.json").read_text())
    assert lock["packages"][""]["dependencies"] == pkg["dependencies"]


def test_routes_and_the_login(built):
    m = app_model(built["carddemo"])
    S = json.loads((DESIGNS["carddemo"] / "screens.json").read_text())
    assert [f["name"] for f in m["forms"]] == [f["name"] for f in S["forms"]]
    L = m["login"]
    assert (L["form"], L["operation"], L["user_id_field"], L["password_field"]) == \
        ("sign_on", "users.sign_on", "userid", "passwd")
    # the sign-on's conditional next (R14), its COMMAREA field read as the claim that fills it
    assert L["next_when"] == [{"claim": "role", "values": ["A"], "unknown": False, "form": "admin_menu"},
                              {"claim": None, "values": None, "unknown": False, "form": "main_menu"}]
    assert L["roles"] == {"A": "admin", "U": "user"} and L["role_claim"] == "role"
    assert L["access"] == {"admin": ["admin_menu", "users"],
                           "user": ["main_menu", "accounts", "cards", "card_view", "card_update", "transactions",
                                    "transaction_reports", "bill_payment"]}
    ops = m["operations"]
    assert ops["users.sign_on"]["sign_on"] and (ops["users.sign_on"]["method"], ops["users.sign_on"]["path"]) == \
        ("POST", "/session")
    assert {r: (o["method"], o["path"]) for r, o in ops.items() if not o["sign_on"]} == {
        "users.list": ("GET", "/users"), "users.create": ("POST", "/users"), "users.read": ("GET", "/users/{key}"),
        "users.update": ("PUT", "/users/{key}"), "users.delete": ("DELETE", "/users/{key}"),
        "users.read_for_delete": ("GET", "/users/{key}/read_for_delete"),    # R36: the delete program's own read
        "accounts.read": ("GET", "/accounts/{key}"), "accounts.update": ("PUT", "/accounts/{key}"),
        "accounts.read_for_update": ("GET", "/accounts/{key}/read_for_update"),
        "cards.list": ("GET", "/cards"), "cards.read": ("GET", "/cards/{key}"), "cards.update": ("PUT", "/cards/{key}"),
        "cards.read_for_update": ("GET", "/cards/{key}/read_for_update"),
        "accounts.pay": ("POST", "/accounts/{key}/pay"), "accounts.read_balance": ("GET", "/accounts/{key}/read_balance"),
        "transactions.list": ("GET", "/transactions"), "transactions.create": ("POST", "/transactions"),
        "transactions.read": ("GET", "/transactions/{key}"),
        "jobs.submit": ("POST", "/jobs/transaction_report")}         # D4 / P2 (the job routes: the jobs page)
    assert ops["users.list"]["cursor"] and not any(o["session_header"] for o in ops.values())
    signon = form(m, "sign_on")["screens"][0]
    assert [(f["name"], f["password"]) for f in signon["fields"]] == [("userid", False), ("passwd", True)]


def test_no_login_form_no_guard_and_a_tab_session_id(built):
    m = app_model(built["orders-list"])
    assert m["login"] is None and m["session"] == {"scope": "browser_tab", "claim": None}
    assert m["landing"] == "orders"
    assert all(o["session_header"] for o in m["operations"].values())
    # a form with no screen: a page with its entry buttons only
    f = form(m, "orders")
    assert f["screens"] == [{"id": None, "label": "Count", "primary": "count", "fields": [], "lists": [],
                             "keys": [], "buttons": ["count"]}]


def test_one_form_with_several_entries(built):
    """Each entry shows the screen its keys belong to; the inputs come from the map fields its exchanges type
    into, the response fields go to the form fields of their map fields."""
    f = form(app_model(built["carddemo"]), "users")
    assert [(s["label"], s["primary"]) for s in f["screens"]] == \
        [("List", "list"), ("Add", "create"), ("Edit", "update"), ("Delete", "delete")]
    e = f["entries"]
    assert e["read_for_update"]["screen"] == e["update"]["screen"] == "screen:COUSR02.COUSR2A"
    assert [(p["in"], p["name"], p["field"]) for p in e["update"]["params"]] == [
        ("path", "key", "usridin"), ("body", "sec_usr_fname", "fname"), ("body", "sec_usr_lname", "lname"),
        ("body", "sec_usr_pwd", "passwd"), ("body", "sec_usr_type", "usrtype")]
    assert [p["password"] for p in e["update"]["params"]] == [False, False, False, True, False]
    assert e["read_for_delete"]["fill"] == {"first_name": ["fname"], "last_name": ["lname"], "user_type": ["usrtype"]}
    assert e["list"]["rows"] == {"list": "rows", "columns": {"user_id": "usrid", "first_name": "fname",
                                                             "last_name": "lname", "user_type": "utype"}}
    delete = next(s for s in f["screens"] if s["primary"] == "delete")
    assert [(x["name"], x["input"]) for x in delete["fields"]] == \
        [("usridin", True), ("fname", False), ("lname", False), ("usrtype", False)]   # shown: typed or filled
    # PF3 save-and-back (R19): run the update, then back
    edit = next(s for s in f["screens"] if s["primary"] == "update")
    assert {k["aid"]: (k["does"], k["target"], k["then"]) for k in edit["keys"]}["PF3"] == \
        ("entry", "update", {"does": "back", "target": None})


def test_menus_and_not_available_options(built):
    """Menu items come from navigation; the options the translation cannot reach (not_available options, R12 /
    R30) are items of their own, shown disabled with the design's label, read from the structured options (no
    parsing of the reason) and without program names."""
    m = app_model(built["carddemo"])
    admin, main = form(m, "admin_menu"), form(m, "main_menu")
    assert [(n["option"], n["to"], n["entry"]) for n in admin["navigation"] if n["option"]] == [
        ("1", "users", "list"), ("2", "users", "create"), ("3", "users", "read_for_update"),
        ("4", "users", "read_for_delete")]
    assert [(u["option"], u["label"]) for u in admin["unavailable"]] == [
        ("5", "Transaction Type List/Update (Db2)"), ("6", "Transaction Type Maintenance (Db2)")]
    # options 6-10 lead to programs of the model left out of the approved slice (no form, not offered); option 11's
    # program is not in the model
    assert [u["option"] for u in main["unavailable"]] == ["11"]
    assert main["unavailable"][0]["label"] == "Pending Authorization View"
    assert admin["screens"][0]["lists"] == []          # the option table is the navigation, not a list
    assert all(set(u) == {"option", "label"} for f in m["forms"] for u in f["unavailable"])
    R = json.loads((DESIGNS["carddemo"] / "resources.json").read_text())
    programs = {o["program"] for n in R["not_available"] for o in n.get("options") or []}
    text = (built["carddemo"] / "src" / "generated" / "app.json").read_text()
    assert programs and not [p for p in programs if p in text]       # developer metadata stays in design/


def test_row_actions_replace_the_selection_column(built):
    """R31: the list's selection values that transfer are row actions: a button per row opening the target entry
    with the row's key in the field that entry's route key is typed in; the selection column is not shown."""
    f = form(app_model(built["carddemo"]), "users")
    lst = next(li for s in f["screens"] for li in s["lists"] if li["name"] == "rows")
    assert [c["name"] for c in lst["columns"]] == ["usrid", "fname", "lname", "utype"]
    assert lst["actions"] == [
        {"label": "Update", "values": ["U", "u"], "form": "users", "entry": "read_for_update", "key_from": "usrid",
         "field": "usridin", "fill": []},
        {"label": "Delete", "values": ["D", "d"], "form": "users", "entry": "read_for_delete", "key_from": "usrid",
         "field": "usridin", "fill": []}]
    cards = next(li for s in form(app_model(built["carddemo"]), "cards")["screens"] for li in s["lists"])
    assert [c["name"] for c in cards["columns"]] == ["acctno", "crdnum", "crdsts"]
    assert [(a["label"], a["form"], a["entry"], a["key_from"], a["field"], a["fill"]) for a in cards["actions"]] == [
        ("View", "card_view", "read", "crdnum", "cardsid", [{"column": "acctno", "field": "acctsid"}]),
        ("Update", "card_update", "read_for_update", "crdnum", "cardsid", [{"column": "acctno", "field": "acctsid"}])]


def test_refuses_a_required_input_no_field_fills(tmp_path, capsys):
    """An entry's route key (or another required input) that no form field fills would be sent empty: refused,
    with the row actions that open such an entry."""
    design = copy_design("carddemo", tmp_path)
    p = design / "openapi.yaml"
    api = yaml.safe_load(p.read_text())
    api["paths"]["/users/{key}"]["get"]["parameters"][0]["x-request-field"] = "nosuch"
    approve_api(design, api)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and not (tmp_path / "client").exists()
    S = json.loads((design / "screens.json").read_text())
    i = next(k for k, f in enumerate(S["forms"]) if f["name"] == "users")
    j = next(k for k, e in enumerate(S["forms"][i]["entries"]) if e["name"] == "read_for_update")
    assert (f"screens.json/forms/{i}/entries/{j}: read_for_update sends the required path input key (request field "
            f"nosuch), which no field of the form users fills (the operation's exchanges type it into no map field "
            f"of the form)") in out
    assert f"screens.json/forms/{i}/lists/rows/actions/0: the entry users/read_for_update takes no input the row's " \
           f"usrid can fill" in out


# --------------------------------------------------------------------------- validators


def _generated_messages(project, name):
    text = (project / "src" / "validation" / f"{name}.ts").read_text()
    return re.findall(r'message: ("(?:[^"\\]|\\.)*")', text)


def test_validators_are_the_design_rules_with_their_messages(built):
    """Every rule of a form is a validator with its original message (a map rule with none gets the client's
    default); nothing else is: a message about stored data (e.g. not found, already exists) is never a validator."""
    S = json.loads((DESIGNS["carddemo"] / "screens.json").read_text())
    R = json.loads((DESIGNS["carddemo"] / "resources.json").read_text())
    rule_texts = {r["message"] for f in S["forms"] for r in f["rules"] if r["message"]}
    for f in S["forms"]:
        got = [json.loads(m) for m in _generated_messages(built["carddemo"], f["name"])]
        want = [r["message"] if r["message"] is not None else build.DEFAULT_MESSAGE[r["kind"]](r["params"])
                for r in build.form_rules(f, app_model(built["carddemo"])["operations"])]
        assert got == want, f["name"]
        # the design's message, each {NAME} replaced by the literal the program moves there (S12)
        assert {build.with_values(r["message"], r.get("message_values")) for r in f["rules"] if r["message"]} <= set(got)
        assert not any("{" in m for m in got if m)
    others = {m["text"] for m in R["messages"]} - rule_texts
    assert "User not found. Try again ..." in others and "User ID already exist..." in others
    every = "\n".join(p.read_text() for p in (built["carddemo"] / "src" / "validation").glob("*.ts"))
    for text in others:
        assert json.dumps(text) not in every, text


def test_a_program_rule_runs_before_the_operations_it_lists(built):
    """R13: the rule keeps its operations; a rule with none runs before every submit of its screen."""
    text = (built["carddemo"] / "src" / "validation" / "users.ts").read_text()
    # the same check before the read and before the delete (two paragraphs of one program): one rule, both
    assert ('{ field: "usridin", screen: "screen:COUSR03.COUSR3A", kind: "required", origin: "program", '
            'operations: ["users.read_for_delete", "users.delete"], chain: "prog:COUSR03C",') in text
    assert ('{ field: "sel", screen: "screen:COUSR00.COUSR0A", kind: "in", origin: "program", operations: '
            '["users.list"], chain: null,') in text
    assert 'test: oneOf(["U", "u", "D", "d"], true)' in text
    menu = (built["carddemo"] / "src" / "validation" / "admin_menu.ts").read_text()
    assert 'kind: "range", origin: "program", operations: [], chain: null,' in menu and "test: range(1, 6, false)" in menu
    tests = (built["carddemo"] / "src" / "validation" / "users.test.ts").read_text()
    assert 'operation: "users.delete" })).toContain(' in tests and 'operation: "users.read" })).not.toContain(' in tests


def test_each_distinct_rule_once():
    f = {"name": "f", "first_failure_only": [], "rules": [
        {"field": "a", "kind": "length", "params": {"max": 2}, "message": None, "origin": "map"},
        {"field": "a", "kind": "length", "params": {"max": 2}, "message": None, "origin": "map"},
        {"field": "a", "kind": "custom", "params": {"description": "d"}, "message": "m", "origin": "program",
         "lines": {"unit": "u", "from": 1, "to": 2}, "operations": ["r.x", "gone.y"]},
        {"field": "a", "kind": "custom", "params": {"description": "d"}, "message": "m", "origin": "program",
         "lines": {"unit": "u", "from": 5, "to": 6}, "operations": ["r.z"]},
        {"field": "b", "kind": "required", "params": {}, "message": "n", "origin": "program",
         "lines": {"unit": "u", "from": 7, "to": 8}, "operations": ["r.x"]},
        {"field": "b", "kind": "required", "params": {}, "message": "n", "origin": "program",
         "lines": {"unit": "u", "from": 9, "to": 9}, "operations": []}]}
    rules = build.form_rules(f, {"r.x": {}, "r.z": {}})
    assert [(r["field"], r["kind"], r["operations"], r["message"]) for r in rules] == [
        ("a", "length", None, "At most 2 characters"), ("a", "custom", ["r.x", "r.z"], "m"), ("b", "required", [], "n")]
    assert "serverOnly()" in build.render_validation(f, rules)


def test_the_typed_api_client_names_every_operation(built):
    text = (built["carddemo"] / "src" / "api" / "operations.ts").read_text()
    assert "import type { paths } from './schema';" in text
    for ref, path, method in [("users.sign_on", "/session", "post"), ("users.update", "/users/{key}", "put")]:
        assert f'request("{ref}", input)' in text and f'paths["{path}"]["{method}"]' in text
    assert text.count('as unknown as Call,') == 20      # slice 3 Task 4: jobs.submit


# --------------------------------------------------------------------------- the generated project runs


@pytest.mark.npm
@pytest.mark.parametrize("app", list(DESIGNS))
def test_the_generated_project_builds_and_passes_its_tests(installed, app):
    """npm run build (openapi-typescript, tsc over the typed client, vite build) and the generated Vitest tests:
    every rule kind's validator with its message, the guard (to the login form without a token, through with
    one), no guard and a per-tab session id without a login form."""
    project = installed[app]
    code, out = npm(project, "run", "build")
    assert code == 0, out[-4000:]
    assert (project / "src" / "api" / "schema.d.ts").is_file() and (project / "dist" / "index.html").is_file()
    code, out = npm(project, "exec", "--", "vitest", "run", "--reporter=verbose")
    assert code == 0, out[-6000:]
    assert "failed" not in out.lower().replace("0 failed", "")
    passed = re.findall(r"✓ (src/[^ ]+) > ([^\n]+)", out)
    names = {f"{f} > {t.rsplit(' ', 1)[0] if t.endswith('ms') else t}" for f, t in passed}
    if app == "carddemo":
        assert any("redirects users to the login form without a token" in n for n in names), out[-3000:]
        assert any("lets users through with a token" in n for n in names)
        assert any("signs on and goes to the form the sign-on returns" in n for n in names)
        assert any("opening users calls its list operation and renders its rows" in n for n in names)
        assert any("row action Update opens users/read_for_update with the row's key and reads it" in n
                   for n in names)
        assert any("a 401 on any call but the sign-on shows the login form" in n for n in names)
        assert any("a screen starts with its own fields empty" in n for n in names)
        assert any("sign_on.test.ts" in n and "userid required gives its message" in n for n in names)
        for title in ("test_signed_decimal_and_date_rules_block_the_call",
                      "the update asks the program's confirmation before sending",
                      "filters are sent as query parameters and their rules run first",
                      "a row action opens another form with the key and runs its read",
                      "a view entry has no input",
                      "a changed-since-read answer shows the program's message",
                      "a field the update does not send is shown only once the record is read",
                      "a bytes value shows as text and goes back as it came unless edited",
                      # slice 3
                      "test_report_dates_are_checked_before_the_call",
                      "the add sends no key and shows the program's message",
                      "the payment asks the program's confirmation and sends once",
                      "the report confirmation names the chosen report",
                      "the jobs page lists the user's jobs and downloads the report",
                      "a submission links to the jobs page",
                      "the maintenance answer shows the maintenance page",
                      "a decimal rule with a comma decimal point accepts 1.234,56"):
            assert any(n.endswith(f"> {title}") for n in names), title
        assert any("accounts.test.ts" in n and "date gives the program message of each failure kind" in n
                   for n in names)
        assert any("accounts.test.ts" in n and "decimal takes its sign and form only" in n for n in names)
        assert any("transaction_reports.test.ts" in n and "runs only when its condition holds" in n for n in names)
        assert any("transactions.test.ts" in n and "numeric takes every position as a digit" in n for n in names)
    else:
        assert any("has no login form and no guard" in n for n in names), out[-3000:]
        assert any("sends the same per-tab session id" in n for n in names)
    assert "Warning" not in out and "stderr |" not in out, out[-3000:]


# --------------------------------------------------------------------------- generic


SKILLS = [SKILL.parent / n for n in ("design-web-app", "build-web-backend", "build-web-client")]


def fixture_names():
    """Every name of the test applications (with the pattern it is looked for with), taken from their approved designs (slice 1's CardDemo and order list,
    and the fictional keeper and gate): programs, copybooks, maps and map sets, files, transactions and queues (the
    model ids), resources, operations, forms, fields, list columns, response fields and the map fields every one of
    them names (fields, list columns, exchanges, results); their jobs (job, procedures, steps, data set qualifiers)
    and their queues' DD names (from the models); and their message texts."""
    generic = {"option", "rows", "list", "create", "read", "update", "delete", "count", "sign_on", "TERMINAL",
               "title", "message", "page", "name", "first", "last", "more", "next", "role", "user", "admin",
               "users", "orders",                  # English words (the documents' examples and prose use them)
               "cards",                            # English word (the client shows a list as cards on phones)
               "transactions",                     # CICS's own word (the model's and resources.json transactions)
               "jobs", "submit",                   # D4: the documents' resource and action for a submitted job
               "custom",                           # a rule kind of the documents (a check the client cannot express)
               "mid",                              # a message id's variable name in the scripts (also a map field)
               "applid", "sysid",                  # CICS's own names (ASSIGN APPLID / SYSID: the backend's settings)
               "read_for_update",                  # the converted runtime's KeyedStore call
               "state", "zip",                     # English words (state: React's and the adapter's; zip: Python's)
               "VSAM", "KSDS", "CNTL"}             # IBM's own words (a data set qualifier, a JCL statement)
    names, texts, maps = set(), set(), set()
    for d in [*DESIGNS.values(), KEEPER, GATE]:
        text = "\n".join((d / n).read_text() for n in DOCS)
        for mid in re.findall(r'"((?:prog|cpy|screen|file|transaction|queue):[^"]+)"', text):
            names |= set(re.split(r"[:.#]", mid)[1:])
        R = json.loads((d / "resources.json").read_text())
        S = json.loads((d / "screens.json").read_text())
        names |= {r["name"] for r in R["resources"]}
        names |= {o["name"] for r in R["resources"] for o in r["operations"]}
        names |= {x["to"] for r in R["resources"] for o in r["operations"]
                  for x in ((o.get("conversation") or {}).get("result") or {}).get("fields") or []}
        names |= {t["transid"] for t in R.get("transactions") or []} | {q["name"] for q in R.get("queues") or []}
        for f in S["forms"]:
            names |= {f["name"]} | {x["name"] for x in f["fields"]} | {e["name"] for e in f["entries"]}
            names |= {c["name"] for li in f["lists"] for c in li["columns"]}
            maps |= {x["map_field"] for x in f["fields"]}
            maps |= {m for li in f["lists"] for c in li["columns"] for m in c["map_fields"]}
        for r in R["resources"]:
            for o in r["operations"]:
                conv = o.get("conversation") or {}
                xs = [*(conv.get("exchanges") or []),
                      *[x for x in ((o.get("paging") or {}).get(k) for k in ("next_exchange", "previous_exchange")) if x]]
                maps |= {f["map_field"] for x in xs for f in x.get("fields_from") or []}
                res = conv.get("result") or {}
                maps |= {f["map_field"] for f in res.get("fields") or []}
                maps |= {res["message"]} if res.get("message") else set()
        texts |= {m["text"].strip() for m in R["messages"]}
        # D4's jobs: the job, its procedures, its steps (each name of a step's path) and its data sets' qualifiers
        for j in R.get("jobs") or []:
            names |= {j["name"], j["queue"]} | {p["name"] for p in j["procs"]}
            names |= {n for st in j["steps"] for n in st["name"].split(".")}
            names |= {q for d in j["datasets"] for q in re.split(r"[.()]", d["dsn"]) if len(q) > 3}
    # the queues' DD names, from the test applications' models (resources.json does not carry them)
    for m in sorted((SKILL.parent / "design-web-app" / "tests" / "fixtures").glob("*/model/model.json")):
        queues = (json.loads(m.read_text()).get("definitions") or {}).get("queue") or {}
        names |= {str((q.get("attributes") or {}).get("ddname")) for q in queues.values()
                  if (q.get("attributes") or {}).get("ddname")}
    names |= {"CardDemo", "carddemo", "keeper", "keep_app", "KPQUEUE", "KEEPAPPL", "gate_app"}
    names = {n for n in names if len(n) > 2 and n not in generic}
    # a name spelled like a generic word in another case (the file ORDERS) is looked for in its own case only
    out = {n: re.compile(rf"\b{re.escape(n)}\b", 0 if n.lower() in generic else re.IGNORECASE) for n in names}
    # map fields as the maps spell them (their own case: a map field like NAME is no generic word name), also with
    # the symbolic map's I / O suffix (PASSWD: PASSWDI)
    out.update({n: re.compile(rf"\b{re.escape(n)}[IO]?\b") for n in maps
                if len(n) > 2 and n not in out and n.lower() not in generic | {"msg"}})
    return out, texts


def test_no_fixture_name_in_the_three_skills():
    """No name of the test applications (fixture_names: from the fixtures, not a hand list) appears in the SKILL.md,
    scripts, templates, references or schemas of design-web-app, build-web-backend or this skill: application
    names live in tests and fixtures only."""
    names, texts = fixture_names()
    assert {"COSGN00C", "ORDLIST", "USRSEC", "ORDERS", "OLOG"} <= set(names)      # the fixtures were read
    # every program of every fixture design's forms is looked for (slice 2's among them), read from the designs
    programs = {p.split(":", 1)[1] for d in [*DESIGNS.values(), KEEPER, GATE]
                for f in json.loads((d / "screens.json").read_text())["forms"] for p in f["programs"]}
    assert len(programs) > 7 and programs <= set(names), sorted(programs - set(names))
    hits = []
    for skill in SKILLS:
        files = [skill / "SKILL.md", *(skill / "scripts").rglob("*.py"), *(skill / "references").rglob("*.md"),
                 *(skill / "schemas").rglob("*.json"),
                 *[f for f in (skill / "templates").rglob("*") if f.is_file() and "node_modules" not in f.parts]]
        for f in files:
            text = f.read_text()
            where = f.relative_to(SKILL.parent)
            hits += [f"{where} names {n}" for n in sorted(names) if names[n].search(text)]
            hits += [f"{where} holds the message {t!r}" for t in sorted(texts) if len(t) >= 8 and t in text]
    assert not hits, "\n".join(hits)


def test_a_rule_message_takes_the_values_the_program_moves():
    """S12: a message the program builds with STRING over a field ({NAME}) shows the literal the design cites for
    it: the client's message reads as the program's."""
    f = {"name": "x", "rules": [
        {"field": "a", "kind": "required", "params": {}, "message": "{VAR-NAME} must be supplied.", "origin": "program",
         "lines": {"unit": "u", "from": 5, "to": 6}, "operations": ["r.x"],
         "message_values": [{"name": "VAR-NAME", "value": "Account Status", "lines": {"unit": "u", "from": 4, "to": 4},
                             "model_ids": ["u#VAR-NAME"], "evidence": ["ev:000000000001"]}]}]}
    (rule,) = build.form_rules(f, {"r.x": {}})
    assert rule["message"] == "Account Status must be supplied."


# --------------------------------------------------------------------------- slice 2: accounts and cards


def approve_doc(design, name, doc):
    """Write an edited design document and its hash into approved_hash (as if approved so)."""
    (design / name).write_text(json.dumps(doc, indent=1))
    d = design / "decisions.json"
    D = json.loads(d.read_text())
    D["approved_hash"][name] = build._validate_module().document_hash(doc)
    d.write_text(json.dumps(D, indent=1))


def test_the_confirmation_filters_and_keyboards_come_from_the_design(built):
    """C1: an operation with a confirming exchange carries the program's own message (x-confirm); C4: a list's
    filters with the ids of their rules (S21); a field's keyboard from its x-cobol-type or rules (a signed amount
    gets the full keyboard: a number pad has no minus)."""
    m = app_model(built["carddemo"])
    ops = m["operations"]
    assert ops["accounts.update"]["confirm"] == {"message": "coactupc_29", "text": "Changes validated.Press F5 to save"}
    assert ops["cards.update"]["confirm"]["text"] == "Changes validated.Press F5 to save"
    assert [r for r, o in ops.items() if o["confirm"]] == ["accounts.pay", "accounts.update", "cards.update",
                                                          "transactions.create", "jobs.submit"]
    # D3: the report's confirm text keeps its {NAME}, with the cases the typed input chooses the literal by
    sub = ops["jobs.submit"]["confirm"]
    assert sub["text"] == "Please confirm to print the {WS-REPORT-NAME} report..."
    assert [c["literal"] for c in sub["message_values"][0]["cases"]] == ["Monthly", "Yearly", "Custom"]
    # slice 3: a typed confirmation is the program's prompt too (D2)
    assert ops["transactions.create"]["confirm"]["text"] == "Confirm to add this transaction..."
    assert ops["accounts.pay"]["confirm"]["text"] == "Confirm to make a bill payment..."
    cards = next(li for s in form(m, "cards")["screens"] for li in s["lists"])
    assert cards["filters"] == [{"field": "acctsid", "query": "acctsid", "rules": ["account_filter_digits"]},
                                {"field": "cardsid", "query": "cardsid", "rules": ["card_filter_digits"]}]
    upd = next(s for s in form(m, "accounts")["screens"] if s["primary"] == "update")
    modes = {f["name"]: f["mode"] for f in upd["fields"]}
    assert (modes["acctsid"], modes["opnmon"], modes["acrdlim"], modes["acsfnam"]) == ("numeric", "numeric", None, None)
    text = (built["carddemo"] / "src" / "validation" / "accounts.ts").read_text()
    assert 'test: decimal(12, 2, false, true, "numval-c", "$", ".") }' in text      # P9: the program's notation
    assert 'parts: ["opnyear", "opnmon", "opnday"]' in text
    assert 'test: date("YYYYMMDD", false, {"day_31": "Open Date:Cannot have 31 days in this month.", ' in text
    assert 'ids: ["account_filter_digits"]' in (built["carddemo"] / "src" / "validation" / "cards.ts").read_text()


def test_no_function_key_reaches_the_web_form(built):
    """P22: the web form shows no function keys. No label of the generated app (forms, screens, fields, keys, lists,
    navigation) names a terminal key (PF7, F3, PA1, CLEAR), and no text of the screens' key legends (`F3=Back`)
    is in app.json at all (the client renders no static screen text). The keys' `aid` is data, never shown."""
    terminal_key = re.compile(r"\b(?:P?F\d{1,2}|PA[1-3])\b|^(?:ENTER|CLEAR)$")
    legend = re.compile(r"\b(?:ENTER|CLEAR|PA[1-3]|P?F\d{1,2})=")

    def strings(node, key=None):
        if isinstance(node, dict):
            for k, v in node.items():
                yield from strings(v, k)
        elif isinstance(node, list):
            for v in node:
                yield from strings(v, key)
        elif isinstance(node, str):
            yield key, node

    shown = 0
    for app, project in built.items():
        found = list(strings(app_model(project)))
        labels = [v for k, v in found if k in ("label", "title")]
        assert labels, app
        assert not [v for v in labels if terminal_key.search(v)], app
        assert not [v for k, v in found if legend.search(v)], app
        keys = [k for f in app_model(project)["forms"] for sc in f["screens"] for k in sc["keys"]]
        assert all(not terminal_key.search(k["label"]) for k in keys), app
        shown += len(keys)
    assert shown                                       # a fixture shows keys
    assert not (SKILL / "templates" / "react" / "src" / "runtime" / "keys.ts").exists()


def test_a_message_with_a_run_time_value_is_never_the_clients():
    """S13: a {NAME} no literal fills (a value the program computes, e.g. a date service's codes) leaves the rule
    the client's default message, and a date failure kind with one is not shown; the others are, filled (S12)."""
    values = [{"name": "V", "value": "Due Date"}]
    f = {"name": "x", "rules": [
        {"field": "y", "kind": "date", "origin": "program", "lines": {"unit": "u", "from": 1, "to": 2},
         "operations": ["r.x"], "message": "{V} error {SEV}", "message_values": values,
         "params": {"format": "YYYYMMDD", "parts": ["y", "m", "d"],
                    "messages": {"day_31": "{V}: no 31st", "february_29": "{V}: {CODE}"}}},
        {"field": "z", "kind": "required", "origin": "program", "lines": {"unit": "u", "from": 3, "to": 3},
         "operations": ["r.x"], "message": "{V} must be supplied.", "message_values": values, "params": {}}]}
    date_rule, required = build.form_rules(f, {"r.x": {}})
    assert date_rule["message"] == "A date as YYYYMMDD"
    assert date_rule["params"]["messages"] == {"day_31": "Due Date: no 31st"}
    assert required["message"] == "Due Date must be supplied."


def test_a_row_action_fill_its_entry_does_not_send_is_refused(tmp_path, capsys):
    """S18: a `fill` field that is not an input the target entry sends would drop the row's value: refused, as the
    key field is."""
    design = copy_design("carddemo", tmp_path)
    S = json.loads((design / "screens.json").read_text())
    i = next(k for k, f in enumerate(S["forms"]) if f["name"] == "cards")
    S["forms"][i]["lists"][0]["actions"][0]["fill"][0]["field"] = "crdname"
    approve_doc(design, "screens.json", S)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and not (tmp_path / "client").exists()
    assert (f"screens.json/forms/{i}/lists/rows/actions/0/fill/0: crdname is not an input of the screen of "
            "card_view/read that the entry sends: the row's acctno would be dropped") in out


def test_a_filter_the_list_does_not_send_is_refused(tmp_path, capsys):
    """C4: a filter field the list's operation does not take as a query parameter, or a rule id that is not the
    form's, would filter or check nothing: refused."""
    design = copy_design("carddemo", tmp_path)
    S = json.loads((design / "screens.json").read_text())
    i = next(k for k, f in enumerate(S["forms"]) if f["name"] == "cards")
    S["forms"][i]["lists"][0]["filters"][0]["field"] = "pageno"
    S["forms"][i]["lists"][0]["filters"][1]["rules"] = ["no_such_rule"]
    approve_doc(design, "screens.json", S)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1
    assert (f"screens.json/forms/{i}/lists/rows/filters/0: pageno is no query parameter the list's operation takes "
            "from the form: the filter would not be sent") in out
    assert f"screens.json/forms/{i}/lists/rows/filters/1: rule 'no_such_rule' is not a rule of the form" in out


def test_a_confirmation_without_its_text_is_refused(tmp_path, capsys):
    """S30: an x-confirm with no text would send the update unconfirmed, and one holding a value the program fills
    at run time cannot be shown: both refused, naming the operation."""
    for text, expect in [(None, "openapi.yaml/paths/{p}/put/x-confirm: accounts.update confirms with no text: the "
                                "program's confirmation message is needed before the call"),
                         ("Press {WS-KEY} to save", "openapi.yaml/paths/{p}/put/x-confirm: the confirmation of "
                          "accounts.update holds a value the program fills at run time ('Press {WS-KEY} to save'): "
                          "the client cannot show it")]:
        design = copy_design("carddemo", tmp_path / str(bool(text)))
        api = yaml.safe_load((design / "openapi.yaml").read_text())
        confirm = api["paths"]["/accounts/{key}"]["put"]["x-confirm"]
        if text is None:
            del confirm["text"]
        else:
            confirm["text"] = text
        approve_api(design, api)
        code, out = run_build(design, tmp_path / str(bool(text)) / "client", capsys)
        assert code == 1 and expect.replace("{p}", "/accounts/{key}") in out, out


def test_a_pattern_rule_without_an_example_is_refused(tmp_path, capsys):
    """S29: every pattern rule carries an example the generated tests prove it accepts."""
    design = copy_design("carddemo", tmp_path)
    S = json.loads((design / "screens.json").read_text())
    i = next(k for k, f in enumerate(S["forms"]) if f["name"] == "cards")
    j = next(k for k, r in enumerate(S["forms"][i]["rules"]) if r["kind"] == "pattern")
    del S["forms"][i]["rules"][j]["params"]["example"]
    approve_doc(design, "screens.json", S)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1
    assert (f"screens.json/forms/{i}/rules/{j}/params: form cards, field acctsid: a pattern rule needs an example "
            "(S29: a value it accepts, which the generated tests check)") in out


def test_the_generated_tests_prove_each_pattern_accepts_its_example(built):
    """S29: each pattern rule's generated test checks its example is accepted (and a value it refuses gets its
    message)."""
    S = json.loads((DESIGNS["carddemo"] / "screens.json").read_text())
    patterns = [(f["name"], r) for f in S["forms"] for r in f["rules"] if r["kind"] == "pattern"]
    assert len(patterns) == 27          # P18: the add program's amount and two date formats
    for name, r in patterns:
        tests = (built["carddemo"] / "src" / "validation" / f"{name}.test.ts").read_text()
        assert re.search(rf"expect\(checkRule\(rules\[\d+\], {re.escape(json.dumps(r['params']['example']))}\)\)"
                         r"\.toBeNull\(\);", tests), (name, r["field"])
    accounts = (built["carddemo"] / "src" / "validation" / "accounts.test.ts").read_text()
    assert 'expect(checkRule(rules[' in accounts and '"2015")).toBeNull();' in accounts


# --------------------------------------------------------------------------- slice 3: transactions, payments, reports


def test_the_jobs_page_serves_the_job_routes(built):
    """D5: the job routes (x-jobs, no program) are the jobs page's: the caller's list, one job, an output; the roles
    the routes are offered to and the jobs the application submits; the submission names its job, the add whose key
    the program allocates says so (D1)."""
    m = app_model(built["carddemo"])
    assert m["jobs"] == {"list": "/jobs", "status": "/jobs/{id}", "output": "/jobs/{id}/output/{dd}",
                         "roles": ["user"], "names": ["transaction_report"]}
    ops = m["operations"]
    assert ops["jobs.submit"]["job"] == "transaction_report" and "job_id" in ops["jobs.submit"]["response"]
    assert ops["transactions.create"]["key_from"] == "allocated"
    assert not any(p["in"] == "path" for p in ops["transactions.create"]["params"])
    assert all(o["job"] is None for r, o in ops.items() if r != "jobs.submit")
    assert app_model(built["orders-list"])["jobs"] is None
    # TRNIDIN starts the list at a key (P6): a plain query parameter, no filter
    tr = form(m, "transactions")
    assert [(p["in"], p["name"], p["field"]) for p in tr["entries"]["list"]["params"]] == [("query", "tran_id", "trnidin")]
    assert all(not li["filters"] for s in tr["screens"] for li in s["lists"])


def test_a_submission_without_the_job_routes_is_refused(tmp_path, capsys):
    """A design that submits a job but has no route to list it would leave the user without the job: refused."""
    design = copy_design("carddemo", tmp_path)
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    del api["paths"]["/jobs"]
    approve_api(design, api)
    code, out = run_build(design, tmp_path / "client", capsys)
    assert code == 1 and not (tmp_path / "client").exists()
    assert ("openapi.yaml: the jobs page needs GET /jobs, GET /jobs/{id} and GET /jobs/{id}/output/{dd} (x-jobs) for "
            "jobs.submit; output, status given (write it again with design-web-app's openapi.py)") in out, out


def test_the_confirmation_value_is_chosen_by_the_form_fields(built):
    """D3: the report's confirm text names the report the user chose: each case's map input is the form field it is
    typed in, in the program's order (its EVALUATE TRUE takes its first true WHEN)."""
    f = form(app_model(built["carddemo"]), "transaction_reports")
    assert f["entries"]["submit"]["confirm_values"] == [{"placeholder": "WS-REPORT-NAME", "cases": [
        {"when": {"field": "monthly", "test": "filled"}, "literal": "Monthly"},
        {"when": {"field": "yearly", "test": "filled"}, "literal": "Yearly"},
        {"when": {"field": "custom", "test": "filled"}, "literal": "Custom"}]}]
    assert "confirm_values" not in form(app_model(built["carddemo"]), "bill_payment")["entries"]["pay"]


def test_checks_under_other_inputs_are_the_clients(built):
    """P14: the report program's date and selection checks run in the browser, each only under the condition its
    branches give (`when`), with the program's own messages; none is left to the server."""
    S = json.loads((DESIGNS["carddemo"] / "screens.json").read_text())
    reports = next(f for f in S["forms"] if f["name"] == "transaction_reports")
    assert not [r for r in reports["rules"] if r["kind"] == "custom"]
    text = (built["carddemo"] / "src" / "validation" / "transaction_reports.ts").read_text()
    assert ('when: [{"field": "monthly", "test": "blank"}, {"field": "yearly", "test": "blank"}, '
            '{"field": "custom", "test": "filled"}],') in text
    assert 'message: "Start Date - Not a valid date...", test: date("YYYYMMDD", false, {}) },' in text
    assert 'message: "Select a report type to print report...", test: required() },' in text
    tests = (built["carddemo"] / "src" / "validation" / "transaction_reports.test.ts").read_text()
    assert "import { applies, checkRule, rulesFor } from '../runtime/rules';" in tests
    assert 'expect(applies(rules[' in tests and '.toBe(false);' in tests
    rules = build.form_rules(reports, app_model(built["carddemo"])["operations"])
    assert sum(1 for r in rules if r["when"]) == 15
    # fix round 2: the update's empty password is passed as the placeholder: the user type is checked with a blank
    # password too (its condition does not name the password)
    users = (built["carddemo"] / "src" / "validation" / "users.ts").read_text()
    assert ('when: [{"field": "usridin", "test": "filled"}],\n    message: "User Type can NOT be empty...", '
            'test: required() },') in users
    # P18: the add program's entry checks (after its cross-reference read) are the client's too; a class test on a
    # field as typed reads every position (size)
    adds = (built["carddemo"] / "src" / "validation" / "transactions.ts").read_text()
    for message, test in [("Account ID must be Numeric...", "numeric(true, 11)"),
                          ("Type CD must be Numeric...", "numeric(false, 2)"),
                          ("Amount should be in format -99999999.99", 'pattern("[-+][0-9]{8}[.][0-9]{2}", false)'),
                          ("Orig Date - Not a valid date...", 'date("YYYY-MM-DD", false, {})'),
                          ("Merchant Zip can NOT be empty...", "required()")]:
        assert f"message: {json.dumps(message)}, test: {test} }}," in adds, message


def test_a_decimal_samples_follow_the_programs_notation():
    """P9: the generated tests of a decimal rule type numbers in the program's notation (a comma point: the period
    groups the thousands, never after the point)."""
    good, bad = build._decimal_samples({"precision": 12, "scale": 2, "signed": False, "format": "numval-c",
                                        "currency": "EUR", "decimal_point": ","})
    assert "1,55" in good and "EUR1,55" in good and "1.000,55" in good
    assert "1,5.5" in bad and "EUR".join(["", "1,55"]) not in bad
    assert "decimal(12, 2, false, false, \"numval-c\", \"EUR\", \",\")" == build.CHECKS["decimal"](
        {"precision": 12, "scale": 2, "format": "numval-c", "currency": "EUR", "decimal_point": ","})
