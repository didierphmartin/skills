# The generated client (build-web-client)

A Vite + React 18 + TypeScript + React Router project, plain CSS modules (no component library: the smallest
generated code). It reads only the design documents and `openapi.yaml`; any backend built from the same documents
serves it.

## The project

| path | what it is |
|---|---|
| `package.json`, `package-lock.json` | exact pins (react 18.3.1, react-router-dom 6.30.6, vite 5.4.21, typescript 5.6.3, vitest 2.1.9, openapi-typescript 7.4.4, @testing-library/react 16.1.0, jsdom 25.0.1): `npm ci` installs the same tree every time (advisories: below) |
| `design/` | the approved documents the client was built from |
| `src/generated/app.json` | what the runtime shows (below), written from the documents |
| `src/validation/<form>.ts` | the form's data-entry validators; `<form>.test.ts` their tests; `index.ts` the table of all forms |
| `src/api/operations.ts` | one typed function per operation (`<resource>_<operation>`) and the table the runtime calls them through |
| `src/api/schema.d.ts` | the API's types, written by `npm run gen:api` (openapi-typescript from `design/openapi.yaml`; every `dev` and `build` runs it first) |
| `src/runtime/` | generic: `model.ts` (types of app.json), `session.ts` (JWT, claims, roles, start form, tab id), `http.ts` (the calls and the error model), `rules.ts` (the rule kinds), `run.ts` (an entry's input and result), `keys.ts` (shortcuts) |
| `src/components/` | generic: `Layout`, `FormRoute` (routes and guard), `FormPage`, `Fields`, `ListTable`, `Navigation`, with their CSS modules |
| `src/__tests__/` | generic tests of the rule kinds, an entry's run, the routes and guard of this application |

Commands: `npm ci`; `npm run dev` (Vite on :5173; `/api/*` proxied to `API_TARGET`, default
`http://127.0.0.1:8000`, where the backend's `uvicorn app.main:app` listens); `npm run build` (types, `tsc`, then
`dist/`; the built app calls `VITE_API_URL`, default `/api`); `npm run preview` (`vite preview` serves `dist/`, its
`/api/*` proxied to `API_TARGET` as the dev server's: the built app against a local backend, as the end-to-end tests
run it); `npm test` (Vitest, jsdom, fetch mocked: no backend).

**One origin.** The backend sends no CORS headers: in production serve `dist/` and the API under one origin, a
reverse proxy sending `/api/*` to the backend (as the dev and preview servers do); a client served from another
origin is refused by the browser.

A rebuild replaces `src/`, `design/` and the project files above; only files outside them (`node_modules/`,
`dist/`, a `.env`, ...) are kept: never add code inside `src/`.

Security advisories npm reports at these pins: vite 5 / esbuild (the dev server answers other sites' requests; path
traversal in optimized deps), vitest 2 / @vitest/mocker / tinypool (the test runner and its UI): development and
test tools only, not in `dist/`, fixed only by vite 6.4.4+ / vitest 4 (major upgrades, not taken here): run the dev
server on localhost only. react-router 6.30.6 fixes the high-severity redirect advisories; the moderate ones left
(a backslash in a `<Link>` target, SSR hydration) are not reachable: the client renders no SSR and navigates only to
routes built from the design.

## Routes and the guard

- `/` goes to the start form; `/<form>` shows the form's default entry (its list, else its first entry);
  `/<form>/<entry>` the screen of that entry (a menu item that opens an entry, e.g. "add", lands there). Opening a
  list entry runs it (with its validators), as the list program's first show sends its first page.
- **With a login form** (`auth.json` `login`): `/` and every unauthenticated visit go to the login form; every other
  route needs a JWT that has not expired. A form `auth.json` access does not offer the user's role (the role claim's
  stored value read through `login.roles`, both compared without trailing spaces: R37) sends the user to their start
  form.
