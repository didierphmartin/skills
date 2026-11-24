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
  (`transfers` edges to `prog:` / `transaction:`): control moves on and does not come back. LINK and XCTL edges to
  `prog:` carry `via: "program-definition"` (the region's program definition names the code: a TXSeries PD may name a
  source of another name, which its `stands_for` edge resolves); a native `CALL` has no `via` and stays on its name.
- Source format is read per line: Micro Focus `$SET SOURCEFORMAT"VARIABLE"` (code past column 72) and
  `SOURCEFORMAT"FREE"` (column 1 `*` or `/`: a comment line) are honoured from the line after the directive; a
  `$SET` line is a directive, listed in the program's `directives`, never code; a commented-out one (column 7 `*`
  or `/`) is a comment. ISO `>>SOURCE FORMAT FREE` is ISO free format (only `*>` comments); in a source that also
  has `$SET` lines it is an unresolved fact of type `source format` (ISO or Micro Focus free is not decided; the
  lines are read as ISO free), as is a SOURCEFORMAT value other than FIXED, FREE, VARIABLE (e.g. `"TERMINAL"`:
  the lines after it keep their format).
- Every other directive option of the program's source (`$SET NOTRUNC IBMCOMP`, `CBL TRUNC(BIN),ARITH(EXTEND)`,
  `PROCESS NUMPROC(PFD)`, ...) is not applied: every program runs under the application's platform profile. Each is
  an unresolved fact of type `compile directive` of the program, naming the option as written, its line and, where
  the documentation says, the profile key it bears on (`numbers.trunc` for TRUNC/NOTRUNC, `numbers.binary_size` for
  IBMCOMP/NOIBMCOMP, `numbers.sign` for SIGN and IBM's CHAR, `encoding` for CHARSET, `dialect`, `arith` for IBM's
  ARITH). A program compiled with options its profile does not state needs a decision (a profile file for the
  application, or a change): a converter reports it, never runs it as if it did not say so.
