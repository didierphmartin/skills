# Python 3.12: mapping rules by shared kind

The model is the same for every source language. These rules map its shared kinds to Python. For a plug-in kind
(`lang_kind`), read the guide section the bundle gives in `guides`; it says what the kind means. `guide_general` gives
what holds for every kind (value semantics, subscript base, transactions). If a kind has
neither a rule here nor a guide section, report it.

`<base>` is the package from `target`. The support package `<base>.support` (generated) gives you `decimals`,
`fixed_text`, `ref.Ref`, `keyed_store` (`KeyedStore`, `StoreResult`, `Resp`, `InMemoryKeyedStore`), `commit`
(`Commit`, `InMemoryCommit`), `blocker_error.BlockerError`, `equivalence` (`EquivalenceCase`, `EquivalenceResult`).
Every generated module starts with `from __future__ import annotations`; write yours the same way.

## Types (`type.t`)

| t | Python | notes |
|---|---|---|
| `int` | `int` | `signed: false` values never go below 0; `bits` and overflow `wrap`: mask explicitly (`& 0xFFFF_FFFF`) |
| `decimal` | `Decimal` at the model's `scale` | never `float` for a decimal; generated record classes expose `<FIELD>_PRECISION` / `_SCALE` |
| `float`, `bool`, `char` | `float`, `bool`, `str` of length 1 | |
| `text` | `str` | `fixed: true`: held at its length with `fixed_text.fit(v, length, padding)` (generated properties do it on assignment) |
| `date`, `time`, `timestamp` | `datetime.date`, `.time`, `.datetime` | `format` gives the text or number form |
| `named` `by: value` | the generated or converted class; **copied** on assignment (`copy()`) | generated properties copy |
| `named` `by: reference` | the class; assignment shares the object | |
| `record` (inline) | a nested class (generated for record layouts): `Outer.Inner()` | |
| `array` | `list` of `count` or `max` elements, **0-based** in Python; `count_from` names the field holding the number in use | translate the source's subscripts to 0-based explicitly (`guide_general` states the source base) |
| `collection` | `list`, `set`, `dict` | |
| `ref` | the referenced type; `nullable: true` → `X | None` | `ownership: owned` → the holder closes it (`with`) |
| `function` | `collections.abc.Callable[[...], R]` | |
| `param` | a `TypeVar` | |
| `unknown` | report it | |

Field attributes: `conditions` → generated `is_<cond>()` / `set_<cond>()`; on a group (byte layout) they compare
and write the group's whole bytes (a literal padded with spaces, a figurative constant filling it); on a table they
take the 0-based occurrence (`is_<cond>(i)`); a range, a number on a group, or an item with no byte layout (value
classes) gets a `condition <name> on ...: write it by hand` note, never silence. Each value is read by its kind
(schema 0.7 `{text, kind}`: a literal is its characters, leading spaces kept; a figurative constant by any spelling,
SPACE as SPACES; `all`, `hex`, `number`); a value of kind `other` is never generated (a note); a 0.6 export's string
values are read by their form; `overlays` → generated properties over
the overlaid field (when not generated, the plan said `Not generated`: report it); `initial` → the initial value.

## Behavior (`behavior`)

| key = value | Python |
|---|---|
| `rounding` = `half-up` / `half-even` / `truncate` / `none` | `decimals.rounding("<value>")`, applied where the value is set to its scale (`Decimal.quantize`); intermediate results in a `decimal.localcontext()` when the source computes with more digits |
| `overflow` = `error-branch` | `f = decimals.fit(v, precision, scale, mode)`; `if f.size_error:` run the error branch and keep the target unchanged |
| `overflow` = `truncate-high` | `decimals.truncate_high(v, precision, scale, mode)` |
| `overflow` = `exception` | `decimals.exact(...)` (raises `ArithmeticError`) |
| `overflow` = `wrap` | arithmetic masked to the bit width |
| `overflow` = `undefined` | report it; do not pick a behavior silently |
| `padding` | `fixed_text.fit(v, length, "space-right" / "zero-left" / "none")` |
| `null` = `never` | check at the boundary (`if v is None: raise ValueError`) |
| `encoding`, `collation` | Python strings are Unicode; comparisons that depend on a collation (`ebcdic`, `binary`) use an explicit sort key; report when the order matters and is not stated |
| `undefined` | report each listed construct |

