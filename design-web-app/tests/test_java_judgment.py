"""next.py / place.py on a Java model: the judgment bundles of the web classes (design spec §6).

The reference answers (tests/fixtures/answers/{daytrader7,pbw,cafe}/<class>.json) were written from the applications'
source, one per web class, each opening with a `_why` citing the lines it reads: they define what a correct judgment
of these bundles is (the front controllers' action mapping, the pages they forward to, the session values, the rule
and message texts).
"""
import copy
import json
import sys

import pytest

from conftest import CAFE, DT7, FIX, PBW, SKILL

sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import next as next_script  # noqa: E402
import place as place_script  # noqa: E402

ANSWERS = FIX / "answers"
DTP = "cls:com.ibm.websphere.samples.daytrader."
APPS = {"dt7": (DT7, "daytrader7"), "pbw": (PBW, "pbw"), "cafe": (CAFE, "cafe")}


def answer(app, cls):
    return json.loads((ANSWERS / app / f"{cls}.json").read_text())


def discovered(model, tmp):
    design = tmp / "design"
    assert discover.main(["--model", str(model), "--design", str(design)]) == 0
    return design


def bundle(model, design, capsys, program=None):
    capsys.readouterr()
    code = next_script.main(["--model", str(model), "--design", str(design), *(["--program", program] if program else [])])
    out = capsys.readouterr().out
    assert code == 0, out
    return json.loads(out)


def place(model, design, ans, tmp, capsys):
    f = tmp / "answer.json"
    f.write_text(json.dumps(ans))
    capsys.readouterr()
    code = place_script.main(["--model", str(model), "--design", str(design), "-i", str(f)])
    return code, capsys.readouterr().out


def docs(design):
    return {n: json.loads((design / "draft" / n).read_text()) for n in ("resources.json", "screens.json")} | \
        {"decisions.json": json.loads((design / "decisions.json").read_text())}


def form_of(d, screen):
    return next(f for f in d["screens.json"]["forms"] if screen in f["screens"])


def test_front_controller_first(tmp_path, capsys):
    design = discovered(DT7, tmp_path)
    b = bundle(DT7, design, capsys)
    assert b["status"] == "BUNDLE" and b["variant"] == "page"
    assert b["program"] == DTP + "web.TradeAppServlet" and b["front_controller"] is True
    units = json.loads((DT7 / "model.json").read_text())["files"]["units"]
    served = json.loads((DT7 / units[b["program"]]).read_text())["serves"]
    assert any(s["endpoint"].endswith(" /app") for s in served), "the /app servlet"
    # the forms whose target the page does not state are its candidates; the action class it delegates to is shown
    assert {c["question"] for c in b["candidates"]} >= {"endpoint_account_1", "endpoint_quote_img_2"}
    assert [x["unit"] for x in b["delegates"]] == [DTP + "web.TradeServletAction"]
    assert set(b["action_values"]) >= {"login", "register", "quotes", "buy", "update_profile"}
    # the second front controller, then the other web classes in model order
    order = []
    while True:
        b = bundle(DT7, design, capsys)
        if b["status"] == "ALL_DONE":
            break
        order.append(b["program"].rsplit(".", 1)[-1])
        code, out = place(DT7, design, answer("daytrader7", order[-1]), tmp_path, capsys)
        assert code == 0, out
    assert order[:2] == ["TradeAppServlet", "TradeConfigServlet"]


