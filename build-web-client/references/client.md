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
| `src/runtime/` | generic: `model.ts` (types of app.json), `session.ts` (JWT, claims, roles, start form, tab id), `http.ts` (the calls and the error model), `rules.ts` (the rule kinds), `run.ts` (an entry's input and result, a program text as shown) |
| `src/components/` | generic: `Layout`, `FormRoute` (routes and guard), `FormPage`, `Fields`, `ListTable`, `Navigation`, `ConfirmDialog` (the program's confirmation), `JobsPage` (the submitted jobs), `MaintenancePage` (the batch window), with their CSS modules |
| `src/styles/` | `global.css` (the default look: colours, fonts, fields, buttons as CSS variables), `theme.css` (the `--theme`'s, empty without one, loaded after it) |
| `public/theme/` | the theme's `assets/` (with `--theme` only) |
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
- **The submitted jobs** (D5, when `openapi.yaml` has the job routes, `x-jobs`): `/submitted-jobs` (a form name never
  holds a `-`), linked from the page frame, lists the caller's jobs as `GET /jobs` gives them (all of them without a
  login form): id, job, when submitted, status (`held`, `running`, `ended`, `jcl_error`), each step's condition code or
  the JCL error's statement and reason, and a button per output (`step.dd`) that downloads `GET
  /jobs/{id}/output/{step}.{dd}`; Refresh reads the list again. With a login form it needs a JWT and a role the job
  routes are offered to (their `x-roles`; none listed: every signed-on user). A submission whose response carries
  `job_id` links to the page ("Follow the job ..."). build.py refuses a design that submits a job (`x-job`) without
  the three job routes, and a job route it does not know.
- **The batch window** (D6): an answer `503 {"error": "maintenance", "message": ...}` to any call puts the client in
  maintenance: the page frame shows the server's message as returned and a Retry button in place of the page; Retry
  shows the page again from its start (a list's first show calls the API again; a form starts empty).

## Forms

- **Screens.** A form merging several maps shows one screen at a time, as tabs (List, Add, Edit, Delete, View, or
  an action's name); an entry shows the screen of the key that runs it, else the screen holding the map fields its
  exchanges type into. A form with no screen is a page with its entry buttons only.
- **Fields.** The screen's input fields, and the protected fields a response fills, in 3270 order (row, column),
  grouped by section: a label / input grid that becomes one column under 600 px. `maxLength` is the map length;
  the login's password field and every API input marked `format: password` are password inputs (an update shows the
  password empty: empty keeps it, the backend's rule; `autocomplete` is `current-password` on the login form,
  `new-password` elsewhere). An input no entry of its screen sends is shown only (a view's record: a view entry's
  only inputs are what it reads by); once an update's record is read (the screen holds its version token), the
  inputs that update does not send are shown only too (S19: the server takes them from the token, as the program
  takes its protected fields back from the screen), until the screen starts again. The keyboard (`inputMode`):
  digits for an API input whose `x-cobol-type` is an unsigned whole number, digits and a point for an unsigned
  decimal, else from the field's rules (`decimal`; `numeric` or a `range` of whole numbers from 0) or its map
  type; a signed number keeps the full keyboard (a phone's number pad has no minus).
- **Values on the wire** (R40): every API value is a string, sent as typed (a number keeps its leading zeros; an
  empty or wrong value reaches the program, whose message answers); a number's `x-cobol-type` (digits, scale, sign)
  is in the model's params for the field's keyboard (no check is drawn from it: the data-entry checks are the
  form's rules, whose `decimal` carries the digits, scale and sign). A bytes value (`contentEncoding: base64`) is
  the base64 of its bytes, one latin-1 character per byte on the form, both ways; a character beyond one byte is
  refused on the form before any call. A bytes response field shown in a form field is text (S24): a NUL (X'00',
  bytes the program never set) shows as a blank, and the field sends back the bytes it came with, NULs included,
  while it shows them unedited; edited, it sends what is typed (as the base64 of its bytes when its API input is
  bytes, else as text).
- **Lists.** A list an entry fills (`result.rows`) is a table, cards on phones; its input columns are inputs,
  validated by their rules (a cell's message is linked to it). A menu's option table is shown as its navigation.
- **Filters** (`screens.json` list `filters`, C4): the filter fields are a bar above the list (`role="search"`);
  the list's entry sends each as its `query` parameter (an empty one is left out: it filters nothing). Before the
  call run the filter field's own checks (its map rules, e.g. length) and the rules the filter names by id
  (S21/S22), whatever operations those list; a failure stops the call. Paging sends the cursor with the values on
  the form, as the terminal sends the screen with PF7 / PF8; the program's own filtering runs on the server.
  build.py refuses a filter field the list's operation does not take as a query parameter, and a rule id that is
  not the form's.
- **Row actions** (`screens.json` list `actions`, R31): the selection column they read is not shown; each row gets
  one button per action (its label). A button opens the action's `entry` of its `form` with the row's `key_from`
  value in the field that entry's route key is typed in, and runs it, as the target program's first show reads the
  selected record. Each `fill` column's row value goes into its field too (S18: the other values the program passes
  along with the key, e.g. a second key the target's read also needs). build.py refuses an action whose entry takes no
  such input, a `fill` field that is not an input of the target entry's screen that the entry sends, and a key or
  `fill` column the list does not show (the value would be dropped); a value that still finds no field on arrival
  stops the run with a message naming it.
- **Screens and state.** Each screen's fields are its own, as each map is: when the screen changes (a tab, a key
  that navigates, a row action) the new screen starts empty (fields, list, message, errors, version token), so a
  value typed on another screen of a merged form (a password included) is never carried into it or sent; a row
  action brings only the row's key and its `fill` values.
- **Keys.** Every key of the screen is a button labelled with what it does (its design `label`: Save, Back, Next
  page...); the web form shows no function key (no F-key badge, no F-key shortcut: the F keys are the browser's),
  and ENTER is the form's submit (Enter in a field runs it). A screen's static texts, its key legend among them
  (`F3=Back`), are not rendered. A program message or confirmation that names a terminal key ("Press PF5 key to
  save ...", "Press F5 to save") is shown with that key replaced by the label of the button bound to it on the form,
  in quotes ("Press 'Save' to save ..."), the screen's keys first; a key no button is bound to stays as written. Only
  the display changes: the API returns the program's text. `does`: `entry` runs the entry,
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
2. The confirmation (C1): an operation with `x-confirm` (an update whose program answers "validated, press F5 to
   save" before its save key, or a typed confirmation, D2: the program writes only once `Y` is typed into its
   confirmation field, which is no form field) shows that message, the program's own words, in a dialog first; its
   confirm button carries the label of the key pressed (e.g. Save), Cancel or Escape sends nothing. One call then runs
   every exchange; no confirmed flag is sent (S25). Once confirmed, the dialog's buttons stay off until the call ends,
   and a run waits for the one in flight: pressing again (the key, the button, the confirm button) sends nothing
   more, so a payment confirmed twice is sent once. A `{NAME}` of the text whose literal the inputs choose (D3:
   `x-confirm` `message_values`, e.g. the name of the report whose selector is typed) takes the literal of the first
   case whose condition holds on what is typed (each case's map input read as the form field it is typed in); when
   none holds the call is not made and the form says so (the client never shows a `{NAME}`). build.py refuses an
   `x-confirm` without text, or whose text still holds a `{NAME}` the program fills at run time and no
   `message_values` choose (S30), and a case whose map input is no input field of the form: the operation would
   otherwise go unconfirmed.
3. The input: each API input (path key, query parameter, body property of `openapi.yaml`, with its
   `x-request-field`) takes the form field typed into the map field the operation's exchanges fill from that request
   field (`fields_from` `request.<f>`); a list adds `cursor`, an update with a version token adds `version` (the
   token its read returned).
4. The response: `message` and `info_message` (the program's information line, e.g. changes committed: S14)
   shown as returned, in one status area (an add whose key the program allocates, D1 `x-key-from: allocated`, sends
   no key and shows the program's message carrying the new key, as returned: 200, P12) (an operation whose response has neither shows that it ran); each
   response field into the form fields of its map field (`result.fields`); `rows` into the list; the cursors and the
   version token kept; `next` (a conditional transfer) or `x-next` (an unconditional one) opens that form, `null`
   stays (R25).
5. A refusal shows the error model as returned: `message` (with the abend code for `ABEND`), and `fields` beside
   their fields (by API name or request name). 401: see the guard; 403, 409, 422, 500, 501 stay on the form: a 409
   (`stale_version`: a version token that is not this record's or this server's) and a 422 (`not_confirmed`: the
   program did not confirm, e.g. a check of its own failed; or a runtime refusal) show their message as returned.
   A record someone else changed between the read and the save is the program's own answer (200, its message and
   information line), shown as returned. A 503 `maintenance` shows the maintenance page (Routes, the batch window).

## Validators

`src/validation/<form>.ts` holds one validator per distinct rule (field, screen, kind, params, message) of the
form's `screens.json` rules, with its original message (a map rule with none gets a short default, e.g. "At most 8
characters"). Kinds: `required` (non-blank), `numeric` (digits; with `size`, the program's class test on the field as typed: every one of its positions a digit, so a shorter number fails), `length` (`max`, `min`), `decimal`
(`precision`, `scale`), `date` (`format` of `CCYY`/`YYYY`, `YY`, `MM`, `DD`), `in` (`values`, compared trimmed),
`range` (`min`..`max`), `pattern` (the whole value matches `regex`, S29; its `example`, a value it accepts, is checked by the generated tests, and build.py refuses a pattern rule without one), each with `allow_blank`; `custom` runs on the server only.
`decimal` takes `signed` (a sign may be typed; absent: none) and `format`, the program's test of the text:
`numval` (spaces around, a leading or trailing sign) or `numval-c` (also the currency sign before the number,
thousands separators in the whole part only, a trailing CR / DB); absent: digits with a decimal point, and a leading
sign when signed. The program's notation (P9: `currency` and `decimal_point`, from its SPECIAL-NAMES; `$` and `.`
when absent) is honoured: with a comma decimal point the period separates the thousands (`1.234,56`). The digits are counted without separators and leading zeros: at most `precision - scale` whole, `scale`
decimals. A `date` with `parts` checks the value its parts make, in order (a date typed as year, month and day
fields; a part of digits shorter than its place counts as its number, as the program's NUMVAL of it does: month
`1` is `01`), and its message goes beside the rule's field. Its `messages` give the program's own words for the
failures it names before its date service: `day_31` (day 31 in a shorter month), `february_30`, `february_29` (a
year that is no leap year); any other failure gives the rule's message.

**Messages.** A rule message keeps the program's words: each `{NAME}` the program STRINGs in is replaced by the
literal the design gives it (`message_values`, S12). A message that still holds a `{NAME}` after that (a value the
program computes at run time) is never shown by the client (S13): the rule gets the client's default message, a
date failure kind with one is left out (the rule's message shows instead), and the program's own message comes
back from the server if the call is made.

**Conditions** (P14): a rule with `when` (the conditions on the form's other inputs under which the program runs
the check, e.g. a report's dates checked only when one report type is chosen and no other) runs only
while every condition holds on what is typed (`filled`: not blank; `blank`; `equals` its `value`, trailing spaces
aside); otherwise it is not run (and does not stop its first-failure chain). The generated tests check each rule runs
when its conditions hold and not when one fails.

When they run: as the user types (once a field was left) and before a submit. A map rule and a program rule with
no `operations` run before every submit of their screen; a program rule with `operations` runs only before the
entries and keys that submit those operations (R13; copies of one rule before several operations merge). A rule
with a `screen` runs on that screen only. For a program in the form's `first_failure_only`, only the first failing
check of that program shows, in the rules' order; otherwise each field shows its first failing rule. So when
several fields fail, the client shows its first failure's message, which may differ from the program's own
combined message for that case (S20: e.g. a program with one message for "both keys blank",
where the client names the first blank key); once the client's checks pass, the program's own checks still run
and their message comes back as returned.
