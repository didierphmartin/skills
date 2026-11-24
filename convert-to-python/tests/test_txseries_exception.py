"""Exception control on the runtime's Cics (P1c Task 7): HANDLE CONDITION for every condition (with a label or
none), IGNORE CONDITION, PUSH HANDLE / POP HANDLE, HANDLE AID, their scope per link level, the converter's exact
calls for them, and the fixture program tests/fixtures/txseries/exception (codemap-java's 0.7 export of EXC01C under
the aix profile) planned, translated by hand, placed, finished and run through its written cases.

IBM pages the rules come from (TXSeries 9.1 unless marked CICS TS):
- HANDLE CONDITION https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_handle_condition.html
- IGNORE CONDITION https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_ignore_condition.html
- PUSH HANDLE https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_push_handle.html
- POP HANDLE https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_pop_handle.html
- PUSH/POP and LINK https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_push_handle_pop_handle_cmd.html
- HANDLE AID https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_handle_aid.html
- NOHANDLE https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_nohandle.html
- RESP https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_resp_resp2.html
- CICS TS, MAPFAIL and HANDLE AID: https://ibm.com/support/knowledgecenter/SSGMCP_5.3.0/com.ibm.cics.ts.applicationprogramming.doc/topics/dfhp31o.html
- CICS TS, HANDLE CONDITION and LINK: https://www.ibm.com/support/knowledgecenter/SSGMCP_5.4.0/applications/designing/dfhp3_exc_handlecondition.html
"""
import copy
from types import SimpleNamespace
import importlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import FIXTURES, PROJECT_PY, SKILL, run
import core_common as common
import target_lang as T
from core_obligations import obligations

PACK = SKILL / "runtimes" / "cobol" / "python"
FIX = FIXTURES / "txseries" / "exception"
EXPORT = FIX / "export"
UNIT = "prog:EXC01C"
ITEM = f"item:{UNIT}"
PY = PROJECT_PY if Path(PROJECT_PY).exists() else sys.executable


