"""The vendor run-time routines and system copybooks of the platform catalog (runtimes/<language>/platform.json lists
what is implemented). Each routine follows the catalog entry's behaviour."""
from __future__ import annotations

import datetime as _dt
import os
import struct
from typing import NamedTuple

from . import clock, console
from .area import Area
from .move import set_text
from .program import StopRun, set_return_code

_LILIAN_ZERO = _dt.date(1582, 10, 14)
CEE2EB, CEE2EC, CEE2EH, CEE2EL, CEE2EM, CEE2EO = 0x9CB, 0x9CC, 0x9D1, 0x9D5, 0x9D6, 0x9D8


def CEE3ABD(abcode=None, timing=None) -> None:
    """CEE3ABD abcode, timing: "CEE3ABD ABCODE=<n> TIMING=<t>" on stderr, RETURN-CODE = abcode, the run stops.
    Arguments are ints or 4-byte binary Areas; without arguments: "CEE3ABD (no arguments)" and code 999."""
    if abcode is None:
        console.display_err("CEE3ABD (no arguments)")
        raise StopRun(999)
    a = struct.unpack(">i", abcode.bytes())[0] if isinstance(abcode, Area) else int(abcode)
    t = struct.unpack(">i", timing.bytes())[0] if isinstance(timing, Area) else int(timing or 0)
    console.display_err(f"CEE3ABD ABCODE={a} TIMING={t}")
    raise StopRun(a)


def feedback(msg_no: int) -> bytes:
    """The 12-byte feedback code: zeros on success; else severity 3, the message number, X'59', "CEE" in EBCDIC."""
    if not msg_no:
        return bytes(12)
    return struct.pack(">hh", 3, msg_no) + b"\x59\xC3\xC5\xC5" + bytes(4)


def vstring(a: Area) -> str:
    """The text of a halfword-length-prefixed string (VSTRING)."""
    n = a.get(0) << 8 | a.get(1)
    return a.slice(2, min(n, len(a) - 2)).string()


class Days(NamedTuple):
    lilian: int
    msg_no: int


def ceedays(date: str, picture: str) -> Days:
    """CEEDAYS for the text of a date and its picture (YYYY, YY, MM, DD, DDD; other characters are placeholders)."""
    d, p = date.strip(), picture.strip().upper()
    if not p:
        return Days(0, CEE2EM)
    if len(d) < len(p):
        return Days(0, CEE2EB)
    y, m, day, doy, i = -1, 1, 1, -1, 0

    def num(at, n):
        x = d[at:at + n]
        if not x or not all("0" <= c <= "9" for c in x):  # ASCII digits only, never ² ³ ¹
            raise ValueError(x)
        return int(x)
    try:
        while i < len(p):
            if p.startswith("YYYY", i):
                y = num(i, 4); i += 4
            elif p.startswith("YY", i):
                y = 1900 + num(i, 2); y += 100 if y < 1950 else 0; i += 2
            elif p.startswith("MM", i):
                m = num(i, 2); i += 2
            elif p.startswith("DDD", i):
                doy = num(i, 3); i += 3
            elif p.startswith("DD", i):
                day = num(i, 2); i += 2
            else:
                i += 1
    except ValueError:
        return Days(0, CEE2EO)
    if y < 0:
        return Days(0, CEE2EM)
    if not 1 <= m <= 12:
        return Days(0, CEE2EL)
    try:
        t = _dt.date(y, 1, 1) + _dt.timedelta(days=doy - 1) if doy >= 0 else _dt.date(y, m, day)
        if doy >= 0 and t.year != y:
            raise ValueError
    except (ValueError, OverflowError):
        return Days(0, CEE2EC)
    if t < _dt.date(1582, 10, 15):
        return Days(0, CEE2EH)
    return Days((t - _LILIAN_ZERO).days, 0)


def CEEDAYS(date: Area, picture: Area, lilian: Area, fc: Area) -> None:
    r = ceedays(vstring(date), vstring(picture))
    lilian.set_bytes(struct.pack(">i", r.lilian))
    fc.set_bytes(feedback(r.msg_no))


