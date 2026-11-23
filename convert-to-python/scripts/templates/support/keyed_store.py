"""Keyed records (a file or queue in the model): the collaborator a converted unit reads and writes."""
from __future__ import annotations

import copy as _copy
import functools
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Generic, Protocol, TypeVar

K = TypeVar("K")
R = TypeVar("R")


class Resp(Enum):
    NORMAL = "NORMAL"
    NOT_FOUND = "NOT_FOUND"
    DUPLICATE = "DUPLICATE"
    LOCKED = "LOCKED"
    NOT_LOCKED = "NOT_LOCKED"
    ERROR = "ERROR"
    ENDFILE = "ENDFILE"   # a browse ran past its last (or first) record
    INVREQ = "INVREQ"     # a browse call with no browse open, or a second browse at once
    LENGERR = "LENGERR"   # a record that does not fit where it is read into


@dataclass
class StoreResult(Generic[R]):
    resp: Resp
    record: R | None = None
    key: object = None   # browse: the key of the record returned

    @property
    def normal(self) -> bool:
        return self.resp is Resp.NORMAL


class KeyedStore(Protocol[K, R]):
    def read(self, key: K) -> StoreResult[R]: ...
    def read_for_update(self, key: K) -> StoreResult[R]: ...   # locks the record
    def rewrite(self, key: K, record: R) -> StoreResult[R]: ...  # needs the lock, releases it
    def write(self, key: K, record: R) -> StoreResult[R]: ...
    def delete(self, key: K) -> StoreResult[R]: ...
    def unlock(self, key: K) -> None: ...
    # Browse, one at a time per store, in key order (byte order for byte keys). startbr positions at the first key
    # >= key (gteq) or at the key itself (not gteq); NOT_FOUND when there is none. readnext / readprev return the
    # record at the position (and its key) and move on; ENDFILE past the end; INVREQ without a browse.
    def startbr(self, key: K, gteq: bool = True) -> StoreResult[None]: ...
    def readnext(self) -> StoreResult[R]: ...
    def readprev(self) -> StoreResult[R]: ...
    def endbr(self) -> None: ...


@functools.lru_cache(maxsize=None)
def _collation_table(codec: str) -> bytes:
    """A byte -> byte table: each latin-1 character's byte in the code page `codec`. X'00' (LOW-VALUES) and X'FF'
    (HIGH-VALUES) are the same bytes on every platform, not characters: they keep their place, lowest and highest.
    The two characters a code page maps to and from them (in cp037: U+00FF is X'DF', U+009F is X'FF') swap places."""
    table = bytearray(bytes(range(256)).decode("latin-1").encode(codec))
    if len(table) != 256:
        raise ValueError(f"collation {codec!r}: not a one-byte code page")
    for edge in (0x00, 0xFF):
        if table[edge] != edge:
            other = table.index(edge)
            table[edge], table[other] = edge, table[edge]
    return bytes(table)


