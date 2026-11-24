"""Temporary storage and transient data queues on the runtime's Cics (P1c Task 8): WRITEQ TS (ITEM, REWRITE,
MAIN/AUXILIARY, NUMITEMS), READQ TS (ITEM, NEXT, NUMITEMS), DELETEQ TS through the TsQueues collaborator (the
in-memory one here), READQ TD and DELETEQ TD on the task's TD queues, the terminal id (EIBTRMID) a queue is named
after, the AEI abend codes and the DFHRESP number of QZERO, the converter's exact calls, and the fixture program
tests/fixtures/txseries/queues (codemap-java's 0.7 export of TSQ01C under the aix profile) planned, translated by
hand, placed, finished and run through its written cases.

IBM pages the rules come from (TXSeries 9.1 unless marked CICS TS):
- WRITEQ TS https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_writeq_ts.html
- READQ TS https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_readq_ts.html
- DELETEQ TS https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_deleteq_ts.html
- READQ TD https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_readq_td.html
- DELETEQ TD https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_deleteq_td.html
- LENGTH in COBOL https://www.ibm.com/docs/en/SSAL2T_10.1/reference/r_length.html
- CICS TS WRITEQ TS https://www.ibm.com/docs/en/SSGMCP_5.6.0/reference-applications/commands-api/dfhp4_writeqts.html
- CICS TS READQ TS https://www.ibm.com/docs/en/SSGMCP_5.6.0/reference-applications/commands-api/dfhp4_readqts.html
- CICS TS READQ TD (23 QZERO) https://www.ibm.com/docs/en/SSGMCP_5.6.0/reference-applications/commands-api/dfhp4_readqtd.html
- CICS TS abend codes AEIR, AEIW, AEIZ, AEYH https://www.ibm.com/docs/en/SSGMCP_5.5.0/reference/abend-codes/dfhg4_AExx.html
"""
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
FIX = FIXTURES / "txseries" / "queues"
EXPORT = FIX / "export"
UNIT = "prog:TSQ01C"
ITEM = f"item:{UNIT}"
PY = PROJECT_PY if Path(PROJECT_PY).exists() else sys.executable


