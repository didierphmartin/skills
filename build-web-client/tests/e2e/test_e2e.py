"""End to end: the generated backend (build-web-backend, on SQLite) and the generated client (this skill, served by
`vite preview`) in a real browser (Playwright, Chromium), on slice 1's two applications, at 390 px and 1280 px.

For each application and width: a fresh SQLite database (`alembic upgrade head`, then the generated loader
`scripts/load.py` with the written cases' records, so the passwords are hashed as they load), `uvicorn
app.main:app` and `vite preview` on free local ports (the preview proxies /api to API_TARGET, as `npm run dev`
does), then `npx playwright test` of that application's spec (specs/<app>.spec.ts) with the width's project. The
expected values (inputs, messages, rows) come from the written cases, handed to the spec in a scenario file
(E2E_SCENARIO); nothing in the specs is typed from the program listings.

- CardDemo (login form): its converted project (CARDDEMO_PY) and written cases (CARDDEMO_CASES), as
  build-web-backend's tests/conftest.py sets them.
- CardDemo's accounts and cards (slice 2, the same project and cases): a regular user views an account, updates it
  (the program's confirmation, then a change made through the API between the read and the save), lists the
  cards (a filter, paging), views one and updates its expiry month; the admin is offered none of them (R12).
- CardDemo's transactions, bill payment and reports (slice 3): the same project and cases, its backend built with the
  converted batch project (CARDDEMO_BATCH_PY, `--batch-project`) and run at the cases' clock (RUNTIME_CLOCK); the
  report job's catalog data sets loaded with `scripts/load.py dataset` (the batch case's transaction types and
  categories; IDCAMS's control member from the CardDemo sources, CARDDEMO_SRC, its command lines only: ruling P17).
  A regular user lists, pages and views transactions, adds one, pays a bill, orders a monthly report and follows it
  to its end and its download; the operator's batch window command closes and reopens the application meanwhile;
  the admin is offered none of it (R12).
- The order list (no login form): build-web-backend's fixture project converted_96befa1d721e and the written case
  browse-three-orders of convert-to-python's TXSeries app-list fixture.

Needs Node/npx and Playwright's Chromium (`npm ci` here and `npx playwright install chromium`); skipped, and said,
without them, unless E2E_REQUIRED=1 is set: then what is missing (Node, the npm install, the browser, a converted
project or its cases) fails the run. Each application's servers are built and run on their own (the order list runs
without CardDemo's project); each server runs in a process group of its own, stopped whole (npx's children
included) at the end. The backend's venv is made per session as build-web-backend's tests make theirs (pip needs
the network). Run: `~/tools/py312-convert/bin/python -m pytest tests/e2e` from the skill folder.
"""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from conftest import DESIGNS, SKILL, npm

E2E = Path(__file__).resolve().parent
SKILLS = SKILL.parent
BACKEND = SKILLS / "build-web-backend"
CONVERT = SKILLS / "convert-to-python"
CARDDEMO_PY = Path(os.environ.get("CARDDEMO_PY") or
                   "/Users/didierphmartin/Documents/synergyAI/converted/carddemo-screens-py/src/carddemo_screens")
CARDDEMO_CASES = Path(os.environ.get("CARDDEMO_CASES") or
                      "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle/cases/carddemo")
CARDDEMO_BATCH_PY = Path(os.environ.get("CARDDEMO_BATCH_PY") or
                         "/Users/didierphmartin/Documents/synergyAI/converted/carddemo-batch-py/src/carddemo_batch")
CARDDEMO_SRC = Path(os.environ.get("CARDDEMO_SRC") or
                    "/Users/didierphmartin/Documents/synergyAI/sources/carddemo/app")
ORDERS_PY = BACKEND / "tests" / "fixtures" / "project" / "converted_96befa1d721e"
ORDERS_CASES = CONVERT / "tests" / "fixtures" / "txseries" / "app-list" / "cases"
SECRET = "e2e-secret-0123456789abcdef0123456789abcdef"
WIDTHS = {"phone": 390, "desktop": 1280}

REQUIRED = os.environ.get("E2E_REQUIRED") == "1"

pytestmark = pytest.mark.npm


def unavailable(why):
    """What the run needs is not there: a skip that says why, or a failure when E2E_REQUIRED=1."""
    if REQUIRED:
        pytest.fail(f"E2E_REQUIRED=1: {why}")
    pytest.skip(why)


# --------------------------------------------------------------------------- what the tests need


@pytest.fixture(scope="session")
def playwright():
    """This folder's pinned Playwright (npm ci) with its Chromium; skipped when Node or the browser is absent."""
    if shutil.which("npx") is None or shutil.which("node") is None:
        unavailable("node/npx is not installed: no end-to-end run")
    if not (E2E / "node_modules" / "@playwright" / "test").is_dir():
        code, out = npm(E2E, "ci", "--no-audit", "--no-fund")
        if code:
            unavailable(f"npm ci of tests/e2e failed (the registry or a filled npm cache is needed): {out[-500:]}")
    p = subprocess.run(["node", "-e", "const { chromium } = require('@playwright/test');"
                        "process.stdout.write(chromium.executablePath())"],
                       cwd=E2E, capture_output=True, text=True)
    if p.returncode or not Path(p.stdout.strip()).exists():
        unavailable("Playwright's Chromium is not installed: run `npx playwright install chromium` in tests/e2e")
    return E2E


