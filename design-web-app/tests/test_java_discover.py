"""java_discover.py: the Java discovery (design spec §5): resources, operations and entities of the page variant,
the `SOURCE:` line of discover.py, and the questions discovery cannot settle."""
import copy
import json
import sys

import pytest

from conftest import CAFE, DT7, FIX, JAVA_FIX, PBW, SKILL

sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import java_discover  # noqa: E402
import validate  # noqa: E402

DTP = "cls:com.ibm.websphere.samples.daytrader."
SIG = "#register(String,String,String,String,String,String,BigDecimal)"
SYN = JAVA_FIX / "synthetic"


def _run(model, tmp_path):
    return java_discover.JavaDiscovery(discover.Export(model), tmp_path / "design").run()


def _ops(docs):
    return [(r, o) for r in docs["resources.json"]["resources"] for o in r["operations"]]


def _qids(docs):
    return {q["id"]: q for q in docs["decisions.json"]["questions"]}


def test_dt7_register_operation(tmp_path):
    docs = _run(DT7, tmp_path)
    reg = [(r, o) for r, o in _ops(docs) if o["call"]["routine"].endswith(SIG) or o["call"].get("interface", "").endswith(SIG)]
    assert len(reg) == 1, "the JSF and the JSP paths run one operation"
    r, o = reg[0]
    call = o["call"]
    assert call["routine"] == DTP + "TradeAction" + SIG
    assert call["interface"] == DTP + "TradeServices" + SIG
    assert call["unit"] == DTP + "TradeAction"
    assert len(o["request"]) == 7
    names = [q["name"] for q in o["request"]]
    assert [p["from"] for p in call["params"]] == [f"request.{n}" for n in names]
    fields = {q["field"] for q in o["request"]}
    assert DTP + "web.jsf.TradeAppJSF#money" in fields and DTP + "web.jsf.TradeAppJSF#userID" in fields
    assert call["returns"] == {"type": DTP + "entities.AccountDataBean", "collection": False}
    assert "program" not in o and "conversation" not in o and "paging" not in o
    # the entity it returns groups it; the stores its implementations touch are listed
    assert r["store"] == DTP + "entities.AccountDataBean"
    assert {(s["store"], s["access"]) for s in o["stores"]} >= {(DTP + "entities.AccountDataBean", "write"),
                                                                 (DTP + "entities.AccountProfileDataBean", "write")}
    q = _qids(docs)[f"kind_{r['name']}_{o['name']}"]
    assert q["proposal"] == o["kind"] and o["decided_by"] == "discovery-proposal"
    # the draft is written where COBOL discovery writes it
    assert json.loads((tmp_path / "design" / "draft" / "resources.json").read_text()) == docs["resources.json"]
    assert (tmp_path / "design" / "decisions.json").exists()


def test_cafe_existing_endpoints(tmp_path):
    docs = _run(CAFE, tmp_path)
    eps = [o for _, o in _ops(docs) if o.get("endpoint")]
    assert len(eps) == 4
    assert {(o["endpoint"]["method"], o["endpoint"]["path"]) for o in eps} == {
        ("GET", "/coffees"), ("POST", "/coffees"), ("GET", "/coffees/{id}"), ("DELETE", "/coffees/{id}")}
    assert all(o["call"]["routine"].startswith("cls:cafe.web.rest.CafeResource#") for o in eps)
    kinds = {(o["endpoint"]["method"], o["endpoint"]["path"]): o["kind"] for o in eps}
    assert kinds[("GET", "/coffees")] == "list" and kinds[("DELETE", "/coffees/{id}")] == "delete"
    # the page's bean reaches them through an HTTP client: no operation until judged, a question per routine
    qs = _qids(docs)
    http = [q for q in qs.values() if q["id"].startswith("endpoint_cafe_")]
    assert http and all(q["proposal"] is None for q in http)


def test_single_form_is_no_admin(tmp_path):
    """An admin proposal needs another form: with one form, "changes data no other form's operation uses" is
    vacuous (cafe, once its HTTP calls are linked to the endpoints they reach)."""
    ex = discover.Export(CAFE)
    jd = java_discover.JavaDiscovery(ex, tmp_path / "design")
    docs = jd.run()
    ops = {o["call"]["routine"].rsplit("#", 1)[1]: o["call"]["routine"] for _, o in _ops(docs)}
    for q in [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("endpoint_cafe_")]:
        rid = q["model_ids"][0]
        name = rid.rsplit("#", 1)[1]
        jd.linked[("routine", rid)] = [ops[x] for x in ops if x.split("(")[0].lower().startswith(
            {"getAllCoffees()": "getall", "addCoffee()": "create", "removeCoffee(String)": "delete"}.get(name, "-"))]
    jd.form_pass(docs)
    forms = docs["screens.json"]["forms"]
    assert len(forms) == 1 and forms[0]["entries"] and all(e["operation"] for e in forms[0]["entries"])
    assert not forms[0].get("admin")
    assert not [q for q in docs["decisions.json"]["questions"] if q["id"].startswith("admin_")]


