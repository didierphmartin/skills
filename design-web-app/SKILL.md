---
name: design-web-app
description: "Design the client-server web application of a COBOL/CICS application from its codemap transformation model (an export folder with model.json, order.json, units/, types/, screens/): the resources and CRUD operations the screen programs perform, the web forms the terminal screens become, the validation rules, the login form (or none). Writes the language-neutral design documents (resources.json, entities.json, screens.json, auth.json, decisions.json) that build-web-backend and build-web-client read, and stops for approval. USE THIS when the user, or a workflow node, asks to turn a CICS/BMS application into a web application, a REST API plus web forms, or to design that application, and a codemap model of it exists. The scripts own everything deterministic; you give judgment one bundle at a time. Do NOT use for: converting the programs (convert-to-python, convert-to-java), generating the backend or the client (build-web-backend, build-web-client), building the model itself (codemap)."
license: MIT
dependencies: [jsonschema, PyYAML]
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/documents.md, references/answer.md
---

# design-web-app

## CRITICAL: rules (read first)

1. **Scripts first, never prose.** Every document is written or checked by a script. Never write a design
   document by hand, and never call a document valid until `validate.py` printed `VALID`.
2. **One bundle at a time.** Judgment (names, merging screens into one form, a message's condition, a program's
   data-entry rules, an operation's conversation) is given one bundle (one screen program and its stores) at a
   time, from that bundle only: never from other programs, the source folder or earlier answers.
3. **Nothing guessed.** An uncertain grouping, name, rule meaning, login-form identification or conversation is a
   question in `decisions.json` with the proposed answer and its evidence, never a silent choice. A check that reads
   a file or depends on stored data is business logic: it stays on the server and is never a client rule.
4. **Every entry cites the model.** Each entry carries `model_ids` and `evidence` that resolve in the model export;
   `validate.py` refuses one that does not.
5. **Generic.** Nothing in a script, prompt or answer depends on one application's program, file, field, map or
   message names: every name comes from the model.
6. **Approval before building.** The documents go to the build skills only once a person set `approved: true` in
   `decisions.json` with every question answered.
7. **Fix everything at once.** `validate.py` exit 1 lists every problem, one `path: problem` line each: fix all of
   them, then run it again.
8. **Reply in the language of the user's latest message.**

## Settings → script flags

| setting | flag | when missing |
|---|---|---|
| the model: a codemap export folder | `--model <dir>` | `NEED_SETTINGS`: ask once (chat) / stop and say so (workflow) |
| the converted project's package folder (convert-to-python output: `src/<package>/`, holding `handlers.py` and `screen_layouts.py`); not read for a Java model (the design comes from the model) | `--project <dir>` | `NEED_SETTINGS` (COBOL only) |
| the converted batch project's package folder (convert-to-python's batch output: `src/<package>/`, holding `batch.py` and its `PROGRAMS`), when a program submits jobs | `--batch-project <dir>` (discover.py) | every program step of a submitted job is drafted refused, with a question |
| the design folder (the output project's `design/`) | `--design <dir>` | `NEED_SETTINGS` |
| the folder holds discovery's drafts (`design/draft/`, before judgment and approval) | `--draft` | final documents |
| a judgment answer (the JSON you wrote for one bundle) | `-i <file>` (place.py) | `NEED_SETTINGS` |
| where the review report goes | `-o <file>` (report.py) | `<design>/report.html` |

## Procedure

Every call: `run_skill_script` with `dir_name: "design-web-app"`, the script, and `argv` as below.

1. **Discover.** `{"script": "scripts/discover.py", "argv": ["--model", "<dir>", "--project", "<dir>", "--design", "<dir>"]}`
   (add `"--batch-project", "<dir>"` when the application has a converted batch project)
   - Writes `<design>/draft/{resources,entities,screens,auth}.json` and `<design>/decisions.json` (every question
     with its proposal, `approved: false`), then checks the drafts as `validate.py --draft` does.
   - The first line is `SOURCE: cobol` or `SOURCE: java`: the source is read from the model (COBOL programs or
     Java classes; a model holding both exits 2 `model: mixed sources (cobol and java) are not supported`). For a
     Java model the bundles are web classes, the forms carry `layout: page` and the operations a `call` of the
     service method (`references/documents.md`, `references/answer.md`, the Java sections).
   - Exit 0: `DISCOVERED: <n> resources, <n> operations, <n> forms, login <program or none>, <n> questions` and
     `VALID: 5 documents (draft)`. Say what was found, then judge (step 2).
   - Exit 1: `decisions.json: already holds answers ...` or `judgment: ... answers are placed` (move them away,
     never delete a person's or a judgment's answers), `evidence: ...` (the export is malformed: say so), or the
     drafts' `path: problem` lines (a discovery defect: report them, do not edit the drafts by hand).
   - Exit 2 `model: ...` / `project: ...` / `batch-project: ...` / `NEED_SETTINGS: ...`: say which input and stop.
   - What it decides and how: `references/documents.md`, "Discovery".
2. **Judge, one bundle at a time.** Repeat until `next.py` says `ALL_DONE`:
   - `{"script": "scripts/next.py", "argv": ["--model", "<dir>", "--design", "<dir>"]}` prints the bundle of the
     next program (`"status": "BUNDLE"`): its source, evidence, screens, COMMAREA fields, its draft entries, the
     questions your answer settles (`questions`, each with `settles`) and those that stay for the person
     (`for_review`), and an `answer_template`. `"status": "ALL_DONE"`: every program is judged; say how many
     questions are open for the review.
   - Read `references/answer.md`, then write the answer from that bundle only, starting from its template: names,
     the merge of forms (when asked), each message's condition (keep or drop each), the program's data-entry
     rules with their lines, a list's row actions (the selection values it transfers on, when the template asks),
     every operation's conversation (and a list's paging), new questions. What the source
     does not tell you goes to `review` (or a new question) with your reason: never a guess. A check that reads a
     store or depends on stored data (e.g. "already exists", "not found", "nothing changed") is no rule.
   - `{"script": "scripts/place.py", "argv": ["--model", "<dir>", "--design", "<dir>", "-i", "/scratch/answer.json"]}`
     (`input_files` holds the answer). Exit 0 `PLACED <program>: ...` and `VALID: 5 documents (draft)`: next
     bundle. Exit 1: one `path: problem` line per problem (the drafts are unchanged): fix every one in the answer
     and place it again (rule 7); a rule refused because it `reads a store or depends on stored data` is left out.
     Exit 2 `design: ...` / `model: ...` / `answer: ...`: say which input and stop.
   - What placing changes (renames everywhere, the merge, settled and reviewed questions): `references/documents.md`,
     "Judgment".
