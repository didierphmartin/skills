"""EXEC CICS for a translated CICS program run once per request: the task context (EIB, commarea), BMS screens (RECEIVE
MAP, SEND MAP, SEND TEXT, plain SEND), navigation (XCTL, RETURN), temporary storage queues (a TsQueues store the
caller keeps across requests; its writes are not rolled back when the task abends: recoverable queues go with the
backend's unit of work, P3) and transient data queues, and the Result of the run. A condition (EIBRESP not
NORMAL) goes to the command's RESP field when one is given; without RESP it is an Abend named after the condition,
as CICS abends a task that does not handle it (ABEND_CODES: CICS TS's AEIx / AEYx codes, as TXSeries 9.1's pages
document none), unless exception control says otherwise (HANDLE CONDITION, IGNORE
CONDITION, HANDLE AID, PUSH HANDLE / POP HANDLE, per link level: Cics.link). Python errors are never turned into
conditions. Text is stored as the runtime stores it (latin-1 characters, the ones the source declares; EIBAID holds
dfh.AID's character). Result.attributes give the code of each attribute and colour character on the application's
platform: its byte in the task's encoding (the platform profile's: code page 037, the IBM EBCDIC one, under zos) in
hex, e.g. DFHRED "2" -> "F2", DFHBMPRF "/" -> "61" (with encoding "latin-1", an ASCII platform: "32", "2F"); X'00'
(LOW-VALUES) is left out. The profile's `cics` flavour decides what the platform does: under "txseries" the
conditions TXSeries never raises are inert in HANDLE CONDITION, the options it ignores are ignored, and ASSIGN gives
its fixed values (profiles.json, from TXSeries 9.1's command reference); under "cics-ts" those options are refused
(not implemented)."""
from __future__ import annotations

import datetime as _dt
import struct
from typing import Callable, NamedTuple, NoReturn, Protocol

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
# abend codes" (https://www.ibm.com/docs/en/cics-ts/6.1?topic=codes-aei-abend; AEIO is DUPKEY, ENDFILE is AEIT). The
# queue conditions' codes are CICS TS's AExx pages ("<condition> condition not handled": AEIR NOSPACE, AEIW QZERO,
# AEIZ ITEMERR, AEYH QIDERR; https://www.ibm.com/docs/en/SSGMCP_5.5.0/reference/abend-codes/AExx_abend_codes/AEIR.html
# and its siblings AEIW.html, AEIZ.html, AEYH.html). They are CICS TS's codes: TXSeries 9.1's pages document none.
ABEND_CODES: dict[str, str] = {"NOTFND": "AEIM", "DUPREC": "AEIN", "DUPKEY": "AEIO", "INVREQ": "AEIP",
                               "IOERR": "AEIQ", "NOTOPEN": "AEIS", "ENDFILE": "AEIT", "LENGERR": "AEIV",
                               "MAPFAIL": "AEI9", "PGMIDERR": "AEI0",
                               "NOSPACE": "AEIR",      # never raised here: the in-memory queues have no space limit
                               "QZERO": "AEIW", "ITEMERR": "AEIZ", "QIDERR": "AEYH"}


class RuntimeRefusal(Exception):
    """Marker: the runtime refuses a request it cannot honour (bad argument, missing layout, unsupported option). It is
    a gap or a mistake of the caller, not a task failure: run_task never turns it into an abend."""


class RefusedValue(RuntimeRefusal, ValueError):
    pass


class RefusedLookup(RuntimeRefusal, LookupError):
    pass


class RefusedUnsupported(RuntimeRefusal, NotImplementedError):
    pass


class QueueCondition(Exception):
    """Raised by a TsQueues store: the CICS condition of the request (QIDERR: no such queue; ITEMERR: no such item,
    NEXT past the end, or the queue already holds 32767 items). Cics turns it into the command's response."""

    def __init__(self, condition: str):
        super().__init__(condition)
        self.condition = condition


_MAX_ITEMS = 32767          # "The maximum number of items (32767) is exceeded" (WRITEQ TS ITEMERR)


class TsQueues(Protocol):
    """The temporary storage queues of the application: they outlive a task (a later request, from any task, reads
    what an earlier one wrote; P3 keeps them in its store). Items are numbered from 1 in the order written; each
    queue has a read position: the item last retrieved by any task (0: none yet). A queue name is the one the program
    gives, its trailing blanks dropped. Conditions are raised as QueueCondition. Result.ts reads snapshot() when the
    store has one (optional): name -> {"items": [bytes], "read": the read position}. A write is not undone when
    the task abends: recoverable queues go with the backend's unit of work (P3), not this runtime."""

    def write(self, name: str, data: bytes, item: int | None = None, rewrite: bool = False) -> int:
        """Appends data as the queue's next item (creating the queue) and returns its number; ITEMERR beyond 32767
        items. rewrite: replaces item `item` (QIDERR without the queue, ITEMERR outside it) and returns it."""

    def read(self, name: str, item: int | None = None, next: bool = False) -> tuple[bytes, int]:
        """(the item's data, the number of items): item `item`, or with next the one after the read position; the
        item read becomes the position. QIDERR without the queue, ITEMERR outside it or past the end."""

    def delete(self, name: str) -> None:
        """Deletes the queue, its items and position; QIDERR without it."""

    def last_read(self, name: str) -> int:
        """The read position (0: never read since it was created); QIDERR without the queue."""


