# The answer: what you write for one judgment bundle

A bundle (`next.py`) is one screen program: its source text (`source`), the evidence ids of its unit with the lines
each names (`evidence`), its screens' fields (`screens`), its COMMAREA fields (`commarea`), its draft entries
(`drafts`: the resources of its operations with those operations, its form, its messages, the login when it is
the login program, the JWT claims, its blocked commands), the questions the answer settles (`questions`, each with
`settles`) and those that stay for the person (`for_review`, shown for context). Judge from the bundle only.

Write one JSON object, starting from the bundle's `answer_template`, and give it to `place.py -i`. **References
use the names the bundle shows** (an opRef `users.read_x`, a form name, a message id, an entry name); `name` keys
give the new names. Every decision cites `evidence`: ev ids of the model (the bundle's `evidence` lists the
program's; a rule must cite those of its own program).

| key | when | content |
|---|---|---|
| `program` | always | the bundle's program |
| `resources[]` | a `resource_name` or `key` question | `{resource, name, key?, evidence}`: `name` the resource's name (from what the records are, e.g. `orders`), `key` (only when a `key` question asks) a field of the record |
| `operations[]` | always: every operation of the program, once | `{operation, name, kind?, job?, conversation, paging?, version?, uses_version?, evidence}` (below) |
| `merge` | a `merge` question | `{question, merge: true \| false, name, title, why, evidence}`: whether the programs of the grouping act on the same resource and become one form (`name`, `title` of the merged form) |
| `form` | a `form` question | `{name?, title?, labels?, keys?, first_failure_only?, evidence}` (`first_failure_only: true` when this program checks its inputs in one chain, e.g. EVALUATE TRUE, and shows only the first failure; it applies to this program's rules only, also on a merged form): the form's name and title (a form an earlier answer or this answer's merge named keeps that name and title: give the same or leave them out); `labels` `{field: text or null}` for fields and list columns of this program's screens; `keys` `{aid: {label, does, target}}` for this program's keys: `does` is `submit`, `entry` (target: an entry name of the form), `navigate` (target: a form name), `back`, `exit`, `clear`, `page_next`, `page_previous`, or `null` to take the key off the form (e.g. a key the program treats as another one, such as every PF key it maps to ENTER) |
| `messages[]` | a `messages` question: every message of the program, once | kept: `{id, keep: true, condition, operations, forms, evidence, message_values?}` (`message_values`, only when the bundle asks `message_values_<id>`: `[{placeholder, cases[] {when {field (an input map field of this program's screens), test: filled | equals, value? (equals only)}, literal, evidence}}]`, the literal the program moves into each {NAME}, the first case that holds giving it, as the program chooses it from what was typed; or leave the question for review): `condition` says when the program sends it; `operations` (opRefs of this program's operations) and `forms` (this program's form) it comes back from, at least one. Dropped: `{id, keep: false, why, evidence}` (e.g. sent by SEND TEXT, or only for a key the form does not offer) |
| `rules[]` | optional | the program's data-entry checks: `{field, id?, kind, params, message, lines: {from, to}, evidence}` (`id`: optional, the rule's name, unique in the form, for a list filter to refer to it); `field` a field or list column of this program's screens; `kind` and `params` as `documents.md` says (`required {}`, `length {max, min?}`, `numeric {}`, `decimal {precision, scale, signed?, format?}` (`signed` when a sign may be typed, `format` `numval` / `numval-c` when the program tests the text with FUNCTION TEST-NUMVAL / TEST-NUMVAL-C; place.py adds the program's `currency`, `decimal_point` and `notation` from its SPECIAL-NAMES), `date {format, parts?}` (a date check, also one by a called date service: `format` as the call states it, e.g. `YYYYMMDD`; `parts`, the fields typed apart that make the date, in order, `field` the first; cite the CALL in `evidence`), `in {values}` (e.g. an 88-level's values), `range {min, max}`, `pattern {regex, example}` (the regex is matched against the whole value: a test of the first characters is `^(19|20).*$`, not `^(19|20)`; in syntax JavaScript reads the same way, so no `(?P...)` groups, lookbehind, atomic or possessive groups or inline flags such as `(?i)`; `example` a value the program's check accepts, e.g. one its written cases type, no longer than the field: place.py refuses a regex that does not compile, uses such syntax, or does not match its example whole, and an example longer than the field), `custom {description}`: a check the client cannot express, e.g. across fields or against today's date (a check standing under branches that test other inputs, or in a paragraph PERFORMed under them, e.g. dates checked only when a report type is typed, is given as its own kind: place.py adds the rule's `when` from those branches, P14; only when no `when` can state them, e.g. an OR over two inputs or PERFORMs under different conditions, it is refused as any other kind than custom; for `numeric`, place.py adds `size` when the program's class test reads the field as typed), which place.py asks about with the proposal "server only, message shown as returned"); `message` the id of a kept message of the program (the text it moves when the check fails, moved inside `lines` or right after) or null; `lines` the check's first and last line in the program's file; `allow_blank: true` in `params` when the program checks only a non-blank value. When the message holds `{NAME}` (the program STRINGs a field into it, e.g. the name of the field being checked), give `message_values` `[{name, value, line, evidence}]`: the literal the program MOVEs into NAME at `line` on the path to the check (in the check's paragraph before it, or before the PERFORM that reaches it); a `{NAME}` no literal reaches is left out (place.py then asks whether the client shows no text of its own). A date rule may give `params.messages` `{day_31, february_30, february_29}`: ids of the program's own messages for those failures, moved inside the rule's lines. place.py adds the rule's `operations` (those whose exchanges reach the check's paragraph through the program's `WHEN DFH<key>` branches); only when it cannot (the program tests the key otherwise, e.g. `IF EIBAID = ...`), give `operations` yourself: the opRefs of this program's operations the check runs before, read from the source; a rule whose scope is derived neither way is refused. The derivation follows only the PERFORMs in each key's WHEN branch, so it can miss a path (PERFORM THRU, code shared before the EVALUATE): you may then add an operation as `{operation, evidence}` citing the lines that reach the check; a given scope may not leave out a derived operation. place.py checks such evidence for membership only (its ids are the program's), not that the cited lines reach the check, here and when you give the whole scope: the review report shows each scope you add, with its evidence, to the person approving |
| `row_actions[]` | when the bundle's template has it (a list of this program's screens with an input column) | the list's row actions: `{list, column, values, label, program, key_from, lines: {from, to}, evidence}`, one per transfer the program makes on a selection, e.g. `EVALUATE` on the selection field with `WHEN 'U' WHEN 'u'` moving a program name and doing an XCTL with the row's key in the COMMAREA: `column` the selection (an input column of `list`), `values` the selection values leading to that transfer, `label` the button text, `program` the unit it transfers to (place.py opens the read entry of that program's form, the one its first show runs), `key_from` the list column whose row value the program passes as the key, `fill` (optional) `[{column, field}]` the other list columns whose row values the program passes along with the key (MOVEs into the COMMAREA inside the lines) and the input field of the target's form each is typed into (e.g. an account number the target's read also needs), `lines` the test and the XCTL, `evidence` citing that XCTL. Messages of checks on the selection that a row button cannot fail (that at most one row is selected, that the value typed is one the program knows) are dropped, their `why` saying they are replaced by row actions, with the check's evidence. A value the program's `in` rule on the column accepts but no row action maps becomes a question for the review, and so does the column itself when no row action maps it and no `in` rule names its values; `[]` when the program maps no selection to a transfer |
| `filters[]` | when the bundle's template has it (a list operation with request fields) | the typed inputs the program filters its rows by: `{list, field, query, rules, lines: {from, to}, evidence}`: `field` an input field of this program's screens outside its lists, `query` the request field of the list operation it fills, `rules` the ids of the form's rules that check the field (give the answer's own rules an `id` to name them; `[]` when no rule checks it; an unknown id, or one of a rule on another field, is refused), `lines` where the program compares each record it reads with the value (e.g. `IF <record field> = <the typed value> ... ELSE <exclude the record>`). A typed value the program starts its browse from (a "start at" key) is no filter; `[]` when the program filters nothing |
| `questions[]` | optional | new questions for the review: `{id, kind, about, question, proposal, model_ids, evidence}`; `about` names one `{operation}`, `{resource}`, `{message}`, `{form}` of the program, or `{rule: <index in rules>}`; `kind` one of `grouping`, `name`, `login`, `rule`, `condition`, `conversation`, `access`, `other` |
| `login` | the login program only, and required there | `{compare_as: {transform, lines: {from, to}, evidence}}`: how the program transforms the typed password before it compares it with the stored one (`as_is`, `upper`, `lower`, `trim_right`, `trim_left`, `trim`), and the lines doing it (e.g. `MOVE FUNCTION UPPER-CASE(<the map's password field>I) TO <the field it compares>`: `upper`; for anything but `as_is` the lines name the function); the backend verifies the stored hash against the typed value so transformed |
| `review[]` | optional | `{question, why, proposal?}`: a bundle question you cannot decide from the source: it stays for the person, with your reason (and your proposal, when given). Leave out the part that would settle it |

## An operation

- `name`: its name in its resource (`list`, `create`, `read`, `update`, `delete`, or what the action does).
- `kind`: only when a `kind` question asks (e.g. a browse that returns no rows to the caller is an `action`).
- `job` (optional, a submission only: an operation the drafts show with `job`, D4): the job's name, the last segment
  of its route `POST /jobs/<name>` (e.g. what the page orders, `stock_listing`); the `jobs[]` entry follows.
  Its conversation is the program's (a typed confirmation as below); its messages say when the job was submitted.
- `conversation`: how one request runs the program. `exchanges[]` in order, each `{aid, fields_from[] {map_field,
  from}, state_from[] {field, from}, ends_when}`: the key pressed, what is typed into which map field, what the
  program must find in its COMMAREA (fields of the bundle's `commarea`; e.g. the "re-entered" flag so the program
  receives its map, written `literal:<value>`), and what ends the step; an exchange whose outcome the user confirms before the next one runs (e.g. changes + ENTER answered
  "validated, press F5", then F5 saves) adds `confirms: true` and `confirm_message {id, map_field}` (the program's
  message saying so, kept and attached to this operation, and the map field showing it). When the bundle has a
  `typed_confirm` (an input the program reads as a typed confirmation, e.g. Y typed into a confirmation field), a writing operation
  (create, update, delete, action) is two exchanges: the first without it, answered by the program's prompt
  (`confirms: true`, `confirm_message` that prompt), the second typing it (`{map_field, from: "literal:<value>"}`,
  the bundle's `literal`); the field is never typed from the request, and an operation that does not write leaves it
  out. Sources: `request.<f>` (a field of the
  operation's `request`), `cursor.<k>` (a cursor key of the paging), `version.<v>`, `claim.<n>` (a claim of
  `drafts.claims`), `session.id`, `literal:<text>`. The COMMAREA fields the claims fill are given by the backend;
  do not repeat them. `result {fields[] {map_field, to}, message (the map field of the message, or null), info_message (optional: the map field of the program's information line when its messages reach a second map field, e.g. an information line beside the error line; the drafts' messages give `map_fields`), next
  (the unit it transfers to, or null; when it transfers by a condition, a list in order of `{when: {field or
  claim, values}, unit, evidence}`, the last with `when: null` for otherwise), state_to[] {field, to}}`; a list adds `rows {list, columns[] {column,
  to}}` (a list of the form; the columns the response carries).
- `paging` (a list): `{page_size (the list's rows), order[] {field, direction}, cursor_keys[] {name, field},
  next_from[] / previous_from[] {key, field}, next_exchange?, previous_exchange?, end_when?}`: the program's own
  paging keys in its COMMAREA, and, when the program pages with other keys than the first page's (PF8 / PF7), the
  exchange that gives each page; the typed filters go in the cursor keys too (the COMMAREA fields the program keeps
  them in), so the next and previous exchanges type them again. `end_when {field, values, model_ids, evidence}`:
  the COMMAREA field the program sets when its browse reaches the end of the store and the values meaning so (e.g.
  an 88-level `VALUE LOW-VALUES`, written `"\u0000"`), citing the field and the paragraph setting it.
- `version` (a read): the values the program keeps between its show and its update exchange (null when it keeps
  none), e.g. the values fetched it compares again before its REWRITE, the conversation's state and the keys its save
  reads by; `uses_version` (an update): the opRef of that read, whose exchanges put each `version.<v>` back.

## What place.py refuses

Every problem is listed at once (`path: problem`; fix them all, then place again); the drafts are unchanged. It
refuses: a key outside this table; a program that is not asked about or already placed; a question neither
settled nor left for review, or both; a part whose question is not asked (a kind, a key, a form, messages); an
operation, message, field, key, entry or form the bundle does not have (unknown); an operation without its
conversation, a list without its paging, a version or paging on the wrong kind; a decision that cites no evidence,
or a rule citing another program's; a rule without lines inside its program; a renamed resource or form already
named; **a rule whose check reads a store or depends on stored data** (its lines run a file command, or name a
field of a record a file command reads or writes or a file command's response field, perform a paragraph that
runs a file command, or read a field the program filled from a record it read, or set by comparing with one, before
the check): such a check is business logic and stays on the server, so leave it out (the program still runs it).
A check of what was typed is a data-entry rule wherever it stands, also after a file command (P18: e.g. a program
that reads a cross-reference by the key typed and then checks the other inputs); give it, and the client shows its
message before the program's record errors (as S20). The check reads the
paragraphs in text order: a file command later in a loop that comes back to the check is not seen, so judge
loops yourself; a rule whose message is not moved in its lines or right after; a rule no operation's exchange
reaches; and anything that leaves the drafts invalid (`after placing, the drafts do not validate:
...`, e.g. a source naming no request field, a map field of another screen); a row action on a list or column that
is not an input column of this program's list, a key that is no other column, empty or repeated values, a target
that is no other program with a form entry, lines outside the program, or evidence citing no XCTL of the program to
that target inside its lines.

## Example (an add program, shortened)

```json
{
  "program": "prog:ADDPART",
  "operations": [{
    "operation": "parts.create", "name": "create",
    "conversation": {
      "exchanges": [{"aid": "ENTER",
                     "fields_from": [{"map_field": "PARTID", "from": "request.partid"},
                                     {"map_field": "PQTY", "from": "request.pqty"}],
                     "state_from": [{"field": "cpy:COMMAREA#CONTEXT", "from": "literal:1"}],
                     "ends_when": "the program writes the part and says so, or says why not"}],
      "result": {"fields": [], "message": "MSG", "next": null, "state_to": []}},
    "evidence": ["ev:a00000000044"]}],
  "form": {"labels": {"pqty": "Quantity"},
           "keys": {"ENTER": {"label": "Add", "does": "entry", "target": "create"},
                    "PF3": {"label": "Back", "does": "back", "target": null}},
           "evidence": ["ev:a00000000044"]},
  "messages": [
    {"id": "addpart_1", "keep": true, "condition": "the part id is empty", "operations": ["parts.create"],
     "forms": [], "evidence": ["ev:a00000000044"]},
    {"id": "addpart_2", "keep": true, "condition": "a part with that id exists (WRITE DUPREC)",
     "operations": ["parts.create"], "forms": [], "evidence": ["ev:a00000000044"]}],
  "rules": [{"field": "partid", "kind": "required", "params": {}, "message": "addpart_1",
             "lines": {"from": 40, "to": 42}, "evidence": ["ev:a00000000044"]}],
  "questions": [],
  "review": []
}
```

(`addpart_2` is no rule: the program knows it only after its WRITE.)

## The answer for a web class (Java source, page variant)

On a Java model (`next.py` prints `"variant": "page"`) a bundle is one **web class**, kept small because node 3
judges every bundle of an application in one conversation: its source (`source`, the export's parts `{lines, text}`,
documentation comments blanked line for line) and that of the web classes it hands requests to that have no bundle
of their own (`delegates`, e.g. a front controller's action class); the class's own ev ids (`evidence`); its routines (`routines`:
`{id, lines, evidence, calls, texts}`, `calls` the service routines the routine calls itself, each `[routine or
interface id, opRef, line, ev id]`, `texts` the calls passing a text `[line, ev id]`; a plain accessor calling
nothing is left out); the short utility routines it calls that read static fields of their class, with their text
and those fields' declarations (`helpers`, e.g. a table of the pages a constant names);
the page forms using it (`pages`: every one by reference — `form`, `owner`, `owned`, `screens`, `inputs`,
`entries` — and the owned ones with their `title`, `fields` `[name, element, label, input]`, `lists`, `actions`
and the page `elements` as the model states them); the other forms running what the class runs — operations it reaches or configuration routines it calls — by
name (`related_forms`: `{form, owner, screens, evidence, shared}`, and `related_routines` `[routine id, ev id]` of
their classes calling what is shared: a merge names them); the operations it reaches (`operations`: `{operation,
kind, call, params [[name, from]], returns, state_to?, endpoint?}`) with the field ids of each single object they
return (`returned_fields`, what a `state` is kept from) and its messages (`messages`); the questions its answer
must settle (`questions`), those it may settle (`optional`: `names` `{form}`, `params` `{operation, param,
proposal}`, `shows` `{page}`), the ids of the others about it (`for_review`), and `answer_template`
(`templates/java_answer.json`: the keys that apply, empty). A **front controller** (a servlet page forms post to,
`front_controller: true`) also shows the parameter values the forms posting to it send (`action_values`) and the
page forms whose target the page does not state (`candidates`: question, page, its draft form and the page form's
`element`; a form with no action posts to the URL its page was reached at). A class asked which REST endpoints it
calls sees the application's (`served_endpoints`: `[method path, opRef]`). Evidence: cite a routine's `evidence`
(or any ev id of the model naming the lines). Front controllers come first, then the other web classes in model
order.

**Ownership.** A page form's form-level answers (`names`, `merges`) belong to the web class whose action methods its
commands and forms call most (ties: the class bound by most of its fields, then the first in model order); every
other bundle sees the form read-only and answers only its own rules, messages, state and parameter sources there.

Write one JSON object from the template, starting with `_why` (the lines read, one clause per decision), and give it
to `place.py -i`. Every decision cites `evidence` (ev ids of the model). References use the names the bundle shows.

| key | when | content |
|---|---|---|
| `_why` | always | text: the source lines the answer reads |
| `program` | always | the bundle's web class |
| `actions[]` | front controller | `{value, calls[], evidence}`: for each value a form posting to it sends (`action_values`, as the page writes it, e.g. the hidden `action` input or the submit button's value), the service routines that branch calls (routine or interface ids among the bundle's `routines` calls, the routines it hands on to included, e.g. a login branch that then shows the home page); `[]` when the branch calls no service (its entry is then dropped) |
| `targets[]` | front controller | `{question, evidence}`: a candidate (`endpoint_<page>_<n>`) that posts to this controller (its page is shown after a request to it, e.g. by a forward) |
| `shows[]` | front controller | `{page, calls[], questions[], evidence}`: what the branch forwarding to a page read for it to show (request attributes the page prints): the page then runs those operations when shown; `questions` the `bean_<page>_<name>` questions this settles (a name the page reads that is such an attribute) |
| `endpoints[]` | an `endpoint_<class>_<routine>` question | `{routine, method, path, evidence}`: the endpoint each routine calling the application's REST API through an HTTP client reaches, as the application serves it (one item per endpoint a routine reaches); `{routine, method: null, path: null, why, evidence}` when it reaches none |
| `state[]` | optional | `{name, operation, from, evidence}`: a value the web tier keeps between requests (the HTTP session, a session-scoped bean), kept by the client from `operation`'s response: `from` is `returns` or the model id of a field of the type it returns; it becomes the operation's `state_to` |
| `params[]` | optional | `{operation, param, from, evidence}`: where a parameter of an operation the class reaches takes its value: `request.<name>`, `state.<name>` (a `state` of this or an earlier answer) or `literal:<value>`; settles its `param_*` question; `request[]` follows |
| `rules[]` | optional | `{form, field, kind, params, message, lines {unit, from, to}, operations, evidence}`: a check an action method makes before it calls the service (origin `program`): `form` a form using the class, `field` an input field of it, `kind` and `params` as `documents.md` says (`custom {description}` for a check across fields, which becomes a `rule_<form>_<field>` question), `message` the text the method shows when the check fails (it must occur in the method holding the lines) or null, `lines` the check (the class or one of its `delegates`), `operations` the entries it runs before |
| `messages[]` | a `messages_<class>` question; optional otherwise | `{text, lines {unit, from, to}, condition, operations[], forms[], evidence}`: every text the class's action methods show (a property a page prints, a FacesMessage, a request attribute), each once per place it is set: `text` as the source writes it, a value the method adds at run time written `{name}` (each literal part must occur in `lines`); `condition` when; `operations` / `forms` it comes back from (at least one). The list replaces the drafted messages of the class (and settles their question) |
| `names[]` | optional, owned forms | `{form, name, title, labels?, evidence}`: settles `name_form_<form>` |
| `merges[]` | optional | `{forms[], why, lines {unit, from, to}, evidence}`: forms of the same function the discovery could not see as one (e.g. two user interfaces running the same service calls); at least one of them owned; placed as a `merge_<form>_<form>…` question (proposal `{forms, pages, operations}`) |
| `review[]` | optional | `{question, why, proposal?}` as above |

**Placing.** place.py refuses, every problem at once: a key outside this table; an action value no form posting to
the controller sends; a call that is not a service routine of the model, that no operation runs, or that the class's
routines do not reach; a candidate, page or bean question that is not the bundle's; an endpoint the application does
not serve, or one no operation calls; a form-level key (`names`, a `merges` naming no form of its own) on a form
another class owns; a rule whose lines call a service (it reads stored data: it stays on the server), a message text
or rule message that does not occur in the cited lines; a `state.<name>` no operation keeps; anything that leaves the
drafts invalid. An answer giving links (`actions`, `targets`, `shows`, `endpoints`) runs the discovery's form pass
again with every link placed so far (forms merge, entries get their operations, the `merge_*`, `admin_*` and
`left_out_*` questions are asked again), then places again the names, rules, messages, merges and reviews of the
answers placed before it, each form found again by its pages.
