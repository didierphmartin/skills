import pytest

from helpers import COBOL, JAVA
import core_common as common
import javagen


@pytest.fixture
def cobol():
    m = common.load_model(COBOL)
    return m, javagen.TypeCtx("b", m)


@pytest.fixture
def java():
    m = common.load_model(JAVA)
    return m, javagen.TypeCtx("b", m)


def T(**kw):
    return kw


def test_java_type_table(cobol):
    _, ctx = cobol
    jt = lambda t: javagen.java_type(t, ctx)
    assert jt(T(t="int", bits=32, signed=True)) == "int"
    assert jt(T(t="int", bits=64, signed=True)) == "long"
    assert jt(T(t="decimal", precision=11, scale=2)) == "BigDecimal"
    assert jt(T(t="float", bits=64)) == "double"
    assert jt(T(t="bool")) == "boolean"
    assert jt(T(t="text", length=10, fixed=True)) == "String"
    assert jt(T(t="date")) == "LocalDate"
    assert jt(T(t="timestamp")) == "LocalDateTime"
    assert jt(T(t="named", ref="cpy:ACCTREC", by="value")) == "b.types.AcctRecord"
    assert jt(T(t="named", ref="library:java.sql.Connection")) == "java.sql.Connection"
    assert jt(T(t="collection", kind="list", of=T(t="int", bits=32))) == "List<Integer>"
    assert jt(T(t="collection", kind="map", key=T(t="text"), of=T(t="decimal"))) == "Map<String, BigDecimal>"
    assert jt(T(t="ref", to=T(t="named", ref="cpy:ACCTREC"))) == "b.types.AcctRecord"
    assert jt(T(t="function", params=[T(t="param", name="T")], returns=T(t="bool"))) == "Predicate<T>"
    assert jt(T(t="function", params=[T(t="text")], returns=T(t="int", bits=32))) == "Function<String, Integer>"
    assert jt(T(t="array", of=T(t="decimal"), max=12)) == "BigDecimal[]"
    assert jt(T(t="param", name="T")) == "T"
    assert jt(T(t="void")) == "void"
    with pytest.raises(javagen.Unmapped):
        jt(T(t="unknown", reason="x"))


def test_type_ids_java(java):
    _, ctx = java
    assert ctx.fqn("cls:com.example.bank.Account") == "b.com.example.bank.Account"


def test_record_acctrec(cobol):
    m, ctx = cobol
    t = m.types["cpy:ACCTREC"]
    src, api, notes = javagen.record_class("AcctRecord", t["fields"], "b.types", "// hdr", ctx)
    assert src.startswith("// hdr\npackage b.types;")
    assert "private BigDecimal acctBalance = BigDecimal.ZERO.setScale(2);" in src
    assert "public static final int ACCT_BALANCE_PRECISION = 11;" in src
    assert "public static final int ACCT_BALANCE_SCALE = 2;" in src
    assert "FixedText.fit(v, 10, \"space-right\")" in src          # ACCT-ID setter
    assert "private AcctHist[] acctHist = new AcctHist[12];" in src  # OCCURS ... DEPENDING ON
    assert "public static class AcctHist" in src
    assert "public AcctRecord copy()" in src
    # the REDEFINES view reads the overlaid digits
    assert "public BigDecimal getAcctOpenedYyyy()" in src
    assert "public void setAcctOpenedMm(BigDecimal v)" in src
    assert "// layout: offset 10 length 6" in src
    assert "BigDecimal getAcctBalance()" in api
    assert notes == []


def test_record_conditions(cobol):
    m, ctx = cobol
    u = m.units["prog:INTCALC"]
    src, api, _ = javagen.record_class("IntcalcStorage", u["fields"], "b.app", "// h", ctx)
    assert "public boolean isWsOk()" in src and "public void setWsOk()" in src
    assert "private b.types.AcctRecord acctRecord = new b.types.AcctRecord();" in src
    assert "public static class Dfhcommarea" in src
    assert "private int wsResp = 0;" in src


def test_overlay_not_supported_is_noted(cobol):
    _, ctx = cobol
    fields = [
        {"id": "x#A", "name": "A", "type": {"t": "decimal", "precision": 5, "scale": 0, "storage": "packed"},
         "offset": 0, "length": 3},
        {"id": "x#B", "name": "B", "type": {"t": "text", "length": 3, "fixed": True}, "overlays": "x#A",
         "offset": 0, "length": 3},
    ]
    src, _, notes = javagen.record_class("X", fields, "b", "// h", ctx)
    assert notes and "x#B" in notes[0]
    assert "getB()" not in src


