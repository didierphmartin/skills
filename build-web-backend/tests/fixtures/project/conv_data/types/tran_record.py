# convert-to-python: generated from cpy:CVTRA05Y; evidence ev:095d8febd0c5, ev:0adcec1e5386, ev:0f527a9e2927, ev:2f165df5dfb1, ev:4b4a82263467, ev:4c22824ce15c, ev:6cbf65893417, ev:82b4595df9f2, ev:8718deefb7d0, ev:88331defeab8, ev:9285cc24173d, ev:af5e9feb99da, ev:b912d82dd70b, ev:fb496484815f, ev:fceb7c2072b8; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from decimal import Decimal
from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class TranRecord:
    """TranRecord: a view over its bytes (generated from the model's layout)."""
    LENGTH = 350
    _F_TRAN_ID = Field("PIC X(16)", 0, 16)
    TRAN_ID_LENGTH = 16
    _F_TRAN_TYPE_CD = Field("PIC X(02)", 16, 2)
    TRAN_TYPE_CD_LENGTH = 2
    _F_TRAN_CAT_CD = Field("PIC 9(04)", 18, 4)
    TRAN_CAT_CD_PRECISION = 4
    TRAN_CAT_CD_SCALE = 0
    _F_TRAN_SOURCE = Field("PIC X(10)", 22, 10)
    TRAN_SOURCE_LENGTH = 10
    _F_TRAN_DESC = Field("PIC X(100)", 32, 100)
    TRAN_DESC_LENGTH = 100
    _F_TRAN_AMT = Field("PIC S9(09)V99", 132, 11)
    TRAN_AMT_PRECISION = 11
    TRAN_AMT_SCALE = 2
    _F_TRAN_MERCHANT_ID = Field("PIC 9(09)", 143, 9)
    TRAN_MERCHANT_ID_PRECISION = 9
    TRAN_MERCHANT_ID_SCALE = 0
    _F_TRAN_MERCHANT_NAME = Field("PIC X(50)", 152, 50)
    TRAN_MERCHANT_NAME_LENGTH = 50
    _F_TRAN_MERCHANT_CITY = Field("PIC X(50)", 202, 50)
    TRAN_MERCHANT_CITY_LENGTH = 50
    _F_TRAN_MERCHANT_ZIP = Field("PIC X(10)", 252, 10)
    TRAN_MERCHANT_ZIP_LENGTH = 10
    _F_TRAN_CARD_NUM = Field("PIC X(16)", 262, 16)
    TRAN_CARD_NUM_LENGTH = 16
    _F_TRAN_ORIG_TS = Field("PIC X(26)", 278, 26)
    TRAN_ORIG_TS_LENGTH = 26
    _F_TRAN_PROC_TS = Field("PIC X(26)", 304, 26)
    TRAN_PROC_TS_LENGTH = 26
    _F_FILLER = Field("PIC X(20)", 330, 20)
    FILLER_LENGTH = 20
    _FIELDS = ('tran_id', 'tran_type_cd', 'tran_cat_cd', 'tran_source', 'tran_desc', 'tran_amt', 'tran_merchant_id', 'tran_merchant_name', 'tran_merchant_city', 'tran_merchant_zip', 'tran_card_num', 'tran_orig_ts', 'tran_proc_ts', 'filler')

    _INIT_ITEMS = (_F_TRAN_ID,) + (_F_TRAN_TYPE_CD,) + (_F_TRAN_CAT_CD,) + (_F_TRAN_SOURCE,) + (_F_TRAN_DESC,) + (_F_TRAN_AMT,) + (_F_TRAN_MERCHANT_ID,) + (_F_TRAN_MERCHANT_NAME,) + (_F_TRAN_MERCHANT_CITY,) + (_F_TRAN_MERCHANT_ZIP,) + (_F_TRAN_CARD_NUM,) + (_F_TRAN_ORIG_TS,) + (_F_TRAN_PROC_TS,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"TranRecord() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> TranRecord:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"TranRecord({self._area.bytes()!r})"

    # TRAN-ID: PIC X(16) (offset 0, 16 bytes)
    @property
    def tran_id(self) -> str:
        return self._F_TRAN_ID.text(self._area)
    @tran_id.setter
    def tran_id(self, v) -> None:
        self._F_TRAN_ID.set(self._area, v)
    def display_tran_id(self) -> str:
        return self._F_TRAN_ID.display(self._area)
    def tran_id_area(self) -> Area:
        return self._F_TRAN_ID.area(self._area)
    def initialize_tran_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_ID,), replacing)
    # TRAN-TYPE-CD: PIC X(02) (offset 16, 2 bytes)
    @property
    def tran_type_cd(self) -> str:
        return self._F_TRAN_TYPE_CD.text(self._area)
    @tran_type_cd.setter
    def tran_type_cd(self, v) -> None:
        self._F_TRAN_TYPE_CD.set(self._area, v)
    def display_tran_type_cd(self) -> str:
        return self._F_TRAN_TYPE_CD.display(self._area)
    def tran_type_cd_area(self) -> Area:
        return self._F_TRAN_TYPE_CD.area(self._area)
    def initialize_tran_type_cd(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-TYPE-CD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_TYPE_CD,), replacing)
    # TRAN-CAT-CD: PIC 9(04) (offset 18, 4 bytes)
    @property
    def tran_cat_cd(self) -> Decimal:
        return self._F_TRAN_CAT_CD.number(self._area)
    @tran_cat_cd.setter
    def tran_cat_cd(self, v) -> None:
        self._F_TRAN_CAT_CD.set(self._area, v)
    def display_tran_cat_cd(self) -> str:
        return self._F_TRAN_CAT_CD.display(self._area)
    def tran_cat_cd_area(self) -> Area:
        return self._F_TRAN_CAT_CD.area(self._area)
    def initialize_tran_cat_cd(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-CAT-CD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_CAT_CD,), replacing)
    # TRAN-SOURCE: PIC X(10) (offset 22, 10 bytes)
    @property
    def tran_source(self) -> str:
        return self._F_TRAN_SOURCE.text(self._area)
    @tran_source.setter
    def tran_source(self, v) -> None:
        self._F_TRAN_SOURCE.set(self._area, v)
    def display_tran_source(self) -> str:
        return self._F_TRAN_SOURCE.display(self._area)
    def tran_source_area(self) -> Area:
        return self._F_TRAN_SOURCE.area(self._area)
    def initialize_tran_source(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-SOURCE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_SOURCE,), replacing)
    # TRAN-DESC: PIC X(100) (offset 32, 100 bytes)
    @property
    def tran_desc(self) -> str:
        return self._F_TRAN_DESC.text(self._area)
    @tran_desc.setter
    def tran_desc(self, v) -> None:
        self._F_TRAN_DESC.set(self._area, v)
    def display_tran_desc(self) -> str:
        return self._F_TRAN_DESC.display(self._area)
    def tran_desc_area(self) -> Area:
        return self._F_TRAN_DESC.area(self._area)
    def initialize_tran_desc(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-DESC (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_DESC,), replacing)
    # TRAN-AMT: PIC S9(09)V99 (offset 132, 11 bytes)
    @property
    def tran_amt(self) -> Decimal:
        return self._F_TRAN_AMT.number(self._area)
    @tran_amt.setter
    def tran_amt(self, v) -> None:
        self._F_TRAN_AMT.set(self._area, v)
    def display_tran_amt(self) -> str:
        return self._F_TRAN_AMT.display(self._area)
    def tran_amt_area(self) -> Area:
        return self._F_TRAN_AMT.area(self._area)
    def initialize_tran_amt(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-AMT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_AMT,), replacing)
    # TRAN-MERCHANT-ID: PIC 9(09) (offset 143, 9 bytes)
    @property
    def tran_merchant_id(self) -> Decimal:
        return self._F_TRAN_MERCHANT_ID.number(self._area)
    @tran_merchant_id.setter
    def tran_merchant_id(self, v) -> None:
        self._F_TRAN_MERCHANT_ID.set(self._area, v)
    def display_tran_merchant_id(self) -> str:
        return self._F_TRAN_MERCHANT_ID.display(self._area)
    def tran_merchant_id_area(self) -> Area:
        return self._F_TRAN_MERCHANT_ID.area(self._area)
    def initialize_tran_merchant_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-MERCHANT-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_MERCHANT_ID,), replacing)
    # TRAN-MERCHANT-NAME: PIC X(50) (offset 152, 50 bytes)
    @property
    def tran_merchant_name(self) -> str:
        return self._F_TRAN_MERCHANT_NAME.text(self._area)
    @tran_merchant_name.setter
    def tran_merchant_name(self, v) -> None:
        self._F_TRAN_MERCHANT_NAME.set(self._area, v)
    def display_tran_merchant_name(self) -> str:
        return self._F_TRAN_MERCHANT_NAME.display(self._area)
    def tran_merchant_name_area(self) -> Area:
        return self._F_TRAN_MERCHANT_NAME.area(self._area)
    def initialize_tran_merchant_name(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-MERCHANT-NAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_MERCHANT_NAME,), replacing)
    # TRAN-MERCHANT-CITY: PIC X(50) (offset 202, 50 bytes)
    @property
    def tran_merchant_city(self) -> str:
        return self._F_TRAN_MERCHANT_CITY.text(self._area)
    @tran_merchant_city.setter
    def tran_merchant_city(self, v) -> None:
        self._F_TRAN_MERCHANT_CITY.set(self._area, v)
    def display_tran_merchant_city(self) -> str:
        return self._F_TRAN_MERCHANT_CITY.display(self._area)
    def tran_merchant_city_area(self) -> Area:
        return self._F_TRAN_MERCHANT_CITY.area(self._area)
    def initialize_tran_merchant_city(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-MERCHANT-CITY (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_MERCHANT_CITY,), replacing)
    # TRAN-MERCHANT-ZIP: PIC X(10) (offset 252, 10 bytes)
    @property
    def tran_merchant_zip(self) -> str:
        return self._F_TRAN_MERCHANT_ZIP.text(self._area)
    @tran_merchant_zip.setter
    def tran_merchant_zip(self, v) -> None:
        self._F_TRAN_MERCHANT_ZIP.set(self._area, v)
    def display_tran_merchant_zip(self) -> str:
        return self._F_TRAN_MERCHANT_ZIP.display(self._area)
    def tran_merchant_zip_area(self) -> Area:
        return self._F_TRAN_MERCHANT_ZIP.area(self._area)
    def initialize_tran_merchant_zip(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-MERCHANT-ZIP (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_MERCHANT_ZIP,), replacing)
    # TRAN-CARD-NUM: PIC X(16) (offset 262, 16 bytes)
    @property
    def tran_card_num(self) -> str:
        return self._F_TRAN_CARD_NUM.text(self._area)
    @tran_card_num.setter
    def tran_card_num(self, v) -> None:
        self._F_TRAN_CARD_NUM.set(self._area, v)
    def display_tran_card_num(self) -> str:
        return self._F_TRAN_CARD_NUM.display(self._area)
    def tran_card_num_area(self) -> Area:
        return self._F_TRAN_CARD_NUM.area(self._area)
    def initialize_tran_card_num(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-CARD-NUM (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_CARD_NUM,), replacing)
    # TRAN-ORIG-TS: PIC X(26) (offset 278, 26 bytes)
    @property
    def tran_orig_ts(self) -> str:
        return self._F_TRAN_ORIG_TS.text(self._area)
    @tran_orig_ts.setter
    def tran_orig_ts(self, v) -> None:
        self._F_TRAN_ORIG_TS.set(self._area, v)
    def display_tran_orig_ts(self) -> str:
        return self._F_TRAN_ORIG_TS.display(self._area)
    def tran_orig_ts_area(self) -> Area:
        return self._F_TRAN_ORIG_TS.area(self._area)
    def initialize_tran_orig_ts(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-ORIG-TS (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_ORIG_TS,), replacing)
    # TRAN-PROC-TS: PIC X(26) (offset 304, 26 bytes)
    @property
    def tran_proc_ts(self) -> str:
        return self._F_TRAN_PROC_TS.text(self._area)
    @tran_proc_ts.setter
    def tran_proc_ts(self, v) -> None:
        self._F_TRAN_PROC_TS.set(self._area, v)
    def display_tran_proc_ts(self) -> str:
        return self._F_TRAN_PROC_TS.display(self._area)
    def tran_proc_ts_area(self) -> Area:
        return self._F_TRAN_PROC_TS.area(self._area)
    def initialize_tran_proc_ts(self, replacing: dict | None = None) -> None:
        """INITIALIZE TRAN-PROC-TS (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_TRAN_PROC_TS,), replacing)
    # FILLER: PIC X(20) (offset 330, 20 bytes)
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
