"""Storing an arithmetic result (COMPUTE, ADD, ... [ROUNDED] [ON SIZE ERROR]) as GnuCOBOL -std=ibm does. A BINARY
target's size error follows the platform profile's trunc (num): std, the value has more digits than its PICTURE
(GnuCOBOL -fbinary-truncate); bin, it does not fit its bytes (GnuCOBOL -fno-binary-truncate); opt, a value beyond the
PICTURE is refused without ON SIZE ERROR (with it the target keeps its value, which is defined). Under bin and for
COMP-5 targets the size error follows IBM's rule under dialect ibm (AIX Language Reference p. 295: for BINARY, COMP,
COMP-4 and COMP-5 results "the largest value that the resultant data item can contain is the value implied by the
item's decimal PICTURE character-string, regardless of the TRUNC compiler option"), not GnuCOBOL's (the bytes: the
recorded vectors where they differ are listed in python-test/divergences.json); under dialect mf a value between the
PICTURE's limit and the bytes' is refused (num.fits). The value stored is the same either way."""
from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import NamedTuple

from . import num
from .area import Area
from .pic import Pic


class Result(NamedTuple):
    """The value the target holds after the statement, and whether the result did not fit (a size error)."""
    value: Decimal
    size_error: bool


def fit(v, p: Pic, rounded: bool) -> Result:
    """ROUNDED rounds half away from zero; otherwise the excess fraction is dropped."""
    u = num._unscaled(Decimal(v), p.scale, ROUND_HALF_UP if rounded else ROUND_DOWN)
    if not p.signed:
        u = abs(u)
    size = not num.fits(p, u)
    tmp = Area.of(p.length)
    num.set_value(tmp, p, num._value(u, p.scale))
    return Result(num.get(tmp, p), size)


def store(a: Area, p: Pic, v, rounded: bool = False) -> bool:
    """Statement without ON SIZE ERROR: the target gets the truncated value; returns the size error."""
    r = fit(v, p, rounded)
    num.set_value(a, p, r.value)
    return r.size_error


def store_on_size_error(a: Area, p: Pic, v, rounded: bool = False) -> bool:
    """Statement with ON SIZE ERROR: on a size error the target keeps its value (AIX Language Reference p. 296: "the
    value of the resultant identifier affected by the size error is not altered"), so no truncated value is made;
    returns the size error."""
    u = num._unscaled(Decimal(v), p.scale, ROUND_HALF_UP if rounded else ROUND_DOWN)
    if not num.fits(p, u if p.signed else abs(u)):
        return True
    num.set_value(a, p, fit(v, p, rounded).value)
    return False
