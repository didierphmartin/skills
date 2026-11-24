"""AUD-REC: an audit line (fictional)."""
from __future__ import annotations

from keep_app.runtime.cobol import Area, Field


class AudRec:
    """AudRec: a view over its bytes."""
    LENGTH = 20
    _F_AUD_ID = Field("PIC X(4)", 0, 4)
    _F_AUD_TEXT = Field("PIC X(16)", 4, 16)
    _FIELDS = ('aud_id', 'aud_text')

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
    def aud_id(self):
        return self._F_AUD_ID.text(self._area)

    @aud_id.setter
    def aud_id(self, v) -> None:
        self._F_AUD_ID.set(self._area, v)

    def aud_id_area(self) -> Area:
        return self._F_AUD_ID.area(self._area)

    @property
    def aud_text(self):
        return self._F_AUD_TEXT.text(self._area)

    @aud_text.setter
    def aud_text(self, v) -> None:
        self._F_AUD_TEXT.set(self._area, v)

    def aud_text_area(self) -> Area:
        return self._F_AUD_TEXT.area(self._area)
