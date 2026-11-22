# COBOL (codemap plug-in `cobol`)

How to read what this plug-in extracted, and how to explain COBOL code. Served by codemap's `guides` tool.

## Kinds

| kind | id | role | what it is |
|---|---|---|---|
| `program` | `prog:NAME` | unit | a program (its PROGRAM-ID; `names` reports it as `renamed` when the PROGRAM-ID differs from the file name) |
| `copybook` | `cpy:NAME` | include | text copied in with `COPY`; usually record layouts |
| `paragraph` | `para:PROG/NAME` | detail | a paragraph; listed in `outline`, not in graphs |
| `platform` | `platform:NAME` | unit (virtual) | a vendor run-time routine (`CEE3ABD`, `CBL_TOUPPER`, ...) or system copybook (`DFHAID`, `DFHBMSCA`) from the plug-in's catalog: provided by the platform, not missing code |
| `table`, `file` | `table:NAME`, `file:DDNAME` | store | DB2 tables (last part of the name, upper case); files by their DD name |

Counts in a report come from `index`'s `nodes_by_type` (programs, copybooks, files, tables);
`counts_by_kind: {"cobol": 109}` counts source files, not programs.

## Reading a program

- Read the header comment and the first paragraph first (`outline` returns them): they usually state the purpose.
- Copybooks explain record layouts: an `includes` edge to a copybook named like a table or file tells what data
  the program handles.
- CICS `EXEC CICS LINK` is a call (`calls` edge), like `CALL`. `XCTL` and `RETURN TRANSID` are transfers
  (`transfers` edges to `prog:` / `transaction:`): control moves on and does not come back.
- A program that is called but not in the folder is `missing`: list it under Gaps.
- A `platform:NAME` node is a cataloged vendor routine or system copybook (the model export lists its documented
  behaviour under `platform` in model.json): it is not a gap. A source file of the same name in the folder wins over
  the catalog.
- Usually system or vendor modules, not application source (say "probably", the name is the only evidence):
  copybooks `DFH*` (CICS), `CMQ*` (IBM MQ); programs `MQ*` (MQ API), `CEE*` (Language Environment), `CBLTDLI`
  (IMS DL/I).

## Dynamic calls

- A dynamic CALL, XCTL or LINK (`CALL WS-PGM-NAME`, `PROGRAM(WS-PGM)`) whose target the program sets from a literal
  (`MOVE 'ACCTUPD' TO WS-PGM-NAME`, or `VALUE 'ACCTUPD'`) is a `calls` edge with `how: resolved-literal`; state it
  as fact and cite its evidence (the CALL line and the line that sets the name).
- Whatever stays in `unresolved` (reason `dynamic CALL`, or `... (partly resolved)` when some assignments could not
  be read) goes under Gaps with its expression; for a partly resolved one, the resolved targets are already edges
  and the rest is unknown. Never guess a target.
- A CICS `PROGRAM(...)`/`FILE(...)` operand that is subscripted or qualified (`PROGRAM(MENU-PGM(WS-OPTION))`, a
  menu table) is `unresolved` with reason `dynamic CICS XCTL (subscripted)` (or LINK / FILE, `(qualified)`). The
  programs it dispatches to may show as `root` entry points: say so next to the entry point list (e.g. a menu's
  `XCTL PROGRAM(table(i))`). The table's values may sit in a copybook (`COPY ...02Y`): read it and name the
  programs as likely targets, never as edges.

## Data and CRUD letters

- Files are named by their DD name (`SELECT ... ASSIGN TO TRANSACT`, `EXEC CICS READ FILE('ACCTDAT')`). A file
  read but never written in the folder is usually loaded by a job or another system; say so as likely.
