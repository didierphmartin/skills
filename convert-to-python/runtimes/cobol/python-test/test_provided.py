"""COBDATFT, branch by branch as oracle/provided/COBDATFT/COBDATFT.cbl documents it."""
from rt.runtime.cobol import Area, program, provided
from rt.runtime.cobol.move import set_text


def rec(kind, src, out_kind, out, msg):
    a = Area.of(80)
    for off, n, v in ((0, 1, kind), (1, 20, src), (21, 1, out_kind), (22, 20, out), (42, 38, msg)):
        set_text(a.slice(off, n), v)
    return a


def test_type1_gives_dashed_date_and_leaves_the_rest():
    a = rec("1", "20220718", " ", "xxxxxxxxxxyyyyyyyyyy", "m")
    program.set_return_code(7)
    provided.COBDATFT(a)
    assert a.slice(22, 20).string() == "2022-07-18yyyyyyyyyy"
    assert a.slice(42, 38).string() == "m" + " " * 37 and program.return_code() == 0


def test_type2_gives_plain_date_and_leaves_the_rest():
    a = rec("2", "2022-07-18", "2", "xxxxxxxxyyyyyyyyyyyy", "")
    provided.COBDATFT(a)
    assert a.slice(22, 20).string() == "20220718yyyyyyyyyyyy"


def test_conflicting_or_unknown_types_are_an_error():
    for kind, out_kind in (("1", "2"), ("2", "1"), ("3", " ")):
        a = rec(kind, "20220718", out_kind, "unchanged", "old")
        provided.COBDATFT(a)
        assert a.slice(22, 20).string() == "unchanged" + " " * 11
        assert a.slice(42, 38).string() == "INVALID INPUT" + " " * 25