def test_servlet_answer_links_jsp_forms(tmp_path, capsys):
    design = discovered(DT7, tmp_path)
    before = form_of(docs(design), "screen:/register.jsp")
    assert [e["operation"] for e in before["entries"]] == [None], "drafted without an operation"
    code, out = place(DT7, design, answer("daytrader7", "TradeAppServlet"), tmp_path, capsys)
    assert code == 0, out
    assert "VALID: 5 documents (draft)" in out
    d = docs(design)
    reg = form_of(d, "screen:/register.jsp")
    assert reg["entries"][0]["operation"] == "accounts.register"
    assert "screen:/registerImg.jsp" in reg["screens"], "the form pass ran again: the Img twin merged"
    jsf = form_of(d, "screen:/register.xhtml")
    merges = [q for q in d["decisions.json"]["questions"] if q["id"].startswith("merge_") and q["kind"] == "grouping"
              and set((q["proposal"] or {}).get("forms") or []) == {reg["name"], jsf["name"]}]
    assert len(merges) == 1
    assert {"screen:/register.jsp", "screen:/register.xhtml"} <= set(merges[0]["model_ids"])
    # an actionless form on a page the servlet forwards to now posts to it and runs the operation its action names
    acc = form_of(d, "screen:/account.jsp")
    assert "account_profiles.update_account_profile" in [e["operation"] for e in acc["entries"]]
    ids = {q["id"] for q in d["decisions.json"]["questions"]}
    assert not {i for i in ids if i.startswith("endpoint_account")}, "the candidates it assigned are settled"
    assert "bean_tradehome_jsp_accountdata" not in ids, "what the page shows comes from the branch forwarding to it"
    # the password check of the action class is a program rule of the register form, its message the source's
    rules = [r for r in reg["rules"] if r["origin"] == "program"]
    assert {(r["field"], r["kind"]) for r in rules} == {("passwd", "required"), ("confirm_passwd", "custom")}
    assert rules[0]["lines"]["unit"] == DTP + "web.TradeServletAction"
    assert rules[0]["message"] == "Registration operation failed, your passwords did not match"
    # the session's user id: kept from the login's response, sent by the operations after it
    ops = {f"{r['name']}.{o['name']}": o for r in d["resources.json"]["resources"] for o in r["operations"]}
    assert ops["accounts.login"]["state_to"] == [{"name": "user_id",
                                                  "from": DTP + "entities.AccountDataBean#profileID"}]
    assert ops["holdings.get_holdings"]["call"]["params"][0]["from"] == "state.user_id"
    assert ops["holdings.get_holdings"]["request"] == []


def test_non_owner_refused(tmp_path, capsys):
    design = discovered(DT7, tmp_path)
    for cls in ("TradeAppServlet", "TradeConfigServlet"):
        assert place(DT7, design, answer("daytrader7", cls), tmp_path, capsys)[0] == 0
    d = docs(design)
    account = form_of(d, "screen:/account.xhtml")["name"]
    quote = form_of(d, "screen:/quote.xhtml")["name"]
    a = answer("daytrader7", "QuoteJSF")
    # the account page's commands call the login bean's action methods most: its name is that class's to give
    a["names"] = [{"form": account, "name": "account_page", "title": "Account", "evidence": ["ev:acdf34623953"]}]
    code, out = place(DT7, design, a, tmp_path, capsys)
    assert code == 1
    assert f"answer/names/0/form: form {account} is not {DTP}web.jsf.QuoteJSF's to answer" in out
    assert "TradeAppJSF" in out
    # a merge naming no form of its own is refused too; its own page it may name
    a = answer("daytrader7", "QuoteJSF")
    a["merges"] = [{"forms": [account, form_of(d, "screen:/account.jsp")["name"]], "why": "same", "evidence": ["ev:acdf34623953"],
                    "lines": {"unit": DTP + "web.jsf.QuoteJSF", "from": 52, "to": 84}}]
    code, out = place(DT7, design, a, tmp_path, capsys)
    assert code == 1 and "answer/merges/0/forms: names no form" in out
    a = answer("daytrader7", "QuoteJSF")
    a["names"] = [{"form": quote, "name": "quotes", "title": "Quotes", "evidence": ["ev:acdf34623953"]}]
    code, out = place(DT7, design, a, tmp_path, capsys)
    assert code == 0, out
    assert form_of(docs(design), "screen:/quote.xhtml")["name"] == "quotes"


