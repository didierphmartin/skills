"""Shared fixtures: the approved designs (checked in), a converted package, the generated project's venv.

tests/fixtures/design/<app>/ holds design-web-app's approved output for its two test applications (the final
documents, decisions.json with approved_hash, openapi.yaml), as design-web-app's approve.py writes them from its
own fixtures (tests/test_build_app.py::test_fixtures_are_design_web_apps_approval regenerates and compares them).

The generated project needs FastAPI and the rest of templates/python/requirements.txt: one venv per test session
in a temp dir (`<python> -m venv`, <python> = $BUILD_WEB_PYTHON or the interpreter running the suite; pip needs the
network). The generated app is then driven in that venv by small scripts (TestClient), whose JSON output the tests
assert.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
FIX = SKILL / "tests" / "fixtures"
DESIGNS = {"carddemo": FIX / "design" / "carddemo", "orders-list": FIX / "design" / "orders-list"}
sys.path.insert(0, str(SKILL / "scripts"))

SECRET = "test-secret-0123456789abcdef0123456789abcdef"


@pytest.fixture(scope="session")
def venv(tmp_path_factory):
    """The generated project's interpreter, with its pinned requirements installed once per session."""
    root = tmp_path_factory.mktemp("venv")
    base = os.environ.get("BUILD_WEB_PYTHON") or sys.executable
    p = subprocess.run([base, "-m", "venv", str(root / "v")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: venv: {p.stderr[-2000:]}")
    py = root / "v" / "bin" / "python"
    p = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r",
                        str(SKILL / "templates" / "python" / "requirements.txt")], capture_output=True, text=True)
    if p.returncode:
        pytest.fail(f"BLOCKED: pip install of the generated project's requirements: {p.stderr[-3000:]}")
    return py


def make_package(root, name):
    """A converted package as convert-to-python lays one out (src/<package>/ with handlers.py); its programs are
    not run here (the adapter is a protocol in these tests)."""
    pkg = root / name
    (pkg / "runtime").mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "handlers.py").write_text("PROGRAMS = {}\n")
    (pkg / "runtime" / "__init__.py").write_text("")
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "handlers.cpython-312.pyc").write_bytes(b"\0")
    return pkg


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """Each application's backend, generated once per session."""
    import build
    out = {}
    for app, design in DESIGNS.items():
        root = tmp_path_factory.mktemp(f"built-{app}")
        pkg = make_package(root / "src", app.replace("-", "_") + "_app")
        code = build.main(["--design", str(design), "--project", str(pkg), "--out", str(root / "backend")])
        assert code == 0
        out[app] = root / "backend"
    return out


def drive(venv, project, body, env=None):
    """Runs `body` (Python) in the venv inside the generated project, after a prelude giving `client(spy)`, `Spy`
    and `out` (a dict printed as JSON at the end); returns that dict."""
    prelude = (
        "import json, sys, time\n"
        "sys.path.insert(0, '.')\n"
        "from fastapi.testclient import TestClient\n"
        "from app import main, auth, errors, adapter, settings\n"
        "class Spy:\n"
        "    def __init__(self, result=None, raises=None):\n"
        "        self.calls, self.result, self.raises = [], result if result is not None else {}, raises\n"
        "    def run(self, call):\n"
        "        self.calls.append(call)\n"
        "        if self.raises is not None:\n"
        "            raise self.raises\n"
        "        return self.result\n"
        "def client(spy):\n"
        "    return TestClient(main.create_app(adapter=spy), raise_server_exceptions=False)\n"
        "out = {}\n"
    )
    code = prelude + body + "\nprint('@@OUT@@' + json.dumps(out, default=str))\n"
    e = {**os.environ, "JWT_SECRET": SECRET, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    p = subprocess.run([str(venv), "-c", code], cwd=project, capture_output=True, text=True, env=e)
    assert p.returncode == 0 and "@@OUT@@" in p.stdout, p.stdout[-3000:] + p.stderr[-5000:]
    return json.loads(p.stdout.split("@@OUT@@", 1)[1])


CONVERT = SKILL.parent / "convert-to-python"


def data_package(root, collation="cp037", name="conv_data"):
    """A converted package with real record codecs: tests/fixtures/project/conv_data (handlers.py RECORDS, four
    record types as convert-to-python writes them) plus convert-to-python's runtime and support/keyed_store.py
    (copied from the skill beside this one); PROFILE's collation set to `collation`."""
    import shutil
    if not (CONVERT / "runtimes" / "cobol" / "python").is_dir():
        pytest.skip("convert-to-python is not beside this skill (its runtime gives the record codecs)")
    pkg = root / name
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "templates", "*.md")
    shutil.copytree(FIX / "project" / "conv_data", pkg, ignore=ignore)
    (pkg / "runtime").mkdir()
    (pkg / "runtime" / "__init__.py").write_text("")
    shutil.copytree(CONVERT / "runtimes" / "cobol" / "python", pkg / "runtime" / "cobol", ignore=ignore)
    (pkg / "support").mkdir()
    for f in ("__init__.py", "keyed_store.py"):
        shutil.copy2(CONVERT / "scripts" / "templates" / "support" / f, pkg / "support" / f)
    h = pkg / "handlers.py"
    h.write_text(h.read_text().replace("{'encoding': 'cp037', 'collation': 'cp037'}",
                                       f"{{'encoding': 'cp037', 'collation': {collation!r}}}"))
    return pkg