@pytest.fixture(scope="session")
def backend_python(tmp_path_factory):
    """The generated backend's interpreter, its pinned requirements installed once per session."""
    root = tmp_path_factory.mktemp("e2e-venv")
    base = os.environ.get("BUILD_WEB_PYTHON") or sys.executable
    p = subprocess.run([base, "-m", "venv", str(root / "v")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: venv: {p.stderr[-2000:]}")
    py = root / "v" / "bin" / "python"
    p = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r",
                        str(BACKEND / "templates" / "python" / "requirements.txt")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: pip install of the generated backend's requirements: {p.stderr[-3000:]}")
    return py


def converted_package(root, src):
    """`src` copied without caches; the runtime of convert-to-python beside this skill when it has none (the
    checked-in fixture), as a conversion copies it."""
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "templates", "*.md")
    dst = root / src.name
    shutil.copytree(src, dst, ignore=ignore)
    if not (dst / "runtime").exists():
        if not (CONVERT / "runtimes" / "cobol" / "python").is_dir():
            unavailable("convert-to-python is not beside this skill (its runtime runs the programs)")
        (dst / "runtime").mkdir()
        (dst / "runtime" / "__init__.py").write_text("")
        shutil.copytree(CONVERT / "runtimes" / "cobol" / "python", dst / "runtime" / "cobol", ignore=ignore)
    return dst


def case(cases, program, name):
    p = cases / program / name / "case.json"
    if not p.is_file():
        unavailable(f"the written case {p} is not there (CARDDEMO_CASES / convert-to-python's fixtures)")
    return json.loads(p.read_text())


@pytest.fixture(scope="session")
def apps(tmp_path_factory, installed, playwright):
    """An application's backend (build-web-backend's build.py over its converted project) and client (this skill's
    build, `npm run build`), each built when its test first asks for it: the order list needs nothing of CardDemo.
    `carddemo-jobs` is CardDemo's backend built with its converted batch project too (`--batch-project`: the job
    runner runs the report job's program), beside CardDemo's client."""
    sources = {"carddemo": ("carddemo", CARDDEMO_PY, None),
               "carddemo-jobs": ("carddemo", CARDDEMO_PY, CARDDEMO_BATCH_PY),
               "orders-list": ("orders-list", ORDERS_PY, None)}
    out, clients = {}, {}

    def get(app):
        if app not in out:
            design, src, batch = sources[app]
            if not (src / "handlers.py").is_file():
                unavailable(f"the converted project of {app} is not at {src} (CardDemo's: set CARDDEMO_PY)")
            if batch is not None and not (batch / "batch.py").is_file():
                unavailable(f"the converted batch project of {app} is not at {batch} (set CARDDEMO_BATCH_PY)")
            root = tmp_path_factory.mktemp(f"e2e-{app}")
            pkg = converted_package(root / "src", src)
            p = subprocess.run([sys.executable, str(BACKEND / "scripts" / "build.py"), "--design",
                                str(DESIGNS[design]), "--project", str(pkg), "--out", str(root / "backend")]
                               + (["--batch-project", str(batch)] if batch else []), capture_output=True, text=True)
            assert p.returncode == 0, p.stdout + p.stderr
            if design not in clients:
                code, log = npm(installed[design], "run", "build")
                assert code == 0, log[-3000:]
                clients[design] = installed[design]
            out[app] = {"backend": root / "backend", "client": clients[design]}
        return out[app]
    return get


# --------------------------------------------------------------------------- the scenarios' data, from the cases

USERS = "file:USRSEC"


def carddemo_scenario():
    """CardDemo's records and expectations from its written cases: the sign-on cases' users (an admin and a
    regular user) and the user list cases' users (two pages), less the user the add case adds."""
    sign_admin, sign_user = case(CARDDEMO_CASES, "COSGN00C", "enter-admin"), case(CARDDEMO_CASES, "COSGN00C", "enter-user")
    first, nxt, prev = (case(CARDDEMO_CASES, "COUSR00C", n) for n in ("first-entry", "pf8-next-page", "pf7-previous-page"))
    no_last, add = case(CARDDEMO_CASES, "COUSR01C", "enter-no-last-name"), case(CARDDEMO_CASES, "COUSR01C", "enter-add")
    update, delete = case(CARDDEMO_CASES, "COUSR02C", "pf5-update"), case(CARDDEMO_CASES, "COUSR03C", "pf5-delete")
    selected = case(CARDDEMO_CASES, "COUSR02C", "first-entry-selected")    # the update screen opened from the list
    users = {r["SEC-USR-ID"]: r for r in first["stores"][USERS]["before"]}
    users.update({r["SEC-USR-ID"]: r for r in sign_admin["stores"][USERS]["before"]})
    added = add["request"]["map_input"]
    users.pop(added["USERID"], None)
    rows = [users[k] for k in sorted(users)]
    screens = json.loads((DESIGNS["carddemo"] / "screens.json").read_text())
    page = next(li["rows"] for f in screens["forms"] if any(e["kind"] == "list" for e in f["entries"])
                and f["resource"] == "users" for li in f["lists"])         # the users list's page size
    assert len(rows) > page, "the scenario pages forward: more users than one page"
    deleting = case(CARDDEMO_CASES, "COUSR03C", "first-entry-selected")  # the delete screen opened from the list
    edited = update["request"]["map_input"]
    # the program's message as the client shows it: a terminal key it names shown as its button's label (P23)
    msg = lambda c: shown_text(c["expect"]["map_output"]["ERRMSG"], next(       # noqa: E731
        f for f in screens["forms"] if "prog:" + c["program"] in f["programs"]), c["program"])

    def form_of(c):
        """The form of the program a sign-on case transfers to."""
        unit = "prog:" + c["expect"]["next"]["program"]
        return next(f["name"] for f in screens["forms"] if unit in f["programs"])

    admin_type = users[sign_admin["request"]["map_input"]["USERID"].upper()]["SEC-USR-TYPE"]
    return {
        "records": {USERS: rows},
        "scenario": {
            "admin": sign_admin["request"]["map_input"],
            "admin_form": form_of(sign_admin),
            "regular": sign_user["request"]["map_input"],
            "regular_form": form_of(sign_user),
            "users": [r["SEC-USR-ID"] for r in rows],
            "page": page,
            "next_message": msg(nxt),
            "previous_message": msg(prev),
            "add_invalid": no_last["request"]["map_input"],
            "add_invalid_message": msg(no_last),
            "add": added,
            "add_message": msg(add),
            "edit_read_message": msg(selected),
            "edit": {**edited, "PASSWD": ""},
            "edit_message": msg(update),
            "edit_form": form_of(sign_admin) if edited["USRTYPE"] == admin_type else form_of(sign_user),
            # the edited user signs on with the password it had (typed in lower case: the program upper-cases it)
            "edit_sign_on": {"USERID": edited["USRIDIN"].lower(), "PASSWD": users[edited["USRIDIN"]]["SEC-USR-PWD"].lower()},
            "delete": delete["request"]["map_input"]["USRIDIN"],
            "delete_read_message": msg(deleting),
            "delete_message": msg(delete),
            # a map name is never a label (R33): none is shown on any page
            "map_names": sorted({s.split(".")[-1] for f in screens["forms"] for s in f["screens"]}),
        },
    }


def path_stores(design):
    """Each alternate-index path store of a design (entities.json `paths[]`) with its base store."""
    E = json.loads((design / "entities.json").read_text())
    return {p["store"]: e["store"] for e in E["entities"] for p in e.get("paths") or []}


def merged_records(design, *cases):
    """The `stores.before` rows of these cases, one row per key (a key two cases hold must be the same row); a path
    store's rows also go into its base store, which comes first (the loader checks the path against it); a row a
    case holds both in the base store and through its path is one row."""
    paths = path_stores(design)
    out, keyed = {}, {}
    for c in cases:
        for store, v in c["stores"].items():
            for target in ([paths[store], store] if store in paths else [store]):
                rows = out.setdefault(target, {})
                for r in v.get("before") or []:
                    if target == store:
                        k = r[v["key"]]
                        known = keyed.setdefault(target, {}).setdefault(k, r)
                        assert known == r, f"{target}: two cases disagree on {k}"
                    rows[json.dumps(r, sort_keys=True)] = r
    order = sorted(out, key=lambda s: s in paths)               # base stores before their paths
    return {s: list(out[s].values()) for s in order}


def carddemo_accounts_cards_scenario():
    """CardDemo's accounts and cards (slice 2) from their written cases: the account, its customer and its xref of
    the update program's fetch case (the view's found case reads the same), the card list's nine cards; the users of
    slice 1's scenario to sign on with. Every expected value is a case's: typed inputs (map_input), shown values and
    messages (map_output), the concurrent change (the changed-by-other case's own `before` row)."""
    design = DESIGNS["carddemo"]
    base = carddemo_scenario()
    c = lambda p, n: case(CARDDEMO_CASES, p, n)                            # noqa: E731
    view, fetch, changes = c("COACTVWC", "enter-found"), c("COACTUPC", "enter-fetch"), c("COACTUPC", "enter-changes")
    saved, other = c("COACTUPC", "pf5-update"), c("COACTUPC", "pf5-changed-by-other")
    first, nxt, prev = c("COCRDLIC", "first-entry"), c("COCRDLIC", "pf8-next-page"), c("COCRDLIC", "pf7-previous-page")
    filtered = c("COCRDLIC", "enter-account-filter")
    card_view = c("COCRDSLC", "enter-found")
    card_fetch, bad_month = c("COCRDUPC", "enter-fetch"), c("COCRDUPC", "enter-invalid-month")
    card_changes, card_saved = c("COCRDUPC", "enter-changes"), c("COCRDUPC", "pf5-update")
    mo = lambda x: x["expect"]["map_output"]                               # noqa: E731
    mi = lambda x: x["request"]["map_input"]                               # noqa: E731
    records = {**base["records"], **merged_records(design, fetch, view, first, card_fetch)}
    screens = json.loads((design / "screens.json").read_text())
    forms = {f["name"]: f for f in screens["forms"]}
    form_of = lambda x: next(n for n, f in forms.items() if "prog:" + x["program"] in f["programs"])  # noqa: E731

    ops = {f"{r['name']}.{o['name']}": o for r in json.loads((design / "resources.json").read_text())["resources"]
           for o in r["operations"]}

    def shown(x, ref):
        """The case's shown values of the fields the operation answers with (its result's map fields)."""
        names = {f["map_field"] for f in ops[ref]["conversation"]["result"]["fields"]}
        return {k: v for k, v in mo(x).items() if k in names and isinstance(v, str) and v.strip()}

    (cards_list,) = forms[form_of(first)]["lists"]
    # the account the update case changes and the change the API makes meanwhile: the field of the column whose
    # value the changed-by-other case's own row holds differently from the fetch case's
    acct_store = next(s for s in other["stores"] if any(
        r != q for r, q in zip(other["stores"][s]["before"], fetch["stores"][s]["before"])))
    before, now = fetch["stores"][acct_store]["before"][0], other["stores"][acct_store]["before"][0]
    (column,) = [k for k in now if now[k] != before[k]]
    changed = {k: v for k, v in mi(changes).items() if mo(fetch).get(k) != v}
    # the month the invalid case types: the field of the range rule whose message the case shows
    (month_rule,) = [r for r in forms[form_of(card_fetch)]["rules"] if r["kind"] == "range"
                     and r.get("message") == mo(bad_month)["ERRMSG"]]
    month = month_rule["field"].upper()
    length = next(f["length"] for f in forms[form_of(card_fetch)]["fields"] if f["name"] == month_rule["field"])
    valid_month = str(month_rule["params"]["max"]).zfill(length)          # a month the rule takes, not the shown one
    assert valid_month != mo(card_fetch)[month]
    return {
        "records": records,
        "scenario": {
            **{k: base["scenario"][k] for k in ("regular", "regular_form", "admin", "admin_form", "map_names")},
            # the forms of the five programs: the admin is offered none (R12)
            "routes": sorted({form_of(x) for x in (view, fetch, first, card_view, card_fetch)}),
            "account_form": form_of(view),
            "accounts_api": "/api/" + forms[form_of(view)]["resource"],
            "cards_api": "/api/" + forms[form_of(first)]["resource"],
            "view": {"input": mi(view), "shown": shown(view, "accounts.read"), "info": mo(view)["INFOMSG"]},
            "fetch": {"input": mi(fetch), "shown": shown(fetch, "accounts.read_for_update"),
                      "info": mo(fetch)["INFOMSG"]},
            "change": changed,
            "confirm": shown_text(mo(changes)["INFOMSG"], forms[form_of(changes)], changes["program"]),
            "saved": {"shown": {k: mo(saved)[k] for k in changed}, "info": mo(saved)["INFOMSG"]},
            "save_body": {k.lower(): v for k, v in mi(saved).items() if k != "ACCTSID"},
            # the API's change: the map field the read shows that column in (the fetch case shows the column's
            # value, formatted, in exactly one field: the one whose number is the column's)
            "other": {"column_value": now[column],
                      "field": next(k for k, v in mo(fetch).items() if isinstance(v, str)
                                    and number(v) == number(before[column]) and k in mi(other))},
            "other_message": mo(other)["ERRMSG"],
            "cards_form": form_of(first),
            "card_columns": {col["name"]: col.get("label") for col in cards_list["columns"]},
            "first_page": rows_of(first, cards_list), "first_info": mo(first)["INFOMSG"],
            "next_page": rows_of(nxt, cards_list), "next_message": mo(nxt)["ERRMSG"],
            "previous_page": rows_of(prev, cards_list), "previous_message": mo(prev)["ERRMSG"],
            "filter": mi(filtered), "filtered": rows_of(filtered, cards_list),
            "card_view_form": form_of(card_view),
            "card_view": {"key": mi(card_view), "shown": shown(card_view, "cards.read"),
                          "info": mo(card_view)["INFOMSG"]},
            "card_update_form": form_of(card_fetch),
            "card_fetch": {"key": mi(card_fetch), "shown": shown(card_fetch, "cards.read_for_update"),
                           "info": mo(card_fetch)["INFOMSG"]},
            "bad_month": {month: mi(bad_month)[month]}, "bad_month_message": mo(bad_month)["ERRMSG"],
            "good_month": {month: valid_month},
            "card_confirm": shown_text(mo(card_changes)["INFOMSG"], forms[form_of(card_changes)],
                                       card_changes["program"]),
            "card_saved_info": mo(card_saved)["INFOMSG"],
        },
    }


def carddemo_transactions_reports_scenario(tmp_path):
    """CardDemo's transactions, bill payment and reports (slice 3) from their written cases: the transactions of the
    list's cases (the add and payment cases hold the same twelve), the account, cross-reference and customer of the
    payment and account view cases; the users of slice 1's scenario to sign on with. The programs run at the cases'
    clock. Every expected value is a case's: the list's pages and messages, the view's shown fields, the add's typed
    values, confirmation and message, the payment's balance, confirmation and message, the report's typed choice,
    confirmation and message. The add and the payment each allocate the next transaction id (D1): the add's is its
    case's, the payment's the one after it (its case's message with that id). The report job's catalog data sets:
    the batch case CBTRN03C/report's transaction types and categories, and IDCAMS's control member CNTL(REPROCT) from
    the CardDemo sources, its command lines only (ruling P17: the shipped member's column-1 comments are outside
    IDCAMS's default margins)."""
    design = DESIGNS["carddemo"]
    base = carddemo_scenario()
    c = lambda p, n: case(CARDDEMO_CASES, p, n)                            # noqa: E731
    mo = lambda x: x["expect"]["map_output"]                               # noqa: E731
    mi = lambda x: {k: v for k, v in x["request"]["map_input"].items() if k != "CONFIRM"}   # noqa: E731
    first, nxt = c("COTRN00C", "first-entry"), c("COTRN00C", "pf8-next-page")
    prev, start_at, view = c("COTRN00C", "pf7-previous-page"), c("COTRN00C", "enter-from-tran-id"), \
        c("COTRN01C", "enter-found")
    add, add_ask = c("COTRN02C", "enter-add"), c("COTRN02C", "enter-confirm-no")
    balance, pay, nothing = c("COBIL00C", "enter-confirm-prompt"), c("COBIL00C", "enter-pay"), \
        c("COBIL00C", "enter-nothing-to-pay")
    account = c("COACTVWC", "enter-found")
    monthly, monthly_ask = c("CORPT00C", "enter-monthly"), c("CORPT00C", "enter-monthly-confirm")
    assert len({x["clock"] for x in (first, view, add, pay, account, monthly)}) == 1, "one clock for the scenario"
    records = {**base["records"], **merged_records(design, first, view, add, balance, pay, account)}
    screens = json.loads((design / "screens.json").read_text())
    forms = {f["name"]: f for f in screens["forms"]}
    form_of = lambda x: next(n for n, f in forms.items() if "prog:" + x["program"] in f["programs"])  # noqa: E731
    resources = json.loads((design / "resources.json").read_text())
    ops = {f"{r['name']}.{o['name']}": o for r in resources["resources"] for o in r["operations"]}

    def shown(x, ref):
        """The case's shown values of the fields the operation answers with, as the API gives them (trailing
        spaces off)."""
        names = {f["map_field"] for f in ops[ref]["conversation"]["result"]["fields"]}
        return {k: v.rstrip(" ") for k, v in mo(x).items() if k in names and isinstance(v, str) and v.strip()}

    (tran_list,) = forms[form_of(first)]["lists"]
    # the query parameter the list's start key goes in (openapi.yaml): the one of the request field the list types
    # into the map field the case types
    import yaml
    typed = ops["transactions.list"]["conversation"]["exchanges"][0]["fields_from"]
    field = next(f["from"].split(".", 1)[1] for f in typed
                 if f["from"].startswith("request.") and f["map_field"] in mi(start_at))
    paths = yaml.safe_load((design / "openapi.yaml").read_text())["paths"]
    lister = paths["/" + forms[form_of(first)]["resource"]]["get"]
    (start_at_param,) = [q["name"] for q in lister["parameters"] if q.get("x-request-field") == field]
    # the ids the add and the payment allocate: the add's is in its case's message; the payment's is the next one
    store = "file:TRANSACT"
    key = add["stores"][store]["key"]
    (added,) = [r for r in add["stores"][store]["after"] if r not in add["stores"][store]["before"]]
    (paid,) = [r for r in pay["stores"][store]["after"] if r not in pay["stores"][store]["before"]]
    assert added[key] == paid[key] and added[key] in mo(add)["ERRMSG"], "both cases allocate the same next id"
    paid_id = str(int(added[key]) + 1).zfill(len(added[key]))
    desc_len = next(col["length"] for col in tran_list["columns"] if col["name"] == "tdesc")
    (job,) = resources["jobs"]
    batch = CARDDEMO_CASES / "CBTRN03C" / "report"
    control = CARDDEMO_SRC / "ctl" / "REPROCT.ctl"
    for f in (batch / "case.json", batch / "out" / "rc", control):
        if not f.is_file():
            unavailable(f"{f} is not there (CARDDEMO_CASES / CARDDEMO_SRC)")
    # the batch case's transaction types and categories: its files, with their record length and key
    files = {f["dd"]: f for f in json.loads((batch / "case.json").read_text())["files"]}

    def catalog(dsn, dd):
        f = files[dd]
        return ["--dsn", dsn, "--file", str(batch / f["load_from"]), "--form", "lines",
                "--lrecl", str(f["record_length"]), "--key", ",".join(str(n) for n in f["key"])]
    # each step's condition code: the batch case's return code for the program's step; IDCAMS REPRO and DFSORT
    # end 0 when every record is copied / sorted (the job runner's contract, build-web-backend test_batch.py)
    program_rc = (batch / "out" / "rc").read_text().strip()
    codes = [program_rc if st["run"].startswith("program:") else "0" for st in job["steps"]]
    shipped = control.read_text(encoding="latin-1").split("\n")
    (tmp_path / "reproct.txt").write_text("\n".join(ln for ln in shipped if ln.strip() and not ln.startswith("/*"))
                                          + "\n", encoding="latin-1")
    return {
        "records": records,
        "settings": {"RUNTIME_CLOCK": first["clock"].replace("-", "/").replace("T", " ")},
        "datasets": [
            catalog("AWS.M2.CARDDEMO.TRANTYPE.VSAM.KSDS", "TRANTYPE"),
            catalog("AWS.M2.CARDDEMO.TRANCATG.VSAM.KSDS", "TRANCATG"),
            ["--dsn", "AWS.M2.CARDDEMO.CNTL(REPROCT)", "--file", str(tmp_path / "reproct.txt"), "--form", "lines",
             "--lrecl", "80"],
        ],
        "operator": True,
        "scenario": {
            **{k: base["scenario"][k] for k in ("regular", "regular_form", "admin", "admin_form", "map_names")},
            # the forms of the five programs and the jobs page: the admin is offered none (R12)
            "routes": sorted({form_of(x) for x in (first, add, pay, monthly)}),
            "transactions_api": "/api/" + forms[form_of(first)]["resource"],
            "transactions_form": form_of(first),
            "tran_columns": {col["name"]: col.get("label") for col in tran_list["columns"]},
            "first_page": rows_of(first, tran_list), "next_page": rows_of(nxt, tran_list),
            "next_message": mo(nxt)["ERRMSG"], "previous_page": rows_of(prev, tran_list),
            "previous_message": mo(prev)["ERRMSG"],
            "start_at": mi(start_at), "start_at_page": rows_of(start_at, tran_list),
            "start_at_param": start_at_param,
            "start_at_message": mo(start_at)["ERRMSG"],
            "view": {"key": mi(view), "shown": shown(view, "transactions.read")},
            "add": mi(add), "add_confirm": mo(add_ask)["ERRMSG"], "add_message": mo(add)["ERRMSG"],
            "added": {"trnid": added[key], "tdesc": added["TRAN-DESC"][:desc_len].rstrip()},
            "paid": {"trnid": paid_id, "tdesc": paid["TRAN-DESC"][:desc_len].rstrip()},
            "pay_form": form_of(pay), "accounts_api": "/api/" + forms[form_of(pay)]["resource"],
            "balance": {"key": mi(balance), "shown": shown(balance, "accounts.read_balance"),
                        "message": mo(balance)["ERRMSG"]},
            "pay_confirm": mo(balance)["ERRMSG"],
            "pay_message": mo(pay)["ERRMSG"].replace(paid[key], paid_id),
            "nothing_message": mo(nothing)["ERRMSG"],
            "account_form": form_of(account), "account": mi(account),
            "report_form": form_of(monthly), "report": mi(monthly), "report_confirm": mo(monthly_ask)["ERRMSG"],
            "report_message": mo(monthly)["ERRMSG"], "jobs_api": "/api/jobs",
            "job": job["name"], "steps": [f"{st['name']}: {cc}" for st, cc in zip(job["steps"], codes)],
            # the report: the job's last output (the report program's step); a monthly report at the cases' clock
            # holds this month's transactions, the add and the payment, and none of the earlier months'
            "report_step": job["steps"][-1]["name"], "report_dd": "TRANREPT",
            "report_holds": [added[key], paid_id],
            "report_lacks": sorted(r[key] for r in first["stores"][store]["before"]
                                   if r["TRAN-PROC-TS"][:7] != first["clock"][:7]),
        },
    }


def shown_text(text, form, program):
    """A program text as the client shows it (P23): a terminal key it names becomes the label of the button bound
    to it, in quotes ("Press F5 to save" -> "Press 'Save' to save"): the key of the program's own screen first (a
    merged form's screens may bind one key to different actions), then the form's."""
    labels = {}
    for k in sorted(form["keys"], key=lambda k: f"prog:{program}" not in k["model_ids"]):
        labels.setdefault(k["aid"], k["label"])
    return re.sub(r"\bP?F(\d{1,2})(?: [Kk][Ee][Yy])?\b",
                  lambda m: f"'{labels[f'PF{int(m[1])}']}'" if f"PF{int(m[1])}" in labels else m[0], text)


def rows_of(x, li):
    """The list rows a case shows: per row the column map fields with their row suffix (the selection column, which
    the client shows as row action buttons, left out)."""
    cols = {col["name"]: col["map_fields"] for col in li["columns"]}
    sel = li["actions"][0]["column"]
    out = []
    for i in range(li["rows"]):
        row = {n: x["expect"]["map_output"].get(fs[i]) for n, fs in cols.items()}
        if any(row[n] for n in row if n != sel):
            out.append({n: v for n, v in row.items() if v is not None and n != sel})
    return out


def number(text):
    """A shown amount's value (sign, digits and point only), for comparing with a record's."""
    from decimal import Decimal, InvalidOperation
    t = "".join(ch for ch in text if ch.isdigit() or ch in ".-")
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def orders_scenario():
    c = case(ORDERS_CASES, "ORDLIST", "browse-three-orders")
    store = c["stores"]["file:ORDERS"]
    log = {q: [bytes.fromhex(x).decode("latin-1") for x in v] for q, v in c["expect"]["queues"].items()}
    return {"records": {"file:ORDERS": store["before"]}, "scenario": {}, "td": log}


# --------------------------------------------------------------------------- the servers


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url, proc, log, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            pytest.fail(f"{url}: the server stopped: {Path(log).read_text()[-3000:]}")
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except Exception:
            time.sleep(0.2)
    pytest.fail(f"{url}: not answering after {timeout}s: {Path(log).read_text()[-3000:]}")


LOG_CONFIG = {
    "version": 1, "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(levelname)s %(name)s: %(message)s"}},
    "handlers": {"out": {"class": "logging.StreamHandler", "formatter": "plain", "stream": "ext://sys.stdout"}},
    "loggers": {"adapter": {"level": "INFO"}, "uvicorn": {"level": "INFO"}},
    "root": {"level": "INFO", "handlers": ["out"]},
}


