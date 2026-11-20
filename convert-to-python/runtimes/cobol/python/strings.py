"""STRING, UNSTRING and INSPECT as GnuCOBOL runs them. Pointers are 1-based, as in COBOL. INSPECT takes one TALLYING
or REPLACING clause per call: a statement with several clauses is several calls, in order."""
from __future__ import annotations

from typing import NamedTuple

from .area import Area
from .move import move, set_text
from .pic import ALPHANUMERIC, Pic


class Part(NamedTuple):
    """A sending item of STRING: its text, cut before the first `delimited_by` (None = DELIMITED BY SIZE)."""
    text: str
    delimited_by: str | None = None


class StringResult(NamedTuple):
    pointer: int
    overflow: bool


def string(into: Area, pointer: int, *parts: Part) -> StringResult:
    n, p = len(into), pointer
    if p < 1 or p > n:
        return StringResult(p, True)
    for part in parts:
        t = part.text.string() if isinstance(part.text, Area) else part.text
        if part.delimited_by is not None and part.delimited_by in t:
            t = t[:t.index(part.delimited_by)]
        for b in t.encode("latin-1"):
            if p > n:
                return StringResult(p, True)
            into.put(p - 1, b)
            p += 1
    return StringResult(p, False)


class Delim(NamedTuple):
    text: str
    all: bool = False


class Target(NamedTuple):
    """A receiving item of UNSTRING; pic None = alphanumeric."""
    area: Area
    pic: Pic | None = None


class UnstringResult(NamedTuple):
    """delimiters[i] / counts[i]: what DELIMITER IN and COUNT IN of target i receive (None: target not reached)."""
    delimiters: list
    counts: list
    pointer: int
    tally: int
    overflow: bool


def unstring(src: Area, pointer: int, delims, *targets: Target) -> UnstringResult:
    s = src.string()
    n, p = len(s), pointer
    dl, cnt, tally = [None] * len(targets), [0] * len(targets), 0
    if p < 1 or p > n:
        return UnstringResult(dl, cnt, p, 0, True)
    for i, t in enumerate(targets):
        if p > n:
            break
        best, hit = -1, None
        for d in delims:
            k = s.find(d.text, p - 1)
            if k >= 0 and (best < 0 or k < best):
                best, hit = k, d
        if hit is None:
            piece, dl[i], p = s[p - 1:], "", n + 1
        else:
            piece, dl[i] = s[p - 1:best], hit.text
            p = best + len(hit.text) + 1
            if hit.all:
                while s.startswith(hit.text, p - 1):
                    p += len(hit.text)
        cnt[i] = len(piece)
        if t.pic is None or t.pic.category == ALPHANUMERIC:
            set_text(t.area, piece, bool(t.pic and t.pic.justified))
        else:
            move(Area.text(piece), Pic.of(f"PIC X({max(1, len(piece))})"), t.area, t.pic)
        tally += 1
    return UnstringResult(dl, cnt, p, tally, p <= n)


def _region(s: str, before, after):
    start, end = 0, len(s)
    if after is not None:
        k = s.find(after)
        if k < 0:
            return 0, 0
        start = k + len(after)
    if before is not None:
        k = s.find(before, start)
        if k >= 0:
            end = k
    return start, end


def tally(a: Area, mode: str, what=None, before=None, after=None) -> int:
    """INSPECT TALLYING FOR ALL x | LEADING x | CHARACTERS [BEFORE/AFTER INITIAL ...]."""
    s = a.string()
    lo, hi = _region(s, before, after)
    if mode == "CHARACTERS":
        return hi - lo
    c, i = 0, lo
    while i + len(what) <= hi:
        if s.startswith(what, i):
            c += 1
            i += len(what)
        elif mode == "LEADING":
            break
        else:
            i += 1
    return c


def replace(a: Area, mode: str, what, by: str, before=None, after=None) -> None:
    """INSPECT REPLACING ALL | LEADING | FIRST x BY y, or CHARACTERS BY y [BEFORE/AFTER INITIAL ...]."""
    s = list(a.string())
    text = a.string()
    lo, hi = _region(text, before, after)
    if mode == "CHARACTERS":
        for i in range(lo, hi):
            s[i] = by[0]
    else:
        i = lo
        while i + len(what) <= hi:
            if "".join(s[i:i + len(what)]) == what:
                s[i:i + len(what)] = list(by)
                i += len(what)
                if mode == "FIRST":
                    break
            elif mode == "LEADING":
                break
            else:
                i += 1
    set_text(a, "".join(s))


def convert(a: Area, frm: str, to: str, before=None, after=None) -> None:
    """INSPECT CONVERTING frm TO to [BEFORE/AFTER INITIAL ...]."""
    s = list(a.string())
    lo, hi = _region(a.string(), before, after)
    table = dict(zip(frm, to))
    for i in range(lo, hi):
        s[i] = table.get(s[i], s[i])
    set_text(a, "".join(s))
