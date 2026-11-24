"""KPACCT (fictional): ENTER shows an account and keeps what it showed in its COMMAREA (KP-KEPT); PF5 reads it for
update, refuses when it is no longer what was shown, rewrites the name and writes the audit store (ABEND as the
name abends KPAB after both writes; REFUSE writes TS queues KPQUEUE and KPNOTE, then reaches a command the
translation refuses); PF6 queues the account id in TS queue KPQUEUE and returns TRANSID(KP02); PF7 renames the
account SYNCED, takes a SYNCPOINT, sets its balance to 99 and abends KPSY."""
from __future__ import annotations

from keep_app.app.kpacct_storage import KpacctStorage
from keep_app.runtime.cobol import dfh
from keep_app.runtime.cobol.cics import EIB
from keep_app.screen_layouts import LAYOUTS

MAP = {f.name: f for f in LAYOUTS[("KPMAP", "KPSET")].fields}


class Kpacct:
    def __init__(self, cics, accts, audit) -> None:
        self.ws = KpacctStorage()
        self.cics = cics
        self.accts = accts
        self.audit = audit

    def _get(self, name: str) -> str:
        f = MAP[name]
        return self.ws.map.slice(f.data_at, f.length).string()

    def _put(self, name: str, text: str) -> None:
        f = MAP[name]
        self.ws.map.slice(f.out_at, f.length).set_bytes(text.encode("latin-1")[:f.length].ljust(f.length, b" "))

    def run(self) -> None:
        c, ca = self.cics, self.ws.kp_comm
        calen = EIB["EIBCALEN"].int_value(c.eib)
        if calen:
            ca.area().move_from(c.commarea.slice(0, calen))
        if calen == 0 or ca.kp_ctx == 0:
            ca.kp_ctx = 1
            self._send()
        aid = EIB["EIBAID"].text(c.eib)
        c.receive_map("KPMAP", "KPSET", into=self.ws.map, resp=self.ws.resp)
        acct = self._get("ACCTID").replace("\0", " ")
        ca.kp_id = acct
        if aid == dfh.ENTER:
            self.show()
        elif aid == dfh.PF5:
            self.save()
        elif aid == dfh.PF7:
            self.sync()
        elif aid == dfh.PF6:
            c.writeq_ts(from_=ca.kp_id_area(), queue="KPQUEUE")
            c.return_(transid="KP02", commarea=ca.area())
        else:
            self._put("MSG", "Invalid key")
        self._send()

    def _send(self) -> None:
        self.cics.send_map("KPMAP", "KPSET", from_=self.ws.map, erase=True)
        self.cics.return_(transid="KP01", commarea=self.ws.kp_comm.area())

    def _shown(self) -> bytes:
        return self.ws.acct_rec.area().bytes()[4:19]

    def show(self) -> None:
        c, rec = self.cics, self.ws.acct_rec
        c.read(self.accts, into=rec.area(), ridfld=self.ws.kp_comm.kp_id_area(), resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["NOTFND"]:
            self._put("MSG", "Account not found")
            return
        self._put("NAME", rec.acct_name)
        self._put("BAL", rec.acct_bal_area().string())
        self.ws.kp_comm.kp_kept_area().set_bytes(self._shown())
        self._put("MSG", "Press PF5 to save")

    def save(self) -> None:
        c, rec, ca = self.cics, self.ws.acct_rec, self.ws.kp_comm
        c.read(self.accts, into=rec.area(), ridfld=ca.kp_id_area(), update=True, resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["NOTFND"]:
            self._put("MSG", "Account not found")
            return
        if self._shown() != ca.kp_kept_area().bytes():
            self._put("MSG", "Record changed by someone else")
            return
        name = self._get("NAME").replace("\0", " ")
        if not name.strip():
            self._put("MSG", "Name can not be empty")
            return
        rec.acct_name = name
        c.rewrite(self.accts, from_=rec.area(), resp=self.ws.resp)
        aud = self.ws.aud_rec
        aud.aud_id = ca.kp_id
        aud.aud_text = "UPDATED " + name.strip()
        c.write(self.audit, from_=aud.area(), ridfld=aud.aud_id_area(), resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["DUPREC"]:
            c.read(self.audit, into=aud.area(), ridfld=aud.aud_id_area(), update=True, resp=self.ws.resp)
            aud.aud_text = "UPDATED " + name.strip()
            c.rewrite(self.audit, from_=aud.area(), resp=self.ws.resp)
        if name.strip() == "ABEND":
            c.abend("KPAB")
        if name.strip() == "REFUSE":
            c.writeq_ts(from_=ca.kp_id_area(), queue="KPQUEUE")
            c.writeq_ts(from_=ca.kp_id_area(), queue="KPNOTE")
            c.refuse("EXEC CICS DUMP TRANSACTION END-EXEC", 1, "a command the translation does not run",
                     program="KPACCT")
        ca.kp_kept_area().set_bytes(self._shown())
        self._put("MSG", f"Account {ca.kp_id.strip()} updated")

    def sync(self) -> None:
        c, rec, ca = self.cics, self.ws.acct_rec, self.ws.kp_comm
        c.read(self.accts, into=rec.area(), ridfld=ca.kp_id_area(), update=True, resp=self.ws.resp)
        rec.acct_name = "SYNCED"
        c.rewrite(self.accts, from_=rec.area(), resp=self.ws.resp)
        c.syncpoint()
        c.read(self.accts, into=rec.area(), ridfld=ca.kp_id_area(), update=True, resp=self.ws.resp)
        rec.acct_bal = 99
        c.rewrite(self.accts, from_=rec.area(), resp=self.ws.resp)
        c.abend("KPSY")
