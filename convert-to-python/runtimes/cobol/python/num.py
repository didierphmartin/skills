"""Numeric items: read and write a value in its storage as the run's platform profile stores numbers
(profiles.current()["numbers"]). sign: "ebcdic" (default, z/OS): signed display digits carry the EBCDIC overpunch
sign as GnuCOBOL -fsign=EBCDIC stores it ("{A".."I" positive, "}J".."R" negative); "ascii-ibm" (IBM COBOL for AIX
5.1, CHAR(NATIVE): Programming Guide SC27-5404-00 p. 48): zone X'3' positive, X'7' negative, read back as positive
for zones 0-3, 8, 9, A, B and negative for 4-7, C-F, and unsigned packed items get sign C; "ascii-mf" (Micro Focus'
ASCII convention, as GnuCOBOL -std=mf -fsign=ASCII stores it): X'3n' positive, X'7n' negative, any other sign byte is
refused (Micro Focus' rule for reading it could not be read). trunc (AIX PG "TRUNC", p. 307-309), for BINARY / COMP
receivers only: "std" keeps the PICTURE's digits, "bin" the halfword, fullword or doubleword, "opt" stores a value
within the PICTURE and refuses one beyond it (IBM: unpredictable). comp5 "native": COMP-5 in the byte order of the
machine the program runs on, truncated at its bytes whatever trunc says. Packed and binary are otherwise stored as
before (binary big-endian). Writing truncates as MOVE does: the fraction past the scale, the high-order digits past
the PICTURE."""
from __future__ import annotations

import sys
from decimal import ROUND_DOWN, Context, Decimal

_WIDE = Context(prec=100)

from .area import Area
from .pic import BINARY, DISPLAY, NATIVE, PACKED, Pic

POS = "{ABCDEFGHI"
NEG = "}JKLMNOPQR"


def _unscaled(v: Decimal, scale: int, rounding=ROUND_DOWN) -> int:
    return int(Decimal(v).scaleb(scale, context=_WIDE).to_integral_value(rounding=rounding, context=_WIDE))


def _value(u: int, scale: int) -> Decimal:
    return Decimal(u).scaleb(-scale, context=_WIDE)


def numbers() -> dict:
    """The number storage of the run: profiles.current()["numbers"] ({"sign", "trunc", "comp5"})."""
    from . import profiles
    return profiles.current()["numbers"]


def _order(p: Pic) -> str:
    return sys.byteorder if p.storage == NATIVE else "big"


def get(a: Area, p: Pic) -> Decimal:
    if p.storage == DISPLAY:
        u = _zoned_get(a, p, numbers()["sign"])
    elif p.storage == PACKED:
        u = _packed_get(a)
    else:
        u = int.from_bytes(a.bytes(), _order(p), signed=p.signed)
    return _value(u, p.scale)


def set_value(a: Area, p: Pic, v) -> None:
    u = _unscaled(Decimal(v), p.scale)
    if not p.signed:
        u = abs(u)
    if p.storage == DISPLAY:
        _zoned_set(a, p, u, numbers()["sign"])
    elif p.storage == PACKED:
        _packed_set(a, p, u, numbers()["sign"])
    else:
        if p.storage == BINARY:
            u = _trunc(p, u, numbers()["trunc"])
        n = len(a)
        m = u % (1 << (8 * n))
        a.set_bytes(m.to_bytes(n, _order(p)))


def _trunc(p: Pic, u: int, trunc: str) -> int:
    """A BINARY receiver's value under the TRUNC mode: std keeps the PICTURE's digits, bin leaves it to the bytes,
    opt refuses a value beyond the PICTURE (IBM: the result depends on the generated code)."""
    if trunc == "bin" or abs(u) < 10 ** p.digits:
        return u
    if trunc == "opt":
        from .cics import RuntimeRefusal
        raise RuntimeRefusal(f"TRUNC(OPT): {u} has more digits than {p.source!r} holds; IBM states no result "
                             "(COBOL for AIX Programming Guide, TRUNC)")
    return -(abs(u) % 10 ** p.digits) if u < 0 else u % 10 ** p.digits


