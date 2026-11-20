"""The deterministic Python generator: names, records, blockers, skeletons."""
import subprocess
import sys
from decimal import Decimal

import pytest

from helpers import COBOL2, JAVA2, SCRIPTS
import core_common as common
import pygen
import target_lang as T

TXT = {"t": "text", "length": 3, "fixed": True}


def F(name, t, **kw):
    return {"id": f"x#{name}", "name": name, "type": t, **kw}


def ctx(model=COBOL2):
    m = common.load_model(model)
    return m, pygen.TypeCtx("b", m)


def load(tmp_path, modules: dict, support=True):
    """Write {module: source} under tmp_path (with the support package) and import them in a fresh interpreter."""
    for mod, src in modules.items():
        p = tmp_path / (mod.replace(".", "/") + ".py")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    if support:
        for f in (SCRIPTS / "templates/support").glob("*.py"):
            d = tmp_path / "b/support"
            d.mkdir(parents=True, exist_ok=True)
            (d / f.name).write_text(f.read_text().replace("@PKG@", "b"))
    for d in {p.parent for p in tmp_path.rglob("*.py")}:
        while d != tmp_path:
            (d / "__init__.py").touch(exist_ok=True)
            d = d.parent
    return tmp_path


def py(tmp_path, code):
    p = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout


def test_names():
    assert T.ident("ACCT-BALANCE") == "acct_balance"
    assert T.ident("0000-MAIN") == "p0000_main"
    assert T.ident("class") == "class_" and T.ident("match") == "match_"
    assert T.ident("fromId") == "from_id"
    assert T.type_name("ACCT-RECORD") == "AcctRecord"
    assert T.default_package("example-cobol-interest") == "converted_example_cobol_interest"


def test_ctx_names():
    m, c = ctx()
    assert c.fqn("cpy:ACCTREC") == "b.types.acct_record.AcctRecord"
    assert c.fqn("prog:INTCALC") == "b.app.intcalc.Intcalc"
    assert c.blocker_fqn("prog:AUDITLOG") == "b.blockers.auditlog.Auditlog"
    _, j = ctx(JAVA2)
    assert j.fqn("cls:com.example.bank.TransferService") == "b.com.example.bank.transfer_service.TransferService"


def test_acct_record_imports_and_behaves(tmp_path):
    m, c = ctx()
    src, api, notes = pygen.record_class("AcctRecord", m.types["cpy:ACCTREC"]["fields"], "b.types.acct_record",
                                         "# h", c)
    assert any(a.startswith("acct_id: str") for a in api)
    load(tmp_path, {"b.types.acct_record": src})
    out = py(tmp_path, "from b.types.acct_record import AcctRecord\n"
                       "r = AcctRecord(); r.acct_id = '12'; c = r.copy(); c.acct_id = '9'\n"
                       "print(repr(r.acct_id), repr(c.acct_id), AcctRecord.ACCT_ID_LENGTH)")
    assert "'12        '" in out
    assert out.strip().endswith("10")


def test_record_names_unique_and_types_valid(tmp_path):
    _, c = ctx()
    fields = [F("FILLER", TXT), F("FILLER", TXT), F("ACCT-NO", TXT), F("ACCT_NO", TXT),
              F("REC", {"t": "record", "fields": [F("A", TXT)]}),
              F("GRID", {"t": "array", "count": 3, "of": {"t": "array", "count": 2, "of": {"t": "int", "bits": 32}}}),
              F("RATE", {"t": "float", "bits": 32}),
              F("C", {"t": "char"}, conditions=[{"name": "IS-A", "values": ["A"]}]),
              F("N", {"t": "decimal", "precision": 2, "scale": 0}, conditions=[{"name": "LOW", "values": ["1 THRU 5"]},
                                                                             {"name": "ONE", "values": ["1"]}]),
              F("Q", TXT, conditions=[{"name": "QUOTE", "values": ['"']}, {"name": "NONE", "values": []}])]
    src, api, notes = pygen.record_class("Rec", fields, "b.t.rec", "# h", c)
    assert "acct_no_2" in src and "filler_2" in src
    assert "class Rec2" in src
    assert any("LOW" in n for n in notes) and any("NONE" in n for n in notes)
    load(tmp_path, {"b.t.rec": src})
    out = py(tmp_path, "from b.t.rec import Rec\nr = Rec()\nprint(len(r.grid), len(r.grid[0]), r.grid[2][1], r.rate)\n"
                       "r.set_quote(); print(r.is_quote(), r.is_one())")
    assert out.split() == ["3", "2", "0", "0.0", "True", "False"]


