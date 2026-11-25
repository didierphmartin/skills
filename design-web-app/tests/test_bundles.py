"""next.py / place.py: the judgment bundles and the placing of their answers.

Saved answers (tests/fixtures/answers/<app>/<n>_<program>.json) are what a translator wrote for each bundle of the
slice-1 programs, read from the COBOL source: CardDemo's sign-on, admin menu, regular users' menu and the four
user programs, and the
TXSeries app-list variant's ORDLIST. They are placed in their order (each bundle shows the drafts as the earlier
answers left them, and an answer names entries as its bundle shows them).
"""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
CARDDEMO, ORDERS_LIST = FIX / "carddemo", FIX / "orders-list"
ANSWERS = FIX / "answers"
sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import judgment  # noqa: E402
import next as next_script  # noqa: E402
import place as place_script  # noqa: E402
import validate  # noqa: E402


def answers(app):
    return sorted((ANSWERS / app).glob("*.json"), key=lambda f: int(f.name.split("_", 1)[0]))


def answer(app, program):
    f = next(f for f in answers(app) if f.stem.split("_", 1)[1] == program)
    return json.loads(f.read_text())


def discovered(app, tmp):
    design = tmp / "design"
    batch = app / "batch"            # the converted batch project a submitted job's steps run (CardDemo)
    assert discover.main(["--model", str(app / "model"), "--project", str(app / "project"),
                          "--design", str(design), *(["--batch-project", str(batch)] if batch.is_dir() else [])]) == 0
    return design


def place(app, design, ans, tmp, capsys):
    f = tmp / f"answer-{abs(hash(json.dumps(ans, sort_keys=True)))}.json"
    f.write_text(json.dumps(ans))
    capsys.readouterr()
    code = place_script.main(["--model", str(app / "model"), "--design", str(design), "-i", str(f)])
    return code, capsys.readouterr().out.splitlines()


def bundle(app, design, capsys, program=None):
    capsys.readouterr()
    argv = ["--model", str(app / "model"), "--design", str(design)] + (["--program", program] if program else [])
    code = next_script.main(argv)
    out = capsys.readouterr().out
    return code, (json.loads(out) if code == 0 else out)


def up_to(app, design, tmp, capsys, program):
    """Place the saved answers before `program`'s."""
    for f in answers(app.name):
        if f.stem.split("_", 1)[1] == program:
            return
        code, out = place(app, design, json.loads(f.read_text()), tmp, capsys)
        assert code == 0, "\n".join(out)


def docs(design):
    out = {n: json.loads((design / "draft" / n).read_text()) for n in judgment.DOCS}
    out["decisions.json"] = json.loads((design / "decisions.json").read_text())
    return out


def digest(design):
    h = hashlib.sha256()
    for f in sorted([*(design / "draft").glob("*.json"), design / "decisions.json"]):
        h.update(f.read_bytes())
    return h.hexdigest()


@pytest.fixture(scope="module")
def carddemo(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("judged")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo"):
        code = place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)])
        assert code == 0, f.name
    d = docs(design)
    d["_dir"] = design
    return d


def form(d, name):
    return next(f for f in d["screens.json"]["forms"] if f["name"] == name)


def op(d, ref):
    r, o = ref.split(".")
    res = next(x for x in d["resources.json"]["resources"] if x["name"] == r)
    return next(x for x in res["operations"] if x["name"] == o)


# --------------------------------------------------------------------------- the saved answers place


def test_saved_answers_place(carddemo, capsys):
    design = carddemo["_dir"]
    assert validate.validate(design / "draft", validate.Model(CARDDEMO / "model"), draft=True) == []
    code, b = bundle(CARDDEMO, design, capsys)
    assert code == 0 and b["status"] == "ALL_DONE"
    placed = sorted(f.name for f in (design / "judgment").glob("*.json"))
    assert placed == ["prog_COACTUPC.json", "prog_COACTVWC.json", "prog_COADM01C.json", "prog_COBIL00C.json",
                      "prog_COCRDLIC.json", "prog_COCRDSLC.json", "prog_COCRDUPC.json", "prog_COMEN01C.json",
                      "prog_CORPT00C.json", "prog_COSGN00C.json", "prog_COTRN00C.json", "prog_COTRN01C.json", "prog_COTRN02C.json",
                      "prog_COUSR00C.json", "prog_COUSR01C.json", "prog_COUSR02C.json", "prog_COUSR03C.json"]


def test_judged_carddemo_users_resource_and_form(carddemo):
    R = carddemo["resources.json"]
    assert [r["name"] for r in R["resources"]] == ["accounts", "cards", "transactions", "users", "jobs"]
    users = R["resources"][3]
    assert users["decided_by"] == "judgment"
    assert [o["name"] for o in users["operations"]] == ["sign_on", "list", "create", "read_for_update",
                                                       "read_for_delete", "update", "delete"]
    for o in users["operations"]:
        assert o["conversation"]["exchanges"], o["name"]
        assert o["decided_by"] == "judgment"
    f = form(carddemo, "users")
    assert f["programs"] == ["prog:COUSR00C", "prog:COUSR01C", "prog:COUSR02C", "prog:COUSR03C"]
    assert [(e["name"], e["kind"]) for e in f["entries"]] == [
        ("list", "list"), ("create", "add"), ("read_for_update", "view"), ("update", "edit"), ("read_for_delete", "view"),
        ("delete", "delete")]
    assert f["decided_by"] == "judgment"
    # the merged form's keys keep the screen they came from
    pf5 = [(k["screen"], k["target"]) for k in f["keys"] if k["aid"] == "PF5"]
    assert pf5 == [("screen:COUSR02.COUSR2A", "update"), ("screen:COUSR03.COUSR3A", "delete")]
    names = [x["name"] for x in carddemo["screens.json"]["forms"]]
    assert names == ["accounts", "admin_menu", "bill_payment", "cards", "card_view", "card_update", "main_menu",
                     "transaction_reports", "sign_on", "transactions", "users"]
    menu = form(carddemo, "admin_menu")
    assert [(n["option"], n["to"], n.get("entry")) for n in menu["navigation"] if n["option"]] == [
        ("1", "users", "list"), ("2", "users", "create"), ("3", "users", "read_for_update"), ("4", "users", "read_for_delete")]


def test_judged_carddemo_list_pages_like_the_screen(carddemo):
    lst = op(carddemo, "users.list")
    assert lst["paging"]["page_size"] == 10
    assert lst["paging"]["next_exchange"]["aid"] == "PF8"
    assert lst["paging"]["previous_exchange"]["aid"] == "PF7"
    assert lst["conversation"]["result"]["rows"]["list"] == "rows"


def test_judged_carddemo_references_follow_the_renames(carddemo):
    A = carddemo["auth.json"]
    assert A["login"]["form"] == "sign_on" and A["login"]["operation"] == "users.sign_on"
    admin = next(a for a in A["access"] if a["role"] == "admin")
    assert admin["forms"] == ["admin_menu", "users"]
    assert next(a for a in A["access"] if a["role"] == "user")["forms"] == ["main_menu", "accounts", "cards",
                                                                                   "card_view", "card_update",
                                                                                   "transactions",
                                                                                   "transaction_reports",
                                                                                   "bill_payment"]
    assert "users.read_for_delete" in admin["operations"]
    access_q = next(q for q in carddemo["decisions.json"]["questions"] if q["id"] == "access_roles")
    assert access_q["proposal"][0]["forms"] == ["admin_menu", "users"]


def test_judged_carddemo_messages_and_rules(carddemo):
    M = carddemo["resources.json"]["messages"]
    assert all(m["decided_by"] == "judgment" and m["condition"] for m in M)
    assert not any(m["text"].startswith("Invalid key pressed") for m in M)
    wrong = next(m for m in M if m["text"].startswith("Wrong Password"))
    assert wrong["operations"] == ["users.sign_on"]
    rules = [(r["field"], r["kind"], r["message"]) for r in form(carddemo, "sign_on")["rules"]
             if r["origin"] == "program"]
    assert rules == [("userid", "required", "Please enter User ID ..."),
                     ("passwd", "required", "Please enter Password ...")]
    users = form(carddemo, "users")
    program_rules = [r for r in users["rules"] if r["origin"] == "program"]
    assert all(r["lines"]["unit"] in users["programs"] and r["screen"] for r in program_rules)
    # nothing that reads the user file became a client rule
    assert not any("already exist" in (r["message"] or "") or "Please modify" in (r["message"] or "")
                   for r in program_rules)


