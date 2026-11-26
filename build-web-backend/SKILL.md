---
name: build-web-backend
description: "Generate the backend (REST API server) of a client-server web application from the approved design documents of a COBOL/CICS application (design-web-app's design/ folder: resources.json, entities.json, screens.json, auth.json, decisions.json, openapi.yaml) and its converted Python project (convert-to-python output). Python: a FastAPI app with JWT sign-on, role checks, the error model and one router per resource, whose operations run the converted programs through an adapter. USE THIS when the user, or a workflow node, asks to build, generate or regenerate the web backend / REST API of an application whose design documents are approved. Refuses documents that changed since their approval. Do NOT use for: designing the application or approving it (design-web-app), the React client (build-web-client), converting the programs (convert-to-python)."
license: MIT
dependencies: [PyYAML]
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/backend.md, references/batch.md
---

# build-web-backend

## CRITICAL: rules (read first)

1. **Scripts first, never prose.** The backend is written by `build.py` only. Never write or edit a generated
   file by hand (`app/`, `design/`): change the design (design-web-app) and build again.
2. **Approved documents only.** `build.py` refuses documents (openapi.yaml included) that are not approved or whose hash differs from
   `decisions.json` `approved_hash`. Never "fix" a hash or set `approved` yourself: the person approves, and
   design-web-app's `approve.py` writes the documents and their hashes.
3. **Nothing guessed, nothing added.** Every route, claim and role comes from the documents. The server adds no
   data-entry validation of its own (the translated programs keep their checks and messages).
4. **Generic.** Nothing depends on one application's names.
5. **Fix everything at once.** Exit 1 lists every problem, one `path: problem` line each.
6. **Reply in the language of the user's latest message.**

## Settings → script flags

| setting | flag | when missing |
|---|---|---|
| the approved design folder (design-web-app's `design/`) | `--design <dir>` | `NEED_SETTINGS`: ask once (chat) / stop and say so (workflow) |
| the converted project's package folder (convert-to-python output: `src/<package>/`, holding `handlers.py`) | `--project <dir>` | `NEED_SETTINGS` |
| where the backend project is written (empty, missing, or an earlier build) | `--out <dir>` | `NEED_SETTINGS` |
| the converted batch project's package folder (convert-to-python output for the batch programs: `src/<package>/`, holding `batch.py`), when the design has jobs (`resources.json jobs[]`) whose steps run programs | `--batch-project <dir>` | built without it: a job step running a program then ends its job `jcl_error` naming it; ask for it when the design has jobs |
| the backend's language | `--lang python` | python (the only one so far) |

## Procedure

1. **Build.** `run_skill_script` with `dir_name: "build-web-backend"`,
   `{"script": "scripts/build.py", "argv": ["--design", "<dir>", "--project", "<dir>", "--out", "<dir>"]}` (plus
   `"--batch-project", "<dir>"` when the design has jobs)
   - Exit 0 `BUILT: <out> (<n> resources, <n> routes, login <program or none>[, jobs <n> (batch project <package
     or none>)])`: say what was built and how to run
     it (`references/backend.md`, "The project": its own venv from `requirements.txt`, `DATABASE_URL`, `alembic
     upgrade head`, the data loader `scripts/load.py` for the original records, `JWT_SECRET` (a login form, a list
     cursor or a version token needs it), `APPLID` / `SYSID` when the programs ASSIGN them, `RUNTIME_CLOCK` only
     to run at a fixed time (tests, replays; unset: the real clock), `uvicorn app.main:app`; with jobs: the batch
     data sets no store owns loaded into the catalog with `scripts/load.py dataset` (D8), `DATA_DIR`, the batch
     window `python -m app.batch window start|end` or `BATCH_WINDOW_TOKEN`: `references/batch.md`).
   - Exit 1: the documents are refused, nothing written. `entities.json...` (a table that cannot be stored, or a
     `password_hash` column that is not the login's password field): the design is fixed in design-web-app. `decisions.json/approved: false ...` or
     `.../approved_hash: missing`: the design is not approved yet (design-web-app, approval). `<doc>: does not
     match decisions.json approved_hash (changed since approval)`: a document was edited after approval; the person
     approves again through design-web-app. `openapi.yaml...` (including `x-roles` that differ from `auth.json`
     access): run design-web-app's `openapi.py` again. `resources.json/jobs/<job>/steps/<step>: <program> is not a
     program of the batch project ...`: the batch project given does not hold that program (convert it with
     convert-to-python, or give the right `--batch-project`). Show every line.
   - A failed build (exit 2 `out: ...`) leaves the previous build unchanged.
   - Exit 2 `NEED_SETTINGS: ...` / `design: ...` / `project: ...` / `batch-project: ...` / `out: ...` / `lang: ...`:
     say which input and
     stop.

## The generated backend

`references/backend.md`: the project's layout, the routes (caller check first, then the request's shape and
latin-1, then the adapter), the JWT (claims and session id per `auth.json`, HS256, `JWT_TTL_SECONDS`), the role
checks (401 / 403, the program never runs), no authentication when there is no login form, and the error model
(400, 401, 403, 409, 422 with the runtime refusal's kind, 500 `ABEND` with the abend code, 501). The operations
run through the adapter interface (`app/adapter.py`): by default the generated `adapter/` (ScreenIO), which runs each
operation's conversation with the converted programs (`handlers.run`: the COMMAREA rebuilt from the JWT claims and
the operation's state, XCTL chained in the request's unit of work, RETURN TRANSID through `resources.json`
transactions, the session's TS / TD queues, `APPLID` / `SYSID` from the settings, rollback by each store's
recoverability, signed list cursors and version tokens); another plugs in with the `ADAPTER` setting
(`<module>:<factory>`; `none`: every operation 501). "The adapter" in references/backend.md says how.
"Data": the tables (key columns hold the key's bytes; a sort key column when the profile's collation is not byte
order), `SqlKeyedStore` with CICS file-control semantics (row lock, RESP codes, browse in the profile's collation),
the passwords (Argon2id hash + placeholder), the migration, the loader, and the MySQL 8 runs (`compose.yaml`).
`references/batch.md`: the job runner (the jobs the programs submit to the internal reader, D4-D5: the JCL subset,
the design's procedures, the steps running the converted batch programs or IDCAMS REPRO / DFSORT in a documented
subset, anything else a JCL error naming it), the data sets (an online store's table read from one snapshot, the
catalog under `DATA_DIR`, GDG generations, the loader's `dataset`, D8), the jobs' routes, and the batch window (the
API's maintenance mode, D6).