def test_blocker_auditlog(cobol):
    m, ctx = cobol
    files, api, _ = javagen.blocker_files(m, "prog:AUDITLOG", ctx, "// h")
    iface = files["b/blockers/Auditlog.java"]
    stub = files["b/blockers/AuditlogStub.java"]
    fake = files["test:b/blockers/RecordingAuditlog.java"]
    assert "void call(Ref<String> acctId, Ref<BigDecimal> wsInterest);" in iface
    assert 'throw new BlockerException("prog:AUDITLOG", "ev:00000000001f");' in stub
    assert "stereotype.Component" in stub
    assert "calls" in fake
    assert api == ["void call(Ref<String> acctId, Ref<BigDecimal> wsInterest)"]


def test_skeleton_intcalc(cobol):
    m, ctx = cobol
    sk = javagen.skeleton(m, m.units["prog:INTCALC"], ctx)
    assert sk["class_fqn"] == "b.app.Intcalc"
    assert sk["storage_fqn"] == "b.app.IntcalcStorage"
    names = {c["name"]: c for c in sk["collaborators"]}
    assert names["acctfile"]["type"] == "KeyedStore<?, ?>" and names["acctfile"]["store"] == "file:ACCTFILE"
    assert names["auditlog"]["type"] == "b.blockers.Auditlog"
    assert names["commit"]["type"] == "Commit"


def test_skeleton_none_for_whole_type_unit(java):
    m, ctx = java
    assert javagen.skeleton(m, m.units["cls:com.example.bank.Account"], ctx) is None


def test_condition_values_of_schema_07(cobol):
    """0.7 condition values ({text, kind}) read as the 0.6 forms; kind other, a range or ALL X'..' is a note, never
    generated; a literal that would read as another form is quoted for the byte generator."""
    assert javagen.cond_texts(["A", "SPACES"], quote=True) == ["A", "SPACES"]
    assert javagen.cond_texts([{"text": "SPACES", "kind": "literal"}, {"text": "SPACES", "kind": "figurative"},
                               {"text": " 5", "kind": "literal"}, {"text": "00", "kind": "hex"},
                               {"text": "*", "kind": "all"}, {"text": "5", "kind": "number"}], quote=True) == \
        ["'SPACES'", "SPACES", "' 5'", "X'00'", "ALL '*'", "5"]
    assert javagen.cond_texts([{"text": "SPACES", "kind": "literal"}], quote=False) == ["SPACES"]
    for bad in ({"text": "WS-C", "kind": "other"}, {"text": "A", "kind": "literal", "thru": {"text": "Z", "kind": "literal"}},
                {"text": "00", "kind": "all", "of": "hex"}):
        assert javagen.cond_texts([bad], quote=True) is None
    _, ctx = cobol
    f = {"id": "x#E", "name": "E", "type": {"t": "text", "length": 2, "fixed": True},
         "conditions": [{"name": "E-O", "values": [{"text": "WS-C", "kind": "other"}]},
                        {"name": "E-OK", "values": [{"text": "AB", "kind": "literal"}]}]}
    src, _, notes = javagen.record_class("X", [f], "b", "// h", ctx)
    assert "isEOk()" in src and "isEO()" not in src
    assert any("condition E-O " in n for n in notes)


@pytest.mark.parametrize("value", [
    {"text": "SPACES", "kind": "figurative"}, {"text": "00", "kind": "hex"}, {"text": "*", "kind": "all"},
    {"text": "WS-C", "kind": "other"}, "SPACES", "ZERO", "LOW-VALUES", "X'00'", "ALL '*'"],
    ids=["figurative", "hex", "all", "other", "0.6-SPACES", "0.6-ZERO", "0.6-LOW-VALUES", "0.6-hex", "0.6-all"])
def test_value_class_condition_needing_bytes_is_noted(cobol, value):
    """Without a byte layout a figurative constant, ALL or X'..' (either export) is not text: a note and no isX(),
    never the word compared as text (until P6 ports the Python generator's value reader)."""
    _, ctx = cobol
    f = {"id": "x#E", "name": "E", "type": {"t": "text", "length": 3, "fixed": True},
         "conditions": [{"name": "E-X", "values": [value]}, {"name": "E-OK", "values": ["AB"]}]}
    src, _, notes = javagen.record_class("X", [f], "b", "// h", ctx)
    assert "isEOk()" in src and "isEX()" not in src
    assert any("condition E-X " in n for n in notes), notes