def test_judged_carddemo_questions_left(carddemo):
    ids = sorted(q["id"] for q in carddemo["decisions.json"]["questions"])
    assert ids == ["access_roles", "add_pf5_copy_last", "application_name", "bytes_acctdat_acct_group_id", "bytes_acctdat_filler",
                   "bytes_carddat_filler", "bytes_custdat_filler", "bytes_usrsec_sec_usr_filler",
                   "internal_reader_jobs", "job_corpt00c_step_1", "key_custdat", "login_form",
                   *[f"message_accounts_{f}" for f in ("dobyear", "expyear", "opnyear", "risyear")],
                   "not_available_coadm01c",
                   "not_available_comen01c", "path_carddat_cardaix", "path_ccxref_cxacaix",
                   "path_unique_carddat_cardaix", "path_unique_ccxref_cxacaix", "repeat_cocrdlic_crdstp",
                   "rule_accounts_acsph1a", "rule_accounts_acsph2a", "rule_accounts_acszipc", "rule_accounts_dobyear",
                   # the report's selection and custom dates' checks are the client's, with their `when` (P14): no
                   # question
                   "update_password_not_required", "update_pf3_save_and_back"]
    q = next(q for q in carddemo["decisions.json"]["questions"] if q["id"] == "update_password_not_required")
    assert q["path"] == "/resources/3/operations/5" and q["document"] == "resources.json"


def test_saved_answer_places_for_the_order_list(tmp_path, capsys):
    design = discovered(ORDERS_LIST, tmp_path)
    (ans,) = [json.loads(f.read_text()) for f in answers("orders-list")]
    code, out = place(ORDERS_LIST, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    d = docs(design)
    res = d["resources.json"]["resources"][0]
    assert [(o["name"], o["kind"]) for o in res["operations"]] == [("count", "action")]
    assert "paging" not in res["operations"][0]
    assert res["decided_by"] == "discovery-proposal"   # its key stays a question for the review
    key_q = next(q for q in d["decisions.json"]["questions"] if q["id"] == "key_orders")
    assert "left it for review" in key_q["question"]
    na = next(q for q in d["decisions.json"]["questions"] if q["id"] == "not_available_ordlist")
    assert na["proposal"]["operations"] == ["orders.count"]
    assert form(d, "orders")["entries"] == [{"name": "count", "kind": "action", "operation": "orders.count"}]


# --------------------------------------------------------------------------- the bundle


def test_bundle_of_the_first_program(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    code, b = bundle(CARDDEMO, design, capsys)
    assert code == 0 and b["status"] == "BUNDLE" and b["program"] == "prog:COACTUPC"   # the first form's program
    code, b = bundle(CARDDEMO, design, capsys, "prog:COADM01C")
    assert code == 0 and b["status"] == "BUNDLE" and b["program"] == "prog:COADM01C"
    assert "PROCESS-ENTER-KEY" in b["source"][0]["text"]
    assert b["evidence"]["ev:2b3fb170ace7"]["lines"] == [119, 162]
    assert [(q["id"], q["settles"]) for q in b["questions"]] == [("messages_coadm01c", "messages"),
                                                                 ("name_form_coadm01c", "form")]
    assert [q["id"] for q in b["for_review"]] == ["not_available_coadm01c"]
    assert b["drafts"]["form"]["name"] == "coadm01c"
    assert set(b["answer_template"]) == {"program", "operations", "form", "messages", "rules", "questions", "review"}


def test_bundle_of_a_list_program_asks_the_merge(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    code, b = bundle(CARDDEMO, design, capsys, "prog:COUSR00C")
    assert code == 0
    assert {q["settles"] for q in b["questions"]} == {"merge", "resource_name", "form", "messages"}
    assert any(c["id"] == "prog:COUSR00C#CDEMO-CU00-USRID-LAST" for c in b["commarea"])
    assert [o["name"] for r in b["drafts"]["resources"] for o in r["operations"]] == ["list"]
    t = b["answer_template"]
    assert t["merge"]["question"] == "merge_usrsec_forms"
    assert "paging" in t["operations"][0] and "rows" in t["operations"][0]["conversation"]["result"]


def test_bundle_refuses_a_placed_program(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COSGN00C")
    code, out = bundle(CARDDEMO, design, capsys, "prog:COADM01C")
    assert code == 1 and "already placed" in out
    code, b = bundle(CARDDEMO, design, capsys)
    assert b["program"] == "prog:COACTUPC"          # the forms' order: the accounts form comes first


# --------------------------------------------------------------------------- Review Focus 2


def test_check_reading_a_file_is_not_a_client_rule(tmp_path, capsys):
    """A data-entry check that reads stored data ("user already exists") stays server side: refused as a rule when
    the lines it cites run the file command; citing other lines with that message is refused as the message is not
    moved there (P18: where a check stands does not decide, what it reads does)."""
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COUSR01C")
    before = digest(design)
    ans = answer("carddemo", "COUSR01C")
    exists = {"field": "userid", "kind": "custom", "params": {"description": "the user id is not used yet"},
              "message": "cousr01c_8", "lines": {"from": 238, "to": 266}, "evidence": ["ev:549891892d94"]}
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [exists]), tmp_path, capsys)
    assert code == 1
    (line,) = [x for x in out if x.startswith("answer/rules/5")]
    assert "stays on the server" in line and "WRITE on file:USRSEC" in line
    # citing innocent lines does not help: the message is not sent there
    sly = dict(exists, kind="required", params={}, lines={"from": 130, "to": 135}, evidence=["ev:608f8b1d3ad1"])
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [sly]), tmp_path, capsys)
    assert code == 1
    # the lines cited are not where the program sends that message
    assert "answer/rules/5/message: cousr01c_8 is not moved in lines 130-135 or right after (moved at 263)" in out
    assert digest(design) == before


def test_comparing_with_the_stored_record_is_not_a_client_rule(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COSGN00C")
    ans = answer("carddemo", "COSGN00C")
    wrong = {"field": "passwd", "kind": "custom", "params": {"description": "the password matches"},
             "message": "cosgn00c_5", "lines": {"from": 223, "to": 245}, "evidence": ["ev:f6c8f16d805a"]}
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [wrong]), tmp_path, capsys)
    assert code == 1
    (line,) = [x for x in out if x.startswith("answer/rules/2")]
    assert "names SEC-USR-PWD" in line and "stays on the server" in line


def test_a_check_after_a_read_in_another_branch_is_a_client_rule(tmp_path, capsys):
    """The update program's blank checks come after a READ only in another branch of the main paragraph: they
    stay client rules (the saved answer places)."""
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COUSR02C")
    code, out = place(CARDDEMO, design, answer("carddemo", "COUSR02C"), tmp_path, capsys)
    assert code == 0, "\n".join(out)
    modify = {"field": "fname", "kind": "custom", "params": {"description": "a value changed"},
              "message": "cousr02c_7", "lines": {"from": 236, "to": 243}, "evidence": ["ev:d8381c567672"]}
    design2 = discovered(CARDDEMO, tmp_path / "again")
    up_to(CARDDEMO, design2, tmp_path, capsys, "COUSR02C")
    ans = answer("carddemo", "COUSR02C")
    code, out = place(CARDDEMO, design2, dict(ans, rules=ans["rules"] + [modify]), tmp_path, capsys)
    assert code == 1 and any("names USR-MODIFIED-YES" in x and "the check runs on stored data" in x for x in out), out


# --------------------------------------------------------------------------- refusals


def _drop_evidence(a):
    a["rules"][0]["evidence"] = []


def _other_programs_evidence(a):
    a["rules"][0]["evidence"] = ["ev:340ae4ccd2d6"]


def _pattern(regex, example=None):
    def edit(a):
        a["rules"][0]["kind"] = "pattern"
        a["rules"][0]["params"] = {"regex": regex, **({} if example is None else {"example": example})}
    return edit


def _unknown_field(a):
    a["rules"][0]["field"] = "nosuch"


def _unknown_rule_message(a):
    a["rules"][0]["message"] = "nosuch_1"


