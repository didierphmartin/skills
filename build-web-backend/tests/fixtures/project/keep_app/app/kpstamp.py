"""KPSTAMP (fictional): reads TS queue KPQUEUE (its number of items), ASSIGNs APPLID, adds 1 to the account's
balance, sends both on its map and XCTLs to KPLOG with its COMMAREA."""
from __future__ import annotations

from keep_app.app.kpstamp_storage import KpstampStorage
from keep_app.runtime.cobol import Field, dfh
from keep_app.runtime.cobol.cics import EIB
from keep_app.screen_layouts import LAYOUTS

MAP = {f.name: f for f in LAYOUTS[("KPMAP2", "KPSET")].fields}
COUNT = Field("PIC S9(4) COMP", 0, 2)


class Kpstamp:
    def __init__(self, cics, accts) -> None:
        self.ws = KpstampStorage()
        self.cics = cics
        self.accts = accts

    def _put(self, name: str, text: str) -> None:
        f = MAP[name]
        self.ws.map.slice(f.out_at, f.length).set_bytes(text.encode("latin-1")[:f.length].ljust(f.length, b" "))

    def run(self) -> None:
        c, ca, rec = self.cics, self.ws.kp_comm, self.ws.acct_rec
        calen = EIB["EIBCALEN"].int_value(c.eib)
        ca.area().move_from(c.commarea.slice(0, calen))
        c.readq_ts(into=self.ws.item, queue="KPQUEUE", item=1, numitems=(self.ws.count, "PIC S9(4) COMP"),
                   resp=self.ws.resp)
        n = int(COUNT.number(self.ws.count)) if self.ws.ws_resp == dfh.RESP["NORMAL"] else 0
        c.assign(applid=self.ws.applid)
        c.read(self.accts, into=rec.area(), ridfld=ca.kp_id_area(), update=True, resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["NORMAL"]:
            rec.acct_bal = rec.acct_bal + 1
            c.rewrite(self.accts, from_=rec.area(), resp=self.ws.resp)
        self._put("APPL", self.ws.applid.string())
        self._put("CNT", f"{n:04d}")
        self._put("MSG", "Stamped")
        c.send_map("KPMAP2", "KPSET", from_=self.ws.map, erase=True)
        c.xctl("KPLOG", commarea=ca.area())