class InMemoryTsQueues:
    """TsQueues in memory (tests, one process): queues: name -> items to start with; read: name -> the read position
    of a queue already read (the item last retrieved; 0 or left out: none), at most its number of items."""

    def __init__(self, queues: dict[str, list[bytes]] | None = None, read: dict[str, int] | None = None):
        self._items: dict[str, list[bytes]] = {_name(n): [bytes(x) for x in v] for n, v in (queues or {}).items()}
        self._read: dict[str, int] = {}
        for n, pos in (read or {}).items():
            q = self._items.get(_name(n))
            if q is None or not isinstance(pos, int) or not 0 <= pos <= len(q):
                raise RefusedValue(f"TS queue {n!r}: read position {pos!r} outside its {len(q or [])} items")
            if pos:
                self._read[_name(n)] = pos

    def _queue(self, name: str) -> list[bytes]:
        try:
            return self._items[name]
        except KeyError:
            raise QueueCondition("QIDERR") from None

    def write(self, name: str, data: bytes, item: int | None = None, rewrite: bool = False) -> int:
        if rewrite:
            q = self._queue(name)
            if item is None or not 1 <= item <= len(q):
                raise QueueCondition("ITEMERR")
            q[item - 1] = bytes(data)
            return item
        q = self._items.get(name, [])
        if len(q) >= _MAX_ITEMS:
            raise QueueCondition("ITEMERR")
        q.append(bytes(data))
        self._items[name] = q
        return len(q)

    def read(self, name: str, item: int | None = None, next: bool = False) -> tuple[bytes, int]:
        """The item read becomes the position for NEXT, an ITEM read too: an inference from "the last record
        retrieved (by any task)", which IBM does not state for ITEM."""
        q = self._queue(name)
        n = self._read.get(name, 0) + 1 if next else item
        if n is None or not 1 <= n <= len(q):
            raise QueueCondition("ITEMERR")
        self._read[name] = n
        return q[n - 1], len(q)

    def delete(self, name: str) -> None:
        self._queue(name)
        del self._items[name]
        self._read.pop(name, None)

    def last_read(self, name: str) -> int:
        self._queue(name)
        return self._read.get(name, 0)

    def snapshot(self) -> dict[str, dict]:
        """name -> {"items": its items, "read": its read position}, now."""
        return {n: {"items": list(v), "read": self._read.get(n, 0)} for n, v in self._items.items()}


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


# Exception control (TXSeries 9.1 HANDLE CONDITION, IGNORE CONDITION, HANDLE AID, PUSH HANDLE, POP HANDLE pages;
# https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_handle_condition.html and its siblings
# r_ignore_condition, r_handle_aid, r_push_handle, r_pop_handle, r_push_handle_pop_handle_cmd). What a condition
# entry holds: a label (a routine), _IGNORE (IGNORE CONDITION) or _DEFAULT (named without a label: the default
# action, never ERROR's). NOHANDLE and RESP (it implies NOHANDLE) override HANDLE CONDITION and HANDLE AID (r_nohandle,
# r_resp_resp2). CICS TS: a HANDLE AID label is taken before MAPFAIL's ("MAPFAIL and other exception conditions",
# https://ibm.com/support/knowledgecenter/SSGMCP_5.3.0/com.ibm.cics.ts.applicationprogramming.doc/topics/dfhp31o.html);
# LINK deactivates the caller's HANDLE CONDITIONs and the return reactivates them ("Using the HANDLE CONDITION
# command", https://www.ibm.com/support/knowledgecenter/SSGMCP_5.4.0/applications/designing/dfhp3_exc_handlecondition.html).
_IGNORE = "IGNORE"
_DEFAULT = "DEFAULT"
_MAX_LINK_DEPTH = 32       # this runtime's bound on nested LINK levels (IBM states none here): refused beyond
_MAX_PER_COMMAND = 16       # "No more than 16 conditions [options] are allowed in the same ... command"
# HANDLE AID options -> the attention key (dfh.AID name, the DFHAID constant without DFH) they stand for; PA1-PA3
# and PF1-PF24 are their own names. ANYKEY: "Any PA key, any PF key, or the CLEAR key, but not ENTER".
_AID_OPTIONS = {"CLEAR": "CLEAR", "CLRPARTN": "CLRP", "ENTER": "ENTER", "LIGHTPEN": "PEN", "OPERID": "OPID",
                "TRIGGER": "TRIG", **{f"PA{n}": f"PA{n}" for n in range(1, 4)},
                **{f"PF{n}": f"PF{n}" for n in range(1, 25)}}


def _anykey(aid: str) -> bool:
    return aid == "CLEAR" or (aid[:2] in ("PA", "PF") and aid[2:].isdigit())


class _Handles:
    """The HANDLE CONDITION / IGNORE CONDITION, HANDLE AID and HANDLE ABEND in effect: the set PUSH HANDLE stacks."""

    def __init__(self):
        self.conditions: dict[str, object] = {}      # condition -> label | _IGNORE | _DEFAULT
        self.aids: dict[str, tuple] = {}             # attention key or "ANYKEY" -> (label | None, command number)
        self.abend: Callable[[], None] | None = None