def test_unknown_endpoint_refused(tmp_path, capsys):
    design = discovered(CAFE, tmp_path)
    a = answer("cafe", "Cafe")
    a["endpoints"][1] = {**a["endpoints"][1], "method": "GET", "path": "/teas"}
    code, out = place(CAFE, design, a, tmp_path, capsys)
    assert code == 1
    assert "answer/endpoints/1: GET /teas is no endpoint the application serves" in out
    before = docs(design)
    assert all(e["operation"] is None for e in form_of(before, "screen:/index.xhtml")["entries"]), "drafts unchanged"


def test_calls_and_texts_checked(tmp_path, capsys):
    design = discovered(DT7, tmp_path)
    a = answer("daytrader7", "TradeAppServlet")
    a["actions"][0]["calls"].append(DTP + "web.TradeServletAction#doHome(ServletContext,HttpServletRequest,"
                                          "HttpServletResponse,String,String)")
    a["actions"][1]["calls"].append(DTP + "util.TradeConfig#getPage(int)")
    a["messages"][1]["text"] = "Ready to trade now"
    a["rules"][0]["lines"] = {"unit": DTP + "web.TradeServletAction", "from": 543, "to": 546}
    code, out = place(DT7, design, a, tmp_path, capsys)
    assert code == 1
    assert "answer/actions/0/calls/3: " in out and "is not a service routine of the model" in out
    assert "answer/actions/1/calls/4: " in out
    assert "answer/messages/1/text: 'Ready to trade now' does not occur in lines 323-323" in out
    assert "answer/rules/0/lines: the check calls a service" in out


def run_all(model, app, design, tmp, capsys):
    """Every reference answer placed in next.py's order: [(class, place output)]."""
    done = []
    while True:
        b = bundle(model, design, capsys)
        if b["status"] == "ALL_DONE":
            return done, b
        cls = b["program"].rsplit(".", 1)[-1]
        code, out = place(model, design, answer(app, cls), tmp, capsys)
        assert code == 0, f"{cls}: {out}"
        done.append((cls, out))


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_reference_answers_place(key, tmp_path, capsys):
    model, app = APPS[key]
    design = discovered(model, tmp_path)
    done, end = run_all(model, app, design, tmp_path, capsys)
    assert end["status"] == "ALL_DONE" and end["programs"] == len(done)
    assert sorted(cls for cls, _ in done) == sorted(f.stem for f in (ANSWERS / app).glob("*.json")), \
        "every reference answer is a bundle's, once"
    for cls, out in done:
        assert out.splitlines()[-1] == "VALID: 5 documents (draft)", cls
        assert json.loads((ANSWERS / app / f"{cls}.json").read_text(), object_pairs_hook=list)[0][0] == "_why"
    d = docs(design)
    # no entry is left without its operation, no candidate or HTTP endpoint question left open
    assert all(e["operation"] for f in d["screens.json"]["forms"] for e in f["entries"])
    assert not [q["id"] for q in d["decisions.json"]["questions"] if q["id"].startswith("endpoint_")
                and q.get("proposal") is None]


def test_cafe_commands_run_existing_endpoints(tmp_path, capsys):
    design = discovered(CAFE, tmp_path)
    run_all(CAFE, "cafe", design, tmp_path, capsys)
    d = docs(design)
    f = form_of(d, "screen:/index.xhtml")
    assert f["name"] == "coffee_menu"
    assert sorted(e["operation"] for e in f["entries"]) == ["coffees.create_coffee", "coffees.delete_coffee",
                                                            "coffees.get_all_coffees"]
    ops = {f"{r['name']}.{o['name']}": o for r in d["resources.json"]["resources"] for o in r["operations"]}
    assert ops["coffees.delete_coffee"]["endpoint"] == {"method": "DELETE", "path": "/coffees/{id}"}
    assert f["lists"][0]["actions"][0]["entry"] == "delete_coffee"
    # one form: "data no other form uses" says nothing, so it is no admin proposal
    assert not any(g.get("admin") for g in d["screens.json"]["forms"])
    assert not [q for q in d["decisions.json"]["questions"] if q["id"].startswith("admin_")]


