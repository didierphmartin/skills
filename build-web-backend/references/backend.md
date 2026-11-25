# The generated backend (Python, FastAPI)

`scripts/build.py` writes it from design-web-app's approved documents (contract: design-web-app
`references/documents.md`). Nothing in it is written by hand for one application: every name comes from the
documents.

## Approval

`build.py` reads `<design>/{resources,entities,screens,auth}.json`, `decisions.json` and `openapi.yaml`, and refuses
them (exit 1, nothing written) when:

- `decisions.json` `approved` is not `true`, or `approved_hash` is missing;
- a document's sha256 over its **canonical JSON** differs from `approved_hash` (`<doc>: does not match
  decisions.json approved_hash (changed since approval)`). The canonical form is design-web-app's (keys sorted by
  code point, no whitespace, UTF-8 with only `"`, `\` and control characters escaped, integral numbers as
  integers). `build.py` re-implements it (`canonical_json` / `document_hash`, a dozen lines) instead of importing
  design-web-app, so each skill installs on its own; a test checks that both give the same hashes;
- `openapi.yaml` was not written from the approved documents: its `info.version` is not `0.1+` and the first 12
  hex digits of the approved `resources.json` hash, an operation of `resources.json` has no route, a route names an
  operation `resources.json` does not have, or an operation other than the sign-on has `security: []` with a login;
- `openapi.yaml`'s hash is not `approved_hash`'s `openapi.yaml` (R41: the API document is part of the approval; one
  approved before it joined has no such hash: approve again);
- an operation's `x-roles` is missing or differs from the roles `auth.json` `access`
  offers it (`<pointer>/x-roles: ...`). The routes' role checks are built from `access` (approved, hashed), never
  from `x-roles`.

Reformatting a document (indentation, key order) does not change its hash.

## The project

```
<out>/
  requirements.txt        pinned (FastAPI, Starlette, uvicorn, pydantic 2, PyJWT, argon2-cffi, SQLAlchemy 2, Alembic, httpx)
  app/
    main.py               create_app(adapter) -> FastAPI (adapter: given, else the ADAPTER setting, else none);
                          `app` for uvicorn (built on first use); GET /openapi.yaml
    settings.py           DATABASE_URL, JWT_SECRET, JWT_TTL_SECONDS (default 3600), ADAPTER, ... from the environment
    auth.py               issue(claims, session_id) -> str, require(roles) -> Depends, session() -> Depends, decode(token)
    errors.py             the error model and its exception handlers
    adapter.py            Call, the Adapter protocol, NoAdapter (every operation 501: ADAPTER=none)
    routes.py             add_operation(router, opRef): one route per operation
    routers/<resource>.py one router per resource: its operations, in openapi.yaml's paths
    api.py                what the routes and the JWT need from the documents (generated data, no logic)
    jobs.py               the job routes (x-jobs) and the batch window (its endpoint, the 503 middleware): batch.md
    batch.py              `python -m app.batch window start|end|status` (the batch window's operator command)
  data/
    config.py             the converted package's name and its profile's collation (handlers.py PROFILE)
    columns.py            how each entities.json table is stored (pure Python; the build writes the migration with it)
    types.py              the SQLAlchemy type of each column kind
    schema.py             metadata() (the tables), entities() (store id -> Entity: table + record <-> row), engine()
    keyed_store.py        SqlKeyedStore: the converted programs' KeyedStore on SQLAlchemy
    passwords.py          Argon2id hash / verify, the placeholder
    migrations/           Alembic: env.py, versions/initial.py (the tables of the approved entities.json)
  adapter/                ScreenIO, the adapter running the converted programs ("The adapter" below):
    screen_io.py          the conversation runner (handlers.run per exchange, XCTL chain, the response)
    design.py             what it reads from design/ (operations, transactions, claims, recoverability, lists)
    commarea.py           where a COMMAREA field lies in the program's storage (its COMMAREA group)
    tokens.py             the list cursor and the version token (HMAC-SHA256, each with its key derived from JWT_SECRET)
    work.py               the unit of work (the runtime's commit collaborator), the session's TS / TD queues
  batch/                  the job runner (references/batch.md): jcl.py (the JCL subset), runner.py (jobs, steps),
                          datasets.py (stores and the catalog), utilities.py (IDCAMS REPRO, DFSORT), step.py (one
                          program step's process), window.py (the batch window), config.py (the batch project)
  scripts/load.py         the data loader (fixed-length records -> rows, and back; `dataset`: a batch data set into
                          the catalog)
  alembic.ini             `alembic upgrade head` (URL: DATABASE_URL)
  compose.yaml            a local MySQL 8 (`docker compose up -d`)
  design/                 the approved documents the project was built from (and openapi.yaml)
  <package>/              the converted package (convert-to-python's src/<package>/), copied without caches
  <batch package>/        the converted batch package (--batch-project), copied without caches
  var/                    DATA_DIR by default: the jobs, the catalog, the window's state (not the build's: kept)
  .build-web-backend.json the build's marker: a rebuild replaces what the build writes (above), nothing else
```

