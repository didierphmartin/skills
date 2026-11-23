"""A store's records as rows of named fields: a row ({"ACCT-ID": "00000000001", "ACCT-BALANCE": "100.00"}, the
model's field names) becomes the record's bytes through its generated record class, and back. Text is padded with
spaces as MOVE pads it; numbers are exact decimal strings (or ints). What a row does not name is spaces (text) or
zero (numbers), fields that share bytes with an earlier one (REDEFINES) aside."""
from __future__ import annotations

from decimal import Decimal
from typing import NamedTuple


def _walk(obj, path: str):
    """The object a generated path names from obj: `a.b` attributes, `x_area()` a call."""
    for part in path.split("."):
        call = part.endswith("()")
        obj = getattr(obj, part[:-2] if call else part)
        if call:
            obj = obj()
    return obj


def _assign(obj, path: str, value) -> None:
    head, _, last = path.rpartition(".")
    setattr(_walk(obj, head) if head else obj, last, value)


class Record(NamedTuple):
    """A record type for rows: make (the generated record class), fields (model name -> (value path, area path) on
    an instance), numbers (the names whose values are numbers), overlays (the names that share bytes with an earlier
    field: not blanked)."""
    make: type
    fields: dict[str, tuple[str, str]]
    numbers: frozenset[str] = frozenset()
    overlays: frozenset[str] = frozenset()

    def _field(self, name: str) -> tuple[str, str]:
        try:
            return self.fields[name]
        except KeyError:
            raise ValueError(f"{self.make.__name__} has no field {name!r}; fields: {', '.join(self.fields)}") from None

    def new(self, row: dict | None = None):
        """A record object: every field blank, then the row's values."""
        rec = self.make()
        for name, (value, _) in self.fields.items():
            if name not in self.overlays:
                _assign(rec, value, 0 if name in self.numbers else "")
        for name, v in (row or {}).items():
            value, _ = self._field(name)
            _assign(rec, value, Decimal(str(v)) if name in self.numbers else str(v))
        return rec

    def to_bytes(self, row: dict) -> bytes:
        return self.new(row).to_bytes()

    def key(self, row: dict, name: str) -> bytes:
        """The bytes of field `name` in the record the row makes (a store's key)."""
        return _walk(self.new(row), self._field(name)[1]).bytes()

    def value(self, record: bytes, name: str):
        """Field `name` of the record's bytes: str (text) or Decimal (numbers)."""
        rec = self.make()
        rec.from_bytes(record)
        return _walk(rec, self._field(name)[0])

    def same(self, record: bytes, name: str, want) -> bool:
        """The field holds `want`: numbers compared as decimals, text with trailing spaces ignored."""
        got = self.value(record, name)
        if name in self.numbers:
            return Decimal(str(want)) == Decimal(got)
        return str(got).rstrip(" ") == str(want).rstrip(" ")
