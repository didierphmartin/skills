# convert-to-python: items item:prog:ORDLIST; units prog:ORDLIST; evidence ev:19a33139f8cd, ev:23c4096aa0c9, ev:258cc1bd759c, ev:695baba6d523, ev:7fe3c8b85c06, ev:91d5b71a7975, ev:98164a4311f5, ev:9e7d9be5143a, ev:a594f7d046d5, ev:eb3d002d1122, ev:ed495a072c54; model 96befa1d721e@9f9a9b970f53
from __future__ import annotations

from decimal import Decimal
from converted_96befa1d721e.support import decimals, fixed_text
from converted_96befa1d721e.support.blocker_error import BlockerError
from converted_96befa1d721e.support.commit import Commit
from converted_96befa1d721e.support.keyed_store import KeyedStore, Resp, StoreResult
from converted_96befa1d721e.support.ref import Ref
from converted_96befa1d721e.runtime.cobol.cics import Cics
from converted_96befa1d721e.app.ordlist_storage import OrdlistStorage
from converted_96befa1d721e.runtime.cobol import arith, dfh
from converted_96befa1d721e.runtime.cobol.pic import Pic


class Ordlist:
    """Converted unit prog:ORDLIST (cobol.program), assembled from item:prog:ORDLIST, part 1 first."""

    def __init__(self, cics: Cics, orders: KeyedStore) -> None:
        self.ws = OrdlistStorage()  # the unit's data (one instance per run)
        self.cics = cics
        self.orders = orders

    # ---- part 1/1: item:prog:ORDLIST (prog:ORDLIST#MAIN-PARA)
    def run(self) -> None:
        self.main_para()


    def main_para(self) -> None:
        self.ws.ord_comm.area().move_from(self.cics.commarea)
        self.cics.startbr(self.orders, ridfld=self.ws.ws_key_area(), gteq=True, resp=self.ws.ws_resp_area())
        if self.ws.ws_resp != dfh.RESP["NORMAL"]:
            self.cics.refuse("exec cics dump transaction dumpcode('ORDL') end-exec", 26, "diagnostics: the backend's logging decides", program="ORDLIST")
            self.cics.return_()
        while self.ws.ws_resp == dfh.RESP["NORMAL"]:
            self.cics.readnext(self.orders, into=self.ws.ord_rec.area(), ridfld=self.ws.ws_key_area(), resp=self.ws.ws_resp_area())
            if self.ws.ws_resp == dfh.RESP["NORMAL"]:
                self._count_one()
        self.cics.endbr(self.orders)
        self.ws.ws_log.ws_log_count = self.ws.ws_count
        self.cics.writeq_td("OLOG", from_=self.ws.ws_log.area(), length=17)
        self.cics.xctl("ORDMENU", commarea=self.ws.ord_comm.area(), length=20)


    def _count_one(self) -> None:
        """ADD 1 TO WS-COUNT (no ROUNDED, no ON SIZE ERROR): the result truncated, high-order digits dropped."""
        arith.store(self.ws.ws_count_area(), Pic.of("PIC S9(4) COMP"), self.ws.ws_count + 1)
