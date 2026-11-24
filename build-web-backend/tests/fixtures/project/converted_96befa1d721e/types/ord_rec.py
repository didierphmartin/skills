# convert-to-python: generated from cpy:ORDREC; evidence ev:0f9f7acad74c, ev:29f988aa21ef, ev:fcd22cdf154e; model 96befa1d721e@9f9a9b970f53
from __future__ import annotations

from converted_96befa1d721e.runtime.cobol import Area, Field, Table
from converted_96befa1d721e.runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class OrdRec:
    """OrdRec: a view over its bytes (generated from the model's layout)."""
    LENGTH = 40
    _F_ORD_KEY = Field("PIC X(8)", 0, 8)
    ORD_KEY_LENGTH = 8
    _F_ORD_TEXT = Field("PIC X(32)", 8, 32)
    ORD_TEXT_LENGTH = 32
    _FIELDS = ('ord_key', 'ord_text')

    _INIT_ITEMS = (_F_ORD_KEY,) + (_F_ORD_TEXT,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"OrdRec() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
            setattr(self, k, v)

    def _init(self) -> None:
        """The initial values, as the model states them."""
        pass

    def _initialize_check(self, replacing: dict | None = None) -> None:
        _check(self._INIT_ITEMS, replacing)
    def initialize(self, replacing: dict | None = None) -> None:
        """INITIALIZE of this item by IBM's rules (runtime initialize over _INIT_ITEMS); a refusal comes before any byte changes."""
        _initialize(self._area, self._INIT_ITEMS, replacing)

    def area(self) -> Area:
        return self._area
    def to_bytes(self) -> bytes:
        return self._area.bytes()
    def from_bytes(self, b: bytes) -> None:
        self._area.set_bytes(bytes(b[:len(self._area)]).ljust(len(self._area), b'\0'))
    def copy(self) -> OrdRec:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"OrdRec({self._area.bytes()!r})"

    # ORD-KEY: PIC X(8) (offset 0, 8 bytes)
    @property
    def ord_key(self) -> str:
        return self._F_ORD_KEY.text(self._area)
    @ord_key.setter
    def ord_key(self, v) -> None:
        self._F_ORD_KEY.set(self._area, v)
    def display_ord_key(self) -> str:
        return self._F_ORD_KEY.display(self._area)
    def ord_key_area(self) -> Area:
        return self._F_ORD_KEY.area(self._area)
    def initialize_ord_key(self, replacing: dict | None = None) -> None:
        """INITIALIZE ORD-KEY (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ORD_KEY,), replacing)
    # ORD-TEXT: PIC X(32) (offset 8, 32 bytes)
    @property
    def ord_text(self) -> str:
        return self._F_ORD_TEXT.text(self._area)
    @ord_text.setter
    def ord_text(self, v) -> None:
        self._F_ORD_TEXT.set(self._area, v)
    def display_ord_text(self) -> str:
        return self._F_ORD_TEXT.display(self._area)
    def ord_text_area(self) -> Area:
        return self._F_ORD_TEXT.area(self._area)
    def initialize_ord_text(self, replacing: dict | None = None) -> None:
        """INITIALIZE ORD-TEXT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ORD_TEXT,), replacing)
