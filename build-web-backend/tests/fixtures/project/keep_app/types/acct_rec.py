"""ACCT-REC: an account (fictional)."""
from __future__ import annotations

from keep_app.runtime.cobol import Area, Field


class AcctRec:
    """AcctRec: a view over its bytes."""
    LENGTH = 19
    _F_ACCT_ID = Field("PIC X(4)", 0, 4)
    _F_ACCT_NAME = Field("PIC X(10)", 4, 10)
    _F_ACCT_BAL = Field("PIC 9(5)", 14, 5)
    _FIELDS = ('acct_id', 'acct_name', 'acct_bal')

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            setattr(self, k, v)

    def _init(self) -> None:
        pass

    def area(self) -> Area:
        return self._area

    def to_bytes(self) -> bytes:
        return self._area.bytes()

    def from_bytes(self, b: bytes) -> None:
        self._area.set_bytes(bytes(b[:len(self._area)]).ljust(len(self._area), b'\0'))

    @property
    def acct_id(self):
        return self._F_ACCT_ID.text(self._area)

    @acct_id.setter
    def acct_id(self, v) -> None:
        self._F_ACCT_ID.set(self._area, v)

    def acct_id_area(self) -> Area:
        return self._F_ACCT_ID.area(self._area)

    @property
    def acct_name(self):
        return self._F_ACCT_NAME.text(self._area)

    @acct_name.setter
    def acct_name(self, v) -> None:
        self._F_ACCT_NAME.set(self._area, v)

    def acct_name_area(self) -> Area:
        return self._F_ACCT_NAME.area(self._area)

    @property
    def acct_bal(self):
        return self._F_ACCT_BAL.number(self._area)

    @acct_bal.setter
    def acct_bal(self, v) -> None:
        self._F_ACCT_BAL.set(self._area, v)

    def acct_bal_area(self) -> Area:
        return self._F_ACCT_BAL.area(self._area)
