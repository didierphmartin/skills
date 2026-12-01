"""The page variant (Java source) of the design documents, schemas only (validate.check_schemas).

tests/fixtures/java/design-min is a hand-written minimal valid page-variant design: one resource with one `call`
operation (a `state.user` parameter, `state_to`), one page form (a field, an action, a list, a `page`-origin rule),
one left-out page, a `relation` decision. tests/fixtures/design is the COBOL (map variant) set: it must keep
refusing what belongs to the page variant.
"""
import json
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
MIN = FIX / "java" / "design-min"
COBOL = FIX / "design"
sys.path.insert(0, str(SKILL / "scripts"))
import validate  # noqa: E402


def _copy(src, tmp_path):
    dst = tmp_path / "design"
    shutil.copytree(src, dst)
    return dst


def _edit(design, name, change):
    p = design / name
    doc = json.loads(p.read_text())
    change(doc)
    p.write_text(json.dumps(doc))


def _problems(design, draft=False):
    return validate.check_schemas(design, draft)[1]


def _named(problems, prefix):
    return [p for p in problems if p.startswith(prefix)]


def test_min_page_design_valid():
    for draft in (True, False):
        docs, problems = validate.check_schemas(MIN, draft)
        assert problems == []
        assert len(docs) == 5


def test_page_form_refuses_map_keys(tmp_path):
    for key, value in (("row", 3), ("col", 5), ("map_field", "STATUSI")):
        d = _copy(MIN, tmp_path / key)
        _edit(d, "screens.json", lambda doc: doc["forms"][0]["fields"][0].__setitem__(key, value))
        assert _named(_problems(d), f"screens.json/forms/0/fields/0/{key}: "), key
    d = _copy(MIN, tmp_path / "keys")
    _edit(d, "screens.json", lambda doc: doc["forms"][0].__setitem__("keys", []))
    assert _named(_problems(d), "screens.json/forms/0/keys: ")


def test_page_field_needs_element_and_binding(tmp_path):
    d = _copy(MIN, tmp_path)
    _edit(d, "screens.json", lambda doc: doc["forms"][0]["fields"][0].pop("element"))
    assert "screens.json/forms/0/fields/0: missing 'element'" in _problems(d)


def test_map_form_refuses_page_keys(tmp_path):
    for key, edit in (
            ("element", lambda doc: doc["forms"][2]["fields"][0].__setitem__("element", "x")),
            ("actions", lambda doc: doc["forms"][2].__setitem__("actions", [])),
            ("admin", lambda doc: doc["forms"][2].__setitem__("admin", True))):
        d = _copy(COBOL, tmp_path / key)
        _edit(d, "screens.json", edit)
        assert _named(_problems(d), "screens.json/forms/2"), key


def test_page_rule_origin_only_on_page_forms(tmp_path):
    d = _copy(COBOL, tmp_path)
    _edit(d, "screens.json", lambda doc: doc["forms"][2]["rules"][0].__setitem__("origin", "page"))
    assert _named(_problems(d), "screens.json/forms/2/rules/0/origin: ")


def test_call_and_conversation_exclusive(tmp_path):
    page = _copy(MIN, tmp_path / "page")
    conv = json.loads((COBOL / "resources.json").read_text())["resources"][1]["operations"][2]["conversation"]
    _edit(page, "resources.json",
          lambda doc: doc["resources"][0]["operations"][0].__setitem__("conversation", conv))
    assert _named(_problems(page), "resources.json/resources/0/operations/0/conversation: ")

    cobol = _copy(COBOL, tmp_path / "cobol")
    call = json.loads((MIN / "resources.json").read_text())["resources"][0]["operations"][0]["call"]
    _edit(cobol, "resources.json",
          lambda doc: doc["resources"][1]["operations"][2].__setitem__("call", call))
    assert _named(_problems(cobol), "resources.json/resources/1/operations/2/")


def test_map_operation_refuses_page_keys(tmp_path):
    for key, value in (("endpoint", {"method": "GET", "path": "/parts"}),
                       ("state_to", [{"name": "user", "from": "returns"}])):
        d = _copy(COBOL, tmp_path / key)
        _edit(d, "resources.json", lambda doc: doc["resources"][1]["operations"][2].__setitem__(key, value))
        assert _named(_problems(d), f"resources.json/resources/1/operations/2/{key}: "), key