- The letters come from the statement that touches the store:
  - SQL `INSERT`/`SELECT` (and cursors)/`UPDATE`/`DELETE` → `C`/`R`/`U`/`D`.
  - CICS `WRITE` → `C`, `READ`/`STARTBR`/`READNEXT`/`READPREV` → `R`, `REWRITE` → `U`, `DELETE` → `D`.
  - CICS `SEND MAP` → `W`, `RECEIVE MAP` → `R` on the screen `screen:<MAPSET>.<MAP>` (the mapset defaults to
    the map name; MAP/MAPSET given by a variable are resolved through its VALUE or one MOVE, one edge per
    candidate). `SEND TEXT`, `SEND CONTROL` and a plain `SEND FROM(...)` write `screen:TERMINAL` (no layout).
    The store entry has the command's `options` (every option except the command verb, `CONTROL`, `MAP`, `MAPSET`, `FROM`,
    `INTO` and `TEXT`) and the symbolic record (`record`; `record_inferred` is true
    when the command has no `FROM`/`INTO` and the record is `<MAP>O`/`<MAP>I` of the mapset's copybook). The
    program's `screens` lists each screen with `ops` and `layout` (`map`, or `none` for the terminal).
  - Batch files: `OPEN INPUT` → `R`; `OPEN OUTPUT`/`EXTEND` → `W` (the whole file is written; no C/U/D is
    implied); `OPEN I-O` → `R`, plus `C`/`U`/`D` from that file's `WRITE rec`/`REWRITE rec`/`DELETE file`
    statements (rec is a 01 record under the file's FD). A file opened I-O and only read stays `R`.
  - A `REWRITE`/`WRITE` whose record is not declared under an FD in the same file (e.g. the FD record comes from a
    copybook) cannot be placed: it is in `unresolved`.

## Coverage (say it under the first CRUD table)

- Extracted: SQL tables and files.
- Not extracted yet: IMS DL/I segments (`CALL 'CBLTDLI'`) and MQ queues (`MQOPEN`/`MQPUT`/`MQGET`). Those calls
  show up as `unmapped` names in `names`, not as CRUD stores. When `names` lists such modules, add: "IMS segments
  and MQ queues are not extracted yet".

## For converters: the transformation model

What the `model`, `model_type` and `coverage` facts mean (exported by `export_model`). Ids: a program is
`prog:NAME`, its paragraphs `prog:NAME#PARA`, its own data items `prog:NAME#ITEM`; a copybook's first 01 record is
the type `cpy:NAME`, each further 01 record `cpy:NAME#RECORD`, and their items `<type id>#ITEM`. A name used twice
in one namespace gets `~2`, `~3`... (`prog:X#WS-DATE~2`); FILLERs are `FILLER-1`, `FILLER-2`... A `count_from`
that is not an id names a special register (`EIBCALEN`: the COMMAREA length CICS passes).

Data semantics that hold everywhere:

- Every field is a value: `MOVE` copies bytes, a record field (`named`, `by: value`) is copied whole.
- `MOVE` to a shorter `text` field truncates on the right; to a longer one pads with spaces
  (`padding: space-right`). `JUSTIFIED RIGHT` (`padding: none`) pads on the left instead.
- `MOVE` or arithmetic into a numeric field silently drops high-order digits (`overflow: truncate-high`) unless
  `ON SIZE ERROR` is coded (`overflow: error-branch`: the target keeps its old value and the phrase runs).
  `ROUNDED` is `rounding: half-up` (away from zero); without it the result is truncated (`truncate`). The routine
  `behavior` summarises its statements; `statement_behavior` (one entry per arithmetic statement, with its line)
  is exact.
- Decimals: `zoned` is one digit per byte (sign in the last byte, or a separate byte with `SIGN ... SEPARATE`),
  `packed` (COMP-3) two digits per byte plus a sign nibble, `binary` (COMP, COMP-4, BINARY) 2/4/8 bytes; a binary
  item with no decimals is an `int`. COMP/COMP-4/BINARY values are limited to the PICTURE's digits (`source_type`
  keeps it); COMP-5 is the full binary range. Keep exact decimal arithmetic (BigDecimal, Decimal), never floats,
  unless the type is `float` (COMP-1, COMP-2).
- `text` with `format: "edited PIC ..."` is a numeric-edited picture (`ZZ,ZZ9.99-`): a display string, written by
  formatting a number into the picture.
- `encoding` is `ascii` as decided by the reference model; data read from mainframe files is EBCDIC and sorts
  differently (digits after letters).
- OCCURS subscripts start at 1: `TABLE(1)` is the first element. `count_from` gives the field holding the current
  element count (OCCURS DEPENDING ON); `max` is the allocated size and the record's `length` uses it.
- 88 levels (`conditions`): `IF WS-OK` tests the field against the listed values (`A THRU B` is a range);
  `SET WS-OK TO TRUE` moves the first value.
- Field annotations: `cobol.linkage` (passed by the caller, see the interface), `cobol.local-storage`
  (re-initialised on every call), `cobol.file` (the record area of a file); WORKING-STORAGE (no annotation)
  keeps its values between calls of the program.

### `cobol.program`

A `module` with no types of its own: its data is its `fields` (WORKING-STORAGE, LOCAL-STORAGE, LINKAGE, FILE
records) and the record layouts it copies (`uses_types`). `header_lines` run from the program's first line through
its PROCEDURE DIVISION header. `interface.params` are the PROCEDURE DIVISION `USING` items (`cobol.using`, by
reference unless `BY VALUE`) or the CICS COMMAREA's items (`cobol.cics-commarea`); `direction` comes from what
the program reads and writes. `interface.entry` is the first routine: execution starts there and runs down the
paragraphs in order. `GOBACK` returns to the caller, `STOP RUN` ends the whole run unit. `starts` says how it
is started: `transaction` (a CICS program), `batch` (a main program run by a job step), none (a subprogram
with `USING`: it only runs when called).

### `cobol.paragraph`

A `block` routine with no parameters and no return value; it works on the program's fields. `PERFORM X` is a
static call that returns; `PERFORM X THRU Y` runs X through Y in source order (one call per paragraph is listed).
Control falls from the end of a paragraph into the next one (`falls_into`) unless it ends with `GO TO`,
`GOBACK`, `STOP RUN`, `EXIT PROGRAM`, `EXEC CICS RETURN` or `XCTL` (`falls_into: null`). A paragraph reached by
`PERFORM` returns at its end instead of falling through: convert each paragraph to a function and the fall-through
to an explicit call of `falls_into` at the end of the sequential path. A `calls` entry whose `expr` starts with
`GO TO` is a jump: control never comes back (`dispatch: dynamic` for `GO TO ... DEPENDING ON`). Code before the
first paragraph is the routine `PROCEDURE-DIVISION`. `split_points` (every paragraph with more than one
statement) are lines where a statement starts outside any IF/EVALUATE/inline PERFORM.

A `COPY` in the PROCEDURE DIVISION is expanded, with its `REPLACING`: the copybook's paragraphs are routines of
the program (`origin` names the copybook and its lines; `lines` is the COPY statement's line), and its
statements are in the routine that holds the COPY. In an item's `source`, the program text is cut after each
COPY statement and followed by what that COPY brings in, as the compiler sees it: an entry with `copied_at` (the
COPY's line), `file`/`lines` (the copybook it comes from) and `text` with the REPLACING already applied and
nested copies in place (comments dropped, continuations joined). Convert that text where the COPY stands, as
written: never apply the COPY statement's REPLACING yourself. The same copybook copied 23 times is 23 entries,
each with its own replacements. When an operand could not be applied, or a REPLACING covers a copybook that
copies another one, `coverage` says so (`COPY REPLACING operand not applied`, `COPY REPLACING over a nested COPY
(dialect-dependent)`): check that text against the copybook. An `EXEC SQL INCLUDE m END-EXEC` in the
PROCEDURE DIVISION is expanded the same way (the SQL precompiler copies the member in).

### `cobol.section`

A section header: its routine holds the statements before its first paragraph and falls into that paragraph.
`PERFORM S` runs the section's own statements and every paragraph after it up to the next section (those
paragraphs carry the annotation `cobol.in-section=S`), then returns.

### `cobol.record`

A copybook's 01 record shared by the programs that copy it: fixed layout, byte `offset` and `length` for every
field (inside an OCCURS only `length`, per element). A program that copies it has a field of type
`{"t": "named", "ref": "cpy:NAME"}`. Group items are `record` types; `REDEFINES` items are `cobol.redefines`.

### `cobol.copybook-fragment`

A copybook with no 01 level (it starts at 05, 10...) copied inside a group of the program: its items become
direct members of that group. The type `cpy:NAME` lists them with offsets from the fragment's start; in the
program's group they appear with the same ids and offsets from the group.

### `cobol.redefines`

A field that shares the storage of the field named in `overlays` (same offset): writing one changes the other's
bytes. Convert as a union, a byte buffer with two views, or explicit conversions between the two
representations; never as two independent variables.

### `cobol.cics-commarea`

DFHCOMMAREA, the data a CICS program receives from its caller (LINK/XCTL) or from its own previous task
(pseudo-conversational RETURN TRANSID). It is passed by reference: changes are seen by a LINKing caller. Its
length is EIBCALEN; 0 means the first entry (no COMMAREA yet).

### `cobol.file-record`

A record under an FD: the buffer of a sequential/VSAM file. Several 01 records under one FD share the same
storage (the later ones carry `overlays`). `READ f INTO x` copies the record into x; `WRITE rec FROM x` copies x
into the record and writes it.

### ALTER

`ALTER P TO [PROCEED TO] Q` re-points the `GO TO` that is the whole body of paragraph `P`, at run time. Such a
paragraph is marked `alterable: {targets: [...]}`: the ids it can jump to, its own `GO TO` target first (a bare
`GO TO.` has none), then every `ALTER` target in source order. Its `calls` hold one `dynamic` jump whose
`candidates` are those targets. Each `ALTER` adds a `statement_behavior` entry `{kind: "alter", paragraph, to}` in
the routine that holds it (one per `P TO Q` pair). Convert the paragraph as a variable holding the current
target (initialised to the original `GO TO` target) and, where the `GO TO` stood, a dispatch on that variable
(a `switch` over `targets`); convert each `alter` entry as an assignment of that variable. An `ALTER` of a
paragraph that is not a single `GO TO` is reported in `coverage` and is not modelled: check it by hand.

### CICS and transactions (routine facts)

- `EXEC CICS RETURN` ends the task and commits its changes (`transactions`); with `TRANSID` the program is
  pseudo-conversational: it ends after sending a screen, and the terminal's next input starts the transaction
  again with the COMMAREA it passed (the note says which). Convert as request handlers that keep the COMMAREA as
  session state, not as a loop waiting for input.
- `EXEC CICS SYNCPOINT` commits, `SYNCPOINT ROLLBACK` rolls back; SQL `COMMIT`/`ROLLBACK` likewise.
- `READ ... UPDATE` holds a record lock until `REWRITE`, `DELETE`, `UNLOCK`, a SYNCPOINT or the end of the task
  (`resources`, scope `manual`). `OPEN`/`CLOSE` of batch files and SQL cursors are resources too.
- `handles`: `CICS RESP (DFHRESP)` (the program tests the RESP value instead of letting CICS raise),
  `CICS HANDLE ...` (registered handlers that jump to a paragraph), `SIZE ERROR`, `AT END`, `INVALID KEY`,
  `ON EXCEPTION`/`ON OVERFLOW`, `SQLCODE`. `raises`: `EXEC CICS ABEND`.
- Store accesses carry `record` (the type of the INTO/FROM record, when it is a copybook record) and `key`
  (the RIDFLD field).

### CICS commands

Every `EXEC CICS` is a routine `commands` entry, in source order: `command` (the form: the command word, plus
its qualifier where it has one), `line`, `text`, `options`, `target`, `supported`, `evidence`. Each option holds
an operand: `{"literal": "ACCTDAT"}` (a quoted literal's contents, exactly; a number is an integer),
`{"field": "<field id>"}` (with `"text"` when the name is qualified `X OF Y` or subscripted `X(I)`: the field
is X's id, the text says which occurrence), `{"length_of": "<field id>", "bytes": 41}` (`LENGTH OF X`; `bytes`
is one occurrence's length, absent under OCCURS DEPENDING ON), `{"label": "<paragraph id>"}` (HANDLE ABEND
LABEL, HANDLE CONDITION), `true` (a bare keyword: `UPDATE`, `ERASE`, `NOHANDLE`) or `{"unresolved": true,
"text"}` (not a literal, nor one data item of the program: write it from the text, and say how). A bare
qualifier word is not an option (`TEXT` of SEND TEXT, `TD` of WRITEQ TD, `ABEND` of HANDLE ABEND); a qualifier
with a value is (`MAP` of SEND MAP, `PROGRAM` of INQUIRE PROGRAM).

`target`: `file:<name>` (FILE/DATASET), `screen:<MAPSET>.<MAP>` (SEND/RECEIVE MAP; the mapset defaults to the
map), `screen:TERMINAL` (SEND TEXT, plain SEND), `prog:<name>` (XCTL, LINK, INQUIRE PROGRAM), `transaction:<id>`
(RETURN TRANSID), `queue:<name>` (WRITEQ TD QUEUE), when the operand is a literal or a field whose VALUEs give
exactly one name; else `null`.

The commands and options structured (anything else is kept with `"supported": false`, its options not in the
list under `unsupported`, and the program is an `order.json` blocker, reason `unsupported platform command:
<form> <option>`):

| command | options |
|---|---|
| `SEND MAP` | MAP MAPSET FROM CURSOR ERASE FREEKB RESP MAPONLY DATAONLY ERASEAUP ALARM |
| `RECEIVE MAP` | MAP MAPSET INTO RESP RESP2 |
| `SEND TEXT` | FROM LENGTH ERASE FREEKB |
| `SEND` (plain: FROM, no MAP/TEXT/CONTROL) | FROM LENGTH ERASE NOHANDLE |
| `RETURN` | TRANSID COMMAREA LENGTH |
| `XCTL` | PROGRAM COMMAREA LENGTH |
| `LINK` (a call: `calls` edge, not a navigation) | PROGRAM COMMAREA LENGTH |
| `READ` | FILE/DATASET INTO LENGTH RIDFLD KEYLENGTH UPDATE RESP RESP2 |
| `STARTBR` | FILE/DATASET RIDFLD KEYLENGTH GTEQ RESP RESP2 |
| `READNEXT`, `READPREV` | FILE/DATASET INTO LENGTH RIDFLD KEYLENGTH RESP RESP2 |
| `ENDBR` | FILE/DATASET |
| `WRITE` | FILE/DATASET FROM LENGTH RIDFLD KEYLENGTH RESP RESP2 |
| `REWRITE` | FILE/DATASET FROM LENGTH RESP RESP2 |
| `DELETE` | FILE/DATASET RIDFLD RESP RESP2 |
| `HANDLE ABEND` | LABEL CANCEL |
| `HANDLE CONDITION` | PGMIDERR |
| `ABEND` | ABCODE |
| `ASSIGN` | APPLID SYSID |
| `INQUIRE PROGRAM` | PROGRAM NOHANDLE |
| `ASKTIME` | ABSTIME |
| `FORMATTIME` | ABSTIME YYYYMMDD DATESEP TIME TIMESEP |
| `WRITEQ TD` | QUEUE FROM LENGTH RESP RESP2 |
| `SYNCPOINT` | ROLLBACK |

An item's `context.commands` carries the commands of the routines (or routine parts) it covers.

### CICS values and EIB fields

The converter never picks a CICS number by guess; the plug-in records each one from its catalog
(`platform.json`, every entry citing the IBM pages it is read from):

- routine `platform_values`: `{name, value, line}` for each use. `DFHRESP(NAME)` (name as written, e.g.
  `"DFHRESP(NOTFND)"`) has the integer EIBRESP number (`NORMAL` 0, `NOTFND` 13, `DUPREC` 14, `ENDFILE` 20 ...).
  A DFHAID or DFHBMSCA constant the program does not declare itself (`DFHPF3`, `DFHRED`, `DFHBMPRF`) has its
  byte as two upper-case hex digits (`"F3"`, `"F2"`, `"61"`). Only a byte IBM documentation fixes is recorded: a
  constant the catalog has no `value` for (printer orders, outlining ...) is not listed, and the translator must
  read the source.
- `DFHRESP(NAME)` with a name the catalog lacks, and every `DFHVALUE(NAME)` (no CVDA numbers are cataloged yet),
  are not guessed: they are `unresolved` entries of the unit (type `platform value`).
- unit `eib`: the sorted EIB field names the program names (`EIBAID`, `EIBCALEN`, `EIBRESP` ...), except one the
  program declares itself.
- `model.json` `platform` lists `DFHRESP` (kind `values`) beside `DFHAID` / `DFHBMSCA` when a program uses them.

### Coverage

`coverage` counts data items, statements and paragraphs. Not modelled yet (listed under `unmapped`): copybooks
not in the folder (DFH*, CMQ*: their fields are unknown), `COPY ... REPLACING` in the DATA DIVISION, a `COPY` in
the PROCEDURE DIVISION that cannot be expanded (copybook not in the folder; `COPY cycle or depth over 8`), a
REPLACING operand that cannot be applied, a REPLACING over a nested COPY (dialect-dependent),
`EXEC DLI`, an `ALTER` of a paragraph that is not a single `GO TO`, `ENTRY`, SORT/MERGE, nested programs,
66 RENAMES, SCREEN/REPORT SECTION items, SYNCHRONIZED slack bytes.
