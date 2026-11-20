"""MOVE between elementary items, by the categories of source and target (group moves: Area.move_from)."""
from __future__ import annotations

from decimal import Decimal

from . import num
from .area import Area
from .edited import edited_value, format_edited
from .pic import ALPHANUMERIC, EDITED, NUMERIC, Pic


def set_text(a: Area, s: str, right: bool = False) -> None:
    """Alphanumeric: one byte per character, padded with spaces or cut, on the right (left when JUSTIFIED)."""
    src = s.encode("latin-1")
    n = len(a)
    if right:
        src = src[-n:] if n else b""
        a.set_bytes(b" " * (n - len(src)) + src)
    else:
        src = src[:n]
        a.set_bytes(src + b" " * (n - len(src)))


def _as_text(src: Area, sp: Pic) -> str:
    if sp.category != NUMERIC:
        return src.string()
    v = num.get(src, sp)
    return str(abs(int(v.scaleb(sp.scale)))).zfill(sp.digits)


def _as_number(src: Area, sp: Pic) -> Decimal:
    if sp.category == NUMERIC:
        return num.get(src, sp)
    if sp.category == EDITED:
        return edited_value(sp, src.string())
    return text_number(src.string())


def text_number(s: str) -> Decimal:
    """An alphanumeric item read as a number, as GnuCOBOL moves it: a '+' or '-' first (after spaces) is the sign,
    every digit counts wherever it stands, the first '.' starts the fraction, anything else is skipped."""
    digits, scale, neg, frac, first = "", 0, False, False, True
    for c in s:
        if first and c == " ":
            continue
        if first and c in "+-":
            neg, first = c == "-", False
            continue
        first = False
        if "0" <= c <= "9":
            digits += c
            scale += frac
        elif c == "." and not frac:
            frac = True
    u = int(digits) if digits else 0
    return num._value(-u if neg else u, scale)


def move(src: Area, sp: Pic, dst: Area, dp: Pic) -> None:
    if dp.category == ALPHANUMERIC:
        set_text(dst, _as_text(src, sp), dp.justified)
    elif dp.category == NUMERIC:
        num.set_value(dst, dp, _as_number(src, sp))
    else:
        set_text(dst, format_edited(dp, _as_number(src, sp)))


def move_number(v, dst: Area, dp: Pic) -> None:
    """MOVE of a numeric value (a literal or an expression's result) to an item of any category."""
    v = Decimal(v)
    if dp.category == ALPHANUMERIC:
        set_text(dst, str(abs(int(v))), dp.justified)
    elif dp.category == NUMERIC:
        num.set_value(dst, dp, v)
    else:
        set_text(dst, format_edited(dp, v))


def move_text(s: str, dst: Area, dp: Pic) -> None:
    """MOVE of a text literal."""
    if dp.category == ALPHANUMERIC:
        set_text(dst, s, dp.justified)
    else:
        move(Area.text(s), Pic.of(f"PIC X({max(1, len(s))})"), dst, dp)
