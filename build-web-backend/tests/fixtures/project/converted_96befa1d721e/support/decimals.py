"""Fixed-precision decimal arithmetic as the model states it (behavior.rounding, behavior.overflow)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

_MODES = {"half-up": ROUND_HALF_UP, "half-even": ROUND_HALF_EVEN, "truncate": ROUND_DOWN, "none": None}


@dataclass(frozen=True)
class Fit:
    """The result of fitting a value into precision/scale: the value, or a size error (value None)."""
    value: Decimal | None
    size_error: bool

    @property
    def ok(self) -> bool:
        return not self.size_error


def rounding(model_name: str) -> str | None:
    """The decimal rounding constant for the model's names: half-up, half-even, truncate, none (exact)."""
    if model_name not in _MODES:
        raise ValueError(f"unknown rounding: {model_name}")
    return _MODES[model_name]


def _scale(v: Decimal, scale: int, mode: str | None) -> Decimal:
    q = Decimal(1).scaleb(-scale)
    if mode is None:
        r = v.quantize(q)
        if r != v:
            raise ArithmeticError(f"rounding 'none': {v} has more than {scale} decimals")
        return r
    return v.quantize(q, rounding=mode)


def fit(v: Decimal, precision: int, scale: int, mode: str | None) -> Fit:
    """overflow: error-branch. Rounds to scale; more integer digits than precision-scale is a size error and the
    caller keeps the target unchanged."""
    s = _scale(Decimal(v), scale, mode)
    if abs(s) >= Decimal(10) ** (precision - scale):
        return Fit(None, True)
    return Fit(s, False)


def truncate_high(v: Decimal, precision: int, scale: int, mode: str | None) -> Decimal:
    """overflow: truncate-high. Rounds to scale, then drops the high-order digits that do not fit."""
    s = _scale(Decimal(v), scale, mode)
    unscaled = int(s.scaleb(scale))
    kept = abs(unscaled) % (10 ** precision)
    return Decimal(-kept if unscaled < 0 else kept).scaleb(-scale)


def exact(v: Decimal, precision: int, scale: int, mode: str | None) -> Decimal:
    """overflow: exception. Rounds to scale; raises ArithmeticError when the value does not fit."""
    f = fit(v, precision, scale, mode)
    if f.size_error:
        raise ArithmeticError(f"value {v} exceeds precision {precision},{scale}")
    return f.value  # type: ignore[return-value]


def unsigned(v: Decimal) -> Decimal:
    """An unsigned field keeps the absolute value."""
    return abs(v)
