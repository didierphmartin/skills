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
  operation `resources.json` does not have, or an operation other than the sign-on has `security: []` with a login.

Reformatting a document (indentation, key order) does not change its hash.

## The project

```
<out>/
  requirements.txt        pinned (FastAPI, Starlette, uvicorn, pydantic 2, PyJWT, argon2-cffi, SQLAlchemy 2, Alembic, httpx)
  app/
    main.py               create_app(adapter) -> FastAPI; `app` for uvicorn (built on first use); GET /openapi.yaml
    settings.py           DATABASE_URL, JWT_SECRET, JWT_TTL_SECONDS (default 3600), from the environment
    auth.py               issue(claims) -> str, require(roles) -> Depends, session() -> Depends, decode(token)
    errors.py             the error model and its exception handlers
    adapter.py            Call, the Adapter protocol, NoAdapter (every operation 501 until one is configured)
    routes.py             add_operation(router, opRef): one route per operation
    routers/<resource>.py one router per resource: its operations, in openapi.yaml's paths
    api.py                what the routes and the JWT need from the documents (generated data, no logic)
  design/                 the approved documents the project was built from (and openapi.yaml)
  <package>/              the converted package (convert-to-python's src/<package>/), copied without caches
  .build-web-backend.json the build's marker: a rebuild replaces app/, design/ and the package, nothing else
```

`--out` must be empty, missing, or an earlier build's folder (its marker); anything else is refused (exit 2).
Run it: `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`, then
`JWT_SECRET=... .venv/bin/uvicorn app.main:app` from the project folder.

## Routes

One per operation of `openapi.yaml` (method and path as written there; a concrete segment is registered before
`{key}`). A route, in this order:

1. **Caller.** With a login form: every operation but the sign-on needs `Authorization: Bearer <JWT>`
   (`auth.require(roles)`); without one: no authentication, the `X-Session-Id` header (the per-tab session id) is
   required (`auth.session()`). A refused caller never reaches the adapter.
2. **Shape.** Path key, query parameters (and `cursor` for a list) and the JSON body as openapi.yaml gives them:
   an unknown parameter or body field, a JSON type other than the property's, or a body that is not JSON is 400.
   No length, required-field or value check: the translated programs keep their data-entry checks and messages
   (the generator adds no server-side validation). A text outside latin-1 is 400 (the runtime cannot hold it),
   each such field named.
3. **Adapter.** One `Call(operation, request, claims, session_id, cursor, version)`: `request` keyed by the request
   field names of `resources.json` (the API's names map back through `x-request-field`), `claims` the JWT's named
   claims (`{}` without a login), `session_id` the JWT's session claim or the tab's header, `version` the token an
   update sends back. The adapter returns the response body. The sign-on's adapter returns
   `{"claims": {...}, "next": <form>}`; the route answers `{"token": issue(claims), "next": <form>}`.

## Authentication (`auth.json`)

- **Login form** (`login` set): `issue(claims)` signs an HS256 JWT with `JWT_SECRET` holding every claim of
  `auth.json` `claims` (values as the COMMAREA holds them, e.g. the role's stored value), the session claim
  (`session.claim`: a new random id at sign-on, standing for the terminal id), `iat` and `exp` (`iat` +
  `JWT_TTL_SECONDS`). On expiry the user signs on again (no refresh). The backend keeps no session.
- `require(roles)`: 401 `unauthenticated` (with `WWW-Authenticate: Bearer`) for no token, another scheme, an
  expired token, a bad signature, another algorithm (`none` included), or a token lacking `exp`, `iat`, a named
  claim or the session claim; 403 `forbidden` when the role claim's value maps (`login.roles`) to no role in
  `roles`. `roles` is the operation's `x-roles` (the access roles whose operations hold it; an empty list refuses
  every role); with `login.role` null there are no roles and every signed-on user passes. The role claim is the
  claim taken `from` the `login.role` field; a login with a role and no such claim is refused at build time.
- The app does not start (`create_app` raises `JWT_SECRET: ...`) with a login and a `JWT_SECRET` shorter than
  32 bytes.
- **No login form**: no route has an authentication dependency; a token, if sent, is ignored.

## Error model (`errors.py`)

Body `{code, message, fields?}` (openapi.yaml `Error`; `fields`: a message per request field):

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

## Settings

| variable | default | |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./app.db` | SQLAlchemy URL (MySQL 8 or Postgres 16) |
| `JWT_SECRET` | none | required with a login form, at least 32 bytes |
| `JWT_TTL_SECONDS` | 3600 | a positive number of seconds |

`settings.get()` reads them once; `create_app` reads them again.
