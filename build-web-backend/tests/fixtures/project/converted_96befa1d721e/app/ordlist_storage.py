# convert-to-python: generated from prog:ORDLIST; evidence ev:0190aa619a84, ev:0ab9dd945593, ev:1446f4fee063, ev:645aac40745e, ev:7d1d54ecbe0e, ev:83abbe23debb, ev:9e295b546276, ev:c5d398730152, ev:ec1496f389d8; model 96befa1d721e@9f9a9b970f53
from __future__ import annotations

from converted_96befa1d721e.types.ord_comm import OrdComm
from converted_96befa1d721e.types.ord_rec import OrdRec
from decimal import Decimal
from converted_96befa1d721e.runtime.cobol import Area, Field, Table
from converted_96befa1d721e.runtime.cobol.initialize import Refused as _Refused, check as _check, initialize as _initialize, occurrences as _occurs


class OrdlistStorage:
    """OrdlistStorage: the unit's storage, as views over its bytes (generated)."""
    _F_WS_KEY = Field("PIC X(8)", 0, 8)
    WS_KEY_LENGTH = 8
    _F_WS_RESP = Field("PIC S9(8) COMP", 0, 4)
    _F_WS_COUNT = Field("PIC S9(4) COMP", 0, 2)
    _F_DFHCOMMAREA = Field("PIC X(20)", 0, 20)
    DFHCOMMAREA_LENGTH = 20

    class WsLog:
        """WsLog: a view over its bytes (generated from the model's layout)."""
        LENGTH = 17
        _F_WS_LOG_TEXT = Field("PIC X(13)", 0, 13)
        WS_LOG_TEXT_LENGTH = 13
        _F_WS_LOG_COUNT = Field("PIC 9(4)", 13, 4)
        WS_LOG_COUNT_PRECISION = 4
        WS_LOG_COUNT_SCALE = 0
        _FIELDS = ('ws_log_text', 'ws_log_count')

        _INIT_ITEMS = (_F_WS_LOG_TEXT,) + (_F_WS_LOG_COUNT,)

        def __init__(self, area: Area | None = None, **values: object) -> None:
            self._area = Area.of(self.LENGTH) if area is None else area
            if area is None:
                self._init()
            for k, v in values.items():
                if k not in self._FIELDS:
                    raise TypeError(f"WsLog() has no field {k!r}; fields: {', '.join(self._FIELDS)}")
                setattr(self, k, v)

        def _init(self) -> None:
            """The initial values, as the model states them."""
            self._F_WS_LOG_TEXT.set(self._area, "ORDERS LISTED")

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
        def copy(self) -> WsLog:
            return type(self)(Area.wrap(self._area.bytes()))
        def __eq__(self, other: object) -> bool:
            return type(other) is type(self) and other.to_bytes() == self.to_bytes()
        def __repr__(self) -> str:
            return f"WsLog({self._area.bytes()!r})"

        # WS-LOG-TEXT: PIC X(13) (offset 0, 13 bytes)
        @property
        def ws_log_text(self) -> str:
            return self._F_WS_LOG_TEXT.text(self._area)
        @ws_log_text.setter
        def ws_log_text(self, v) -> None:
            self._F_WS_LOG_TEXT.set(self._area, v)
        def display_ws_log_text(self) -> str:
            return self._F_WS_LOG_TEXT.display(self._area)
        def ws_log_text_area(self) -> Area:
            return self._F_WS_LOG_TEXT.area(self._area)
        def initialize_ws_log_text(self, replacing: dict | None = None) -> None:
            """INITIALIZE WS-LOG-TEXT (runtime initialize, IBM's rules)."""
            _initialize(self._area, (self._F_WS_LOG_TEXT,), replacing)
        # WS-LOG-COUNT: PIC 9(4) (offset 13, 4 bytes)
        @property
        def ws_log_count(self) -> Decimal:
            return self._F_WS_LOG_COUNT.number(self._area)
        @ws_log_count.setter
        def ws_log_count(self, v) -> None:
            self._F_WS_LOG_COUNT.set(self._area, v)
        def display_ws_log_count(self) -> str:
            return self._F_WS_LOG_COUNT.display(self._area)
        def ws_log_count_area(self) -> Area:
            return self._F_WS_LOG_COUNT.area(self._area)
        def initialize_ws_log_count(self, replacing: dict | None = None) -> None:
            """INITIALIZE WS-LOG-COUNT (runtime initialize, IBM's rules)."""
            _initialize(self._area, (self._F_WS_LOG_COUNT,), replacing)

    def __init__(self) -> None:
        """New storage: X'00' bytes, then the initial values."""
        self._ws_key_bytes = Area.of(8)
        self._ws_resp_bytes = Area.of(4)
        self._ws_count_bytes = Area.of(2)
        self._ws_log_bytes = Area.of(17)
        self._dfhcommarea_bytes = Area.of(20)
        self._F_WS_KEY.area(self._ws_key_bytes).fill(0x00)
        self._F_WS_COUNT.set(self._ws_count_bytes, Decimal("0"))
        OrdlistStorage.WsLog(self._ws_log_bytes.slice(0, 17))._init()
        self._ord_rec = OrdRec()
        self._ord_comm = OrdComm()
        pass

    # WS-KEY: PIC X(8) (offset 0, 8 bytes)
    @property
    def ws_key(self) -> str:
        return self._F_WS_KEY.text(self._ws_key_bytes)
    @ws_key.setter
    def ws_key(self, v) -> None:
        self._F_WS_KEY.set(self._ws_key_bytes, v)
    def display_ws_key(self) -> str:
        return self._F_WS_KEY.display(self._ws_key_bytes)
    def ws_key_area(self) -> Area:
        return self._F_WS_KEY.area(self._ws_key_bytes)
    def initialize_ws_key(self, replacing: dict | None = None) -> None:
        """INITIALIZE WS-KEY (runtime initialize, IBM's rules)."""
        _initialize(self._ws_key_bytes, (self._F_WS_KEY,), replacing)
    # WS-RESP: PIC S9(8) COMP (offset 0, 4 bytes)
    @property
    def ws_resp(self) -> int:
        return self._F_WS_RESP.int_value(self._ws_resp_bytes)
    @ws_resp.setter
    def ws_resp(self, v) -> None:
        self._F_WS_RESP.set(self._ws_resp_bytes, v)
    def display_ws_resp(self) -> str:
        return self._F_WS_RESP.display(self._ws_resp_bytes)
    def ws_resp_area(self) -> Area:
        return self._F_WS_RESP.area(self._ws_resp_bytes)
    def initialize_ws_resp(self, replacing: dict | None = None) -> None:
        """INITIALIZE WS-RESP (runtime initialize, IBM's rules)."""
        _initialize(self._ws_resp_bytes, (self._F_WS_RESP,), replacing)
    # WS-COUNT: PIC S9(4) COMP (offset 0, 2 bytes)
    @property
    def ws_count(self) -> int:
        return self._F_WS_COUNT.int_value(self._ws_count_bytes)
    @ws_count.setter
    def ws_count(self, v) -> None:
        self._F_WS_COUNT.set(self._ws_count_bytes, v)
    def display_ws_count(self) -> str:
        return self._F_WS_COUNT.display(self._ws_count_bytes)
    def ws_count_area(self) -> Area:
        return self._F_WS_COUNT.area(self._ws_count_bytes)
    def initialize_ws_count(self, replacing: dict | None = None) -> None:
        """INITIALIZE WS-COUNT (runtime initialize, IBM's rules)."""
        _initialize(self._ws_count_bytes, (self._F_WS_COUNT,), replacing)
    # WS-LOG (offset 0, 17 bytes)
    @property
    def ws_log(self) -> OrdlistStorage.WsLog:
        return OrdlistStorage.WsLog(self._ws_log_bytes.slice(0, 17))
    @ws_log.setter
    def ws_log(self, x) -> None:
        self._ws_log_bytes.slice(0, 17).move_from(x.area())
    # ORD-REC: COPY ORDREC
    @property
    def ord_rec(self) -> OrdRec:
        return self._ord_rec
    @ord_rec.setter
    def ord_rec(self, x) -> None:
        self._ord_rec.area().move_from(x.area())
    # ORD-COMM: COPY ORDCOMM
    @property
    def ord_comm(self) -> OrdComm:
        return self._ord_comm
    @ord_comm.setter
    def ord_comm(self, x) -> None:
        self._ord_comm.area().move_from(x.area())
    # DFHCOMMAREA: PIC X(20) (offset 0, 20 bytes)
    @property
    def dfhcommarea(self) -> str:
        return self._F_DFHCOMMAREA.text(self._dfhcommarea_bytes)
    @dfhcommarea.setter
    def dfhcommarea(self, v) -> None:
        self._F_DFHCOMMAREA.set(self._dfhcommarea_bytes, v)
    def display_dfhcommarea(self) -> str:
        return self._F_DFHCOMMAREA.display(self._dfhcommarea_bytes)
    def dfhcommarea_area(self) -> Area:
        return self._F_DFHCOMMAREA.area(self._dfhcommarea_bytes)
    def initialize_dfhcommarea(self, replacing: dict | None = None) -> None:
        """INITIALIZE DFHCOMMAREA (runtime initialize, IBM's rules)."""
        _initialize(self._dfhcommarea_bytes, (self._F_DFHCOMMAREA,), replacing)