def fits(p: Pic, u: int) -> bool:
    trunc = numbers()["trunc"] if p.storage == BINARY else "bin"
    if trunc != "bin":  # std, opt: the PICTURE's digits (opt refuses a value beyond them)
        _trunc(p, u, trunc)
        return abs(u) < 10 ** p.digits
    if p.storage in (BINARY, NATIVE):
        bits = 8 * p.length
        lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if p.signed else (0, (1 << bits) - 1)
        return lo <= u <= hi
    return abs(u) < 10 ** p.digits


def _zoned_get(a: Area, p: Pic, sign: str = "ebcdic") -> int:
    u, neg, n = 0, False, len(a)
    for i in range(n):
        b = a.get(i)
        d = b & 0x0F
        if i == n - 1 and p.signed and sign == "ascii-ibm":
            neg = (b >> 4) in (0x4, 0x5, 0x6, 0x7, 0xC, 0xD, 0xE, 0xF)
        elif i == n - 1 and p.signed and sign == "ascii-mf":
            if b >> 4 not in (0x3, 0x7) or d > 9:
                from .cics import RuntimeRefusal
                raise RuntimeRefusal(f"sign ascii-mf: the sign byte X'{b:02X}' of {p.source!r} is neither X'3n' nor "
                                     "X'7n'; Micro Focus' rule for reading it is not known here")
            neg = b >> 4 == 0x7
        elif i == n - 1 and p.signed:
            c = chr(b)
            if c in POS:
                d = POS.index(c)
            elif c in NEG:
                d, neg = NEG.index(c), True
            elif 0x70 <= b <= 0x79:
                d, neg = b - 0x70, True
        u = u * 10 + (0 if d > 9 else d)
    return -u if neg else u


def _zoned_set(a: Area, p: Pic, u: int, sign: str = "ebcdic") -> None:
    digits = str(abs(u) % 10 ** p.digits).zfill(p.digits)
    for i, c in enumerate(digits):
        a.put(i, ord(c))
    if p.signed:
        neg = u < 0 and set(digits) != {"0"}
        last = int(digits[-1])
        a.put(p.digits - 1, ord((NEG if neg else POS)[last]) if sign == "ebcdic" else (0x70 if neg else 0x30) | last)


def _packed_get(a: Area) -> int:
    u, n = 0, len(a)
    for i in range(n):
        b = a.get(i)
        u = u * 10 + min(b >> 4, 9)
        if i < n - 1:
            u = u * 10 + min(b & 0x0F, 9)
    return -u if a.get(n - 1) & 0x0F in (0x0D, 0x0B) else u


def _packed_set(a: Area, p: Pic, u: int, sign_mode: str = "ebcdic") -> None:
    n = len(a)
    kept = abs(u) % 10 ** p.digits
    digits = str(kept).zfill(2 * n - 1)
    unsigned = 0x0C if sign_mode == "ascii-ibm" else 0x0F
    sign = unsigned if not p.signed else 0x0D if (u < 0 and kept) else 0x0C
    for i in range(n):
        hi = int(digits[2 * i])
        lo = int(digits[2 * i + 1]) if i < n - 1 else sign
        a.put(i, hi << 4 | lo)


def display(a: Area, p: Pic) -> str:
    """What DISPLAY prints for a numeric item, as GnuCOBOL does: display storage shows its digits with a trailing
    sign when signed; packed shows a leading sign when signed; binary shows the digits a value of its byte size
    can have (5, 10 or 20) with a leading sign when signed. No decimal point is shown."""
    u = _unscaled(get(a, p), p.scale)
    d = str(abs(u))
    if p.storage == DISPLAY:
        d = d.zfill(p.digits)
        return d + ("-" if u < 0 else "+") if p.signed else d
    if p.storage == PACKED:
        d = d.zfill(p.digits)
        return (("-" if u < 0 else "+") + d) if p.signed else d
    d = d.zfill({2: 5, 4: 10}.get(p.length, 20))
    return (("-" if u < 0 else "+") + d) if p.signed else d
