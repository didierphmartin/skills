"""GTUSER (fictional): the signed-on user's screen. ENTER shows the user GT-COMM names (its limit, its note as
stored, the role GT-COMM holds); PF5 checks the typed limit itself (required, digits only: its own messages, which
echo what it received) and saves the limit and the note, echoing the limit as typed."""
from __future__ import annotations

from gate_app.app.gtuser_storage import GtuserStorage
from gate_app.runtime.cobol import dfh
from gate_app.runtime.cobol.cics import EIB
from gate_app.screen_layouts import LAYOUTS

MAP = {f.name: f for f in LAYOUTS[("GTUSERM", "GTSET")].fields}


class Gtuser:
    def __init__(self, cics, users) -> None:
        self.ws = GtuserStorage()
        self.cics = cics
        self.users = users

    def _raw(self, name: str) -> bytes:
        f = MAP[name]
        return self.ws.map.slice(f.data_at, f.length).bytes()

    def _put(self, name: str, data) -> None:
        f = MAP[name]
        raw = data if isinstance(data, bytes) else data.encode("latin-1")
        self.ws.map.slice(f.out_at, f.length).set_bytes(raw[:f.length].ljust(f.length, b" "))

    def run(self) -> None:
        c, ca = self.cics, self.ws.gt_comm
        calen = EIB["EIBCALEN"].int_value(c.eib)
        if calen:
            ca.area().move_from(c.commarea.slice(0, calen))
        aid = EIB["EIBAID"].text(c.eib)
        c.receive_map("GTUSERM", "GTSET", into=self.ws.map, resp=self.ws.resp)
        if aid == dfh.PF5:
            self.save()
        else:
            self.show()
        self.cics.send_map("GTUSERM", "GTSET", from_=self.ws.map, erase=True)
        self.cics.return_(transid="GT01", commarea=ca.area())

    def show(self) -> None:
        c, ca, user = self.cics, self.ws.gt_comm, self.ws.gt_user
        user.gu_id = ca.gc_user
        c.read(self.users, into=user.area(), ridfld=user.gu_id_area(), resp=self.ws.resp)
        self._put("GTROLE", ca.gc_role_area().bytes())
        if self.ws.ws_resp != dfh.RESP["NORMAL"]:
            self._put("GTMSG", "No such user")
            return
        self._put("GTLIMIT", user.gu_limit_area().bytes())
        self._put("GTNOTE", user.gu_note_area().bytes())
        self._put("GTMSG", "Hello " + ca.gc_user.strip())

    def save(self) -> None:
        c, ca, user = self.cics, self.ws.gt_comm, self.ws.gt_user
        limit = self._raw("GTLIMIT").decode("latin-1").replace("\0", " ").strip()
        if not limit:
            self._put("GTMSG", "Limit is required")
            return
        if not limit.isdigit():
            self._put("GTMSG", f"Limit {limit} is not numeric")
            return
        user.gu_id = ca.gc_user
        c.read(self.users, into=user.area(), ridfld=user.gu_id_area(), update=True, resp=self.ws.resp)
        user.gu_limit = int(limit)
        user.gu_note_area().set_bytes(self._raw("GTNOTE"))
        c.rewrite(self.users, from_=user.area(), resp=self.ws.resp)
        self._put("GTMSG", f"Saved limit {limit}")