def test_entities_from_jpa(tmp_path):
    docs = _run(DT7, tmp_path)
    ents = {e["table"]: e for e in docs["entities.json"]["entities"]}
    assert {t: e["primary_key"] for t, e in ents.items()} == {
        "accountejb": ["accountid"], "accountprofileejb": ["userid"], "holdingejb": ["holdingid"],
        "orderejb": ["orderid"], "quoteejb": ["symbol"]}
    assert ents["quoteejb"]["store"] == ents["quoteejb"]["record"] == DTP + "entities.QuoteDataBean"
    holding = ents["holdingejb"]
    # a many-to-one keeps its join column, and is a relation decision with a question
    assert "account_accountid" in {c["name"] for c in holding["columns"]}
    assert any(d["kind"] == "relation" for d in holding["decisions"])
    assert "relation_holdingejb_account_accountid" in _qids(docs)


def test_source_line_first(tmp_path, capsys):
    code = discover.main(["--model", str(DT7), "--design", str(tmp_path / "d")])
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "SOURCE: java"
    assert code == 0, "\n".join(out)
    assert out[-1] == "VALID: 5 documents (draft)"


def test_cobol_source_line(tmp_path, capsys):
    app = FIX / "carddemo"
    code = discover.main(["--model", str(app / "model"), "--project", str(app / "project"),
                          "--design", str(tmp_path / "d")])
    out = capsys.readouterr().out.splitlines()
    assert code == 0 and out[0] == "SOURCE: cobol" and out[1].startswith("DISCOVERED: ")


def test_unresolved_bean_gives_question(tmp_path, capsys):
    # DT7: a JSP page names request attributes the model ties to no class
    qs = _qids(_run(DT7, tmp_path))
    assert qs["bean_account_jsp_results"]["proposal"] is None
    # synthetic: an EL root naming no bean, a bean class with no such routine; nothing crashes, the drafts validate
    code = discover.main(["--model", str(SYN / "beans" / "model"), "--design", str(tmp_path / "s")])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out)
    docs = json.loads((tmp_path / "s" / "decisions.json").read_text())
    qs = {q["id"]: q for q in docs["questions"]}
    assert qs["bean_orders_xhtml_ghost"]["proposal"] is None
    assert qs["bean_orders_xhtml_shop"]["proposal"] is None
    assert "shop.missing" in qs["bean_orders_xhtml_shop"]["question"]
    res = json.loads((tmp_path / "s" / "draft" / "resources.json").read_text())
    assert sorted(o["call"]["routine"] for r in res["resources"] for o in r["operations"]) == [
        "cls:app.svc.Orders#cancel(String)", "cls:app.svc.Orders#place(String,int)"]


def test_unresolved_param_is_a_draft_question(tmp_path):
    """A parameter the web class computes with no single literal, or a property no form running the call types,
    gets a param_<operation>_<name> question with no proposal (G1 fix round 1: secure by default, it replaces the
    Task 4 request.<name> proposal; once approved, the cross-checks refuse the null unless the operation is listed
    in not_available, test_page_variant_cross). One literal is `literal:<value>`."""
    code = discover.main(["--model", str(SYN / "beans" / "model"), "--design", str(tmp_path / "s")])
    assert code == 0
    res = json.loads((tmp_path / "s" / "draft" / "resources.json").read_text())
    ops = {o["name"]: (j, o) for j, o in enumerate(res["resources"][0]["operations"])}
    j, place = ops["place"]
    # no field of the page types Shop#item, and `Config.mode` is no value the model resolves: both null, asked
    assert {p["name"]: p["from"] for p in place["call"]["params"]} == {"item": None, "mode": None}
    assert place["request"] == []
    assert ops["cancel"][1]["call"]["params"] == [{"name": "code", "type": "text", "from": "literal:X1"}]
    assert ops["cancel"][1]["request"] == []
    qs = {q["id"]: q for q in json.loads((tmp_path / "s" / "decisions.json").read_text())["questions"]}
    assert qs["param_place_mode"]["proposal"] is None and qs["param_place_item"]["proposal"] is None
    assert qs["param_place_mode"]["path"] == f"/resources/0/operations/{j}/call/params/1/from"
    # the schemas take a null source (a draft's question; once approved, the cross-checks say when it may stay)
    docs = copy.deepcopy(json.loads((JAVA_FIX / "design-min" / "resources.json").read_text()))
    docs["resources"][0]["operations"][0]["call"]["params"][0]["from"] = None
    assert validate._schema_lines(validate._schemas(True)["resources.json"], "resources.json", docs) == []
    assert validate._schema_lines(validate._schemas(False)["resources.json"], "resources.json", docs) == []


