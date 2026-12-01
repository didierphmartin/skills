"""discover.py: the drafts and decisions.json from a codemap export and its converted project.

Fixtures (checked in, small):
- tests/fixtures/carddemo: a 0.7 export of converted/carddemo-screens-src plus CardDemo's app/jcl and app/proc made
  with codemap-java feat/web-slice3 (per-file `recoverable`, the CSD's DESCRIPTION, the CSD's TD queues, the JCL
  jobs and procedures as definitions.job / definitions.proc): every program of that source (the slice-1 programs:
  sign-on, admin menu, the regular users' menu, the four user programs; the slice-2 programs: account view and
  update, card list, view and update; slice 3's transaction list, view and add, bill payment and reports; CSUTLDTC,
  called by the account update), with the copybooks they use and their maps. project-full/ holds the converted
  project's handlers.py and screen_layouts.py (read as text); project/ is the same with PROGRAMS limited to the
  programs whose judgment answers are saved (tests/fixtures/answers/carddemo): the others are left out, as discovery
  leaves out a program the converted project lacks.
- tests/fixtures/txseries-paths: ORDLIST of the TXSeries app-list variant reading ORDERS by its order key and, through
  ORDBYCUS (an FD on the same BaseName with another IndexName, src/defs/fd.stanza, written from IBM's FD page), by
  the customer; src/ is exported with `--profile aix`; project/ is orders-list's with the record codec given
  ORD-CUST and ORDBYCUS by hand.
- tests/fixtures/orders: codemap-java's tests/fixtures/txseries-app exported with `--profile aix`; project/ holds
  the handlers.py and screen_layouts.py its convert-to-python test builds.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
CARDDEMO, ORDERS, ORDERS_LIST = FIX / "carddemo", FIX / "orders", FIX / "orders-list"
BATCH = CARDDEMO / "batch"          # the converted batch project's batch.py (its PROGRAMS), read as text
TX_PATHS = FIX / "txseries-paths"
sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import validate  # noqa: E402

NOT_BUILT = "family not built yet: deferred until client code shows it is used"


def run(app, tmp, capsys, model=None, project=None, batch=None):
    design = tmp / "design"
    code = discover.main(["--model", str(model or app / "model"), "--project", str(project or app / "project"),
                          "--design", str(design), *(["--batch-project", str(batch)] if batch else [])])
    out = capsys.readouterr().out.splitlines()
    docs = {}
    for name in ("resources.json", "entities.json", "screens.json", "auth.json"):
        if (design / "draft" / name).exists():
            docs[name] = json.loads((design / "draft" / name).read_text())
    if (design / "decisions.json").exists():
        docs["decisions.json"] = json.loads((design / "decisions.json").read_text())
    return code, out, docs


@pytest.fixture(scope="module")
def carddemo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("carddemo")
    code = discover.main(["--model", str(CARDDEMO / "model"), "--project", str(CARDDEMO / "project"),
                          "--batch-project", str(BATCH), "--design", str(tmp / "design")])
    assert code == 0
    docs = {n: json.loads((tmp / "design" / "draft" / n).read_text())
            for n in ("resources.json", "entities.json", "screens.json", "auth.json")}
    docs["decisions.json"] = json.loads((tmp / "design" / "decisions.json").read_text())
    docs["_dir"] = tmp / "design"
    return docs


@pytest.fixture(scope="module")
def orders(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("orders")
    code = discover.main(["--model", str(ORDERS / "model"), "--project", str(ORDERS / "project"),
                          "--design", str(tmp / "design")])
    assert code == 0
    docs = {n: json.loads((tmp / "design" / "draft" / n).read_text())
            for n in ("resources.json", "entities.json", "screens.json", "auth.json")}
    docs["decisions.json"] = json.loads((tmp / "design" / "decisions.json").read_text())
    docs["_dir"] = tmp / "design"
    return docs


def form(docs, name):
    return next(f for f in docs["screens.json"]["forms"] if f["name"] == name)


def question(docs, qid):
    return next(q for q in docs["decisions.json"]["questions"] if q["id"] == qid)


# --------------------------------------------------------------------------- both applications


@pytest.mark.parametrize("app", [CARDDEMO, ORDERS, ORDERS_LIST], ids=["carddemo", "orders", "orders-list"])
def test_drafts_validate(app, tmp_path, capsys):
    code, out, docs = run(app, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    assert out[0] == "SOURCE: cobol" and out[1].startswith("DISCOVERED: ") and out[-1] == "VALID: 5 documents (draft)"
    assert validate.validate(tmp_path / "design" / "draft", validate.Model(app / "model"), draft=True) == []
    assert docs["decisions.json"]["approved"] is False
    assert all(q["answer"] is None and q["evidence"] for q in docs["decisions.json"]["questions"])


@pytest.mark.parametrize("app", [CARDDEMO, ORDERS, ORDERS_LIST], ids=["carddemo", "orders", "orders-list"])
def test_every_screen_program_is_accounted_for(app, tmp_path, capsys):
    run(app, tmp_path, capsys)
    m = validate.Model(app / "model")
    docs = {n: json.loads((tmp_path / "design" / "draft" / n).read_text()) for n in ("resources.json", "screens.json")}
    used = {p for f in docs["screens.json"]["forms"] for p in f["programs"]}
    used |= {o["program"] for r in docs["resources.json"]["resources"] for o in r["operations"]}
    used |= {x["program"] for x in docs["resources.json"]["left_out"]}
    assert set(m.screen_programs) <= used


# --------------------------------------------------------------------------- CardDemo


def test_carddemo_one_users_resource_with_crud(carddemo):
    res = carddemo["resources.json"]["resources"]
    assert [(r["store"], r["record"], r["key"]) for r in res] == [
        ("file:ACCTDAT", "cpy:CVACT01Y", "cpy:CVACT01Y#ACCT-ID"), ("file:CARDDAT", "cpy:CVACT02Y", "cpy:CVACT02Y#CARD-NUM"),
        ("file:TRANSACT", "cpy:CVTRA05Y", "cpy:CVTRA05Y#TRAN-ID"), ("file:USRSEC", "cpy:CSUSR01Y", "cpy:CSUSR01Y#SEC-USR-ID"),
        ("queue:JOBS", "prog:CORPT00C#JCL-RECORD", None)]      # the jobs the report program submits (D4)
    res = [r for r in res if r["store"] == "file:USRSEC"]
    ops = sorted((o["kind"], o["program"]) for o in res[0]["operations"])
    # list: browse + a selection column; update: READ UPDATE + REWRITE; the delete program reads too
    assert ops == [("action", "prog:COSGN00C"), ("create", "prog:COUSR01C"), ("delete", "prog:COUSR03C"),
                   ("list", "prog:COUSR00C"), ("read", "prog:COUSR02C"), ("read", "prog:COUSR03C"),
                   ("update", "prog:COUSR02C")]
    names = sorted(o["name"] for o in res[0]["operations"])
    assert names == ["create", "delete", "list", "read_cousr02c", "read_cousr03c", "sign_on", "update"]
    lst = next(o for o in res[0]["operations"] if o["kind"] == "list")
    assert lst["conversation"] is None and lst["paging"] is None and lst["decided_by"] == "discovery"
    assert all(o["decided_by"] == "discovery" for o in res[0]["operations"])
    assert res[0]["decided_by"] == "discovery-proposal" and question(carddemo, "name_resource_usrsec")["proposal"] == "usrsec"
    create = next(o for o in res[0]["operations"] if o["kind"] == "create")
    assert {q["name"]: q["field"] for q in create["request"]} == {
        "fname": "cpy:CSUSR01Y#SEC-USR-FNAME", "lname": "cpy:CSUSR01Y#SEC-USR-LNAME",
        "userid": "cpy:CSUSR01Y#SEC-USR-ID", "passwd": "cpy:CSUSR01Y#SEC-USR-PWD",
        "usrtype": "cpy:CSUSR01Y#SEC-USR-TYPE"}


def test_carddemo_login_form(carddemo):
    login = carddemo["auth.json"]["login"]
    assert {k: login[k] for k in ("form", "operation", "program", "screen", "user_id_field", "password_field",
                                  "user_store", "user_record", "user_key", "password", "role")} == {
        "form": "cosgn00c", "operation": "usrsec.sign_on", "program": "prog:COSGN00C",
        "screen": "screen:COSGN00.COSGN0A", "user_id_field": "userid", "password_field": "passwd",
        "user_store": "file:USRSEC", "user_record": "cpy:CSUSR01Y", "user_key": "cpy:CSUSR01Y#SEC-USR-ID",
        "password": "cpy:CSUSR01Y#SEC-USR-PWD", "role": "cpy:CSUSR01Y#SEC-USR-TYPE"}
    assert [(r["value"], r["name"]) for r in login["roles"]] == [("A", "admin"), ("U", "user")]
    assert [(c["name"], c["commarea_field"], c["from"]) for c in carddemo["auth.json"]["claims"]] == [
        ("user_id", "cpy:COCOM01Y#CDEMO-USER-ID", "cpy:CSUSR01Y#SEC-USR-ID"),
        ("role", "cpy:COCOM01Y#CDEMO-USER-TYPE", "cpy:CSUSR01Y#SEC-USR-TYPE")]
    assert carddemo["auth.json"]["session"] == {"scope": "login", "claim": "session_id"}
    assert form(carddemo, "cosgn00c")["kind"] == "login"
    assert [f["name"] for f in carddemo["screens.json"]["forms"] if f["kind"] == "login"] == ["cosgn00c"]
    q = question(carddemo, "login_form")
    assert (q["kind"], q["document"], q["path"], q["proposal"]["program"]) == (
        "login", "auth.json", "/login", "prog:COSGN00C")
    users = entity(carddemo, "file:USRSEC")
    assert [c["name"] for c in users["columns"] if c.get("role") == "password_hash"] == ["sec_usr_pwd"]


def test_carddemo_admin_menu_is_navigation(carddemo):
    menu = form(carddemo, "coadm01c")
    assert menu["kind"] == "menu" and menu["resource"] is None and menu["entries"] == []
    nav = [(n["option"], n["label"], n["to"]) for n in menu["navigation"] if n["option"]]
    assert nav == [("1", "User List (Security)", "cousr00c"), ("2", "User Add (Security)", "cousr01c"),
                   ("3", "User Update (Security)", "cousr02c"), ("4", "User Delete (Security)", "cousr03c")]
    # options whose program is not in the model are not available (with a question), never dropped silently
    na = next(n for n in carddemo["resources.json"]["not_available"] if n["program"] == "prog:COADM01C")
    assert na["commands"] == ["XCTL"] and na["forms"] == ["coadm01c"] and na["operations"] == []
    assert "5 (Transaction Type List/Update (Db2)) -> COTRTLIC" in na["reason"]
    # R30: the options as data (the client shows them disabled from this list; program names stay developer data)
    assert [(o["option"], o["label"], o["program"]) for o in na["options"]] == [
        ("5", "Transaction Type List/Update (Db2)", "COTRTLIC"), ("6", "Transaction Type Maintenance (Db2)", "COTRTUPC")]
    assert all(o["evidence"] == na["evidence"] for o in na["options"])
    assert question(carddemo, "not_available_coadm01c")["proposal"]["forms"] == ["coadm01c"]


def test_carddemo_regular_users_menu(carddemo):
    """COMEN01C, the menu the sign-on transfers regular users to: a menu whose options (a table row also holding a
    user type) lead to programs outside the model (one not_available entry) or to programs of the model (menu
    items: the account, card, transaction, report and bill payment programs, all judged)."""
    menu = form(carddemo, "comen01c")
    assert menu["kind"] == "menu" and [(n["option"], n["label"], n["to"]) for n in menu["navigation"]] == [
        ("1", "Account View", "coactvwc"), ("2", "Account Update", "coactupc"), ("3", "Credit Card List", "cocrdlic"),
        ("4", "Credit Card View", "cocrdslc"), ("5", "Credit Card Update", "cocrdupc"),
        ("6", "Transaction List", "cotrn00c"), ("7", "Transaction View", "cotrn01c"),
        ("8", "Transaction Add", "cotrn02c"), ("9", "Transaction Reports", "corpt00c"),
        ("10", "Bill Payment", "cobil00c"), (None, "Sign on", "cosgn00c")]
    assert not [q for q in carddemo["decisions.json"]["questions"] if q["id"].startswith("menu_option_")]
    na = next(n for n in carddemo["resources.json"]["not_available"] if n["program"] == "prog:COMEN01C")
    assert na["reason"].count(" -> ") == 1 and "11 (Pending Authorization View) -> COPAUS0C" in na["reason"]
    assert [o["option"] for o in na["options"]] == ["11"]
    assert na["options"][0] == {"option": "11", "label": "Pending Authorization View", "program": "COPAUS0C",
                                "evidence": na["evidence"]}


def test_carddemo_access_follows_the_login_branches(carddemo):
    access = {a["role"]: a for a in carddemo["auth.json"]["access"]}
    assert access["admin"]["forms"] == ["coadm01c", "cousr00c", "cousr01c", "cousr02c", "cousr03c"]
    assert sorted(access["admin"]["operations"]) == ["usrsec.create", "usrsec.delete", "usrsec.list",
                                                     "usrsec.read_cousr02c", "usrsec.read_cousr03c", "usrsec.update"]
    # the regular users' menu and its pages
    assert access["user"]["forms"] == ["comen01c", "coactvwc", "coactupc", "cocrdlic", "cocrdslc", "cocrdupc",
                                       "cotrn00c", "cotrn01c", "cotrn02c", "corpt00c", "cobil00c"]
    assert sorted(access["user"]["operations"]) == [
        "acctdat.action", "acctdat.read_coactupc", "acctdat.read_coactvwc", "acctdat.read_cobil00c", "acctdat.update",
        "carddat.list", "carddat.read_cocrdslc", "carddat.read_cocrdupc", "carddat.update", "jobs.submit",
        "transact.create", "transact.list", "transact.read"]
    # no admin menu option leads to a transaction, report or bill payment program (R12): the admin has none of them
    assert not any(o.startswith(("transact.", "acctdat.", "jobs.")) for o in access["admin"]["operations"])
    assert question(carddemo, "access_roles")["kind"] == "access"


def test_carddemo_forms_from_the_maps(carddemo):
    sign = form(carddemo, "cosgn00c")
    fields = {f["name"]: f for f in sign["fields"]}
    assert (fields["userid"]["label"], fields["userid"]["length"], fields["userid"]["input"]) == (
        "User ID", 8, True)
    assert fields["errmsg"]["input"] is False
    assert [(k["aid"], k["label"], k["does"]) for k in sign["keys"]] == [("ENTER", "Sign-on", "submit"),
                                                                       ("PF3", "Exit", "submit")]
    assert {"field": "userid", "kind": "length", "params": {"max": 8}} in [
        {k: r[k] for k in ("field", "kind", "params")} for r in sign["rules"]]
    assert [e["operation"] for e in sign["entries"]] == ["usrsec.sign_on"]
    lst = form(carddemo, "cousr00c")
    assert lst["title"] == "List Users"
    rows = lst["lists"][0]
    assert (rows["rows"], [c["name"] for c in rows["columns"]]) == (10, ["sel", "usrid", "fname", "lname", "utype"])
    assert [c["label"] for c in rows["columns"]] == ["Sel", "User ID", "First Name", "Last Name", "Type"]
    assert rows["columns"][0]["map_fields"][:2] == ["SEL0001", "SEL0002"] and rows["columns"][0]["input"] is True
    assert [k["aid"] for k in lst["keys"]] == ["ENTER", "PF3", "PF7", "PF8"]
    menu = form(carddemo, "coadm01c")
    assert {"field": "option", "kind": "numeric", "params": {"allow_blank": True}} in [   # NUM asks for nothing
        {k: r[k] for k in ("field", "kind", "params")} for r in menu["rules"]]


def test_carddemo_messages_are_the_literals_moved_to_the_message_field(carddemo):
    msgs = [m for m in carddemo["resources.json"]["messages"] if m["program"] == "prog:COSGN00C"]
    texts = [m["text"] for m in msgs]
    assert {"Please enter User ID ...", "Please enter Password ...", "Wrong Password. Try again ...",
            "User not found. Try again ...", "Unable to verify the User ..."} <= set(texts)
    # a message held by a VALUE clause and moved in counts too, as written (spaces kept)
    assert any(t.startswith("Thank you for using") for t in texts)
    assert all(m["operations"] == ["usrsec.sign_on"] and m["field"] == "prog:COSGN00C#WS-MESSAGE" for m in msgs)
    menu = [m for m in carddemo["resources.json"]["messages"] if m["program"] == "prog:COADM01C"]
    assert menu and all(m["forms"] == ["coadm01c"] and m["operations"] == [] for m in menu)
    added = [m["text"] for m in carddemo["resources.json"]["messages"] if m["program"] == "prog:COUSR01C"]
    assert "User {SEC-USR-ID} has been added ..." in added
    # header constants (titles, program name) are not messages
    assert not any(m["text"].strip() in ("COSGN00C", "CC00") for m in carddemo["resources.json"]["messages"])


def test_carddemo_merge_is_a_question(carddemo):
    q = question(carddemo, "merge_usrsec_forms")
    assert q["kind"] == "grouping" and q["proposal"] == {
        "programs": ["prog:COUSR00C", "prog:COUSR01C", "prog:COUSR02C", "prog:COUSR03C"]}


def test_carddemo_entity_from_the_record(carddemo):
    e = entity(carddemo, "file:USRSEC")
    assert (e["table"], e["store"], e["record"], e["recoverable"], e["primary_key"]) == (
        "usrsec", "file:USRSEC", "cpy:CSUSR01Y", False, ["sec_usr_id"])
    assert [(c["name"], c["type"]) for c in e["columns"]] == [
        ("sec_usr_id", {"sql": "char", "length": 8}), ("sec_usr_fname", {"sql": "char", "length": 20}),
        ("sec_usr_lname", {"sql": "char", "length": 20}), ("sec_usr_pwd", {"sql": "char", "length": 8}),
        ("sec_usr_type", {"sql": "char", "length": 1}), ("sec_usr_filler", {"sql": "bytes", "length": 23})]
    # COUSR01C WRITEs the record and no statement writes SEC-USR-FILLER: the new record carries its fresh storage
    # (LOW-VALUES) there, which only a bytes column keeps on every database: proposed, with a question (R28)
    q = question(carddemo, "bytes_usrsec_sec_usr_filler")
    assert (q["kind"], q["document"], q["path"], q["proposal"], q["answer"]) == (
        "other", "entities.json", f"/entities/{carddemo['entities.json']['entities'].index(e)}/columns/5/type",
        {"sql": "bytes", "length": 23}, None)
    assert {"cpy:CSUSR01Y#SEC-USR-FILLER", "prog:COUSR01C", "file:USRSEC"} <= set(q["model_ids"])
    assert "ev:176710275bd8" in q["evidence"]         # the WRITE


def _creating_variant(tmp, edit):
    """The CardDemo export with COUSR01C (the program that WRITEs USRSEC) edited by `edit(unit)`."""
    import shutil
    m = tmp / "model"
    shutil.copytree(CARDDEMO / "model", m)
    f = m / "units" / "prog_COUSR01C.json"
    u = json.loads(f.read_text())
    edit(u)
    f.write_text(json.dumps(u))
    return m


def _group_move(u):
    """A group MOVE into the record (e.g. MOVE SPACES TO SEC-USER-DATA) before the WRITE."""
    u["routines"][0].setdefault("writes", []).append("prog:COUSR01C#SEC-USER-DATA")


def _write_from_another_group(u):
    """The WRITE takes its bytes FROM another group than the record."""
    for r in u["routines"]:
        for c in r.get("commands") or []:
            if c.get("command") == "WRITE":
                c["options"]["FROM"]["field"] = "prog:COUSR01C#WS-VARIABLES"


@pytest.mark.parametrize("edit", [_group_move, _write_from_another_group], ids=["group_move", "write_from_group"])
def test_a_group_write_covers_the_records_fields(edit, tmp_path, capsys):
    """R28: a field written through a group (a group MOVE into the record, a WRITE FROM another group) is written:
    no bytes proposal, the column stays char."""
    m = _creating_variant(tmp_path, edit)
    code = discover.main(["--model", str(m), "--project", str(CARDDEMO / "project"), "--design", str(tmp_path / "d")])
    assert code == 0, capsys.readouterr().out
    e = next(x for x in json.loads((tmp_path / "d" / "draft" / "entities.json").read_text())["entities"]
             if x["store"] == "file:USRSEC")
    assert next(c["type"] for c in e["columns"] if c["name"] == "sec_usr_filler") == {"sql": "char", "length": 23}
    qs = json.loads((tmp_path / "d" / "decisions.json").read_text())["questions"]
    assert not [q for q in qs if q["id"].startswith("bytes_usrsec")]


def test_records_no_program_writes_keep_their_text_columns(orders):
    """ORDERS is never written: its text fields stay char columns (the loader refuses X'00' in them)."""
    e = orders["entities.json"]["entities"]
    assert all(c["type"]["sql"] != "bytes" for t in e for c in t["columns"] if c["field"] != "cpy:ORDREC#ORD-KEY"
               and t["store"] == "file:ORDERS")


# --------------------------------------------------------------------------- the order application


def test_order_app_has_no_login_form(orders):
    assert orders["auth.json"]["login"] is None
    assert orders["auth.json"]["session"] == {"scope": "browser_tab", "claim": None}
    assert orders["auth.json"]["claims"] == [] and orders["auth.json"]["access"] == []
    assert not any(f["kind"] == "login" for f in orders["screens.json"]["forms"])
    assert not any(q["kind"] == "login" for q in orders["decisions.json"]["questions"])


def test_order_app_read_and_list(orders):
    """The one screen program reads PRICES through the program its LINK names and browses ORDERS through the
    program it XCTLs to: the operations are the screen program's (the one the backend drives)."""
    got = sorted((r["store"], o["kind"], o["program"]) for r in orders["resources.json"]["resources"]
                 for o in r["operations"])
    assert got == [("file:ORDERS", "list", "prog:ORDMENU"), ("file:PRICES", "read", "prog:ORDMENU")]
    prices = next(r for r in orders["resources.json"]["resources"] if r["store"] == "file:PRICES")
    assert (prices["record"], prices["key"]) == ("prog:ORDCALC#WS-PRICE-REC", "prog:ORDCALC#WS-PR-ID")
    assert "prog:ORDCALC" in prices["operations"][0]["model_ids"]
    # the key was taken by its place (offset 0, the key's length): a question
    assert question(orders, "key_prices")["proposal"] == "prog:ORDCALC#WS-PR-ID"
    orders_res = next(r for r in orders["resources.json"]["resources"] if r["store"] == "file:ORDERS")
    assert orders_res["key"] is None and question(orders, "key_orders")["proposal"] is None
    tables = {e["store"]: e for e in orders["entities.json"]["entities"]}
    assert tables["file:ORDERS"]["primary_key"] is None and tables["file:ORDERS"]["recoverable"] is True
    assert [f["resource"] for f in orders["screens.json"]["forms"]] == ["orders", "prices"]


