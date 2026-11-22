"""EXEC CICS for a translated CICS program run once per request: the task context (EIB, commarea), BMS screens
(RECEIVE MAP, SEND MAP, SEND TEXT, plain SEND), navigation (XCTL, RETURN) and the Result of the run. A condition
(EIBRESP not NORMAL) goes to the command's RESP field when one is given; without RESP it is an Abend named after the
condition, as CICS abends a task that does not handle it. Python errors are never turned into conditions. Text is
stored as the runtime stores it (latin-1 characters, the ones the source declares; EIBAID holds dfh.AID's
character). Result.attributes give the IBM code of each attribute and colour character: its EBCDIC byte (code page
037) in hex, e.g. DFHRED "2" -> "F2", DFHBMPRF "/" -> "61"; X'00' (LOW-VALUES) is left out."""
from __future__ import annotations

import struct
from typing import Callable, NamedTuple

from . import clock as _clock
from . import dfh
from .area import Area
from .field import Field
from .move import set_text
from .pic import Pic

# DFHEIBLK, the EXEC interface block, in field order with its sizes (IBM, CICS TS "EIB fields" and the DFHEIBLK
# copybook: https://www.ibm.com/docs/en/cics-ts/6.1?topic=information-eib-fields). EIBTIME is 0HHMMSS and EIBDATE
# 0CYYDDD (C = century: 0 for 19xx, 1 for 20xx), both packed decimal.
_EIB_LAYOUT = (("EIBTIME", "S9(7) COMP-3"), ("EIBDATE", "S9(7) COMP-3"), ("EIBTRNID", "X(4)"),
               ("EIBTASKN", "S9(7) COMP-3"), ("EIBTRMID", "X(4)"), ("DFHEIGDI", "S9(4) COMP"), ("EIBCPOSN", "S9(4) COMP"),
               ("EIBCALEN", "S9(4) COMP"), ("EIBAID", "X(1)"), ("EIBFN", "X(2)"), ("EIBRCODE", "X(6)"),
               ("EIBDS", "X(8)"), ("EIBREQID", "X(8)"), ("EIBRSRCE", "X(8)"), ("EIBSYNC", "X(1)"), ("EIBFREE", "X(1)"),
               ("EIBRECV", "X(1)"), ("EIBSEND", "X(1)"), ("EIBATT", "X(1)"), ("EIBEOC", "X(1)"), ("EIBFMH", "X(1)"),
               ("EIBCOMPL", "X(1)"), ("EIBSIG", "X(1)"), ("EIBCONF", "X(1)"), ("EIBERR", "X(1)"),
               ("EIBERRCD", "X(4)"), ("EIBSYNRB", "X(1)"), ("EIBNODAT", "X(1)"), ("EIBRESP", "S9(8) COMP"),
               ("EIBRESP2", "S9(8) COMP"), ("EIBRLDBK", "X(1)"))


def _eib_fields() -> dict:
    out, off = {}, 0
    for name, pic in _EIB_LAYOUT:
        p = Pic.of(pic)
        out[name] = Field(pic, off, p.length, p)
        off += p.length
    return out


EIB: dict[str, Field] = _eib_fields()
EIB_LENGTH: int = sum(f.length for f in EIB.values())
_FULLWORD = Field("S9(8) COMP", 0, 4)


def new_eib() -> Area:
    """A DFHEIBLK area with every byte X'00'."""
    return Area.of(EIB_LENGTH)


class Transfer(Exception):
    """XCTL or RETURN: ends the program's run; the handler result names what runs next and the commarea it gets."""

    def __init__(self, program: str | None = None, transid: str | None = None, commarea: bytes = b""):
        super().__init__(f"XCTL {program}" if program else f"RETURN {transid or ''}".rstrip())
        self.program, self.transid, self.commarea = program, transid, commarea


class Abend(Exception):
    """The task abends with `code` (an ABCODE, or the name of a condition no RESP handled)."""

    def __init__(self, code: str):
        super().__init__(f"ABEND {code}")
        self.code = code


class MapField(NamedTuple):
    """A field of a BMS map, as byte offsets in its symbolic records: NAMEL (halfword length), NAMEA (attribute,
    redefining NAMEF), NAMEI (input data) in the input record; NAMEO and NAMEC (colour, when the map has it) in the
    output record, which redefines the input one (offsets from the start of either)."""
    name: str
    length_at: int
    attr_at: int
    data_at: int
    length: int
    out_at: int
    color_at: int | None


class MapLayout(NamedTuple):
    map: str
    mapset: str
    input_record_length: int
    output_record_length: int
    fields: tuple[MapField, ...]


class Result(NamedTuple):
    """What a handler run gives back. screen: "<MAPSET>.<MAP>" or "TERMINAL" for the last send (None without one);
    map_output, attributes and cursor: of that SEND MAP; message: of that SEND TEXT / SEND; next: {"program": ...}
    after XCTL, {"transid": ...} after RETURN TRANSID, None otherwise; sends: every send of the run, in order."""
    screen: str | None
    map_output: dict[str, str]
    attributes: dict[str, dict[str, str]]
    cursor: str | None
    message: str | None
    next: dict | None
    commarea: bytes
    abend: str | None
    queues: dict[str, list[bytes]]
    sends: list


