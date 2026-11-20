"""Routines with no source in the application, written by hand from their documented behaviour (the oracle runs the
same behaviour as oracle/provided/<NAME>/<NAME>.cbl). platform.json lists them under "provided"."""
from __future__ import annotations

from .area import Area
from .move import set_text
from .program import set_return_code


def COBDATFT(rec: Area) -> None:
    """COBDATFT (CardDemo's assembler date routine), on the 80-byte CODATECN-REC: type X(1), input date X(20), output
    type X(1), output date X(20), error message X(38). Type '1' (YYYYMMDD in), output type not '2': output bytes 1-10
    = YYYY-MM-DD, bytes 11-20 unchanged. Type '2' (YYYY-MM-DD in), output type not '1': output bytes 1-8 = YYYYMMDD,
    bytes 9-20 unchanged. Anything else: the message is 'INVALID INPUT' padded with spaces, nothing else changes. A
    '-' in input byte 5 is not checked. RETURN-CODE is 0 on every path."""
    kind, out_kind = rec.slice(0, 1).string(), rec.slice(21, 1).string()
    src, out = rec.slice(1, 20), rec.slice(22, 20)
    if kind == "1" and out_kind != "2":
        out.slice(0, 4).move_from(src.slice(0, 4))
        set_text(out.slice(4, 1), "-")
        out.slice(5, 2).move_from(src.slice(4, 2))
        set_text(out.slice(7, 1), "-")
        out.slice(8, 2).move_from(src.slice(6, 2))
    elif kind == "2" and out_kind != "1":
        out.slice(0, 4).move_from(src.slice(0, 4))
        out.slice(4, 2).move_from(src.slice(5, 2))
        out.slice(6, 2).move_from(src.slice(8, 2))
    else:
        set_text(rec.slice(42, 38), "INVALID INPUT")
    set_return_code(0)
