"""Numeric items: read and write a value in its storage (display with an EBCDIC overpunch sign, packed, binary
big-endian, native little-endian). Writing truncates as MOVE does: the fraction past the scale, the high-order
digits past the PICTURE (binary: past its bytes, as GnuCOBOL -std=ibm does)."""
from __future__ import annotations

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


def get(a: Area, p: Pic) -> Decimal:
    if p.storage == DISPLAY:
        u = _zoned_get(a, p)
    elif p.storage == PACKED:
        u = _packed_get(a)
    else:
        b = a.bytes()
        u = int.from_bytes(b, "little" if p.storage == NATIVE else "big", signed=p.signed)
    return _value(u, p.scale)


def set_value(a: Area, p: Pic, v) -> None:
    u = _unscaled(Decimal(v), p.scale)
    if not p.signed:
        u = abs(u)
    if p.storage == DISPLAY:
        _zoned_set(a, p, u)
    elif p.storage == PACKED:
        _packed_set(a, p, u)
    else:
        n = len(a)
        m = u % (1 << (8 * n))
        a.set_bytes(m.to_bytes(n, "little" if p.storage == NATIVE else "big"))


def fits(p: Pic, u: int) -> bool:
    if p.storage in (BINARY, NATIVE):
        bits = 8 * p.length
        lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if p.signed else (0, (1 << bits) - 1)
        return lo <= u <= hi
    return abs(u) < 10 ** p.digits


def _zoned_get(a: Area, p: Pic) -> int:
    u, neg, n = 0, False, len(a)
    for i in range(n):
        b = a.get(i)
        d = b & 0x0F
        if i == n - 1 and p.signed:
            c = chr(b)
            if c in POS:
                d = POS.index(c)
            elif c in NEG:
                d, neg = NEG.index(c), True
            elif 0x70 <= b <= 0x79:
                d, neg = b - 0x70, True
        u = u * 10 + (0 if d > 9 else d)
    return -u if neg else u


def _zoned_set(a: Area, p: Pic, u: int) -> None:
    digits = str(abs(u) % 10 ** p.digits).zfill(p.digits)
    for i, c in enumerate(digits):
        a.put(i, ord(c))
    if p.signed:
        zero = set(digits) == {"0"}
        a.put(p.digits - 1, ord((NEG if u < 0 and not zero else POS)[int(digits[-1])]))


def _packed_get(a: Area) -> int:
    u, n = 0, len(a)
    for i in range(n):
        b = a.get(i)
        u = u * 10 + min(b >> 4, 9)
        if i < n - 1:
            u = u * 10 + min(b & 0x0F, 9)
    return -u if a.get(n - 1) & 0x0F in (0x0D, 0x0B) else u


def _packed_set(a: Area, p: Pic, u: int) -> None:
    n = len(a)
    kept = abs(u) % 10 ** p.digits
    digits = str(kept).zfill(2 * n - 1)
    sign = 0x0F if not p.signed else 0x0D if (u < 0 and kept) else 0x0C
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
