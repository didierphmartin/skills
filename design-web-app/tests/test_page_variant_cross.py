"""The page variant (Java source) of the design documents: validate.py's cross-checks (spec §8).

tests/fixtures/java/design-min is the minimal valid page-variant design; tests/fixtures/java/design-min-model is the
hand-written model export it cites (an entity, a service class and its interface, a backing bean on a page, a
JAX-RS resource serving an endpoint, two page screens and a screen that is no page). Each test changes one thing.
The three applications' drafts are checked before and after their reference answers.
"""
import json
import shutil
import sys

import pytest

from conftest import CAFE, DT7, FIX, JAVA_FIX, PBW, SKILL

sys.path.insert(0, str(SKILL / "scripts"))
import discover  # noqa: E402
import next as next_script  # noqa: E402
import place as place_script  # noqa: E402
import validate  # noqa: E402

MIN = JAVA_FIX / "design-min"
MODEL = validate.Model(JAVA_FIX / "design-min-model")
OP = "resources.json/resources/0/operations/0"


def _problems(tmp_path, change=None, draft=False, doc="resources.json"):
    design = tmp_path / "design"
    shutil.copytree(MIN, design)
    if change:
        p = design / doc
        d = json.loads(p.read_text())
        change(d)
        p.write_text(json.dumps(d))
    return validate.validate(design, MODEL, draft)


def _op(d):
    return d["resources"][0]["operations"][0]


def test_min_design_cross_valid(tmp_path):
    assert _problems(tmp_path) == []
    assert _problems(tmp_path / "d", draft=True) == []


# ---- call.routine: a routine of the model, of call.unit, not a web class's (except an existing endpoint)

def test_routine_not_in_model(tmp_path):
    def change(d):
        _op(d)["call"]["routine"] = "cls:shop.OrderService#nothing()"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/routine: cls:shop.OrderService#nothing() is not a routine of the model"]


def test_routine_of_another_unit(tmp_path):
    def change(d):
        _op(d)["call"]["unit"] = "cls:shop.Order"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/routine: cls:shop.OrderService#findOrders(String,String) is not a routine of cls:shop.Order"]


def test_routine_of_a_web_class(tmp_path):
    def change(d):
        c = _op(d)["call"]
        c["unit"], c["routine"] = "cls:shop.OrderBean", "cls:shop.OrderBean#search()"
        del c["interface"]
    assert _problems(tmp_path, change) == [
        f"{OP}/call/routine: cls:shop.OrderBean#search() is a routine of the web class cls:shop.OrderBean: an "
        "operation calls a service method (a web class's routine only with `endpoint`, a REST endpoint the "
        "routine serves)"]


def test_web_routine_with_its_endpoint(tmp_path):
    def change(d):
        o = _op(d)
        c = o["call"]
        c["unit"], c["routine"] = "cls:shop.OrderResource", "cls:shop.OrderResource#all()"
        del c["interface"]
        o["endpoint"] = {"method": "GET", "path": "/orders"}
    assert _problems(tmp_path, change) == []


def test_endpoint_not_served_by_the_routine(tmp_path):
    def change(d):
        o = _op(d)
        c = o["call"]
        c["unit"], c["routine"] = "cls:shop.OrderResource", "cls:shop.OrderResource#all()"
        del c["interface"]
        o["endpoint"] = {"method": "POST", "path": "/orders"}
    assert _problems(tmp_path, change) == [
        f"{OP}/endpoint: POST /orders is not an endpoint cls:shop.OrderResource#all() serves"]


def test_interface_not_in_model(tmp_path):
    def change(d):
        _op(d)["call"]["interface"] = "cls:shop.Orders#gone()"
    assert _problems(tmp_path, change) == [f"{OP}/call/interface: cls:shop.Orders#gone() is not a routine of the model"]