- **Sign-on** (`POST /session`): the JWT is kept in memory and in the tab's `sessionStorage`; the user goes to the
  form the response's `next` names. On a reload the start form is that stored `next`, else the sign-on's
  conditional next (`x-next-when`) evaluated on the JWT's claims (a `when` on a COMMAREA field is read through the
  claim that fills that field), else the first form the role may open. Sign off (and a key that does `exit`) drops
  the JWT. A 401 on any other call drops it too (one place: `http.ts`) and the layout shows the login form with
  the server's message. Expiry is a pure check while rendering (the guard sees no JWT); the expired JWT is dropped
  outside a render (the layout's effect, or the next call).
- **Without a login form**: no guard and no login page; `/` goes to the first menu, else the first form. Every call
  carries `X-Session-Id`, a random id made once per browser tab (`sessionStorage`).

## Forms

- **Screens.** A form merging several maps shows one screen at a time, as tabs (List, Add, Edit, Delete, View, or
  an action's name); an entry shows the screen of the key that runs it, else the screen holding the map fields its
  exchanges type into. A form with no screen is a page with its entry buttons only.
- **Fields.** The screen's input fields, and the protected fields a response fills, in 3270 order (row, column),
  grouped by section: a label / input grid that becomes one column under 600 px. `maxLength` is the map length;
  the login's password field and every API input marked `format: password` are password inputs (an update shows the
  password empty: empty keeps it, the backend's rule; `autocomplete` is `current-password` on the login form,
  `new-password` elsewhere).
- **Values on the wire** (R40): every API value is a string, sent as typed (a number keeps its leading zeros; an
  empty or wrong value reaches the program, whose message answers); a number's `x-cobol-type` (digits, scale, sign)
  is in the model's params for the client's own formatting (no check is drawn from it: the data-entry checks are
  the form's rules). A bytes value (`contentEncoding: base64`) is the base64 of its bytes, one latin-1 character per
  byte on the form, both ways; a character beyond one byte is refused on the form before any call.
- **Lists.** A list an entry fills (`result.rows`) is a table, cards on phones; its input columns are inputs,
  validated by their rules (a cell's message is linked to it). A menu's option table is shown as its navigation.
- **Row actions** (`screens.json` list `actions`, R31): the selection column they read is not shown; each row gets
  one button per action (its label). A button opens the action's `entry` of its `form` with the row's `key_from`
  value in the field that entry's route key is typed in, and runs it, as the target program's first show reads the
  selected record. build.py refuses an action whose entry takes no such input.
- **Screens and state.** Each screen's fields are its own, as each map is: when the screen changes (a tab, a key
  that navigates, a row action) the new screen starts empty (fields, list, message, errors, version token), so a
  value typed on another screen of a merged form (a password included) is never carried into it or sent; a row
  action brings only the row's key.
- **Keys.** Every key of the screen is a button, with a shortcut: PF1-PF12 = F1-F12, PF13-PF24 = Shift+F1-F12,
  ENTER = Enter (the form's submit), CLEAR = Escape; PA keys have a button only. `does`: `entry` runs the entry,
  `submit` runs the screen's main entry (on a menu: opens the item whose option is typed), `navigate` opens the
  target form, `back` returns to the calling page, `exit` signs off (without a login: the start), `clear` empties
  the screen, `page_next` / `page_previous` run the list with the response's cursor (disabled at the end / start).
  `then` after a successful run: `back` (e.g. a save-and-back key: the update, then back) or `navigate`.
- **Menus.** The navigation items the user's role may open, as links (`option` shown); the options the translation
  cannot reach (the `options` of a `not_available` entry of the form, R30) are shown disabled with their label,
  focusable so a screen reader reads them; their program stays developer metadata in `design/` (never shown). A
  typed option opens its item; one the role may not open, a not-available one, or one that matches no item gets a
  message.

## Running an entry

1. The validators run (below); a failure stops the call and shows the rule's message beside its field. A blank
   route key (`/<resource>/{key}`) is refused too ("Required"); build.py refuses an entry whose required input
   (route key, required query parameter or body property) no form field fills.
2. The input: each API input (path key, query parameter, body property of `openapi.yaml`, with its
   `x-request-field`) takes the form field typed into the map field the operation's exchanges fill from that request
   field (`fields_from` `request.<f>`); a list adds `cursor`, an update with a version token adds `version` (the
   token its read returned).
3. The response: `message` shown as returned (an operation whose response has none shows that it ran); each
   response field into the form fields of its map field (`result.fields`); `rows` into the list; the cursors and the
   version token kept; `next` (a conditional transfer) or `x-next` (an unconditional one) opens that form, `null`
   stays (R25).
4. A refusal shows the error model as returned: `message` (with the abend code for `ABEND`), and `fields` beside
   their fields (by API name or request name). 401: see the guard; 403, 409, 422, 500, 501 stay on the form.

## Validators

`src/validation/<form>.ts` holds one validator per distinct rule (field, screen, kind, params, message) of the
form's `screens.json` rules, with its original message (a map rule with none gets a short default, e.g. "At most 8
characters"). Kinds: `required` (non-blank), `numeric` (digits), `length` (`max`, `min`), `decimal`
(`precision`, `scale`), `date` (`format` of `CCYY`/`YYYY`, `YY`, `MM`, `DD`), `in` (`values`, compared trimmed),
`range` (`min`..`max`), `pattern` (the whole value), each with `allow_blank`; `custom` runs on the server only.

When they run: as the user types (once a field was left) and before a submit. A map rule and a program rule with
no `operations` run before every submit of their screen; a program rule with `operations` runs only before the
entries and keys that submit those operations (R13; copies of one rule before several operations merge). A rule
with a `screen` runs on that screen only. For a program in the form's `first_failure_only`, only the first failing
check of that program shows, in the rules' order; otherwise each field shows its first failing rule.
