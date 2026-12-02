"""approve.py and openapi.py on the page variant (Java source): design spec §8, §9.

Each application is discovered, judged from its reference answers (tests/fixtures/answers/<app>/), answered by the
Java standing rules (references/java-rules.json, the rule set wf 9's node 3 follows: spec §7) through decide.py,
closed (the questions no rule settles keep their proposal and are flagged) and approved, as node 3 does unattended.
"""
import copy
import io
import json
import shutil
import sys
from contextlib import redirect_stdout

import pytest
import yaml
from openapi_spec_validator import validate as validate_openapi

from conftest import CAFE, DT7, FIX, JAVA_FIX, PBW, SKILL

sys.path.insert(0, str(SKILL / "scripts"))
import approve  # noqa: E402
import decide  # noqa: E402
import discover  # noqa: E402
import next as next_script  # noqa: E402
import openapi  # noqa: E402
import place as place_script  # noqa: E402
import validate  # noqa: E402

ANSWERS = FIX / "answers"
RULES = json.loads((SKILL / "references" / "java-rules.json").read_text())["rules"]
APPS = {"dt7": (DT7, "daytrader7"), "pbw": (PBW, "pbw"), "cafe": (CAFE, "cafe")}
APP_NAME = {"dt7": "DayTrader", "pbw": "Plants by WebSphere", "cafe": "Cafe"}
DTP = "cls:com.ibm.websphere.samples.daytrader."
# G1 secure by default: the flagged lists (and their why) live in the acceptance expectations
EXPECTED_FLAGGED = {k: v["flagged"]["value"] for k, v in json.loads(
    (SKILL / "tests" / "acceptance" / "expected_java_apps.json").read_text()).items() if k != "_why"}