def test_two_operations_one_service_method(tmp_path):
    def change(d):
        twin = json.loads(json.dumps(_op(d)))
        twin["name"] = "search"
        del twin["call"]["interface"]
        twin["call"]["routine"] = "cls:shop.Orders#findOrders(String,String)"
        twin["call"]["unit"] = "cls:shop.Orders"
        d["resources"][0]["operations"].append(twin)
    # the first operation is identified by its interface routine, the twin by the same routine
    assert "resources.json/resources/0/operations/1/call: cls:shop.Orders#findOrders(String,String) is already " \
        "called by operation orders.list: one operation per service method" in _problems(tmp_path, change)


# ---- params and returns

def test_request_source_not_in_request(tmp_path):
    def change(d):
        _op(d)["call"]["params"][1]["from"] = "request.state"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/params/1/from: request.state names no request field of orders.list",
        f"{OP}/request/0/name: request field status is the source of no parameter of orders.list"]


def test_state_source_set_by_no_operation(tmp_path):
    def change(d):
        _op(d)["call"]["params"][0]["from"] = "state.customer"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/params/0/from: state.customer is set by no operation's state_to nor any page field's"]


def test_null_source_in_a_draft_only(tmp_path):
    def change(d):
        _op(d)["call"]["params"][0]["from"] = None
    assert _problems(tmp_path, change, draft=True) == []
    assert _problems(tmp_path / "final", change) == [
        f"{OP}/call/params/0/from: no source for user: the operation is listed in no not_available entry"]


def test_null_source_of_a_not_available_operation(tmp_path):
    """approve.py lists an operation whose parameter no answer gave a source in not_available (never made up)."""
    def change(d):
        _op(d)["call"]["params"][0]["from"] = None
        d["not_available"].append({"program": "cls:shop.OrderService", "commands": [_op(d)["call"]["routine"]],
                                   "reason": "its parameter user has no source", "operations": ["orders.list"],
                                   "forms": ["orders"], "model_ids": ["cls:shop.OrderService"],
                                   "evidence": ["ev:000000000002"]})
    assert _problems(tmp_path, change) == []


def test_null_source_of_the_web_container(tmp_path):
    """An existing endpoint's web API parameter (e.g. @Context UriInfo) is the container's: no source."""
    model = tmp_path / "model"
    shutil.copytree(JAVA_FIX / "design-min-model", model)
    unit = model / "units" / "cls_shop.OrderResource.json"
    u = json.loads(unit.read_text())
    u["routines"][0]["signature"]["params"].append({"name": "uriInfo", "type": {
        "t": "named", "ref": "library:javax.ws.rs.core.UriInfo", "source_type": "UriInfo"}})
    unit.write_text(json.dumps(u))

    def problems(where, change):
        design = tmp_path / where
        shutil.copytree(MIN, design)
        d = json.loads((design / "resources.json").read_text())
        change(d)
        (design / "resources.json").write_text(json.dumps(d))
        return validate.validate(design, validate.Model(model))

    def change(d):
        o = _op(d)
        c = o["call"]
        c["unit"], c["routine"] = "cls:shop.OrderResource", "cls:shop.OrderResource#all()"
        del c["interface"]
        o["endpoint"] = {"method": "GET", "path": "/orders"}
        c["params"].append({"name": "uriInfo", "type": "library:javax.ws.rs.core.UriInfo", "from": None})
    assert problems("design", change) == []

    def change_plain(d):
        change(d)
        _op(d)["call"]["params"][-1]["type"] = "text"
    assert problems("plain", change_plain) == [
        f"{OP}/call/params/2/from: no source for uriInfo: the operation is listed in no not_available entry"]


def test_service_class_resource_without_key(tmp_path):
    def change(d):
        d["resources"][0]["key"] = None
    assert _problems(tmp_path, change) == []


def test_type_not_of_the_model(tmp_path):
    def change(d):
        _op(d)["call"]["params"][0]["type"] = "String"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/params/0/type: String is no type of the model (a model type id, a neutral kind such as text "
        "or int, or void)"]

    def change(d):
        _op(d)["call"]["returns"]["type"] = "cls:shop.Missing"
    assert f"{OP}/call/returns/type: cls:shop.Missing is no type of the model (a model type id, a neutral kind such " \
        "as text or int, or void)" in _problems(tmp_path / "r", change)


