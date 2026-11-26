# Runtime `runtime.cobol` (Python)

Generated from the sources by tools/runtime_api.py. Converted code calls these; it never re-implements
them. Package: `<package>.runtime.cobol` (import names from it, e.g. `from <package>.runtime.cobol import Area, Field`).

COBOL runtime: storage, numeric codecs, arithmetic, MOVE and editing, CICS and the intrinsic functions. Its rules are IBM COBOL's (COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4 where a function is marked), checked against GnuCOBOL (-std=ibm -fsign=EBCDIC) as the oracle the recorded cases run on; Micro Focus COBOL's where the platform profile's dialect is "mf" and a function says so. The platform profile of a run (profiles: code page, CICS flavour, locale, ARITH, number storage) is the application's, from model.json; numbers are stored as its `numbers` say (num: sign, TRUNC, COMP-5), checked against GnuCOBOL's matching modes (vectors/numbers.json).

### module `area`
Bytes of storage: a whole record or a view of part of one. Views share the bytes (REDEFINES, groups).
- class `Area`
  - `__init__(self, buf: bytearray, off: int=0, length: int | None=None)`
  - `of(cls, length: int) -> 'Area'` — New storage of `length` bytes, every byte X'00' (storage no VALUE sets, as the oracle compiles).
  - `wrap(cls, data: bytes) -> 'Area'`
  - `text(cls, s: str) -> 'Area'`
  - `slice(self, offset: int, length: int) -> 'Area'`
  - `get(self, i: int) -> int`
  - `put(self, i: int, b: int) -> None`
  - `bytes(self) -> bytes`
  - `set_bytes(self, data: bytes) -> None`
  - `fill(self, b: int) -> None`
  - `spaces(self) -> None`
  - `move_from(self, src: 'Area') -> None` — Group move: the source bytes, cut or padded with spaces on the right.
  - `string(self) -> str`
- class `NoLayout` — The bytes of a record the model gives no layout for (its binary items take another size under the platform profile, numbers.binary_size, and that layout is not computed): any use of it (a field, its bytes, a MOVE of the record, a view over it) is refused, naming why; the unit's other items work.
  - `__init__(self, why: str)`

### module `arith`
Storing an arithmetic result (COMPUTE, ADD, ... [ROUNDED] [ON SIZE ERROR]) as GnuCOBOL -std=ibm does. A BINARY target's size error follows the platform profile's trunc (num): std, the value has more digits than its PICTURE (GnuCOBOL -fbinary-truncate); bin, it does not fit its bytes (GnuCOBOL -fno-binary-truncate); opt, a value beyond the PICTURE is refused without ON SIZE ERROR (with it the target keeps its value, which is defined). Under bin and for COMP-5 targets the size error follows IBM's rule under dialect ibm (AIX Language Reference p. 295: for BINARY, COMP, COMP-4 and COMP-5 results "the largest value that the resultant data item can contain is the value implied by the item's decimal PICTURE character-string, regardless of the TRUNC compiler option"), not GnuCOBOL's (the bytes: the recorded vectors where they differ are listed in python-test/divergences.json); under dialect mf a value between the PICTURE's limit and the bytes' is refused (num.fits). The value stored is the same either way.
- class `Result(NamedTuple)` — The value the target holds after the statement, and whether the result did not fit (a size error).
  - `value: Decimal`
  - `size_error: bool`
- `fit(v, p: Pic, rounded: bool) -> Result` — ROUNDED rounds half away from zero; otherwise the excess fraction is dropped.
- `store(a: Area, p: Pic, v, rounded: bool=False) -> bool` — Statement without ON SIZE ERROR: the target gets the truncated value; returns the size error.
- `store_on_size_error(a: Area, p: Pic, v, rounded: bool=False) -> bool` — Statement with ON SIZE ERROR: on a size error the target keeps its value (AIX Language Reference p. 296: "the value of the resultant identifier affected by the size error is not altered"), so no truncated value is made; returns the size error.

### module `cics`
EXEC CICS for a translated CICS program run once per request: the task context (EIB, commarea), BMS screens (RECEIVE MAP, SEND MAP, SEND TEXT, plain SEND), navigation (XCTL, RETURN), temporary storage queues (a TsQueues store the caller keeps across requests; its writes are not rolled back when the task abends: recoverable queues go with the backend's unit of work, P3) and transient data queues, and the Result of the run. A condition (EIBRESP not NORMAL) goes to the command's RESP field when one is given; without RESP it is an Abend named after the condition, as CICS abends a task that does not handle it (ABEND_CODES: CICS TS's AEIx / AEYx codes, as TXSeries 9.1's pages document none), unless exception control says otherwise (HANDLE CONDITION, IGNORE CONDITION, HANDLE AID, PUSH HANDLE / POP HANDLE, per link level: Cics.link). Python errors are never turned into conditions. Text is stored as the runtime stores it (latin-1 characters, the ones the source declares; EIBAID holds dfh.AID's character). Result.attributes give the code of each attribute and colour character on the application's platform: its byte in the task's encoding (the platform profile's: code page 037, the IBM EBCDIC one, under zos) in hex, e.g. DFHRED "2" -> "F2", DFHBMPRF "/" -> "61" (with encoding "latin-1", an ASCII platform: "32", "2F"); X'00' (LOW-VALUES) is left out. The profile's `cics` flavour decides what the platform does: under "txseries" the conditions TXSeries never raises are inert in HANDLE CONDITION, the options it ignores are ignored, and ASSIGN gives its fixed values (profiles.json, from TXSeries 9.1's command reference); under "cics-ts" those options are refused (not implemented).
- `EIB: dict[str, Field]`
- `EIB_LENGTH: int`
- `ABEND_CODES: dict[str, str]`
- class `RuntimeRefusal(Exception)` — Marker: the runtime refuses a request it cannot honour (bad argument, missing layout, unsupported option). It is a gap or a mistake of the caller, not a task failure: run_task never turns it into an abend.
- class `RefusedValue(RuntimeRefusal, ValueError)`
- class `RefusedLookup(RuntimeRefusal, LookupError)`
- class `RefusedUnsupported(RuntimeRefusal, NotImplementedError)`
- class `QueueCondition(Exception)` — Raised by a TsQueues store: the CICS condition of the request (QIDERR: no such queue; ITEMERR: no such item, NEXT past the end, or the queue already holds 32767 items). Cics turns it into the command's response.
  - `__init__(self, condition: str)`