def _dropped_rule_message(a):
    a["messages"][1] = {"id": a["messages"][1]["id"], "keep": False, "why": "not sent", "evidence": ["ev:608f8b1d3ad1"]}


def _unknown_message(a):
    a["messages"].append({"id": "nosuch_1", "keep": False, "why": "x", "evidence": ["ev:608f8b1d3ad1"]})


def _message_left_out(a):
    a["messages"].pop()


def _message_without_condition(a):
    a["messages"][1]["condition"] = ""


def _no_conversation(a):
    del a["operations"][0]["conversation"]


def _no_operation(a):
    a["operations"] = []


def _unknown_label(a):
    a["form"]["labels"]["nosuch"] = "No such"


def _unknown_key(a):
    a["form"]["keys"]["PF9"] = {"label": "x", "does": "submit", "target": None}


def _entry_target_unknown(a):
    a["form"]["keys"]["ENTER"]["target"] = "nosuch"


def _form_evidence(a):
    a["form"]["evidence"] = []


def _not_settled(a):
    del a["messages"]


def _settled_and_reviewed(a):
    a["review"] = [{"question": "messages_cousr01c", "why": "unsure"}]


def _kind_not_asked(a):
    a["operations"][0]["kind"] = "read"


def _lines_outside(a):
    a["rules"][0]["lines"] = {"from": 900, "to": 905}


def _unknown_key_in_answer(a):
    a["notes"] = "x"


def _rename_named_form(a):
    a["form"]["name"] = "people"


def _bad_source(a):
    a["operations"][0]["conversation"]["exchanges"][0]["fields_from"][0]["from"] = "request.nosuch"


def _bad_map_field(a):
    a["operations"][0]["conversation"]["exchanges"][0]["fields_from"][0]["map_field"] = "NOSUCH"


def _unknown_operation(a):
    a["operations"][0]["operation"] = "users.nosuch"


def _question_without_evidence(a):
    a["questions"] = [{"id": "extra", "kind": "other", "about": {"operation": "users.create"}, "question": "?",
                       "proposal": None, "model_ids": ["prog:COUSR01C"], "evidence": []}]


def _question_about_nothing(a):
    a["questions"] = [{"id": "extra", "kind": "other", "about": {"form": "nosuch"}, "question": "?",
                       "proposal": None, "model_ids": ["prog:COUSR01C"], "evidence": ["ev:608f8b1d3ad1"]}]


REFUSALS = {
    "rule_cites_no_evidence": (_drop_evidence, "answer/rules/0/evidence: cites no evidence"),
    "rule_cites_another_program": (_other_programs_evidence, "answer/rules/0/evidence/0: ev:340ae4ccd2d6 is no evidence of prog:COUSR01C"),
    "rule_unknown_field": (_unknown_field, "answer/rules/0/field: nosuch is no field of the form on prog:COUSR01C's screens (unknown field)"),
    # S29: a pattern is matched against the whole value, in syntax JavaScript reads the same way, and proves itself
    # on an example no longer than the field
    "rule_pattern_prefix": (_pattern("^[A-Z]", "Ada"), "answer/rules/0/params: form users, field fname, pattern rule: the regex '^[A-Z]' does not match the whole example 'Ada' (a pattern is matched against the whole value)"),
    "rule_pattern_no_compile": (_pattern("[A-Z", "A"), "answer/rules/0/params: form users, field fname, pattern rule: the regex '[A-Z' does not compile (unterminated character set at position 0)"),
    "rule_pattern_not_portable": (_pattern("(?P<n>[A-Za-z]+)", "Ada"), "answer/rules/0/params: form users, field fname, pattern rule: the regex '(?P<n>[A-Za-z]+)' uses a Python named group (?P...), which JavaScript does not read the same way"),
    "rule_pattern_no_example": (_pattern("[A-Za-z]+"), "answer/rules/0/params: form users, field fname, pattern rule: needs an example: a value the program's check accepts (the whole value matches the regex)"),
    "rule_pattern_example_too_long": (_pattern("[A-Za-z]+", "A" * 21), f"answer/rules/0/params: form users, field fname, pattern rule: the example {'A' * 21!r} is longer than the field (20 characters)"),
    "rule_unknown_message": (_unknown_rule_message, "answer/rules/0/message: nosuch_1 is no message of prog:COUSR01C (unknown message)"),
    "rule_dropped_message": (_dropped_rule_message, "answer/rules/0/message: message cousr01c_2 is dropped by the answer"),
    "unknown_message": (_unknown_message, "answer/messages/9/id: nosuch_1 is no message of prog:COUSR01C (unknown message)"),
    "message_left_out": (_message_left_out, "answer/messages: message cousr01c_9 is neither kept nor dropped"),
    "message_without_condition": (_message_without_condition, "answer/messages/1/condition: message cousr01c_2 has no condition"),
    "no_conversation": (_no_conversation, "answer/operations/0/conversation: omits the conversation of users.create (exchanges and result)"),
    "no_operation": (_no_operation, "answer/operations: omits the conversation of operation users.create"),
    "unknown_label": (_unknown_label, "answer/form/labels/nosuch: nosuch is no field of the form on prog:COUSR01C's screens (unknown field)"),
    "unknown_key": (_unknown_key, "answer/form/keys/PF9: PF9 is no key of prog:COUSR01C's screen"),
    "unknown_entry": (_entry_target_unknown, "answer/form/keys/ENTER/target: nosuch is no entry of the form"),
    "form_cites_no_evidence": (_form_evidence, "answer/form/evidence: cites no evidence"),
    "question_not_settled": (_not_settled, "answer: question messages_cousr01c (messages) is neither settled nor left for review"),
    "settled_and_reviewed": (_settled_and_reviewed, "answer/messages: settles question messages_cousr01c, which the answer also leaves for review"),
    "kind_not_asked": (_kind_not_asked, "answer/operations/0/kind: the kind of users.create is not asked"),
    "lines_outside": (_lines_outside, "answer/rules/0/lines: needs the check's lines {from, to} inside prog:COUSR01C (1-299)"),
    "unknown_answer_key": (_unknown_key_in_answer, "answer/notes: is not a key of the answer (references/answer.md)"),
    "rename_named_form": (_rename_named_form, "answer/form/name: the form is already named users"),
    "unknown_request_field": (_bad_source, "after placing, the drafts do not validate: resources.json/resources/3/operations/2/conversation/exchanges/0/fields_from/0/from: request.nosuch names no request field of users.create"),
    "unknown_map_field": (_bad_map_field, "after placing, the drafts do not validate: resources.json/resources/3/operations/2/conversation/exchanges/0/fields_from/0/map_field: NOSUCH is not a field of the screens of prog:COUSR01C"),
    "unknown_operation": (_unknown_operation, "answer/operations/0/operation: users.nosuch is no operation of prog:COUSR01C"),
    "question_cites_no_evidence": (_question_without_evidence, "answer/questions/0/evidence: cites no evidence"),
    "question_about_nothing": (_question_about_nothing, "answer/questions/0/about: names one operation, resource, message or form of the program (or a rule of the answer by its index)"),
}


@pytest.fixture(scope="module")
def before_cousr01c(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("before01")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo")[:4]:
        assert place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)]) == 0
    return design