def quiet(fn, *args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = fn(*args)
    return code, buf.getvalue()


def judge(model, app, design):
    """discover.py, then every reference answer placed in next.py's order."""
    code, out = quiet(discover.main, ["--model", str(model), "--design", str(design)])
    assert code == 0, out
    while True:
        code, out = quiet(next_script.main, ["--model", str(model), "--design", str(design)])
        assert code == 0, out
        b = json.loads(out)
        if b["status"] == "ALL_DONE":
            return
        f = design.parent / "answer.json"
        f.write_text((ANSWERS / app / f"{b['program'].rsplit('.', 1)[-1]}.json").read_text())
        code, out = quiet(place_script.main, ["--model", str(model), "--design", str(design), "-i", str(f)])
        assert code == 0, out


def rule_for(q):
    """The first standing rule matching the question id whose `when` holds (rules.json)."""
    p = q.get("proposal")
    for r in RULES:
        if not any(q["id"] == m or q["id"].startswith(m) for m in r["match"]):
            continue
        if r["when"] == "any" or (r["when"] == "proposal" and p is not None) or \
                (r["when"] == "null" and p is None) or (r["when"] == "field" and isinstance(p, str) and p.strip()):
            return r
    raise AssertionError(f"no rule for {q['id']}")


def decide_by_rules(design, app_name):
    """What node 3 does: one decide.py answer per question a rule settles, then close. Returns close's output."""
    doc = json.loads((design / "decisions.json").read_text())
    for q in doc["questions"]:
        r = rule_for(q)
        if r["do"] == "open":
            continue
        answer = json.dumps(app_name) if r["do"] == "app_name" else "true"
        code, out = quiet(decide.main, ["answer", "--design", str(design), "--id", q["id"], "--answer", answer,
                                        "--rule", r["id"], "--why", r["text"]])
        assert code == 0, out
    code, out = quiet(decide.main, ["close", "--design", str(design)])
    assert code == 0, out
    return out


@pytest.fixture(scope="module")
def judged(tmp_path_factory):
    """{app: design folder judged from the reference answers} (made once: discovery and judgment take a while)."""
    out = {}
    for key, (model, app) in APPS.items():
        design = tmp_path_factory.mktemp(key) / "design"
        judge(model, app, design)
        out[key] = design
    return out


def approved(judged, key, tmp_path):
    design = tmp_path / "design"
    shutil.copytree(judged[key], design)
    closed = decide_by_rules(design, APP_NAME[key])
    code, out = quiet(approve.main, ["--model", str(APPS[key][0]), "--design", str(design)])
    return design, closed, code, out


def load(design, name):
    return json.loads((design / name).read_text())


def ops_of(design):
    return {f"{r['name']}.{o['name']}": o for r in load(design, "resources.json")["resources"]
            for o in r["operations"]}


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_approve_java(key, judged, tmp_path):
    design, closed, code, out = approved(judged, key, tmp_path)
    assert code == 0, out
    lines = out.splitlines()
    assert any(x.startswith("APPROVED: ") for x in lines), out
    assert "VALID: 5 documents" in lines
    assert any(x.startswith("OPENAPI: ") and x.endswith("paths)") for x in lines), out
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    validate_openapi(api)
    assert api["info"]["title"] == f"{APP_NAME[key]} API"
    assert validate.validate(design, validate.Model(APPS[key][0])) == []
    S, R = load(design, "screens.json"), load(design, "resources.json")
    # every page is in one form or left out; no form twice
    names = [f["name"] for f in S["forms"]]
    assert len(names) == len(set(names))
    screens = [s for f in S["forms"] for s in f["screens"]]
    assert len(screens) == len(set(screens))
    # every operation is in the API, by its opRef
    refs = {op["x-operation"] for p in api["paths"].values() for op in p.values()}
    assert refs == set(ops_of(design))
    # only the questions no rule settles are flagged
    flagged = sorted(x.split(": ", 1)[1] for x in closed.splitlines() if x.startswith("FLAGGED: "))
    expect = {"dt7": EXPECTED_FLAGGED["dt7"],
              "pbw": EXPECTED_FLAGGED["pbw"],
              "cafe": ["param_create_coffee_uri_info"]}[key]
    assert flagged == expect


def test_dt7_twins_one_form(judged, tmp_path):
    """Judgment merges overlap discovery merges (register.xhtml with register.jsp and its Img twin): one form."""
    design, _, code, out = approved(judged, "dt7", tmp_path)
    assert code == 0, out
    S = load(design, "screens.json")
    for page in ("register", "welcome", "account", "tradehome", "portfolio", "order"):
        forms = [f for f in S["forms"] if {f"screen:/{page}.jsp", f"screen:/{page}.xhtml"} & set(f["screens"])]
        assert len(forms) == 1, page
        assert {f"screen:/{page}.jsp", f"screen:/{page}Img.jsp", f"screen:/{page}.xhtml"} <= set(forms[0]["screens"])
        ops = [e["operation"] for e in forms[0]["entries"]]
        assert len(ops) == len(set(ops)), f"{page}: one entry per operation"
        entries = {e["name"] for e in forms[0]["entries"]}
        assert all(a["entry"] in entries for a in forms[0]["actions"])
    reg = next(f for f in S["forms"] if "screen:/register.xhtml" in f["screens"])
    op = ops_of(design)[next(e["operation"] for e in reg["entries"] if e["name"] == "register")]
    assert op["call"]["interface"] == DTP + "TradeServices#register(String,String,String,String,String,String," \
                                            "BigDecimal)"
    assert len(op["request"]) == 7
    assert any(r["origin"] == "program" and r["field"] == "confirm_passwd" for r in reg["rules"])
    assert [f["name"] for f in S["forms"] if f.get("admin")], "the configuration pages are kept, marked admin"
    # every merged-away name now leads to the form it joined
    for f in S["forms"]:
        assert all(n["to"] in {g["name"] for g in S["forms"]} for n in f["navigation"])


def test_pbw_cart_and_checkout(judged, tmp_path):
    """Every PBW operation runs: add-to-cart takes the item the page builds (a request object of its class),
    checkout's items come from the session's cart on the server (G1: checkout's shipping method is kept from the
    order page's input whose setter writes it). Only AdminServlet's operations whose values the model cannot trace
    to the request are not_available (G1 secure by default, expected_java_apps.json pbw flagged)."""
    design, _, code, out = approved(judged, "pbw", tmp_path)
    assert code == 0, out
    R = load(design, "resources.json")
    gone = {x for n in R["not_available"] for x in n["operations"]}
    assert gone == {"back_orders.get_back_order_inventory_id", "back_orders.get_back_order_quantity",
                    "back_orders.set_back_order_quantity", "back_orders.update_stock", "back_orders.delete_back_order",
                    "inventories.set_item_quantity", "suppliers.update_supplier"}
    assert not any(x.startswith(("orders.", "customers.", "inventories.add_item")) for x in gone)
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    by_routine = {op["x-call"]["routine"].split(".")[-1]: (path, m, op) for path, p in api["paths"].items()
                  for m, op in p.items()}
    path, m, op = by_routine["ShoppingCartBean#addItem(Inventory)"]
    assert (path, m) == ("/inventories/add_item", "post")
    body = op["requestBody"]["content"]["application/json"]["schema"]
    assert body["properties"]["item"]["$ref"].startswith("#/components/schemas/")
    assert op["x-session"] is True and "501" not in op["responses"]
    # two lists of one resource keep their names (no arbitrary winner)
    lists = sorted(path for path, p in api["paths"].items() for m, op in p.items()
                   if m == "get" and op["x-operation"].startswith("inventories.") and op["x-kind"] == "list")
    assert lists == ["/inventories/get_items", "/inventories/get_items_by_category"]
    order = next(v for k, v in by_routine.items() if k.startswith("ShoppingCartBean#createOrder("))
    path, m, op = order
    assert (path, m) == ("/orders/create_order", "post")
    props = op["requestBody"]["content"]["application/json"]["schema"]["properties"]
    assert "items" not in props
    assert {"param": "items", "from": "server.cls:com.ibm.websphere.samples.pbw.bean.ShoppingCartBean#getItems()"} \
        in op["x-server-values"]


def test_dt7_routes_and_server_values(judged, tmp_path):
    design, _, code, out = approved(judged, "dt7", tmp_path)
    assert code == 0, out
    assert "NOTE:" not in out, "call operations keep their names"
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    routes = {op["x-operation"]: (path, m) for path, p in api["paths"].items() for m, op in p.items()}
    assert routes["accounts.register"] == ("/accounts/register", "post")
    assert routes["holdings.get_holdings"] == ("/holdings", "get"), "a resource's only list: GET /<resource>"
    for name in ("orders.buy", "orders.sell"):
        path, m = routes[name]
        op = api["paths"][path][m]
        assert "order_processing_mode" not in json.dumps(op.get("requestBody") or {}), name
        assert any(x["param"] == "orderProcessingMode" and x["from"].startswith("server.")
                   for x in op["x-server-values"])


def test_param_null_not_available(min_model):
    """A parameter no rule gives a source to (param_* null, flagged) is never invented: its operation is listed in
    not_available with the reason, and answers 501."""
    docs = min_docs()
    docs["resources.json"]["resources"][0]["operations"][0]["call"]["params"][0]["from"] = None
    path = "/resources/0/operations/0/call/params/0/from"
    a, problems = approve_docs(docs, min_model, [q("param_list_user", path, None, True, "resources.json")])
    assert problems == []
    n = a.R["not_available"]
    assert len(n) == 1 and n[0]["operations"] == ["orders.list"] and "user" in n[0]["reason"]
    op = next(iter(a.api["paths"].values()))["get"]
    assert "501" in op["responses"] and op["x-not-available"]


def test_cafe_keeps_paths(judged, tmp_path):
    """The application's own REST endpoints keep their method and path; the container's parameter (@Context
    UriInfo) is no request value."""
    design, _, code, out = approved(judged, "cafe", tmp_path)
    assert code == 0, out
    api = yaml.safe_load((design / "openapi.yaml").read_text())
    routes = {(path, m): op["x-operation"] for path, p in api["paths"].items() for m, op in p.items()}
    ops = ops_of(design)
    by_routine = {o["call"]["routine"].split("#")[1].split("(")[0]: ref for ref, o in ops.items()}
    assert routes == {("/coffees", "get"): by_routine["getAllCoffees"],
                      ("/coffees", "post"): by_routine["createCoffee"],
                      ("/coffees/{id}", "get"): by_routine["getCoffeeById"],
                      ("/coffees/{id}", "delete"): by_routine["deleteCoffee"]}
    get = api["paths"]["/coffees/{id}"]["get"]
    assert [(p["name"], p["in"]) for p in get["parameters"]] == [("id", "path")]
    assert get["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].startswith(
        "#/components/schemas/")
    assert "204" in api["paths"]["/coffees/{id}"]["delete"]["responses"]
    assert load(design, "resources.json")["not_available"] == []
    post = api["paths"]["/coffees"]["post"]
    body = post["requestBody"]["content"]["application/json"]["schema"]
    assert body["$ref"].startswith("#/components/schemas/"), "the entity the endpoint takes is the body"
    assert "uri_info" not in json.dumps(post).lower()
    lst = api["paths"]["/coffees"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert lst["type"] == "array"


# ---- return shapes (design-min with a model variant: a value class with getters)

VALUE_CLASS = {
    "id": "cls:shop.Summary", "kind": "type", "language": "java", "name": "Summary",
    "type_info": {"category": "class", "extends": [], "implements": [], "annotations": []},
    "fields": [{"id": "cls:shop.Summary#count", "name": "count", "type": {"t": "int", "source_type": "int"},
                "annotations": [], "evidence": ["ev:000000000001"]}],
    "routines": [
        {"id": "cls:shop.Summary#getCount()", "kind": "method", "name": "getCount",
         "signature": {"params": [], "returns": {"t": "int", "source_type": "int"}}},
        {"id": "cls:shop.Summary#isOpen()", "kind": "method", "name": "isOpen",
         "signature": {"params": [], "returns": {"t": "bool", "source_type": "boolean"}}},
        {"id": "cls:shop.Summary#getTotal()", "kind": "method", "name": "getTotal",
         "signature": {"params": [], "returns": {"t": "decimal", "source_type": "BigDecimal"}}},
        {"id": "cls:shop.Summary#getOrders()", "kind": "method", "name": "getOrders",
         "signature": {"params": [], "returns": {"t": "collection", "kind": "list", "of": {
             "t": "named", "ref": "cls:shop.Order", "source_type": "Order"}, "source_type": "List<Order>"}}},
        {"id": "cls:shop.Summary#getSelf()", "kind": "method", "name": "getSelf",
         "signature": {"params": [], "returns": {"t": "named", "ref": "cls:shop.Summary", "source_type": "Summary"}}},
        {"id": "cls:shop.Summary#setCount(int)", "kind": "method", "name": "setCount",
         "signature": {"params": [{"name": "c", "type": {"t": "int"}}], "returns": {"t": "void"}}},
        {"id": "cls:shop.Summary#getFor(String)", "kind": "method", "name": "getFor",
         "signature": {"params": [{"name": "s", "type": {"t": "text"}}], "returns": {"t": "int"}}},
    ],
    "evidence": ["ev:000000000001"]}


@pytest.fixture
def min_model(tmp_path):
    m = tmp_path / "model"
    shutil.copytree(JAVA_FIX / "design-min-model", m)
    (m / "units" / "cls_shop.Summary.json").write_text(json.dumps(VALUE_CLASS))
    root = json.loads((m / "model.json").read_text())
    root["files"]["units"]["cls:shop.Summary"] = "units/cls_shop.Summary.json"
    (m / "model.json").write_text(json.dumps(root))
    return m


def min_docs():
    return {n: json.loads((JAVA_FIX / "design-min" / n).read_text()) for n in validate.DOCUMENTS}


def response_of(docs, model, returns):
    docs = copy.deepcopy(docs)
    docs["resources.json"]["resources"][0]["operations"][0]["call"]["returns"] = returns
    docs["resources.json"]["resources"][0]["operations"][0].pop("state_to", None)
    for r in docs["resources.json"]["resources"]:
        for o in r["operations"]:
            for p in o["call"]["params"]:
                if p["from"].startswith("state."):
                    p["from"] = "literal:x"
    api = openapi.generate(docs, discover.Export(model))
    validate_openapi(api)
    op = next(iter(api["paths"].values()))
    op = next(iter(op.values()))
    return api, op["responses"]


def schema_of(responses):
    return responses["200"]["content"]["application/json"]["schema"]


def test_return_shapes(min_model):
    docs = min_docs()
    api, res = response_of(docs, min_model, {"type": "void", "collection": False})
    assert "204" in res and "200" not in res
    for kind, want in (("int", {"type": "integer"}), ("text", {"type": "string"}), ("bool", {"type": "boolean"}),
                       ("float", {"type": "number"}), ("decimal", {"type": "number"}),
                       ("date", {"type": "string", "format": "date"})):
        _, res = response_of(docs, min_model, {"type": kind, "collection": False})
        assert {k: v for k, v in schema_of(res).items() if k in ("type", "format")} == want, kind
    # an entity: its columns
    api, res = response_of(docs, min_model, {"type": "cls:shop.Order", "collection": False})
    ref = schema_of(res)["$ref"]
    target = api["components"]["schemas"][ref.rsplit("/", 1)[1]]
    assert set(target["properties"]) == {"id", "status", "customer_id"}
    assert target["properties"]["id"]["type"] == "integer", "a Java number is a JSON number"
    # a collection: an array of the element
    api, res = response_of(docs, min_model, {"type": "cls:shop.Order", "collection": True})
    assert schema_of(res)["type"] == "array" and schema_of(res)["items"]["$ref"] == ref
    # another class: its getter properties (bean convention: no parameter, not void; setters are no property)
    api, res = response_of(docs, min_model, {"type": "cls:shop.Summary", "collection": False})
    ref = schema_of(res)["$ref"]
    summary = api["components"]["schemas"][ref.rsplit("/", 1)[1]]
    assert set(summary["properties"]) == {"count", "open", "total", "orders", "self"}
    assert summary["properties"]["count"]["type"] == "integer"
    assert summary["properties"]["open"]["type"] == "boolean"
    assert summary["properties"]["orders"]["type"] == "array"
    assert summary["properties"]["self"]["$ref"] == ref, "a class refers to itself by its schema"
    # a type the model does not describe (a library class): any value, its type named, never a missing $ref
    api, res = response_of(docs, min_model, {"type": "library:java.lang.Object", "collection": True})
    assert schema_of(res)["items"].get("x-type") == "library:java.lang.Object"
    assert "$ref" not in schema_of(res)["items"]


def test_request_from_params(min_model):
    """request.<n> and state.<n> parameters are the request's values; a literal is the server's."""
    docs = min_docs()
    api = openapi.generate(docs, discover.Export(min_model))
    validate_openapi(api)
    op = api["paths"]["/orders"]["get"]
    q = {p["name"]: p for p in op["parameters"] if "name" in p}
    assert set(q) >= {"status", "user"}
    assert q["user"]["x-state"] == "user" and q["status"]["x-request-field"] == "status"
    assert op["x-call"]["routine"] == "cls:shop.OrderService#findOrders(String,String)"
    assert op["x-call"]["interface"] == "cls:shop.Orders#findOrders(String,String)"
    assert op["x-state-to"] == [{"name": "user", "from": "cls:shop.Order#customer"}]


# ---- answers other than the proposal

def approve_docs(docs, model_dir, questions):
    docs = copy.deepcopy(docs)
    docs["decisions.json"]["questions"] = questions
    docs["decisions.json"]["approved"] = True
    a = approve.Approval({n: docs[n] for n in approve.DOCS}, docs["decisions.json"], validate.Model(model_dir),
                         discover.Export(model_dir))
    return a, a.run()


def q(id_, path, proposal, answer, document="screens.json", kind="other"):
    return {"id": id_, "kind": kind, "document": document, "path": path, "question": "?", "proposal": proposal,
            "answer": answer, "model_ids": ["screen:/orders.xhtml"], "evidence": ["ev:000000000003"]}


def test_admin_answer(min_model):
    docs = min_docs()
    docs["screens.json"]["forms"][0]["admin"] = True
    a, problems = approve_docs(docs, min_model, [q("admin_orders", "/forms/0/admin", True, False)])
    assert problems == []
    assert a.S["forms"][0]["admin"] is False


def test_left_out_kept_is_rerun(min_model):
    a, problems = approve_docs(min_docs(), min_model, [q("left_out_footer", "/left_out/0", True, False,
                                                         "resources.json")])
    assert len(problems) == 1 and "re-run discover.py" in problems[0]


def test_param_answer_sets_source(min_model):
    docs = min_docs()
    path = "/resources/0/operations/0/call/params/0/from"
    a, problems = approve_docs(docs, min_model, [q("param_list_user", path, "state.user", "request.user",
                                                   "resources.json")])
    assert problems == []
    o = a.R["resources"][0]["operations"][0]
    assert o["call"]["params"][0]["from"] == "request.user"
    assert {"name": "user", "field": None} in o["request"]


def test_endpoint_null_drops_entry(min_model):
    """An entry judgment could not link (its endpoint_* question flagged with no proposal) is dropped, and said."""
    docs = min_docs()
    f = docs["screens.json"]["forms"][0]
    f["entries"].append({"name": "post", "kind": "action", "operation": None})
    f["actions"].append({"label": "Post", "entry": "post", "model_ids": ["screen:/orders.xhtml"],
                         "evidence": ["ev:000000000005"]})
    a, problems = approve_docs(docs, min_model, [q("endpoint_orders_1", "/forms/0", None, True)])
    assert problems == []
    assert [e["name"] for e in a.S["forms"][0]["entries"]] == ["list"]
    assert [x["label"] for x in a.S["forms"][0]["actions"]] == ["Search"]
    assert any("endpoint_orders_1" in n for n in a.notes)


def test_rule_for_messages_question():
    """java_discover asks messages_<class> (the COBOL id too): R2 settles it."""
    assert rule_for({"id": "messages_trade", "proposal": {"messages": []}})["id"] == "R2"
    assert rule_for({"id": "message_form_field", "proposal": {"keep": True}})["id"] == "R2"


def test_endpoint_path_parameter_unbound_when_counts_differ(min_model):
    """f(String q, long id) serving /orders/{id}: two plain values, one path variable: none is paired by position
    (q must not fill {id}); the variable stays unbound (a string), noted, and both values are query parameters."""
    docs = min_docs()
    o = docs["resources.json"]["resources"][0]["operations"][0]
    o["endpoint"] = {"method": "GET", "path": "/orders/{id}"}
    o["kind"] = "read"
    o["call"]["params"] = [{"name": "q", "type": "text", "from": "request.q"},
                           {"name": "id", "type": "int", "from": "request.order_id"}]
    o["request"] = [{"name": "q", "field": None}, {"name": "order_id", "field": None}]
    o.pop("state_to", None)
    api = openapi.generate(docs, discover.Export(min_model))
    validate_openapi(api)
    op = api["paths"]["/orders/{id}"]["get"]
    path = [p for p in op["parameters"] if p["in"] == "path"]
    assert path == [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"},
                     "x-unbound": path[0]["x-unbound"]}]
    assert {p["name"] for p in op["parameters"] if p["in"] == "query"} == {"q", "order_id"}
