"""A COBOL file as GnuCOBOL -std=ibm runs it: every verb returns the two-character file status (also in .status).
Physical forms: sequential = fixed records with no line ends (a short last record, a file whose length is not a
multiple of the record length, is read as GnuCOBOL reads it: status 00, its bytes over the first bytes of the record
area, the rest of the area as it was; variable: a 4-byte header, length big-endian then two
zero bytes); line = one record per line, trailing spaces dropped; indexed = each record (record-length bytes) then
LF, in the order written, which keeps duplicate alternate keys in write order across runs (unloaded() gives the
primary-key order the oracle compares); relative = 8-byte slot number then the record.
The file name comes from DD_<assign> (then dd_<assign>), else the assign name itself."""
from __future__ import annotations

import os
from pathlib import Path
from typing import NamedTuple

from . import env
from .area import Area

SEQUENTIAL, LINE, RELATIVE, INDEXED = "sequential", "line", "relative", "indexed"
INPUT, OUTPUT, IO, EXTEND = "input", "output", "i-o", "extend"
_OPEN: list = []


class Key(NamedTuple):
    offset: int
    length: int
    duplicates: bool = False


class _Entry:
    __slots__ = ("rec", "seq", "slot", "alt")

    def __init__(self, rec: bytes, seq: int, slot: int = 0, nkeys: int = 1):
        self.rec, self.seq, self.slot = rec, seq, slot
        self.alt = [seq] * nkeys     # per alternate key: its place among duplicates (renewed when that key changes)


def path(assign: str) -> Path:
    v = env.get("DD_" + assign) or env.get("dd_" + assign)
    return Path(v or assign)


def close_all() -> None:
    """Closes every file still open (GnuCOBOL's implicit CLOSE at the end of the run)."""
    for f in list(_OPEN):
        f.close()


def unloaded(file, record_length: int, primary: Key) -> bytes:
    """An indexed file in its unloaded form: records in primary-key order, each record-length bytes then LF."""
    b = Path(file).read_bytes()
    recs = [b[i:i + record_length] for i in range(0, len(b) - record_length + 1, record_length + 1)]
    recs.sort(key=lambda r: r[primary.offset:primary.offset + primary.length])
    return b"".join(r + b"\n" for r in recs)


def _slot_key(slot: int) -> bytes:
    return slot.to_bytes(8, "big")


