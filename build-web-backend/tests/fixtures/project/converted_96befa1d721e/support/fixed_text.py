"""Fixed-length text (behavior.padding)."""
from __future__ import annotations


def spaces(length: int) -> str:
    return " " * length


def fit(v: str | None, length: int, padding: str = "space-right") -> str:
    """The value held at its length: cut on the right, padded as the model says (space-right, zero-left, none)."""
    s = "" if v is None else str(v)
    if padding == "zero-left":
        return s[-length:].rjust(length, "0")
    if padding == "none":
        return s[:length]
    return s[:length].ljust(length)
