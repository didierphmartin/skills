# convert-to-python: generated from cpy:CSUSR01Y; evidence ev:19f0ccc4bd7d, ev:2214867df46d, ev:694f8b2a219e, ev:72620a485ad0, ev:7b427e014e34, ev:cda2bfad2c22, ev:e950f35e719e; model d0d6a2d847a2@e7ac2456bb01
from __future__ import annotations

from ..runtime.cobol import Area, Field, Table
from ..runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class SecUserData:
    """SecUserData: a view over its bytes (generated from the model's layout)."""
    LENGTH = 80
    _F_SEC_USR_ID = Field("PIC X(08)", 0, 8)
    SEC_USR_ID_LENGTH = 8
    _F_SEC_USR_FNAME = Field("PIC X(20)", 8, 20)
    SEC_USR_FNAME_LENGTH = 20
    _F_SEC_USR_LNAME = Field("PIC X(20)", 28, 20)
    SEC_USR_LNAME_LENGTH = 20
    _F_SEC_USR_PWD = Field("PIC X(08)", 48, 8)
    SEC_USR_PWD_LENGTH = 8
    _F_SEC_USR_TYPE = Field("PIC X(01)", 56, 1)
    SEC_USR_TYPE_LENGTH = 1
    _F_SEC_USR_FILLER = Field("PIC X(23)", 57, 23)
    SEC_USR_FILLER_LENGTH = 23
    _FIELDS = ('sec_usr_id', 'sec_usr_fname', 'sec_usr_lname', 'sec_usr_pwd', 'sec_usr_type', 'sec_usr_filler')

    _INIT_ITEMS = (_F_SEC_USR_ID,) + (_F_SEC_USR_FNAME,) + (_F_SEC_USR_LNAME,) + (_F_SEC_USR_PWD,) + (_F_SEC_USR_TYPE,) + (_F_SEC_USR_FILLER,)

    def __init__(self, area: Area | None = None, **values: object) -> None:
        self._area = Area.of(self.LENGTH) if area is None else area
        if area is None:
            self._init()
        for k, v in values.items():
            if k not in self._FIELDS:
                raise TypeError(f"SecUserData() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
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
    def copy(self) -> SecUserData:
        return type(self)(Area.wrap(self._area.bytes()))
    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.to_bytes() == self.to_bytes()
    def __repr__(self) -> str:
        return f"SecUserData({self._area.bytes()!r})"

    # SEC-USR-ID: PIC X(08) (offset 0, 8 bytes)
    @property
    def sec_usr_id(self) -> str:
        return self._F_SEC_USR_ID.text(self._area)
    @sec_usr_id.setter
    def sec_usr_id(self, v) -> None:
        self._F_SEC_USR_ID.set(self._area, v)
    def display_sec_usr_id(self) -> str:
        return self._F_SEC_USR_ID.display(self._area)
    def sec_usr_id_area(self) -> Area:
        return self._F_SEC_USR_ID.area(self._area)
    def initialize_sec_usr_id(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-ID (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_ID,), replacing)
    # SEC-USR-FNAME: PIC X(20) (offset 8, 20 bytes)
    @property
    def sec_usr_fname(self) -> str:
        return self._F_SEC_USR_FNAME.text(self._area)
    @sec_usr_fname.setter
    def sec_usr_fname(self, v) -> None:
        self._F_SEC_USR_FNAME.set(self._area, v)
    def display_sec_usr_fname(self) -> str:
        return self._F_SEC_USR_FNAME.display(self._area)
    def sec_usr_fname_area(self) -> Area:
        return self._F_SEC_USR_FNAME.area(self._area)
    def initialize_sec_usr_fname(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-FNAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_FNAME,), replacing)
    # SEC-USR-LNAME: PIC X(20) (offset 28, 20 bytes)
    @property
    def sec_usr_lname(self) -> str:
        return self._F_SEC_USR_LNAME.text(self._area)
    @sec_usr_lname.setter
    def sec_usr_lname(self, v) -> None:
        self._F_SEC_USR_LNAME.set(self._area, v)
    def display_sec_usr_lname(self) -> str:
        return self._F_SEC_USR_LNAME.display(self._area)
    def sec_usr_lname_area(self) -> Area:
        return self._F_SEC_USR_LNAME.area(self._area)
    def initialize_sec_usr_lname(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-LNAME (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_LNAME,), replacing)
    # SEC-USR-PWD: PIC X(08) (offset 48, 8 bytes)
    @property
    def sec_usr_pwd(self) -> str:
        return self._F_SEC_USR_PWD.text(self._area)
    @sec_usr_pwd.setter
    def sec_usr_pwd(self, v) -> None:
        self._F_SEC_USR_PWD.set(self._area, v)
    def display_sec_usr_pwd(self) -> str:
        return self._F_SEC_USR_PWD.display(self._area)
    def sec_usr_pwd_area(self) -> Area:
        return self._F_SEC_USR_PWD.area(self._area)
    def initialize_sec_usr_pwd(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-PWD (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_PWD,), replacing)
    # SEC-USR-TYPE: PIC X(01) (offset 56, 1 bytes)
    @property
    def sec_usr_type(self) -> str:
        return self._F_SEC_USR_TYPE.text(self._area)
    @sec_usr_type.setter
    def sec_usr_type(self, v) -> None:
        self._F_SEC_USR_TYPE.set(self._area, v)
    def display_sec_usr_type(self) -> str:
        return self._F_SEC_USR_TYPE.display(self._area)
    def sec_usr_type_area(self) -> Area:
        return self._F_SEC_USR_TYPE.area(self._area)
    def initialize_sec_usr_type(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-TYPE (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_TYPE,), replacing)
    # SEC-USR-FILLER: PIC X(23) (offset 57, 23 bytes)
    @property
    def sec_usr_filler(self) -> str:
        return self._F_SEC_USR_FILLER.text(self._area)
    @sec_usr_filler.setter
    def sec_usr_filler(self, v) -> None:
        self._F_SEC_USR_FILLER.set(self._area, v)
    def display_sec_usr_filler(self) -> str:
        return self._F_SEC_USR_FILLER.display(self._area)
    def sec_usr_filler_area(self) -> Area:
        return self._F_SEC_USR_FILLER.area(self._area)
    def initialize_sec_usr_filler(self, replacing: dict | None = None) -> None:
        """INITIALIZE SEC-USR-FILLER (runtime initialize, IBM's rules)."""
        _initialize(self._area, (self._F_SEC_USR_FILLER,), replacing)