@pytest.mark.parametrize("case", sorted(REFUSALS), ids=sorted(REFUSALS))
def test_refusal(case, before_cousr01c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    before = digest(design)
    edit, expect = REFUSALS[case]
    ans = copy.deepcopy(answer("carddemo", "COUSR01C"))
    edit(ans)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1, f"{case}: placed"
    assert expect in out, f"{case}\nexpected: {expect}\ngot:\n" + "\n".join(out)
    assert digest(design) == before
    assert not (design / "judgment" / "prog_COUSR01C.json").exists()


def test_the_unedited_answer_places(before_cousr01c, tmp_path, capsys):
    """The refusal cases' base answer places as it is (each case's line is its own edit's)."""
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    code, out = place(CARDDEMO, design, answer("carddemo", "COUSR01C"), tmp_path, capsys)
    assert code == 0, "\n".join(out)


def test_a_pattern_rule_with_its_example_places(before_cousr01c, tmp_path, capsys):
    """S29: a whole-value regex in portable syntax with an example it matches, within the field, is placed with
    its example."""
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    ans = copy.deepcopy(answer("carddemo", "COUSR01C"))
    _pattern("^[A-Za-z ]*$", "Ada")(ans)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    S = json.loads((design / "draft" / "screens.json").read_text())
    placed = [r for f in S["forms"] for r in f["rules"] if r["kind"] == "pattern" and r["field"] == "fname"]
    assert [r["params"] for r in placed] == [{"regex": "^[A-Za-z ]*$", "example": "Ada"}]


def test_an_answer_is_placed_once(before_cousr01c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    code, out = place(CARDDEMO, design, answer("carddemo", "COUSR00C"), tmp_path, capsys)
    assert code == 1 and out == ["answer/program: the answer for prog:COUSR00C is already placed "
                                 "(design/judgment/prog_COUSR00C.json)"]


def test_a_named_resource_is_not_renamed(before_cousr01c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    ans = dict(answer("carddemo", "COUSR01C"), resources=[{"resource": "users", "name": "people",
                                                         "evidence": ["ev:176710275bd8"]}])
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1
    assert "answer/resources/0/name: resource users is already named; the answer cannot rename it" in out


def test_a_list_needs_its_paging(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COUSR00C")
    ans = answer("carddemo", "COUSR00C")
    del ans["operations"][0]["paging"]
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and "answer/operations/0/paging: a list needs its paging (users.list)" in out


def test_a_custom_rule_becomes_a_question(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    ans = answer("carddemo", "COADM01C")
    ans["rules"].append({"field": "option", "kind": "custom", "params": {"description": "the option names an "
                         "installed program"}, "message": "coadm01c_3", "lines": {"from": 140, "to": 158},
                         "evidence": ["ev:2b3fb170ace7"]})
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    d = docs(design)
    q = next(q for q in d["decisions.json"]["questions"] if q["id"] == "rule_admin_menu_option")
    assert q["kind"] == "rule" and q["document"] == "screens.json"
    assert judgment.resolve(d["screens.json"], q["path"])["kind"] == "custom"


def test_review_keeps_the_question_and_the_proposal(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    ans = answer("carddemo", "COADM01C")
    del ans["form"]
    ans["review"] = [{"question": "name_form_coadm01c", "why": "the menu's title is the reviewer's call",
                      "proposal": {"name": "admin_menu"}}]
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    d = docs(design)
    q = next(q for q in d["decisions.json"]["questions"] if q["id"] == "name_form_coadm01c")
    assert q["proposal"] == {"name": "admin_menu"} and "left it for review" in q["question"]
    assert form(d, "coadm01c")["decided_by"] == "discovery-proposal"


# --------------------------------------------------------------------------- the command line


def test_command_line(tmp_path):
    py = sys.executable
    design = tmp_path / "design"
    subprocess.run([py, str(SKILL / "scripts" / "discover.py"), "--model", str(ORDERS_LIST / "model"),
                    "--project", str(ORDERS_LIST / "project"), "--design", str(design)], check=True,
                   capture_output=True)
    p = subprocess.run([py, str(SKILL / "scripts" / "next.py"), "--design", str(design)], capture_output=True,
                       text=True)
    assert p.returncode == 2 and p.stdout.strip() == "NEED_SETTINGS: --model"
    p = subprocess.run([py, str(SKILL / "scripts" / "next.py"), "--model", str(ORDERS_LIST / "model"), "--design",
                        str(design)], capture_output=True, text=True)
    assert p.returncode == 0 and json.loads(p.stdout)["program"] == "prog:ORDLIST"
    p = subprocess.run([py, str(SKILL / "scripts" / "place.py"), "--model", str(ORDERS_LIST / "model"),
                        "--design", str(design), "-i", str(answers("orders-list")[0])], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout
    assert p.stdout.splitlines()[0].startswith("PLACED prog:ORDLIST: 3 questions settled, 1 left for review")
    assert p.stdout.splitlines()[-1] == "VALID: 5 documents (draft)"
    p = subprocess.run([py, str(SKILL / "scripts" / "place.py"), "--model", str(ORDERS_LIST / "model"),
                        "--design", str(design), "-i", str(tmp_path / "missing.json")], capture_output=True, text=True)
    assert p.returncode == 2 and p.stdout.startswith("answer: cannot read")
    p = subprocess.run([py, str(SKILL / "scripts" / "next.py"), "--model", str(ORDERS_LIST / "model"), "--design",
                        str(tmp_path / "nowhere")], capture_output=True, text=True)
    assert p.returncode == 2 and p.stdout.startswith("design: ")


def test_discovery_refuses_to_overwrite_placed_answers(tmp_path, capsys):
    design = discovered(ORDERS_LIST, tmp_path)
    code, out = place(ORDERS_LIST, design, answer("orders-list", "ORDLIST"), tmp_path, capsys)
    assert code == 0
    capsys.readouterr()
    code = discover.main(["--model", str(ORDERS_LIST / "model"), "--project", str(ORDERS_LIST / "project"),
                          "--design", str(design)])
    assert code == 1
    assert capsys.readouterr().out.startswith("judgment: 1 judgment answers are placed")


# --------------------------------------------------------------------------- fix round 1 (R13-R15, stored data)


def _before_cousr02c_placed(tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COUSR02C")
    return design, answer("carddemo", "COUSR02C")


def test_a_check_after_a_read_is_no_rule_even_without_a_message(tmp_path, capsys):
    """The reviewer's probe: lines 236-238 test a flag the program set by comparing with the record it read at
    line 217; no message named. The flag depends on stored data: refused (P18: not because it comes after the
    READ)."""
    design, ans = _before_cousr02c_placed(tmp_path, capsys)
    probe = {"field": "fname", "kind": "custom", "params": {"description": "a value changed"},
             "message": None, "lines": {"from": 236, "to": 238}, "evidence": ["ev:d8381c567672"]}
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [probe]), tmp_path, capsys)
    assert code == 1
    (line,) = [x for x in out if x.startswith("answer/rules/5:")]
    assert "names USR-MODIFIED-YES" in line and "stays on the server" in line


def test_a_check_that_performs_a_reading_paragraph_is_no_rule(tmp_path, capsys):
    design, ans = _before_cousr02c_placed(tmp_path, capsys)
    reads = {"field": "usridin", "kind": "custom", "params": {"description": "the user exists"},
             "message": None, "lines": {"from": 215, "to": 218}, "evidence": ["ev:d8381c567672"]}
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [reads]), tmp_path, capsys)
    assert code == 1
    (line,) = [x for x in out if x.startswith("answer/rules/5:")]
    assert "line 217 performs READ-USER-SEC-FILE, which runs a file command" in line


def test_program_rules_run_before_the_operations_that_reach_them(carddemo):
    """R13: the update program's blank checks of names and type live in the paragraph PF5 performs: they apply
    to the update, not to the ENTER fetch."""
    users = form(carddemo, "users")
    scope = {(r["lines"]["unit"], r["field"], r["lines"]["from"]): r["operations"] for r in users["rules"]
             if r["origin"] == "program"}
    assert scope[("prog:COUSR02C", "usridin", 145)] == ["users.read_for_update"]
    assert scope[("prog:COUSR02C", "usridin", 179)] == ["users.update"]
    assert scope[("prog:COUSR02C", "fname", 186)] == ["users.update"]
    assert scope[("prog:COUSR01C", "fname", 118)] == ["users.create"]
    assert scope[("prog:COUSR03C", "usridin", 145)] == ["users.read_for_delete"]
    assert scope[("prog:COUSR03C", "usridin", 177)] == ["users.delete"]
    assert scope[("prog:COUSR00C", "sel", 187)] == ["users.list"]
    assert [r["operations"] for r in form(carddemo, "admin_menu")["rules"] if r["origin"] == "program"] == [[]]


def test_sign_on_transfers_by_the_user_type(carddemo):
    """R14: the sign-on goes to the admin menu for an admin, to the regular users' menu otherwise."""
    nxt = op(carddemo, "users.sign_on")["conversation"]["result"]["next"]
    assert nxt == [{"when": {"field": "cpy:COCOM01Y#CDEMO-USER-TYPE", "values": ["A"]}, "unit": "prog:COADM01C",
                    "evidence": ["ev:5885093373ec"]},
                   {"when": None, "unit": "prog:COMEN01C", "evidence": ["ev:daaa0cc5f642"]}]


def test_regular_users_menu_is_judged(carddemo):
    menu = form(carddemo, "main_menu")
    assert menu["kind"] == "menu" and menu["decided_by"] == "judgment"
    assert [(r["kind"], r["params"]) for r in menu["rules"] if r["origin"] == "program"] == [
        ("range", {"min": 1, "max": 11})]
    na = next(n for n in carddemo["resources.json"]["not_available"] if n["program"] == "prog:COMEN01C")
    assert na["forms"] == ["main_menu"]


def test_blank_selection_and_first_failure_only(carddemo):
    """R15: a blank selection passes the list's selection check; the sign-on and user forms check their inputs
    in one EVALUATE TRUE chain, so only the first failure is shown."""
    sel = next(r for r in form(carddemo, "users")["rules"] if r["field"] == "sel" and r["origin"] == "program")
    assert sel["params"]["allow_blank"] is True
    assert form(carddemo, "sign_on")["first_failure_only"] == ["prog:COSGN00C"]
    # per program: the list program checks no chain of inputs
    assert form(carddemo, "users")["first_failure_only"] == ["prog:COUSR01C", "prog:COUSR02C", "prog:COUSR03C"]


def test_first_failure_only_follows_each_merged_program(tmp_path, capsys):
    """Two programs of the merged users form answer differently: each program's rules keep its own value (the
    later answer does not overwrite the earlier one)."""
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COUSR02C")
    ans = answer("carddemo", "COUSR02C")
    ans["form"]["first_failure_only"] = False
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    assert form(docs(design), "users")["first_failure_only"] == ["prog:COUSR01C"]


def _if_eibaid_model(tmp_path):
    """A copy of the CardDemo model where the add program tests its keys with IF EIBAID = ... (no WHEN DFH<key>
    branch): the scope of its checks cannot be derived from the program."""
    model = tmp_path / "model"
    shutil.copytree(CARDDEMO / "model", model)
    f = model / "units" / "prog_COUSR01C.json"
    u = json.loads(f.read_text())
    for k in u["keys"]:
        k["test"] = f"IF EIBAID = {k['constant']}"
    f.write_text(json.dumps(u))
    return model


def test_a_scope_the_program_does_not_give_comes_from_the_answer(tmp_path, capsys):
    """R13: no WHEN DFH<key> branch for the exchange's key: the rule's operations are never guessed (no fallback to
    the whole program); the answer gives them, or the rule is refused."""
    model = _if_eibaid_model(tmp_path)
    app = tmp_path / "app"
    app.mkdir()
    (app / "model").symlink_to(model)
    (app / "project").symlink_to(CARDDEMO / "project")
    design = discovered(app, tmp_path)
    for f in answers("carddemo")[:4]:
        code, out = place(app, design, json.loads(f.read_text()), tmp_path, capsys)
        assert code == 0, "\n".join(out)
    ans = answer("carddemo", "COUSR01C")
    code, out = place(app, design, ans, tmp_path, capsys)
    assert code == 1
    assert ("answer/rules/0/operations: the scope of the check at line 118 cannot be derived: prog:COUSR01C tests "
            "no WHEN DFH<key> branch for ENTER; give the operations the rule runs before") in out
    bad = copy.deepcopy(ans)
    for r in bad["rules"]:
        r["operations"] = ["users.nosuch"]
    code, out = place(app, design, bad, tmp_path, capsys)
    assert code == 1 and any(x.startswith("answer/rules/0/operations: names operations that are not") for x in out)
    # an operation given as {operation, evidence}: its evidence is checked here too (membership in the program)
    cited = copy.deepcopy(ans)
    for r in cited["rules"]:
        r["operations"] = [{"operation": "users.create", "evidence": ["ev:000000000000"]}]
    code, out = place(app, design, cited, tmp_path, capsys)
    assert code == 1 and "answer/rules/0/operations/0/evidence/0: unknown evidence id ev:000000000000" in out, out
    for r in ans["rules"]:
        r["operations"] = ["users.create"]
    code, out = place(app, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    rules = [r for r in form(docs(design), "users")["rules"] if r.get("lines", {}).get("unit") == "prog:COUSR01C"]
    assert rules and all(r["operations"] == ["users.create"] for r in rules)


def test_a_given_scope_must_match_the_derived_one(before_cousr01c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    ans = answer("carddemo", "COUSR01C")
    ans["rules"][0]["operations"] = []
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1
    assert ("answer/rules/0/operations: omits users.create, which the program's key branches reach: give at least "
            "users.create") in out


def test_a_rule_in_no_paragraph_is_refused_cleanly(before_cousr01c, tmp_path, capsys):
    """Lines inside the program but in no paragraph (the identification division): no crash, no scope."""
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    ans = answer("carddemo", "COUSR01C")
    ans["rules"].append({"field": "fname", "kind": "length", "params": {"max": 20}, "message": None,
                         "lines": {"from": 3, "to": 3}, "evidence": ["ev:608f8b1d3ad1"]})
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1
    assert "answer/rules/5/lines: no operation's exchange of prog:COUSR01C reaches the check at line 3" in out


def test_more_operations_than_derived_need_their_evidence(tmp_path, capsys):
    """R16: the derivation may miss a path (PERFORM THRU, code before the key test): an answer may add operations
    to a rule's scope when each extra one cites the lines that reach the check; it may not drop a derived one."""
    design, ans = _before_cousr02c_placed(tmp_path, capsys)
    i = next(k for k, r in enumerate(ans["rules"]) if r["lines"]["from"] == 186)
    plain = copy.deepcopy(ans)
    plain["rules"][i]["operations"] = ["users.update", "users.read_cousr02c"]
    code, out = place(CARDDEMO, design, plain, tmp_path, capsys)
    assert code == 1
    assert (f"answer/rules/{i}/operations: users.read_cousr02c is not reached through the program's key branches: "
            f"give it as {{operation, evidence}} citing the lines that reach the check") in out
    cited = copy.deepcopy(ans)
    cited["rules"][i]["operations"] = ["users.update", {"operation": "users.read_cousr02c",
                                                        "evidence": ["ev:2ac942dbb5c9"]}]
    code, out = place(CARDDEMO, design, cited, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    rule = next(r for r in form(docs(design), "users")["rules"]
                if r.get("lines") == {"unit": "prog:COUSR02C", "from": 186, "to": 191})
    assert rule["operations"] == ["users.update", "users.read_for_update"]


def test_a_key_test_without_branch_information_is_not_derived(tmp_path):
    """A key whose WHEN line is found but whose branch the reading has no record of: unknown, not 'reaches none'."""
    design = discovered(CARDDEMO, tmp_path)
    d = judgment.Design(design, CARDDEMO / "model")
    p = "prog:COUSR01C"
    _, o = d.ops_of(p)[0]
    op_ = {"conversation": {"exchanges": [{"aid": "ENTER"}]}}
    assert judgment.reached_by(d, p, 118, [("usrsec.create", op_)]) == (["usrsec.create"], [])
    d.program(p).scan.branches.clear()
    assert judgment.reached_by(d, p, 118, [("usrsec.create", op_)]) == ([], ["ENTER"])


def test_rule_needs_an_operation_that_reaches_it(tmp_path, capsys):
    design, ans = _before_cousr02c_placed(tmp_path, capsys)
    # CLEAR-CURRENT-SCREEN (PF4) is reached by no operation of the answer
    stray = {"field": "usridin", "kind": "length", "params": {"max": 8}, "message": None,
             "lines": {"from": 397, "to": 398}, "evidence": ["ev:a1961be8d657"]}
    code, out = place(CARDDEMO, design, dict(ans, rules=ans["rules"] + [stray]), tmp_path, capsys)
    assert code == 1
    assert "answer/rules/5/lines: no operation's exchange of prog:COUSR02C reaches the check at line 397" in out


# --------------------------------------------------------------------------- the login's comparison (R24)


def test_judged_sign_on_compares_the_password_upper_cased(carddemo):
    """R24: the login program's answer says how it compares the typed password; the backend verifies the hash of the
    value as the program compares it."""
    login = carddemo["auth.json"]["login"]
    assert login["compare_as"] == {"transform": "upper", "lines": {"unit": "prog:COSGN00C", "from": 135, "to": 136},
                                   "model_ids": ["prog:COSGN00C"], "evidence": ["ev:340ae4ccd2d6"]}


@pytest.mark.parametrize("edit,expect", [
    (lambda a: a.pop("login"), "answer/login/compare_as: prog:COSGN00C is the login program: say how it compares "
                               "the typed password"),
    (lambda a: a["login"]["compare_as"].update(lines={"from": 123, "to": 127}),
     "answer/login/compare_as/lines: lines 123-127 name no FUNCTION UPPER-CASE, which upper needs"),
    (lambda a: a["login"]["compare_as"].update(transform="casefold"),
     "answer/login/compare_as/transform: 'casefold' is not one of as_is, upper, lower, trim_right, trim_left, trim"),
    (lambda a: a["login"]["compare_as"].update(evidence=[]), "answer/login/compare_as/evidence: cites no evidence"),
], ids=["missing", "lines_without_the_function", "unknown_transform", "no_evidence"])
def test_the_login_answer_needs_its_comparison(edit, expect, tmp_path, capsys):
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COSGN00C")
    ans = copy.deepcopy(answer("carddemo", "COSGN00C"))
    edit(ans)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and expect in "\n".join(out), "\n".join(out)


def test_only_the_login_program_answers_the_comparison(before_cousr01c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cousr01c, design)
    ans = copy.deepcopy(answer("carddemo", "COUSR01C"))
    ans["login"] = {"compare_as": {"transform": "as_is", "lines": {"from": 1, "to": 2}, "evidence": []}}
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and "answer/login: prog:COUSR01C is not the login program" in out


# --------------------------------------------------------------------------- row actions (R31)


def test_list_selection_values_become_row_actions(carddemo):
    """COUSR00C's selection column: U / u transfers (XCTL) to COUSR02C, D / d to COUSR03C, with the row's user id
    in the COMMAREA: two row actions opening the read entries those programs show first."""
    users = form(carddemo, "users")
    rows = next(li for li in users["lists"] if li["name"] == "rows")
    got = [(a["column"], a["values"], a["label"], a["form"], a["entry"], a["key_from"], a["lines"])
           for a in rows["actions"]]
    assert got == [
        ("sel", ["U", "u"], "Update", "users", "read_for_update", "usrid", {"unit": "prog:COUSR00C", "from": 189, "to": 199}),
        ("sel", ["D", "d"], "Delete", "users", "read_for_delete", "usrid", {"unit": "prog:COUSR00C", "from": 200, "to": 209})]
    assert all(a["decided_by"] == "judgment" for a in rows["actions"])
    assert not [q for q in carddemo["decisions.json"]["questions"] if q["id"].startswith("row_action_")]


def _cousr00c_up_to(tmp, capsys):
    design = discovered(CARDDEMO, tmp)
    up_to(CARDDEMO, design, tmp, capsys, "COUSR00C")
    return design


def test_a_selection_value_with_no_row_action_is_a_question(tmp_path, capsys):
    design = _cousr00c_up_to(tmp_path, capsys)
    ans = copy.deepcopy(answer("carddemo", "COUSR00C"))
    ans["row_actions"] = ans["row_actions"][:1]
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    q = next(q for q in docs(design)["decisions.json"]["questions"] if q["id"] == "row_action_cousr00c_sel")
    assert q["kind"] == "other" and q["document"] == "screens.json" and q["proposal"] == {"values": ["D", "d"],
                                                                                          "action": None}
    assert judgment.resolve(docs(design)["screens.json"], q["path"])["name"] == "rows"


def test_a_selection_column_with_no_action_and_no_in_rule_is_a_question(tmp_path, capsys):
    """R31: an input column no row action maps, when no `in` rule of the program names its values: what selecting
    a row does is not known, a question (values [], no action) at the list."""
    design = _cousr00c_up_to(tmp_path, capsys)
    ans = copy.deepcopy(answer("carddemo", "COUSR00C"))
    ans["row_actions"] = []
    ans["rules"] = [r for r in ans["rules"] if not (r["field"] == "sel" and r["kind"] == "in")]
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    q = next(q for q in docs(design)["decisions.json"]["questions"] if q["id"] == "row_action_cousr00c_sel")
    assert q["proposal"] == {"values": [], "action": None} and q["evidence"]
    assert "what selecting a row does is not known" in q["question"]
    assert judgment.resolve(docs(design)["screens.json"], q["path"])["name"] == "rows"


@pytest.mark.parametrize("edit, expect", [
    (lambda a: a.update(column="usrid"), "answer/row_actions/0/column: usrid is no input column of the list rows"),
    (lambda a: a.update(key_from="sel"), "answer/row_actions/0/key_from: sel is no other column of the list rows"),
    (lambda a: a.update(program="prog:COUSR00C"), "answer/row_actions/0/program: prog:COUSR00C is no other program with a form"),
    (lambda a: a.update(evidence=["ev:2019c04d1c75"]), "answer/row_actions/0/evidence: cites no XCTL of prog:COUSR00C to prog:COUSR02C inside lines 189-199"),
    (lambda a: a.update(lines={"from": 189, "to": 9999}), "answer/row_actions/0/lines: needs the lines {from, to} of the test and the transfer inside prog:COUSR00C (1-695)"),
    (lambda a: a.update(values=[]), "answer/row_actions/0/values: is not a list of distinct non-empty selection values"),
    (lambda a: a.update(note="x"), "answer/row_actions/0: unknown keys note"),
])
def test_a_row_action_is_checked(edit, expect, tmp_path, capsys):
    design = _cousr00c_up_to(tmp_path, capsys)
    before = digest(design)
    ans = copy.deepcopy(answer("carddemo", "COUSR00C"))
    edit(ans["row_actions"][0])
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and expect in out, "\n".join(out)
    assert digest(design) == before


def test_the_bundle_of_a_list_with_a_selection_asks_for_row_actions(tmp_path, capsys):
    design = _cousr00c_up_to(tmp_path, capsys)
    code, b = bundle(CARDDEMO, design, capsys, "prog:COUSR00C")
    assert code == 0 and b["answer_template"]["row_actions"] == []


def test_a_message_value_off_the_checks_path_is_refused(tmp_path, capsys):
    """S12: a rule's message value must be the literal the program moves on the path to the check: 'Open Date'
    (moved before the open date's check) is refused for the account status, and so is a literal moved nowhere."""
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COACTUPC")
    ans = copy.deepcopy(answer("carddemo", "COACTUPC"))
    k = next(i for i, r in enumerate(ans["rules"]) if r["field"] == "acsttus" and r["kind"] == "required")
    ans["rules"][k]["message_values"][0].update({"value": "Open Date", "line": 1478})
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and f"answer/rules/{k}/message_values/0/line: the MOVE at line 1478 does not reach the check at " \
        f"line 1861" in "\n".join(out), out
    ans["rules"][k]["message_values"][0].update({"value": "Account State", "line": 1472})
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and any("moves no 'Account State' into WS-EDIT-VARIABLE-NAME at line 1472" in x for x in out), out


# --------------------------------------------------------------------------- cards (Task 5): filters, fill


@pytest.fixture(scope="module")
def before_cocrdlic(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("before-cocrdlic")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo"):
        if f.stem.split("_", 1)[1] == "COCRDLIC":
            break
        assert place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)]) == 0
    return design


def test_the_bundle_of_a_list_with_typed_inputs_asks_for_filters(before_cocrdlic, capsys):
    code, b = bundle(CARDDEMO, before_cocrdlic, capsys, "prog:COCRDLIC")
    assert code == 0 and b["answer_template"]["filters"] == [] and b["answer_template"]["row_actions"] == []
    assert "kind_carddat_list" not in {q["id"] for q in b["questions"]}       # the selection column is an input


@pytest.mark.parametrize("edit, expect", [
    (lambda a: a["filters"][0].update(field="pageno"),
     "answer/filters/0/field: pageno is no input field of prog:COCRDLIC's screens outside its lists"),
    (lambda a: a["filters"][0].update(query="nothing"),
     "answer/filters/0/query: nothing is no request field of prog:COCRDLIC's list operation"),
    (lambda a: a["filters"][0].update(lines={"from": 1385, "to": 99999}),
     "answer/filters/0/lines: needs the lines {from, to} where prog:COCRDLIC compares each record with the value, "
     "inside prog:COCRDLIC (1-1459)"),
    (lambda a: a["filters"][0].update(list="other"), "answer/filters/0/list: other is no list of the form on "
                                                       "prog:COCRDLIC's screens"),
    (lambda a: a["row_actions"][0].update(fill=[{"column": "crdnum", "field": "acctsid"}]),
     "answer/row_actions/0/fill: is not a list of {column, field}: another column of the list rows and an input "
     "field of the form cocrdslc"),
    (lambda a: a["row_actions"][0].update(fill=[{"column": "acctno", "field": "crdname"}]),
     "answer/row_actions/0/fill: is not a list of {column, field}: another column of the list rows and an input "
     "field of the form cocrdslc"),
    (lambda a: a["operations"][0]["paging"]["end_when"].update(evidence=["ev:2019c04d1c75"]),
     "answer/operations/0/paging/end_when/evidence/0: ev:2019c04d1c75 is no evidence of prog:COCRDLIC"),
])
def test_a_filter_and_a_fill_are_checked(edit, expect, before_cocrdlic, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cocrdlic, design)
    before = digest(design)
    ans = copy.deepcopy(answer("carddemo", "COCRDLIC"))
    edit(ans)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and expect in out, "\n".join(out)
    assert digest(design) == before


def test_a_filter_names_the_rules_that_check_its_field(before_cocrdlic, tmp_path, capsys):
    """S21: a filter's rules are the ids of the form's rules on its field (references): the saved answer's place
    and stay on the list; an id no rule has, or the id of a rule on another field, is refused naming the filter."""
    design = tmp_path / "design"
    shutil.copytree(before_cocrdlic, design)
    ans = copy.deepcopy(answer("carddemo", "COCRDLIC"))
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)
    f = form(docs(design), "cards")
    flt = {x["field"]: x["rules"] for x in f["lists"][0]["filters"]}
    assert flt == {"acctsid": ["account_filter_digits"], "cardsid": ["card_filter_digits"]}
    rule = next(r for r in f["rules"] if r.get("id") == "account_filter_digits")
    assert (rule["field"], rule["kind"]) == ("acctsid", "pattern")


@pytest.mark.parametrize("ids, expect", [
    (["no_such_rule"], "answer/filters/0/rules/0: the filter on acctsid names the rule id 'no_such_rule', which is "
                       "no rule of the form"),
    (["card_filter_digits"], "answer/filters/0/rules/0: the filter on acctsid names the rule id "
                             "'card_filter_digits', which checks cardsid, not acctsid"),
])
def test_a_filter_rule_id_is_checked(ids, expect, before_cocrdlic, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cocrdlic, design)
    before = digest(design)
    ans = copy.deepcopy(answer("carddemo", "COCRDLIC"))
    ans["filters"][0]["rules"] = ids
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and expect in out, "\n".join(out)
    assert digest(design) == before


def test_a_filter_on_a_field_with_no_rule_has_empty_rules(before_cocrdlic, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cocrdlic, design)
    ans = copy.deepcopy(answer("carddemo", "COCRDLIC"))
    ans["rules"] = [r for r in ans["rules"] if r["field"] != "cardsid"]
    ans["filters"][1]["rules"] = []
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 0, "\n".join(out)


# --------------------------------------------------------------------------- slice 3: transactions and bill payment

@pytest.fixture(scope="module")
def before_cotrn02c(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("before-cotrn02c")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo"):
        if f.stem.split("_", 1)[1] == "COTRN02C":
            break
        assert place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)]) == 0
    return design


def test_a_typed_confirmation_is_a_confirm_on_the_writing_exchange(carddemo):
    """D2: the add (COTRN02C) and the payment (COBIL00C) write only when CONFIRM holds Y. Each writing operation is
    the exchange without it, which the program answers with its prompt (confirms, confirm_message: "Confirm to add this
    transaction..." / "Confirm to make a bill payment..."), then the writing exchange typing CONFIRM = literal:Y. The
    request has no confirm field; the payment's balance read leaves CONFIRM blank (the program then only shows)."""
    msgs = {m["id"]: m for m in carddemo["resources.json"]["messages"]}
    for ref, prompt in (("transactions.create", "Confirm to add this transaction..."),
                        ("accounts.pay", "Confirm to make a bill payment...")):
        o = op(carddemo, ref)
        first, writing = o["conversation"]["exchanges"]
        assert first["confirms"] is True and msgs[first["confirm_message"]["id"]]["text"] == prompt
        assert first["confirm_message"]["map_field"] == "ERRMSG"
        assert all(f["map_field"] != "CONFIRM" for f in first["fields_from"])
        assert {"map_field": "CONFIRM", "from": "literal:Y"} in writing["fields_from"] and "confirms" not in writing
        assert all(q["name"] != "confirm" for q in o["request"])
        assert ref in msgs[first["confirm_message"]["id"]]["operations"]
    assert op(carddemo, "transactions.create")["kind"] == "create"
    assert op(carddemo, "accounts.pay")["kind"] == "action"
    read = op(carddemo, "accounts.read_balance")
    assert [f["map_field"] for e in read["conversation"]["exchanges"] for f in e["fields_from"]] == ["ACTIDIN"]


@pytest.mark.parametrize("change,problem", [
    ("from_request", "CONFIRM is the program's typed confirmation (lines 171-182): it takes literal:Y or literal:y, "
                     "not request.trnamt"),
    ("not_typed", "transactions.create writes only once the confirmation CONFIRM is typed (lines 171-182): its writing "
                  "exchange sets it to literal:Y, after a confirming exchange"),
    ("no_confirming_exchange", "types the confirmation CONFIRM with no earlier exchange the user confirms"),
], ids=["from_request", "not_typed", "no_confirming_exchange"])
def test_a_typed_confirmation_is_refused_otherwise(change, problem, before_cotrn02c, tmp_path, capsys):
    design = tmp_path / "design"
    shutil.copytree(before_cotrn02c, design)
    ans = copy.deepcopy(answer("carddemo", "COTRN02C"))
    first, writing = ans["operations"][0]["conversation"]["exchanges"]
    conf = next(f for f in writing["fields_from"] if f["map_field"] == "CONFIRM")
    if change == "from_request":
        conf["from"] = "request.trnamt"
    elif change == "not_typed":
        writing["fields_from"].remove(conf)
    else:
        ans["operations"][0]["conversation"]["exchanges"] = [writing]
    before = digest(design)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and any(problem in line for line in out), out
    assert digest(design) == before


@pytest.fixture(scope="module")
def before_cobil00c(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("before-cobil00c")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo"):
        if f.stem.split("_", 1)[1] == "COBIL00C":
            break
        assert place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)]) == 0
    return design