def test_neutral_kinds_and_void(tmp_path):
    def change(d):
        c = _op(d)["call"]
        c["params"][0]["type"] = "timestamp"
        c["returns"] = {"type": "void", "collection": False}
        d["resources"][0]["operations"][0]["state_to"][0]["from"] = "returns"
    assert _problems(tmp_path, change) == []


def test_state_to_field_not_of_the_returned_type(tmp_path):
    def change(d):
        _op(d)["state_to"][0]["from"] = "cls:shop.OrderBean#status"
    assert _problems(tmp_path, change) == [
        f"{OP}/state_to/0/from: cls:shop.OrderBean#status is not a field of the returned type cls:shop.Order"]


def test_call_unit_not_a_unit(tmp_path):
    def change(d):
        _op(d)["call"]["unit"] = "cls:shop.Gone"
    assert _problems(tmp_path, change) == [
        f"{OP}/call/unit: cls:shop.Gone is not a unit of the model",
        f"{OP}/call/routine: cls:shop.OrderService#findOrders(String,String) is not a routine of cls:shop.Gone"]


def test_duplicate_state_to_name(tmp_path):
    def change(d):
        _op(d)["state_to"].append({"name": "user", "from": "returns"})
    assert _problems(tmp_path, change) == [
        f"{OP}/state_to/1/name: duplicate state value user in operation orders.list"]


def test_page_resource_store_not_a_unit(tmp_path):
    def change(d):
        d["resources"][0]["store"] = "cls:shop.Gone"
    assert _problems(tmp_path, change) == ["resources.json/resources/0/store: cls:shop.Gone is not a unit of the model"]


def test_page_resource_record_not_a_unit(tmp_path):
    def change(d):
        d["resources"][0]["record"] = "cls:shop.Gone"
    assert _problems(tmp_path, change) == [
        "resources.json/resources/0/record: cls:shop.Gone is not a unit of the model",
        "resources.json/resources/0/key: cls:shop.Order#id is not a field of cls:shop.Gone"]


def test_page_entity_record_not_a_unit(tmp_path):
    def change(d):
        d["entities"][0]["record"] = "cls:shop.Gone"
    assert _problems(tmp_path, change, doc="entities.json") == [
        "entities.json/entities/0/record: cls:shop.Gone is not a unit of the model"]


def test_page_store_is_a_unit(tmp_path):
    def change(d):
        _op(d)["stores"][0]["store"] = "cls:shop.Gone"
    problems = _problems(tmp_path, change)
    assert f"{OP}/stores/0/store: cls:shop.Gone is not a unit of the model" in problems


def test_page_resource_key_of_its_record(tmp_path):
    def change(d):
        d["resources"][0]["key"] = "cls:shop.OrderBean#status"
    assert _problems(tmp_path, change) == [
        "resources.json/resources/0/key: cls:shop.OrderBean#status is not a field of cls:shop.Order"]


# ---- forms: page screens, each page in one form or left out

def test_form_screen_not_a_page(tmp_path):
    def change(d):
        d["forms"][0]["screens"].append("screen:/help.txt")
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/0/screens/1: screen:/help.txt is not a page screen of the model"]


def test_page_in_no_form_and_not_left_out(tmp_path):
    def change(d):
        d["left_out"] = []
    assert _problems(tmp_path, change) == [
        "screens.json/forms: page screen:/footer.xhtml is in no form and not in resources.json left_out"]


def test_page_in_two_forms(tmp_path):
    def change(d):
        twin = json.loads(json.dumps(d["forms"][0]))
        twin["name"] = "orders_again"
        d["forms"].append(twin)
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/1/screens/0: page screen:/orders.xhtml is already in form orders"]


def test_page_in_a_form_and_left_out(tmp_path):
    def change(d):
        d["left_out"][0]["page"] = "screen:/orders.xhtml"
    assert _problems(tmp_path, change) == [
        "screens.json/forms: page screen:/footer.xhtml is in no form and not in resources.json left_out",
        "resources.json/left_out/0/page: page screen:/orders.xhtml is already in form orders"]