class _Level:
    """One link level: the handles in effect and the sets PUSH HANDLE stacked at this level."""

    def __init__(self):
        self.handles = _Handles()
        self.pushed: list[_Handles] = []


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
    after XCTL, {"transid": ...} after RETURN TRANSID, None otherwise; sends: every send of the run, in order;
    queues: the transient data queues after the run (name -> records); ts: the temporary storage queues after the run
    (the TsQueues store's snapshot(): name -> {"items", "read"}; None when the store has none)."""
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
    ts: dict[str, dict] | None = None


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
    refuse one naming two, and take any other name as it is.
    ts: the temporary storage queues (a TsQueues; None: a new InMemoryTsQueues, for this task only); the caller keeps
    the store across requests. td: the transient data queues defined (TDD) with their records (name -> list of
    bytes), each an intrapartition queue; None: not known (WRITEQ TD appends to any name; READQ TD and DELETEQ TD are
    refused). td_other: the TD queues defined as another kind (extrapartition, remote, ...): WRITEQ TD appends to
    them, READQ TD and DELETEQ TD are refused. td_unknown: the TD queues defined with no known destination type
    (definitions that disagree, or none stated): what the queue is is not known, so every command on it is refused. termid: the terminal id (EIBTRMID, 1-4 characters; P3 gives each web session a stable one, so queues
    named after it stay per user); "" leaves EIBTRMID X'00'."""

    def __init__(self, *, commarea: bytes, aid: str, map_input: dict[str, str], transid: str,
                 layouts: dict[tuple[str, str], MapLayout], clock=None, applid: str = "", sysid: str = "",
                 programs: frozenset[str] = frozenset(), commit=None, encoding: str | None = None,
                 commarea_length: int = 0, profile: dict | str | None = None, definitions: dict | None = None,
                 ts: TsQueues | None = None, td: dict[str, list[bytes]] | None = None, termid: str = "",
                 td_other: frozenset[str] = frozenset(), td_unknown: frozenset[str] = frozenset()):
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
        self._levels: list[_Level] = [_Level()]
        self._aid_commands = 0                       # HANDLE AID commands run: the order of their entries
        self._links: list[str] = []                  # the programs LINKed to, outermost first
        if aid not in dfh.AID:
            raise RefusedValue(f"unknown attention key {aid!r}")
        self.aid, self.map_input, self.transid, self.layouts = aid, dict(map_input), transid, layouts
        self.applid, self.sysid, self.programs, self._commit = applid, sysid, programs, commit
        self._clock = clock or _clock.now
        self._browsing: dict[int, object] = {}     # id(store) -> store, with a browse open
        self._locked: dict[int, tuple[object, object]] = {}    # id(store) -> (store, key) read for update
        if len(transid) > 4:
            raise RefusedValue(f"transaction id {transid!r} is longer than the 4 characters of EIBTRNID")
        passed = bytes(commarea)
        self.commarea = Area.wrap(passed.ljust(max(len(passed), commarea_length), b"\x00"))
        if len(termid) > 4:
            raise RefusedValue(f"terminal id {termid!r} is longer than the 4 characters of EIBTRMID")
        self.ts = InMemoryTsQueues() if ts is None else ts
        self._td_defined = None if td is None else frozenset(_name(n) for n in td)
        self._td_other = frozenset(_name(n) for n in td_other)
        self._td_unknown = frozenset(_name(n) for n in td_unknown)
        self.queues: dict[str, list[bytes]] = {_name(n): [bytes(x) for x in v] for n, v in (td or {}).items()}
        self.sends: list = []
        now = self._clock()
        self.eib = e = new_eib()
        EIB["EIBTIME"].set(e, now.hour * 10000 + now.minute * 100 + now.second)
        EIB["EIBDATE"].set(e, (now.year // 100 - 19) * 100000 + now.year % 100 * 1000 + now.timetuple().tm_yday)
        EIB["EIBTRNID"].set(e, transid)
        if termid:
            EIB["EIBTRMID"].set(e, termid)
        EIB["EIBCALEN"].set(e, len(passed))
        set_text(EIB["EIBAID"].area(e), dfh.AID[aid])

    # -- conditions --------------------------------------------------------------------------------------------
    def _set_resp(self, condition: str, resp: Area | None, resp2: Area | None, code2: int) -> None:
        if not self.raises(condition):
            raise RefusedUnsupported(f"{condition}: the platform never raises it ({self.profile['cics']})")
        value = dfh.RESP[condition]
        EIB["EIBRESP"].set(self.eib, value)
        EIB["EIBRESP2"].set(self.eib, code2)
        if resp is not None:
            _FULLWORD.set(resp, value)
        if resp2 is not None:
            _FULLWORD.set(resp2, code2)

    def _respond(self, condition: str, resp: Area | None = None, resp2: Area | None = None, code2: int = 0,
                 nohandle: bool = False) -> None:
        """Sets EIBRESP/EIBRESP2 and the RESP/RESP2 fields given, then, for a condition other than NORMAL on a
        command with neither RESP nor NOHANDLE (RESP implies NOHANDLE: both deactivate the HANDLE commands for that
        command), what the program said for it: its HANDLE CONDITION label (control goes there), IGNORE CONDITION
        (control returns after the command), or else the default action. The default action is an abend (its AEI
        code); then ERROR's label or IGNORE, when ERROR has one, is taken instead ("unless that action is to
        terminate the task abnormally, in which case the ERROR condition occurs"), except for a condition named
        without a label. A condition whose default action is not known here is refused."""
        self._set_resp(condition, resp, resp2, code2)
        if condition == "NORMAL" or resp is not None or nohandle:
            return
        conds = self._handles.conditions
        action = conds.get(condition)
        if action is _IGNORE:
            return
        if action is not None and action is not _DEFAULT:
            raise _Branch(action)
        if condition not in ABEND_CODES:
            raise RefusedUnsupported(f"no default action (abend code) known for the unhandled condition {condition}")
        error = conds.get("ERROR") if action is None else None
        if error is _IGNORE:
            return
        if error is not None and error is not _DEFAULT:
            raise _Branch(error)
        raise Abend(ABEND_CODES[condition])

    # -- the platform ------------------------------------------------------------------------------------------
    def raises(self, condition: str) -> bool:
        """False for a condition the platform accepts but never raises (TXSeries' list, under cics "txseries")."""
        return self._txseries is None or condition not in self._txseries["never_raised"]["conditions"]

    def ignored(self, form: str, option: str) -> bool:
        """True for an option the platform ignores on that command form (TXSeries' pages, under "txseries")."""
        return self._txseries is not None and option in (self._txseries["forms"].get(form) or {}).get("ignored", ())

    @property
    def _handles(self) -> _Handles:
        return self._levels[-1].handles

    @property
    def _abend_handler(self) -> Callable[[], None] | None:
        return self._handles.abend

    def handled(self) -> frozenset[str]:
        """The conditions HANDLE CONDITION has a label for, in effect at this link level."""
        return frozenset(c for c, a in self._handles.conditions.items() if a is not _IGNORE and a is not _DEFAULT)

    def ignored_conditions(self) -> frozenset[str]:
        """The conditions IGNORE CONDITION ignores, in effect at this link level."""
        return frozenset(c for c, a in self._handles.conditions.items() if a is _IGNORE)

    def handled_aids(self) -> frozenset[str]:
        """The attention keys (dfh.AID names, or ANYKEY) HANDLE AID has a label for, at this link level."""
        return frozenset(k for k, (a, _) in self._handles.aids.items() if a is not None)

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
                    resp2: Area | None = None, nohandle: bool = False) -> None:
        """RECEIVE MAP INTO: the input record from map_input. A field sent gets its text (cut or padded with spaces
        to the field), its length without trailing spaces and a X'00' flag; a field not sent gets length 0 and
        LOW-VALUES. MAPFAIL (INTO unchanged) when CLEAR or a PA key was pressed, or no field was sent. Then, without
        RESP or NOHANDLE, a HANDLE AID label for the key pressed is taken (before MAPFAIL's handling: CICS TS, "MAPFAIL
        and other exception conditions"), else the condition's."""
        lay = self._layout(map, mapset)
        known = {f.name for f in lay.fields}
        unknown = sorted(set(self.map_input) - known)
        if unknown:
            raise RefusedValue(f"map {lay.mapset}.{lay.map} has no field {', '.join(unknown)}")
        if self.aid == "CLEAR" or self.aid.startswith("PA") or not self.map_input:
            return self._input_done("MAPFAIL", resp, resp2, nohandle)
        rec = into.slice(0, lay.input_record_length)
        rec.fill(0)
        for f in lay.fields:
            if f.name in self.map_input:
                data = rec.slice(f.data_at, f.length)
                set_text(data, self.map_input[f.name])
                rec.slice(f.length_at, 2).set_bytes(struct.pack(">h", len(data.string().rstrip(" "))))
        self._input_done("NORMAL", resp, resp2, nohandle)

    def _input_done(self, condition: str, resp, resp2, nohandle: bool) -> None:
        """The end of an input command: the EIB set, then the HANDLE AID label of the key pressed (NOHANDLE, and
        RESP which implies it, override HANDLE AID too: the TXSeries NOHANDLE and RESP pages), else the condition's
        handling."""
        if resp is None and not nohandle:
            label = self._aid_label()
            if label is not None:
                self._set_resp(condition, resp, resp2, 0)
                raise _Branch(label)
        self._respond(condition, resp, resp2, nohandle=nohandle)

    def _aid_label(self):
        """The HANDLE AID label of the key pressed: its own entry (None: taken out) when it was set by the same or a
        later HANDLE AID than ANYKEY (IBM's example: PA1(LAB1) ANYKEY(LAB2) PF10 in one command; "deactivates the
        effect of that option in any previously-issued HANDLE AID"), else ANYKEY's. ANYKEY set by a later command
        than the key's own entry: IBM states neither which one wins, so it is refused."""
        aids = self._handles.aids
        own = aids.get(self.aid)
        anykey = aids.get("ANYKEY") if _anykey(self.aid) else None
        if own is None:
            return anykey[0] if anykey else None
        if anykey is not None and anykey[1] > own[1]:
            raise RefusedUnsupported(f"HANDLE AID: ANYKEY was set after {self.aid}'s own option; IBM does not say "
                                     f"which one is taken")
        return own[0]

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
        self._handles.abend = label

    def handle_abend_cancel(self) -> None:
        """HANDLE ABEND CANCEL."""
        self._handles.abend = None

    def abend(self, abcode: str) -> None:
        """ABEND ABCODE: raises Abend."""
        raise Abend(abcode)

    def refuse(self, text: str, line: int, reason: str, program: str = "") -> NoReturn:
        """Where a command the converted program cannot run stands (one the platform profile does not support, or
        one of a family this runtime does not provide yet; its obligation is reported): raises RefusedUnsupported
        naming the program, the command's source text, its line and the model's reason, so the task stops there
        instead of running on without the command (a refusal, never an abend)."""
        raise RefusedUnsupported(f"{program + ' ' if program else ''}line {line}: {text}: {reason}")

    # -- exception control -------------------------------------------------------------------------------------
    def _condition_name(self, name: str, command: str) -> str | None:
        """The condition a keyword names; None for one the platform accepts and never raises (inert); an unknown
        name is refused."""
        cond = name.upper()
        if not self.raises(cond):
            return None
        if cond not in dfh.RESP:
            raise RefusedValue(f"{command}: unknown condition {cond} (no DFHRESP number known for it)")
        return cond

    @staticmethod
    def _at_most_16(command: str, n: int) -> None:
        if n > _MAX_PER_COMMAND:
            raise RefusedValue(f"{command}: {n} options; IBM allows no more than 16 in one command")

    def handle_condition(self, **labels: Callable[[], None] | None) -> None:
        """HANDLE CONDITION cond(label) ... cond ...: keywords are condition names in lower case (notfnd=, error=);
        a label is the routine control goes to when the condition occurs on a later command without RESP or
        NOHANDLE; None (the condition named without a label) deactivates its HANDLE and the default action is taken
        (ERROR's label is not). It overrides an IGNORE CONDITION of the condition; ERROR(label) takes every other
        condition whose default action is an abend. A condition the platform never raises (TXSeries' list) is
        accepted and inert: nothing is registered. An unknown condition is refused; so are more than 16."""
        self._at_most_16("HANDLE CONDITION", len(labels))
        for name, label in labels.items():
            cond = self._condition_name(name, "HANDLE CONDITION")
            if cond is not None:
                self._handles.conditions[cond] = _DEFAULT if label is None else label

    def ignore_condition(self, *conditions: str) -> None:
        """IGNORE CONDITION cond ...: when one of them occurs, control returns after the command (the EIB set). It
        overrides a HANDLE CONDITION of the condition until the next one; IGNORE of ERROR ignores every condition
        whose default action is an abend. Never-raised conditions are inert; unknown ones and more than 16 are
        refused."""
        self._at_most_16("IGNORE CONDITION", len(conditions))
        for name in conditions:
            cond = self._condition_name(name, "IGNORE CONDITION")
            if cond is not None:
                self._handles.conditions[cond] = _IGNORE

    def handle_aid(self, **labels: Callable[[], None] | None) -> None:
        """HANDLE AID key(label) ... key ...: keywords anykey=, clear=, clrpartn=, enter=, lightpen=, operid=,
        trigger=, pa1=..pa3=, pf1=..pf24=; after an input command (RECEIVE MAP) without RESP or NOHANDLE completes,
        control goes to the label of the key pressed, its own option before ANYKEY (any PA or PF key or CLEAR, not
        ENTER); None (the key named without a label) takes the key out, ANYKEY's too, and control returns after the
        input command. A key's own option set by an earlier HANDLE AID than ANYKEY is refused when that key is
        pressed (IBM does not say which is taken). Keys the platform never raises (TXSeries: LIGHTPEN, OPERID,
        TRIGGER) are inert."""
        self._at_most_16("HANDLE AID", len(labels))
        never = set((self._txseries or {}).get("forms", {}).get("HANDLE AID", {}).get("never_raised", ()))
        self._aid_commands += 1
        for name, label in labels.items():
            opt = name.upper()
            if opt != "ANYKEY" and opt not in _AID_OPTIONS:
                raise RefusedValue(f"HANDLE AID: unknown option {opt}")
            if opt in never:
                continue
            key = "ANYKEY" if opt == "ANYKEY" else _AID_OPTIONS[opt]
            if label is None and key == "ANYKEY":
                self._handles.aids.pop(key, None)
            else:
                self._handles.aids[key] = (label, self._aid_commands)

    def push_handle(self) -> None:
        """PUSH HANDLE: suspends the HANDLE CONDITION, IGNORE CONDITION, HANDLE AID and HANDLE ABEND in effect (the
        default actions are in effect) until the matching POP HANDLE at this link level."""
        lvl = self._levels[-1]
        lvl.pushed.append(lvl.handles)
        lvl.handles = _Handles()
        self._respond("NORMAL")

    def pop_handle(self) -> None:
        """POP HANDLE: restores the set the last PUSH HANDLE at this link level suspended; INVREQ (default: abend
        AEIP) when there is none (a PUSH made before a LINK is not this level's)."""
        lvl = self._levels[-1]
        if not lvl.pushed:
            return self._respond("INVREQ")
        lvl.handles = lvl.pushed.pop()
        self._respond("NORMAL")

    def link(self, new_program: Callable[[], object], program: str, commarea: Area | None = None,
             length: int | None = None) -> None:
        """LINK PROGRAM [COMMAREA [LENGTH]]: new_program() builds a fresh object of the linked program (its
        collaborator factory) and its run() is run at the next logical level; program: the PROGRAM name (for
        messages). A fresh object per LINK: "On each entry to the linked subprogram, a new initialized copy of its
        WORKING-STORAGE SECTION is provided" (CICS TS, "Rules for calling subprograms"; TXSeries' pages do not say
        otherwise). TXSeries' LINK page: "The linked-to program operates independently of the program that issues
        the LINK command with regard to handling conditions, attention identifiers, and abends" (an implied PUSH
        HANDLE, popped on its return: "The PUSH HANDLE and POP HANDLE commands"); COMMAREA: "a pointer to the data
        area is passed" (the linked program's DFHCOMMAREA is the caller's area, LENGTH bytes of it; a negative LENGTH
        is taken as zero; LENGTH beyond the area is refused); a RETURN in it returns "at the next sequential
        executable instruction". A HANDLE CONDITION / HANDLE AID branch of the linked program runs its label at its
        level. The EIB (one per task): EIBCALEN is the passed length while the linked program runs ("EIBCALEN:
        length of the communication area passed to the application program", CICS TS "EIB fields") and the
        caller's again after it; EIBRESP / EIBRESP2 are then the LINK command's (NORMAL, 0: they hold "the RESP
        condition that has been raised" by the last command, the LINK). The other fields this runtime sets
        (EIBTIME, EIBDATE, EIBTRNID, EIBAID) are the task's and no command changes them; the ones it never sets
        (EIBFN, EIBRCODE, EIBDS, EIBREQID, EIBRSRCE, ...) stay X'00'. An abend in the linked program goes up to the
        caller ("You can use the HANDLE ABEND command to deal with abnormal terminations in other link levels").
        Refused: XCTL or RETURN TRANSID / COMMAREA from the linked program and an abend in it while it has its own
        HANDLE ABEND exit (not implemented), and LINK levels nested deeper than 32 (this runtime's limit, not IBM's;
        the refusal names the chain)."""
        if len(self._links) >= _MAX_LINK_DEPTH:
            raise RefusedUnsupported(f"LINK {_name(program)}: more than {_MAX_LINK_DEPTH} nested LINK levels "
                                     f"({' > '.join(self._links)})")
        if commarea is None:
            passed = Area.of(0)
        else:
            n = len(commarea) if length is None else max(length, 0)
            if n > len(commarea):
                raise RefusedValue(f"LINK LENGTH({n}) beyond the {len(commarea)} bytes of COMMAREA")
            passed = commarea.slice(0, n)
        saved = self.commarea, EIB["EIBCALEN"].int_value(self.eib)
        self.commarea = passed
        EIB["EIBCALEN"].set(self.eib, len(passed))
        self._levels.append(_Level())
        self._links.append(_name(program))
        try:
            body = new_program().run
            while True:
                try:
                    body()
                    break
                except _Branch as b:
                    body = b.label
                except Transfer as t:
                    if t.program or t.transid or t.commarea:
                        raise RefusedUnsupported(f"{t} from a LINKed program: not implemented") from None
                    break
                except Abend:
                    if self._handles.abend is not None:
                        raise RefusedUnsupported("an abend in a LINKed program with its own HANDLE ABEND exit: "
                                                 "not implemented") from None
                    raise
        finally:
            self._levels.pop()
            self._links.pop()
            self.commarea = saved[0]
            EIB["EIBCALEN"].set(self.eib, saved[1])
        self._respond("NORMAL")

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

    # -- temporary storage and transient data queues ----------------------------------------------------------
    # TXSeries 9.1 WRITEQ TS, READQ TS, DELETEQ TS, READQ TD, DELETEQ TD pages
    # (https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/r_writeq_ts.html and its siblings
    # r_readq_ts, r_deleteq_ts, r_readq_td, r_deleteq_td); CICS TS 5.6 where marked (commands-api dfhp4_writeqts,
    # dfhp4_readqts, dfhp4_readqtd: https://www.ibm.com/docs/en/SSGMCP_5.6.0/reference-applications/commands-api/).
    # LENGTH left out in COBOL: "the translator can set the value of particular lengths ... optional in programs that
    # specify data areas" (TXSeries r_length): FROM's and (READQ TS; READQ TD on CICS TS) INTO's length. ITEM, LENGTH
    # (READQ) and NUMITEMS are 16-bit binary data areas, given as (bytes, declared type): read and written through
    # the field codec of that type (COMP big-endian, COMP-5 in the profile's byte order). SYSID (a remote region) has
    # no parameter: such a command is reported.
    def _queue_name(self, command: str, queue, qname, resp, resp2, nohandle) -> str | None:
        """The TS queue name QUEUE (1-8 characters) or QNAME (1-16) gives: a literal, or an item's bytes as they are,
        trailing blanks dropped ("If the name has less than 8 characters, you must still use an 8-character field,
        padded with blanks"). Binary zeros only: INVREQ on CICS TS ("a queue name that consists solely of binary
        zeros"; None returned after the response), not allowed on TXSeries ("cannot consist solely of binary zeros":
        refused)."""
        if (queue is None) == (qname is None):
            raise RefusedValue(f"{command}: one of QUEUE and QNAME")
        raw, limit, opt = (queue, 8, "QUEUE") if queue is not None else (qname, 16, "QNAME")
        text = raw.bytes().decode("latin-1") if isinstance(raw, Area) else str(raw)
        name = _name(text)
        if len(name) > limit:
            raise RefusedValue(f"{command} {opt}({name!r}): {len(name)} characters before the trailing blanks; IBM "
                               f"gives {opt} 1-{limit} (a field longer than {limit} bytes holds more than the name)")
        if not name.strip("\x00"):
            if self._txseries is not None:
                raise RefusedValue(f"{command}: a queue name of binary zeros is not allowed (TXSeries)")
            self._respond("INVREQ", resp, resp2, nohandle=nohandle)
            return None
        return name

    @staticmethod
    def _binary(command: str, option: str, x) -> tuple[Area, Field]:
        """An option's 16-bit binary field: (its bytes, its declared type, e.g. "PIC S9(4) COMP") -> (bytes, Field).
        Bare bytes are refused: without the declared type their byte order is not known."""
        if not (isinstance(x, tuple) and len(x) == 2 and isinstance(x[0], Area) and isinstance(x[1], str)):
            raise RefusedValue(f"{command} {option}: give (the field's bytes, its declared type); without the "
                               f"declared type the byte order is not known")
        area, decl = x
        f = Field(decl, 0, len(area))
        if len(area) != 2 or not f.pic.is_numeric:
            raise RefusedValue(f"{command} {option}: a 16-bit binary field, not {decl} ({len(area)} bytes)")
        return area, f

    def _get(self, command: str, option: str, x) -> int:
        area, f = self._binary(command, option, x)
        return f.int_value(area)

    def _put(self, command: str, option: str, x, v: int) -> None:
        area, f = self._binary(command, option, x)
        f.set(area, v)

    def _queue_respond(self, call, resp, resp2, nohandle):
        """call() on the TsQueues store: its result, or None after the response to the QueueCondition it raised."""
        try:
            return call()
        except QueueCondition as q:
            self._respond(q.condition, resp, resp2, nohandle=nohandle)
            return None

    def writeq_ts(self, *, from_: Area | bytes, queue: Area | str | None = None, qname: Area | str | None = None,
                  length: int | None = None, item: tuple | None = None, rewrite=False, numitems: tuple | None = None,
                  main=False, auxiliary=False, nosuspend=False, resp: Area | None = None, resp2: Area | None = None,
                  nohandle=False) -> None:
        """WRITEQ TS QUEUE | QNAME FROM [LENGTH] [ITEM] [REWRITE] [NUMITEMS] [MAIN | AUXILIARY] [NOSUSPEND]: writes
        the data as the queue's next item, creating the queue ("If the record starts a new queue, the item number
        assigned is 1; subsequent item numbers follow on sequentially"); ITEM receives that number, NUMITEMS the
        items "now in the queue" (CICS TS). REWRITE overwrites item ITEM (needed: "If the REWRITE option is
        specified, the ITEM option must also be specified"; NUMITEMS "is not valid if REWRITE is specified", CICS
        TS): QIDERR without the queue, ITEMERR outside it. LENGERR for data of zero length (LENGTH of zero or less,
        or FROM of no bytes) and beyond 32763 on CICS TS; ITEMERR past 32767 items. MAIN / AUXILIARY name the
        storage, which the store keeps as one; NOSPACE never occurs here (no storage limit), so NOSUSPEND changes
        nothing. A write is not undone when the task abends: recoverable queues (TXSeries TSD RecoverFlag) go with
        the backend's unit of work (P3), not this runtime."""
        command = "WRITEQ TS"
        if main and auxiliary:
            raise RefusedValue(f"{command}: MAIN and AUXILIARY are alternatives")
        if rewrite and item is None:
            raise RefusedValue(f"{command} REWRITE: ITEM must also be given")
        if rewrite and numitems is not None:
            raise RefusedValue(f"{command}: NUMITEMS is not valid with REWRITE")
        for opt, a in (("ITEM", item), ("NUMITEMS", numitems)):
            if a is not None:
                self._binary(command, opt, a)
        name = self._queue_name(command, queue, qname, resp, resp2, nohandle)
        if name is None:
            return
        if length is not None and length <= 0:
            return self._respond("LENGERR", resp, resp2, nohandle=nohandle)
        data = _bytes(from_, length)
        if not data or (self._txseries is None and len(data) > 32763):
            return self._respond("LENGERR", resp, resp2, nohandle=nohandle)   # CICS TS: "greater than 32763"
        at = self._get(command, "ITEM", item) if rewrite else None
        n = self._queue_respond(lambda: self.ts.write(name, data, item=at, rewrite=rewrite), resp, resp2, nohandle)
        if n is None:
            return
        if item is not None and not rewrite:
            self._put(command, "ITEM", item, n)
        if numitems is not None:
            self._put(command, "NUMITEMS", numitems, n)     # appended: its number is the count of items
        self._respond("NORMAL", resp, resp2, nohandle=nohandle)

    def _read_length(self, command: str, into: Area, length) -> int:
        """The most INTO takes: LENGTH's value (refused beyond INTO), INTO's length without it."""
        if length is None:
            return len(into)
        n = self._get(command, "LENGTH", length)
        if n > len(into):
            raise RefusedValue(f"{command} LENGTH({n}) beyond the {len(into)} bytes of INTO")
        return n

    def _deliver(self, command: str, data: bytes, into: Area, most: int, length) -> str:
        """The record into INTO (the rest of INTO unchanged), cut to `most` bytes; LENGTH set to its whole length
        ("set to the original length of the record (before any truncation)"); LENGERR when it was cut."""
        n = min(len(data), most)
        into.slice(0, n).set_bytes(data[:n])
        if length is not None:
            self._put(command, "LENGTH", length, len(data))
        return "LENGERR" if len(data) > most else "NORMAL"

    def readq_ts(self, *, into: Area, queue: Area | str | None = None, qname: Area | str | None = None,
                 length: tuple | None = None, item: int | None = None, next=False, numitems: tuple | None = None,
                 resp: Area | None = None, resp2: Area | None = None, nohandle=False) -> None:
        """READQ TS QUEUE | QNAME INTO [LENGTH] [ITEM | NEXT] [NUMITEMS]: item ITEM, or with NEXT "the next
        sequential logical record that follows the last record retrieved (by any task)" (the position is the
        store's; an ITEM read moves it too: this runtime reads an ITEM read as a retrieval, IBM does not say it
        outright). Neither ITEM nor NEXT: NEXT, IBM's stated default (CICS TS: "the NEXT (default) option"; TXSeries:
        ITEMERR for an item "specified or implied"). The first NEXT of a queue never read: CICS TS reads item 1
        ("NEXT starts at the first record"), TXSeries raises ITEMERR ("If this is the first time the queue has been
        read on a READQ TS NEXT command"). QIDERR without the queue; ITEMERR for an item outside it or NEXT past the
        end. A record longer than LENGTH (INTO's length without it) is cut, LENGTH gets its length and LENGERR
        occurs; a negative LENGTH is zero on TXSeries ("zero is assumed"), refused on CICS TS (its page does not say).
        NUMITEMS gets the number of items only when the command completes normally: CICS TS's rule ("set only when
        the command completes normally"), applied under txseries too (TXSeries' page does not say)."""
        command = "READQ TS"
        if item is not None and next:
            raise RefusedValue(f"{command}: ITEM and NEXT are alternatives")
        if item is None:
            next = True
        if numitems is not None:
            self._binary(command, "NUMITEMS", numitems)
        most = self._read_length(command, into, length)
        if most < 0:
            if self._txseries is None:
                raise RefusedUnsupported(f"{command} LENGTH({most}): a negative length (CICS TS's page does not say)")
            most = 0
        name = self._queue_name(command, queue, qname, resp, resp2, nohandle)
        if name is None:
            return
        if next and self._txseries is not None:
            pos = self._queue_respond(lambda: self.ts.last_read(name), resp, resp2, nohandle)
            if pos is None:
                return
            if pos == 0:
                return self._respond("ITEMERR", resp, resp2, nohandle=nohandle)
        got = self._queue_respond(lambda: self.ts.read(name, item=item, next=next), resp, resp2, nohandle)
        if got is None:
            return
        data, count = got
        condition = self._deliver(command, data, into, most, length)
        if condition == "NORMAL" and numitems is not None:
            self._put(command, "NUMITEMS", numitems, count)
        self._respond(condition, resp, resp2, nohandle=nohandle)

    def deleteq_ts(self, *, queue: Area | str | None = None, qname: Area | str | None = None,
                   resp: Area | None = None, resp2: Area | None = None, nohandle=False) -> None:
        """DELETEQ TS QUEUE | QNAME: "deletes all the temporary data that is associated with" the queue; QIDERR
        without it."""
        name = self._queue_name("DELETEQ TS", queue, qname, resp, resp2, nohandle)
        if name is None:
            return
        if self._queue_respond(lambda: self.ts.delete(name) or True, resp, resp2, nohandle):
            self._respond("NORMAL", resp, resp2, nohandle=nohandle)

    def _td_name(self, command: str, queue) -> str:
        """A TD queue name: up to four characters ("the symbolic name, up to four characters"). A queue defined with
        no known destination type (td_unknown) is refused: what the command does on it is not known."""
        name = _name(queue.bytes().decode("latin-1") if isinstance(queue, Area) else str(queue))
        if not 1 <= len(name) <= 4:
            raise RefusedValue(f"{command} QUEUE({name!r}): IBM gives 1-4 characters")
        if name in self._td_unknown:
            raise RefusedLookup(f"{command} {name}: the queue's definitions give no known destination type (they "
                                f"disagree, or state none): what the command does on it is not known")
        return name

    def _td_queue(self, command: str, name: str, resp, resp2, nohandle) -> list[bytes] | None:
        """The defined intrapartition queue's records; QIDERR (None returned) for a name the definitions do not
        hold; a defined queue that is not intrapartition (extrapartition, remote or of an unknown destination type:
        td_other) is refused (not implemented)."""
        if self._td_defined is None:
            raise RefusedLookup(f"{command} {name}: the TD queue definitions are not given (Cics td=): whether the "
                                f"queue is defined, and what it holds, is not known")
        if name in self._td_other:
            raise RefusedUnsupported(f"{command} {name}: the queue is defined but not as an intrapartition one: not "
                                     f"implemented")
        if name not in self._td_defined:
            self._respond("QIDERR", resp, resp2, nohandle=nohandle)
            return None
        return self.queues.setdefault(name, [])

    def writeq_td(self, queue: Area | str, from_: Area, length: int | None = None, resp: Area | None = None,
                  resp2: Area | None = None) -> None:
        """WRITEQ TD QUEUE FROM [LENGTH]: appends the bytes to the queue of that name (Result.queues). With the
        queue definitions given (td, td_other), a name they do not hold is QIDERR."""
        name = self._td_name("WRITEQ TD", queue)
        if self._td_defined is not None and name not in self._td_defined and name not in self._td_other:
            return self._respond("QIDERR", resp, resp2)
        self.queues.setdefault(name, []).append(_bytes(from_, length))
        self._respond("NORMAL", resp, resp2)

    def readq_td(self, queue: Area | str, *, into: Area, length: tuple | None = None, nosuspend=False,
                 resp: Area | None = None, resp2: Area | None = None, nohandle=False) -> None:
        """READQ TD QUEUE INTO [LENGTH] [NOSUSPEND]: the queue's first record, which is removed ("each record can be
        read only once and CICS logically deletes the record from the queue": the queues are intrapartition ones);
        QZERO when the queue "is empty or the end of the queue has been reached", QIDERR when it is not defined. A
        record longer than LENGTH is cut, LENGTH gets its length, LENGERR. LENGTH left out: TXSeries raises LENGERR
        ("The LENGTH option is omitted for a READQ TD INTO operation that involves an intrapartition queue"; r_length
        sets only "particular lengths"), the record left in the queue (the page does not say it is read); CICS TS takes
        INTO's length (the translator's). A LENGTH below zero: TXSeries "If the value that is specified is less than
        zero, zero is assumed" (then the record is truncated, LENGERR); CICS TS LENGERR "and the queue will not be
        read", and zero LENGERR "and the queue will be read". QBUSY (another task writing) never occurs here (one task
        at a time), so NOSUSPEND changes nothing."""
        command = "READQ TD"
        name = self._td_name(command, queue)
        records = self._td_queue(command, name, resp, resp2, nohandle)
        if records is None:
            return
        if length is None and self._txseries is not None:
            return self._respond("LENGERR", resp, resp2, nohandle=nohandle)
        most = self._read_length(command, into, length)
        if most < 0:
            if self._txseries is None:
                return self._respond("LENGERR", resp, resp2, nohandle=nohandle)
            most = 0
        if not records:
            return self._respond("QZERO", resp, resp2, nohandle=nohandle)
        condition = self._deliver(command, records.pop(0), into, most, length)
        self._respond("LENGERR" if most == 0 else condition, resp, resp2, nohandle=nohandle)

    def deleteq_td(self, queue: Area | str, *, resp: Area | None = None, resp2: Area | None = None,
                   nohandle=False) -> None:
        """DELETEQ TD QUEUE: "deletes all the transient data that is associated with an intrapartition queue" (the
        queue stays defined); QIDERR when it is not defined; a queue defined as another kind is refused ("You cannot
        use this command to delete an extrapartition transient data queue": the condition is not stated)."""
        name = self._td_name("DELETEQ TD", queue)
        records = self._td_queue("DELETEQ TD", name, resp, resp2, nohandle)
        if records is None:
            return
        records.clear()
        self._respond("NORMAL", resp, resp2, nohandle=nohandle)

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
                      queues={q: list(items) for q, items in self.queues.items()}, sends=list(self.sends),
                      ts=self.ts.snapshot() if hasattr(self.ts, "snapshot") else None)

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
    ends the task normally, an abend in it ends the task with that code (a Python error there propagates); the exit
    runs at the level that set it (the task's first: a linked program's own exit is refused by link), so a condition
    it raises takes that level's HANDLE CONDITION, and a label it branches to runs in place of the rest of the exit. The task's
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
