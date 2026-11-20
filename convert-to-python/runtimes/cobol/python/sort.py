"""SORT and MERGE: stable (ties keep their input order), keys compared as bytes or, with a Pic, by value."""
from __future__ import annotations

import functools
from typing import NamedTuple

from . import num
from .area import Area
from .cobol_file import INPUT, OUTPUT


class Key(NamedTuple):
    offset: int
    length: int
    ascending: bool = True
    pic: object = None


def _cmp(keys):
    def c(a: bytes, b: bytes) -> int:
        for k in keys:
            x, y = a[k.offset:k.offset + k.length], b[k.offset:k.offset + k.length]
            if k.pic is not None and k.pic.is_numeric:
                x, y = num.get(Area.wrap(x), k.pic), num.get(Area.wrap(y), k.pic)
            r = (x > y) - (x < y)
            if r:
                return r if k.ascending else -r
        return 0
    return c


def sort_records(records, keys) -> list:
    return sorted(records, key=functools.cmp_to_key(_cmp(keys)))   # sorted() is stable


class Work:
    """The sort work file of an input or output procedure: release, then return_record until it answers False."""

    def __init__(self, length: int):
        self.length, self.records, self.next = length, [], 0

    def release(self, rec: Area) -> None:
        self.records.append(rec.bytes()[:self.length])

    def sort(self, keys) -> None:
        self.records, self.next = sort_records(self.records, keys), 0

    def return_record(self, rec: Area) -> bool:
        if self.next >= len(self.records):
            return False
        r = self.records[self.next]
        self.next += 1
        for i, b in enumerate(r[:len(rec)]):
            rec.put(i, b)
        return True


def sort_files(keys, length: int, using, giving) -> str:
    """SORT ... USING in GIVING out (the files are closed; record areas of `length` bytes)."""
    w = Work(length)
    s = using.open(INPUT)
    if s != "00":
        return s
    rec = Area.of(length)
    while using.read(rec) == "00":
        w.release(rec)
    using.close()
    w.sort(keys)
    s = giving.open(OUTPUT)
    if s != "00":
        return s
    while w.return_record(rec):
        giving.write(rec)
    return giving.close()
