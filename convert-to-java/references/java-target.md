# Java 21 + Spring Boot 3: mapping rules by shared kind

The model is the same for every source language. These rules map its shared kinds to Java. For a plug-in kind
(`lang_kind`), read the guide section the bundle gives in `guides`; it says what the kind means. `guide_general` gives
what holds for every kind (value semantics, subscript base, transactions). If a kind has
neither a rule here nor a guide section, report it.

`<base>` is the package from `target`. The support package `<base>.support` (generated) gives you
`Decimals`, `FixedText`, `Ref`, `KeyedStore`/`StoreResult`/`Resp`, `Commit`, `BlockerException`,
`EquivalenceCase`/`EquivalenceResult`, and for tests `InMemoryKeyedStore`, `InMemoryCommit`.

## Types (`type.t`)

| t | Java | notes |
|---|---|---|
| `int` | `int` (bits ≤ 32), `long` | `signed: false` values never go below 0 |
| `decimal` | `BigDecimal` at the model's `scale` | generated record classes expose `<FIELD>_PRECISION` / `_SCALE` constants |
| `float` | `float` (bits ≤ 32), `double` | |
| `bool`, `char` | `boolean`, `char` | |
| `text` | `String` | `fixed: true`: held at its length with `FixedText.fit(v, length, padding)` (generated setters do it) |
| `date`, `time`, `timestamp` | `LocalDate`, `LocalTime`, `LocalDateTime` | `format` gives the text or number form |
| `named` `by: value` | the generated or converted class; **copied** on assignment (`copy()`) | generated setters copy |
| `named` `by: reference` | the class; assignment shares the object | |
| `record` (inline) | a nested class (generated for record layouts) | |
| `array` | Java array of `count` or `max` elements, **0-based** in Java; `count_from` names the field holding the number in use | translate the source's subscripts to 0-based explicitly |
| `collection` | `List`, `Set`, `Map` | |
| `ref` | the referenced type; `nullable: true` → may be null (`Optional` for a return value when the source used one) | `ownership: owned` → the holder closes it |
| `function` | `java.util.function` type (`Predicate`, `Function`, `Consumer`, `Supplier`, `Bi…`) | |
| `param` | a type parameter | |
| `unknown` | report it | |

Field attributes: `conditions` → generated `is<Cond>()` / `set<Cond>()`; `overlays` → generated views over the
overlaid field (when not generated, the plan said `Not generated`: report it); `initial` → the initial value in
the declaration.

## Behavior (`behavior`)

| key = value | Java |
|---|---|
| `rounding` = `half-up` / `half-even` / `truncate` / `none` | `Decimals.rounding("<value>")` → `HALF_UP` / `HALF_EVEN` / `DOWN` / `UNNECESSARY`, applied where the value is set to its scale |
| `overflow` = `error-branch` | `Decimals.Fit f = Decimals.fit(v, precision, scale, mode)`; `if (f.sizeError())` run the error branch and keep the target unchanged |
| `overflow` = `truncate-high` | `Decimals.truncateHigh(v, precision, scale, mode)` (high-order digits dropped silently) |
| `overflow` = `exception` | `Decimals.exact(...)` or `Math.addExact` etc. (throws) |
| `overflow` = `wrap` | arithmetic on the bit width with masking (`& 0xFFFF_FFFFL`, `Integer.toUnsignedLong`) |
| `overflow` = `undefined` | report it; do not pick a behavior silently |
| `padding` | `FixedText.fit(v, length, "space-right" / "zero-left" / "none")` |
| `null` = `never` | `Objects.requireNonNull` at the boundary |
| `encoding`, `collation` | Java strings are UTF-16; comparisons that depend on a collation (`ebcdic`, `binary`) use an explicit `Comparator`; report when the order matters and is not stated |
| `undefined` | report each listed construct |

## Structure

