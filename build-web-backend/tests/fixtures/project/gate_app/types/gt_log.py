"""GT-LOG: a sign-on attempt the gate refused (fictional)."""
from __future__ import annotations

from gate_app.runtime.cobol import Area, Field


class GtLog:
    """GtLog: a view over its bytes."""
    LENGTH = 20
    _F_GL_ID = Field("PIC X(4)", 0, 4)
    _F_GL_TEXT = Field("PIC X(16)", 4, 16)
    _FIELDS = ('gl_id', 'gl_text')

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
    def gl_id(self):
        return self._F_GL_ID.text(self._area)

    @gl_id.setter
    def gl_id(self, v) -> None:
        self._F_GL_ID.set(self._area, v)

    def gl_id_area(self) -> Area:
        return self._F_GL_ID.area(self._area)

    @property
    def gl_text(self):
        return self._F_GL_TEXT.text(self._area)

    @gl_text.setter
    def gl_text(self, v) -> None:
        self._F_GL_TEXT.set(self._area, v)

    def gl_text_area(self) -> Area:
        return self._F_GL_TEXT.area(self._area)
