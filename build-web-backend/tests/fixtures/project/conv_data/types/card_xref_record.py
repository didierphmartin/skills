# convert-to-python: generated from cpy:CVACT03Y; evidence ev:21fa57e1c8d7, ev:566dba3068b1, ev:63b34b676486, ev:695748ef46f6, ev:bc6948f6910d; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from decimal import Decimal
from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class CardXrefRecord:
    """CardXrefRecord: a view over its bytes (generated from the model's layout)."""
    LENGTH = 50
    _F_XREF_CARD_NUM = Field("PIC X(16)", 0, 16)
    XREF_CARD_NUM_LENGTH = 16
    _F_XREF_CUST_ID = Field("PIC 9(09)", 16, 9)
    XREF_CUST_ID_PRECISION = 9
    XREF_CUST_ID_SCALE = 0
    _F_XREF_ACCT_ID = Field("PIC 9(11)", 25, 11)
    XREF_ACCT_ID_PRECISION = 11
    XREF_ACCT_ID_SCALE = 0
    _F_FILLER = Field("PIC X(14)", 36, 14)
    FILLER_LENGTH = 14
    _FIELDS = ('xref_card_num', 'xref_cust_id', 'xref_acct_id', 'filler')

    _INIT_ITEMS = (_F_XREF_CARD_NUM,) + (_F_XREF_CUST_ID,) + (_F_XREF_ACCT_ID,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"CardXrefRecord() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> CardXrefRecord:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"CardXrefRecord({self._area.bytes()!r})"

    # XREF-CARD-NUM: PIC X(16) (offset 0, 16 bytes)
    @property
    def xref_card_num(self) -> str:
        return self._F_XREF_CARD_NUM.text(self._area)
    @xref_card_num.setter
    def xref_card_num(self, v) -> None:
        self._F_XREF_CARD_NUM.set(self._area, v)
    def display_xref_card_num(self) -> str:
        return self._F_XREF_CARD_NUM.display(self._area)
    def xref_card_num_area(self) -> Area:
        return self._F_XREF_CARD_NUM.area(self._area)
    def initialize_xref_card_num(self, replacing: dict | None = None) -> None:
        """INITIALIZE XREF-CARD-NUM (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_XREF_CARD_NUM,), replacing)
    # XREF-CUST-ID: PIC 9(09) (offset 16, 9 bytes)
    @property
    def xref_cust_id(self) -> Decimal:
        return self._F_XREF_CUST_ID.number(self._area)
    @xref_cust_id.setter
    def xref_cust_id(self, v) -> None:
        self._F_XREF_CUST_ID.set(self._area, v)
    def display_xref_cust_id(self) -> str:
        return self._F_XREF_CUST_ID.display(self._area)
    def xref_cust_id_area(self) -> Area:
        return self._F_XREF_CUST_ID.area(self._area)
    def initialize_xref_cust_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE XREF-CUST-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_XREF_CUST_ID,), replacing)
    # XREF-ACCT-ID: PIC 9(11) (offset 25, 11 bytes)
    @property
    def xref_acct_id(self) -> Decimal:
        return self._F_XREF_ACCT_ID.number(self._area)
    @xref_acct_id.setter
    def xref_acct_id(self, v) -> None:
        self._F_XREF_ACCT_ID.set(self._area, v)
    def display_xref_acct_id(self) -> str:
        return self._F_XREF_ACCT_ID.display(self._area)
    def xref_acct_id_area(self) -> Area:
        return self._F_XREF_ACCT_ID.area(self._area)
    def initialize_xref_acct_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE XREF-ACCT-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_XREF_ACCT_ID,), replacing)
    # FILLER: PIC X(14) (offset 36, 14 bytes)
    @property
    def filler(self) -> str:
        return self._F_FILLER.text(self._area)
    @filler.setter
    def filler(self, v) -> None:
        self._F_FILLER.set(self._area, v)
    def display_filler(self) -> str:
        return self._F_FILLER.display(self._area)
    def filler_area(self) -> Area:
        return self._F_FILLER.area(self._area)