@pytest.fixture(scope="session")
def data_built(tmp_path_factory):
    """The login application's backend over a package with real record codecs, under the zos profile (cp037
    collation) and the aix one (byte order)."""
    import build
    out = {}
    for profile, collation in (("zos", "cp037"), ("aix", None)):
        root = tmp_path_factory.mktemp(f"data-{profile}")
        pkg = data_package(root / "src", collation)
        code = build.main(["--design", str(DESIGNS["carddemo"]), "--project", str(pkg), "--out",
                           str(root / "backend")])
        assert code == 0
        out[profile] = root / "backend"
    return out




@pytest.fixture(params=["sqlite", "env"])
def database(request, tmp_path):
    """A database URL: a fresh SQLite file, and the DATABASE_URL database (MySQL 8 from templates/python/
    compose.yaml, or Postgres 16) when that variable is set; its tables are dropped by each test."""
    if request.param == "sqlite":
        return f"sqlite:///{tmp_path / 'app.db'}"
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set: no MySQL 8 / Postgres 16 run (start one with `docker compose -f "
                    "templates/python/compose.yaml up -d` and set DATABASE_URL="
                    "mysql+pymysql://app:app@127.0.0.1:3306/app)")
    return url


# --------------------------------------------------------------------------- converted projects the adapter runs

PROJECTS = FIX / "project"
KEEPER = FIX / "design" / "keeper"
GATE = FIX / "design" / "gate"
CARDDEMO_PY = Path(os.environ.get("CARDDEMO_PY") or
                   "/Users/didierphmartin/Documents/synergyAI/converted/carddemo-screens-py/src/carddemo_screens")
CARDDEMO_CASES = Path(os.environ.get("CARDDEMO_CASES") or
                      "/Applications/XAMPP/xamppfiles/htdocs/codemap-java/oracle/cases/carddemo")
CARDDEMO_BATCH_PY = Path(os.environ.get("CARDDEMO_BATCH_PY") or
                         "/Users/didierphmartin/Documents/synergyAI/converted/carddemo-batch-py/src/carddemo_batch")
CARDDEMO_SRC = Path(os.environ.get("CARDDEMO_SRC") or "/Users/didierphmartin/Documents/synergyAI/sources/carddemo/app")


def converted_package(root, src):
    """A converted package to run: `src` copied (without caches); when it has none (the checked-in fixtures), the
    runtime and support/keyed_store.py of convert-to-python beside this skill, as a conversion copies them."""
    import shutil
    if not (CONVERT / "runtimes" / "cobol" / "python").is_dir():
        pytest.skip("convert-to-python is not beside this skill (its runtime runs the programs)")
    dst = root / src.name
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "templates", "*.md")
    shutil.copytree(src, dst, ignore=ignore)
    if not (dst / "runtime").exists():
        (dst / "runtime").mkdir()
        (dst / "runtime" / "__init__.py").write_text("")
        shutil.copytree(CONVERT / "runtimes" / "cobol" / "python", dst / "runtime" / "cobol", ignore=ignore)
    if not (dst / "support").exists():
        (dst / "support").mkdir()
        for f in ("__init__.py", "keyed_store.py"):
            shutil.copy2(CONVERT / "scripts" / "templates" / "support" / f, dst / "support" / f)
    return dst


def build_backend(tmp_path_factory, name, src, design):
    import build
    root = tmp_path_factory.mktemp(f"run-{name}")
    pkg = converted_package(root / "src", src)
    assert build.main(["--design", str(design), "--project", str(pkg), "--out", str(root / "backend")]) == 0
    return root / "backend"


@pytest.fixture(scope="session")
def keeper(tmp_path_factory):
    """The fictional keeper application's backend (tests/fixtures/project/keep_app, design/keeper)."""
    return build_backend(tmp_path_factory, "keeper", PROJECTS / "keep_app", KEEPER)


@pytest.fixture(scope="session")
def gate(tmp_path_factory):
    """The fictional gate application's backend: a sign-on (tests/fixtures/project/gate_app, design/gate)."""
    return build_backend(tmp_path_factory, "gate", PROJECTS / "gate_app", GATE)