class InMemoryKeyedStore(Generic[K, R]):
    """In memory (tests, and the default wiring of start points): copies records in and out. A browse goes in key
    order: the keys' byte order, or, with `collation` (a Python codec name, e.g. "cp037" for an EBCDIC platform), the
    order of their characters' bytes in that code page (byte keys hold one character per byte, latin-1)."""

    def __init__(self, copy: Callable[[R], R] | None = None, collation: str | None = None) -> None:
        self._copy = copy or _copy.deepcopy
        self.collation = collation
        self.records: dict[K, R] = {}
        self.locks: set[K] = set()
        self._browse: tuple[list[K], int, tuple[int, bool] | None] | None = None   # the keys at STARTBR, the next position

    def put(self, key: K, record: R) -> InMemoryKeyedStore[K, R]:
        self.records[key] = self._copy(record)
        return self

    def get(self, key: K) -> R | None:
        r = self.records.get(key)
        return None if r is None else self._copy(r)

    def is_locked(self, key: K) -> bool:
        return key in self.locks

    def any_locked(self) -> bool:
        return bool(self.locks)

    def end_of_task(self) -> None:
        self.locks.clear()
        self._browse = None

    def read(self, key: K) -> StoreResult[R]:
        r = self.records.get(key)
        return StoreResult(Resp.NOT_FOUND) if r is None else StoreResult(Resp.NORMAL, self._copy(r))

    def read_for_update(self, key: K) -> StoreResult[R]:
        if key in self.locks:
            return StoreResult(Resp.LOCKED)
        res = self.read(key)
        if res.normal:
            self.locks.add(key)
        return res

    def rewrite(self, key: K, record: R) -> StoreResult[R]:
        if key not in self.locks:
            return StoreResult(Resp.NOT_LOCKED)
        self.records[key] = self._copy(record)
        self.locks.discard(key)
        return StoreResult(Resp.NORMAL, self._copy(record))

    def write(self, key: K, record: R) -> StoreResult[R]:
        if key in self.records:
            return StoreResult(Resp.DUPLICATE)
        self.records[key] = self._copy(record)
        return StoreResult(Resp.NORMAL, self._copy(record))

    def delete(self, key: K) -> StoreResult[R]:
        if key not in self.records:
            return StoreResult(Resp.NOT_FOUND)
        del self.records[key]
        self.locks.discard(key)
        return StoreResult(Resp.NORMAL)

    def unlock(self, key: K) -> None:
        self.locks.discard(key)

    def startbr(self, key: K, gteq: bool = True) -> StoreResult[None]:
        if self._browse is not None:
            return StoreResult(Resp.INVREQ)
        keys = sorted(self.records, key=self._order)
        high = isinstance(key, bytes) and bool(key) and key.strip(b"\xff") == b""
        if not gteq:
            if key not in self.records:
                return StoreResult(Resp.NOT_FOUND)
            at = keys.index(key)
        elif high:
            # a key of all X'FF' (HIGH-VALUES) positions after the last record, to browse backwards from the end
            at = next((i for i, k in enumerate(keys) if k == key), len(keys))
        else:
            at = next((i for i, k in enumerate(keys) if self._order(k) >= self._order(key)), None)
            if at is None:
                return StoreResult(Resp.NOT_FOUND)
        self._browse = (keys, at, None)
        return StoreResult(Resp.NORMAL)

    def _order(self, key):
        """The sort key of a record key: itself, or its characters' bytes in the collation's code page."""
        if self.collation and isinstance(key, bytes):
            return key.translate(_collation_table(self.collation))
        return key

    # Browse state: (keys at STARTBR, next position, (index, direction) of the record last returned). Changing
    # direction returns the record just returned once more, as the IBM transaction monitor does (IBM READPREV command,
    # https://www.ibm.com/docs/en/cics-ts/6.1?topic=summary-readprev: a READPREV after a READNEXT returns the record
    # that READNEXT returned; likewise READNEXT after READPREV).
    def _step(self, forward: bool) -> StoreResult[R]:
        if self._browse is None:
            return StoreResult(Resp.INVREQ)
        keys, at, last = self._browse
        if last is not None and last[1] != forward and keys[last[0]] in self.records:
            at = last[0]
        elif not forward:
            at = min(at, len(keys) - 1)
        while 0 <= at < len(keys) and keys[at] not in self.records:
            at += 1 if forward else -1
        if not 0 <= at < len(keys):
            self._browse = (keys, len(keys) if forward else -1, None)
            return StoreResult(Resp.ENDFILE)
        self._browse = (keys, at + 1 if forward else at - 1, (at, forward))
        return StoreResult(Resp.NORMAL, self._copy(self.records[keys[at]]), keys[at])

    def readnext(self) -> StoreResult[R]:
        return self._step(True)

    def readprev(self) -> StoreResult[R]:
        return self._step(False)

    def endbr(self) -> None:
        self._browse = None
