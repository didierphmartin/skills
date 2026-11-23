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
_NATIONAL = re.compile(r"\bNATIONAL\b", re.I)
_DBCS = re.compile(r"\bDISPLAY-1\b", re.I)
_SUPPORTED = ("alphabetic", "alphanumeric", "alphanumeric-edited", "numeric", "numeric-edited")
_DIGITS = re.compile(r"[0-9]+")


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
    """The IBM category of an elementary item, from its picture (never its name): "alphabetic", "alphanumeric",
    "alphanumeric-edited" (an edited picture with A or X), "numeric", "numeric-edited", "national",
    "national-edited", "dbcs", "floating-point"; None for an index data item, a pointer or an object reference,
    which INITIALIZE never touches. A numeric item of USAGE NATIONAL is of category numeric (see `unsupported`)."""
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


def _unsupported(f: Field, cat: str) -> str | None:
    """Why this runtime cannot be the MOVE to `f` (it has no national, DBCS or floating-point codec), else None."""
    src = f.pic.source or ""
    if _NATIONAL.search(src):
        return "national"
    if _DBCS.search(src):
        return "dbcs"
    return None if cat in _SUPPORTED else cat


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


def _number(v, where: str) -> Decimal:
    """A REPLACING number: an int or a finite Decimal only, as the intrinsic functions take them (a float is binary,
    never expanded; NaN, infinity, a bool or None have no COBOL value)."""
    if isinstance(v, bool) or not isinstance(v, (int, Decimal)) or (isinstance(v, Decimal) and not v.is_finite()):
        raise RuntimeRefusal(f"{where}: the value must be text, a figurative constant, an int or a finite Decimal")
    return Decimal(v)


def _sending(cat: str, v):
    """The REPLACING value as MOVE sends it to an item of `cat`; RuntimeRefusal when that MOVE is not valid (AIX:
    the value must be "valid as a sending operand in a MOVE statement" to the category): a non-integer number to an
    alphanumeric item, SPACE to a numeric one, text that is not an unsigned integer to a numeric one."""
    where = f"INITIALIZE REPLACING {cat.upper()} BY {v!r}"
    if isinstance(v, Figurative):
        if cat in ("numeric", "numeric-edited") and v is not ZERO:
            raise RuntimeRefusal(f"{where}: not a valid MOVE to a {cat} item")
        return v
    if cat in ("numeric", "numeric-edited"):
        if isinstance(v, str):
            # an alphanumeric sender to a numeric item is an unsigned integer
            if not _DIGITS.fullmatch(v):
                raise RuntimeRefusal(f"{where}: text moved to a numeric item must be an unsigned integer; pass a number")
            return Decimal(v)
        return _number(v, where)
    if isinstance(v, str):
        return v
    d = _number(v, where)
    if d != d.to_integral_value():
        raise RuntimeRefusal(f"{where}: a non-integer number is not a valid MOVE to an alphanumeric item")
    return str(abs(int(d)))   # an integer moved to an alphanumeric item: its digits, unsigned


def _move(f: Field, a: Area, cat: str, v) -> None:
    if isinstance(v, Figurative):
        if cat in ("numeric", "numeric-edited"):
            f.set(a, 0)
        elif cat == "alphanumeric-edited":
            _alnum_edited(f, a, v.char * f.length)
        else:
            f.area(a).fill(ord(v.char))
    elif cat == "alphanumeric-edited":
        _alnum_edited(f, a, v)
    else:
        f.set(a, v)


def check(items: Sequence[Field], replacing: dict[str, object] | None = None) -> list:
    """What initialize would do, without writing: [(item, category, sending value)], or RuntimeRefusal (an unknown
    REPLACING key, a Refused entry, a receiver this runtime cannot move to, a value that is not a valid MOVE to its
    category). A generated initialize() checks every part first, so a refusal leaves every byte unchanged."""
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
        if cat is None:
            continue
        # AIX: under REPLACING, a floating-point item "is treated as if it were in the NUMERIC category"
        key = "numeric" if cat == "floating-point" else cat
        if replacing is not None and key not in replacing:
            continue
        why = _unsupported(f, cat)
        if why:
            raise RuntimeRefusal(f"INITIALIZE of a {why} item ({f.pic.source!r} at offset {f.offset}): "
                                 f"not supported by this runtime")
        if replacing is not None:
            v = _sending(cat, replacing[key])
        else:
            v = SPACE if cat in _SPACE_CATEGORIES else ZERO
        plan.append((f, cat, v))
    return plan


def initialize(area: Area, items: Sequence[Field], replacing: dict[str, object] | None = None) -> None:
    """INITIALIZE (AIX: https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statement-initialize-rules): an implicit
    MOVE to each of `items` (elementary items, offsets relative to `area`, in the order of their definition; a
    generated class's _INIT_ITEMS already leaves out elementary FILLER, every item under a REDEFINES, and holds each
    occurrence of a table). Without `replacing`: SPACE to alphabetic, alphanumeric and alphanumeric-edited items,
    ZERO to numeric and numeric-edited ones (MOVE, so editing applies). With `replacing` ({category: value}, keys of
    CATEGORIES, values a str, an int or a finite Decimal (never a float), ZERO or SPACE): only items of those
    categories change, by MOVE of the value; a floating-point item counts as numeric. Index data items, pointers and
    object references are never touched. Everything `check` refuses (national, DBCS and floating-point receivers, a
    value that is not a valid MOVE, an unknown category, a Refused entry) raises RuntimeRefusal before any byte
    changes."""
    for f, cat, v in check(items, replacing):
        _move(f, area, cat, v)