def _load_runtime():
    spec = importlib.util.spec_from_file_location("exc_rt", PACK / "__init__.py", submodule_search_locations=[str(PACK)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["exc_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from exc_rt import cics as C, dfh  # noqa: E402
from exc_rt.area import Area  # noqa: E402

FIELD = C.MapField("F1", length_at=12, attr_at=14, data_at=15, length=4, out_at=15, color_at=None)
LAYOUT = C.MapLayout("M1", "MS1", input_record_length=19, output_record_length=19, fields=(FIELD,))


def task(profile="zos", aid="ENTER", map_input=None, **kw):
    return C.Cics(commarea=b"", aid=aid, map_input=map_input or {}, transid="T1", layouts={("M1", "MS1"): LAYOUT},
                  profile=profile, **kw)


class Prog:
    def __init__(self, t, body):
        self.t, self.body = t, body

    def run(self):
        self.body(self.t)


def link(x, run, **kw):
    """LINK of a program whose run is `run` (a fresh object per LINK, as the rendered call's factory gives)."""
    x.link(lambda: SimpleNamespace(run=run), "SUB", **kw)


def go(t, body):
    return C.run_task(lambda x: Prog(x, body), t)


def resp(t):
    return C.EIB["EIBRESP"].int_value(t.eib)


# --------------------------------------------------------------------------- HANDLE CONDITION


@pytest.mark.parametrize("cond", ["NOTFND", "DUPREC", "INVREQ", "IOERR", "ENDFILE", "LENGERR", "MAPFAIL", "PGMIDERR",
                                  "NOTOPEN", "DUPKEY"])
def test_handle_condition_any_condition(cond):
    """Any condition the runtime raises goes to its label (control never returns to the command)."""
    seen = []

    def body(x):
        x.handle_condition(**{cond.lower(): lambda: seen.append(cond)})
        x._respond(cond)
        seen.append("not reached")
    r = go(task(), body)
    assert seen == [cond] and r.abend is None


def test_handle_condition_registers_every_condition_of_the_table():
    """Every condition the TXSeries HANDLE CONDITION table lists (commands.json) is accepted: those with a number
    register their label; the ones TXSeries never raises are inert under txseries."""
    table = json.loads((PACK / "commands.json").read_text())["commands"]["HANDLE CONDITION"][0]["options"]
    t = task("aix")
    known = [c for c in table if c in dfh.RESP or not t.raises(c)]
    for c in known:
        t.handle_condition(**{c.lower(): lambda: None})
    assert t.handled() == {c for c in known if t.raises(c)}
    assert "ERROR" in t.handled() and "EOF" not in t.handled()


def test_handle_condition_without_label_takes_the_default_action():
    """A condition named without a label: the HANDLE in effect is deactivated and the default action (abend) is
    taken, even when ERROR has a label (IBM's example: ERROR(ERRHANDL) DUPREC(DUPRTN) LENGERR)."""
    went = []

    def body(x):
        x.handle_condition(error=lambda: went.append("error"), duprec=lambda: went.append("duprec"), lengerr=None)
        x._respond("LENGERR")
    assert go(task(), body).abend == "AEIV" and went == []

    def body2(x):
        x.handle_condition(notfnd=lambda: went.append("notfnd"))
        x.handle_condition(notfnd=None)
        x._respond("NOTFND")
    assert go(task(), body2).abend == "AEIM" and went == []


def test_error_catches_conditions_whose_default_is_an_abend():
    went = []

    def body(x):
        x.handle_condition(error=lambda: went.append("error"), duprec=lambda: went.append("duprec"))
        x._respond("NOTFND")
    assert go(task(), body).abend is None and went == ["error"]
    went.clear()
    go(task(), lambda x: (x.handle_condition(error=lambda: went.append("e"), duprec=lambda: went.append("d")),
                          x._respond("DUPREC")))
    assert went == ["d"]


def test_resp_and_nohandle_take_no_handle():
    """RESP (it implies NOHANDLE) and NOHANDLE deactivate HANDLE CONDITION for that command: no branch, no abend."""
    t, r = task(), Area.of(4)
    t.handle_condition(notfnd=lambda: 1 / 0, error=lambda: 1 / 0)
    t._respond("NOTFND", r)
    assert C._FULLWORD.int_value(r) == dfh.RESP["NOTFND"]
    t._respond("NOTFND", nohandle=True)
    assert resp(t) == dfh.RESP["NOTFND"]
    u = task()
    u._respond("IOERR", nohandle=True)          # no handler at all: NOHANDLE still means no abend
    assert resp(u) == dfh.RESP["IOERR"]


def test_more_than_sixteen_conditions_are_refused():
    many = {c.lower(): (lambda: None) for c in list(C.ABEND_CODES) + ["ERROR", "QIDERR", "ITEMERR", "ENQBUSY",
                                                                     "SYSIDERR", "NOTAUTH", "DISABLED"]}
    assert len(many) > 16
    with pytest.raises(C.RuntimeRefusal, match="16"):
        task().handle_condition(**many)
    with pytest.raises(C.RuntimeRefusal, match="16"):
        task().ignore_condition(*many)


def test_unknown_default_action_is_refused():
    """A condition whose default action this runtime does not know (no AEI code) is refused when nothing handles
    it, ERROR included: IBM sends only a default abend to ERROR."""
    t = task()
    t.handle_condition(error=lambda: None)
    with pytest.raises(C.RuntimeRefusal, match="SYSIDERR"):
        t._respond("SYSIDERR")


# --------------------------------------------------------------------------- IGNORE CONDITION


def test_ignore_condition():
    """IGNORE CONDITION: control returns after the command, the EIB set; a later HANDLE CONDITION overrides it, and
    an IGNORE overrides an earlier HANDLE. IGNORE CONDITION ERROR ignores every default abend."""
    seen = []

    def body(x):
        x.ignore_condition("NOTFND")
        x._respond("NOTFND")
        seen.append(resp(x))
        x.handle_condition(notfnd=lambda: seen.append("label"))
        x._respond("NOTFND")
        seen.append("not reached")
    r = go(task(), body)
    assert seen == [dfh.RESP["NOTFND"], "label"] and r.abend is None

    def body2(x):
        x.handle_condition(ioerr=lambda: seen.append("label"))
        x.ignore_condition("IOERR")
        x._respond("IOERR")
        x.ignore_condition("ERROR")
        x._respond("LENGERR")
        seen.append("after")
    seen.clear()
    assert go(task(), body2).abend is None and seen == ["after"]
    with pytest.raises(C.RuntimeRefusal, match="NOSUCH"):
        task().ignore_condition("NOSUCH")


def test_ignore_of_a_never_raised_condition_is_inert():
    t = task("aix")
    t.ignore_condition("EOF", "NOTFND")
    assert t.ignored_conditions() == {"NOTFND"}


# --------------------------------------------------------------------------- PUSH HANDLE / POP HANDLE


def test_push_pop_handle():
    """PUSH HANDLE suspends HANDLE CONDITION, IGNORE CONDITION, HANDLE AID and HANDLE ABEND (default actions in
    effect); POP HANDLE restores the set pushed last; nesting works; a POP with no PUSH is INVREQ (abend AEIP)."""
    seen = []

    def body(x):
        x.handle_condition(notfnd=lambda: seen.append("outer"))
        x.ignore_condition("IOERR")
        x.handle_abend(lambda: seen.append("abend exit"))
        x.push_handle()
        assert x.handled() == frozenset() and x.ignored_conditions() == frozenset()
        x.handle_condition(notfnd=lambda: seen.append("inner"))
        x.push_handle()
        assert x.handled() == frozenset()
        x.pop_handle()
        assert x.handled() == {"NOTFND"}
        x._respond("IOERR", nohandle=True)
        x.pop_handle()
        x._respond("IOERR")                 # ignored again
        seen.append("ioerr ignored")
        x._respond("NOTFND")
    r = go(task(), body)
    assert seen == ["ioerr ignored", "outer"] and r.abend is None

    def suspended(x):
        x.handle_condition(notfnd=lambda: seen.append("label"))
        x.push_handle()
        x._respond("NOTFND")
    seen.clear()
    assert go(task(), suspended).abend == "AEIM" and seen == []

    def abend_suspended(x):
        x.handle_abend(lambda: seen.append("exit"))
        x.push_handle()
        x.abend("X1")
    assert go(task(), abend_suspended).abend == "X1" and seen == []
    assert go(task(), lambda x: x.pop_handle()).abend == "AEIP"
    seen.clear()
    go(task(), lambda x: (x.handle_condition(invreq=lambda: seen.append("invreq")), x.pop_handle()))
    assert seen == ["invreq"]


def test_link_level_scope():
    """A LINK implies a PUSH HANDLE: the linked program starts with the default actions, its handlers end with it
    (the caller's are back), and its POP HANDLE cannot reach the caller's PUSH (INVREQ)."""
    seen = []

    def linked(x):
        assert x.handled() == frozenset()
        x.handle_condition(notfnd=lambda: seen.append("linked label"))
        x._respond("NOTFND")
        seen.append("not reached")

    def body(x):
        x.handle_condition(ioerr=lambda: seen.append("caller label"))
        link(x, lambda: linked(x))
        seen.append("after link")
        assert x.handled() == {"IOERR"}
        x.push_handle()
        link(x, lambda: x.pop_handle())
    r = go(task(), body)
    assert seen == ["linked label", "after link"] and r.abend == "AEIP"
    # the caller's handler is not the linked program's: its condition abends
    assert go(task(), lambda x: (x.handle_condition(notfnd=lambda: 1 / 0),
                                 link(x, lambda: x._respond("NOTFND")))).abend == "AEIM"
    # a plain RETURN ends the linked program only; a RETURN TRANSID / XCTL from it is not implemented
    assert go(task(), lambda x: (link(x, lambda: x.return_()), seen.append("back"))).abend is None
    assert seen[-1] == "back"
    with pytest.raises(C.RuntimeRefusal, match="LINK"):
        go(task(), lambda x: link(x, lambda: x.return_(transid="T2")))


def test_link_passes_the_commarea_and_restores_the_eib():
    """LINK COMMAREA LENGTH: the linked program's DFHCOMMAREA is the caller's area (a pointer is passed: what it
    changes, the caller sees), EIBCALEN its length; back in the caller, EIBCALEN is the caller's again and EIBRESP /
    EIBRESP2 are the LINK command's (NORMAL), not those of the linked program's last command."""
    seen = []
    mine = Area.wrap(b"ABCDEFGH")

    def linked(x):
        seen.append((C.EIB["EIBCALEN"].int_value(x.eib), x.commarea.bytes()))
        x.commarea.slice(0, 2).set_bytes(b"zz")
        x._respond("NOTFND", nohandle=True)

    def body(x):
        link(x, lambda: linked(x), commarea=mine, length=4)
        seen.append((C.EIB["EIBCALEN"].int_value(x.eib), resp(x), C.EIB["EIBRESP2"].int_value(x.eib)))
        link(x, lambda: seen.append(C.EIB["EIBCALEN"].int_value(x.eib)))
    t = C.Cics(commarea=b"12345", aid="ENTER", map_input={}, transid="T1", layouts={}, profile="zos")
    go(t, body)
    assert seen == [(4, b"ABCD"), (5, dfh.RESP["NORMAL"], 0), 0] and mine.bytes() == b"zzCDEFGH"
    assert t.commarea.bytes() == b"12345"
    with pytest.raises(C.RuntimeRefusal, match="LENGTH"):
        go(task(), lambda x: link(x, lambda: None, commarea=Area.of(2), length=3))


def test_each_link_builds_a_fresh_program():
    """Each LINK calls the factory again: a new object, so its storage is the initial one (CICS TS, "Rules for
    calling subprograms": a new initialized copy of WORKING-STORAGE on each entry)."""
    made = []

    class Sub:
        def __init__(self):
            self.calls = 0
            made.append(self)

        def run(self):
            self.calls += 1
    go(task(), lambda x: (x.link(Sub, "SUB"), x.link(Sub, "SUB")))
    assert [m.calls for m in made] == [1, 1]


def test_link_nesting_beyond_the_bound_is_refused():
    def deeper(x):
        x.link(lambda: SimpleNamespace(run=lambda: deeper(x)), "LOOPPGM")
    with pytest.raises(C.RuntimeRefusal, match=r"LINK LOOPPGM: more than 32 nested LINK levels \(LOOPPGM > LOOPPGM"):
        go(task(), deeper)


def test_abend_exit_branches_at_its_level():
    """A HANDLE ABEND exit runs at the level that set it (here the task's, after a linked program's abend went up):
    a condition the exit raises takes that level's HANDLE CONDITION label."""
    seen = []

    def body(x):
        x.handle_condition(notfnd=lambda: seen.append("label"))
        x.handle_abend(lambda: (seen.append("exit"), x._respond("NOTFND"), seen.append("not reached")))
        link(x, lambda: x.abend("X1"))
    assert go(task(), body).abend is None and seen == ["exit", "label"]


# --------------------------------------------------------------------------- HANDLE AID


def test_handle_aid_branches():
    """After the input command (RECEIVE MAP) completes, control goes to the label of the key pressed; ANYKEY is any
    PA, PF or CLEAR key but not ENTER; an option without a label takes its key out (it returns to the program)."""
    def body(seen):
        def b(x):
            x.handle_aid(pa1=lambda: seen.append("pa1"), anykey=lambda: seen.append("any"), pf10=None)
            x.receive_map("M1", "MS1", Area.of(19))
            seen.append("after")
        return b
    for aid, want in (("PA1", ["pa1"]), ("PF5", ["any"]), ("CLEAR", ["any"]), ("ENTER", ["after"]),
                      ("PF10", ["after"])):
        seen = []
        r = go(task(aid=aid, map_input={"F1": "AB"}), body(seen))
        assert seen == want and r.abend is None, aid

    def later(seen):
        def b(x):
            x.handle_aid(anykey=lambda: seen.append("any"))
            x.handle_aid(pf3=lambda: seen.append("pf3"), pf10=None)     # set after ANYKEY: the key's own entry
            x.receive_map("M1", "MS1", Area.of(19))
            seen.append("after")
        return b
    for aid, want in (("PF3", ["pf3"]), ("PF10", ["after"]), ("PF4", ["any"])):
        seen = []
        go(task(aid=aid, map_input={"F1": "AB"}), later(seen))
        assert seen == want, aid


def test_handle_aid_anykey_after_the_key_is_refused():
    """ANYKEY registered by a later HANDLE AID than a key's own entry: IBM states neither which one wins, so the
    runtime refuses rather than choose; a key ANYKEY does not cover, and ANYKEY alone, still work."""
    def earlier(seen):
        def b(x):
            x.handle_aid(pf3=lambda: seen.append("pf3"), pf10=None, enter=lambda: seen.append("enter"))
            x.handle_aid(anykey=lambda: seen.append("any"))
            x.receive_map("M1", "MS1", Area.of(19))
        return b
    for aid in ("PF3", "PF10"):
        with pytest.raises(C.RuntimeRefusal, match="ANYKEY"):
            go(task(aid=aid, map_input={"F1": "AB"}), earlier([]))
    for aid, want in (("PF4", ["any"]), ("ENTER", ["enter"])):
        seen = []
        go(task(aid=aid, map_input={"F1": "AB"}), earlier(seen))
        assert seen == want, aid


def test_handle_aid_takes_precedence_over_mapfail():
    """CICS TS: with a HANDLE AID label for the key received and a HANDLE CONDITION MAPFAIL, control goes to the
    AID's label; EIBRESP still holds MAPFAIL. RESP or NOHANDLE on the RECEIVE: no AID label is taken."""
    seen = []

    def body(x):
        x.handle_condition(mapfail=lambda: seen.append("mapfail"))
        x.handle_aid(clear=lambda: (seen.append("clear"), seen.append(resp(x))))
        x.receive_map("M1", "MS1", Area.of(19))
    go(task(aid="CLEAR"), body)
    assert seen == ["clear", dfh.RESP["MAPFAIL"]]
    seen.clear()

    def with_resp(x):
        x.handle_aid(clear=lambda: seen.append("clear"), enter=lambda: seen.append("enter"))
        r = Area.of(4)
        x.receive_map("M1", "MS1", Area.of(19), resp=r)
        x.receive_map("M1", "MS1", Area.of(19), nohandle=True)
        seen.append(C._FULLWORD.int_value(r))
    go(task(aid="CLEAR"), with_resp)
    assert seen == [dfh.RESP["MAPFAIL"]]


def test_handle_aid_never_raised_keys_are_inert():
    t = task("aix")
    t.handle_aid(lightpen=lambda: None, operid=lambda: None, trigger=lambda: None, pf1=lambda: None)
    assert t.handled_aids() == {"PF1"}
    u = task("zos")
    u.handle_aid(lightpen=lambda: None, clrpartn=lambda: None)
    assert u.handled_aids() == {"PEN", "CLRP"}
    with pytest.raises(C.RuntimeRefusal, match="PF25"):
        u.handle_aid(pf25=lambda: None)


# --------------------------------------------------------------------------- never raised


def test_never_raised_condition_is_inert():
    """HANDLE CONDITION EOF (rendered from the table, label or none) registers nothing under txseries; under
    cics-ts it is registered and branched to."""
    for prof, inert in (("aix", True), ("zos", False)):
        t = task(prof)
        t.handle_condition(eof=lambda: None, notfnd=lambda: None)
        assert ("EOF" in t.handled()) is not inert and "NOTFND" in t.handled()
        t.handle_condition(eof=None)
        assert "EOF" not in t.handled()
    seen = []
    go(task("zos"), lambda x: (x.handle_condition(eof=lambda: seen.append("eof")), x._respond("EOF")))
    assert seen == ["eof"]
    with pytest.raises(C.RuntimeRefusal, match="never raises"):
        task("aix")._respond("EOF")


# --------------------------------------------------------------------------- rendering


def _cmd(command, options):
    return {"command": command, "options": options, "supported": True, "line": 1, "text": command}


def names(ident, kind="area"):
    return f"self.p_{ident.split('#')[-1].lower().replace('-', '_')}" if kind == "label" else None


def test_rendered_calls():
    lab = {"label": "prog:X#9000-ERR"}
    assert T.render_cics(_cmd("HANDLE CONDITION", {"NOTFND": lab, "LENGERR": True, "QZERO": lab}), names) == \
        "self.cics.handle_condition(notfnd=self.p_9000_err, lengerr=None, qzero=self.p_9000_err)"
    assert T.render_cics(_cmd("IGNORE CONDITION", {"NOTFND": True, "EOF": True}), names) == \
        'self.cics.ignore_condition("NOTFND", "EOF")'
    assert T.render_cics(_cmd("PUSH HANDLE", {}), names) == "self.cics.push_handle()"
    assert T.render_cics(_cmd("POP HANDLE", {}), names) == "self.cics.pop_handle()"
    assert T.render_cics(_cmd("HANDLE AID", {"PF3": lab, "ANYKEY": lab, "PA1": True}), names) == \
        "self.cics.handle_aid(pf3=self.p_9000_err, anykey=self.p_9000_err, pa1=None)"
    assert T.render_cics(_cmd("RECEIVE MAP", {"MAP": {"literal": "M1"}, "MAPSET": {"literal": "MS1"},
                                             "INTO": {"field": "x"}, "NOHANDLE": True}),
                         lambda i, k="area": "self.ws.x_area()") == \
        'self.cics.receive_map("M1", "MS1", into=self.ws.x_area(), nohandle=True)'
    # LINK: the program the model resolved, run through the platform's link (its own handler level)
    link = _cmd("LINK", {"PROGRAM": {"literal": "SUB"}, "COMMAREA": {"field": "x"},
                         "LENGTH": {"length_of": "x", "bytes": 20}})
    link["target"] = "prog:SUB"
    nm = lambda i, k="area": {"program": "self.sub", "area": "self.ws.x_area()"}.get(k)   # noqa: E731
    assert T.render_cics(link, nm) == \
        'self.cics.link(self.sub, "SUB", commarea=self.ws.x_area(), length=20)'

    assert T.render_cics(dict(link, target=None), nm) is None
    assert T.render_cics(link, lambda i, k="area": None if k == "program" else "self.ws.x_area()") is None
    # a condition or key the source names twice: no call with a repeated keyword (nothing is chosen)
    twice = _cmd("HANDLE CONDITION", {"NOTFND": lab})
    twice["text"] = "EXEC CICS HANDLE CONDITION NOTFND(9000-ERR) ERROR(X) NOTFND END-EXEC"
    assert T.render_cics(twice, names) is None
    once = dict(twice, text="EXEC CICS HANDLE CONDITION NOTFND(9000-ERROR) ERROR END-EXEC")
    assert T.render_cics(once, names) is not None             # ERROR inside a label is not the option
    aid2 = _cmd("HANDLE AID", {"PF3": lab})
    aid2["text"] = "EXEC CICS HANDLE AID PF3(A) PF3(B) END-EXEC"
    assert T.render_cics(aid2, names) is None
    # a label that cannot be named is not written by guess
    assert T.render_cics(_cmd("HANDLE CONDITION", {"NOTFND": {"unresolved": True, "text": "X"}}), names) is None


def test_table_lists_every_condition_of_the_command_table():
    """commands.json's HANDLE CONDITION / IGNORE CONDITION options are the TXSeries table's conditions (codemap-java's
    cics_txseries.json, checked when it is present), HANDLE AID's its keys."""
    table = json.loads((PACK / "commands.json").read_text())["commands"]
    src = Path("/Applications/XAMPP/xamppfiles/htdocs/codemap-java/plugins/cobol/cics_txseries.json")
    if not src.exists():
        pytest.skip(f"{src} is absent")
    forms = json.loads(src.read_text())["forms"]
    for form in ("HANDLE CONDITION", "IGNORE CONDITION", "HANDLE AID"):
        assert set(table[form][0]["options"]) == set(forms[form]["options"]), form
    assert all(v == [c.lower(), "label?"] for c, v in table["HANDLE CONDITION"][0]["options"].items())
    assert all(v == [None, "name"] for v in table["IGNORE CONDITION"][0]["options"].values())


# --------------------------------------------------------------------------- end to end


def test_fixture_obligations():
    m = common.load_model(EXPORT)
    assert m.platform_profile()["name"] == "aix"
    o = {x["id"]: x for x in obligations(m, m.items[ITEM], {}, "none", T)}
    calls = [x["call"] for k, x in sorted(o.items()) if k.startswith("cics:") and "call" in x]
    assert not [x for k, x in o.items() if k.startswith("cics:") and "call" not in x]
    for want in ("self.cics.push_handle()", "self.cics.pop_handle()", 'self.cics.ignore_condition("NOTFND")'):
        assert want in calls
    assert any(c.startswith("self.cics.handle_aid(pf3=self.") and "pa1=None" in c for c in calls), calls
    assert any(c.startswith("self.cics.handle_condition(mapfail=self.") and "eof=self." in c for c in calls), calls
    # the LINK is an exact call through the platform (its own handler level); the model's call edge stays
    assert o[f"cics:{UNIT}#0000-MAIN:42"]["call"] == o[f"cics:{UNIT}#0000-MAIN:46"]["call"] == LINK_CALL
    main = next(r for r in m.units[UNIT]["routines"] if r["name"] == "0000-MAIN")
    assert any(c.get("target") == "prog:EXC02C" and c.get("line") == 42 for c in main["calls"])


LINK_CALL = 'self.cics.link(self.exc02c, "EXC02C", commarea=self.ws.ws_commarea_area(), length=20)'


def _with_a_plain_call(tmp):
    """The fixture's export with EXC01C also CALLing EXC02C (a plain call at line 97, 8100-BAD-KEY)."""
    out = tmp / "export"
    shutil.copytree(EXPORT, out)
    f = out / "units" / "prog_EXC01C.json"
    u = json.loads(f.read_text())
    r = next(r for r in u["routines"] if r["name"] == "8100-BAD-KEY")
    r["calls"].append({"target": "prog:EXC02C", "dispatch": "static", "candidates": ["prog:EXC02C"], "how": "parsed",
                       "expr": "CALL 'EXC02C'", "line": 97, "evidence": []})
    f.write_text(json.dumps(u))
    return out


def test_link_to_a_callee_also_called_directly_is_a_blocker(tmp_path):
    """A callee both CALLed and LINKed by one unit cannot be one collaborator (a fresh program per LINK and a plain
    object): each LINK is a blocker the answer must report, never a plain call; place refuses an answer that writes
    one."""
    m = common.load_model(_with_a_plain_call(tmp_path))
    o = {x["id"]: x for x in obligations(m, m.items[ITEM], {}, "none", T)}
    for line in (42, 46):
        x = o[f"cics:{UNIT}#0000-MAIN:{line}"]
        assert x["call"].startswith('self.cics.refuse("EXEC CICS LINK') and x["must_report"] is True
        assert "callee both CALLed and LINKed: not supported" in x["text"] and "`reported`" in x["text"]
    _, _, p = _place_all(tmp_path / "p", export=_with_a_plain_call(tmp_path / "e"), fill="self.exc02c.run()")
    assert p.returncode == 1, p.stdout
    assert f"obligations: cics:{UNIT}#0000-MAIN:42 must be in `reported`, never written" in p.stdout


def _answer(repo, bundle, edit=None, fill=None):
    pkg = common.load_state(repo)[0]["package"]
    rtm = f"{pkg}.runtime.cobol"
    name = bundle["item"]["unit"].split(":", 1)[1]
    a = bundle["answer_template"]
    members = (FIX / f"translation-{name}.py.txt").read_text()
    by_routine = {}                     # @<routine>:<n>@: the n-th command call of the routine, in line order
    for o in sorted((o for o in bundle["obligations"] if o.get("call")),
                    key=lambda o: int(o["id"].rsplit(":", 1)[1])):
        by_routine.setdefault(o["id"].split("#")[-1].rsplit(":", 1)[0], []).append(o["call"])
    for routine, calls in by_routine.items():
        for n, call in enumerate(calls, 1):
            members = members.replace(f"@{routine}:{n}@", call)
    if fill is not None:                # a command with no exact call written by hand (the test's plain call)
        members = re.sub(r"@[0-9A-Z-]+:\d+@", fill, members)
    assert "@" not in members, [ln for ln in members.splitlines() if "@" in ln]
    a["members"] = edit(members) if edit else members
    a["imports"] = [f"from {rtm} import dfh", f"from {rtm}.cics import EIB", f"from {rtm}.move import set_text"]
    covers = "".join(f"# covers: {o['id']}\n" for o in bundle["obligations"] if o["test_required"])
    a["tests"] = [{"path": f"tests/app/test_{name.lower()}.py", "text": covers + "def test_placeholder():\n    pass\n"}]
    a["obligations"] = [{"id": o["id"], "how": "as the source", "where": "its method"} for o in bundle["obligations"]]
    a["signatures"] = ["def run(self) -> None:"]
    return a


def _place_all(tmp, edit=None, export=EXPORT, fill=None):
    """Plans the fixture with its cases and places each item's hand translation (edit: changes EXC01C's); returns
    (repo, cases, the last place run)."""
    cases = tmp / "cases"
    shutil.copytree(FIX / "cases", cases)
    repo = tmp / "repo"
    run("plan.py", "--model", export, "--repo", repo, "--start", "cli", "--mode", "workflow", "--cases", cases, check=0)
    p = None
    while True:
        b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
        if b["status"] != "ITEM":
            return repo, cases, p
        f = tmp / "answer.json"
        mine = b["item"]["unit"] == UNIT
        f.write_text(json.dumps(_answer(repo, b, edit if mine else None, fill if mine else None)))
        p = run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")
        if p.returncode != 0:
            return repo, cases, p


def test_place_refuses_a_link_written_as_a_plain_call(tmp_path):
    """The translator cannot call the linked program directly (its handlers would leak into it): place refuses an
    answer without the exact LINK call."""
    _, _, p = _place_all(tmp_path, lambda m: m.replace(LINK_CALL, "self.exc02c().run()"))
    assert p.returncode == 1, p.stdout
    assert f"obligations: cics:{UNIT}#0000-MAIN:42 call missing or changed" in p.stdout


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("exception")
    repo, cases, p = _place_all(tmp)
    assert p.returncode == 0, p.stdout + p.stderr
    fin = run("finish.py", "--repo", repo, "--mode", "chat", "--no-git",
              env={**__import__("os").environ, "CONVERT_PYTHON": PY})
    pkg = common.load_state(repo)[0]["package"]
    sys.path.insert(0, str(repo / "src"))
    try:
        yield {"repo": repo, "pkg": pkg, "finish": fin, "cases": cases}
    finally:
        sys.path.remove(str(repo / "src"))
        for k in [k for k in sys.modules if k == pkg or k.startswith(pkg + ".")]:
            del sys.modules[k]


def test_end_to_end_cases_pass(project):
    out = project["finish"].stdout
    assert "build: pytest passed" in out, out[-3000:]
    pkg = project["pkg"]
    oc = importlib.import_module(f"{pkg}.runtime.cobol.oracle_case")
    h = importlib.import_module(f"{pkg}.handlers")
    ks = importlib.import_module(f"{pkg}.support.keyed_store")
    assert h.PROFILE["name"] == "aix"
    dirs = sorted(p.parent for p in (project["cases"]).rglob("case.json"))
    assert len(dirs) >= 8
    for d in dirs:
        r = oc.run_cics(d, h.run, h.RECORDS, ks.InMemoryKeyedStore, profile=h.PROFILE)
        assert oc.compare_cics(d, r) == [], d.name
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_cics_cases.py"],
                       cwd=project["repo"], capture_output=True, text=True,
                       env={**__import__("os").environ, "ORACLE_CASES": str(project["cases"])})
    assert p.returncode == 0 and f"{len(dirs)} passed" in p.stdout, p.stdout[-3000:]
