# The design documents (contract 0.1)

Five JSON documents in the output project's `design/` folder are the contract between `design-web-app` (which
writes them), `build-web-backend` (Python now, Java in P6) and `build-web-client` (React). They are
language-neutral: no Python, Java or TypeScript names or types appear in them. `schemas/*.schema.json`
(JSON Schema 2020-12) are the exact form; `scripts/validate.py` checks the schemas and everything listed under
"Cross-checks". A field a later version needs is added to the schema, this file and a validator test in the same
commit; every document refuses keys outside its schema.

## Conventions (every document)

- **Header:** `schema_version` (`"0.1"`), `document` (`"resources"`, `"entities"`, `"screens"`, `"auth"`,
  `"decisions"`), `model` `{index_id}`: the codemap index the documents were designed from (must be the model's
  `index_id`).
- **Citations:** every entry carries `model_ids` (one or more codemap model ids: `prog:...`, `cpy:...#FIELD`,
  `screen:MAPSET.MAP`, `file:...`) and `evidence` (one or more `ev:` + 12 hex ids; each names a file and lines
  through codemap's `evidence` tool). Both lists are non-empty and must resolve in the model export.
- **Model references:** a key documented as *unit*, *screen*, *store* or *type* holds a model id of that kind
  (`model.json` → `files.units` / `files.screens` / `files.types`; a store is a `store` id of a unit's store
  accesses). A *record* is a type, or a field of a unit (`prog:X#FIELD`: the area a command reads INTO or writes
  FROM when no copybook holds the layout); its fields are the field itself and every field under it. A key documented as *model id* holds any id of the export (fields included); *field of R* means a
  field id inside the record type R (nested records and named types followed).
- **COMMAREA field:** a field inside a record that a command of some unit names in its `COMMAREA` option.
- **`decided_by`:** `discovery` (written by a script from the model by a rule that holds), `discovery-proposal`
  (written by discovery from a heuristic: a `decisions.json` question asks to confirm or correct it; drafts only,
  final documents refuse it), `judgment` (from a bundle answer), `review` (a person's answer in `decisions.json`).
- **Names** (resources, operations, request and response fields, forms, fields, sections, lists, entries, tables,
  columns, roles, claims, messages, questions, cursor keys, version values): lower case letters, digits and `_`,
  starting with a letter. They become URL segments, JSON keys and identifiers in every target language unchanged.
- **Operation reference** (`opRef`): `<resource>.<operation>`, e.g. `orders.list`.
- **Terminal key** (`aid`): `ENTER`, `CLEAR`, `PF1`..`PF24`, `PA1`..`PA3`.
- **Map field:** a field `name` of a screen document of the model (`screens/*.json` → `fields[].name`).
- **Value source** (`from`): where a value given to the program comes from, one of:

  | source | the value |
  |---|---|
  | `request.<f>` | the request field `<f>` of the operation (`request[]`) |
  | `cursor.<k>` | the cursor key `<k>` of the list's opaque cursor (`paging.cursor_keys`); empty on the first page |
  | `version.<v>` | the value `<v>` of the version token the update sends back (`uses_version` → that read's `version`) |
  | `claim.<n>` | the JWT claim `<n>` (`auth.json` → `claims`) |
  | `session.id` | the web session id, standing for the terminal id (see `auth.json` → `session`) |
  | `literal:<text>` | the text after `literal:`, as written (spaces kept) |
  | `state.<n>` | page variant only (a `call` parameter): the value `<n>` the client keeps between operations, set from an operation's response (`state_to`) or from what a page form's input field types (the field's `state_to`); a COBOL operation's source never takes it |

- **Variants.** The documents describe either a terminal application (COBOL source: the **map variant**, everything
  below) or a web page application (Java EE source: the **page variant**, the "Page variant (Java source)" part of
  each document). A form with `layout: "page"` and an operation with `call` are of the page variant; a form with no
  `layout` (or `layout: "map"`) and an operation with no `call` are of the map variant. The schemas branch on these
  two keys and refuse an entry that mixes them. COBOL documents carry no `layout` and no `call`, and are unchanged.
- **Type** (*type ref*, page variant): a type as the model states it: the model id of a named type (e.g.
  `cls:<class>`), else the model's language-neutral type kind (`text`, `int`, `decimal`, `bool`, `date`, ...);
  `void` for a routine returning nothing.

## `resources.json` — what the application does to its stores

| key | content |
|---|---|
| `resources[]` | `name`; `store` (*store*, or `queue:<name>`: a TD queue a program submits jobs through, D4); `record` (*record*: the record layout stored; for a queue, the area the program writes each record FROM); `key` (*field of `record`*: the key field; null in a draft when discovery cannot tell, with a question; always null on a queue's resource: a submission is never read back by key, the job runner gives it an opaque id); `operations[]`; citations; `decided_by`. A queue's resource has no table: its operations are submissions (`job`) |
| `operations[]` | `name`; `kind`: `list`, `create`, `read`, `update`, `delete`, `action` (a named action, e.g. a sign-on or a payment); `program` (*unit*: the screen program that runs it); `request[]`; `conversation`; `paging` (list only, required there); `version` (read only, optional); `uses_version` (update only, optional); `key_from` (create only: `request`, the new record's key is typed (a request field carries it), or `allocated`, the program allocates it (D1: it browses its store back from HIGH-VALUES with READPREV, ENDBR, steps the key it read and WRITEs by it: the request has no key field and the program's message gives the new key, returned as it shows it); discovery writes it on every create, its evidence in the operation's); `stores[]` (below); `job` (an action only: the name of the `jobs[]` entry the operation submits, D4: its program's only store command is a WRITEQ TD to the internal reader; such an operation is `{kind: action, name: submit, job}` on its queue's resource); `merged` (read only, written at approval: `[{operation, program, why, model_ids, evidence}]`, the reads of the same resource by the same program with the same key and response merged into this one; their entries now run it. Reads by different programs never merge: each runs its own program, whose messages are its own); citations; `decided_by` |
| `stores[]` | the stores the operation's program and the units it reaches may touch (consumers must not infer read-only access or a transaction's scope from it: it is per program, not per exchange): `{store (*store*: as the command names it, a path's store included), access: read \| rewrite \| write \| delete, model_ids, evidence}`, one entry per store and access, drafted by discovery from the model (the file commands of the program and the units it LINKs or XCTLs to without a screen). The resource's own store is among them; a second store the operation rewrites (e.g. a customer record rewritten with the account) is listed here and is no resource of its own unless it is some program's own store. Every store listed has a table or is a path of one |
| `request[]` | the request body's fields: `name`; `field` (*model id* of the record field whose type and length it has, or null) |
| `conversation` | `exchanges[]` (at least one, in order) and `result` |
| `exchanges[]` | `aid` (the key pressed); `fields_from[]` `{map_field, from}` (what is typed into each map field); `state_from[]` `{field (model id: a COMMAREA field), from}` (what the program finds in its COMMAREA); `ends_when` (text: what ends the step); `confirms` (optional, `true`: the user confirms this exchange's outcome before what follows runs, e.g. an update the program answers "validated, press F5 to save" before its save key) with `confirm_message` `{id (a message of the operation, the program's own words), map_field (the map field the program shows it in)}`: the client shows that message in a confirm dialog before it sends the operation (one call runs every exchange); the backend runs the exchanges after it only when the program showed that message, else it answers 422 `not_confirmed` with the program's message (`result.message`) and nothing after it runs. Not on the last exchange. A typed confirmation (D2: the program writes only when an input holds the literal it tests, e.g. `Y` typed into a confirmation field, and asks for it otherwise) is the same: the exchange without it confirms (its message is the program's prompt), the writing exchange after it types the literal (`fields_from` `{map_field, from: "literal:<value>"}`); the field is no request field and no form field, so the client never sends another value |
| `result` | `fields[]` `{map_field, to}` (response fields read from the map; each `to` once); `rows` (list only, required there: `{list, columns[] {column, to}}`: the rows of the `screens.json` list `list` of a form offering this operation, each list column given a response field name `to`, each `to` once; the map fields of each row are the list column's `map_fields`); `message` (the map field carrying the message, or null); `info_message` (optional: the map field of the program's information line, e.g. "changes committed" or "details shown above", returned as `info_message`; null or absent: none); `next`: the *unit* the program transfers to, null, or, when it transfers by a condition, a list in order of `{when, unit, model_ids?, evidence}`: `when` `{field (*model id*: a COMMAREA or record field) \| claim (a claim name), values[]}` (the transfer when the field holds one of the values after the last exchange), or null (otherwise: the last item only); `state_to[]` `{field (model id: a COMMAREA field), to (name)}` (what is read back from the COMMAREA after the last exchange) |
| `paging` | the screen's paging, kept by the API (one page per call, the screen's page size and order, an opaque cursor): `page_size` (the rows of the list `result.rows.list`); `order[]` `{field (model id), direction: asc \| desc}` (the browse order); `cursor_keys[]` `{name, field (model id: the COMMAREA field the program pages from)}`; `next_from[]` and `previous_from[]` `{key (a cursor key), field (model id)}`: where, after the exchange, the key values of the next / previous page are read; `next_exchange` and `previous_exchange` (optional, an exchange or null): the exchange that gives the next / previous page when the program pages with its own keys (e.g. PF8 / PF7 with the cursor's values in its COMMAREA), its sources may take `cursor.<k>`; null or absent: the operation's own exchanges run with the cursor's values; `end_when` (optional, C5: `{field (*model id*: the COMMAREA field the program sets when its browse reaches the end of the store, e.g. an 88-level's field), values[] (the field's text meaning "no next page"; a byte X'00', LOW-VALUES, is written U+0000), model_ids, evidence}`): after an exchange the next cursor is null exactly when the field holds one of the values. Without it, a page shorter than `page_size` ends the list (slice 1's rule). A list whose first exchange takes typed filters keeps them in its cursor keys (the COMMAREA fields the program keeps them in), so its next and previous exchanges filter the same way. |
| `version` | the show-then-update concurrency check: `[{name, field (model id)}]`, the values the program keeps between its exchanges (read back after the read); the API returns them as a signed version token. A read has a `version` only when its program keeps values between its show and its update exchange (e.g. the record as shown, to compare before the rewrite); a program that keeps none has no version and no token (that is no defect and nothing refuses it) |
| `uses_version` | on an update: the opRef of the read of the same resource whose version token it sends back; its exchanges take `version.<v>` |
| `messages[]` | `id`; `text` (as the program writes it); `program` (*unit*); `field` (*model id* of the field the text is moved to, or null); `map_fields` (optional, drafted: the map fields that field reaches, where the program shows the text); `message_values` (optional, D3: `[{placeholder, cases[] {when {field (an input map field of the program's screens), test: filled \| equals, value? (equals only)}, literal, evidence}, model_ids, evidence}]`: for each `{NAME}` of the text the literal the program moves into NAME, chosen by the input the user typed: the first case whose `when` holds (`filled`: the input is not blank; `equals`: it holds `value`) gives the literal, as the program's EVALUATE TRUE takes its first true WHEN; the client shows the text so, e.g. in its confirm dialog. Drafted by discovery, below); `condition` (text: when the program sends it, or null until judged); `operations[]` (opRefs it can come back from) and `forms[]` (form names whose page shows it without an operation, e.g. a menu's "invalid option"): at least one of the two is non-empty; citations; `decided_by` |
| `left_out[]` | `program` (*unit*); `reason` (e.g. the `order.json` blocker reason); citations |
| `transactions[]` | the model's transactions (model.json `transactions`) whose program is a unit of the export: `transid`; `program` (*unit*: the program it starts); citations (`model_ids`: the transaction and the program; `evidence`: the RETURN TRANSID commands naming it, else the program's). The backend runs a conversation's next exchange, and reads where a program went, through them: a RETURN TRANSID names the program that runs next |
| `commareas[]` | optional: each program whose COMMAREA is several items laid end to end: `program` (*unit*); `parts[]` `{field (*field*: an item of the program), offset, length}` in byte order, at least two; citations (`model_ids`: the program and the items; `evidence`: the routines of the MOVEs and the RETURNs). Discovery writes one when the program reads its COMMAREA in pieces, `MOVE DFHCOMMAREA(start:length) TO <item>` (start and length integers or `LENGTH OF <name>` sums), and every RETURN COMMAREA names one item it builds from the same items at the same places (`MOVE <item> TO <returned>(start:length)`). The backend places the COMMAREA fields an operation names in these parts (their offset plus the field's in its item). A program not listed reads its COMMAREA into one item, which holds every field the operation names; a COMMAREA that is neither cannot be placed and the backend does not start (naming the operation and its fields) |
| `queues[]` | the TS and TD queues the region defines (model.json `definitions.queue`: TXSeries TSD / TDD, ...): `name`; `kind` `ts` or `td`; `dest_type` (a TD queue's destination type, e.g. `intrapartition`, `extrapartition`; null for TS); `recoverable` as the model states it (TSD `RecoverFlag`, TDD `RecoveryType`; null: not stated); citations (`model_ids`: `queue:<name>`). The backend rolls a queue back with an abended task only when it is recoverable: an unstated TS queue is not (IBM's default), an unstated TD queue follows its TDD default (not recoverable) |
| `jobs[]` | optional, D4: the jobs the screen programs submit (WRITEQ TD to a queue the model defines as extrapartition to the internal reader): `name` (the route `POST /<queue resource>/<name>`); `queue` (the TD queue); `template` `{model_ids, evidence}` (the program's storage holding the job's lines, its VALUE clauses, cited: the records the program writes at run time are the job, the backend hands them to the job runner); `procs[]` `{name, statements, evidence}` (the cataloged procedures the template's EXEC PROC= calls, nested ones too, in the order they are first called: their statements as the model's `definitions.proc` exports them, cited); `steps[]` `{name, run}` (each program step of the job, its procedures expanded, named by the job's step names joined by `.`: `run` is `program:<name>` (a program of the converted batch project's `PROGRAMS`), `utility:repro` (IDCAMS REPRO), `utility:sort` (DFSORT), or `refused:<reason>` (the job runner ends the job with a JCL error naming it)); `datasets[]` `{dsn, bind, evidence}` (the data sets the steps' DDs name, once each, symbols substituted, a relative generation bound by its base: `bind` `store:<store>` when the name is the `dataset` of that store's file definition and the store has a table or is a path of one (the job reads and writes that table), else `catalog` (the backend's data set catalog; one no step creates is loaded by the data loader before the job reads it, D8)); citations (`model_ids`: the program, `queue:<name>`, `proc:<name>` of each procedure) |
| `not_available[]` | the commands the translation cannot run in a program the documents use (an `order.json` blocker of an operation's program or of a unit it reaches, or of a form's program): `program` (*unit*); `commands[]`; `reason` (the blocker's); `operations[]` (opRefs that reach it) and `forms[]`; `options[]` (a menu's options that transfer to programs outside the model, drafted by discovery: `{option, label, program, evidence}`; the client shows them disabled with their label; `program` is developer metadata, never shown to users); citations. The command stands in the translation as a refusal at its place: a request that reaches it fails with that refusal's error. |

### Page variant (Java source)

An operation with `call` is of the page variant: it records the **service method** the web tier calls instead of a
conversation with a screen program.

| key | content |
|---|---|
| `call` | required, replaces `conversation`: `unit` (*unit*: the service class, or interface, whose routine is called); `routine` (*model id*: the routine actually called, as the web tier calls it); `interface` (optional, *model id*: the same routine declared by an interface `unit` implements, so the backend can type the injection by the contract; discovery never replaces one by the other); `session` (optional, `true`: `unit` is session-scoped or stateful, `@SessionScoped` / `@Stateful` in javax or jakarta: it keeps per-user state, which the REST server keeps through its HTTP session); `params[]` `{name (the routine's parameter name, as the model gives it), type (*type ref*), from (a value source, `state.<n>` included, and `server.<routine id>`: the REST layer gets the value itself by calling that routine, never from the client; discovery drafts it for a getter called on the session-scoped instance the operation runs on (`basket.submit(…, basket.getLines())`) and for a static value of a non-web class (`Config.getMode()`, a static routine with no argument; or `Config.mode`, a static field, read through its class's static getter by the bean convention: field `x` → static `getX()` (or `isX()`) with no parameter, used only when the class has it), only when the routine is in the model; an object of a model class the web class builds from the page's data (`new C(…)`, or a local it fills by constructing C) is `request.<name>`, a request object of that class; who the user is is never `request.`: a value read from the HTTP session or the container's user (a parameter or field the model types `HttpSession`, `Principal`, `SecurityContext`, `SessionContext` / `EJBContext`, or `getSession` / `getSessionMap` / `getRemoteUser` / `getUserPrincipal` on one typed `HttpServletRequest` / `ServletRequest` or a JSF `FacesContext` / `ExternalContext`) is null with its `param_*` question (no proposal: flagged), and a property chain of a web bean whose scope keeps it across requests (`@SessionScoped`, `@FlowScoped`, `@ConversationScoped`, `@ViewScoped`, Spring `@Scope("session")`; the calling bean's own, or one of a bean field it holds) that the page form running the call does not type is `state.<name>` (its `param_*` question proposing it) when the model shows who sets it: a routine of that bean that runs a service method returning the property's type and writes the property (that operation's `state_to`: `returns`, or the returned type's field the chain's next step names), or a page whose input field is bound to it (that field's `state_to`); else null with its `param_*` question (flagged). An argument that is a local variable is read as that local's `init` (the model's routine `locals`), one level: `q = req.getParameter("qty")` gives `request.qty` (one `getParameter("<name>")` on a request typed `HttpServletRequest` / `ServletRequest` is the request field `<name>`); a local initialised from another local, or assigned again (other than from this very call's result), has no source; any other argument (one the web class computes and states no single literal for, or a property no form running the call types) is null in a draft with a `param_<operation>_<name>` question with no proposal, flagged: secure by default, it may be who the user is)}` in the routine's order; `returns` `{type (*type ref*; for a collection, the element type), collection (true: the routine returns a collection of `type`)}` |
| `endpoint` | optional: `{method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `HEAD`, `OPTIONS`), path (starting with `/`)}`: the REST endpoint the called routine already serves (a JAX-RS resource method); the backend keeps it instead of generating one |
| `state_to[]` | `{name, from}`: the values the client keeps after the operation (read by later operations as `state.<name>`): `from` is `returns` (the returned value) or the *model id* of a field of the returned type. In v1 the state is client-held and sent with each request (no authentication: the server trusts it; a later version replaces it by a token claim) |
| `request[]` | as in the map variant: one per parameter whose `from` is `request.<name>`; `field` = the *model id* of the bean property the page binds it to, or null |
| `kind` | as in the map variant: `list` (returns a collection), `read` (one value), `create`, `update`, `delete`, `action` |
| `stores[]` | the entities the service method and the routines it calls read or write: `{store (*model id* of the entity class), access, citations}` |
| `program`, `conversation`, `paging` | absent: an operation with `call` has no program and no conversation (`call` and `conversation` are exclusive), and a list has no `paging` (it returns the whole collection, as the method does; paging is a later version). `endpoint` and `state_to` are page variant only |

A page-variant resource's `key` may stay null once approved: a resource grouped by a service class (no record of its own), or an entity with no single id field (its `key_*` question, flagged when no answer names a field). A parameter's `from` may stay null once approved only for an operation listed in `not_available` (Approval, below) or for the web container's parameter (a web API type, e.g. `@Context UriInfo`) of an operation keeping its `endpoint`.

`left_out[]` also holds the pages that are no form: `{page (*screen*: a page screen), reason, model_ids,
evidence}`; an entry names a `page` or a `program`, never both. `messages[]` keep their shape: `program` is the web
class whose action method shows the text.

## `entities.json` — the tables

| key | content |
|---|---|
| `entities[]` | `table`; `store` (*store*); `record` (*record*); `recoverable` (`true`, `false`, `null` = not known: treated as recoverable, from the model's per-file recoverability); `columns[]`; `primary_key[]` (column names, from the file key; null in a draft when the key is not known); `indexes[]` `{name, columns[], unique}` (alternate indexes); `paths[]` (optional, below); `decisions[]`; citations; `decided_by` |
| `paths[]` | the stores read through one of the table's indexes (alternate-index paths): `store` (*store*); `index` (the name of one of the table's `indexes[]`); `unique` (the index's: `true` when each key names one record; the design only says whether the key is unique: in which order a read through a non-unique path gets the records sharing a key is the data layer's, documented there); citations; `decided_by`. A path's store has no table and no resource of its own: the programs' commands on it read the table's rows in the order of the index |
| `columns[]` | `name`; `type` `{sql, length?, precision?, scale?}`; `nullable`; `field` (*field of the table's `record`*: the record ↔ row mapping); `role` (optional, below); citations |
| `decisions[]` | `field` (*model id*); `kind` `redefines` or `occurs`; `choice`; `why`; citations; `decided_by` (REDEFINES and OCCURS are never mapped silently) |

Column types (`type.sql`), with how each backend writes them (only types both databases have, no per-database SQL):

| `sql` | needs | MySQL 8 | Postgres 16 |
|---|---|---|---|
| `char` | `length` | `CHAR(n)` | `CHAR(n)` |
| `varchar` | `length` | `VARCHAR(n)` | `VARCHAR(n)` |
| `text` | | `TEXT` | `TEXT` |
| `bytes` | `length` (the most bytes) | `VARBINARY(n)` | `BYTEA` (the length is the application's limit) |
| `smallint`, `integer`, `bigint` | | same name | same name |
| `decimal` | `precision`, `scale` | `DECIMAL(p,s)` | `NUMERIC(p,s)` |
| `date`, `time`, `timestamp` | | `DATE`, `TIME`, `DATETIME(6)` | `DATE`, `TIME`, `TIMESTAMP` |
| `double` | | `DOUBLE` | `DOUBLE PRECISION` |
| `boolean` | | `BOOLEAN` | `BOOLEAN` |

`double` and `boolean` are written by the page variant only (Java `double`/`float`/`Double`/`Float` and
`boolean`/`Boolean` fields); a COBOL table never has them.

Column `role`:
- `password_hash`: the column stores the user record's password field (`auth.json` → `login.password`) as an
  Argon2id hash (the declared exception). The record codec gives the program a **placeholder** in that field: on
  sign-on the backend verifies the typed password against the hash and, only when it matches, puts the typed value
  in the field so the program's own comparison and messages run unchanged; otherwise the program sees a value that
  cannot match. An update form shows the password empty: empty keeps the current hash, a new value replaces it
  (hashed). Exactly one such column, in the login's user table, when there is a login; none otherwise.
- `sort_key`: a derived column holding the bytes of the key field (`field`) in the platform profile's collation,
  so that `ORDER BY` gives the browse order the original files had (used by the data layer; the column is not a
  record field of its own).

### Page variant (Java source)

The tables are the same: one per entity class, `store` and `record` the *model id* of the entity class, `columns[]`
from its persistent fields (`field` the field's *model id*), `primary_key` from its id. For a Java source the table
**describes** the existing schema (the database is not recreated from it). `decisions[]` gains the kind `relation`
(page variant only): a relation between entities (`@ManyToOne`, ...), `field` the relation field, `choice` the
column(s) and target it maps to, `why` the annotation.

## `screens.json` — the web forms

| key | content |
|---|---|
| `forms[]` | `name`; `title`; `kind`: `form`, `menu` (navigation only) or `login`; `first_failure_only` (optional: the form's programs, *units*, that check their inputs in one chain, e.g. EVALUATE TRUE, and show only the first failing check's message: for the program rules of those programs, `lines.unit`, the client shows the first failure only, in the rules' order; per program, so the programs of a merged form keep their own behaviour); `programs[]` (*units*); `screens[]` (*screens*: the BMS maps merged into this form; empty for a program with no screen); `resource` (resource name or null); `sections[]` `{name, title}`; `fields[]`; `lists[]`; `entries[]`; `keys[]`; `navigation[]`; `rules[]`; citations; `decided_by` |
| `fields[]` | `name`; `screen` (one of the form's screens); `map_field`; `label` (or null); `length`; `type`: `text`, `numeric`, `decimal`, `date`; `input` (false = protected, shown only); `row`, `col` (the 3270 position); `section` (or null); citations. The same `name` on two screens of a merged form is one web field. |
| `lists[]` | repeated rows shown as a table: `name`; `screen`; `rows` (the screen's page size); `columns[]` `{name, label, length, type, input, map_fields[] (one per row, in row order)}`; `actions[]` (optional, row actions); `filters[]` (optional, below); citations |
| `filters[]` | C4: the inputs typed on the list's screen that the list program filters its rows by (it compares each record it reads with the typed value): `field` (an input field of the form, outside the list); `query` (the request field of the list's operation the value fills: its `GET /<resource>` query parameter carries it as `x-request-field`, marked `x-filter`); `rules` (the ids of the form's `rules[]` that check the field: references, not copies, so a rule the review drops leaves no stale copy, approval takes its id off; empty when no rule with an id checks the field, e.g. only the map's length rule, which has none); `lines` `{unit, from, to}` (the comparison); citations; `decided_by`. Optional query parameters: an empty one filters nothing (as the program treats a blank filter). The client runs the referenced rules on the field before the list's operation. A typed value the program starts its browse from is no filter (e.g. a "start at" key): it stays a plain query parameter. Judged (the list program's answer) |
| `actions[]` | the values of a selection column the list program maps to a transfer (an `EVALUATE` / `IF` on the selection leading to an XCTL with the row's key in the COMMAREA): `column` (an input column of the list); `values[]` (the selection values leading to it, e.g. `U` and `u`); `label`; `form` and `entry` (the entry of that form the target program's first show runs, a read of the selected key); `key_from` (the list column whose row value is the key); `fill[]` (optional: `{column, field}`, other list columns whose row values the program passes along with the key, MOVEd into the COMMAREA inside the action's lines, each typed into `field`, an input field of `form`, before `entry` runs, e.g. the account number a card read also needs); `lines` `{unit, from, to}` (the list program's test and XCTL); citations; `decided_by`. The client shows each as a button on every row (the selection column turns into these buttons) opening `entry` with the row's key filled in, and runs it. Judged (the list program's answer); a value the program's `in` rule on the column accepts but no action maps is a `decisions.json` question, and so is an input column no action maps when no `in` rule of the program names its values |
| `entries[]` | what the form offers: `name`; `kind`: `list`, `add`, `edit`, `delete`, `view`, `action`; `operation` (opRef of an operation of the form's `resource`) |
| `keys[]` | `aid`; `screen` (optional: one of the form's screens, the screen of a merged form the key belongs to; null or absent: every screen); `label` (the button text); `does`: `submit`, `entry` (runs the entry named in `target`), `navigate` (to the form named in `target`), `back`, `exit`, `clear`, `page_next`, `page_previous`; `target` (required for `entry` and `navigate`, else null); `then` (optional, only on a key that runs an entry or submits: what the client does once that succeeds, `{does: back}` (back to the calling form) or `{does: navigate, target: <form>}`, e.g. a terminal key that saves and then returns to its caller; null or absent: it stays); citations |
| `navigation[]` | menu items: `label`; `option` (what the user typed on the terminal, or null); `to` (form name); `entry` (optional: the entry of `to` the item opens, e.g. the add entry of a merged form; null or absent: the form itself); citations |
| `rules[]` | data-entry validation, run in the browser: `field` (a field or list column of the form); `id` (optional: the rule's name, unique in the form, for a reference to it, e.g. a list filter's `rules`); `screen` (optional: the screen of a merged form whose field the rule checks; null or absent: the field on every screen where it is an input); `kind`; `params`; `message` (the original text, or null for a map rule with no message); `origin`: `map` (deterministic) or `program` (its edit logic, judged); `lines` (required for `origin: program`: `{unit, from, to}`, the program, one of the form's programs, and the first and last line of its check); `operations` (required for `origin: program`: the opRefs, run by `lines.unit` (or a read that merged `lines.unit`'s read), whose exchanges reach the paragraph of the check: the rule runs before those entries and keys only; empty: before every submit of the screen, e.g. a menu with no operation); citations; `decided_by`. The client applies each distinct (field, screen, kind, params, message) once. |

Rule `params` by `kind`: `required` `{}`; `numeric` `{size?}` (`size`: the positions a class test on the field as typed reads, written by place.py, below); `length` `{max, min?}`; `decimal` `{precision, scale,
signed?, format?, currency, decimal_point, notation}` (`signed`: a sign may be typed; `format`: `numval` or `numval-c` when the program tests the text with
FUNCTION TEST-NUMVAL / TEST-NUMVAL-C: spaces around, a leading or trailing sign, a decimal point, and for `numval-c` a
currency sign, comma separators, CR / DB; absent: digits with an optional decimal point, and a sign when signed;
`currency` the program's currency sign and `decimal_point` `.` or `,`: from its SPECIAL-NAMES `CURRENCY SIGN IS
'<sign>'` and `DECIMAL-POINT IS COMMA` (with a comma point, `.` separates the thousands), each one not stated being
the language's default, `$` and `.` (IBM Enterprise COBOL Language Reference, SPECIAL-NAMES paragraph); `notation`
`{from: special_names | default, why, evidence}` says where they come from, e.g. `{from: default, why: "no
SPECIAL-NAMES clause"}`: written by place.py from the program, never left implicit);
`date` `{format, parts?}` (`format` as the program's date check states it, e.g. `YYYYMMDD` for a call to a date
service; `parts`: the form fields typed apart whose values, in this order, make the date, the rule's field first); `in` `{values[]}`; `range` `{min?, max?}` (at least one: a check stating only one bound, e.g. Bean Validation `@Min` alone, states that one); `pattern` `{regex, example}` (the whole value must match it, S29: a test of the first characters is `^(19|20).*$`; only syntax JavaScript reads the same way, no `(?P...)`, lookbehind, atomic or possessive groups, inline flags; `example` a value the program's check accepts, no longer than the field, which the regex matches whole: validate.py refuses a regex that does not compile, uses other syntax, or misses its example, and an example longer than the field); `custom` `{description}`. Every
kind but `required` and `custom` also takes `allow_blank` (true: a blank value passes, the program checks only a
non-blank one, e.g. a selection column left empty).
A rule other than `custom` may have `when` (P14, written by place.py from the program's branches, below):
`[{field (an input field of the form, on the rule's screen), test: filled | blank | equals, value? (equals only)}]`,
the conditions on the form's other inputs under which the program runs the check, every one holding (`filled`: the
input is not blank; `blank`: spaces or nothing; `equals`: it holds `value`, trailing spaces aside), the shape of D3's
`when`, naming form fields: the client runs the rule only then. Absent: always.
A rule's message may hold `{NAME}`, a field the program puts in it (STRING ... FUNCTION TRIM(NAME) ...): the rule's
`message_values` `[{name, value, lines {unit, from, to}, model_ids, evidence}]` gives the literal the program MOVEs into
NAME on the path to the check (place.py checks the MOVE: in the check's paragraph before it, or before a PERFORM
reaching it, no other literal moved into NAME between), and the client shows the message with each `{NAME}` replaced.
A `{NAME}` no literal reaches (a value the program computes at run time) makes no client message: the rule's message is
null and a `message_<form>_<field>` question (kind `rule`) proposes that the program's message comes back as returned.
A date rule's `params.messages` `{day_31, february_30, february_29}` hold the program's own messages for the failures it
checks itself before calling a date service (with the same `message_values`).
A `custom` rule is always a question in `decisions.json` (its `path` is the rule's pointer, e.g.
`/forms/2/rules/3`), proposed "server only, message shown as returned" (`runs` in the proposal): a check the client
cannot express (a cross-field check, today's date) stays the program's, which runs unchanged and returns its own
message; the client does not run it. A check that reads a store or depends on stored data is never a rule (it stays on the server).

### Page variant (Java source)

A form with `layout: "page"` is a web page of the application:

| key | content |
|---|---|
| `layout` | `"page"`; absent (or `"map"`) is the map variant above |
| `admin` | optional, boolean: the form's operations only change configuration or rebuild data (a later version may restrict it; v1 shows it like any form) |
| `programs[]` | *units*: the web classes (beans, servlets) the page uses; empty for a page using none (a static menu) |
| `screens[]` | *screens*: the page screens merged into this form |
| `fields[]` | `name`; `screen`; `element` (the page element id); `binding` (*model id* of the bean property the element is bound to, or null); `label`; `type`; `input`; `section`; `length` (optional: only when a check states one); `state_to` (optional, an input field only: the client keeps what is typed here as `state.<state_to>`, a value the web tier keeps across pages, e.g. a flow-scoped bean's property typed on one page of a wizard and passed by a later page's command; in v1 client-held, the server trusts it; the client stores it when the field's form submits, before that form's entries run); citations. No `map_field`, `row`, `col` |
| `lists[]` | from page tables: `name`; `screen`; `columns[]` `{name, label, type, input, length?}` (no `map_fields`); no `rows` (the list shows every row its operation returns); `actions[]` (optional, row actions from a column's commands: `{column, label, form, entry, key_from, fill?, lines?, citations, decided_by}`, no `values`); `filters[]` as above; citations |
| `entries[]` | as above: one per operation the page's commands, form submits and shown values run (a shown value's getter or a used bean's `@PostConstruct` runs when the page is shown); in a draft only, `operation` is null for an entry judgment links (a form posting to a front controller, a call through an HTTP client) |
| `actions[]` | the page's buttons: `{label, entry (an entry of the form), then (optional: `{does: "navigate", target: <form>}`, the navigation the action gives once its entry succeeds; null or absent: the page stays), model_ids, evidence}` |
| `keys[]` | absent: a page has no terminal keys |
| `navigation[]` | from the page's links and the transfers between pages, shaped as above (`option` null) |
| `rules[]` | as above; `origin` is `page` (deterministic: the page's checks and Bean Validation on the bound property) or `program` (judged: a check in a bean's action method before it calls the service, with `lines`) — never `map` |

A form without `layout: "page"` refuses `element`, `binding`, `state_to`, `actions`, `admin` and rules of origin `page`; a page
form refuses `map_field`, `row`, `col`, `keys`, `rows`, `map_fields` and rules of origin `map`.

## `auth.json` — the login form, or none

| key | content |
|---|---|
| `login` | `null` when the application has no login form: then no page and no API call is authenticated, and `claims` and `access` are empty. Otherwise: `form` (the form of kind `login`); `operation` (opRef of the sign-on: its program is `program`, its resource's store is `user_store`); `program` (*unit*); `screen` (*screen*); `user_id_field`, `password_field` (field names of the login form); `user_store` (*store*); `user_record` (*record*); `user_key`, `password` (*fields of `user_record`*; the password is stored hashed, see `entities.json` column roles); `role` (*field of `user_record`*: the user type, or null); `roles[]` `{value (as stored), name}` with citations (empty when `role` is null); `compare_as` (how the program transforms the typed password before it compares it with the stored one: `transform` one of `as_is`, `upper`, `lower`, `trim_right`, `trim_left`, `trim`; `lines` `{unit (the login program), from, to}` the program's lines doing it (for a transform other than `as_is` they name its intrinsic function, e.g. `FUNCTION UPPER-CASE`); citations. The backend verifies the stored hash against the typed value so transformed, so the program's own comparison then matches. Judged (the login program's answer); null in a draft); citations; `decided_by` |
| `claims[]` | the JWT's named claims: `name`; `commarea_field` (a COMMAREA field the claim fills for every request); `from` (*model id*: where sign-on takes it); citations |
| `access[]` | per role: `role` (a role name); `forms[]` (form names); `operations[]` (opRefs); citations; `decided_by`. Empty when `role` is null: every signed-on user may use every page. |
| `session` | the web session id that stands for the CICS terminal id (per-terminal TS queues, `EIBTRMID`): `{scope, claim}`. With a login: `scope: "login"`, `claim` = the JWT claim holding a random id issued at sign-on (not one of `claims[]`). Without: `scope: "browser_tab"`, `claim: null`: the client makes a random id per browser tab and sends it with every call. The backend reads it as `session.id`. |

A form of kind `login` means `login` is set: every other page and API call needs the JWT it issues.

### Page variant (Java source)

`login` is `null` in v1 (no authentication: no login form is proposed; a page calling the application's own login
operation is an ordinary form); `session` is `{scope: "browser_tab", claim: null}`.

## `decisions.json` — questions and the approval

| key | content |
|---|---|
| `approved` | `false` until a person approves; `true` only with every question answered |
| `approved_hash` | required when `approved` is true (else null or absent): `{"resources.json", "entities.json", "screens.json", "auth.json", "openapi.yaml"}`, each the sha256 (lower-case hex) of that document's canonical JSON at approval (`openapi.yaml` read as data). The build skills refuse documents whose hash differs, the API document included: a regenerated openapi.yaml that differs needs a new approval. |
| `questions[]` | `id`; `kind`: `grouping`, `name`, `login`, `rule`, `condition`, `conversation`, `access`, `other`; `document` (one of the four other documents); `path` (JSON pointer into it: the entry the question is about, `""` for the whole document); `question`; `proposal` (the proposed answer, any JSON); `answer` (null while open); `final_path` (written at approval when the entry's pointer in the final documents differs from `path`, which stays the draft's; the validator checks it against the final documents); citations |

**Canonical JSON** (what the hash is taken over), the same in every language: the document's JSON value written
with object keys sorted by code point, no whitespace between tokens (`,` and `:` alone), strings as UTF-8 with only
`"`, `\` and control characters escaped (`\b \f \n \r \t`, else `\u00xx` lower case), `true` / `false` / `null`,
integers (and numbers with no fraction) as decimal integers, other numbers in their shortest round-trip form. The
documents hold no NaN or infinity. `validate.py` → `canonical_json` / `document_hash` is the reference.

## Drafts

Discovery writes `design/draft/{resources,entities,screens,auth}.json` and `design/decisions.json`.
`validate.py --draft --design design/draft` checks them: `conversation` and `paging` may be null (not judged yet), a
page form's entry `operation` may be null (judgment links it),
a resource's `key` and a table's `primary_key` may be null (not known: there is a question), `decisions.json` is
read from the folder or its parent, `approved` must be false, and the hashes are not checked; everything else is
checked as for the final documents.

## Discovery (`discover.py`): what the drafts hold

Deterministic, from the model export and the converted project's `handlers.py` / `screen_layouts.py` (read as
text). An entry a rule decides is `decided_by: discovery`; an entry drawn from a heuristic is
`discovery-proposal` and has a question; whatever it cannot decide is a question (`answer: null`). Proposals:
resource names (from the store: a `name` question each), forms (name, title, labels, keys: one `name` question per
form), messages (one `condition` question per program), operations whose rule holds only in part.

- **Programs.** Each screen program (a unit with a map screen), and each program with no screen that a
  transaction starts, that acts on files and that no screen program's request runs (its form has no screens: a page
  offering its operations). One missing from the converted project's `PROGRAMS` is `left_out` (`not in the
  converted project`); one with an `order.json` blocker and no operation is `left_out` with the blocker's reason.
- **Operations.** Per screen program, the file commands one request runs: its own, and those of the units it
  LINKs to (through program definitions) or XCTLs to when they have no screen, transitively; the operation's
  `program` is the screen program (the one the backend drives), the reached units are in its `model_ids`. Per
  store: a browse (STARTBR / READNEXT / READPREV) with a selection (repeated rows with an input column on the
  program's screen) → `list` (a browse without one → a proposed `list` and a question); WRITE → `create`; READ →
  `read` (an update or delete program's show step included); READ UPDATE then REWRITE → `update` (a REWRITE with
  no READ UPDATE → a proposed `update` and a question); DELETE → `delete`; the login program's keyed READ → the
  action `sign_on` (instead of its read). An allocated key (D1: the program MOVEs HIGH-VALUES into the key field,
  STARTBRs and READPREVs the store by it, ENDBRs (no READNEXT or RESETBR on the store), steps the key read by `ADD
  <n> TO` it or to a field it is moved to and back from, and WRITEs by it) is no browse: no `list` and no question
  about one; the create gets `key_from: allocated` with the browse, the MOVE, the ADD and the WRITE as evidence
  (every other create `key_from: request`). READ UPDATE then REWRITE of the own store together with a WRITE of
  another store in the same request → a proposed `action` (instead of `update`) with the question
  `kind_<resource>_<op>` (e.g. a payment that rewrites the account and records a transaction).
  Names are the kind, or `<kind>_<program>` when two programs of one resource give the same kind. `request` has
  one field per map input outside the repeated rows (its record field: the field the input is moved to, or the
  key when it reaches the key a command reads by; else null). `conversation` and `paging` are null. A typed confirmation (D2, `Program.typed_confirm`: a map input the program
  never MOVEs anywhere, only tests against literals, `EVALUATE <input> WHEN <literal>...` or `IF <input> = <literal>
  [OR <literal>]` or `WHEN <input> = <literal>` of an EVALUATE TRUE, where exactly one branch so tested leads to a
  write (WRITE, REWRITE, DELETE, or a job submitted, D4): either it PERFORMs a routine that writes, or SETs a
  condition an `IF <condition>` tests before PERFORMing one, and the same EVALUATE has a `WHEN SPACES` / `WHEN
  LOW-VALUES` branch that writes nothing; or it is a WHEN that does nothing (CONTINUE) while every other branch of
  its EVALUATE PERFORMs a routine that ends the task (it RETURNs or XCTLs, itself or through a PERFORM or GO TO
  outside its own branches, e.g. it sends the map and GO TOs the RETURN), its routine PERFORMs a writing routine
  after the EVALUATE, and some IF or WHEN tests the input blank (`<input> = SPACES [OR LOW-VALUES]`) in a branch that
  writes nothing: the program asks for it when it is left empty; an action-code field, one letter per action with no
  blank branch, is no confirmation) is no request field and no form field: the conversation types its literal (the
  first of that branch's), and the operations' evidence cites the test.
- **A program's own store.** When a screen program's request reaches several stores, WRITEs exactly one of them
  while it only READs the others and fills the written record from its map inputs (an input reaches a field of
  that record other than its key; e.g. a cross-reference looked up before an add), its own store is the one it
  writes; the others are reads of its operations' `stores[]`. When the rule below (a typed key) names another
  store, e.g. an inquiry reading a master record by the key typed and writing a history record, the typed key's store
  is drafted and the choice is the question `own_store_<program>` (`resources.json`, path `""`, proposal
  `{own_store: <the typed key's store>}`). Otherwise its own store is the one base
  store (not through an alternate-index path) some command reads, rewrites or deletes by a key a map input reaches
  (through MOVEs and the fields sharing its bytes by REDEFINES); its operations are on that store's resource, and the
  other stores (read through a path, or by a key taken from stored data, e.g. a customer read by the customer id of a
  cross-reference record) are only in the operations' `stores[]`. (C3 says a second store does not become a resource
  unless some program lists, creates or deletes it; the criterion here is narrower and checkable: a store becomes a
  resource when it is some program's own store as above, or when a program's request reaches several stores with no
  single own store; so a store only ever read or rewritten beside another program's own store gets a table, no
  resource.) No such store, or several: every store is a resource
  of the program, as before. A store that is no program's own store gets a table with no resource (its key, when no
  command names it inside the record, is a question `key_<table>` at `/entities/i/primary_key`).
- **Resources.** One per (store, record). The record is the effect's record in the model, else the area the
  command reads INTO / writes FROM (a WRITE / REWRITE FROM an area of the program's own storage, of the length of the
  one record type the unit's reads of that store name, writes that record: the table keeps the type's layout); a command naming none (DELETE, ENDBR) takes the record its unit's other
  commands on the store name. The key is the key field the commands name inside the record; else the record's
  field at offset 0 with the key's length, and a question; else null and a question.
- **Tables.** One per resource, and one per store a program reaches beside its own that is no resource's (above): one column per elementary field of the record (name from the field, `char(n)`
  for text, `decimal(p,s)` for zoned and packed numbers, `smallint`/`integer`/`bigint` for binary ones; in a record
  some program WRITEs, a text field that program never writes (not by name, not through a group holding it: a
  group MOVE or READ INTO the record, or a WRITE FROM another group, counts as writing every field) is proposed as
  `bytes` with a question (`bytes_<table>_<column>`, path `/entities/i/columns/j/type`, evidence: the field and the
  WRITE): the new record carries in it what the program's fresh storage holds, LOW-VALUES included, which only a
  bytes column keeps on every database; review decides); an
  OCCURS is one column with an `occurs` decision, a REDEFINES is not stored (a `redefines` decision), each with a
  question; the primary key is the key's column; `recoverable` from the model's file definition; the login
  password's column gets `role: password_hash`.
- **Alternate-index paths.** From the reads of every unit of the export (not only the programs kept): per record,
  the stores some command READs (READNEXT, READPREV) INTO it, each with the record field its key stands for (the
  RIDFLD when it is a field of the record; else the record's one elementary field, FILLER aside, of the key's length
  (KEYLENGTH, else the RIDFLD's length), said in the question; else none). Two or more stores of one record with
  different key fields are one table: the base is the store keyed by the record's first field (else the first by
  name, said in the question), each other store a `paths[]` entry over it, with an index on its key field's column
  (`<table>_<store>`); a key field with no column (inside an OCCURS or a REDEFINES) indexes nothing: that store
  stays a store of its own, with the question `path_<table>_<store>`. Its operations are the base resource's (their
  `model_ids` cite the path store; a request field reaching a path's key is that path's key field, never the base
  key, and one reaching keys of different fields is null with a question `request_<resource>_<op>_<field>`), and a base
  that no kept program reads takes the key the path rule found. The definitions state the path (`decided_by:
  discovery`, no question) when they give every such store one file (TXSeries FD: one `FileServer` and `BaseName`,
  a different `IndexName` each), every key is a field of the record and one is its first field; otherwise it is a
  proposal (`discovery-proposal`) with the question `path_<table>_<store>` (path `/entities/i/paths/j`, proposal
  `{store, over, index: {name, columns}}`, evidence: the reads through both stores and both definitions, whose
  attributes, e.g. a CSD `description` and `dataset`, the question quotes). The model states no uniqueness: `unique`
  is drafted `false` with the question `path_unique_<table>_<store>` (path `.../paths/j/unique`, proposal `{unique:
  false}`). Stores read into different records, and stores whose definitions name different files, are never a
  path; a table is drafted only for a resource, so a path appears only on a table some kept program uses.
- **Forms.** One per screen program, one per resource when its operations span several (with a `grouping`
  question about the programs acting on one resource; a program running an `action` on it, a sign-on or a payment,
  keeps its own form and is not in the question): the map's named fields (`label` = the nearest text left of the field on its row, `input` false for a
  protected field, unless a program of the map makes it typable at run time (per map: the field of that map's symbolic
  map, never one of the same name on another map of the program): it MOVEs an attribute constant whose
  byte leaves a 3270 field unprotected (the model's `platform` copybook values: an attribute character, bit X'40',
  with the protection bit X'20' clear, e.g. DFHBMFSE X'C1') into the field's attribute byte (`<name>A` of the
  symbolic map) and MOVEs its input (`<name>I`) somewhere, the MOVEs' routines cited; e.g. a selection column the
  map protects and the list program unprotects on the rows it fills; `type` numeric for NUM; the label without its trailing `:` and runs of spaces), the repeated rows as a list (a column on only some of the rows stays
  separate fields, with a question; a column's label is the text above its first row), `entries` from its
  operations, `title` from the first bright text in the top quarter of the form's maps (the first map showing one).
  A map name is never a label: when no map shows a title, the title proposed is what the form is (`Sign on` for
  the login form, `Menu` for a menu, else the resource's or the form's name in words), and the form's `name`
  question says it was proposed so; a navigation item a transfer adds is labelled with its target's title and
  follows that title when the judgment or the review changes it. `kind` is
  `login` for the login program, `menu` for a program with a menu table and no operation, else `form`.
- **Keys.** The keys the program tests (`keys` of the unit, HANDLE AID); ENTER is added when the program receives
  its map but tests other keys only. `label` from the map's key legend (`F3=Exit` → PF3, `PA1=…` → PA1; a label
  ends at the next `<key>=`), else the action word of what the key does (`Continue` for `submit`), which the form's
  `name` question names as proposed: a key's own name (PF7, CLEAR) is never a label, since the web form has buttons,
  no function keys (validate.py refuses a label naming a terminal key); `does` is `submit` (the key is sent to the
  program), proposed in the form's `name` question.
- **Navigation.** A menu table (an XCTL whose program is a field of an OCCURS table that REDEFINES a block of VALUE
  clauses) gives one item per option (`option`, `label`, the target's form); an option whose program has no form
  is a question, and the options whose program is not in the model are one `not_available` entry of the menu
  program (`commands: [XCTL]`, the options in `reason` and as `options[]`, the menu's form) with its question. A row may hold more
  than the number, label and program (e.g. a user type): the label is its longest other text. XCTL and RETURN
  TRANSID targets that have a form are items with `option` null.
- **Rules.** From the map, per input field and input list column: `length {max}`, `numeric {allow_blank: true}` for NUM (the attribute limits what is keyed and asks for nothing: a blank field passes), `required`
  for MUSTENTER / MUSTFILL (`origin: map`, `message` null). Protected fields are `input: false`, not rules.
- **Application name.** The question `application_name` (kind `name`, `resources.json`, path `""`) proposes the
  first folder name that is not a generic one (`src`, `model`, `app`, ...) from the model's source folder up, then
  the export's; its answer titles the API and the pages.
- **Source text.** The PROCEDURE DIVISION is read in the program's order: a copybook a COPY statement brings in is
  read at that place and its lines take the line of the COPY statement (the line the model gives its paragraphs).
- **Job submission (D4).** A screen program whose only store command is a WRITEQ TD naming a queue the model defines
  as extrapartition to the internal reader (`definitions.queue`: `dest_type: extrapartition` and a `ddname` that a
  JCL member of the model writes `SYSOUT=(class,INTRDR)`, JES's writer name for the internal reader; or any other
  extrapartition queue the program writes a job to, its template's first line a JOB statement: then the question
  `internal_reader_<queue>` (kind `other`, path `/jobs/i/queue`, proposed `{queue, internal_reader: true}`, the JOB
  line as evidence) asks whether the queue is the internal reader, since no DD name is the internal reader's by
  itself; an answer other than yes cannot be applied) submits a job: the action `submit`
  (`job`: its `jobs[]` entry, named from the program) on a resource `jobs` whose store is the queue (one per queue,
  `decided_by: discovery`, no name question: the route is `/jobs`), with the map inputs as its request (a typed
  confirmation aside) and no `stores[]`. Its `jobs[]` entry: the template is the record whose VALUE lines the
  WRITEQ's FROM area is moved from (an element of a table that REDEFINES the record holding them), laid out in
  records of the FROM area's length (what the program fills at run time blank) and read as JCL; the procedures its
  EXEC PROC= calls are looked up by member in `definitions.proc` and expanded (EXEC values over the PROC statement's
  defaults, the EXEC's own `&NAME`s taken in the caller's symbols, so values pass down nested procedures; one with no
  value there leaves the name it reaches without a value: a question, never a name made up; a DD `step.dd` after an
  EXEC PROC= overrides or adds that step's DD); each program step runs a program of
  `--batch-project`'s `PROGRAMS`, or `utility:sort` (PGM=SORT or ICEMAN), or `utility:repro` (PGM=IDCAMS whose
  instream SYSIN holds only REPRO; a SYSIN data set the model does not hold proposes REPRO with a question
  `job_<job>_step_<n>`), else it is `refused:<reason>` with that question (without `--batch-project` every program
  step is); the data sets as `jobs[]` says, a name a file definition gives whose store has no table, or a name with
  a symbol that has no value, being a question `job_<job>_dataset_<n>` (proposal `catalog`). JCL statements outside
  JOB, JCLLIB, EXEC, DD, `//` and `/*EOF` in the template are a question `job_<job>_template`, and so is a FROM area
  no VALUE record fills. A program that also acts on files is no submission: a question `submit_<program>`.
- **Messages.** The literals a program MOVEs (or STRINGs, fields written `{NAME}`, or SETs: `SET <condition> TO TRUE`
  moves the 88-level's literal value) into a field whose value reaches
  a protected map field that receives at least one such literal, and the VALUE literals moved there; a text needs
  a letter. `field` is the field the text is moved to; `condition` is null (judged later); attached to the
  program's operations, or to its forms when it has none. The reading does not follow the control flow, so the list
  is over-inclusive (a text the program sends by SEND TEXT can be among them) and every attachment is a proposal:
  each program's messages are one `condition` question (path: its first message) to prune, re-attach and give the
  conditions. D3: in a program with a typed confirmation, a message whose text holds `{NAME}` gets `message_values`
  when the program MOVEs literals into NAME (and nothing else), each MOVE standing in a branch of its own that tests
  one map input (`IF` / `WHEN <input> NOT = SPACES [AND LOW-VALUES]`: filled; `<input> = <literal>` or `WHEN
  <literal>` of an EVALUATE on the input: equals), all of them the WHENs of one EVALUATE or the IFs of one IF / ELSE
  IF chain under the same outer branches (so the first case that holds is the program's: separate IFs leave the last
  true one's literal and do not qualify); literals that are not so chosen are a question `message_values_<message>`
  (kind `other`, path `/messages/i`, proposal `{placeholder, literals, cases: null}`), never dropped silently. The
  program's judgment answer settles it by giving the message's `message_values` (answer.md), or leaves it for the
  review, whose answer gives `{placeholder, cases}` (approval checks each case: an input field of the program's
  screens, `filled` or `equals` with a `value`, a literal, evidence). Accepting the proposal leaves the message
  without values: it can then not be a confirming exchange's message (validation refuses it; the client could not
  show the program's words).
- **Login.** A screen program is a candidate when it READs a record with a key taken from one map input, compares a
  field of that record with another map input, XCTLs to another screen program, and moves into the COMMAREA of an
  XCTL the user id and a field of the record that no input fills (the type). One candidate → `auth.json.login`
  (user id / password fields, the user store and record, the password field, the type as `role`, `roles` from the
  type's condition names (88 levels), the claims `user_id` and `role` ↔ the COMMAREA fields, the session claim
  `session_id`, `compare_as` null: judged) and a `login` question that also says whether a transaction starts it and which screen programs
  transfer to it (is it the entry?); two or more → `login` null and a `login` question listing them; none → no
  login (`session.scope: browser_tab`), and when a program met the keyed-READ and comparison tests only (a near
  miss), a `login` question naming it with what it lacks.
- **Queues.** model.json `definitions.queue` of kind `ts` or `td`, sorted by name, recoverability as stated.
- **COMMAREA layout.** A program reading `DFHCOMMAREA(start:length)` into two or more items and returning one item
  built from them at the same places gets a `commareas[]` entry (above); any start or length it cannot read, or two
  sides that differ, gives none and the question `commarea_<program>` (kind `other`, `resources.json` path `""`,
  model ids the program and its pieces, evidence the MOVEs' routines and the RETURNs; proposed: leave it, the backend
  then does not start while an operation names its COMMAREA fields).
- **Transactions.** model.json `transactions` whose program is a unit of the export, sorted by transaction id;
  evidence: the RETURN TRANSID commands that name the transaction, else the program's.
- **Access.** Per role: the forms reachable (navigation) from the form of the program the login XCTLs to under
  that role's condition (`IF <condition>` / ELSE), the login form excepted, and their entries' operations; an
  `access` question.
- **Not available.** Every `order.json` blocker of a program an operation reaches or a form shows, with the
  operations and forms it affects, and a question (keep them or not).
- **Evidence.** A malformed evidence id in the export, or an entry with none, stops discovery (exit 1, `evidence:
  ...`): never dropped silently.
- **Converted project.** A screen program missing from `handlers.py` `PROGRAMS` is left out (above); a map field
  missing from `screen_layouts.py` `LAYOUTS`, and a store whose record codec (`RECORDS`) is missing or names
  other fields than the drafted record, are questions.

### Java source: the forms (the form pass)

`java_discover.JavaDiscovery.form_pass(docs)` drafts the forms of the page variant from the model and the drafts'
operations; judgment runs it again once the front-controller bundles are placed (it replaces what it drafted:
forms, the `left_out[]` page entries, the messages and its questions).

- **Templates and composite components.** A page other pages include (or use as a template) that no link, command,
  form target or navigation case reaches, and a JSF composite component (a page under `resources/<library>/`
  declaring its interface, used by the pages writing its tag), is no form: a `left_out[]` page entry says which
  pages use it, and its elements are part of each of them.
- **One form per other page**: fields from its inputs (a hidden input aside) and the bean properties it prints
  (`input` false), each bound to the property's model id (a dotted path followed); lists from its tables (a
  column's commands are row actions when their argument names a column, the row's key); entries per operation its
  commands, form submits and shown values run; buttons (`actions[]`) per command; navigation from its links, a
  command's literal outcome and the navigation cases. A form submit to a front controller, and a call through an
  HTTP client, is an entry with a null operation until judgment links it; a form target not served as written is
  an `endpoint_<page>_<n>` question (proposal: the endpoint without the deployment's context root, else null).
- **Merge.** Pages running the same operations (their own commands, forms and shown values) are one form named
  after the page with the most fields, with a `merge_<form>` question (`{pages, operations}`), unless one links to
  the other (pages navigating to one another are different pages).
- **Admin.** A form is `admin: true` with an `admin_<form>` question when its operations only rebuild data (they
  create or delete rows of every entity, as the model's store accesses state) or change data no other form's
  operation uses, or its commands set the application's configuration (a static routine of a non-web class
  writing a static field of its class), and none of its operations touches data the other forms use otherwise.
- **Menus and left-out pages.** A page reaching no operation with no input field, and a page with no bean of its
  own that only includes others, is a `menu` when it links to a form, else a `left_out[]` page entry with a
  `left_out_<page>` question. A menu has no fields and no lists: a page that shows values but reaches no operation
  stays a form (no entries, no buttons). A page whose only operations come from its template (or the pages it
  includes) is left out unless it has fields, lists or forms of its own (e.g. a session-expired page that only uses
  the site template).
- **Rules** (`origin: page`, one per field, screen, kind and parameters): the page's checks (`required`, `length`
  and `maxlength`: `length`, `longRange` / `doubleRange`: `range`, `regex`: `pattern`; `size` is a display width)
  and Bean Validation on the bound property (`@NotNull` required, `@Size` length, `@Size(min = 1)` required,
  `@Min` / `@Max` range, both on one property one rule, `@Pattern` pattern with its `message`); a pattern gets
  an example generated from its regex, and is no rule when none can be or when `validate.pattern_problems` refuses
  it (syntax JavaScript reads otherwise: the check stays on the server). A message that is a resource bundle key
  (`{x.y}`) is no client text: the rule's message is null, with a `message_<form>_<field>` question (kind `rule`,
  proposal: the program's message comes back as returned). The field's `length` is the smallest maximum stated.
- **Messages**: the texts an action method passes to the setter of a property a page prints (each literal as
  written, any other part `{name}`), with the operations the action method runs (else its forms), and a
  `messages_<class>` question (conditions are judged). `FacesMessage` and request attributes are not in the model's
  calls (library calls are not exported), so judgment adds them.
- **Names**: a `name_form_<form>` question per form (the page's file name).

## Judgment (`next.py`, `place.py`): what the answers change

One bundle per program (the order of the forms, then of the operations); its answer (`references/answer.md`) is
placed into the drafts, and `design/judgment/<program>.json` records it (discovery then refuses to overwrite the
drafts). An answer settles the bundle's judgment questions or leaves them for the review:

- **Settled** questions leave `decisions.json`; the entries they were about become `decided_by: judgment` (an
  operation when its answer is placed; a resource, a form when no judgment question about it is left and, for a
  form, every program of it is placed). A question **left for review** stays, with the judgment's reason appended
  to its text and, when the answer gives one, its new proposal; its entry stays `discovery-proposal`.
- **Names:** a resource, operation or form renamed by an answer is renamed everywhere it is referred to (opRefs,
  entries and their names, key and navigation targets, message attachments, `not_available`, `auth.json` login
  and access, question proposals' `operation(s)` / `form(s)`). A resource or form named by an earlier answer
  keeps its name.
- **Merge:** a grouping answered `merge: true` makes the forms of its programs one form (the first one's place,
  the answer's name and title): programs, screens, fields, lists, entries, keys, rules, sections are joined; each
  key and rule of a merged form's single screen gets that `screen`; menu items to a merged form open the entry it
  showed first (`entry`); items of the merged form to itself are dropped.
- **Operations:** every operation of the program gets its conversation (and paging, version, `uses_version`); a
  kind change (when asked) changes its form entries' kind; a non-list has no `paging`.
- **Keys:** a key the answer gives `does: null` is taken off the form (e.g. a key the program treats as another
  one: the web form offers that one only).
- **Messages:** each is kept (its condition, the program's operations or form it comes back from) or dropped.
- **Checks under other inputs (P14):** a program rule other than `custom` whose check stands under IF or WHEN
  branches that test other map inputs runs only when they hold, e.g. a date checked only when a report type is
  typed. place.py writes those conditions as the rule's `when` (discover's `Program.guard_conditions`): each
  enclosing IF branch's condition (an ELSE's negated), each enclosing WHEN of an EVALUATE TRUE with the WHENs before
  it negated (its first true WHEN runs), a WHEN of an EVALUATE on an input as that input equal to its literal, and
  the conditions of the PERFORMs that reach the check's paragraph (every PERFORM site must give the same ones). The
  check's own IF or WHEN is its test; the WHENs before it count negated too, except those that are other checks of
  the answer when the answer says `first_failure_only` (the chain orders them). Branches on the key or a flag are no
  input conditions. An input the program never receives blank through the API (an update of the login's user
  store typing the login's password field from its request: an empty one is passed as the store's placeholder)
  makes a `filled` condition on it always hold (left out) and a `blank` one never (the check never runs so: custom).
  Each condition names the form field the input is typed in. When the branches or PERFORM sites
  test other inputs in a way a `when` cannot state (OR over inputs, a comparison other than blank / filled / equal
  to a literal, an equality negated by an ELSE or a later WHEN, PERFORM sites under different conditions, an input
  that is no field of the form), the rule is refused, to be given as `custom` (its question proposes "server only,
  message shown as returned"): never a client rule that runs without its condition. An answer may leave `when` out;
  one it gives must be the one the program gives.
- **A numeric class test as typed:** a `numeric` rule whose check is `<input> [IS] NOT NUMERIC` on the map input of
  its field, which the paragraph has not overwritten before (with a value it made, e.g. by NUMVAL), gets
  `params.size` (the field's length, written by place.py): COBOL's class test reads every position, so a shorter
  value, held padded with spaces, is no number there, and the client refuses it too.
- **D3 values:** the answer's `messages[]` item may give `message_values` for a message whose `message_values_<id>`
  question the bundle asks; it settles that question (a dropped message's question is settled with it).
- **Typed confirmation:** an operation of a program with a typed confirmation (Discovery, D2) types it only with
  the literal the program tests (`literal:<value>`), on an exchange after one that `confirms`; an operation that
  writes (create, update, delete, action) has such an exchange; anything else is refused.
- **Rules:** a decimal rule gets the program's `currency`, `decimal_point` and `notation` (an answer that gives
  others is refused). A program rule is added to the program's form (`origin: program`, `lines`, the program's screen in a
  merged form, and `operations`: the program's operations whose exchanges reach the check's paragraph, i.e. for
  each exchange's key the paragraphs performed in the `WHEN DFH<key>` branch that tests it, and those they
  perform; a key the program tests no `WHEN DFH<key>` branch for, e.g. `IF EIBAID = ...`, is not derived: the
  answer gives the rule's `operations` or the rule is refused; a given scope must hold every derived operation and
  may add others only with evidence, since the reading can miss a path. That evidence is checked for membership
  only: its ids must be the program's, not that the cited lines reach the check; the review report shows every
  scope a judgment added, with its evidence, for the person approving. When the scope cannot be derived, an
  operation the answer gives as `{operation, evidence}` has its evidence checked the same way); a `custom` one gets a `rule` question. `first_failure_only` lists the programs whose answer says so
  (each program's answer sets its own entry). The rule's
  message must be moved inside its lines or right after them. A check that reads a store or depends on stored data is
  refused: its lines run a file command or perform a paragraph that runs one, or name a field of a record a file
  command reads or writes or a file command's response field, or the check reads a field the program filled before
  it from a record it read, or moved or set in a branch comparing with stored data (e.g. a "modified" flag set by
  comparing the typed values with the record: "before" is earlier in the same paragraph and not in another branch
  of an IF or EVALUATE, in a paragraph performed there, or before every PERFORM of the check's paragraph). Where the
  check stands does not decide (P18): a check of typed input the program makes after a file command (e.g. after it
  reads a cross-reference by the key typed) is a data-entry check, the client's. The client then may show that
  check's failure before a record error the program would have shown first (a key not found), as S20 accepts for
  the order of the program's own checks; the program's checks still run on the server. The reading follows the text
  order, not loops: a read later in a loop that comes back to the check is not seen.
- **Filters:** the list program's answer gives the typed inputs it filters its rows by (`filters`): placed as the
  list's `filters[]` (an input field of the program's screens outside its lists, a request field of its list
  operation, the comparison's lines and the program's evidence).
- **Row actions:** the list program's answer gives each selection value it maps to a transfer (`row_actions`, with
  `fill` for the other row values it passes along): placed as the list's `actions[]` (`form` and `entry`: the read entry of the target program's form, else its first entry;
  the names follow later renames like every entry reference). The evidence must cite an XCTL of the program to the
  target inside the action's lines. A value the program's `in` rule on the selection column accepts but no action
  maps becomes a question `row_action_<program>_<column>` (kind `other`, at the list: proposal `{values, action:
  null}`, no row action for those values). An input column no action maps, when no `in` rule of the program names
  the values it accepts, is the same question with `values: []`: what selecting a row does is not known.
- **Login:** the login program's answer gives `login.compare_as` (`{transform, lines {from, to}, evidence}`):
  how the program transforms the typed password before comparing it; its lines must be the program's and, for a
  transform other than `as_is`, name the transform's intrinsic function (`UPPER-CASE`, `LOWER-CASE`, `TRIM`). Placed
  as `auth.json` `login.compare_as` (`lines.unit` the program, `model_ids` the program); refused when missing from
  the login program's answer or given by another program's. Approval keeps it when the same program stays the login;
  another program chosen at review takes its own placed answer's, else the approval is refused (judge it first).
- **Questions** the answer adds point at the entry they are about; every question's path follows the entries it
  pointed at.

## The review report (`report.py`)

One self-contained HTML page (`<design>/report.html`, inline styles, no script or external resource), from the
drafts until approval and the final documents after. Per form: each screen's 3270 layout (the model's screen
document: literal texts and named fields at their row and column; each named field checked against the converted
project's `screen_layouts.py` `LAYOUTS`, read as data, and marked when missing), the proposed web form (fields,
sections, lists, keys), its entries and their operations, its navigation, every rule (field, screen, kind,
params, message, origin, the COBOL lines with their text, the operations it runs before) and the messages the page
shows. Per resource: each operation's request, conversation, result, paging, version and messages; its table.
Then the login, claims, access and session; programs left out and commands not available. Every question is shown
once, in the section of the entry it is about (its document and path; a whole-document question by its
`model_ids`; a section that is not rendered: "Other questions"), grouped per kind, with its proposal, its answer or `open`, its evidence (ev id, file, lines and the
source text: an id whose node names no lines takes the line of its test in its routine, else the routine's lines,
else the lines of the question's model ids; a statement named by its first line runs to its end; a range longer
than 40 lines shows its first lines and the lines the question or rule names, with the lines left out said, and a
cut that hides cited lines is flagged) and where it lands (`<document><path>` and the entry). The summary counts the questions per kind.

## Approval (`approve.py`)

A person answers every question in `decisions.json` and sets `approved: true`; `approve.py` then applies the
answers to the drafts and writes the final documents. It refuses (nothing written) while `approved` is false or a
question's `answer` is null, when an answer cannot be applied, when an entry is still `decided_by:
discovery-proposal` after the answers, and when the final documents do not validate.

An answer `true`, or equal to the proposal, accepts the proposal; any other answer overrides it. Each answer is
applied by what its question is about (its document and path):

| question | answer (other than the proposal) | applied |
|---|---|---|
| a resource's name (`/resources/i/name`) | a name | the resource and every opRef `<old>.<op>` are renamed (entries, rules, messages, `not_available`, login, access, `uses_version`, other questions' proposals); its forms' `resource` |
| a resource's key (`/resources/i/key`) | a field of the record | `key` and the table's `primary_key` (the column of that field) |
| an operation's kind (`.../operations/j/kind`) | an operation kind | the kind and its form entries' kind |
| a form (`name` kind, `/forms/i`) | `{name?, title?, labels?, keys?}` as the proposal | the form renamed everywhere (navigation, key targets, messages, `not_available`, login, access), its title, labels of fields and list columns, keys by `aid` (`{label, does, target}`) |
| a program's messages (`condition`, `/messages/i`) | `[{id, keep, condition?, operations?, forms?}]` | each message kept with its condition and attachments, or dropped |
| the login (`auth.json` `/login`) | `false` (or `{program: null}`, `"none"`); `{program: <unit>}` | none: `login` null, no claims and no access, `session` `browser_tab`, the login form becomes a `form`, no `password_hash` column. Another program: its login is drafted again from the model (discovery run with that program as the login, which needs `--project`) and placed on the documents: its form becomes `login`, its read of the user store the sign-on action, `auth.json` (login, claims, access mapped to the documents' forms, session) and the `password_hash` column follow; a program that is no login candidate is refused (re-run discovery). Accepting a near-miss proposal (`login: null`) gives no login; a proposal listing candidates is answered with `{program}` |
| the access (`auth.json` `/access`) | `[{role, forms}]` | per role its forms (login roles, existing forms) and the operations of their entries |
| a table decision (`/entities/i/decisions/j`) | the choice (text) | the decision's `choice` |
| a column's type (`/entities/i/columns/j/type`) | `{sql: char \| varchar \| text \| bytes, length}` | the column's type |
| a path's uniqueness (`/entities/i/paths/j/unique`) | `{unique: true \| false}` | the path's `unique` and its index's |
| a table's key (`/entities/i/primary_key`, a table with no resource) | a field of the record | the table's `primary_key` (the column of that field) |
| a rule (`/forms/i/rules/j`) | `false` or `{keep: false}`; `{keep: true, description?}` | the rule dropped; kept (a custom rule's description) |
| any question about a form whose answer is a key `{aid, screen?, label?, does, target?, then?}` | the key | the form's keys with that `aid` (on that screen); `does: null` removes them; `then` `"back"` or `{does, target}`; any other property is refused |
| a grouping (`grouping`) | `true` / `{merge: true, name?, title?}`; `false` / `{merge: false}` | merge: the forms of the question's programs (and of its proposal's `forms`) become one form (the first one's place, the answer's name and title): programs, screens, fields, lists, entries, keys and rules joined (a single-screen form's keys and rules get their `screen`), every reference to the merged forms follows, menu items to a merged-away form open its first entry, one navigation item per target. Apart: the forms stay as drafted; programs already one form are refused (keeping them apart is judged again with place.py) |
| a blocked command (`/not_available/i`) | `false` / `{keep: false}` | the forms and operations it lists are left out, with what refers to them (entries, keys, navigation, rules whose operations all go, messages left with no operation or form, access, other blocked commands' lists, resources left with no operation), and the operations only those forms offered; a screen program no operation or form uses any more is `left_out` (`left out at review: <reason>`); the entry stays with empty lists (and no `options`); row actions opening a form or entry left out go too. The login's sign-on or form is refused (answer the login first) |
| the application's name (`application_name`) | a text | the API's and the pages' title |
| a D3 question (`message_values_<message>`, `/messages/i`) | `{placeholder, cases[] {when {field, test, value?}, literal, evidence}}` | the message's `message_values` for that placeholder (each case checked as Discovery says) |
| a job step (`/jobs/i/steps/j/run`) or data set (`/jobs/i/datasets/k/bind`) | `program:<name>`, `utility:repro`, `utility:sort`, `refused:<reason>`; `catalog`, `store:<store>` | the step's `run`, the data set's `bind` (another shape is refused) |
| any other | only the proposal | the drafts as they are; another answer is refused with what to re-run (discover.py and the judgment, with the decision as input) |

### Page variant (Java source)

The questions of the page variant are applied by their id (the standing rules match ids too):

| question | answer (other than the proposal) | applied |
|---|---|---|
| a discovery grouping (`merge_<form>`, `{pages, operations}`) | `{merge: true, name?, title?}`; `false` | the pages are one form in the draft already: accepted, the form stays (renamed or retitled when the answer says so); apart is refused (judge the pages again) |
| a judgment grouping (`merge_<form>_<form>`, `{forms, pages, operations}`) | `{merge: true, name?, title?}`; `false` | merge: the named forms become one (the first one's place, the answer's name and title): web classes, pages, fields, lists, rules and navigation joined; one entry per operation (an entry of another form running the same operation becomes the kept one's, and the buttons and row actions naming it follow); `admin` when one was; every reference to a merged form follows (navigation, button targets, row actions, messages, `not_available`, the other questions' proposals). Forms are found by name when the answer is applied, so a judgment grouping overlapping a discovery one (a JSF page with a JSP page and its styled twin) gives one form per group, never two. Apart: the forms stay as drafted |
| `admin_<form>` (`/forms/i/admin`) | `false` | the form's `admin` (v1 shows it either way) |
| `left_out_<page>` (`/left_out/i`) | — | only the proposal: keeping the page as a form is refused (draft it again) |
| `param_<operation>_<name>` (`.../call/params/k/from`) | `request.<n>`, `state.<n>`, `server.<routine id>`, `literal:<value>` | the parameter's source; the operation's `request[]` follows (one field per `request.<n>` source) |
| `endpoint_*` | — | only the proposal (discovery and the judgment placed it) |
| `kind_*`, `name_*`, `key_*`, `relation_*` (a table decision), `rule_*`, `message_*`, `application_name` | as above | as above |

**Flagged questions with no proposal.** `close` accepts the proposal of every question no standing rule settled,
null included; approval never makes up the value a null proposal leaves open, and does not refuse such a run:
- `bean_*` (an EL root naming no class): nothing to apply; the page's elements stay without that binding.
- `param_*` with a null proposal: the source stays null and the operation is listed in `not_available`
  (`program` the called class, `commands` the called routine, `reason` naming the parameter and the question,
  `forms` the forms running it): it stays in the API, answering `501` with `x-not-available`, until the review
  gives the source. The web container's parameter (a web API type) of an operation keeping its own `endpoint` is
  no request value: its source stays null and the operation runs as the endpoint is served.
- `endpoint_*` with a null proposal: the entry it would have linked has no operation; once every answer is
  applied, each page entry still without an operation is dropped (with the buttons and row actions running it),
  and a `NOTE: <form>: <entries> dropped: ...` line names it and the questions left open for review.

At approval the page operations are neither merged nor renamed (one operation per service method, each keeping
its name and route: openapi.yaml, below). Page entries and
row actions are read from the page (`decided_by: discovery`); the forms, resources and operations are decided by
their `name_*`, `merge_*` and `kind_*` questions.

Every entry an answered question is about (the nearest object on its path that has `decided_by`; for a messages
question each of its messages, for the access or the login question the login and every role's access) becomes `decided_by: review`.
Answers are applied to the entries the questions point at in the drafts (resolved before any answer changes them).
Questions keep their answers and their draft `path`; `final_path` gives the entry's place in the final documents
when it moved (an entry removed: its nearest remaining parent), and `approved_hash` holds the hash of each final document
and of the API document written with them (canonical JSON, above; openapi.yaml as read back from its file). The final documents are `<design>/{resources,entities,screens,auth}.json`, beside
`decisions.json` and `openapi.yaml`. Approving the same decisions again writes the same files.

## `openapi.yaml` — the API document

Generated at approval (and by `openapi.py` from approved documents) as OpenAPI 3.1, language-neutral like the
documents. The API is resource-shaped; the backend and the client follow this mapping:

| operation | route |
|---|---|
| the login's sign-on | `POST /session` |
| `list` | `GET /<resource>` (request fields and `cursor` as query parameters) |
| `create` | `POST /<resource>` |
| `read` | `GET /<resource>/{key}` |
| `update` | `PUT /<resource>/{key}` |
| `delete` | `DELETE /<resource>/{key}` |
| `action` | `POST /<resource>/{key}/<action>` when a request field carries the key, else `POST /<resource>/<action>` |
| a submission (an action with `job`, D4) | `POST /<resource>/<job>` (the queue's resource, `jobs`), and once per such resource: `GET /<resource>` (the caller's submissions; every one without a login), `GET /<resource>/{id}` (the job: status `held`, `running`, `ended`, `jcl_error`, its steps' condition codes, the JCL error, its outputs), `GET /<resource>/{id}/output/{dd}` (a SYSOUT or output data set, `application/octet-stream`); another user's job id is 404 `not_found` (D5) |

`{key}` is the resource's key (its schema the key column's), filled from the request field whose record field is
the key (`x-request-field`). An operation's route depends on that operation only: one named as its kind (`list`,
`create`, `read`, `update`, `delete`) has the plain route above; any other takes its name as the last segment
(`GET /<resource>/{key}/<operation>`, `GET /<resource>/<operation>`; a concrete segment is matched before
`{key}`), so leaving one operation out never moves another. A read, update or delete whose request carries no key
field is routed as an action. Every operation has `operationId` `<resource>_<operation>`, `x-operation` (its
opRef), `x-kind`, `x-program`, `x-forms`, and a summary for developers (e.g. `List users`, `Read one of users`;
program names only in the `x-` keys). `info.title` is the application's name (the `application_name` question's
answer) followed by `API`.

At approval the operations get this shape (`approve.py`, after the answers):
1. Reads of one resource by the same program with the same key (a request field on the resource's key) and the
   same response (result fields, rows, message, version values) are one read: the first by operation name keeps
   its name and conversation (the backend runs it for all of them); each other is removed and recorded in its
   `merged` with its program and evidence, and every reference to it (entries, rules, messages, access,
   `uses_version`, blocked commands) names the kept read. Reads by different programs never merge (each runs its
   own program, whose messages are its own: the delete screen's read is the delete program's), nor do reads that
   differ (another key or response): they keep their named routes (`GET /<resource>/{key}/<operation>`).
2. Per resource and kind, when no operation is named the kind, the first in the order (program id, then operation
   name) is renamed to it (and every reference follows): that one has the plain route. approve.py prints a `NOTE`
   line for each such rename (it replaces the name the judgment or the review gave; the form entries keep theirs).

- **Inputs:** a read or delete takes only the key (and, as query parameters, any other request field its
  exchanges take a value from); a list's request fields are query parameters (a list filter's, `screens.json`
  `filters[]`, with `x-filter` `{form, list, field}` and a description: optional, the program filters); an
  update's body holds the request fields its exchanges take a value from (a field the program shows protected
  while it updates, e.g. a stored value it does not let the user change, comes back from the version instead). A create or update body is shaped by
  the stored record (`x-record`): each request field that fills a record field is the record column (`$ref` to
  `<resource>_record/properties/<column>`, `x-request-field` its request name, `x-map-length` the map field's
  length); others keep their request name as map text. Every value is a JSON string, in requests and responses:
  the programs check what is typed (no server-side data-entry validation), so a number is its text (leading zeros
  kept, an empty or wrong value reaches the program and its own message answers); a bytes value is the base64 of its
  bytes both ways (`contentEncoding: base64`). An update's key is in the path; an update with
  `uses_version` requires `version` (the token its read returned). There is no body when nothing goes in it.
  Password fields are `format: password`, `writeOnly`.
- **Response (200):** the result's response fields (`to`, the text of their map fields; for a list, a field the
  program fills from its paging keys, e.g. a page number moved from the COMMAREA page counter, is the screen's
  paging state, not the resource: it is left out and listed in `x-screen-state`), `message` (string or null)
  when the result names a message field, `info_message` (string or null) when it names an information line, `rows` (a list: one object per row, at most `page_size`), `next_cursor`
  and, when the program pages back, `previous_cursor` (null at the end / start), `version` (a read with a version:
  the signed token), and `next` for a conditional transfer (the form the program went to; `x-next-when` holds the
  conditions; an unconditional transfer is `x-next`). COMMAREA values read back (`state_to`) stay on the server
  (the adapter keeps them, e.g. as claims); they are never in a response. A length the map and the record do not
  give is left out (`x-length: unknown`), never made up.
- **Sign-on:** `security: []`; 200 is a successful sign-on only: `token` (the JWT) and `next` (the form the
  program transferred to), both required. A refused sign-on (the program stays on its screen) is `401` with the
  error model, `code` `sign_on_refused` and `message` the program's message.
- **Cursor:** the query parameter `cursor` (opaque, absent for the first page; it carries the direction).
- **Errors:** `components.schemas.Error` `{code, message, fields: {name: message}, abend}` (`code` and `message`
  required; `abend`, the abend code, with `code` `ABEND` only) for `400`, `401` and `403` (with a login), `409` (an
  update with a version token), `422` (a runtime refusal: `code` its kind, `RefusedValue`, `RefusedLookup`,
  `RefusedUnsupported`), `500` (`ABEND` or `internal_error`), `501` (an operation that reaches a command the
  translation refuses, listed in `x-not-available`) and `default`. Codes: `invalid_request` (400), `unauthenticated`
  and `sign_on_refused` (401), `forbidden` (403), `stale_version` (409), the refusal's kind and `not_confirmed` (422), `ABEND` and
  `internal_error` (500), `not_available` (501).
- **Security:** with a login, `securitySchemes.bearer` (`http`, `bearer`, `JWT`) applied to every operation but the
  sign-on, and `x-roles` (the access roles whose operations hold it). Without a login: no security scheme and no
  `security`; every operation takes the `X-Session-Id` header (the per-tab session id).
- **Messages:** `x-messages` `[{id, text, condition, field}]`, the messages attached to the operation.
- **Jobs:** a submission has `x-job` (its job) and its 200 response `job_id` (the id of the job the program
  submitted in that call, null when it submitted none); the job routes have `x-jobs` `{<job>: {queue, steps}}` and
  `components.schemas.Job`.
- **Key:** a create has `x-key-from` (its `key_from`): `allocated` when the program allocates the new record's key
  (the request carries none; the program's message gives it), `request` when a request field carries it.
- **Confirmation:** an operation with a confirming exchange has `x-confirm` `{message, text, map_field,
  message_values?}` (the message the client shows in its confirm dialog before it sends the operation, with the
  message's D3 values when it has some) and its 422 also stands for `not_confirmed`.
- **Stores:** `x-stores` `[{store, access}]`, the operation's `stores[]` (developer metadata).
- **Paging:** a list's `x-paging` `{page_size, order, end_when?}` (`end_when` `{field, values}`: the program's own
  end-of-list flag; `next_cursor` is null exactly when it holds one of the values).
- **Records:** `components.schemas.<resource>_record`, one per table, referenced by the bodies and the key: its
  columns with their types (`char` → string `maxLength`; `decimal` and the integers → string with `x-cobol-type`
  `{numeric: true, digits, scale, signed}`, the field's picture as the model gives it, for the client's own
  formatting and checks; `bytes` → string, `contentEncoding: base64`, `x-max-bytes`; dates), `x-field`, the
  `password_hash` column `writeOnly`, `x-primary-key`.

### Page variant (Java source)

An operation with `call` keeps its own name and route: `POST /<resource>/<operation>`, except a list
(`GET /<resource>`, whatever its name) and a read whose request carries the resource's key
(`GET /<resource>/{key}`). When a resource has several lists (or several keyed reads), each keeps its name as the
last segment (`GET /<resource>/<operation>`, `GET /<resource>/{key}/<operation>`), so routes stay unique and none is
chosen over the others. An operation keeping the application's own REST endpoint (`endpoint`) keeps its method and
path as served (e.g. `GET /items`, `DELETE /items/{id}`): each `{name}` of that path is a path parameter, filled by the operation's plain values in
order (`x-request-field`) when they are exactly as many as the path's variables; otherwise none is paired by position
(in `f(String q, long id)` serving `/{id}`, `q` must not fill `{id}`): each variable is a string, unbound, with
`x-unbound` saying why (the endpoint's annotation tells, for the review). What the client sends comes from the parameters: a `request.<n>` source is the value
`<n>` (`x-request-field`, `x-field` the bean property the page binds), a `state.<n>` source is the value `<n>` the
client kept from an earlier response (`x-state`; v1 has no authentication: the server trusts it); a `literal:`
or `server.<routine id>` source is the server's (`x-server-values` `[{param, from}]`), a null one is not sent; a
`request.<n>` of a model class is a JSON object of that class's schema. A `get` or `delete` takes them as query
parameters; another method as a JSON body object of them, except an existing endpoint taking one object, whose
body is that object's schema. Values are JSON values typed from the model, not texts: `int` → integer,
`decimal`/`float` → number, `bool` → boolean, `text`/`char` → string, `date`/`time`/`timestamp` → string with
their format.

- **Response:** from `call.returns`: `void` → `204` without content; a neutral kind → its JSON type; an entity
  class → `#/components/schemas/<resource>_record` (its columns); another class of the model → a schema named
  after the class (`x-class`) whose properties are its getters (Java bean convention: `get`/`is`, no parameter,
  not void; the superclasses' in the model too; `x-getter`), a class referring to itself by its own schema; a
  collection → an array of the element's schema; a type the model does not describe (a library class) → any
  value, named by `x-type` (never a `$ref` to nothing).
- **Records:** the tables describe the existing schema: integers → `integer`, `decimal` and `double` →
  `number`, `boolean`, `varchar`/`char` → string with `maxLength`, dates with their format.
- **Metadata:** `x-call` `{unit, routine, interface?}`, `x-session: true` (a session-scoped or stateful service:
  the client keeps the REST server's session cookie), `x-endpoint` (an existing endpoint), `x-state-to` (the
  values the client keeps from the response), `x-forms`, `x-messages`, `x-stores`, `x-not-available` with `501`.
  No `X-Session-Id` header (the client sends no session id of its own: an operation with `x-session` runs in the
  REST server's HTTP session, kept by its session cookie, which the client sends back) and no `cursor` (a list
  returns the whole collection). Errors: `400`, `500`, `default` (the error model above).

## Cross-checks (`validate.py`, after the schemas pass)

1. Every document's `model.index_id` is the model's.
2. Every `model_ids` and `evidence` entry resolves in the export; unit / screen / store / record keys hold an id of
   that kind; other model-id keys resolve; a resource's `key`, a column's `field` and the login's `user_key`,
   `password`, `role` are fields of their record.
3. Every screen program of the model (a unit with a map screen) is an operation's program, a form's program or a
   `left_out` entry.
4. Every operation is used by a form entry; every entry, message, access and login opRef names an operation; a
   form's entries are operations of its resource.
5. Every message is attached to at least one operation or form, each of which exists; every `not_available`
   entry names a unit and existing operations and forms, its `options` distinct and belonging to a form; every `transactions` entry names a unit, once, and is the
   model's (`model.json` `transactions` maps it to that program). Every `commareas` entry names a unit, once; its parts
   are items of that unit, in byte order and not overlapping.
6. Names are unique: resources, operations within a resource, request fields, cursor keys and version values within
   an operation, response fields (`result.fields`, and `rows.columns` apart), messages, forms, tables, columns
   within a table, roles, claims, questions.
7. Inside a form: field screens are the form's screens and their map fields exist; list columns have one map
   field per row, each a field of the list's screen; sections, rule fields, key targets (entry / form) and
   navigation targets (form, and entry of that form) resolve; key and rule `screen`s are the form's screens; a
   program rule's `lines` are in one of the form's programs, inside its lines (a unit whose lines the model does
   not give is reported), and its `operations` exist and are run by that program; a form's resource exists; a
   `custom` rule has a question; a list's row actions name an input column of the list, another column as
   `key_from`, distinct values per column, lines of one of the form's programs, and an entry of an existing form,
   and each `fill` another column of the list and an input field of that form; rule ids are unique in their form;
   a list's filters name an input field of the form (once each), rule ids of the form's rules on that field, a request field of the operation whose rows are the list, which its first
   exchange types into that field, and lines of one of the form's programs.
8. Conversations (and a list's `next_exchange` / `previous_exchange`): map fields belong to the program's screens;
   each conditional `next` names a unit, its `when` field resolves or its claim is a claim, only the last has no
   condition; `next` is a unit; every value source resolves
   (`request.*` in `request`, `cursor.*` in `paging.cursor_keys`, `version.*` in the version of `uses_version`,
   `claim.*` in `auth.json` claims); no `state_from` targets a claim's `commarea_field` (who the user is comes
   from the JWT only; the backend also puts the claims last); no result field of the login program is the login
   form's password field (a response never carries it).
9. Stores and confirmations: every `stores[]` store is a model store with a table or a path of one, each (store,
   access) once; a confirming exchange is not the last, its `confirm_message.id` is a message of the operation's
   program attached to the operation, its `map_field` a field of the program's screens and, when the message has
   `map_fields`, one of them, and every `{NAME}` of that message has a `message_values` entry; each `message_values`
   entry names a `{NAME}` of its message and its cases' fields are fields of the program's screens; a `result.info_message` is a field of the program's screens; every `{NAME}` of a
   rule's messages has a `message_values` entry, and each entry names one; a date rule's `parts` are
   fields of the form, the first the rule's field.
10. A create whose `key_from` is `allocated` has no request field on its resource's key.
    Lists: `rows.list` is a list of a form offering the operation, its columns exist, `paging.page_size` is the
   list's `rows`; `next_from` / `previous_from` keys are cursor keys; `end_when.field` resolves. `uses_version` names a read of the same
   resource that has a `version`.
11. Jobs (D4): a queue's resource names a queue of the model and every one of its operations a job; each `job`
    names a `jobs[]` entry submitted through that resource's queue, by one operation only, and every job is submitted
    by one; a job's queue and procedures are the model's; a data set bound to `store:<store>` binds a store with a
    table or a path of one.
    Tables: primary key and index columns exist; a path's `index` is one of its table's indexes, with the same
    `unique`; a path's store is a store of the model, has no table and is no resource's store, and is a path of one
    table only; every store an operation's `model_ids` cites is its resource's store or a path of that resource's
    table; every resource's store has a table (a queue's resource excepted); with a login, the user table
    (store = `login.user_store`) has exactly one `password_hash` column, holding `login.password`, and no other
    table has one.
12. Login: `compare_as.lines` are lines of the login program; at most one form of kind `login`; when there is one, `auth.json` has `login`, naming it, with fields of
    that form, one of its programs and screens; the sign-on operation runs `login.program` on `login.user_store`;
    claims fill COMMAREA fields; the session claim is not a `claims[]` name; access roles are login roles; access
    forms exist.
13. Decisions: each `path` exists in its document; `approved: true` with an unanswered question is refused;
    `approved_hash` matches every document and openapi.yaml, which must be there (not for drafts; a draft cannot
    be approved). Final documents hold no
    `decided_by: discovery-proposal`.
14. Page variant (Java source): the page and map variants do not mix in one design (every operation and form is
    of the variant of the first operation). An operation with `call`: `call.unit` is a unit; `call.routine` is a
    routine of the model and of `call.unit`, of no web class (the web tier as discovery tells it) unless the operation
    has `endpoint`, which must be an endpoint that routine serves (the model's `serves`); `call.interface` is a routine
    of the model; no two operations call the same service method (`call.interface`, else `call.routine`); every
    `params[].type` and `returns.type` is a model type id (or a type the model states as a `ref`), a neutral kind, or
    `void`; every `params[].from` resolves (`request.<f>` in `request[]`, `state.<n>` set by some operation's
    `state_to` or a page form input field's `state_to`; `server.<routine id>` a routine of the model of no web class; null in a draft, and once approved only for an operation listed in `not_available` or for a web API
    type's parameter of an operation with `endpoint`), and every request field is some parameter's source, and one bound to a bean property (`field`) is a field of a page form offering the operation when some form offers it (a value typed on another page is kept across pages: `state.`); a page field's `state_to` is on an input field; `state_to` names are
    unique in the operation and each `from` is `returns` or a field of the returned type; `stores[]` stores are
    units. A page resource's `store` and `record` are units and its `key` a field of the record, or null (no table
    is required: a resource grouped by service class has none, and no key). Every page form's `screens[]` are page screens, its
    field `binding`s resolve, its `actions[]` name an entry of the form and a `then` target a form; a page list's
    row actions name a column of the list (no input column, values or lines required). Every page screen of the
    model is in exactly one page form or in `left_out[]` as `page`, which must be a page screen. Not checked for the
    page variant: map fields, conversations, the form's resource holding its entries' operations (a page runs the
    operations of several resources), a program rule's operations being run by its lines' unit (a page operation
    runs no program), a page list's filters (no `rows` mapping tells which list an operation fills; discovery drafts
    none), and an operation being used by a form entry (discovery drafts one per service method the web
    tier reaches, from servlets and pages that are no form too, and an existing REST endpoint whatever page uses it).
