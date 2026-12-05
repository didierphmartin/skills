---
name: convert-to-python
description: "Convert an application to Python 3.12 from a codemap transformation model (an export folder with model.json, order.json, units/, types/, items/, guides/, or the same documents from codemap's model tools). USE THIS when the user, or a workflow node, asks to convert, migrate, port, rewrite or modernize an application, a program or a codebase into Python and a codemap model of it exists or is named (the model app-map hands over). Works in the chat and unattended in a workflow. The scripts own everything deterministic (order, checks, layout, generated record classes, blocker stubs, provenance, assembly, equivalence tests, start points, Git branches); you translate one work item at a time from its bundle. Never needs the whole program. Do NOT use for: mapping or explaining an application (app-map), building the model itself (codemap), other target languages."
license: MIT
dependencies: []
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/python-target.md, references/answer.md
---

# convert-to-python

## CRITICAL: rules (read first)

1. **Scripts first, never prose.** Your first action is `plan.py`. Never write Python for an item without its
   bundle from `next.py` in this turn; never claim an item is converted until `place.py` printed `✓` (chat) or
   `PLACED` (workflow) for it.
2. **One item, one bundle.** Translate only from the bundle: the item's `source` text, its `context`, the `guides`
   sections (per kind) and `guide_general` (what holds for every kind of that language), the `signatures` and `generated` classes it lists. Do not read other items, the source folder, or
   earlier answers; do not re-derive what an earlier item did: its converted signatures are in the bundle.
   A `source` entry with `copied_at` is text the source language copied into the program at that line, already
   as compiled (substitutions applied, nested copies in place): translate it where it stands, as code of this
   program; never apply the copy's substitutions again and never compare it with the copied file.
   `directives` (when the bundle has them) are the source compiler's options and dialect: they change
   arithmetic and moves, so follow them. `output_room` means the item is large: keep the answer compact.
   `runtime` (when the bundle has it) names the runtime the generated project already holds for the source
   language: read its `api` file once (in this skill's folder) and call it for storage, arithmetic, moves,
   files, strings, platform routines and the clock; never re-implement what it provides. Generated records
   are views over bytes: their accessors already store as the source does.
3. **Report, never guess.** An obligation you cannot honor, a kind the guide does not explain, an unresolved call,
   a construct you do not understand: put it in `reported` with `why`. A blocker is called only through its
   generated interface; never write what it does. A platform routine (a call with `platform: true`) is not a
   blocker: report it (its `platform-call` obligation) until the runtime provides it. A call's
   `signature.params` can leave out areas the program does not declare: its arguments are in `signature.text`.
4. **Every obligation is answered.** Each one in the bundle gets `how` and `where`, or goes to `reported`. Each
   one with `test_required` gets a pytest test whose text contains `# covers: <obligation id>`. Behavior values
   (rounding, overflow, padding, null, encoding) are what the model says, never the Python default.
5. **No provenance from you.** Never write a `# convert-to-python:` comment; the scripts write it.
6. **Fix everything at once.** `place.py` exit 1 lists every problem: fix all of them in one revision and run it
   again. At most two revisions per item; then stop and say which problems remain (chat) or report the item and
   go on to `finish.py` (workflow).
7. **Settings are never invented.** They come from the user's request or the workflow node's prompt (rule 8).
8. **Reply in the language of the user's latest message.** Chat: say what happens at each step (section Output).
   Workflow: only the terse lines the scripts print, plus one line per problem.

## Settings → script flags

| setting (from the request or the node prompt) | flag | when missing |
|---|---|---|
| the model: an export folder | `--model <dir>` | `NEED_SETTINGS`: ask once (chat) / stop and say so (workflow) |
| the output repository (a folder, never the source; it need not exist; when it is a Git working copy `finish.py` commits there, otherwise it writes `.convert/git-steps.sh` for the user to run) | `--repo <dir>` | chat: `/outputs/convert/<index_id>-python`; workflow: `NEED_SETTINGS` |
| Python base package | `--package acme_x` | `converted_<index_id>` |
| a token budget for this conversion | `--budget <n>` | none |
| how the converted application is started, when the model lists entry points: `cli` (`python -m <package> <unit> --<input> <value>`), `rest` (a FastAPI endpoint `POST /<unit>`), `both`, `none` (a library) | `--start <value>` | chat: `NEED_SETTINGS start`: ask the user, offering the four values; workflow: `both` |
| the recorded runs of the original programs (the oracle's cases of this system: one folder per program, one per case), so finish checks the converted batch programs against them (and runs the request cases of the programs run per request) | `--cases <dir>` (`none` to stop) | no oracle tests (the generated ones still run) |
| unattended (a workflow node, a scheduled run, "run unattended") | `--mode workflow` | `--mode chat` |
| only one step or one item (a workflow fanning out) | `--step <n>` / `--item <id>` | all |
| every ready item of the current step at once (a driver sending a batch) | `next.py --all-in-step` | one item |
| the fixed part of every prompt, to cache (a driver) | `next.py --prefix <file>` | not written |
| give up on an item after the last revision (unattended) | `place.py --report <item> --why <text>` | the item stays pending |

Paths: in the chat the scripts see `/outputs/...` (the user's `~/Documents/synergyAI/outputs/...`) and `/scratch`.
A folder the user names under `~/Documents/synergyAI/outputs/` is `/outputs/<rest>`. When the model is only
reachable through codemap's tools (`model`, `model_unit`, `model_item`, `model_type`), fetch every document named
in `model.json → files` plus `order.json` and the `guides`, pass them in `input_files` at
`/scratch/model/<same relative path>`, and use `--model /scratch/model`. `plan.py` copies the model into the
repository once; later calls read that copy.
In a workflow, a model sent by the previous node (app-map, codemap) is at `/scratch/input/<that node's name>/`
(its input text names the folder): pass that folder as `--model`. `--repo` is never under `/scratch` or
`/node-output` (they exist only while a script runs; `plan.py` refuses them): use `/outputs/...`.
Two converters (e.g. Java and Python from the same model, in parallel nodes) each get their own `--repo`:
the scripts refuse a repository another `convert-to-*` skill planned.

## Procedure

Every call: `run_skill_script` with `dir_name: "convert-to-python"`, the script, and `argv` as below (add
`"--mode", "workflow"` when unattended).

1. **Plan.** `{"script": "scripts/plan.py", "argv": ["--model", "<dir>", "--repo", "<dir>"]}`
   - Exit 0: show the report (chat): steps, blockers (they will be stubbed), entry points and the start setting,
     unmapped kinds, plug-in kinds without a guide, lines `Not generated`. Ask the user to go on, unless the run is
     unattended.
   - `REFUSED`, `NEED_SETTINGS`, `MODEL_CHANGED` (exit 1): say the line to the user and stop (`NEED_SETTINGS` in the
     chat: ask for the setting, then run again; for `NEED_SETTINGS start` ask "how should the converted code be
     started: cli, rest, both or none?", never pick for the user). Exit 2: a file could not be read; say which and stop.
2. **Loop** until `next.py` says `ALL_DONE` (or `STEP_DONE` with `--step`). Items come in conversion order: what is
   called first, so part 2 of a unit can come before part 1; a part's tests run only at `finish.py`, once the class
   is assembled. Name each routine's method as `target.part.methods` says.
   1. `{"script": "scripts/next.py", "argv": ["--repo", "<dir>"]}` → a bundle (`status: ITEM`), or `WAITING`
      (another node is converting what this item needs: stop this node), or `BUDGET_REACHED` (go to step 3 and
      say so).
   2. Write the answer: start from `answer_template`, follow `contract` and `references/answer.md`, map types and
      behavior with `references/python-target.md`.
   3. `{"script": "scripts/place.py", "argv": ["--repo", "<dir>", "-i", "/scratch/answer.json"],
      "input_files": {"/scratch/answer.json": "<the answer JSON>"}}` → `✓`/`PLACED`, or `INVALID` (rule 6).
   - **A program the platform runs once per request** (a transaction's screen program: its bundle has a
     `<category>-entry` obligation and command obligations): write the `def` line the entry obligation gives
     (`def run(self) -> None:`, no `start`), every "write exactly" call unchanged where the command stands, and
     nothing after a transfer of control or the end of the task (`references/python-target.md`, "Platform
     commands and request handlers"). A program it calls is a collaborator like any converted unit.
3. **Finish.** `{"script": "scripts/finish.py", "argv": ["--repo", "<dir>"]}` → equivalence tests, branches
   `convert/step-<n>` (later steps are restacked onto earlier ones; on a conflict the later step branches stay where they were; the earlier step keeps its new commits) (or `.convert/git-steps.sh` to run), the start wiring (`wiring.py`, and `stores.py` once: the place to plug real data in), the build when pytest and the
   project's libraries are there (`build: not run (...)` names what is missing), the summary. When the model has
   programs run once per request, finish also writes `<package>/handlers.py`: `handlers.run(program, *, ...)` (the
   request's data area, attention key, screen input, stores, transaction id, clock) runs one request as one task (the entry a REST backend calls;
   `PROGRAMS`, `KNOWN_PROGRAMS`, `RECORDS`, `PROFILE` beside it) and `<package>/screen_layouts.py`; with `--cases`
   it writes the request-case runner (`tests/test_<platform>_cases.py`, named by the runtime): every request case of the cases folder
   (written from the source or recorded) runs through `handlers.run` and is compared with what it expects; it
   reads the folder from the `ORACLE_CASES` environment variable and skips when it is not set. Exit 1 with
   `build: pytest FAILED`: read the lines, fix the items whose files fail (their ids are in each file's
   first line) by telling the user what failed; never edit files by hand outside an answer.

## Platform profile and the commands the runtime does not run

- **Profile.** The model's `platform_profile` (the platform the application ran on: code page, collation,
  transaction monitor, region definitions, compiler dialect, file system, number storage) decides how every converted
  program runs: the runtime's rules, the generated request handlers (`PROFILE`) and the request cases (a case may name
  another built-in profile). An export without one runs under the runtime's default and finish says so. `finish.py`
  prints the profile in its summary (`Start: platform profile: <name> (...)`). Never write a profile's rule into the
  code (no hand-made sign byte, code page or truncation). A compiler directive in the program's source that codemap
  does not apply (`$SET NOTRUNC`, `CBL TRUNC(BIN)`, ...: an unresolved `compile directive`) and a record codemap gives
  no layout under the profile (an unresolved `binary size`: its generated views refuse any use) are obligations to
  put in `reported` (`place.py` refuses them answered). Model.json's `platform_profile.defaults` lists the values
  its profile file labels as defaults (finish's summary names them): choices, not facts about the application.
- **Tier 2.** A command the model marks unsupported for the profile (its blocker in `plan.py`'s report names the
  reason) is an obligation to put in `reported`; `place.py` refuses it answered as written.
- **Families not built.** A command whose family (or option) the converter has not built yet is a blocker in the
  model (reason "family not built yet: ..." / "option not built yet: ..."; an export before that marked such a
  command supported and its obligation says "is not provided by the runtime yet") and is reported the same way;
  so is a call command the runtime cannot run as its exact call (a LINK to a program not named by a literal or
  not translated, a callee both called and linked) and a RESP/RESP2 into a native binary item off the runtime's
  byte order; `place.py` refuses them answered as written. Where
  either stands, write the exact call its obligation gives (the runtime's `refuse`, naming the command, its line and
  the model's reason): the run stops there instead of going on without it, and `place.py` refuses an answer that
  leaves it out. finish lists every reported obligation.
- **Program definitions.** A call command that names a program through the region's program definitions
  (`program_definitions` in the model) runs the unit the definition names, even when a unit has that name (the
  definition decides; a native call does not go through them); a definition naming two programs is a blocker to
  report.

## Output

- **Chat:** after `plan.py`, the report in a few lines and a question; for each item one progress line (the
  scripts print it: step, item, unit, part, obligations, tests); after `finish.py`, the summary and what the user
  does next (record equivalence cases, run `git-steps.sh` if printed, `python -m pytest` — with
  `ORACLE_CASES=<cases folder>` so the request cases run —, plug real data in `stores.py` when the application is
  started, call `handlers.run` from the web backend for the programs run per request). Keep earlier bundles out of your
  replies.
- **Workflow:** never ask. Reply with the `PLAN`, `PLACED` and `FINISH` lines and one line per problem. `finish.py`
  declares the node's output: the report (`index.md`) and the project's files under `project/` (only the
  repository path when the project is over 20 MB); the next node gets them at `/scratch/input/<node>/`. The detail is
  in `<repo>/.convert/log/<run>.md` and `.jsonl` for developers.

## Quick reference

| status / exit | meaning | do |
|---|---|---|
| `ITEM` | a bundle | answer it |
| `WAITING` | depends on items not placed | workflow: end this node; chat: should not happen, rerun `next.py` |
| `ALL_DONE` / `STEP_DONE` | nothing left | `finish.py` |
| `BUDGET_REACHED` | the next bundle would pass `--budget` | `finish.py`, say how far it got |
| `INVALID` (1) | the answer broke the contract | fix every listed line, rerun (max 2) |
| `ALREADY_DONE` (1) | that item was placed | `next.py` |
| `NOT_FINISHED` (1, finish, workflow) | the last item from `next.py` is not placed | place it (or `place.py --report`), then `next.py` |
| exit 2 | a file or argv unreadable | resend the exact call once, then report |

## Common mistakes

- Writing the `class` line, `__init__` or import lines in `members`: the script owns them; imports go in `imports`.
- Using float or the default decimal context for money: use `Decimal` and `decimals` with the model's rounding and overflow.
- Calling a blocker's `...Stub` class: call its protocol (the collaborator in `target.skeleton`).
- A signature in `signatures` that differs from the code: copy the whole `def` line, colon included.
- Indexing a source table with its own subscript: Python lists are 0-based (`guide_general` states the source base).
- Skipping `equivalence` when the template has it: the unit's observable needs an adapter.
