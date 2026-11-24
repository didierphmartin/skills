"""KPSTAMP's storage (fictional)."""
from __future__ import annotations

from keep_app.runtime.cobol import Area, Field
from keep_app.types.acct_rec import AcctRec
from keep_app.types.kp_comm import KpComm


class KpstampStorage:
    _F_WS_RESP = Field("PIC S9(8) COMP", 0, 4)

    def __init__(self) -> None:
        self._kp_comm = KpComm()
        self._acct_rec = AcctRec()
        self.map = Area.of(61)
        self.resp = Area.of(4)
        self.item = Area.of(4)
        self.count = Area.of(2)
        self.applid = Area.of(8)

    @property
    def kp_comm(self) -> KpComm:
        return self._kp_comm

    @property
    def acct_rec(self) -> AcctRec:
        return self._acct_rec

    @property
    def ws_resp(self):
        return self._F_WS_RESP.number(self.resp)