def test_unmappable_types_are_notes():
    _, c = ctx()
    fields = [F("U", {"t": "array", "count": 2, "of": {"t": "unknown", "reason": "x"}}),
              F("V", {"t": "named", "ref": "cpy:NOWHERE"})]
    _, _, notes = pygen.record_class("R", fields, "b.r", "# h", c)
    assert len(notes) == 2


def test_blocker_files(tmp_path):
    m, c = ctx()
    files, api, notes = pygen.blocker_files(m, "prog:AUDITLOG", c, "# h")
    assert set(files) == {"b/blockers/auditlog.py"}
    load(tmp_path, {"b.blockers.auditlog": files["b/blockers/auditlog.py"]})
    out = py(tmp_path, "from b.blockers.auditlog import AuditlogStub, RecordingAuditlog\n"
                       "from b.support.ref import Ref\n"
                       "r = RecordingAuditlog(); r.call(Ref('1'), Ref(2)); print(len(r.calls))\n"
                       "try:\n    AuditlogStub().call(Ref('1'), Ref(2))\nexcept Exception as e:\n    print(type(e).__name__)")
    assert out.split() == ["1", "BlockerError"]


def test_skeleton_intcalc():
    m, c = ctx()
    sk = pygen.skeleton(m, m.units["prog:INTCALC"], c, {})
    assert sk["storage_fqn"] == "b.app.intcalc_storage.IntcalcStorage" and sk["storage_field"] == "ws"
    names = [x["name"] for x in sk["collaborators"]]
    assert names == ["acctfile", "commit", "auditlog"]
    assert sk["constructor"].startswith("def __init__(self, acctfile: KeyedStore")


def test_decimals_fit(tmp_path):
    load(tmp_path, {})
    out = py(tmp_path, "from decimal import Decimal as D\nfrom b.support import decimals as d\n"
                       "print(d.fit(D('1234.565'), 7, 2, d.rounding('half-up')))\n"
                       "print(d.fit(D('123456.00'), 7, 2, d.rounding('half-up')).size_error)\n"
                       "print(d.truncate_high(D('123456.78'), 7, 2, d.rounding('truncate')))")
    lines = out.splitlines()
    assert "1234.57" in lines[0] and "False" in lines[0]
    assert lines[1] == "True"
    assert lines[2] == "23456.78"


def test_record_takes_its_fields_as_keywords(tmp_path):
    # What an LLM writes in a test: AcctRecord(acct_id=..., acct_balance=...); each value is assigned by its rule.
    m, c = ctx()
    src, api, _ = pygen.record_class("AcctRecord", m.types["cpy:ACCTREC"]["fields"], "b.types.acct_record", "# h", c)
    assert any("AcctRecord(field=value" in a for a in api)
    load(tmp_path, {"b.types.acct_record": src})
    out = py(tmp_path, "from decimal import Decimal\nfrom b.types.acct_record import AcctRecord\n"
                       "r = AcctRecord(acct_id='12', acct_balance=Decimal('5.00'))\n"
                       "print(repr(r.acct_id), r.acct_balance, r == AcctRecord(acct_balance=Decimal('5.00'), acct_id='12'))\n"
                       "try:\n    AcctRecord(nope=1)\nexcept TypeError as e:\n    print('TypeError', e)")
    assert "'12        ' 5.00 True" in out
    assert "TypeError" in out and "nope" in out and "acct_id" in out
