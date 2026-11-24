---
name: build-web-client
description: "Generate the front end (React client) of a client-server web application from the approved design documents of a COBOL/CICS application (design-web-app's design/ folder: resources.json, entities.json, screens.json, auth.json, decisions.json, openapi.yaml). A Vite + React 18 + TypeScript + React Router project with plain CSS modules: one route per web form, the login form as the entry and every other route guarded by the JWT when the design has a login form (none otherwise, with a per-tab session id), menus from the navigation, terminal keys as buttons with keyboard shortcuts, the data-entry validators from the design's rules with their original messages, a typed API client from openapi.yaml (openapi-typescript), server messages shown as returned. USE THIS when the user, or a workflow node, asks to build, generate or regenerate the web client / front end / React app of an application whose design documents are approved. Refuses documents that changed since their approval. Do NOT use for: designing or approving the application (design-web-app), the backend / REST API (build-web-backend), converting the programs (convert-to-python, convert-to-java)."
license: MIT
requires-skills: [design-web-app]
dependencies: [PyYAML, jsonschema]
uses-mcp: false
metadata:
  version: 0.1.0
  origin: synergyAI custom
allowed-tools: run_skill_script
context-references: references/client.md
---

# build-web-client

## CRITICAL: rules (read first)

1. **Scripts first, never prose.** The client is written by `build.py` only. Never write or edit a generated file
   by hand (`src/`, `design/`): change the design (design-web-app) and build again.
2. **Approved documents only.** `build.py` refuses documents (openapi.yaml included) that are not approved or whose hash differs from
   `decisions.json` `approved_hash` (design-web-app's `validate.py` computes the hash). Never "fix" a hash or set
   `approved` yourself: the person approves, and design-web-app's `approve.py` writes the documents and hashes.
3. **The documents only.** The client depends on the design documents and `openapi.yaml`, never on a backend's
   code: the same client runs against any backend built from the same documents.
4. **Validation is the design's.** Data-entry validators come only from `screens.json` rules, with their original
   messages, each program rule before the operations it lists only. A message about stored data (not found,
   already exists, ...) is the server's answer, shown as returned, never a validator.
5. **Generic.** Nothing depends on one application's names.
6. **Fix everything at once.** Exit 1 lists every problem, one `path: problem` line each.
7. **Reply in the language of the user's latest message.**

## Settings → script flags

| setting | flag | when missing |
|---|---|---|
| the approved design folder (design-web-app's `design/`) | `--design <dir>` | `NEED_SETTINGS`: ask once (chat) / stop and say so (workflow) |
| where the client project is written (empty, missing, or an earlier build) | `--out <dir>` | `NEED_SETTINGS` |

## Procedure

1. **Build.** `run_skill_script` with `dir_name: "build-web-client"`,
   `{"script": "scripts/build.py", "argv": ["--design", "<dir>", "--out", "<dir>"]}`
   - Exit 0 `BUILT: <out> (<n> forms, <n> operations, login <form or none>)`: say what was built and how to run it
     (`references/client.md`, "The project": `npm ci`, `npm run dev` with the backend on `API_TARGET` (default
     `http://127.0.0.1:8000`), `npm run build` (`VITE_API_URL` for the deployed API), `npm test`).
   - Exit 1: the documents are refused, nothing written. `decisions.json/approved: false ...` or
     `.../approved_hash: missing`: the design is not approved yet (design-web-app, approval). `<doc>: does not match
     decisions.json approved_hash (changed since approval)`: a document was edited after approval; the person
     approves again through design-web-app. `openapi.yaml...`: run design-web-app's `openapi.py` again. Show every
     line.
   - Exit 2 `NEED_SETTINGS: ...` / `design: ...` / `out: ...`: say which input and stop. A failed build leaves the
     previous build unchanged; a rebuild replaces `src/`, `design/` and the project files it writes (`package.json`,
     `package-lock.json`, `index.html`, `tsconfig.json`, `vite.config.ts`, `.gitignore`); only files outside those
     (`node_modules/`, `dist/`, a `.env`, ...) are kept, so nothing added inside `src/` survives a rebuild.

## The generated client

`references/client.md`: the project's layout, the routes (`/`, `/<form>`, `/<form>/<entry>`), the guard (with a
login form: no JWT → the login form; a role not offered a form by `auth.json` access → the user's start form; the
start form after sign-on is the one the sign-on returned, else the sign-on's conditional next on the claims), the
JWT (memory + sessionStorage; a 401 on any call but the sign-on drops it and goes to the login form), the per-tab
`X-Session-Id` without a login form, the forms (screens as tabs, fields grid, lists as tables / cards on phones,
keys as buttons and shortcuts, a list's first page on opening, row actions, menus, not-available options disabled), the validators (`src/validation/<form>.ts`)
and when they run, the typed API client (`src/api/operations.ts` over openapi-typescript's `schema.d.ts`), and the
error model shown as returned (field messages beside their fields).