def load_records(py, backend, env, tmp, records):
    """The records in the runtime's byte form (the converted project's record codec), loaded by the generated
    loader: each through the store's write (passwords hashed)."""
    for store, rows in records.items():
        f = tmp / (store.replace(":", "_") + ".dat")
        code = ("import sys, json; sys.path.insert(0, '.')\n"
                "from data import schema\n"
                f"rec = schema.package_module('handlers').RECORDS[{store!r}]\n"
                f"rows = json.loads({json.dumps(json.dumps(rows))})\n"
                f"open({str(f)!r}, 'wb').write(b''.join(bytes(rec.to_bytes(r)) for r in rows))\n")
        p = subprocess.run([str(py), "-c", code], cwd=backend, env=env, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-3000:]
        p = subprocess.run([str(py), "scripts/load.py", "load", "--store", store, "--file", str(f), "--form", "fixed"],
                           cwd=backend, env=env, capture_output=True, text=True)
        # an alternate-index path's records are its base store's (loaded before it): the loader checks them
        done = "CHECKED" if store in path_stores(backend / "design") else "LOADED"
        assert p.returncode == 0 and p.stdout.startswith(f"{done}: {store} {len(rows)} records"), p.stdout + p.stderr


def stop(procs):
    """Each server's whole process group (npx starts vite as its child): SIGTERM, then SIGKILL after 10 s."""
    for proc in procs:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for proc in procs:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=10)