def test_interface_through_extended_interface(tmp_path):
    """A class reached directly whose interface extends the contract interface runs the same operation as the
    facade implementing that contract (one identity: call.interface)."""
    ops = [o for _, o in _ops(_run(DT7, tmp_path))
           if any(o["call"].get(k, "").endswith("#getHoldings(String)") for k in ("routine", "interface"))]
    assert len(ops) == 1
    assert ops[0]["call"]["interface"] == DTP + "TradeServices#getHoldings(String)"
    assert ops[0]["call"]["routine"] == DTP + "TradeAction#getHoldings(String)"


def test_plain_value_param_is_a_null_question(tmp_path):
    """G1 fix round 1 (replaces the Task 4 ruling): an unresolved parameter of a plain value type is null with a
    param_* question with no proposal (flagged), never a silent request field. An object the web class builds from
    the page's data (`new AccountProfileDataBean(...)`) is a request object of its class, with no question
    (controller ruling 3)."""
    docs = _run(DT7, tmp_path)
    qs = _qids(docs)
    buy = next(o for _, o in _ops(docs) if o["call"]["routine"] == DTP + "TradeAction#buy(String,String,double,int)")
    froms = {p["name"]: p["from"] for p in buy["call"]["params"]}
    assert froms["symbol"] is None and froms["quantity"] is None
    assert not [q for q in buy["request"] if q["name"] in ("symbol", "quantity")]
    assert qs["param_buy_symbol"]["proposal"] is None
    upd = next(o for _, o in _ops(docs) if o["call"]["routine"].endswith("#updateAccountProfile(AccountProfileDataBean)"))
    assert upd["call"]["params"][0]["from"] == "request.account_profile_data"
    assert upd["request"] == [{"name": "account_profile_data", "field": None}]
    assert "param_update_account_profile_account_profile_data" not in qs


def test_double_and_boolean_columns(tmp_path):
    """Ruling: Java double/float are `double` columns, boolean is `boolean`."""
    ents = {e["table"]: e for e in _run(DT7, tmp_path / "dt7")["entities.json"]["entities"]}
    assert next(c for c in ents["quoteejb"]["columns"] if c["name"] == "volume")["type"] == {"sql": "double"}
    ents = {e["table"]: e for e in _run(PBW, tmp_path / "pbw")["entities.json"]["entities"]}
    inv = {c["name"]: c["type"] for c in ents["inventory"]["columns"]}
    assert inv["price"] == {"sql": "double"} and inv["ispublic"] == {"sql": "boolean"}


def test_getter_chain_binds_the_nested_property(tmp_path):
    """`loginInfo.getEmail()` on a bean property typed by a model class binds the nested property
    (LoginInfo#email, request.email), never the object property itself."""
    docs = _run(PBW, tmp_path)
    res = next(r for r in docs["resources.json"]["resources"] if r["name"] == "customers")
    ops = {o["name"]: o for o in res["operations"]}
    w = "cls:com.ibm.websphere.samples.pbw.war."
    verify = ops["verify_user_and_password"]
    assert verify["request"] == [{"name": "email", "field": w + "LoginInfo#email"},
                                 {"name": "password", "field": w + "LoginInfo#password"}]
    assert [p["from"] for p in verify["call"]["params"]] == ["request.email", "request.password"]
    assert ops["get_customer"]["request"] == [{"name": "email", "field": w + "LoginInfo#email"}]
    assert all(q["field"] != w + "AccountBean#loginInfo" for o in ops.values() for q in o["request"])


def test_other_member_call_is_unresolved():
    """Any other member call on a property is unresolved (a param_* question decides it)."""
    fields = {"loginInfo": "cls:a.B#loginInfo", "name": "cls:a.B#name"}
    assert java_discover.arg_source("name.trim()", fields) is None
    assert java_discover.arg_source("loginInfo.check(x)", fields) is None
    assert java_discover.arg_source("new BigDecimal(name)", fields) == ("request", "name", "cls:a.B#name")


def test_register_cites_both_web_paths(tmp_path):
    reg = next(o for _, o in _ops(_run(DT7, tmp_path)) if o["call"]["routine"].endswith(SIG))
    assert any(m.startswith(DTP + "web.TradeServletAction#doRegister(") for m in reg["model_ids"])
    assert DTP + "web.jsf.TradeAppJSF#register()" in reg["model_ids"]