- class `TsQueues(Protocol)` — The temporary storage queues of the application: they outlive a task (a later request, from any task, reads what an earlier one wrote; P3 keeps them in its store). Items are numbered from 1 in the order written; each queue has a read position: the item last retrieved by any task (0: none yet). A queue name is the one the program gives, its trailing blanks dropped. Conditions are raised as QueueCondition. Result.ts reads snapshot() when the store has one (optional): name -> {"items": [bytes], "read": the read position}. A write is not undone when the task abends: recoverable queues go with the backend's unit of work (P3), not this runtime.
  - `write(self, name: str, data: bytes, item: int | None=None, rewrite: bool=False) -> int` — Appends data as the queue's next item (creating the queue) and returns its number; ITEMERR beyond 32767 items. rewrite: replaces item `item` (QIDERR without the queue, ITEMERR outside it) and returns it.
  - `read(self, name: str, item: int | None=None, next: bool=False) -> tuple[bytes, int]` — (the item's data, the number of items): item `item`, or with next the one after the read position; the item read becomes the position. QIDERR without the queue, ITEMERR outside it or past the end.
  - `delete(self, name: str) -> None` — Deletes the queue, its items and position; QIDERR without it.
  - `last_read(self, name: str) -> int` — The read position (0: never read since it was created); QIDERR without the queue.
- class `InMemoryTsQueues` — TsQueues in memory (tests, one process): queues: name -> items to start with; read: name -> the read position of a queue already read (the item last retrieved; 0 or left out: none), at most its number of items.
  - `__init__(self, queues: dict[str, list[bytes]] | None=None, read: dict[str, int] | None=None)`
  - `write(self, name: str, data: bytes, item: int | None=None, rewrite: bool=False) -> int`
  - `read(self, name: str, item: int | None=None, next: bool=False) -> tuple[bytes, int]` — The item read becomes the position for NEXT, an ITEM read too: an inference from "the last record retrieved (by any task)", which IBM does not state for ITEM.
  - `delete(self, name: str) -> None`
  - `last_read(self, name: str) -> int`
  - `snapshot(self) -> dict[str, dict]` — name -> {"items": its items, "read": its read position}, now.
- `new_eib() -> Area` — A DFHEIBLK area with every byte X'00'.
- class `Transfer(Exception)` — XCTL or RETURN: ends the program's run; the handler result names what runs next and the commarea it gets.
  - `__init__(self, program: str | None=None, transid: str | None=None, commarea: bytes=b'')`
- class `Abend(Exception)` — The task abends with `code` (an ABCODE, or the name of a condition no RESP handled).
  - `__init__(self, code: str)`
- class `MapField(NamedTuple)` — A field of a BMS map, as byte offsets in its symbolic records: NAMEL (halfword length), NAMEA (attribute, redefining NAMEF), NAMEI (input data) in the input record; NAMEO and NAMEC (colour, when the map has it) in the output record, which redefines the input one (offsets from the start of either).
  - `name: str`
  - `length_at: int`
  - `attr_at: int`
  - `data_at: int`
  - `length: int`
  - `out_at: int`
  - `color_at: int | None`
- class `MapLayout(NamedTuple)`
  - `map: str`
  - `mapset: str`
  - `input_record_length: int`
  - `output_record_length: int`
  - `fields: tuple[MapField, ...]`
- class `Result(NamedTuple)` — What a handler run gives back. screen: "<MAPSET>.<MAP>" or "TERMINAL" for the last send (None without one); map_output, attributes and cursor: of that SEND MAP; message: of that SEND TEXT / SEND; next: {"program": ...} after XCTL, {"transid": ...} after RETURN TRANSID, None otherwise; sends: every send of the run, in order; queues: the transient data queues after the run (name -> records); ts: the temporary storage queues after the run (the TsQueues store's snapshot(): name -> {"items", "read"}; None when the store has none).
  - `screen: str | None`
  - `map_output: dict[str, str]`
  - `attributes: dict[str, dict[str, str]]`
  - `cursor: str | None`
  - `message: str | None`
  - `next: dict | None`
  - `commarea: bytes`
  - `abend: str | None`
  - `queues: dict[str, list[bytes]]`
  - `sends: list`
  - `ts: dict[str, dict] | None`
- class `Cics` — One CICS task: the request's commarea, attention key (aid: "ENTER", "CLEAR", "PF1".."PF24", "PA1".."PA3", or another dfh.AID name), screen input (map_input: field name -> text, the fields the terminal sent, named as the screen document names them) and transaction id. layouts: (map, mapset) -> MapLayout. clock: a callable giving the task's datetime (default: the runtime clock). commit: an object with commit() and rollback(), or None. commarea_length: the length the program declares its DFHCOMMAREA with: the area is the passed bytes then X'00' up to that length (the program reads LOW-VALUES beyond EIBCALEN, never an error); EIBCALEN stays the passed length, and RETURN / XCTL pass only what their COMMAREA and LENGTH say. profile: the platform profile (model.json `platform_profile`, or a built-in name "zos" / "aix"); None: the run's (profiles.current(), zos unless the handlers set one). encoding: the code page (a Python codec name) the attribute codes of Result are given in; None: the profile's ("cp037" under zos, "latin-1" under aix). definitions: the program definitions (handlers.PROGRAM_DEFINITIONS, from model.json `program_definitions`): name -> {"program": the program it names, or None; "conflict": [...] when it names two}: XCTL and INQUIRE PROGRAM go to the program a definition names, take one naming none as a program not available (PGMIDERR), refuse one naming two, and take any other name as it is. ts: the temporary storage queues (a TsQueues; None: a new InMemoryTsQueues, for this task only); the caller keeps the store across requests. td: the transient data queues defined (TDD) with their records (name -> list of bytes), each an intrapartition queue; None: not known (WRITEQ TD appends to any name; READQ TD and DELETEQ TD are refused). td_other: the TD queues defined as another kind (extrapartition, remote, ...): WRITEQ TD appends to them, READQ TD and DELETEQ TD are refused. td_unknown: the TD queues defined with no known destination type (definitions that disagree, or none stated): what the queue is is not known, so every command on it is refused. termid: the terminal id (EIBTRMID, 1-4 characters; P3 gives each web session a stable one, so queues named after it stay per user); "" leaves EIBTRMID X'00'.
  - `__init__(self, *, commarea: bytes, aid: str, map_input: dict[str, str], transid: str, layouts: dict[tuple[str, str], MapLayout], clock=None, applid: str='', sysid: str='', programs: frozenset[str]=frozenset(), commit=None, encoding: str | None=None, commarea_length: int=0, profile: dict | str | None=None, definitions: dict | None=None, ts: TsQueues | None=None, td: dict[str, list[bytes]] | None=None, termid: str='', td_other: frozenset[str]=frozenset(), td_unknown: frozenset[str]=frozenset())`
  - `raises(self, condition: str) -> bool` — False for a condition the platform accepts but never raises (TXSeries' list, under cics "txseries").
  - `ignored(self, form: str, option: str) -> bool` — True for an option the platform ignores on that command form (TXSeries' pages, under "txseries").
  - `handled(self) -> frozenset[str]` — The conditions HANDLE CONDITION has a label for, in effect at this link level.
  - `ignored_conditions(self) -> frozenset[str]` — The conditions IGNORE CONDITION ignores, in effect at this link level.
  - `handled_aids(self) -> frozenset[str]` — The attention keys (dfh.AID names, or ANYKEY) HANDLE AID has a label for, at this link level.
  - `program_for(self, name: str) -> str | None` — The program an XCTL or INQUIRE PROGRAM of `name` reaches: the one its program definition names; None for a definition naming no program the model holds (the program is not available: PGMIDERR, as for a program the model does not know); a definition naming two programs is refused (nothing is chosen); any other name is that program. (A LINK stays the call the model resolved to its program.)
  - `receive_map(self, map: str, mapset: str, into: Area, resp: Area | None=None, resp2: Area | None=None, nohandle: bool=False) -> None` — RECEIVE MAP INTO: the input record from map_input. A field sent gets its text (cut or padded with spaces to the field), its length without trailing spaces and a X'00' flag; a field not sent gets length 0 and LOW-VALUES. MAPFAIL (INTO unchanged) when CLEAR or a PA key was pressed, or no field was sent. Then, without RESP or NOHANDLE, a HANDLE AID label for the key pressed is taken (before MAPFAIL's handling: CICS TS, "MAPFAIL and other exception conditions"), else the condition's.
  - `send_map(self, map: str, mapset: str, from_: Area | None=None, *, erase=False, freekb=False, cursor: int | bool | None=None, maponly=False, dataonly=False, eraseaup=False, alarm=False, resp: Area | None=None) -> None` — SEND MAP [FROM]: records the output record's fields (those not all LOW-VALUES, trailing LOW-VALUES dropped), their attribute and colour characters (those not X'00', as hex codes in the task's encoding) and the cursor. cursor=True is the bare CURSOR option (symbolic positioning: the first field whose length holds -1); CURSOR(position) needs screen positions the layout does not carry and is refused. MAPONLY sends the map's own constants only.
  - `send_text(self, from_: Area | bytes, length: int | None=None, *, erase=False, freekb=False) -> None` — SEND TEXT FROM [LENGTH]: a terminal message (right-trimmed of spaces and LOW-VALUES).
  - `send(self, from_: Area | bytes, length: int | None=None, *, erase=False, nohandle=False) -> None` — Plain SEND FROM [LENGTH]: a terminal message, as SEND TEXT; it raises no condition here, so NOHANDLE changes nothing.
  - `xctl(self, program: str, commarea: Area | None=None, length: int | None=None) -> None` — XCTL PROGRAM [COMMAREA [LENGTH]]: control passes to program; raises Transfer. A program the handlers do not know (when `programs` is not empty) is the condition PGMIDERR (HANDLE CONDITION label, else abend AEI0).
  - `return_(self, transid: str | None=None, commarea: Area | None=None, length: int | None=None) -> None` — RETURN [TRANSID [COMMAREA [LENGTH]]]: the task ends; the terminal's next input starts transid. Raises Transfer.
  - `read(self, store, *, into: Area, ridfld: Area, update=False, resp: Area | None=None, resp2: Area | None=None) -> None` — READ FILE INTO RIDFLD [UPDATE]: the record under the key RIDFLD holds; UPDATE locks it for REWRITE or DELETE. INTO is left unchanged unless the record is found; LENGERR when it does not fit (cut to INTO).
  - `startbr(self, store, *, ridfld: Area, gteq=True, resp: Area | None=None, resp2: Area | None=None) -> None` — STARTBR FILE RIDFLD [GTEQ | EQUAL]: opens the store's browse (one at a time).
  - `readnext(self, store, *, into: Area, ridfld: Area, resp: Area | None=None, resp2: Area | None=None) -> None` — READNEXT FILE INTO RIDFLD: the next record of the browse; its key goes to RIDFLD. ENDFILE past the last.
  - `readprev(self, store, *, into: Area, ridfld: Area, resp: Area | None=None, resp2: Area | None=None) -> None` — READPREV FILE INTO RIDFLD: the previous record of the browse; its key goes to RIDFLD.
  - `endbr(self, store) -> None` — ENDBR FILE: closes the browse; INVREQ (abend AEIP) when none is open.
  - `write(self, store, *, from_: Area, ridfld: Area, massinsert=False, resp: Area | None=None, resp2: Area | None=None) -> None` — WRITE FILE FROM RIDFLD [MASSINSERT]: a new record; DUPREC when the key exists. MASSINSERT is ignored where the platform ignores it (TXSeries); elsewhere mass insert mode is not implemented: refused.
  - `rewrite(self, store, *, from_: Area, resp: Area | None=None, resp2: Area | None=None) -> None` — REWRITE FILE FROM: replaces the record last READ UPDATE; INVREQ when there is none.
  - `delete(self, store, *, ridfld: Area | None=None, resp: Area | None=None, resp2: Area | None=None) -> None` — DELETE FILE [RIDFLD]: the record under RIDFLD, or (without it) the one last READ UPDATE (INVREQ if none).
  - `handle_abend(self, label: Callable[[], None]) -> None` — HANDLE ABEND LABEL: label runs, once, when the task abends.
  - `handle_abend_cancel(self) -> None` — HANDLE ABEND CANCEL.
  - `abend(self, abcode: str) -> None` — ABEND ABCODE: raises Abend.
  - `refuse(self, text: str, line: int, reason: str, program: str='') -> NoReturn` — Where a command the converted program cannot run stands (one the platform profile does not support, or one of a family this runtime does not provide yet; its obligation is reported): raises RefusedUnsupported naming the program, the command's source text, its line and the model's reason, so the task stops there instead of running on without the command (a refusal, never an abend).
  - `handle_condition(self, **labels: Callable[[], None] | None) -> None` — HANDLE CONDITION cond(label) ... cond ...: keywords are condition names in lower case (notfnd=, error=); a label is the routine control goes to when the condition occurs on a later command without RESP or NOHANDLE; None (the condition named without a label) deactivates its HANDLE and the default action is taken (ERROR's label is not). It overrides an IGNORE CONDITION of the condition; ERROR(label) takes every other condition whose default action is an abend. A condition the platform never raises (TXSeries' list) is accepted and inert: nothing is registered. An unknown condition is refused; so are more than 16.
  - `ignore_condition(self, *conditions: str) -> None` — IGNORE CONDITION cond ...: when one of them occurs, control returns after the command (the EIB set). It overrides a HANDLE CONDITION of the condition until the next one; IGNORE of ERROR ignores every condition whose default action is an abend. Never-raised conditions are inert; unknown ones and more than 16 are refused.
  - `handle_aid(self, **labels: Callable[[], None] | None) -> None` — HANDLE AID key(label) ... key ...: keywords anykey=, clear=, clrpartn=, enter=, lightpen=, operid=, trigger=, pa1=..pa3=, pf1=..pf24=; after an input command (RECEIVE MAP) without RESP or NOHANDLE completes, control goes to the label of the key pressed, its own option before ANYKEY (any PA or PF key or CLEAR, not ENTER); None (the key named without a label) takes the key out, ANYKEY's too, and control returns after the input command. A key's own option set by an earlier HANDLE AID than ANYKEY is refused when that key is pressed (IBM does not say which is taken). Keys the platform never raises (TXSeries: LIGHTPEN, OPERID, TRIGGER) are inert.
  - `push_handle(self) -> None` — PUSH HANDLE: suspends the HANDLE CONDITION, IGNORE CONDITION, HANDLE AID and HANDLE ABEND in effect (the default actions are in effect) until the matching POP HANDLE at this link level.
  - `pop_handle(self) -> None` — POP HANDLE: restores the set the last PUSH HANDLE at this link level suspended; INVREQ (default: abend AEIP) when there is none (a PUSH made before a LINK is not this level's).
  - `link(self, new_program: Callable[[], object], program: str, commarea: Area | None=None, length: int | None=None) -> None` — LINK PROGRAM [COMMAREA [LENGTH]]: new_program() builds a fresh object of the linked program (its collaborator factory) and its run() is run at the next logical level; program: the PROGRAM name (for messages). A fresh object per LINK: "On each entry to the linked subprogram, a new initialized copy of its WORKING-STORAGE SECTION is provided" (CICS TS, "Rules for calling subprograms"; TXSeries' pages do not say otherwise). TXSeries' LINK page: "The linked-to program operates independently of the program that issues the LINK command with regard to handling conditions, attention identifiers, and abends" (an implied PUSH HANDLE, popped on its return: "The PUSH HANDLE and POP HANDLE commands"); COMMAREA: "a pointer to the data area is passed" (the linked program's DFHCOMMAREA is the caller's area, LENGTH bytes of it; a negative LENGTH is taken as zero; LENGTH beyond the area is refused); a RETURN in it returns "at the next sequential executable instruction". A HANDLE CONDITION / HANDLE AID branch of the linked program runs its label at its level. The EIB (one per task): EIBCALEN is the passed length while the linked program runs ("EIBCALEN: length of the communication area passed to the application program", CICS TS "EIB fields") and the caller's again after it; EIBRESP / EIBRESP2 are then the LINK command's (NORMAL, 0: they hold "the RESP condition that has been raised" by the last command, the LINK). The other fields this runtime sets (EIBTIME, EIBDATE, EIBTRNID, EIBAID) are the task's and no command changes them; the ones it never sets (EIBFN, EIBRCODE, EIBDS, EIBREQID, EIBRSRCE, ...) stay X'00'. An abend in the linked program goes up to the caller ("You can use the HANDLE ABEND command to deal with abnormal terminations in other link levels"). Refused: XCTL or RETURN TRANSID / COMMAREA from the linked program and an abend in it while it has its own HANDLE ABEND exit (not implemented), and LINK levels nested deeper than 32 (this runtime's limit, not IBM's; the refusal names the chain).
  - `assign(self, *, applid: Area | None=None, sysid: Area | None=None, **fixed: Area) -> None` — ASSIGN APPLID SYSID: from the runtime's configuration. The options whose value the platform fixes (TXSeries: btrans, gchars, gcodes, msrcontrol, opclass, restart, unattend, as keywords) get that value, its bytes at the start of the area (an area shorter than the value is refused); on a platform that fixes none they are refused (the value is the region's, not known here).
  - `inquire_program(self, name: str) -> int` — INQUIRE PROGRAM: RESP NORMAL when the program is one the handlers know, else PGMIDERR (no abend: the number is the answer). Sets EIBRESP.
  - `asktime(self, abstime: Area) -> None` — ASKTIME ABSTIME: milliseconds since 1900-01-01 00:00 of the runtime clock.
  - `formattime(self, abstime: Area, *, yyyymmdd: Area | None=None, datesep: str='', time: Area | None=None, timesep: str='') -> None` — FORMATTIME ABSTIME [YYYYMMDD [DATESEP]] [TIME [TIMESEP]]: YYYY<sep>MM<sep>DD and HH<sep>MM<sep>SS.
  - `writeq_ts(self, *, from_: Area | bytes, queue: Area | str | None=None, qname: Area | str | None=None, length: int | None=None, item: tuple | None=None, rewrite=False, numitems: tuple | None=None, main=False, auxiliary=False, nosuspend=False, resp: Area | None=None, resp2: Area | None=None, nohandle=False) -> None` — WRITEQ TS QUEUE | QNAME FROM [LENGTH] [ITEM] [REWRITE] [NUMITEMS] [MAIN | AUXILIARY] [NOSUSPEND]: writes the data as the queue's next item, creating the queue ("If the record starts a new queue, the item number assigned is 1; subsequent item numbers follow on sequentially"); ITEM receives that number, NUMITEMS the items "now in the queue" (CICS TS). REWRITE overwrites item ITEM (needed: "If the REWRITE option is specified, the ITEM option must also be specified"; NUMITEMS "is not valid if REWRITE is specified", CICS TS): QIDERR without the queue, ITEMERR outside it. LENGERR for data of zero length (LENGTH of zero or less, or FROM of no bytes) and beyond 32763 on CICS TS; ITEMERR past 32767 items. MAIN / AUXILIARY name the storage, which the store keeps as one; NOSPACE never occurs here (no storage limit), so NOSUSPEND changes nothing. A write is not undone when the task abends: recoverable queues (TXSeries TSD RecoverFlag) go with the backend's unit of work (P3), not this runtime.
  - `readq_ts(self, *, into: Area, queue: Area | str | None=None, qname: Area | str | None=None, length: tuple | None=None, item: int | None=None, next=False, numitems: tuple | None=None, resp: Area | None=None, resp2: Area | None=None, nohandle=False) -> None` — READQ TS QUEUE | QNAME INTO [LENGTH] [ITEM | NEXT] [NUMITEMS]: item ITEM, or with NEXT "the next sequential logical record that follows the last record retrieved (by any task)" (the position is the store's; an ITEM read moves it too: this runtime reads an ITEM read as a retrieval, IBM does not say it outright). Neither ITEM nor NEXT: NEXT, IBM's stated default (CICS TS: "the NEXT (default) option"; TXSeries: ITEMERR for an item "specified or implied"). The first NEXT of a queue never read: CICS TS reads item 1 ("NEXT starts at the first record"), TXSeries raises ITEMERR ("If this is the first time the queue has been read on a READQ TS NEXT command"). QIDERR without the queue; ITEMERR for an item outside it or NEXT past the end. A record longer than LENGTH (INTO's length without it) is cut, LENGTH gets its length and LENGERR occurs; a negative LENGTH is zero on TXSeries ("zero is assumed"), refused on CICS TS (its page does not say). NUMITEMS gets the number of items only when the command completes normally: CICS TS's rule ("set only when the command completes normally"), applied under txseries too (TXSeries' page does not say).
  - `deleteq_ts(self, *, queue: Area | str | None=None, qname: Area | str | None=None, resp: Area | None=None, resp2: Area | None=None, nohandle=False) -> None` — DELETEQ TS QUEUE | QNAME: "deletes all the temporary data that is associated with" the queue; QIDERR without it.
  - `writeq_td(self, queue: Area | str, from_: Area, length: int | None=None, resp: Area | None=None, resp2: Area | None=None) -> None` — WRITEQ TD QUEUE FROM [LENGTH]: appends the bytes to the queue of that name (Result.queues). With the queue definitions given (td, td_other), a name they do not hold is QIDERR.
  - `readq_td(self, queue: Area | str, *, into: Area, length: tuple | None=None, nosuspend=False, resp: Area | None=None, resp2: Area | None=None, nohandle=False) -> None` — READQ TD QUEUE INTO [LENGTH] [NOSUSPEND]: the queue's first record, which is removed ("each record can be read only once and CICS logically deletes the record from the queue": the queues are intrapartition ones); QZERO when the queue "is empty or the end of the queue has been reached", QIDERR when it is not defined. A record longer than LENGTH is cut, LENGTH gets its length, LENGERR. LENGTH left out: TXSeries raises LENGERR ("The LENGTH option is omitted for a READQ TD INTO operation that involves an intrapartition queue"; r_length sets only "particular lengths"), the record left in the queue (the page does not say it is read); CICS TS takes INTO's length (the translator's). A LENGTH below zero: TXSeries "If the value that is specified is less than zero, zero is assumed" (then the record is truncated, LENGERR); CICS TS LENGERR "and the queue will not be read", and zero LENGERR "and the queue will be read". QBUSY (another task writing) never occurs here (one task at a time), so NOSUSPEND changes nothing.
  - `deleteq_td(self, queue: Area | str, *, resp: Area | None=None, resp2: Area | None=None, nohandle=False) -> None` — DELETEQ TD QUEUE: "deletes all the transient data that is associated with an intrapartition queue" (the queue stays defined); QIDERR when it is not defined; a queue defined as another kind is refused ("You cannot use this command to delete an extrapartition transient data queue": the condition is not stated).
  - `syncpoint(self, rollback: bool=False) -> None` — SYNCPOINT [ROLLBACK]: commits (or rolls back) the task's work so far.
  - `result(self, transfer: Transfer | None, abend: str | None) -> Result` — The Result of the task as it ended: by `transfer` (None: the program returned), or abended with `abend`.
  - `end_task(self, abend: str | None) -> None` — The end of the task: browses closed and locks released, its work committed, or rolled back on an abend.
- `run_task(make_program: Callable[[Cics], object], cics: Cics) -> Result` — Runs make_program(cics).run() as one CICS task: XCTL / RETURN (Transfer) and an abend end it. An abend (or, with a HANDLE ABEND handler active, any Python error: ASRA) cancels the handler and runs it once: a Transfer from it ends the task normally, an abend in it ends the task with that code (a Python error there propagates); the exit runs at the level that set it (the task's first: a linked program's own exit is refused by link), so a condition it raises takes that level's HANDLE CONDITION, and a label it branches to runs in place of the rest of the exit. The task's work is committed at the end, rolled back when the task ends abended. Without a handler a Python error (or a RuntimeRefusal) propagates, after the task has ended as an abended one: browses closed, locks released, rolled back.

### module `clock`
The one clock FUNCTION CURRENT-DATE, ACCEPT FROM DATE/DAY/TIME/DAY-OF-WEEK and CEELOCT read. Frozen by RUNTIME_CLOCK (or COB_CURRENT_DATE, as the oracle sets it) = "YYYY/MM/DD HH:MM:SS": hundredths 00, offset +0000.
- `now() -> _dt.datetime`
- `current_date() -> str` — FUNCTION CURRENT-DATE: YYYYMMDDHHMMSShh+hhmm (21 characters).
- `date() -> str`
- `date8() -> str`
- `day() -> str`
- `day8() -> str`
- `time() -> str` — ACCEPT FROM TIME: HHMMSShh.
- `day_of_week() -> str` — ACCEPT FROM DAY-OF-WEEK: 1 = Monday ... 7 = Sunday.
- `frozen(at: _dt.datetime)` — The clock frozen at `at` (to the second) inside the block, as RUNTIME_CLOCK freezes it; as it was after.

### module `cobol_file`
A COBOL file as GnuCOBOL -std=ibm runs it: every verb returns the two-character file status (also in .status). Physical forms: sequential = fixed records with no line ends (a short last record, a file whose length is not a multiple of the record length, is read as GnuCOBOL reads it: status 00, its bytes over the first bytes of the record area, the rest of the area as it was; variable: a 4-byte header, length big-endian then two zero bytes); line = one record per line, trailing spaces dropped; indexed = each record (record-length bytes) then LF, in the order written, which keeps duplicate alternate keys in write order across runs (unloaded() gives the primary-key order the oracle compares); relative = 8-byte slot number then the record. The file name comes from DD_<assign> (then dd_<assign>), else the assign name itself.
- class `Key(NamedTuple)`
  - `offset: int`
  - `length: int`
  - `duplicates: bool`
- `path(assign: str) -> Path`
- `close_all() -> None` — Closes every file still open (GnuCOBOL's implicit CLOSE at the end of the run).
- `unloaded(file, record_length: int, primary: Key) -> bytes` — An indexed file in its unloaded form: records in primary-key order, each record-length bytes then LF.
- class `CobolFile`
  - `__init__(self, assign: str, org: str, record_length: int, variable: bool=False, keys=())`
  - `sequential(cls, assign, record_length)`
  - `variable_records(cls, assign, max_length)`
  - `line(cls, assign, record_length)`
  - `relative(cls, assign, record_length)`
  - `indexed(cls, assign, record_length, primary: Key, *alternates: Key)`
  - `open(self, mode: str) -> str`
  - `close(self) -> str`
  - `read(self, rec: Area) -> str` — READ [NEXT]: the next record (in the current key order for indexed and relative files).
  - `read_previous(self, rec: Area) -> str`
  - `write(self, rec: Area, length: int | None=None) -> str` — WRITE; a variable record writes its first `length` bytes.
  - `rewrite(self, rec: Area) -> str` — REWRITE: sequential files replace the record last read; indexed files the record with the key in rec.
  - `delete(self, rec: Area) -> str` — DELETE: indexed files the record with the key in rec; relative files the record last read.
  - `read_key(self, rec: Area, k: int=0) -> str` — READ ... KEY IS: the record whose key (primary, or alternate k >= 1) equals the key bytes in rec.
  - `start(self, rec: Area, op: str, k: int=0) -> str` — START KEY IS =, >=, > (primary key, or alternate k): positions before the first matching record.
  - `write_at(self, slot: int, rec: Area) -> str`
  - `read_at(self, slot: int, rec: Area) -> str`
  - `start_at(self, slot: int, op: str) -> str`
  - `slot(self) -> int` — The slot number of the record last read (RELATIVE KEY after READ NEXT).

### module `console`
DISPLAY: each item's bytes in order, then a line end, on stdout (or stderr: UPON SYSERR). Items are str (literals, already-formatted text) or Area (their bytes as stored); use num.display for numeric items.
- `streams(out, err) -> None` — Binary streams to write to (tests capture with io.BytesIO); reset() goes back to stdout/stderr.
- `reset() -> None`
- `display(*items) -> None`
- `display_err(*items) -> None`

### module `dfh`
CICS values the CICS translator replaces with numbers or characters: DFHRESP(name) condition numbers (RESP), the DFHAID attention identifiers and the DFHBMSCA attribute, colour and highlight characters. Each DFHAID / DFHBMSCA name is a module constant without its DFH prefix (DFHENTER = ENTER, DFHPF3 = PF3, DFHBMPRF = BMPRF, DFHRED = RED): the one character the copybook declares, as the runtime stores text (latin-1 Areas) — the IBM (EBCDIC) byte of codemap-java's cobol catalog (plugins/cobol/platform.json) read as code page 037, so DFHENTER X'7D' is "'" and DFHRED X'F2' is "2". AID and BMSCA map the same names to the same characters; they are platform.constant's table, not a second one. A name the catalog gives no value has no constant (nothing is guessed). RESP numbers are those of the catalog's DFHRESP entry (CICS API reference).
- `AID: dict[str, str]`
- `BMSCA: dict[str, str]`
- `RESP: dict[str, int]`

### module `edited`
Numeric-edited pictures: formatting a value (MOVE to an edited item) and reading one back (de-editing).
- `format_edited(p: Pic, v) -> str`
- `edited_value(p: Pic, text: str) -> Decimal` — De-editing: the digits of an edited item, negative when it shows -, CR or DB.

### module `env`
The environment the program sees: the process environment, overridden in-process by tests (DD_<name>, the clock).
- `get(name: str)`
- `override(values: dict) -> None`
- `clear() -> None`
- `unset(name: str) -> None` — Removes an in-process override (the process environment shows through again).
- `overrides() -> dict` — A copy of the in-process overrides.

### module `field`
An elementary item at an offset of a record or storage area, described by its source text: what generated record classes read and write through. Writing follows MOVE (truncation, padding, editing).
- class `Field`
  - `__init__(self, source: str, offset: int, length: int, pic: Pic | None=None)`
  - `at(self, delta: int) -> 'Field'` — The same item `delta` bytes further (an occurrence of a table).
  - `area(self, a: Area) -> Area`
  - `number(self, a: Area) -> Decimal`
  - `int_value(self, a: Area) -> int`
  - `text(self, a: Area) -> str`
  - `display(self, a: Area) -> str` — What DISPLAY prints for this item.
  - `set(self, a: Area, v) -> None`

### module `initialize`
The INITIALIZE statement as IBM COBOL for AIX 5.1 defines it: "INITIALIZE statement" (https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statements-initialize-statement) and "INITIALIZE statement rules" (https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statement-initialize-rules). Generated record and group classes call it from their initialize(); converted code calls that (or this, for an elementary item), never a hand-written reset. COBOL for AIX 5.1 has no WITH FILLER, VALUE or DEFAULT phrase (Enterprise COBOL for z/OS 6.4 has them): not covered.
- `CATEGORIES: tuple`
- class `Figurative` — A figurative constant as the REPLACING operand (BY ZERO, BY SPACE): it fills the receiving item.
  - `__init__(self, name: str, char: str)`
- `ZERO: Figurative`
- `SPACE: Figurative`
- class `Refused` — An item the generator could not give a typed view (a floating-point or unknown item, a variable-length table): an entry of a generated _INIT_ITEMS that makes initialize() raise RuntimeRefusal before changing any byte.
  - `__init__(self, reason: str)`
  - `at(self, delta: int) -> 'Refused'`
- `occurrences(items: Sequence, offset: int, count: int, step: int) -> tuple` — `items` (offsets relative to a group) at `offset`, then once per occurrence `step` bytes further: what a generated class's _INIT_ITEMS holds for a group member (count 1) or each occurrence of a table.
- `category(f: Field) -> str | None` — The IBM category of an elementary item, from its picture (never its name): "alphabetic", "alphanumeric", "alphanumeric-edited" (an edited picture with A or X), "numeric", "numeric-edited", "national", "national-edited", "dbcs", "floating-point"; None for an index data item, a pointer or an object reference, which INITIALIZE never touches. A numeric item of USAGE NATIONAL is of category numeric (see `unsupported`).
- `check(items: Sequence[Field], replacing: dict[str, object] | None=None) -> list` — What initialize would do, without writing: [(item, category, sending value)], or RuntimeRefusal (an unknown REPLACING key, a Refused entry, a receiver this runtime cannot move to, a value that is not a valid MOVE to its category). A generated initialize() checks every part first, so a refusal leaves every byte unchanged.
- `initialize(area: Area, items: Sequence[Field], replacing: dict[str, object] | None=None) -> None` — INITIALIZE (AIX: https://www.ibm.com/docs/en/cobol-aix/5.1.0?topic=statement-initialize-rules): an implicit MOVE to each of `items` (elementary items, offsets relative to `area`, in the order of their definition; a generated class's _INIT_ITEMS already leaves out elementary FILLER, every item under a REDEFINES, and holds each occurrence of a table). Without `replacing`: SPACE to alphabetic, alphanumeric and alphanumeric-edited items, ZERO to numeric and numeric-edited ones (MOVE, so editing applies). With `replacing` ({category: value}, keys of CATEGORIES, values a str, an int or a finite Decimal (never a float), ZERO or SPACE): only items of those categories change, by MOVE of the value; a floating-point item counts as numeric. Index data items, pointers and object references are never touched. Everything `check` refuses (national, DBCS and floating-point receivers, a value that is not a valid MOVE, an unknown category, a Refused entry) raises RuntimeRefusal before any byte changes.

### module `intrinsic`
COBOL intrinsic functions (FUNCTION NUMVAL, NUMVAL-C, TEST-NUMVAL, TEST-NUMVAL-C, INTEGER-OF-DATE, DATE-OF-INTEGER, INTEGER-OF-DAY, DAY-OF-INTEGER, TEST-DATE-YYYYMMDD, TRIM, UPPER-CASE, LOWER-CASE, REVERSE, MOD, REM, CURRENT-DATE) as IBM COBOL for AIX 5.1 defines them ("AIX LR": COBOL for AIX V5.1 Language Reference SC27-5403-00, https://publibfp.dhe.ibm.com/epubs/pdf/c2754030.pdf, chapter 22; "AIX PG": the Programming Guide SC27-5404-00, https://publibfp.dhe.ibm.com/epubs/pdf/c2754040.pdf). TRIM, TEST-NUMVAL, TEST-NUMVAL-C and TEST-DATE-YYYYMMDD are not in COBOL for AIX 5.1: they follow Enterprise COBOL for z/OS 6.4 (Micro Focus has them too). A result IBM leaves undefined raises RuntimeRefusal naming the function and the argument. Converted code calls these; it never re-implements them. These are IBM COBOL rules (COBOL for AIX 5.1; z/OS 6.4 where marked); GnuCOBOL is the oracle the recorded cases run on; Micro Focus COBOL's rule applies where the platform profile's dialect is "mf" and a function says so. The defaults of locale, arith and dialect are the run's platform profile's (profiles.current(): `locale`, `arith`, `dialect`); an argument given explicitly wins.
- `numval(s: str, *, decimal_comma: bool=False, arith: str | None=None) -> Decimal` — FUNCTION NUMVAL: the exact Decimal value of `s` (AIX LR p. 522). Format 1 [sp][+|-][sp]number[sp], format 2 [sp]number[sp][+|-|CR|DB][sp]; number is digits[.[digits]] or .digits; digits ASCII 0-9 only; CR/DB upper case as AIX LR shows them; decimal_comma: DECIMAL-POINT IS COMMA. At most 18 digits (arith="compat", IBM's default ARITH option) or 31 ("extend"); arith None: the platform profile's. IBM returns a floating-point approximation (AIX PG p. 104: long float under COMPAT, exact to 15 digits only; 128-bit under EXTEND); this returns the exact value, which differs from IBM's above 15 digits under COMPAT. Text in no valid format (embedded spaces, all spaces, other characters) has no result defined: RuntimeRefusal.
- `numval_c(s: str, currency: str='$', *, decimal_comma: bool=False, arith: str | None=None, dialect: str | None=None) -> Decimal` — FUNCTION NUMVAL-C: the exact Decimal value of `s` (AIX LR p. 523-524). As NUMVAL, plus at most one currency string (case sensitive; argument-2, default "$" the program's default currency sign) after a leading sign or at the start, and grouping commas between integer digits (periods under decimal_comma). Same floating-point note and RuntimeRefusal as numval. No group size is enforced (IBM states none). An empty currency string or one IBM forbids (digits, + - . , or edge spaces) is refused too. A trailing cr / db in lower case is refused under either dialect (dialect None: the platform profile's): IBM shows upper case only, and Micro Focus' page could not be fetched.
- `test_numval(s: str, *, decimal_comma: bool=False, arith: str | None=None) -> int` — FUNCTION TEST-NUMVAL (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4, https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-numval): 0 when `s` is a valid NUMVAL argument; else the 1-based position of the first character in error (after embedded spaces: the next non-space, "0 1" -> 3; the 19th digit under arith="compat", the 32nd under "extend"); len(s) + 1 when `s` is empty, all spaces or incomplete (" +.").
- `test_numval_c(s: str, currency: str='$', *, decimal_comma: bool=False, arith: str | None=None, dialect: str | None=None) -> int` — FUNCTION TEST-NUMVAL-C (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4, https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-numval-c): as test_numval, for the NUMVAL-C argument formats; a trailing cr / db in lower case is refused, as by numval_c.
- `integer_of_date(yyyymmdd: int) -> int` — FUNCTION INTEGER-OF-DATE (AIX LR p. 512-513): days since 1600-12-31 of the date YYYYMMDD. AIX LR defines no result for a year outside 1601-9999, a month outside 1-12, a day not in the month or a non-integer: RuntimeRefusal.
- `date_of_integer(n: int) -> int` — FUNCTION DATE-OF-INTEGER (AIX LR p. 506-507): the date YYYYMMDD of integer date n (1 = 1601-01-01). AIX LR's valid range is 1 to 3,067,671; outside it, or a non-integer argument: RuntimeRefusal.
- `integer_of_day(yyyyddd: int) -> int` — FUNCTION INTEGER-OF-DAY (AIX LR p. 513): days since 1600-12-31 of the Julian date YYYYDDD. A year outside 1601-9999, a day not in the year or a non-integer argument has no result defined: RuntimeRefusal.
- `day_of_integer(n: int) -> int` — FUNCTION DAY-OF-INTEGER (AIX LR p. 509): the Julian date YYYYDDD of integer date n (1 = 1601-01-01). AIX LR's valid range is 1 to 3,067,671; outside it, or a non-integer argument: RuntimeRefusal.
- `test_date_yyyymmdd(v: int) -> int` — FUNCTION TEST-DATE-YYYYMMDD (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4, https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-test-date-yyyymmdd): 0 valid; 1 when v < 16010000 or v > 99999999 (year); 2 when MOD(v, 10000) < 100 or > 1299 (month); 3 when the day is 0 or past the month's end. IBM: argument-1 "Must be an integer"; anything else is refused.
- `trim(s: str, mode: str='both') -> str` — FUNCTION TRIM [LEADING | TRAILING] (not in COBOL for AIX 5.1; Enterprise COBOL for z/OS 6.4, https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-trim): `s` without its leading and/or trailing spaces (only spaces, not tabs); all spaces or empty -> "". mode: "both", "leading" or "trailing".
- `upper_case(s: str, *, locale: str | None=None) -> str` — FUNCTION UPPER-CASE: a-z become A-Z, every other character is kept. AIX LR p. 532: the conversion "is based on the specification of character attributes in the applicable runtime locale"; the C locale (a-z only) is the documented assumption here, as Enterprise COBOL for z/OS 6.4 does "regardless of the code page" (https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=functions-upper-case). locale None: the platform profile's. Any other locale is refused. A zero-length value (TRIM of all spaces) gives "": it has no character to convert (IBM's "at least one character position" is a rule on the declared operand; GnuCOBOL, the oracle, gives the empty result too).
- `lower_case(s: str, *, locale: str | None=None) -> str` — FUNCTION LOWER-CASE: A-Z become a-z, every other character is kept (AIX LR p. 516: by the runtime locale; the C locale is the documented assumption, as for upper_case). Any other locale is refused. A zero-length value gives "" (as for upper_case).
- `reverse(s: str) -> str` — FUNCTION REVERSE (AIX LR p. 529): the characters of `s` in reverse order ("ABC" -> "CBA"). A zero-length value gives "" (as for upper_case).
- `mod(a, b) -> Decimal` — FUNCTION MOD (AIX LR p. 520): a - b * INTEGER(a / b), INTEGER the greatest integer not above (floor): MOD(-11, 5) = 4, MOD(11, -5) = -4. Both arguments must be integers and b not zero, else RuntimeRefusal.
- `rem(a, b) -> Decimal` — FUNCTION REM (AIX LR p. 528): a - b * INTEGER-PART(a / b), INTEGER-PART truncating toward zero: REM(-11, 5) = -1. b zero: RuntimeRefusal.
- `current_date() -> str` — FUNCTION CURRENT-DATE (AIX LR p. 505-506): YYYYMMDDhhmmsscc±hhmm, 21 characters. The same function as clock.current_date (one implementation): frozen clock -> hundredths 00 and offset +0000 (what the GnuCOBOL oracle prints under COB_CURRENT_DATE); real clock -> the hundredths and the real local offset.

### module `move`
MOVE between elementary items, by the categories of source and target (group moves: Area.move_from).
- `set_text(a: Area, s: str, right: bool=False) -> None` — Alphanumeric: one byte per character, padded with spaces or cut, on the right (left when JUSTIFIED).
- `text_number(s: str) -> Decimal` — An alphanumeric item read as a number, as GnuCOBOL moves it: a '+' or '-' first (after spaces) is the sign, every digit counts wherever it stands, the first '.' starts the fraction, anything else is skipped.
- `move(src: Area, sp: Pic, dst: Area, dp: Pic) -> None`
- `move_number(v, dst: Area, dp: Pic) -> None` — MOVE of a numeric value (a literal or an expression's result) to an item of any category.
- `move_text(s: str, dst: Area, dp: Pic) -> None` — MOVE of a text literal.

### module `num`
Numeric items: read and write a value in its storage as the run's platform profile stores numbers (profiles.current()["numbers"]). sign: "ebcdic" (default, z/OS): signed display digits carry the EBCDIC overpunch sign as GnuCOBOL -fsign=EBCDIC stores it ("{A".."I" positive, "}J".."R" negative); "ascii-ibm" (IBM COBOL for AIX 5.1, CHAR(NATIVE): Programming Guide SC27-5404-00 p. 48): zone X'3' positive, X'7' negative, read back as positive for zones 0-3, 8, 9, A, B and negative for 4-7, C-F, and unsigned packed items get sign C; "ascii-mf" (Micro Focus' ASCII convention, as GnuCOBOL -std=mf -fsign=ASCII stores it): X'3n' positive, X'7n' negative, any other sign byte is refused (Micro Focus' rule for reading it could not be read). trunc (AIX PG "TRUNC", p. 307-309), for BINARY / COMP receivers only: "std" keeps the PICTURE's digits, "bin" the halfword, fullword or doubleword, "opt" stores a value within the PICTURE and refuses to store one beyond it (IBM: the result depends on the generated code; with ON SIZE ERROR the target keeps its value, AIX Language Reference p. 295-296, so that case is defined: arith). comp5: COMP-5 in "big" (z/OS, AIX on POWER: AIX PG Table 5, +12345 is X'3039') or "little" endian byte order (x86, ARM), truncated at its bytes whatever trunc says. binary_size: "ibm" (2, 4 or 8 bytes, the layouts the model gives); under "mf" (Micro Focus without IBMCOMP: the fewest bytes, 1 to 8) a binary item whose size differs from IBM's is refused, as the model gives no layout for it. Packed and binary are otherwise stored as before (binary big-endian). Writing truncates as MOVE does: the fraction past the scale, the high-order digits past the PICTURE.
- `numbers() -> dict` — The number storage of the run: profiles.current()["numbers"] ({"sign", "trunc", "comp5", "binary_size"}).
- `mf_length(p: Pic) -> int` — The bytes Micro Focus gives a binary item without IBMCOMP: the fewest (1 to 8) holding its PICTURE's largest value (as GnuCOBOL -std=mf, binary-size 1--8, allocates them).
- `get(a: Area, p: Pic) -> Decimal`
- `set_value(a: Area, p: Pic, v) -> None`
- `fits(p: Pic, u: int) -> bool` — No size error. Every item but a binary one under trunc bin and COMP-5: its PICTURE's digits hold the value. Those two under dialect ibm: the PICTURE's digits too, "regardless of the TRUNC compiler option" (COBOL for AIX Language Reference p. 295; GnuCOBOL -fno-binary-truncate looks at the bytes instead: divergences.json). Under dialect mf: a value beyond the bytes is a size error, one within the PICTURE is none, and one beyond the PICTURE that fits the bytes is refused (Micro Focus' rule for it was not read).
- `display(a: Area, p: Pic) -> str` — What DISPLAY prints for a numeric item, as GnuCOBOL does: display storage shows its digits with a trailing sign when signed; packed shows a leading sign when signed; binary shows the digits a value of its byte size can have (5, 10 or 20) with a leading sign when signed. No decimal point is shown.

### module `oracle_case`
Runs a converted program on a recorded case of the original (case.json, in/, out/ as the oracle records them) and compares: exit status, stdout, stderr and each output file byte for byte (indexed files in unloaded form). Each file's DD resolves to a work path through DD_<dd>; the clock is frozen at the case's clock. A request case (case.json `kind: cics`, written from the source or recorded) runs one task through the request handlers' run (run_cics) and is compared with its `expect` (compare_cics): {"kind": "cics", "origin": "written" | "recorded", "program", "source" (the program's source file), "transid", "request": {"commarea": hex, "aid", "map_input": {field: text}, "termid" (optional: the terminal id, EIBTRMID)}, "clock": ISO date-time, "stores": {store id: {"key": the field holding the record key, "before": [rows], "after": [rows]}}, "ts" (optional: the temporary storage queues, {name: {"before": queue (left out: no such queue), "after": queue | null (no such queue; left out: as before)}}, a queue being its items [hex] or {"items": [hex], "read": the item last retrieved, by any task (the position READQ TS NEXT goes on from; 0 or left out: none before the run; after it, compared only when given)}; every queue after the run must be listed), "td" (optional: the transient data queues defined, with their records before the run, {name: [hex]}; after it they are `expect.queues`), "expect": {"screen", "map_output" (only the fields listed; null: not sent), "attributes" (likewise), "cursor", "message", "next", "commarea": hex, "abend", "queues": {name: [hex]}}, "notes": the source lines the case walks, "profile" (optional): a built-in profile's name ("zos", "aix": the whole platform profile) or {"encoding", "collation"} over the application's}. Rows map the record's field names (as the model names them, "ACCT-ID") to values: text, numbers as exact decimal strings.
- class `Result(NamedTuple)`
  - `rc: int`
  - `stdout: bytes`
  - `stderr: bytes`
  - `files: dict`
- `records(data: bytes, length: int, form: str='lines') -> list` — Text cut into records: "lines" (a CR before LF dropped, short lines padded with spaces) or "unloaded" (each record exactly `length` bytes then a LF).
- `run(case_dir, entry, profile: dict | None=None) -> Result` — Runs entry(parm) -> RETURN-CODE on the case in case_dir, in a fresh work folder. profile: the platform profile the program runs under (the batch launcher's PROFILE; None: the run's, profiles.current()). A case recorded under another TRUNC (case.json `trunc`, the option the oracle compiled it with) than the profile's numbers.trunc is refused: its binary results are not the application's.
- `compare(case_dir, r: Result) -> list` — The differences from the recorded run (empty when identical).
- `case_profile(profile: dict | None, case: dict | str | None) -> dict` — The whole platform profile a request case runs under: the case's built-in profile when it names one, else the application's (profile: the handlers' PROFILE; default zos; one with only encoding and collation, from handlers generated before schema 0.7, is read over zos) with the case's {encoding, collation} over it.
- class `CicsRun(NamedTuple)` — A request case run: the task's Result (cics.Result), each store's records after it ({key: record bytes}), and the record types of the stores (rows.Record), to read the rows back.
  - `result: object`
  - `stores: dict`
  - `records: dict`
- `check_cics(c: dict) -> list` — The problems of a request case's shape (empty when it can run): its keys, the request, stores and expect.
- `run_cics(case_dir, run, records: dict, new_store, profile: dict | None=None) -> CicsRun` — Runs the request case in case_dir: its stores' `before` rows loaded into new_store(collation=...) stores (keys and records as bytes, through records: store id -> rows.Record), then run(program, commarea=, aid=, map_input=, stores=, transid=, clock=, encoding=) (the handlers' run), the runtime clock frozen at the case's clock for the run (as the batch runner freezes it), and profile= the whole platform profile when run takes it; termid=, ts= (an InMemoryTsQueues holding the case's `ts` before) and td= (the case's `td`) when the case gives them (run must take them). profile: the application's platform profile (the handlers' PROFILE; default z/OS); the case's `profile` decides over it (case_profile).
- `compare_cics(case_dir, r: CicsRun) -> list` — The differences from the case's `expect` (empty when equal). Only the keys `expect` lists are compared (an abend always is: none expected when not listed); map_output and attributes compare only the fields listed (null: not sent), text without its trailing spaces; each listed store's records after the run against its `after` rows (its `before` rows when it has none): the same keys, and the fields each row lists; a store the case does not list must stay empty.

### module `pic`
A COBOL elementary item's description, parsed from its source text ("PIC S9(9)V99 COMP-3").
- `expand(body: str) -> str`
- class `Pic`
  - `__init__(self, source: str)`
  - `of(cls, source: str) -> 'Pic'`
  - `is_numeric(self) -> bool`

### module `platform`
The vendor run-time routines and system copybooks of the platform catalog (runtimes/<language>/platform.json lists what is implemented). Each routine follows the catalog entry's behaviour.
- `CEE3ABD(abcode=None, timing=None) -> None` — CEE3ABD abcode, timing: "CEE3ABD ABCODE=<n> TIMING=<t>" on stderr, RETURN-CODE = abcode, the run stops. Arguments are ints or 4-byte binary Areas; without arguments: "CEE3ABD (no arguments)" and code 999.
- `feedback(msg_no: int) -> bytes` — The 12-byte feedback code: zeros on success; else severity 3, the message number, X'59', "CEE" in EBCDIC.
- `vstring(a: Area) -> str` — The text of a halfword-length-prefixed string (VSTRING).
- class `Days(NamedTuple)`
  - `lilian: int`
  - `msg_no: int`
- `ceedays(date: str, picture: str) -> Days` — CEEDAYS for the text of a date and its picture (YYYY, YY, MM, DD, DDD; other characters are placeholders).
- `CEEDAYS(date: Area, picture: Area, lilian: Area, fc: Area) -> None`
- `CEELOCT(lilian: Area, seconds: Area, gregorian: Area, fc: Area) -> None` — output_Lilian (fullword), output_seconds (8-byte float), output_Gregorian (17 chars), fc.
- `CBL_TOUPPER(s: Area, length: int) -> int`
- `CBL_TOLOWER(s: Area, length: int) -> int`
- `CBL_DELETE_FILE(name: Area) -> int` — 0 when deleted; 35 (file not found) otherwise, also put in RETURN-CODE.
- `DSNTIAC(eib: Area, commarea: Area, sqlca: Area, message: Area, lrecl: Area) -> int` — The SQLCA formatted as text lines of lrecl characters into message (a halfword length, then the text). The wording is this runtime's, not Db2's message catalog: SQLCODE, SQLSTATE and SQLERRM.
- `constant(copybook: str, name: str) -> str` — A constant of a platform copybook, read as platform:<COPYBOOK>#<NAME>: the character the copybook declares. A name with no known value fails loudly (report it; never guess a byte).
- `dfheiblk() -> Area` — DFHEIBLK: the EXEC interface block the CICS translator passes implicitly (fields zero), laid out as cics.EIB; a CICS task's own block is Cics.eib.

### module `profiles`
The platform profile of a run: the application's platform as model.json's `platform_profile` states it (code page, key collation, CICS flavour, COBOL dialect, number storage, locale, ARITH). The built-in profiles `zos` and `aix` and the TXSeries command data are profiles.json's (a copy of codemap-java's). The request handlers and the batch launcher run each program under their PROFILE (use); the runtime's COBOL rules read current(): intrinsic's locale, arith and dialect defaults, num's number storage (numbers: sign, trunc, comp5, binary_size), and Cics' encoding and CICS flavour. With none set, a run is under the built-in `zos` profile, marked `"source": "default"` so a default never passes unnoticed.
- `DATA: dict`
- `builtin(name: str) -> dict` — The built-in profile `name` ("zos" or "aix"), as a new dict with `"source": "default"`.
- `resolve(profile) -> dict` — A profile given by name (a built-in) or as model.json's `platform_profile` dict, checked: every key present, no other, each value one the schema allows. Anything else is refused, naming the key.
- `current() -> dict` — The profile the run is under (the innermost use() of this thread or task), else the built-in zos one (source "default").
- `use(profile)` — Runs the block under `profile` (a built-in name or a profile dict, checked by resolve); yields it. It holds for the thread or asyncio task that runs the block only.
- `txseries() -> dict` — TXSeries' command data (profiles.json `txseries`): never_raised, assign_fixed, reasons, forms.

### module `program`
RETURN-CODE, STOP RUN, and running a program's entry the way a run unit ends: RETURN-CODE starts at 0, STOP RUN ends it, every file still open is closed (GnuCOBOL's implicit CLOSE).
- `return_code() -> int`
- `set_return_code(v: int) -> None`
- class `StopRun(Exception)` — STOP RUN (and an abend): ends the run with RETURN-CODE as it stands, or with `code` when given.
  - `__init__(self, code: int | None=None)`
- `run(entry) -> int` — Runs entry(); returns RETURN-CODE. The process exit status is exit_status(rc).
- `exit_status(rc: int) -> int` — The exit status a shell sees: RETURN-CODE modulo 256 (999 gives 231).

### module `provided`
Routines with no source in the application, written by hand from their documented behaviour (the oracle runs the same behaviour as oracle/provided/<NAME>/<NAME>.cbl). platform.json lists them under "provided".
- `COBDATFT(rec: Area) -> None` — COBDATFT (CardDemo's assembler date routine), on the 80-byte CODATECN-REC: type X(1), input date X(20), output type X(1), output date X(20), error message X(38). Type '1' (YYYYMMDD in), output type not '2': output bytes 1-10 = YYYY-MM-DD, bytes 11-20 unchanged. Type '2' (YYYY-MM-DD in), output type not '1': output bytes 1-8 = YYYYMMDD, bytes 9-20 unchanged. Anything else: the message is 'INVALID INPUT' padded with spaces, nothing else changes. A '-' in input byte 5 is not checked. RETURN-CODE is 0 on every path.

### module `rows`
A store's records as rows of named fields: a row ({"ACCT-ID": "00000000001", "ACCT-BALANCE": "100.00"}, the model's field names) becomes the record's bytes through its generated record class, and back. Text is padded with spaces as MOVE pads it; numbers are exact decimal strings (or ints). What a row does not name is spaces (text) or zero (numbers), fields that share bytes with an earlier one (REDEFINES) aside.
- class `Record(NamedTuple)` — A record type for rows: make (the generated record class), fields (model name -> (value path, area path) on an instance), numbers (the names whose values are numbers), overlays (the names that share bytes with an earlier field: not blanked).
  - `make: type`
  - `fields: dict[str, tuple[str, str]]`
  - `numbers: frozenset[str]`
  - `overlays: frozenset[str]`
  - `new(self, row: dict | None=None)` — A record object: every field blank, then the row's values.
  - `to_bytes(self, row: dict) -> bytes`
  - `key(self, row: dict, name: str) -> bytes` — The bytes of field `name` in the record the row makes (a store's key).
  - `value(self, record: bytes, name: str)` — Field `name` of the record's bytes: str (text) or Decimal (numbers).
  - `same(self, record: bytes, name: str, want) -> bool` — The field holds `want`: numbers compared as decimals, text with trailing spaces ignored.

### module `sort`
SORT and MERGE: stable (ties keep their input order), keys compared as bytes or, with a Pic, by value.
- class `Key(NamedTuple)`
  - `offset: int`
  - `length: int`
  - `ascending: bool`
  - `pic: object`
- `sort_records(records, keys) -> list`
- class `Work` — The sort work file of an input or output procedure: release, then return_record until it answers False.
  - `__init__(self, length: int)`
  - `release(self, rec: Area) -> None`
  - `sort(self, keys) -> None`
  - `return_record(self, rec: Area) -> bool`
- `sort_files(keys, length: int, using, giving) -> str` — SORT ... USING in GIVING out (the files are closed; record areas of `length` bytes).

### module `sql`
EXEC SQL over DB-API: host variables in (values, with an optional null indicator) and out (an Area and its Pic, with an optional indicator set to -1 for NULL), the result in the program's SQLCA (SQLCODE, SQLSTATE, SQLERRM, SQLERRD(3) = rows). Statements use ? markers in host-variable order (converted to the driver's paramstyle).
- `connect(connection) -> None`
- class `In(NamedTuple)` — An input host variable: its value (None when its indicator is negative).
  - `value: object`
  - `of(cls, a: Area, p: Pic, indicator: Area | None=None) -> 'In'`
- class `Out(NamedTuple)` — An output host variable: where the column goes, and its indicator (may be None).
  - `area: Area`
  - `pic: Pic`
  - `indicator: Area | None`
- class `Sqlca` — The SQLCA (136 bytes): SQLCAID, SQLCABC, SQLCODE, SQLERRM, SQLERRP, SQLERRD(6), SQLWARN, SQLSTATE.
  - `__init__(self, a: Area)`
  - `create(cls) -> 'Sqlca'`
  - `code(self) -> int`
  - `state(self) -> str`
  - `message(self) -> str`
  - `rows(self) -> int`
  - `set(self, code: int, state: str, msg: str, rows: int) -> None`
- `select_into(ca: Sqlca, sql: str, ins, *outs: Out) -> int` — SELECT ... INTO: one row gives 0, none +100 (02000), more than one -811 (21000).
- `execute(ca: Sqlca, sql: str, *ins: In) -> int` — INSERT, UPDATE, DELETE: a searched UPDATE or DELETE of no row gives +100 (02000).
- class `Cursor` — DECLARE ... CURSOR FOR a SELECT; OPEN, FETCH (+100 at the end), CLOSE.
  - `__init__(self, sql: str)`
  - `open(self, ca: Sqlca, *ins: In) -> int`
  - `fetch(self, ca: Sqlca, *outs: Out) -> int`
  - `close(self, ca: Sqlca) -> int`

### module `strings`
STRING, UNSTRING and INSPECT as GnuCOBOL runs them. Pointers are 1-based, as in COBOL. INSPECT takes one TALLYING or REPLACING clause per call: a statement with several clauses is several calls, in order.
- class `Part(NamedTuple)` — A sending item of STRING: its text, cut before the first `delimited_by` (None = DELIMITED BY SIZE).
  - `text: str`
  - `delimited_by: str | None`
- class `StringResult(NamedTuple)`
  - `pointer: int`
  - `overflow: bool`
- `string(into: Area, pointer: int, *parts: Part) -> StringResult`
- class `Delim(NamedTuple)`
  - `text: str`
  - `all: bool`
- class `Target(NamedTuple)` — A receiving item of UNSTRING; pic None = alphanumeric.
  - `area: Area`
  - `pic: Pic | None`
- class `UnstringResult(NamedTuple)` — delimiters[i] / counts[i]: what DELIMITER IN and COUNT IN of target i receive (None: target not reached).
  - `delimiters: list`
  - `counts: list`
  - `pointer: int`
  - `tally: int`
  - `overflow: bool`
- `unstring(src: Area, pointer: int, delims, *targets: Target) -> UnstringResult`
- `tally(a: Area, mode: str, what=None, before=None, after=None) -> int` — INSPECT TALLYING FOR ALL x | LEADING x | CHARACTERS [BEFORE/AFTER INITIAL ...].
- `replace(a: Area, mode: str, what, by: str, before=None, after=None) -> None` — INSPECT REPLACING ALL | LEADING | FIRST x BY y, or CHARACTERS BY y [BEFORE/AFTER INITIAL ...].
- `convert(a: Area, frm: str, to: str, before=None, after=None) -> None` — INSPECT CONVERTING frm TO to [BEFORE/AFTER INITIAL ...].

### module `table`
A table (repeated item) of a record as a sequence over the record's bytes: rec.table[i] reads, rec.table[i] = v writes, len() and iteration work. Elements are values (through a Field) or views (a generated class over bytes).
- class `Table`
  - `__init__(self, area: Area, offset: int, count: int, length: int, field=None, view=None, kind='text')`