`--out` must be empty, missing, or an earlier build's folder (its marker); anything else is refused (exit 2). A
build writes into a temporary folder inside `--out` and swaps the generated entries in only once every file is
written: a failed build (exit 2 `out: ...`) leaves the previous one unchanged; files the person added (a `.venv`)
stay.
Run it, from the project folder: `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`; set
`DATABASE_URL` (e.g. `docker compose up -d` and `mysql+pymysql://app:app@127.0.0.1:3306/app`; unset: a SQLite file),
`.venv/bin/alembic upgrade head`, load each store's records (`.venv/bin/python scripts/load.py load --store <store
id> --file <records>`), then `JWT_SECRET=... .venv/bin/uvicorn app.main:app`.

## Routes

One per operation of `openapi.yaml` (method and path as written there; a concrete segment is registered before
`{key}`). A route, in this order:

1. **Caller.** With a login form: every operation but the sign-on needs `Authorization: Bearer <JWT>`
   (`auth.require(roles)`); without one: no authentication, the `X-Session-Id` header (the per-tab session id) is
   required (`auth.session()`). A refused caller never reaches the adapter.
2. **Shape.** Path key, query parameters (and `cursor` for a list) and the JSON body as openapi.yaml gives them:
   an unknown parameter or body field, a value that is not a JSON string, or a body that is not JSON is 400.
   Every value is a string on the wire (R40), requests and responses alike, and nothing is converted: a number is
   the text typed (`"0012"` keeps its zeros; `""` and `"abc"` reach the program, whose own message answers), its
   `x-cobol-type` (digits, scale, sign) is for the client. A bytes value (`contentEncoding: base64`) is the base64
   of its bytes: decoded on the way in (one latin-1 character per byte; not base64: 400 naming it), encoded on the
   way out. The only required body value is an update's `version` token (the API's own, not a program input). No
   length, required-field or value check: the translated programs keep their data-entry checks and messages (the
   generator adds no server-side validation). A text outside latin-1 is 400 (the runtime cannot hold it), each
   such field named.
3. **Adapter.** One `Call(operation, request, claims, session_id, cursor, version)`: `request` keyed by the request
   field names of `resources.json` (the API's names map back through `x-request-field`), `claims` the JWT's named
   claims (`{}` without a login), `session_id` the JWT's session claim or the tab's header, `version` the token an
   update sends back. The adapter returns the response body. For the sign-on the route makes the session id (a
   random id) before the program runs and passes it as `session_id` (the terminal id the program sees); the adapter
   returns `{"claims": {...}, "next": <form>}`; the route answers `{"token": issue(claims, session_id), "next":
   <form>}`, so the token's session claim is the id the sign-on ran with.

The adapter: `create_app(adapter)` takes one; `uvicorn app.main:app` uses the `ADAPTER` setting
(`<module>:<factory>`, the module imported from the project folder, `factory()` gives the adapter), so another
adapter plugs in without editing a generated file; a bad setting stops the start (`ADAPTER: ...`); unset: the
generated `adapter:create` (ScreenIO, below); `none`: every operation is 501.

## Authentication (`auth.json`)

- **Login form** (`login` set): `issue(claims)` signs an HS256 JWT holding every claim of `auth.json` `claims`
  (values as the COMMAREA holds them, trailing spaces dropped: R37, e.g. the role's stored value), the session claim
  (`session.claim`: the random id the sign-on ran with, standing for the terminal id), `iss` (the API's title and
  approved version, e.g. `<title> 0.1+<hash>`), `iat` and `exp` (`iat` + `JWT_TTL_SECONDS`). On expiry the user signs on again (no refresh). The backend keeps no session.
- `require(roles)`: 401 `unauthenticated` (with `WWW-Authenticate: Bearer`) for no token, another scheme, an
  expired token, a bad signature, another algorithm (`none` included), another issuer, or a token lacking `exp`,
  `iat`, `iss`, a named claim or the session claim; 403 `forbidden` when the role claim's value maps (`login.roles`) to no role in
  `roles`. `roles` are the `auth.json` `access` roles whose operations hold it (an empty list refuses every role); with `login.role` null there are no roles and every signed-on user passes. The role claim is the
  claim taken `from` the `login.role` field; a login with a role and no such claim is refused at build time.
- The app does not start (`create_app` raises `JWT_SECRET: ...`) with a login and a `JWT_SECRET` shorter than
  32 bytes.
- **Keys.** `JWT_SECRET` signs nothing itself: each use has a 32-byte key derived from it with HKDF-SHA256
  (`settings.derive_key(secret, purpose)`, purposes `jwt`, `cursor`, `version`), so a token of one kind never
  verifies as another. The list cursor and the version token are signed, not encrypted: the client can read the
  paging keys and kept values they carry (base64url JSON), it cannot change them.
- **No sign-on rate limit.** The sign-on route does not count failed attempts (the program may record them: a
  refused sign-on commits its work, R35); put the API behind a reverse proxy that limits the rate of `POST
  /session` per client (e.g. nginx `limit_req`) and terminates TLS.
- **Same origin.** The backend sends no CORS headers: a browser calls it only from the origin that serves the
  client. Serve both under one origin through a reverse proxy (the client's `/api` prefix to the backend, as the
  client's dev and preview servers do); a client on another origin is refused by the browser.
- **No login form**: no route has an authentication dependency; a token, if sent, is ignored.

## Error model (`errors.py`)

Body `{code, message, fields?, abend?}` (openapi.yaml `Error`, design-web-app's contract; `fields`: a message per
request field; `abend` with `ABEND` only); 422 and 500 are declared on every operation:

| status | code | raised by |
|---|---|---|
| 400 | `invalid_request` | the route: request shape, latin-1, missing `X-Session-Id`; any `UnicodeEncodeError` |
| 401 | `unauthenticated` | `auth.require` |
| 401 | `sign_on_refused` | the adapter (`SignOnRefused(message)`: the program's message) |
| 403 | `forbidden` | `auth.require` |
| 404 | `not_found` | the job routes: a job the caller did not submit or that does not exist, an output it lacks |
| 409 | `stale_version` | the adapter (`StaleVersion`) |
| 409 | `window_not_started` | `POST /admin/batch-window` start: the requests in flight did not end in time |
| 422 | the refusal's kind (class name, e.g. `RefusedValue`) | a `RuntimeRefusal` of the converted runtime, recognised by its class ancestry (the app does not import the runtime) |
| 500 | `ABEND`, plus `abend`: the code | the adapter (`ProgramAbend(code)`) |
| 500 | `internal_error` | anything else (logged; the client gets no detail) |
| 501 | `not_available` | the adapter (`NotAvailable`); `NoAdapter` for every operation |

## Data (`data/`, `scripts/load.py`)

**Tables** (`data/columns.py`, `data/schema.py`): one per `entities.json` entity, each column typed as documents.md
says (MySQL ∩ Postgres; `bytes` is VARBINARY(n) on MySQL, BYTEA on Postgres; no SQL is written by hand, the database
is the `DATABASE_URL` setting), with three storage rules:
- the primary key column holds **the key's bytes** as the record holds them (bytes of the field's length; a
  decimal key precision + 1), whatever the field's declared type: lookups and order are byte for byte on every
  database (no text collation, case folding or trailing-space padding). One key column per table (a keyed store has
  one key field); another count is refused at build time;
- when the converted project's platform profile has a collation whose order is not byte order (handlers.py
  `PROFILE` `collation`, e.g. `cp037` on zos: lower case, upper case, then digits), a **sort key** column (unique)
  holds the key's bytes translated into that code page (the runtime's rule: LOW-VALUES and HIGH-VALUES keep their
  place); the browse sorts and compares on it. Its name is the entities.json `sort_key` column's, else `<key
  column>_sort`. Byte order (aix: collation null): no sort key;
- the `password_hash` column is VARCHAR(255) (an Argon2id hash). The build refuses (exit 1) a login without that
  column, that column without a login, or one that is not the login's `password` field of its `user_store`.

**Record ↔ row** (`Entity.row` / `Entity.record`) through the converted project's `handlers.RECORDS` codec of the
store: numeric columns (decimal, integers) take the field's decimal value (its picture decides the bytes back),
text columns its characters (latin-1, one per byte; the trailing spaces a CHAR column drops are padded back),
`bytes` and the key their bytes. Record bytes no column holds are rebuilt blank, as the codec makes them; a column
whose field the codec does not have, a numeric column for a text field, or a date/time column (no codec yet) stops
`entities()` naming it. **Generated names** (Ruling S8): every column, index and constraint name the build makes
(not the design's own table and column names) that is longer than 63 characters (Postgres's limit; MySQL's is 64)
is shortened, the same on every database, by one rule in one place (`columns.ident`): its first 54 characters, `_`
and 8 hex characters of the SHA-256 of the full name (e.g. a path's `ix_<table>_<table>_<file>_key`), so a build
gives the same names each time. Non-canonical number bytes (e.g. another sign nibble) come back canonical.
Text columns stay text: a text field holding a byte a text column cannot hold on every database (X'00',
LOW-VALUES: Postgres refuses it) refuses the record on every database (`data.schema.RefusedStore`, a runtime
refusal by its class ancestry: 422 online; the loader reports it as a refused record, exit 1), naming the table,
column and field. The data layer's refusals (`schema.RuntimeRefusal`: `RefusedStore`, `RefusedPathUpdate`) are
subclasses of the converted package's own `runtime.cobol.cics.RuntimeRefusal` (resolved through
`schema.package_module`; `Exception` when the package has no runtime): the runtime's task guard lets that class
through (`except RuntimeRefusal: raise`), so a program with HANDLE ABEND active gets the named refusal (422), never
the abend ASRA and its abend routine (Ruling S9). A field entities.json types `bytes` (a design decision at review) is stored byte for byte.

**`SqlKeyedStore(session, entity, collation)`** (`data/keyed_store.py`) is the converted project's `KeyedStore`
(`<package>/support/keyed_store.py`; it returns that module's `Resp` / `StoreResult`, which the runtime's `Cics` maps
to RESP conditions):

| call | result |
|---|---|
| `read(key)` | NORMAL + record; NOT_FOUND (NOTFND) |
| `read_for_update(key)` | `SELECT … FOR UPDATE` (the row stays locked until the transaction ends; another transaction's read for update waits; SQLite has no row lock); LOCKED when this store already holds the key; NOT_FOUND |
| `rewrite(key, record)` | needs the hold (NOT_LOCKED otherwise → INVREQ) and releases it |
| `write(key, record)` | DUPLICATE (DUPREC) when the key exists; the insert runs in a savepoint, so a concurrent insert of the same key is DUPLICATE too and the transaction goes on |
| `delete(key)` | NOT_FOUND when absent |
| `unlock(key)` | releases the hold (the database lock ends with the transaction) |
| `startbr(key, gteq)` / `readnext()` / `readprev()` / `endbr()` | the key order in the profile's collation; step for step the runtime's `InMemoryKeyedStore`: GTEQ positions at the first key >= the key (NOT_FOUND when none), EQUAL at the key (NOT_FOUND when absent), all X'FF' after the last record; a change of direction returns the record just returned again; ENDFILE past either end; INVREQ for a second browse or a step without one. The position is the record's order value where the in-memory store's index stands: a record deleted at the position is skipped in the direction of travel (READPREV never returns one after it). Each step reads the rows as they are: **the SQL browse is live**, it also sees rows inserted ahead of the position, as CICS over VSAM does, where the in-memory store browses the keys of its STARTBR (a snapshot) |

`collation` must be the one the tables were built for (`data/config.py`), else ValueError. The store never commits:
the caller's session is the request's unit of work. Also `put` / `get` (cases, loader), `is_locked`, `any_locked`,
`end_of_task`. Database errors (a lock wait timeout) are raised, not turned into a RESP code.

**Alternate-index paths** (entities.json `paths[]`, design-web-app documents.md): a path's store (e.g. a CICS file
defined over a VSAM alternate index path, or a TXSeries FD with the base's `BaseName` and another `IndexName`) has
no table and no rows. `schema.entities()` maps it to a `PathEntity` over the base `Entity`; `open_store(session,
entity, collation)` gives a `SqlPathStore` for it (a `SqlKeyedStore` for a table), and the adapter opens every
store through it.
- Columns on the base table, per path (`data/columns.py`): `<index>_key`, the path's key field's bytes as the
  record holds them (translated into the collation's order as the sort key is: a key of letters and digits browses
  in EBCDIC order on zos, byte order on aix); a unique path's is a unique column (a base `write` / `rewrite` giving a
  second record that key is DUPLICATE: DUPREC, as CICS answers for a unique alternate index in the upgrade set). A
  path that is not unique gets `<index>_seq` (BIGINT) and an index on (`<index>_key`, `<index>_seq`).
- **The order of records sharing a key is the order they were written.** IBM, CICS TS "Sequential reading
  (browsing)", CICS TS 5.3
  (https://www.ibm.com/support/knowledgecenter/SSGMCP_5.3.0/com.ibm.cics.ts.applicationprogramming.doc/topics/dfhp3u7.html):
  "If you use an alternate key for browsing, the records are retrieved in alternate key order. If the alternate
  key is not unique, the DUPKEY condition is raised for each retrieval operation except the last occurrence of the
  duplicate key. ... The order in which records with duplicate alternate keys are returned is the order in which
  they were written to the data set. This is true whether you are using a READNEXT or a READPREV command. For this
  reason, you cannot retrieve records with the same alternate key in reverse order." TXSeries (CICS Application
  Programming Guide, https://publib.boulder.ibm.com/epubs/pdf/erzhah00.pdf, pp. 146-148) says for a READ "the
  first record in the file with that key is read, and you get the DUPKEY condition", and that READNEXT "retrieves
  those records in an underlying file manager-dependent order": it states no order (SFS), so the VSAM one is kept
  on every platform. It is kept portably: each base `write` gives the record the next `<index>_seq` among the
  records with the same path key (the highest of that key + 1, read through the (`<index>_key`, `<index>_seq`)
  index), and so does a `rewrite` or `put` that changes the record's path key (the alternate index then adds its
  pointer last); a rewrite that keeps the key keeps the place. The base key's order is the last tie-break.
- **A load is in base-key order** (Ruling S10): the loader writes a file's records in key order (the collation's),
  whatever the file's order, so the records sharing a path key get their `<index>_seq` in base-key order; records
  written later come after them. This is how IDCAMS BLDINDEX builds an alternate index (z/OS DFSMS "Building an
  Alternate Index", https://www.ibm.com/docs/SSLTBW_2.1.0/com.ibm.zos.v2r1.idad400/bldix.htm: "Access method
  services opens the base cluster to read the data records sequentially", a KSDS's in key order, then "The
  key-pointer pairs are sorted in ascending alternate-key order"; the page does not state the order within one
  alternate key: base-key order is the ruling's reading of a sequential read of the base). The backend's test
  `seed` writes a case's rows in the order given.
- **The upgrade set.** Every base `write`, `rewrite` and `delete` keeps every path of the table current: each path is
  taken to be in its base's upgrade set. That is the IDCAMS default: z/OS DFSMS Access Method Services Commands
  (SC23-6846-50, z/OS 2.5, https://www.ibm.com/docs/en/SSLTBW_2.5.0/pdf/idai200_v2r5.pdf), Chapter 13 "DEFINE
  ALTERNATEINDEX", p. 127, gives `[UPGRADE|NOUPGRADE]` with UPGRADE underscored ("Underscored uppercase boldface type
  indicates the default used if you do not specify any of the alternatives", its "Notational conventions", p. xxi; the
  underscore is in the PDF's drawing, not its text); UPGRADE "Upgrades the cluster's alternate index to reflect
  changed data when the base cluster's records are added to, updated, or erased" (Optional Parameters, p. 139;
  https://www.ibm.com/docs/SSLTBW_2.1.0/com.ibm.zos.v2r1.idai200/da6i2109.htm). The example application the tests use
  states it too: its IDCAMS JCL defines both alternate indexes the tests read through `NONUNIQUEKEY UPGRADE` (its
  sources' `app/jcl/XREFFILE.jcl:72-76` and `app/jcl/CARDFILE.jcl:83-87`). On TXSeries the alternate indexes are an
  SFS file's secondary indexes (an FD on the same FileServer and BaseName with its own IndexName); IBM's CICS TX pages
  on files and on primary and alternate indexes
  (https://www.ibm.com/docs/en/SSNAQ8_10.1.0/com.ibm.cics.tx.doc/concepts/c_primry_altnate_indexes.html) say a file
  may have secondary indexes giving other sequences of its records but not how they are kept current, and no TXSeries
  page found states an UPGRADE / NOUPGRADE choice: the upgrade set is this backend's reading there too. A path defined
  NOUPGRADE (its index updated only by a rebuild) is not modelled: its reads here see the base as it is now.
- **Concurrent writes.** Two transactions writing records with the same path key at the same moment may read the same
  highest `<index>_seq` and get the same number. How likely that is depends on the database's isolation level:
  under MySQL's default REPEATABLE READ each reads its own snapshot, so a tie is more likely than under Postgres's
  default READ COMMITTED (where only truly simultaneous inserts can tie). Either way the order stays total and
  repeatable: the base key decides between equal numbers.
- `read(key)`: the first record with that path key (in the order above), NORMAL. **No DUPKEY:** CICS raises DUPKEY
  for a READ through a non-unique path when another record has the key (EXEC CICS READ, CICS TS 6.x,
  https://www.ibm.com/docs/en/cics-ts/6.x?topic=summary-read: "a record is retrieved by way of an alternate index
  with the NONUNIQUEKEY attribute, and another alternate index record with the same key follows"),
  but the converted runtime's store protocol has no such condition (`support/keyed_store.py` `Resp`: NORMAL,
  NOT_FOUND, DUPLICATE, LOCKED, NOT_LOCKED, ERROR, ENDFILE, INVREQ, LENGERR; `Cics._STORE_RESP` maps none to DUPKEY,
  though `dfh.py` and the abend codes know the condition): a program testing DUPKEY never sees it. Adding it is a
  convert-to-python change (a `Resp` member and its mapping).
- `startbr` / `readnext` / `readprev` / `endbr`: as the base store's browse (GTEQ, EQUAL, all X'FF', ENDFILE, INVREQ,
  a change of direction returns the record just returned, live), over (path key, write order, base key). The key a
  step returns (RIDFLD) is the record's path key. Backward goes down the path keys but, as IBM says, the records of
  one key still in the order written: from HIGH-VALUES, READPREV gives the last key's first-written record first.
  **Turning inside a run of duplicates** (our reading: IBM states the order, not the step-by-step turn). Key A holds
  A1 then A2 (written in that order), key P comes before A. STARTBR at A, READNEXT gives A1, A2; READPREV then gives
  A2 again (a change of direction returns the record just returned), then A's records written after A2 (none), then
  P's records in their written order. STARTBR at A, READNEXT gives A1 only; READPREV gives A1 again, then A2, then
  P's. A key's records never come back in reverse order, in either direction (tests/test_paths.py pins both).
- `write`, `rewrite`, `delete` and `read_for_update` through a path raise `schema.RefusedPathUpdate` (a runtime
  refusal: 422 `RefusedPathUpdate` online), "`<path store>`: WRITE | REWRITE | DELETE | READ UPDATE through the
  alternate-index path over `<base store>` is not in this slice": the programs change the records through the base
  store. `check(records)` gives one problem per record a file or a case holds for the path that the base table does
  not hold the same (the password field aside).

**Passwords** (declared exception, `data/passwords.py`): the column holds an Argon2id hash (argon2-cffi defaults) of
the field's text cut to its length, trailing spaces dropped. A read gives the program the **placeholder** in the
field (`store.placeholder`: X'FF' in every byte). `store.sign_on(key, typed) -> bool` verifies the typed password:
true → the store's next reads show the typed value (the program's own comparison matches); false → they show a
value other than the typed one (the placeholder, changed when the typed value is the placeholder). A rewrite whose
field still holds the placeholder keeps the stored hash (an update form's empty password, passed as the
placeholder) or the value a failed sign-on showed keeps the stored hash; any other value is hashed. A write with
the placeholder stores no usable password (`!`).

The adapter makes a `SqlKeyedStore` per request (its holds, shown passwords and browse are the task's), over the
request's session. `sign_on` gets the typed value as the program will compare it: `auth.json` `login.compare_as`
(judged from the program's lines, e.g. `upper` for a `FUNCTION UPPER-CASE` of the input) is applied first, through
the converted runtime's intrinsic function. It is called when the program reads a user (with the key the program
reads by, whatever it did to the typed id), not before. An update of the user store that gives a password verifies
it the same way (`compare_as` applied) before the program reads the user, so the program finds it unchanged when it
is the current one; an empty one is sent as the placeholder (kept). Which of its outcomes the program answers ("no
change" or updated) therefore tells whether the given password is the current one: that is the program's own
behaviour, kept as it is, and only the roles the update is offered to (`auth.json` access, e.g. administrators) can
call it.

**Migration** (`data/migrations/versions/initial.py`, revision `initial_<entities hash>`): written by the build
with `data/columns.py`, one `create_table` per entity (with its paths' columns, unique constraints and indexes, as
`columns.constraints` names them for both, data/schema.py and this migration), typed through `data/types.py`; `alembic upgrade head` makes
the tables (`compare_metadata` against `data/schema.py` finds no difference: a test checks it). A design change
after a first load needs a revision of its own (not generated yet).

**Loader** (`scripts/load.py`):
`load --store <store id> --file <path> [--form fixed|lines|unloaded]` reads records in the runtime's byte form (one
latin-1 character per byte, numbers as the pictures store them) of the codec's length: `fixed` back to back,
`lines` one per line (CR LF or LF, short lines padded with spaces), `unloaded` each followed by a LF; each record's
key is its key field; each goes through the store's `write`, so passwords are hashed on load. One transaction: a
refused record (a key already loaded: `record <n>: key '<key>': DUPLICATE`, or a length that is not whole records)
loads nothing (exit 1). `export` writes the table back in key order: the records loaded, byte for byte, except the
password field (the placeholder). Exit 0 `LOADED: <store> <n> records into <table>` / `EXPORTED: <store> <n>
records to <file>`; 2 a missing flag, store or table (`alembic upgrade head` first). A path store gets no rows:
`load --store <path store>` checks the file's records against the base table (load the base first) and loads
nothing: exit 0 `CHECKED: <path store> <n> records agree with <base store> (an alternate-index path: its rows are
the base table's, nothing loaded)`, else exit 1 with one line per record, `record <n>: key '<base key>': not in
<base store> (...)` or `...: differs from <base store>'s record (...)`. `export --store <path store>` writes the
base's records in the path's order. The backend's tests seed a written case's rows for a path store (e.g. a case's
`stores` entry for a file defined over an alternate index) the same way: checked against the base rows, never
written (`tests/conftest.py` `seed` / `seed_case`). An export in another code page
(e.g. the EBCDIC files of a zos region) is converted to the runtime's form first (field by field: text and zoned
digits translate, packed and binary fields do not); the loader does not do it yet.

