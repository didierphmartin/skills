# convert-to-python: generated from cpy:CVCUS01Y; evidence ev:002d8f1aca0b, ev:05a8f95c70e3, ev:47781af68765, ev:5effb96be822, ev:6e2b23a74e7a, ev:6f8e59950441, ev:7910cb3a2568, ev:80fb47a20805, ev:86ca6a571cc5, ev:88ba056ba9c6, ev:9c27e046712e, ev:a10da81894f4, ev:af9762d1e29c, ev:b1bbbedb0b19, ev:ba7e47029a65, ev:c0c2a0224a4a, ev:c6dd456acf5c, ev:c885ea450e68, ev:ce66e630bc5b, ev:de9ca0be54a1; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from decimal import Decimal
from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class CustomerRecord2:
    """CustomerRecord2: a view over its bytes (generated from the model's layout)."""
    LENGTH = 500
    _F_CUST_ID = Field("PIC 9(09)", 0, 9)
    CUST_ID_PRECISION = 9
    CUST_ID_SCALE = 0
    _F_CUST_FIRST_NAME = Field("PIC X(25)", 9, 25)
    CUST_FIRST_NAME_LENGTH = 25
    _F_CUST_MIDDLE_NAME = Field("PIC X(25)", 34, 25)
    CUST_MIDDLE_NAME_LENGTH = 25
    _F_CUST_LAST_NAME = Field("PIC X(25)", 59, 25)
    CUST_LAST_NAME_LENGTH = 25
    _F_CUST_ADDR_LINE_1 = Field("PIC X(50)", 84, 50)
    CUST_ADDR_LINE_1_LENGTH = 50
    _F_CUST_ADDR_LINE_2 = Field("PIC X(50)", 134, 50)
    CUST_ADDR_LINE_2_LENGTH = 50
    _F_CUST_ADDR_LINE_3 = Field("PIC X(50)", 184, 50)
    CUST_ADDR_LINE_3_LENGTH = 50
    _F_CUST_ADDR_STATE_CD = Field("PIC X(02)", 234, 2)
    CUST_ADDR_STATE_CD_LENGTH = 2
    _F_CUST_ADDR_COUNTRY_CD = Field("PIC X(03)", 236, 3)
    CUST_ADDR_COUNTRY_CD_LENGTH = 3
    _F_CUST_ADDR_ZIP = Field("PIC X(10)", 239, 10)
    CUST_ADDR_ZIP_LENGTH = 10
    _F_CUST_PHONE_NUM_1 = Field("PIC X(15)", 249, 15)
    CUST_PHONE_NUM_1_LENGTH = 15
    _F_CUST_PHONE_NUM_2 = Field("PIC X(15)", 264, 15)
    CUST_PHONE_NUM_2_LENGTH = 15
    _F_CUST_SSN = Field("PIC 9(09)", 279, 9)
    CUST_SSN_PRECISION = 9
    CUST_SSN_SCALE = 0
    _F_CUST_GOVT_ISSUED_ID = Field("PIC X(20)", 288, 20)
    CUST_GOVT_ISSUED_ID_LENGTH = 20
    _F_CUST_DOB_YYYY_MM_DD = Field("PIC X(10)", 308, 10)
    CUST_DOB_YYYY_MM_DD_LENGTH = 10
    _F_CUST_EFT_ACCOUNT_ID = Field("PIC X(10)", 318, 10)
    CUST_EFT_ACCOUNT_ID_LENGTH = 10
    _F_CUST_PRI_CARD_HOLDER_IND = Field("PIC X(01)", 328, 1)
    CUST_PRI_CARD_HOLDER_IND_LENGTH = 1
    _F_CUST_FICO_CREDIT_SCORE = Field("PIC 9(03)", 329, 3)
    CUST_FICO_CREDIT_SCORE_PRECISION = 3
    CUST_FICO_CREDIT_SCORE_SCALE = 0
    _F_FILLER = Field("PIC X(168)", 332, 168)
    FILLER_LENGTH = 168
    _FIELDS = ('cust_id', 'cust_first_name', 'cust_middle_name', 'cust_last_name', 'cust_addr_line_1', 'cust_addr_line_2', 'cust_addr_line_3', 'cust_addr_state_cd', 'cust_addr_country_cd', 'cust_addr_zip', 'cust_phone_num_1', 'cust_phone_num_2', 'cust_ssn', 'cust_govt_issued_id', 'cust_dob_yyyy_mm_dd', 'cust_eft_account_id', 'cust_pri_card_holder_ind', 'cust_fico_credit_score', 'filler')

    _INIT_ITEMS = (_F_CUST_ID,) + (_F_CUST_FIRST_NAME,) + (_F_CUST_MIDDLE_NAME,) + (_F_CUST_LAST_NAME,) + (_F_CUST_ADDR_LINE_1,) + (_F_CUST_ADDR_LINE_2,) + (_F_CUST_ADDR_LINE_3,) + (_F_CUST_ADDR_STATE_CD,) + (_F_CUST_ADDR_COUNTRY_CD,) + (_F_CUST_ADDR_ZIP,) + (_F_CUST_PHONE_NUM_1,) + (_F_CUST_PHONE_NUM_2,) + (_F_CUST_SSN,) + (_F_CUST_GOVT_ISSUED_ID,) + (_F_CUST_DOB_YYYY_MM_DD,) + (_F_CUST_EFT_ACCOUNT_ID,) + (_F_CUST_PRI_CARD_HOLDER_IND,) + (_F_CUST_FICO_CREDIT_SCORE,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"CustomerRecord2() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> CustomerRecord2:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"CustomerRecord2({self._area.bytes()!r})"

    # CUST-ID: PIC 9(09) (offset 0, 9 bytes)
    @property
    def cust_id(self) -> Decimal:
        return self._F_CUST_ID.number(self._area)
    @cust_id.setter
    def cust_id(self, v) -> None:
        self._F_CUST_ID.set(self._area, v)
    def display_cust_id(self) -> str:
        return self._F_CUST_ID.display(self._area)
    def cust_id_area(self) -> Area:
        return self._F_CUST_ID.area(self._area)
    def initialize_cust_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ID,), replacing)
    # CUST-FIRST-NAME: PIC X(25) (offset 9, 25 bytes)
    @property
    def cust_first_name(self) -> str:
        return self._F_CUST_FIRST_NAME.text(self._area)
    @cust_first_name.setter
    def cust_first_name(self, v) -> None:
        self._F_CUST_FIRST_NAME.set(self._area, v)
    def display_cust_first_name(self) -> str:
        return self._F_CUST_FIRST_NAME.display(self._area)
    def cust_first_name_area(self) -> Area:
        return self._F_CUST_FIRST_NAME.area(self._area)
    def initialize_cust_first_name(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-FIRST-NAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_FIRST_NAME,), replacing)
    # CUST-MIDDLE-NAME: PIC X(25) (offset 34, 25 bytes)
    @property
    def cust_middle_name(self) -> str:
        return self._F_CUST_MIDDLE_NAME.text(self._area)
    @cust_middle_name.setter
    def cust_middle_name(self, v) -> None:
        self._F_CUST_MIDDLE_NAME.set(self._area, v)
    def display_cust_middle_name(self) -> str:
        return self._F_CUST_MIDDLE_NAME.display(self._area)
    def cust_middle_name_area(self) -> Area:
        return self._F_CUST_MIDDLE_NAME.area(self._area)
    def initialize_cust_middle_name(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-MIDDLE-NAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_MIDDLE_NAME,), replacing)
    # CUST-LAST-NAME: PIC X(25) (offset 59, 25 bytes)
    @property
    def cust_last_name(self) -> str:
        return self._F_CUST_LAST_NAME.text(self._area)
    @cust_last_name.setter
    def cust_last_name(self, v) -> None:
        self._F_CUST_LAST_NAME.set(self._area, v)
    def display_cust_last_name(self) -> str:
        return self._F_CUST_LAST_NAME.display(self._area)
    def cust_last_name_area(self) -> Area:
        return self._F_CUST_LAST_NAME.area(self._area)
    def initialize_cust_last_name(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-LAST-NAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_LAST_NAME,), replacing)
    # CUST-ADDR-LINE-1: PIC X(50) (offset 84, 50 bytes)
    @property
    def cust_addr_line_1(self) -> str:
        return self._F_CUST_ADDR_LINE_1.text(self._area)
    @cust_addr_line_1.setter
    def cust_addr_line_1(self, v) -> None:
        self._F_CUST_ADDR_LINE_1.set(self._area, v)
    def display_cust_addr_line_1(self) -> str:
        return self._F_CUST_ADDR_LINE_1.display(self._area)
    def cust_addr_line_1_area(self) -> Area:
        return self._F_CUST_ADDR_LINE_1.area(self._area)
    def initialize_cust_addr_line_1(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-LINE-1 (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_LINE_1,), replacing)
    # CUST-ADDR-LINE-2: PIC X(50) (offset 134, 50 bytes)
    @property
    def cust_addr_line_2(self) -> str:
        return self._F_CUST_ADDR_LINE_2.text(self._area)
    @cust_addr_line_2.setter
    def cust_addr_line_2(self, v) -> None:
        self._F_CUST_ADDR_LINE_2.set(self._area, v)
    def display_cust_addr_line_2(self) -> str:
        return self._F_CUST_ADDR_LINE_2.display(self._area)
    def cust_addr_line_2_area(self) -> Area:
        return self._F_CUST_ADDR_LINE_2.area(self._area)
    def initialize_cust_addr_line_2(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-LINE-2 (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_LINE_2,), replacing)
    # CUST-ADDR-LINE-3: PIC X(50) (offset 184, 50 bytes)
    @property
    def cust_addr_line_3(self) -> str:
        return self._F_CUST_ADDR_LINE_3.text(self._area)
    @cust_addr_line_3.setter
    def cust_addr_line_3(self, v) -> None:
        self._F_CUST_ADDR_LINE_3.set(self._area, v)
    def display_cust_addr_line_3(self) -> str:
        return self._F_CUST_ADDR_LINE_3.display(self._area)
    def cust_addr_line_3_area(self) -> Area:
        return self._F_CUST_ADDR_LINE_3.area(self._area)
    def initialize_cust_addr_line_3(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-LINE-3 (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_LINE_3,), replacing)
    # CUST-ADDR-STATE-CD: PIC X(02) (offset 234, 2 bytes)
    @property
    def cust_addr_state_cd(self) -> str:
        return self._F_CUST_ADDR_STATE_CD.text(self._area)
    @cust_addr_state_cd.setter
    def cust_addr_state_cd(self, v) -> None:
        self._F_CUST_ADDR_STATE_CD.set(self._area, v)
    def display_cust_addr_state_cd(self) -> str:
        return self._F_CUST_ADDR_STATE_CD.display(self._area)
    def cust_addr_state_cd_area(self) -> Area:
        return self._F_CUST_ADDR_STATE_CD.area(self._area)
    def initialize_cust_addr_state_cd(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-STATE-CD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_STATE_CD,), replacing)
    # CUST-ADDR-COUNTRY-CD: PIC X(03) (offset 236, 3 bytes)
    @property
    def cust_addr_country_cd(self) -> str:
        return self._F_CUST_ADDR_COUNTRY_CD.text(self._area)
    @cust_addr_country_cd.setter
    def cust_addr_country_cd(self, v) -> None:
        self._F_CUST_ADDR_COUNTRY_CD.set(self._area, v)
    def display_cust_addr_country_cd(self) -> str:
        return self._F_CUST_ADDR_COUNTRY_CD.display(self._area)
    def cust_addr_country_cd_area(self) -> Area:
        return self._F_CUST_ADDR_COUNTRY_CD.area(self._area)
    def initialize_cust_addr_country_cd(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-COUNTRY-CD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_COUNTRY_CD,), replacing)
    # CUST-ADDR-ZIP: PIC X(10) (offset 239, 10 bytes)
    @property
    def cust_addr_zip(self) -> str:
        return self._F_CUST_ADDR_ZIP.text(self._area)
    @cust_addr_zip.setter
    def cust_addr_zip(self, v) -> None:
        self._F_CUST_ADDR_ZIP.set(self._area, v)
    def display_cust_addr_zip(self) -> str:
        return self._F_CUST_ADDR_ZIP.display(self._area)
    def cust_addr_zip_area(self) -> Area:
        return self._F_CUST_ADDR_ZIP.area(self._area)
    def initialize_cust_addr_zip(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-ADDR-ZIP (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_ADDR_ZIP,), replacing)
    # CUST-PHONE-NUM-1: PIC X(15) (offset 249, 15 bytes)
    @property
    def cust_phone_num_1(self) -> str:
        return self._F_CUST_PHONE_NUM_1.text(self._area)
    @cust_phone_num_1.setter
    def cust_phone_num_1(self, v) -> None:
        self._F_CUST_PHONE_NUM_1.set(self._area, v)
    def display_cust_phone_num_1(self) -> str:
        return self._F_CUST_PHONE_NUM_1.display(self._area)
    def cust_phone_num_1_area(self) -> Area:
        return self._F_CUST_PHONE_NUM_1.area(self._area)
    def initialize_cust_phone_num_1(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-PHONE-NUM-1 (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_PHONE_NUM_1,), replacing)
    # CUST-PHONE-NUM-2: PIC X(15) (offset 264, 15 bytes)
    @property
    def cust_phone_num_2(self) -> str:
        return self._F_CUST_PHONE_NUM_2.text(self._area)
    @cust_phone_num_2.setter
    def cust_phone_num_2(self, v) -> None:
        self._F_CUST_PHONE_NUM_2.set(self._area, v)
    def display_cust_phone_num_2(self) -> str:
        return self._F_CUST_PHONE_NUM_2.display(self._area)
    def cust_phone_num_2_area(self) -> Area:
        return self._F_CUST_PHONE_NUM_2.area(self._area)
    def initialize_cust_phone_num_2(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-PHONE-NUM-2 (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_PHONE_NUM_2,), replacing)
    # CUST-SSN: PIC 9(09) (offset 279, 9 bytes)
    @property
    def cust_ssn(self) -> Decimal:
        return self._F_CUST_SSN.number(self._area)
    @cust_ssn.setter
    def cust_ssn(self, v) -> None:
        self._F_CUST_SSN.set(self._area, v)
    def display_cust_ssn(self) -> str:
        return self._F_CUST_SSN.display(self._area)
    def cust_ssn_area(self) -> Area:
        return self._F_CUST_SSN.area(self._area)
    def initialize_cust_ssn(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-SSN (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_SSN,), replacing)
    # CUST-GOVT-ISSUED-ID: PIC X(20) (offset 288, 20 bytes)
    @property
    def cust_govt_issued_id(self) -> str:
        return self._F_CUST_GOVT_ISSUED_ID.text(self._area)
    @cust_govt_issued_id.setter
    def cust_govt_issued_id(self, v) -> None:
        self._F_CUST_GOVT_ISSUED_ID.set(self._area, v)
    def display_cust_govt_issued_id(self) -> str:
        return self._F_CUST_GOVT_ISSUED_ID.display(self._area)
    def cust_govt_issued_id_area(self) -> Area:
        return self._F_CUST_GOVT_ISSUED_ID.area(self._area)
    def initialize_cust_govt_issued_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-GOVT-ISSUED-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_GOVT_ISSUED_ID,), replacing)
    # CUST-DOB-YYYY-MM-DD: PIC X(10) (offset 308, 10 bytes)
    @property
    def cust_dob_yyyy_mm_dd(self) -> str:
        return self._F_CUST_DOB_YYYY_MM_DD.text(self._area)
    @cust_dob_yyyy_mm_dd.setter
    def cust_dob_yyyy_mm_dd(self, v) -> None:
        self._F_CUST_DOB_YYYY_MM_DD.set(self._area, v)
    def display_cust_dob_yyyy_mm_dd(self) -> str:
        return self._F_CUST_DOB_YYYY_MM_DD.display(self._area)
    def cust_dob_yyyy_mm_dd_area(self) -> Area:
        return self._F_CUST_DOB_YYYY_MM_DD.area(self._area)
    def initialize_cust_dob_yyyy_mm_dd(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-DOB-YYYY-MM-DD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_DOB_YYYY_MM_DD,), replacing)
    # CUST-EFT-ACCOUNT-ID: PIC X(10) (offset 318, 10 bytes)
    @property
    def cust_eft_account_id(self) -> str:
        return self._F_CUST_EFT_ACCOUNT_ID.text(self._area)
    @cust_eft_account_id.setter
    def cust_eft_account_id(self, v) -> None:
        self._F_CUST_EFT_ACCOUNT_ID.set(self._area, v)
    def display_cust_eft_account_id(self) -> str:
        return self._F_CUST_EFT_ACCOUNT_ID.display(self._area)
    def cust_eft_account_id_area(self) -> Area:
        return self._F_CUST_EFT_ACCOUNT_ID.area(self._area)
    def initialize_cust_eft_account_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-EFT-ACCOUNT-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_EFT_ACCOUNT_ID,), replacing)
    # CUST-PRI-CARD-HOLDER-IND: PIC X(01) (offset 328, 1 bytes)
    @property
    def cust_pri_card_holder_ind(self) -> str:
        return self._F_CUST_PRI_CARD_HOLDER_IND.text(self._area)
    @cust_pri_card_holder_ind.setter
    def cust_pri_card_holder_ind(self, v) -> None:
        self._F_CUST_PRI_CARD_HOLDER_IND.set(self._area, v)
    def display_cust_pri_card_holder_ind(self) -> str:
        return self._F_CUST_PRI_CARD_HOLDER_IND.display(self._area)
    def cust_pri_card_holder_ind_area(self) -> Area:
        return self._F_CUST_PRI_CARD_HOLDER_IND.area(self._area)
    def initialize_cust_pri_card_holder_ind(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-PRI-CARD-HOLDER-IND (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_PRI_CARD_HOLDER_IND,), replacing)
    # CUST-FICO-CREDIT-SCORE: PIC 9(03) (offset 329, 3 bytes)
    @property
    def cust_fico_credit_score(self) -> Decimal:
        return self._F_CUST_FICO_CREDIT_SCORE.number(self._area)
    @cust_fico_credit_score.setter
    def cust_fico_credit_score(self, v) -> None:
        self._F_CUST_FICO_CREDIT_SCORE.set(self._area, v)
    def display_cust_fico_credit_score(self) -> str:
        return self._F_CUST_FICO_CREDIT_SCORE.display(self._area)
    def cust_fico_credit_score_area(self) -> Area:
        return self._F_CUST_FICO_CREDIT_SCORE.area(self._area)
    def initialize_cust_fico_credit_score(self, replacing: dict | None = None) -> None:
        """INITIALIZE CUST-FICO-CREDIT-SCORE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_CUST_FICO_CREDIT_SCORE,), replacing)
    # FILLER: PIC X(168) (offset 332, 168 bytes)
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
