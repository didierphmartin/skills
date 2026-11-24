# BMS (codemap plug-in `bms`)

How to read what this plug-in extracted from CICS BMS map sources (`.bms`). Served by codemap's `guides` tool.

## Kinds

| kind | id | role | what it is |
|---|---|---|---|
| `screen` | `screen:MAPSET.MAP` | store | one map (`DFHMDI`) of a mapset (`DFHMSD`), upper case; a mapset with two maps gives two screens |

## Screen document

Each screen has a `screen_model` document: map size, `ctrl`, language and mode, the symbolic map names
(`MAPI`, `MAPO`, in the copybook named after the mapset), and every field (`DFHMDF`) in macro order.

- A field is named or unnamed (unnamed ones are labels and stoppers). `length: 0` fields are kept with `stopper: true`.
- `input` is true for `UNPROT`; `cursor` for `IC`. `POS=n` offsets are converted to row and column with the map width.
- `initial` text has its quotes decoded (`''` is `'`, `&&` is `&`).
- Operands the plug-in does not model are kept in `other`, never dropped.
- Columns 73 to 80 (sequence numbers), comment lines, continuation lines and `TITLE`/`PRINT`/`EJECT` are handled.
- Every field cites the evidence of its macro statement.

### `bms.map`

One screen: a map of a mapset. Read the document top to bottom like the terminal: `size` is rows by columns, `fields`
are in macro order, each at `row` and `col` with `length` (the attribute byte sits one column before `col`).

- `input`: the user can type in it (`UNPROT`). Everything else is output: labels, protected data, stoppers.
- `cursor`: the field that gets the cursor when the map is sent (`IC`). At most one per map is meaningful.
- `stopper`: a `length: 0` field. It only ends the previous input field so the user cannot type past it; it carries no data.
- `symbolic`: the names of the input and output structures a program uses (`MAPI`, `MAPO`) and the copybook that holds them.
- `other` (on the map or a field): operands the plug-in keeps as written but does not model. Each is also a `coverage` entry (`BMS operand FOO`).

#### `repeats`

`repeats` lists parts of the screen that repeat, such as the rows of a list screen. It is a labelled heuristic, a
reading aid that a consumer (P2) may reject: nothing in the macro source says "these rows are a list".

- `rule`: how it was found. `numbered-names`: fields of one stem with a numeric suffix (`SEL0001`, `SEL0002`, ...),
  the same `length` and `attrb`, at least three, one per row at a constant `row_step`. A single letter after a run
  (`TRTSEL1` to `TRTSEL7`, then `TRTSELA`) joins when it sits on the next row in step. `occurs`: a field with `OCCURS`.
- `rows`: every row the repeat covers; `row_step`: the distance between rows (0 for `occurs`).
- `columns`: one per stem, each with its own `rows`, its `names` (the field names) and `ordinals` (the suffixes, in the
  same order). Columns can have different rows: a column whose rows are a subset of another's, at the same step,
  joins that column's repeat (a selector on every row, a status on all but the first).
- A numbered pair or a run that breaks the row step is not a repeat. Check the fields themselves when it matters.

#### `coverage`

Per file: `total` counts the macro statements the plug-in processes (`DFHMSD`, `DFHMDI`, `DFHMDF`; `TITLE`, `PRINT`,
`EJECT`, `SPACE` and `END` are not counted; `DFHMSD TYPE=FINAL` is counted and mapped). One rule everywhere: an
operand the plug-in does not model stays in `other` (on the map, whether it was written on `DFHMSD` or `DFHMDI`, or on
the field) and is an `unmapped` entry `BMS operand NAME`; a statement with any such operand is not `mapped`. A
statement outside a map is also unmapped.
