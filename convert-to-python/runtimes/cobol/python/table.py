"""A table (repeated item) of a record as a sequence over the record's bytes: rec.table[i] reads, rec.table[i] = v
writes, len() and iteration work. Elements are values (through a Field) or views (a generated class over bytes)."""
from __future__ import annotations

from .area import Area


class Table:
    __slots__ = ("_area", "_offset", "_count", "_length", "_field", "_view", "_kind")

    def __init__(self, area: Area, offset: int, count: int, length: int, field=None, view=None, kind="text"):
        self._area, self._offset, self._count, self._length = area, offset, count, length
        self._field, self._view, self._kind = field, view, kind

    def __len__(self) -> int:
        return self._count

    def _check(self, i: int) -> int:
        if not 0 <= i < self._count:
            raise IndexError(f"index {i} outside 0..{self._count - 1}")
        return i

    def __getitem__(self, i: int):
        i = self._check(i)
        if self._view is not None:
            return self._view(self._area.slice(self._offset + i * self._length, self._length))
        f = self._field.at(i * self._length)
        return f.int_value(self._area) if self._kind == "int" else (
            f.number(self._area) if self._kind == "number" else f.text(self._area))

    def __setitem__(self, i: int, v) -> None:
        i = self._check(i)
        if self._view is not None:
            self._area.slice(self._offset + i * self._length, self._length).move_from(v.area())
        else:
            self._field.at(i * self._length).set(self._area, v)

    def __iter__(self):
        return (self[i] for i in range(self._count))
