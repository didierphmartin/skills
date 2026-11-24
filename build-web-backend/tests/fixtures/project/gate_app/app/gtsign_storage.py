"""GTSIGN's storage: views over its bytes (fictional, in convert-to-python's shape)."""
from __future__ import annotations

from gate_app.runtime.cobol import Area, Field
from gate_app.types.gt_comm import GtComm
from gate_app.types.gt_log import GtLog
from gate_app.types.gt_user import GtUser


class GtsignStorage:
    _F_WS_RESP = Field("PIC S9(8) COMP", 0, 4)

    def __init__(self) -> None:
        self._gt_comm = GtComm()
        self._gt_user = GtUser()
        self._gt_log = GtLog()
        self.map = Area.of(61)
        self.resp = Area.of(4)

    @property
    def gt_comm(self) -> GtComm:
        return self._gt_comm

    @property
    def gt_user(self) -> GtUser:
        return self._gt_user

    @property
    def gt_log(self) -> GtLog:
        return self._gt_log

    @property
    def ws_resp(self):
        return self._F_WS_RESP.number(self.resp)