def test_left_out_page_not_a_page(tmp_path):
    def change(d):
        d["left_out"].append(dict(d["left_out"][0], page="screen:/help.txt"))
    assert _problems(tmp_path, change) == [
        "resources.json/left_out/1/page: screen:/help.txt is not a page screen of the model"]


def test_page_entry_operation_null_in_a_draft_only(tmp_path):
    def change(d):
        d["forms"][0]["entries"][0]["operation"] = None
    assert _problems(tmp_path / "d", change, draft=True, doc="screens.json") == []


def test_page_entry_operation_null_refused_when_final(tmp_path):
    def change(d):
        d["forms"][0]["entries"][0]["operation"] = None
    # the final schema refuses it, before the cross-checks (which skip a null page entry)
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/0/entries/0/operation: null is not of type string"]


def test_variants_do_not_mix():
    docs = {n: json.loads((MIN / n).read_text()) for n in validate.DOCUMENTS}
    docs["resources.json"]["resources"][0]["operations"].append({"name": "browse", "program": "X"})
    cross = validate.Cross(docs, MODEL)
    cross.variants()
    assert cross.problems == [
        "resources.json/resources/0/operations/1: an operation of the map variant in a design of the page variant "
        "(the page and map variants do not mix)"]


def test_page_action_names_an_entry(tmp_path):
    def change(d):
        d["forms"][0]["actions"][0]["entry"] = "lost"
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/0/actions/0/entry: no entry named lost in form orders"]


def test_page_action_then_names_a_form(tmp_path):
    def change(d):
        d["forms"][0]["actions"][0]["then"] = {"does": "navigate", "target": "nowhere"}
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/0/actions/0/then/target: no form named nowhere"]


def test_page_action_then_to_a_form(tmp_path):
    def change(d):
        d["forms"][0]["actions"][0]["then"] = {"does": "navigate", "target": "orders"}
    assert _problems(tmp_path, change, doc="screens.json") == []


def test_page_form_unknown_resource(tmp_path):
    def change(d):
        d["forms"][0]["resource"] = "nope"
    assert _problems(tmp_path, change, doc="screens.json") == ["screens.json/forms/0/resource: no resource named nope"]


def test_page_field_binding_unresolved(tmp_path):
    def change(d):
        d["forms"][0]["fields"][0]["binding"] = "cls:shop.OrderBean#gone"
    assert _problems(tmp_path, change, doc="screens.json") == [
        "screens.json/forms/0/fields/0/binding: unknown model id cls:shop.OrderBean#gone",
        # the operation's request field stays bound to a property no field of the offering form binds any more
        f"{OP}/request/0/field: cls:shop.OrderBean#status is no field of a form offering orders.list (orders)"]


# ---- page list row actions: a command in a column of the row

LA = "screens.json/forms/0/lists/0/actions/0"


def _row_action(**change):
    def edit(d):
        d["forms"][0]["lists"][0]["actions"] = [dict({
            "column": "status", "label": "Open", "form": "orders", "entry": "list", "key_from": "id",
            "model_ids": ["screen:/orders.xhtml"], "evidence": ["ev:000000000004"], "decided_by": "discovery"},
            **change)]
    return edit


def test_page_row_action_valid(tmp_path):
    assert _problems(tmp_path, _row_action(), doc="screens.json") == []


def test_page_row_action_column(tmp_path):
    assert _problems(tmp_path, _row_action(column="nope"), doc="screens.json") == [
        f"{LA}/column: nope is no column of the list orders"]


def test_page_row_action_key_from(tmp_path):
    assert _problems(tmp_path, _row_action(key_from="status"), doc="screens.json") == [
        f"{LA}/key_from: status is no other column of the list orders"]


def test_page_row_action_entry(tmp_path):
    assert _problems(tmp_path, _row_action(entry="nope"), doc="screens.json") == [
        f"{LA}/entry: no entry named nope in form orders"]


