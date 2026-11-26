"""Replays vectors/files.json and vectors/sort.json (checked against GnuCOBOL by tools/verify_vectors.py)."""
import json
from pathlib import Path

import pytest

from rt.runtime.cobol import Area, Pic, env
from rt.runtime.cobol import cobol_file as cf
from rt.runtime.cobol import sort as srt
from rt.runtime.cobol.move import set_text

VECTORS = Path(__file__).resolve().parent / "vectors"
FILES = json.loads((VECTORS / "files.json").read_text())
SORTS = json.loads((VECTORS / "sort.json").read_text())
MODES = {"input": cf.INPUT, "output": cf.OUTPUT, "i-o": cf.IO, "extend": cf.EXTEND}


def make(v):
    n = v["record"]
    if v.get("variable"):
        return cf.CobolFile.variable_records("F", n)
    if v["org"] == "sequential":
        return cf.CobolFile.sequential("F", n)
    if v["org"] == "line":
        return cf.CobolFile.line("F", n)
    if v["org"] == "relative":
        return cf.CobolFile.relative("F", n)
    alts = [cf.Key(a[0], a[1], a[2]) for a in v.get("alt") or []]
    return cf.CobolFile.indexed("F", n, cf.Key(v["key"][0], v["key"][1]), *alts)


def put(rec, offset, text):
    set_text(rec.slice(offset, len(text)), text)


@pytest.mark.parametrize("v", FILES, ids=[v["name"] for v in FILES])
def test_file(v, tmp_path):
    f = tmp_path / "F.DAT"
    env.clear()
    env.override({"DD_F": str(f)})
    try:
        file, rec = make(v), Area.of(v["record"])
        statuses, records = [], []
        key = v.get("key")
        for st in v["steps"]:
            op = st[0]
            if op == "open":
                s = file.open(MODES[st[1]])
            elif op == "close":
                s = file.close()
            elif op == "write":
                set_text(rec, st[1]); s = file.write(rec)
            elif op == "write-len":
                set_text(rec, st[2]); s = file.write(rec, st[1])
            elif op == "rewrite":
                set_text(rec, st[1]); s = file.rewrite(rec)
            elif op == "delete":
                put(rec, key[0], st[1]); s = file.delete(rec)
            elif op in ("read", "read-next"):
                s = file.read(rec)
            elif op == "read-prev":
                s = file.read_previous(rec)
            elif op == "read-key":
                put(rec, key[0], st[1]); s = file.read_key(rec)
            elif op == "read-alt":
                put(rec, v["alt"][st[1]][0], st[2]); s = file.read_key(rec, st[1] + 1)
            elif op == "start":
                put(rec, key[0], st[2]); s = file.start(rec, st[1])
            elif op == "write-at":
                set_text(rec, st[2]); s = file.write_at(st[1], rec)
            elif op == "read-at":
                s = file.read_at(st[1], rec)
            else:
                raise AssertionError(op)
            statuses.append(s)
            records.append(rec.string() if op.startswith("read") else None)
        assert statuses == v["statuses"]
        assert records == v["records"]
        if "file_hex" in v:
            assert (f.read_bytes().hex().upper() if f.exists() else None) == v["file_hex"]
    finally:
        env.clear()


@pytest.mark.parametrize("v", SORTS, ids=[v["name"] for v in SORTS])
def test_sort(v):
    keys = [srt.Key(k[0], k[1], k[2] == "asc", Pic.of(k[3]) if len(k) > 3 else None) for k in v["keys"]]
    got = srt.sort_records([r.encode("latin-1") for r in v["input"]], keys)
    assert [r.decode("latin-1") for r in got] == v["output"]


def test_indexed_file_keeps_write_order_and_unloads_in_key_order(tmp_path):
    f = tmp_path / "K.DAT"
    env.clear()
    env.override({"DD_K": str(f)})
    try:
        k = cf.CobolFile.indexed("K", 4, cf.Key(0, 2))
        rec = Area.of(4)
        k.open(cf.OUTPUT)
        for r in ("20bb", "10aa", "30cc"):
            set_text(rec, r)
            k.write(rec)
        k.close()
        assert f.read_bytes() == b"20bb\n10aa\n30cc\n"
        assert cf.unloaded(f, 4, cf.Key(0, 2)) == b"10aa\n20bb\n30cc\n"
    finally:
        env.clear()


# GnuCOBOL 3.2, cobc -x -std=ibm -fsign=EBCDIC (as the oracle compiles), on a program with
#   SELECT F ASSIGN TO INFILE ORGANIZATION IS SEQUENTIAL FILE STATUS IS FS.  FD F. 01 F-REC PIC X(10).
# reading the file to its end (READ F INTO WS-REC, DISPLAY FS and F-REC after each READ): a file whose length is not a
# multiple of 10 gives its short last piece as a record with status 00, its bytes over the first bytes of F-REC and the
# rest of F-REC as the previous READ left it (X'00' when it is the first: the record area's initial bytes).
SHORT_LAST = [
    (b"AAAAAAAAAABBBBBBBBBBCCCCC", [("00", b"AAAAAAAAAA"), ("00", b"BBBBBBBBBB"), ("00", b"CCCCCBBBBB"),
                                    ("10", b"CCCCCBBBBB")]),
    (b"AAAAAAAAAAB", [("00", b"AAAAAAAAAA"), ("00", b"BAAAAAAAAA"), ("10", b"BAAAAAAAAA")]),
    (b"2022-07-01 2022-07-31\n", [("00", b"2022-07-01"), ("00", b" 2022-07-3"), ("00", b"1\n022-07-3"),
                                  ("10", b"1\n022-07-3")]),
    (b"CCC", [("00", b"CCC" + b"\0" * 7), ("10", b"CCC" + b"\0" * 7)]),
    (b"AAAAAAAAAA", [("00", b"AAAAAAAAAA"), ("10", b"AAAAAAAAAA")]),
]


@pytest.mark.parametrize("data,reads", SHORT_LAST, ids=[str(len(d)) + " bytes" for d, _ in SHORT_LAST])
def test_short_last_sequential_record_is_read_as_gnucobol_reads_it(data, reads, tmp_path):
    f = tmp_path / "INFILE"
    f.write_bytes(data)
    env.clear()
    env.override({"DD_INFILE": str(f)})
    try:
        file, rec = cf.CobolFile.sequential("INFILE", 10), Area.of(10)
        assert file.open(cf.INPUT) == "00"
        got = []
        for _ in reads:
            got.append((file.read(rec), rec.bytes()))
        assert got == reads
        assert file.close() == "00"
        assert f.read_bytes() == data            # read only: the file is left as it was
    finally:
        env.clear()