def test_deferred_family_blocker_is_not_available(orders):
    na = {(n["program"], n["reason"]): n for n in orders["resources.json"]["not_available"]}
    assert not any("options" in n for n in na.values())      # a blocker that is no menu option has no options
    lst = na[("prog:ORDLIST", NOT_BUILT)]
    assert lst["commands"] == ["ENQ", "DEQ", "START"] and lst["operations"] == ["orders.list"]
    assert na[("prog:ORDCALC", NOT_BUILT)]["operations"] == ["prices.read"]
    assert set(na[("prog:ORDMENU", NOT_BUILT)]["forms"]) == {"ordmenu_orders", "ordmenu_prices"}
    q = question(orders, "not_available_ordlist")
    assert q["path"] == "/not_available/1" and q["proposal"]["keep"] is True and NOT_BUILT in q["question"]


# --------------------------------------------------------------------------- nothing guessed


def _second_sign_on(tmp):
    """The CardDemo fixture with a copy of its sign-on program under another name: two login candidates."""
    model = tmp / "model"
    shutil.copytree(CARDDEMO / "model", model)
    m = json.loads((model / "model.json").read_text())
    for group, prefix in (("units", "prog:"), ("items", "item:prog:")):
        old = f"{prefix}COSGN00C"
        rel = m["files"][group][old]
        text = (model / rel).read_text().replace("COSGN00C", "COSGN09C")
        new_rel = rel.replace("COSGN00C", "COSGN09C")
        (model / new_rel).write_text(text)
        m["files"][group][old.replace("COSGN00C", "COSGN09C")] = new_rel
    (model / "model.json").write_text(json.dumps(m))
    project = tmp / "project"
    shutil.copytree(CARDDEMO / "project", project)
    h = (project / "handlers.py").read_text().replace("    'COSGN00C': Cosgn00c,\n",
                                                      "    'COSGN00C': Cosgn00c,\n    'COSGN09C': Cosgn00c,\n")
    (project / "handlers.py").write_text(h)
    return model, project


def test_two_login_candidates_is_a_question(tmp_path, capsys):
    model, project = _second_sign_on(tmp_path)
    code, out, docs = run(CARDDEMO, tmp_path, capsys, model=model, project=project)
    assert code == 0, "\n".join(out)
    assert docs["auth.json"]["login"] is None                       # no silent choice
    assert not any(f["kind"] == "login" for f in docs["screens.json"]["forms"])
    q = question(docs, "login_form")
    assert (q["kind"], q["document"], q["path"], q["answer"]) == ("login", "auth.json", "/login", None)
    assert [c["program"] for c in q["proposal"]["choose_one_of"]] == ["prog:COSGN00C", "prog:COSGN09C"]
    assert set(q["model_ids"]) == {"prog:COSGN00C", "prog:COSGN09C"} and q["evidence"]


def test_a_keyed_reader_that_passes_no_user_on_is_no_candidate(carddemo):
    """The update program also reads a user by a typed key and compares the typed password with it, but passes no
    user id and type on: it is not a candidate."""
    assert carddemo["auth.json"]["login"]["program"] == "prog:COSGN00C"
    assert form(carddemo, "cousr02c")["kind"] == "form"


def test_program_missing_from_the_converted_project_is_left_out(tmp_path, capsys):
    project = tmp_path / "project"
    shutil.copytree(CARDDEMO / "project", project)
    h = (project / "handlers.py").read_text().replace("    'COUSR03C': Cousr03c,\n", "")
    (project / "handlers.py").write_text(h)
    code, out, docs = run(CARDDEMO, tmp_path, capsys, project=project)
    assert code == 0, "\n".join(out)
    assert [(x["program"], x["reason"]) for x in docs["resources.json"]["left_out"]] == [
        (f"prog:{p}", "not in the converted project (handlers.py PROGRAMS)")
        for p in ("COUSR03C",)]
    assert not any(o["kind"] == "delete" for r in docs["resources.json"]["resources"] for o in r["operations"])


def test_refuses_to_overwrite_answers(tmp_path, capsys):
    design = tmp_path / "design"
    design.mkdir()
    (design / "decisions.json").write_text(json.dumps({"approved": False, "questions": [{"id": "q", "answer": 1}]}))
    code = discover.main(["--model", str(ORDERS / "model"), "--project", str(ORDERS / "project"),
                          "--design", str(design)])
    assert code == 1
    assert capsys.readouterr().out.startswith("decisions.json: already holds answers (q)")


def test_unreadable_inputs(tmp_path, capsys):
    assert discover.main(["--model", str(tmp_path / "none"), "--project", str(ORDERS / "project"),
                          "--design", str(tmp_path / "d")]) == 2
    assert capsys.readouterr().out.startswith("model: ")
    assert discover.main(["--model", str(ORDERS / "model"), "--project", str(tmp_path / "none"),
                          "--design", str(tmp_path / "d")]) == 2
    assert capsys.readouterr().out.startswith("project: ")
    assert discover.main(["--model", str(ORDERS / "model")]) == 2
    assert capsys.readouterr().out == "NEED_SETTINGS: --project, --design\n"


