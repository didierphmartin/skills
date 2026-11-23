"""Storing an arithmetic result (COMPUTE, ADD, ... [ROUNDED] [ON SIZE ERROR]) as GnuCOBOL -std=ibm does. A BINARY
target's size error follows the platform profile's trunc (num): std, the value has more digits than its PICTURE
(GnuCOBOL -fbinary-truncate); bin, it does not fit its bytes (GnuCOBOL -fno-binary-truncate); opt, a value beyond the
PICTURE is refused. COMP-5 targets: their bytes, whatever trunc says."""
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
    """Statement with ON SIZE ERROR: on a size error the target keeps its value; returns the size error."""
    r = fit(v, p, rounded)
    if not r.size_error:
        num.set_value(a, p, r.value)
    return r.size_error