3. **Validate.** `{"script": "scripts/validate.py", "argv": ["--design", "<dir>", "--model", "<dir>"]}`
   - Exit 0 `VALID: 5 documents` (`... (draft)` with `--draft`): the documents match their schemas and the
     model. Drafts may lack conversations and paging and cannot be approved; final documents must match the
     hashes recorded at approval (`decisions.json` → `approved_hash`).
   - Exit 1: one `path: problem` line per problem (path = document + JSON pointer); schema problems come first
     and, while there are any, the cross-checks do not run. Show the lines; fix them (rule 7).
   - Exit 2 `model: ...`: the model export cannot be read; say which file and stop.

4. **Report.** `{"script": "scripts/report.py", "argv": ["--model", "<dir>", "--project", "<dir>", "--design", "<dir>"]}`
   - Writes `<design>/report.html` (self-contained, no external resources): per form the 3270 layout of each
     screen, the proposed web form, its entries and operations, every validation rule with its COBOL lines and the
     operations it runs before, and every question grouped per kind, each with its proposal, answer, evidence
     (the COBOL lines) and where it lands. It reads the drafts until approval, the final documents after.
   - Exit 0 `REPORT: <file> (<n> forms, <n> questions, <n> open)`: give the person the report and say how many
     questions are open; they answer them in `decisions.json` (`answer`: `true` accepts the proposal, otherwise a
     value shaped like it, see `references/documents.md`, "Approval") and set `approved: true`. Never answer for
     them (rule 6). Exit 2 `model: ...` / `project: ...` / `design: ...`: say which input and stop.
   - In a workflow that runs unattended (wf 9's node 3), the node's prompt answers the questions instead of the
     person, one `scripts/decide.py answer` per question its standing rules settle, then `scripts/decide.py close`
     (the others keep their proposal and are flagged). The rule set follows the `SOURCE:` line: the COBOL set, or
     the Java set (`tests/fixtures/java/rules.json`, which the workflow's policy copies).
5. **Approve** (only after the person set `approved: true`).
   `{"script": "scripts/approve.py", "argv": ["--model", "<dir>", "--design", "<dir>", "--project", "<dir>"]}`
     (`--project` is read only when an answer chooses another program as the login form)
   - Exit 0 `APPROVED: ...`, `VALID: 5 documents`, `OPENAPI: <file> (<n> paths)`: the final documents
     (`<design>/{resources,entities,screens,auth}.json`), `decisions.json` with `approved_hash` (the four documents'
     and openapi.yaml's hashes), and `<design>/openapi.yaml` are written; the build skills can run. A `NOTE: ...`
     line says each operation the approval renamed to its kind (its plain route): show it to the person.
   - Exit 1: one `path: problem` line per problem, nothing written: `approved is false`, a question `is
     unanswered`, an answer approve.py `cannot apply` (it says which shape it takes), an entry still `decided_by
     discovery-proposal`, or the final documents' validator lines. Show them to the person; they fix
     `decisions.json` (rule 7). Never edit the documents by hand.
   - An answer approve.py cannot apply says to re-run discover.py (and the judgment) with the decision as input: say
     so to the person; never edit the drafts by hand.
   - Exit 2 `model: ...` / `design: ...` / `NEED_SETTINGS: --project`: say which input and stop.
   - `{"script": "scripts/openapi.py", "argv": ["--model", "<dir>", "--design", "<dir>"]}` writes
     `openapi.yaml` again from the approved documents (exit 1 when they do not validate or their hash changed, or
     when what it would write is not the approved API document: openapi.yaml's hash is in `approved_hash`, so a
     different one needs a new approval).

## The documents

`references/documents.md` is the contract (read it before answering a bundle); `schemas/*.schema.json` are its
JSON Schema 2020-12 form. In short: `resources.json` (resources, operations and their conversations, messages,
programs left out), `entities.json` (tables), `screens.json` (web forms: fields, lists, entries, keys,
navigation, validation rules), `auth.json` (the login form or none, JWT claims ↔ COMMAREA fields, role access),
`decisions.json` (questions with proposals and answers, and the approval); `openapi.yaml` is generated from
them at approval.