def test_command_line(tmp_path):
    p = subprocess.run([sys.executable, str(SKILL / "scripts" / "discover.py"), "--model", str(ORDERS / "model"),
                        "--project", str(ORDERS / "project"), "--design", str(tmp_path / "design")],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert p.stdout.splitlines()[-1] == "VALID: 5 documents (draft)"


def test_no_fixture_name_in_the_scripts():
    """Every program, store, map, map set and copybook name of both fixture models is absent from the skill's
    scripts, schemas, references and SKILL.md."""
    names = set()
    for app in (CARDDEMO, ORDERS, ORDERS_LIST):
        m = json.loads((app / "model" / "model.json").read_text())
        for group in ("units", "types", "screens"):
            for mid in m["files"][group]:
                names |= set(re.split(r"[:.#]", mid)[1:])
        for u in m["files"]["units"].values():
            for s in json.loads((app / "model" / u).read_text()).get("stores") or []:
                names.add(s["store"].split(":", 1)[1])
    names = {n for n in names if len(n) > 3 and n not in ("TERMINAL",)}
    for f in [SKILL / "SKILL.md", *(SKILL / "scripts").glob("*.py"), *(SKILL / "schemas").glob("*.json"),
              *(SKILL / "references").glob("*.md"), *(SKILL / "templates").glob("*")]:
        text = f.read_text()
        for n in names:
            assert not re.search(rf"\b{re.escape(n)}\b", text), f"{f.relative_to(SKILL)} names {n}"


def test_order_app_keys_and_split_form(orders):
    """The program tests PF5 (IF EIBAID) and PF3 (HANDLE AID); ENTER takes its default path. Its operations act on
    two resources, so the screen is drafted as two forms and whether it is one page is a question."""
    f = form(orders, "ordmenu_prices")
    assert [k["aid"] for k in f["keys"]] == ["ENTER", "PF5", "PF3"]
    q = question(orders, "split_ordmenu_forms")
    assert q["kind"] == "grouping" and q["proposal"] == {"programs": ["prog:ORDMENU"],
                                                         "forms": ["ordmenu_orders", "ordmenu_prices"]}


def test_a_string_of_fields_and_separators_is_no_message(carddemo):
    """The menu builds each option line with STRING num '. ' name INTO a line field: no message."""
    assert not any(m["text"].startswith("{") and "{" in m["text"][1:] and not re.search(
        r"[A-Za-z]", re.sub(r"\{[^}]*\}", "", m["text"])) for m in carddemo["resources.json"]["messages"])
    assert [m["text"] for m in carddemo["resources.json"]["messages"] if m["program"] == "prog:COADM01C"] == [
        "Invalid key pressed. Please see below...         ", "Please enter a valid option number...",
        "This option is not installed ..."]


def test_the_converted_project_is_checked(tmp_path, capsys):
    """A map field the converted project's screen_layouts.py lacks, and a record codec (handlers.py RECORDS) whose
    fields differ from the drafted record, are questions."""
    project = tmp_path / "project"
    shutil.copytree(CARDDEMO / "project", project)
    line = "        MapField('PASSWD', length_at=208, attr_at=210, data_at=215, length=8, out_at=215, color_at=211),\n"
    lay = (project / "screen_layouts.py").read_text()
    assert lay.count(line) == 1
    (project / "screen_layouts.py").write_text(lay.replace(line, ""))
    h = (project / "handlers.py").read_text().replace("        'SEC-USR-FILLER': ('sec_usr_filler', "
                                                      "'sec_usr_filler_area()'),\n", "", 1)
    (project / "handlers.py").write_text(h)
    code, out, docs = run(CARDDEMO, tmp_path, capsys, project=project)
    assert code == 0, "\n".join(out)
    ids = [q["id"] for q in docs["decisions.json"]["questions"]]
    assert "layout_cosgn00c_passwd" in ids
    assert "codec_usrsec" in ids


def test_no_project_question_when_the_project_matches(carddemo, orders):
    assert not any(q["id"].startswith(("layout_", "codec_")) for q in carddemo["decisions.json"]["questions"])
    # the order application's converted project has no record codecs (RECORDS is empty): a question per table
    assert [q["id"] for q in orders["decisions.json"]["questions"] if q["id"].startswith("codec_")] == [
        "codec_orders", "codec_prices"]



# --------------------------------------------------------------------------- fix round 1


def test_messages_are_proposals_with_a_question(carddemo):
    """Messages are read without the control flow: the sign-on's SEND TEXT literal ("Thank you ...") is among its
    texts, so every message is a proposal and each program's messages are one question to prune and confirm."""
    msgs = carddemo["resources.json"]["messages"]
    thanks = next(m for m in msgs if m["text"].startswith("Thank you for using"))
    assert thanks["decided_by"] == "discovery-proposal" and thanks["operations"] == ["usrsec.sign_on"]
    assert all(m["decided_by"] == "discovery-proposal" for m in msgs)
    q = question(carddemo, "messages_cosgn00c")
    first = next(i for i, m in enumerate(msgs) if m["program"] == "prog:COSGN00C")
    assert (q["kind"], q["document"], q["path"]) == ("condition", "resources.json", f"/messages/{first}")
    assert thanks["id"] in q["proposal"]["messages"] and "SEND TEXT" in q["question"]


def test_names_titles_labels_and_keys_are_a_question(carddemo):
    q = question(carddemo, "name_form_cosgn00c")
    i = next(k for k, f in enumerate(carddemo["screens.json"]["forms"]) if f["name"] == "cosgn00c")
    assert (q["kind"], q["document"], q["path"]) == ("name", "screens.json", f"/forms/{i}")
    assert q["proposal"]["labels"]["userid"] == "User ID" and q["proposal"]["labels"]["passwd"] == "Password"
    assert q["proposal"]["keys"] == {"ENTER": {"label": "Sign-on", "does": "submit"},
                                     "PF3": {"label": "Exit", "does": "submit"}}
    assert all(f["decided_by"] == "discovery-proposal" for f in carddemo["screens.json"]["forms"])
    assert {f["name"] for f in carddemo["screens.json"]["forms"]} == {
        q["id"][len("name_form_"):] for q in carddemo["decisions.json"]["questions"] if q["id"].startswith("name_form_")}


def test_a_key_its_screens_show_no_legend_for_gets_an_action_word_never_its_own_name(carddemo):
    """P22: the web form has no function keys, so a key's label is never its name (PF7, CLEAR): a key the screens
    show no legend for is labelled with the action word of what it does, and the form's name question says so."""
    aid = re.compile(r"\b(?:P?F\d{1,2}|PA[1-3])\b|^(?:ENTER|CLEAR)$")
    forms = carddemo["screens.json"]["forms"]
    assert not [(f["name"], k["aid"], k["label"]) for f in forms for k in f["keys"] if aid.search(k["label"])]
    proposed = [(f, k) for f in forms for k in f["keys"] if k["label"] == discover.PROPOSED_LABEL]
    assert proposed                                    # the fixture has keys its screens give no legend for
    f, k = proposed[0]
    q = question(carddemo, f"name_form_{f['name']}")
    assert q["proposal"]["keys"][k["aid"]] == {"label": "Continue", "does": "submit"}
    assert "show no legend for " in q["question"] and k["aid"] in q["question"] and "action words" in q["question"]
    assert "_proposed" not in json.dumps(carddemo["screens.json"])


def test_labels_lose_the_trailing_colon():
    assert discover.clean_label("User ID     :") == "User ID"
    assert discover.clean_label("  First   Name: ") == "First Name"
    assert discover.clean_label(":") is None


def test_key_legend_keeps_pa_keys():
    assert discover.key_legend("ENTER=Sign-on  F3=Exit  PA1=Cancel  PF12=Back") == [
        ("ENTER", "Sign-on"), ("PF3", "Exit"), ("PA1", "Cancel"), ("PF12", "Back")]
    # one space between two keys: a label stops at the next key's `<key>=`
    assert discover.key_legend("F3=Exit F7=Backward  F8=Forward") == [
        ("PF3", "Exit"), ("PF7", "Backward"), ("PF8", "Forward")]


def test_browse_without_selection_is_a_proposed_list(orders):
    """The order menu reaches a browse but shows no rows to select: the list is a proposal with a question."""
    res = next(r for r in orders["resources.json"]["resources"] if r["store"] == "file:ORDERS")
    lst = res["operations"][0]
    assert (lst["kind"], lst["decided_by"]) == ("list", "discovery-proposal")
    q = question(orders, "kind_orders_list")
    assert q["path"].endswith("/operations/0/kind") and "no repeated rows" in q["question"]


def test_rewrite_without_read_update_is_a_proposed_update(tmp_path, capsys):
    model = tmp_path / "model"
    shutil.copytree(CARDDEMO / "model", model)
    f = model / "units" / "prog_COUSR02C.json"
    u = json.loads(f.read_text())
    for r in u["routines"]:
        for c in r.get("commands") or []:
            if c["command"] == "READ":
                c["options"].pop("UPDATE", None)
    f.write_text(json.dumps(u))
    code, out, docs = run(CARDDEMO, tmp_path, capsys, model=model)
    assert code == 0, "\n".join(out)
    upd = next(o for r in docs["resources.json"]["resources"] for o in r["operations"] if o["kind"] == "update"
               and o["program"] == "prog:COUSR02C")
    assert upd["decided_by"] == "discovery-proposal"
    assert "READ UPDATE" in question(docs, "kind_usrsec_update")["question"]


def test_near_miss_login_is_a_question(tmp_path, capsys):
    """Without the sign-on program, no candidate is left; the update program reads a user by a typed key and compares
    the typed password with it: a login question names it (no silent 'no login')."""
    project = tmp_path / "project"
    shutil.copytree(CARDDEMO / "project", project)
    h = (project / "handlers.py").read_text().replace("    'COSGN00C': Cosgn00c,\n", "")
    (project / "handlers.py").write_text(h)
    code, out, docs = run(CARDDEMO, tmp_path, capsys, project=project)
    assert code == 0, "\n".join(out)
    assert docs["auth.json"]["login"] is None
    q = question(docs, "login_form")
    assert q["proposal"]["login"] is None
    near = {n["program"]: n for n in q["proposal"]["near_misses"]}
    assert near["prog:COUSR02C"]["missing"] == "the COMMAREA it passes carries no user id and type"
    assert "prog:COUSR02C" in q["model_ids"] and q["evidence"]


def test_login_question_says_whether_it_is_the_transaction_entry(carddemo):
    q = question(carddemo, "login_form")
    assert q["proposal"]["transactions"] == ["CC00"] and "transaction:CC00" in q["model_ids"]
    assert "started by transaction CC00" in q["question"]
    assert q["proposal"]["entered_from"] == ["prog:COADM01C", "prog:COBIL00C", "prog:COMEN01C", "prog:CORPT00C",
                                             "prog:COTRN00C", "prog:COTRN01C", "prog:COTRN02C", "prog:COUSR00C",
                                             "prog:COUSR01C", "prog:COUSR02C", "prog:COUSR03C"]


def test_malformed_evidence_is_an_error(tmp_path, capsys):
    model = tmp_path / "model"
    shutil.copytree(ORDERS / "model", model)
    s = model / "screens" / "screen_ORDSET.ORDMAP.json"
    d = json.loads(s.read_text())
    d["fields"][1]["evidence"] = ["ev:nothex"]
    s.write_text(json.dumps(d))
    code, out, _ = run(ORDERS, tmp_path, capsys, model=model)
    assert code == 1 and out == ["SOURCE: cobol", "evidence: malformed evidence id 'ev:nothex' in the model export"]


def test_order_list_variant_proposes_a_list_with_a_record_type(tmp_path, capsys):
    """Ruling R9: the TXSeries app-list variant (ORDLIST alone, without the unbuilt families, reading INTO a record
    copybook; started by its transaction, no screen): an orders list on the record type, no login form."""
    code, out, docs = run(ORDERS_LIST, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    res = docs["resources.json"]["resources"]
    assert [(r["store"], r["record"], r["key"]) for r in res] == [("file:ORDERS", "cpy:ORDREC", "cpy:ORDREC#ORD-KEY")]
    assert [(o["kind"], o["program"], o["decided_by"]) for o in res[0]["operations"]] == [
        ("list", "prog:ORDLIST", "discovery-proposal")]
    assert docs["auth.json"]["login"] is None
    assert [(f["kind"], f["programs"], f["screens"], [e["operation"] for e in f["entries"]])
            for f in docs["screens.json"]["forms"]] == [("form", ["prog:ORDLIST"], [], ["orders.list"])]
    assert [c["name"] for c in docs["entities.json"]["entities"][0]["columns"]] == ["ord_key", "ord_text"]
    # the record codec of the converted project matches; the key is taken by its place: a question
    assert not any(q["id"].startswith("codec_") for q in docs["decisions.json"]["questions"])
    assert question(docs, "key_orders")["proposal"] == "cpy:ORDREC#ORD-KEY"


def test_transactions_of_the_programs_in_the_export(carddemo, orders):
    """The backend maps a RETURN TRANSID to the program that runs next: the model's transactions whose program is a
    unit of the export, each citing the transaction and the program."""
    tx = carddemo["resources.json"]["transactions"]
    assert [(t["transid"], t["program"]) for t in tx] == [
        ("CA00", "prog:COADM01C"), ("CAUP", "prog:COACTUPC"), ("CAVW", "prog:COACTVWC"), ("CB00", "prog:COBIL00C"),
        ("CC00", "prog:COSGN00C"), ("CCDL", "prog:COCRDSLC"), ("CCLI", "prog:COCRDLIC"), ("CCUP", "prog:COCRDUPC"),
        ("CM00", "prog:COMEN01C"), ("CR00", "prog:CORPT00C"), ("CT00", "prog:COTRN00C"), ("CT01", "prog:COTRN01C"),
        ("CT02", "prog:COTRN02C"), ("CU00", "prog:COUSR00C"), ("CU01", "prog:COUSR01C"), ("CU02", "prog:COUSR02C"),
        ("CU03", "prog:COUSR03C")]
    assert all(t["model_ids"] == [f"transaction:{t['transid']}", t["program"]] and t["evidence"] for t in tx)
    assert [(t["transid"], t["program"]) for t in orders["resources.json"]["transactions"]] == [
        ("ORDL", "prog:ORDLIST"), ("ORDM", "prog:ORDMENU"), ("ORDP", "prog:ORDCALC")]


def test_the_login_comparison_is_left_to_the_judgment(carddemo):
    assert carddemo["auth.json"]["login"]["compare_as"] is None


def test_queues_with_their_recoverability(carddemo, orders):
    """R29: the region's TS and TD queues with the recoverability the model states (null: not stated). CardDemo's
    CSD defines one, JOBS (DEFINE TDQUEUE: extrapartition, the internal reader): not recoverable, as CICS recovers
    no extrapartition data set."""
    assert [(q["name"], q["kind"], q["dest_type"], q["recoverable"], q["model_ids"])
            for q in carddemo["resources.json"]["queues"]] == [("JOBS", "td", "extrapartition", False, ["queue:JOBS"])]
    assert [(q["name"], q["kind"], q["dest_type"], q["recoverable"], q["model_ids"])
            for q in orders["resources.json"]["queues"]] == [
        ("OLOG", "td", "extrapartition", None, ["queue:OLOG"]), ("ORDQ", "ts", None, False, ["queue:ORDQ"])]


def test_a_commarea_of_several_items_is_laid_out_as_the_program_reads_and_returns_it(carddemo, orders):
    """A program that reads DFHCOMMAREA(1:LENGTH OF A) into A and DFHCOMMAREA(LENGTH OF A + 1:LENGTH OF B) into B,
    and returns the item it builds from A and B at the same places, has its COMMAREA laid out as those parts; a
    program reading its COMMAREA into one item has none (the backend's own rule)."""
    got = {c["program"]: [(p["field"].split("#")[1], p["offset"], p["length"]) for p in c["parts"]]
           for c in carddemo["resources.json"]["commareas"]}
    own = {"prog:COACTUPC": 873, "prog:COACTVWC": 12, "prog:COCRDLIC": 254, "prog:COCRDSLC": 12,
           "prog:COCRDUPC": 329}
    assert got == {p: [("CARDDEMO-COMMAREA", 0, 160), ("WS-THIS-PROGCOMMAREA", 160, n)] for p, n in own.items()}
    for c in carddemo["resources.json"]["commareas"]:
        assert c["evidence"] and c["program"] in c["model_ids"]
    ex = discover.Export(CARDDEMO / "model")
    lines = {line for line, (src, _), _ in discover.Program(ex, "prog:COACTUPC").scan.slices
             if src.endswith("#DFHCOMMAREA")}
    assert lines == {888, 890}                      # MOVE DFHCOMMAREA (1:...) / DFHCOMMAREA(LENGTH OF ... + 1:...)
    assert orders["resources.json"]["commareas"] == []


def test_a_rewrite_from_another_area_with_unset_bytes_proposes_bytes(carddemo):
    """A REWRITE FROM the program's own area of the record's length (not the record type) fills the record's text
    fields from that area's bytes at the same place: where they are a FILLER no MOVE, READ INTO or VALUE reaches
    (INITIALIZE leaves FILLER alone), the record carries LOW-VALUES there: bytes is proposed, with a question citing
    the area's field (COACTUPC's ACCT-UPDATE-RECORD has no ADDR-ZIP, so its FILLER lands on ACCT-GROUP-ID)."""
    acct = next(e for e in carddemo["entities.json"]["entities"] if e["store"] == "file:ACCTDAT")
    types = {c["name"]: c["type"]["sql"] for c in acct["columns"]}
    assert types["acct_group_id"] == "bytes" and types["filler"] == "bytes" and types["acct_addr_zip"] == "char"
    q = question(carddemo, "bytes_acctdat_acct_group_id")
    assert "REWRITE" in q["question"] and "prog:COACTUPC#FILLER-13" in q["model_ids"]
    assert q["path"] == f"/entities/{carddemo['entities.json']['entities'].index(acct)}/columns/11/type"
    card = next(e for e in carddemo["entities.json"]["entities"] if e["store"] == "file:CARDDAT")
    assert {c["name"]: c["type"]["sql"] for c in card["columns"]}["card_embossed_name"] == "char"


# --------------------------------------------------------------------------- R33: a map name is never a label


def _map_names(*apps):
    out = set()
    for app in apps:
        for f in sorted((app / "model" / "screens").glob("*.json")):
            s = json.loads(f.read_text())
            out |= {s.get("map"), s.get("mapset")}
    return {n for n in out if n}


def test_a_form_whose_screens_show_no_title_gets_a_readable_one_and_a_question(carddemo, orders):
    """The sign-on map shows no title: the form's title is proposed from what it is (the login form: Sign on), the
    form's name question says so; no title or navigation label of any form is a map name."""
    maps = _map_names(CARDDEMO, ORDERS)
    for docs in (carddemo, orders):
        for f in docs["screens.json"]["forms"]:
            assert f["title"] not in maps, f["name"]
            assert not [n["label"] for n in f["navigation"] if n["label"] in maps], f["name"]
    sign_on = next(f for f in carddemo["screens.json"]["forms"] if f["kind"] == "login")
    assert sign_on["title"] == "Sign on"
    assert {n["label"] for f in carddemo["screens.json"]["forms"] for n in f["navigation"]
            if n["to"] == sign_on["name"]} == {"Sign on"}
    q = next(q for q in carddemo["decisions.json"]["questions"] if q["id"] == f"name_form_{sign_on['name']}")
    assert "its screens show no title, so the title 'Sign on' is proposed" in q["question"]
    assert q["proposal"]["title"] == "Sign on"
    titled = next(q for q in carddemo["decisions.json"]["questions"] if q["id"] == "name_form_cousr00c")
    assert "its title is the screen's" in titled["question"]


def test_the_title_is_looked_for_on_every_screen_of_the_form():
    """_title returned inside its loop (the first screen only): a form whose second screen shows the title gets it."""
    ex = discover.Export(CARDDEMO / "model")
    d = discover.Discovery.__new__(discover.Discovery)
    d.ex = ex
    sign_on = next(s for s, x in ex.screens.items() if x.get("map") == "COSGN0A")
    listed = next(s for s, x in ex.screens.items() if x.get("map") == "COUSR0A")
    assert d._title([sign_on]) is None
    assert d._title([sign_on, listed]) == "List Users"


def test_readable_titles():
    assert discover.readable_title("login", None, "x") == "Sign on"
    assert discover.readable_title("menu", None, "x") == "Menu"
    assert discover.readable_title("form", {"name": "stock_items"}, "x") == "Stock items"
    assert discover.readable_title("form", None, "ordlist") == "Ordlist"


# --------------------------------------------------------------------------- alternate-index paths


def test_carddemo_project_holds_the_judged_programs():
    """project/ is project-full/ with PROGRAMS limited to the programs whose judgment answers are saved."""
    judged = {json.loads(f.read_text())["program"].split(":", 1)[1]
              for f in (FIX / "answers" / "carddemo").glob("*.json")}
    assert discover.Project(CARDDEMO / "project").programs == judged
    full = discover.Project(CARDDEMO / "project-full")
    assert judged <= full.programs      # slice 3 Task 4 judges the last screen program (CORPT00C)
    assert (CARDDEMO / "project" / "screen_layouts.py").read_text() == \
        (CARDDEMO / "project-full" / "screen_layouts.py").read_text()


@pytest.fixture(scope="module")
def carddemo_full(tmp_path_factory):
    """CardDemo discovered with every program of the converted project (project-full/)."""
    tmp = tmp_path_factory.mktemp("carddemo-full")
    code = discover.main(["--model", str(CARDDEMO / "model"), "--project", str(CARDDEMO / "project-full"),
                          "--design", str(tmp / "design")])
    assert code == 0
    docs = {n: json.loads((tmp / "design" / "draft" / n).read_text())
            for n in ("resources.json", "entities.json", "screens.json", "auth.json")}
    docs["decisions.json"] = json.loads((tmp / "design" / "decisions.json").read_text())
    return docs


def entity(docs, store):
    return next(e for e in docs["entities.json"]["entities"] if e["store"] == store)


def test_a_path_stated_by_the_definitions(tmp_path, capsys):
    """TXSeries FD: ORDERS and ORDBYCUS name one SFS file (same FileServer and BaseName, another IndexName), ORDLIST
    READs the one record INTO through both by two fields of the record: ORDBYCUS is a path over ORDERS' table, no
    question asks it. Uniqueness is no fact of the model: drafted false, with a question."""
    code, out, docs = run(TX_PATHS, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    assert out[-1] == "VALID: 5 documents (draft)"
    (e,) = docs["entities.json"]["entities"]
    assert (e["table"], e["store"], e["record"], e["primary_key"]) == ("orders", "file:ORDERS", "cpy:ORDREC",
                                                                        ["ord_key"])
    assert e["indexes"] == [{"name": "orders_ordbycus", "columns": ["ord_cust"], "unique": False}]
    (path,) = e["paths"]
    assert (path["store"], path["index"], path["unique"], path["decided_by"]) == (
        "file:ORDBYCUS", "orders_ordbycus", False, "discovery")
    assert {"file:ORDBYCUS", "file:ORDERS", "cpy:ORDREC#ORD-CUST", "prog:ORDLIST"} <= set(path["model_ids"])
    m = json.loads((TX_PATHS / "model" / "model.json").read_text())
    defs = m["definitions"]["file"]
    assert set(defs["ORDBYCUS"]["evidence"]) | set(defs["ORDERS"]["evidence"]) <= set(path["evidence"])
    # the path's store has no resource: the read through it is the table's resource's
    (r,) = docs["resources.json"]["resources"]
    assert (r["store"], r["key"]) == ("file:ORDERS", "cpy:ORDREC#ORD-KEY")
    assert any("file:ORDBYCUS" in o["model_ids"] for o in r["operations"])
    ids = [q["id"] for q in docs["decisions.json"]["questions"]]
    assert not [i for i in ids if i.startswith("path_") and not i.startswith("path_unique_")]
    q = question(docs, "path_unique_orders_ordbycus")
    assert (q["kind"], q["document"], q["path"], q["proposal"]) == (
        "other", "entities.json", "/entities/0/paths/0/unique", {"unique": False})


def test_a_path_proposed_from_one_record_read_two_ways_is_a_question(carddemo_full):
    """CardDemo's CSD only describes CXACAIX ("alternate index to CCXREF via account key"): the path is proposed
    because one record layout is read INTO through CCXREF (by XREF-CARD-NUM) and through CXACAIX (by XREF-ACCT-ID),
    a question with both reads and the definitions as evidence."""
    docs = carddemo_full
    e = entity(docs, "file:CCXREF")
    assert (e["table"], e["record"], e["primary_key"]) == ("ccxref", "cpy:CVACT03Y", ["xref_card_num"])
    assert e["indexes"] == [{"name": "ccxref_cxacaix", "columns": ["xref_acct_id"], "unique": False}]
    (path,) = e["paths"]
    assert (path["store"], path["index"], path["unique"], path["decided_by"]) == (
        "file:CXACAIX", "ccxref_cxacaix", False, "discovery-proposal")
    q = question(docs, "path_ccxref_cxacaix")
    i = docs["entities.json"]["entities"].index(e)
    assert (q["kind"], q["document"], q["path"], q["answer"]) == ("other", "entities.json", f"/entities/{i}/paths/0",
                                                                  None)
    assert q["proposal"] == {"store": "file:CXACAIX", "over": "file:CCXREF",
                             "index": {"name": "ccxref_cxacaix", "columns": ["xref_acct_id"]}}
    # both reads (COTRN02C: CXACAIX by XREF-ACCT-ID, CCXREF by XREF-CARD-NUM) and the two CSD definitions
    assert {"ev:da4c7fbbb71b", "ev:515d4bdb96ed", "ev:f104f413789e", "ev:32f1e8e9b4ca"} <= set(q["evidence"])
    assert "ALTERNATE INDEX TO CCXREF VIA ACCOUNT KEY" in q["question"]
    assert "AWS.M2.CARDDEMO.CARDXREF.VSAM.AIX.PATH" in q["question"]
    assert {"prog:COTRN02C", "prog:COACTVWC", "prog:COACTUPC", "cpy:CVACT03Y#XREF-ACCT-ID"} <= set(q["model_ids"])
    u = question(docs, "path_unique_ccxref_cxacaix")
    assert (u["path"], u["proposal"]) == (f"/entities/{i}/paths/0/unique", {"unique": False})
    # the path's store has no table and no resource: the account programs' reads through it are the table's
    stores = {x["store"] for x in docs["entities.json"]["entities"]} | {
        r["store"] for r in docs["resources.json"]["resources"]}
    assert "file:CXACAIX" not in stores
    # (the account programs' own store is the account file: they reach the cross-reference beside it, through
    # the path, in their operations' stores[]; COTRN02C only reads it before it adds a transaction: its create's
    # stores[], no resource on the cross-reference)
    assert "file:CCXREF" not in {r["store"] for r in docs["resources.json"]["resources"]}
    add = next(o for r in docs["resources.json"]["resources"] for o in r["operations"] if o["program"] == "prog:COTRN02C")
    assert {("file:CCXREF", "read"), ("file:CXACAIX", "read")} <= {(x["store"], x["access"]) for x in add["stores"]}
    acct = next(r for r in docs["resources.json"]["resources"] if r["store"] == "file:ACCTDAT")
    for o in acct["operations"]:
        if o["program"] in ("prog:COACTVWC", "prog:COACTUPC"):
            assert ("file:CXACAIX", "read") in {(x["store"], x["access"]) for x in o["stores"]}
    # the card file's account path (COCRDSLC reads CARD-RECORD through CARDDAT and CARDAIX): its key is a working
    # storage field, so the index column is the record's one field of the key's length, said in the question
    c = entity(docs, "file:CARDDAT")
    assert [(p["store"], p["index"]) for p in c["paths"]] == [("file:CARDAIX", "carddat_cardaix")]
    assert c["indexes"] == [{"name": "carddat_cardaix", "columns": ["card_acct_id"], "unique": False}]
    qc = question(docs, "path_carddat_cardaix")
    assert "the record's one field of the key's length" in qc["question"]


def test_two_stores_with_different_records_are_never_a_path(carddemo_full, tmp_path, capsys):
    """The account programs read ACCTDAT, CUSTDAT and CXACAIX with keys of one working-storage area, into three
    records: no path joins stores of different records. And when the definitions name one file for two stores
    read into different records, they are still two tables."""
    docs = carddemo_full
    ex = discover.Export(CARDDEMO / "model")
    d = discover.Discovery(ex, discover.Project(CARDDEMO / "project-full"))
    reads = {}                                  # store -> the records some unit reads INTO through it
    for uid in ex.units:
        for e in d.unit_effects(uid):
            if e["area"] and e["command"]["command"] in ("READ", "READNEXT", "READPREV") and e["record"]:
                reads.setdefault(e["store"], set()).add(e["record"])
    paths = [(e, p) for e in docs["entities.json"]["entities"] for p in e.get("paths") or []]
    assert len(paths) == 2
    for e, p in paths:
        assert reads[p["store"]] == reads[e["store"]] == {e["record"]}
    # ACCTDAT and CXACAIX are read by one key field (WS-CARD-RID-ACCT-ID-X) into two records: two tables
    assert entity(docs, "file:ACCTDAT").get("paths") is None and entity(docs, "file:CUSTDAT").get("paths") is None
    # the TXSeries pair, ORDBYCUS now read into another record (ORDCOMM): two tables, no path
    import shutil
    m = tmp_path / "model"
    shutil.copytree(TX_PATHS / "model", m)
    f = m / "units" / "prog_ORDLIST.json"
    u = json.loads(f.read_text())
    comm = next(x["id"] for x in u["fields"] if x["name"].upper() == "ORD-COMM")
    for e in u["observable"]["effects"]:
        if e["store"] == "file:ORDBYCUS":
            e["record"] = "cpy:ORDCOMM"
    for r in u["routines"]:
        for c in r.get("commands") or []:
            if c.get("target") == "file:ORDBYCUS":
                c["options"]["INTO"]["field"] = comm
    f.write_text(json.dumps(u))
    code, out, d = run(TX_PATHS, tmp_path, capsys, model=m)
    assert code == 0, "\n".join(out)
    assert sorted(e["store"] for e in d["entities.json"]["entities"]) == ["file:ORDBYCUS", "file:ORDERS"]
    assert all(not e.get("paths") and not e["indexes"] for e in d["entities.json"]["entities"])
    assert not [q for q in d["decisions.json"]["questions"] if q["id"].startswith("path_")]


def test_carddemo_judged_slice_has_the_account_path(carddemo):
    """With the judged programs only (project/), the account programs reach the cross-reference through its
    account path beside their own store: a table with the path (no resource), and the path's questions; the card
    programs read the card file through its account path (the card table has it)."""
    assert [e["store"] for e in carddemo["entities.json"]["entities"]] == [
        "file:ACCTDAT", "file:CARDDAT", "file:TRANSACT", "file:USRSEC", "file:CCXREF", "file:CUSTDAT"]
    assert [p["store"] for p in entity(carddemo, "file:CCXREF")["paths"]] == ["file:CXACAIX"]
    assert [p["store"] for p in entity(carddemo, "file:CARDDAT")["paths"]] == ["file:CARDAIX"]
    assert sorted(q["id"] for q in carddemo["decisions.json"]["questions"] if q["id"].startswith("path_")) == [
        "path_carddat_cardaix", "path_ccxref_cxacaix", "path_unique_carddat_cardaix", "path_unique_ccxref_cxacaix"]


def test_a_request_field_reaching_a_path_key_is_the_paths_key_field():
    """A request input reaching the key a command reads a path by is the path's key field (the index column), one
    reaching the key the resource's own store is read by is the resource key; one reaching both is null, listed
    for a question. Never the base key for a path's key."""
    ex = discover.Export(CARDDEMO / "model")
    d = discover.Discovery(ex, discover.Project(CARDDEMO / "project-full"))
    d.run()
    r = d._resource("file:CARDDAT", "cpy:CVACT02Y")
    assert any(e["store"] == "file:CARDAIX" for e in r["effects"])           # the path's reads are merged here
    acct, card = "prog:COCRDSLC#WS-CARD-RID-ACCT-ID", "prog:COCRDSLC#WS-CARD-RID-CARDNUM"   # CARDAIX's, CARDDAT's

    class Inputs:                              # a screen program whose inputs are moved to those keys
        map_screens = []
        flows = {"in:acct": {acct}, "in:card": {card}, "in:both": {acct, card}}

        def screen_inputs(self):
            return {"ACCT": ("screen:COCRDSL.CCRDSLA", "in:acct"), "CARD": ("screen:COCRDSL.CCRDSLA", "in:card"),
                    "BOTH": ("screen:COCRDSL.CCRDSLA", "in:both")}

        def reaches(self, fid):
            return {fid} | self.flows[fid]
    ambiguous = []
    got = {q["name"]: q["field"] for q in d._request(Inputs(), r, ambiguous)}
    assert got == {"acct": "cpy:CVACT02Y#CARD-ACCT-ID", "card": "cpy:CVACT02Y#CARD-NUM", "both": None}
    assert ambiguous == [(2, "BOTH", ["cpy:CVACT02Y#CARD-ACCT-ID", "cpy:CVACT02Y#CARD-NUM"])]


def test_a_path_key_with_no_column_is_no_path(tmp_path, capsys):
    """A path's key inside an OCCURS or a REDEFINES has no column to index: the store stays its own (its own table
    and resource), with a question; nothing of it is merged into the base."""
    import shutil
    m = tmp_path / "model"
    shutil.copytree(TX_PATHS / "model", m)
    f = m / "types" / "cpy_ORDREC.json"
    t = json.loads(f.read_text())
    cust = next(x for x in t["fields"] if x["name"].upper() == "ORD-CUST")
    cust["overlays"] = "cpy:ORDREC#ORD-KEY"                 # as if ORD-CUST REDEFINES a field: no column of its own
    f.write_text(json.dumps(t))
    code, out, docs = run(TX_PATHS, tmp_path, capsys, model=m)
    assert code == 0, "\n".join(out)
    assert sorted(e["store"] for e in docs["entities.json"]["entities"]) == ["file:ORDBYCUS", "file:ORDERS"]
    assert sorted(r["store"] for r in docs["resources.json"]["resources"]) == ["file:ORDBYCUS", "file:ORDERS"]
    orders = next(r for r in docs["resources.json"]["resources"] if r["store"] == "file:ORDERS")
    assert all("file:ORDBYCUS" not in o["model_ids"] for o in orders["operations"])
    assert not any(e.get("paths") for e in docs["entities.json"]["entities"])
    q = question(docs, "path_orders_ordbycus")
    assert q["proposal"] is None and "drafted as a store of its own" in q["question"]



def _ordbycus_key(tmp_path, key):
    """The TXSeries pair with ORDBYCUS read by `key` instead of ORD-CUST (its effect and its command's RIDFLD)."""
    import shutil
    m = tmp_path / "model"
    shutil.copytree(TX_PATHS / "model", m)
    f = m / "units" / "prog_ORDLIST.json"
    u = json.loads(f.read_text())
    for e in u["observable"]["effects"]:
        if e["store"] == "file:ORDBYCUS":
            e["key"] = key
    for r in u["routines"]:
        for c in r.get("commands") or []:
            if c.get("target") == "file:ORDBYCUS":
                c["options"]["RIDFLD"]["field"] = key
    f.write_text(json.dumps(u))
    return m


@pytest.mark.parametrize("key, why", [
    ("cpy:ORDREC#ORD-KEY", "both read by cpy:ORDREC#ORD-KEY"),
    ("prog:ORDLIST#WS-LOG", "no field of cpy:ORDREC"),
])
def test_one_record_read_through_two_stores_by_keys_not_told_apart_is_a_question(tmp_path, capsys, key, why):
    """Final review M2 (nothing guessed): ORDERS and ORDBYCUS name one SFS file and ORDLIST READs the one record
    INTO through both, but the key does not tell them apart as indexes: ORDBYCUS read by the base's own key (a key
    shared), or by a working-storage field that is no field of the record and the length of none (a key not
    resolved). Each store is drafted as a table of its own, and a question proposes that (separate tables), with
    both reads and the definitions as evidence, instead of keeping it silently."""
    m = _ordbycus_key(tmp_path, key)
    code, out, docs = run(TX_PATHS, tmp_path, capsys, model=m)
    assert code == 0, "\n".join(out)
    ents = docs["entities.json"]["entities"]
    assert sorted(e["store"] for e in ents) == ["file:ORDBYCUS", "file:ORDERS"]
    assert all(not e.get("paths") and not e["indexes"] for e in ents)
    (q,) = [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("path_")
            and not q["id"].startswith("path_unique_")]
    i = next(i for i, e in enumerate(ents) if e["store"] == "file:ORDBYCUS")
    assert (q["id"], q["kind"], q["document"], q["path"], q["answer"]) == (
        "path_separate_ordbycus", "other", "entities.json", f"/entities/{i}", None)
    assert q["proposal"] == {"separate": ["file:ORDBYCUS", "file:ORDERS"]}
    assert why in q["question"] and "Proposed: separate tables" in q["question"]
    # both reads (ORDERS's READNEXT, ORDBYCUS's READ) and the two FD definitions
    defs = json.loads((m / "model.json").read_text())["definitions"]["file"]
    assert {"ev:cc2c61c318b0", "ev:d06f646883fb"} <= set(q["evidence"])
    assert set(defs["ORDBYCUS"]["evidence"]) | set(defs["ORDERS"]["evidence"]) <= set(q["evidence"])
    assert {"file:ORDBYCUS", "file:ORDERS", "cpy:ORDREC", "prog:ORDLIST"} <= set(q["model_ids"])


# --------------------------------------------------------------------------- slice 2: a program reaching several stores

def test_a_copybook_in_the_procedure_is_read_at_its_copy_line(carddemo):
    """COACTUPC's date checks are a copybook COPYed at the end of its PROCEDURE DIVISION: read in place, their
    lines are the COPY statement's (as the model gives its paragraphs), so their messages are drafted."""
    import cobol_scan
    parts = [{"file": "a.cbl", "lines": [10, 11], "text": "       P1.\n           COPY CPY1."},
             {"file": "c.cpy", "lines": [1, 2], "text": "       P2.\n           MOVE 'X' TO Y."},
             {"file": "a.cbl", "lines": [12, 12], "text": "       P3."}]
    assert cobol_scan.code_lines(parts, "fixed", "a.cbl") == [
        (10, "P1."), (11, "    COPY CPY1."), (11, "P2."), (11, "    MOVE 'X' TO Y."), (12, "P3.")]
    # (STRING FUNCTION TRIM(WS-EDIT-VARIABLE-NAME) ' : Year ...': the FUNCTION over one field shows as {NAME}, S12)
    year = next(m for m in carddemo["resources.json"]["messages"]
                if m["text"] == "{WS-EDIT-VARIABLE-NAME} : Year must be supplied.")
    assert year["program"] == "prog:COACTUPC"


def test_set_condition_to_true_moves_its_value_as_a_message(carddemo):
    """SET PROMPT-FOR-CONFIRMATION TO TRUE moves the 88-level's literal into WS-INFO-MSG, a message field."""
    m = next(m for m in carddemo["resources.json"]["messages"] if m["text"] == "Changes validated.Press F5 to save")
    assert (m["program"], m["field"]) == ("prog:COACTUPC", "prog:COACTUPC#WS-INFO-MSG")


def test_a_programs_own_store_and_the_stores_it_reaches_beside(carddemo):
    """The account update reads the account by the number typed (its own store), the cross-reference through the
    account path and the customer by the id the cross-reference gives: one resource on the account store, the
    other stores in the operations' stores[] and as tables with no resource (a key question on the table)."""
    res = {r["store"]: r for r in carddemo["resources.json"]["resources"]}
    assert set(res) == {"file:ACCTDAT", "file:CARDDAT", "file:TRANSACT", "file:USRSEC", "queue:JOBS"}
    acct = res["file:ACCTDAT"]
    assert sorted((o["name"], o["program"]) for o in acct["operations"]) == [
        ("action", "prog:COBIL00C"), ("read_coactupc", "prog:COACTUPC"), ("read_coactvwc", "prog:COACTVWC"),
        ("read_cobil00c", "prog:COBIL00C"), ("update", "prog:COACTUPC")]
    # the REWRITE FROM ACCT-UPDATE-RECORD (the program's own area of the record's 300 bytes) writes CVACT01Y
    assert acct["record"] == "cpy:CVACT01Y"
    upd = next(o for o in acct["operations"] if o["name"] == "update")
    assert upd["decided_by"] == "discovery"                 # READ UPDATE then REWRITE: no proposal
    # the input reaches WS-CARD-RID-ACCT-ID, which the key WS-CARD-RID-ACCT-ID-X REDEFINES: the record's key
    assert next(q["field"] for q in upd["request"] if q["name"] == "acctsid") == "cpy:CVACT01Y#ACCT-ID"
    assert {(s["store"], s["access"]) for s in upd["stores"]} == {
        ("file:ACCTDAT", "read"), ("file:ACCTDAT", "rewrite"), ("file:CUSTDAT", "read"), ("file:CUSTDAT", "rewrite"),
        ("file:CXACAIX", "read")}
    assert all(s["evidence"] and s["model_ids"] for s in upd["stores"])
    custdat = entity(carddemo, "file:CUSTDAT")
    i = carddemo["entities.json"]["entities"].index(custdat)
    q = question(carddemo, "key_custdat")
    assert (q["document"], q["path"], q["proposal"]) == ("entities.json", f"/entities/{i}/primary_key",
                                                         "cpy:CVCUS01Y#CUST-ID")
    assert [f["name"] for f in carddemo["screens.json"]["forms"] if "prog:COACTUPC" in f["programs"]] == ["coactupc"]


# --------------------------------------------------------------------------- slice 2: cards

def test_a_protected_field_the_program_unprotects_and_reads_is_an_input(carddemo):
    """COCRDLI's selection fields CRDSEL1..7 are PROT in the map; COCRDLIC moves DFHBMFSE (X'C1': the 3270
    attribute byte's protection bit X'20' clear, as the model's platform DFHBMSCA gives it) into CRDSELnA and moves
    CRDSELnI into its selection flags: the column is an input, so the list has a selection (no kind question).
    COCRDUP's ACCTSID is PROT too and COCRDUPC unprotects and reads it. COCRDUPC also moves DFHBMDAR into INFOMSGA
    but never reads INFOMSGI: that field stays shown only."""
    forms = {f["programs"][0]: f for f in carddemo["screens.json"]["forms"]}
    lst = forms["prog:COCRDLIC"]["lists"][0]
    sel = next(c for c in lst["columns"] if c["name"] == "crdsel")
    assert sel["input"] is True
    assert all(not c["input"] for c in lst["columns"] if c["name"] != "crdsel")
    assert "kind_carddat_list" not in {q["id"] for q in carddemo["decisions.json"]["questions"]}
    upc = {f["name"]: f for f in forms["prog:COCRDUPC"]["fields"]}
    assert upc["acctsid"]["input"] is True and upc["infomsg"]["input"] is False
    assert upc["expday"]["input"] is False                  # read, but never unprotected: the program shows it only
    ev = discover.Export(CARDDEMO / "model")
    p = discover.Program(ev, "prog:COCRDUPC")
    assert sorted(p.unprotected()) == [("screen:COCRDUP.CCRDUPA", "ACCTSID")]   # the others are UNPROT already
    assert all(p.unprotected()[n] for n in p.unprotected())           # each with the MOVE's evidence
    res = next(r for r in carddemo["resources.json"]["resources"] if r["store"] == "file:CARDDAT")
    rfu = next(o for o in res["operations"] if o["program"] == "prog:COCRDUPC" and o["kind"] == "read")
    assert [q["name"] for q in rfu["request"]][:2] == ["acctsid", "cardsid"]


# --------------------------------------------------------------------------- slice 3: transactions, bill payment

def ops_of(docs, program):
    return [(r, o) for r in docs["resources.json"]["resources"] for o in r["operations"] if o["program"] == program]


def test_an_allocated_key_is_a_create_not_a_list(carddemo):
    """D1: COTRN02C and COBIL00C move HIGH-VALUES into TRAN-ID, STARTBR and READPREV TRANSACT by it, ENDBR, add 1 to
    the id read (through WS-TRAN-ID-N / WS-TRAN-ID-NUM, moved from and back to TRAN-ID) and WRITE by it: the key is
    allocated. The add is a create with key_from allocated (the browse, the MOVE, the ADD and the WRITE its evidence),
    no list is drafted for the browse and no question asks about one; the request has no key field. The bill payment
    writes TRANSACT beside its own store, so it drafts nothing on TRANSACT. Every other create's key is typed."""
    ex = discover.Export(CARDDEMO / "model")
    for prog, ev in (("prog:COTRN02C", ["ev:c63b06db1819", "ev:3286d97c745e", "ev:8cdc7096503f", "ev:b12a0801f43a"]),
                     ("prog:COBIL00C", ["ev:6f3b859c80c4", "ev:09df12b6a68f", "ev:647f714323d2", "ev:675aaf807242"])):
        got = discover.Program(ex, prog).allocated_keys()
        assert list(got) == [("file:TRANSACT", "cpy:CVTRA05Y#TRAN-ID")], prog
        assert set(ev) <= set(got[("file:TRANSACT", "cpy:CVTRA05Y#TRAN-ID")])
    add = ops_of(carddemo, "prog:COTRN02C")
    assert [(r["store"], o["kind"], o.get("key_from")) for r, o in add] == [("file:TRANSACT", "create", "allocated")]
    r, o = add[0]
    assert r["key"] == "cpy:CVTRA05Y#TRAN-ID" and all(q["field"] != r["key"] for q in o["request"])
    assert {"ev:c63b06db1819", "ev:3286d97c745e", "ev:b12a0801f43a"} <= set(o["evidence"])
    assert o["decided_by"] == "discovery"
    assert [r["store"] for r, _ in ops_of(carddemo, "prog:COBIL00C")] == ["file:ACCTDAT", "file:ACCTDAT"]
    ids = {q["id"] for q in carddemo["decisions.json"]["questions"]}
    assert not any(i.startswith("kind_transact") for i in ids)
    users = next(r for r in carddemo["resources.json"]["resources"] if r["store"] == "file:USRSEC")
    assert [o.get("key_from") for o in users["operations"] if o["kind"] == "create"] == ["request"]
    assert all("key_from" not in o for r in carddemo["resources.json"]["resources"] for o in r["operations"]
               if o["kind"] != "create")
    # the list program's browse is a list (its own READNEXT, typed start key): not an allocation
    assert discover.Program(ex, "prog:COTRN00C").allocated_keys() == {}
    assert [(o["kind"], o.get("key_from")) for _, o in ops_of(carddemo, "prog:COTRN00C")] == [("list", None)]


def test_reads_before_an_add_do_not_split_the_form(carddemo):
    """COTRN02C reads the cross-reference (CCXREF by card, CXACAIX by account) before it adds to TRANSACT, and only
    reads it: the request is about the store it writes, so TRANSACT is its own store and the cross-reference reads are
    the create's stores[]. One form, no split question, no resource on CCXREF (a table, with the CXACAIX path)."""
    forms = [f["name"] for f in carddemo["screens.json"]["forms"] if "prog:COTRN02C" in f["programs"]]
    assert forms == ["cotrn02c"]
    ids = {q["id"] for q in carddemo["decisions.json"]["questions"]}
    assert "split_cotrn02c_forms" not in ids and "name_resource_ccxref" not in ids
    assert "file:CCXREF" not in {r["store"] for r in carddemo["resources.json"]["resources"]}
    assert "file:CCXREF" in {e["store"] for e in carddemo["entities.json"]["entities"]}
    (_, o), = ops_of(carddemo, "prog:COTRN02C")
    assert {(s["store"], s["access"]) for s in o["stores"]} == {
        ("file:CCXREF", "read"), ("file:CXACAIX", "read"), ("file:TRANSACT", "read"), ("file:TRANSACT", "write")}
    # the bill payment rewrites its account: the WRITE beside it does not make TRANSACT its own store
    assert {r["store"] for r, _ in ops_of(carddemo, "prog:COBIL00C")} == {"file:ACCTDAT"}


def test_a_typed_confirmation_is_found_and_is_no_input(carddemo):
    """D2 (discovery's part): COTRN02C tests CONFIRMI with EVALUATE ... WHEN 'Y' WHEN 'y' PERFORM ADD-TRANSACTION
    (which WRITEs); COBIL00C's WHEN 'Y' WHEN 'y' SETs CONF-PAY-YES, which IF CONF-PAY-YES tests before PERFORMing the
    WRITE and the REWRITE. Neither moves CONFIRMI anywhere. CONFIRM is the typed confirmation: no request field, no
    form field (the client confirms; the writing exchange types Y). Programs without one have none."""
    ex = discover.Export(CARDDEMO / "model")
    for prog, sid in (("prog:COTRN02C", "screen:COTRN02.COTRN2A"), ("prog:COBIL00C", "screen:COBIL00.COBIL0A")):
        tc = discover.Program(ex, prog).typed_confirm()
        assert (tc["map_field"], tc["screen"], tc["values"], tc["literal"]) == ("CONFIRM", sid, ["Y", "y"], "Y")
        assert tc["evidence"] and tc["lines"]["from"] <= tc["lines"]["to"]
        assert all(q["name"] != "confirm" for _, o in ops_of(carddemo, prog) for q in o["request"])
        form = next(f for f in carddemo["screens.json"]["forms"] if prog in f["programs"])
        assert "confirm" not in {f["name"] for f in form["fields"]}
        assert not any(r["field"] == "confirm" for r in form["rules"])
        assert all(set(tc["evidence"]) <= set(o["evidence"]) for _, o in ops_of(carddemo, prog))
    for prog in ("prog:COUSR01C", "prog:COUSR02C", "prog:COACTUPC", "prog:COCRDUPC", "prog:COTRN00C"):
        assert discover.Program(ex, prog).typed_confirm() is None, prog


def test_an_update_that_also_writes_another_store_is_a_proposed_action(carddemo):
    """COBIL00C reads ACCTDAT for update, REWRITEs it and in the same request WRITEs a TRANSACT record: an action (a
    payment), proposed with a kind question; its read of the account stays a read. A program running an action keeps
    its own form: the accounts grouping asks about the view and the update only."""
    ops = {o["kind"]: o for _, o in ops_of(carddemo, "prog:COBIL00C")}
    assert set(ops) == {"action", "read"}
    assert ops["action"]["decided_by"] == "discovery-proposal" and ops["read"]["decided_by"] == "discovery"
    q = question(carddemo, "kind_acctdat_action")
    assert q["proposal"] == "action" and "file:TRANSACT" in q["question"]
    assert question(carddemo, "merge_acctdat_forms")["proposal"] == {"programs": ["prog:COACTUPC", "prog:COACTVWC"]}
    assert [f["name"] for f in carddemo["screens.json"]["forms"] if "prog:COBIL00C" in f["programs"]] == ["cobil00c"]


def test_two_maps_do_not_promote_each_others_fields(tmp_path):
    """Slice-2 follow-up (d): a field a program unprotects on one map is that map's: a second map of the program with
    a protected field of the same name keeps it protected (the program MOVEs the attribute and reads the input of the
    first map's symbolic fields only)."""
    import copy
    ex = discover.Export(CARDDEMO / "model")
    prog = "prog:COCRDUPC"
    first = "screen:COCRDUP.CCRDUPA"
    # a second map of the program, no other program's: the card view's map (its own symbolic fields, an ACCTSID among
    # them) under another name, its ACCTSID protected
    other = "screen:COCRDSL.TWOMAPS"
    ex.screens[other] = copy.deepcopy(ex.screens["screen:COCRDSL.CCRDSLA"])
    for f in ex.screens[other]["fields"]:
        if f.get("name") == "ACCTSID":
            f["input"] = False
    ex.units[prog] = copy.deepcopy(ex.units[prog])
    ex.units[prog]["screens"].append({"screen": other, "layout": "map"})
    p = discover.Program(ex, prog)
    assert p.map_screens == [first, other]
    assert sorted(p.unprotected()) == [(first, "ACCTSID")]
    d = discover.Discovery(ex, discover.Project(CARDDEMO / "project"))
    acct = {sid: next(f for f in ex.screens[sid]["fields"] if f.get("name") == "ACCTSID") for sid in (first, other)}
    assert acct[first]["input"] is True and acct[first]["_typable"]
    assert acct[other]["input"] is False and "_typable" not in acct[other]
    assert d.progs[prog].unprotected() == p.unprotected()


def test_commarea_read_and_return_disagree_is_a_question():
    """Slice-2 follow-up (c): a program that reads its COMMAREA in pieces (MOVE DFHCOMMAREA(start:length) TO two
    items) but returns an item built otherwise (here: the MOVE of its own area into the returned item is taken away)
    gets no commareas[] entry and the question commarea_<program>, citing the program, its pieces and the routines;
    the fixture's programs, which agree, get none."""
    ex = discover.Export(CARDDEMO / "model")
    d = discover.Discovery(ex, discover.Project(CARDDEMO / "project"))
    prog = d.progs["prog:COACTUPC"]
    pieces = prog.commarea_pieces()
    assert [x.split("#")[1] for x in pieces] == ["CARDDEMO-COMMAREA", "WS-THIS-PROGCOMMAREA"]
    assert prog.commarea_layout() is not None
    prog.scan.slices = [s for s in prog.scan.slices if s[1][0] != pieces[1]]   # the return no longer holds it
    assert prog.commarea_layout() is None
    d.run()
    docs = d.documents()
    assert "prog:COACTUPC" not in {c["program"] for c in docs["resources.json"]["commareas"]}
    qs = [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("commarea_")]
    assert [q["id"] for q in qs] == ["commarea_coactupc"]
    q = qs[0]
    assert (q["kind"], q["document"], q["path"]) == ("other", "resources.json", "")
    assert set(q["model_ids"]) == {"prog:COACTUPC", *pieces} and q["evidence"]
    assert q["proposal"] == {"commarea": None, "program": "prog:COACTUPC"}
    d2 = discover.Discovery(ex, discover.Project(CARDDEMO / "project"))
    d2.run()
    assert not [q for q in d2.documents()["decisions.json"]["questions"] if q["id"].startswith("commarea_")]


# --------------------------------------------------------------------------- fix round 1: synthetic counter-examples

class SourceProgram(discover.Program):
    """A Program read from a few lines of COBOL written here (no model export): its data names resolve to ids
    `x#<NAME>`, its paragraphs are the routines (their PERFORMs the routine calls, `file` the paragraphs that WRITE),
    and `inputs` are the map inputs {map field: symbolic input id}."""

    def __init__(self, text, inputs, writes):
        import cobol_scan
        self.id, self.name = "prog:SYNTH", "SYNTH"
        lines = [(n, line) for n, line in enumerate(text.splitlines(), start=1)]
        toks = cobol_scan.tokens(lines)
        self.special = None
        self.scan = cobol_scan.Scan(toks, lambda name, quals: f"x#{name}")
        routines, cur = [], None
        for n, line in lines:
            m = re.match(r"^([A-Z0-9-]+)\.$", line.strip())
            if m:
                cur = {"id": f"prog:SYNTH#{m.group(1)}", "lines": [n, n], "calls": [], "commands": [],
                       "evidence": ["ev:000000000001"]}
                routines.append(cur)
                if m.group(1) in writes:
                    cur["commands"].append({"command": "WRITE", "target": "file:SYNTH"})
            elif cur:
                cur["lines"][1] = n
                p = re.search(r"PERFORM ([A-Z0-9-]+)", line)
                if p:
                    cur["calls"].append({"target": f"prog:SYNTH#{p.group(1)}", "line": n})
        self.u = {"routines": routines}
        self.commands = []
        self.into, self.lits, self.strings = {}, {}, {}
        for line, src, targets in self.scan.moves:
            for t in targets:
                if src[0] == "id" and src[1]:
                    self.into.setdefault(t, []).append(src[1])
        self._inputs = {name: ("screen:SYNTH.MAP", fid) for name, fid in inputs.items()}

    def screen_inputs(self):
        return self._inputs


CONFIRMING = """
MAIN.
    EVALUATE CONFI
        WHEN 'Y'
        WHEN 'y'
            PERFORM ADD-REC
        WHEN SPACES
        WHEN LOW-VALUES
            MOVE 'Confirm to add' TO MSG
        WHEN OTHER
            MOVE 'Y or N' TO MSG
    END-EVALUATE.
ADD-REC.
    MOVE 1 TO REC.
"""
ACTION_CODE = """
MAIN.
    EVALUATE FUNCI
        WHEN 'D'
            PERFORM DELETE-REC
        WHEN 'I'
            PERFORM SHOW-REC
        WHEN OTHER
            MOVE 'Bad function' TO MSG
    END-EVALUATE.
DELETE-REC.
    MOVE 1 TO REC.
SHOW-REC.
    MOVE REC TO OUT.
"""


def test_an_action_code_field_is_no_typed_confirmation():
    """Fix round 1 (Important 1): a function code tested only against literals, with one writing branch, is no typed
    confirmation: a confirmation also has a branch for the blank input that writes nothing (the program asks for it).
    The same shape with that blank branch is one."""
    yes = SourceProgram(CONFIRMING, {"CONF": "x#CONFI"}, {"ADD-REC"}).typed_confirm()
    assert (yes["map_field"], yes["values"], yes["literal"]) == ("CONF", ["Y", "y"], "Y")
    assert SourceProgram(ACTION_CODE, {"FUNC": "x#FUNCI"}, {"DELETE-REC"}).typed_confirm() is None
    # a blank branch that itself writes is no prompt either
    writing_blank = CONFIRMING.replace("MOVE 'Confirm to add' TO MSG", "PERFORM ADD-REC")
    assert SourceProgram(writing_blank, {"CONF": "x#CONFI"}, {"ADD-REC"}).typed_confirm() is None


class _Stub:
    """The parts of Export that Discovery._primary reads, for two stores written here."""
    fields = {}

    def all_fields(self, record):
        return {f"{record}#{n}" for n in ("KEY", "DATA", "USER")}


class _Inputs:
    def __init__(self, flows):
        self.flows = flows

    def screen_inputs(self):
        return {name: ("screen:SYNTH.MAP", fid) for name, fid in [("IN", "in:typed")]}

    def reaches(self, fid):
        return {fid} | self.flows


def _primary(flows, writes_fed=True):
    d = object.__new__(discover.Discovery)
    d.ex, d.path_base = _Stub(), {}
    d.progs = {"prog:SYNTH": _Inputs(flows)}
    read = {"store": "file:MASTER", "record": "rec:MASTER", "command": {"command": "READ"}, "unit": "prog:SYNTH",
            "key": "rec:MASTER#KEY", "area": None}
    write = {"store": "file:AUDIT", "record": "rec:AUDIT", "command": {"command": "WRITE"}, "unit": "prog:SYNTH",
             "key": "rec:AUDIT#KEY", "area": None}
    return d, d._primary("prog:SYNTH", [read, write])


def test_an_inquiry_that_writes_an_audit_record_keeps_its_master_read():
    """Fix round 1 (Important 2): an inquiry reads a master record by the key typed and WRITEs an audit record. The
    typed key names the master: the request stays about it, and since the write rule would name the audit store,
    that choice is a question (own_store_<program>). An add that only looks the typed value up elsewhere (no
    typed-key read beside) and fills the written record from its inputs stays about the store it writes; one whose
    inputs fill nothing of the written record is not (no rule picks it)."""
    # the typed value reaches the master key and an audit field
    d, own = _primary({"rec:MASTER#KEY", "rec:AUDIT#DATA"})
    assert own == "file:MASTER"
    assert [(u, k, w) for u, k, w, _ in d.own_store_asks] == [("prog:SYNTH", "file:MASTER", "file:AUDIT")]
    # it reaches only the master key: the audit record is not filled from the inputs, no conflict, no question
    d, own = _primary({"rec:MASTER#KEY"})
    assert own == "file:MASTER" and not getattr(d, "own_store_asks", [])
    # no typed key on the master (looked up by stored data), the inputs fill the written record: the written store
    d, own = _primary({"rec:AUDIT#DATA"})
    assert own == "file:AUDIT" and not getattr(d, "own_store_asks", [])
    # neither: no own store (each store a resource)
    d, own = _primary(set())
    assert own is None


# ------------------------------------------------------------------------------------------- job submission (D4)

def _jobs_resource(docs):
    return next(r for r in docs["resources.json"]["resources"] if r["store"].startswith("queue:"))


def test_writeq_td_to_the_internal_reader_is_a_submission(carddemo):
    """D4: CORPT00C's only store command is WRITEQ TD QUEUE('JOBS') (CORPT00C.cbl 515-523), and the model defines
    JOBS as an extrapartition queue (CSD TYPE(EXTRA) DDNAME(INREADER)); no JCL member of the model writes that DD
    SYSOUT=(class,INTRDR), but the template CORPT00C writes there starts with a JOB statement, so the queue is the
    internal reader by a question (proposed yes, the JOB line as evidence). Its request is the
    action `submit` on a `jobs` resource whose store is the queue (no key: a submission is never read back by key);
    jobs[] records the template (the program's JOB-DATA lines, which JOB-LINES redefines), the procedures the template
    calls with the model's statements, the steps and the datasets. CONFIRM is the typed confirmation (D2: blank asks,
    Y/y goes on to the submission, the other answers end the task): no request field."""
    R = carddemo["resources.json"]
    jobs = _jobs_resource(carddemo)
    assert (jobs["name"], jobs["store"], jobs["record"], jobs["key"]) == \
        ("jobs", "queue:JOBS", "prog:CORPT00C#JCL-RECORD", None)
    (op,) = jobs["operations"]
    assert (op["name"], op["kind"], op["program"], op["job"]) == ("submit", "action", "prog:CORPT00C", "corpt00c")
    assert [q["name"] for q in op["request"]] == ["monthly", "yearly", "custom", "sdtmm", "sdtdd", "sdtyyyy",
                                                  "edtmm", "edtdd", "edtyyyy"]
    assert op["stores"] == []
    (job,) = R["jobs"]
    assert (job["name"], job["queue"]) == ("corpt00c", "JOBS")
    assert {"prog:CORPT00C", "queue:JOBS", "proc:TRANREPT", "proc:REPROC"} <= set(job["model_ids"])
    assert "prog:CORPT00C#JOB-DATA-1" in job["template"]["model_ids"] and job["template"]["evidence"]
    model = json.loads((CARDDEMO / "model" / "model.json").read_text())["definitions"]["proc"]
    assert [p["name"] for p in job["procs"]] == ["TRANREPT", "REPROC"]
    for p in job["procs"]:
        assert p["statements"] == model[p["name"]]["statements"] and p["evidence"] == model[p["name"]]["evidence"]
    assert [(s["name"], s["run"]) for s in job["steps"]] == [
        ("STEP10.STEP01R.PRC001", "utility:repro"), ("STEP10.STEP05R", "utility:sort"),
        ("STEP10.STEP10R", "program:CBTRN03C")]
    tc = discover.Program(discover.Export(CARDDEMO / "model"), "prog:CORPT00C").typed_confirm()
    assert (tc["map_field"], tc["values"], tc["literal"]) == ("CONFIRM", ["Y", "y"], "Y")
    f = form(carddemo, "corpt00c")
    assert f["resource"] == "jobs" and f["entries"] == [{"name": "submit", "kind": "action",
                                                          "operation": "jobs.submit"}]
    assert "confirm" not in {x["name"] for x in f["fields"]}
    q = question(carddemo, "internal_reader_jobs")
    assert (q["kind"], q["document"], q["path"]) == ("other", "resources.json", "/jobs/0/queue")
    assert q["proposal"] == {"queue": "JOBS", "internal_reader": True}
    assert "JOB statement" in q["question"] and "DD INREADER" in q["question"] and q["evidence"]
    assert {"prog:CORPT00C", "queue:JOBS"} <= set(q["model_ids"])
    # IDCAMS's commands are in a SYSIN data set the model does not hold: REPRO is proposed, with a question
    q = question(carddemo, "job_corpt00c_step_1")
    assert (q["path"], q["proposal"]) == ("/jobs/0/steps/0/run", "utility:repro")
    assert "AWS.M2.CARDDEMO.CNTL(REPROCT)" in q["question"]
    assert not [x for x in carddemo["decisions.json"]["questions"] if x["id"].startswith("job_corpt00c_step_")
                and x["id"] != "job_corpt00c_step_1"]


def _queue_model(tmp_path, edit):
    import shutil
    m = tmp_path / "model"
    shutil.copytree(CARDDEMO / "model", m)
    mj = json.loads((m / "model.json").read_text())
    edit(mj["definitions"])
    (m / "model.json").write_text(json.dumps(mj))
    return m


def test_a_queue_that_is_not_extrapartition_is_no_submission(tmp_path, capsys):
    """The same program writing to an intrapartition queue submits nothing: no jobs, no operation (the form stays a
    form with no resource)."""
    m = _queue_model(tmp_path, lambda d: d["queue"]["JOBS"]["attributes"].update(dest_type="intrapartition"))
    code, out, docs = run(CARDDEMO, tmp_path, capsys, model=m, batch=BATCH)
    assert code == 0, out
    assert not docs["resources.json"].get("jobs")
    assert not any(r["store"].startswith("queue:") for r in docs["resources.json"]["resources"])
    assert form(docs, "corpt00c")["resource"] is None
    assert not [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("internal_reader_")]


def test_the_internal_reader_is_known_by_its_dd_or_asked_never_by_a_dd_name(tmp_path, capsys):
    """No DD name is the internal reader's by itself: whatever the queue's DD is called, a job written to it is a
    submission with the question; a DD a JCL member of the model writes SYSOUT=(class,INTRDR) is the internal reader
    with no question."""
    m = _queue_model(tmp_path / "a", lambda d: d["queue"]["JOBS"]["attributes"].update(ddname="ANYDD"))
    code, out, docs = run(CARDDEMO, tmp_path / "a", capsys, model=m, batch=BATCH)
    assert code == 0, out
    assert [j["queue"] for j in docs["resources.json"]["jobs"]] == ["JOBS"]
    assert "DD ANYDD" in question(docs, "internal_reader_jobs")["question"]

    def intrdr(d):
        d["queue"]["JOBS"]["attributes"]["ddname"] = "ANYDD"
        job = next(iter(d["job"].values()))
        job["statements"].append({"kind": "dd", "name": "ANYDD", "operands": {"SYSOUT": "(A,INTRDR)"},
                                  "positional": [], "line": 99, "end_line": 99})
    m = _queue_model(tmp_path / "b", intrdr)
    code, out, docs = run(CARDDEMO, tmp_path / "b", capsys, model=m, batch=BATCH)
    assert code == 0, out
    assert [j["queue"] for j in docs["resources.json"]["jobs"]] == ["JOBS"]
    assert not [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("internal_reader_")]


def test_a_job_step_program_not_converted_is_refused_with_a_question(tmp_path, capsys):
    """P1: a step program that is neither in the converted batch project's PROGRAMS nor a utility of the runner's
    subset (IDCAMS REPRO, DFSORT) is drafted refused, with a question. Without --batch-project, every program step
    is refused; with a batch project that does not list it, the same."""
    for batch in (None, tmp_path / "other-batch"):
        if batch:
            batch.mkdir()
            (batch / "batch.py").write_text("PROGRAMS = ['CBACT01C']\n")
        code, out, docs = run(CARDDEMO, tmp_path / (batch.name if batch else "none"), capsys, batch=batch)
        assert code == 0, out
        (job,) = docs["resources.json"]["jobs"]
        step = job["steps"][2]
        assert step["name"] == "STEP10.STEP10R"
        assert step["run"].startswith("refused:") and "CBTRN03C" in step["run"]
        q = question(docs, "job_corpt00c_step_3")
        assert q["path"] == "/jobs/0/steps/2/run" and q["proposal"] == step["run"]
        assert "CBTRN03C" in q["question"] and q["evidence"]
        # the utilities stay what they are
        assert [s["run"] for s in job["steps"][:2]] == ["utility:repro", "utility:sort"]


def test_the_batch_project_is_read_as_text(tmp_path):
    """--batch-project reads PROGRAMS from batch.py without importing it."""
    assert discover.BatchProject(BATCH).programs == {"CBTRN03C"}
    (tmp_path / "batch.py").write_text("import nothing_here\nPROGRAMS: list = ['A1', 'B2']\n")
    assert discover.BatchProject(tmp_path).programs == {"A1", "B2"}
    with pytest.raises(discover.InputError):
        discover.BatchProject(tmp_path / "missing")


def test_dataset_bound_to_a_store_by_its_file_definition(carddemo):
    """D4: a DD whose data set name is the dataset of a store's file definition (and the store has a table) reads that
    store's table (TRANSACT's KSDS -> store file:TRANSACT; the card cross-reference's -> file:CCXREF); any other
    data set lives in the catalog (TRANTYPE, TRANCATG: read by no online program, loaded by the data loader, D8; the
    generations the job makes, the IDCAMS control member). A relative generation binds its base; instream DDs
    (the template's DATEPARM and SYMNAMES overrides), SYSOUT, DUMMY and program libraries are no data sets."""
    (job,) = carddemo["resources.json"]["jobs"]
    got = {d["dsn"]: d["bind"] for d in job["datasets"]}
    assert got == {
        "AWS.M2.CARDDEMO.TRANSACT.VSAM.KSDS": "store:file:TRANSACT",
        "AWS.M2.CARDDEMO.TRANSACT.BKUP": "catalog",
        "AWS.M2.CARDDEMO.CNTL(REPROCT)": "catalog",
        "AWS.M2.CARDDEMO.TRANSACT.DALY": "catalog",
        "AWS.M2.CARDDEMO.CARDXREF.VSAM.KSDS": "store:file:CCXREF",
        "AWS.M2.CARDDEMO.TRANTYPE.VSAM.KSDS": "catalog",
        "AWS.M2.CARDDEMO.TRANCATG.VSAM.KSDS": "catalog",
        "AWS.M2.CARDDEMO.TRANREPT": "catalog"}
    assert all(d["evidence"] for d in job["datasets"])
    assert not [q for q in carddemo["decisions.json"]["questions"] if q["id"].startswith("job_corpt00c_dataset")]


def test_a_dataset_of_a_store_with_no_table_is_a_question(tmp_path, capsys):
    """A data set the online region defines as a file whose store has no table in the design (here: TRANTYPE's KSDS
    given a CSD file definition) is not silently a catalog data set: a question, proposing the catalog."""
    import shutil
    m = tmp_path / "model"
    shutil.copytree(CARDDEMO / "model", m)
    mj = json.loads((m / "model.json").read_text())
    mj["definitions"]["file"]["TRANTYPE"] = {"attributes": {"dataset": "AWS.M2.CARDDEMO.TRANTYPE.VSAM.KSDS"},
                                             "recoverable": False,
                                             "evidence": mj["definitions"]["file"]["TRANSACT"]["evidence"]}
    (m / "model.json").write_text(json.dumps(mj))
    code, out, docs = run(CARDDEMO, tmp_path, capsys, model=m, batch=BATCH)
    assert code == 0, out
    (job,) = docs["resources.json"]["jobs"]
    k = next(i for i, d in enumerate(job["datasets"]) if d["dsn"] == "AWS.M2.CARDDEMO.TRANTYPE.VSAM.KSDS")
    assert job["datasets"][k]["bind"] == "catalog"
    q = next(q for q in docs["decisions.json"]["questions"] if q["path"] == f"/jobs/0/datasets/{k}/bind")
    assert q["proposal"] == "catalog" and "file:TRANTYPE" in q["question"]


# ------------------------------------------------------------------------------------------- D3

def test_confirm_text_with_a_value_chosen_by_the_filled_input(carddemo):
    """D3: CORPT00C STRINGs WS-REPORT-NAME into its confirm prompt and its success text; it MOVEs 'Monthly',
    'Yearly' or 'Custom' there in the WHEN of an EVALUATE TRUE that tests MONTHLYI / YEARLYI / CUSTOMI NOT = SPACES
    AND LOW-VALUES. The messages carry conditional message_values: the first case whose input is filled gives the
    literal (the client's confirm dialog shows the program's own words)."""
    msgs = {m["text"]: m for m in carddemo["resources.json"]["messages"] if m["program"] == "prog:CORPT00C"}
    for text in ("Please confirm to print the {WS-REPORT-NAME} report...",
                 "{WS-REPORT-NAME} report submitted for printing ..."):
        (v,) = msgs[text]["message_values"]
        assert v["placeholder"] == "WS-REPORT-NAME" and v["model_ids"] and v["evidence"]
        assert [(c["when"], c["literal"]) for c in v["cases"]] == [
            ({"field": "MONTHLY", "test": "filled"}, "Monthly"),
            ({"field": "YEARLY", "test": "filled"}, "Yearly"),
            ({"field": "CUSTOM", "test": "filled"}, "Custom")]
        assert all(c["evidence"] for c in v["cases"])
    # a placeholder no literal reaches (the typed value) has none; programs without a typed confirmation none at all
    assert "message_values" not in msgs['"{CONFIRMI}" is not a valid value to confirm...']
    assert not any("message_values" in m for m in carddemo["resources.json"]["messages"]
                   if m["program"] != "prog:CORPT00C")


def _corpt00c_variant(tmp, old, new):
    import shutil
    m = tmp / "model"
    shutil.copytree(CARDDEMO / "model", m)
    f = m / "items" / "item_prog_CORPT00C.json"
    text = f.read_text()
    assert old in text
    f.write_text(text.replace(old, new))
    return m


def test_exclusive_literals_not_on_one_input_are_a_question(tmp_path, capsys):
    """D3: when a literal's branch does not test one input field (here YEARLY's WHEN also tests MONTHLY), the value
    cannot be chosen from what was typed: no message_values, a question per message (proposal: no client text, the
    message comes back as the program shows it), never a silent refusal."""
    m = _corpt00c_variant(tmp_path, "WHEN YEARLYI OF CORPT0AI NOT = SPACES AND LOW-VALUES",
                          "WHEN YEARLYI OF CORPT0AI NOT = SPACES AND MONTHLYI OF CORPT0AI = 'X'")
    code, out, docs = run(CARDDEMO, tmp_path, capsys, model=m, batch=BATCH)
    assert code == 0, out
    msgs = docs["resources.json"]["messages"]
    i = next(k for k, x in enumerate(msgs) if x["text"] == "Please confirm to print the {WS-REPORT-NAME} report...")
    assert "message_values" not in msgs[i]
    q = next(q for q in docs["decisions.json"]["questions"] if q["path"] == f"/messages/{i}" and q["kind"] == "other")
    assert q["proposal"] == {"placeholder": "WS-REPORT-NAME", "literals": ["Monthly", "Yearly", "Custom"],
                             "cases": None}
    assert "WS-REPORT-NAME" in q["question"] and q["evidence"]


FALLS_THROUGH = """
MAIN.
    IF CONFI = SPACES OR LOW-VALUES
        MOVE 'Please confirm' TO MSG
        PERFORM SEND-SCREEN
    END-IF
    EVALUATE TRUE
        WHEN CONFI = 'Y' OR 'y'
            CONTINUE
        WHEN CONFI = 'N'
            MOVE 'Cancelled' TO MSG
            PERFORM SEND-SCREEN
        WHEN OTHER
            MOVE 'Y or N' TO MSG
            PERFORM SEND-SCREEN
    END-EVALUATE
    PERFORM ADD-REC.
ADD-REC.
    MOVE 1 TO REC.
SEND-SCREEN.
    MOVE MSG TO OUT
    GO TO END-TASK.
END-TASK.
    MOVE 1 TO DONE.
"""


def _ending(text, writes):
    """A SourceProgram whose END-TASK paragraph RETURNs (a CICS RETURN on its line) and whose GO TOs are calls."""
    p = SourceProgram(text, {"CONF": "x#CONFI"}, writes)
    lines = text.splitlines()
    for r in p.u["routines"]:
        if r["id"].endswith("#END-TASK"):
            r["commands"].append({"command": "RETURN", "line": r["lines"][0] + 1})
        for n in range(r["lines"][0], r["lines"][1] + 1):
            m = re.search(r"GO TO ([A-Z0-9-]+)", lines[n - 1])
            if m:
                r["calls"].append({"target": f"prog:SYNTH#{m.group(1)}", "line": n})
    return p


def test_a_confirmation_that_falls_through_to_the_write_is_typed():
    """D2, the second shape (CORPT00C's): an IF asks when the input is blank; a WHEN of an EVALUATE TRUE accepts Y
    with CONTINUE while every other WHEN sends the screen and ends the task (GO TO a paragraph that RETURNs); the
    write follows the EVALUATE. It is a typed confirmation. When another WHEN does not end the task (it could fall
    through to the write too), it is none."""
    yes = _ending(FALLS_THROUGH, {"ADD-REC"}).typed_confirm()
    assert (yes["map_field"], yes["values"], yes["literal"]) == ("CONF", ["Y", "y"], "Y")
    open_branch = FALLS_THROUGH.replace("            MOVE 'Cancelled' TO MSG\n            PERFORM SEND-SCREEN\n",
                                        "            MOVE 'Cancelled' TO MSG\n")
    assert _ending(open_branch, {"ADD-REC"}).typed_confirm() is None
    no_blank_test = FALLS_THROUGH.replace("IF CONFI = SPACES OR LOW-VALUES", "IF MSG = SPACES")
    assert _ending(no_blank_test, {"ADD-REC"}).typed_confirm() is None


def _named(text):
    """A SourceProgram over `text` with inputs A and B (and SEL), whose literal MOVEs are its lits (as Program reads
    them from the model)."""
    p = SourceProgram(text, {"A": "x#AI", "B": "x#BI", "SEL": "x#SELI"}, set())
    for line, src, targets in p.scan.moves:
        for t in targets:
            if src[0] == "lit":
                p.lits.setdefault(t, []).append((src[1], line, True))
    return p


SEPARATE_IFS = """
MAIN.
    IF AI NOT = SPACES
        MOVE 'Alpha' TO NAME
    END-IF
    IF BI NOT = SPACES
        MOVE 'Beta' TO NAME
    END-IF.
"""
ELSE_IF_CHAIN = """
MAIN.
    IF AI NOT = SPACES AND LOW-VALUES
        MOVE 'Alpha' TO NAME
    ELSE
        IF BI NOT = SPACES
            MOVE 'Beta' TO NAME
        END-IF
    END-IF.
"""
EVALUATE_INPUT = """
MAIN.
    EVALUATE SELI
        WHEN 'M'
            MOVE 'Monthly' TO NAME
        WHEN 'Y'
            MOVE 'Yearly' TO NAME
    END-EVALUATE.
"""


def test_literals_of_separate_ifs_are_no_cases():
    """Fix round 1 (Important 1): the first case that holds gives the literal, as an EVALUATE takes its first true
    WHEN and an IF / ELSE IF chain its first true IF. Two separate IFs leave the last true one's MOVE (both typed:
    Beta), so they give no cases (the question); the chain and an EVALUATE on the input (equals) do."""
    lc = _named(SEPARATE_IFS).literal_cases("x#NAME")
    assert lc["literals"] == ["Alpha", "Beta"] and lc["cases"] is None
    chain = _named(ELSE_IF_CHAIN).literal_cases("x#NAME")["cases"]
    assert [(c["when"], c["literal"]) for c in chain] == [({"field": "A", "test": "filled"}, "Alpha"),
                                                         ({"field": "B", "test": "filled"}, "Beta")]
    equals = _named(EVALUATE_INPUT).literal_cases("x#NAME")["cases"]
    assert [(c["when"], c["literal"]) for c in equals] == [
        ({"field": "SEL", "test": "equals", "value": "M"}, "Monthly"),
        ({"field": "SEL", "test": "equals", "value": "Y"}, "Yearly")]


GUARDED = """
MAIN.
    EVALUATE TRUE
        WHEN AI NOT = SPACES AND LOW-VALUES
            MOVE 'Alpha' TO NAME
        WHEN BI NOT = SPACES
            EVALUATE TRUE
                WHEN SELI = SPACES OR LOW-VALUES
                    MOVE 'Sel empty' TO MSG
                WHEN SELI = SPACES
                    MOVE 'Never' TO MSG
            END-EVALUATE
            IF SELI > 'X'
                MOVE 'Too big' TO MSG
            END-IF
        WHEN OTHER
            MOVE 'Pick one' TO MSG
    END-EVALUATE.
OTHERS.
    IF AI = 'K'
        CONTINUE
    ELSE
        MOVE 'Not K' TO MSG
    END-IF
    EVALUATE SELI
        WHEN 'A'
            MOVE 'Is A' TO MSG
        WHEN OTHER
            MOVE 'Not A' TO MSG
    END-EVALUATE
    EVALUATE EIBAID
        WHEN DFHENTER
            IF AI = SPACES
                MOVE 'A empty' TO MSG
            END-IF
    END-EVALUATE
    IF AI NOT = SPACES OR BI NOT = SPACES
        MOVE 'Either' TO MSG
    END-IF.
"""


def _line_of(text, needle):
    return next(n for n, line in enumerate(text.splitlines(), start=1) if needle in line)


def test_guard_conditions_state_when_a_check_runs():
    """P14: a check standing under branches on other inputs runs under conditions a rule's `when` states (every one
    holds): an EVALUATE TRUE takes its first true WHEN (the WHENs before it negated: filled <-> blank), the check's
    own WHEN counts only through the WHENs before it, a WHEN OTHER is the negation of all; a branch on the key
    pressed is no input condition. A guard a `when` cannot state (an equality negated by an ELSE or a WHEN OTHER,
    an OR over inputs) gives None: the check stays custom."""
    p = SourceProgram(GUARDED, {"A": "x#AI", "B": "x#BI", "SEL": "x#SELI"}, set())
    at = lambda needle: p.guard_conditions(_line_of(GUARDED, needle))   # noqa: E731
    filled, blank = (lambda f: {"field": f, "test": "filled"}), (lambda f: {"field": f, "test": "blank"})
    assert at("WHEN SELI = SPACES OR") == [blank("A"), filled("B")]
    # the check's own WHEN: the WHENs before it count negated, unless they are checks of its chain
    first, second = [n for n, line in enumerate(GUARDED.splitlines(), start=1) if "WHEN SELI = SPACES" in line]
    assert p.guard_conditions(second) == [blank("A"), filled("B"), filled("SEL")]
    assert p.guard_conditions(second, chained={first}) == [blank("A"), filled("B")]
    # a WHEN OTHER's check runs when no WHEN before it held
    assert p.guard_conditions(_line_of(GUARDED, "WHEN OTHER")) == [blank("A"), blank("B")]
    # a statement inside a later WHEN: the WHENs before it negated, its own condition holding
    assert at("MOVE 'Never'") == [blank("A"), filled("B"), filled("SEL"), blank("SEL")]
    assert at("IF SELI > 'X'") == [blank("A"), filled("B")]
    assert at("MOVE 'Pick one'") == [blank("A"), blank("B")]
    assert at("MOVE 'Alpha'") == [filled("A")]
    assert at("IF AI = SPACES") == []                  # under the key pressed only: no input condition
    assert at("MOVE 'Is A'") == [{"field": "SEL", "test": "equals", "value": "A"}]
    assert at("MOVE 'Not K'") is None                  # NOT equal to a literal: no `when` states it
    assert at("MOVE 'Not A'") is None
    assert at("MOVE 'Either'") is None                 # OR over two inputs


NESTED_PROCS = {
    "OUTER": {"statements": [{"kind": "proc", "name": "OUTER", "operands": {}, "positional": [], "line": 1},
                             {"kind": "exec", "name": "IN", "operands": {"PROC": "INNER", "Q": "&HLQ"},
                              "positional": [], "line": 2}],
              "evidence": ["ev:000000000001"]},
    "INNER": {"statements": [{"kind": "proc", "name": "INNER", "operands": {"Q": "DEFAULT"}, "positional": [],
                              "line": 1},
                             {"kind": "exec", "name": "RUN", "operands": {"PGM": "PROG1"}, "positional": [], "line": 2},
                             {"kind": "dd", "name": "INPUT", "operands": {"DSN": "&Q..DATA", "DISP": "SHR"},
                              "positional": [], "line": 3}],
              "evidence": ["ev:000000000002"]}}


def test_symbols_pass_down_nested_procedures():
    """Fix round 1 (Important 2): a value an EXEC passes to a procedure is written in the caller's symbols: the
    job's HLQ=PROD reaches the inner procedure's Q through the outer one (PROD.DATA). Without HLQ the name keeps a
    symbol with no value: it is no data set name (why given: discovery asks), never the inner default or the text
    as written."""
    import jobs
    given = jobs.read_jcl(["//JOB1 JOB", "//S1 EXEC PROC=OUTER,HLQ=PROD"])
    ((dsn, _, why, _),) = jobs.datasets(jobs.expand(given, NESTED_PROCS))
    assert (dsn, why) == ("PROD.DATA", None)
    bare = jobs.read_jcl(["//JOB1 JOB", "//S1 EXEC PROC=OUTER"])
    ((dsn, _, why, _),) = jobs.datasets(jobs.expand(bare, NESTED_PROCS))
    assert why and "&Q" in why and dsn == "&Q..DATA"


GUARDED_BY_CALLER = """
MAIN.
    IF CI NOT = SPACES AND LOW-VALUES
        PERFORM CHECK-DATES
    END-IF
    PERFORM CHECK-OTHER.
CHECK-DATES.
    IF SELI = SPACES
        MOVE 'Sel empty' TO MSG
    END-IF.
CHECK-OTHER.
    IF BI = SPACES
        MOVE 'B empty' TO MSG
    END-IF.
TWICE.
    IF AI = SPACES
        MOVE 'A empty' TO MSG
    END-IF.
CALLER-ONE.
    IF CI NOT = SPACES
        PERFORM TWICE
    END-IF.
CALLER-TWO.
    PERFORM TWICE.
"""

SELECTOR_THEN_CHECK = """
MAIN.
    EVALUATE TRUE
        WHEN AI NOT = SPACES AND LOW-VALUES
            MOVE 'Alpha' TO NAME
        WHEN SELI = SPACES OR LOW-VALUES
            MOVE 'Sel empty' TO MSG
        WHEN BI = SPACES OR LOW-VALUES
            MOVE 'B empty' TO MSG
    END-EVALUATE.
"""


def test_guard_conditions_follow_the_performs_that_reach_a_check():
    """Fix round 1 (I1a): a check in a paragraph PERFORMed under a branch on another input runs only when that branch
    holds: the conditions of the PERFORM sites count; sites that disagree cannot be stated (None: custom)."""
    p = SourceProgram(GUARDED_BY_CALLER, {"A": "x#AI", "B": "x#BI", "C": "x#CI", "SEL": "x#SELI"}, set())
    assert p.guard_conditions(_line_of(GUARDED_BY_CALLER, "IF SELI = SPACES")) == [{"field": "C", "test": "filled"}]
    assert p.guard_conditions(_line_of(GUARDED_BY_CALLER, "IF BI = SPACES")) == []
    assert p.guard_conditions(_line_of(GUARDED_BY_CALLER, "IF AI = SPACES")) is None      # one site guarded, one not


def test_guard_conditions_negate_earlier_whens_that_are_no_checks():
    """Fix round 1 (I1b): the WHENs before the check's own WHEN are negated (the program takes its first true WHEN),
    unless each is a check of the same first-failure chain (`chained`: the first lines of those checks)."""
    p = SourceProgram(SELECTOR_THEN_CHECK, {"A": "x#AI", "B": "x#BI", "SEL": "x#SELI"}, set())
    sel = _line_of(SELECTOR_THEN_CHECK, "WHEN SELI")
    b = _line_of(SELECTOR_THEN_CHECK, "WHEN BI")
    assert p.guard_conditions(sel) == [{"field": "A", "test": "blank"}]
    assert p.guard_conditions(b) == [{"field": "A", "test": "blank"}, {"field": "SEL", "test": "filled"}]
    # the SEL check is a rule of the chain: only the selector before it counts
    assert p.guard_conditions(b, chained={sel}) == [{"field": "A", "test": "blank"}]


NEVER_BLANK = """
MAIN.
    EVALUATE TRUE
        WHEN AI = SPACES OR LOW-VALUES
            MOVE 'A empty' TO MSG
        WHEN PWI = SPACES OR LOW-VALUES
            MOVE 'PW empty' TO MSG
        WHEN BI = SPACES OR LOW-VALUES
            MOVE 'B empty' TO MSG
    END-EVALUATE.
    IF PWI = SPACES
        IF CI = SPACES
            MOVE 'C empty' TO MSG
        END-IF
    END-IF.
"""


def test_guard_conditions_know_an_input_the_program_never_gets_blank():
    """Fix round 2: an input the design never passes blank (e.g. an update's empty password sent as the store's
    placeholder) makes `filled` always hold (no condition) and `blank` never (the check never runs so: None)."""
    p = SourceProgram(NEVER_BLANK, {"A": "x#AI", "B": "x#BI", "C": "x#CI", "PW": "x#PWI"}, set())
    b = _line_of(NEVER_BLANK, "WHEN BI")
    a = _line_of(NEVER_BLANK, "WHEN AI")
    assert p.guard_conditions(b, chained={a}) == [{"field": "PW", "test": "filled"}]
    assert p.guard_conditions(b, chained={a}, filled={"PW"}) == []
    assert p.guard_conditions(_line_of(NEVER_BLANK, "IF CI = SPACES"), filled={"PW"}) is None