# ------------------------------------------------------------------------------------- forms (Task 5)

def _forms(docs):
    return docs["screens.json"]["forms"]


def _form_with(docs, screen):
    hits = [f for f in _forms(docs) if screen in f["screens"]]
    assert len(hits) == 1, f"{screen} is in {len(hits)} forms"
    return hits[0]


def _opref(docs, routine_suffix):
    return next(f"{r['name']}.{o['name']}" for r, o in _ops(docs)
                if o["call"]["routine"].endswith(routine_suffix) or o["call"].get("interface", "").endswith(routine_suffix))


def test_template_is_no_form(tmp_path):
    """A page other pages only use as a template is no form: its elements are part of each page using it."""
    docs = _run(PBW, tmp_path)
    tpl = "screen:/WEB-INF/PlantTemplate.xhtml"
    assert not [f for f in _forms(docs) if tpl in f["screens"]]
    left = [x for x in docs["resources.json"]["left_out"] if x.get("page") == tpl]
    assert len(left) == 1 and "template" in left[0]["reason"]
    # the template's banner command (shopping) runs an operation on every page using it
    cart = _form_with(docs, "screen:/cart.xhtml")
    ref = _opref(docs, "#getItemsByCategory(int)")
    assert ref in {e["operation"] for e in cart["entries"]}
    assert all(f["layout"] == "page" and "keys" not in f for f in _forms(docs))


def test_composite_is_no_form(tmp_path):
    """A JSF composite component (a page under resources/<library>/ declaring its interface) is no form: its
    elements are part of the page using its tag."""
    docs = _run(CAFE, tmp_path)
    comp = "screen:/resources/components/inputPrice.xhtml"
    assert not [f for f in _forms(docs) if comp in f["screens"]]
    assert [x for x in docs["resources.json"]["left_out"] if x.get("page") == comp]
    index = _form_with(docs, "screen:/index.xhtml")
    assert "getprice" in {x["element"] for x in index["fields"]}
    # its commands reach the REST API through an HTTP client: their entries wait for judgment (no operation yet)
    assert index["entries"] and all(e["operation"] is None for e in index["entries"])


def test_shared_operations_merge_question(tmp_path):
    """Two pages whose commands run the same operations are one form, named after the page with the most fields,
    with a merge_<form> question citing both pages and the shared operations."""
    docs = _run(SYN / "pages" / "model", tmp_path)
    form = _form_with(docs, "screen:/edit.xhtml")
    assert form["screens"] == ["screen:/edit.xhtml", "screen:/edit_full.xhtml"]
    assert form["name"] == "edit_full"
    q = _qids(docs)["merge_edit_full"]
    assert q["kind"] == "grouping" and q["path"] == f"/forms/{_forms(docs).index(form)}"
    assert q["proposal"] == {"pages": ["screen:/edit.xhtml", "screen:/edit_full.xhtml"],
                             "operations": [_opref(docs, "Notes#save(String,String)")]}
    assert {"screen:/edit.xhtml", "screen:/edit_full.xhtml"} <= set(q["model_ids"])
    assert [a["label"] for a in form["actions"]] == ["Save"]
    # Bean Validation on the bound property: a length rule with the annotation's message
    rules = {(r["field"], r["screen"], r["kind"]): r for r in form["rules"]}
    assert rules[("name", "screen:/edit_full.xhtml", "length")]["params"] == {"max": 20}
    assert rules[("name", "screen:/edit_full.xhtml", "length")]["message"] == "Too long"
    assert rules[("name", "screen:/edit.xhtml", "required")]["origin"] == "page"


def test_admin_proposal(tmp_path):
    """The form whose operations rebuild the data (resetTrade deletes rows of every entity) is kept, marked
    admin with an admin_<form> question; an ordinary form is not."""
    docs = _run(DT7, tmp_path)
    ref = _opref(docs, "#resetTrade(boolean)")
    forms = [f for f in _forms(docs) if ref in {e["operation"] for e in f["entries"]}]
    assert forms and all(f.get("admin") is True for f in forms)
    qs = _qids(docs)
    for f in forms:
        q = qs[f"admin_{f['name']}"]
        assert q["proposal"] is True and q["path"] == f"/forms/{_forms(docs).index(f)}/admin"
    # configuration: a page whose command sets the application's configuration (static setters) is admin too
    assert _form_with(docs, "screen:/config.xhtml").get("admin") is True
    assert "admin" not in _form_with(docs, "screen:/register.xhtml")


