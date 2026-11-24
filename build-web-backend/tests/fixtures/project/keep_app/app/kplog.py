"""KPLOG (fictional, no screen): writes 'STAMPED' to the audit store for the account, or abends KPLG when the
account's name is CHAINABEND; then RETURN."""
from __future__ import annotations

from keep_app.app.kplog_storage import KplogStorage
from keep_app.runtime.cobol import dfh
from keep_app.runtime.cobol.cics import EIB


class Kplog:
    def __init__(self, cics, accts, audit) -> None:
        self.ws = KplogStorage()
        self.cics = cics
        self.accts = accts
        self.audit = audit

    def run(self) -> None:
        c, ca, rec, aud = self.cics, self.ws.kp_comm, self.ws.acct_rec, self.ws.aud_rec
        calen = EIB["EIBCALEN"].int_value(c.eib)
        ca.area().move_from(c.commarea.slice(0, calen))
        c.read(self.accts, into=rec.area(), ridfld=ca.kp_id_area(), resp=self.ws.resp)
        if rec.acct_name.strip() == "CHAINABEND":
            c.abend("KPLG")
        aud.aud_id = ca.kp_id
        aud.aud_text = "STAMPED"
        c.write(self.audit, from_=aud.area(), ridfld=aud.aud_id_area(), resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["DUPREC"]:
            c.read(self.audit, into=aud.area(), ridfld=aud.aud_id_area(), update=True, resp=self.ws.resp)
            aud.aud_text = "STAMPED"
            c.rewrite(self.audit, from_=aud.area(), resp=self.ws.resp)
        c.return_()
