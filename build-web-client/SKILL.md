---
name: build-web-client
description: "Generate the front end (React client) of a client-server web application from the approved design documents of a COBOL/CICS application (design-web-app's design/ folder: resources, entities, screens, auth and decisions .json, openapi.yaml). Vite + React 18 + TypeScript + React Router, CSS modules: one route per web form, the login form as entry, other routes JWT-guarded when the design has a login form (otherwise a per-tab session id), menus, terminal keys as buttons named by what they do (no function keys), validators from the design's rules, original messages kept, a typed API client from openapi.yaml, server messages shown as returned. USE THIS when the user, or a workflow node, asks to build or regenerate the web client / front end / React app from approved design documents. Refuses documents changed since approval. Do NOT use for: designing or approving (design-web-app), the backend / REST API (build-web-backend), converting the programs (convert-to-python, convert-to-java)."
license: MIT
requires-skills: [design-web-app]
dependencies: [PyYAML, jsonschema]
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
| the look (optional): a theme of this skill by name, or a theme folder | `--theme <name \| folder>` | the default look |

**Themes.** `--theme dark-band` takes the skill's `themes/dark-band/`; a path (anything with a `/`, e.g.
`/outputs/themes/<name>`: the browser's Python reads only the skill folder and `/outputs`) takes that folder. A theme
folder holds `theme.json` (required; `schemas/theme.schema.json`: `name`, `labels` `above`|`beside`, `columns` `1`|`2`
(two: a field longer than 30 characters spans both; one column on phones), `form` `card`|`full` (full: no card, a band
of `--band` the page's width), `button` `filled`|`outline`|`pill`, optional `fonts` (https stylesheet URLs, linked from
`index.html`) and `logo` (`assets/<file>`, shown before the application's name)), optional `theme.css` (written as
`src/styles/theme.css`, loaded after the defaults: it overrides the variables of `src/styles/global.css` — colours,
`--font`, `--font-heading`, `--radius`, `--field-border`, `--field-border-bottom`, `--field-bg`, `--field-padding`,
`--form-max`, `--field-gap`, `--band`, `--button-radius`, `--button-height`, `--button-padding` (the last three: the
main button only; the other keys stay compact) — and may add rules) and
optional `assets/` (copied to `public/theme/`). Nothing outside the folder is read. The layout choices go on `<html>`
in `index.html` (`data-labels`, `data-columns`, `data-form`, `data-button`, `data-logo`). A bad `theme.json` is exit 1,
`THEME_INVALID: <path>: <message>` lines, nothing written; a missing theme is exit 2 `theme: ...`.

**A theme's colours go together.** `theme.css` wins over the defaults variable by variable, so a colour it leaves
takes the template's *dark* value in a dark-mode browser. A theme sets all the colour variables: `--bg`, `--surface`,
`--text`, `--muted`, `--line`, `--accent`, `--accent-text`, `--ok-bg`, `--ok-line`, `--bad`, `--bad-bg`. A dark theme
adds `color-scheme: dark`; a light one `color-scheme: light` and, for a dark variant, its own
`@media (prefers-color-scheme: dark)` block. A theme.css that sets some but not all of them builds, with a
`THEME_WARNING: ...` line before `BUILT` (say it to the person).

## Procedure

1. **Build.** `run_skill_script` with `dir_name: "build-web-client"`,
   `{"script": "scripts/build.py", "argv": ["--design", "<dir>", "--out", "<dir>"]}` (add `"--theme", "<name or folder>"`
   when a theme is asked for)
   - Exit 0 `BUILT: <out> (<n> forms, <n> operations, login <form or none>)`: say what was built and how to run it
     (`references/client.md`, "The project": `npm ci`, `npm run dev` with the backend on `API_TARGET` (default
     `http://127.0.0.1:8000`), `npm run build` (`VITE_API_URL` for the deployed API), `npm test`).
   - Exit 1: the documents are refused, nothing written. `decisions.json/approved: false ...` or
     `.../approved_hash: missing`: the design is not approved yet (design-web-app, approval). `<doc>: does not match
     decisions.json approved_hash (changed since approval)`: a document was edited after approval; the person
     approves again through design-web-app. `openapi.yaml...`: run design-web-app's `openapi.py` again. Show every
     line.
   - Exit 1 `THEME_INVALID: ...`: the theme's `theme.json` (or a file it names) is wrong; show every line.
   - Exit 2 `NEED_SETTINGS: ...` / `design: ...` / `out: ...` / `theme: ...`: say which input and stop. A failed build leaves the
     previous build unchanged; a rebuild replaces `src/`, `design/`, `public/theme/` and the project files it writes (`package.json`,
     `package-lock.json`, `index.html`, `tsconfig.json`, `vite.config.ts`, `.gitignore`); only files outside those
     (`node_modules/`, `dist/`, a `.env`, ...) are kept, so nothing added inside `src/` survives a rebuild.

## The generated client

`references/client.md`: the project's layout, the routes (`/`, `/<form>`, `/<form>/<entry>`), the guard (with a
login form: no JWT → the login form; a role not offered a form by `auth.json` access → the user's start form; the
start form after sign-on is the one the sign-on returned, else the sign-on's conditional next on the claims), the
JWT (memory + sessionStorage; a 401 on any call but the sign-on drops it and goes to the login form), the per-tab
`X-Session-Id` without a login form, the forms (screens as tabs, fields grid, lists as tables / cards on phones,
keys as buttons named by what they do (no function keys; Enter submits), a list's first page on opening, list filters, row actions, menus, not-available
options disabled, shown-only fields, bytes shown as text), the program's confirmation before a save (its value
chosen by what was typed, sent once), the validators (`src/validation/<form>.ts`, conditions on other inputs, the
program's number notation) and when they run, the submitted jobs page and the maintenance page (batch window), the typed API client (`src/api/operations.ts` over openapi-typescript's `schema.d.ts`), and the
error model shown as returned (field messages beside their fields).
