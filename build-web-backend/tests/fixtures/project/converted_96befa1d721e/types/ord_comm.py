# convert-to-python: generated from cpy:ORDCOMM; evidence ev:065b2559ba12, ev:2df326c89896, ev:40651b29bbd0, ev:c6d7c699d1c6; model 96befa1d721e@9f9a9b970f53
from __future__ import annotations

from decimal import Decimal
from converted_96befa1d721e.runtime.cobol import Area, Field, Table
from converted_96befa1d721e.runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class OrdComm:
    """OrdComm: a view over its bytes (generated from the model's layout)."""
    LENGTH = 20
    _F_ORD_ID = Field("PIC X(8)", 0, 8)
    ORD_ID_LENGTH = 8
    _F_ORD_AMOUNT = Field("PIC S9(7)V99 COMP-3", 8, 5)
    ORD_AMOUNT_PRECISION = 9
    ORD_AMOUNT_SCALE = 2
    _F_ORD_STATE = Field("PIC X(7)", 13, 7)
    ORD_STATE_LENGTH = 7
    _FIELDS = ('ord_id', 'ord_amount', 'ord_state')

    _INIT_ITEMS = (_F_ORD_ID,) + (_F_ORD_AMOUNT,) + (_F_ORD_STATE,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"OrdComm() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
            setattr(self, k, v)

    def _init(self) -> None:
        """The initial values, as the model states them."""
        self._F_ORD_ID.area(self._area).fill(0x20)
        self._F_ORD_AMOUNT.set(self._area, 0)
        self._F_ORD_STATE.set(self._area, "NEW")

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
    def copy(self) -> OrdComm:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"OrdComm({self._area.bytes()!r})"

    # ORD-ID: PIC X(8) (offset 0, 8 bytes)
    @property
    def ord_id(self) -> str:
        return self._F_ORD_ID.text(self._area)
    @ord_id.setter
    def ord_id(self, v) -> None:
        self._F_ORD_ID.set(self._area, v)
    def display_ord_id(self) -> str:
        return self._F_ORD_ID.display(self._area)
    def ord_id_area(self) -> Area:
        return self._F_ORD_ID.area(self._area)
    def initialize_ord_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE ORD-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ORD_ID,), replacing)
    # ORD-AMOUNT: PIC S9(7)V99 COMP-3 (offset 8, 5 bytes)
    @property
    def ord_amount(self) -> Decimal:
        return self._F_ORD_AMOUNT.number(self._area)
    @ord_amount.setter
    def ord_amount(self, v) -> None:
        self._F_ORD_AMOUNT.set(self._area, v)
    def display_ord_amount(self) -> str:
        return self._F_ORD_AMOUNT.display(self._area)
    def ord_amount_area(self) -> Area:
        return self._F_ORD_AMOUNT.area(self._area)
    def initialize_ord_amount(self, replacing: dict | None = None) -> None:
        """INITIALIZE ORD-AMOUNT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ORD_AMOUNT,), replacing)
    # ORD-STATE: PIC X(7) (offset 13, 7 bytes)
    @property
    def ord_state(self) -> str:
        return self._F_ORD_STATE.text(self._area)
    @ord_state.setter
    def ord_state(self, v) -> None:
        self._F_ORD_STATE.set(self._area, v)
    def display_ord_state(self) -> str:
        return self._F_ORD_STATE.display(self._area)
    def ord_state_area(self) -> Area:
        return self._F_ORD_STATE.area(self._area)
    def initialize_ord_state(self, replacing: dict | None = None) -> None:
        """INITIALIZE ORD-STATE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ORD_STATE,), replacing)