def _load_runtime():
    spec = importlib.util.spec_from_file_location("tsq_rt", PACK / "__init__.py", submodule_search_locations=[str(PACK)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["tsq_rt"] = mod
    spec.loader.exec_module(mod)
    return mod


rt = _load_runtime()
from tsq_rt import cics as C, dfh  # noqa: E402
from tsq_rt.area import Area  # noqa: E402


def task(profile="zos", **kw):
    return C.Cics(commarea=b"", aid="ENTER", map_input={}, transid="T1", layouts={}, profile=profile, **kw)


class Prog:
    def __init__(self, t, body):
        self.t, self.body = t, body

    def run(self):
        self.body(self.t)


def go(t, body):
    return C.run_task(lambda x: Prog(x, body), t)


HALF = "PIC S9(4) COMP"


def half(v=0, pic=HALF):
    """A 16-bit binary option field as the converter writes it: (its bytes, its declared type)."""
    a = Area.of(2)
    C.Field(pic, 0, 2).set(a, v)
    return a, pic


def hv(a):
    return C.Field(a[1], 0, 2).int_value(a[0])


def items(snap):
    return {n: q["items"] for n, q in snap.items()}


def fullword():
    return Area.of(4)


def rv(a):
    return C._FULLWORD.int_value(a)


def eib(t, name):
    return C.EIB[name].int_value(t.eib)


# --------------------------------------------------------------------------- conditions, codes


def test_qzero_resp_number_and_queue_abend_codes():
    """QZERO is 23 (CICS TS READQ TD page, "23 QZERO"); unhandled QIDERR, ITEMERR, QZERO and NOSPACE abend AEYH,
    AEIZ, AEIW and AEIR (CICS TS abend codes: "<condition> condition not handled")."""
    assert dfh.RESP["QZERO"] == 23
    assert {k: C.ABEND_CODES[k] for k in ("QIDERR", "ITEMERR", "QZERO", "NOSPACE")} == \
        {"QIDERR": "AEYH", "ITEMERR": "AEIZ", "QZERO": "AEIW", "NOSPACE": "AEIR"}


def test_handle_condition_qzero_branches():
    """HANDLE CONDITION QZERO(label) registers (Task 7's runtime refused it: no DFHRESP number known)."""
    seen = []
    t = task(td={"TDQ1": []})

    def body(x):
        x.handle_condition(qzero=lambda: seen.append(eib(x, "EIBRESP")))
        x.readq_td("TDQ1", into=Area.of(4))
        seen.append("after")
    assert go(t, body).abend is None
    assert seen == [23]


# --------------------------------------------------------------------------- WRITEQ TS


def test_writeq_ts_creates_and_appends():
    """The first write creates the queue as item 1, later ones follow; ITEM receives the item number, NUMITEMS the
    items now in the queue; MAIN / AUXILIARY change nothing here (the in-memory queue has one storage)."""
    t = task()
    item, num = half(), half()
    t.writeq_ts(queue="Q1", from_=Area.text("AAAA"), item=item, main=True)
    assert hv(item) == 1
    t.writeq_ts(queue="Q1", from_=Area.text("BBBBBB"), length=3, numitems=num, auxiliary=True)
    t.writeq_ts(queue="Q1", from_=Area.text("CC"), item=item, numitems=num)
    assert hv(item) == 3 and hv(num) == 3
    assert items(t.ts.snapshot()) == {"Q1": [b"AAAA", b"BBB", b"CC"]}
    assert eib(t, "EIBRESP") == 0
    with pytest.raises(C.RuntimeRefusal, match="MAIN"):
        t.writeq_ts(queue="Q1", from_=Area.text("X"), main=True, auxiliary=True)


def test_writeq_ts_rewrite():
    """REWRITE replaces the item ITEM names; QIDERR when the queue does not exist, ITEMERR for an item outside it;
    REWRITE needs ITEM and takes no NUMITEMS (CICS TS)."""
    t = task(ts=C.InMemoryTsQueues({"Q1": [b"A", b"B"]}))
    t.writeq_ts(queue="Q1", from_=Area.text("Z"), item=half(2), rewrite=True)
    assert items(t.ts.snapshot()) == {"Q1": [b"A", b"Z"]}
    r = fullword()
    t.writeq_ts(queue="NOQ", from_=Area.text("Z"), item=half(1), rewrite=True, resp=r)
    assert rv(r) == dfh.RESP["QIDERR"] == 44
    t.writeq_ts(queue="Q1", from_=Area.text("Z"), item=half(3), rewrite=True, resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"] == 26
    with pytest.raises(C.Abend, match="AEIZ"):
        t.writeq_ts(queue="Q1", from_=Area.text("Z"), item=half(0), rewrite=True)
    with pytest.raises(C.RuntimeRefusal, match="ITEM"):
        t.writeq_ts(queue="Q1", from_=Area.text("Z"), rewrite=True)
    with pytest.raises(C.RuntimeRefusal, match="NUMITEMS"):
        t.writeq_ts(queue="Q1", from_=Area.text("Z"), item=half(1), rewrite=True, numitems=half())


def test_writeq_ts_lengerr_and_item_limit():
    """LENGERR for a LENGTH of zero or less (both platforms) and beyond 32763 (CICS TS); ITEMERR past 32767 items."""
    for profile in ("zos", "aix"):
        r = fullword()
        t = task(profile)
        t.writeq_ts(queue="Q1", from_=Area.text("AB"), length=0, resp=r)
        assert rv(r) == dfh.RESP["LENGERR"]
        assert items(t.ts.snapshot()) == {}
    big = Area.of(32764)
    r = fullword()
    task("zos").writeq_ts(queue="Q1", from_=big, resp=r)
    assert rv(r) == dfh.RESP["LENGERR"]
    t = task("aix")
    t.writeq_ts(queue="Q1", from_=big, resp=r)
    assert rv(r) == 0
    full = C.InMemoryTsQueues({"Q1": [b"x"] * 32767})
    task(ts=full).writeq_ts(queue="Q1", from_=Area.text("y"), resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"] and len(items(full.snapshot())["Q1"]) == 32767


# --------------------------------------------------------------------------- READQ TS


def test_readq_ts_item_and_next():
    """ITEM reads that item; NEXT the one after the last retrieved by any task (an ITEM read is a retrieval), so the
    position is the store's and outlives the task; NEXT past the end and an item outside the queue are ITEMERR;
    NUMITEMS gets the number of items."""
    store = C.InMemoryTsQueues({"Q1": [b"ONE", b"TWO", b"THREE"]})
    t = task(ts=store)
    into, num = Area.of(5), half()
    t.readq_ts(queue="Q1", into=into, item=2, numitems=num)
    assert into.bytes() == b"TWO\x00\x00" and hv(num) == 3
    t.readq_ts(queue="Q1", into=into, next=True)
    assert into.bytes() == b"THREE"
    r = fullword()
    t.readq_ts(queue="Q1", into=into, next=True, resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"]
    t.readq_ts(queue="Q1", into=into, item=4, resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"]
    t2 = task(ts=store)                     # another task: the position stays (by any task)
    t2.readq_ts(queue="Q1", into=into, item=1)
    t2.readq_ts(queue="Q1", into=into, next=True)
    assert into.bytes() == b"TWOEE"
    with pytest.raises(C.RuntimeRefusal, match="ITEM and NEXT"):
        t2.readq_ts(queue="Q1", into=into, item=1, next=True)


def test_readq_ts_next_on_a_fresh_queue_and_the_default():
    """R30. Neither ITEM nor NEXT: NEXT, IBM's stated default (CICS TS: "the NEXT (default) option"; TXSeries: ITEMERR
    for an item "specified or implied"). The first NEXT of a queue never read: item 1 on CICS TS ("NEXT starts at
    the first record"), ITEMERR on TXSeries ("If this is the first time the queue has been read on a READQ TS NEXT
    command"); after an ITEM read, NEXT follows it on both."""
    into, r = Area.of(3), fullword()
    t = task("zos", ts=C.InMemoryTsQueues({"Q1": [b"ONE", b"TWO"]}))
    t.readq_ts(queue="Q1", into=into)
    assert into.bytes() == b"ONE"
    t.readq_ts(queue="Q1", into=into)
    assert into.bytes() == b"TWO"
    t = task("aix", ts=C.InMemoryTsQueues({"Q1": [b"ONE", b"TWO"]}))
    t.readq_ts(queue="Q1", into=into, resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"] and into.bytes() == b"TWO"
    with pytest.raises(C.Abend, match="AEIZ"):
        t.readq_ts(queue="Q1", into=into, next=True)
    t.readq_ts(queue="Q1", into=into, item=1)
    t.readq_ts(queue="Q1", into=into, next=True)        # after a retrieval NEXT follows it
    assert into.bytes() == b"TWO"
    t = task("aix", ts=C.InMemoryTsQueues({"Q1": [b"ONE", b"TWO"]}, read={"Q1": 1}))
    t.readq_ts(queue="Q1", into=into, next=True)        # a queue read before (by any task)
    assert into.bytes() == b"TWO"


def test_readq_ts_lengerr_truncates_and_sets_length():
    """A record longer than LENGTH (or INTO, LENGTH left out: the translator takes INTO's) is cut, LENGTH gets its
    length before the cut and LENGERR occurs; NUMITEMS is set only when the command completes normally (CICS TS).
    A negative LENGTH is zero on TXSeries; CICS TS's page does not say: refused."""
    store = C.InMemoryTsQueues({"Q1": [b"ABCDEFGH"]})
    t = task("aix", ts=store)
    into, ln, num, r = Area.text("...."), half(2), half(9), fullword()
    t.readq_ts(queue="Q1", into=into, length=ln, item=1, numitems=num, resp=r)
    assert into.bytes() == b"AB.." and hv(ln) == 8 and hv(num) == 9 and rv(r) == dfh.RESP["LENGERR"]
    t.readq_ts(queue="Q1", into=into, item=1, resp=r)
    assert into.bytes() == b"ABCD" and rv(r) == dfh.RESP["LENGERR"]
    with pytest.raises(C.Abend, match="AEIV"):
        t.readq_ts(queue="Q1", into=into, item=1)
    ln = half(-1)
    t.readq_ts(queue="Q1", into=into, length=ln, item=1, resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and hv(ln) == 8
    with pytest.raises(C.RuntimeRefusal, match="negative"):
        task("zos", ts=store).readq_ts(queue="Q1", into=into, length=half(-1), item=1)
    with pytest.raises(C.RuntimeRefusal, match="beyond"):
        t.readq_ts(queue="Q1", into=into, length=half(9), item=1)
    ln = half(20)
    t.readq_ts(queue="Q1", into=Area.of(20), length=ln, item=1, numitems=num, resp=r)
    assert rv(r) == 0 and hv(ln) == 8 and hv(num) == 1


def test_readq_ts_queue_not_found_abends_aeyh():
    t = task()
    with pytest.raises(C.Abend, match="AEYH"):
        t.readq_ts(queue="NOQ", into=Area.of(4), item=1)
    r = fullword()
    t.readq_ts(queue="NOQ", into=Area.of(4), item=1, resp=r)
    assert rv(r) == 44 and eib(t, "EIBRESP") == 44
    t.readq_ts(queue="NOQ", into=Area.of(4), item=1, nohandle=True)
    assert eib(t, "EIBRESP") == 44


# --------------------------------------------------------------------------- DELETEQ TS, names


def test_deleteq_ts():
    """DELETEQ TS deletes the queue (all its items, its position); QIDERR when there is none."""
    store = C.InMemoryTsQueues({"Q1": [b"A"], "Q2": [b"B"]})
    t = task(ts=store)
    t.readq_ts(queue="Q1", into=Area.of(1), item=1)
    t.deleteq_ts(queue="Q1")
    assert items(store.snapshot()) == {"Q2": [b"B"]}
    r = fullword()
    t.deleteq_ts(queue="Q1", resp=r)
    assert rv(r) == 44
    with pytest.raises(C.Abend, match="AEYH"):
        t.deleteq_ts(queue="Q1")
    t.writeq_ts(queue="Q1", from_=Area.text("N"))
    r = fullword()
    task("aix", ts=store).readq_ts(queue="Q1", into=Area.of(1), next=True, resp=r)
    assert rv(r) == dfh.RESP["ITEMERR"]                 # a new queue: never read yet (TXSeries)


def test_queue_names():
    """QUEUE is 1-8 characters, QNAME 1-16 (one of them, the same queue for one name); an item's bytes name it as
    they are (an 8-byte field padded with blanks: the trailing blanks are not part of the name); a name of binary
    zeros is INVREQ on CICS TS and not allowed on TXSeries (refused)."""
    t = task()
    t.writeq_ts(queue=Area.text("AB      "), from_=Area.text("1"))
    t.writeq_ts(qname="AB", from_=Area.text("2"))
    assert items(t.ts.snapshot()) == {"AB": [b"1", b"2"]}
    for bad in ({"queue": "ABCDEFGHI"}, {"qname": "A" * 17}, {}, {"queue": "A", "qname": "A"}):
        with pytest.raises(C.RuntimeRefusal):
            t.writeq_ts(from_=Area.text("1"), **bad)
    r = fullword()
    t.writeq_ts(queue=Area.of(8), from_=Area.text("1"), resp=r)
    assert rv(r) == dfh.RESP["INVREQ"]
    with pytest.raises(C.RuntimeRefusal, match="binary zeros"):
        task("aix").writeq_ts(queue=Area.of(8), from_=Area.text("1"))
    with pytest.raises(C.RuntimeRefusal):
        task(td={"TDQ1": []}).readq_td("TDQ12", into=Area.of(1))


# --------------------------------------------------------------------------- the terminal id and the store


def test_queue_named_from_termid_persists_across_runs():
    """A pseudo-conversational program keeps its data in a queue named after the terminal (EIBTRMID, the termid of
    the web session): the TsQueues store outlives each task, so the next request of that terminal reads it; another
    terminal's queue is another queue. Result.ts is the store's queues after the run."""
    store = C.InMemoryTsQueues()

    def name(x):
        return "SAVE" + C.EIB["EIBTRMID"].text(x.eib)

    def first(x):
        x.writeq_ts(queue=name(x), from_=Area.text("STATE-" + C.EIB["EIBTRMID"].text(x.eib)))
        x.return_(transid="T1")

    got = {}

    def second(x):
        into = Area.of(10)
        x.readq_ts(queue=name(x), into=into, item=1)
        got[C.EIB["EIBTRMID"].text(x.eib)] = into.bytes()
        x.return_()
    r1 = go(task(ts=store, termid="T001"), first)
    go(task(ts=store, termid="T002"), first)
    assert items(r1.ts) == {"SAVET001": [b"STATE-T001"]}
    r = go(task(ts=store, termid="T001"), second)
    go(task(ts=store, termid="T002"), second)
    assert got == {"T001": b"STATE-T001", "T002": b"STATE-T002"}
    assert items(r.ts) == {"SAVET001": [b"STATE-T001"], "SAVET002": [b"STATE-T002"]}
    assert r.ts["SAVET001"]["read"] == 1
    with pytest.raises(C.RuntimeRefusal, match="4"):
        task(termid="T0001")
    assert C.EIB["EIBTRMID"].area(task().eib).bytes() == b"\x00" * 4      # no terminal id given


def test_option_fields_follow_their_declared_type():
    """R32. ITEM, LENGTH and NUMITEMS are read and written through the field codec of their declared type: COMP is
    big-endian, COMP-5 in the profile's byte order (numbers.comp5); bare bytes, whose type is not known, are
    refused."""
    for order in ("big", "little"):
        prof = {**rt.profiles.builtin("aix"), "numbers": {**rt.profiles.builtin("aix")["numbers"], "comp5": order}}
        with rt.profiles.use(prof):
            t = task(prof, ts=C.InMemoryTsQueues({"Q1": [b"ABCDEFGH"] * 3}))
            ln, num = half(4, "PIC S9(4) COMP-5"), half(0, "PIC S9(4) COMP-5")
            assert ln[0].bytes() == (b"\x00\x04" if order == "big" else b"\x04\x00")
            t.readq_ts(queue="Q1", into=Area.of(8), length=ln, item=1, numitems=num, resp=fullword())
            assert hv(ln) == 8 and ln[0].bytes() == (b"\x00\x08" if order == "big" else b"\x08\x00")
            item = half(0, "PIC S9(4) COMP")
            t.writeq_ts(queue="Q1", from_=Area.text("X"), item=item)
            assert item[0].bytes() == b"\x00\x04"
    with pytest.raises(C.RuntimeRefusal, match="declared type"):
        task().writeq_ts(queue="Q1", from_=Area.text("X"), item=Area.of(2))


def test_writeq_ts_empty_from_is_lengerr():
    """FROM of no bytes, LENGTH left out: the data's length is zero, LENGERR (the stored data's length "is zero or
    negative", CICS TS; TXSeries: a length of zero)."""
    r = fullword()
    t = task()
    t.writeq_ts(queue="Q1", from_=b"", resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and items(t.ts.snapshot()) == {}


# --------------------------------------------------------------------------- transient data


def test_readq_td_reads_each_record_once_then_qzero():
    """An intrapartition queue: each record read once, in order (CICS deletes it); QZERO when it is empty (default
    abend AEIW); LENGTH gets the record's length; a longer record is cut with LENGERR. Result.queues holds the TD
    queues after the run, the defined ones (td) and the records written."""
    t = task(td={"TDQ1": [b"OLD1", b"OLDER2"]})
    t.writeq_td("TDQ1", Area.text("NEW"))
    into, ln, r = Area.of(6), half(6), fullword()
    t.readq_td("TDQ1", into=into, length=ln)
    assert into.bytes()[:4] == b"OLD1" and hv(ln) == 4
    ln = half(3)
    t.readq_td("TDQ1", into=into, length=ln, resp=r)
    assert into.bytes()[:3] == b"OLD" and hv(ln) == 6 and rv(r) == dfh.RESP["LENGERR"]
    t.readq_td("TDQ1", into=into, nosuspend=True)
    assert into.bytes()[:3] == b"NEW"
    t.readq_td("TDQ1", into=into, resp=r)
    assert rv(r) == dfh.RESP["QZERO"] == 23
    with pytest.raises(C.Abend, match="AEIW"):
        t.readq_td("TDQ1", into=into)
    assert t.result(None, None).queues == {"TDQ1": []}


def test_readq_td_length_zero_or_negative():
    """CICS TS: a negative LENGTH is LENGERR and the queue is not read; zero is LENGERR and the queue is read.
    TXSeries: "If the value that is specified is less than zero, zero is assumed"; the record, longer, is then
    truncated (to nothing) with LENGERR, and LENGTH set to its length."""
    t = task("zos", td={"TDQ1": [b"A", b"B"]})
    r = fullword()
    t.readq_td("TDQ1", into=Area.of(1), length=half(-1), resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and t.queues["TDQ1"] == [b"A", b"B"]
    ln = half(0)
    t.readq_td("TDQ1", into=Area.of(1), length=ln, resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and t.queues["TDQ1"] == [b"B"] and hv(ln) == 1
    t = task("aix", td={"TDQ1": [b"AB", b"C"]})
    into, ln = Area.text("."), half(-5)
    t.readq_td("TDQ1", into=into, length=ln, resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and hv(ln) == 2 and into.bytes() == b"." and t.queues["TDQ1"] == [b"C"]


def test_readq_td_into_without_length():
    """R34. TXSeries: LENGERR when "The LENGTH option is omitted for a READQ TD INTO operation that involves an
    intrapartition queue" (r_readq_td; r_length: the translator sets only "particular lengths"); the record stays.
    CICS TS: the translator supplies INTO's length."""
    r = fullword()
    t = task("aix", td={"TDQ1": [b"AB"]})
    t.readq_td("TDQ1", into=Area.of(4), resp=r)
    assert rv(r) == dfh.RESP["LENGERR"] and t.queues["TDQ1"] == [b"AB"]
    t = task("zos", td={"TDQ1": [b"AB"]})
    into = Area.of(4)
    t.readq_td("TDQ1", into=into, resp=r)
    assert rv(r) == 0 and into.bytes() == b"AB\x00\x00"


def test_td_queue_definitions():
    """A TD queue must be defined (TDD): with the definitions given (td), another name is QIDERR (WRITEQ TD too);
    without them READQ TD / DELETEQ TD are refused (whether the queue is defined, empty or not, is not known), and
    WRITEQ TD appends as before."""
    t = task(td={"TDQ1": [b"A"]})
    r = fullword()
    for call in (lambda: t.readq_td("TDQX", into=Area.of(1), resp=r), lambda: t.deleteq_td("TDQX", resp=r),
                 lambda: t.writeq_td("TDQX", Area.text("A"), resp=r)):
        r.set_bytes(b"\x00" * 4)
        call()
        assert rv(r) == 44
    with pytest.raises(C.Abend, match="AEYH"):
        t.readq_td("TDQX", into=Area.of(1))
    t.deleteq_td("TDQ1")
    assert t.queues == {"TDQ1": []}
    bare = task()
    bare.writeq_td("ANY", Area.text("A"))
    assert bare.queues == {"ANY": [b"A"]}
    with pytest.raises(C.RuntimeRefusal, match="definitions"):
        bare.readq_td("ANY", into=Area.of(1))
    with pytest.raises(C.RuntimeRefusal, match="definitions"):
        bare.deleteq_td("ANY")
    other = task(td={"TDQ1": []}, td_other=frozenset({"LOGA"}))   # defined, not intrapartition (R31)
    other.writeq_td("LOGA", Area.text("LINE"))
    assert other.queues == {"TDQ1": [], "LOGA": [b"LINE"]}
    with pytest.raises(C.RuntimeRefusal, match="intrapartition"):
        other.readq_td("LOGA", into=Area.of(4))
    with pytest.raises(C.RuntimeRefusal, match="intrapartition"):
        other.deleteq_td("LOGA")


def test_a_td_queue_of_unknown_destination_type_is_refused():
    """A queue whose definitions disagree, or give no DestType (TD_DEFINITIONS value None): what it is, and so what
    any command on it does, is not known: every command on it is refused (it was taken as a write-only queue)."""
    t = task(td={"TDQ1": []}, td_unknown=frozenset({"ODDQ"}))
    for call in (lambda: t.writeq_td("ODDQ", Area.text("A")), lambda: t.readq_td("ODDQ", into=Area.of(1)),
                 lambda: t.deleteq_td("ODDQ")):
        with pytest.raises(C.RuntimeRefusal, match="ODDQ.*destination type"):
            call()
    assert t.queues == {"TDQ1": []}


# --------------------------------------------------------------------------- the converter's calls


def _cmd(command, options):
    return {"command": command, "options": options, "supported": True, "line": 1, "text": command}


def names(ident, kind="area"):
    if kind == "declared":
        return "PIC S9(4) COMP-5" if ident.endswith("-N") else "PIC S9(4) COMP"
    return f"self.ws.{ident.split('#')[-1].lower().replace('-', '_')}" + ("_area()" if kind == "area" else "")


def test_rendered_calls():
    f = lambda n: {"field": f"prog:X#{n}"}       # noqa: E731
    assert T.render_cics(_cmd("WRITEQ TS", {"QUEUE": f("WS-Q"), "FROM": f("WS-D"), "LENGTH": {"literal": 6},
                                            "ITEM": f("WS-I"), "NUMITEMS": f("WS-N"), "MAIN": True}), names) == \
        'self.cics.writeq_ts(queue=self.ws.ws_q_area(), from_=self.ws.ws_d_area(), length=6, ' \
        'item=(self.ws.ws_i_area(), "PIC S9(4) COMP"), numitems=(self.ws.ws_n_area(), "PIC S9(4) COMP-5"), main=True)'
    assert T.render_cics(_cmd("WRITEQ TS", {"QNAME": {"literal": "LONG-QUEUE-NAME"}, "FROM": f("WS-D"),
                                            "ITEM": f("WS-I"), "REWRITE": True, "RESP": f("WS-R")}), names) == \
        'self.cics.writeq_ts(qname="LONG-QUEUE-NAME", from_=self.ws.ws_d_area(), ' \
        'item=(self.ws.ws_i_area(), "PIC S9(4) COMP"), rewrite=True, resp=self.ws.ws_r_area())'
    assert T.render_cics(_cmd("READQ TS", {"QUEUE": {"literal": "Q1"}, "INTO": f("WS-D"), "LENGTH": f("WS-L"),
                                           "ITEM": {"literal": 2}, "NUMITEMS": f("WS-N")}), names) == \
        'self.cics.readq_ts(queue="Q1", into=self.ws.ws_d_area(), length=(self.ws.ws_l_area(), "PIC S9(4) COMP"), ' \
        'item=2, numitems=(self.ws.ws_n_area(), "PIC S9(4) COMP-5"))'
    assert T.render_cics(_cmd("READQ TS", {"QUEUE": {"literal": "Q1"}, "INTO": f("WS-D"), "ITEM": f("WS-I")}),
                         names) == 'self.cics.readq_ts(queue="Q1", into=self.ws.ws_d_area(), item=self.ws.ws_i)'
    assert T.render_cics(_cmd("READQ TS", {"QUEUE": f("WS-Q"), "INTO": f("WS-D"), "NEXT": True,
                                           "NOHANDLE": True}), names) == \
        "self.cics.readq_ts(queue=self.ws.ws_q_area(), into=self.ws.ws_d_area(), next=True, nohandle=True)"
    assert T.render_cics(_cmd("DELETEQ TS", {"QUEUE": f("WS-Q"), "RESP": f("WS-R")}), names) == \
        "self.cics.deleteq_ts(queue=self.ws.ws_q_area(), resp=self.ws.ws_r_area())"
    assert T.render_cics(_cmd("READQ TD", {"QUEUE": {"literal": "TDQ1"}, "INTO": f("WS-D"), "LENGTH": f("WS-L"),
                                           "NOSUSPEND": True}), names) == \
        'self.cics.readq_td("TDQ1", into=self.ws.ws_d_area(), length=(self.ws.ws_l_area(), "PIC S9(4) COMP"), ' \
        'nosuspend=True)'
    assert T.render_cics(_cmd("DELETEQ TD", {"QUEUE": f("WS-Q")}), names) == \
        "self.cics.deleteq_td(self.ws.ws_q_area())"
    assert T.render_cics(_cmd("READQ TD", {"QUEUE": {"literal": "TDQ1"}, "INTO": f("WS-D"), "LENGTH": f("WS-L")}),
                         lambda i, k="area": None if k == "declared" else names(i, k)) is None
    # not written: SYSID (a remote region), SET (pointer storage), LENGTH OF for a written LENGTH
    assert T.render_cics(_cmd("READQ TS", {"QUEUE": f("WS-Q"), "INTO": f("WS-D"), "SYSID": {"literal": "R1"}}),
                         names) is None
    assert T.render_cics(_cmd("READQ TD", {"QUEUE": f("WS-Q"), "SET": f("WS-P")}), names) is None
    assert T.render_cics(_cmd("READQ TS", {"QUEUE": f("WS-Q"), "INTO": f("WS-D"),
                                           "LENGTH": {"length_of": "prog:X#WS-D", "bytes": 10}}), names) is None


def test_table_options_are_the_command_pages():
    """Every option commands.json writes for a queue command is one of its TXSeries page's (codemap-java's
    cics_txseries.json, checked when present) or a common one (RESP, RESP2, NOHANDLE)."""
    table = json.loads((PACK / "commands.json").read_text())["commands"]
    src = Path("/Applications/XAMPP/xamppfiles/htdocs/codemap-java/plugins/cobol/cics_txseries.json")
    if not src.exists():
        pytest.skip(f"{src} is absent")
    data = json.loads(src.read_text())
    common_opts = set(data["common_options"])
    for form in ("WRITEQ TS", "READQ TS", "DELETEQ TS", "READQ TD", "DELETEQ TD", "WRITEQ TD"):
        v = table[form][0]
        opts = set(v.get("options") or {}) | {o for o, _ in v.get("args") or []}
        assert opts - common_opts <= set(data["forms"][form]["options"]), form


# --------------------------------------------------------------------------- end to end


def test_fixture_obligations():
    m = common.load_model(EXPORT)
    assert m.platform_profile()["name"] == "aix"
    o = {x["id"]: x for x in obligations(m, m.items[ITEM], {}, "none", T)}
    assert not [k for k, x in o.items() if k.startswith("cics:") and "call" not in x]
    calls = {k.rsplit(":", 1)[1]: x["call"] for k, x in o.items() if k.startswith("cics:")}
    comp = '"PIC S9(4) COMP"'
    assert calls["57"] == "self.cics.writeq_ts(queue=self.ws.ws_tsq.area(), from_=self.ws.ws_data_area(), " \
        f"item=(self.ws.ws_item_area(), {comp}), main=True)"
    assert calls["70"] == "self.cics.readq_ts(queue=self.ws.ws_tsq.area(), into=self.ws.ws_data_area(), " \
        f"length=(self.ws.ws_len_area(), {comp}), item=2, numitems=(self.ws.ws_num_area(), {comp}))"
    assert calls["122"] == 'self.cics.readq_td("TDQ1", into=self.ws.ws_data_area(), ' \
        f'length=(self.ws.ws_len_area(), {comp}))'
    assert calls["129"] == 'self.cics.deleteq_td("TDQ1")'
    assert calls["113"].startswith("self.cics.handle_condition(qzero=self.")
    assert m.model["definitions"]["queue"]["TDQ1"]["attributes"]["dest_type"] == "intrapartition"


def _answer(repo, bundle):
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
    assert "@" not in members, [ln for ln in members.splitlines() if "@" in ln]
    a["members"] = members
    a["imports"] = [f"from {rtm} import dfh", f"from {rtm}.cics import EIB"]
    covers = "".join(f"# covers: {o['id']}\n" for o in bundle["obligations"] if o["test_required"])
    a["tests"] = [{"path": f"tests/app/test_{name.lower()}.py", "text": covers + "def test_placeholder():\n    pass\n"}]
    a["obligations"] = [{"id": o["id"], "how": "as the source", "where": "its method"} for o in bundle["obligations"]]
    a["signatures"] = ["def run(self) -> None:"]
    return a


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("queues")
    cases = tmp / "cases"
    shutil.copytree(FIX / "cases", cases)
    repo = tmp / "repo"
    run("plan.py", "--model", EXPORT, "--repo", repo, "--start", "cli", "--mode", "workflow", "--cases", cases, check=0)
    while True:
        b = json.loads(run("next.py", "--repo", repo, "--mode", "workflow", check=0).stdout)
        if b["status"] != "ITEM":
            break
        f = tmp / "answer.json"
        f.write_text(json.dumps(_answer(repo, b)))
        p = run("place.py", "--repo", repo, "-i", f, "--mode", "workflow")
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
    assert len(dirs) >= 10
    for d in dirs:
        r = oc.run_cics(d, h.run, h.RECORDS, ks.InMemoryKeyedStore, profile=h.PROFILE)
        assert oc.compare_cics(d, r) == [], d.name
    p = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_cics_cases.py"],
                       cwd=project["repo"], capture_output=True, text=True,
                       env={**__import__("os").environ, "ORACLE_CASES": str(project["cases"])})
    assert p.returncode == 0 and f"{len(dirs)} passed" in p.stdout, p.stdout[-3000:]


def test_handlers_keep_a_terminals_queue_across_requests(project):
    """Through the generated request handlers: the first request of terminal T001 writes its queue, the next one
    (RETURN TRANSID's commarea 'R') reads it back from the same store; terminal T002 has its own queue."""
    pkg = project["pkg"]
    h = importlib.import_module(f"{pkg}.handlers")
    cics = importlib.import_module(f"{pkg}.runtime.cobol.cics")
    store = cics.InMemoryTsQueues()
    first = h.run("TSQ01C", commarea=b"", aid="ENTER", map_input={}, stores={}, transid="TS01", termid="T001",
                  ts=store)
    assert first.next == {"transid": "TS01"} and first.commarea == b"R"
    assert first.ts == {"TSQ1T001": {"items": [b"FIRST ITEM", b"SECOND"], "read": 0}}
    store.write("TSQ1T001", b"THIRD")
    second = h.run("TSQ01C", commarea=first.commarea, aid="ENTER", map_input={}, stores={}, transid="TS01",
                   termid="T001", ts=store)
    assert second.message.startswith("READ        00 03 06 THIRD")
    other = h.run("TSQ01C", commarea=b"R", aid="ENTER", map_input={}, stores={}, transid="TS01", termid="T002",
                  ts=store)
    assert other.abend == "AEYH"            # no queue for T002: QIDERR, not handled


def test_handlers_take_the_td_queues_from_the_model(project):
    """R31. The model's `definitions` (the region's TDD queue definitions) give the handlers their TD queues: an intrapartition
    one starts empty and is read and written; an extrapartition one is written to only; a caller's td= overrides."""
    h = importlib.import_module(f"{project['pkg']}.handlers")
    assert h.TD_DEFINITIONS == {"LOGQ": "extrapartition", "TDQ1": "intrapartition"}
    r = h.run("TSQ01C", commarea=b"X", aid="ENTER", map_input={}, stores={}, transid="TS01", termid="T001")
    assert r.message.startswith("NO TD QUEUE") and r.queues == {"TDQ1": []}
    r = h.run("TSQ01C", commarea=b"T", aid="ENTER", map_input={}, stores={}, transid="TS01", termid="T001",
              td={"TDQ1": [b"GIVEN"]})
    assert r.message.startswith("TD EMPTY    00 02 06 TD NEW")
    # a definition of no known destination type (conflicting files, or no DestType): every command on it refused
    refusal = importlib.import_module(f"{project['pkg']}.runtime.cobol.cics").RuntimeRefusal
    h.TD_DEFINITIONS["TDQ1"] = None
    try:
        with pytest.raises(refusal, match="TDQ1.*destination type"):
            h.run("TSQ01C", commarea=b"T", aid="ENTER", map_input={}, stores={}, transid="TS01", termid="T001")
    finally:
        h.TD_DEFINITIONS["TDQ1"] = "intrapartition"


def test_case_shape_of_queues():
    """A case's `ts` ({queue: {before, after}}), `td` ({queue: [hex]}) and request.termid are checked."""
    oc = rt.oracle_case
    base = json.loads(next((FIX / "cases").rglob("case.json")).read_text())
    for bad, why in (({"ts": {"Q": {"before": ["zz"]}}}, "ts.Q"), ({"ts": {"Q": {"other": []}}}, "ts.Q"),
                     ({"ts": {"Q": {"before": {"items": ["41"], "read": 2}}}}, "ts.Q.before.read"),
                     ({"ts": {"Q": {"before": {"items": ["41"], "read": "x"}}}}, "ts.Q.before.read"),
                     ({"td": {"Q": "41"}}, "td.Q"), ({"request": {**base["request"], "termid": "TOOLONG"}},
                                                     "termid")):
        assert any(why in p for p in oc.check_cics({**base, **bad})), bad
    assert oc.check_cics(base) == []
