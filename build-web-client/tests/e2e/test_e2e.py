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
    build, `npm run build`), each built when its test first asks for it: the order list needs nothing of CardDemo."""
    sources = {"carddemo": CARDDEMO_PY, "orders-list": ORDERS_PY}
    out = {}

    def get(app):
        if app not in out:
            src = sources[app]
            if not (src / "handlers.py").is_file():
                unavailable(f"the converted project of {app} is not at {src} (CardDemo's: set CARDDEMO_PY)")
            root = tmp_path_factory.mktemp(f"e2e-{app}")
            pkg = converted_package(root / "src", src)
            p = subprocess.run([sys.executable, str(BACKEND / "scripts" / "build.py"), "--design", str(DESIGNS[app]),
                                "--project", str(pkg), "--out", str(root / "backend")], capture_output=True,
                               text=True)
            assert p.returncode == 0, p.stdout + p.stderr
            code, log = npm(installed[app], "run", "build")
            assert code == 0, log[-3000:]
            out[app] = {"backend": root / "backend", "client": installed[app]}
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
                for li in f["lists"])                                       # the users list's page size
    assert len(rows) > page, "the scenario pages forward: more users than one page"
    deleting = case(CARDDEMO_CASES, "COUSR03C", "first-entry-selected")  # the delete screen opened from the list
    edited = update["request"]["map_input"]
    msg = lambda c: c["expect"]["map_output"]["ERRMSG"]                     # noqa: E731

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
        assert p.returncode == 0 and p.stdout.startswith(f"LOADED: {store} {len(rows)} records"), p.stdout + p.stderr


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


def run(app, width, apps, backend_python, playwright, tmp_path, data):
    """One application at one width: fresh database, both servers, the Playwright spec. Returns the backend's log."""
    a = apps(app)
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'app.db'}", "JWT_SECRET": SECRET,
           "PYTHONDONTWRITEBYTECODE": "1"}
    py = backend_python
    p = subprocess.run([str(py), "-m", "alembic", "upgrade", "head"], cwd=a["backend"], env=env,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-3000:]
    load_records(py, a["backend"], env, tmp_path, data["records"])
    (tmp_path / "log.json").write_text(json.dumps(LOG_CONFIG))
    (tmp_path / "scenario.json").write_text(json.dumps(data["scenario"]))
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
            ["npx", "playwright", "test", f"specs/{app}.spec.ts", f"--project={width}", "--reporter=list"],
            cwd=playwright, capture_output=True, text=True, timeout=600,
            env={**os.environ, "E2E_BASE_URL": f"http://127.0.0.1:{web_port}",
                 "E2E_SCENARIO": str(tmp_path / "scenario.json"), "E2E_OUTPUT": str(tmp_path / "results")})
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
