# design-web-app

> The design documents of a client-server web application from a COBOL/CICS application or a Java EE application
> (JSF/JSP pages): discovery, judgment one program (or web class) at a time, the person's review and approval, then
> `openapi.yaml`.

The procedure (the chat or a workflow) is in [`SKILL.md`](SKILL.md); the documents' contract is
[`references/documents.md`](references/documents.md). This note says how to run it on your machine.

## Running locally

Python 3.12 with PyYAML and jsonschema (openapi-spec-validator too, for the tests only) (here `~/tools/py312-convert/bin/python`). Inputs: a
codemap export (`--model`) and the converted Python project's package (`--project`, convert-to-python's
`src/<package>/`); when a program submits batch jobs, the converted batch project's package too (`--batch-project`,
its `batch.py` lists the programs a job step may run). From this folder:

```bash
PY=~/tools/py312-convert/bin/python
$PY scripts/discover.py --model <export> --project <package> --design <app>/design   # drafts + decisions.json
$PY scripts/next.py     --model <export> --design <app>/design                       # one bundle; answer it
$PY scripts/place.py    --model <export> --design <app>/design -i answer.json        # until next.py: ALL_DONE
$PY scripts/report.py   --model <export> --project <package> --design <app>/design   # report.html for the review
# the person answers decisions.json and sets "approved": true, then:
$PY scripts/approve.py  --model <export> --design <app>/design --project <package>   # final documents + openapi.yaml
```

For a Java model (`discover.py` prints `SOURCE: java`), `--project` is not given: the design comes from the
model alone.

The approved `design/` is the input of [`build-web-backend`](../build-web-backend/README.md) and
[`build-web-client`](../build-web-client/README.md) (on a Java design both build nothing yet and print `SKIPPED: page
variant (Java source) not supported yet (P4)` / `(P5)` with exit 0, so a workflow node passes its input on, until they
read the page variant).

## Tests

`~/tools/py312-convert/bin/python -m pytest` from this folder (fixtures in `tests/fixtures/`: a fictional
application and the two test applications: CardDemo, with slice 2's accounts and cards and slice 3's transactions,
bill payment and report submission, and the TXSeries order list). The Java path's fixtures are in
`tests/fixtures/java/` (see its README): DayTrader 7, Plants by WebSphere and websphere-cafe, each run through the
whole of node 3 by `tests/acceptance/test_java_apps.py` (counts in `expected_java_apps.json`, each explained), and
Eclipse Cargo Tracker, an application never used during development, checked for what runs without judgment.
