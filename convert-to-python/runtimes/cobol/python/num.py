"""Numeric items: read and write a value in its storage as the run's platform profile stores numbers
(profiles.current()["numbers"]). sign: "ebcdic" (default, z/OS): signed display digits carry the EBCDIC overpunch
sign as GnuCOBOL -fsign=EBCDIC stores it ("{A".."I" positive, "}J".."R" negative); "ascii-ibm" (IBM COBOL for AIX
5.1, CHAR(NATIVE): Programming Guide SC27-5404-00 p. 48): zone X'3' positive, X'7' negative, read back as positive
for zones 0-3, 8, 9, A, B and negative for 4-7, C-F, and unsigned packed items get sign C; "ascii-mf" (Micro Focus'
ASCII convention, as GnuCOBOL -std=mf -fsign=ASCII stores it): X'3n' positive, X'7n' negative, any other sign byte is
refused (Micro Focus' rule for reading it could not be read). trunc (AIX PG "TRUNC", p. 307-309), for BINARY / COMP
receivers only: "std" keeps the PICTURE's digits, "bin" the halfword, fullword or doubleword, "opt" stores a value
within the PICTURE and refuses to store one beyond it (IBM: the result depends on the generated code; with ON SIZE
ERROR the target keeps its value, AIX Language Reference p. 295-296, so that case is defined: arith). comp5: COMP-5
in "big" (z/OS, AIX on POWER: AIX PG Table 5, +12345 is X'3039') or "little" endian byte order (x86, ARM), truncated
at its bytes whatever trunc says. binary_size: "ibm" (2, 4 or 8 bytes, the layouts the model gives); under "mf"
(Micro Focus without IBMCOMP: the fewest bytes, 1 to 8) a binary item whose size differs from IBM's is refused, as
the model gives no layout for it. Packed and binary are otherwise stored as before (binary big-endian). Writing
truncates as MOVE does: the fraction past the scale, the high-order digits past the PICTURE."""
from __future__ import annotations

from decimal import ROUND_DOWN, Context, Decimal

_WIDE = Context(prec=100)

from .area import Area
from .pic import BINARY, DISPLAY, NATIVE, PACKED, Pic

POS = "{ABCDEFGHI"
NEG = "}JKLMNOPQR"
# (profiles module, RuntimeRefusal), bound once on first use: both import this module through cics (an import cycle)
_RT = None


def _runtime():
    global _RT
    if _RT is None:
        from . import profiles
        from .cics import RuntimeRefusal
        _RT = (profiles, RuntimeRefusal)
    return _RT


def _refuse(msg: str):
    raise _runtime()[1](msg)


def _unscaled(v: Decimal, scale: int, rounding=ROUND_DOWN) -> int:
    return int(Decimal(v).scaleb(scale, context=_WIDE).to_integral_value(rounding=rounding, context=_WIDE))


def _value(u: int, scale: int) -> Decimal:
    return Decimal(u).scaleb(-scale, context=_WIDE)


def numbers() -> dict:
    """The number storage of the run: profiles.current()["numbers"] ({"sign", "trunc", "comp5", "binary_size"})."""
    return _runtime()[0].current()["numbers"]


def mf_length(p: Pic) -> int:
    """The bytes Micro Focus gives a binary item without IBMCOMP: the fewest (1 to 8) holding its PICTURE's largest
    value (as GnuCOBOL -std=mf, binary-size 1--8, allocates them)."""
    top = 10 ** p.digits - 1
    return next(n for n in range(1, 9) if top <= (1 << (8 * n - (1 if p.signed else 0))) - 1)


def _binary(p: Pic, n: dict) -> str:
    """The byte order of a binary item under the number storage n; refuses one whose size the model does not give."""
    if n["binary_size"] == "mf" and mf_length(p) != p.length:
        _refuse(f"binary_size mf: {p.source!r} takes {mf_length(p)} bytes under Micro Focus without IBMCOMP, "
                f"not {p.length}; its layout is not computed")
    return n["comp5"] if p.storage == NATIVE else "big"


def get(a: Area, p: Pic) -> Decimal:
    n = numbers()
    if p.storage == DISPLAY:
        u = _zoned_get(a, p, n["sign"])
    elif p.storage == PACKED:
        u = _packed_get(a)
    else:
        u = int.from_bytes(a.bytes(), _binary(p, n), signed=p.signed)
    return _value(u, p.scale)


def set_value(a: Area, p: Pic, v) -> None:
    n = numbers()
    u = _unscaled(Decimal(v), p.scale)
    if not p.signed:
        u = abs(u)
    if p.storage == DISPLAY:
        _zoned_set(a, p, u, n["sign"])
    elif p.storage == PACKED:
        _packed_set(a, p, u, n["sign"])
    else:
        order = _binary(p, n)
        if p.storage == BINARY:
            u = _trunc(p, u, n["trunc"])
        size = len(a)
        a.set_bytes((u % (1 << (8 * size))).to_bytes(size, order))


def _trunc(p: Pic, u: int, trunc: str) -> int:
    """A BINARY receiver's value under the TRUNC mode: std keeps the PICTURE's digits, bin leaves it to the bytes,
    opt refuses a value beyond the PICTURE (IBM: the result depends on the generated code)."""
    if trunc == "bin" or abs(u) < 10 ** p.digits:
        return u
    if trunc == "opt":
        _refuse(f"TRUNC(OPT): {u} has more digits than {p.source!r} holds; IBM states no result (COBOL for AIX "
                "Programming Guide, TRUNC)")
    return -(abs(u) % 10 ** p.digits) if u < 0 else u % 10 ** p.digits


def fits(p: Pic, u: int) -> bool:
    """No size error. Every item but a binary one under trunc bin and COMP-5: its PICTURE's digits hold the value.
    Those two under dialect ibm: the PICTURE's digits too, "regardless of the TRUNC compiler option" (COBOL for AIX
    Language Reference p. 295; GnuCOBOL -fno-binary-truncate looks at the bytes instead: divergences.json). Under
    dialect mf: a value beyond the bytes is a size error, one within the PICTURE is none, and one beyond the PICTURE
    that fits the bytes is refused (Micro Focus' rule for it was not read)."""
    digits = abs(u) < 10 ** p.digits
    if p.storage not in (BINARY, NATIVE) or (p.storage == BINARY and numbers()["trunc"] != "bin"):
        return digits
    if _runtime()[0].current()["dialect"] != "mf":
        return digits
    bits = 8 * p.length
    lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if p.signed else (0, (1 << bits) - 1)
    if lo <= u <= hi and not digits:
        _refuse(f"dialect mf: {u} has more digits than {p.source!r} holds but fits its {p.length} bytes; whether "
                "Micro Focus raises a size error there was not read (IBM: the PICTURE decides)")
    return lo <= u <= hi


def _zoned_get(a: Area, p: Pic, sign: str = "ebcdic") -> int:
    u, neg, n = 0, False, len(a)
    for i in range(n):
        b = a.get(i)
        d = b & 0x0F
        if i == n - 1 and p.signed and sign == "ascii-ibm":
            neg = (b >> 4) in (0x4, 0x5, 0x6, 0x7, 0xC, 0xD, 0xE, 0xF)
        elif i == n - 1 and p.signed and sign == "ascii-mf":
            if b >> 4 not in (0x3, 0x7) or d > 9:
                _refuse(f"sign ascii-mf: the sign byte X'{b:02X}' of {p.source!r} is neither X'3n' nor X'7n'; Micro "
                        "Focus' rule for reading it is not known here")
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
