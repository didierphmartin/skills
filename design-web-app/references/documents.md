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
  accesses). A key documented as *model id* holds any id of the export (fields included); *field of R* means a
  field id inside the record type R (nested records and named types followed).
- **COMMAREA field:** a field inside a record that a command of some unit names in its `COMMAREA` option.
- **`decided_by`:** `discovery` (written by a script from the model), `judgment` (from a bundle answer),
  `review` (a person's answer in `decisions.json`).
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

## `resources.json` — what the application does to its stores

| key | content |
|---|---|
| `resources[]` | `name`; `store` (*store*); `record` (*type*: the record layout stored); `key` (*field of `record`*: the key field); `operations[]`; citations; `decided_by` |
| `operations[]` | `name`; `kind`: `list`, `create`, `read`, `update`, `delete`, `action` (a named action, e.g. a sign-on or a payment); `program` (*unit*: the screen program that runs it); `request[]`; `conversation`; `paging` (list only, required there); `version` (read only, optional); `uses_version` (update only, optional); citations; `decided_by` |
| `request[]` | the request body's fields: `name`; `field` (*model id* of the record field whose type and length it has, or null) |
| `conversation` | `exchanges[]` (at least one, in order) and `result` |
| `exchanges[]` | `aid` (the key pressed); `fields_from[]` `{map_field, from}` (what is typed into each map field); `state_from[]` `{field (model id: a COMMAREA field), from}` (what the program finds in its COMMAREA); `ends_when` (text: what ends the step) |
| `result` | `fields[]` `{map_field, to}` (response fields read from the map; each `to` once); `rows` (list only, required there: `{list, columns[] {column, to}}`: the rows of the `screens.json` list `list` of a form offering this operation, each list column given a response field name `to`, each `to` once; the map fields of each row are the list column's `map_fields`); `message` (the map field carrying the message, or null); `next` (*unit* the program transfers to, or null); `state_to[]` `{field (model id: a COMMAREA field), to (name)}` (what is read back from the COMMAREA after the last exchange) |
| `paging` | the screen's paging, kept by the API (one page per call, the screen's page size and order, an opaque cursor): `page_size` (the rows of the list `result.rows.list`); `order[]` `{field (model id), direction: asc \| desc}` (the browse order); `cursor_keys[]` `{name, field (model id: the COMMAREA field the program pages from)}`; `next_from[]` and `previous_from[]` `{key (a cursor key), field (model id)}`: where, after the exchange, the key values of the next / previous page are read. The cursor is null when the program reaches the end of the store. |
| `version` | the show-then-update concurrency check: `[{name, field (model id)}]`, the values the program keeps between its exchanges (read back after the read); the API returns them as a signed version token |
| `uses_version` | on an update: the opRef of the read of the same resource whose version token it sends back; its exchanges take `version.<v>` |
| `messages[]` | `id`; `text` (as the program writes it); `program` (*unit*); `field` (*model id* of the field the text is moved to, or null); `condition` (text: when the program sends it, or null until judged); `operations[]` (opRefs it can come back from) and `forms[]` (form names whose page shows it without an operation, e.g. a menu's "invalid option"): at least one of the two is non-empty; citations; `decided_by` |
| `left_out[]` | `program` (*unit*); `reason` (e.g. the `order.json` blocker reason); citations |

## `entities.json` — the tables

| key | content |
|---|---|
| `entities[]` | `table`; `store` (*store*); `record` (*type*); `recoverable` (`true`, `false`, `null` = not known: treated as recoverable, from the model's per-file recoverability); `columns[]`; `primary_key[]` (column names, from the file key); `indexes[]` `{name, columns[], unique}` (alternate indexes); `decisions[]`; citations; `decided_by` |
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

## `screens.json` — the web forms

| key | content |
|---|---|
| `forms[]` | `name`; `title`; `kind`: `form`, `menu` (navigation only) or `login`; `programs[]` (*units*); `screens[]` (*screens*: the BMS maps merged into this form); `resource` (resource name or null); `sections[]` `{name, title}`; `fields[]`; `lists[]`; `entries[]`; `keys[]`; `navigation[]`; `rules[]`; citations; `decided_by` |
| `fields[]` | `name`; `screen` (one of the form's screens); `map_field`; `label` (or null); `length`; `type`: `text`, `numeric`, `decimal`, `date`; `input` (false = protected, shown only); `row`, `col` (the 3270 position); `section` (or null); citations. The same `name` on two screens of a merged form is one web field. |
| `lists[]` | repeated rows shown as a table: `name`; `screen`; `rows` (the screen's page size); `columns[]` `{name, label, length, type, input, map_fields[] (one per row, in row order)}`; citations |
| `entries[]` | what the form offers: `name`; `kind`: `list`, `add`, `edit`, `delete`, `view`, `action`; `operation` (opRef of an operation of the form's `resource`) |
| `keys[]` | `aid`; `label` (the button text); `does`: `submit`, `entry` (runs the entry named in `target`), `navigate` (to the form named in `target`), `back`, `exit`, `clear`, `page_next`, `page_previous`; `target` (required for `entry` and `navigate`, else null); citations |
| `navigation[]` | menu items: `label`; `option` (what the user typed on the terminal, or null); `to` (form name); citations |
| `rules[]` | data-entry validation, run in the browser: `field` (a field or list column of the form); `kind`; `params`; `message` (the original text, or null for a map rule with no message); `origin`: `map` (deterministic) or `program` (its edit logic, judged); citations (the COBOL lines); `decided_by` |

Rule `params` by `kind`: `required` `{}`; `numeric` `{}`; `length` `{max, min?}`; `decimal` `{precision, scale}`;
`date` `{format}`; `in` `{values[]}`; `range` `{min, max}`; `pattern` `{regex}`; `custom` `{description}`.
A `custom` rule is always a question in `decisions.json` (its `path` is the rule's pointer, e.g.
`/forms/2/rules/3`). A check that reads a store or depends on stored data is never a rule (it stays on the server).

## `auth.json` — the login form, or none

| key | content |
|---|---|
| `login` | `null` when the application has no login form: then no page and no API call is authenticated, and `claims` and `access` are empty. Otherwise: `form` (the form of kind `login`); `operation` (opRef of the sign-on: its program is `program`, its resource's store is `user_store`); `program` (*unit*); `screen` (*screen*); `user_id_field`, `password_field` (field names of the login form); `user_store` (*store*); `user_record` (*type*); `user_key`, `password` (*fields of `user_record`*; the password is stored hashed, see `entities.json` column roles); `role` (*field of `user_record`*: the user type, or null); `roles[]` `{value (as stored), name}` with citations (empty when `role` is null); citations; `decided_by` |
| `claims[]` | the JWT's named claims: `name`; `commarea_field` (a COMMAREA field the claim fills for every request); `from` (*model id*: where sign-on takes it); citations |
| `access[]` | per role: `role` (a role name); `forms[]` (form names); `operations[]` (opRefs); citations; `decided_by`. Empty when `role` is null: every signed-on user may use every page. |
| `session` | the web session id that stands for the CICS terminal id (per-terminal TS queues, `EIBTRMID`): `{scope, claim}`. With a login: `scope: "login"`, `claim` = the JWT claim holding a random id issued at sign-on (not one of `claims[]`). Without: `scope: "browser_tab"`, `claim: null`: the client makes a random id per browser tab and sends it with every call. The backend reads it as `session.id`. |

A form of kind `login` means `login` is set: every other page and API call needs the JWT it issues.

## `decisions.json` — questions and the approval

| key | content |
|---|---|
| `approved` | `false` until a person approves; `true` only with every question answered |
| `approved_hash` | required when `approved` is true (else null or absent): `{"resources.json", "entities.json", "screens.json", "auth.json"}`, each the sha256 (lower-case hex) of that document's canonical JSON at approval. The build skills refuse documents whose hash differs. |
| `questions[]` | `id`; `kind`: `grouping`, `name`, `login`, `rule`, `condition`, `conversation`, `access`, `other`; `document` (one of the four other documents); `path` (JSON pointer into it: the entry the question is about, `""` for the whole document); `question`; `proposal` (the proposed answer, any JSON); `answer` (null while open); citations |

**Canonical JSON** (what the hash is taken over), the same in every language: the document's JSON value written
with object keys sorted by code point, no whitespace between tokens (`,` and `:` alone), strings as UTF-8 with only
`"`, `\` and control characters escaped (`\b \f \n \r \t`, else `\u00xx` lower case), `true` / `false` / `null`,
integers (and numbers with no fraction) as decimal integers, other numbers in their shortest round-trip form. The
documents hold no NaN or infinity. `validate.py` → `canonical_json` / `document_hash` is the reference.

## Drafts

Discovery writes `design/draft/{resources,entities,screens,auth}.json` and `design/decisions.json`.
`validate.py --draft --design design/draft` checks them: `conversation` and `paging` may be null (not judged yet),
`decisions.json` is read from the folder or its parent, `approved` must be false, and the hashes are not checked;
everything else is checked as for the final documents.

## Cross-checks (`validate.py`, after the schemas pass)

1. Every document's `model.index_id` is the model's.
2. Every `model_ids` and `evidence` entry resolves in the export; unit / screen / store / type keys hold an id of
   that kind; other model-id keys resolve; a resource's `key`, a column's `field` and the login's `user_key`,
   `password`, `role` are fields of their record.
3. Every screen program of the model (a unit with a map screen) is an operation's program, a form's program or a
   `left_out` entry.
4. Every operation is used by a form entry; every entry, message, access and login opRef names an operation; a
   form's entries are operations of its resource.
5. Every message is attached to at least one operation or form, each of which exists.
6. Names are unique: resources, operations within a resource, request fields, cursor keys and version values within
   an operation, response fields (`result.fields`, and `rows.columns` apart), messages, forms, tables, columns
   within a table, roles, claims, questions.
7. Inside a form: field screens are the form's screens and their map fields exist; list columns have one map
   field per row, each a field of the list's screen; sections, rule fields, key targets (entry / form) and
   navigation targets resolve; a form's resource exists; a `custom` rule has a question.
8. Conversations: map fields belong to the program's screens; `next` is a unit; every value source resolves
   (`request.*` in `request`, `cursor.*` in `paging.cursor_keys`, `version.*` in the version of `uses_version`,
   `claim.*` in `auth.json` claims).
9. Lists: `rows.list` is a list of a form offering the operation, its columns exist, `paging.page_size` is the
   list's `rows`; `next_from` / `previous_from` keys are cursor keys. `uses_version` names a read of the same
   resource that has a `version`.
10. Tables: primary key and index columns exist; every resource's store has a table; with a login, the user table
    (store = `login.user_store`) has exactly one `password_hash` column, holding `login.password`, and no other
    table has one.
11. Login: at most one form of kind `login`; when there is one, `auth.json` has `login`, naming it, with fields of
    that form, one of its programs and screens; the sign-on operation runs `login.program` on `login.user_store`;
    claims fill COMMAREA fields; the session claim is not a `claims[]` name; access roles are login roles; access
    forms exist.
12. Decisions: each `path` exists in its document; `approved: true` with an unanswered question is refused;
    `approved_hash` matches every document (not for drafts; a draft cannot be approved).
