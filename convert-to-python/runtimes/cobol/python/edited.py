"""Numeric-edited pictures: formatting a value (MOVE to an edited item) and reading one back (de-editing)."""
from __future__ import annotations

import re
from decimal import Decimal

from . import num
from .pic import Pic


def _tokens(pic: str) -> list:
    return re.findall(r"CR|DB|.", pic)


def format_edited(p: Pic, v) -> str:
    v = Decimal(v)
    t = _tokens(p.picture.replace("V", ""))
    fl = next((f for f in "$+-" if t.count(f) >= 2), "")
    neg = v < 0
    u = abs(num._unscaled(abs(v), p.scale)) % 10 ** p.digits
    digits = str(u).zfill(p.digits)
    zero = u == 0
    star = "*" in t
    any_nine = "9" in t
    blank_all = zero and not any_nine
    fill = "*" if star else " "
    out, float_slots = [], []
    di, first_sig, started, first_float = 0, -1, False, True
    for x in t:
        pos = len(out)
        if x == "9":
            out.append(digits[di]); di += 1; started = True
            first_sig = pos if first_sig < 0 else first_sig
        elif x in ("Z", "*"):
            d = digits[di]; di += 1
            if not started and d == "0":
                out.append("*" if x == "*" else " ")
            else:
                out.append(d); started = True
                first_sig = pos if first_sig < 0 else first_sig
        elif x in (".", ",", "B", "0", "/"):
            lit = " " if x == "B" else x
            if x == ".":
                if not started and (fl or not any_nine) and not blank_all and di < p.digits:
                    out.append(".")
                else:
                    out.append(fill if blank_all else ".")
                if not blank_all:
                    started = True
            elif started:
                out.append(lit)
            else:
                out.append(fill)
                if fl and float_slots:
                    float_slots.append(pos)
        elif x in ("CR", "DB"):
            out.append(x if neg and not zero else "  ")
        elif x == fl:
            if first_float:
                out.append(" "); float_slots.append(pos); first_float = False
            else:
                d = digits[di]; di += 1
                if not started and d == "0":
                    out.append(" "); float_slots.append(pos)
                else:
                    out.append(d); started = True
                    first_sig = pos if first_sig < 0 else first_sig
        elif x == "+":
            out.append("-" if neg and not zero else "+")
        elif x == "-":
            out.append("-" if neg and not zero else " ")
        else:
            out.append(x)
    text = "".join(out)
    chars = list(text)
    if fl and float_slots and not blank_all:
        sym = "$" if fl == "$" else ("-" if neg and not zero else "+" if fl == "+" else " ")
        at = -1
        for s in float_slots:
            if first_sig < 0 or s < first_sig:
                at = s
        if at >= 0:
            chars[at] = sym
    if blank_all:
        chars = [c if (c == "." and star) else fill for c in chars]
    return "".join(chars)


def edited_value(p: Pic, text: str) -> Decimal:
    """De-editing: the digits of an edited item, negative when it shows -, CR or DB."""
    d = "".join(c for c in text if "0" <= c <= "9")  # ASCII digits only: str.isdigit() takes ² ³ ¹
    neg = "-" in text or "CR" in text or "DB" in text
    u = int(d) if d else 0
    return num._value(-u if neg else u, p.scale)
