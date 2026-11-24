"""GTSIGN (fictional): the sign-on. ENTER reads the user by the typed id and compares the typed password with the
stored one; a match fills GT-COMM (the user and the role) and XCTLs to GTUSER; otherwise it writes the attempt to
the log store (GL-TEXT REFUSED, a rewrite when the id already has one), sends its map again with its message and
returns TRANSID(GT00): a normal end on its own screen."""
from __future__ import annotations

from gate_app.app.gtsign_storage import GtsignStorage
from gate_app.runtime.cobol import dfh
from gate_app.runtime.cobol.cics import EIB
from gate_app.screen_layouts import LAYOUTS

MAP = {f.name: f for f in LAYOUTS[("GTSIGNM", "GTSET")].fields}


class Gtsign:
    def __init__(self, cics, users, log) -> None:
        self.ws = GtsignStorage()
        self.cics = cics
        self.users = users
        self.log = log

    def _get(self, name: str) -> str:
        f = MAP[name]
        return self.ws.map.slice(f.data_at, f.length).string().replace("\0", " ")

    def _put(self, name: str, text: str) -> None:
        f = MAP[name]
        self.ws.map.slice(f.out_at, f.length).set_bytes(text.encode("latin-1")[:f.length].ljust(f.length, b" "))

    def run(self) -> None:
        c, ca, user = self.cics, self.ws.gt_comm, self.ws.gt_user
        calen = EIB["EIBCALEN"].int_value(c.eib)
        if calen:
            ca.area().move_from(c.commarea.slice(0, calen))
        aid = EIB["EIBAID"].text(c.eib)
        c.receive_map("GTSIGNM", "GTSET", into=self.ws.map, resp=self.ws.resp)
        if aid != dfh.ENTER:
            self._put("GTMSG", "Invalid key")
            return self._send()
        typed = self._get("USERID")
        user.gu_id = typed
        c.read(self.users, into=user.area(), ridfld=user.gu_id_area(), resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["NORMAL"] and user.gu_pwd == self._get("PASSWD"):
            ca.gc_user = user.gu_id
            ca.gc_role = user.gu_role
            c.xctl("GTUSER", commarea=ca.area())
        log = self.ws.gt_log
        log.gl_id = typed
        log.gl_text = "REFUSED"
        c.write(self.log, from_=log.area(), ridfld=log.gl_id_area(), resp=self.ws.resp)
        if self.ws.ws_resp == dfh.RESP["DUPREC"]:
            c.read(self.log, into=log.area(), ridfld=log.gl_id_area(), update=True, resp=self.ws.resp)
            log.gl_text = "REFUSED AGAIN"
            c.rewrite(self.log, from_=log.area(), resp=self.ws.resp)
        self._put("GTMSG", "Wrong user or password")
        self._send()

    def _send(self) -> None:
        self.cics.send_map("GTSIGNM", "GTSET", from_=self.ws.map, erase=True)
        self.cics.return_(transid="GT00", commarea=self.ws.gt_comm.area())
