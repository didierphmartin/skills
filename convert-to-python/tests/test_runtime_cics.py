"""The runtime's Cics collaborator: task context (EIB, commarea), BMS screens, navigation and the handler result, on
a two-field map laid out by hand the way a BMS symbolic map copybook lays it out (12-byte prefix, then per field
NAMEL S9(4) COMP, NAMEF/NAMEA, NAMEC NAMEP NAMEH NAMEV in the output record, NAMEI / NAMEO)."""
import datetime as dt
import importlib.util
import json
import struct
import sys
from pathlib import Path

import pytest

from helpers import SKILL, SCRIPTS

CATALOG = Path("/Applications/XAMPP/xamppfiles/htdocs/codemap-java/plugins/cobol/platform.json")


def _load_runtime():
    pack = SKILL / "runtimes" / "cobol" / "python"
    spec = importlib.util.spec_from_file_location("cics_rt", pack / "__init__.py", submodule_search_locations=[str(pack)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cics_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from cics_rt import cics as C, dfh  # noqa: E402
from cics_rt.area import Area  # noqa: E402
from cics_rt.move import set_text  # noqa: E402

USERID = C.MapField("USERID", length_at=12, attr_at=14, data_at=19, length=8, out_at=19, color_at=15)
PASSWD = C.MapField("PASSWD", length_at=27, attr_at=29, data_at=34, length=8, out_at=34, color_at=None)
LAYOUT = C.MapLayout("COSGN0A", "COSGN00", input_record_length=42, output_record_length=42, fields=(USERID, PASSWD))
CLOCK = dt.datetime(2026, 11, 22, 9, 8, 7)


def cics(commarea=b"", aid="ENTER", map_input=None, transid="CC00", commit=None):
    return C.Cics(commarea=commarea, aid=aid, map_input=map_input or {}, transid=transid,
                  layouts={("COSGN0A", "COSGN00"): LAYOUT}, clock=lambda: CLOCK, commit=commit)


def eib(c, name):
    return C.EIB[name].number(c.eib)


def halfword(a, off):
    return struct.unpack(">h", a.slice(off, 2).bytes())[0]


class Program:
    """A translated program stands in as a function of the Cics context."""

    def __init__(self, cics, body):
        self.cics, self.body = cics, body

    def run(self):
        self.body(self.cics)


def run(c, body):
    return C.run_task(lambda x: Program(x, body), c)


def test_eib_from_request():
    c = cics(commarea=b"ABCDE", aid="PF3", transid="CC00")
    e = c.eib
    assert len(e) == 85
    assert e.slice(26, 1).string() == dfh.PF3 == "3"      # X'F3' in EBCDIC
    assert eib(c, "EIBCALEN") == 5
    assert C.EIB["EIBTRNID"].text(e) == "CC00"
    assert eib(c, "EIBTIME") == 90807                 # 0HHMMSS
    assert eib(c, "EIBDATE") == 126326                # 0CYYDDD: century 1 (20xx), 26, day 326
    assert eib(c, "EIBRESP") == 0 and eib(c, "EIBRESP2") == 0
    assert c.commarea.bytes() == b"ABCDE"


def test_commarea_empty_on_first_run():
    c = cics()
    assert eib(c, "EIBCALEN") == 0 and len(c.commarea) == 0


def test_unknown_aid_is_refused():
    with pytest.raises(ValueError):
        cics(aid="PF25")


def test_receive_map_fills_input():
    c = cics(map_input={"USERID": "ADMIN01", "PASSWD": "PASSWORD-TOO-LONG"})
    rec = Area.wrap(b"\xFF" * 42)
    resp = Area.of(4)
    c.receive_map("COSGN0A", "COSGN00", into=rec, resp=resp)
    assert halfword(rec, 12) == 7 and rec.get(14) == 0 and rec.slice(19, 8).string() == "ADMIN01 "
    assert halfword(rec, 27) == 8 and rec.slice(34, 8).string() == "PASSWORD"
    assert rec.slice(0, 12).bytes() == bytes(12)
    assert struct.unpack(">i", resp.bytes())[0] == dfh.RESP["NORMAL"] and eib(c, "EIBRESP") == 0


def test_receive_map_absent_field_is_low_values():
    c = cics(map_input={"USERID": "U1"})
    rec = Area.wrap(b"\xFF" * 42)
    c.receive_map("COSGN0A", "COSGN00", into=rec)
    assert halfword(rec, 27) == 0 and rec.slice(34, 8).bytes() == bytes(8)


def test_receive_map_mapfail():
    for aid, given in (("ENTER", {}), ("PF5", {}), ("CLEAR", {"USERID": "X"}), ("PA1", {"USERID": "X"})):
        c = cics(aid=aid, map_input=given)
        rec = Area.wrap(b"\xFF" * 42)
        resp, resp2 = Area.of(4), Area.wrap(b"\xFF" * 4)
        c.receive_map("COSGN0A", "COSGN00", into=rec, resp=resp, resp2=resp2)
        assert struct.unpack(">i", resp.bytes())[0] == dfh.RESP["MAPFAIL"] == 36
        assert struct.unpack(">i", resp2.bytes())[0] == 0
        assert eib(c, "EIBRESP") == 36
        assert rec.bytes() == b"\xFF" * 42             # INTO untouched
    c = cics(map_input={})
    with pytest.raises(C.Abend) as e:
        c.receive_map("COSGN0A", "COSGN00", into=Area.of(42))
    assert e.value.code == "AEI9"
    r = run(cics(map_input={}), lambda x: x.receive_map("COSGN0A", "COSGN00", into=Area.of(42)))
    assert r.abend == "AEI9"


def test_receive_map_unknown_field_is_refused():
    with pytest.raises(ValueError):
        cics(map_input={"NOPE": "x"}).receive_map("COSGN0A", "COSGN00", into=Area.of(42))


def out_record(userid="ADMIN01", passwd=""):
    rec = Area.of(42)
    rec.slice(19, 8).set_bytes(userid.encode().ljust(8))
    if passwd:
        rec.slice(34, 8).set_bytes(passwd.encode().ljust(8))
    return rec


def test_send_map_result_fields_and_attributes():
    def body(x):
        rec = out_record()
        set_text(rec.slice(14, 1), dfh.BMPRF)              # "/" = X'61'
        set_text(rec.slice(15, 1), dfh.RED)                # "2" = X'F2'
        x.send_map("COSGN0A", "COSGN00", rec, erase=True, freekb=True)
        x.return_("CC00", Area.wrap(b"STATE"))
    r = run(cics(), body)
    assert r.screen == "COSGN00.COSGN0A"
    assert r.map_output == {"USERID": "ADMIN01 "}         # PASSWD: all LOW-VALUES, not sent
    assert r.attributes == {"USERID": {"attr": "61", "color": "F2"}}
    assert r.cursor is None and r.message is None and r.abend is None
    assert r.sends == [{"kind": "map", "screen": "COSGN00.COSGN0A", "map_output": {"USERID": "ADMIN01 "},
                        "attributes": {"USERID": {"attr": "61", "color": "F2"}}, "cursor": None, "erase": True,
                        "freekb": True, "maponly": False, "dataonly": False, "eraseaup": False, "alarm": False}]


def test_send_map_maponly_and_resp():
    def body(x):
        resp = Area.wrap(b"\xFF" * 4)
        x.send_map("COSGN0A", "COSGN00", maponly=True, resp=resp)
        assert struct.unpack(">i", resp.bytes())[0] == 0
    r = run(cics(), body)
    assert r.screen == "COSGN00.COSGN0A" and r.map_output == {} and r.attributes == {}


def test_cursor_from_minus_one_length():
    def body(x):
        rec = out_record(passwd="SECRET")
        rec.slice(27, 2).set_bytes(struct.pack(">h", -1))
        x.send_map("COSGN0A", "COSGN00", rec, cursor=True)
    r = run(cics(), body)
    assert r.cursor == "PASSWD"
    assert r.map_output == {"USERID": "ADMIN01 ", "PASSWD": "SECRET  "}

    def no_cursor_option(x):
        rec = out_record()
        rec.slice(27, 2).set_bytes(struct.pack(">h", -1))
        x.send_map("COSGN0A", "COSGN00", rec)
    assert run(cics(), no_cursor_option).cursor is None   # without CURSOR, BMS ignores the -1 length


def test_cursor_position_is_refused():
    with pytest.raises(NotImplementedError):
        cics().send_map("COSGN0A", "COSGN00", out_record(), cursor=12)


def test_send_text_message():
    def body(x):
        x.send_map("COSGN0A", "COSGN00", out_record())
        x.send_text(Area.text("Thank you for using CardDemo.   "), erase=True, freekb=True)
    r = run(cics(), body)
    assert r.screen == "TERMINAL" and r.message == "Thank you for using CardDemo."
    assert r.map_output == {} and len(r.sends) == 2 and r.sends[0]["kind"] == "map"
    assert r.sends[1] == {"kind": "text", "message": "Thank you for using CardDemo.", "erase": True, "freekb": True}
    r = run(cics(), lambda x: x.send(b"PLAIN TEXT MESSAGE  ", length=10, erase=True))
    assert r.screen == "TERMINAL" and r.message == "PLAIN TEXT"
    assert r.sends == [{"kind": "send", "message": "PLAIN TEXT", "erase": True}]


def test_xctl_result():
    r = run(cics(), lambda x: x.xctl("COMEN01C", Area.wrap(b"COMM")))
    assert r.next == {"program": "COMEN01C"} and r.commarea == b"COMM" and r.screen is None
    r = run(cics(), lambda x: x.xctl("COMEN01C"))
    assert r.next == {"program": "COMEN01C"} and r.commarea == b""


def test_return_transid_with_commarea():
    r = run(cics(), lambda x: x.return_(transid="CC00", commarea=Area.wrap(b"ABCDEFGH"), length=5))
    assert r.next == {"transid": "CC00"} and r.commarea == b"ABCDE"


def test_return_transid_no_commarea():
    r = run(cics(commarea=b"OLD"), lambda x: x.return_(transid="CM00"))
    assert r.next == {"transid": "CM00"} and r.commarea == b""


def test_plain_return():
    r = run(cics(commarea=b"OLD"), lambda x: x.return_())
    assert r.next is None and r.commarea == b"" and r.abend is None
    r = run(cics(), lambda x: None)                        # falling off the end is RETURN
    assert r.next is None and r.screen is None and r.queues == {} and r.sends == []


class Commit:
    def __init__(self):
        self.log = []

    def commit(self):
        self.log.append("commit")

    def rollback(self):
        self.log.append("rollback")


def test_task_end_commits_and_abend_rolls_back():
    k = Commit()
    run(cics(commit=k), lambda x: x.return_())
    assert k.log == ["commit"]
    k = Commit()
    run(cics(commit=k, map_input={}), lambda x: x.receive_map("COSGN0A", "COSGN00", into=Area.of(42)))
    assert k.log == ["rollback"]


def test_python_errors_without_a_handler_propagate():
    with pytest.raises(ZeroDivisionError):
        run(cics(), lambda x: 1 / 0)


def test_dfheiblk_is_the_eib_layout():
    a = rt.platform.dfheiblk()
    assert len(a) == C.EIB_LENGTH == 85 and a.bytes() == bytes(85)


def test_dfh_values_match_catalog():
    if not CATALOG.exists():
        pytest.skip(f"{CATALOG} not present")
    entries = {e["name"]: e for e in json.loads(CATALOG.read_text())["entries"]}
    wrong = []
    for copybook, table in (("DFHAID", dfh.AID), ("DFHBMSCA", dfh.BMSCA)):
        for f in entries[copybook]["fields"]:
            if "value" not in f:
                continue
            want = bytes.fromhex(f["value"][2:4]).decode("cp037")   # the character the copybook declares
            name = f["name"][3:]
            if table.get(name) != want or getattr(dfh, name, None) != want:
                wrong.append(f"{f['name']} {f['value']}: runtime {table.get(name)!r}, catalog {want!r}")
            if rt.platform.constant(copybook, f["name"]) != want:
                wrong.append(f"platform.constant {f['name']}")
        extra = set(table) - {f["name"][3:] for f in entries[copybook]["fields"] if "value" in f}
        wrong += [f"{copybook}: DFH{n} has no catalog value" for n in sorted(extra)]
    assert not wrong, "\n".join(wrong)
    assert bytes([0x7D]).decode("cp037") == dfh.ENTER == "'"
    assert dfh.RESP == {v["name"]: v["value"] for v in entries["DFHRESP"]["values"]}


# -- Task 8: files, abends, system, time, queues, syncpoint ---------------------------------------------------------
def _load_keyed_store():
    spec = importlib.util.spec_from_file_location("keyed_store_t8", SCRIPTS / "templates/support/keyed_store.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["keyed_store_t8"] = mod
    spec.loader.exec_module(mod)
    return mod


ks = _load_keyed_store()


def store(*keys):
    s = ks.InMemoryKeyedStore(copy=lambda r: r)
    for k in keys:
        s.put(k.encode("latin-1"), (k + "-DATA").encode("latin-1").ljust(10, b" "))
    return s


def key(text):
    a = Area.of(len(text))
    set_text(a, text)
    return a


def resp_of(c):
    a = Area.of(4)
    return a, lambda: C._FULLWORD.number(a)


def test_read_normal_and_notfnd():
    c, st = cics(), store("K1", "K2")
    into, rid, (r, r2) = Area.of(10), key("K2"), (Area.of(4), Area.of(4))
    c.read(st, into=into, ridfld=rid, resp=r, resp2=r2)
    assert into.string() == "K2-DATA   " and C._FULLWORD.int_value(r) == dfh.RESP["NORMAL"]
    assert eib(c, "EIBRESP") == 0
    c.read(st, into=into, ridfld=key("K9"), resp=r, resp2=r2)
    assert C._FULLWORD.int_value(r) == dfh.RESP["NOTFND"] == eib(c, "EIBRESP")
    assert into.string() == "K2-DATA   "


def test_read_lengerr_truncates():
    c, st = cics(), store("K1")
    into, r = Area.of(4), Area.of(4)
    c.read(st, into=into, ridfld=key("K1"), resp=r)
    assert into.string() == "K1-D" and C._FULLWORD.int_value(r) == dfh.RESP["LENGERR"]


@pytest.mark.parametrize("cond,code", [("NOTFND", "AEIM"), ("DUPREC", "AEIN"), ("ENDFILE", "AEIT"), ("INVREQ", "AEIP"),
                                       ("LENGERR", "AEIV"), ("MAPFAIL", "AEI9"), ("PGMIDERR", "AEI0"),
                                       ("IOERR", "AEIQ"), ("NOTOPEN", "AEIS")])
def test_conditions_abend_codes(cond, code):
    c = cics()
    with pytest.raises(C.Abend) as e:
        c._respond(cond)
    assert e.value.code == code and eib(c, "EIBRESP") == dfh.RESP[cond]


def test_read_without_resp_abends():
    r = run(cics(), lambda x: x.read(store("K1"), into=Area.of(10), ridfld=key("K2")))
    assert r.abend == "AEIM"


def test_read_update_then_rewrite():
    c, st = cics(), store("K1")
    into, r = Area.of(10), Area.of(4)
    c.read(st, into=into, ridfld=key("K1"), update=True)
    assert st.is_locked(b"K1")
    set_text(into, "CHANGED")
    c.rewrite(st, from_=into, resp=r)
    assert st.get(b"K1") == b"CHANGED   " and not st.is_locked(b"K1") and C._FULLWORD.int_value(r) == 0
    c.rewrite(st, from_=into, resp=r)    # no READ UPDATE any more
    assert C._FULLWORD.int_value(r) == dfh.RESP["INVREQ"]


def test_delete_after_read_update_and_by_key():
    c, st = cics(), store("K1", "K2")
    c.read(st, into=Area.of(10), ridfld=key("K1"), update=True)
    c.delete(st)
    assert st.get(b"K1") is None
    c.delete(st, ridfld=key("K2"))
    assert st.records == {}
    r = Area.of(4)
    c.delete(st, ridfld=key("K2"), resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["NOTFND"]


def test_write_duprec():
    c, st = cics(), store("K1")
    r = Area.of(4)
    c.write(st, from_=Area.text("NEW-REC   "), ridfld=key("K2"), resp=r)
    assert st.get(b"K2") == b"NEW-REC   " and C._FULLWORD.int_value(r) == 0
    c.write(st, from_=Area.text("OTHER     "), ridfld=key("K1"), resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["DUPREC"] and st.get(b"K1") == b"K1-DATA   "


def test_startbr_notfnd():
    c, st = cics(), store("K1", "K2")
    r = Area.of(4)
    c.startbr(st, ridfld=key("K3"), resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["NOTFND"]
    c.startbr(st, ridfld=key("K15"), resp=r)           # GTEQ
    assert C._FULLWORD.int_value(r) == 0
    c.endbr(st)
    c.startbr(st, ridfld=key("K15"), gteq=False, resp=r)   # EQUAL
    assert C._FULLWORD.int_value(r) == dfh.RESP["NOTFND"]


def test_readnext_endfile():
    c, st = cics(), store("K1", "K2")
    into, rid, r = Area.of(10), key("K0"), Area.of(4)
    c.startbr(st, ridfld=rid)
    seen = []
    for _ in range(3):
        c.readnext(st, into=into, ridfld=rid, resp=r)
        seen.append((C._FULLWORD.int_value(r), rid.string(), into.string().rstrip()))
    assert seen == [(0, "K1", "K1-DATA"), (0, "K2", "K2-DATA"), (dfh.RESP["ENDFILE"], "K2", "K2-DATA")]
    c.endbr(st)


def test_readprev_order():
    c, st = cics(), store("K1", "K2", "K3")
    into, rid, r = Area.of(10), key("K3"), Area.of(4)
    c.startbr(st, ridfld=rid)
    got = []
    for _ in range(4):
        c.readprev(st, into=into, ridfld=rid, resp=r)
        got.append((C._FULLWORD.int_value(r), rid.string()))
    assert got == [(0, "K3"), (0, "K2"), (0, "K1"), (dfh.RESP["ENDFILE"], "K1")]


def test_readprev_from_high_values():
    c, st = cics(), store("K1", "K2")
    rid = Area.of(2)
    rid.fill(0xFF)
    c.startbr(st, ridfld=rid)
    c.readprev(st, into=Area.of(10), ridfld=rid)
    assert rid.string() == "K2"


def test_browse_misuse():
    c, st = cics(), store("K1")
    r = Area.of(4)
    c.readnext(st, into=Area.of(10), ridfld=key("K1"), resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["INVREQ"]
    c.startbr(st, ridfld=key("K1"))
    c.startbr(st, ridfld=key("K1"), resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["INVREQ"]
    c.endbr(st)
    with pytest.raises(C.Abend) as e:
        c.endbr(st)
    assert e.value.code == "AEIP"


def test_task_end_releases_locks_and_browse():
    st = store("K1", "K2")

    def body(x):
        x.read(st, into=Area.of(10), ridfld=key("K1"), update=True)
        x.startbr(st, ridfld=key("K1"))

    run(cics(), body)
    assert not st.any_locked() and st._browse is None


def test_task_end_runs_when_a_refusal_or_python_error_propagates():
    # no HANDLE ABEND: the refusal (or error) propagates, but the task still ends, rolled back as for an abend
    for fail, raised in ((lambda x: x.send_map("COSGN0A", "COSGN00", Area.of(42), cursor=5), NotImplementedError),
                         (lambda x: 1 / 0, ZeroDivisionError)):
        st, k = store("K1", "K2"), Commit()

        def body(x):
            x.read(st, into=Area.of(10), ridfld=key("K1"), update=True)
            x.startbr(st, ridfld=key("K2"))
            fail(x)

        with pytest.raises(raised):
            run(cics(commit=k), body)
        assert not st.any_locked() and st._browse is None and k.log == ["rollback"]


def test_handle_abend_runs_label():
    seen = []

    def body(x):
        x.handle_abend(lambda: (seen.append("label"), x.send_text(b"SORRY", erase=True)))
        x.send_text(b"BEFORE")
        x.abend("ABC1")
        seen.append("not reached")

    r = run(cics(), body)
    assert seen == ["label"] and r.abend is None and r.message == "SORRY"
    assert [s["message"] for s in r.sends] == ["BEFORE", "SORRY"]


def test_handler_is_cancelled_and_runs_once():
    def body(x):
        x.handle_abend(lambda: x.abend("AGN1"))
        x.abend("ABC1")

    assert run(cics(), body).abend == "AGN1"


def test_handle_abend_cancel():
    def body(x):
        x.handle_abend(lambda: None)
        x.handle_abend_cancel()
        x.abend("ABC1")

    assert run(cics(), body).abend == "ABC1"


def test_abend_inside_handler():
    def label(x):
        x.send_text(b"FAILED")
        x.abend("9999")

    def body(x):
        x.handle_abend(lambda: label(x))
        x.read(store(), into=Area.of(1), ridfld=key("K1"))

    k = Commit()
    r = run(cics(commit=k), body)
    assert r.abend == "9999" and r.message == "FAILED" and r.screen == "TERMINAL" and k.log == ["rollback"]


def test_transfer_from_handler_ends_normally():
    def body(x):
        x.handle_abend(lambda: x.xctl("COSGN00C"))
        x.abend("ABC1")

    k = Commit()
    r = run(cics(commit=k), body)
    assert r.abend is None and r.next == {"program": "COSGN00C"} and k.log == ["commit"]


def test_python_error_is_asra():
    seen = []
    r = run(cics(), lambda x: (x.handle_abend(lambda: seen.append("h")), 1 / 0))
    assert seen == ["h"] and r.abend is None
    r = run(cics(), lambda x: (x.handle_abend(lambda: x.abend("9999")), 1 / 0))
    assert r.abend == "9999"


def test_python_error_in_handler_propagates():
    with pytest.raises(ZeroDivisionError):
        run(cics(), lambda x: (x.handle_abend(lambda: 1 / 0), x.abend("A")))


def test_asra_code_reaches_the_result_without_label_result():
    def body(x):
        x.handle_abend(lambda: x.send_text(b"E"))
        1 / 0

    assert run(cics(), body).message == "E"


def test_handle_condition_pgmiderr_branches():
    seen = []

    def body(x):
        x.handle_condition(pgmiderr=lambda: (seen.append("pgm"), x.send_text(b"NO PROGRAM")))
        x._respond("PGMIDERR")
        seen.append("not reached")

    r = run(cics(), body)
    assert seen == ["pgm"] and r.message == "NO PROGRAM" and r.abend is None


def test_xctl_unknown_program_is_pgmiderr():
    def known(handle=None):
        c = C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CC00", layouts={}, clock=lambda: CLOCK,
                   programs=frozenset({"COSGN00C"}))
        return c

    assert run(known(), lambda x: x.xctl("NOPE    ")).abend == "AEI0"
    assert run(known(), lambda x: x.xctl("COSGN00C")).next == {"program": "COSGN00C"}
    seen = []

    def body(x):
        x.handle_condition(pgmiderr=lambda: (seen.append("pgm"), x.send_text(b"NO PROGRAM")))
        x.xctl("NOPE")

    r = run(known(), body)
    assert seen == ["pgm"] and r.message == "NO PROGRAM" and r.abend is None


def test_runtime_refusals_are_not_asra():
    def body(x):
        x.handle_abend(lambda: x.abend("9999"))
        x.send_map("COSGN0A", "COSGN00", Area.of(42), cursor=5)

    with pytest.raises(NotImplementedError):
        run(cics(), body)
    with pytest.raises(ValueError):    # a field the map does not have
        run(cics(map_input={"NOPE": "x"}),
            lambda x: (x.handle_abend(lambda: None), x.receive_map("COSGN0A", "COSGN00", Area.of(42))))
    with pytest.raises(LookupError):
        run(cics(), lambda x: (x.handle_abend(lambda: None), x.receive_map("X", "Y", Area.of(42))))


def test_second_read_update_is_invreq():
    c, st = cics(), store("K1", "K2")
    r = Area.of(4)
    c.read(st, into=Area.of(10), ridfld=key("K1"), update=True)
    c.read(st, into=Area.of(10), ridfld=key("K2"), update=True, resp=r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["INVREQ"] and not st.is_locked(b"K2")
    run(c, lambda x: None)
    assert not st.any_locked()


def test_pgmiderr_with_resp_does_not_branch():
    c, r = cics(), Area.of(4)
    c.handle_condition(pgmiderr=lambda: 1 / 0)
    c._respond("PGMIDERR", r)
    assert C._FULLWORD.int_value(r) == 27


def test_result_queues_is_a_copy():
    c = cics()
    c.writeq_td("CSMT", Area.text("HELLO"))
    res = c.result(None, None)
    res.queues["CSMT"].append(b"X")
    res.queues["OTHER"] = []
    assert c.queues == {"CSMT": [b"HELLO"]}


def test_eibtrnid_longer_than_four_is_refused():
    with pytest.raises(ValueError):
        cics(transid="CC001")


def test_assign():
    c = C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CC00", layouts={}, clock=lambda: CLOCK,
               applid="CARDAPPL", sysid="CD01")
    a, s = Area.of(10), Area.of(4)
    c.assign(applid=a, sysid=s)
    assert a.string() == "CARDAPPL  " and s.string() == "CD01"
    c.assign()


def test_inquire_program():
    c = C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="CC00", layouts={}, clock=lambda: CLOCK,
               programs=frozenset({"COSGN00C"}))
    assert c.inquire_program("COSGN00C ") == dfh.RESP["NORMAL"] and eib(c, "EIBRESP") == 0
    assert c.inquire_program("NOPE") == dfh.RESP["PGMIDERR"] and eib(c, "EIBRESP") == 27


def test_asktime_frozen_clock():
    c = cics()
    a = Area.of(8)
    c.asktime(a)
    ms = (CLOCK - dt.datetime(1900, 1, 1)) // dt.timedelta(milliseconds=1)
    assert C._ABSTIME.int_value(a) == ms == 4_004_327_287_000


def test_formattime_yyyymmdd_and_time():
    c = cics()
    a = Area.of(8)
    c.asktime(a)
    d, t, d2, t2 = Area.of(8), Area.of(8), Area.of(10), Area.of(8)
    c.formattime(a, yyyymmdd=d, time=t)
    assert d.string() == "20261122" and t.string() == "090807  "
    c.formattime(a, yyyymmdd=d2, datesep="/", time=t2, timesep=":")
    assert d2.string() == "2026/11/22" and t2.string() == "09:08:07"


def test_writeq_td():
    c, r = cics(), Area.of(4)
    c.writeq_td("CSMT", Area.text("ABCDEFG"), 3)
    c.writeq_td("CSMT", Area.text("XY"), resp=r)
    res = run(c, lambda x: None)
    assert res.queues == {"CSMT": [b"ABC", b"XY"]} and C._FULLWORD.int_value(r) == 0


def test_syncpoint_rollback():
    k = Commit()
    run(cics(commit=k), lambda x: (x.syncpoint(), x.syncpoint(rollback=True)))
    assert k.log == ["commit", "rollback", "commit"]


def test_syncpoint_without_commit_object():
    cics().syncpoint()


def test_task_end_commits():
    k = Commit()
    run(cics(commit=k), lambda x: x.return_())
    assert k.log == ["commit"]


def test_readprev_after_readnext_rereturns():
    c, st = cics(), store("K1", "K2", "K3")
    into, rid = Area.of(10), key("K0")
    c.startbr(st, ridfld=rid)
    got = []
    for step in (c.readnext, c.readnext, c.readprev, c.readprev):
        step(st, into=into, ridfld=rid)
        got.append(rid.string())
    assert got == ["K1", "K2", "K2", "K1"]


def test_readnext_after_readprev_rereturns():
    c, st = cics(), store("K1", "K2", "K3")
    into, rid = Area.of(10), key("K3")
    c.startbr(st, ridfld=rid)
    got = []
    for step in (c.readprev, c.readprev, c.readnext, c.readnext):
        step(st, into=into, ridfld=rid)
        got.append(rid.string())
    assert got == ["K3", "K2", "K2", "K3"]


def test_refuse_names_the_command_its_line_and_the_reason():
    """Cics.refuse: where a reported command stands (not supported for the profile, or a family the runtime does not
    provide yet), the task is refused naming the program, the command's source text, its line and the model's
    reason; a refusal, never an abend (run_task lets it through)."""
    t = C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="T1", layouts={})
    with pytest.raises(C.RefusedUnsupported) as e:
        t.refuse("EXEC CICS DUMP TRANSACTION DUMPCODE('X') END-EXEC", 28, "diagnostics: the backend's logging decides",
                 program="PROG1")
    assert str(e.value) == ("PROG1 line 28: EXEC CICS DUMP TRANSACTION DUMPCODE('X') END-EXEC: "
                            "diagnostics: the backend's logging decides")

    class P:
        def __init__(self, cics):
            self.cics = cics

        def run(self):
            self.cics.refuse("EXEC CICS ENQ RESOURCE(R) END-EXEC", 3, "ENQ is not provided by the runtime yet")
    with pytest.raises(C.RefusedUnsupported, match="line 3: EXEC CICS ENQ"):
        C.run_task(P, C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="T1", layouts={}))
