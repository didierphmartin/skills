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

from helpers import SKILL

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
    assert e.value.code == "MAPFAIL"
    r = run(cics(map_input={}), lambda x: x.receive_map("COSGN0A", "COSGN00", into=Area.of(42)))
    assert r.abend == "MAPFAIL"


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


def test_python_errors_are_not_swallowed():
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