def test_map_list_still_needs_paging(tmp_path):
    d = _copy(COBOL, tmp_path)
    _edit(d, "resources.json", lambda doc: doc["resources"][1]["operations"][0].pop("paging"))
    assert "resources.json/resources/1/operations/0: missing 'paging'" in _problems(d)


def test_page_operation_refuses_paging(tmp_path):
    d = _copy(MIN, tmp_path)
    paging = json.loads((COBOL / "resources.json").read_text())["resources"][1]["operations"][0]["paging"]
    _edit(d, "resources.json", lambda doc: doc["resources"][0]["operations"][0].__setitem__("paging", paging))
    assert _named(_problems(d), "resources.json/resources/0/operations/0/paging: ")


def test_state_source_only_in_page_variant(tmp_path):
    d = _copy(COBOL, tmp_path)
    _edit(d, "resources.json", lambda doc: doc["resources"][1]["operations"][2]["conversation"]["exchanges"][0]
          ["fields_from"][0].__setitem__("from", "state.x"))
    assert _named(_problems(d), "resources.json/resources/1/operations/2/conversation/exchanges/0/fields_from/0/from: ")


def test_left_out_names_a_page_or_a_program(tmp_path):
    d = _copy(MIN, tmp_path)
    _edit(d, "resources.json", lambda doc: doc["left_out"][0].__setitem__("program", "cls:shop.OrderBean"))
    assert _named(_problems(d), "resources.json/left_out/0")


def test_double_and_boolean_column_types(tmp_path):
    """Column types `double` and `boolean` (Java double/float, boolean) need no length or precision; the OpenAPI
    schema of a stored value says number / boolean."""
    import openapi
    design = _copy(MIN, tmp_path)

    def change(doc):
        cols = doc["entities"][0]["columns"]
        cols[1]["type"] = {"sql": "double"}
        cols[2]["type"] = {"sql": "boolean"}
    _edit(design, "entities.json", change)
    assert _problems(design) == []
    assert openapi.sql_schema({"sql": "double"}) == {"type": "number"}
    assert openapi.sql_schema({"sql": "boolean"}) == {"type": "boolean"}


def test_range_states_at_least_one_bound(tmp_path):
    """A range rule states its minimum, its maximum or both (Bean Validation's @Min / @Max alone); never neither."""
    cases = (({"min": 0}, True), ({"max": 9}, True), ({"min": 1, "max": 9}, True), ({}, False))
    for n, (params, ok) in enumerate(cases):
        d = _copy(MIN, tmp_path / str(n))

        def change(doc, params=params):
            doc["forms"][0]["rules"][0].update({"kind": "range", "params": params})
        _edit(d, "screens.json", change)
        assert (_named(_problems(d), "screens.json") == []) is ok, (params, _problems(d))


def test_server_source_and_session(tmp_path):
    """server.<routine id>: the REST layer gets the value itself by calling that routine (never the client);
    call.session: the service class keeps per-user state in the HTTP session."""
    d = _copy(MIN, tmp_path)

    def change(doc):
        c = doc["resources"][0]["operations"][0]["call"]
        c["params"][0]["from"] = "server.cls:shop.OrderService#findOrders(String,String)"
        c["session"] = True
    _edit(d, "resources.json", change)
    assert _named(_problems(d), "resources.json") == []
    _edit(d, "resources.json", lambda doc: doc["resources"][0]["operations"][0]["call"].__setitem__("session", "yes"))
    assert _named(_problems(d), "resources.json/resources/0/operations/0/call/session: ")


def test_server_source_only_in_page_variant(tmp_path):
    d = _copy(COBOL, tmp_path)
    _edit(d, "resources.json", lambda doc: doc["resources"][1]["operations"][2]["conversation"]["exchanges"][0]
          ["fields_from"][0].__setitem__("from", "server.cls:x#y()"))
    assert _named(_problems(d), "resources.json/resources/1/operations/2/conversation/exchanges/0/fields_from/0/from: ")