def test_page_rules(tmp_path):
    """The page's checks are rules of origin page, citing the page element."""
    docs = _run(DT7, tmp_path)
    form = _form_with(docs, "screen:/register.xhtml")
    rules = [r for r in form["rules"] if r["field"] == "fullname" and r["screen"] == "screen:/register.xhtml"]
    assert {(r["kind"], json.dumps(r["params"], sort_keys=True)) for r in rules} == {
        ("required", "{}"), ("length", '{"max": 30, "min": 1}')}
    assert all(r["origin"] == "page" and r["evidence"] == ["ev:a393ba335af2"] and r["message"] is None
               and "screen:/register.xhtml" in r["model_ids"] for r in rules)
    field = next(x for x in form["fields"] if x["name"] == "fullname")
    assert field["binding"] == DTP + "web.jsf.TradeAppJSF#fullname" and field["length"] == 30 and field["input"]
    # the command's operation is an entry, its button an action
    ref = _opref(docs, SIG)
    entry = next(e for e in form["entries"] if e["operation"] == ref)
    assert {"label": "Register", "entry": entry["name"]} in [{k: a[k] for k in ("label", "entry")}
                                                             for a in form["actions"]]
    # a JSP form posting to a front controller waits for judgment: its entry has no operation yet
    jsp = _form_with(docs, "screen:/register.jsp")
    assert jsp["entries"] and all(e["operation"] is None for e in jsp["entries"])


def test_beanless_page(tmp_path):
    """Review Focus 5: a page with no bean that only includes other pages is a menu when it links to forms, else
    left out with a question; never a form with no fields."""
    docs = _run(SYN / "pages" / "model", tmp_path)
    shell = _form_with(docs, "screen:/shell.xhtml")
    assert shell["kind"] == "menu" and shell["entries"] == []
    assert [(n["label"], n["to"]) for n in shell["navigation"]] == [("Edit", "edit_full")]
    assert not [f for f in _forms(docs) if "screen:/lonely.xhtml" in f["screens"]]
    left = {x["page"]: x for x in docs["resources.json"]["left_out"] if "page" in x}
    assert set(left) == {"screen:/lonely.xhtml", "screen:/frag.xhtml"}
    q = _qids(docs)["left_out_lonely"]
    assert q["document"] == "resources.json"
    assert docs["resources.json"]["left_out"][int(q["path"].rsplit("/", 1)[1])]["page"] == "screen:/lonely.xhtml"
    assert not [f for f in _forms(docs) if f["kind"] == "form" and not f["fields"] and not f["entries"]]


def test_messages_from_action_methods(tmp_path):
    """The literal texts an action method shows through a property the page prints are messages of the operations
    it runs."""
    docs = _run(DT7, tmp_path)
    msgs = [m for m in docs["resources.json"]["messages"]
            if m["text"] == "Registration operation failed, your passwords did not match"]
    assert len(msgs) == 1
    m = msgs[0]
    assert m["program"] == DTP + "web.jsf.TradeAppJSF" and m["field"] == DTP + "web.jsf.TradeAppJSF#results"
    assert _opref(docs, SIG) in m["operations"] and m["condition"] is None
    assert any(x["text"] == "Registration operation succeeded; Account {account_id} has been created."
               for x in docs["resources.json"]["messages"])
    assert "messages_trade_app_jsf" in _qids(docs)


def test_form_pass_reruns(tmp_path):
    """form_pass() runs again on the drafts (Task 6 after the front-controller bundles): the same forms and the
    same questions, none twice."""
    d = java_discover.JavaDiscovery(discover.Export(DT7), tmp_path / "design")
    docs = d.run()
    before = copy.deepcopy(docs)
    again = d.form_pass(docs)
    assert again["screens.json"] == before["screens.json"]
    assert [q["id"] for q in again["decisions.json"]["questions"]] == [
        q["id"] for q in before["decisions.json"]["questions"]]


@pytest.mark.parametrize("model", [DT7, PBW, CAFE], ids=["dt7", "pbw", "cafe"])
def test_drafts_valid(model, tmp_path, capsys):
    code = discover.main(["--model", str(model), "--design", str(tmp_path / "d")])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out[-30:])
    assert validate.main(["--draft", "--design", str(tmp_path / "d" / "draft"), "--model", str(model)]) == 0
    screens = json.loads((tmp_path / "d" / "draft" / "screens.json").read_text())
    res = json.loads((tmp_path / "d" / "draft" / "resources.json").read_text())
    pages = {sid for sid, s in discover.Export(model).screens.items() if s.get("layout") == "page"}
    placed = [s for f in screens["forms"] for s in f["screens"]] + [x["page"] for x in res["left_out"] if "page" in x]
    assert sorted(placed) == sorted(pages), "every page is in exactly one form or left out"


