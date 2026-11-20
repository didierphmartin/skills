"""A COBOL elementary item's description, parsed from its source text ("PIC S9(9)V99 COMP-3")."""
from __future__ import annotations

import re

ALPHANUMERIC, NUMERIC, EDITED = "alphanumeric", "numeric", "edited"
DISPLAY, PACKED, BINARY, NATIVE = "display", "packed", "binary", "native"
_USAGE = re.compile(r"\b(COMP-3|PACKED-DECIMAL|COMP-4|COMP-5|COMPUTATIONAL-3|COMPUTATIONAL-5|COMPUTATIONAL|COMP|BINARY|DISPLAY)\b")


def expand(body: str) -> str:
    return "".join(m.group(1) * int(m.group(3) or 1) for m in re.finditer(r"(CR|DB|.)(\((\d+)\))?", body))


def _floating(q: str) -> int:
    for f in "$+-":
        if q.count(f) >= 2:
            return q.count(f) - 1
    return 0


def _frac_floating(q: str) -> int:
    dot = q.find(".")
    if dot < 0:
        return 0
    return sum(sum(1 for i, c in enumerate(q) if c == f and i > dot) for f in "$+-" if q.count(f) >= 2)


class Pic:
    __slots__ = ("source", "picture", "category", "storage", "digits", "scale", "signed", "justified", "length")

    def __init__(self, source: str):
        self.source = source
        s = re.sub(r"^(PICTURE|PIC)\s+(IS\s+)?", "", source.upper().strip())
        st = DISPLAY
        u = _USAGE.search(s)
        if u:
            w = u.group(1)
            st = (PACKED if w in ("COMP-3", "PACKED-DECIMAL", "COMPUTATIONAL-3") else
                  NATIVE if w in ("COMP-5", "COMPUTATIONAL-5") else DISPLAY if w == "DISPLAY" else BINARY)
        self.justified = bool(re.search(r"\bJUST(IFIED)?(\s+RIGHT)?\b", s))
        body = s.split()[0].rstrip(".")
        p = self.picture = expand(body)
        if re.fullmatch(r"S?[9VP]+", p):
            self.category = NUMERIC
        elif re.fullmatch(r"[XA9]+", p) and ("X" in p or "A" in p):
            self.category = ALPHANUMERIC
        else:
            self.category = EDITED
        self.storage = st if self.category == NUMERIC else DISPLAY
        self.signed = p.startswith("S")
        d = sc = 0
        frac = False
        if self.category == EDITED:
            q = p.replace("CR", "").replace("DB", "")
            for c in q:
                if c in ".V":
                    frac = True
                elif c in "9Z*":
                    d += 1
                    sc += frac
            d += _floating(q)
            sc += _frac_floating(q)
        elif self.category == NUMERIC:
            for c in p:
                if c == "V":
                    frac = True
                elif c == "9":
                    d += 1
                    sc += frac
        self.digits, self.scale = d, sc
        if self.category == ALPHANUMERIC:
            self.length = len(p)
        elif self.category == EDITED:
            self.length = len(p.replace("V", ""))
        elif st == DISPLAY:
            self.length = d
        elif st == PACKED:
            self.length = d // 2 + 1
        else:
            self.length = 2 if d <= 4 else 4 if d <= 9 else 8

    @classmethod
    def of(cls, source: str) -> "Pic":
        return cls(source)

    @property
    def is_numeric(self) -> bool:
        return self.category == NUMERIC

    def __repr__(self) -> str:
        return f"Pic({self.source!r})"