def run(app, width, apps, backend_python, playwright, tmp_path, data, spec=None):
    """One application at one width: fresh database, both servers, the Playwright spec (specs/<spec or app>.spec.ts).
    `data` may also give the backend's settings (`settings`: e.g. RUNTIME_CLOCK), the catalog data sets to load
    (`datasets`: `scripts/load.py dataset` arguments each) and `operator`: the scenario then gets the operator's
    batch window command (`python -m app.batch window`, its folder and settings) to run with start / end / status.
    Returns the backend's log."""
    a = apps(app)
    settings = {"DATABASE_URL": f"sqlite:///{tmp_path / 'app.db'}", "JWT_SECRET": SECRET,
                "DATA_DIR": str(tmp_path / "var"), **data.get("settings", {})}
    env = {**os.environ, **settings, "PYTHONDONTWRITEBYTECODE": "1"}
    py = backend_python
    p = subprocess.run([str(py), "-m", "alembic", "upgrade", "head"], cwd=a["backend"], env=env,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-3000:]
    load_records(py, a["backend"], env, tmp_path, data["records"])
    for args in data.get("datasets", []):
        p = subprocess.run([str(py), "scripts/load.py", "dataset", *args], cwd=a["backend"], env=env,
                           capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
    scenario = dict(data["scenario"])
    if data.get("operator"):
        scenario["operator"] = {"argv": [str(py), "-m", "app.batch", "window"], "cwd": str(a["backend"]),
                                "env": settings}
    (tmp_path / "log.json").write_text(json.dumps(LOG_CONFIG))
    (tmp_path / "scenario.json").write_text(json.dumps(scenario))
    api_port, web_port = free_port(), free_port()
    procs = []
    try:
        be_log, fe_log = tmp_path / "backend.log", tmp_path / "preview.log"
        with open(be_log, "w") as bl:
            procs.append(subprocess.Popen(
                [str(py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port),
                 "--log-config", str(tmp_path / "log.json")], cwd=a["backend"], env=env, stdout=bl,
                stderr=subprocess.STDOUT, start_new_session=True))
        wait_for(f"http://127.0.0.1:{api_port}/openapi.yaml", procs[0], be_log)
        with open(fe_log, "w") as fl:
            procs.append(subprocess.Popen(
                ["npx", "vite", "preview", "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
                cwd=a["client"], env={**os.environ, "API_TARGET": f"http://127.0.0.1:{api_port}"}, stdout=fl,
                stderr=subprocess.STDOUT, start_new_session=True))
        wait_for(f"http://127.0.0.1:{web_port}/", procs[1], fe_log)
        p = subprocess.run(
            ["npx", "playwright", "test", f"specs/{spec or app}.spec.ts", f"--project={width}", "--reporter=list"],
            cwd=playwright, capture_output=True, text=True, timeout=600,
            env={**os.environ, "E2E_BASE_URL": f"http://127.0.0.1:{web_port}",
                 "E2E_SCENARIO": str(tmp_path / "scenario.json"), "E2E_OUTPUT": str(tmp_path / "results")})
        (tmp_path / "playwright.log").write_text(p.stdout + p.stderr)
        assert p.returncode == 0, (p.stdout + p.stderr)[-6000:] + "\n--- backend\n" + be_log.read_text()[-3000:]
        assert " passed" in p.stdout and " failed" not in p.stdout and "skipped" not in p.stdout, p.stdout[-3000:]
    finally:
        stop(procs)
    return (tmp_path / "backend.log").read_text()


# --------------------------------------------------------------------------- the tests


@pytest.mark.parametrize("width", WIDTHS)
def test_carddemo_end_to_end(width, apps, backend_python, playwright, tmp_path):
    """Sign on as the admin (typed in lower case), open Users, page forward and back, add a user (the client's
    message on an empty last name, then the program's), edit one with the password left empty (the user still
    signs on with its password), delete it; sign on as a regular user: Users is not offered, its route sends the
    user to their start form and its API answers 403."""
    log = run("carddemo", width, apps, backend_python, playwright, tmp_path, carddemo_scenario())
    assert "Traceback" not in log, log[-3000:]


@pytest.mark.parametrize("width", WIDTHS)
def test_carddemo_accounts_cards_end_to_end(width, apps, backend_python, playwright, tmp_path):
    """Slice 2 as a regular user: an account viewed by its id; updated (a field changed, the program's confirmation,
    the saved value shown again); a change made through the API between the form's read and its save gives the
    program's "changed" message and the other change stays; the card list filtered by account and paged forward and
    back; a card viewed (S) and its expiry month updated (U: an invalid month first gives the client's message). As
    the admin: no account or card form is offered, their routes send the admin to the start form and their API
    answers 403 (R12)."""
    log = run("carddemo", width, apps, backend_python, playwright, tmp_path, carddemo_accounts_cards_scenario(),
              spec="carddemo-accounts-cards")
    assert "Traceback" not in log, log[-3000:]


@pytest.mark.parametrize("width", WIDTHS)
def test_carddemo_transactions_reports_end_to_end(width, apps, backend_python, playwright, tmp_path):
    """Slice 3 as a regular user: the transaction list (paged forward and back, started at a typed id), a
    transaction viewed (S); a transaction added (the program's confirmation, its message with the new id); a bill
    paid (the balance, the confirmation, the message with the payment's id; the balance is then zero and the payment
    is in the list); a monthly report ordered (the confirmation names it), followed on the jobs page to its end and
    its report downloaded; the operator's batch window started (the maintenance page), ended (Retry) and the work
    carried on. As the admin: none of it is offered, the routes go to the admin's start form, the API answers 403
    (R12)."""
    log = run("carddemo-jobs", width, apps, backend_python, playwright, tmp_path,
              carddemo_transactions_reports_scenario(tmp_path), spec="carddemo-transactions-reports")
    assert "Traceback" not in log, log[-3000:]


@pytest.mark.parametrize("width", WIDTHS)
def test_orders_end_to_end(width, apps, backend_python, playwright, tmp_path):
    """No login: the order app opens on its form and runs its count action (R10) with the tab's session id; the
    page shows that it ran and the program wrote the count the written case expects to its TD queue (the
    backend's log of an extrapartition write)."""
    data = orders_scenario()
    log = run("orders-list", width, apps, backend_python, playwright, tmp_path, data)
    for queue, records in data["td"].items():
        for r in records:
            assert f"TD {queue}: {r.encode('latin-1')!r}" in log, log[-3000:]
    assert "Traceback" not in log, log[-3000:]