# ------------------------------------------------------------------------------------- fix round 1

def _syn_drafts(tmp_path, capsys):
    code = discover.main(["--model", str(SYN / "pages" / "model"), "--design", str(tmp_path / "d")])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out[-20:])
    return {n: json.loads((tmp_path / "d" / ("decisions.json" if n == "decisions.json" else f"draft/{n}")).read_text())
            for n in ("screens.json", "resources.json", "decisions.json")}


def _rules(docs, screen, field):
    form = _form_with(docs, screen)
    return [r for r in form["rules"] if r["field"] == field and r["screen"] == screen]


def test_one_sided_range(tmp_path, capsys):
    """@Min alone is a range with only its minimum; @Min with @Max on one property is one range rule. The drafts
    stay valid."""
    docs = _syn_drafts(tmp_path, capsys)
    qty = [r for r in _rules(docs, "screen:/limits.xhtml", "qty") if r["kind"] == "range"]
    assert [r["params"] for r in qty] == [{"min": 0}]
    size = [r for r in _rules(docs, "screen:/limits.xhtml", "size") if r["kind"] == "range"]
    assert [r["params"] for r in size] == [{"min": 1, "max": 9}]
    assert size[0]["message"] == "1 to 9"


def test_bundle_key_message_is_asked(tmp_path, capsys):
    """A Bean Validation message that is a resource bundle key (`{x.y}`) is no client text: the rule has no message
    and a message_<form>_<field> question proposes the program's message as returned."""
    docs = _syn_drafts(tmp_path, capsys)
    rule = next(r for r in _rules(docs, "screen:/limits.xhtml", "ref") if r["kind"] == "required")
    assert rule["message"] is None
    form = _form_with(docs, "screen:/limits.xhtml")
    q = {x["id"]: x for x in docs["decisions.json"]["questions"]}[f"message_{form['name']}_ref"]
    assert q["kind"] == "rule" and q["proposal"]["message"] is None and q["proposal"]["keep"] is True
    i = docs["screens.json"]["forms"].index(form)
    assert q["path"] == f"/forms/{i}/rules/{form['rules'].index(rule)}"


def test_pattern_javascript_cannot_read(tmp_path, capsys):
    """A @Pattern JavaScript does not read the same way (a lookbehind, a Python named group) gives no client rule:
    the check stays on the server."""
    docs = _syn_drafts(tmp_path, capsys)
    for field in ("code", "area"):
        assert not [r for r in _rules(docs, "screen:/limits.xhtml", field) if r["kind"] == "pattern"], field


def test_menu_has_no_fields(tmp_path, capsys):
    """A page showing a value but reaching no operation stays a form (no entries, no actions); a menu has no fields
    and no lists."""
    docs = _syn_drafts(tmp_path, capsys)
    show = _form_with(docs, "screen:/show.xhtml")
    assert show["kind"] == "form" and show["entries"] == [] and show["actions"] == [] and show["fields"]
    assert all(not f["fields"] and not f["lists"] for f in docs["screens.json"]["forms"] if f["kind"] == "menu")


PBWP = "cls:com.ibm.websphere.samples.pbw."


def test_session_scoped_service(tmp_path):
    """A session-scoped or stateful service class keeps per-user state in the HTTP session: call.session."""
    ops = [o for _, o in _ops(_run(PBW, tmp_path))]
    cart = [o for o in ops if o["call"]["unit"] == PBWP + "bean.ShoppingCartBean"]
    assert cart and all(o["call"].get("session") is True for o in cart)
    assert all("session" not in o["call"] for o in ops if o["call"]["unit"] != PBWP + "bean.ShoppingCartBean")


def test_server_source_of_session_getter(tmp_path):
    """createOrder(..., shoppingCart.getItems()): the cart the operation calls gives its items on the server."""
    docs = _run(PBW, tmp_path)
    o = next(o for _, o in _ops(docs) if o["call"]["routine"].endswith("#createOrder(String,String,String,String,"
                                                                       "String,String,String,String,String,String,"
                                                                       "String,String,String,String,String,String,"
                                                                       "String,String,String,String,int,Collection)"))
    items = o["call"]["params"][-1]
    assert items["from"] == f"server.{PBWP}bean.ShoppingCartBean#getItems()"
    assert not [q for q in _qids(docs) if q.startswith("param_") and q.endswith("_items")]


