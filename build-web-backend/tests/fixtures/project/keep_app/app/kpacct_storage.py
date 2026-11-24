"""KPACCT's storage: views over its bytes (fictional, in convert-to-python's shape)."""
from __future__ import annotations

from keep_app.runtime.cobol import Area, Field
from keep_app.types.acct_rec import AcctRec
from keep_app.types.aud_rec import AudRec
from keep_app.types.kp_comm import KpComm


class KpacctStorage:
    _F_WS_RESP = Field("PIC S9(8) COMP", 0, 4)

    def __init__(self) -> None:
        self._kp_comm = KpComm()
        self._acct_rec = AcctRec()
        self._aud_rec = AudRec()
        self.map = Area.of(71)
        self.resp = Area.of(4)

    @property
    def kp_comm(self) -> KpComm:
        return self._kp_comm

    @property
    def acct_rec(self) -> AcctRec:
        return self._acct_rec

    @property
    def aud_rec(self) -> AudRec:
        return self._aud_rec

    @property
    def ws_resp(self):
        return self._F_WS_RESP.number(self.resp)
