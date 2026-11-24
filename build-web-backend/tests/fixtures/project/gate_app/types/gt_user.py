"""GT-USER: a user of the gate (password, role of two characters, limit, note) (fictional)."""
from __future__ import annotations

from gate_app.runtime.cobol import Area, Field


class GtUser:
    """GtUser: a view over its bytes."""
    LENGTH = 24
    _F_GU_ID = Field("PIC X(4)", 0, 4)
    _F_GU_PWD = Field("PIC X(8)", 4, 8)
    _F_GU_ROLE = Field("PIC X(2)", 12, 2)
    _F_GU_LIMIT = Field("PIC 9(4)", 14, 4)
    _F_GU_NOTE = Field("PIC X(6)", 18, 6)
    _FIELDS = ('gu_id', 'gu_pwd', 'gu_role', 'gu_limit', 'gu_note')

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
    def gu_id(self):
        return self._F_GU_ID.text(self._area)

    @gu_id.setter
    def gu_id(self, v) -> None:
        self._F_GU_ID.set(self._area, v)

    def gu_id_area(self) -> Area:
        return self._F_GU_ID.area(self._area)

    @property
    def gu_pwd(self):
        return self._F_GU_PWD.text(self._area)

    @gu_pwd.setter
    def gu_pwd(self, v) -> None:
        self._F_GU_PWD.set(self._area, v)

    def gu_pwd_area(self) -> Area:
        return self._F_GU_PWD.area(self._area)

    @property
    def gu_role(self):
        return self._F_GU_ROLE.text(self._area)

    @gu_role.setter
    def gu_role(self, v) -> None:
        self._F_GU_ROLE.set(self._area, v)

    def gu_role_area(self) -> Area:
        return self._F_GU_ROLE.area(self._area)

    @property
    def gu_limit(self):
        return self._F_GU_LIMIT.number(self._area)

    @gu_limit.setter
    def gu_limit(self, v) -> None:
        self._F_GU_LIMIT.set(self._area, v)

    def gu_limit_area(self) -> Area:
        return self._F_GU_LIMIT.area(self._area)

    @property
    def gu_note(self):
        return self._F_GU_NOTE.text(self._area)

    @gu_note.setter
    def gu_note(self, v) -> None:
        self._F_GU_NOTE.set(self._area, v)

    def gu_note_area(self) -> Area:
        return self._F_GU_NOTE.area(self._area)