def test_built_object_is_a_request_object(tmp_path):
    """addItem(item), item = new Inventory(...) built from the page's data: a request object of that class."""
    docs = _run(PBW, tmp_path)
    o = next(o for _, o in _ops(docs) if o["call"]["routine"] == PBWP + "bean.ShoppingCartBean#addItem(Inventory)")
    prm = o["call"]["params"][0]
    assert prm["type"] == PBWP + "jpa.Inventory" and prm["from"] == "request.item"
    assert o["request"] == [{"name": "item", "field": None}]
    assert not [q for q in _qids(docs) if q.startswith("param_add_item")]


def test_server_source_of_static_configuration(tmp_path):
    """TradeConfig.orderProcessingMode: a static value of a non-web class, read through its static getter."""
    docs = _run(DT7, tmp_path)
    for name in ("buy", "sell"):
        o = next(o for _, o in _ops(docs) if o["call"].get("interface", "").startswith(DTP + f"TradeServices#{name}("))
        mode = o["call"]["params"][-1]
        assert mode["from"] == f"server.{DTP}util.TradeConfig#getOrderProcessingMode()", name
        assert "order_processing_mode" not in [x["name"] for x in o["request"]]
    assert not [q for q in _qids(docs) if q.endswith("_order_processing_mode")]


def test_arguments_read_from_args():
    """A call's arguments are its `args` (codemap's full text of each, in order); `expr` (cut at 160 characters) is
    read only for an export without them."""
    cut = {"expr": "cart.submit(a, b, c...", "args": ["a", "b", "cart.getLines()"]}
    assert java_discover.args_of(cut) == ["a", "b", "cart.getLines()"]
    assert java_discover.args_of({"expr": "x.f(\"a, b\", g(1, 2))"}) == ['"a, b"', "g(1, 2)"]
    assert java_discover.args_of({"expr": "cart.submit(a, b, c..."}) is None
    assert java_discover.args_of({"expr": "x.f(wrong)", "args": []}) == []


def test_fixtures_carry_call_args():
    units = json.loads((PBW / "model.json").read_text())["files"]["units"]
    u = json.loads((PBW / units[PBWP + "war.AccountBean"]).read_text())
    call = next(c for r in u["routines"] for c in r.get("calls") or []
                if c["target"].startswith(PBWP + "bean.ShoppingCartBean#createOrder("))
    assert len(call["args"]) == 22 and call["args"][-1].replace(" ", "").replace("\n", "").replace("\t", "") \
        == "shoppingCart.getItems()"


# ------------------------------------------------------------------------------------- G1: identity, multi-page state

IDN = SYN / "identity" / "model"
ACC = "cls:app.svc.Accounts#"


def _idn(tmp_path, capsys):
    code = discover.main(["--model", str(IDN), "--design", str(tmp_path / "d")])
    out = capsys.readouterr().out.splitlines()
    assert code == 0, "\n".join(out[-20:])
    return {n: json.loads((tmp_path / "d" / ("decisions.json" if n == "decisions.json" else f"draft/{n}")).read_text())
            for n in ("screens.json", "resources.json", "decisions.json")}


def _idn_op(docs, routine):
    return next(o for _, o in _ops(docs) if o["call"]["routine"] == ACC + routine)


def test_session_attribute_is_never_a_request_field(tmp_path, capsys):
    """An argument read from the HTTP session (`session.getAttribute(..)` on a parameter typed HttpSession,
    `req.getSession().getAttribute(..)` on one typed HttpServletRequest) is who the user is: never a value the
    client sends. The model shows no operation the attribute is set from, so its source is null and its param_*
    question has no proposal (flagged)."""
    docs = _idn(tmp_path, capsys)
    qs = _qids(docs)
    for routine, q in (("history(String)", "param_history_uid"), ("audit(String)", "param_audit_uid")):
        o = _idn_op(docs, routine)
        assert o["call"]["params"][0]["from"] is None and o["request"] == [], routine
        assert qs[q]["proposal"] is None and "session" in qs[q]["question"], q


def test_remote_user_and_principal_are_flagged(tmp_path, capsys):
    """`req.getRemoteUser()` and a value of a java.security.Principal are the container's user: null, flagged."""
    docs = _idn(tmp_path, capsys)
    qs = _qids(docs)
    for routine, q in (("remote(String)", "param_remote_user"), ("owner(String)", "param_owner_who")):
        o = _idn_op(docs, routine)
        assert o["call"]["params"][0]["from"] is None and o["request"] == [], routine
        assert qs[q]["proposal"] is None, q


