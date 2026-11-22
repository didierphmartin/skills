import io
import sqlite3
import struct
from decimal import Decimal

import pytest

from rt.runtime.cobol import Area, Pic, console, env, num, platform, program, sql
from rt.runtime.cobol.move import set_text


def run_capturing(body):
    out, err = io.BytesIO(), io.BytesIO()
    console.streams(out, err)
    try:
        rc = program.run(body)
    finally:
        console.reset()
    return rc, out.getvalue().decode(), err.getvalue().decode()


def test_cee3abd_matches_the_oracle_double():
    def body():
        console.display("before")
        platform.CEE3ABD(999, 0)
        console.display("never")
    rc, out, err = run_capturing(body)
    assert (out, err, rc, program.exit_status(rc)) == ("before\n", "CEE3ABD ABCODE=999 TIMING=0\n", 999, 231)
    rc, _, err = run_capturing(platform.CEE3ABD)
    assert err == "CEE3ABD (no arguments)\n" and program.exit_status(rc) == 231


def test_cee3abd_reads_binary_arguments():
    rc, _, err = run_capturing(lambda: platform.CEE3ABD(Area.wrap(struct.pack(">i", 4)), Area.wrap(struct.pack(">i", 1))))
    assert (err, rc) == ("CEE3ABD ABCODE=4 TIMING=1\n", 4)


def test_program_returns_return_code():
    assert run_capturing(lambda: program.set_return_code(4))[0] == 4

    def stop():
        program.set_return_code(8)
        raise program.StopRun()
    assert run_capturing(stop)[0] == 8


def vstring(s):
    return Area.wrap(struct.pack(">h", len(s)) + s.encode())


def test_ceedays_gives_lilian_days_and_feedback():
    lil, fc = Area.of(4), Area.of(12)
    platform.CEEDAYS(vstring("2022-07-18"), vstring("YYYY-MM-DD"), lil, fc)
    assert struct.unpack(">i", lil.bytes())[0] == 160619 and fc.bytes() == bytes(12)
    for date, pic, want in (("2022-02-30", "YYYY-MM-DD", "000309CC59C3C5C5"), ("2022-13-01", "YYYY-MM-DD", "000309D559C3C5C5"),
                            ("20AB0101", "YYYYMMDD", "000309D859C3C5C5")):
        platform.CEEDAYS(vstring(date), vstring(pic), lil, fc)
        assert fc.bytes().hex().upper()[:16] == want
    platform.CEEDAYS(vstring("1582-10-15"), vstring("YYYY-MM-DD"), lil, fc)
    assert struct.unpack(">i", lil.bytes())[0] == 1


def test_ceeloct_reads_the_frozen_clock():
    env.clear()
    env.override({"RUNTIME_CLOCK": "2022/07/18 21:00:00"})
    try:
        lil, secs, greg, fc = Area.of(4), Area.of(8), Area.of(17), Area.of(12)
        platform.CEELOCT(lil, secs, greg, fc)
        assert struct.unpack(">i", lil.bytes())[0] == 160619 and greg.string() == "20220718210000000"
    finally:
        env.clear()


def test_case_routines_work_in_place_for_the_given_length():
    a = Area.text("abcDef")
    platform.CBL_TOUPPER(a, 4)
    assert a.string() == "ABCDef"
    platform.CBL_TOLOWER(a, 6)
    assert a.string() == "abcdef"


def test_constants_are_the_copybook_characters_and_unknown_ones_fail():
    assert platform.constant("DFHAID", "DFHENTER") == "'" and platform.constant("DFHBMSCA", "DFHRED") == "2"
    with pytest.raises(NotImplementedError):
        platform.constant("DFHBMSCA", "DFHBMDET")


def test_sql_host_variables_indicators_and_cursors():
    c = sqlite3.connect(":memory:")
    sql.connect(c)
    c.execute("CREATE TABLE T (ID CHAR(3), AMT DECIMAL(7,2), NOTE VARCHAR(10))")
    ca = sql.Sqlca.create()
    pid, amt, note = Pic.of("PIC X(3)"), Pic.of("PIC S9(5)V99 COMP-3"), Pic.of("PIC X(10)")
    hid, hamt, hnote, ind = Area.text("001"), Area.of(amt.length), Area.of(10), Area.of(2)
    num.set_value(hamt, amt, Decimal("12.50"))
    num.set_value(ind, Pic.of("PIC S9(4) COMP"), -1)
    assert sql.execute(ca, "INSERT INTO T VALUES (?, ?, ?)", sql.In.of(hid, pid), sql.In.of(hamt, amt),
                       sql.In.of(hnote, note, ind)) == 0
    assert ca.rows() == 1
    oamt, onote, oind = Area.of(amt.length), Area.text("x" * 10), Area.of(2)
    assert sql.select_into(ca, "SELECT AMT, NOTE FROM T WHERE ID = ?", [sql.In.of(hid, pid)],
                           sql.Out(oamt, amt), sql.Out(onote, note, oind)) == 0
    assert num.get(oamt, amt) == Decimal("12.50") and num.get(oind, Pic.of("PIC S9(4) COMP")) == -1
    assert onote.string() == "x" * 10
    assert sql.select_into(ca, "SELECT AMT FROM T WHERE ID = ?", [sql.In("999")], sql.Out(oamt, amt)) == 100
    assert ca.state() == "02000"
    assert sql.execute(ca, "UPDATE T SET AMT = 0 WHERE ID = ?", sql.In("999")) == 100
    cur, oid = sql.Cursor("SELECT ID FROM T ORDER BY ID"), Area.of(3)
    assert cur.open(ca) == 0 and cur.fetch(ca, sql.Out(oid, pid)) == 0 and oid.string() == "001"
    assert cur.fetch(ca, sql.Out(oid, pid)) == 100 and cur.close(ca) == 0
    assert sql.execute(ca, "INSERT INTO NOPE VALUES (1)") < 0


def test_fields_read_and_write_their_bytes_as_move_does():
    from rt.runtime.cobol import Field
    rec = Area.of(20)
    fid, bal, name = Field("PIC 9(5)", 0, 5), Field("PIC S9(3)V99 USAGE IS COMP-3", 5, 3), Field("PIC X(6)", 8, 6)
    binf, ed = Field("PIC S9(4) COMP", 14, 2), Field("PIC ZZ9.99", 14, 6)
    fid.set(rec, 123456)
    assert fid.text(rec) == "23456"
    bal.set(rec, Decimal("-1.5"))
    assert bal.area(rec).bytes().hex().upper() == "00150D" and bal.number(rec) == Decimal("-1.50")
    name.set(rec, "AB")
    assert name.text(rec) == "AB    "
    binf.set(rec, -2)
    assert binf.int_value(rec) == -2 and binf.display(rec) == "-00002"
    ed.set(rec, Decimal("12.5"))
    assert ed.text(rec) == " 12.50" and ed.number(rec) == Decimal("12.50")
    assert Field("PIC X(2)", 0, 2).at(2).text(rec) == "45"


def test_only_ascii_digits_are_digits():
    # Latin-1 superscripts (0xB2, 0xB3, 0xB9) are str.isdigit() but are not COBOL digits.
    from rt.runtime.cobol import edited_value
    assert edited_value(Pic("ZZ9"), "1²3") == Decimal(13)
    assert edited_value(Pic("ZZ9"), "¹²³") == Decimal(0)
    for date in ("2022-0²-01", "¹¹¹¹-01-01", "2022-01-³0"):
        assert platform.ceedays(date, "YYYY-MM-DD") == (0, platform.CEE2EO)
