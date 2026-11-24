---
name: design-web-app
description: "Design the client-server web application of a COBOL/CICS application from its codemap transformation model (an export folder with model.json, order.json, units/, types/, screens/): which resources and CRUD operations the screen programs perform, which web forms the terminal screens become, the data-entry validation rules, the login form (or none). Writes the language-neutral design documents (resources.json, entities.json, screens.json, auth.json, decisions.json) that build-web-backend and build-web-client read, and stops for a person's approval. USE THIS when the user, or a workflow node, asks to turn a CICS/BMS application into a web application, a REST API plus web forms, or to design that application, and a codemap model of it exists. The scripts own everything deterministic; you are asked for judgment one bundle at a time. Do NOT use for: converting the programs to another language (convert-to-python, convert-to-java), generating the backend or the client (build-web-backend, build-web-client), building the model itself (codemap)."
license: MIT
requires-skills: []
dependencies: [jsonschema]
uses-mcp: false
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/documents.md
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
| the converted project's package folder (convert-to-python output: `src/<package>/`, holding `handlers.py` and `screen_layouts.py`) | `--project <dir>` | `NEED_SETTINGS` |
| the design folder (the output project's `design/`) | `--design <dir>` | `NEED_SETTINGS` |
| the folder holds discovery's drafts (`design/draft/`, before judgment and approval) | `--draft` | final documents |

## Procedure

Every call: `run_skill_script` with `dir_name: "design-web-app"`, the script, and `argv` as below.

1. **Discover.** `{"script": "scripts/discover.py", "argv": ["--model", "<dir>", "--project", "<dir>", "--design", "<dir>"]}`
   - Writes `<design>/draft/{resources,entities,screens,auth}.json` and `<design>/decisions.json` (every question
     with its proposal, `approved: false`), then checks the drafts as `validate.py --draft` does.
   - Exit 0: `DISCOVERED: <n> resources, <n> operations, <n> forms, login <program or none>, <n> questions` and
     `VALID: 5 documents (draft)`. Say what was found, and that the questions wait for the judgment bundles and
     the review (the next versions of this skill).
   - Exit 1: `decisions.json: already holds answers ...` (move it away, never delete a person's answers), `evidence: ...` (the export is malformed: say so), or the
     drafts' `path: problem` lines (a discovery defect: report them, do not edit the drafts by hand).
   - Exit 2 `model: ...` / `project: ...` / `NEED_SETTINGS: ...`: say which input and stop.
   - What it decides and how: `references/documents.md`, "Discovery".
2. **Validate.** `{"script": "scripts/validate.py", "argv": ["--design", "<dir>", "--model", "<dir>"]}`
   - Exit 0 `VALID: 5 documents` (`... (draft)` with `--draft`): the documents match their schemas and the
     model. Drafts may lack conversations and paging and cannot be approved; final documents must match the
     hashes recorded at approval (`decisions.json` → `approved_hash`).
   - Exit 1: one `path: problem` line per problem (path = document + JSON pointer); schema problems come first
     and, while there are any, the cross-checks do not run. Show the lines; fix them (rule 7).
   - Exit 2 `model: ...`: the model export cannot be read; say which file and stop.

This version holds the documents' contract, their validator and discovery. The judgment bundles, the review
report and the approval are added by the next versions of this skill; until they are, say so instead of writing
documents by other means (rule 1).

## The documents

`references/documents.md` is the contract (read it before answering a bundle); `schemas/*.schema.json` are its
JSON Schema 2020-12 form. In short: `resources.json` (resources, operations and their conversations, messages,
programs left out), `entities.json` (tables), `screens.json` (web forms: fields, lists, entries, keys,
navigation, validation rules), `auth.json` (the login form or none, JWT claims ↔ COMMAREA fields, role access),
`decisions.json` (questions with proposals and answers, and the approval).