class CobolFile:
    def __init__(self, assign: str, org: str, record_length: int, variable: bool = False, keys=()):
        self.assign, self.org, self.record_length, self.variable = assign, org, record_length, variable
        self.keys = list(keys)
        self.status, self.mode, self.path, self.dirty, self.length = "00", None, None, False, 0
        self.records, self.entries = [], []
        self._reset()

    @classmethod
    def sequential(cls, assign, record_length):
        return cls(assign, SEQUENTIAL, record_length)

    @classmethod
    def variable_records(cls, assign, max_length):
        return cls(assign, SEQUENTIAL, max_length, variable=True)

    @classmethod
    def line(cls, assign, record_length):
        return cls(assign, LINE, record_length)

    @classmethod
    def relative(cls, assign, record_length):
        return cls(assign, RELATIVE, record_length)

    @classmethod
    def indexed(cls, assign, record_length, primary: Key, *alternates: Key):
        return cls(assign, INDEXED, record_length, keys=[primary, *alternates])

    def _reset(self):
        self.next, self.at_end, self.current, self.seq = 0, False, -1, 0
        self.cur, self.cur_key, self.cur_kv, self.cur_seq, self.inclusive = None, 0, None, 0, False

    def _st(self, s: str) -> str:
        self.status = s
        return s

    # ---------------------------------------------------------------- open / close

    def open(self, mode: str) -> str:
        if self.mode is not None:
            return self._st("41")
        self.path = path(self.assign)
        exists = self.path.exists()
        if mode in (INPUT, IO) and not exists:
            return self._st("35")
        self.records, self.entries = [], []
        self._reset()
        try:
            if mode != OUTPUT and exists:
                self._load(self.path.read_bytes())
            if mode == OUTPUT:
                self.path.write_bytes(b"")
        except OSError:
            return self._st("30")
        self.mode, self.dirty = mode, mode == OUTPUT
        _OPEN.append(self)
        return self._st("00")

    def close(self) -> str:
        if self.mode is None:
            return self._st("42")
        try:
            if self.dirty:
                self.path.write_bytes(self._unload())
        finally:
            self.mode = None
            if self in _OPEN:
                _OPEN.remove(self)
        return self._st("00")

    def _load(self, b: bytes) -> None:
        n = self.record_length
        if self.org == SEQUENTIAL and self.variable:
            i = 0
            while i + 4 <= len(b):
                k = b[i] << 8 | b[i + 1]
                self.records.append(b[i + 4:i + 4 + k])
                i += 4 + k
        elif self.org == SEQUENTIAL:
            # a short last piece is a record too: GnuCOBOL -std=ibm reads it with status 00 into the first bytes of
            # the record area, the rest of the area unchanged (_copy_in copies only its bytes)
            self.records = [b[i:i + n] for i in range(0, len(b), n)]
        elif self.org == LINE:
            lines = b.split(b"\n")
            if lines and lines[-1] == b"":
                lines.pop()
            self.records = [x[:-1] if x.endswith(b"\r") else x for x in lines]
        elif self.org == INDEXED:
            for i in range(0, len(b) - n + 1, n + 1):
                self.entries.append(_Entry(b[i:i + n], self.seq, 0, len(self.keys)))
                self.seq += 1
            self._load_alt()
        else:
            for i in range(0, len(b) - (8 + n) + 1, 8 + n):
                self.entries.append(_Entry(b[i + 8:i + 8 + n], self.seq, int.from_bytes(b[i:i + 8], "big")))
                self.seq += 1

    def _unload(self) -> bytes:
        if self.org == SEQUENTIAL:
            if self.variable:
                return b"".join(len(r).to_bytes(2, "big") + b"\0\0" + r for r in self.records)
            return b"".join(self.records)
        if self.org == LINE:
            return b"".join(r.rstrip(b" ") + b"\n" for r in self.records)
        if self.org == INDEXED:
            ordered = sorted(self.entries, key=lambda e: e.seq)
            self._save_alt(ordered)
            return b"".join(e.rec + b"\n" for e in ordered)
        return b"".join(_slot_key(e.slot) + e.rec for e in sorted(self.entries, key=lambda e: e.slot))

    def _alt_path(self) -> Path:
        return Path(str(self.path) + ".alt")

    def _load_alt(self) -> None:
        """The duplicate order of each alternate key, kept beside the file (one line per record, in file order)."""
        if len(self.keys) < 2 or not self._alt_path().exists():
            return
        lines = self._alt_path().read_text().splitlines()
        if len(lines) != len(self.entries):
            return
        try:
            for e, line in zip(self.entries, lines):
                for k, v in enumerate(line.split(","), start=1):
                    if k < len(self.keys):
                        e.alt[k] = int(v)
                        self.seq = max(self.seq, e.alt[k] + 1)
        except ValueError:
            pass

    def _save_alt(self, in_file_order) -> None:
        if len(self.keys) < 2:
            return
        self._alt_path().write_text("".join(",".join(str(e.alt[k]) for k in range(1, len(self.keys))) + "\n"
                                            for e in in_file_order))

    # ---------------------------------------------------------------- sequential and line

    def _can_read(self) -> bool:
        return self.mode in (INPUT, IO)

    def _can_write(self) -> bool:
        return self.mode in (OUTPUT, EXTEND) or (self.mode == IO and self.org in (INDEXED, RELATIVE))

    def read(self, rec: Area) -> str:
        """READ [NEXT]: the next record (in the current key order for indexed and relative files)."""
        if not self._can_read():
            return self._st("47")
        if self.org in (INDEXED, RELATIVE):
            return self._step(rec, True)
        if self.at_end:
            return self._st("46")
        if self.next >= len(self.records):
            self.at_end = True
            return self._st("10")
        r = self.records[self.next]
        self.current = self.next
        self.next += 1
        self._copy_in(rec, r)
        return self._st("00")

    read_next = read

    def read_previous(self, rec: Area) -> str:
        if not self._can_read():
            return self._st("47")
        return self._step(rec, False)

    def _copy_in(self, rec: Area, r: bytes) -> None:
        if self.org == LINE:
            n = len(rec)
            rec.set_bytes(r[:n] + b" " * (n - len(r[:n])))
            self.length = n
        else:
            for i, b in enumerate(r[:len(rec)]):
                rec.put(i, b)
            self.length = len(r)

    def write(self, rec: Area, length: int | None = None) -> str:
        """WRITE; a variable record writes its first `length` bytes."""
        if not self._can_write():
            return self._st("48")
        data = rec.bytes()
        self.dirty = True
        if self.org in (SEQUENTIAL, LINE):
            self.records.append(data[:length] if length is not None else data)
            return self._st("00")
        if self.org == INDEXED:
            full = data[:self.record_length].ljust(self.record_length, b"\0")
            for k, key in enumerate(self.keys):
                if (k == 0 or not key.duplicates) and self._find(k, self._key(full, k)) is not None:
                    return self._st("22")
            self.entries.append(_Entry(full, self.seq, 0, len(self.keys)))
            self.seq += 1
            return self._st("00")
        raise RuntimeError("relative files write with write_at")

    def rewrite(self, rec: Area) -> str:
        """REWRITE: sequential files replace the record last read; indexed files the record with the key in rec."""
        if self.mode != IO:
            return self._st("49")
        self.dirty = True
        if self.org in (SEQUENTIAL, LINE):
            if self.current < 0:
                return self._st("43")
            old = self.records[self.current]
            self.records[self.current] = rec.bytes()[:len(old)].ljust(len(old), b"\0")
            return self._st("00")
        full = rec.bytes()[:self.record_length]
        e = self._find(0, self._key(full, 0)) if self.org == INDEXED else self.cur
        if e is None:
            return self._st("23" if self.org == INDEXED else "43")
        for k in range(1, len(self.keys)):
            o = self._find(k, self._key(full, k))
            if not self.keys[k].duplicates and o is not None and o is not e:
                return self._st("22")
        if self.org == INDEXED:
            for k in range(1, len(self.keys)):
                if self._key(e.rec, k) != self._key(full, k):
                    e.alt[k] = self.seq        # to the end of its new group of duplicates
                    self.seq += 1
        e.rec = full
        return self._st("00")

    def delete(self, rec: Area) -> str:
        """DELETE: indexed files the record with the key in rec; relative files the record last read."""
        if self.mode != IO:
            return self._st("49")
        e = self._find(0, self._key(rec.bytes(), 0)) if self.org == INDEXED else self.cur
        if e is None:
            return self._st("23")
        self.entries.remove(e)
        self.dirty = True
        return self._st("00")

    # ---------------------------------------------------------------- indexed and relative

    def _key(self, rec: bytes, k: int) -> bytes:
        key = self.keys[k]
        return bytes(rec[key.offset:key.offset + key.length])

    def _key_of(self, e: _Entry, k: int) -> bytes:
        return _slot_key(e.slot) if self.org == RELATIVE else self._key(e.rec, k)

    def _order(self, e: _Entry, k: int) -> int:
        return e.alt[k] if k and k < len(e.alt) else e.seq

    def _ordered(self, k: int) -> list:
        return sorted(self.entries, key=lambda e: (self._key_of(e, k), self._order(e, k)))

    def _find(self, k: int, kv: bytes):
        return next((e for e in self._ordered(k) if self._key_of(e, k) == kv), None)

    def _position(self, e: _Entry, inclusive: bool) -> None:
        self.cur, self.cur_kv, self.inclusive = e, self._key_of(e, self.cur_key), inclusive
        self.cur_seq = self._order(e, self.cur_key)

    def _step(self, rec: Area, forward: bool) -> str:
        s = self._ordered(self.cur_key)
        hit = None
        if self.cur is None and self.cur_kv is None:
            hit = s[0] if (s and forward) else None
        else:
            here = (self.cur_kv, self.cur_seq)
            if forward:
                hit = next((e for e in s if (self._key_of(e, self.cur_key), self._order(e, self.cur_key)) > here
                            or (self.inclusive and (self._key_of(e, self.cur_key), self._order(e, self.cur_key)) == here)), None)
            else:
                hit = next((e for e in reversed(s) if (self._key_of(e, self.cur_key), self._order(e, self.cur_key)) < here
                            or (self.inclusive and (self._key_of(e, self.cur_key), self._order(e, self.cur_key)) == here)), None)
        if hit is None:
            return self._st("10")
        self._position(hit, False)
        self._copy_in(rec, hit.rec)
        return self._st("00")

    def _miss(self, kv: bytes) -> str:
        self.cur, self.cur_kv, self.cur_seq, self.inclusive = None, kv, float("inf"), False
        return self._st("23")

    def read_key(self, rec: Area, k: int = 0) -> str:
        """READ ... KEY IS: the record whose key (primary, or alternate k >= 1) equals the key bytes in rec."""
        if not self._can_read():
            return self._st("47")
        self.cur_key = k
        kv = self._key(rec.bytes(), k)
        e = self._find(k, kv)
        if e is None:
            return self._miss(kv)
        self._position(e, False)
        self._copy_in(rec, e.rec)
        return self._st("00")

    def start(self, rec: Area, op: str, k: int = 0) -> str:
        """START KEY IS =, >=, > (primary key, or alternate k): positions before the first matching record."""
        if not self._can_read():
            return self._st("47")
        return self._start_at(k, self._key(rec.bytes(), k), op)

    def _start_at(self, k: int, kv: bytes, op: str) -> str:
        self.cur_key = k
        test = {"=": lambda c: c == kv, ">=": lambda c: c >= kv, ">": lambda c: c > kv}[op]
        for e in self._ordered(k):
            if test(self._key_of(e, k)):
                self._position(e, True)
                return self._st("00")
        return self._st("23")

    def write_at(self, slot: int, rec: Area) -> str:
        if not self._can_write():
            return self._st("48")
        if any(e.slot == slot for e in self.entries):
            return self._st("22")
        self.entries.append(_Entry(rec.bytes()[:self.record_length], self.seq, slot))
        self.seq += 1
        self.dirty = True
        return self._st("00")

    def read_at(self, slot: int, rec: Area) -> str:
        if not self._can_read():
            return self._st("47")
        self.cur_key = 0
        e = next((e for e in self.entries if e.slot == slot), None)
        if e is None:
            return self._miss(_slot_key(slot))
        self._position(e, False)
        self._copy_in(rec, e.rec)
        return self._st("00")

    def start_at(self, slot: int, op: str) -> str:
        if not self._can_read():
            return self._st("47")
        return self._start_at(0, _slot_key(slot), op)

    def slot(self) -> int:
        """The slot number of the record last read (RELATIVE KEY after READ NEXT)."""
        return self.cur.slot if self.cur else 0