def test_an_operation_that_does_not_write_leaves_the_typed_confirmation_out(before_cobil00c, tmp_path, capsys):
    """D2 (documents.md, answer.md): only a writing operation types the confirmation. COBIL00C's balance read given a
    confirming exchange then CONFIRM = literal:Y is refused: a read leaves the field as the program finds it."""
    design = tmp_path / "design"
    shutil.copytree(before_cobil00c, design)
    ans = copy.deepcopy(answer("carddemo", "COBIL00C"))
    read = next(o for o in ans["operations"] if o["operation"] != "accounts.action")
    (only,) = read["conversation"]["exchanges"]
    pay = next(o for o in ans["operations"] if o["operation"] == "accounts.action")
    read["conversation"]["exchanges"] = [{**only, "confirms": True,
                                          "confirm_message": pay["conversation"]["exchanges"][0]["confirm_message"]},
                                         {**copy.deepcopy(only), "fields_from": [
                                             *only["fields_from"], {"map_field": "CONFIRM", "from": "literal:Y"}]}]
    before = digest(design)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and any(f"{read['operation']} does not write (read): it leaves the typed confirmation CONFIRM "
                             "out" in line for line in out), out
    assert digest(design) == before


def test_decimal_rule_carries_currency_and_decimal_point(carddemo, tmp_path, capsys):
    """Slice-2 follow-up (a): a decimal rule states the currency sign and the decimal point the program's edits use,
    from its SPECIAL-NAMES (CURRENCY SIGN IS, DECIMAL-POINT IS COMMA), the language's defaults $ and . written out when
    it has none, with where they come from. COACTUPC has no SPECIAL-NAMES paragraph. A program that states them gets
    its own; an answer that gives other values is refused."""
    rules = [r for f in carddemo["screens.json"]["forms"] for r in f["rules"] if r["kind"] == "decimal"]
    assert rules
    for r in rules:
        assert (r["params"]["currency"], r["params"]["decimal_point"]) == ("$", ".")
        assert r["params"]["notation"]["from"] == "default"
        assert r["params"]["notation"]["why"] == "no SPECIAL-NAMES clause" and r["params"]["notation"]["evidence"]
    import cobol_scan
    text = ("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. X.\n       ENVIRONMENT DIVISION.\n"
            "       CONFIGURATION SECTION.\n       SPECIAL-NAMES.\n           CURRENCY SIGN IS 'E'\n"
            "           DECIMAL-POINT IS COMMA.\n       PROCEDURE DIVISION.\n           MOVE 1 TO X.\n")
    toks = cobol_scan.tokens(cobol_scan.code_lines([{"lines": [1, 9], "text": text}], "fixed"))
    assert cobol_scan.special_names(toks) == {"currency": "E", "decimal_point": ",", "lines": [5, 6, 7]}
    ex = discover.Export(CARDDEMO / "model")
    p = discover.Program(ex, "prog:COACTUPC")
    assert p.special is None
    p.special = cobol_scan.special_names(toks)
    got = p.notation()
    assert (got["currency"], got["decimal_point"], got["notation"]["from"]) == ("E", ",", "special_names")
    assert "CURRENCY SIGN IS 'E'" in got["notation"]["why"] and "DECIMAL-POINT IS COMMA" in got["notation"]["why"]
    # an answer stating another notation than the program's is refused
    design = discovered(CARDDEMO, tmp_path)
    up_to(CARDDEMO, design, tmp_path, capsys, "COACTUPC")
    ans = copy.deepcopy(answer("carddemo", "COACTUPC"))
    rule = next(r for r in ans["rules"] if r["kind"] == "decimal")
    rule["params"]["decimal_point"] = ","
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and any("/params/decimal_point: is ',', the program's is '.'" in line for line in out), out


