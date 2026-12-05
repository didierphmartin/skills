---
name: convert-to-java
description: "Convert an application to Java 21 + Spring Boot 3 from a codemap transformation model (an export folder with model.json, order.json, units/, types/, items/, guides/, or the same documents from codemap's model tools). USE THIS when the user, or a workflow node, asks to convert, migrate, port, rewrite or modernize an application, a program or a codebase into Java or Spring Boot and a codemap model of it exists or is named. Works in the chat and unattended in a workflow. The scripts own everything deterministic (order, checks, layout, generated record classes, blocker stubs, provenance, assembly, equivalence tests, Git branches); you translate one work item at a time from its bundle. Never needs the whole program. Do NOT use for: mapping or explaining an application (app-map), building the model itself (codemap), other target languages."
license: MIT
dependencies: []
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/java-target.md, references/answer.md
---

# convert-to-java

## CRITICAL: rules (read first)

1. **Scripts first, never prose.** Your first action is `plan.py`. Never write Java for an item without its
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
   one with `test_required` gets a JUnit 5 test whose text contains `// covers: <obligation id>`. Behavior values
   (rounding, overflow, padding, null, encoding) are what the model says, never the Java default.
5. **No provenance from you.** Never write a `// convert-to-java:` comment; the scripts write it.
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
| the output repository (a Git working copy, never the source) | `--repo <dir>` | chat: `/outputs/convert/<index_id>-java`; workflow: `NEED_SETTINGS` |
| Java base package | `--package com.acme.x` | `converted.<index_id>` |
| a token budget for this conversion | `--budget <n>` | none |
| how the converted application is started, when the model lists entry points: `cli` (a command per unit), `rest` (`POST /<unit>`), `both`, `none` (a library) | `--start <value>` | chat: `NEED_SETTINGS start`: ask the user, offering the four values; workflow: `both` |
| the recorded runs of the original programs (the oracle's cases of this system: one folder per program, one per case), so finish checks the converted batch programs against them | `--cases <dir>` (`none` to stop) | no oracle tests (the generated ones still run) |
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

Every call: `run_skill_script` with `dir_name: "convert-to-java"`, the script, and `argv` as below (add
`"--mode", "workflow"` when unattended).

1. **Plan.** `{"script": "scripts/plan.py", "argv": ["--model", "<dir>", "--repo", "<dir>"]}`
   - Exit 0: show the report (chat): steps, blockers (they will be stubbed), entry points and the start setting,
     unmapped kinds, plug-in kinds without a guide, lines `Not generated`. Ask the user to go on, unless the run is
     unattended.
   - `REFUSED`, `NEED_SETTINGS`, `MODEL_CHANGED` (exit 1): say the line to the user and stop (`NEED_SETTINGS` in the
     chat: ask for the setting, then run again; for `NEED_SETTINGS start` ask "how should the converted code be
     started: cli, rest, both or none?", never pick for the user). Exit 2: a file could not be read; say which and stop.
2. **Loop** until `next.py` says `ALL_DONE` (or `STEP_DONE` with `--step`):
   1. `{"script": "scripts/next.py", "argv": ["--repo", "<dir>"]}` → a bundle (`status: ITEM`), or `WAITING`
      (another node is converting what this item needs: stop this node), or `BUDGET_REACHED` (go to step 3 and
      say so).
   2. Write the answer: start from `answer_template`, follow `contract` and `references/answer.md`, map types and
      behavior with `references/java-target.md`.
   3. `{"script": "scripts/place.py", "argv": ["--repo", "<dir>", "-i", "/scratch/answer.json"],
      "input_files": {"/scratch/answer.json": "<the answer JSON>"}}` → `✓`/`PLACED`, or `INVALID` (rule 6).
3. **Finish.** `{"script": "scripts/finish.py", "argv": ["--repo", "<dir>"]}` → equivalence tests, branches
   `convert/step-<n>` (later steps are restacked onto earlier ones; on a conflict the later step branches stay where they were; the earlier step keeps its new commits) (or `.convert/git-steps.sh` to run), the build when Maven is there, the summary. Exit 1
   with `build: mvn test FAILED`: read the lines, fix the items whose files fail (their ids are in each file's
   first line) by telling the user what failed; never edit files by hand outside an answer.

## Output

- **Chat:** after `plan.py`, the report in a few lines and a question; for each item one progress line (the
  scripts print it: step, item, unit, part, obligations, tests); after `finish.py`, the summary and what the user
  does next (record equivalence cases, run `git-steps.sh` if printed, `mvn test`). Keep earlier bundles out of your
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

- Writing the class declaration, `package` line or constructor for a part: the script owns them; write members.
- Using the Java default for division or rounding: use `Decimals` with the model's rounding and overflow.
- Calling a blocker's `...Stub` class: call its interface (the collaborator in `target.skeleton`).
- A signature in `signatures` that differs from the code by a parameter name: copy it from the code.
- Skipping `equivalence` when the template has it: the unit's observable needs an adapter.
