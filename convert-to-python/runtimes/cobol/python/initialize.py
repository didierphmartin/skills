"""The INITIALIZE statement as IBM COBOL for AIX 5.1 defines it: "INITIALIZE statement"
(https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statements-initialize-statement) and "INITIALIZE statement rules"
(https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statement-initialize-rules). Generated record and group classes
call it from their initialize(); converted code calls that (or this, for an elementary item), never a hand-written
reset. COBOL for AIX 5.1 has no WITH FILLER, VALUE or DEFAULT phrase (Enterprise COBOL for z/OS 6.4 has them): not
covered."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Sequence

from .area import Area
from .cics import RuntimeRefusal
from .field import Field
from .move import set_text
from .pic import ALPHANUMERIC, NUMERIC

# REPLACING keywords (AIX: "corresponds to a category of data"; EGCS is DBCS), as replacing-dict keys
CATEGORIES: tuple = ("alphabetic", "alphanumeric", "alphanumeric-edited", "national", "national-edited", "numeric",
              "numeric-edited", "dbcs", "egcs")
_SPACE_CATEGORIES = ("alphabetic", "alphanumeric", "alphanumeric-edited")
_NOT_RECEIVERS = re.compile(r"\b(INDEX|POINTER|FUNCTION-POINTER|PROCEDURE-POINTER|OBJECT\s+REFERENCE)\b", re.I)
_FLOAT = re.compile(r"\b(COMP-1|COMP-2|COMPUTATIONAL-1|COMPUTATIONAL-2)\b", re.I)


class Figurative:
    """A figurative constant as the REPLACING operand (BY ZERO, BY SPACE): it fills the receiving item."""
    __slots__ = ("name", "char")

    def __init__(self, name: str, char: str):
        self.name, self.char = name, char

    def __repr__(self) -> str:
        return self.name


ZERO: Figurative = Figurative("ZERO", "0")
SPACE: Figurative = Figurative("SPACE", " ")


class Refused:
    """An item the generator could not give a typed view (a floating-point or unknown item, a variable-length table):
    an entry of a generated _INIT_ITEMS that makes initialize() raise RuntimeRefusal before changing any byte."""
    __slots__ = ("reason",)

    def __init__(self, reason: str):
        self.reason = reason

    def at(self, delta: int) -> "Refused":
        return self


def occurrences(items: Sequence, offset: int, count: int, step: int) -> tuple:
    """`items` (offsets relative to a group) at `offset`, then once per occurrence `step` bytes further: what a
    generated class's _INIT_ITEMS holds for a group member (count 1) or each occurrence of a table."""
    return tuple(f.at(offset + i * step) for i in range(count) for f in items)


def category(f: Field) -> str | None:
    """The IBM category of an elementary item, from its description (never its name): "alphabetic", "alphanumeric",
    "alphanumeric-edited" (an edited picture with A or X), "numeric", "numeric-edited", "national",
    "national-edited", "dbcs", "floating-point"; None for an index data item, a pointer or an object reference,
    which INITIALIZE never touches."""
    src = f.pic.source or ""
    if _NOT_RECEIVERS.search(src):
        return None
    if _FLOAT.search(src):
        return "floating-point"
    p = f.pic.picture
    if "G" in p:
        return "dbcs"
    if "N" in p:
        return "national" if set(p) == {"N"} else "national-edited"
    if f.pic.category == NUMERIC:
        return "numeric"
    if f.pic.category == ALPHANUMERIC:
        return "alphabetic" if set(p) == {"A"} else "alphanumeric"
    if "E" in p:
        return "floating-point"
    if set(p) <= {"A", "B"}:
        return "alphabetic"
    return "alphanumeric-edited" if ("A" in p or "X" in p) else "numeric-edited"


def _alnum_edited(f: Field, a: Area, s: str) -> None:
    """MOVE of alphanumeric text to an alphanumeric-edited item: its characters fill the A, X and 9 positions left to
    right (spaces after the end), B inserts a space, 0 and / insert themselves."""
    out, i = [], 0
    for c in f.pic.picture:
        if c in "AX9":
            out.append(s[i] if i < len(s) else " ")
            i += 1
        else:
            out.append(" " if c == "B" else c)
    set_text(f.area(a), "".join(out))


def _text(v) -> str:
    if isinstance(v, str):
        return v
    return str(abs(int(Decimal(v))))   # a numeric literal moved to an alphanumeric item: its integer digits


def _move(f: Field, a: Area, cat: str, v) -> None:
    if isinstance(v, Figurative):
        if cat in ("numeric", "numeric-edited"):
            if v is not ZERO:
                raise RuntimeRefusal(f"INITIALIZE REPLACING {cat.upper()} BY {v.name}: not a valid MOVE to a {cat} item")
            f.set(a, 0)
        elif cat == "alphanumeric-edited":
            _alnum_edited(f, a, v.char * f.length)
        else:
            f.area(a).fill(ord(v.char))
        return
    if cat == "alphanumeric-edited":
        _alnum_edited(f, a, _text(v))
    elif cat in ("alphabetic", "alphanumeric"):
        f.set(a, _text(v))
    else:
        f.set(a, v)


def initialize(area: Area, items: Sequence[Field], replacing: dict[str, object] | None = None) -> None:
    """INITIALIZE (AIX: https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statement-initialize-rules): an implicit
    MOVE to each of `items` (elementary items, offsets relative to `area`, in the order of their definition; a
    generated class's _INIT_ITEMS already leaves out elementary FILLER, every item under a REDEFINES, and holds each
    occurrence of a table). Without `replacing`: SPACE to alphabetic, alphanumeric and alphanumeric-edited items,
    ZERO to numeric and numeric-edited ones (MOVE, so editing applies). With `replacing` ({category: value}, keys of
    CATEGORIES, values a str, a number, ZERO or SPACE): only items of those categories change, by MOVE of the value.
    Index data items, pointers and object references are never touched. National, DBCS and floating-point receivers,
    an unknown category and a Refused entry raise RuntimeRefusal before any byte changes."""
    if replacing is not None:
        bad = [k for k in replacing if k not in CATEGORIES]
        if bad:
            raise RuntimeRefusal(f"INITIALIZE replacing {bad!r}: categories are {', '.join(CATEGORIES)}")
        replacing = {("dbcs" if k == "egcs" else k): v for k, v in replacing.items()}
    plan = []
    for f in items:
        if isinstance(f, Refused):
            raise RuntimeRefusal(f"INITIALIZE: {f.reason}")
        cat = category(f)
        if cat is None or (replacing is not None and cat not in replacing):
            continue
        if cat not in ("alphabetic", "alphanumeric", "alphanumeric-edited", "numeric", "numeric-edited"):
            raise RuntimeRefusal(f"INITIALIZE of a {cat} item ({f.pic.source!r} at offset {f.offset}): "
                                 f"not supported by this runtime")
        plan.append((f, cat))
    for f, cat in plan:
        if replacing is not None:
            _move(f, area, cat, replacing[cat])
        elif cat in _SPACE_CATEGORIES:
            _move(f, area, cat, SPACE)
        else:
            f.set(area, 0)

