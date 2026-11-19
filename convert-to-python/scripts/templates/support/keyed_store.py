"""Keyed records (a file or queue in the model): the collaborator a converted unit reads and writes."""
from __future__ import annotations

import copy as _copy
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


@dataclass
class StoreResult(Generic[R]):
    resp: Resp
    record: R | None = None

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


class InMemoryKeyedStore(Generic[K, R]):
    """In memory (tests, and the default wiring of start points): copies records in and out."""

    def __init__(self, copy: Callable[[R], R] | None = None) -> None:
        self._copy = copy or _copy.deepcopy
        self.records: dict[K, R] = {}
        self.locks: set[K] = set()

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