def test_page_row_action_fill(tmp_path):
    assert _problems(tmp_path, _row_action(fill=[{"column": "id", "field": "nope"}]), doc="screens.json") == [
        f"{LA}/fill/0/column: id is no other column of the list orders",
        f"{LA}/fill/0/field: nope is no input field of form orders"]


# ---- the three applications

APPS = {"dt7": (DT7, "daytrader7"), "pbw": (PBW, "pbw"), "cafe": (CAFE, "cafe")}


def _quiet(fn, argv, capsys):
    capsys.readouterr()
    code = fn(argv)
    return code, capsys.readouterr().out


@pytest.mark.parametrize("key", ["dt7", "pbw", "cafe"])
def test_java_drafts_cross_valid(key, tmp_path, capsys):
    model, app = APPS[key]
    design = tmp_path / "design"
    code, out = _quiet(discover.main, ["--model", str(model), "--design", str(design)], capsys)
    assert code == 0, out
    m = validate.Model(model)
    assert validate.validate(design / "draft", m, draft=True) == []
    while True:
        code, out = _quiet(next_script.main, ["--model", str(model), "--design", str(design)], capsys)
        assert code == 0, out
        b = json.loads(out)
        if b["status"] == "ALL_DONE":
            break
        answer = tmp_path / "answer.json"
        shutil.copy(FIX / "answers" / app / f"{b['program'].rsplit('.', 1)[-1]}.json", answer)
        code, out = _quiet(place_script.main, ["--model", str(model), "--design", str(design), "-i", str(answer)],
                           capsys)
        assert code == 0, out
    assert validate.validate(design / "draft", m, draft=True) == []


def test_server_source_routine(tmp_path):
    """server.<routine id>: a routine of the model, of no web class."""
    def change(d):
        _op(d)["call"]["params"][0]["from"] = "server.cls:shop.OrderService#findOrders(String,String)"
    assert _problems(tmp_path, change) == []

    def unknown(d):
        _op(d)["call"]["params"][0]["from"] = "server.cls:shop.OrderService#gone()"
    assert _problems(tmp_path / "u", unknown) == [
        f"{OP}/call/params/0/from: cls:shop.OrderService#gone() is not a routine of the model"]

    def web(d):
        _op(d)["call"]["params"][0]["from"] = "server.cls:shop.OrderBean#search()"
    assert _problems(tmp_path / "w", web) == [
        f"{OP}/call/params/0/from: cls:shop.OrderBean#search() is a routine of the web class cls:shop.OrderBean: "
        "the server calls a service or utility routine for the value"]


# ---- G1: a request field bound to a field of no form offering the entry; state typed on a page

def test_request_field_bound_to_no_form_field(tmp_path):
    def change(d):
        d["forms"][0]["fields"][0]["binding"] = "cls:shop.Order#customer"
    assert f"{OP}/request/0/field: cls:shop.OrderBean#status is no field of a form offering orders.list " \
           f"(orders)" in _problems(tmp_path, change, doc="screens.json")


def test_state_set_by_a_page_field(tmp_path):
    """A page form's input field may keep what is typed as state (`state_to`), read by a later operation."""
    design = tmp_path / "design"
    shutil.copytree(MIN, design)
    res = json.loads((design / "resources.json").read_text())
    res["resources"][0]["operations"][0]["state_to"] = []
    (design / "resources.json").write_text(json.dumps(res))
    assert validate.validate(design, MODEL, False) == [
        f"{OP}/call/params/0/from: state.user is set by no operation's state_to nor any page field's"]
    scr = json.loads((design / "screens.json").read_text())
    scr["forms"][0]["fields"][0]["state_to"] = "user"
    (design / "screens.json").write_text(json.dumps(scr))
    assert validate.validate(design, MODEL, False) == []
    scr["forms"][0]["fields"][0]["input"] = False
    (design / "screens.json").write_text(json.dumps(scr))
    assert "screens.json/forms/0/fields/0/state_to: only an input field keeps what is typed as state" \
        in validate.validate(design, MODEL, False)
