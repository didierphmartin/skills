# convert-to-python: generated from cpy:CVACT02Y; evidence ev:010568dde255, ev:1c796db56b0b, ev:1e1b8b0dcacc, ev:266dd5705bd7, ev:b46db5260105, ev:d231befbaab6, ev:d44df7e1a412, ev:daba30dea49c; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from decimal import Decimal
from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class CardRecord:
    """CardRecord: a view over its bytes (generated from the model's layout)."""
    LENGTH = 150
    _F_CARD_NUM = Field("PIC X(16)", 0, 16)
    CARD_NUM_LENGTH = 16
    _F_CARD_ACCT_ID = Field("PIC 9(11)", 16, 11)
    CARD_ACCT_ID_PRECISION = 11
    CARD_ACCT_ID_SCALE = 0
    _F_CARD_CVV_CD = Field("PIC 9(03)", 27, 3)
    CARD_CVV_CD_PRECISION = 3
    CARD_CVV_CD_SCALE = 0
    _F_CARD_EMBOSSED_NAME = Field("PIC X(50)", 30, 50)
    CARD_EMBOSSED_NAME_LENGTH = 50
    _F_CARD_EXPIRAION_DATE = Field("PIC X(10)", 80, 10)
    CARD_EXPIRAION_DATE_LENGTH = 10
    _F_CARD_ACTIVE_STATUS = Field("PIC X(01)", 90, 1)
    CARD_ACTIVE_STATUS_LENGTH = 1
    _F_FILLER = Field("PIC X(59)", 91, 59)
    FILLER_LENGTH = 59
    _FIELDS = ('card_num', 'card_acct_id', 'card_cvv_cd', 'card_embossed_name', 'card_expiraion_date', 'card_active_status', 'filler')

    _INIT_ITEMS = (_F_CARD_NUM,) + (_F_CARD_ACCT_ID,) + (_F_CARD_CVV_CD,) + (_F_CARD_EMBOSSED_NAME,) + (_F_CARD_EXPIRAION_DATE,) + (_F_CARD_ACTIVE_STATUS,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"CardRecord() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> CardRecord:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"CardRecord({self._area.bytes()!r})"

    # CARD-NUM: PIC X(16) (offset 0, 16 bytes)
    @property
    def card_num(self) -> str:
        return self._F_CARD_NUM.text(self._area)
    @card_num.setter
    def card_num(self, v) -> None:
        self._F_CARD_NUM.set(self._area, v)
    def display_card_num(self) -> str:
        return self._F_CARD_NUM.display(self._area)
    def card_num_area(self) -> Area:
        return self._F_CARD_NUM.area(self._area)
    def initialize_card_num(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-NUM (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_NUM,), replacing)
    # CARD-ACCT-ID: PIC 9(11) (offset 16, 11 bytes)
    @property
    def card_acct_id(self) -> Decimal:
        return self._F_CARD_ACCT_ID.number(self._area)
    @card_acct_id.setter
    def card_acct_id(self, v) -> None:
        self._F_CARD_ACCT_ID.set(self._area, v)
    def display_card_acct_id(self) -> str:
        return self._F_CARD_ACCT_ID.display(self._area)
    def card_acct_id_area(self) -> Area:
        return self._F_CARD_ACCT_ID.area(self._area)
    def initialize_card_acct_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-ACCT-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_ACCT_ID,), replacing)
    # CARD-CVV-CD: PIC 9(03) (offset 27, 3 bytes)
    @property
    def card_cvv_cd(self) -> Decimal:
        return self._F_CARD_CVV_CD.number(self._area)
    @card_cvv_cd.setter
    def card_cvv_cd(self, v) -> None:
        self._F_CARD_CVV_CD.set(self._area, v)
    def display_card_cvv_cd(self) -> str:
        return self._F_CARD_CVV_CD.display(self._area)
    def card_cvv_cd_area(self) -> Area:
        return self._F_CARD_CVV_CD.area(self._area)
    def initialize_card_cvv_cd(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-CVV-CD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_CVV_CD,), replacing)
    # CARD-EMBOSSED-NAME: PIC X(50) (offset 30, 50 bytes)
    @property
    def card_embossed_name(self) -> str:
        return self._F_CARD_EMBOSSED_NAME.text(self._area)
    @card_embossed_name.setter
    def card_embossed_name(self, v) -> None:
        self._F_CARD_EMBOSSED_NAME.set(self._area, v)
    def display_card_embossed_name(self) -> str:
        return self._F_CARD_EMBOSSED_NAME.display(self._area)
    def card_embossed_name_area(self) -> Area:
        return self._F_CARD_EMBOSSED_NAME.area(self._area)
    def initialize_card_embossed_name(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-EMBOSSED-NAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_EMBOSSED_NAME,), replacing)
    # CARD-EXPIRAION-DATE: PIC X(10) (offset 80, 10 bytes)
    @property
    def card_expiraion_date(self) -> str:
        return self._F_CARD_EXPIRAION_DATE.text(self._area)
    @card_expiraion_date.setter
    def card_expiraion_date(self, v) -> None:
        self._F_CARD_EXPIRAION_DATE.set(self._area, v)
    def display_card_expiraion_date(self) -> str:
        return self._F_CARD_EXPIRAION_DATE.display(self._area)
    def card_expiraion_date_area(self) -> Area:
        return self._F_CARD_EXPIRAION_DATE.area(self._area)
    def initialize_card_expiraion_date(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-EXPIRAION-DATE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_EXPIRAION_DATE,), replacing)
    # CARD-ACTIVE-STATUS: PIC X(01) (offset 90, 1 bytes)
    @property
    def card_active_status(self) -> str:
        return self._F_CARD_ACTIVE_STATUS.text(self._area)
    @card_active_status.setter
    def card_active_status(self, v) -> None:
        self._F_CARD_ACTIVE_STATUS.set(self._area, v)
    def display_card_active_status(self) -> str:
        return self._F_CARD_ACTIVE_STATUS.display(self._area)
    def card_active_status_area(self) -> Area:
        return self._F_CARD_ACTIVE_STATUS.area(self._area)
    def initialize_card_active_status(self, replacing: dict | None = None) -> None:
        """INITIALIZE CARD-ACTIVE-STATUS (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CARD_ACTIVE_STATUS,), replacing)
    # FILLER: PIC X(59) (offset 91, 59 bytes)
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