## Structure

| model | Python |
|---|---|
| `module` with routines and no types | a class assembled by the script from your **members**: its data is the generated `<Unit>Storage` in `self.ws`, its collaborators are `__init__` parameters (see `target.skeleton`) |
| a unit assembled from parts | **one instance per run** (its storage starts fresh each time): callers create it for each run, never keep one shared |
| a routine | a method named as `target.part.methods` says (whole items: snake_case of the routine name) |
| `block` routines | methods; control that falls from one block into the next (a `fallthrough` obligation, from `falls_into`) is an explicit call at its end |
| `type` (`type_info.category` class / interface / enum / record / struct / union) | class / `typing.Protocol` / `enum.Enum` / `dataclass` / class / class with the overlay properties |
| `extends`, `implements`, `overrides` | base classes (a library base outside the source: report it); an interface is a `Protocol` the class satisfies |
| `function`, `method`, `constructor` | function / method / `__init__`; `destructor` → `close()` and `__enter__`/`__exit__` |
| visibility `private` / `file` | a leading `_` |

## Calls (`calls[].dispatch`)

| dispatch | Python |
|---|---|
| `static` | a direct call |
| `virtual`, `interface` | a call on the object as declared (the implementation is given to `__init__`) |
| `pointer`, `dynamic` with candidates | a `dict` of the candidates, keyed as the source selects them |
| `pointer`, `dynamic` with no candidates | report it |
| a target in `order.json → blockers` | the generated protocol (a collaborator); its stub raises `BlockerError` |

## Failure, resources, transactions, concurrency

| model | Python |
|---|---|
| `raises` `exception` | the converted exception class, or the nearest built-in (`IllegalArgumentException` → `ValueError`, `IllegalStateException` → `RuntimeError`; say so in `how`) |
| `raises` / `handles` `error-code`, `errno`, `condition` | a response value the caller tests (`StoreResult.resp`, a result field, a return code) exactly where the source tests it |
| `resources` `scope: block` | a `with` block that closes on every path |
| `resources` `scope: manual` (held across routines, e.g. a record lock) | acquire and release at the stated points (`read_for_update`, `rewrite`, `unlock`); release on **every** path, including the error paths (`unlock` on a key no longer locked does nothing, so "the end of the task" is an `unlock` before the commit and in a `finally`); test it |
| an exception the source does not handle (an abend) | let it propagate after releasing what is held; roll back when the model states a rollback point, else report what happens to uncommitted changes |
| `transactions` commit point | `self.commit.commit()` at that point (`Commit` collaborator); rollback → `self.commit.rollback()` |
| `transactions` with no commit point declared | add none; keep the operations separate, and test that |
| `concurrency` `synchronized` | a `threading.Lock` held for the same scope; threads started → `concurrent.futures` |

## Stores (`stores[]`, `ops` letters C R U D)

| store kind | Python |
|---|---|
| `table` | SQLAlchemy Core with the same SQL (`text()`, named parameters), in `with engine.connect()` / `engine.begin()` blocks; tests on SQLite in memory (`create_engine("sqlite://", poolclass=StaticPool)`) |
| `file`, `queue` (keyed records) | the `KeyedStore[K, R]` collaborator: `read`, `read_for_update` (locks), `rewrite` (needs the lock, releases it), `write`, `delete`, `unlock`; its record and key types come from the model when it states them (the skeleton shows them), otherwise a `binding` obligation asks for them |
| `screen`, `endpoint` | a `Protocol` for what the unit sends and receives; report that its implementation is left to the project |

## Records over bytes and the runtime (when the bundle has `runtime`)

- Generated records and unit storage are views over bytes (`Area`): each property reads and writes its own bytes
  through a `Field`, as the source stores them (signs, packing, padding, truncation on assignment). An item that
  overlays another reads the same bytes. `area()` gives the bytes, `to_bytes()`/`from_bytes(b)` copy them, `copy()`
  gives a record with its own bytes; assigning a group copies bytes (a group move); a table is a sequence
  (`rec.table[i]`). New storage starts as X'00' bytes, then the initial values the model states. An elementary
  item's bytes are `<item>_area()` (`self.ws.ws_resp_cd_area()`), a group's or record's `.area()`; an item that
  overlays a record is a view over the same bytes.