# --------------------------------------------------------------------------- slice 3 Task 4: the report program

@pytest.fixture(scope="module")
def before_corpt00c(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("before-corpt00c")
    design = discovered(CARDDEMO, tmp)
    for f in answers("carddemo"):
        if f.stem.split("_", 1)[1] == "CORPT00C":
            break
        assert place_script.main(["--model", str(CARDDEMO / "model"), "--design", str(design), "-i", str(f)]) == 0
    return design


def test_the_submission_bundle_and_its_job_name(carddemo, before_corpt00c):
    """D4 judged: CORPT00C's bundle shows its job and the typed confirmation; the answer names the job (the route's
    last segment) and the jobs[] entry follows; the submission is a writing operation, so it types CONFIRM = Y after
    the exchange whose prompt names the report the user chose (D3)."""
    d = judgment.Design(before_corpt00c, CARDDEMO / "model")
    b = d.bundle("prog:CORPT00C")
    assert [j["name"] for j in b["drafts"]["jobs"]] == ["corpt00c"]
    assert b["answer_template"]["operations"][0]["job"] == "corpt00c"
    assert b["typed_confirm"]["map_field"] == "CONFIRM"
    o = op(carddemo, "jobs.submit")
    assert o["job"] == "transaction_report" and [j["name"] for j in carddemo["resources.json"]["jobs"]] == \
        ["transaction_report"]
    first, writing = o["conversation"]["exchanges"]
    assert first["confirms"] and {"map_field": "CONFIRM", "from": "literal:Y"} in writing["fields_from"]


@pytest.mark.parametrize("change, problem", [
    ("no_confirm", "writes only once the confirmation CONFIRM is typed"),
    ("job_on_other", "submits no job"),
    ("cross_field", "the branches the check stands in give [{'field': 'monthly', 'test': 'blank'}"),
], ids=["no_confirm", "job_on_other", "cross_field"])
def test_a_submission_answer_is_refused_otherwise(change, problem, before_corpt00c, tmp_path, capsys):
    """The submission writes (a job): an answer without the typed confirmation is refused; `job` names the job of an
    operation that submits one, so it is refused on any other (here the drafts' operation stripped of its job); a
    check standing under branches on other inputs runs under the `when` those branches give (P14), which the answer
    cannot change."""
    design = tmp_path / "design"
    shutil.copytree(before_corpt00c, design)
    ans = copy.deepcopy(answer("carddemo", "CORPT00C"))
    if change == "no_confirm":
        x = ans["operations"][0]["conversation"]
        x["exchanges"] = x["exchanges"][:1]
        del x["exchanges"][0]["confirms"], x["exchanges"][0]["confirm_message"]
    elif change == "cross_field":
        # P14: the start month's emptiness is checked only when CUSTOM is typed (and neither MONTHLY nor YEARLY):
        # place.py writes that `when` from the program's branches; an answer giving another is refused
        rule = next(r for r in ans["rules"] if r["message"] == "corpt00c_4")
        rule["when"] = [{"field": "custom", "test": "filled"}]
    else:
        d = judgment.Design(design, CARDDEMO / "model")
        d.op_by_ref("jobs.submit")[1].pop("job")
        d.save()
    before = digest(design)
    code, out = place(CARDDEMO, design, ans, tmp_path, capsys)
    assert code == 1 and any(problem in line for line in out), out
    assert digest(design) == before


def test_a_rule_guarded_by_other_inputs_is_never_left_unconditioned(before_corpt00c, tmp_path, capsys, monkeypatch):
    """Fix round 1 (P20): when the branches name other inputs but no condition comes out of them, the rule is refused
    (custom), never placed as a client rule that runs always."""
    design = tmp_path / "design"
    shutil.copytree(before_corpt00c, design)
    monkeypatch.setattr(discover.Program, "guard_conditions", lambda self, line, chained=frozenset(), filled=frozenset(): [])
    code, out = place(CARDDEMO, design, answer("carddemo", "CORPT00C"), tmp_path, capsys)
    assert code == 1
    assert any("runs only under a branch testing" in x and "give it as custom" in x for x in out), out


def test_entry_checks_after_a_read_are_client_rules(carddemo):
    """P18: the add program reads the cross-reference by the key typed, then checks the other inputs: those checks
    test what was typed, so they are the client's (where they stand does not decide); the class tests on fields as
    typed read every position (size); the card's check runs only when no account id is typed (when)."""
    rules = [r for r in form(carddemo, "transactions")["rules"] if r.get("lines", {}).get("unit") == "prog:COTRN02C"]
    assert len(rules) == 22 and "custom" not in {r["kind"] for r in rules}
    by = {(r["field"], r["kind"]): r for r in rules}
    assert by[("ttypcd", "numeric")]["params"] == {"size": 2} and by[("mid", "numeric")]["params"] == {"size": 9}
    assert by[("actidin", "numeric")]["params"] == {"allow_blank": True, "size": 11}
    assert by[("cardnin", "numeric")]["when"] == [{"field": "actidin", "test": "blank"},
                                                  {"field": "cardnin", "test": "filled"}]
    assert by[("actidin", "required")]["when"] == [{"field": "actidin", "test": "blank"},
                                                   {"field": "cardnin", "test": "blank"}]
    assert by[("torigdt", "date")]["params"] == {"format": "YYYY-MM-DD"}
    assert "when" not in by[("tcatcd", "required")]          # an earlier check of the chain is no condition


def test_an_input_passed_as_the_placeholder_is_no_condition(carddemo):
    """Fix round 2: the user update's empty password reaches the program as the store's placeholder (never blank),
    so the program's password-empty WHEN never holds and the user type is always checked: its rule's `when` does not
    name the password."""
    usrtype = next(r for r in form(carddemo, "users")["rules"] if r.get("lines", {}).get("unit") == "prog:COUSR02C"
                   and r["field"] == "usrtype" and r["kind"] == "required")
    assert usrtype["when"] == [{"field": "usridin", "test": "filled"}]