- A copybook is read in the format in effect where it is copied (Micro Focus carries the includer's format into
  the copybook; a `$SET` in the copybook holds inside it). A copybook nothing copies is read by its own lines; one
  copied under two formats too, and each COPY of it (and the copybook) has an unresolved `source format` fact
  naming both: read the copybook's text before trusting its layout. So does a copybook in a COPY cycle whose format
  never settles (copied under one format, then another, round after round): the fact says it "does not settle" and
  names the formats seen.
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
- What resolves a target: the field's `VALUE` and the `MOVE`s into it in the same program, a `MOVE` of a literal or of
  another field read the same way, through any chain of such `MOVE`s (a cycle stops the chain, partly resolved). A
  figurative constant (`SPACES`, `LOW-VALUES`, ...) moved to the field, to a group holding it or to an item
  overlapping it (to the whole item: a receiver with a reference modification, `G(1:4)`, `PGM OF G(1:4)`, `TBL OF T
  (I)(1:3)`, is a partial write; a subscripted table element, `TBL OF T (I)`, is whole), and `INITIALIZE` without
  `REPLACING`, reset the field and give no name. Anything else that writes the field's bytes makes it partly resolved:
  a `MOVE` from another kind of source (`X OF Y`, `X(1:8)`, a function), a `MOVE` of anything else into the field with
  a subscript or reference modification (after any `OF`/`IN` qualifiers), `ACCEPT`, `READ`/`RETURN ... INTO`,
  `STRING`/`UNSTRING ... INTO`, `CALL ... USING` by reference, a receiving `EXEC CICS` option (the
  form's `writes` in the command table, see "CICS commands": `INTO`, `SET`, a receiving `LENGTH`, `RESP`, `RESP2`,
  ...; an option the form's page does not document; every option of a form whose options are not verified, such as
  `GET CONTAINER`; every option of a CICS command the table does not know, such as `GET COUNTER`, `WEB READ` or
  `BIF DEEDIT`), `EXEC SQL ... INTO` (any verb) or
  `GET DIAGNOSTICS :x =`, arithmetic, `SET` (a condition name of it too), `INSPECT ... REPLACING`, and any write (a
  `MOVE` included) to a group that holds the field or to an item whose bytes overlap it by `REDEFINES` (from the
  program's data layout, never from names). A field in the `LINKAGE SECTION` or `EXTERNAL` has a value set outside
  the program: partly resolved too, and so is a field not in the program's data layout (undeclared, or in a copybook
  not found): what holds or overlaps it is unknown. Any `EXEC` other than CICS and SQL (`EXEC DLI`, ...) counts every
  name in it as written. Writes in another program of the same file do not count. Not seen: `RECEIVE MAP` without
  `INTO` writes the map's input record implicitly (`<MAP>I`); it is not counted as a write of any field.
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
    the map name; MAP/MAPSET given by a variable are resolved as a dynamic call's target is, one edge per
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
- 88 levels (`conditions`): `IF WS-OK` tests the field against the listed values (`A THRU B` is a range: the
  value's `thru`); `SET WS-OK TO TRUE` moves the first value. Each value is `{text, kind}`. A literal's `text` is
  its characters without the quotes, every space inside kept (a doubled quote is one; `N'..'`, `G'..'` too, the
  prefix in either case): a quoted `'SPACES'` is the `literal` six letters, `SPACES` the `figurative` constant;
  `'000'` is a `literal`, `000` a `number`; `X'00'` is `hex` (the digits). `ALL '*'` is kind `all` with text `*`
  (the item filled with `*` repeated; `ALL X'00'` adds `of: "hex"`), and `ALL SPACES` is the `figurative`
  `SPACES`. `other` is kept as written, not interpreted: a name standing for a value, `ALL` before a name or a
  number (`ALL WS-C`), a `Z'..'` or `B'..'` literal; a converter refuses it rather than guess. A malformed value
  (`THRU` or `ALL` with nothing after it) makes no value: the condition keeps the values before it and the
  program (or copybook) gets an unresolved `condition value` naming it.
- `initial` is the VALUE clause as written: a literal keeps its quotes and every space inside it (a literal
  continued on the next line includes the spaces up to column 72); only spacing outside literals is made one
  space. (A condition value is not written this way: see the 88 levels above.)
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

A COPY of a copybook's 01 record (`COPY COCOM01Y.` alone) is a field `named` after the copybook's shared type. When
the program declares more items after the COPY, under that 01 (`COPY COCOM01Y.` then `05 CDEMO-CU00-INFO.`), the
record is the program's own: a `record` field holding the copybook's fields (their copybook ids and offsets) then
the program's items (offsets continuing), with the length of the whole (CardDemo's COUSR00C CARDDEMO-COMMAREA is
194 bytes, the copybook's type 160). Generate that record from the field, not from the copybook's type (which stays
in `uses_types`, unchanged). Where a copied part starts, under such a record or under a program's own group (a
COPY of a fragment), the field has `origin` {`file`, `lines`}: the copybook and the item's lines there; its
`lines` are the COPY statement's.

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
its qualifier where it has one), `line`, `text`, `options`, `target`, `known`, `supported`, `evidence`. Each option
holds an operand: `{"literal": "ACCTDAT"}` (a quoted literal's contents, exactly; a number is an integer),
`{"field": "<field id>"}` (with `"text"` when the name is qualified `X OF Y` or subscripted `X(I)`: the field
is X's id, the text says which occurrence), `{"length_of": "<field id>", "bytes": 41}` (`LENGTH OF X`; `bytes`
is one occurrence's length, absent under OCCURS DEPENDING ON), `{"label": "<paragraph id>"}` (HANDLE ABEND
LABEL, HANDLE CONDITION, HANDLE AID), `true` (a bare keyword: `UPDATE`, `ERASE`, `NOHANDLE`) or `{"unresolved":
true, "text"}` (not a literal, nor one data item of the program: write it from the text, and say how). A bare
qualifier word is not an option (`TEXT` of SEND TEXT, `TD` of WRITEQ TD, `ABEND` of HANDLE ABEND); a qualifier
with a value is (`MAP` of SEND MAP, `PROGRAM` of INQUIRE PROGRAM).

`target`: `file:<name>` (FILE/DATASET), `screen:<MAPSET>.<MAP>` (SEND/RECEIVE MAP; the mapset defaults to the
map), `screen:TERMINAL` (SEND TEXT, plain SEND), `prog:<name>` (XCTL, LINK, INQUIRE PROGRAM), `transaction:<id>`
(RETURN TRANSID), `queue:<name>` (WRITEQ TD QUEUE), when the operand is a literal or a field that resolves (see
"Dynamic calls") fully to exactly one name; else `null` (a partly resolved field has no target).

**The command table** is `plugins/cobol/cics_txseries.json`: TXSeries for Multiplatforms 9.1's 125 command forms,
each with its IBM page (`url`, under `https://www.ibm.com/docs/en/SSAL2T_9.1.0/com.ibm.cics.tx.doc/reference/`),
its `options` (the page's syntax diagram and option descriptions together; `RESP`, `RESP2`, `NOHANDLE` and `NOEDF`
are common to every form), the options whose operand it writes (`writes`, which the resolver uses: see "Dynamic
calls"), its `conditions`, the options the page says TXSeries ignores (`ignored`) or does not support
(`txseries_unsupported`), and its tier. `known: true` means the form is in the table. A statement is the form
whose words it has: the command word, then the qualifier (`READQ TS`, `INQUIRE FILE`, `SET FILE`); `SEND` and
`RECEIVE` by the option present (`MAP`, `TEXT`, `CONTROL`; none: the terminal form); the APPC forms of `SEND`,
`RECEIVE` and `CONVERSE` by an option only they have (`CONVID`, `STATE`, `INVITE`, `LAST`, `CONFIRM`); the browse
forms of INQUIRE by `START`, `NEXT` or `END`; `SET FILE ... CLOSED` (`DISABLED`, `ENABLED`, `OPEN`), `INQUIRE TASK
LIST` and `PERFORM STATISTICS RECORD` by that word. Form names are the index's, but the terminal forms are plain
(`SEND`, `RECEIVE`, `CONVERSE`), `ASSIGN CHANNEL` is `ASSIGN`, `INQUIRE TERMINAL or NETNAME` is `INQUIRE TERMINAL`,
`INQUIRE TSQUEUE/TSQNAME` is `INQUIRE TSQUEUE` and `PERFORM SNAP API` is `PERFORM SNAP`. A command not in the table
(`SEND PAGE`, `ROUTE`, `WEB READ`, `GET COUNTER`, ...) keeps its P1b name and `known: false`. The table also
holds TXSeries 10.1's `GET CONTAINER` and `PUT CONTAINER` (`release: "10.1"`, the 10.1 page cited, options not
recorded): tier 2 with the channels reason.

**Supported is decided at export**, from the application's platform profile (`cics`: `cics-ts` or `txseries`); the
manifest hands the table to the core as the plug-in's platform command rules. A command is supported when the
converter runs it: its form is tier 1 with no `reason`, every option it names is on the form's page (or common),
and none is blocked with a reason (the profile's platform's `platform_option_reasons` first, then
`option_reasons`); the options that are not go in `unsupported`. The program is then an `order.json` blocker:

- a form not in the table, or an option not on its page: reason `unsupported platform command: <form> <option>,
  ...` (one row per program, as in P1b);
- a tier-2 form, a tier-1 form not built yet, or an option blocked on a tier-1 form: the reason below, one row
  per reason with `commands` (the forms, and the options blocked);
- a tier-1 form whose options are not verified (none today): reason `options not verified`; a tier-2 form whose
  page shows none (`SET TRANCLASS`, the container commands) is blocked by its reason.

Tier 1 (the application API) is the same under both platforms (CICS TS has every tier-1 command; an option only
CICS TS documents stays a blocker until its page is read): ABEND, ADDRESS (COMMAREA, EIB), ASKTIME, ASSIGN,
CANCEL, DELAY, DELETE, DELETEQ TD, DELETEQ TS, DEQ, ENDBR, ENQ, FORMATTIME, HANDLE ABEND, HANDLE AID, HANDLE
CONDITION, IGNORE CONDITION, INQUIRE FILE, INQUIRE PROGRAM, INQUIRE TRANSACTION, LINK, LOAD, POP HANDLE, PUSH
HANDLE, READ, READNEXT, READPREV, READQ TD, READQ TS, RECEIVE, RECEIVE MAP, RELEASE, RESETBR, RETRIEVE, RETURN,
REWRITE, SEND, SEND CONTROL, SEND MAP, SEND TEXT, SIGNOFF, SIGNON, START, STARTBR, SYNCPOINT, UNLOCK, VERIFY
PASSWORD, WRITE, WRITE OPERATOR, WRITEQ TD, WRITEQ TS, XCTL. On these, an option that sets a pointer (`SET`,
`ENTRY`, ADDRESS `CWA`/`TWA`/`TCTUA`, INQUIRE PROGRAM `ENTRYPOINT`/`LOADPOINT`) is blocked with "pointer storage",
`CHANNEL` (ASSIGN, LINK, XCTL, RETURN) with the channels reason, and, under `txseries` only, RETURN `IMMEDIATE`
with "refused: TXSeries limits it to CICS Transaction Gateway terminals" (the RETURN page; the runtime refuses it
too) and INQUIRE PROGRAM `RESCOUNT`/`USECOUNT` with "not supported on TXSeries: the command's TXSeries page says so"
(the options a page says TXSeries does not support, `txseries_unsupported`, but those it ignores: WRITE MASSINSERT
stays supported, the runtime ignores it).

**Not built yet.** Tier 1 is the API a request handler can run; the converter builds it family by family, and the
families no application has shown yet are deferred (P1c Tasks 9-12) until client code shows they are used. Until
then a tier-1 form of such a family has `reason: "not_built"` ("family not built yet: deferred until client code
shows it is used"): ADDRESS, CANCEL, DELAY, DEQ, ENQ, INQUIRE FILE, INQUIRE TRANSACTION, LOAD, RECEIVE, RELEASE,
RESETBR, RETRIEVE, SEND CONTROL, SIGNOFF, SIGNON, START, UNLOCK, VERIFY PASSWORD, WRITE OPERATOR; and an option of a
built form that the converter has not built is blocked with `option_not_built` ("option not built yet: deferred
until client code shows it is used": FORMATTIME `MMDDYYYY`, `NOHANDLE` on ASKTIME or LINK, READ `GENERIC`, RETURN
`IMMEDIATE` under `cics-ts`, ...). P1b's options (the table below) are never among them. These are blockers in
`order.json`, so the model lists every command a conversion must report.

| tier 2 | forms | reason |
|---|---|---|
| conversational | CONVERSE | conversational: a request handler cannot wait for the next screen; the program needs restructuring |
| intersystem | ALLOCATE, CONNECT PROCESS, CONVERSE (APPC), SEND (APPC), RECEIVE (APPC), ISSUE ABEND/CONFIRMATION/ERROR/PREPARE/SIGNAL, EXTRACT PROCESS/ATTRIBUTES/TCPIP, FREE, WAIT CONVID | intersystem communication: the backend's integration design decides |
| system programming | every other INQUIRE (the browse forms too) and every SET, PERFORM SNAP/SHUTDOWN/STATISTICS RECORD, COLLECT STATISTICS, CHANGE TASK, CHANGE PASSWORD, SUSPEND, WAIT EVENT, POST, WAIT TERMINAL | system programming: no meaning in a request handler |
| diagnostics | DUMP, DUMP TRANSACTION, TRACE, ENTER, JOURNAL, WAIT JOURNAL | diagnostics: the backend's logging decides |
| pointer storage | GETMAIN, FREEMAIN | pointer storage |
| channels | the `CHANNEL` option; GET CONTAINER, PUT CONTAINER | channels: not verified on TXSeries 9.1; decided when a program uses them |

The table also holds what the runtime copies for TXSeries: the conditions it accepts but never raises
(`never_raised`, from the HANDLE CONDITION page; HANDLE AID `LIGHTPEN`, `OPERID`, `TRIGGER`), the ASSIGN options
with fixed values (`assign_fixed`: BTRANS, GCHARS, GCODES, MSRCONTROL, OPCLASS, RESTART, UNATTEND), and the options
it ignores (WRITE MASSINSERT, GETMAIN NOSUSPEND, ...; LOAD of a program is ignored: the form's `note`).

P1b's table (the commands and options CardDemo uses, all tier 1) is `cics_commands.SUPPORTED`:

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
