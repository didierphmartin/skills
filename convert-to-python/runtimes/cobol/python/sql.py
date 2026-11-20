"""EXEC SQL over DB-API: host variables in (values, with an optional null indicator) and out (an Area and its Pic,
with an optional indicator set to -1 for NULL), the result in the program's SQLCA (SQLCODE, SQLSTATE, SQLERRM,
SQLERRD(3) = rows). Statements use ? markers in host-variable order (converted to the driver's paramstyle)."""
from __future__ import annotations

import struct
import sys
from decimal import Decimal
from typing import NamedTuple

from . import num
from .area import Area
from .move import move_number, set_text
from .pic import ALPHANUMERIC, NUMERIC, Pic

_conn = {"c": None}
_IND = Pic.of("PIC S9(4) COMP")


def connect(connection) -> None:
    _conn["c"] = connection


class In(NamedTuple):
    """An input host variable: its value (None when its indicator is negative)."""
    value: object

    @classmethod
    def of(cls, a: Area, p: Pic, indicator: Area | None = None) -> "In":
        if indicator is not None and num.get(indicator, _IND) < 0:
            return cls(None)
        return cls(num.get(a, p) if p.category == NUMERIC else a.string())


class Out(NamedTuple):
    """An output host variable: where the column goes, and its indicator (may be None)."""
    area: Area
    pic: Pic
    indicator: Area | None = None


class Sqlca:
    """The SQLCA (136 bytes): SQLCAID, SQLCABC, SQLCODE, SQLERRM, SQLERRP, SQLERRD(6), SQLWARN, SQLSTATE."""
    LENGTH = 136

    def __init__(self, a: Area):
        self.a = a

    @classmethod
    def create(cls) -> "Sqlca":
        c = cls(Area.of(cls.LENGTH))
        set_text(c.a.slice(0, 8), "SQLCA")
        c.a.slice(8, 4).set_bytes(struct.pack(">i", cls.LENGTH))
        return c

    def code(self) -> int:
        return struct.unpack(">i", self.a.slice(12, 4).bytes())[0]

    def state(self) -> str:
        return self.a.slice(131, 5).string()

    def message(self) -> str:
        return self.a.slice(18, 70).string()

    def rows(self) -> int:
        return struct.unpack(">i", self.a.slice(104, 4).bytes())[0]

    def set(self, code: int, state: str, msg: str, rows: int) -> None:
        self.a.slice(12, 4).set_bytes(struct.pack(">i", code))
        m = msg or ""
        self.a.slice(16, 2).set_bytes(struct.pack(">h", min(70, len(m))))
        set_text(self.a.slice(18, 70), m)
        self.a.slice(104, 4).set_bytes(struct.pack(">i", rows))
        set_text(self.a.slice(131, 5), state)


def _sql(sql: str) -> str:
    style = getattr(sys.modules.get(type(_conn["c"]).__module__.split(".")[0]), "paramstyle", "qmark")
    return sql.replace("?", "%s") if style in ("format", "pyformat") else sql


def _params(ins) -> list:
    return [str(v.value) if isinstance(v.value, Decimal) else v.value for v in ins]


def _error(ca: Sqlca, e: Exception) -> int:
    code = getattr(e, "errno", None) or getattr(e, "sqlite_errorcode", None) or 1
    ca.set(-abs(int(code)), getattr(e, "sqlstate", None) or "HY000", str(e), 0)
    return ca.code()


def _fetch_into(row, outs) -> None:
    for v, o in zip(row, outs):
        if o.indicator is not None:
            num.set_value(o.indicator, _IND, -1 if v is None else 0)
        if v is None:
            continue
        if o.pic.category == ALPHANUMERIC:
            set_text(o.area, str(v), o.pic.justified)
        else:
            move_number(Decimal(str(v)), o.area, o.pic)


def select_into(ca: Sqlca, sql: str, ins, *outs: Out) -> int:
    """SELECT ... INTO: one row gives 0, none +100 (02000), more than one -811 (21000)."""
    try:
        cur = _conn["c"].cursor()
        cur.execute(_sql(sql), _params(ins))
        rows = cur.fetchmany(2)
    except Exception as e:  # the driver's error class
        return _error(ca, e)
    if not rows:
        ca.set(100, "02000", "", 0)
        return 100
    _fetch_into(rows[0], outs)
    if len(rows) > 1:
        ca.set(-811, "21000", "more than one row", 0)
        return -811
    ca.set(0, "00000", "", 1)
    return 0


def execute(ca: Sqlca, sql: str, *ins: In) -> int:
    """INSERT, UPDATE, DELETE: a searched UPDATE or DELETE of no row gives +100 (02000)."""
    try:
        cur = _conn["c"].cursor()
        cur.execute(_sql(sql), _params(ins))
        n = cur.rowcount
    except Exception as e:
        return _error(ca, e)
    if n == 0 and sql.strip().split()[0].upper() in ("UPDATE", "DELETE"):
        ca.set(100, "02000", "", 0)
        return 100
    ca.set(0, "00000", "", max(n, 0))
    return 0


class Cursor:
    """DECLARE ... CURSOR FOR a SELECT; OPEN, FETCH (+100 at the end), CLOSE."""

    def __init__(self, sql: str):
        self.sql, self.cur = sql, None

    def open(self, ca: Sqlca, *ins: In) -> int:
        try:
            self.cur = _conn["c"].cursor()
            self.cur.execute(_sql(self.sql), _params(ins))
        except Exception as e:
            return _error(ca, e)
        ca.set(0, "00000", "", 0)
        return 0

    def fetch(self, ca: Sqlca, *outs: Out) -> int:
        if self.cur is None:
            ca.set(-501, "24501", "cursor not open", 0)
            return -501
        try:
            row = self.cur.fetchone()
        except Exception as e:
            return _error(ca, e)
        if row is None:
            ca.set(100, "02000", "", 0)
            return 100
        _fetch_into(row, outs)
        ca.set(0, "00000", "", 1)
        return 0

    def close(self, ca: Sqlca) -> int:
        if self.cur is not None:
            self.cur.close()
        self.cur = None
        ca.set(0, "00000", "", 0)
        return 0