def test_session_bean_property_is_state_set_by_its_operation(tmp_path, capsys):
    """`login.getUser().getId()` where `login` is a @SessionScoped bean whose signIn() runs the login operation and
    writes `user` (the type login returns): state.user_id, with state_to on the login operation (the returned
    type's field). The values typed on the page that runs login stay request fields."""
    docs = _idn(tmp_path, capsys)
    prof = _idn_op(docs, "profile(String)")
    assert prof["call"]["params"][0]["from"] == "state.user_id" and prof["request"] == []
    login = _idn_op(docs, "login(String,String)")
    assert login["state_to"] == [{"name": "user_id", "from": "cls:app.svc.User#id"}]
    assert [p["from"] for p in login["call"]["params"]] == ["request.name", "request.password"]
    assert _qids(docs)["param_profile_uid"]["proposal"] == "state.user_id"


def test_flow_bean_values_are_state(tmp_path, capsys):
    """A @FlowScoped bean's properties typed on three earlier pages and passed by the page running the command:
    state.<name> x 3, each set by the page step that types it (the form field's state_to); no request field."""
    docs = _idn(tmp_path, capsys)
    book = _idn_op(docs, "book(String,String,String)")
    assert [p["from"] for p in book["call"]["params"]] == ["state.origin", "state.destination", "state.deadline"]
    assert book["request"] == []
    kept = {(f["screens"][0], fl["binding"], fl.get("state_to")) for f in docs["screens.json"]["forms"]
            for fl in f["fields"] if fl.get("state_to")}
    assert kept == {(f"screen:/trip/{p}.xhtml", f"cls:app.web.Wizard#{p}", p) for p in ("origin", "destination", "deadline")}
    qs = _qids(docs)
    assert all(qs[f"param_book_{p}"]["proposal"] == f"state.{p}" for p in ("origin", "destination", "deadline"))


def test_input_whose_setter_writes_the_field(tmp_path, capsys):
    """A page input bound to property P (no field of its own) whose setter writes field F types what an argument
    read through F carries in the same request: request.<P>, bound to that input (not flagged)."""
    docs = _idn(tmp_path, capsys)
    ship = _idn_op(docs, "ship(int)")
    assert ship["call"]["params"][0]["from"] == "request.method_name"
    assert ship["request"] == [{"name": "method_name", "field": "cls:app.web.Shipping#getMethodName()"}]
    assert "param_ship_method" not in _qids(docs)


def test_kept_value_typed_through_a_converting_setter(tmp_path):
    """A session-scoped bean's property no page binds, written by the setter of a property an earlier page types:
    state.<name> kept by that page's input (Plants by WebSphere checkout's shipping method), never flagged."""
    docs = _run(PBW, tmp_path)
    o = next(o for _, o in _ops(docs) if o["call"]["routine"].startswith(PBWP + "bean.ShoppingCartBean#createOrder("))
    prm = next(p for p in o["call"]["params"] if p["name"] == "shippingMethod")
    assert prm["from"] == "state.order_info_shipping_method_name"
    kept = [fl for f in docs["screens.json"]["forms"] for fl in f["fields"]
            if fl.get("state_to") == "order_info_shipping_method_name"]
    assert [fl["binding"] for fl in kept] == [PBWP + "war.OrderInfo#getShippingMethodName()"]
    assert _qids(docs)["param_create_order_shipping_method"]["proposal"] == "state.order_info_shipping_method_name"


def test_unresolved_arguments_are_flagged_never_request(tmp_path, capsys):
    """Secure by default: an argument that resolves to no value the form running the call types, no literal, no
    state and no server value is never proposed request.<name>: its param_* question has no proposal (flagged).
    A static faces-context chain to the container's user, a conversion of a kept bean's getter chain, and a servlet
    field no form types all come out null."""
    docs = _idn(tmp_path, capsys)
    qs = _qids(docs)
    for routine, q in (("mine(String)", "param_mine_user"), ("count(String)", "param_count_uid"),
                       ("remember(String)", "param_remember_uid")):
        o = _idn_op(docs, routine)
        assert o["call"]["params"][0]["from"] is None and o["request"] == [], routine
        assert qs[q]["proposal"] is None, q


def test_local_resolved_through_its_init(tmp_path, capsys):
    """G1b: an argument that is a local variable is read as its `init` (the model's routine `locals`), one level:
    `qty = req.getParameter("stockLevel")` -> request.stock_level (named by the request parameter); a local initialised from the session stays flagged; a local
    assigned again after its init is flagged."""
    docs = _idn(tmp_path, capsys)
    qs = _qids(docs)
    restock = _idn_op(docs, "restock(String)")
    assert restock["call"]["params"][0]["from"] == "request.stock_level"
    assert restock["request"] == [{"name": "stock_level", "field": None}]
    for routine, q in (("visit(String)", "param_visit_uid"), ("note(String)", "param_note_text")):
        o = _idn_op(docs, routine)
        assert o["call"]["params"][0]["from"] is None and o["request"] == [], routine
        assert qs[q]["proposal"] is None, q
