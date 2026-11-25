# build-web-backend

> The backend (FastAPI REST API) of a web application from its approved design documents and its converted Python
> project: JWT sign-on, role checks, the error model, the data layer on SQL, and the adapter that runs the
> converted programs.

The procedure is in [`SKILL.md`](SKILL.md); the generated project in
[`references/backend.md`](references/backend.md). This note says how to run it on your machine.

## Running locally

```bash
~/tools/py312-convert/bin/python scripts/build.py --design <app>/design --project <package> --out <app>/backend
cd <app>/backend
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
export DATABASE_URL=sqlite:///./app.db          # or MySQL 8 (docker compose up -d) / Postgres 16
export JWT_SECRET=<at least 32 bytes>            # with a login form, a list cursor or a version token
.venv/bin/alembic upgrade head
.venv/bin/python scripts/load.py load --store <store id> --file <records> --form fixed   # passwords hashed
.venv/bin/uvicorn app.main:app --port 8000
```

With jobs (a program submitting JCL to the internal reader): build with `--batch-project <batch package>` (the
converted batch programs), load the batch data sets no store owns into the catalog
(`.venv/bin/python scripts/load.py dataset --dsn <name> --file <records> --lrecl <n> [--key <offset>,<length>]`),
and run the batch window with `.venv/bin/python -m app.batch window start` / `end` (`references/batch.md`).

`APPLID` / `SYSID` when the programs ASSIGN them. The adapter logs at INFO (rollbacks of non-recoverable stores,
the records written to extrapartition TD queues) under the `adapter` logger, which uvicorn's default logging does
not show: start uvicorn with `--log-config <file>` (a logging dictConfig with `"adapter": {"level": "INFO"}`) to
see them.

The client for the same documents is [`build-web-client`](../build-web-client/README.md): its `npm run dev` or
`npm run preview` proxies `/api` to this server (`API_TARGET`, default `http://127.0.0.1:8000`).

## Tests

`~/tools/py312-convert/bin/python -m pytest` from this folder: the generated project in a venv of its own (pip needs
the network), on SQLite, and on MySQL 8 / Postgres 16 when `DATABASE_URL` is set. `tests/test_slice1_api.py` and
`tests/test_slice2_api.py` (accounts and cards), `tests/test_slice3_api.py` and `tests/test_batch.py` (the job
runner) run CardDemo's converted projects and written cases where `CARDDEMO_PY` / `CARDDEMO_BATCH_PY` /
`CARDDEMO_CASES` / `CARDDEMO_SRC` point (skipped, and said, when they are not there). The browser runs of both
applications are build-web-client's end-to-end tests.
