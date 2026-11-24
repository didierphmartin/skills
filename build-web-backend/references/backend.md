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
- an operation's `x-roles` (openapi.yaml is not hashed) is missing or differs from the roles `auth.json` `access`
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
    settings.py           DATABASE_URL, JWT_SECRET, JWT_TTL_SECONDS (default 3600), ADAPTER, from the environment
    auth.py               issue(claims, session_id) -> str, require(roles) -> Depends, session() -> Depends, decode(token)
    errors.py             the error model and its exception handlers
    adapter.py            Call, the Adapter protocol, NoAdapter (every operation 501 until one is configured)
    routes.py             add_operation(router, opRef): one route per operation
    routers/<resource>.py one router per resource: its operations, in openapi.yaml's paths
    api.py                what the routes and the JWT need from the documents (generated data, no logic)
  data/
    config.py             the converted package's name and its profile's collation (handlers.py PROFILE)
    columns.py            how each entities.json table is stored (pure Python; the build writes the migration with it)
    types.py              the SQLAlchemy type of each column kind
    schema.py             metadata() (the tables), entities() (store id -> Entity: table + record <-> row), engine()
    keyed_store.py        SqlKeyedStore: the converted programs' KeyedStore on SQLAlchemy
    passwords.py          Argon2id hash / verify, the placeholder
    migrations/           Alembic: env.py, versions/initial.py (the tables of the approved entities.json)
  scripts/load.py         the data loader (fixed-length records -> rows, and back)
  alembic.ini             `alembic upgrade head` (URL: DATABASE_URL)
  compose.yaml            a local MySQL 8 (`docker compose up -d`)
  design/                 the approved documents the project was built from (and openapi.yaml)
  <package>/              the converted package (convert-to-python's src/<package>/), copied without caches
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
   an unknown parameter or body field, a JSON type other than the property's, or a body that is not JSON is 400.
   The only required body value is an update's `version` token (the API's own, not a program input). No length,
   required-field or value check: the translated programs keep their data-entry checks and messages
   (the generator adds no server-side validation). A text outside latin-1 is 400 (the runtime cannot hold it),
   each such field named.
3. **Adapter.** One `Call(operation, request, claims, session_id, cursor, version)`: `request` keyed by the request
   field names of `resources.json` (the API's names map back through `x-request-field`), `claims` the JWT's named
   claims (`{}` without a login), `session_id` the JWT's session claim or the tab's header, `version` the token an
   update sends back. The adapter returns the response body. For the sign-on the route makes the session id (a
   random id) before the program runs and passes it as `session_id` (the terminal id the program sees); the adapter
   returns `{"claims": {...}, "next": <form>}`; the route answers `{"token": issue(claims, session_id), "next":
   <form>}`, so the token's session claim is the id the sign-on ran with.

The adapter: `create_app(adapter)` takes one; `uvicorn app.main:app` uses the `ADAPTER` setting
(`<module>:<factory>`, the module imported from the project folder, `factory()` gives the adapter), so a real
adapter plugs in without editing a generated file; a bad setting stops the start (`ADAPTER: ...`); unset: every
operation is 501.

## Authentication (`auth.json`)

- **Login form** (`login` set): `issue(claims)` signs an HS256 JWT with `JWT_SECRET` holding every claim of
  `auth.json` `claims` (values as the COMMAREA holds them, e.g. the role's stored value), the session claim
  (`session.claim`: the random id the sign-on ran with, standing for the terminal id), `iss` (the API's title and
  approved version, e.g. `<title> 0.1+<hash>`), `iat` and `exp` (`iat` + `JWT_TTL_SECONDS`). On expiry the user signs on again (no refresh). The backend keeps no session.
- `require(roles)`: 401 `unauthenticated` (with `WWW-Authenticate: Bearer`) for no token, another scheme, an
  expired token, a bad signature, another algorithm (`none` included), another issuer, or a token lacking `exp`,
  `iat`, `iss`, a named claim or the session claim; 403 `forbidden` when the role claim's value maps (`login.roles`) to no role in
  `roles`. `roles` are the `auth.json` `access` roles whose operations hold it (an empty list refuses every role); with `login.role` null there are no roles and every signed-on user passes. The role claim is the
  claim taken `from` the `login.role` field; a login with a role and no such claim is refused at build time.
- The app does not start (`create_app` raises `JWT_SECRET: ...`) with a login and a `JWT_SECRET` shorter than
  32 bytes.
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
| 409 | `stale_version` | the adapter (`StaleVersion`) |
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
`entities()` naming it. Non-canonical number bytes (e.g. another sign nibble) come back canonical.
Text columns stay text: a text field holding a byte a text column cannot hold on every database (X'00',
LOW-VALUES: Postgres refuses it) refuses the record on every database (`data.schema.RefusedStore`, a runtime
refusal by its class ancestry: 422 online; the loader reports it as a refused record, exit 1), naming the table,
column and field. A field entities.json types `bytes` (a design decision at review) is stored byte for byte.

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

**Passwords** (declared exception, `data/passwords.py`): the column holds an Argon2id hash (argon2-cffi defaults) of
the field's text cut to its length, trailing spaces dropped. A read gives the program the **placeholder** in the
field (`store.placeholder`: X'FF' in every byte). `store.sign_on(key, typed) -> bool` verifies the typed password:
true → the store's next reads show the typed value (the program's own comparison matches); false → they show a
value other than the typed one (the placeholder, changed when the typed value is the placeholder). A rewrite whose
field still holds the placeholder keeps the stored hash (an update form's empty password, passed as the
placeholder) or the value a failed sign-on showed keeps the stored hash; any other value is hashed. A write with
the placeholder stores no usable password (`!`).

For the adapter (Task 8): a `SqlKeyedStore` is made per request (its holds, shown passwords and browse are the
task's), over the request's session. `sign_on` gets the typed value as the program will compare it: when the
program transforms the typed input before its comparison (e.g. upper-cases it), the same transformation is
applied first, derived from the program (its statements on the input field), never assumed for one application.

**Migration** (`data/migrations/versions/initial.py`, revision `initial_<entities hash>`): written by the build
with `data/columns.py`, one `create_table` per entity, typed through `data/types.py`; `alembic upgrade head` makes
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
records to <file>`; 2 a missing flag, store or table (`alembic upgrade head` first). An export in another code page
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
| `JWT_SECRET` | none | required with a login form, at least 32 bytes |
| `JWT_TTL_SECONDS` | 3600 | a positive number of seconds |
| `ADAPTER` | none | `<module>:<factory>`: the adapter `uvicorn app.main:app` uses |

`settings.get()` reads them once; `create_app` reads them again.
