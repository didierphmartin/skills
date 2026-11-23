"""EXEC CICS for a translated CICS program run once per request: the task context (EIB, commarea), BMS screens
(RECEIVE MAP, SEND MAP, SEND TEXT, plain SEND), navigation (XCTL, RETURN) and the Result of the run. A condition
(EIBRESP not NORMAL) goes to the command's RESP field when one is given; without RESP it is an Abend named after the
condition, as CICS abends a task that does not handle it. Python errors are never turned into conditions. Text is
stored as the runtime stores it (latin-1 characters, the ones the source declares; EIBAID holds dfh.AID's
character). Result.attributes give the code of each attribute and colour character on the application's platform:
its byte in the task's encoding (the platform profile's: code page 037, the IBM EBCDIC one, under zos) in hex, e.g.
DFHRED "2" -> "F2", DFHBMPRF "/" -> "61" (with encoding "latin-1", an ASCII platform: "32", "2F"); X'00' (LOW-VALUES)
is left out. The profile's `cics` flavour decides what the platform does: under "txseries" the conditions TXSeries
never raises are inert in HANDLE CONDITION, the options it ignores are ignored, and ASSIGN gives its fixed values
(profiles.json, from TXSeries 9.1's command reference); under "cics-ts" those options are refused (not implemented)."""
from __future__ import annotations

import datetime as _dt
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
_ABSTIME = Field("S9(15) COMP-3", 0, 8)
_EPOCH = _dt.datetime(1900, 1, 1)

# The abend CICS gives a task for a condition it does not handle (no RESP, no HANDLE CONDITION): IBM CICS TS, "AEIx
# abend codes" (https://www.ibm.com/docs/en/cics-ts/6.1?topic=codes-aei-abend; AEIO is DUPKEY, ENDFILE is AEIT).
ABEND_CODES: dict[str, str] = {"NOTFND": "AEIM", "DUPREC": "AEIN", "DUPKEY": "AEIO", "INVREQ": "AEIP",
                               "IOERR": "AEIQ", "NOTOPEN": "AEIS", "ENDFILE": "AEIT", "LENGERR": "AEIV",
                               "MAPFAIL": "AEI9", "PGMIDERR": "AEI0"}


class RuntimeRefusal(Exception):
    """Marker: the runtime refuses a request it cannot honour (bad argument, missing layout, unsupported option). It is
    a gap or a mistake of the caller, not a task failure: run_task never turns it into an abend."""


class RefusedValue(RuntimeRefusal, ValueError):
    pass


class RefusedLookup(RuntimeRefusal, LookupError):
    pass


class RefusedUnsupported(RuntimeRefusal, NotImplementedError):
    pass
# keyed_store.Resp member name -> CICS condition
_STORE_RESP = {"NORMAL": "NORMAL", "NOT_FOUND": "NOTFND", "DUPLICATE": "DUPREC", "LOCKED": "INVREQ",
               "NOT_LOCKED": "INVREQ", "ERROR": "IOERR", "ENDFILE": "ENDFILE", "INVREQ": "INVREQ",
               "LENGERR": "LENGERR"}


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


class _Branch(Exception):
    """HANDLE CONDITION: control goes to the label (it never returns to the command)."""

    def __init__(self, label: Callable[[], None]):
        super().__init__("HANDLE CONDITION")
        self.label = label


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
            raise RefusedValue(f"LENGTH({length}) beyond the {len(b)} bytes given")
        b = b[:length]
    return b


def _code_hex(b: bytes, encoding: str) -> str:
    """The platform code of a stored attribute character: its byte in `encoding` (a Python codec name), in hex."""
    return b.decode("latin-1").encode(encoding).hex().upper()


def _name(s: str) -> str:
    return s.rstrip(" ")


