"""DISPLAY: each item's bytes in order, then a line end, on stdout (or stderr: UPON SYSERR). Items are str
(literals, already-formatted text) or Area (their bytes as stored); use num.display for numeric items."""
from __future__ import annotations

import sys

from .area import Area

_streams = {"out": None, "err": None}


def streams(out, err) -> None:
    """Binary streams to write to (tests capture with io.BytesIO); reset() goes back to stdout/stderr."""
    _streams["out"], _streams["err"] = out, err


def reset() -> None:
    _streams["out"] = _streams["err"] = None


def _write(which: str, items) -> None:
    s = _streams[which] or (sys.stdout if which == "out" else sys.stderr).buffer
    s.write(b"".join(x.bytes() if isinstance(x, Area) else str(x).encode("latin-1") for x in items) + b"\n")
    s.flush()


def display(*items) -> None:
    _write("out", items)


def display_err(*items) -> None:
    _write("err", items)