def test_placed_answers_survive_the_form_pass(tmp_path, capsys):
    """An answer placed before a front controller's (out of next.py's order) is placed again after its form pass."""
    design = discovered(DT7, tmp_path)
    assert place(DT7, design, answer("daytrader7", "TradeAppJSF"), tmp_path, capsys)[0] == 0
    rules = copy.deepcopy([r for r in form_of(docs(design), "screen:/register.xhtml")["rules"]
                           if r["origin"] == "program"])
    assert len(rules) == 2
    assert place(DT7, design, answer("daytrader7", "TradeAppServlet"), tmp_path, capsys)[0] == 0
    d = docs(design)
    assert [r for r in form_of(d, "screen:/register.xhtml")["rules"] if r["origin"] == "program"] == rules
    texts = [m["text"] for m in d["resources.json"]["messages"]]
    assert texts.count("Could not find account") == 1, "placed again, not twice"
    assert "messages_trade_app_jsf" not in {q["id"] for q in d["decisions.json"]["questions"]}


BUNDLE_MAX = 60_000     # compact JSON bytes: node 3 judges every bundle of an application in one conversation


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_bundle_size(key, tmp_path, capsys):
    model, app = APPS[key]
    design = discovered(model, tmp_path)
    sizes = {}
    while True:
        b = bundle(model, design, capsys)
        if b["status"] == "ALL_DONE":
            break
        cls = b["program"].rsplit(".", 1)[-1]
        sizes[cls] = len(json.dumps(b, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        code, out = place(model, design, answer(app, cls), tmp_path, capsys)
        assert code == 0, out
    assert sizes and all(n <= BUNDLE_MAX for n in sizes.values()), sizes


def _cited(a):
    """(facts, line ranges) a reference answer names: model ids, evidence ids, pages, opRefs, forms, question ids,
    action values, parameter names, endpoints."""
    facts = set()

    def walk(node, key=None):
        if isinstance(node, dict):
            for k, v in node.items():
                if k != "_why":
                    walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str):
            if node.startswith(("cls:", "ev:", "screen:")):
                facts.add(node)
            elif key in ("operation", "operations", "form", "forms", "question", "questions", "value", "param"):
                facts.add(node)
    walk(a)
    for e in a.get("endpoints") or []:
        if e.get("method"):
            facts.add(f"{e['method']} {e['path']}")
    ranges = [x["lines"] for k in ("rules", "messages", "merges") for x in a.get(k) or []]
    return facts, ranges


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_answers_derivable_from_bundle(key, tmp_path, capsys):
    """node 3 answers from the bundle only: every fact a reference answer names is in the bundle next.py printed
    for that class at that point, every cited line range inside a source part the bundle shows."""
    model, app = APPS[key]
    design = discovered(model, tmp_path)
    missing = []
    while True:
        b = bundle(model, design, capsys)
        if b["status"] == "ALL_DONE":
            break
        cls = b["program"].rsplit(".", 1)[-1]
        a = answer(app, cls)
        text = json.dumps(b, ensure_ascii=False)
        facts, ranges = _cited(a)
        missing += [f"{cls}: {x}" for x in sorted(facts) if json.dumps(x, ensure_ascii=False) not in text]
        parts = {b["program"]: b["source"], **{d["unit"]: d["source"] for d in b["delegates"]}}
        for ln in ranges:
            if not any(p["lines"][0] <= ln["from"] <= ln["to"] <= p["lines"][1] for p in parts.get(ln["unit"], [])):
                missing.append(f"{cls}: lines {ln}")
        code, out = place(model, design, a, tmp_path, capsys)
        assert code == 0, out
    assert not missing, "\n".join(missing)
