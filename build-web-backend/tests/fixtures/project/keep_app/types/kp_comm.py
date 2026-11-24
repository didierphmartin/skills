"""KP-COMM: the COMMAREA the account programs pass (fictional)."""
from __future__ import annotations

from keep_app.runtime.cobol import Area, Field


class KpComm:
    """KpComm: a view over its bytes."""
    LENGTH = 20
    _F_KP_CTX = Field("PIC 9(1)", 0, 1)
    _F_KP_ID = Field("PIC X(4)", 1, 4)
    _F_KP_KEPT = Field("PIC X(15)", 5, 15)
    _FIELDS = ('kp_ctx', 'kp_id', 'kp_kept')

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            setattr(self, k, v)

    def _init(self) -> None:
        self._F_KP_CTX.set(self._area, 0)
        self._F_KP_ID.area(self._area).fill(0x20)
        self._F_KP_KEPT.area(self._area).fill(0x20)

    def area(self) -> Area:
        return self._area

    def to_bytes(self) -> bytes:
        return self._area.bytes()

    def from_bytes(self, b: bytes) -> None:
        self._area.set_bytes(bytes(b[:len(self._area)]).ljust(len(self._area), b'\0'))

    @property
    def kp_ctx(self):
        return self._F_KP_CTX.number(self._area)

    @kp_ctx.setter
    def kp_ctx(self, v) -> None:
        self._F_KP_CTX.set(self._area, v)

    def kp_ctx_area(self) -> Area:
        return self._F_KP_CTX.area(self._area)

    @property
    def kp_id(self):
        return self._F_KP_ID.text(self._area)

    @kp_id.setter
    def kp_id(self, v) -> None:
        self._F_KP_ID.set(self._area, v)

    def kp_id_area(self) -> Area:
        return self._F_KP_ID.area(self._area)

    @property
    def kp_kept(self):
        return self._F_KP_KEPT.text(self._area)

    @kp_kept.setter
    def kp_kept(self, v) -> None:
        self._F_KP_KEPT.set(self._area, v)

    def kp_kept_area(self) -> Area:
        return self._F_KP_KEPT.area(self._area)
