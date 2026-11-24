"""GT-COMM: the COMMAREA the gate's programs pass (who signed on) (fictional)."""
from __future__ import annotations

from gate_app.runtime.cobol import Area, Field


class GtComm:
    """GtComm: a view over its bytes."""
    LENGTH = 6
    _F_GC_USER = Field("PIC X(4)", 0, 4)
    _F_GC_ROLE = Field("PIC X(2)", 4, 2)
    _FIELDS = ('gc_user', 'gc_role')

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            setattr(self, k, v)

    def _init(self) -> None:
        self._area.fill(0x20)

    def area(self) -> Area:
        return self._area

    def to_bytes(self) -> bytes:
        return self._area.bytes()

    def from_bytes(self, b: bytes) -> None:
        self._area.set_bytes(bytes(b[:len(self._area)]).ljust(len(self._area), b'\0'))

    @property
    def gc_user(self):
        return self._F_GC_USER.text(self._area)

    @gc_user.setter
    def gc_user(self, v) -> None:
        self._F_GC_USER.set(self._area, v)

    def gc_user_area(self) -> Area:
        return self._F_GC_USER.area(self._area)

    @property
    def gc_role(self):
        return self._F_GC_ROLE.text(self._area)

    @gc_role.setter
    def gc_role(self, v) -> None:
        self._F_GC_ROLE.set(self._area, v)

    def gc_role_area(self) -> Area:
        return self._F_GC_ROLE.area(self._area)