def _bytes(a: Area | bytes, length: int | None) -> bytes:
    b = a.bytes() if isinstance(a, Area) else bytes(a)
    if length is not None:
        if length > len(b):
            raise ValueError(f"LENGTH({length}) beyond the {len(b)} bytes given")
        b = b[:length]
    return b


def _ibm_hex(b: bytes) -> str:
    """The IBM code of a stored attribute character: its code page 037 byte, in hex."""
    return b.decode("latin-1").encode("cp037").hex().upper()


def _name(s: str) -> str:
    return s.rstrip(" ")


class Cics:
    """One CICS task: the request's commarea, attention key (aid: "ENTER", "CLEAR", "PF1".."PF24", "PA1".."PA3", or
    another dfh.AID name), screen input (map_input: field name -> text, the fields the terminal sent, named as the
    screen document names them) and transaction id. layouts: (map, mapset) -> MapLayout. clock: a callable giving
    the task's datetime (default: the runtime clock). commit: an object with commit() and rollback(), or None."""

    def __init__(self, *, commarea: bytes, aid: str, map_input: dict[str, str], transid: str,
                 layouts: dict[tuple[str, str], MapLayout], clock=None, applid: str = "", sysid: str = "",
                 programs: frozenset[str] = frozenset(), commit=None):
        if aid not in dfh.AID:
            raise ValueError(f"unknown attention key {aid!r}")
        self.aid, self.map_input, self.transid, self.layouts = aid, dict(map_input), transid, layouts
        self.applid, self.sysid, self.programs, self._commit = applid, sysid, programs, commit
        self.commarea = Area.wrap(bytes(commarea))
        self.queues: dict[str, list[bytes]] = {}
        self.sends: list = []
        now = (clock or _clock.now)()
        self.eib = e = new_eib()
        EIB["EIBTIME"].set(e, now.hour * 10000 + now.minute * 100 + now.second)
        EIB["EIBDATE"].set(e, (now.year // 100 - 19) * 100000 + now.year % 100 * 1000 + now.timetuple().tm_yday)
        EIB["EIBTRNID"].set(e, transid)
        EIB["EIBCALEN"].set(e, len(self.commarea))
        set_text(EIB["EIBAID"].area(e), dfh.AID[aid])

    # -- conditions --------------------------------------------------------------------------------------------
    def _respond(self, condition: str, resp: Area | None = None, resp2: Area | None = None, code2: int = 0) -> None:
        """Sets EIBRESP/EIBRESP2 and the RESP/RESP2 fields given; a condition other than NORMAL without RESP abends."""
        value = dfh.RESP[condition]
        EIB["EIBRESP"].set(self.eib, value)
        EIB["EIBRESP2"].set(self.eib, code2)
        if resp is not None:
            _FULLWORD.set(resp, value)
        if resp2 is not None:
            _FULLWORD.set(resp2, code2)
        if condition != "NORMAL" and resp is None:
            raise Abend(condition)

    def _layout(self, map: str, mapset: str) -> MapLayout:
        try:
            return self.layouts[(_name(map), _name(mapset))]
        except KeyError:
            raise LookupError(f"no layout for map {map} of mapset {mapset}") from None

    # -- screens -----------------------------------------------------------------------------------------------
    def receive_map(self, map: str, mapset: str, into: Area, resp: Area | None = None,
                    resp2: Area | None = None) -> None:
        """RECEIVE MAP INTO: the input record from map_input. A field sent gets its text (cut or padded with spaces
        to the field), its length without trailing spaces and a X'00' flag; a field not sent gets length 0 and
        LOW-VALUES. MAPFAIL (INTO unchanged) when CLEAR or a PA key was pressed, or no field was sent."""
        lay = self._layout(map, mapset)
        known = {f.name for f in lay.fields}
        unknown = sorted(set(self.map_input) - known)
        if unknown:
            raise ValueError(f"map {lay.mapset}.{lay.map} has no field {', '.join(unknown)}")
        if self.aid == "CLEAR" or self.aid.startswith("PA") or not self.map_input:
            return self._respond("MAPFAIL", resp, resp2)
        rec = into.slice(0, lay.input_record_length)
        rec.fill(0)
        for f in lay.fields:
            if f.name in self.map_input:
                data = rec.slice(f.data_at, f.length)
                set_text(data, self.map_input[f.name])
                rec.slice(f.length_at, 2).set_bytes(struct.pack(">h", len(data.string().rstrip(" "))))
        self._respond("NORMAL", resp, resp2)

    def send_map(self, map: str, mapset: str, from_: Area | None = None, *, erase=False, freekb=False,
                 cursor: int | bool | None = None, maponly=False, dataonly=False, eraseaup=False, alarm=False,
                 resp: Area | None = None) -> None:
        """SEND MAP [FROM]: records the output record's fields (those not all LOW-VALUES, trailing LOW-VALUES
        dropped), their attribute and colour characters (those not X'00', as EBCDIC hex) and the cursor. cursor=True is the bare
        CURSOR option (symbolic positioning: the first field whose length holds -1); CURSOR(position) needs screen
        positions the layout does not carry and is refused. MAPONLY sends the map's own constants only."""
        lay = self._layout(map, mapset)
        if cursor is not None and not isinstance(cursor, bool):
            raise NotImplementedError("SEND MAP CURSOR(position): the map layout has no screen positions")
        if from_ is None and not maponly:
            raise ValueError("SEND MAP without FROM needs MAPONLY")
        output, attributes, at = {}, {}, None
        if not maponly:
            rec = from_.slice(0, lay.output_record_length)
            for f in lay.fields:
                data = rec.slice(f.out_at, f.length).bytes()
                if data.strip(b"\x00"):
                    output[f.name] = data.rstrip(b"\x00").decode("latin-1")
                attrs = {k: rec.slice(off, 1).bytes() for k, off in (("attr", f.attr_at), ("color", f.color_at))
                         if off is not None}
                attrs = {k: _ibm_hex(b) for k, b in attrs.items() if b != b"\x00"}
                if attrs:
                    attributes[f.name] = attrs
                if cursor is True and at is None and struct.unpack(">h", rec.slice(f.length_at, 2).bytes())[0] == -1:
                    at = f.name
        self.sends.append({"kind": "map", "screen": f"{lay.mapset}.{lay.map}", "map_output": output,
                           "attributes": attributes, "cursor": at, "erase": erase, "freekb": freekb,
                           "maponly": maponly, "dataonly": dataonly, "eraseaup": eraseaup, "alarm": alarm})
        self._respond("NORMAL", resp)

    def send_text(self, from_: Area | bytes, length: int | None = None, *, erase=False, freekb=False) -> None:
        """SEND TEXT FROM [LENGTH]: a terminal message (right-trimmed of spaces and LOW-VALUES)."""
        message = _bytes(from_, length).decode("latin-1").rstrip(" \x00")
        self.sends.append({"kind": "text", "message": message, "erase": erase, "freekb": freekb})
        self._respond("NORMAL")

    def send(self, from_: Area | bytes, length: int | None = None, *, erase=False, nohandle=False) -> None:
        """Plain SEND FROM [LENGTH]: a terminal message, as SEND TEXT; it raises no condition here, so NOHANDLE
        changes nothing."""
        message = _bytes(from_, length).decode("latin-1").rstrip(" \x00")
        self.sends.append({"kind": "send", "message": message, "erase": erase})
        self._respond("NORMAL")

    # -- navigation --------------------------------------------------------------------------------------------
    def xctl(self, program: str, commarea: Area | None = None, length: int | None = None) -> None:
        """XCTL PROGRAM [COMMAREA [LENGTH]]: control passes to program; raises Transfer."""
        raise Transfer(program=_name(program), commarea=b"" if commarea is None else _bytes(commarea, length))

    def return_(self, transid: str | None = None, commarea: Area | None = None, length: int | None = None) -> None:
        """RETURN [TRANSID [COMMAREA [LENGTH]]]: the task ends; the terminal's next input starts transid. Raises
        Transfer."""
        raise Transfer(transid=_name(transid) if transid is not None else None,
                       commarea=b"" if commarea is None else _bytes(commarea, length))

    # -- the end of the task -----------------------------------------------------------------------------------
    def result(self, transfer: Transfer | None, abend: str | None) -> Result:
        """The Result of the task as it ended: by `transfer` (None: the program returned), or abended with `abend`."""
        last = self.sends[-1] if self.sends else None
        is_map = last is not None and last["kind"] == "map"
        nxt = None
        if transfer is not None and transfer.program:
            nxt = {"program": transfer.program}
        elif transfer is not None and transfer.transid:
            nxt = {"transid": transfer.transid}
        return Result(screen=None if last is None else last["screen"] if is_map else "TERMINAL",
                      map_output=last["map_output"] if is_map else {},
                      attributes=last["attributes"] if is_map else {},
                      cursor=last["cursor"] if is_map else None,
                      message=None if last is None or is_map else last["message"],
                      next=nxt, commarea=transfer.commarea if transfer is not None else b"", abend=abend,
                      queues=self.queues, sends=list(self.sends))

    def end_task(self, abend: str | None) -> None:
        """The end of the task: its work is committed, or rolled back when it abends."""
        if self._commit is not None:
            self._commit.rollback() if abend is not None else self._commit.commit()


def run_task(make_program: Callable[[Cics], object], cics: Cics) -> Result:
    """Runs make_program(cics).run() as one CICS task: XCTL / RETURN (Transfer) and an abend end it; the task's work
    is committed at the end, rolled back on an abend. Any other exception propagates."""
    transfer, abend = None, None
    try:
        make_program(cics).run()
    except Transfer as t:
        transfer = t
    except Abend as a:
        abend = a.code
    cics.end_task(abend)
    return cics.result(transfer, abend)
