# build-web-client

> The front end (Vite + React + TypeScript) of a web application from its approved design documents and
> `openapi.yaml`: the login form and guard, menus, forms with their keys as buttons named by what they do, lists, the
> data-entry validators with their original messages, a typed API client.

The procedure is in [`SKILL.md`](SKILL.md); the generated project in
[`references/client.md`](references/client.md). This note says how to run it on your machine.

## Running locally

Node 22 / npm 10.

```bash
~/tools/py312-convert/bin/python scripts/build.py --design <app>/design --out <app>/client
cd <app>/client
npm ci
API_TARGET=http://127.0.0.1:8000 npm run dev        # http://localhost:5173, /api proxied to the backend
npm run build && API_TARGET=http://127.0.0.1:8000 npm run preview   # the built app (dist/), same proxy
npm test                                            # the generated Vitest tests (no backend)
```

A look: `--theme <name>` (the skill's `themes/<name>/`) or `--theme <folder>` (`theme.json`, `theme.css`, `assets/`; [`SKILL.md`](SKILL.md), "Themes").

The backend is [`build-web-backend`](../build-web-backend/README.md)'s, built from the same documents.

## Tests

`~/tools/py312-convert/bin/python -m pytest` from this folder: the generator's tests, the generated projects' own
build and Vitest tests (npm), and the end-to-end runs in `tests/e2e/`.

**End to end** (`tests/e2e/`): Playwright (Chromium, pinned in `tests/e2e/package.json`) against the generated
backend on SQLite (`alembic upgrade head`, the loader with the written cases' records) and the generated client
served by `vite preview`, both started and stopped by `tests/e2e/test_e2e.py` on free local ports, at 390 px and
1280 px: slice 1's two applications (CardDemo's users, the order list), slice 2's CardDemo accounts and cards
(`specs/carddemo-accounts-cards.spec.ts`: account view and update with the program's confirmation and a change made
through the API meanwhile, the card list with a filter and paging, card view and update, the admin refused) and
slice 3's transactions, bill payment and reports (`specs/carddemo-transactions-reports.spec.ts`: the transaction
list paged and started at an id, a view through the row action, an add and a bill payment with the program's
confirmation, a monthly report followed on the jobs page to its end and its download, the operator's batch window
closing and reopening the application, the admin refused). The slice-3 backend is built with CardDemo's converted
batch project (`CARDDEMO_BATCH_PY`) and runs at the written cases' clock; its catalog data sets come from the batch
case and the CardDemo sources (`CARDDEMO_SRC`). Once:

```bash
cd tests/e2e && npm ci && npx playwright install chromium && cd ../..
```

then `~/tools/py312-convert/bin/python -m pytest tests/e2e` (about six minutes; the backend's venv needs the
network). Skipped, and said, without Node/npx or the Chromium browser. CardDemo's converted project and cases are
where build-web-backend's tests find them (`CARDDEMO_PY`, `CARDDEMO_CASES`). A failed run keeps the Playwright
trace (`results/` in the test's temp folder: `npx playwright show-trace <trace.zip>`).
