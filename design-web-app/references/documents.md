# The design documents (contract 0.1)

Five JSON documents in the output project's `design/` folder are the contract between `design-web-app` (which
writes them), `build-web-backend` (Python now, Java in P6) and `build-web-client` (React). They are
language-neutral: no Python, Java or TypeScript names or types appear in them. `schemas/*.schema.json`
(JSON Schema 2020-12) are the exact form; `scripts/validate.py` checks the schemas and everything listed under
"Cross-checks". A field a later version needs is added to the schema, this file and a validator test in the same
commit; a reader ignores nothing: every document refuses keys outside its schema.

## Conventions (every document)

- **Header:** `schema_version` (`"0.1"`), `document` (`"resources"`, `"entities"`, `"screens"`, `"auth"`,
  `"decisions"`), `model` `{index_id}`: the codemap index the documents were designed from (must be the model's
  `index_id`).
- **Citations:** every entry carries `model_ids` (one or more codemap model ids: `prog:...`, `cpy:...#FIELD`,
  `screen:MAPSET.MAP`, `file:...`) and `evidence` (one or more `ev:` + 12 hex ids; each names a file and lines
  through codemap's `evidence` tool). Both lists are non-empty and must resolve in the model export.
- **Model references:** a key documented as *unit*, *screen*, *store* or *type* holds a model id of that kind
  (`model.json` → `files.units` / `files.screens` / `files.types`; a store is a `store` id of a unit's store
  accesses). A key documented as *model id* holds any id of the export (fields included).
- **`decided_by`:** `discovery` (written by a script from the model), `judgment` (from a bundle answer),
  `review` (a person's answer in `decisions.json`).
- **Names** (resources, operations, forms, fields, sections, lists, entries, tables, columns, roles, claims,
  messages, questions): lower case letters, digits and `_`, starting with a letter. They become URL segments,
  JSON keys and identifiers in every target language unchanged.
- **Operation reference** (`opRef`): `<resource>.<operation>`, e.g. `orders.list`.
- **Terminal key** (`aid`): `ENTER`, `CLEAR`, `PF1`..`PF24`, `PA1`..`PA3`.
- **Map field:** a field `name` of a screen document of the model (`screens/*.json` → `fields[].name`).

## `resources.json` — what the application does to its stores

| key | content |
|---|---|
| `resources[]` | `name`; `store` (*store*); `record` (*type*: the record layout stored); `key` (*model id*: the key field); `operations[]`; citations; `decided_by` |
| `operations[]` | `name`; `kind`: `list`, `create`, `read`, `update`, `delete`, `action` (a named action, e.g. a sign-on or a payment); `program` (*unit*: the screen program that runs it); `conversation`; citations; `decided_by` |
| `conversation` | `exchanges[]` (at least one, in order) and `result` |
| `exchanges[]` | `aid` (the key the user presses); `fields_from[]` `{map_field, from}` (what is typed into each map field; `from` names the source, e.g. `request.<field>`, `cursor.<key>`, `version.<value>`); `state_from[]` `{field (model id: a COMMAREA field), from}` (what the program finds in its COMMAREA); `ends_when` (text: what ends the step) |
| `result` | `fields[]` `{map_field, to (name of the response field)}`; `message` (the map field carrying the message, or null); `next` (*unit* the program transfers to, or null) |
| `messages[]` | `id`; `text` (as the program writes it); `program` (*unit*); `field` (*model id* of the field the text is moved to, or null); `condition` (text: when the program sends it, or null until judged); `operations[]` (opRefs it can come back from); citations; `decided_by` |
| `left_out[]` | `program` (*unit*); `reason` (e.g. the `order.json` blocker reason); citations |

The map fields of a conversation are fields of the screens of the operation's program.

## `entities.json` — the tables

| key | content |
|---|---|
| `entities[]` | `table`; `store` (*store*); `record` (*type*); `recoverable` (`true`, `false`, `null` = not known: treated as recoverable, from the model's per-file recoverability); `columns[]`; `primary_key[]` (column names, from the file key); `indexes[]` `{name, columns[], unique}` (alternate indexes); `decisions[]`; citations; `decided_by` |
| `columns[]` | `name`; `type` `{sql, length?, precision?, scale?}`; `nullable`; `field` (*model id*: the record field it holds: the record ↔ row mapping); citations |
| `type.sql` | the types MySQL 8 and Postgres 16 share: `char`, `varchar`, `binary`, `varbinary` (with `length`), `decimal` (with `precision`, `scale`), `smallint`, `integer`, `bigint`, `date`, `time`, `timestamp`, `text` |
| `decisions[]` | `field` (*model id*); `kind` `redefines` or `occurs`; `choice`; `why`; citations; `decided_by` (REDEFINES and OCCURS are never mapped silently) |

## `screens.json` — the web forms

| key | content |
|---|---|
| `forms[]` | `name`; `title`; `kind`: `form`, `menu` (navigation only) or `login`; `programs[]` (*units*); `screens[]` (*screens*: the BMS maps merged into this form); `resource` (resource name or null); `sections[]` `{name, title}`; `fields[]`; `lists[]`; `entries[]`; `keys[]`; `navigation[]`; `rules[]`; citations; `decided_by` |
| `fields[]` | `name`; `screen` (one of the form's screens); `map_field`; `label` (or null); `length`; `type`: `text`, `numeric`, `decimal`, `date`; `input` (false = protected, shown only); `row`, `col` (the 3270 position); `section` (or null); citations |
| `lists[]` | repeated rows shown as a table: `name`; `screen`; `rows` (the screen's page size); `columns[]` `{name, label, length, type, input, map_fields[] (one per row, in row order)}`; citations |
| `entries[]` | what the form offers: `name`; `kind`: `list`, `add`, `edit`, `delete`, `view`, `action`; `operation` (opRef) |
| `keys[]` | `aid`; `label` (the button text); `does`: `submit`, `entry` (runs the entry named in `target`), `navigate` (to the form named in `target`), `back`, `exit`, `clear`, `page_next`, `page_previous`; `target` (required for `entry` and `navigate`, else null); citations |
| `navigation[]` | menu items: `label`; `option` (what the user typed on the terminal, or null); `to` (form name); citations |
| `rules[]` | data-entry validation, run in the browser: `field` (a field or list column of the form); `kind`; `params`; `message` (the original text, or null for a map rule with no message); `origin`: `map` (deterministic) or `program` (its edit logic, judged); citations (the COBOL lines); `decided_by` |

Rule `params` by `kind`: `required` `{}`; `numeric` `{}`; `length` `{max, min?}`; `decimal` `{precision, scale}`;
`date` `{format}`; `in` `{values[]}`; `range` `{min, max}`; `pattern` `{regex}`; `custom` `{description}`.
A check that reads a store or depends on stored data is never a rule (it stays on the server).

## `auth.json` — the login form, or none

| key | content |
|---|---|
| `login` | `null` when the application has no login form: then no page and no API call is authenticated, and `claims` and `access` are empty. Otherwise: `form` (the form of kind `login`); `operation` (opRef of the sign-on); `program` (*unit*); `screen` (*screen*); `user_id_field`, `password_field` (field names of the login form); `user_store` (*store*); `user_record` (*type*); `user_key`, `password` (*model ids*: the record's key and password fields; the password is stored hashed); `role` (*model id* of the user type field, or null); `roles[]` `{value (as stored), name}` with citations; citations; `decided_by` |
| `claims[]` | the JWT's named claims: `name`; `commarea_field` (*model id*: the COMMAREA field the claim fills for every request); `from` (*model id*: where sign-on takes it); citations |
| `access[]` | per role: `role` (a role name); `forms[]` (form names); `operations[]` (opRefs); citations; `decided_by` |

A form of kind `login` means `login` is set: every other page and API call needs the JWT it issues.

## `decisions.json` — questions and the approval

| key | content |
|---|---|
| `approved` | `false` until a person approves; `true` only with every question answered |
| `questions[]` | `id`; `kind`: `grouping`, `name`, `login`, `rule`, `condition`, `conversation`, `access`, `other`; `document` (one of the four other documents); `path` (JSON pointer into it: the entry the question is about, `""` for the whole document); `question`; `proposal` (the proposed answer, any JSON); `answer` (null while open); citations |

## Cross-checks (`validate.py`, after the schemas pass)

1. Every document's `model.index_id` is the model's.
2. Every `model_ids` and `evidence` entry resolves in the export; unit / screen / store / type keys hold an id of
   that kind; other model-id keys resolve.
3. Every screen program of the model (a unit with a map screen) is an operation's program, a form's program or a
   `left_out` entry.
4. Every operation is used by a form entry; every entry, message, access and login opRef names an operation.
5. Every message is attached to at least one operation.
6. Names are unique: resources, operations within a resource, messages, forms, tables, columns within a table,
   roles, claims, questions.
7. Inside a form: field screens are the form's screens and their map fields exist; list columns have one map
   field per row, each a field of the list's screen; sections, rule fields, key targets (entry / form) and
   navigation targets resolve; a form's resource exists.
8. Conversations: map fields belong to the program's screens; `next` is a unit.
9. Tables: primary key and index columns exist; every resource's store has a table.
10. Login: at most one form of kind `login`; when there is one, `auth.json` has `login`, naming it, with fields of
    that form, one of its programs and screens; access roles are login roles; access forms exist.
11. Decisions: each `path` exists in its document; `approved: true` with an unanswered question is refused.
