"""java_discover.py: the Java discovery (design spec §5): resources, operations and entities of the page variant,
the `SOURCE:` line of discover.py, and the questions discovery cannot settle."""
import copy
import json
import sys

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
    """A parameter the web class computes with no single literal gets a param_<operation>_<name> question (a plain
    value proposed as request.<name>; an object null, x-draft-nullable: the final schema refuses the null). One
    literal is `literal:<value>`."""
    code = discover.main(["--model", str(SYN / "beans" / "model"), "--design", str(tmp_path / "s")])
    assert code == 0
    res = json.loads((tmp_path / "s" / "draft" / "resources.json").read_text())
    ops = {o["name"]: (j, o) for j, o in enumerate(res["resources"][0]["operations"])}
    j, place = ops["place"]
    # ruling: an unresolved plain value (here an int) is proposed as a request field, its question kept
    assert {p["name"]: p["from"] for p in place["call"]["params"]} == {"item": "request.item", "mode": "request.mode"}
    assert place["request"] == [{"name": "item", "field": "cls:app.web.Shop#item"}, {"name": "mode", "field": None}]
    assert ops["cancel"][1]["call"]["params"] == [{"name": "code", "type": "text", "from": "literal:X1"}]
    assert ops["cancel"][1]["request"] == []
    qs = {q["id"]: q for q in json.loads((tmp_path / "s" / "decisions.json").read_text())["questions"]}
    assert qs["param_place_mode"]["proposal"] == "request.mode"
    assert qs["param_place_mode"]["path"] == f"/resources/0/operations/{j}/call/params/1/from"
    # the schemas: a null source passes as a draft only
    docs = copy.deepcopy(json.loads((JAVA_FIX / "design-min" / "resources.json").read_text()))
    docs["resources"][0]["operations"][0]["call"]["params"][0]["from"] = None
    assert validate._schema_lines(validate._schemas(True)["resources.json"], "resources.json", docs) == []
    assert validate._schema_lines(validate._schemas(False)["resources.json"], "resources.json", docs) != []


def test_interface_through_extended_interface(tmp_path):
    """A class reached directly whose interface extends the contract interface runs the same operation as the
    facade implementing that contract (one identity: call.interface)."""
    ops = [o for _, o in _ops(_run(DT7, tmp_path))
           if any(o["call"].get(k, "").endswith("#getHoldings(String)") for k in ("routine", "interface"))]
    assert len(ops) == 1
    assert ops[0]["call"]["interface"] == DTP + "TradeServices#getHoldings(String)"
    assert ops[0]["call"]["routine"] == DTP + "TradeAction#getHoldings(String)"


def test_plain_value_param_is_a_request_proposal(tmp_path):
    """Ruling: an unresolved parameter of a plain value type is drafted request.<name> (a proposal, its param_*
    question kept with that proposal); an object parameter stays null with a null proposal."""
    docs = _run(DT7, tmp_path)
    qs = _qids(docs)
    buy = next(o for _, o in _ops(docs) if o["call"]["routine"] == DTP + "TradeAction#buy(String,String,double,int)")
    froms = {p["name"]: p["from"] for p in buy["call"]["params"]}
    assert froms["symbol"] == "request.symbol" and froms["quantity"] == "request.quantity"
    assert {"name": "symbol", "field": None} in buy["request"]
    assert qs["param_buy_symbol"]["proposal"] == "request.symbol"
    upd = next(o for _, o in _ops(docs) if o["call"]["routine"].endswith("#updateAccountProfile(AccountProfileDataBean)"))
    assert upd["call"]["params"][0]["from"] is None
    assert qs["param_update_account_profile_account_profile_data"]["proposal"] is None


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