def CEELOCT(lilian: Area, seconds: Area, gregorian: Area, fc: Area) -> None:
    """output_Lilian (fullword), output_seconds (8-byte float), output_Gregorian (17 chars), fc."""
    now = clock.now()
    lilian.set_bytes(struct.pack(">i", (now.date() - _LILIAN_ZERO).days))
    seconds.set_bytes(struct.pack(">d", float((now - _dt.datetime(1582, 10, 14)).total_seconds() // 1)))
    set_text(gregorian, clock.current_date()[:14] + f"{now.microsecond // 1000:03d}")
    fc.set_bytes(feedback(0))


def CBL_TOUPPER(s: Area, length: int) -> int:
    for i in range(min(length, len(s))):
        b = s.get(i)
        if 0x61 <= b <= 0x7A:
            s.put(i, b - 32)
    return 0


def CBL_TOLOWER(s: Area, length: int) -> int:
    for i in range(min(length, len(s))):
        b = s.get(i)
        if 0x41 <= b <= 0x5A:
            s.put(i, b + 32)
    return 0


def CBL_DELETE_FILE(name: Area) -> int:
    """0 when deleted; 35 (file not found) otherwise, also put in RETURN-CODE."""
    try:
        os.remove(name.string().strip())
        return 0
    except OSError:
        set_return_code(35)
        return 35


def DSNTIAC(eib: Area, commarea: Area, sqlca: Area, message: Area, lrecl: Area) -> int:
    """The SQLCA formatted as text lines of lrecl characters into message (a halfword length, then the text). The
    wording is this runtime's, not Db2's message catalog: SQLCODE, SQLSTATE and SQLERRM."""
    from .sql import Sqlca
    ca = Sqlca(sqlca)
    width = struct.unpack(">i", lrecl.bytes())[0]
    text = f"SQLCODE = {ca.code()}, SQLSTATE = {ca.state()}, {ca.message().strip()}"
    room = len(message) - 2
    lines = ""
    for i in range(0, len(text), width):
        if len(lines) + width > room:
            break
        lines += text[i:i + width].ljust(width)
    set_text(message.slice(2, room), lines)
    message.put(0, room >> 8 & 0xFF)
    message.put(1, room & 0xFF)
    return 0


_AID = {"DFHENTER": "'", "DFHCLEAR": "_", "DFHPA1": "%", "DFHPA2": ">", "DFHPA3": ",", "DFHPF1": "1", "DFHPF2": "2",
        "DFHPF3": "3", "DFHPF4": "4", "DFHPF5": "5", "DFHPF6": "6", "DFHPF7": "7", "DFHPF8": "8", "DFHPF9": "9",
        "DFHPF10": ":", "DFHPF11": "#", "DFHPF12": "@", "DFHPF13": "A", "DFHPF14": "B", "DFHPF15": "C", "DFHPF16": "D",
        "DFHPF17": "E", "DFHPF18": "F", "DFHPF19": "G", "DFHPF20": "H", "DFHPF21": "I", "DFHPF22": "\u00a2", "DFHPF23": ".", "DFHPF24": "<",
        "DFHOPID": "W", "DFHMSRE": "X", "DFHTRIG": '"', "DFHPEN": "=", "DFHCLRP": "\u00a6", "DFHSTRF": "h"}
_BMS = {"DFHBMASK": "0", "DFHBMUNP": " ", "DFHBMUNN": "&", "DFHBMPRO": "-", "DFHBMBRY": "H", "DFHBMDAR": "<",
        "DFHBMFSE": "A", "DFHBMPRF": "/", "DFHBMASF": "1", "DFHBMASB": "8", "DFHBMPSO": "\x0e", "DFHBMPSI": "\x0f",
        "DFHDFCOL": "\x00", "DFHBLUE": "1", "DFHRED": "2", "DFHPINK": "3", "DFHGREEN": "4", "DFHTURQ": "5",
        "DFHYELLO": "6", "DFHNEUTR": "7", "DFHBLINK": "1", "DFHREVRS": "2", "DFHUNDLN": "4", "DFHUNNOD": "(",
        "DFHUNIMD": "I", "DFHUNNUM": "J", "DFHUNNUB": "Q", "DFHUNINT": "R", "DFHUNNON": ")", "DFHPROTI": "Y",
        "DFHPROTN": "%"}
# The characters the copybooks declare: each IBM (EBCDIC) byte of codemap-java's cobol catalog read as code page 037
# (DFHENTER X'7D' = "'"). dfh.py exposes the same table; converter-visible names are runtimes/cobol/platform.json's.
_CONSTANTS = {"DFHAID": _AID, "DFHBMSCA": _BMS}


def constant(copybook: str, name: str) -> str:
    """A constant of a platform copybook, read as platform:<COPYBOOK>#<NAME>: the character the copybook declares.
    A name with no known value fails loudly (report it; never guess a byte)."""
    try:
        return _CONSTANTS[copybook][name]
    except KeyError:
        raise NotImplementedError(f"platform:{copybook}#{name}: no value in this runtime") from None


def dfheiblk() -> Area:
    """DFHEIBLK: the EXEC interface block the CICS translator passes implicitly (fields zero), laid out as cics.EIB;
    a CICS task's own block is Cics.eib."""
    from .cics import new_eib
    return new_eib()
