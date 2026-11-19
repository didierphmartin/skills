from helpers import COBOL, JAVA
import core_common as common
from core_obligations import obligations


def obl(model_dir, item_id, bindings=None):
    m = common.load_model(model_dir)
    it = m.items[item_id]
    return {o["id"]: o for o in obligations(m, it, bindings or {})}


def test_cobol_item2():
    o = obl(COBOL, "item:cobol-interest:2")
    r = "prog:INTCALC#2000-ADD-INTEREST"
    assert o[f"behavior:{r}:rounding"]["test_required"]
    assert o[f"behavior:{r}:overflow"]["test_required"]
    assert "half-up" in o[f"behavior:{r}:rounding"]["text"]
    assert f"blocker-call:{r}:prog:AUDITLOG" in o
    assert "store:prog:INTCALC#3000-REWRITE-ACCOUNT:file:ACCTFILE:U" in o
    assert "handle:prog:INTCALC#3000-REWRITE-ACCOUNT:0" in o
    assert "binding:file:ACCTFILE" in o
    # routines of the other part are not this item's
    assert not any("0000-MAIN" in k for k in o)


def test_cobol_binding_done():
    o = obl(COBOL, "item:cobol-interest:2", {"file:ACCTFILE": {"record": "cpy:ACCTREC", "key": "String"}})
    assert "binding:file:ACCTFILE" not in o


def test_cobol_item1():
    o = obl(COBOL, "item:cobol-interest:1")
    assert o["transaction:prog:INTCALC#0000-MAIN:0"]["test_required"]
    res = o["resource:prog:INTCALC#1000-READ-ACCOUNT:0"]
    assert res["test_required"] and "lock" in res["text"]
    assert "store:prog:INTCALC#1000-READ-ACCOUNT:file:ACCTFILE:R" in o


def test_java_item4():
    o = obl(JAVA, "item:java-transfer:4")
    cats = {}
    for x in o.values():
        cats.setdefault(x["category"], []).append(x)
    assert cats["concurrency"] and cats["concurrency"][0]["test_required"]
    assert len(cats["dispatch"]) >= 2
    assert any("InsufficientFundsException" in x["text"] for x in cats["raise"])


def test_java_item3_block_resources_need_no_test():
    o = obl(JAVA, "item:java-transfer:3")
    res = [x for x in o.values() if x["category"] == "resource"]
    assert len(res) == 3 and not any(x["test_required"] for x in res)


def test_unknown_kind(tmp_path):
    m = common.load_model(COBOL)
    it = dict(m.items["item:cobol-interest:2"])
    it["context"] = dict(it["context"], plugin_kinds=it["context"]["plugin_kinds"] + ["cobol.alter"])
    o = {x["id"]: x for x in obligations(m, it, {})}
    assert "unknown-kind:cobol.alter" in o


def test_ids_unique_and_stable():
    m = common.load_model(JAVA)
    for it in m.items.values():
        a = [x["id"] for x in obligations(m, it, {})]
        assert len(a) == len(set(a))
        assert a == [x["id"] for x in obligations(m, it, {})]