class Cics:
    """One CICS task: the request's commarea, attention key (aid: "ENTER", "CLEAR", "PF1".."PF24", "PA1".."PA3", or
    another dfh.AID name), screen input (map_input: field name -> text, the fields the terminal sent, named as the
    screen document names them) and transaction id. layouts: (map, mapset) -> MapLayout. clock: a callable giving
    the task's datetime (default: the runtime clock). commit: an object with commit() and rollback(), or None.
    commarea_length: the length the program declares its DFHCOMMAREA with: the area is the passed bytes then X'00'
    up to that length (the program reads LOW-VALUES beyond EIBCALEN, never an error); EIBCALEN stays the passed
    length, and RETURN / XCTL pass only what their COMMAREA and LENGTH say.
    profile: the platform profile (model.json `platform_profile`, or a built-in name "zos" / "aix"); None: the run's
    (profiles.current(), zos unless the handlers set one). encoding: the code page (a Python codec name) the attribute
    codes of Result are given in; None: the profile's ("cp037" under zos, "latin-1" under aix).
    definitions: the program definitions (handlers.PROGRAM_DEFINITIONS, from model.json `program_definitions`):
    name -> {"program": the program it names, or None; "conflict": [...] when it names two}: XCTL and INQUIRE
    PROGRAM go to the program a definition names, take one naming none as a program not available (PGMIDERR),
    refuse one naming two, and take any other name as it is."""

    def __init__(self, *, commarea: bytes, aid: str, map_input: dict[str, str], transid: str,
                 layouts: dict[tuple[str, str], MapLayout], clock=None, applid: str = "", sysid: str = "",
                 programs: frozenset[str] = frozenset(), commit=None, encoding: str | None = None,
                 commarea_length: int = 0, profile: dict | str | None = None, definitions: dict | None = None):
        from . import profiles as _profiles
        self.profile = _profiles.current() if profile is None else _profiles.resolve(profile)
        encoding = self.profile["encoding"] if encoding is None else encoding
        try:
            "".encode(encoding)    # an unknown codec name fails here, not at the first SEND MAP
        except LookupError:
            raise RefusedValue(f"unknown encoding {encoding!r}") from None
        self.encoding = encoding
        self._txseries = _profiles.txseries() if self.profile["cics"] == "txseries" else None
        self.definitions = dict(definitions or {})
        self._handlers: dict[str, Callable[[], None]] = {}
        if aid not in dfh.AID:
            raise RefusedValue(f"unknown attention key {aid!r}")
        self.aid, self.map_input, self.transid, self.layouts = aid, dict(map_input), transid, layouts
        self.applid, self.sysid, self.programs, self._commit = applid, sysid, programs, commit
        self._clock = clock or _clock.now
        self._abend_handler: Callable[[], None] | None = None
        self._browsing: dict[int, object] = {}     # id(store) -> store, with a browse open
        self._locked: dict[int, tuple[object, object]] = {}    # id(store) -> (store, key) read for update
        if len(transid) > 4:
            raise RefusedValue(f"transaction id {transid!r} is longer than the 4 characters of EIBTRNID")
        passed = bytes(commarea)
        self.commarea = Area.wrap(passed.ljust(max(len(passed), commarea_length), b"\x00"))
        self.queues: dict[str, list[bytes]] = {}
        self.sends: list = []
        now = self._clock()
        self.eib = e = new_eib()
        EIB["EIBTIME"].set(e, now.hour * 10000 + now.minute * 100 + now.second)
        EIB["EIBDATE"].set(e, (now.year // 100 - 19) * 100000 + now.year % 100 * 1000 + now.timetuple().tm_yday)
        EIB["EIBTRNID"].set(e, transid)
        EIB["EIBCALEN"].set(e, len(passed))
        set_text(EIB["EIBAID"].area(e), dfh.AID[aid])

    # -- conditions --------------------------------------------------------------------------------------------
    def _respond(self, condition: str, resp: Area | None = None, resp2: Area | None = None, code2: int = 0) -> None:
        """Sets EIBRESP/EIBRESP2 and the RESP/RESP2 fields given; a condition other than NORMAL without RESP abends."""
        if not self.raises(condition):
            raise RefusedUnsupported(f"{condition}: the platform never raises it ({self.profile['cics']})")
        value = dfh.RESP[condition]
        EIB["EIBRESP"].set(self.eib, value)
        EIB["EIBRESP2"].set(self.eib, code2)
        if resp is not None:
            _FULLWORD.set(resp, value)
        if resp2 is not None:
            _FULLWORD.set(resp2, code2)
        if condition != "NORMAL" and resp is None:
            if condition in self._handlers:
                raise _Branch(self._handlers[condition])
            if condition not in ABEND_CODES:
                raise RefusedUnsupported(f"no abend code known for the unhandled condition {condition}")
            raise Abend(ABEND_CODES[condition])

    # -- the platform ------------------------------------------------------------------------------------------
    def raises(self, condition: str) -> bool:
        """False for a condition the platform accepts but never raises (TXSeries' list, under cics "txseries")."""
        return self._txseries is None or condition not in self._txseries["never_raised"]["conditions"]

    def ignored(self, form: str, option: str) -> bool:
        """True for an option the platform ignores on that command form (TXSeries' pages, under "txseries")."""
        return self._txseries is not None and option in (self._txseries["forms"].get(form) or {}).get("ignored", ())

    def handled(self) -> frozenset[str]:
        """The conditions HANDLE CONDITION has a label for."""
        return frozenset(self._handlers)

    def program_for(self, name: str) -> str | None:
        """The program an XCTL or INQUIRE PROGRAM of `name` reaches: the one its program definition names; None for a
        definition naming no program the model holds (the program is not available: PGMIDERR, as for a program the
        model does not know); a definition naming two programs is refused (nothing is chosen); any other name is that
        program. (A LINK stays the call the model resolved to its program.)"""
        n = _name(name)
        d = self.definitions.get(n)
        if not d:
            return n
        if d.get("program"):
            return d["program"]
        if d.get("conflict"):
            raise RefusedLookup(f"program definition {n} names {', '.join(d['conflict'])}: no program is chosen")
        return None

    def _layout(self, map: str, mapset: str) -> MapLayout:
        try:
            return self.layouts[(_name(map), _name(mapset))]
        except KeyError:
            raise RefusedLookup(f"no layout for map {map} of mapset {mapset}") from None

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
            raise RefusedValue(f"map {lay.mapset}.{lay.map} has no field {', '.join(unknown)}")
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
        dropped), their attribute and colour characters (those not X'00', as hex codes in the task's encoding) and the cursor. cursor=True is the bare
        CURSOR option (symbolic positioning: the first field whose length holds -1); CURSOR(position) needs screen
        positions the layout does not carry and is refused. MAPONLY sends the map's own constants only."""
        lay = self._layout(map, mapset)
        if cursor is not None and not isinstance(cursor, bool):
            raise RefusedUnsupported("SEND MAP CURSOR(position): the map layout has no screen positions")
        if from_ is None and not maponly:
            raise RefusedValue("SEND MAP without FROM needs MAPONLY")
        output, attributes, at = {}, {}, None
        if not maponly:
            rec = from_.slice(0, lay.output_record_length)
            for f in lay.fields:
                data = rec.slice(f.out_at, f.length).bytes()
                if data.strip(b"\x00"):
                    output[f.name] = data.rstrip(b"\x00").decode("latin-1")
                attrs = {k: rec.slice(off, 1).bytes() for k, off in (("attr", f.attr_at), ("color", f.color_at))
                         if off is not None}
                attrs = {k: _code_hex(b, self.encoding) for k, b in attrs.items() if b != b"\x00"}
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
        """XCTL PROGRAM [COMMAREA [LENGTH]]: control passes to program; raises Transfer. A program the handlers do not
        know (when `programs` is not empty) is the condition PGMIDERR (HANDLE CONDITION label, else abend AEI0)."""
        target = self.program_for(program)
        if target is None or (self.programs and target not in self.programs):
            self._respond("PGMIDERR")
        raise Transfer(program=target, commarea=b"" if commarea is None else _bytes(commarea, length))

    def return_(self, transid: str | None = None, commarea: Area | None = None, length: int | None = None) -> None:
        """RETURN [TRANSID [COMMAREA [LENGTH]]]: the task ends; the terminal's next input starts transid. Raises
        Transfer."""
        raise Transfer(transid=_name(transid) if transid is not None else None,
                       commarea=b"" if commarea is None else _bytes(commarea, length))

    # -- file control ------------------------------------------------------------------------------------------
    def _file(self, condition: str, resp, resp2) -> bool:
        self._respond(condition, resp, resp2)
        return condition == "NORMAL"

    def _result(self, res, resp, resp2) -> bool:
        return self._file(_STORE_RESP[res.resp.name], resp, resp2)

    @staticmethod
    def _fill(into: Area, record: bytes) -> str:
        """Copies the record to the start of INTO (the rest stays); LENGERR when INTO is shorter (truncated)."""
        n = min(len(record), len(into))
        into.slice(0, n).set_bytes(record[:n])
        return "NORMAL" if len(record) <= len(into) else "LENGERR"

    def read(self, store, *, into: Area, ridfld: Area, update=False, resp: Area | None = None,
             resp2: Area | None = None) -> None:
        """READ FILE INTO RIDFLD [UPDATE]: the record under the key RIDFLD holds; UPDATE locks it for REWRITE or
        DELETE. INTO is left unchanged unless the record is found; LENGERR when it does not fit (cut to INTO)."""
        k = ridfld.bytes()
        if update and id(store) in self._locked:     # one record held for update per file at a time
            return self._file("INVREQ", resp, resp2)
        res = store.read_for_update(k) if update else store.read(k)
        if not res.normal:
            self._result(res, resp, resp2)
            return
        if update:
            self._locked[id(store)] = (store, k)
        self._file(self._fill(into, res.record), resp, resp2)

    def startbr(self, store, *, ridfld: Area, gteq=True, resp: Area | None = None, resp2: Area | None = None) -> None:
        """STARTBR FILE RIDFLD [GTEQ | EQUAL]: opens the store's browse (one at a time)."""
        res = store.startbr(ridfld.bytes(), gteq)
        if self._result(res, resp, resp2):
            self._browsing[id(store)] = store

    def _browse(self, step, store, into: Area, ridfld: Area, resp, resp2) -> None:
        res = step()
        if not res.normal:
            self._result(res, resp, resp2)
            return
        n = min(len(res.key), len(ridfld))
        ridfld.slice(0, n).set_bytes(res.key[:n])
        self._file(self._fill(into, res.record), resp, resp2)

    def readnext(self, store, *, into: Area, ridfld: Area, resp: Area | None = None, resp2: Area | None = None) -> None:
        """READNEXT FILE INTO RIDFLD: the next record of the browse; its key goes to RIDFLD. ENDFILE past the last."""
        self._browse(store.readnext, store, into, ridfld, resp, resp2)

    def readprev(self, store, *, into: Area, ridfld: Area, resp: Area | None = None, resp2: Area | None = None) -> None:
        """READPREV FILE INTO RIDFLD: the previous record of the browse; its key goes to RIDFLD."""
        self._browse(store.readprev, store, into, ridfld, resp, resp2)

    def endbr(self, store) -> None:
        """ENDBR FILE: closes the browse; INVREQ (abend AEIP) when none is open."""
        if self._browsing.pop(id(store), None) is None:
            return self._respond("INVREQ")
        store.endbr()
        self._respond("NORMAL")

    def write(self, store, *, from_: Area, ridfld: Area, massinsert=False, resp: Area | None = None,
              resp2: Area | None = None) -> None:
        """WRITE FILE FROM RIDFLD [MASSINSERT]: a new record; DUPREC when the key exists. MASSINSERT is ignored where
        the platform ignores it (TXSeries); elsewhere mass insert mode is not implemented: refused."""
        if massinsert and not self.ignored("WRITE", "MASSINSERT"):
            raise RefusedUnsupported("WRITE MASSINSERT: mass insert mode is not implemented")
        self._result(store.write(ridfld.bytes(), from_.bytes()), resp, resp2)

    def rewrite(self, store, *, from_: Area, resp: Area | None = None, resp2: Area | None = None) -> None:
        """REWRITE FILE FROM: replaces the record last READ UPDATE; INVREQ when there is none."""
        held = self._locked.pop(id(store), None)
        if held is None:
            return self._file("INVREQ", resp, resp2)
        self._result(store.rewrite(held[1], from_.bytes()), resp, resp2)

    def delete(self, store, *, ridfld: Area | None = None, resp: Area | None = None, resp2: Area | None = None) -> None:
        """DELETE FILE [RIDFLD]: the record under RIDFLD, or (without it) the one last READ UPDATE (INVREQ if none)."""
        if ridfld is not None:
            k = ridfld.bytes()
        else:
            held = self._locked.get(id(store))
            if held is None:
                return self._file("INVREQ", resp, resp2)
            k = held[1]
        res = store.delete(k)
        if res.normal:
            self._locked.pop(id(store), None)
        self._result(res, resp, resp2)

    # -- abends ------------------------------------------------------------------------------------------------
    def handle_abend(self, label: Callable[[], None]) -> None:
        """HANDLE ABEND LABEL: label runs, once, when the task abends."""
        self._abend_handler = label

    def handle_abend_cancel(self) -> None:
        """HANDLE ABEND CANCEL."""
        self._abend_handler = None

    def abend(self, abcode: str) -> None:
        """ABEND ABCODE: raises Abend."""
        raise Abend(abcode)

    def handle_condition(self, **labels: Callable[[], None]) -> None:
        """HANDLE CONDITION cond(label) ...: a condition without RESP continues at its label instead of abending; the
        keywords are condition names in lower case (pgmiderr=, notfnd=). A condition the platform never raises
        (TXSeries' list) is accepted and inert: no label is registered. An unknown condition is refused."""
        for name, label in labels.items():
            cond = name.upper()
            if cond not in dfh.RESP:
                raise RefusedValue(f"HANDLE CONDITION: unknown condition {cond}")
            if self.raises(cond):
                self._handlers[cond] = label

    # -- system, time, queues, syncpoint -----------------------------------------------------------------------
    def assign(self, *, applid: Area | None = None, sysid: Area | None = None, **fixed: Area) -> None:
        """ASSIGN APPLID SYSID: from the runtime's configuration. The options whose value the platform fixes (TXSeries:
        btrans, gchars, gcodes, msrcontrol, opclass, restart, unattend, as keywords) get that value, its bytes at
        the start of the area (an area shorter than the value is refused); on a platform that fixes none they are
        refused (the value is the region's, not known here)."""
        for name, area in fixed.items():
            opt = name.upper()
            values = (self._txseries or {}).get("assign_fixed", {}).get("values", {})
            if opt not in values:
                raise RefusedUnsupported(f"ASSIGN {opt}: no value this runtime can give ({self.profile['cics']})")
            v = values[opt]
            b = bytes.fromhex(v["hex"]) if "hex" in v else int(v["binary"]).to_bytes(v["bytes"], "big", signed=True)
            if len(area) < len(b):
                raise RefusedValue(f"ASSIGN {opt}: the area has {len(area)} bytes, the value {len(b)}")
            area.slice(0, len(b)).set_bytes(b)
        if applid is not None:
            set_text(applid, self.applid)
        if sysid is not None:
            set_text(sysid, self.sysid)
        self._respond("NORMAL")

    def inquire_program(self, name: str) -> int:
        """INQUIRE PROGRAM: RESP NORMAL when the program is one the handlers know, else PGMIDERR (no abend: the
        number is the answer). Sets EIBRESP."""
        condition = "NORMAL" if self.program_for(name) in self.programs else "PGMIDERR"
        self._respond(condition, Area.of(4))   # a throwaway RESP: this command never abends
        return dfh.RESP[condition]

    def asktime(self, abstime: Area) -> None:
        """ASKTIME ABSTIME: milliseconds since 1900-01-01 00:00 of the runtime clock."""
        _ABSTIME.set(abstime, (self._clock() - _EPOCH) // _dt.timedelta(milliseconds=1))
        self._respond("NORMAL")

    def formattime(self, abstime: Area, *, yyyymmdd: Area | None = None, datesep: str = "", time: Area | None = None,
                   timesep: str = "") -> None:
        """FORMATTIME ABSTIME [YYYYMMDD [DATESEP]] [TIME [TIMESEP]]: YYYY<sep>MM<sep>DD and HH<sep>MM<sep>SS."""
        t = _EPOCH + _dt.timedelta(milliseconds=_ABSTIME.int_value(abstime))
        if yyyymmdd is not None:
            set_text(yyyymmdd, t.strftime(f"%Y{datesep}%m{datesep}%d"))
        if time is not None:
            set_text(time, t.strftime(f"%H{timesep}%M{timesep}%S"))
        self._respond("NORMAL")

    def writeq_td(self, queue: str, from_: Area, length: int | None = None, resp: Area | None = None,
                  resp2: Area | None = None) -> None:
        """WRITEQ TD QUEUE FROM [LENGTH]: appends the bytes to the queue of that name (Result.queues)."""
        self.queues.setdefault(_name(queue), []).append(_bytes(from_, length))
        self._respond("NORMAL", resp, resp2)

    def syncpoint(self, rollback: bool = False) -> None:
        """SYNCPOINT [ROLLBACK]: commits (or rolls back) the task's work so far."""
        if self._commit is not None:
            self._commit.rollback() if rollback else self._commit.commit()
        self._respond("NORMAL")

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
                      queues={q: list(items) for q, items in self.queues.items()}, sends=list(self.sends))

    def end_task(self, abend: str | None) -> None:
        """The end of the task: browses closed and locks released, its work committed, or rolled back on an abend."""
        for store in self._browsing.values():
            store.endbr()
        self._browsing.clear()
        for store, k in self._locked.values():
            store.unlock(k)
        self._locked.clear()
        if self._commit is not None:
            self._commit.rollback() if abend is not None else self._commit.commit()


def _guarded(cics: Cics, body: Callable[[], None], asra: bool) -> tuple[Transfer | None, str | None]:
    """Runs body: (the Transfer that ended it, the abend code that ended it). A HANDLE CONDITION branch runs its label
    in place of the rest of body. A Python error is the abend ASRA when asra and a HANDLE ABEND handler is active (then),
    else it propagates."""
    try:
        body()
    except Transfer as t:
        return t, None
    except Abend as a:
        return None, a.code
    except _Branch as b:
        return _guarded(cics, b.label, asra)
    except RuntimeRefusal:
        raise
    except Exception:
        if not (asra and cics._abend_handler is not None):
            raise
        return None, "ASRA"
    return None, None


def run_task(make_program: Callable[[Cics], object], cics: Cics) -> Result:
    """Runs make_program(cics).run() as one CICS task: XCTL / RETURN (Transfer) and an abend end it. An abend (or, with
    a HANDLE ABEND handler active, any Python error: ASRA) cancels the handler and runs it once: a Transfer from it
    ends the task normally, an abend in it ends the task with that code (a Python error there propagates). The task's
    work is committed at the end, rolled back when the task ends abended. Without a handler a Python error (or a
    RuntimeRefusal) propagates, after the task has ended as an abended one: browses closed, locks released, rolled
    back."""
    try:
        transfer, abend = _guarded(cics, make_program(cics).run, asra=True)
        handler = cics._abend_handler
        if abend is not None and handler is not None:
            cics.handle_abend_cancel()
            transfer, abend = _guarded(cics, handler, asra=False)
    except BaseException:
        cics.end_task("ASRA")
        raise
    cics.end_task(abend)
    return cics.result(transfer, abend)
