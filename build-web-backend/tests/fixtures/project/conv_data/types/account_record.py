# convert-to-python: generated from cpy:CVACT01Y; evidence ev:007ef7c7769f, ev:0d6eebe8123c, ev:0fcb217477b5, ev:6378f50f8434, ev:66db5aaf5ca0, ev:8008c87c20cc, ev:9c5af870fe1f, ev:9d9a38432c19, ev:c73364f52e84, ev:dbffe489fd32, ev:ee6a1969de90, ev:fa1d46f52e75, ev:fb9591931f35, ev:fbe20c4dec07; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from decimal import Decimal
from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class AccountRecord:
    """AccountRecord: a view over its bytes (generated from the model's layout)."""
    LENGTH = 300
    _F_ACCT_ID = Field("PIC 9(11)", 0, 11)
    ACCT_ID_PRECISION = 11
    ACCT_ID_SCALE = 0
    _F_ACCT_ACTIVE_STATUS = Field("PIC X(01)", 11, 1)
    ACCT_ACTIVE_STATUS_LENGTH = 1
    _F_ACCT_CURR_BAL = Field("PIC S9(10)V99", 12, 12)
    ACCT_CURR_BAL_PRECISION = 12
    ACCT_CURR_BAL_SCALE = 2
    _F_ACCT_CREDIT_LIMIT = Field("PIC S9(10)V99", 24, 12)
    ACCT_CREDIT_LIMIT_PRECISION = 12
    ACCT_CREDIT_LIMIT_SCALE = 2
    _F_ACCT_CASH_CREDIT_LIMIT = Field("PIC S9(10)V99", 36, 12)
    ACCT_CASH_CREDIT_LIMIT_PRECISION = 12
    ACCT_CASH_CREDIT_LIMIT_SCALE = 2
    _F_ACCT_OPEN_DATE = Field("PIC X(10)", 48, 10)
    ACCT_OPEN_DATE_LENGTH = 10
    _F_ACCT_EXPIRAION_DATE = Field("PIC X(10)", 58, 10)
    ACCT_EXPIRAION_DATE_LENGTH = 10
    _F_ACCT_REISSUE_DATE = Field("PIC X(10)", 68, 10)
    ACCT_REISSUE_DATE_LENGTH = 10
    _F_ACCT_CURR_CYC_CREDIT = Field("PIC S9(10)V99", 78, 12)
    ACCT_CURR_CYC_CREDIT_PRECISION = 12
    ACCT_CURR_CYC_CREDIT_SCALE = 2
    _F_ACCT_CURR_CYC_DEBIT = Field("PIC S9(10)V99", 90, 12)
    ACCT_CURR_CYC_DEBIT_PRECISION = 12
    ACCT_CURR_CYC_DEBIT_SCALE = 2
    _F_ACCT_ADDR_ZIP = Field("PIC X(10)", 102, 10)
    ACCT_ADDR_ZIP_LENGTH = 10
    _F_ACCT_GROUP_ID = Field("PIC X(10)", 112, 10)
    ACCT_GROUP_ID_LENGTH = 10
    _F_FILLER = Field("PIC X(178)", 122, 178)
    FILLER_LENGTH = 178
    _FIELDS = ('acct_id', 'acct_active_status', 'acct_curr_bal', 'acct_credit_limit', 'acct_cash_credit_limit', 'acct_open_date', 'acct_expiraion_date', 'acct_reissue_date', 'acct_curr_cyc_credit', 'acct_curr_cyc_debit', 'acct_addr_zip', 'acct_group_id', 'filler')

    _INIT_ITEMS = (_F_ACCT_ID,) + (_F_ACCT_ACTIVE_STATUS,) + (_F_ACCT_CURR_BAL,) + (_F_ACCT_CREDIT_LIMIT,) + (_F_ACCT_CASH_CREDIT_LIMIT,) + (_F_ACCT_OPEN_DATE,) + (_F_ACCT_EXPIRAION_DATE,) + (_F_ACCT_REISSUE_DATE,) + (_F_ACCT_CURR_CYC_CREDIT,) + (_F_ACCT_CURR_CYC_DEBIT,) + (_F_ACCT_ADDR_ZIP,) + (_F_ACCT_GROUP_ID,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"AccountRecord() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> AccountRecord:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"AccountRecord({self._area.bytes()!r})"

    # ACCT-ID: PIC 9(11) (offset 0, 11 bytes)
    @property
    def acct_id(self) -> Decimal:
        return self._F_ACCT_ID.number(self._area)
    @acct_id.setter
    def acct_id(self, v) -> None:
        self._F_ACCT_ID.set(self._area, v)
    def display_acct_id(self) -> str:
        return self._F_ACCT_ID.display(self._area)
    def acct_id_area(self) -> Area:
        return self._F_ACCT_ID.area(self._area)
    def initialize_acct_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_ID,), replacing)
    # ACCT-ACTIVE-STATUS: PIC X(01) (offset 11, 1 bytes)
    @property
    def acct_active_status(self) -> str:
        return self._F_ACCT_ACTIVE_STATUS.text(self._area)
    @acct_active_status.setter
    def acct_active_status(self, v) -> None:
        self._F_ACCT_ACTIVE_STATUS.set(self._area, v)
    def display_acct_active_status(self) -> str:
        return self._F_ACCT_ACTIVE_STATUS.display(self._area)
    def acct_active_status_area(self) -> Area:
        return self._F_ACCT_ACTIVE_STATUS.area(self._area)
    def initialize_acct_active_status(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-ACTIVE-STATUS (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_ACTIVE_STATUS,), replacing)
    # ACCT-CURR-BAL: PIC S9(10)V99 (offset 12, 12 bytes)
    @property
    def acct_curr_bal(self) -> Decimal:
        return self._F_ACCT_CURR_BAL.number(self._area)
    @acct_curr_bal.setter
    def acct_curr_bal(self, v) -> None:
        self._F_ACCT_CURR_BAL.set(self._area, v)
    def display_acct_curr_bal(self) -> str:
        return self._F_ACCT_CURR_BAL.display(self._area)
    def acct_curr_bal_area(self) -> Area:
        return self._F_ACCT_CURR_BAL.area(self._area)
    def initialize_acct_curr_bal(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-CURR-BAL (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_CURR_BAL,), replacing)
    # ACCT-CREDIT-LIMIT: PIC S9(10)V99 (offset 24, 12 bytes)
    @property
    def acct_credit_limit(self) -> Decimal:
        return self._F_ACCT_CREDIT_LIMIT.number(self._area)
    @acct_credit_limit.setter
    def acct_credit_limit(self, v) -> None:
        self._F_ACCT_CREDIT_LIMIT.set(self._area, v)
    def display_acct_credit_limit(self) -> str:
        return self._F_ACCT_CREDIT_LIMIT.display(self._area)
    def acct_credit_limit_area(self) -> Area:
        return self._F_ACCT_CREDIT_LIMIT.area(self._area)
    def initialize_acct_credit_limit(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-CREDIT-LIMIT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_CREDIT_LIMIT,), replacing)
    # ACCT-CASH-CREDIT-LIMIT: PIC S9(10)V99 (offset 36, 12 bytes)
    @property
    def acct_cash_credit_limit(self) -> Decimal:
        return self._F_ACCT_CASH_CREDIT_LIMIT.number(self._area)
    @acct_cash_credit_limit.setter
    def acct_cash_credit_limit(self, v) -> None:
        self._F_ACCT_CASH_CREDIT_LIMIT.set(self._area, v)
    def display_acct_cash_credit_limit(self) -> str:
        return self._F_ACCT_CASH_CREDIT_LIMIT.display(self._area)
    def acct_cash_credit_limit_area(self) -> Area:
        return self._F_ACCT_CASH_CREDIT_LIMIT.area(self._area)
    def initialize_acct_cash_credit_limit(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-CASH-CREDIT-LIMIT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_CASH_CREDIT_LIMIT,), replacing)
    # ACCT-OPEN-DATE: PIC X(10) (offset 48, 10 bytes)
    @property
    def acct_open_date(self) -> str:
        return self._F_ACCT_OPEN_DATE.text(self._area)
    @acct_open_date.setter
    def acct_open_date(self, v) -> None:
        self._F_ACCT_OPEN_DATE.set(self._area, v)
    def display_acct_open_date(self) -> str:
        return self._F_ACCT_OPEN_DATE.display(self._area)
    def acct_open_date_area(self) -> Area:
        return self._F_ACCT_OPEN_DATE.area(self._area)
    def initialize_acct_open_date(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-OPEN-DATE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_OPEN_DATE,), replacing)
    # ACCT-EXPIRAION-DATE: PIC X(10) (offset 58, 10 bytes)
    @property
    def acct_expiraion_date(self) -> str:
        return self._F_ACCT_EXPIRAION_DATE.text(self._area)
    @acct_expiraion_date.setter
    def acct_expiraion_date(self, v) -> None:
        self._F_ACCT_EXPIRAION_DATE.set(self._area, v)
    def display_acct_expiraion_date(self) -> str:
        return self._F_ACCT_EXPIRAION_DATE.display(self._area)
    def acct_expiraion_date_area(self) -> Area:
        return self._F_ACCT_EXPIRAION_DATE.area(self._area)
    def initialize_acct_expiraion_date(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-EXPIRAION-DATE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_EXPIRAION_DATE,), replacing)
    # ACCT-REISSUE-DATE: PIC X(10) (offset 68, 10 bytes)
    @property
    def acct_reissue_date(self) -> str:
        return self._F_ACCT_REISSUE_DATE.text(self._area)
    @acct_reissue_date.setter
    def acct_reissue_date(self, v) -> None:
        self._F_ACCT_REISSUE_DATE.set(self._area, v)
    def display_acct_reissue_date(self) -> str:
        return self._F_ACCT_REISSUE_DATE.display(self._area)
    def acct_reissue_date_area(self) -> Area:
        return self._F_ACCT_REISSUE_DATE.area(self._area)
    def initialize_acct_reissue_date(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-REISSUE-DATE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_REISSUE_DATE,), replacing)
    # ACCT-CURR-CYC-CREDIT: PIC S9(10)V99 (offset 78, 12 bytes)
    @property
    def acct_curr_cyc_credit(self) -> Decimal:
        return self._F_ACCT_CURR_CYC_CREDIT.number(self._area)
    @acct_curr_cyc_credit.setter
    def acct_curr_cyc_credit(self, v) -> None:
        self._F_ACCT_CURR_CYC_CREDIT.set(self._area, v)
    def display_acct_curr_cyc_credit(self) -> str:
        return self._F_ACCT_CURR_CYC_CREDIT.display(self._area)
    def acct_curr_cyc_credit_area(self) -> Area:
        return self._F_ACCT_CURR_CYC_CREDIT.area(self._area)
    def initialize_acct_curr_cyc_credit(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-CURR-CYC-CREDIT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_CURR_CYC_CREDIT,), replacing)
    # ACCT-CURR-CYC-DEBIT: PIC S9(10)V99 (offset 90, 12 bytes)
    @property
    def acct_curr_cyc_debit(self) -> Decimal:
        return self._F_ACCT_CURR_CYC_DEBIT.number(self._area)
    @acct_curr_cyc_debit.setter
    def acct_curr_cyc_debit(self, v) -> None:
        self._F_ACCT_CURR_CYC_DEBIT.set(self._area, v)
    def display_acct_curr_cyc_debit(self) -> str:
        return self._F_ACCT_CURR_CYC_DEBIT.display(self._area)
    def acct_curr_cyc_debit_area(self) -> Area:
        return self._F_ACCT_CURR_CYC_DEBIT.area(self._area)
    def initialize_acct_curr_cyc_debit(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-CURR-CYC-DEBIT (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_CURR_CYC_DEBIT,), replacing)
    # ACCT-ADDR-ZIP: PIC X(10) (offset 102, 10 bytes)
    @property
    def acct_addr_zip(self) -> str:
        return self._F_ACCT_ADDR_ZIP.text(self._area)
    @acct_addr_zip.setter
    def acct_addr_zip(self, v) -> None:
        self._F_ACCT_ADDR_ZIP.set(self._area, v)
    def display_acct_addr_zip(self) -> str:
        return self._F_ACCT_ADDR_ZIP.display(self._area)
    def acct_addr_zip_area(self) -> Area:
        return self._F_ACCT_ADDR_ZIP.area(self._area)
    def initialize_acct_addr_zip(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-ADDR-ZIP (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_ADDR_ZIP,), replacing)
    # ACCT-GROUP-ID: PIC X(10) (offset 112, 10 bytes)
    @property
    def acct_group_id(self) -> str:
        return self._F_ACCT_GROUP_ID.text(self._area)
    @acct_group_id.setter
    def acct_group_id(self, v) -> None:
        self._F_ACCT_GROUP_ID.set(self._area, v)
    def display_acct_group_id(self) -> str:
        return self._F_ACCT_GROUP_ID.display(self._area)
    def acct_group_id_area(self) -> Area:
        return self._F_ACCT_GROUP_ID.area(self._area)
    def initialize_acct_group_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE ACCT-GROUP-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_ACCT_GROUP_ID,), replacing)
    # FILLER: PIC X(178) (offset 122, 178 bytes)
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
