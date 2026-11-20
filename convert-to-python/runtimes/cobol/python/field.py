"""An elementary item at an offset of a record or storage area, described by its source text: what generated record
classes read and write through. Writing follows MOVE (truncation, padding, editing)."""
from __future__ import annotations

from decimal import Decimal

from . import num
from .area import Area
from .edited import edited_value
from .move import _as_number, move_number, move_text
from .pic import EDITED, NUMERIC, Pic


class Field:
    __slots__ = ("pic", "offset", "length")

    def __init__(self, source: str, offset: int, length: int, pic: Pic | None = None):
        self.pic = pic or Pic.of(source)
        self.offset, self.length = offset, length

    def at(self, delta: int) -> "Field":
        """The same item `delta` bytes further (an occurrence of a table)."""
        return Field("", self.offset + delta, self.length, self.pic)

    def area(self, a: Area) -> Area:
        return a.slice(self.offset, self.length)

    def number(self, a: Area) -> Decimal:
        x = self.area(a)
        if self.pic.category == NUMERIC:
            return num.get(x, self.pic)
        if self.pic.category == EDITED:
            return edited_value(self.pic, x.string())
        return _as_number(x, self.pic)

    def int_value(self, a: Area) -> int:
        return int(self.number(a))

    def text(self, a: Area) -> str:
        return self.area(a).string()

    def display(self, a: Area) -> str:
        """What DISPLAY prints for this item."""
        return num.display(self.area(a), self.pic) if self.pic.is_numeric else self.text(a)

    def set(self, a: Area, v) -> None:
        if isinstance(v, str):
            move_text(v, self.area(a), self.pic)
        else:
            move_number(Decimal(v), self.area(a), self.pic)