- Number storage is the run's platform profile's (`platform_profile.numbers`), applied by the runtime's number codec
  (`num`), never by generated code: the sign byte of signed character-digit numbers (`sign`), how far a binary
  receiver keeps a value (`trunc`), the byte order of native binary items on the original machine (`comp5`: `big`
  or `little`, never the host's) and the binary sizes the layouts were computed with (`binary_size`; an item whose
  size differs under `mf` is refused: the model gives its record no layout, and the generated views of that record
  refuse any use of its bytes). A binary item's size error (ON SIZE ERROR) is decided by its PICTURE's digits under
  dialect `ibm` whatever TRUNC says, COMP-5 too (IBM's rule; the oracle's GnuCOBOL looks at the bytes there:
  `python-test/divergences.json`); under `mf` a value beyond the PICTURE that fits the bytes is refused. The runtime's API entry for `num`
  states each value's rule and its source. A recorded case states the TRUNC it was recorded under (`trunc`);
  `oracle_case.run` refuses one that differs from the profile's. Generated code assigns values; it never writes a sign byte or masks
  a binary value itself.
- Arithmetic results go through the runtime (`store` / `store_on_size_error` with the target item's description from the runtime), output
  through `console.display` (numbers as `num.display` prints them), files through `CobolFile` (the status every
  verb returns), text operations through `strings`, the clock through `clock`, the end of the run through
  `program.StopRun` / `program.set_return_code`. The `api` file named in `runtime` lists every signature.
- Intrinsic functions: a `FUNCTION` call is a call to the runtime's `intrinsic` module — `numval`, `numval_c`,
  `test_numval`, `test_numval_c`, `integer_of_date`, `date_of_integer`, `integer_of_day`, `day_of_integer`,
  `test_date_yyyymmdd`, `trim`, `upper_case`, `lower_case`, `reverse`, `mod`, `rem`, `current_date` — never a helper
  written in the program (no hand-made NUMVAL, date arithmetic, TRIM or case mapping). Import the module and call
  through it (`from <runtime package> import intrinsic`, then `intrinsic.test_numval(x)`), never the names
  (`from ...intrinsic import test_numval` puts a `test_*` function in a test module's namespace, and pytest collects
  it as a test). Whose rules the module follows is stated at the top of its API entry: one vendor's compiler and
  release (a later release of the same vendor where a function is marked), with the open-source compiler the
  recorded cases run on as the oracle; another vendor's rule only where the platform profile names that dialect
  and the function says so. `upper_case`, `lower_case` and
  `reverse` of a zero-length value (`trim` of all spaces) return "": there is no character to convert (the vendor's
  "at least one character" is a rule on the declared operand; the oracle gives the same). FUNCTION CURRENT-DATE is
  `intrinsic.current_date()` only: it is the same function as `clock.current_date` (frozen: hundredths 00, offset
  +0000; real clock: the local offset), so there is one route, never a date built from `clock.now()`. `upper_case` /
  `lower_case` implement the C locale only (a-z/A-Z) and refuse any other `locale`. Pass `decimal_comma=True` when
  the program has DECIMAL-POINT IS COMMA, the program's currency string to `numval_c` when it is not `$`; leave
  `arith`, `locale` and `dialect` out: their defaults are the run's platform profile's (model.json
  `platform_profile`: `arith`, `locale`, `dialect`), so a program compiled with ARITH(EXTEND) is stated in the
  profile, not in the call. A trailing `cr` / `db` in lower case is refused by `numval_c` / `test_numval_c` under
  either dialect. A `RuntimeRefusal` from it is a result IBM leaves undefined
  (invalid NUMVAL text, a date out of range, MOD by zero): let it propagate; never replace it with a value. A function
  the module does not have is a note, not a helper.
- INITIALIZE: call the generated `initialize()` of the record or group (`self.ws.acct_rec.initialize()`, an
  occurrence: `rec.table[i].initialize()`); a REPLACING phrase is `replacing={"numeric": 0, "alphanumeric": "N"}`
  (keys: the category names `alphabetic`, `alphanumeric`, `alphanumeric-edited`, `numeric`, `numeric-edited`;
  values a str, an int or a finite Decimal (a float is refused), or the runtime's `initialize.ZERO` / `initialize.SPACE` for a figurative constant). An
  elementary item has its own generated method, `initialize_<item>(replacing=None)`, on the class that holds it: the
  storage class for a top-level item (`self.ws.initialize_ws_resp_cd()`), the record or group class for a member
  (`self.ws.ws_misc_storage.initialize_ws_message()`, `mi.initialize_monthlyi()`); never the classes' private `_F_*`
  constants. Elementary FILLER items have none; one occurrence of a table of elementary items has no method yet
  (a note, not a hand-made reset).
  Never hand-write it (no filling with spaces, no fields set to 0 one by one): the runtime applies IBM's rules —
  spaces to alphabetic, alphanumeric and alphanumeric-edited items, zero (through the editing) to numeric and
  numeric-edited ones; elementary FILLER items, items that overlay another and index or pointer items untouched;
  every occurrence of a table set. A `RuntimeRefusal` (a variable-length table, an item with no typed view, a
  national or floating-point item, a REPLACING value that is not a valid MOVE such as `Decimal("1.5")` to an alphanumeric item
  or `"1A"` to a numeric one) is a gap to report, never replaced by a hand-made reset; it comes before any byte
  changes. Known over-refusal: an item with no typed view (raw bytes: floating-point, unknown) refuses even under a
  REPLACING phrase that names only other categories.

## Platform commands and request handlers (`commands`, schema 0.6)

A unit the platform runs once per request (the model gives it `transactions`, or its routines issue `commands`),
when the bundle has `runtime`:

- **Entry.** Its `<category>-entry:<unit>` obligation replaces `entry`: write the `def` line it gives (no `start`)
  and list it in `signatures`. The skeleton's first `__init__` parameter is the runtime's platform object (the
  obligation names it and the areas it holds for the task: the request's data area, the interface block); the
  unit's storage item of the same name is not the request's.
- **Commands.** One obligation `<category>:<routine>:<line>` per command (one that is also a call to another program
  stays that call's obligation). "write exactly: `<call>`": write that call unchanged where the command stands in
  the routine's method; line breaks and a trailing comma may differ, nothing else: `place` refuses an answer that
  leaves it out or changes it. The call names its operands as the generated code does: an item's bytes
  (`self.ws.<item>_area()`, `self.ws.<group>.area()`), a store through its collaborator, a handler routine as its
  bound method (`self.<method>`: the runtime calls it later, never call it there); a length the runtime takes from
  the area is left out. "write this command from its source text": write the call yourself on the runtime's API
  (`runtime` → API.md) and say in `how` what you wrote. "put this obligation in `reported`" (a command not supported
  for the platform profile, one "not provided by the runtime yet", a call command the runtime cannot run as its
  exact call, or one whose RESP item the runtime would write in the wrong byte order): report it (`place` refuses it answered as
  written) and write, where it stands, the exact call its obligation gives (`self.<platform object>.refuse(<source text>, <line>,
  <the model's reason>, program=...)`: the run is refused there instead of going on without the command; place checks
  it like any exact call).
- **What a command does to control.** A transfer of control and the end of the task raise the runtime's transfer
  exception: nothing after them runs; never catch it, never write code after it (the handler records where control
  goes next). An abend raises the runtime's abend; a handler routine set for it runs instead of the rest of the
  task. A condition goes to the command's response field when the command names one (the code then tests that
  field where the source does); without one the runtime abends or branches as the platform does: never test for it
  yourself.
- **Handler commands** (the commands that register a handler routine for a condition or an attention key, ignore a
  condition, or save and restore the handlers in effect). Exact calls like the others: a condition or key named with
  a handler routine is its bound method (`notfnd=self.not_found`), one named without one is `None` (its default
  action; for a key: control returns to the program), a condition to ignore is its name as a string. The runtime
  decides what a later command does (a response field or the no-handle option takes no handler; the catch-all
  condition takes the others whose default is an abend; a key's handler is taken after the input command, before its
  condition's; what the platform never raises is inert): never test for it yourself. A handler routine runs in place
  of the rest of the routine that issued the command (a branch, not a call): write its method as the source routine
  and its continuation (its `fallthrough` obligation). Handlers belong to a call level of the platform: a command
  that calls another program in the same task gets an exact call too, through the platform object's `link(<the
  callee's factory>, <its name>, ...)` (a fresh program per call, at its own handler level, the data area passed by
  reference; the skeleton gives such a callee as a factory collaborator), never a direct call of it; with no exact
  call it stays the model's call. A transfer or a return with data from such a program, and its own abend handler,
  are refused by the runtime (not implemented). Handlers named twice in one command get no exact call. A program
  both called directly and run through the platform by one unit is a blocker: report each such command (place
  refuses it answered as written).
- **Queue commands** (the platform's named queues: ones that outlive the request, read by item number or in
  sequence, and ones whose records are read once, in order). Exact calls like the others; a queue named by a storage
  item is passed as its bytes (`queue=self.ws.<group>.area()`), so a name built from the terminal id stays as the
  program built it. A numeric option the command reads or writes (an item number, a length, an item count) is
  passed as its bytes with its declared type (`(self.ws.<item>_area(), "<declared type>")`): the runtime reads and
  writes it with that type's codec. Where the queues live (a store the caller keeps across requests, the queues the
  region defines: the request handlers take them from the model) is the runtime's and the request handlers'
  concern: never keep queue data in the program object. A command naming a
  remote region has no exact call: report it.
- **Platform values.** The bundle's `platform_values` lists each platform value the routines compare against, with
  the runtime constant to write for it (`write`): write the constant, never its number or character; a value with
  `write: null` has no constant: report it.
- **Stores.** The kinds of store the platform object reaches (its screens and queues) are not collaborators; a
  `store` obligation on them is answered by the command obligations that use them.
- **What the runtime's task does instead.** The task commits at its end (rolled back on an abend): no `commit`
  collaborator and no `transaction` obligation. The stores the commands name hold bytes (keys and records): no
  `binding` is asked for them. No equivalence adapter is asked: the unit is checked by its request cases.
- **Request handlers (finish).** finish generates `<package>/screen_layouts.py` (`LAYOUTS`: each screen document's
  map, with the byte offsets of its fields in the symbolic records; a screen whose records the model does not hold
  is left out and named in the summary), `<package>/handlers.py` (`PROGRAMS`: program name → class, for the units
  placed with the entry `def` line; `KNOWN_PROGRAMS`: every program the model knows, its program units and the programs its transactions start: a transfer to one of them goes through, translated or not, any other name is the platform's unknown-program condition; `RECORDS`: store → its record type, for rows of named fields; `PROFILE`: the
  platform profile, model.json's `platform_profile` as it is (an export before schema 0.7 gets the runtime's
  default built-in profile, marked `"source": "default"`, and finish says so): every run is under it (the source
  language's rules the runtime applies, the code page of the attribute codes, the key collation, the platform's
  flavour: conditions it never raises, options it ignores); `PROGRAM_DEFINITIONS`: model.json's `program_definitions`, a transfer to a
  definition's name goes to the program it names, one naming none is the unknown-program condition, one naming
  two programs is refused; `run(program, *, ...)`: one request as one task, the entry
  a REST backend calls) and, with `--cases`, `tests/test_cics_cases.py`: every request case of the cases folder
  (`case.json` with its `kind` the platform's request kind) runs through `handlers.run` and is compared by the
  runtime's `oracle_case` (API.md: `run_cics`, `compare_cics`, `check_cics`, and the case format in the module's
  description): the request (its data area as hex, the attention key, the screen input), the clock, each store's
  rows before and after (fields named as the model names them, `key`: the field holding the record key), an
  optional `profile` (the name of a built-in profile of the runtime, or `{encoding, collation}` over the
  application's)
  and what is expected; only the expected keys given are compared (an abend always), map fields and attributes only those
  listed (null: not sent), text without trailing spaces.