| model | Java |
|---|---|
| `module` with routines and no types | a class assembled by the script from your **members**: its data is the generated `<Unit>Storage` (field `ws`), its collaborators are constructor parameters (see `target.skeleton`) |
| a unit assembled from parts | **one instance per run** (its storage starts fresh each time, as the source's data does per run): callers create it with `new`, or obtain it from an `ObjectProvider`; never keep one as a singleton |
| `block` routines | package-private methods; control that falls from one block into the next (a `fallthrough` obligation, from the routine's `falls_into`) is written as an explicit call at its end |
| `type` (`type_info.category` class / interface / enum / record / struct / union) | class / interface / enum / record / class / class with the overlay views |
| `extends`, `implements`, `overrides` | kept; `@Override` on overrides |
| `function`, `method`, `constructor` | method / constructor; `destructor` → `close()` (implement `AutoCloseable`) |
| visibility `file` | package-private |

## Calls (`calls[].dispatch`)

| dispatch | Java |
|---|---|
| `static` | a direct call |
| `virtual`, `interface` | a call through the declared type; Spring injects the implementation (`candidates`) |
| `pointer`, `dynamic` with candidates | a `Map<String, Runnable or interface>` of the candidates, keyed as the source selects them |
| `pointer`, `dynamic` with no candidates | report it |
| a target in `order.json → blockers` | the generated interface (collaborator); its stub throws `BlockerException` |

## Failure, resources, transactions, concurrency

| model | Java |
|---|---|
| `raises` `exception` | the same exception class (converted or a library one) |
| `raises` / `handles` `error-code`, `errno`, `condition` | a response value the caller tests (`StoreResult.resp()`, a result field, a return code) exactly where the source tests it |
| `resources` `scope: block` | try-with-resources, or a Spring template that closes on every path |
| `resources` `scope: manual` (held across routines, e.g. a record lock) | acquire and release at the stated points (`readForUpdate`, `rewrite`, `unlock`); release on **every** path, including the error paths; test it |
| `transactions` commit point | `commit.commit()` at that point (`Commit` collaborator; `SpringCommit` leaves the commit to the `@Transactional` boundary of the caller); rollback → `commit.rollback()` |
| `transactions` with no commit point declared | add none; keep the operations separate, and test that |
| `concurrency` `synchronized` | `synchronized` on the same object; locks → `ReentrantLock`; threads started → an `ExecutorService` |

## Stores (`stores[]`, `ops` letters C R U D)

| store kind | Java |
|---|---|
| `table` | Spring `JdbcTemplate` with the same SQL; tests on H2 (`jdbc:h2:mem:`) |
| `file`, `queue` (keyed records) | the `KeyedStore<K, R>` collaborator: `read`, `readForUpdate` (locks), `rewrite` (needs the lock, releases it), `write`, `delete`, `unlock`; its record and key types come from the model when it states them (the skeleton shows them); otherwise a `binding` obligation asks for them the first time an item uses it |
| `screen`, `endpoint` | an interface in the unit's package for what the unit sends and receives; report that its implementation is left to the project |

## Records over bytes and the runtime (when the bundle has `runtime`)

- Generated records and unit storage are views over bytes (`Area`): each accessor reads and writes its own bytes
  through a `Field`, as the source stores them (signs, packing, padding, truncation on assignment). An item that
  overlays another reads the same bytes. `area()` gives the bytes, `toBytes()`/`fromBytes(byte[])` copy them,
  `copy()` gives a record with its own bytes; a group setter copies bytes (a group move). New storage starts as
  X'00' bytes, then the initial values the model states.
- Arithmetic results go through the runtime (`Arith.store` / `Arith.storeOnSizeError` with the target item's description from the runtime),
  output through `Console.display` (numbers as `Num.display` prints them), files through `CobolFile` (the status
  every verb returns), text operations through `Strings`, the clock through `Clock`, the end of the run through
  `StopRun`/`ReturnCode`. The `api` file named in `runtime` lists every signature.