**MySQL 8 / Postgres 16.** `compose.yaml` starts a MySQL 8 (`docker compose up -d`, user/password/database `app`);
`requirements.txt` pins PyMySQL (+ cryptography for MySQL 8's authentication) and psycopg 3 for Postgres
(`DATABASE_URL=postgresql+psycopg://...`). SQLite (the default) is for a first run and the
unit tests: it has no row lock and stores decimals as floating point (exact to 15 digits).
The skill's tests (`tests/test_data_layer.py`) run on SQLite, and on the `DATABASE_URL` database too when that is
set (`docker compose -f templates/python/compose.yaml up -d`, then
`DATABASE_URL=mysql+pymysql://app:app@127.0.0.1:3306/app`); unset, those runs skip and say so.

## Settings

| variable | default | |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./app.db` | SQLAlchemy URL (MySQL 8 or Postgres 16) |
| `JWT_SECRET` | none | at least 32 bytes; required with a login form (the JWTs) and by an operation with a list cursor or a version token; each is signed with its own key derived from it (HKDF-SHA256) |
| `JWT_TTL_SECONDS` | 3600 | a positive number of seconds |
| `ADAPTER` | `adapter:create` | `<module>:<factory>`: the adapter `uvicorn app.main:app` uses (`none`: none, every operation 501) |
| `APPLID` | empty | the region's application id the programs see (`ASSIGN APPLID`; up to 8 characters) |
| `SYSID` | empty | the region's system id the programs see (`ASSIGN SYSID`; up to 4 characters) |
| `SESSION_IDLE_SECONDS` | 3600 | a session's TS / TD queues are dropped once it is idle this long |
| `SESSION_LIMIT` | 10000 | at most this many sessions' queues are kept (the least recently used go first) |
| `RUNTIME_CLOCK` | none (the real clock) | `YYYY/MM/DD HH:MM:SS`, local time of the server's `TZ`: the time every task runs at (D7; another form stops the start, `RUNTIME_CLOCK: ...`); the batch programs run at it too |
| `DATA_DIR`, `BATCH_DRAIN_SECONDS`, `BATCH_WINDOW_TOKEN`, `BATCH_STEP_SECONDS` | see references/batch.md | the job runner and the batch window |

While the batch window is closing or closed (references/batch.md) every request is answered `503 {"error":
"maintenance", "message": ...}` (not the Error body: the window's own answer).

`settings.get()` reads them once; `create_app` reads them again.

## The adapter (`adapter/`)

`ScreenIO` (`adapter:create`) runs each operation of `design/resources.json` with the converted project's
`handlers.run`, one call per exchange of its conversation (a list's next / previous page: `paging.next_exchange` /
`previous_exchange` when the program pages with its own keys, else the operation's exchanges with the cursor's
values). Nothing in it names an application: every name comes from `design/` and the converted project.

**An exchange** is one CICS task:
- **COMMAREA.** The bytes a pseudo-conversational program reads have the layout of the working-storage group it
  moves its COMMAREA into and returns: the top-level item of the program's storage
  (`<package>.app.<program>_storage.<Program>Storage`, convert-to-python's views, `_F_<NAME>` fields) holding every
  COMMAREA field the operation names (`state_from`, `state_to`, the `next` conditions, the paging keys, the
  version values, every `auth.json` claim's `commarea_field`). The exchange starts from that group's fresh bytes
  (its initial values) "as if the user had come through the menus", then each `state_from` gets its source
  (`literal:` and `request.` values moved as COBOL moves them: a number into a numeric field, read in the notation
  of the decimal rule on the form field the request field is typed into: its `currency` sign dropped, its
  `decimal_point` the point and the other of `.` and `,` a grouping separator, P9; no rule: digits, a sign and `.`;
  `cursor.`,
  `version.`, `claim.` and `session.id` byte for byte), then every claim's field the JWT's value, padded to the
  field (R37), last: nothing the request gives overwrites who the user is (R38; design-web-app's validate.py also
  refuses a `state_from` on a claim's field). A later exchange starts from the
  COMMAREA the previous one returned. An operation naming no COMMAREA field gives none (EIBCALEN 0). A program
  whose COMMAREA is several items laid end to end (`resources.json` `commareas`: it reads `DFHCOMMAREA(start:length)`
  into each, e.g. the shared area then its own after it, and returns them at the same places) has each field
  placed at its part's offset plus its offset in that item, and starts from each item's fresh bytes at its place. A
  field the storage does not hold once, or fields in no single item (nor in the parts), stop the start, naming the
  operation and the fields. This covers the programs a later exchange runs too (Ruling S31 as worded, slice-2
  recommendation (b)): for each exchange after the first, every program a `transactions` entry starts (a RETURN
  TRANSID names it; which one is the program's choice at run time), whether the operation's `model_ids` cite it or
  not, is placed at the start with the claims' fields and those of that exchange's `state_from` its storage holds
  (a program whose storage has no field of that name cannot be the one running the exchange: the field is another
  program's own, e.g. the operation program's area): one that cannot be placed stops the start, naming the
  operation, the program and the fields. (Should a later exchange still meet a
  COMMAREA it cannot place, it answers 500 `internal_error` naming the operation, the program and the fields; that
  task is rolled back, the earlier exchanges' work stays committed, R27.)
- **Map input:** `fields_from` (a request field the request does not give is not sent, as a field the user did
  not type). The login's password field of an update of its user store: empty is sent as the placeholder.
- **The task:** the attention key; the transaction id (the one of `resources.json` `transactions` that starts
  the program; a later exchange: the previous one's RETURN TRANSID, whose program it runs); the terminal id
  (`EIBTRMID`: 4 characters, A-Z and 0-9, allocated when the session starts and unique among the live sessions,
  R39; freed when the session goes; a request with no session holds one of its own meanwhile); the session's TS
  and TD queues; `APPLID` / `SYSID`; the unit of
  work as its commit collaborator. What `handlers.run` does not take (APPLID, SYSID and the commit collaborator,
  and the terminal and queues for a `handlers.py` that predates them) reaches the task through a subclass of
  handlers' `Cics` the adapter installs once.
- **The clock** (D7): with `RUNTIME_CLOCK` set, every task runs at that time: `handlers.run(clock=...)` (EIBDATE /
  EIBTIME, ASKTIME / FORMATTIME) freezes the runtime's clock for the run (FUNCTION CURRENT-DATE, ACCEPT FROM DATE /
  TIME), and the runtime's own `RUNTIME_CLOCK` override is set once at the start, so runs at the same moment put
  back the same time. Unset: the runtime's real clock (production). The tests set it from a written case's clock.
- **XCTL** to a program of the converted project runs it in the same request, task and unit of work (same
  transaction id and key, no screen input, the COMMAREA passed); to a program it does not hold, the task ends
  there (logged). At most 32 in one task.

**The unit of work** (`adapter/work.py`): one CICS task is one exchange with its XCTL chain, one unit of work
over the request's database session (R27). The runtime's end of each program in the chain does not commit; the
task commits when its chain ends; a later exchange's abend does not undo an earlier task. The last task of a
request commits once its response is read, so a response that cannot be read (a transfer the design does not
expect, a value that cannot be placed) rolls it back. A SYNCPOINT commits there (SYNCPOINT ROLLBACK rolls back
there). Any failure of a task (an abend, a runtime refusal, a program or store not available, an error) rolls it
back by each resource's recoverability, as CICS backs out only recoverable resources:
- stores (`entities.json` `recoverable`; null is recoverable, logged at the start): the records a non-recoverable
  store wrote, rewrote or deleted are put back as the task left them once the transaction is rolled back, and
  committed;
- the session's queues (`resources.json` `queues`, as the model states them: TSD RecoverFlag, TDD RecoveryType;
  an attribute a definition leaves out is IBM's documented default, which the model states: RecoverFlag no, not
  recoverable; RecoveryType logical, recoverable): a recoverable TS or intrapartition TD queue goes back to what it
  held at the last commit, the others keep the task's writes. A queue whose recoverability is null (no definition,
  or a value the model could not read) is treated as not recoverable, with a warning at the start; an
  extrapartition TD queue never is.

On SQLite (pysqlite) the database session begins its transaction itself (`data/schema.engine()`), so a WRITE's
savepoint is inside it and a rollback undoes the write.

**Session state:** per session id (the JWT's session claim, or the `X-Session-Id` of a tab) the TS queues (the
runtime's `InMemoryTsQueues`) and the intrapartition TD queues are kept across requests; records written to other
TD queues (extrapartition) are logged and kept per session (`written`). In this process's memory: one backend
process (a restart empties them); requests of one session run one at a time; a session idle for
`SESSION_IDLE_SECONDS` is dropped, and at most `SESSION_LIMIT` are kept (the least recently used goes first). A
request with no session id (the sign-on) gets queues of its own, dropped after it.

**Transactions:** an operation's program must be started by at most one transaction of `resources.json`
`transactions` (its EIBTRNID); several stop the start, naming them (none: the transaction id is empty).

**The response** is read from the last exchange's own program (its last SEND MAP), trailing spaces dropped:
- the `result.fields` the API document's response holds (a list's paging state, e.g. a page number, is not);
- `message`: the map field `result.message` (null when not sent);
- `info_message`: the map field `result.info_message`, the program's information line, when the design names one
  (null when not sent);
- a list's `rows`: the `screens.json` list's rows that hold a value (each column under its `to`); `next_cursor`
  and `previous_cursor` carry the paging keys (`next_from` / `previous_from`, read from the COMMAREA the program
  returned), the direction and the page's place from the first one, signed. No next page exactly when the
  program's end-of-list flag says so (`paging.end_when`, C5: the field holds one of its values); without one, after
  a page shorter than the screen's (the program reached the end of the store) or, going back, after an empty one.
  No previous page on the page the list started from (its first page, and that page again after going back to it:
  S17), nor before a short page read backward. A list started from typed filters (its query parameters, typed
  through the exchange's `fields_from`; the server never checks them) keeps them in its cursor keys, so it pages
  both ways. A cursor this server did not sign, or of another list, is 400;
- a read's `version` (when it has one): the values it keeps (`version[]`, from its COMMAREA), signed and bound to
  the read and the record's key; the update replays them (`version.<v>`) so the program's own "changed since
  read" check runs; a token not signed here, of another read or another record is 409 `stale_version`;
- an exchange the user confirms (`confirms`, C1; e.g. an update's changes before the save key, one call running
  both in one task chain, R27; or a typed confirmation, D2: the check exchange with the confirm field blank, then
  the writing one typing the literal the program tests, e.g. a create or an action): the exchanges after it run
  only when the program shows its `confirm_message` in that map field; otherwise the program's own checks answered (a value it refuses, no change at all) and the
  operation is 422 `not_confirmed` with the program's message (`result.message`, else its information line):
  nothing after that exchange ran, its own task ended normally. A failure the save itself meets (the record
  changed since the read, or gone when it is locked for update) is the program's message on its own screen (200);
- a create whose key the program allocates (`key_from: allocated`, D1: a browse to the last key, + 1) takes no key
  in its request; the program's message (`result.message`) carries the new key as the program wrote it. Two adds
  that allocate the same key at once: the second WRITE is DUPREC in its savepoint and the program answers its own
  message (200, its own screen), as on CICS;
- a read for update the program never rewrites (a view, an amount shown before a payment) holds its row lock until
  its task ends: the call's transaction ends with it, so the lock never outlives the call;
- `next` of a conditional transfer: the form of the unit whose condition holds on the COMMAREA (or claim); the
  program's actual transfer must agree, else 500 naming both.
- **The sign-on:** the program's transfer (XCTL, or a RETURN TRANSID of another program's transaction) to another
  program is a sign-on: the claims are read from the COMMAREA it passed (`auth.json` claims' `commarea_field`,
  trailing spaces dropped: R37), `next` is that program's form; staying on its screen is 401 `sign_on_refused`
  with its message. That refusal is the program's normal end on its own screen: its task's work (e.g. a failed
  attempt it records) is committed first (R35), as CICS commits at a task's normal end.

**Errors:** an abend is 500 `ABEND` with its code; a confirmation the program did not give is 422
`not_confirmed` with its message; a runtime refusal (a command the translation does not run, a
value it cannot hold) is raised as it is (422, its kind); a program or store the converted project lacks is 501;
whatever the documents do not say how to read (a TRANSID no transaction names, a transfer the design does not
expect) is 500 naming it. The adapter needs `JWT_SECRET` (32 bytes) when an operation has a cursor or a version
token: without it the start stops (`JWT_SECRET: ...`).

Tests: `tests/test_adapter.py` (a small fictional application in `tests/fixtures/`: the version token, rollback
per recoverability, RETURN TRANSID, XCTL in one unit of work, TS per session, APPLID), `tests/test_gate.py`
(another, with a sign-on: a refused sign-on's work committed, claims trimmed and re-applied last, values as
strings and bytes as base64, terminal ids), `tests/test_slice1_api.py`, `tests/test_slice2_api.py` and
`tests/test_slice3_api.py` (the slices' test applications, their converted projects and written cases; where they are is set in
`tests/conftest.py`: skipped, and said, when they are not there).