@pytest.fixture(scope="session")
def carddemo(tmp_path_factory):
    """CardDemo's backend over its converted project (read-only, copied: CARDDEMO_PY)."""
    if not (CARDDEMO_PY / "handlers.py").is_file():
        pytest.skip(f"the CardDemo converted project is not at {CARDDEMO_PY} (set CARDDEMO_PY)")
    return build_backend(tmp_path_factory, "carddemo", CARDDEMO_PY, DESIGNS["carddemo"])


@pytest.fixture(scope="session")
def carddemo_jobs(tmp_path_factory):
    """CardDemo's backend over its converted online project and its converted batch project (CARDDEMO_BATCH_PY,
    read-only): the job runner runs the report job's program."""
    import build
    if not (CARDDEMO_PY / "handlers.py").is_file():
        pytest.skip(f"the CardDemo converted project is not at {CARDDEMO_PY} (set CARDDEMO_PY)")
    if not (CARDDEMO_BATCH_PY / "batch.py").is_file():
        pytest.skip(f"the CardDemo converted batch project is not at {CARDDEMO_BATCH_PY} (set CARDDEMO_BATCH_PY)")
    root = tmp_path_factory.mktemp("run-carddemo-jobs")
    pkg = converted_package(root / "src", CARDDEMO_PY)
    assert build.main(["--design", str(DESIGNS["carddemo"]), "--project", str(pkg), "--out", str(root / "backend"),
                       "--batch-project", str(CARDDEMO_BATCH_PY)]) == 0
    return root / "backend"


@pytest.fixture(scope="session")
def orders(tmp_path_factory):
    """The TXSeries order list application's backend (tests/fixtures/project/converted_96befa1d721e, converted by
    convert-to-python from its tests/fixtures/txseries/app-list)."""
    return build_backend(tmp_path_factory, "orders", PROJECTS / "converted_96befa1d721e", DESIGNS["orders-list"])


def case(program, name):
    """A written case of the CardDemo oracle (CARDDEMO_CASES)."""
    p = CARDDEMO_CASES / program / name / "case.json"
    if not p.is_file():
        pytest.skip(f"the CardDemo written cases are not at {CARDDEMO_CASES} (set CARDDEMO_CASES)")
    return json.loads(p.read_text())


SEED = """
import json as _json
from alembic.config import Config as _Config
from alembic import command as _command
_command.upgrade(_Config("alembic.ini"), "head")
import sqlalchemy as _sa
from sqlalchemy.orm import Session as _Session
from data import schema as _schema, passwords as _passwords
from data.keyed_store import SqlKeyedStore as _Store, open_store as _open
_h = _schema.package_module("handlers")
_ents = _schema.entities()


def seed(store, key, rows):
    '''Writes a case's rows into the store's table; for an alternate-index path (no rows of its own) the rows are
    checked against its base table instead (AssertionError naming each that disagrees).'''
    e = _ents[store]
    with _Session(_schema.engine()) as s:
        if isinstance(e, _schema.PathEntity):
            problems = _open(s, e).check([e.codec.to_bytes(r) for r in rows])
            assert not problems, f"{store}: " + "; ".join(problems)
            return
        st, rec = _Store(s, e), _h.RECORDS[store]
        for r in rows:
            st.write(rec.key(r, key), rec.to_bytes(r))
        s.commit()


def seed_case(stores):
    '''A written case's `stores` ({store: {key, before: [rows]}}): the tables' rows first, then the paths' checked.'''
    paths = {s for s in stores if isinstance(_ents.get(s), _schema.PathEntity)}
    for store in sorted(stores, key=lambda s: s in paths):
        seed(store, stores[store]["key"], stores[store].get("before") or [])


def rows(store):
    '''The store's records as rows of field names (text as stored, numbers as decimal strings); the password field
    holds the placeholder (its hash is checked with password_ok).'''
    out = []
    e, rec = _ents[store], _h.RECORDS[store]
    with _Session(_schema.engine()) as s:
        st = _Store(s, e)
        for row in s.execute(_sa.select(e.table).order_by(e.order_column)).mappings():
            r = st.get(bytes(row[e.key.name]))
            out.append({n: str(rec.value(r, n)) for n in rec.fields})
    return out


def password_ok(store, key, typed):
    e = _ents[store]
    with _Session(_schema.engine()) as s:
        row = s.execute(_sa.select(e.table).where(e.key == key.encode("latin-1"))).mappings().first()
        return bool(row) and _passwords.verify(row[e.password.name], typed, e.password_length)


api = TestClient(main.create_app(), raise_server_exceptions=False)
"""


def run_api(venv, project, tmp_path, body, env=None):
    """`body` in the generated project with a fresh SQLite database (its tables made), `seed`, `rows`,
    `password_ok` and `api` (a TestClient of the app with its generated adapter)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    e = {"DATABASE_URL": f"sqlite:///{tmp_path / 'app.db'}", **(env or {})}
    return drive(venv, project, SEED + body, env=e)
